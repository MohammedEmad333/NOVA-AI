from nova.free_models import (
    FREE_PROVIDERS,
    MAX_FREE_ATTEMPTS,
    classify_free_model,
    credential_is_free_eligible,
    filter_free_models,
)


def test_only_supported_free_providers_are_eligible():
    assert set(FREE_PROVIDERS) == {"gemini", "groq", "openrouter"}
    assert not credential_is_free_eligible("groq", False)
    assert credential_is_free_eligible("groq", True)
    assert not credential_is_free_eligible("nvidia", True)


def test_groq_allowlist_requires_free_tier_attestation():
    assert classify_free_model("groq", "openai/gpt-oss-120b", False) is None
    assert classify_free_model("groq", "openai/gpt-oss-120b", True)
    assert classify_free_model("groq", "unknown/model", True) is None


def test_gemini_allowlist_requires_free_tier_attestation():
    assert classify_free_model("gemini", "gemini-3.8-flash", False) is None
    assert classify_free_model("gemini", "gemini-3.8-flash", True)
    assert classify_free_model("gemini", "models/gemini-3.6-flash", True)
    assert classify_free_model("gemini", "gemini-3.1-pro-preview", True) is None


def test_openrouter_requires_free_variant_and_excludes_non_chat_models():
    assert classify_free_model("openrouter", "nvidia/nemotron-3-ultra:free", False)
    assert classify_free_model("openrouter", "nvidia/nemotron-3-ultra", False) is None
    assert classify_free_model(
        "openrouter", "nvidia/nemotron-3.5-embed-1b:free", False
    ) is None


def test_filter_never_promotes_unknown_pricing():
    assert filter_free_models(
        "groq",
        ["openai/gpt-oss-120b", "unknown/model", "openai/gpt-oss-20b"],
        True,
    ) == ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]


def test_auto_attempt_count_is_three():
    assert MAX_FREE_ATTEMPTS == 3
