"""Google OAuth and Cloud Billing checks for Gemini Free-tier eligibility.

External requests are executed only by the isolated discovery service, which has
egress. The API service uses this module only for URL/state generation.
"""

import base64
import hashlib
import json
import os
import re
import secrets
from urllib.parse import urlencode

import httpx

from .security import digest

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
LOOKUP_URL = "https://apikeys.googleapis.com/v2/keys:lookupKey"
BILLING_URL = "https://cloudbilling.googleapis.com/v1/projects/{}/billingInfo"
SCOPES = (
    "https://www.googleapis.com/auth/cloud-platform.read-only",
    "https://www.googleapis.com/auth/cloud-billing.readonly",
)
STATE_PREFIX = "nova:google-cloud-oauth:"
STATE_TTL = 600
PROJECT_NUMBER = re.compile(r"^[0-9]{1,20}$")


class GoogleCloudError(Exception):
    """A safe, non-sensitive Google verification failure."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def optional_setting(name):
    if not os.getenv(name) and not os.getenv(name + "_FILE"):
        return ""
    from .security import setting

    return setting(name)


def oauth_client_id():
    client_id = optional_setting("GOOGLE_OAUTH_CLIENT_ID")
    if not client_id:
        raise GoogleCloudError("google_cloud_oauth_unconfigured")
    return client_id


def oauth_config():
    client_id = oauth_client_id()
    client_secret = optional_setting("GOOGLE_OAUTH_CLIENT_SECRET")
    if not client_secret:
        raise GoogleCloudError("google_cloud_oauth_unconfigured")
    return client_id, client_secret


def redirect_uri(origin):
    return (
        optional_setting("GOOGLE_OAUTH_REDIRECT_URI")
        or origin.rstrip("/") + "/api/google-cloud/oauth/callback"
    )


def create_authorization_url(cache, owner, credential, client_id, callback_uri):
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()
    ).rstrip(b"=").decode()
    payload = json.dumps(
        {"owner": owner, "credential": credential, "verifier": verifier},
        separators=(",", ":"),
    )
    stored = cache.set(STATE_PREFIX + digest(state), payload, ex=STATE_TTL, nx=True)
    if not stored:
        raise GoogleCloudError("google_cloud_oauth_unavailable")
    params = {
        "client_id": client_id,
        "redirect_uri": callback_uri,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    return AUTH_URL + "?" + urlencode(params)


def consume_authorization_state(cache, state):
    if not isinstance(state, str) or not 32 <= len(state) <= 256:
        raise GoogleCloudError("google_cloud_oauth_state_invalid")
    key = STATE_PREFIX + digest(state)
    script = (
        "local value=redis.call('GET',KEYS[1]); "
        "if value then redis.call('DEL',KEYS[1]); end; return value"
    )
    raw = cache.eval(script, 1, key)
    if not raw:
        raise GoogleCloudError("google_cloud_oauth_state_expired")
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError):
        raise GoogleCloudError("google_cloud_oauth_state_invalid") from None
    if not all(
        isinstance(payload.get(field), str) and payload[field]
        for field in ("owner", "credential", "verifier")
    ):
        raise GoogleCloudError("google_cloud_oauth_state_invalid")
    return payload


def _request_json(method, url, **kwargs):
    try:
        with httpx.Client(
            timeout=httpx.Timeout(10, connect=4),
            trust_env=False,
            follow_redirects=False,
        ) as client:
            response = client.request(method, url, **kwargs)
        if response.status_code in (401, 403):
            raise GoogleCloudError("google_cloud_access_denied")
        if response.status_code == 404:
            raise GoogleCloudError("google_cloud_project_unavailable")
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise GoogleCloudError("google_cloud_invalid_response")
        return data
    except GoogleCloudError:
        raise
    except (httpx.HTTPError, ValueError, TypeError):
        raise GoogleCloudError("google_cloud_verification_unavailable") from None


def exchange_code(code, verifier, callback_uri, client_id, client_secret):
    data = _request_json(
        "POST",
        TOKEN_URL,
        data={
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": callback_uri,
            "grant_type": "authorization_code",
            "code_verifier": verifier,
        },
        headers={"Accept": "application/json"},
    )
    access_token = data.get("access_token")
    refresh_token = data.get("refresh_token")
    if not isinstance(access_token, str) or not access_token:
        raise GoogleCloudError("google_cloud_token_exchange_failed")
    if not isinstance(refresh_token, str) or not refresh_token:
        raise GoogleCloudError("google_cloud_reconnect_required")
    return refresh_token


def refresh_access_token(refresh_token, client_id, client_secret):
    data = _request_json(
        "POST",
        TOKEN_URL,
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
        headers={"Accept": "application/json"},
    )
    access_token = data.get("access_token")
    if not isinstance(access_token, str) or not access_token:
        raise GoogleCloudError("google_cloud_reconnect_required")
    return access_token


def project_billing_info(access_token, api_key):
    if not isinstance(api_key, str) or not api_key:
        raise GoogleCloudError("google_cloud_key_unavailable")
    lookup = _request_json(
        "GET",
        LOOKUP_URL,
        params={"keyString": api_key},
        headers={"Authorization": "Bearer " + access_token},
    )
    parent = lookup.get("parent")
    match = (
        re.fullmatch(r"projects/([0-9]{1,20})/locations/global", parent)
        if isinstance(parent, str)
        else None
    )
    if not match:
        raise GoogleCloudError("google_cloud_project_unavailable")
    project_number = match.group(1)
    billing = _request_json(
        "GET",
        BILLING_URL.format(project_number),
        headers={"Authorization": "Bearer " + access_token},
    )
    enabled = billing.get("billingEnabled")
    billing_account = billing.get("billingAccountName")
    if type(enabled) is not bool or not isinstance(billing_account, str):
        raise GoogleCloudError("google_cloud_invalid_response")
    if enabled and not billing_account:
        raise GoogleCloudError("google_cloud_invalid_response")
    return project_number, enabled, bool(billing_account)


def verify_project_billing(refresh_token, api_key, client_id, client_secret):
    access_token = refresh_access_token(refresh_token, client_id, client_secret)
    project_number, billing_enabled, billing_account_linked = project_billing_info(
        access_token, api_key
    )
    return {
        "project_number": project_number,
        "billing_enabled": billing_enabled,
        "billing_account_linked": billing_account_linked,
        "free_eligible": not billing_enabled and not billing_account_linked,
    }
