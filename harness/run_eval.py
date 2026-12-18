"""Grade a frozen patch on a new source tree, independently of OpenHands."""
import argparse
from pathlib import Path
import re

from common import RESULTS, cases, digest, grading, image, load, read, save, track
from official import load_grader
from patches import InvalidPatch, apply, changed_paths, prepare
from sandbox import isolated, sources


def command(entry, info, tests):
    if track(entry) == "live":
        return info["test_command"]
    paths = sorted(changed_paths(tests))
    if entry["repo"] == "django/django":
        modules = [name.removeprefix("tests/").removesuffix(".py").replace("/", ".") for name in paths]
        return ["python", "tests/runtests.py", "--verbosity", "2", "--settings=test_sqlite",
                "--parallel", "1", *modules]
    return ["python", "-m", "pytest", "-rA", "-v", "--color=no", *paths]


def live_report(log, info):
    pattern = rf"(?m)^({re.escape(info['test_file'])}::[^\n]+?) (PASSED|FAILED|SKIPPED|XFAIL|ERROR|XPASS)\b"
    outcomes = dict(re.findall(pattern, log))
    status = {}
    for group in ("FAIL_TO_PASS", "PASS_TO_PASS"):
        status[group] = {"success": [], "failure": []}
        for test in info[group]:
            key = "success" if outcomes.get(test) == "PASSED" else "failure"
            status[group][key].append(test)
    return {"resolved": all(not part["failure"] for part in status.values()),
            "tests_status": status, "observed": outcomes}


def benchmark_report(path, entry, info, patch, model):
    get_eval_report = load_grader()
    from swebench.types import TestSpec

    issue = entry["instance_id"]
    spec = TestSpec(instance_id=issue, repo=entry["repo"], version=info["version"],
                    image=image(entry), eval_script_list=[], eval_type="pass_and_fail",
                    log_parser="parse_log_" + entry["repo"].split("/")[1],
                    FAIL_TO_PASS=info["FAIL_TO_PASS"], PASS_TO_PASS=info["PASS_TO_PASS"])
    prediction = {"instance_id": issue, "model_name_or_path": model, "model_patch": patch.decode()}
    if entry["repo"] == "django/django":
        raw = path.read_bytes()
        # Python 3.11+ repeats the method in unittest's parenthesized qualname.
        # Restore the benchmark's identifier spelling without touching outcomes.
        normalized = re.sub(rb"(?m)^(test\w*) \(([\w.]+)\.\1\)(?= \.\.\.|$)", rb"\1 (\2)", raw)
        # Some identifiers in Lite use the method, others use the first docstring
        # line. Preserve the exact status from the same two-line unittest record.
        ids = {test.encode() for key in ("FAIL_TO_PASS", "PASS_TO_PASS") for test in info[key]}

        def unittest_name(match):
            test, doc, status = match.groups()
            if test in ids and doc not in ids:
                return test + status
            return match.group()

        normalized = re.sub(rb"(?m)^(test\w* \([\w.]+\))\n(?!test\w+ \()([^\n]+?)( \.\.\. (?:ok|OK|FAIL|ERROR|skipped[^\n]*))$",
                            unittest_name, normalized)
        if normalized != raw:
            path = path.with_suffix(".ids.log")
            path.write_bytes(normalized)
    return get_eval_report(spec, prediction, path, include_tests_status=True)[issue]


def grade(entry, patch, out, model):
    folder = grading(entry)
    info = load(folder / "grading.json")
    tests = (folder / "tests.patch").read_bytes()
    base = sources(entry)
    report = {"instance_id": entry["instance_id"], "model": model, "resolved": False,
              "patch_sha256": digest(patch), "tests_sha256": digest(tests), "image": image(entry),
              "base_commit": entry["base_commit"], "nonempty": bool(patch.strip())}
    log = out / "test.log"
    try:
        apply(base, patch)
    except (InvalidPatch, ValueError) as exc:
        log.write_text(str(exc), encoding="utf8")
        return dict(report, verdict="patch_failed", applies=False, tests_status={})
    files = prepare(base, patch, tests)
    cmd = command(entry, info, tests)
    with isolated(entry, files) as (box, isolation):
        result = box.execute(["timeout", "-k", "5", "300", "bash", "-c", 'exec "$@" 2>&1',
                              "tests", *cmd], timeout=320, check=False)
    raw = result.stdout + result.stderr
    if track(entry) == "bench":
        load_grader()
        from swebench.harness.constants import START_TEST_OUTPUT, END_TEST_OUTPUT
        raw = START_TEST_OUTPUT.encode() + b"\n" + raw + b"\n" + END_TEST_OUTPUT.encode() + b"\n"
    log.write_bytes(raw)
    if result.returncode in (124, 125, 126, 127, 137) or not result.stdout:
        raise RuntimeError(f"Test infrastructure failed: {result.returncode}. Inspect {log}")
    if track(entry) == "live":
        details = live_report(raw.decode(errors="replace"), info)
    else:
        details = benchmark_report(log, entry, info, patch, model)
    resolved = bool(patch.strip()) and details["resolved"]
    report.update(details)
    report.update(command=cmd, applies=True, resolved=resolved, test_exit=result.returncode,
                  isolation=isolation, verdict="resolved" if resolved else "unresolved")
    return report


def evaluate(entry, path, control=None):
    path.mkdir(exist_ok=True, parents=True)
    if control:
        patch = (grading(entry) / "gold.patch").read_bytes() if control == "gold" else b""
        model = control
    else:
        meta = load(path / "attempt.json")
        patch = (path / "candidate.patch").read_bytes()
        if (meta["instance_id"] != entry["instance_id"] or meta["infra_failure"]
                or meta["base_commit"] != entry["base_commit"] or digest(patch) != meta["patch_sha256"]):
            raise ValueError("Unmatched, incomplete or changed attempt")
        model = meta["tag"]
    target = path / "eval.json"
    if target.exists():
        result = load(target)
        if result["patch_sha256"] != digest(patch):
            raise ValueError("Patch changed since grading")
    else:
        result = grade(entry, patch, path, model)
        if control and (result["resolved"] != (control == "gold") or not result["applies"]):
            raise RuntimeError(f"Control failed. Inspect {path}")
        if control:
            status = result.get("tests_status", {})
            if not status or status["PASS_TO_PASS"]["failure"]:
                raise RuntimeError(f"Control has missing/regressing tests: {path}")
        save(target, result)
    print(entry["instance_id"], model, result["verdict"], flush=True)
    return result


def controls(entry):
    for name in ("empty", "gold"):
        evaluate(entry, RESULTS / "controls" / entry["instance_id"] / name, name)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--attempt", type=Path, help="Attempt directory or its candidate.patch")
    group.add_argument("--controls", choices=["all", "live", "bench", *cases()])
    group.add_argument("--completed", action="store_true")
    args = p.parse_args()
    if args.controls:
        for key, entry in cases().items():
            if args.controls in ("all", key, track(entry)):
                controls(entry)
    else:
        paths = [args.attempt.parent if args.attempt.name == "candidate.patch" else args.attempt] if args.attempt else [
            f.parent for phase in ("baseline", "intervention")
            for f in (RESULTS / phase).glob("*/*/attempt.json") if not load(f)["infra_failure"]]
        for folder in paths:
            entry = cases()[load(folder / "attempt.json")["instance_id"]]
            controls(entry)
            evaluate(entry, folder)
