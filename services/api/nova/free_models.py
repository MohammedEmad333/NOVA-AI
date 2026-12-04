"""Conservative free-tier eligibility rules.

A model is eligible only when its provider has an explicit free variant or the
credential owner attests that the provider account is on its non-billed Free tier.
Unknown pricing is never treated as free.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class FreeModel:
    kind: str
    source: str


# Rechecked 2026-12-04 against the providers' published free-tier catalogs.
# OpenRouter :free variants do not require a funded balance. Other $0 models
# may still require credits, so they are deliberately excluded.
FREE_PROVIDERS = {
    "openrouter": {
        "requires_confirmation": False,
        "label": "Free variants only",
        "source": "https://openrouter.ai/collections/free-models",
    },
    "groq": {
        "requires_confirmation": True,
        "label": "Groq Free tier account only",
        "source": "https://console.groq.com/docs/billing-faqs",
    },
    "gemini": {
        "requires_confirmation": True,
        "label": "Gemini Free tier account only",
        "source": "https://ai.google.dev/gemini-api/docs/pricing",
    },
}

# Chat-capable models listed in Groq's published Free-tier rate-limit table.
# Other models remain hidden until the allowlist is reviewed and updated.
GROQ_FREE_CHAT_MODELS = frozenset(
    {
        "openai/gpt-oss-120b",
        "openai/gpt-oss-20b",
        "openai/gpt-oss-safeguard-20b",
        "qwen/qwen3.8-27b",
    }
)

# These models explicitly list free input and output on Google's pricing page.
# Multimodal Live/TTS/image-only models are excluded from NOVA's text chat UI.
GEMINI_FREE_CHAT_MODELS = frozenset(
    {
        "gemini-3.8-flash",
        "gemini-3.1-flash-lite",
        "gemini-4-hydrogen",
    }
)

# OpenRouter exposes other free-priced model types (embedding, reranking and
# tool-call-only models). NOVA's current chat contract supports text chat only.
OPENROUTER_NON_CHAT_FREE_MODELS = frozenset(
    {
        "scaledown/toolcall:free",
        "respan/span-01-lite:free",
        "nvidia/nemotron-3.5-embed-1b:free",
        "nvidia/nemotron-3.5-embed-8b:free",
        "nvidia/nemotron-3.5-rerank-8b:free",
    }
)

PROVIDER_PRIORITY = {
    "groq": 10,
    "gemini": 20,
    "openrouter": 30,
}

MAX_FREE_ATTEMPTS = 4


def normalize_model(provider: str, remote_id: str) -> str:
    if provider == "gemini":
        return remote_id.removeprefix("models/")
    return remote_id


def classify_free_model(
    provider: str, remote_id: str, free_tier_confirmed: bool
) -> FreeModel | None:
    model = normalize_model(provider, remote_id)

    if provider == "openrouter":
        if model.endswith(":free") and model not in OPENROUTER_NON_CHAT_FREE_MODELS:
            return FreeModel("no_billing_required", "openrouter-free-variant")
        return None

    if not free_tier_confirmed:
        return None

    if provider == "groq" and model in GROQ_FREE_CHAT_MODELS:
        return FreeModel("free_tier_quota", "groq-free-tier-2026-12")

    if provider == "gemini" and model in GEMINI_FREE_CHAT_MODELS:
        return FreeModel("free_tier_quota", "gemini-free-tier-2026-12")

    return None


def filter_free_models(
    provider: str, remote_ids: list[str], free_tier_confirmed: bool
) -> list[str]:
    return sorted(
        model
        for model in set(remote_ids)
        if classify_free_model(provider, model, free_tier_confirmed) is not None
    )


def free_provider_metadata(provider: str) -> dict:
    policy = FREE_PROVIDERS.get(provider)
    return {
        "free_supported": policy is not None,
        "free_tier_confirmation_required": bool(
            policy and policy["requires_confirmation"]
        ),
        "free_policy": policy["label"] if policy else "not_supported",
    }


def credential_is_free_eligible(provider: str, confirmed: bool) -> bool:
    policy = FREE_PROVIDERS.get(provider)
    if not policy:
        return False
    return not policy["requires_confirmation"] or confirmed
