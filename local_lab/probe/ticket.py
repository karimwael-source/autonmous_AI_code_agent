"""Unscored SDK connectivity lesson. No repository or task input."""
import argparse
import json
from pathlib import Path
import subprocess
import time
from urllib.request import Request, urlopen
import uuid

IMAGE = "python@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016"
FOLDER = Path(__file__).resolve().parent
OLLAMA = "http://127.0.0.1:11434"


def run(model: str, no_think: bool, effort_none: bool):
    with urlopen(OLLAMA + "/api/ps", timeout=10) as response:
        loaded = json.load(response)["models"]
    if any(entry["name"].split(":")[0] != model for entry in loaded):
        raise RuntimeError("Wait for the previous model to expire before switching on this laptop.")
    name = "ticket-" + model + "-" + uuid.uuid4().hex[:6]
    output = FOLDER.parent / "trials" / name
    output.mkdir(parents=True)
    (output / "conditions.json").write_text(json.dumps({
        "model": model, "no_think_prompt": no_think, "wall_limit_seconds": 2100,
        "request_effort_none": effort_none, "already_loaded": bool(loaded),
        "purpose": "unscored ticket exercise"
    }, indent=2), encoding="utf8")
    print(output, flush=True)
    cmd = [
        "docker", "run", "--rm", "-i", "--name", name, "--network", "none",
        "--cap-drop", "ALL", "--read-only", "--user", "65534:65534",
        "--pids-limit", "128", "--security-opt", "no-new-privileges",
        "--tmpfs", "/tmp:rw,nosuid,nodev,size=256m,mode=1777", "--memory", "1250m",
        "--mount", "type=volume,source=sw403_lab_sdk_1731,target=/opt/lab,readonly",
        "--mount", f"type=bind,source={FOLDER / 'worker.py'},target=/worker.py,readonly",
        "-e", "HOME=/tmp", "-e", "LITELLM_LOCAL_MODEL_COST_MAP=True",
        "-e", "DO_NOT_TRACK=1", "-e", "OTEL_SDK_DISABLED=true", "-w", "/tmp",
        IMAGE, "timeout", "2100", "/opt/lab/venv/bin/python", "-Bu", "/worker.py", model,
    ]
    if no_think:
        cmd.append("--no-think")
    if effort_none:
        cmd.append("--effort-none")
    started = time.monotonic()
    with (output / "sdk.log").open("xb") as log, (output / "trace.jsonl").open("x", encoding="utf8") as trace:
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log) as proc:
            count = 0
            for line in proc.stdout:
                if not line.startswith(b"LAB "):
                    log.write(line)
                    continue
                kind, data = json.loads(line[4:])
                if kind == "model_request":
                    count += 1
                    if count > 4 or data.get("model") != model or data.get("stream"):
                        raise RuntimeError("Unexpected request for this exercise")
                    if effort_none and data.get("reasoning_effort") != "none":
                        raise RuntimeError("The SDK did not pass the requested setting.")
                    start = time.monotonic()
                    print("Calling local model", count, flush=True)
                    request = Request(OLLAMA + "/v1/chat/completions", json.dumps(data).encode(),
                                      headers={"Content-Type": "application/json"})
                    try:
                        remaining = 2080 - (start - started)
                        if remaining <= 0:
                            raise TimeoutError("No time left for a response before worker shutdown")
                        with urlopen(request, timeout=min(1000, remaining)) as response:
                            result = json.load(response)
                    except OSError as exc:
                        trace.write(json.dumps(["transport_error", str(exc)]) + "\n")
                        trace.flush()
                        proc.stdin.close()
                        raise
                    kind = "call"
                    data = dict(index=count, usage=result.get("usage"),
                                elapsed=round(time.monotonic()-start,3),
                                parameters={k:data.get(k) for k in ("model","temperature","seed",
                                    "max_tokens","max_completion_tokens","reasoning_effort")})
                    trace.write(json.dumps([kind, data]) + "\n")
                    trace.flush()
                    print(data, flush=True)
                    if proc.poll() is not None:
                        raise RuntimeError("Worker exited before delivery of the response")
                    proc.stdin.write(json.dumps(result).encode() + b"\n")
                    proc.stdin.flush()
                    continue
                elif kind == "event":
                    print(data.get("kind"),flush=True)
                trace.write(json.dumps([kind, data]) + "\n")
                trace.flush()
            code = proc.wait()
            trace.write(json.dumps(["host", {"exit": code, "seconds": round(time.monotonic() - started, 3)}]) + "\n")
            if code != 0:
                raise RuntimeError(f"See {output / 'sdk.log'}")
    print("Inspect the trace for the ticket, tool round trip and final response.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("model", choices=["sw403-a", "sw403-b"])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--no-think", action="store_true", help="Request a short response in the prompt")
    mode.add_argument("--effort-none", action="store_true", help="Set reasoning_effort on the local request")
    args = parser.parse_args()
    if (args.no_think or args.effort_none) and args.model != "sw403-a":
        parser.error("This extra diagnostic is for the 8B tag only.")
    run(args.model, args.no_think, args.effort_none)
