"""A disposable ticket-reading exercise inside an offline Python container."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import secrets
import sys
import threading
import time

from openhands.sdk import Agent, Conversation, LLM, Tool
from openhands.tools.terminal import TerminalTool


def send(kind, value):
    print("LAB " + json.dumps([kind, value]), flush=True)


class LocalPipe(BaseHTTPRequestHandler):
    """Only transport the local exercise through stdin/stdout. No network route."""

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            self.send_error(404)
            return
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        send("model_request", payload)
        reply = sys.stdin.buffer.readline()
        if not reply:
            self.send_error(502)
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(reply)))
        self.end_headers()
        self.wfile.write(reply)


def record(event):
    send("event", event.model_dump(mode="json", exclude_none=True))


def main():
    folder = Path("/tmp/exercise")
    folder.mkdir()
    ticket = secrets.token_hex(5)
    (folder / "ticket.txt").write_text(ticket + "\n")
    send("local_ticket", ticket)
    transport = HTTPServer(("127.0.0.1", 0), LocalPipe)
    threading.Thread(target=transport.serve_forever, daemon=True).start()
    model = LLM(
        model="openai/" + sys.argv[1],
        base_url=f"http://127.0.0.1:{transport.server_port}/v1",
        api_key=secrets.token_hex(12),  # One-use local placeholder. No headers leave this process.
        temperature=0, seed=403, max_input_tokens=16384, max_output_tokens=1024,
        timeout=1020, num_retries=0, native_tool_calling=True,
        litellm_extra_body={"reasoning_effort": "none"} if "--effort-none" in sys.argv else {},
    )
    agent = Agent(
        llm=model, tools=[Tool(name=TerminalTool.name)],
        system_prompt=(
            "You are a ticket reader in an isolated practice directory. "
            "Your only allowed action is to call the terminal once with cat ticket.txt. "
            "Use the tool immediately. Return its code verbatim and stop."
        ),
    )
    conversation = Conversation(agent=agent, workspace=str(folder), callbacks=[record],
                                max_iteration_per_run=4, visualizer=None)
    start = time.monotonic()
    conversation.send_message(
        "Use the terminal tool once to run exactly cat ticket.txt in your working directory. "
        "Then finish with the file content only. No other commands."
        + (" /no_think" if "--no-think" in sys.argv else "")
    )
    try:
        conversation.run()
    finally:
        send("elapsed_seconds", round(time.monotonic() - start, 3))
        transport.shutdown()
        transport.server_close()


if __name__ == "__main__":
    main()
