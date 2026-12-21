"""Only fixed destinations and registry model identifiers reach the network."""

import asyncio
import json
from email.utils import format_datetime, parsedate_to_datetime
from typing import Protocol

import httpx
from fastapi import HTTPException

from .free_models import OPENROUTER_ENDPOINTS, classify_free_model
from .providers import REGISTRY, endpoints
from .security import setting

CHAT_URL = "http://gateway:4000/v1/chat/completions"


class Adapter(Protocol):
    def catalog(self, key: str) -> list[str]: ...
    def infer(
        self, key: str, model: str, messages: list[dict]
    ) -> tuple[str, int | None, int | None]: ...


# Provider failures go out as 503, not 502/504: Cloudflare replaces origin 502 and 504
# responses with its own error page, so the client would lose the JSON error code.
UPSTREAM_FAILURE = 503


def quota_headers(headers):
    retry_after = headers.get("retry-after")
    if not retry_after or len(retry_after) > 64:
        return None
    if retry_after.isascii() and retry_after.isdecimal():
        return {"Retry-After": str(min(int(retry_after), 86400))}
    try:
        date = parsedate_to_datetime(retry_after)
        return {"Retry-After": format_datetime(date, usegmt=True)}
    except (TypeError, ValueError, OverflowError):
        return None


def request(method, url, **kw):
    try:
        with httpx.Client(
            timeout=35, trust_env=False, follow_redirects=False
        ) as client:
            response = client.request(method, url, **kw)
        if response.status_code in (401, 403):
            raise HTTPException(422, "credential_rejected")
        if response.status_code in (402, 429):
            raise HTTPException(
                429,
                "provider_quota_or_rate_limit",
                headers=quota_headers(response.headers),
            )
        response.raise_for_status()
        return response.json()
    except httpx.TimeoutException:
        raise HTTPException(UPSTREAM_FAILURE, "provider_timeout") from None
    except (httpx.HTTPError, ValueError):
        raise HTTPException(UPSTREAM_FAILURE, "provider_unavailable") from None


def discovery_request(path, payload):
    return request(
        "POST",
        "http://discovery:8000" + path,
        headers={"Authorization": "Bearer " + setting("GATEWAY_TOKEN")},
        json=payload,
    )


class CompatibleAdapter:
    def __init__(self, provider):
        self.provider = provider

    def payload(self, key, model, messages, max_tokens=1024):
        endpoints(self.provider, key)
        if classify_free_model(self.provider, model) is None:
            raise HTTPException(409, "model_not_free")
        data = {
            "model": self.provider + "/" + model,
            "api_key": key,
            "messages": messages,
            "disable_fallbacks": True,
            "num_retries": 0,
            "max_tokens": max_tokens,
        }
        if self.provider == "zai":
            # No built-in tools are sent: Z.ai bills web search separately.
            data["extra_body"] = {"thinking": {"type": "disabled"}}
        if self.provider == "openrouter":
            data["extra_body"] = {
                "provider": {
                    "order": [OPENROUTER_ENDPOINTS[model]],
                    "only": [OPENROUTER_ENDPOINTS[model]],
                    "allow_fallbacks": False,
                    "max_price": {"prompt": 0, "completion": 0},
                },
                "plugins": [
                    {"id": plugin, "enabled": False}
                    for plugin in ("web", "file-parser", "response-healing")
                ],
            }
        return data

    async def stream(self, key, model, messages):
        payload = self.payload(key, model, messages)
        payload.update(stream=True, stream_options={"include_usage": True})
        try:
            async with (
                asyncio.timeout(90),
                httpx.AsyncClient(
                    timeout=httpx.Timeout(25, connect=5), trust_env=False
                ) as client,
            ):
                async with client.stream(
                    "POST",
                    CHAT_URL,
                    headers={"Authorization": "Bearer " + setting("GATEWAY_TOKEN")},
                    json=payload,
                ) as res:
                    if res.status_code in (401, 403):
                        raise HTTPException(422, "credential_rejected")
                    if res.status_code in (402, 429):
                        raise HTTPException(
                            429,
                            "provider_quota_or_rate_limit",
                            headers=quota_headers(res.headers),
                        )
                    res.raise_for_status()
                    async for line in res.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        chunk = line[5:].strip()
                        if chunk == "[DONE]":
                            return
                        data = json.loads(chunk)
                        if "error" in data:
                            error = data["error"]
                            code = (
                                error.get("code") if isinstance(error, dict) else None
                            )
                            if code in (402, 429, "402", "429"):
                                raise HTTPException(
                                    429,
                                    "provider_quota_or_rate_limit",
                                    headers=quota_headers(res.headers),
                                )
                            if code in (401, 403, "401", "403"):
                                raise HTTPException(422, "credential_rejected")
                            raise ValueError("upstream error")
                        choices = data.get("choices") or []
                        piece = (
                            choices[0].get("delta", {}).get("content")
                            if choices
                            else None
                        )
                        if piece is not None and not isinstance(piece, str):
                            raise ValueError("bad delta")
                        yield piece or "", data.get("usage") or {}
                    raise ValueError("incomplete stream")
        except (httpx.TimeoutException, TimeoutError):
            raise HTTPException(UPSTREAM_FAILURE, "provider_timeout") from None
        except (
            httpx.HTTPError,
            ValueError,
            KeyError,
            IndexError,
            AttributeError,
            TypeError,
        ):
            raise HTTPException(UPSTREAM_FAILURE, "provider_unavailable") from None

    def catalog(self, key):
        data = discovery_request("/catalog/" + self.provider, {"key": key})
        try:
            return [item["id"] for item in data["data"] if isinstance(item["id"], str)]
        except (KeyError, TypeError):
            raise HTTPException(UPSTREAM_FAILURE, "provider_invalid_response") from None

    def infer(self, key, model, messages, max_tokens=1024):
        data = request(
            "POST",
            CHAT_URL,
            headers={"Authorization": "Bearer " + setting("GATEWAY_TOKEN")},
            json=self.payload(key, model, messages, max_tokens),
        )
        try:
            content = data["choices"][0]["message"]["content"]
            if not isinstance(content, str) or len(content) > 100000:
                raise ValueError()
            usage = data.get("usage") or {}
            counts = [usage.get(k) for k in ("prompt_tokens", "completion_tokens")]
            if any(
                v is not None and (type(v) is not int or not 0 <= v < 2**31)
                for v in counts
            ):
                raise ValueError()
            return content, *counts
        except (IndexError, TypeError, KeyError, ValueError, AttributeError):
            raise HTTPException(UPSTREAM_FAILURE, "provider_invalid_response") from None


adapters: dict[str, Adapter] = {name: CompatibleAdapter(name) for name in REGISTRY}
