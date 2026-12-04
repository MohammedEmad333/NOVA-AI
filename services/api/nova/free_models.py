"""Conservative allowlist for models that can be used without provider billing.

OpenRouter is restricted to explicit :free variants. Groq and Gemini require
the credential owner to attest that the key belongs to that provider's Free
tier; their account-dependent models are withheld from inference.
Unknown models are excluded.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class FreeModel:
    kind: str
    source: str


FREE_PROVIDERS = {
    "openrouter": {
        "requires_confirmation": False,
        "label": "OpenRouter :free variants only",
        "source": "https://openrouter.ai/collections/free-models",
    },
    "groq": {
        "requires_confirmation": True,
        "label": "Groq Free tier attestation required; inference unavailable until billing can be verified",
        "source": "https://console.groq.com/docs/rate-limits",
    },
    "gemini": {
        "requires_confirmation": True,
        "label": "Gemini Free tier attestation required; inference unavailable until billing can be verified",
        "source": "https://ai.google.dev/gemini-api/docs/pricing",
    },
}

# Explicit chat variants reviewed against the provider collection on 2026-12-04.
# Discovery must still find the exact variant for the user's credential.
OPENROUTER_FREE_CHAT_MODELS = frozenset(
    {
        "nvidia/nemotron-3-ultra-550b-a55b:free",
        "nvidia/nemotron-3.5-super-vl:free",
        "nvidia/nemotron-3.5-lightning:free",
    }
)

PROVIDER_PRIORITY = {
    "groq": 10,
    "gemini": 20,
    "openrouter": 30,
}

MAX_FREE_ATTEMPTS = 3


def classify_free_model(
    provider: str, remote_id: str, free_tier_confirmed: bool
) -> FreeModel | None:
    if (
        provider == "openrouter"
        and remote_id.endswith(":free")
        and remote_id in OPENROUTER_FREE_CHAT_MODELS
    ):
        return FreeModel("no_billing_required", "openrouter-free-variant")
    # Groq and Gemini pricing depends on the organization/project. A saved
    # attestation cannot constrain an upgraded key at the time of inference.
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
    return bool(policy and (not policy["requires_confirmation"] or confirmed))
