"""Only fixed destinations and registry model identifiers reach the network."""

from typing import Protocol

import httpx
from fastapi import HTTPException

from .security import setting


class Adapter(Protocol):
    def catalog(self, key: str) -> list[str]: ...
    def infer(
        self, key: str, model: str, messages: list[dict]
    ) -> tuple[str, int | None, int | None]: ...


def request(method, url, **kw):
    try:
        with httpx.Client(
            timeout=35, trust_env=False, follow_redirects=False
        ) as client:
            response = client.request(method, url, **kw)
        if response.status_code in (401, 403):
            raise HTTPException(422, "credential_rejected")
        if response.status_code in (402, 429):
            raise HTTPException(429, "provider_quota_or_rate_limit")
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "provider_unavailable") from None


class Groq:
    def catalog(self, key):
        data = request(
            "GET",
            "https://api.groq.com/openai/v1/models",
            headers={"Authorization": "Bearer " + key},
        )
        try:
            return [item["id"] for item in data["data"] if isinstance(item["id"], str)]
        except (KeyError, TypeError):
            raise HTTPException(502, "provider_invalid_response") from None

    def infer(self, key, model, messages):
        data = request(
            "POST",
            "http://gateway:4000/v1/chat/completions",
            headers={"Authorization": "Bearer " + setting("GATEWAY_TOKEN")},
            json={
                "model": "groq/" + model,
                "api_key": key,
                "messages": messages,
                "disable_fallbacks": True,
                "num_retries": 0,
                "max_tokens": 1024,
            },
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
            raise HTTPException(502, "provider_invalid_response") from None


adapters: dict[str, Adapter] = {"groq": Groq()}
