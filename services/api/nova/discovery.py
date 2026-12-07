"""Internal catalog relay; the API has no external network interface."""

import logging
import os
import secrets

import httpx
from fastapi import FastAPI, Header, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, SecretStr

from . import google_billing
from .providers import REGISTRY, endpoints, model_names
from .security import setting

app = FastAPI(openapi_url=None)
# Never emit relay HTTP client diagnostics from the application logger.
logging.getLogger("httpx").disabled = True
logging.getLogger("httpcore").disabled = True
logging.getLogger("google.cloud.api_keys_v2").setLevel(logging.WARNING)


@app.exception_handler(RequestValidationError)
def invalid(_request, _error):
    return JSONResponse({"detail": "invalid_request"}, 422)


class Probe(BaseModel):
    key: SecretStr = Field(min_length=1, max_length=4096)


class GoogleOAuthExchange(BaseModel):
    code: SecretStr = Field(min_length=1, max_length=4096)
    verifier: SecretStr = Field(min_length=43, max_length=128)
    redirect_uri: str


class GoogleBillingCheck(BaseModel):
    refresh_token: SecretStr = Field(min_length=1, max_length=4096)
    api_key: SecretStr = Field(min_length=1, max_length=4096)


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
                headers = (
                    {"X-Goog-Api-Key": key}
                    if provider == "gemini"
                    else {"Authorization": "Bearer " + key}
                )
                response = await client.get(endpoint, headers=headers)
                if response.status_code in (401, 403, 402, 429):
                    raise HTTPException(
                        response.status_code,
                        "provider_rejected",
                        headers={"Retry-After": response.headers["retry-after"]}
                        if "retry-after" in response.headers
                        else None,
                    )
                response.raise_for_status()
            return {
                "data": [
                    {"id": name}
                    for name in model_names(provider, response.json())
                    if name != key and name != body.key.get_secret_value()
                ]
            }
    except (ValueError, TypeError, KeyError, AttributeError, httpx.HTTPError):
        raise HTTPException(502, "discovery_failed") from None


@app.post("/google/oauth/exchange")
def google_oauth_exchange(
    body: GoogleOAuthExchange, authorization: str = Header(default="")
):
    if not secrets.compare_digest(authorization, "Bearer " + setting("GATEWAY_TOKEN")):
        raise HTTPException(403, "forbidden")
    try:
        client_id, client_secret = google_billing.oauth_config()
        expected = google_billing.redirect_uri(os.environ["PUBLIC_ORIGIN"])
        if body.redirect_uri != expected:
            raise google_billing.GoogleCloudError("google_cloud_redirect_invalid")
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
    if not secrets.compare_digest(authorization, "Bearer " + setting("GATEWAY_TOKEN")):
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
