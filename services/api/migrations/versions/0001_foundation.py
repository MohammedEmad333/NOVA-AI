from alembic import op
from nova.schema_v1 import PROVIDERS, meta, providers

revision = "0001"
down_revision = None


def upgrade():
    db = op.get_bind()
    meta.create_all(db)
    db.execute(providers.insert(), [{"id": p, "enabled": False} for p in PROVIDERS])


def downgrade():
    meta.drop_all(op.get_bind())
