"""Run a single immutable OpenHands attempt. Never import grading data."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import queue
import secrets
import subprocess
import sys
import threading
import time
from urllib.request import Request, urlopen
import uuid

from common import H, CONFIG, RESULTS, ROOT, cases, digest, image, load, save
from sandbox import docker, isolated, sources, unified


def append(path, data):
    with path.open("a", encoding="utf8", newline="\n") as stream:
        stream.write(json.dumps(data, ensure_ascii=False) + "\n")


def verify_model(alias):
    selected = CONFIG["models"][alias]
    tag = selected["model"].split("/", 1)[1]
    endpoint = CONFIG["base_url"].removesuffix("/v1")
    with urlopen(endpoint + "/api/tags", timeout=10) as response:
        tags = {m["name"].removesuffix(":latest"): m["digest"] for m in json.load(response)["models"]}
    if tags.get(tag) != selected["digest"]:
        raise RuntimeError("Missing model or digest drift: " + tag)
    req = Request(endpoint + "/api/show", json.dumps({"model": tag}).encode(),
                  headers={"Content-Type": "application/json"})
    with urlopen(req, timeout=20) as response:
        info = json.load(response)
    params = dict(line.split(None, 1) for line in info["parameters"].splitlines() if line.strip())
    if "tools" not in info["capabilities"] or any(
        float(params[k]) != CONFIG[k] for k in ("num_ctx", "seed", "temperature")
    ):
        raise RuntimeError("Wrong model parameters or tool support")
    if CONFIG["thinking"] not in info.get("thinking", {}).get("values", []):
        raise RuntimeError("Unsupported thinking mode")
    return tag


def complete(payload, remaining):
    req = Request(CONFIG["base_url"] + "/chat/completions", json.dumps(payload).encode(),
                  headers={"Content-Type": "application/json"})
    with urlopen(req, timeout=max(1, remaining)) as response:
        return json.load(response)


def run_worker(box, output, job, meta, chat):
    """Multiplex SDK events, LiteLLM requests and isolated shell commands."""
    name = "sw403-worker-" + uuid.uuid4().hex[:12]
    args = ["docker", "compose", "-f", str(H / "docker-compose.yml"), "run", "--rm", "-T",
            "--name", name, "runner"]
    messages = queue.Queue()

    def read_lines(pipe):
        for line in pipe:
            if line.startswith(b"SW403 "):
                messages.put(line[6:])
        messages.put(None)

    def send(obj):
        process.stdin.write(json.dumps(obj).encode() + b"\n")
        process.stdin.flush()

    started = None
    calls = 0
    deadline = time.monotonic() + 120
    finished = False
    last_event = -1
    with (output / "sdk.log").open("xb") as stderr:
        process = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=stderr)
        reader = threading.Thread(target=read_lines, args=(process.stdout,), daemon=True)
        reader.start()
        try:
            send(job)
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Attempt time budget exhausted")
                line = messages.get(timeout=remaining)
                if line is None:
                    if started is None:
                        raise RuntimeError("Unexpected SDK exit. Inspect sdk.log")
                    # The agent under test raised after readiness (e.g. on an empty reply): a scored outcome.
                    meta["stop_reason"] = "error"
                    meta["error"] = "SDK exited during the attempt. Inspect sdk.log"
                    break
                kind, obj = json.loads(line)
                if kind == "ready":
                    started = time.monotonic()
                    deadline = started + job["config"]["timeout_seconds"]
                    meta["started_utc"] = datetime.now(timezone.utc).isoformat()
                elif kind == "event":
                    last_event += 1
                    append(output / "events.jsonl", obj)
                    if obj["kind"] == "MessageEvent" and obj.get("source") == "agent":
                        content = obj.get("llm_message", {}).get("content", [])
                        finished = any(item.get("text", "").strip() for item in content)
                    if obj["kind"] == "ObservationEvent" and obj.get("tool_name") == "finish":
                        finished = not obj["observation"].get("is_error")
                elif kind == "command":
                    send(box.command(obj, min(CONFIG["command_timeout"], remaining)))
                elif kind == "chat":
                    if obj.get("model") != meta["tag"] or obj.get("stream"):
                        raise RuntimeError("Unexpected model or streaming request")
                    for field, expected in (("temperature", CONFIG["temperature"]), ("seed", CONFIG["seed"]),
                                            ("reasoning_effort", "low" if CONFIG["thinking"] else "none")):
                        if obj.get(field) != expected:
                            raise RuntimeError("Unexpected request field " + field)
                    calls += 1
                    call = {"index": calls, "after_event": last_event}
                    append(output / "requests.jsonl", {**call, "payload": obj})
                    begin = time.monotonic()
                    try:
                        response = chat(obj, remaining)
                        call["usage"] = response.get("usage")
                        result = response["choices"][0]
                        call["finish_reason"] = result.get("finish_reason")
                        msg = result["message"]
                        call["empty"] = not (msg.get("content") or "").strip() and not msg.get("tool_calls")
                        append(output / "responses.jsonl", {"index": calls, "response": response})
                    except Exception as exc:
                        call["error"] = type(exc).__name__
                        raise
                    finally:
                        call["elapsed_seconds"] = round(time.monotonic() - begin, 4)
                        append(output / "calls.jsonl", call)
                    send(response)
                elif kind == "stop":
                    meta["sdk_status"] = obj
                    meta["stop_reason"] = "finish" if finished else (
                        "iteration_cap" if calls >= job["config"]["max_iterations"] else "stalled")
                    break
        except (TimeoutError, queue.Empty) as exc:
            if started is None:
                raise RuntimeError("SDK startup timeout") from exc
            meta["stop_reason"] = "timeout"
        finally:
            meta["elapsed_seconds"] = round(time.monotonic() - started, 4) if started else None
            meta["call_count"] = calls
            meta["event_count"] = last_event + 1
            process.stdin.close()
            try:
                process.wait(timeout=7)
            except subprocess.TimeoutExpired:
                docker("rm", "-f", name, check=False, timeout=30)
                process.wait(timeout=30)
            process.stdout.close()


def run(phase, alias, entry, *, smoke=False, chat=None, folder=None):
    issue = entry["instance_id"]
    output = folder or RESULTS / phase / alias / issue
    if output.exists():
        raise FileExistsError(f"Attempt exists: {output}")
    tag = verify_model(alias)
    cfg = dict(CONFIG)
    prompt = entry["problem_statement"]
    if smoke:
        cfg.update(timeout_seconds=2400, max_iterations=4)
        ticket = secrets.token_hex(5)
        files = {"ticket.txt": ((ticket + "\n").encode(), 0o644)}
        prompt = "Read ticket.txt with the terminal using cat ticket.txt and return its value."
    else:
        files = sources(entry)
    meta = {"phase": phase, "model": alias, "tag": tag, "instance_id": issue, "image": image(entry),
            "digest": cfg["models"][alias]["digest"], "base_commit": entry["base_commit"],
            "prompt_sha256": digest(prompt.encode()), "config_sha256": digest((H / "agent_config.json").read_bytes()),
            "modelfile_sha256": digest((H / ("Modelfile." + alias)).read_bytes()),
            "worker_sha256": digest((H / "worker.py").read_bytes()), "smoke": smoke,
            "stop_reason": "error", "infra_failure": True}
    if phase == "intervention":
        baseline = load(RESULTS / "baseline" / alias / issue / "attempt.json")
        for key in ("digest", "image", "prompt_sha256", "config_sha256", "base_commit", "worker_sha256",
                    "modelfile_sha256"):
            if baseline[key] != meta[key]:
                raise ValueError("Unmatched pair: " + key)
        sys.path.insert(0, str(ROOT))
        from intervention.proxy import Middleware
        chat = Middleware(complete, output)
    output.mkdir(parents=True, exist_ok=False)
    if smoke:
        meta["ticket"] = ticket
    save(output / "attempt.json", meta)
    for filename in ("calls.jsonl", "events.jsonl"):
        (output / filename).touch()
    try:
        with isolated(entry, files) as (box, info):
            save(output / "isolation.json", info)
            job = {"model": "openai/" + tag, "config": cfg, "prompt": prompt, "smoke": smoke}
            try:
                run_worker(box, output, job, meta, chat or complete)
            finally:
                patch = unified(files, box.snapshot())
                (output / "candidate.patch").write_bytes(patch)
                meta["patch_sha256"] = digest(patch)
        meta["infra_failure"] = False
    except Exception as exc:
        meta["error"] = str(exc)[:1400]
        raise
    finally:
        save(output / "attempt.json", meta)
    print(issue, alias, meta["stop_reason"], meta["elapsed_seconds"], "seconds", flush=True)
    return output


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=["baseline", "intervention"])
    p.add_argument("model", choices=CONFIG["models"])
    p.add_argument("issue", choices=cases())
    args = p.parse_args()
    run(args.phase, args.model, cases()[args.issue])
