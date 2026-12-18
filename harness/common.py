"""Shared paths, manifests and immutable inputs."""
import hashlib
import json
import os
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
H = ROOT / "harness"
M = ROOT / "manifests"
CACHE = Path(os.environ.get("SW403_CACHE", Path.home() / ".cache" / "sw403"))
RESULTS = ROOT / "results"


def read(file):
    return file.read_text(encoding="utf-8")


def load(path):
    return json.loads(read(path))


def save(path, obj):
    path.write_bytes((json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode())


def digest(data):
    return hashlib.sha256(data).hexdigest()


CONFIG = load(H / "agent_config.json")


def cases():
    live = load(M / "live_repo_manifest.json")["issues"]
    bench = load(M / "assigned_instances.json")
    out = {item["instance_id"]: item for item in live + bench}
    if len(live) != 4 or len(bench) != 4 or len(out) != 8:
        raise ValueError("Expected eight distinct issues, four per track")
    return out


def track(entry):
    return "live" if entry["repo"] == "pytest-dev/pytest" else "bench"


def grading(entry):
    return M / "grading" / track(entry) / entry["instance_id"]


def image(entry):
    if track(entry) == "live":
        return CONFIG["python_image"]
    return CONFIG["images"][entry["instance_id"]]


def archive(entry):
    sha = entry["base_commit"]
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / (sha + ".tar.gz")
    if not path.exists():
        url = f"https://codeload.github.com/{entry['repo']}/tar.gz/{sha}"
        with urlopen(url, timeout=180) as response:
            data = response.read()
        if not data.startswith(b"\x1f\x8b"):
            raise ValueError("Expected a gzip archive")
        path.write_bytes(data)
    expected = load(M / "archive_hashes.json")[entry["instance_id"]]
    if digest(path.read_bytes()) != expected:
        raise ValueError(f"Source checksum mismatch for {sha}")
    return path
