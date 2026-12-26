"""Integration check for a real OpenCode process with a controlled, local inference server.

Also runs against the isolated embedded runtime on Windows. No pytest dependency required.
"""

import json
import os
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from lfrx import cli, opencode
from lfrx.common import SUBMIT


def check():
    requests = []
    commands = [SUBMIT, 'printf "fixed" > state.txt', SUBMIT]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            idx = len(requests)
            requests.append(payload)
            text = (
                f"```mswea_bash_command\n{commands[idx]}\n```"
                if idx < 3
                else f"```python\nvalue = {idx - 2}\n```"
            )
            if idx == 5:
                text = "ACCEPT"
            msg = {"role": "assistant", "content": text}
            base = {"id": f"chatcmpl-{idx}", "model": payload["model"], "created": 1}
            if payload.get("stream"):
                chunks = [
                    {"index": 0, "delta": msg, "finish_reason": None},
                    {"index": 0, "delta": {}, "finish_reason": "stop"},
                ]
                body = (
                    "".join(
                        "data: "
                        + json.dumps({**base, "object": "chat.completion.chunk", "choices": [c]})
                        + "\n\n"
                        for c in chunks
                    )
                    + "data: [DONE]\n\n"
                )
                media = "text/event-stream"
            else:
                body = json.dumps(
                    {
                        **base,
                        "object": "chat.completion",
                        "choices": [{"index": 0, "message": msg, "finish_reason": "stop"}],
                    }
                )
                media = "application/json"
            self.send_response(200)
            self.send_header("Content-Type", media)
            self.send_header("Content-Length", str(len(body.encode())))
            self.end_headers()
            self.wfile.write(body.encode())

    with tempfile.TemporaryDirectory() as temp, ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http:
        folder = Path(temp)
        repo = folder / "repo with spaces"
        repo.mkdir()
        (repo / "state.txt").write_text("wrong")
        report = folder / "summary.json"
        url = f"http://127.0.0.1:{http.server_port}/v1"
        config = {
            "providers": {
                "localfixture": {
                    "name": "Fixture",
                    "env": ["FIXTURE_API_KEY"],
                    "settings": {"baseURL": url},
                    "package": "@opencode/ai/providers/openai-compatible",
                    "models": {"test": {"name": "Test"}},
                }
            }
        }
        file = folder / ".config/opencode/opencode.jsonc"
        file.parent.mkdir(parents=True)
        file.write_text(json.dumps(config))
        env = {k: v for k, v in os.environ.items() if not k.startswith("OPENCODE_")}
        env.update(
            HOME=str(folder),
            USERPROFILE=str(folder),
            XDG_CONFIG_HOME=str(folder / ".config"),
            XDG_DATA_HOME=str(folder / ".local/share"),
            XDG_CACHE_HOME=str(folder / ".cache"),
            XDG_STATE_HOME=str(folder / ".local/state"),
            FIXTURE_API_KEY="local-only",
        )
        threading.Thread(target=http.serve_forever, daemon=True).start()
        try:
            with (
                patch.dict(os.environ, env, clear=True),
                opencode.private_server(folder) as (session, base),
            ):
                deadline = time.monotonic() + 35

                def generate(prompt):
                    return opencode.generate_text(
                        session, base, {"id": "test", "providerID": "localfixture"}, prompt, deadline
                    )

                from contextlib import nullcontext

                with patch.object(opencode, "server", return_value=nullcontext(generate)):
                    code = cli.main(
                        [
                            "repair state.txt",
                            "--repo",
                            str(repo),
                            "--auto",
                            "--steps",
                            "3",
                            "--verify",
                            'read -r value <state.txt || :; test "$value" = fixed || { echo wrong_state; exit 1; }',
                            "--report",
                            str(report),
                        ]
                    )
                assert code == 0, code
                summary = json.loads(report.read_text(encoding="utf-8"))
                assert summary["status"] == "Verified"
                assert summary["calls"] == len(requests) == 3
                assert [e["returncode"] for e in summary["events"]] == [1, 0, 0]
                assert (repo / "state.txt").read_text() == "fixed"
                for req in requests:
                    assert len(req["messages"]) == 1
                    assert req["messages"][0]["role"] == "user"
                    assert not req.get("tools")
                    assert req["messages"][0]["content"].startswith("[SYSTEM]")
                assert "wrong_state" in requests[1]["messages"][0]["content"]
                assert "Submission declined" in requests[1]["messages"][0]["content"]
                assert 'printf "fixed"' in requests[2]["messages"][0]["content"]
                (repo / "sample.py").write_bytes(b"value = 0\r\n")
                with patch.object(opencode, "server", return_value=nullcontext(generate)):
                    code = cli.main(
                        [
                            "Change only sample.py",
                            "-C",
                            str(repo),
                            "--auto",
                            "--steps",
                            "3",
                            "--ecc",
                            "--verify",
                            "test -f state.txt",
                            "--verify",
                            "grep -q 'value = 2' sample.py || { echo wrong_value; exit 1; }",
                        ]
                    )
                assert code == 0 and len(requests) == 6
                assert (repo / "sample.py").read_bytes() == b"value = 2\r\n"
                for req in requests[3:]:
                    assert not req.get("tools") and len(req["messages"]) == 1
                assert "Original sample.py" in requests[-1]["messages"][0]["content"]
                assert "Proposed sample.py" in requests[-1]["messages"][0]["content"]
                latest = requests[-2]["messages"][0]["content"]
                assert "wrong_value" in latest and "value = 1" in latest and "value = 0" not in latest
        finally:
            http.shutdown()
    print("PASS · real OpenCode · 6 stateless requests · shell, focused repair and ECC review verified")


if __name__ == "__main__":
    check()
