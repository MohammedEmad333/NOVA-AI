"""Server-owned free inference policy and reviewed model identifiers."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class FreeModel:
    kind: str
    source: str


PROVIDER_PRIORITY = {
    "groq": 10,
    "gemini": 20,
    "openrouter": 30,
    "zai": 35,
    "cloudflare": 40,
}
FREE_PROVIDERS = frozenset(PROVIDER_PRIORITY)
MAX_FREE_ATTEMPTS = 3


def grant_days(value):
    """Days a model verification stays fresh: NOVA_MODEL_GRANT_DAYS, default 7, 1 to 30."""
    try:
        days = int(value)
    except (TypeError, ValueError):
        return 7
    return min(max(days, 1), 30)


# Freshness only orders candidates and labels status. Every turn still re-checks the
# free allowlist, local pricing, the live provider catalog and Google billing, and an
# expired grant is renewed by the turn's own successful reply (re-verified in chat).
MODEL_GRANT_TTL = grant_days(os.environ.get("NOVA_MODEL_GRANT_DAYS", "7")) * 86400
# Reasoning models think before answering. Nemotron 3.5 Lightning returned no
# text at 32 tokens and answered at 256 in a live check on 2026-12-17.
VERIFY_MAX_TOKENS = 256

# Only standard text chat on these exact IDs is in scope.
# https://aistudio.google.com/docs/pricing#gemini-3.1-flash-lite
GEMINI_FREE_CHAT_MODELS = frozenset({"gemini-3.1-flash-lite"})

# Explicit chat variants reviewed against the provider collection on 2026-12-04.
OPENROUTER_ENDPOINTS = {
    "nvidia/nemotron-3-ultra-550b-a55b:free": "nvidia",
    "nvidia/nemotron-3.5-super-vl:free": "nvidia",
    "nvidia/nemotron-3.5-lightning:free": "nvidia/nvfp4",
}
OPENROUTER_FREE_CHAT_MODELS = frozenset(OPENROUTER_ENDPOINTS)

# Listed as Free in the official pricing table, reviewed on 2026-12-17.
# Similarly named FlashX and GLM-5.x Flash models are paid and stay excluded.
# https://docs.z.ai/guides/overview/pricing
ZAI_FREE_CHAT_MODELS = frozenset({"glm-4.7-flash", "glm-4.5-flash"})
ZERO_PRICE_PROVIDERS = frozenset({"openrouter", "zai"})


def classify_free_model(provider: str, remote_id: str) -> FreeModel | None:
    if provider == "openrouter" and remote_id in OPENROUTER_FREE_CHAT_MODELS:
        return FreeModel("no_billing_required", "openrouter-free-variant")
    if provider == "zai" and remote_id in ZAI_FREE_CHAT_MODELS:
        return FreeModel("no_billing_required", "zai-free-model")
    if provider == "gemini" and remote_id in GEMINI_FREE_CHAT_MODELS:
        return FreeModel("project_check_required", "gemini-standard-free-tier")
    return None


def billing_policy(provider: str) -> str:
    return {
        "openrouter": "zero_price_variant",
        "zai": "free_model_price",
        "gemini": "google_project_verification",
    }.get(provider, "billing_verification_unavailable")


def free_provider_metadata(provider: str) -> dict:
    return {
        "free_supported": provider in ZERO_PRICE_PROVIDERS or provider == "gemini",
        "free_tier_confirmation_required": False,
        "free_policy": billing_policy(provider),
    }
