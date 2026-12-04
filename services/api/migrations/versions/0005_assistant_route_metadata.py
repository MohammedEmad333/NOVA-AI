"""Persist the provider and model that produced each assistant message."""

from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade():
    op.execute("""
        ALTER TABLE messages
        ADD COLUMN provider text,
        ADD COLUMN model text;
    """)


def downgrade():
    op.execute("""
        ALTER TABLE messages
        DROP COLUMN model,
        DROP COLUMN provider;
    """)
