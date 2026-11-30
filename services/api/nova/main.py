import json
import logging
import os
import re
import secrets
import time
from contextlib import asynccontextmanager
from typing import Literal
from uuid import uuid4

import redis
import sqlalchemy as sql
from argon2.exceptions import VerificationError
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from sqlalchemy.exc import IntegrityError

from . import contracts as dto
from . import schema_v1 as s
from .gateway import adapters
from .security import cipher, digest, dummy, hasher, seal, unseal

engine = sql.create_engine(
    os.environ["DATABASE_URL"], pool_pre_ping=True, hide_parameters=True
)
cache = redis.Redis.from_url(
    os.environ["REDIS_URL"], socket_timeout=2, socket_connect_timeout=2
)
origin = os.environ.get("PUBLIC_ORIGIN", "https://nova-ai.edubridge.win")
cookie = "__Host-nova"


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
        if (
            req.headers.get("origin") not in (None, origin)
            or req.headers.get("x-nova-request") != "1"
        ):
            return JSONResponse({"detail": "request_origin_rejected"}, 403)
        if req.headers.get("content-type", "").split(";")[0] not in (
            "",
            "application/json",
        ):
            return JSONResponse({"detail": "unsupported_media_type"}, 415)
        body = bytearray()
        async for chunk in req.stream():
            if len(body) + len(chunk) > 65536:
                return JSONResponse({"detail": "request_too_large"}, 413)
            body.extend(chunk)
        req._body = bytes(body)
    try:
        resp = await call_next(req)
    except Exception:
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
    key: SecretStr = Field(min_length=1, max_length=4096)

    @field_validator("key")
    @classmethod
    def valid_key(cls, value):
        if not re.fullmatch(r"[!-~]+", value.get_secret_value()):
            raise ValueError("invalid credential")
        return value


class NewKey(Key):
    provider: str = Field(max_length=32)


class Chat(Input):
    title: str = Field(min_length=1, max_length=160)


class Prompt(Input):
    credential_id: str = Field(max_length=64)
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


def current(req: Request):
    token = token_for(req)
    with engine.connect() as db:
        user = (
            db.execute(
                sql.select(s.users.c.id, s.users.c.role)
                .join(s.sessions)
                .where(
                    s.sessions.c.id == digest(token),
                    s.sessions.c.expires > now(),
                    s.users.c.active.is_(True),
                )
            ).one_or_none()
            if token
            else None
        )
    if not user:
        raise HTTPException(401, "login_required")
    limit("api", user.id, 180)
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
    auth_limit(req, body.email)
    ident = uid()
    try:
        with engine.begin() as db:
            db.execute(
                s.users.insert().values(
                    id=ident,
                    email=body.email.lower(),
                    password=hasher.hash(body.password.get_secret_value()),
                    role="user",
                    active=True,
                    verified=False,
                )
            )
            audit(db, ident, "account.created")
    except IntegrityError:
        raise HTTPException(409, "account_unavailable") from None
    return {"id": ident}


def login(body, req):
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
        token = secrets.token_urlsafe(32)
        db.execute(
            s.sessions.delete().where(
                s.sessions.c.owner == user.id, s.sessions.c.expires <= now()
            )
        )
        db.execute(
            s.sessions.insert().values(
                id=digest(token), owner=user.id, expires=now() + 86400
            )
        )
        audit(db, user.id, "session.created")
        return token


@app.post("/api/sessions")
def web_login(body: Login, req: Request, response: Response):
    response.set_cookie(
        cookie,
        login(body, req),
        max_age=86400,
        secure=True,
        httponly=True,
        samesite="strict",
        path="/",
    )
    return {"authenticated": True}


@app.post("/api/mobile/sessions")
def mobile_login(body: Login, req: Request):
    return {"token": login(body, req), "expires_in": 86400}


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
                db.scalar(sql.text("select version_num from alembic_version")) != "0001"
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


def public_key(row):
    return {"id": row.id, "label": row.label, "provider": row.provider}


@app.get("/api/credentials", response_model=list[dto.Credential])
def list_keys(user=Depends(current)):
    with engine.connect() as db:
        return [
            public_key(r)
            for r in db.execute(
                sql.select(
                    s.credentials.c.id, s.credentials.c.label, s.credentials.c.provider
                )
                .where(s.credentials.c.owner == user.id)
                .order_by(s.credentials.c.label, s.credentials.c.id)
            )
        ]


@app.post("/api/credentials", status_code=201, response_model=dto.Credential)
def add_key(body: NewKey, user=Depends(current)):
    if body.provider not in s.PROVIDERS:
        raise HTTPException(422, "unknown_provider")
    ident = uid()
    with engine.begin() as db:
        db.execute(
            s.credentials.insert().values(
                id=ident,
                owner=user.id,
                label=body.label,
                provider=body.provider,
                sealed=seal(body.key.get_secret_value(), user.id, body.provider, ident),
            )
        )
        audit(db, user.id, "credential.created")
    return {"id": ident, "label": body.label, "provider": body.provider}


@app.put("/api/credentials/{ident}", response_model=dto.Identifier)
def replace_key(ident: str, body: Key, user=Depends(current)):
    with engine.begin() as db:
        row = owned(db, s.credentials, user.id, ident)
        db.execute(
            s.credentials.update()
            .where(s.credentials.c.owner == user.id, s.credentials.c.id == ident)
            .values(
                label=body.label,
                sealed=seal(body.key.get_secret_value(), user.id, row.provider, ident),
            )
        )
        audit(db, user.id, "credential.updated")
    return {"id": ident}


def remove(table, user, ident, event):
    with engine.begin() as db:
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
        row = owned(db, s.credentials, user.id, ident)
        impl = adapter(db, row)
    return {"models": impl.catalog(unseal(row))}


def rows(db, query):
    return [dict(row) for row in db.execute(query).mappings()]


@app.get("/api/providers", response_model=list[dto.Provider])
def providers(user=Depends(current)):
    with engine.connect() as db:
        return rows(db, sql.select(s.providers).order_by(s.providers.c.id))


@app.get("/api/models", response_model=list[dto.Model])
def models(user=Depends(current)):
    with engine.connect() as db:
        return rows(
            db,
            sql.select(s.models)
            .join(s.providers)
            .where(s.providers.c.enabled, s.models.c.available)
            .order_by(s.models.c.id),
        )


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
                s.messages.c.created,
            )
            .where(s.messages.c.owner == user.id, s.messages.c.conversation == ident)
            .order_by(s.messages.c.created, s.messages.c.id)
            .offset(offset)
            .limit(limit),
        )


@app.post("/api/conversations/{ident}/messages")
def complete(ident: str, body: Prompt, user=Depends(current), stream: bool = False):
    limit("inference", user.id, 12)
    with engine.connect() as db:
        owned(db, s.chats, user.id, ident)
        key = owned(db, s.credentials, user.id, body.credential_id)
        impl = adapter(db, key)
        query = sql.select(s.models).where(
            s.models.c.provider == key.provider, s.models.c.available
        )
        if body.model_id is not None:
            query = query.where(s.models.c.id == body.model_id)
        model = db.execute(query.order_by(s.models.c.id).limit(1)).first()
        if model is None:
            raise HTTPException(409, "model_unavailable")
        past = (
            db.execute(
                sql.select(s.messages.c.role, s.messages.c.content)
                .where(
                    s.messages.c.owner == user.id, s.messages.c.conversation == ident
                )
                .order_by(s.messages.c.created.desc(), s.messages.c.id.desc())
                .limit(12)
            )
            .mappings()
            .all()
        )
    messages = [dict(m) for m in reversed(past)] + [
        {"role": "user", "content": body.content}
    ]
    start = time.monotonic()
    inp = out = None
    status = "ok"
    try:
        answer, inp, out = impl.infer(unseal(key), model.remote_id, messages)
    except HTTPException as exc:
        status = exc.detail
        raise
    except Exception:
        status = "credential_or_gateway_unavailable"
        raise HTTPException(503, status) from None
    finally:
        with engine.begin() as db:
            db.execute(
                s.usage.insert().values(
                    id=uid(),
                    owner=user.id,
                    provider=key.provider,
                    model=model.id,
                    latency_ms=int((time.monotonic() - start) * 1000),
                    input_tokens=inp,
                    output_tokens=out,
                    status=status,
                    created=now(),
                )
            )
    with engine.begin() as db:
        owned(db, s.chats, user.id, ident)
        stamp = time.time_ns() // 1000
        for n, (role, content) in enumerate(
            [("user", body.content), ("assistant", answer)]
        ):
            db.execute(
                s.messages.insert().values(
                    id=uid(),
                    owner=user.id,
                    conversation=ident,
                    role=role,
                    content=content,
                    created=stamp + n,
                )
            )
    if stream:
        return StreamingResponse(
            iter(
                [
                    "event: message\ndata: " + json.dumps({"content": answer}) + "\n\n",
                    "event: done\ndata: {}\n\n",
                ]
            ),
            media_type="text/event-stream",
        )
    return {"content": answer, "model_id": model.id}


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
        if item.purpose == "verify":
            values = {"verified": True}
        elif item.purpose == "recover" and body.password:
            values = {"password": hasher.hash(body.password.get_secret_value())}
            db.execute(s.sessions.delete().where(s.sessions.c.owner == item.owner))
        else:
            raise HTTPException(422, "invalid_request")
        db.execute(s.users.update().where(s.users.c.id == item.owner).values(**values))
        audit(db, item.owner, "account." + item.purpose)
    return {"ok": True}
