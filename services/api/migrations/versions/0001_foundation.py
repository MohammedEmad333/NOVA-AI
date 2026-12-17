from alembic import op
from nova.schema_v1 import meta, providers

# Frozen at this revision. Later providers are added by their own migrations.
PROVIDERS = (
    "gemini",
    "groq",
    "cerebras",
    "openrouter",
    "nvidia",
    "cloudflare",
    "huggingface",
)

revision = "0001"
down_revision = None


def upgrade():
    db = op.get_bind()
    meta.create_all(db)
    db.execute(providers.insert(), [{"id": p, "enabled": False} for p in PROVIDERS])


def downgrade():
    meta.drop_all(op.get_bind())
