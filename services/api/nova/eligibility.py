"""Per-request checks for settings, probes and inference."""

import logging
from types import SimpleNamespace

from fastapi import HTTPException

from . import free_models
from .gateway import discovery_request
from .google_billing import PROJECT_NUMBER
from .schema_v2 import google_cloud_links
from .security import unseal

TOKEN_BINDING = "gemini-google-oauth"
logger = logging.getLogger("uvicorn.error")


def log_rejection(provider, reason):
    logger.info("free_inference_rejected provider=%s reason=%s", provider, reason)


def deny(provider, reason, status=409):
    log_rejection(provider, reason)
    raise HTTPException(status, reason)


def google_link(db, credential):
    return db.execute(
        google_cloud_links.select().where(
            google_cloud_links.c.credential == credential.id,
            google_cloud_links.c.owner == credential.owner,
        )
    ).one_or_none()


def inspect_google_project(secret, refresh):
    try:
        result = discovery_request(
            "/google/billing", {"api_key": secret, "refresh_token": refresh}
        )
    except HTTPException:
        deny("gemini", "provider_billing_verification_unavailable")
    if (
        not isinstance(result, dict)
        or not isinstance(result.get("project_number"), str)
        or not PROJECT_NUMBER.fullmatch(result["project_number"])
        or type(result.get("billing_enabled")) is not bool
        or type(result.get("billing_account_linked")) is not bool
    ):
        deny("gemini", "provider_billing_verification_unavailable")
    return result


def project_is_free(result):
    return (
        result["billing_enabled"] is False and result["billing_account_linked"] is False
    )


def require_billable_policy(db, credential):
    if credential.provider in free_models.ZERO_PRICE_PROVIDERS:
        return None
    if credential.provider != "gemini":
        deny(credential.provider, "provider_billing_verification_unavailable")
    link = google_link(db, credential)
    if link is None:
        deny("gemini", "provider_billing_verification_required")
    return link


def require_free_project(link, credential, secret):
    if link is None:
        return
    refresh = unseal(
        SimpleNamespace(
            owner=credential.owner,
            provider=TOKEN_BINDING,
            id=credential.id,
            sealed=link.sealed_refresh_token,
        )
    )
    result = inspect_google_project(secret, refresh)
    if result["project_number"] != link.project_number:
        deny("gemini", "google_cloud_project_changed")
    if not project_is_free(result):
        deny("gemini", "google_cloud_billing_linked")
    return result


def require_catalog_model(credential, adapter, secret, model):
    if not free_models.classify_free_model(credential.provider, model):
        deny(credential.provider, "model_not_free", 422)
    if model not in adapter.catalog(secret):
        deny(credential.provider, "free_model_unavailable")
