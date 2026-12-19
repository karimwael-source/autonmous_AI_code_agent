"""Audit input controls, raw artifacts, and actual pair identity independently of table formatting."""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "harness"))
from common import CONFIG, H, RESULTS, cases, digest, grading, load
from parse_trajectories import rebuild, records


def require(condition, msg):
    if not condition:
        raise ValueError(msg)


def audit_control(entry, control):
    path = RESULTS / "controls" / entry["instance_id"] / control
    report = load(path / "eval.json")
    info = load(grading(entry) / "grading.json")
    require(report["resolved"] == (control == "gold"), f"Wrong verdict for {path}")
    require(report["nonempty"] == (control == "gold") and report["applies"], f"Patch mismatch at {path}")
    for key in ("PASS_TO_PASS", "FAIL_TO_PASS"):
        expected = "failure" if key == "FAIL_TO_PASS" and control == "empty" else "success"
        require(set(report["tests_status"][key][expected]) == set(info[key]), f"Wrong {key} for {path}")
    require((path / "test.log").stat().st_size, f"Missing control log {path}")


def audit_attempt(entry, folder):
    meta = load(folder / "attempt.json")
    grade = load(folder / "eval.json")
    require(meta["digest"] == CONFIG["models"][meta["model"]]["digest"], "Model digest mismatch")
    for key, name in [("worker", "worker.py"), ("config", "agent_config.json"),
                      ("modelfile", "Modelfile." + meta["model"])]:
        require(meta[key + "_sha256"] == digest((H / name).read_bytes()), "Input drift: " + name)
    require(grade["tests_sha256"] == digest((grading(entry) / "tests.patch").read_bytes()), "Test drift")
    require(grade["base_commit"] == meta["base_commit"] and grade["image"] == meta["image"], "Environment mismatch")
    require((folder / "test.log").stat().st_size > 0, "Missing grader output")
    info = load(folder / "isolation.json")
    require(info["interfaces"] == ["lo"] and info["route"] != 0 and
            not any(info[key] for key in ("socket", "history", "internal")), "Failed isolation audit")
    events = records(folder / "events.jsonl")
    inputs = [e for e in events if e["source"] == "user"]
    require(len(inputs) == 1 and inputs[0]["llm_message"]["content"][0]["text"] == entry["problem_statement"],
            "Prompt changed")
    calls = records(folder / "calls.jsonl")
    for call, req in zip(calls, records(folder / "requests.jsonl"), strict=True):
        payload = req["payload"]
        require(0 <= call["after_event"] == req["after_event"] < len(events), "Unlinked request")
        require(payload["temperature"] == CONFIG["temperature"] and payload["seed"] == CONFIG["seed"]
                and payload["model"] == meta["tag"] and payload["max_completion_tokens"] == CONFIG["max_output_tokens"]
                and payload["reasoning_effort"] == ("low" if CONFIG["thinking"] else "none"), "Request drift")
    if meta["phase"] == "intervention":
        log = records(folder / "proxy.jsonl")
        require([item["index"] for item in log] == [c["index"] for c in calls], "Unlogged proxy request")
    print("Checked", folder.relative_to(ROOT))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--partial", action="store_true")
    args = parser.parse_args()
    rebuild(not args.partial)
    for issue, entry in cases().items():
        for control in ["empty", "gold"]:
            if not args.partial or (RESULTS / "controls" / issue / control / "eval.json").exists():
                audit_control(entry, control)
        for phase in ["baseline", "intervention"]:
            for report in (RESULTS / phase).glob(f"*/{issue}/eval.json"):
                audit_attempt(entry, report.parent)
    print("Evidence audit passed", "(partial)" if args.partial else "(full)")
