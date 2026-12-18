"""Isolated repository copies. The controller never runs model commands on the host."""
from contextlib import contextmanager
import difflib
import io
import json
from pathlib import PurePosixPath
import re
import subprocess
import tarfile
import uuid

from common import CONFIG, H, archive, image, track

WORK = "/testbed"
GENERATED = "src/_pytest/_version.py"
SKIP = {".git", "__pycache__", ".pytest_cache", ".hypothesis", ".mypy_cache", ".ruff_cache"}


def safe_name(name):
    path = PurePosixPath(name)
    if not path.parts or path.is_absolute() or ".." in path.parts or "\\" in name or "\n" in name:
        raise ValueError("Unsafe patch path")
    if set(path.parts) & SKIP or path.as_posix() != name or "\t" in name:
        raise ValueError("Unsupported path")
    return name


def sources(entry):
    files = {}
    prefix = entry["repo"].split("/")[1] + "-" + entry["base_commit"] + "/"
    with tarfile.open(archive(entry)) as tar:
        for item in tar:
            if not item.isfile():
                continue
            if not item.name.startswith(prefix):
                raise ValueError("Unexpected repository or revision")
            name = item.name[len(prefix):]
            if set(PurePosixPath(name).parts) & SKIP:
                continue
            files[safe_name(name)] = (tar.extractfile(item).read(), item.mode & 0o777)
    if not files:
        raise ValueError("Empty source tree")
    if track(entry) == "live":
        release = re.search(rb"(?m)^pytest (\d+\.\d+\.\d+)", files["doc/en/changelog.rst"][0])[1].decode()
        parts = tuple(int(v) for v in release.split("."))
        version = release + "+lab." + entry["base_commit"][:8]
        files[GENERATED] = (f"version = {version!r}\nversion_tuple = {parts!r}\n".encode(), 0o644)
    return files


def pack(files):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w") as tar:
        for name, (data, mode) in files.items():
            member = tarfile.TarInfo(safe_name(name))
            member.size = len(data)
            member.mode = mode | 0o600
            tar.addfile(member, io.BytesIO(data))
    return stream.getvalue()


def unified(before, after):
    chunks = []
    for name in sorted(before.keys() | after.keys()):
        old = before.get(name, (b"", 0))[0]
        new = after.get(name, (b"", 0))[0]
        if old == new:
            continue
        safe_name(name)
        if b"\0" in new or b"\0" in old:
            raise ValueError(f"Binary change unsupported: {name}")
        lines = difflib.diff_bytes(difflib.unified_diff, old.splitlines(True), new.splitlines(True),
                                   ("a/" + name if name in before else "/dev/null").encode(),
                                   ("b/" + name if name in after else "/dev/null").encode())
        chunks.append(f"diff --git a/{name} b/{name}\n".encode())
        for line in lines:
            chunks.append(line)
            if not line.endswith(b"\n"):
                chunks.append(b"\n\\ No newline at end of file\n")
    return b"".join(chunks)


def docker(*args, data=None, timeout=100, check=True):
    run = subprocess.run(["docker", *args], input=data, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, timeout=timeout)
    if check and run.returncode:
        raise RuntimeError(run.stderr.decode(errors="replace")[-1200:] or f"Docker exit {run.returncode}")
    return run


class Sandbox:
    def __init__(self, entry):
        self.name = "sw403-task-" + uuid.uuid4().hex[:12]
        self.entry = entry

    def execute(self, command, data=None, timeout=90, check=True):
        return docker("exec", "-i", "-w", WORK, self.name, *command, data=data,
                      timeout=timeout, check=check)

    def start(self, files):
        args = ["run", "--pull=never", "--name", self.name, "-d", "--network", "none",
                "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                "--pids-limit", "160", "--cpus", "2", "--memory", "1100m", "--user", "65534:65534",
                "--tmpfs", WORK + ":rw,nosuid,nodev,size=512m,mode=1777",
                "--tmpfs", "/tmp:rw,nosuid,nodev,size=256m,mode=1777", "-w", WORK,
                "-e", "HOME=/tmp", "-e", "PYTHONHASHSEED=0", "-e", "OPENBLAS_NUM_THREADS=1",
                "-e", "PYTEST_DISABLE_PLUGIN_AUTOLOAD=1", "-e", "COLUMNS=230"]
        if track(self.entry) == "live":
            args += ["--mount", "type=volume,source=sw403_lab_testing,target=/libpractice,readonly",
                     "--mount", "type=volume,source=sw403_screen_math,target=/extra,readonly",
                     "-e", "PYTHONPATH=/testbed/src:/libpractice:/extra"]
        else:
            args += ["--mount", f"type=bind,source={H / 'runtime'},target=/archive_runtime,readonly",
                     "-e", "PYTHONPATH=/archive_runtime:/testbed", "-e", "PATH=/opt/miniconda3/envs/testbed/bin:"
                     "/opt/miniconda3/bin:/usr/local/bin:/usr/bin:/bin"]
        docker(*args, "--entrypoint", "/bin/sh", image(self.entry), "-c", "sleep 86400")
        self.execute(["tar", "-xf", "-", "--no-same-owner"], data=pack(files))
        return self.verify()

    def verify(self):
        code = """import json, os, socket
print(json.dumps(dict(interfaces=[name for _,name in socket.if_nameindex()],
 socket=os.path.exists('/var/run/docker.sock'), history=os.path.exists('.git'),
 internal=os.path.exists('manifests/grading'), route=socket.socket().connect_ex(('192.0.2.1',443)),
 python=os.sys.version.split()[0])))"""
        info = json.loads(self.execute(["python", "-c", code]).stdout)
        if (info["interfaces"] != ["lo"] or info["socket"] or info["history"] or
                info["internal"] or not info["route"]):
            raise RuntimeError(f"Isolation failed: {info}")
        for key, cmd in [("curl", ["curl", "-fsS", "--max-time", "3", "https://github.com"]),
                         ("pip", ["python", "-m", "pip", "download", "--no-deps", "--no-cache-dir",
                                  "--disable-pip-version-check", "--retries", "0", "--timeout", "3",
                                  "--dest", "/tmp", "iniconfig"])]:
            # Startup can be slow under memory pressure. The inner socket
            # limit stays at three seconds, outside the measured interval.
            result = self.execute(cmd, timeout=120, check=False)
            info[key] = {"exit": result.returncode,
                         "message": (result.stderr or result.stdout).decode(errors="replace")[-300:]}
            if result.returncode == 0:
                raise RuntimeError("Unexpected external access")
        return info

    def command(self, command, seconds):
        if re.search(r"(?i)(?<![\w.])(?:git(?:\.exe)?|gh|hub)(?![\w.])", command):
            return {"exit": 126, "text": "Version-control commands disabled. Use source files and tests."}
        if not command.strip() or len(command) > 30000:
            return {"exit": 2, "text": "Use a nonempty noninteractive shell command."}
        # Do not let untrusted output fill the host memory.
        limit = CONFIG["tool_output_chars"]
        script = """import subprocess,sys,tempfile
with tempfile.TemporaryFile() as out:
    rc=subprocess.call(['/bin/bash','-c',sys.argv[1]], stdout=out, stderr=subprocess.STDOUT)
    out.seek(0)
    sys.stdout.buffer.write(out.read(int(sys.argv[2])+1))
sys.exit(rc)"""
        try:
            result = self.execute(["timeout", str(max(1, int(seconds))), "python", "-c", script,
                                   command, str(limit)], timeout=seconds + 10, check=False)
        except subprocess.TimeoutExpired:
            return {"exit": 124, "text": "Terminal command timed out."}
        raw = result.stdout + result.stderr
        text = raw[:limit].decode(errors="replace")
        if len(raw) > limit:
            text += "\n[output limit reached]"
        return {"exit": result.returncode, "text": text}

    def snapshot(self):
        data = self.execute(["tar", "--exclude=__pycache__", "--exclude=.pytest_cache",
                             "--exclude=.hypothesis", "--exclude=.git", "-cf", "-", "."]).stdout
        files = {}
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            for member in tar:
                if member.isfile():
                    name = member.name.removeprefix("./")
                    if set(PurePosixPath(name).parts) & SKIP or name.endswith((".pyc", ".pyo")):
                        continue
                    files[safe_name(name)] = (tar.extractfile(member).read(), member.mode & 0o777)
        return files


@contextmanager
def isolated(entry, files):
    box = Sandbox(entry)
    try:
        info = box.start(files)
        yield box, info
    finally:
        docker("rm", "-f", box.name, check=False)
