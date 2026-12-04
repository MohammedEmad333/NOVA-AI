"""Immutable initial schema shared with revision 0001."""

import sqlalchemy as s

meta = s.MetaData()


def col(name, kind=s.String, **kw):
    return s.Column(name, kind, nullable=False, **kw)


def ident():
    return col("id", primary_key=True)


def owner():
    return s.Column(
        "owner",
        s.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )


users = s.Table(
    "users",
    meta,
    ident(),
    col("email", unique=True),
    col("password"),
    col("role"),
    col("active", s.Boolean),
    col("verified", s.Boolean),
)
sessions = s.Table("sessions", meta, ident(), owner(), col("expires", s.BigInteger))
tokens = s.Table(
    "account_tokens",
    meta,
    ident(),
    owner(),
    col("purpose"),
    col("expires", s.BigInteger),
)
providers = s.Table("providers", meta, ident(), col("enabled", s.Boolean))
models = s.Table(
    "models",
    meta,
    ident(),
    s.Column("provider", s.ForeignKey("providers.id"), nullable=False),
    col("remote_id"),
    col("capabilities", s.JSON),
    s.Column("context_window", s.Integer),
    col("pricing"),
    col("available", s.Boolean),
    s.UniqueConstraint("provider", "remote_id"),
)
credentials = s.Table(
    "credentials",
    meta,
    ident(),
    owner(),
    s.Column("provider", s.ForeignKey("providers.id"), nullable=False),
    col("label"),
    col("sealed", s.LargeBinary),
    col("free_tier_confirmed", s.Boolean, server_default=s.false()),
)
chats = s.Table(
    "conversations",
    meta,
    ident(),
    owner(),
    col("title"),
    col("created", s.BigInteger),
    s.UniqueConstraint("owner", "id"),
)
messages = s.Table(
    "messages",
    meta,
    ident(),
    owner(),
    col("conversation"),
    col("role"),
    col("content", s.Text),
    col("created", s.BigInteger),
    s.Column("provider", s.String, nullable=True),
    s.Column("model", s.String, nullable=True),
    s.ForeignKeyConstraint(
        ["owner", "conversation"],
        ["conversations.owner", "conversations.id"],
        ondelete="CASCADE",
    ),
)
usage = s.Table(
    "usage",
    meta,
    ident(),
    owner(),
    col("provider"),
    col("model"),
    col("latency_ms", s.Integer),
    s.Column("input_tokens", s.Integer),
    s.Column("output_tokens", s.Integer),
    col("status"),
    col("created", s.BigInteger),
)
audit = s.Table(
    "audit", meta, ident(), owner(), col("action"), col("created", s.BigInteger)
)
s.Index(
    "ix_messages_page",
    messages.c.owner,
    messages.c.conversation,
    messages.c.created,
    messages.c.id,
)
PROVIDERS = (
    "gemini",
    "groq",
    "cerebras",
    "openrouter",
    "nvidia",
    "cloudflare",
    "huggingface",
)
