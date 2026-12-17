"""Register Z.ai as a disabled provider until an administrator enables it."""

from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade():
    op.execute(
        "INSERT INTO providers(id, enabled) VALUES ('zai', false) ON CONFLICT (id) DO NOTHING"
    )


def downgrade():
    # Keep the row when credentials or models still reference it; older code ignores it.
    op.execute("""
        DELETE FROM providers p WHERE p.id = 'zai'
        AND NOT EXISTS (SELECT 1 FROM credentials c WHERE c.provider = p.id)
        AND NOT EXISTS (SELECT 1 FROM models m WHERE m.provider = p.id)
    """)
