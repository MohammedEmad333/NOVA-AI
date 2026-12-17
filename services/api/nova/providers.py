"""Approved destinations. No endpoint or routing option is accepted from clients."""

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from .free_models import ZAI_FREE_CHAT_MODELS, classify_free_model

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
    "zai": Provider("https://api.z.ai/api/paas/v4"),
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
    if provider == "gemini":
        return (
            "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000",
            base,
            secret,
        )
    return base + "/models", base, secret


def openrouter_free_chat(item):
    if not isinstance(item.get("id"), str) or not classify_free_model(
        "openrouter", item["id"]
    ):
        return False
    architecture = item.get("architecture")
    prices = item.get("pricing")
    if not isinstance(architecture, dict) or not isinstance(prices, dict):
        return False
    if (
        not isinstance(architecture.get("output_modalities"), list)
        or "text" not in architecture["output_modalities"]
        or not {"prompt", "completion"} <= prices.keys()
    ):
        return False
    try:
        return all(Decimal(str(value)).is_zero() for value in prices.values())
    except InvalidOperation:
        return False


def model_names(provider, payload):
    if provider == "gemini":
        data = payload["models"]
        if not isinstance(data, list):
            raise ValueError("invalid catalog")
        data = [
            {"id": item["name"].removeprefix("models/")}
            for item in data
            if isinstance(item, dict)
            and isinstance(item.get("name"), str)
            and isinstance(item.get("supportedGenerationMethods"), list)
            and "generateContent" in item["supportedGenerationMethods"]
        ]
    else:
        data = payload["result" if provider == "cloudflare" else "data"]
    if not isinstance(data, list):
        raise ValueError("invalid catalog")
    field = "name" if provider == "cloudflare" else "id"
    # Z.ai's /models omits its free Flash models (checked with a live key on
    # 2026-12-17). A successful listing proves the key works, so the reviewed
    # free IDs are added here and each one is still probed before use.
    extra = ZAI_FREE_CHAT_MODELS if provider == "zai" else frozenset()
    return sorted(
        extra
        | {
            m[field]
            for m in data
            if isinstance(m, dict)
            and isinstance(m.get(field), str)
            and MODEL.fullmatch(m[field])
            and (provider != "openrouter" or openrouter_free_chat(m))
            and ".." not in m[field]
        }
    )
