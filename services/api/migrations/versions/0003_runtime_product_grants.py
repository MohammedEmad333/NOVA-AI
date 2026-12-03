"""Grant the runtime database role access to revision 0002 product tables."""

from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade():
    op.execute("""
        DO $$ BEGIN
          IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'nova_runtime') THEN
            EXECUTE 'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE mail_queue, credential_models, turns, request_policy TO nova_runtime';
          END IF;
        END $$;
    """)


def downgrade():
    op.execute("""
        DO $$ BEGIN
          IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'nova_runtime') THEN
            EXECUTE 'REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLE mail_queue, credential_models, turns, request_policy FROM nova_runtime';
          END IF;
        END $$;
    """)
