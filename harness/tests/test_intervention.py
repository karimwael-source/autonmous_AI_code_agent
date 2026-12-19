"""Offline checks of the Track B proxy rules. No Docker or local model is required."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from intervention.proxy import Middleware


def reply(content="", tools=None, finish="stop", tokens=10):
    msg = {"role": "assistant", "content": content}
    if tools:
        msg["tool_calls"] = tools
    return {"choices": [{"message": msg, "finish_reason": finish}],
            "usage": {"prompt_tokens": 5, "completion_tokens": tokens, "total_tokens": 5 + tokens}}


def payload(effort="low", cap=1024):
    return {"model": "sw403-a", "messages": [{"role": "user", "content": "issue"}],
            "reasoning_effort": effort, "max_completion_tokens": cap}


def fake(*replies):
    sent = []

    def complete(p, remaining):
        sent.append(json.loads(json.dumps(p)))
        return replies[len(sent) - 1]
    return complete, sent


def log(tmp):
    return [json.loads(line) for line in (tmp / "proxy.jsonl").read_text().splitlines()]


def test_budget_rule_disables_reasoning_without_mutating_request(tmp_path):
    complete, sent = fake(reply(tools=[{"id": "1"}], finish="tool_calls"))
    original = payload()
    Middleware(complete, tmp_path)(original, 100)
    assert sent[0]["reasoning_effort"] == "none" and original["reasoning_effort"] == "low"
    assert log(tmp_path)[0]["fired"] and log(tmp_path)[0]["rules"] == ["budget"]


def test_negative_control_passes_through(tmp_path):
    complete, sent = fake(reply("done"), reply("done"))
    proxy = Middleware(complete, tmp_path)
    proxy(payload(effort="none"), 100)
    proxy(payload(cap=4096), 100)
    assert [s["reasoning_effort"] for s in sent] == ["none", "low"]
    assert [e["fired"] for e in log(tmp_path)] == [False, False]
    assert [e["index"] for e in log(tmp_path)] == [1, 2]


def test_switch_off_forwards_baseline_request(tmp_path):
    complete, sent = fake(reply(finish="length", tokens=1024))
    Middleware(complete, tmp_path, enabled=False)(payload(), 100)
    assert sent == [payload()] and not log(tmp_path)[0]["fired"]


def test_empty_length_reply_gets_one_course_correction(tmp_path):
    complete, sent = fake(reply(finish="length", tokens=1024), reply(tools=[{"id": "1"}], finish="tool_calls"))
    out = Middleware(complete, tmp_path)(payload(), 100)
    assert len(sent) == 2 and sent[1]["messages"][-1]["role"] == "user"
    assert out["usage"]["completion_tokens"] == 1034
    assert log(tmp_path)[0]["rules"] == ["budget", "course_correction"]


def test_error_is_logged_and_raised(tmp_path):
    def complete(p, remaining):
        raise TimeoutError
    try:
        Middleware(complete, tmp_path)(payload(), 1)
    except TimeoutError:
        pass
    entry = log(tmp_path)[0]
    assert entry["error"] == "TimeoutError" and entry["fired"]
