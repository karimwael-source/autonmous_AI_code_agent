"""Unscored tool round-trip and usage audit. Keep smoke data out of the metrics."""
import argparse
import json
from pathlib import Path
import uuid

from common import CONFIG, RESULTS, cases, load, read
from run_agent import run


def audit(folder):
    def rows(name):
        return [json.loads(line) for line in read(folder / name).splitlines()]

    if (folder / "trace.jsonl").exists():
        records = rows("trace.jsonl")
        ticket = dict(records)["local_ticket"]
        events = [v for k, v in records if k == "event"]
        calls = [v for k, v in records if k == "call"]
    else:
        ticket = load(folder / "attempt.json")["ticket"]
        events, calls = rows("events.jsonl"), rows("calls.jsonl")
    actions = {e["tool_call_id"]: i for i, e in enumerate(events) if e["kind"] == "ActionEvent"
               and "ticket.txt" in e["action"].get("command", "")}
    matched = [i for i, e in enumerate(events) if e["kind"] == "ObservationEvent"
               and actions.get(e["tool_call_id"], len(events)) < i
               and e["observation"].get("exit_code") == 0 and ticket in str(e["observation"]["content"])]
    final = [i for i, e in enumerate(events) if e["source"] == "agent"
             and (e.get("tool_name") == "finish" or e["kind"] == "MessageEvent")
             and ticket in str(e.get("action", e.get("llm_message", {})))]
    valid = calls and all(0 < c["usage"]["prompt_tokens"] < CONFIG["num_ctx"]
                          and c["usage"]["completion_tokens"] > 0 for c in calls)
    if not (matched and final and matched[0] < final[-1] and valid):
        raise ValueError(f"Failed smoke audit: {folder}")
    print(folder, "terminal observation", matched[0], "answer", final[-1], "calls", len(calls))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    option = parser.add_mutually_exclusive_group(required=True)
    option.add_argument("--model", choices=CONFIG["models"])
    option.add_argument("--audit", type=Path)
    args = parser.parse_args()
    target = args.audit or run("smoke", args.model, cases()["pytest-15605"], smoke=True,
                               folder=RESULTS / "smoke" / args.model / uuid.uuid4().hex[:12])
    audit(target)
