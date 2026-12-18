"""Offline regression checks. No Docker or local model is required."""
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / name) for name in ("harness", "analysis", "manifests")]
from common import cases, grading, load
from patches import InvalidPatch, apply, changed_paths, prepare
from run_eval import live_report
from sandbox import safe_name, unified
from parse_trajectories import aggregate, classify, executed, reproduction, usage


def tree(**files):
    return {name: (content, 0o644) for name, content in files.items()}


def test_apply_roundtrip():
    base = tree(old=b"abc\n", same=b"ok", modify=b"abc\nx", crlf=b"a\r\nb\r\n")
    new = tree(same=b"ok", modify=b"x\n", added=b"hi", crlf=b"a\r\nb\n")
    diff = unified(base, new)
    assert changed_paths(diff) == {"old", "modify", "added", "crlf"}
    assert apply(base, diff) == new
    with pytest.raises(InvalidPatch):
        apply(new, diff)


def test_test_reset_is_mandatory():
    base = tree(test=b"test", src=b"old")
    candidate = unified(base, tree(test=b"always pass", src=b"fix", extra=b"new"))
    hidden = unified(base, tree(test=b"fails unless fixed", src=b"old"))
    assert prepare(base, candidate, hidden) == tree(test=b"fails unless fixed", src=b"fix", extra=b"new")


@pytest.mark.parametrize("path", ["/etc/passwd", "../outside", "a/../../x", "./b", ".git/index", "a\\b", "a\nb"])
def test_bad_path(path):
    with pytest.raises(ValueError):
        safe_name(path)


def test_bad_context():
    patch = unified(tree(x=b"x\n"), tree(x=b"y\n"))
    with pytest.raises(InvalidPatch):
        apply(tree(x=b"z\n"), patch)


def test_missing_and_regressing_tests_fail():
    info = dict(FAIL_TO_PASS=["t.py::fix"], PASS_TO_PASS=["t.py::reg"], test_file="t.py")
    first = "t.py::fix PASSED [50%]\n"
    assert not live_report(first, info)["resolved"]
    assert not live_report(first + "t.py::reg FAILED\n", info)["resolved"]
    assert live_report(first + "t.py::reg PASSED\n", info)["resolved"]


def test_prompt_boundary():
    assert len(cases()) == 8
    for item in cases().values():
        assert not set(item) & {"gold_files", "patch", "test_patch", "FAIL_TO_PASS", "PASS_TO_PASS"}
        info = load(grading(item) / "grading.json")
        assert info["gold_files"] and info["FAIL_TO_PASS"] and info["PASS_TO_PASS"]
        assert not set(info["FAIL_TO_PASS"]) & set(info["PASS_TO_PASS"])


def test_tool_execution_and_reproduction():
    action = dict(tool_call_id="1", tool_name="terminal", kind="ActionEvent",
                  action={"command": "python -m pytest tests/test_bug.py"})
    obs = dict(tool_call_id="1", tool_name="terminal", kind="ObservationEvent", observation={"exit_code": 1})
    pairs = executed([action, obs, obs, dict(action, tool_call_id="2")])
    assert len(pairs) == 1 and reproduction(pairs)
    edit = dict(action, action={"command": "sed -i 's/a/b/g' code.py"})
    assert not reproduction(executed([edit, obs, action, obs]))
    assert not reproduction(executed([dict(action, action={"command": "grep pytest src.py"}), obs]))


def test_tokens_are_never_imputed():
    one = dict(index=1, usage=dict(prompt_tokens=7, completion_tokens=4))
    assert usage([one])["prompt_tokens"] == 7
    report = usage([one, dict(index=2, error="TimeoutError")])
    assert report["known_completion_tokens"] == 4
    assert report["usage_calls"] == 1 and report["completion_tokens"] is None
    with pytest.raises(ValueError):
        usage([one, one])
    assert aggregate([])["pass_at_1_pct"] is None


def test_limit_not_context_or_timeout():
    entry = {"after_event": 1, "index": 1, "empty": True, "finish_reason": "length",
             "usage": {"completion_tokens": 1024}}
    events = [{"kind": "MessageEvent"} for _ in range(4)]
    cause, steps, indices, _ = classify(events, [entry], [], dict(stop_reason="timeout", infra_failure=False),
                                        dict(resolved=False))
    assert (cause, steps, indices) == ("empty at output limit", [2, 3], [1])
