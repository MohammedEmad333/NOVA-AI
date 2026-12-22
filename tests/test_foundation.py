"""Run only against disposable services migrated to head."""

import secrets
import time
from uuid import uuid4

import pytest
import sqlalchemy as sql
from fastapi.testclient import TestClient
from nova import free_models, gateway
from nova import schema_v1 as s
from nova.main import app, engine
from nova.security import digest, unseal
from sqlalchemy.dialects.postgresql import insert


def account(c):
    email = str(uuid4()) + "@example.invalid"
    data = {"email": email, "password": secrets.token_urlsafe(18)}
    result = c.post("/api/accounts", json=data)
    assert result.status_code == 201, result.text
    user = result.json()["id"]
    assert c.post("/api/sessions", json=data).status_code == 403
    verification = secrets.token_urlsafe(32)
    with engine.begin() as db:
        db.execute(
            s.tokens.insert().values(
                id=digest(verification),
                owner=user,
                purpose="verify",
                expires=int(time.time()) + 60,
            )
        )
    assert c.post(
        "/api/accounts/redeem",
        json={"token": verification, "password": data["password"]},
    ).is_success
    assert c.post("/api/sessions", json=data).is_success
    return user, data


@pytest.fixture
def tenant(client):
    return account(client)[0]


def add(c, key=None, provider="groq", free_tier_confirmed=None):
    raw = key or secrets.token_urlsafe(30)
    if free_tier_confirmed is None:
        free_tier_confirmed = provider in ("groq", "gemini")
    result = c.post(
        "/api/credentials",
        json={
            "label": "Personal",
            "provider": provider,
            "key": raw,
            "free_tier_confirmed": free_tier_confirmed,
        },
    )
    assert result.status_code == 201, result.text
    return result.json()["id"], raw


def test_session(client, tenant):
    assert client.get("/api/credentials").is_success
    assert client.get("/api/admin/audit").status_code == 403
    assert client.delete("/api/sessions").is_success
    assert client.get("/api/credentials").status_code == 401


def test_health(client):
    for path in ("live", "ready"):
        assert client.get("/api/health/" + path).is_success


def test_free_provider_surface_and_attestation(client, tenant):
    response = client.get("/api/providers")
    assert response.status_code == 200, response.text
    providers = response.json()
    assert {item["id"] for item in providers} == {"gemini", "groq", "openrouter", "zai", "cloudflare"}
    assert {item["id"] for item in providers if item["free_supported"]} == {"gemini", "openrouter", "zai"}
    assert {item["id"]: item["free_policy"] for item in providers}["zai"] == "free_model_price"
    assert client.post(
        "/api/credentials",
        json={"label": "Paid", "provider": "nvidia", "key": "synthetic"},
    ).status_code == 422
    for confirmed in (False, True):
        key, _ = add(client, free_tier_confirmed=confirmed)
        result = client.post("/api/credentials/" + key + "/verify-model", json={"model": "synthetic"})
        assert result.json()["detail"] == "provider_billing_verification_unavailable"


def test_tenants(client, tenant):
    ident, _ = add(client)
    chat = client.post("/api/conversations", json={"title": "Private"}).json()["id"]
    account(client)
    for resource in ("credentials", "conversations"):
        assert client.get("/api/" + resource).json() == []
    for path in ("credentials/" + ident, "conversations/" + chat):
        assert client.delete("/api/" + path).status_code == 404
    assert client.get("/api/conversations/" + chat + "/messages").status_code == 404
    assert client.post("/api/credentials/" + ident + "/test").status_code == 404
    assert (
        client.put(
            "/api/credentials/" + ident, json={"key": "replacement", "label": "x"}
        ).status_code
        == 404
    )


def test_storage(client, tenant, caplog):
    caplog.set_level("INFO")
    ident, raw = add(client)
    with engine.connect() as db:
        row = db.execute(
            sql.select(s.credentials).where(s.credentials.c.id == ident)
        ).one()
        assert raw.encode() not in row.sealed and unseal(row) == raw
        from types import SimpleNamespace

        from cryptography.exceptions import InvalidTag

        with pytest.raises(InvalidTag):
            unseal(SimpleNamespace(**(dict(row._mapping) | {"owner": "elsewhere"})))
    assert raw not in client.get("/api/credentials").text
    assert raw not in client.post("/api/credentials", json={"bad": raw}).text
    assert client.put(
        "/api/credentials/" + ident, json={"label": "new", "key": "new-test-value"}
    ).is_success
    assert client.delete("/api/credentials/" + ident).status_code == 204
    assert client.post("/api/credentials/" + ident + "/test").status_code == 404
    assert raw not in caplog.text
    with engine.connect() as db:
        assert (
            db.scalar(sql.select(s.credentials.c.id).where(s.credentials.c.id == ident))
            is None
        )


def test_csrf_and_files(client):
    assert (
        client.post(
            "/api/accounts", headers={"Origin": "https://foreign.invalid"}, json={}
        ).status_code
        == 403
    )
    assert client.post("/api/accounts", content=b"x" * 65537).status_code == 413
    assert client.post("/api/accounts", files={"f": ("x.txt", b"x")}).status_code == 415


def test_inference(client, tenant, monkeypatch):
    from httpx import Request, Response

    ident, raw = add(client, provider="openrouter")
    chat = client.post("/api/conversations", json={"title": "Chat"}).json()["id"]
    model = str(uuid4())
    remote_model = "nvidia/nemotron-3-ultra-550b-a55b:free"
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
        model = db.scalar(sql.select(s.models.c.id).where(s.models.c.provider == "openrouter", s.models.c.remote_id == remote_model))
    calls = []
    verification_max_tokens = []
    code = 200
    discovered = True

    def mock(self, method, url, **kwargs):
        if "discovery" in url:
            assert kwargs["json"]["key"] == raw
            payload = {"data": [{"id": remote_model}]} if discovered else {"data": []}
        else:
            assert kwargs["json"]["api_key"] == raw
            assert (
                kwargs["json"]["disable_fallbacks"]
                and kwargs["json"]["model"] == "openrouter/" + remote_model
            )
            assert kwargs["json"]["extra_body"]["provider"] == {
                "order": ["nvidia"], "only": ["nvidia"],
                "allow_fallbacks": False, "max_price": {"prompt": 0, "completion": 0}
            }
            if kwargs["json"].get("max_tokens") == free_models.VERIFY_MAX_TOKENS:
                verification_max_tokens.append(kwargs["json"]["max_tokens"])
            payload = {
                "choices": [{"message": {"content": "hello"}}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 2},
            }
        calls.append(method)
        status = 200 if "discovery" in url else code
        return Response(
            status,
            json=payload if status == 200 else {"detail": raw},
            request=Request(method, url),
        )

    # Patch the upstream client's constructor only; TestClient also subclasses httpx.Client.
    import httpx

    class Upstream(httpx.Client):
        request = mock

    from types import SimpleNamespace

    monkeypatch.setattr(
        gateway,
        "httpx",
        SimpleNamespace(
            Client=Upstream,
            HTTPError=httpx.HTTPError,
            TimeoutException=httpx.TimeoutException,
        ),
    )
    path = "/api/conversations/" + chat + "/messages"
    args = {
        "routing_mode": "manual",
        "credential_id": ident,
        "model_id": model,
        "content": "hi",
    }
    assert (
        client.post(path, json=args | {"credential_id": "missing"}).status_code == 404
        and calls == []
    )
    assert client.post("/api/credentials/" + ident + "/test").json() == {
        "models": [remote_model],
        "verifiable_models": [remote_model],
        "billing_status": "zero_price_variant",
    }
    assert client.post(path, json=args).status_code == 409
    assert client.post(
        "/api/credentials/" + ident + "/verify-model", json={"model": remote_model}
    ).is_success
    assert verification_max_tokens == [256]
    assert client.get("/api/models").json()[0]["id"] == model
    assert client.post(path, json=args).json()["content"] == "hello"
    assert [r["role"] for r in client.get(path).json()] == ["user", "assistant"]
    assert client.get(path + "?offset=1&limit=1").json()[0]["content"] == "hello"
    for code, expected in [(401, 422), (429, 429), (503, 503)]:
        result = client.post(path, json=args)
        assert result.status_code == expected and raw not in result.text
    code = 200
    discovered = False
    assert client.post(path, json=args).json()["detail"] == "free_model_unavailable"
    with engine.begin() as db:
        db.execute(sql.text("UPDATE credential_models SET verified=0 WHERE credential=:id"), {"id": ident})
    # An expired grant still fails closed when the live catalog no longer lists the model.
    assert client.post(path, json=args).json()["detail"] == "free_model_unavailable"
    # Listed again, the turn re-verifies the expired grant and its reply renews it.
    discovered = True
    assert client.post(path, json=args).json()["content"] == "hello"
    with engine.connect() as db:
        renewed = db.scalar(
            sql.text("SELECT verified FROM credential_models WHERE credential=:id"), {"id": ident}
        )
    assert renewed > time.time() - 60
    assert client.get("/api/models").json()[0]["id"] == model
    usage = client.get("/api/usage").json()
    assert len(usage) == 5
    ok = next(r for r in usage if r["status"] == "ok")
    assert (ok["input_tokens"], ok["output_tokens"]) == (3, 2)
    assert all(r["owner"] == tenant and r["provider"] == "openrouter" for r in usage)
    assert client.delete("/api/conversations/" + chat).status_code == 204
    with engine.connect() as db:
        assert not db.scalar(
            sql.select(s.messages.c.id).where(s.messages.c.conversation == chat)
        )


def test_recovery(client, tenant):
    token = secrets.token_urlsafe(32)
    with engine.begin() as db:
        db.execute(
            s.tokens.insert().values(
                id=digest(token),
                owner=tenant,
                purpose="recover",
                expires=int(time.time()) + 60,
            )
        )
    data = {"token": token, "password": secrets.token_urlsafe(20)}
    assert client.post("/api/accounts/redeem", json=data).is_success
    assert client.post("/api/accounts/redeem", json=data).status_code == 422
    assert client.get("/api/usage").status_code == 401


def test_auth_throttle(client):
    body = {
        "email": str(uuid4()) + "@example.invalid",
        "password": "wrong-password-for-test",
    }
    for _ in range(12):
        assert client.post("/api/sessions", json=body).status_code == 401
    assert client.post("/api/sessions", json=body).status_code == 429


def test_admin_registry_and_disablement(client, tenant):
    with engine.begin() as db:
        db.execute(s.users.update().where(s.users.c.id == tenant).values(role="admin"))
    other = TestClient(
        app, base_url="https://testserver", headers={"X-Nova-Request": "1"}
    )
    target, data = account(other)
    assert (
        client.put("/api/admin/providers/unknown", json={"enabled": True}).status_code
        == 422
    )
    assert client.put("/api/admin/providers/groq", json={"enabled": True}).is_success
    ident = str(uuid4())
    spec = {
        "remote_id": ident,
        "provider": "groq",
        "capabilities": ["chat"],
        "available": True,
    }
    assert client.put("/api/admin/models/" + ident, json=spec).is_success
    assert other.get("/api/models").json() == []
    assert client.put("/api/admin/users/" + target, json={"enabled": False}).is_success
    assert other.get("/api/credentials").status_code == 401
    assert other.post("/api/sessions", json=data).status_code == 401
    assert client.get("/api/admin/usage").is_success
    assert any(
        r["action"] == "user.status.updated"
        for r in client.get("/api/admin/audit").json()
    )
    assert client.get("/api/admin/users").is_success


def test_mobile_bearer(client):
    _, data = account(client)
    web = client.post("/api/sessions", json=data)
    assert web.is_success
    assert "Max-Age=86400" in web.headers["set-cookie"]
    result = client.post("/api/mobile/sessions", json=data)
    assert result.status_code == 200
    assert result.json()["expires_in"] == 30 * 86400
    token = result.json()["token"]
    client.cookies.clear()
    client.headers["Authorization"] = "Bearer " + token
    assert client.get("/api/providers").is_success
    session = s.sessions.c.id == digest(token)
    with engine.connect() as db:
        fresh = db.execute(sql.select(s.sessions.c.expires).where(session)).scalar()
    assert fresh >= int(time.time()) + 30 * 86400 - 60
    # A session with a day left is pushed back to a full 30 days when used.
    with engine.begin() as db:
        db.execute(
            s.sessions.update().where(session).values(expires=int(time.time()) + 86400)
        )
    assert client.get("/api/providers").is_success
    with engine.connect() as db:
        renewed = db.execute(sql.select(s.sessions.c.expires).where(session)).scalar()
    assert renewed >= int(time.time()) + 30 * 86400 - 60
    assert client.delete("/api/sessions").is_success
    assert client.get("/api/providers").status_code == 401


def test_mobile_session_days_defaults_to_a_month_and_is_bounded():
    from nova.main import mobile_session_days

    assert mobile_session_days("30") == 30
    assert mobile_session_days("0") == 1
    assert mobile_session_days("365") == 90
    assert mobile_session_days("soon") == 30
