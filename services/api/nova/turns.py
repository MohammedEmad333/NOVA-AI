"""Reservation and finalization boundaries for synchronous and streamed turns."""

import asyncio
import json
import time
from contextlib import aclosing
from dataclasses import dataclass
from uuid import uuid4

import sqlalchemy as sa
from fastapi import HTTPException
from fastapi.responses import StreamingResponse

from . import schema_v1 as s
from .security import unseal


@dataclass
class Turn:
    owner: str
    conversation: str
    request_id: str
    provider: str
    model: str
    remote: str
    context: list
    credential: object
    adapter: object
    started: float


def reserve(engine, owner, conversation, body, owned, adapter, limit):
    request_id = str(body.request_id or uuid4())
    args = {
        "owner": owner,
        "chat": conversation,
        "req": request_id,
        "now": int(time.time()),
    }
    with engine.begin() as db:
        db.execute(
            sa.select(s.users.c.id).where(s.users.c.id == owner).with_for_update()
        )
        owned(db, s.chats, owner, conversation)
        key = owned(db, s.credentials, owner, body.credential_id)
        impl = adapter(db, key)
        model = db.execute(
            sa.text("""SELECT m.* FROM models m JOIN credential_models cm ON cm.model=m.id
            WHERE cm.credential=:key AND cm.verified>:cutoff AND m.available AND m.provider=:provider
            AND (CAST(:model AS text) IS NULL OR m.id=:model) ORDER BY m.id LIMIT 1"""),
            {
                "key": key.id,
                "cutoff": args["now"] - 86400,
                "provider": key.provider,
                "model": body.model_id,
            },
        ).first()
        if model is None:
            raise HTTPException(409, "test_model_first")
        db.execute(
            sa.text(
                "UPDATE turns SET state='interrupted' WHERE owner=:owner AND state='running' AND started < :now-120"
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
        limit("provider", key.provider, policy.provider_rpm)
        history = db.execute(
            sa.text("""SELECT role,content FROM messages WHERE owner=:owner AND conversation=:chat AND outcome='ok'
            ORDER BY created DESC,id DESC LIMIT 24"""),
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
        return Turn(
            owner,
            conversation,
            request_id,
            key.provider,
            model.id,
            model.remote_id,
            context,
            key,
            impl,
            time.monotonic(),
        )


def finish(engine, turn, answer, status, usage, streamed=False):
    def tokens(name):
        v = usage.get(name)
        return v if type(v) is int and 0 <= v < 2**31 else None

    with engine.begin() as db:
        if not db.scalar(
            sa.text("""UPDATE turns SET state=:status WHERE owner=:owner AND conversation=:chat AND request_id=:req
                    AND state='running' RETURNING request_id"""),
            {
                "status": status,
                "owner": turn.owner,
                "chat": turn.conversation,
                "req": turn.request_id,
            },
        ):
            return
        db.execute(
            s.usage.insert().values(
                id=str(uuid4()),
                owner=turn.owner,
                provider=turn.provider,
                model=turn.model,
                status=status,
                latency_ms=int((time.monotonic() - turn.started) * 1000),
                input_tokens=tokens("prompt_tokens"),
                output_tokens=tokens("completion_tokens"),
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
                    "INSERT INTO messages(id,owner,conversation,role,content,created,outcome) VALUES(:id,:owner,:chat,:role,:content,:stamp,:status)"
                ),
                {
                    "id": str(uuid4()),
                    "owner": turn.owner,
                    "chat": turn.conversation,
                    "role": role,
                    "content": content,
                    "stamp": stamp + n,
                    "status": status,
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
            async with aclosing(
                turn.adapter.stream(unseal(turn.credential), turn.remote, turn.context)
            ) as upstream:
                async for piece, counts in upstream:
                    usage.update(counts)
                    if piece:
                        length += len(piece)
                        if length > 100000:
                            raise HTTPException(502, "output_limit")
                        parts.append(piece)
                        yield event("delta", {"text": piece})
            status = "ok"
        except HTTPException as exc:
            status = exc.detail
        except (asyncio.CancelledError, GeneratorExit):
            raise
        except Exception:
            status = "provider_unavailable"
        finally:
            finish(engine, turn, "".join(parts), status, usage, streamed=True)
        yield (
            event("done", {"request_id": turn.request_id})
            if status == "ok"
            else event("error", {"detail": status})
        )

    return StreamingResponse(
        generate(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
    )


def buffered(engine, turn):
    answer = ""
    counts = {}
    status = "provider_unavailable"
    try:
        answer, inp, out = turn.adapter.infer(
            unseal(turn.credential), turn.remote, turn.context
        )
        counts = {"prompt_tokens": inp, "completion_tokens": out}
        status = "ok"
        return {"content": answer, "model_id": turn.model}
    except HTTPException as exc:
        status = exc.detail
        raise
    finally:
        finish(engine, turn, answer, status, counts)
