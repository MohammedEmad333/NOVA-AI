"""Run with the pinned gateway installed. Capture credentials only in process memory."""

import json
import os
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, urlopen

import yaml


def main():
    seen = []

    class MockProvider(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append(self.headers.get("Authorization"))
            reply = {
                "id": "mock",
                "object": "chat.completion",
                "created": 1,
                "model": body["model"],
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": "ok"},
                    }
                ],
                "usage": {
                    "prompt_tokens": 1,
                    "completion_tokens": 1,
                    "total_tokens": 2,
                },
            }
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(reply).encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), MockProvider)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    token = "sk-" + secrets.token_hex(32)
    config = yaml.safe_load(Path("services/ai-router/config.yaml").read_text())
    config["model_list"][0]["litellm_params"]["api_base"] = (
        f"http://127.0.0.1:{server.server_port}/v1"
    )
    root = "http://127.0.0.1:19420"
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "gateway.yaml"
        path.write_text(yaml.safe_dump(config))
        env = {
            k: v
            for k, v in os.environ.items()
            if k in ("PATH", "HOME", "LANG", "LD_LIBRARY_PATH", "VIRTUAL_ENV")
        }
        env.update(
            GATEWAY_TOKEN=token, LITELLM_LOCAL_MODEL_COST_MAP="True", DO_NOT_TRACK="1"
        )
        with subprocess.Popen(
            [
                shutil.which("litellm"),
                "--config",
                str(path),
                "--host",
                "127.0.0.1",
                "--port",
                "19420",
            ],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ) as proc:
            try:
                for _ in range(120):
                    if proc.poll() is not None:
                        raise RuntimeError("Gateway startup failed")
                    try:
                        with urlopen(root + "/health/liveliness", timeout=1):
                            break
                    except OSError:
                        time.sleep(0.5)
                else:
                    raise RuntimeError("Gateway readiness timeout")
                keys = [secrets.token_urlsafe(32) for _ in range(2)]
                for key in keys:
                    payload = {
                        "model": "groq/mock-model",
                        "api_key": key,
                        "messages": [{"role": "user", "content": "test"}],
                        "disable_fallbacks": True,
                        "num_retries": 0,
                        "max_tokens": 1024,
                    }
                    request = Request(
                        root + "/v1/chat/completions",
                        data=json.dumps(payload).encode(),
                        headers={
                            "Authorization": "Bearer " + token,
                            "Content-Type": "application/json",
                        },
                    )
                    with urlopen(request, timeout=20) as response:
                        assert (
                            json.load(response)["choices"][0]["message"]["content"]
                            == "ok"
                        )
                if seen != ["Bearer " + key for key in keys]:
                    raise AssertionError("Per-request credential mismatch")
                print("Two distinct request credentials verified at mock provider")
                print(
                    next(
                        line
                        for line in Path(f"/proc/{proc.pid}/status")
                        .read_text()
                        .splitlines()
                        if line.startswith("VmHWM:")
                    )
                )
            finally:
                proc.terminate()
                server.shutdown()


if __name__ == "__main__":
    main()
