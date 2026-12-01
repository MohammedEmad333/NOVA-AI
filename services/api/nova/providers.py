"""Approved destinations. No endpoint or routing option is accepted from clients."""

import re
from dataclasses import dataclass

MODEL = re.compile(r"[@a-zA-Z0-9][@a-zA-Z0-9_./:-]{0,179}")


@dataclass(frozen=True)
class Provider:
    base: str
    identity: str | None = None


REGISTRY = {
    "groq": Provider("https://api.groq.com/openai/v1"),
    "gemini": Provider("https://generativelanguage.googleapis.com/v1beta/openai"),
    "cerebras": Provider("https://api.cerebras.ai/v1"),
    "openrouter": Provider(
        "https://openrouter.ai/api/v1", "https://openrouter.ai/api/v1/key"
    ),
    "nvidia": Provider("https://integrate.api.nvidia.com/v1"),
    "huggingface": Provider(
        "https://router.huggingface.co/v1", "https://huggingface.co/api/whoami-v2"
    ),
    "cloudflare": Provider("https://api.cloudflare.com/client/v4/accounts"),
}


def endpoints(provider, secret):
    base = REGISTRY[provider].base
    if provider == "cloudflare":
        account, sep, secret = secret.partition(":")
        if not sep or not re.fullmatch("[0-9a-f]{32}", account) or not secret:
            raise ValueError("Cloudflare requires account_id:token")
        base += "/" + account + "/ai"
        return (
            base + "/models/search?task=Text%20Generation&per_page=100",
            base + "/v1",
            secret,
        )
    return base + "/models", base, secret


def model_names(provider, payload):
    data = payload["result" if provider == "cloudflare" else "data"]
    field = "name" if provider == "cloudflare" else "id"
    return sorted(
        {
            m[field]
            for m in data
            if isinstance(m, dict)
            and isinstance(m.get(field), str)
            and MODEL.fullmatch(m[field])
            and ".." not in m[field]
        }
    )
