"""Inspect a single local ticket lesson. Does not score software repairs."""
import argparse
import json
from pathlib import Path


def check(file):
    records = [json.loads(line) for line in file.read_text(encoding="utf8").splitlines()]
    tickets = [value for key, value in records if key == "local_ticket"]
    if len(tickets) != 1:
        raise ValueError("Missing or ambiguous challenge")
    ticket = tickets[0]
    calls = []
    action = observation = answer = None
    finish_id = None
    decorated = None
    elapsed = None
    for number, (key, value) in enumerate(records, 1):
        if key == "elapsed_seconds":
            elapsed = value
        if key == "call":
            usage = value.get("usage") or {}
            calls.append(usage)
            print("Line", number, "call", value["index"], value["elapsed"], "seconds", usage)
        if key != "event":
            continue
        kind = value.get("kind")
        if kind == "MessageEvent" and value.get("source") == "user" and ticket in str(value):
            raise ValueError("The prompt contains the answer")
        if kind == "ActionEvent" and value.get("tool_name") == "terminal":
            if action or not value.get("tool_call_id") or value["action"]["command"].strip() != "cat ticket.txt":
                raise ValueError("Unexpected terminal command or repeated read")
            action = value["tool_call_id"]
            print("Line", number, "ticket read", action)
        if kind == "ObservationEvent" and action and value.get("tool_call_id") == action:
            result = value["observation"]
            if result.get("is_error") or result.get("exit_code") != 0 or ticket not in str(result["content"]):
                raise ValueError("Failed or incorrect read")
            observation = number
            print("Line", number, "verified matching observation")
        if kind == "ObservationEvent" and finish_id and value.get("tool_call_id") == finish_id:
            if not value["observation"].get("is_error"):
                print("Line", number, "finish accepted")
                finish_id = None
        if observation and value.get("source") == "agent":
            if kind == "MessageEvent":
                parts = value["llm_message"]["content"]
                text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
            elif kind == "ActionEvent" and value.get("tool_name") == "finish":
                text = value["action"].get("message", "")
                finish_id = value.get("tool_call_id")
                if not finish_id:
                    raise ValueError("Missing finish call ID")
            else:
                continue
            if text.strip() == ticket:
                answer = number
                print("Line", number, "exact ticket returned")
            elif ticket in text:
                decorated = number
    if decorated and not answer:
        raise ValueError(f"Line {decorated} contains the ticket with extra text. Exact output check failed.")
    if not answer or finish_id or not calls or elapsed is None:
        raise ValueError("Incomplete ticket lesson. Inspect sdk.log and the last event.")
    for usage in calls:
        if not (0 < usage.get("prompt_tokens", 0) < 16384 and usage.get("completion_tokens", 0) > 0):
            raise ValueError("Missing token accounting or prompt reached the window")
    print("Checked", len(calls), "local calls in", elapsed, "seconds")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    args = parser.parse_args()
    try:
        check(args.trace)
    except ValueError as error:
        parser.exit(1, str(error) + "\n")
