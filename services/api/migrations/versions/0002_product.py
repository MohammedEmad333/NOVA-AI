from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    op.execute("""
        ALTER TABLE users ALTER COLUMN role SET DEFAULT 'user';
        CREATE TABLE admin_bootstrap (singleton boolean PRIMARY KEY CHECK (singleton), consumed_at bigint NOT NULL);
        INSERT INTO admin_bootstrap SELECT true, 0 WHERE EXISTS (SELECT FROM users WHERE role='admin');
        CREATE TABLE mail_queue (owner text REFERENCES users ON DELETE CASCADE, purpose text NOT NULL,
            attempts int NOT NULL DEFAULT 0, eligible bigint NOT NULL, PRIMARY KEY(owner,purpose));
        CREATE TABLE credential_models (credential text REFERENCES credentials ON DELETE CASCADE, model text REFERENCES models ON DELETE CASCADE,
            verified bigint NOT NULL, streaming boolean, PRIMARY KEY(credential,model));
        CREATE TABLE turns (owner text NOT NULL, conversation text NOT NULL, request_id text NOT NULL,
            state text NOT NULL, started bigint NOT NULL, PRIMARY KEY(owner,conversation,request_id),
            FOREIGN KEY(owner,conversation) REFERENCES conversations(owner,id) ON DELETE CASCADE);
        CREATE INDEX turns_active ON turns(owner, started) WHERE state='running';
        CREATE TABLE request_policy (singleton boolean PRIMARY KEY CHECK(singleton), user_rpm int NOT NULL,
            provider_rpm int NOT NULL, concurrent int NOT NULL);
        INSERT INTO request_policy VALUES (true,12,120,2);
        ALTER TABLE messages ADD COLUMN outcome text NOT NULL DEFAULT 'ok';
        DO $$ BEGIN IF EXISTS(SELECT FROM pg_roles WHERE rolname='nova_runtime') THEN
            REVOKE ALL ON admin_bootstrap FROM nova_runtime;
            REVOKE UPDATE, INSERT ON users FROM nova_runtime;
            GRANT UPDATE(active,verified,password), INSERT(id,email,password,active,verified) ON users TO nova_runtime;
        END IF; END $$;
    """)


def downgrade():
    op.execute("""
        DO $$ BEGIN IF EXISTS(SELECT FROM pg_roles WHERE rolname='nova_runtime') THEN
          GRANT UPDATE, INSERT ON users TO nova_runtime;
        END IF; END $$;
        DROP TABLE request_policy, turns, credential_models, mail_queue, admin_bootstrap;
        ALTER TABLE messages DROP COLUMN outcome;
        ALTER TABLE users ALTER COLUMN role DROP DEFAULT;
    """)
