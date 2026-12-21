import pytest
from fastapi import HTTPException
from nova import eligibility, free_models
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
    for model in ("glm-4.7-flash", "glm-4.5-flash"):
        assert classify_free_model("zai", model).kind == "no_billing_required"
    # Paid look-alikes and the vision model stay out of scope.
    for model in ("glm-4.7-flashx", "glm-5.3-flash", "glm-5.3-flashx", "glm-4.6v-flash", "GLM-4.7-Flash"):
        assert classify_free_model("zai", model) is None
    assert classify_free_model("openrouter", "glm-4.7-flash") is None


def test_zai_requests_send_no_tools_and_disable_thinking():
    from nova.gateway import adapters

    payload = adapters["zai"].payload("synthetic", "glm-4.7-flash", [{"role": "user", "content": "hi"}])
    assert payload["model"] == "zai/glm-4.7-flash"
    assert payload["extra_body"] == {"thinking": {"type": "disabled"}}
    assert "tools" not in payload and "tool_choice" not in payload
    with pytest.raises(HTTPException, match="model_not_free"):
        adapters["zai"].payload("synthetic", "glm-4.7-flashx", [])


def test_zai_catalog_adds_reviewed_free_models_missing_from_listing():
    from nova.providers import model_names

    # Shape returned by the live endpoint: free Flash models are not listed.
    live = {"object": "list", "data": [{"id": "glm-5.3-flash"}, {"id": "glm-5.3-flashx"}]}
    assert model_names("zai", live) == [
        "glm-4.5-flash", "glm-4.7-flash", "glm-5.3-flash", "glm-5.3-flashx"
    ]
    assert "glm-4.7-flash" not in model_names("groq", live)
    with pytest.raises(KeyError):
        model_names("zai", {"error": "denied"})


def test_zai_policy_needs_no_billing_link():
    from types import SimpleNamespace

    assert eligibility.require_billable_policy(None, SimpleNamespace(provider="zai")) is None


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


def test_reasoning_reply_without_text_is_not_a_successful_probe(monkeypatch):
    from nova import gateway

    # Live shape from nemotron-3.5-lightning:free when thinking used the whole budget.
    cut_off = {
        "choices": [{"message": {"content": None, "reasoning": "..."}, "finish_reason": "length"}],
        "usage": {"prompt_tokens": 7, "completion_tokens": 32},
    }
    monkeypatch.setattr(gateway, "request", lambda *args, **kwargs: cut_off)
    with pytest.raises(HTTPException, match="provider_invalid_response"):
        gateway.adapters["openrouter"].infer(
            "synthetic", "nvidia/nemotron-3.5-lightning:free", [], max_tokens=32
        )


def test_verification_budget_leaves_room_for_reasoning():
    from nova.free_models import VERIFY_MAX_TOKENS

    assert 256 <= VERIFY_MAX_TOKENS <= 1024


def test_grant_days_defaults_to_a_week_and_is_bounded():
    assert free_models.grant_days(None) == 7
    assert free_models.grant_days("not-a-number") == 7
    assert free_models.grant_days("0") == 1
    assert free_models.grant_days("14") == 14
    assert free_models.grant_days("365") == 30
    assert free_models.MODEL_GRANT_TTL == 7 * 86400
