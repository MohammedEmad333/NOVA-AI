"""Synthetic Google OAuth and billing checks across the API and discovery relay."""

import base64
import hashlib
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from nova import discovery, eligibility, google_billing, main, schema_v1
from nova.schema_v2 import google_cloud_links
from test_foundation import account, add

MODEL = "gemini-3.1-flash-lite"
ORIGIN = "https://testserver"
CALLBACK = google_billing.CALLBACK_PATH


def callback(client, path, *, params, headers=None, **kwargs):
    return client.post(
        path,
        data=params,
        headers={"Origin": "https://accounts.google.com", **(headers or {})},
        **kwargs,
    )


@pytest.fixture
def google_setup(client, monkeypatch):
    owner, _ = account(client)
    credential, key = add(client, provider="gemini", free_tier_confirmed=False)
    with main.engine.begin() as db:
        db.execute(
            schema_v1.providers.update()
            .where(schema_v1.providers.c.id == "gemini")
            .values(enabled=True)
        )
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "fixture-client")
    monkeypatch.setattr(main, "origin", ORIGIN)
    calls = []
    billing = {
        "project_number": "123456",
        "billing_enabled": False,
        "billing_account_linked": False,
    }
    refresh = "fixture-private-refresh"

    def relay(path, payload):
        if path == "/google/oauth/exchange":
            assert payload["redirect_uri"] == ORIGIN + CALLBACK
            calls.append(payload)
            return {"refresh_token": refresh}
        assert path == "/google/billing"
        assert payload == {"api_key": key, "refresh_token": refresh}
        return billing

    monkeypatch.setattr(main, "discovery_request", relay)
    monkeypatch.setattr(eligibility, "discovery_request", relay)

    def start():
        response = client.post(f"/api/credentials/{credential}/google-link")
        assert response.is_success, response.text
        return parse_qs(urlsplit(response.json()["authorization_url"]).query)

    return owner, credential, refresh, billing, calls, start


def test_link_binds_browser_uses_pkce_and_never_returns_secrets(
    client, google_setup, caplog
):
    caplog.set_level("INFO")
    owner, credential, refresh, _, calls, start = google_setup
    params = start()
    assert params["code_challenge_method"] == ["S256"]
    assert params["access_type"] == ["offline"]
    assert params["response_mode"] == ["form_post"]
    assert set(params["scope"][0].split()) == set(google_billing.SCOPES)
    state = params["state"][0]
    code = "fixture-private-code"
    cookie = client.cookies.get(main.OAUTH_BROWSER_COOKIE)
    outsider = TestClient(main.app, base_url=ORIGIN)
    response = callback(
        outsider,
        CALLBACK,
        params={"code": code, "state": state},
        follow_redirects=False,
    )
    assert response.headers["location"].endswith("state_invalid")
    assert not calls
    assert (
        client.post(
            CALLBACK,
            data={"state": state, "code": code},
            headers={"Origin": "https://foreign.invalid"},
        ).status_code
        == 403
    )
    assert client.get(CALLBACK).status_code == 405
    response = callback(
        client, CALLBACK, params={"code": code, "state": state}, follow_redirects=False
    )
    assert response.headers["location"] == "/?google_link=google_cloud_linked"
    digest = hashlib.sha256(calls[0]["verifier"].encode()).digest()
    assert params["code_challenge"] == [
        base64.urlsafe_b64encode(digest).decode().rstrip("=")
    ]
    with main.engine.connect() as db:
        link = db.execute(
            google_cloud_links.select().where(
                google_cloud_links.c.owner == owner,
                google_cloud_links.c.credential == credential,
            )
        ).one()
        assert refresh.encode() not in link.sealed_refresh_token
        assert link.project_number == "123456"
    response = callback(
        outsider,
        CALLBACK,
        params={"state": state, "code": code},
        headers={"Cookie": f"{main.OAUTH_BROWSER_COOKIE}={cookie}"},
        follow_redirects=False,
    )
    assert response.headers["location"].endswith("state_expired")
    public = client.get("/api/credentials").text
    for secret in (code, refresh, calls[0]["verifier"]):
        assert secret not in response.text + public + caplog.text
    assert len(calls) == 1


def test_link_rejects_wrong_redirect_expired_state_and_other_tenant(
    client, google_setup, monkeypatch
):
    _, credential, _, _, calls, start = google_setup
    params = start()
    state = params["state"][0]
    cookie = client.cookies.get(main.OAUTH_BROWSER_COOKIE)
    path = f"/api/credentials/{credential}/google-link"
    outsider = TestClient(main.app, base_url=ORIGIN, headers={"X-Nova-Request": "1"})
    account(outsider)
    assert outsider.post(path).status_code == 404
    assert outsider.delete(path).status_code == 404
    mismatched = callback(
        client,
        CALLBACK,
        headers={"Host": "foreign.invalid"},
        params={"state": state, "code": "fixture"},
        follow_redirects=False,
    )
    assert mismatched.headers["location"].endswith("redirect_invalid")
    main.cache.delete(google_billing.state_key(state, cookie))
    expired = callback(
        client,
        CALLBACK,
        headers={"Cookie": f"{main.OAUTH_BROWSER_COOKIE}={cookie}"},
        params={"state": state, "code": "fixture"},
        follow_redirects=False,
    )
    assert expired.headers["location"].endswith("state_expired")
    assert not calls
    monkeypatch.setenv("GOOGLE_OAUTH_REDIRECT_URI", ORIGIN + CALLBACK + "/")
    assert client.post(path).json()["detail"] == "google_cloud_redirect_invalid"


def test_oauth_exchange_error_spends_state(client, google_setup, monkeypatch):
    _, _, _, _, _, start = google_setup

    def unavailable(path, payload):
        raise HTTPException(502, "fixture-upstream-error")

    monkeypatch.setattr(main, "discovery_request", unavailable)
    state = start()["state"][0]
    response = callback(
        client,
        CALLBACK,
        params={"state": state, "code": "fixture"},
        follow_redirects=False,
    )
    assert response.headers["location"] == "/?google_link=google_cloud_oauth_failed"


@pytest.mark.parametrize(
    ("change", "detail"),
    [
        (
            {"billing_enabled": True, "billing_account_linked": True},
            "google_cloud_billing_linked",
        ),
        ({"billing_account_linked": True}, "google_cloud_billing_linked"),
        ({"billing_account_linked": None}, "provider_billing_verification_unavailable"),
        ({"project_number": "24680"}, "google_cloud_project_changed"),
    ],
)
def test_fresh_billing_changes_deny_later_inference(
    client, google_setup, monkeypatch, change, detail
):
    _, credential, _, billing, _, start = google_setup
    check = f"/api/credentials/{credential}/verify-model"
    assert (
        client.post(check, json={"model": MODEL}).json()["detail"]
        == "provider_billing_verification_required"
    )
    state = start()["state"][0]
    assert (
        callback(
            client,
            CALLBACK,
            params={"state": state, "code": "fixture"},
            follow_redirects=False,
        )
        .headers["location"]
        .endswith("google_cloud_linked")
    )
    adapter = main.adapters["gemini"]
    monkeypatch.setattr(adapter, "catalog", lambda key: [MODEL])
    calls = []

    def mock_inference(*args, **kwargs):
        calls.append(args[1])
        return "fixture answer", 1, 1

    monkeypatch.setattr(adapter, "infer", mock_inference)
    model = client.post(check, json={"model": MODEL}).json()["id"]
    assert calls == [MODEL]
    chat = client.post("/api/conversations", json={"title": "Google"}).json()["id"]
    path = f"/api/conversations/{chat}/messages"
    body = {
        "content": "hello",
        "routing_mode": "manual",
        "model_id": model,
        "credential_id": credential,
    }
    assert client.post(path, json=body).json()["content"] == "fixture answer"
    billing.update(change)
    assert client.post(path, json=body).json()["detail"] == detail
    assert client.post(check, json={"model": MODEL}).json()["detail"] == detail
    assert calls == [MODEL, MODEL]


@pytest.mark.parametrize(
    "billing",
    [
        {},
        {"billingEnabled": False},
        {"billingAccountName": ""},
        {"billingAccountName": "", "billingEnabled": True},
        {"billingAccountName": "", "billingEnabled": "false"},
    ],
)
def test_relay_denies_incomplete_billing_evidence(monkeypatch, billing):
    base = {
        "parent": "projects/42/locations/global",
        "name": "projects/42/locations/global/keys/fixture",
    }

    def request(method, url, **kwargs):
        assert method == "GET"
        assert url == google_billing.BILLING_URL.format("42")
        return {
            "name": "projects/example/billingInfo",
            "projectId": "example",
            **billing,
        }

    monkeypatch.setattr(google_billing, "_request_json", request)
    monkeypatch.setattr(
        google_billing, "_lookup_key", lambda *args: (base["parent"], base["name"])
    )
    with pytest.raises(google_billing.GoogleCloudError, match="invalid_response"):
        google_billing.project_billing_info("fixture-access", "fixture")


def test_relay_validates_exact_redirect_scopes_and_validation_errors(monkeypatch):
    monkeypatch.setenv("PUBLIC_ORIGIN", ORIGIN)
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "fixture-client")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", "fixture-secret")
    relay = TestClient(discovery.app)
    headers = {"Authorization": "Bearer " + discovery.setting("GATEWAY_TOKEN")}
    path = "/google/oauth/exchange"
    body = {
        "code": "fixture-code",
        "verifier": "x" * 43,
        "redirect_uri": "https://wrong.invalid",
    }
    assert relay.post(path, json=body).status_code == 403
    assert (
        relay.post(path, json=body, headers=headers).json()["detail"]
        == "google_cloud_redirect_invalid"
    )
    bad_input = relay.post(
        path, headers=headers, json=body | {"verifier": {"secret": "redact-me"}}
    )
    assert bad_input.status_code == 422 and "redact-me" not in bad_input.text

    def token_response(method, url, **kwargs):
        assert (method, url) == ("POST", google_billing.TOKEN_URL)
        assert kwargs["data"]["code_verifier"] == body["verifier"]
        return {
            "scope": "https://www.googleapis.com/auth/cloud-platform",
            "refresh_token": "fixture",
        }

    monkeypatch.setattr(google_billing, "_request_json", token_response)
    assert (
        relay.post(
            path, headers=headers, json=body | {"redirect_uri": ORIGIN + CALLBACK}
        ).json()["detail"]
        == "google_cloud_access_denied"
    )


def test_google_relay_http_rejects_redirects(monkeypatch):
    original = httpx.Client

    def handler(request):
        return httpx.Response(307, headers={"Location": "https://wrong.invalid"})

    monkeypatch.setattr(
        google_billing.httpx,
        "Client",
        lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs),
    )
    with pytest.raises(
        google_billing.GoogleCloudError, match="verification_unavailable"
    ):
        google_billing._request_json("GET", google_billing.BILLING_URL.format("42"))


def test_google_lookup_uses_rpc_body_and_pinned_destination(monkeypatch):
    from types import SimpleNamespace

    from google.cloud import api_keys_v2

    class MockKeys:
        def __init__(self, credentials, transport, client_options):
            assert credentials.token == "synthetic-access"
            assert transport == "grpc"
            assert client_options == {"api_endpoint": "apikeys.googleapis.com"}

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def lookup_key(self, request, retry, timeout):
            assert request == {"key_string": "synthetic-key"}
            assert retry is None and timeout > 0
            return SimpleNamespace(
                parent="projects/42/locations/global", name="fixture"
            )

    monkeypatch.setattr(api_keys_v2, "ApiKeysClient", MockKeys)
    assert google_billing._lookup_key("synthetic-access", "synthetic-key") == (
        "projects/42/locations/global",
        "fixture",
    )
