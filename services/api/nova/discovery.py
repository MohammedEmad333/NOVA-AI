"""Internal catalog relay; the API has no external network interface."""

import secrets

from . import google_billing

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, SecretStr

from .providers import MODEL, REGISTRY, endpoints, model_names
from .security import setting

app = FastAPI(openapi_url=None)


class Probe(BaseModel):
    key: SecretStr


class GoogleOAuthExchange(BaseModel):
    code: SecretStr
    verifier: SecretStr
    redirect_uri: str


class GoogleBillingCheck(BaseModel):
    refresh_token: SecretStr
    api_key: SecretStr


@app.post("/catalog/{provider}")
async def catalog(provider: str, body: Probe, authorization: str = Header(default="")):
    if (
        not secrets.compare_digest(authorization, "Bearer " + setting("GATEWAY_TOKEN"))
        or provider not in REGISTRY
    ):
        raise HTTPException(403, "forbidden")
    try:
        url, _, key = endpoints(provider, body.key.get_secret_value())
        async with httpx.AsyncClient(
            timeout=12, trust_env=False, follow_redirects=False
        ) as client:
            for endpoint in filter(None, (REGISTRY[provider].identity, url)):
                response = await client.get(
                    endpoint, headers={"Authorization": "Bearer " + key}
                )
                if response.status_code in (401, 403, 402, 429):
                    raise HTTPException(response.status_code, "provider_rejected")
                response.raise_for_status()
            return {
                "data": [
                    {"id": name} for name in model_names(provider, response.json())
                ]
            }
    except (ValueError, TypeError, KeyError, httpx.HTTPError):
        raise HTTPException(502, "discovery_failed") from None


@app.post("/google/oauth/exchange")
def google_oauth_exchange(
    body: GoogleOAuthExchange, authorization: str = Header(default="")
):
    if not secrets.compare_digest(
        authorization, "Bearer " + setting("GATEWAY_TOKEN")
    ):
        raise HTTPException(403, "forbidden")
    try:
        client_id, client_secret = google_billing.oauth_config()
        refresh_token = google_billing.exchange_code(
            body.code.get_secret_value(),
            body.verifier.get_secret_value(),
            body.redirect_uri,
            client_id,
            client_secret,
        )
        return {"refresh_token": refresh_token}
    except google_billing.GoogleCloudError as exc:
        raise HTTPException(409, exc.code) from None


@app.post("/google/billing")
def google_billing_check(
    body: GoogleBillingCheck, authorization: str = Header(default="")
):
    if not secrets.compare_digest(
        authorization, "Bearer " + setting("GATEWAY_TOKEN")
    ):
        raise HTTPException(403, "forbidden")
    try:
        client_id, client_secret = google_billing.oauth_config()
        return google_billing.verify_project_billing(
            body.refresh_token.get_secret_value(),
            body.api_key.get_secret_value(),
            client_id,
            client_secret,
        )
    except google_billing.GoogleCloudError as exc:
        raise HTTPException(409, exc.code) from None


@app.post("/cloudflare/v1/chat/completions")
async def cloudflare_chat(req: Request, authorization: str = Header(default="")):
    """LiteLLM uses one static base; the account-scoped adapter injects the token."""
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "credential_required")
    try:
        _, base, token = endpoints("cloudflare", authorization[7:])
        payload = await req.json()
        if not isinstance(payload, dict) or not MODEL.fullmatch(payload["model"]):
            raise ValueError()
        upstream = {
            k: payload[k]
            for k in ("model", "messages", "max_tokens", "stream", "stream_options")
            if k in payload
        }
    except (KeyError, TypeError, ValueError):
        raise HTTPException(422, "invalid_request") from None
    client = httpx.AsyncClient(timeout=30, trust_env=False, follow_redirects=False)
    try:
        r = await client.send(
            client.build_request(
                "POST",
                base + "/chat/completions",
                headers={"Authorization": "Bearer " + token},
                json=upstream,
            ),
            stream=True,
        )
    except httpx.HTTPError:
        await client.aclose()
        raise HTTPException(502, "provider_unavailable") from None
    if not r.is_success:
        await r.aclose()
        await client.aclose()
        raise HTTPException(
            r.status_code if r.status_code in (401, 403, 402, 429) else 502,
            "provider_rejected",
        )

    async def consume():
        try:
            async for chunk in r.aiter_bytes():
                yield chunk
        finally:
            await r.aclose()
            await client.aclose()

    return StreamingResponse(
        consume(),
        media_type="text/event-stream"
        if upstream.get("stream")
        else "application/json",
    )
