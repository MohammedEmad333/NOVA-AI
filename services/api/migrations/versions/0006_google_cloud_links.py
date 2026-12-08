"""Store encrypted Google Cloud links with tenant-bound cascading cleanup."""

from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade():
    op.execute("""
        ALTER TABLE credentials ADD CONSTRAINT credentials_id_owner_key UNIQUE (id, owner);
        CREATE TABLE google_cloud_links (
            credential text PRIMARY KEY,
            owner text NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            sealed_refresh_token bytea NOT NULL,
            project_number text NOT NULL,
            billing_enabled boolean NOT NULL,
            billing_account_linked boolean NOT NULL,
            checked_at bigint NOT NULL,
            FOREIGN KEY (credential, owner) REFERENCES credentials(id, owner) ON DELETE CASCADE
        );
        CREATE INDEX ix_google_cloud_links_owner ON google_cloud_links(owner);
        DO $$ BEGIN
          IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'nova_runtime') THEN
            EXECUTE 'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE google_cloud_links TO nova_runtime';
          END IF;
        END $$;
    """)


def downgrade():
    op.execute("""
        DROP TABLE google_cloud_links;
        ALTER TABLE credentials DROP CONSTRAINT credentials_id_owner_key;
    """)
