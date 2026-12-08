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
from urllib.parse import urlencode, urlsplit

import httpx

from .security import digest

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
KEYS_ENDPOINT = "apikeys.googleapis.com"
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


CALLBACK_PATH = "/api/google-cloud/oauth/callback"


def redirect_uri(origin):
    public = urlsplit(origin)
    expected = origin + CALLBACK_PATH
    configured = optional_setting("GOOGLE_OAUTH_REDIRECT_URI") or expected
    if (
        public.scheme != "https"
        or not public.hostname
        or public.username is not None
        or public.path
        or public.query
        or public.fragment
        or configured != expected
    ):
        raise GoogleCloudError("google_cloud_redirect_invalid")
    return configured


def state_key(state, browser):
    return STATE_PREFIX + digest(state) + ":" + digest(browser)


def create_authorization_url(
    cache, owner, credential, session, key_version, client_id, callback_uri
):
    state = secrets.token_urlsafe(32)
    browser = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .rstrip(b"=")
        .decode()
    )
    payload = json.dumps(
        {
            "owner": owner,
            "credential": credential,
            "verifier": verifier,
            "session": session,
            "key_version": key_version,
            "redirect_uri": callback_uri,
        },
        separators=(",", ":"),
    )
    if not cache.set(state_key(state, browser), payload, ex=STATE_TTL, nx=True):
        raise GoogleCloudError("google_cloud_oauth_unavailable")
    params = {
        "client_id": client_id,
        "redirect_uri": callback_uri,
        "response_type": "code",
        "response_mode": "form_post",
        "scope": " ".join(SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    return AUTH_URL + "?" + urlencode(params), browser


def consume_authorization_state(cache, state, browser):
    if not all(
        isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9_-]{43}", v)
        for v in (state, browser)
    ):
        raise GoogleCloudError("google_cloud_oauth_state_invalid")
    key = state_key(state, browser)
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
    if not isinstance(payload, dict) or not all(
        isinstance(payload.get(field), str) and payload[field]
        for field in (
            "owner",
            "credential",
            "verifier",
            "session",
            "key_version",
            "redirect_uri",
        )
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
    if set(str(data.get("scope", "")).split()) != set(SCOPES):
        raise GoogleCloudError("google_cloud_access_denied")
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


def _lookup_key(access_token, api_key):
    from google.api_core.exceptions import GoogleAPICallError
    from google.auth.exceptions import GoogleAuthError
    from google.cloud import api_keys_v2
    from google.oauth2.credentials import Credentials

    # The REST binding puts the credential in a URL. Use the documented RPC.
    try:
        with api_keys_v2.ApiKeysClient(
            credentials=Credentials(token=access_token),
            transport="grpc",
            client_options={"api_endpoint": KEYS_ENDPOINT},
        ) as client:
            response = client.lookup_key(
                request={"key_string": api_key}, retry=None, timeout=8
            )
        return response.parent, response.name
    except (GoogleAPICallError, GoogleAuthError, ValueError):
        raise GoogleCloudError("google_cloud_key_unavailable") from None


def project_billing_info(access_token, api_key):
    if not isinstance(api_key, str) or not api_key:
        raise GoogleCloudError("google_cloud_key_unavailable")
    parent, name = _lookup_key(access_token, api_key)
    match = (
        re.fullmatch(r"projects/([0-9]{1,20})/locations/global", parent)
        if isinstance(parent, str)
        else None
    )
    if (
        not match
        or not isinstance(name, str)
        or not re.fullmatch(re.escape(parent) + r"/keys/[A-Za-z0-9_-]+", name)
    ):
        raise GoogleCloudError("google_cloud_project_unavailable")
    project_number = match.group(1)
    billing = _request_json(
        "GET",
        BILLING_URL.format(project_number),
        headers={"Authorization": "Bearer " + access_token},
    )
    returned_project = billing.get("projectId")
    if (
        not isinstance(returned_project, str)
        or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", returned_project)
        or billing.get("name") != f"projects/{returned_project}/billingInfo"
        or (returned_project.isdecimal() and returned_project != project_number)
    ):
        raise GoogleCloudError("google_cloud_invalid_response")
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
