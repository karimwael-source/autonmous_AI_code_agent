"""Track B middleware: keep hidden reasoning from consuming the whole output limit.

Part 2 found one failure in all 16 baseline attempts (analysis/reviews.csv): the
first request stopped at the 1,024-token limit with reasoning only, no visible
text and no tool call, and the deadline expired before any terminal action.

Rule 1 (budget): a request that asks for reasoning under that limit is forwarded
with reasoning disabled (Ollama think=false via reasoning_effort "none").
Rule 2 (course correction): if a reply still ends empty at the length limit, the
same request is sent once more with a short instruction to call a tool.
Every other request and reply passes through unchanged. Each request gets one
line in proxy.jsonl with what was forwarded and what came back.

Used in-process by harness/run_agent.py for the intervention phase, or standalone:
    python intervention/proxy.py --listen 127.0.0.1:11435 --upstream http://127.0.0.1:11434/v1
"""
import argparse
import copy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import time
from urllib.request import Request, urlopen

LIMIT = 1024  # output limit at which every baseline request ended empty
NUDGE = ("Your previous reply was empty because it reached the output limit. "
         "Reply now with exactly one terminal tool call.")


def needs_budget(payload):
    effort = payload.get("reasoning_effort")
    cap = payload.get("max_completion_tokens") or payload.get("max_tokens")
    return effort not in (None, "none") and cap is not None and cap <= LIMIT


def empty_at_limit(response):
    choice = response["choices"][0]
    msg = choice["message"]
    return (choice.get("finish_reason") == "length" and not (msg.get("content") or "").strip()
            and not msg.get("tool_calls"))


def add_usage(first, second):
    if not (first and second):
        return None
    return {k: first[k] + second[k] for k in ("prompt_tokens", "completion_tokens", "total_tokens")
            if isinstance(first.get(k), int) and isinstance(second.get(k), int)}


class Middleware:
    """Callable with the bridge signature chat(payload, remaining_seconds) -> response."""

    def __init__(self, complete, output, enabled=True):
        self.complete, self.log, self.enabled, self.index = complete, Path(output) / "proxy.jsonl", enabled, 0

    def __call__(self, payload, remaining):
        self.index += 1
        start = time.monotonic()
        entry = {"index": self.index, "fired": False, "rules": [], "upstream": []}
        sent = payload
        try:
            if self.enabled and needs_budget(payload):
                sent = dict(payload, reasoning_effort="none")
                entry["rules"].append("budget")
            response = self._send(sent, remaining, entry)
            left = remaining - (time.monotonic() - start)
            if self.enabled and empty_at_limit(response) and left > 1:
                retry = copy.deepcopy(sent)
                retry["messages"].append({"role": "user", "content": NUDGE})
                entry["rules"].append("course_correction")
                first_usage = response.get("usage")
                response = self._send(retry, left, entry)
                # The SDK sees one reply, so it carries the tokens of both upstream calls.
                response["usage"] = add_usage(first_usage, response.get("usage"))
            entry["fired"] = bool(entry["rules"])
            return response
        except Exception as exc:
            entry["fired"] = bool(entry["rules"])
            entry["error"] = type(exc).__name__
            raise
        finally:
            entry["elapsed_seconds"] = round(time.monotonic() - start, 4)
            with self.log.open("a", encoding="utf8", newline="\n") as stream:
                stream.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def _send(self, payload, remaining, entry):
        record = {"reasoning_effort": payload.get("reasoning_effort"), "messages": len(payload.get("messages", []))}
        entry["upstream"].append(record)
        response = self.complete(payload, remaining)
        choice = response["choices"][0]
        record.update(finish_reason=choice.get("finish_reason"), usage=response.get("usage"),
                      tool_calls=len(choice["message"].get("tool_calls") or []))
        return response


def serve(listen, upstream, log_dir):
    """Standalone OpenAI-compatible HTTP proxy in front of an Ollama /v1 endpoint."""
    def complete(payload, remaining):
        req = Request(upstream + "/chat/completions", json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json"})
        with urlopen(req, timeout=max(1, remaining)) as response:
            return json.load(response)

    middleware = Middleware(complete, log_dir)

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            if self.path.rstrip("/") not in ("/v1/chat/completions", "/chat/completions"):
                self.send_error(404)
                return
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if payload.get("stream"):
                self.send_error(400, "Streaming is not supported")
                return
            try:
                raw = json.dumps(middleware(payload, 3600)).encode()
            except Exception as exc:
                self.send_error(502, type(exc).__name__)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    host, port = listen.rsplit(":", 1)
    ThreadingHTTPServer((host, int(port)), Handler).serve_forever()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--listen", default="127.0.0.1:11435")
    p.add_argument("--upstream", default="http://127.0.0.1:11434/v1")
    p.add_argument("--log-dir", default=".")
    args = p.parse_args()
    serve(args.listen, args.upstream.rstrip("/"), args.log_dir)
