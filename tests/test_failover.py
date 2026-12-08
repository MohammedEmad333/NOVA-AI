"""Routing integration tests against disposable Postgres and Redis. No external calls."""

import time
from uuid import uuid4

import pytest
import sqlalchemy as sa
from fastapi import HTTPException
from nova import eligibility, free_models, turns
from nova import schema_v1 as s
from nova.main import adapters, cache, engine
from nova.schema_v2 import google_cloud_links
from nova.security import seal
from sqlalchemy.dialects.postgresql import insert
from test_foundation import account, add


@pytest.mark.parametrize(
    "scenario",
    [
        "groq-blocked-gemini",
        "gemini-openrouter",
        "same-provider",
        "exhausted",
        "manual",
        "authentication",
        "partial",
        "redis",
        "unavailable",
        "billing-unavailable",
    ],
)
def test_quota_routing(client, monkeypatch, scenario):
    owner, _ = account(client)
    chat = client.post("/api/conversations", json={"title": "Routing"}).json()["id"]
    route = f"/api/conversations/{chat}/messages"
    candidates = [
        ("openrouter", m) for m in sorted(free_models.OPENROUTER_FREE_CHAT_MODELS)
    ]
    gemini = "gemini-3.1-flash-lite"
    if scenario in ("groq-blocked-gemini", "gemini-openrouter", "billing-unavailable", "exhausted"):
        candidates.insert(0, ("gemini", gemini))
    expected_candidates = candidates.copy()
    if scenario == "groq-blocked-gemini":
        candidates.insert(0, ("groq", "openai/gpt-oss-20b"))
    if scenario == "billing-unavailable":
        expected_candidates = expected_candidates[1:]
    keys, ids, calls = {}, {}, []
    verified_at = int(time.time())
    for rank, (provider, remote) in enumerate(candidates):
        if provider not in keys:
            keys[provider] = add(client, provider=provider)
        credential, _ = keys[provider]
        with engine.begin() as db:
            db.execute(
                s.providers.update()
                .where(s.providers.c.id == provider)
                .values(enabled=True)
            )
            db.execute(
                insert(s.models)
                .values(
                    id=str(uuid4()),
                    provider=provider,
                    remote_id=remote,
                    pricing="free",
                    available=True,
                    capabilities=["chat"],
                )
                .on_conflict_do_nothing()
            )
            model = db.scalar(
                sa.select(s.models.c.id).where(
                    s.models.c.provider == provider, s.models.c.remote_id == remote
                )
            )
            db.execute(
                sa.text(
                    "INSERT INTO credential_models(credential,model,verified) VALUES(:c,:m,:t)"
                ),
                {"c": credential, "m": model, "t": verified_at - rank},
            )
            ids[remote] = model
            if provider == "gemini":
                db.execute(
                    google_cloud_links.insert().values(
                        owner=owner,
                        credential=credential,
                        sealed_refresh_token=seal(
                            "fixture-refresh",
                            owner,
                            eligibility.TOKEN_BINDING,
                            credential,
                        ),
                        project_number="1234",
                        billing_enabled=False,
                        billing_account_linked=False,
                        checked_at=verified_at,
                    )
                )

    def billing(path, payload):
        assert path == "/google/billing"
        assert payload == {
            "api_key": keys["gemini"][1],
            "refresh_token": "fixture-refresh",
        }
        if scenario == "billing-unavailable":
            raise HTTPException(502, "blocked")
        return {
            "project_number": "1234",
            "billing_enabled": False,
            "billing_account_linked": False,
        }

    monkeypatch.setattr(eligibility, "discovery_request", billing)

    class Provider:
        def __init__(self, name):
            self.name = name

        def catalog(self, key):
            assert key == keys[self.name][1]
            return [
                m for p, m in candidates if p == self.name and scenario != "unavailable"
            ]

        def infer(self, key, model, messages):
            assert key == keys[self.name][1]
            calls.append((self.name, model))
            if scenario == "authentication":
                raise HTTPException(422, "credential_rejected")
            if len(calls) == 1 or scenario == "exhausted":
                raise HTTPException(
                    429, "provider_quota_or_rate_limit", headers={"Retry-After": "120"}
                )
            return "complete", 4, 1

        async def stream(self, key, model, messages):
            assert key == keys[self.name][1]
            calls.append((self.name, model))
            yield "prefix", {"completion_tokens": 1}
            raise HTTPException(429, "provider_quota_or_rate_limit")

    for provider in keys:
        monkeypatch.setitem(adapters, provider, Provider(provider))
    body = {"content": "hello", "request_id": str(uuid4())}
    if scenario == "manual":
        body.update(
            routing_mode="manual",
            credential_id=keys["openrouter"][0],
            model_id=ids[candidates[0][1]],
        )
    if scenario == "redis":

        def unavailable(*args):
            raise ConnectionError()

        monkeypatch.setattr(cache, "get", unavailable)
    response = client.post(
        route + ("?stream=true" if scenario == "partial" else ""), json=body
    )
    if scenario == "redis":
        assert response.status_code == 503 and calls == []
        return
    usage = client.get("/api/usage").json()
    if scenario == "unavailable":
        assert response.json()["detail"] == "free_model_unavailable"
        assert calls == usage == []
        return
    if scenario in ("authentication", "manual", "partial", "exhausted"):
        expected = {
            "authentication": 422,
            "manual": 429,
            "partial": 200,
            "exhausted": 429,
        }
        assert response.status_code == expected[scenario]
        assert len(calls) == len(usage) == (3 if scenario == "exhausted" else 1)
        if scenario == "partial":
            assert (
                "event: error" in response.text and "event: done" not in response.text
            )
            assert client.get(route).json()[-1]["content"] == "prefix"
            assert usage[0]["output_tokens"] == 1
        return
    assert response.status_code == 200 and response.json()["fallback_attempts"] == 1
    assert calls == expected_candidates[:2]
    assert {(entry["model"], entry["status"]) for entry in usage} == {
        (calls[0][1], "quota_exhausted"),
        (calls[1][1], "ok"),
    }
    last = client.get(route).json()[-1]
    assert (last["provider"], last["model"], last["content"]) == (*calls[1], "complete")
    provider, remote = calls[0]
    assert (
        0
        < cache.ttl(turns.cooldown_key(owner, provider, keys[provider][0], ids[remote]))
        <= 120
    )
    assert client.post(route, json=body | {"request_id": str(uuid4())}).is_success
    assert calls[2] != calls[0]
