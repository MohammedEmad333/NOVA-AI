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


def test_attestation_alone_cannot_enable_account_priced_inference():
    for provider, model in [
        ("groq", "openai/gpt-oss-120b"),
        ("gemini", "gemini-3.8-flash"),
    ]:
        for confirmed in (True, False):
            assert classify_free_model(provider, model, confirmed) is None


def test_openrouter_requires_free_variant_and_excludes_non_chat_models():
    assert classify_free_model(
        "openrouter", "nvidia/nemotron-3-ultra-550b-a55b:free", False
    )
    assert (
        classify_free_model("openrouter", "nvidia/nemotron-3-ultra-550b-a55b", False)
        is None
    )
    assert (
        classify_free_model("openrouter", "nvidia/nemotron-3.5-embed-1b:free", False)
        is None
    )


def test_filter_never_promotes_unknown_pricing():
    assert (
        filter_free_models(
            "groq",
            ["openai/gpt-oss-120b", "unknown/model", "openai/gpt-oss-20b"],
            True,
        )
        == []
    )


def test_auto_attempt_count_is_three():
    assert MAX_FREE_ATTEMPTS == 3


def test_live_openrouter_metadata_must_confirm_zero_pricing_and_text_output():
    from nova.providers import model_names

    good = {
        "id": "nvidia/nemotron-3.5-lightning:free",
        "pricing": {"prompt": "0", "completion": "0"},
        "architecture": {"output_modalities": ["text"]},
    }
    assert model_names("openrouter", {"data": [good]}) == [good["id"]]
    for invalid in [
        {"pricing": {}},
        {"pricing": {"prompt": "unknown", "completion": "0"}},
        {"pricing": {"prompt": "0", "completion": "1"}},
        {"architecture": {"output_modalities": ["embeddings"]}},
        {"id": "unknown/chat:free"},
    ]:
        assert model_names("openrouter", {"data": [good | invalid]}) == []
