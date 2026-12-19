"""Rebuild every metric from immutable runs. No smoke tests or grader controls are scored."""
import argparse
from collections import Counter
import csv
import io
import json
from pathlib import Path
import re
from statistics import mean
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "harness"))
from common import CONFIG, RESULTS, ROOT, cases, digest, grading, load, read, save, track
from patches import changed_paths

MATCH = ("instance_id", "base_commit", "digest", "prompt_sha256", "worker_sha256",
         "image", "modelfile_sha256", "config_sha256")
EDIT = re.compile(r"\bsed\s+-\w*i|\b(?:tee|touch|rm|mv|cp|patch|truncate)\s|\bwrite_(?:text|bytes)\("
                  r"|\.write\(|open\([^\n]*?,\s*['\"](?:w|a)|(?<![2&])>{1,2}\s*[\w./]")
RUN = re.compile(r"\b(?:pytest|unittest|runtests\.py|tox)\b|\bpython[0-9.]* +(?:-c |[-<]|[\w./]+\.py\b)")
TAX_FIELDS = ["phase", "model", "issue", "cause", "event_indices", "call_indices",
              "log_path", "evidence", "review_status"]


def records(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in read(path).splitlines() if line.strip()]


def write_csv(path, rows, fields=None):
    data = io.StringIO(newline="")
    writer = csv.DictWriter(data, fieldnames=fields or list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    path.write_bytes(data.getvalue().encode())


def executed(events):
    """Count an execution only once, when a matching observation exists."""
    actions = {}
    pairs = []
    for i, e in enumerate(events):
        cid = e.get("tool_call_id")
        if e["kind"] == "ActionEvent" and cid:
            if cid in actions:
                raise ValueError(f"Repeated pending action {cid}")
            actions[cid] = (i, e)
        if e["kind"] == "ObservationEvent" and cid in actions:
            start, action = actions.pop(cid)
            if action["tool_name"] != e["tool_name"]:
                raise ValueError(f"Action and observation disagree at {i}")
            pairs.append((start, i, action, e["observation"]))
    return pairs


def reproduction(pairs):
    for _, _, action, _ in pairs:
        cmd = action["action"].get("command", "")
        if EDIT.search(cmd):
            break
        if RUN.search(cmd) and not re.match(r"\s*(?:cat|sed|grep|head|tail|ls|find|echo)\b", cmd):
            return True
    return False


def usage(calls):
    if [c["index"] for c in calls] != list(range(1, len(calls) + 1)):
        raise ValueError("Missing or duplicated request index")
    known = [c["usage"] for c in calls if all(isinstance((c.get("usage") or {}).get(k), int)
             for k in ("prompt_tokens", "completion_tokens"))]
    result = {"calls": len(calls), "usage_calls": len(known)}
    for field in ("prompt_tokens", "completion_tokens"):
        result["known_" + field] = sum(u[field] for u in known)
        result[field] = result["known_" + field] if len(known) == len(calls) and calls else None
    return result


def classify(events, calls, pairs, meta, verdict):
    """Use observable failures. Avoid attributing unobserved reasoning or missing calls."""
    if meta["infra_failure"] or verdict.get("infra_failure"):
        return "environment error", [], [], "Infrastructure failure flag. Inspect attempt, SDK and test logs."
    if verdict["resolved"] and meta["stop_reason"] == "finish":
        return "resolved", [], [], "Required tests passed."
    for c in calls:
        if c.get("empty") and c.get("finish_reason") == "length":
            step = c["after_event"] + 1
            indices = [i for i in [step, step + 1] if i < len(events) and events[i]["kind"] == "MessageEvent"]
            tokens = (c.get("usage") or {}).get("completion_tokens", "unknown")
            return ("empty at output limit", indices, [c["index"]],
                    f"Length stop after {tokens} completion tokens without visible text or tool call. "
                    f"Run ended by {meta['stop_reason']}.")
    for i, event in enumerate(events):
        if event["kind"] in ("AgentErrorEvent", "ConversationErrorEvent"):
            msg = str(event.get("error", event.get("message", "")))
            if re.search(r"(?:json|tool.*(?:invalid|malformed)|validation error)", msg, re.I):
                return "malformed tool call", [i], [], msg[:170]
            if re.search(r"context.*(?:limit|exceed|truncat)", msg, re.I):
                return "context truncation", [i], [], msg[:170]
    shell = [pair for pair in pairs if pair[2]["tool_name"] == "terminal"]
    if not shell and meta["stop_reason"] == "timeout" and calls:
        last = calls[-1]
        return ("timeout before first terminal action", [last["after_event"]], [last["index"]],
                f"No completed terminal action. Last request ran for {last['elapsed_seconds']:.1f} s. "
                "The event index identifies its input boundary.")
    for start, end, action, obs in shell:
        content = " ".join(t.get("text", "") for t in obs.get("content", []))
        if re.search("ModuleNotFoundError|command not found|Permission denied", content):
            return "environment error", [start, end], [], "Terminal reported missing dependency, command or access."
        if re.search("AttributeError: .* has no attribute|NameError: name .* is not defined", content):
            return "unresolved symbol", [start, end], [], "Symbol lookup failed. Check source and reproduction."
    commands = [x[2]["action"]["command"] for x in shell]
    for cmd, n in Counter(commands).items():
        if n >= 3 and (EDIT.search(cmd) or RUN.search(cmd)):
            return ("edit/test loop", [x[0] for x in shell if x[2]["action"]["command"] == cmd], [],
                    f"Same edit or test command executed {n} times.")
    last_step = [len(events) - 1] if events else []
    if meta["stop_reason"] in ("finish", "stalled") and not verdict.get("nonempty"):
        return "early give-up", last_step, [], "Stopped without a source change."
    if meta["stop_reason"] == "timeout":
        return ("timeout after action", last_step, [calls[-1]["index"]] if calls else [],
                f"{len(shell)} terminal actions completed before timeout. Grader returned {verdict['verdict']}.")
    return "other", last_step, [], f"Stop reason {meta['stop_reason']}. Grader returned {verdict['verdict']}."


def parse(folder, entry):
    meta = load(folder / "attempt.json")
    verdict = load(folder / "eval.json")
    events = records(folder / "events.jsonl")
    calls = records(folder / "calls.jsonl")
    requests = records(folder / "requests.jsonl")
    responses = records(folder / "responses.jsonl")
    patch = (folder / "candidate.patch").read_bytes()
    issue = entry["instance_id"]
    if (meta["instance_id"] != issue or meta["base_commit"] != entry["base_commit"] or
            meta["prompt_sha256"] != digest(entry["problem_statement"].encode()) or
            verdict["instance_id"] != issue or meta["smoke"] or
            not (digest(patch) == meta["patch_sha256"] == verdict["patch_sha256"])):
        raise ValueError(f"Evidence mismatch: {folder}")
    if (len(events) != meta["event_count"] or len(calls) != meta["call_count"]
            or [r["index"] for r in requests] != [c["index"] for c in calls]
            or [r["index"] for r in responses] != [c["index"] for c in calls if not c.get("error")]):
        raise ValueError(f"Incomplete evidence: {folder}")
    for r in responses:
        c = calls[r["index"] - 1]
        if c.get("usage") != r["response"].get("usage"):
            raise ValueError("Usage disagrees with raw response")
    pairs = executed(events)
    shell = [p for p in pairs if p[2]["tool_name"] == "terminal"]
    gold = set(load(grading(entry) / "grading.json")["gold_files"])
    edited = changed_paths(patch) if verdict["applies"] else set()
    fires = [e for e in records(folder / "proxy.jsonl") if e["fired"]]
    cause, indices, call_ids, note = classify(events, calls, pairs, meta, verdict)
    key = {"phase": meta["phase"], "model": meta["model"], "issue": issue}
    row = dict(key, track=track(entry), verdict=verdict["verdict"], resolved=int(verdict["resolved"]),
               stop=meta["stop_reason"], seconds=meta["elapsed_seconds"], events=len(events),
               steps=len(pairs), terminal_steps=len(shell), **usage(calls),
               nonempty=int(bool(patch.strip())), applies=int(verdict["applies"]),
               localized=len(gold & edited) / len(gold), reproduction=int(reproduction(pairs)),
               infra=int(bool(meta["infra_failure"] or verdict.get("infra_failure"))),
               cause=cause, fires=len(fires), digest=meta["digest"])
    taxonomy = dict(key, cause=cause, event_indices=" ".join(map(str, indices)),
                    call_indices=" ".join(map(str, call_ids)), log_path=(folder / "events.jsonl").relative_to(ROOT).as_posix(),
                    evidence=note, review_status="pending")
    return row, taxonomy


def aggregate(rows):
    valid = [r for r in rows if not r["infra"]]
    normal = [r for r in valid if r["stop"] == "finish"]
    counts = Counter(r["stop"] for r in valid)
    summary = {"n": len(rows), "infra": len(rows) - len(valid), "resolved": sum(r["resolved"] for r in valid),
               "pass_at_1_pct": 100 * mean(r["resolved"] for r in valid) if len(valid) == 8 else None,
               "normal": len(normal), "steps_to_finish": mean(r["steps"] for r in normal) if normal else None,
               "mean_seconds": mean(r["seconds"] for r in valid) if valid else None}
    for key in ("timeout", "iteration_cap", "error", "stalled"):
        summary[key] = counts[key]
    for key in ("calls", "usage_calls", "known_prompt_tokens", "known_completion_tokens", "nonempty",
                "applies", "reproduction", "terminal_steps", "fires"):
        summary[key] = sum(r[key] for r in valid)
    for key in ("prompt_tokens", "completion_tokens"):
        summary[key] = sum(r[key] for r in valid) if valid and all(r[key] is not None for r in valid) else None
    summary["mean_localization"] = mean(r["localized"] for r in valid) if valid else None
    summary["causes"] = dict(Counter(r["cause"] for r in valid))
    return summary


def rebuild(require_complete=False):
    selection_path = ROOT / "intervention/selection.json"
    selection = load(selection_path) if selection_path.is_file() else None
    groups = [("baseline", alias) for alias in CONFIG["models"]]
    if selection:
        groups.append(("intervention", selection["model"]))
    rows, taxonomy, missing, summary = [], [], [], {}
    reviews = HERE / "reviews.csv"
    overrides = {}
    if reviews.exists():
        for r in csv.DictReader(read(reviews).splitlines()):
            overrides[(r["phase"], r["model"], r["issue"])] = r
    for phase, alias in groups:
        current = []
        for issue, entry in cases().items():
            path = RESULTS / phase / alias / issue
            if not (path / "eval.json").exists():
                missing.append(f"{phase}/{alias}/{issue}")
                continue
            row, evidence = parse(path, entry)
            if row["model"] != alias or row["phase"] != phase:
                raise ValueError("Unexpected phase or model")
            if phase == "intervention":
                before = RESULTS / "baseline" / alias / issue
                a, b = (load(f / "attempt.json") for f in [before, path])
                if any(a[k] != b[k] for k in MATCH) or load(before / "eval.json")["tests_sha256"] != load(path / "eval.json")["tests_sha256"]:
                    raise ValueError(f"Invalid match for {issue}")
            review = overrides.get((phase, alias, issue))
            if review:
                for k in ("cause", "event_indices", "call_indices", "evidence", "review_status"):
                    if review.get(k):
                        evidence[k] = review[k]
                row["cause"] = evidence["cause"]
            rows.append(row)
            current.append(row)
            taxonomy.append(evidence)
        summary[phase + "_" + alias] = aggregate(current)
    if rows:
        write_csv(HERE / "metrics.csv", rows)
        write_csv(HERE / "failure_taxonomy.csv", taxonomy, TAX_FIELDS)
    if selection:
        alias, target = selection["model"], selection["cause"]
        before, after = (summary[p + "_" + alias] for p in ("baseline", "intervention"))
        for group in [before, after]:
            group["targeted_failures"] = group["causes"].get(target, 0)
        paired = before["n"] == after["n"] == 8 and not (before["infra"] or after["infra"])
        delta = []
        for key in before:
            if key == "causes":
                continue
            a, b = before[key], after[key]
            delta.append(dict(metric=key, before=a, after=b, delta=b - a if paired and None not in (a, b) else None))
        write_csv(HERE / "ablation.csv", delta)
    save(HERE / "summary.json", {"groups": summary, "missing": missing})
    print("Graded:", len(rows), "Missing in scheduled phases:", len(missing))
    if require_complete and (missing or not selection or any(r["infra"] for r in rows)):
        raise SystemExit("Incomplete study. Consult analysis/summary.json")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-complete", action="store_true")
    rebuild(parser.parse_args().require_complete)
