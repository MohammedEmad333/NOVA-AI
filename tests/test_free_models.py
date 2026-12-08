import pytest
from fastapi import HTTPException
from nova import eligibility
from nova.free_models import MAX_FREE_ATTEMPTS, classify_free_model


@pytest.mark.parametrize("provider", ["groq", "cloudflare", "cerebras", "nvidia"])
def test_unverifiable_account_pricing_cannot_enable_inference(provider):
    from types import SimpleNamespace

    with pytest.raises(
        HTTPException, match="provider_billing_verification_unavailable"
    ):
        eligibility.require_billable_policy(None, SimpleNamespace(provider=provider))
    assert classify_free_model(provider, "synthetic") is None


def test_models_must_be_explicitly_approved():
    assert (
        classify_free_model("gemini", "gemini-3.1-flash-lite").kind
        == "project_check_required"
    )
    assert classify_free_model("gemini", "gemini-3.1-pro-preview") is None
    assert classify_free_model("openrouter", "nvidia/nemotron-3.5-lightning:free")
    assert classify_free_model("openrouter", "nvidia/nemotron-3.5-lightning") is None
    assert (
        classify_free_model("openrouter", "nvidia/nemotron-3.5-embed-1b:free") is None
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
