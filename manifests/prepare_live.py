"""Build solver prompts and separate, verified grading data from two repeated checks."""
import argparse
import difflib
import hashlib
import json
from pathlib import Path
import re
import tarfile
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
REPO = "pytest-dev/pytest"
CASES = {15607: 15605, 15476: 9582, 15033: 9924, 14284: 14189}


def api(path):
    with urlopen(f"https://api.github.com/repos/{REPO}/{path}", timeout=40) as response:
        return json.load(response)


def write(path, data):
    path.write_bytes((json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode())


def read_results(folder, name, test_file):
    runs = []
    for n in (1, 2):
        text = (folder / f"{name}-{n}.txt").read_text(encoding="utf-8")
        pattern = rf"(?m)^({re.escape(test_file)}::[^\n]+?) (PASSED|FAILED|SKIPPED|XFAIL|ERROR|XPASS)\b"
        outcomes = dict(re.findall(pattern, text))
        count = re.search(r"collected (\d+) items?", text)
        if not count or len(outcomes) != int(count[1]):
            raise ValueError(f"Incomplete collection at {folder}")
        runs.append(outcomes)
    return {key: status for key, status in runs[0].items() if runs[1].get(key) == status}


def patch(before, after, path):
    if before == after:
        raise ValueError(f"Expected a change in {path}")
    lines = difflib.unified_diff(before.decode().splitlines(True), after.decode().splitlines(True),
                                 fromfile="a/" + path, tofile="b/" + path)
    return "diff --git a/{0} b/{0}\n".format(path) + "".join(lines)


def prepare(pr, issue, source, out):
    record = api(f"pulls/{pr}")
    bug = api(f"issues/{issue}")
    merged = api("commits/" + record["merge_commit_sha"])
    if not record["merged"] or not re.search(fr"(?:#|issues/){issue}\b", record["body"]):
        raise ValueError(f"PR {pr} does not reference issue {issue}")
    if not "2026-06-18" <= record["merged_at"][:10] <= "2026-12-18":
        raise ValueError("Outside the frozen six-month collection window")
    base = merged["parents"][0]["sha"]
    fixed = record["merge_commit_sha"]
    code, = [f["filename"] for f in merged["files"] if f["filename"].startswith("src/")]
    test, = [f["filename"] for f in merged["files"] if f["filename"].startswith("testing/")]
    if len(merged["parents"]) == 2:
        if merged["parents"][1]["sha"] != record["head"]["sha"]:
            raise ValueError("Unexpected merge head")
    else:
        files = api(f"pulls/{pr}/files")
        for path in (code, test):
            blobs = [next(f["sha"] for f in group if f["filename"] == path)
                     for group in (files, merged["files"])]
            if blobs[0] != blobs[1]:
                raise ValueError("Single-parent merge differs from final PR file")
    ident = f"pytest-{issue}"
    folder = out / "grading/live" / ident
    folder.mkdir(parents=True, exist_ok=True)
    original = read_results(source / "original_tests", "before", test)
    before = read_results(source / "with_deps", "before", test)
    after = read_results(source / "with_deps", "after", test)
    changed = sorted(k for k in before if before[k] == "FAILED" and after.get(k) == "PASSED")
    stable = sorted(k for k in original if original[k] == before.get(k) == after.get(k) == "PASSED")
    if not changed or not stable:
        raise ValueError("Need reproducible failures and passing controls")
    with tarfile.open(source / "before.tar.gz") as old, tarfile.open(source / "after.tar.gz") as new:
        for path, name in [(code, "gold.patch"), (test, "tests.patch")]:
            a = old.extractfile(f"pytest-{base}/{path}").read()
            b = new.extractfile(f"pytest-{fixed}/{path}").read()
            (folder / name).write_bytes(patch(a, b, path).encode())
    info = {"gold_files": [code], "test_file": test, "FAIL_TO_PASS": changed,
            "PASS_TO_PASS": stable, "merged_sha": fixed, "test_command": ["python", "-m", "pytest", "-v", "-ra",
             "--tb=short", "--color=no", test], "parent_count": len(merged["parents"])}
    write(folder / "grading.json", info)
    print(ident, len(changed), len(stable), flush=True)
    return {"instance_id": ident, "repo": REPO, "repo_url": f"https://github.com/{REPO}",
            "pr_url": record["html_url"], "issue_url": bug["html_url"], "merged_at": record["merged_at"],
            "problem_statement": bug["title"] + "\n\n" + (bug["body"] or ""), "base_commit": base}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--screening", type=Path, required=True)
    p.add_argument("--fetch", action="store_true", help="Fetch missing public source tarballs by pinned revision")
    p.add_argument("--out", type=Path, default=ROOT)
    args = p.parse_args()
    for line in (args.screening / "SHA256SUMS").read_text().splitlines():
        digest, filename = line.split("  ", 1)
        path = args.screening / filename
        if args.fetch and not path.exists() and filename.endswith(".tar.gz"):
            pr = int(filename.split("/")[0])
            issue = f"pytest-{CASES[pr]}"
            if path.name == "before.tar.gz":
                live = json.loads((ROOT / "live_repo_manifest.json").read_text(encoding="utf8"))
                sha = next(x["base_commit"] for x in live["issues"] if x["instance_id"] == issue)
            else:
                sha = json.loads((ROOT / "grading/live" / issue / "grading.json").read_text())["merged_sha"]
            with urlopen(f"https://codeload.github.com/{REPO}/tar.gz/{sha}", timeout=240) as response:
                data = response.read()
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(f"Wrong source archive for {filename}")
            path.write_bytes(data)
        if hashlib.sha256((args.screening / filename).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Input modified: {filename}")
    entries = [prepare(pr, issue, args.screening / str(pr), args.out) for pr, issue in CASES.items()]
    write(args.out / "live_repo_manifest.json",
          {"claim_status": "unconfirmed", "collected_on": "2026-12-18", "issues": entries})
