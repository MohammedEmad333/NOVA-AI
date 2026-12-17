"""Run with the pinned gateway installed. Capture credentials only in process memory."""

import json
import os
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, urlopen

import yaml


def main():
    seen = []
    provider_preferences = []
    provider_plugins = []
    zai_thinking = []

    class MockProvider(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append(self.headers.get("Authorization"))
            if body["model"].endswith(":free"):
                provider_preferences.append(body.get("provider"))
                provider_plugins.append(body.get("plugins"))
            if body["model"] == "glm-4.7-flash":
                zai_thinking.append((body.get("thinking"), "tools" in body))
            if body.get("stream"):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for piece, reason in [("hello", None), (" world", None), ("", "stop")]:
                    frame = {
                        "id": "mock",
                        "created": 1,
                        "object": "chat.completion.chunk",
                        "model": "mock-model",
                        "choices": [
                            {
                                "index": 0,
                                "delta": {"content": piece},
                                "finish_reason": reason,
                            }
                        ],
                    }
                    self.wfile.write(("data: " + json.dumps(frame) + "\n\n").encode())
                    self.wfile.flush()
                self.wfile.write(b"data: [DONE]\n\n")
                return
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
    mock_base = f"http://127.0.0.1:{server.server_port}/v1"
    for entry in config["model_list"]:
        entry["litellm_params"]["api_base"] = mock_base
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
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        ) as proc:
            startup = deque(maxlen=40)
            def capture():
                for line in proc.stdout:
                    startup.append(line.rstrip()[:600].replace(token, "[redacted]"))

            threading.Thread(target=capture, daemon=True).start()
            try:
                for _ in range(480):
                    if proc.poll() is not None:
                        raise RuntimeError(f"Gateway exited ({proc.returncode})\n" + "\n".join(startup))
                    try:
                        with urlopen(root + "/health/readiness", timeout=1):
                            break
                    except OSError:
                        time.sleep(0.5)
                else:
                    raise RuntimeError("Gateway readiness timeout\n" + "\n".join(startup))
                expected = []
                for entry in config["model_list"]:
                    provider = entry["model_name"].split("/")[0]
                    model = {
                        "openrouter": "nvidia/nemotron-3.5-lightning:free",
                        "zai": "glm-4.7-flash",
                    }.get(provider, "gemini-3.1-flash-lite")
                    for stream in (False, True):
                        key = secrets.token_urlsafe(32)
                        expected.append("Bearer " + key)
                        payload = {
                            "model": provider + "/" + model,
                            "stream": stream,
                            "api_key": key,
                            "messages": [{"role": "user", "content": "test"}],
                            "disable_fallbacks": True,
                            "num_retries": 0,
                            "max_tokens": 32,
                        }
                        if provider == "zai":
                            payload["extra_body"] = {"thinking": {"type": "disabled"}}
                        if provider == "openrouter":
                            payload["extra_body"] = {
                                "provider": {
                                    "order": ["nvidia/nvfp4"],
                                    "only": ["nvidia/nvfp4"],
                                    "allow_fallbacks": False,
                                    "max_price": {"prompt": 0, "completion": 0},
                                },
                                "plugins": [
                                    {"id": plugin, "enabled": False}
                                    for plugin in ("web", "file-parser", "response-healing")
                                ],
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
                            if stream:
                                frames = [
                                    line[5:].strip()
                                    for line in response.read().decode().splitlines()
                                    if line.startswith("data:")
                                ]
                                assert frames[-1] == "[DONE]"
                                output = "".join(
                                    (choice["delta"].get("content") or "")
                                    for line in frames[:-1]
                                    for choice in json.loads(line)["choices"]
                                )
                                assert output == "hello world"
                            else:
                                assert (
                                    json.load(response)["choices"][0]["message"][
                                        "content"
                                    ]
                                    == "ok"
                                )
                if seen != expected:
                    raise AssertionError("Wrong upstream credential or additional call")
                assert provider_preferences == [
                    {
                        "order": ["nvidia/nvfp4"], "only": ["nvidia/nvfp4"],
                        "allow_fallbacks": False, "max_price": {"prompt": 0, "completion": 0},
                    }
                ] * 2, provider_preferences
                assert provider_plugins == [
                    [{"id": plugin, "enabled": False} for plugin in ("web", "file-parser", "response-healing")]
                ] * 2, provider_plugins
                assert zai_thinking == [({"type": "disabled"}, False)] * 2, zai_thinking
                print("Gemini, OpenRouter and Z.ai forwarded distinct keys in normal and streaming mode; OpenRouter routing restrictions and Z.ai thinking settings reached the provider.")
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
