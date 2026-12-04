"""Tenant-scoped turn reservation and bounded free-model failover."""

import asyncio
import json
import time
from contextlib import aclosing
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from types import SimpleNamespace
from uuid import uuid4

import sqlalchemy as sa
from fastapi import HTTPException
from fastapi.responses import StreamingResponse

from . import free_models
from . import schema_v1 as s
from .security import digest, unseal


@dataclass(frozen=True)
class Candidate:
    provider: str
    model: str
    remote: str
    credential: object
    adapter: object


@dataclass
class Turn:
    owner: str
    conversation: str
    request_id: str
    context: list
    candidates: list[Candidate]
    auto: bool
    cache: object
    limit: object
    provider_rpm: int
    provider: str = ""
    model: str = ""
    remote: str = ""
    credential: object = None
    adapter: object = None
    attempts: int = 0
    attempt_started: float | None = None

    def activate(self, candidate):
        self.provider = candidate.provider
        self.model = candidate.model
        self.remote = candidate.remote
        self.credential = candidate.credential
        self.adapter = candidate.adapter


def cooldown_key(owner, provider, credential, model):
    return (
        "nova:free-cooldown:"
        + digest(owner)
        + ":"
        + provider
        + ":"
        + digest(credential)
        + ":"
        + digest(model)
    )


def reserve(engine, owner, conversation, body, owned, adapter, limit, cache):
    request_id = str(body.request_id or uuid4())
    stamp = int(time.time())
    automatic = body.routing_mode == "auto"
    if not automatic and (not body.credential_id or not body.model_id):
        raise HTTPException(422, "manual_model_required")

    args = {
        "owner": owner,
        "chat": conversation,
        "req": request_id,
        "now": stamp,
    }

    with engine.begin() as db:
        db.execute(
            sa.select(s.users.c.id).where(s.users.c.id == owner).with_for_update()
        )
        owned(db, s.chats, owner, conversation)

        if not automatic:
            key = owned(db, s.credentials, owner, body.credential_id)
            confirmed = db.scalar(
                sa.text("SELECT free_tier_confirmed FROM credentials WHERE id=:id"),
                {"id": key.id},
            )
            if key.provider not in free_models.FREE_PROVIDERS:
                raise HTTPException(409, "free_provider_unsupported")
            if not free_models.credential_is_free_eligible(key.provider, confirmed):
                raise HTTPException(409, "free_tier_confirmation_required")

        query = sa.text(
            """SELECT c.id AS credential_id,c.owner AS credential_owner,c.provider,
            c.sealed,c.free_tier_confirmed,m.id AS model_id,m.remote_id,cm.verified
            FROM credentials c
            JOIN credential_models cm ON cm.credential=c.id
            JOIN models m ON m.id=cm.model
            JOIN providers p ON p.id=c.provider
            WHERE c.owner=:owner AND p.enabled AND m.available AND m.provider=c.provider
            AND m.pricing='free' AND cm.verified>:cutoff
            AND c.provider IN ('gemini','groq','openrouter')
            AND (CAST(:credential AS text) IS NULL OR c.id=:credential)
            AND (CAST(:model AS text) IS NULL OR m.id=:model)
            ORDER BY CASE c.provider WHEN 'groq' THEN 10 WHEN 'gemini' THEN 20
            WHEN 'openrouter' THEN 30 ELSE 99 END,cm.verified DESC,m.remote_id,c.id"""
        )
        rows = db.execute(
            query,
            {
                "owner": owner,
                "cutoff": stamp - 86400,
                "credential": None if automatic else body.credential_id,
                "model": None if automatic else body.model_id,
            },
        ).mappings().all()

        eligible = []
        cooldown_seen = False
        seen = set()
        for row in rows:
            if not free_models.credential_is_free_eligible(
                row["provider"], row["free_tier_confirmed"]
            ):
                continue
            if free_models.classify_free_model(
                row["provider"], row["remote_id"], row["free_tier_confirmed"]
            ) is None:
                continue
            identity = (row["credential_id"], row["model_id"])
            if identity in seen:
                continue
            seen.add(identity)

            if automatic:
                try:
                    cooling = cache.get(
                        cooldown_key(
                            owner,
                            row["provider"],
                            row["credential_id"],
                            row["model_id"],
                        )
                    ) is not None
                except Exception:
                    raise HTTPException(503, "cooldown_unavailable") from None
                if cooling:
                    cooldown_seen = True
                    continue

            credential = SimpleNamespace(
                id=row["credential_id"],
                owner=row["credential_owner"],
                provider=row["provider"],
                sealed=row["sealed"],
                free_tier_confirmed=row["free_tier_confirmed"],
            )
            try:
                impl = adapter(db, credential)
            except HTTPException:
                continue
            eligible.append(
                Candidate(
                    provider=row["provider"],
                    model=row["model_id"],
                    remote=row["remote_id"],
                    credential=credential,
                    adapter=impl,
                )
            )

        if automatic:
            ordered = []
            for provider in free_models.PROVIDER_PRIORITY:
                candidate = next(
                    (item for item in eligible if item.provider == provider), None
                )
                if candidate is not None:
                    ordered.append(candidate)
            ordered.extend(item for item in eligible if item not in ordered)
            candidates = ordered[: free_models.MAX_FREE_ATTEMPTS]
        else:
            candidates = eligible[:1]

        if not candidates:
            if cooldown_seen:
                raise HTTPException(429, "free_models_temporarily_unavailable")
            if not automatic:
                raise HTTPException(409, "free_model_unavailable")
            raise HTTPException(409, "free_models_unavailable")

        db.execute(
            sa.text(
                "UPDATE turns SET state='interrupted' WHERE owner=:owner AND state='running' AND started < :now-300"
            ),
            args,
        )
        active = (
            db.execute(
                sa.text(
                    "SELECT conversation FROM turns WHERE owner=:owner AND state='running'"
                ),
                args,
            )
            .scalars()
            .all()
        )
        if conversation in active:
            raise HTTPException(409, "conversation_busy")
        policy = db.execute(sa.text("SELECT * FROM request_policy")).one()
        if len(active) >= policy.concurrent:
            raise HTTPException(429, "concurrency_limit")
        if not db.scalar(
            sa.text(
                "INSERT INTO turns VALUES(:owner,:chat,:req,'running',:now) ON CONFLICT DO NOTHING RETURNING request_id"
            ),
            args,
        ):
            raise HTTPException(409, "request_already_submitted")
        limit("inference", owner, policy.user_rpm)

        history = db.execute(
            sa.text(
                """SELECT role,content FROM messages WHERE owner=:owner AND conversation=:chat AND outcome='ok'
                ORDER BY created DESC,id DESC LIMIT 24"""
            ),
            args,
        ).mappings()
        remaining = 32000 - len(body.content)
        context = []
        for msg in history:
            remaining -= len(msg["content"])
            if remaining < 0:
                break
            context.append(dict(msg))
        context.reverse()
        context.append({"role": "user", "content": body.content})

        turn = Turn(
            owner=owner,
            conversation=conversation,
            request_id=request_id,
            context=context,
            candidates=candidates,
            auto=automatic,
            cache=cache,
            limit=limit,
            provider_rpm=policy.provider_rpm,
        )
        turn.activate(candidates[0])
        return turn


def token_count(usage, name):
    value = usage.get(name)
    return value if type(value) is int and 0 <= value < 2**31 else None


def record_quota_attempt(engine, turn, candidate, started, usage):
    with engine.begin() as db:
        db.execute(
            s.usage.insert().values(
                id=str(uuid4()),
                owner=turn.owner,
                provider=candidate.provider,
                model=candidate.remote,
                status="quota_exhausted",
                latency_ms=int((time.monotonic() - started) * 1000),
                input_tokens=token_count(usage, "prompt_tokens"),
                output_tokens=token_count(usage, "completion_tokens"),
                created=int(time.time()),
            )
        )


def set_cooldown(turn, candidate, exc):
    raw = (exc.headers or {}).get("Retry-After")
    try:
        seconds = int(raw) if raw is not None else 60
    except (TypeError, ValueError):
        try:
            seconds = int(parsedate_to_datetime(raw).timestamp() - time.time())
        except (ValueError, TypeError, OverflowError, OSError):
            seconds = 60
    seconds = max(5, min(seconds, 86400))
    try:
        stored = turn.cache.set(
            cooldown_key(
                turn.owner,
                candidate.provider,
                candidate.credential.id,
                candidate.model,
            ),
            "quota",
            ex=seconds,
        )
    except Exception:
        raise HTTPException(503, "cooldown_unavailable") from None
    if not stored:
        raise HTTPException(503, "cooldown_unavailable")


def finish(engine, turn, answer, status, usage, streamed=False):
    with engine.begin() as db:
        if not db.scalar(
            sa.text(
                """UPDATE turns SET state=:status WHERE owner=:owner AND conversation=:chat AND request_id=:req
                AND state='running' RETURNING request_id"""
            ),
            {
                "status": status,
                "owner": turn.owner,
                "chat": turn.conversation,
                "req": turn.request_id,
            },
        ):
            return
        if turn.attempt_started is not None:
            db.execute(
                s.usage.insert().values(
                    id=str(uuid4()),
                    owner=turn.owner,
                    provider=turn.provider,
                    model=turn.remote,
                    status=status,
                    latency_ms=int((time.monotonic() - turn.attempt_started) * 1000),
                    input_tokens=token_count(usage, "prompt_tokens"),
                    output_tokens=token_count(usage, "completion_tokens"),
                    created=int(time.time()),
                )
            )
        if streamed and status == "ok":
            db.execute(
                sa.text(
                    "UPDATE credential_models SET streaming=true WHERE credential=:key AND model=:model AND EXISTS (SELECT FROM credentials WHERE id=:key AND owner=:owner AND sealed=:sealed)"
                ),
                {
                    "key": turn.credential.id,
                    "model": turn.model,
                    "owner": turn.owner,
                    "sealed": turn.credential.sealed,
                },
            )
        previous = (
            db.scalar(
                sa.select(sa.func.max(s.messages.c.created)).where(
                    s.messages.c.owner == turn.owner,
                    s.messages.c.conversation == turn.conversation,
                )
            )
            or 0
        )
        stamp = max(previous + 1, time.time_ns() // 1000)
        for n, (role, content) in enumerate(
            [("user", turn.context[-1]["content"]), ("assistant", answer)]
        ):
            if not content:
                continue
            db.execute(
                sa.text(
                    """INSERT INTO messages(
                        id,owner,conversation,role,content,created,outcome,provider,model
                    ) VALUES(
                        :id,:owner,:chat,:role,:content,:stamp,:status,:provider,:model
                    )"""
                ),
                {
                    "id": str(uuid4()),
                    "owner": turn.owner,
                    "chat": turn.conversation,
                    "role": role,
                    "content": content,
                    "stamp": stamp + n,
                    "status": status,
                    "provider": turn.provider if role == "assistant" else None,
                    "model": turn.remote if role == "assistant" else None,
                },
            )


def event(kind, value):
    return f"event: {kind}\ndata: {json.dumps(value, ensure_ascii=False)}\n\n"


def streamed(engine, turn):
    async def generate():
        parts = []
        length = 0
        usage = {}
        status = "cancelled"
        try:
            for index, candidate in enumerate(turn.candidates):
                turn.activate(candidate)
                turn.attempt_started = None
                try:
                    turn.limit("provider", candidate.provider, turn.provider_rpm)
                except HTTPException as exc:
                    status = exc.detail
                    break

                turn.attempts += 1
                attempt_started = turn.attempt_started = time.monotonic()
                attempt_usage = {}
                usage = attempt_usage
                sent_any = False
                try:
                    async with aclosing(
                        candidate.adapter.stream(
                            unseal(candidate.credential), candidate.remote, turn.context
                        )
                    ) as upstream:
                        async for piece, counts in upstream:
                            if counts:
                                attempt_usage.update(counts)
                            if piece:
                                length += len(piece)
                                if length > 100000:
                                    raise HTTPException(502, "output_limit")
                                parts.append(piece)
                                sent_any = True
                                yield event("delta", {"text": piece})
                    usage = attempt_usage
                    status = "ok"
                    break
                except HTTPException as exc:
                    if exc.detail == "provider_quota_or_rate_limit":
                        try:
                            set_cooldown(turn, candidate, exc)
                        except HTTPException as cooldown_error:
                            status = cooldown_error.detail
                            break
                        if turn.auto and not sent_any and index + 1 < len(turn.candidates):
                            record_quota_attempt(
                                engine, turn, candidate, attempt_started, attempt_usage
                            )
                            continue
                        status = (
                            "free_models_exhausted"
                            if turn.auto and not sent_any
                            else exc.detail
                        )
                    else:
                        status = exc.detail
                    break
                except (asyncio.CancelledError, GeneratorExit):
                    raise
                except Exception:
                    status = "provider_unavailable"
                    break
        except (asyncio.CancelledError, GeneratorExit):
            raise
        except Exception:
            status = "provider_unavailable"
        finally:
            finish(engine, turn, "".join(parts), status, usage, streamed=True)

        if status == "ok":
            yield event(
                "done",
                {
                    "request_id": turn.request_id,
                    "provider": turn.provider,
                    "model": turn.remote,
                    "fallback_attempts": max(0, turn.attempts - 1),
                },
            )
        else:
            yield event("error", {"detail": status, "fallback_attempts": max(0, turn.attempts - 1)})

    return StreamingResponse(
        generate(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
    )


def buffered(engine, turn):
    answer = ""
    usage = {}
    status = "provider_unavailable"
    try:
        for index, candidate in enumerate(turn.candidates):
            turn.activate(candidate)
            turn.attempt_started = None
            try:
                turn.limit("provider", candidate.provider, turn.provider_rpm)
            except HTTPException as exc:
                status = exc.detail
                raise

            turn.attempts += 1
            attempt_started = turn.attempt_started = time.monotonic()
            try:
                answer, input_tokens, output_tokens = candidate.adapter.infer(
                    unseal(candidate.credential), candidate.remote, turn.context
                )
                usage = {
                    "prompt_tokens": input_tokens,
                    "completion_tokens": output_tokens,
                }
                status = "ok"
                return {
                    "content": answer,
                    "model_id": turn.model,
                    "provider": turn.provider,
                    "model": turn.remote,
                    "fallback_attempts": max(0, turn.attempts - 1),
                }
            except HTTPException as exc:
                if exc.detail == "provider_quota_or_rate_limit":
                    try:
                        set_cooldown(turn, candidate, exc)
                    except HTTPException as cooldown_error:
                        status = cooldown_error.detail
                        raise
                    if turn.auto and index + 1 < len(turn.candidates):
                        record_quota_attempt(
                            engine, turn, candidate, attempt_started, usage
                        )
                        continue
                    status = "free_models_exhausted" if turn.auto else exc.detail
                    raise HTTPException(429, status) from None
                status = exc.detail
                raise
            except Exception:
                status = "provider_unavailable"
                raise HTTPException(502, "provider_unavailable") from None
    finally:
        finish(engine, turn, answer, status, usage)
