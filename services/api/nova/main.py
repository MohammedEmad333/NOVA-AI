import json
import logging
import os
import re
import secrets
import time
import traceback
from contextlib import asynccontextmanager
from hashlib import sha256
from types import SimpleNamespace
from typing import Literal
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

import redis
import sqlalchemy as sql
from argon2.exceptions import VerificationError
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from sqlalchemy.exc import IntegrityError

from . import contracts as dto
from . import eligibility, free_models, google_billing, turns
from . import schema_v1 as s
from .gateway import adapters, discovery_request
from .providers import endpoints
from .schema_v2 import google_cloud_links
from .security import cipher, digest, dummy, hasher, seal, unseal

engine = sql.create_engine(
    os.environ["DATABASE_URL"], pool_pre_ping=True, hide_parameters=True
)
cache = redis.Redis.from_url(
    os.environ["REDIS_URL"], socket_timeout=2, socket_connect_timeout=2
)
origin = os.environ.get("PUBLIC_ORIGIN", "https://nova-ai.edubridge.win")
cookie = "__Host-nova"


def _log_unexpected(req: Request, exc: Exception) -> None:
    route = req.scope.get("route")
    frames = traceback.extract_tb(exc.__traceback__)
    logging.getLogger("uvicorn.error").error(
        json.dumps(
            {
                "event": "request_exception",
                "method": req.method,
                "route": getattr(route, "path", "unmatched"),
                "error_type": type(exc).__name__,
                "frames": [
                    {
                        "file": frame.filename.rsplit("/", 1)[-1],
                        "line": frame.lineno,
                        "function": frame.name,
                    }
                    for frame in frames[-8:]
                ],
            }
        )
    )


def now():
    return int(time.time())


def uid():
    return str(uuid4())


@asynccontextmanager
async def lifespan(app):
    cipher()
    yield


app = FastAPI(
    title="NOVA AI",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    redoc_url=None,
    swagger_ui_oauth2_redirect_url=None,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "Authorization", "X-Nova-Request"],
)


@app.middleware("http")
async def guard(req, call_next):
    if req.method not in ("GET", "HEAD", "OPTIONS"):
        request_origin = req.headers.get("origin")
        content_type = req.headers.get("content-type", "").partition(";")[0]
        google_callback = req.method == "POST" and req.url.path == google_billing.CALLBACK_PATH
        if google_callback:
            if request_origin != "https://accounts.google.com":
                return JSONResponse({"detail": "request_origin_rejected"}, 403)
            if content_type != "application/x-www-form-urlencoded" or req.url.query:
                return JSONResponse({"detail": "invalid_request"}, 422)
        else:
            if request_origin not in (None, origin) or req.headers.get("x-nova-request") != "1":
                return JSONResponse({"detail": "request_origin_rejected"}, 403)
            if content_type not in ("", "application/json"):
                return JSONResponse({"detail": "unsupported_media_type"}, 415)
        body = bytearray()
        async for chunk in req.stream():
            if len(body) + len(chunk) > 65536:
                return JSONResponse({"detail": "request_too_large"}, 413)
            body.extend(chunk)
        req._body = bytes(body)
    try:
        resp = await call_next(req)
    except Exception as exc:
        _log_unexpected(req, exc)
        resp = JSONResponse({"detail": "service_unavailable"}, 503)
    route = req.scope.get("route")
    logging.getLogger("uvicorn.error").info(
        json.dumps(
            {
                "event": "http_request",
                "method": req.method,
                "route": getattr(route, "path", "unmatched"),
                "status": resp.status_code,
            }
        )
    )
    resp.headers.update(
        {
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "X-Frame-Options": "DENY",
        }
    )
    return resp


@app.exception_handler(RequestValidationError)
def invalid(req, exc):
    return JSONResponse({"detail": "invalid_request"}, 422)


@app.exception_handler(Exception)
def unexpected(req, exc):
    _log_unexpected(req, exc)
    return JSONResponse({"detail": "service_unavailable"}, 503)


def limit(bucket, key, maximum, seconds=60):
    try:
        count = cache.eval(
            "local n=redis.call('INCR',KEYS[1]); if n==1 then redis.call('EXPIRE',KEYS[1],ARGV[1]) end; return n",
            1,
            "nova:" + bucket + ":" + digest(key),
            seconds,
        )
    except redis.RedisError:
        raise HTTPException(503, "limiter_unavailable") from None
    if count > maximum:
        raise HTTPException(429, "request_limit")


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class Login(Input):
    email: str = Field(
        min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    )
    password: SecretStr = Field(min_length=12, max_length=128)


class Key(Input):
    label: str = Field(min_length=1, max_length=80)
    key: SecretStr | None = Field(default=None, min_length=1, max_length=4096)
    free_tier_confirmed: bool | None = None

    @field_validator("key")
    @classmethod
    def valid_key(cls, value):
        if value is not None and not re.fullmatch(r"[!-~]+", value.get_secret_value()):
            raise ValueError("invalid credential")
        return value


class NewKey(Key):
    key: SecretStr = Field(min_length=1, max_length=4096)
    provider: str = Field(max_length=32)
    free_tier_confirmed: bool = False


class Chat(Input):
    title: str = Field(min_length=1, max_length=160)


class Prompt(Input):
    request_id: UUID | None = None
    routing_mode: Literal["auto", "manual"] = "auto"
    credential_id: str | None = Field(default=None, max_length=64)
    model_id: str | None = Field(default=None, max_length=128)
    content: str = Field(min_length=1, max_length=12000)


def audit(db, user, action):
    db.execute(
        s.audit.insert().values(id=uid(), owner=user, action=action, created=now())
    )


def token_for(req):
    auth = req.headers.get("authorization")
    return (
        auth.removeprefix("Bearer ")
        if auth and auth.startswith("Bearer ")
        else req.cookies.get(cookie, "")
    )


def mobile_session_days(value):
    try:
        days = int(value)
    except (TypeError, ValueError):
        return 30
    return max(1, min(days, 90))


WEB_SESSION_TTL = 86400
# Phone sessions use a bearer token kept in the Android Keystore. They last
# longer and slide forward while the app is used, so people stay signed in.
MOBILE_SESSION_TTL = (
    mobile_session_days(os.environ.get("NOVA_MOBILE_SESSION_DAYS", "30")) * 86400
)


def renew_mobile_session(token, expires):
    # At most one write a day: only when a day of the window has been used.
    if expires - now() > MOBILE_SESSION_TTL - 86400:
        return
    with engine.begin() as db:
        db.execute(
            s.sessions.update()
            .where(s.sessions.c.id == digest(token), s.sessions.c.expires > now())
            .values(expires=now() + MOBILE_SESSION_TTL)
        )


def current(req: Request):
    token = token_for(req)
    with engine.connect() as db:
        user = (
            db.execute(
                sql.select(s.users.c.id, s.users.c.role, s.sessions.c.expires)
                .join(s.sessions)
                .where(
                    s.sessions.c.id == digest(token),
                    s.sessions.c.expires > now(),
                    s.users.c.active.is_(True),
                    s.users.c.verified.is_(True),
                )
            ).one_or_none()
            if token
            else None
        )
    if not user:
        raise HTTPException(401, "login_required")
    limit("api", user.id, 180)
    if req.headers.get("authorization", "").startswith("Bearer "):
        renew_mobile_session(token, user.expires)
    return user


def admin(user=Depends(current)):
    if user.role != "admin":
        raise HTTPException(403, "admin_required")
    return user


def auth_limit(req, email):
    limit("auth-ip", req.client.host if req.client else "local", 50, 300)
    limit("auth-account", email.lower(), 12, 300)


@app.post("/api/accounts", status_code=201, response_model=dto.Identifier)
def register(body: Login, req: Request):
    if os.getenv("REGISTRATION_OPEN") != "1":
        raise HTTPException(503, "registration_closed")
    auth_limit(req, body.email)
    limit("registration", req.client.host, 8, 3600)
    ident = uid()
    try:
        with engine.begin() as db:
            db.execute(
                s.users.insert().values(
                    id=ident,
                    email=body.email.lower(),
                    password=hasher.hash(body.password.get_secret_value()),
                    active=True,
                    verified=False,
                )
            )
            queue_mail(db, ident, "verify")
            audit(db, ident, "account.created")
    except IntegrityError:
        raise HTTPException(409, "account_unavailable") from None
    return {"id": ident}


def login(body, req, ttl=WEB_SESSION_TTL):
    auth_limit(req, body.email)
    with engine.begin() as db:
        user = db.execute(
            sql.select(s.users)
            .where(s.users.c.email == body.email.lower())
            .with_for_update()
        ).one_or_none()
        try:
            hasher.verify(
                user.password if user else dummy, body.password.get_secret_value()
            )
        except VerificationError:
            raise HTTPException(401, "invalid_login") from None
        if not user or not user.active:
            raise HTTPException(401, "invalid_login")
        if not user.verified:
            raise HTTPException(403, "verification_required")
        token = secrets.token_urlsafe(32)
        db.execute(
            s.sessions.delete().where(
                s.sessions.c.owner == user.id, s.sessions.c.expires <= now()
            )
        )
        db.execute(
            s.sessions.insert().values(
                id=digest(token), owner=user.id, expires=now() + ttl
            )
        )
        audit(db, user.id, "session.created")
        return token


@app.post("/api/sessions")
def web_login(body: Login, req: Request, response: Response):
    response.set_cookie(
        cookie,
        login(body, req),
        max_age=WEB_SESSION_TTL,
        secure=True,
        httponly=True,
        samesite="strict",
        path="/",
    )
    return {"authenticated": True}


@app.post("/api/mobile/sessions")
def mobile_login(body: Login, req: Request):
    return {
        "token": login(body, req, MOBILE_SESSION_TTL),
        "expires_in": MOBILE_SESSION_TTL,
    }


@app.delete("/api/sessions")
def logout(req: Request, response: Response, user=Depends(current)):
    with engine.begin() as db:
        db.execute(
            s.sessions.delete().where(
                s.sessions.c.owner == user.id, s.sessions.c.id == digest(token_for(req))
            )
        )
        audit(db, user.id, "session.revoked")
    response.delete_cookie(cookie, secure=True, httponly=True, samesite="strict")
    return {"authenticated": False}


@app.get("/api/health/live")
def live():
    return {"status": "alive"}


@app.get("/api/health/ready")
def ready():
    try:
        with engine.connect() as db:
            if (
                db.scalar(sql.text("select version_num from alembic_version")) != "0007"
                or not cache.ping()
            ):
                raise RuntimeError()
    except Exception:
        raise HTTPException(503, "dependencies_unavailable") from None
    return {"status": "ready"}


def owned(db, table, user, ident):
    row = db.execute(
        sql.select(table).where(table.c.owner == user, table.c.id == ident)
    ).one_or_none()
    if not row:
        raise HTTPException(404, "resource_missing")
    return row


def credential_owned(db, user, ident, lock=False):
    row = db.execute(
        sql.text("SELECT * FROM credentials WHERE owner=:owner AND id=:id" + (" FOR UPDATE" if lock else "")),
        {"owner": user, "id": ident},
    ).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "resource_missing")
    return SimpleNamespace(**dict(row))


def key_status(provider, project):
    if provider in free_models.ZERO_PRICE_PROVIDERS:
        return free_models.billing_policy(provider)
    if provider != "gemini":
        return "provider_billing_verification_unavailable"
    if project is None:
        return "provider_billing_verification_required"
    return "google_project_recheck_required" if eligibility.project_is_free(project) else "google_cloud_billing_linked"


@app.get("/api/credentials", response_model=list[dto.Credential])
def list_keys(user=Depends(current)):
    with engine.connect() as db:
        records = rows(db, sql.text("""
            SELECT c.id,c.label,c.provider,c.free_tier_confirmed,p.enabled AS available,
                   g.project_number,g.billing_enabled,g.billing_account_linked,
                   g.checked_at AS billing_checked_at,
                   (SELECT MAX(cm.verified) FROM credential_models cm WHERE cm.credential=c.id) AS last_verified
            FROM credentials c JOIN providers p ON p.id=c.provider
            LEFT JOIN google_cloud_links g ON g.credential=c.id AND g.owner=c.owner
            WHERE c.owner=:owner AND c.provider IN ('groq','gemini','openrouter','zai','cloudflare')
            ORDER BY c.label,c.id
        """).bindparams(owner=user.id))
        for item in records:
            project = item if item["project_number"] else None
            item["billing_status"] = key_status(item["provider"], project)
        return records


@app.post("/api/credentials", status_code=201, response_model=dto.Credential)
def add_key(body: NewKey, user=Depends(current)):
    if body.provider not in free_models.FREE_PROVIDERS:
        raise HTTPException(422, "free_provider_unsupported")
    secret = body.key.get_secret_value()
    try:
        endpoints(body.provider, secret)
    except ValueError:
        raise HTTPException(422, "invalid_credential_format") from None
    ident = uid()
    with engine.begin() as db:
        db.execute(
            sql.text(
                """INSERT INTO credentials(
                    id,owner,label,provider,sealed,free_tier_confirmed
                ) VALUES(:id,:owner,:label,:provider,:sealed,:confirmed)"""
            ),
            {
                "id": ident,
                "owner": user.id,
                "label": body.label,
                "provider": body.provider,
                "sealed": seal(secret, user.id, body.provider, ident),
                "confirmed": body.free_tier_confirmed,
            },
        )
        audit(db, user.id, "credential.created")
        enabled = db.scalar(sql.select(s.providers.c.enabled).where(s.providers.c.id == body.provider))
    return {
        "id": ident,
        "label": body.label,
        "provider": body.provider,
        "free_tier_confirmed": body.free_tier_confirmed,
        "available": bool(enabled),
        "billing_status": key_status(body.provider, None),
    }


@app.put("/api/credentials/{ident}", response_model=dto.Identifier)
def replace_key(ident: str, body: Key, user=Depends(current)):
    with engine.begin() as db:
        row = credential_owned(db, user.id, ident, lock=True)
        next_confirmed = (
            row.free_tier_confirmed
            if body.free_tier_confirmed is None
            else body.free_tier_confirmed
        )
        values = {
            "label": body.label,
            "free_tier_confirmed": next_confirmed,
        }
        if body.key is not None:
            secret = body.key.get_secret_value()
            try:
                endpoints(row.provider, secret)
            except ValueError:
                raise HTTPException(422, "invalid_credential_format") from None
            values["sealed"] = seal(secret, user.id, row.provider, ident)
            db.execute(google_cloud_links.delete().where(google_cloud_links.c.credential == ident))
        db.execute(
            sql.text(
                """UPDATE credentials
                SET label=:label,sealed=:sealed,free_tier_confirmed=:confirmed
                WHERE id=:id AND owner=:owner"""
            ),
            {
                "label": body.label,
                "sealed": values.get("sealed", row.sealed),
                "confirmed": next_confirmed,
                "id": ident,
                "owner": user.id,
            },
        )
        if body.key is not None or next_confirmed != row.free_tier_confirmed:
            db.execute(
                sql.text("DELETE FROM credential_models WHERE credential=:id"),
                {"id": ident},
            )
        audit(db, user.id, "credential.updated")
    return {"id": ident}


def remove(table, user, ident, event):
    with engine.begin() as db:
        if table is s.chats:
            db.execute(
                sql.select(s.users.c.id).where(s.users.c.id == user).with_for_update()
            )
            if db.scalar(
                sql.text(
                    "SELECT 1 FROM turns WHERE owner=:owner AND conversation=:chat AND state='running' AND started>:cut LIMIT 1"
                ),
                {"owner": user, "chat": ident, "cut": now() - 120},
            ):
                raise HTTPException(409, "conversation_busy")
        if not db.execute(
            table.delete().where(table.c.owner == user, table.c.id == ident)
        ).rowcount:
            raise HTTPException(404, "resource_missing")
        audit(db, user, event)
    return Response(status_code=204)


@app.delete("/api/credentials/{ident}", status_code=204)
def delete_key(ident: str, user=Depends(current)):
    return remove(s.credentials, user.id, ident, "credential.deleted")


def adapter(db, row):
    if row.provider not in adapters or not db.scalar(
        sql.select(s.providers.c.enabled).where(s.providers.c.id == row.provider)
    ):
        raise HTTPException(409, "provider_unavailable")
    return adapters[row.provider]


@app.post("/api/credentials/{ident}/test", response_model=dto.Catalog)
def test_key(ident: str, user=Depends(current)):
    limit("probe", user.id, 10)
    with engine.connect() as db:
        row = credential_owned(db, user.id, ident)
        if row.provider not in free_models.FREE_PROVIDERS:
            raise HTTPException(409, "free_provider_unsupported")
        impl = adapter(db, row)
        link = eligibility.google_link(db, row) if row.provider == "gemini" else None
    secret = unseal(row)
    catalog = impl.catalog(secret)
    status = key_status(row.provider, None if link is None else link._mapping)
    if link is not None:
        try:
            eligibility.require_free_project(link, row, secret)
            status = "google_project_billing_disabled"
        except HTTPException as exc:
            status = exc.detail
    return {
        "models": catalog,
        "verifiable_models": [
            model for model in catalog
            if status in ("zero_price_variant", "free_model_price", "google_project_billing_disabled")
            and free_models.classify_free_model(row.provider, model)
        ],
        "billing_status": status,
    }


OAUTH_BROWSER_COOKIE = "__Host-nova-google-oauth"


@app.post("/api/credentials/{ident}/google-link", response_model=dto.GoogleLinkStart)
def start_google_link(ident: str, req: Request, response: Response, user=Depends(current)):
    # The consent callback must return to the browser that initiated linking.
    token = req.cookies.get(cookie)
    if not token or token != token_for(req):
        raise HTTPException(409, "google_cloud_web_session_required")
    limit("google-oauth", user.id, 5)
    with engine.connect() as db:
        row = credential_owned(db, user.id, ident)
        if row.provider != "gemini":
            raise HTTPException(409, "free_provider_unsupported")
        adapter(db, row)
    try:
        url, browser = google_billing.create_authorization_url(
            cache, user.id, ident, digest(token), sha256(row.sealed).hexdigest(),
            google_billing.oauth_client_id(), google_billing.redirect_uri(origin),
        )
    except google_billing.GoogleCloudError as exc:
        raise HTTPException(409, exc.code) from None
    except redis.RedisError:
        raise HTTPException(503, "google_cloud_oauth_unavailable") from None
    response.set_cookie(
        OAUTH_BROWSER_COOKIE, browser, path="/", secure=True, httponly=True,
        samesite="none", max_age=google_billing.STATE_TTL,
    )
    return {"authorization_url": url}


def validate_google_session(db, state):
    if not db.scalar(
        sql.select(s.sessions.c.id).join(s.users, s.sessions.c.owner == s.users.c.id).where(
            s.sessions.c.id == state["session"], s.sessions.c.owner == state["owner"],
            s.sessions.c.expires > now(), s.users.c.active, s.users.c.verified,
        )
    ):
        raise google_billing.GoogleCloudError("google_cloud_oauth_state_invalid")


async def google_callback_fields(req: Request):
    try:
        return parse_qs(
            (await req.body()).decode(), keep_blank_values=True,
            errors="strict", max_num_fields=16,
        )
    except (UnicodeError, ValueError):
        raise HTTPException(422, "invalid_request") from None


@app.post(google_billing.CALLBACK_PATH, include_in_schema=False)
def finish_google_link(req: Request, fields=Depends(google_callback_fields)):
    result = "google_cloud_oauth_failed"
    state = None
    try:
        expected = google_billing.redirect_uri(origin)
        host = req.headers.get("host")
        if host == "api:8000":
            # The fixed ingress proxy rewrites Host and sets X-Forwarded-Host to the public host.
            host = req.headers.get("x-forwarded-host")
        if req.url.path != urlsplit(expected).path or host != urlsplit(expected).netloc:
            raise google_billing.GoogleCloudError("google_cloud_redirect_invalid")
        states = fields.get("state", [])
        if len(states) != 1:
            raise google_billing.GoogleCloudError("google_cloud_oauth_state_invalid")
        state = google_billing.consume_authorization_state(
            cache, states[0], req.cookies.get(OAUTH_BROWSER_COOKIE)
        )
        codes = fields.get("code", [])
        if (
            state["redirect_uri"] != expected or "error" in fields
            or len(codes) != 1 or not 1 <= len(codes[0]) <= 4096
        ):
            raise google_billing.GoogleCloudError("google_cloud_oauth_failed")
        with engine.connect() as db:
            validate_google_session(db, state)
            row = credential_owned(db, state["owner"], state["credential"])
            if row.provider != "gemini" or sha256(row.sealed).hexdigest() != state["key_version"]:
                raise google_billing.GoogleCloudError("credential_changed")
        exchange = discovery_request("/google/oauth/exchange", {
            "code": codes[0], "verifier": state["verifier"], "redirect_uri": expected,
        })
        refresh = exchange.get("refresh_token") if isinstance(exchange, dict) else None
        if not isinstance(refresh, str) or not 1 <= len(refresh) <= 4096:
            raise google_billing.GoogleCloudError("google_cloud_oauth_failed")
        billing = eligibility.inspect_google_project(unseal(row), refresh)
        values = {
            "sealed_refresh_token": seal(refresh, row.owner, eligibility.TOKEN_BINDING, row.id),
            "project_number": billing["project_number"],
            "billing_enabled": billing["billing_enabled"],
            "billing_account_linked": billing["billing_account_linked"],
            "checked_at": now(),
        }
        with engine.begin() as db:
            validate_google_session(db, state)
            latest = credential_owned(db, row.owner, row.id, lock=True)
            if latest.sealed != row.sealed:
                raise google_billing.GoogleCloudError("credential_changed")
            from sqlalchemy.dialects.postgresql import insert

            stmt = insert(google_cloud_links).values(credential=row.id, owner=row.owner, **values)
            db.execute(stmt.on_conflict_do_update(index_elements=["credential"], set_=values))
            db.execute(sql.text("DELETE FROM credential_models WHERE credential=:id"), {"id": row.id})
            audit(db, row.owner, "credential.google_linked")
        result = "google_cloud_linked" if eligibility.project_is_free(billing) else "google_cloud_billing_linked"
    except google_billing.GoogleCloudError as exc:
        result = exc.code
    except HTTPException as exc:
        if exc.detail == "provider_billing_verification_unavailable":
            result = exc.detail
    except redis.RedisError:
        result = "google_cloud_oauth_unavailable"
    response = RedirectResponse("/?google_link=" + result, status_code=303)
    if state is not None:
        response.delete_cookie(OAUTH_BROWSER_COOKIE, path="/", secure=True, httponly=True, samesite="none")
    return response


@app.delete("/api/credentials/{ident}/google-link", status_code=204)
def unlink_google(ident: str, user=Depends(current)):
    with engine.begin() as db:
        row = credential_owned(db, user.id, ident, lock=True)
        if row.provider != "gemini":
            raise HTTPException(409, "free_provider_unsupported")
        db.execute(google_cloud_links.delete().where(google_cloud_links.c.credential == ident))
        db.execute(sql.text("DELETE FROM credential_models WHERE credential=:id"), {"id": ident})
        audit(db, user.id, "credential.google_unlinked")
    return Response(status_code=204)


def rows(db, query):
    return [dict(row) for row in db.execute(query).mappings()]


@app.get("/api/providers", response_model=list[dto.Provider])
def providers(user=Depends(current)):
    result = []
    with engine.connect() as db:
        for name in free_models.PROVIDER_PRIORITY:
            enabled = db.scalar(
                sql.select(s.providers.c.enabled).where(s.providers.c.id == name)
            )
            if enabled is None:
                continue
            result.append(
                {
                    "id": name,
                    "enabled": bool(enabled),
                    **free_models.free_provider_metadata(name),
                }
            )
    return result


class Candidate(Input):
    model: str = Field(min_length=1, max_length=180)


@app.post("/api/credentials/{ident}/verify-model")
def verify_model(ident: str, body: Candidate, user=Depends(current)):
    from sqlalchemy.dialects.postgresql import insert

    from .providers import MODEL

    if not MODEL.fullmatch(body.model) or ".." in body.model:
        raise HTTPException(422, "invalid_model")
    limit("verify-model", user.id, 10)
    with engine.connect() as db:
        row = credential_owned(db, user.id, ident)
        link = eligibility.require_billable_policy(db, row)
        if free_models.classify_free_model(row.provider, body.model) is None:
            eligibility.deny(row.provider, "model_not_free", 422)
        local = db.execute(sql.select(s.models.c.pricing, s.models.c.available).where(
            s.models.c.provider == row.provider, s.models.c.remote_id == body.model
        )).first()
        if local and (local.pricing == "paid" or not local.available):
            raise HTTPException(422, "model_not_free")
        impl = adapter(db, row)
    secret = unseal(row)
    eligibility.require_catalog_model(row, impl, secret, body.model)
    billing = eligibility.require_free_project(link, row, secret)
    impl.infer(
        secret, body.model, [{"role": "user", "content": "Reply OK"}],
        max_tokens=free_models.VERIFY_MAX_TOKENS,
    )
    with engine.begin() as db:
        current_key = db.execute(
            sql.select(s.credentials)
            .where(s.credentials.c.owner == user.id, s.credentials.c.id == ident)
            .with_for_update()
        ).first()
        if not current_key or current_key.sealed != row.sealed:
            raise HTTPException(409, "credential_changed")
        if billing is not None:
            latest_link = eligibility.google_link(db, row)
            if not latest_link or latest_link.sealed_refresh_token != link.sealed_refresh_token:
                raise HTTPException(409, "credential_changed")
            db.execute(google_cloud_links.update().where(
                google_cloud_links.c.credential == ident
            ).values(billing_enabled=False, billing_account_linked=False, checked_at=now()))
        stmt = insert(s.models).values(
            id=uid(),
            provider=row.provider,
            remote_id=body.model,
            capabilities=["chat"],
            pricing="free",
            available=True,
        )
        db.execute(
            stmt.on_conflict_do_update(index_elements=["provider", "remote_id"], set_={"pricing": "free"}, where=s.models.c.pricing == "unknown")
        )
        verified_model = db.execute(
            sql.select(s.models.c.id, s.models.c.available, s.models.c.pricing).where(
                s.models.c.provider == row.provider, s.models.c.remote_id == body.model
            )
        ).one()
        if not verified_model.available or verified_model.pricing != "free":
            eligibility.deny(row.provider, "model_not_free", 422)
        model = verified_model.id
        db.execute(
            sql.text(
                "INSERT INTO credential_models(credential,model,verified) VALUES(:key,:model,:stamp) ON CONFLICT (credential,model) DO UPDATE SET verified=excluded.verified"
            ),
            {"key": ident, "model": model, "stamp": now()},
        )
    return {"id": model}


@app.get("/api/models", response_model=list[dto.Model])
def models(credential_id: str | None = None, user=Depends(current)):
    with engine.connect() as db:
        available = rows(
            db,
            sql.text("""SELECT m.*, c.id AS credential_id,c.free_tier_confirmed,
            cm.verified AS last_verified,cm.streaming,
            CASE WHEN c.provider='cloudflare' THEN 'account_id:token' ELSE 'api_key' END AS credential_type
            FROM models m JOIN credential_models cm ON cm.model=m.id JOIN credentials c ON c.id=cm.credential
            JOIN providers p ON p.id=c.provider WHERE c.owner=:owner AND p.enabled AND m.available AND m.provider=c.provider
            AND m.pricing='free' AND (CAST(:key AS text) IS NULL OR c.id=:key)
            AND (c.provider IN ('openrouter','zai') OR (
                c.provider='gemini' AND EXISTS (
                    SELECT 1 FROM google_cloud_links g WHERE g.credential=c.id AND g.owner=c.owner
                    AND NOT g.billing_enabled AND NOT g.billing_account_linked
                )
            ))
            ORDER BY m.remote_id,c.id""").bindparams(
                owner=user.id, key=credential_id
            ),
        )
    visible = []
    for item in available:
        if free_models.classify_free_model(
            item["provider"], item["remote_id"]
        ) is None:
            continue
        visible.append(item)
    return visible


@app.post("/api/conversations", status_code=201, response_model=dto.Identifier)
def create_chat(body: Chat, user=Depends(current)):
    ident = uid()
    with engine.begin() as db:
        db.execute(
            s.chats.insert().values(
                id=ident, owner=user.id, title=body.title, created=now()
            )
        )
    return {"id": ident}


@app.get("/api/conversations", response_model=list[dto.Conversation])
def chats(
    user=Depends(current),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
):
    with engine.connect() as db:
        return rows(
            db,
            sql.select(s.chats.c.id, s.chats.c.title, s.chats.c.created)
            .where(s.chats.c.owner == user.id)
            .order_by(s.chats.c.created.desc(), s.chats.c.id)
            .offset(offset)
            .limit(limit),
        )


@app.delete("/api/conversations/{ident}", status_code=204)
def delete_chat(ident: str, user=Depends(current)):
    return remove(s.chats, user.id, ident, "conversation.deleted")


@app.get("/api/conversations/{ident}/messages", response_model=list[dto.Message])
def history(
    ident: str,
    user=Depends(current),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
):
    with engine.connect() as db:
        owned(db, s.chats, user.id, ident)
        return rows(
            db,
            sql.select(
                s.messages.c.id,
                s.messages.c.role,
                s.messages.c.content,
                sql.literal_column("outcome"),
                s.messages.c.created,
                sql.literal_column("provider"),
                sql.literal_column("model"),
            )
            .where(s.messages.c.owner == user.id, s.messages.c.conversation == ident)
            .order_by(s.messages.c.created, s.messages.c.id)
            .offset(offset)
            .limit(limit),
        )


@app.post("/api/conversations/{ident}/messages")
def complete(ident: str, body: Prompt, user=Depends(current), stream: bool = False):
    if stream and not body.request_id:
        raise HTTPException(422, "request_id_required")
    turn = turns.reserve(engine, user.id, ident, body, owned, adapter, limit, cache)
    return turns.streamed(engine, turn) if stream else turns.buffered(engine, turn)


@app.get("/api/usage", response_model=list[dto.Usage])
def usage(user=Depends(current), offset: int = Query(0, ge=0)):
    with engine.connect() as db:
        return rows(
            db,
            sql.select(s.usage)
            .where(s.usage.c.owner == user.id)
            .order_by(s.usage.c.created.desc(), s.usage.c.id)
            .limit(100)
            .offset(offset),
        )


class ModelSpec(Input):
    provider: str
    remote_id: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}$")
    capabilities: list[Literal["chat"]] = Field(min_length=1, max_length=1)
    context_window: int | None = Field(None, gt=0)
    pricing: Literal["unknown", "free", "paid"] = "unknown"
    available: bool = False


class Toggle(Input):
    enabled: bool


@app.put("/api/admin/providers/{provider}")
def configure_provider(provider: str, body: Toggle, user=Depends(admin)):
    if provider not in s.PROVIDERS or (body.enabled and provider not in adapters):
        raise HTTPException(422, "adapter_unavailable")
    with engine.begin() as db:
        db.execute(
            s.providers.update()
            .where(s.providers.c.id == provider)
            .values(enabled=body.enabled)
        )
        audit(db, user.id, "provider.updated")
    return {"id": provider}


@app.put("/api/admin/models/{ident}")
def configure_model(ident: str, body: ModelSpec, user=Depends(admin)):
    from sqlalchemy.dialects.postgresql import insert

    if body.provider not in s.PROVIDERS or not re.fullmatch(
        r"[A-Za-z0-9_.-]{1,128}", ident
    ):
        raise HTTPException(422, "invalid_model")
    with engine.begin() as db:
        previous = db.execute(
            sql.select(s.models).where(s.models.c.id == ident).with_for_update()
        ).first()
        if previous and (
            previous.provider != body.provider or previous.remote_id != body.remote_id
        ):
            raise HTTPException(409, "model_identity_immutable")
        stmt = insert(s.models).values(id=ident, **body.model_dump())
        db.execute(
            stmt.on_conflict_do_update(index_elements=["id"], set_=body.model_dump())
        )
        audit(db, user.id, "model.updated")
    return {"id": ident}


@app.get("/api/admin/users")
def accounts(user=Depends(admin), offset: int = Query(0, ge=0)):
    with engine.connect() as db:
        return rows(
            db,
            sql.select(
                s.users.c.id,
                s.users.c.email,
                s.users.c.role,
                s.users.c.active,
                s.users.c.verified,
            )
            .order_by(s.users.c.id)
            .limit(100)
            .offset(offset),
        )


@app.put("/api/admin/users/{ident}")
def set_active(ident: str, body: Toggle, user=Depends(admin)):
    with engine.begin() as db:
        if not db.execute(
            s.users.update()
            .where(s.users.c.id == ident, s.users.c.role == "user")
            .values(active=body.enabled)
        ).rowcount:
            raise HTTPException(404, "manageable_user_missing")
        db.execute(s.sessions.delete().where(s.sessions.c.owner == ident))
        audit(db, user.id, "user.status.updated")
    return {"id": ident}


@app.get("/api/admin/usage")
def analytics(user=Depends(admin)):
    with engine.connect() as db:
        return rows(
            db,
            sql.select(
                s.usage.c.provider,
                s.usage.c.status,
                sql.func.count().label("requests"),
                sql.func.sum(s.usage.c.input_tokens).label("input_tokens"),
                sql.func.sum(s.usage.c.output_tokens).label("output_tokens"),
            ).group_by(s.usage.c.provider, s.usage.c.status),
        )


@app.get("/api/admin/audit")
def events(user=Depends(admin), offset: int = Query(0, ge=0)):
    with engine.connect() as db:
        return rows(
            db,
            sql.select(s.audit)
            .order_by(s.audit.c.created.desc(), s.audit.c.id)
            .offset(offset)
            .limit(100),
        )


class Redeem(Input):
    token: SecretStr = Field(min_length=40, max_length=128)
    password: SecretStr | None = Field(None, min_length=12, max_length=128)


@app.post("/api/accounts/redeem")
def redeem(body: Redeem, req: Request):
    limit("redeem", req.client.host, 12)
    with engine.begin() as db:
        item = db.execute(
            s.tokens.delete()
            .where(
                s.tokens.c.id == digest(body.token.get_secret_value()),
                s.tokens.c.expires > now(),
            )
            .returning(s.tokens.c.owner, s.tokens.c.purpose)
        ).first()
        if not item:
            raise HTTPException(422, "invalid_token")
        account = db.execute(
            sql.select(s.users.c.verified)
            .where(s.users.c.id == item.owner, s.users.c.active)
            .with_for_update()
        ).first()
        if (
            not account
            or not body.password
            or (item.purpose == "verify") == account.verified
        ):
            raise HTTPException(422, "invalid_request")
        values = {
            "password": hasher.hash(body.password.get_secret_value()),
            "verified": True,
        }
        db.execute(s.sessions.delete().where(s.sessions.c.owner == item.owner))
        db.execute(s.tokens.delete().where(s.tokens.c.owner == item.owner))
        db.execute(
            sql.text("DELETE FROM mail_queue WHERE owner=:id"), {"id": item.owner}
        )
        db.execute(s.users.update().where(s.users.c.id == item.owner).values(**values))
        audit(db, item.owner, "account." + item.purpose)
    return {"ok": True}


def queue_mail(db, owner, purpose):
    db.execute(
        sql.text(
            "INSERT INTO mail_queue VALUES(:owner,:purpose,0,:now) ON CONFLICT(owner,purpose) DO UPDATE SET attempts=0,eligible=excluded.eligible"
        ),
        {"owner": owner, "purpose": purpose, "now": now()},
    )


class MailRequest(Input):
    email: str = Field(min_length=3, max_length=254)
    purpose: Literal["verify", "recover"]


@app.post("/api/accounts/request-code", status_code=202)
def request_code(body: MailRequest, req: Request):
    auth_limit(req, body.email)
    limit("mail", body.email.lower(), 3, 900)
    with engine.begin() as db:
        user = db.execute(
            sql.select(s.users).where(
                s.users.c.email == body.email.lower(), s.users.c.active
            )
        ).first()
        if user and ((body.purpose == "verify") != user.verified):
            queue_mail(db, user.id, body.purpose)
    return {"accepted": True}


class ConfirmPassword(Input):
    password: SecretStr = Field(min_length=12, max_length=128)


@app.post("/api/accounts/delete", status_code=204)
def delete_account(body: ConfirmPassword, user=Depends(current)):
    limit("delete", user.id, 4, 900)
    with engine.begin() as db:
        row = db.execute(
            sql.select(s.users).where(s.users.c.id == user.id).with_for_update()
        ).one()
        if row.role == "admin":
            raise HTTPException(403, "operator_required")
        try:
            hasher.verify(row.password, body.password.get_secret_value())
        except VerificationError:
            raise HTTPException(403, "password_required") from None
        db.execute(s.users.delete().where(s.users.c.id == user.id))
    return Response(status_code=204)


class Policy(Input):
    user_rpm: int = Field(ge=1, le=300)
    provider_rpm: int = Field(ge=1, le=3000)
    concurrent: int = Field(ge=1, le=8)


@app.put("/api/admin/limits")
def update_limits(body: Policy, user=Depends(admin)):
    with engine.begin() as db:
        db.execute(
            sql.text(
                "UPDATE request_policy SET user_rpm=:user_rpm, provider_rpm=:provider_rpm, concurrent=:concurrent"
            ),
            body.model_dump(),
        )
        audit(db, user.id, "limits.updated")
    return body


@app.delete("/api/sessions/all")
def revoke_sessions(user=Depends(current)):
    with engine.begin() as db:
        db.execute(s.sessions.delete().where(s.sessions.c.owner == user.id))
        audit(db, user.id, "sessions.revoked")
    return Response(status_code=204)
