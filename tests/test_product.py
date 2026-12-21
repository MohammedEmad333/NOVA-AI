import asyncio
import json
import secrets
import socket
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import uuid4

import httpx
import pytest
import sqlalchemy as sa
import uvicorn
from fastapi import HTTPException
from nova import discovery, gateway
from nova import schema_v1 as s
from nova.free_models import classify_free_model
from nova.main import app, engine
from nova.operator import bootstrap
from nova.providers import REGISTRY
from nova.security import digest
from sqlalchemy.dialects.postgresql import insert
from test_foundation import account, add


def test_bootstrap_once(client):
    user, data = account(client)
    with engine.begin() as db:
        with pytest.raises(ValueError), db.begin_nested():
            bootstrap(db, "absent@example.invalid")
        bootstrap(db, data["email"])
        with pytest.raises(ValueError), db.begin_nested():
            bootstrap(db, data["email"])
    assert client.get("/api/admin/users").status_code == 401
    assert client.post("/api/sessions", json=data).is_success
    assert client.get("/api/admin/users").is_success


def test_account_mail_and_delete(client, monkeypatch):
    from nova import mail, mail_worker

    user, data = account(client)
    # Process only this test's queue entries.
    with engine.begin() as db:
        db.execute(
            sa.text("UPDATE mail_queue SET eligible=:later WHERE owner<>:id"),
            {"id": user, "later": int(time.time()) + 3600},
        )
    sent = []

    class SMTP:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def login(self, *args):
            pass

        def send_message(self, msg):
            sent.append(msg)

    monkeypatch.setattr(mail.smtplib, "SMTP_SSL", SMTP)
    for name in ("SMTP_USER", "SMTP_HOST", "SMTP_PASSWORD", "MAIL_FROM"):
        monkeypatch.setenv(name, "test-value")
    assert (
        client.post(
            "/api/accounts/request-code",
            json={"purpose": "recover", "email": data["email"]},
        ).status_code
        == 202
    )
    while mail_worker.work():
        pass
    recovery = next(m for m in sent if "recover" in m["Subject"])
    token = recovery.get_content().strip().splitlines()[-1]
    with engine.connect() as db:
        assert db.scalar(
            sa.select(s.tokens.c.id).where(s.tokens.c.id == digest(token))
        ) == digest(token)
    new = secrets.token_urlsafe(24)
    assert client.post(
        "/api/accounts/redeem", json={"token": token, "password": new}
    ).is_success
    assert client.get("/api/usage").status_code == 401
    assert client.post("/api/sessions", json=data | {"password": new}).is_success
    assert (
        client.post("/api/accounts/delete", json={"password": new}).status_code == 204
    )
    assert client.get("/api/credentials").status_code == 401


@pytest.mark.parametrize("provider", REGISTRY)
def test_provider_catalog_and_payload(provider, monkeypatch):
    key = secrets.token_urlsafe(32)
    secret = ("a" * 32 + ":" + key) if provider == "cloudflare" else key
    calls = []

    class Relay:
        def __init__(self, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            pass

        async def get(self, url, headers):
            assert url.startswith("https://")
            assert headers == ({"X-Goog-Api-Key": key} if provider == "gemini" else {
                "Authorization": "Bearer " + key
            })
            calls.append(url)
            body = (
                {"result": [{"name": "@cf/example/chat"}]}
                if provider == "cloudflare"
                else {"data": [{"id": "sample"}]}
            )
            if provider == "gemini":
                body = {"models": [{"name": "models/gemini-3.1-flash-lite",
                                    "supportedGenerationMethods": ["generateContent"]}]}
            if provider == "openrouter":
                body = {"data": [{"id": "nvidia/nemotron-3.5-lightning:free",
                                  "architecture": {"output_modalities": ["text"]},
                                  "pricing": {"prompt": "0", "completion": "0"}}]}
            return httpx.Response(200, request=httpx.Request("GET", url), json=body)

    monkeypatch.setattr(discovery.httpx, "AsyncClient", Relay)
    import os

    items = asyncio.run(
        discovery.catalog(
            provider,
            discovery.Probe(key=secret),
            "Bearer " + os.environ["GATEWAY_TOKEN"],
        )
    )["data"]
    model = items[0]["id"]
    if classify_free_model(provider, model):
        payload = gateway.adapters[provider].payload(secret, model, [])
        assert (
            payload["api_key"] == secret
            and payload["model"] == provider + "/" + model
            and payload["disable_fallbacks"]
        )
    else:
        with pytest.raises(HTTPException, match="model_not_free"):
            gateway.adapters[provider].payload(secret, model, [])
    assert len(calls) == (2 if REGISTRY[provider].identity else 1)


@contextmanager
def real_api():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
    thread = threading.Thread(
        target=server.run, kwargs={"sockets": [sock]}, daemon=True
    )
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.025)
        yield "http://127.0.0.1:" + str(sock.getsockname()[1])
    finally:
        server.should_exit = True
        thread.join(5)
        sock.close()


def test_stream_wire_order_cancel_duplicate_and_history(client, monkeypatch):
    who, data = account(client)
    key, raw = add(client, provider="openrouter")
    chat = client.post("/api/conversations", json={"title": "wire test"}).json()["id"]
    model = str(uuid4())
    remote_model = "nvidia/nemotron-3.5-lightning:free"
    with engine.begin() as db:
        db.execute(
            s.providers.update().where(s.providers.c.id == "openrouter").values(enabled=True)
        )
        db.execute(
            insert(s.models).values(
                id=model,
                provider="openrouter",
                remote_id=remote_model,
                capabilities=["chat"],
                pricing="free",
                available=True,
            ).on_conflict_do_nothing()
        )
        model = db.scalar(sa.select(s.models.c.id).where(s.models.c.provider == "openrouter", s.models.c.remote_id == remote_model))
        db.execute(
            sa.text(
                "INSERT INTO credential_models(credential,model,verified) VALUES(:k,:m,:t)"
            ),
            {"k": key, "m": model, "t": int(time.time())},
        )
    release = threading.Event()
    seen = []

    class Upstream(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            assert (
                body["api_key"] == raw
                and body["stream"]
                and body["model"] == "openrouter/" + remote_model
            )
            seen.append(True)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()

            def delta(v, usage=None):
                row = {"choices": [{"delta": {"content": v}}], "usage": usage}
                self.wfile.write(("data: " + json.dumps(row) + "\n\n").encode())
                self.wfile.flush()

            delta("first")
            release.wait(7)
            try:
                delta(" second", {"prompt_tokens": 4, "completion_tokens": 2})
                self.wfile.write(b"data: [DONE]\n\n")
            except OSError:
                pass

    upstream = ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
    threading.Thread(target=upstream.serve_forever, daemon=True).start()
    monkeypatch.setattr(
        gateway, "CHAT_URL", f"http://127.0.0.1:{upstream.server_port}/chat"
    )
    monkeypatch.setattr(gateway.adapters["openrouter"], "catalog", lambda key: [remote_model])
    token = client.post("/api/mobile/sessions", json=data).json()["token"]
    args = {
        "routing_mode": "manual",
        "credential_id": key,
        "model_id": model,
        "content": "hello",
        "request_id": str(uuid4()),
    }
    path = f"/api/conversations/{chat}/messages"
    try:
        with (
            real_api() as root,
            httpx.Client(
                base_url=root,
                headers={"X-Nova-Request": "1", "Authorization": "Bearer " + token},
                timeout=10,
                trust_env=False,
            ) as mobile,
        ):
            with mobile.stream("POST", path + "?stream=true", json=args) as res:
                assert res.status_code == 200
                it = res.iter_lines()
                assert next(it) == "event: delta" and "first" in next(it)
                assert (
                    client.post(
                        path + "?stream=true", json=args | {"request_id": str(uuid4())}
                    ).status_code
                    == 409
                )
                release.set()
                rest = list(it)
                assert "event: done" in rest
            assert (
                client.post(path + "?stream=true", json=args).status_code == 409
                and len(seen) == 1
            )
            assert mobile.get(path).json() == client.get(path).json()
            assert mobile.get(path).json()[-1]["content"] == "first second"
            assert client.get("/api/usage").json()[0]["input_tokens"] == 4
            release.clear()
            with mobile.stream(
                "POST", path + "?stream=true", json=args | {"request_id": str(uuid4())}
            ) as res:
                it = res.iter_lines()
                assert next(it) == "event: delta" and "first" in next(it)
            for _ in range(100):
                history = client.get(path).json()
                if history[-1]["outcome"] == "cancelled":
                    break
                time.sleep(0.035)
            assert (
                history[-1]["outcome"] == "cancelled"
                and history[-1]["content"] == "first"
            )
    finally:
        release.set()
        upstream.shutdown()
        upstream.server_close()
    assert client.put(
        "/api/credentials/" + key,
        json={"label": "updated", "key": secrets.token_urlsafe(24)},
    ).is_success
    assert client.get("/api/models").json() == []


def test_atomic_master_key_rotation(client):
    import os

    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from nova.rotate import rewrap
    from nova.security import aad, cipher

    owner, _ = account(client)
    key, raw = add(client)
    new = AESGCM(os.urandom(32))
    # Roll back the outer transaction so other tests keep their original key.
    with engine.connect() as db:
        with pytest.raises(InvalidTag), db.begin_nested():
            rewrap(db, new, cipher())
        rewrap(db, cipher(), new)
        value = db.scalar(
            sa.select(s.credentials.c.sealed).where(s.credentials.c.id == key)
        )
        assert (
            new.decrypt(value[:12], value[12:], aad(owner, "groq", key)).decode() == raw
        )
        with pytest.raises(InvalidTag):
            cipher().decrypt(value[:12], value[12:], aad(owner, "groq", key))


@pytest.mark.parametrize("provider,model", [("gemini", "gemini-3.1-flash-lite"), ("openrouter", "nvidia/nemotron-3.5-lightning:free"), ("zai", "glm-4.7-flash")])
@pytest.mark.parametrize(
    "status,expected", [(400, 503), (401, 422), (402, 429), (429, 429), (503, 503), (408, 503)]
)
def test_provider_failure_matrix(provider, model, status, expected, monkeypatch):
    raw = ("a" * 32 + ":" if provider == "cloudflare" else "") + secrets.token_urlsafe(
        32
    )
    transport_calls = []

    class Upstream:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def request(self, method, url, **kwargs):
            transport_calls.append(method)
            if status == 408:
                raise httpx.ReadTimeout("test timeout")
            return httpx.Response(
                status, request=httpx.Request(method, url), json={"message": raw}
            )

    monkeypatch.setattr(gateway.httpx, "Client", Upstream)
    with pytest.raises(HTTPException) as err:
        gateway.adapters[provider].infer(
            raw, model, [{"role": "user", "content": "test"}]
        )
    assert (
        err.value.status_code == expected
        and raw not in str(err.value.detail)
        and len(transport_calls) == 1
    )


def test_cloudflare_inference_relay_removed():
    from fastapi.testclient import TestClient

    assert TestClient(discovery.app).post("/cloudflare/v1/chat/completions").status_code == 404


def test_runtime_role_has_product_table_privileges():
    with engine.connect() as db:
        role_exists = db.scalar(
            sa.text("SELECT 1 FROM pg_roles WHERE rolname='nova_runtime'")
        )
        if not role_exists:
            pytest.skip("CI migration role is not provisioned in this database")
        rows = db.execute(
            sa.text("""
                SELECT table_name,
                       has_table_privilege(
                           'nova_runtime', table_name,
                           'SELECT,INSERT,UPDATE,DELETE'
                       ) AS can_use
                FROM unnest(ARRAY[
                    'mail_queue','credential_models','turns','request_policy','google_cloud_links'
                ]) AS table_name
            """)
        ).all()
        assert len(rows) == 5
        assert not db.scalar(sa.text(
            "SELECT has_table_privilege('nova_runtime','google_cloud_links','TRUNCATE,REFERENCES,TRIGGER')"
        ))
        assert all(row.can_use for row in rows)


def test_client_facing_errors_avoid_502_and_504():
    # Cloudflare replaces origin 502/504 bodies with its own page, hiding the error code.
    import re
    from pathlib import Path

    package = Path(__file__).resolve().parents[1] / "services/api/nova"
    for path in package.glob("*.py"):
        if path.name == "discovery.py":  # internal service, reached only by the API
            continue
        assert not re.search(r"HTTPException\(\s*50[24]\b", path.read_text()), path.name
