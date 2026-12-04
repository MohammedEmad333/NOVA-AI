"""Add explicit per-credential free-tier attestation."""

from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade():
    op.execute("""
        ALTER TABLE credentials
        ADD COLUMN free_tier_confirmed boolean NOT NULL DEFAULT false;
    """)


def downgrade():
    op.execute("""
        ALTER TABLE credentials
        DROP COLUMN free_tier_confirmed;
    """)
