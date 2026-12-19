"""Read-only self-check for a student's own work. Never runs submitted code."""
import argparse
import json
from pathlib import Path
import re

FILES = (
    "README.md", "manifests/sample_benchmark.py", "manifests/assigned_instances.json",
    "manifests/live_repo_manifest.json", "harness/docker-compose.yml",
    "harness/Modelfile.A", "harness/Modelfile.B", "harness/agent_config.json",
    "harness/smoke_test.py", "harness/run_agent.py", "harness/run_eval.py",
    "analysis/parse_trajectories.py", "analysis/metrics.csv",
    "analysis/failure_taxonomy.csv", "report/report.pdf",
)
HIDDEN = {"patch", "test_patch", "gold", "gold_files", "gold_patch", "fail_to_pass",
          "pass_to_pass", "hints_text", "solution", "reference_patch"}


def read_json(path, notes):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        notes.append(f"Cannot read {path.name} ({type(exc).__name__}).")
        return None


def keys(value):
    if isinstance(value, dict):
        for key, child in value.items():
            yield key.lower()
            yield from keys(child)
    if isinstance(value, list):
        for item in value:
            yield from keys(item)


def check_manifest(value, label, notes):
    leaked = set(keys(value)) & HIDDEN
    if leaked:
        notes.append(f"{label} contains grading keys: {sorted(leaked)}.")
    if isinstance(value, dict):
        value = value.get("instances", value.get("issues"))
    if not isinstance(value, list) or len(value) != 4:
        notes.append(f"{label} should contain four entries. Check the schema manually.")
        return set()
    ids = set()
    for n, row in enumerate(value, 1):
        if not isinstance(row, dict):
            notes.append(f"{label} row {n} requires an object.")
            continue
        ident = row.get("instance_id") or row.get("id")
        if not isinstance(ident, str) or not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", ident):
            notes.append(f"{label} row {n} has no safe issue ID.")
        elif ident in ids:
            notes.append(f"{label} row {n} repeats an ID.")
        else:
            ids.add(ident)
        sha = row.get("base_commit") or row.get("base_sha")
        if not isinstance(sha, str) or not re.fullmatch("[0-9a-f]{40}", sha):
            notes.append(f"{label} row {n} needs a full base SHA.")
        prompt = row.get("problem_statement") or row.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip():
            notes.append(f"{label} row {n} has no issue prompt.")
    return ids


def check_evidence(path, notes):
    # A zero-byte candidate is legitimate evidence of a failed attempt.
    if not (path / "candidate.patch").is_file():
        notes.append(f"{path.name} has no candidate.patch.")
    for filename in ("eval.json", "test.log"):
        if not nonempty(path / filename):
            notes.append(f"{path.name} lacks a nonempty {filename}.")
    if not any(nonempty(path / filename) for filename in (
        "trajectory.json", "trajectory.jsonl", "events.json", "events.jsonl"
    )):
        notes.append(f"{path.name} has no recognized event log.")


def nonempty(path):
    return path.is_file() and path.stat().st_size > 0


def folders(path):
    return {p.name: p for p in path.iterdir() if p.is_dir() and not p.is_symlink()} if path.is_dir() else {}


def inspect_project(root):
    notes = []
    for name in FILES:
        if not nonempty(root / name):
            notes.append("Missing or empty " + name)
    for name in ("manifests/grading/live", "manifests/grading/bench", "intervention"):
        if not any(nonempty(p) for p in (root / name).rglob("*") if p.name != ".gitkeep"):
            notes.append("No evidence in " + name)
    ids = set()
    for label in ("assigned_instances", "live_repo_manifest"):
        path = root / "manifests" / (label + ".json")
        if nonempty(path):
            value = read_json(path, notes)
            group = check_manifest(value, label, notes)
            if ids & group:
                notes.append("Issue IDs overlap across tracks.")
            ids.update(group)
    base = folders(root / "results/baseline")
    after = folders(root / "results/intervention")
    if len(base) != 2:
        notes.append(f"Expected two baseline model folders, found {len(base)}.")
    if not after or not set(after) <= set(base):
        notes.append("Intervention needs at least one matching baseline model.")
    for phase, models in (("baseline", base), ("intervention", after)):
        for model, folder in models.items():
            attempts = folders(folder)
            if len(attempts) != 8 or set(attempts) != ids:
                notes.append(f"{phase}/{model} does not match eight unique manifest IDs.")
            for path in attempts.values():
                issues = []
                check_evidence(path, issues)
                notes.extend(f"{phase}/{model}/{msg}" for msg in issues)
    return notes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    options = parser.parse_args()
    if not options.directory.is_dir():
        parser.error("Expected an existing project directory.")
    findings = inspect_project(options.directory)
    for line in findings:
        print("-", line)
    print(f"{len(findings)} review items. Presence checks cannot prove authorship, scores or validity.")
    raise SystemExit(1 if findings else 0)
