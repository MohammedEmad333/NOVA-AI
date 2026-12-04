"""Exercise the existing-installation path in a separate disposable database."""

from uuid import uuid4

import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from nova.main import engine


def test_existing_history_survives_upgrade_downgrade_and_reupgrade(monkeypatch):
    name = "rehearsal_" + uuid4().hex
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as admin:
        admin.exec_driver_sql(f'CREATE DATABASE "{name}"')
        isolated = sa.create_engine(engine.url.set(database=name))
        try:
            monkeypatch.setenv(
                "DATABASE_URL", isolated.url.render_as_string(hide_password=False)
            )
            config = Config("services/api/alembic.ini")
            command.upgrade(config, "0003")
            with isolated.begin() as db:
                db.exec_driver_sql("""INSERT INTO users (id,email,password,active,verified)
                    VALUES ('u','fixture@example.invalid','unused',true,true)""")
                db.exec_driver_sql("""INSERT INTO conversations(id,owner,title,created)
                    VALUES ('c','u','History',1)""")
                db.exec_driver_sql("""INSERT INTO messages(id,owner,conversation,role,content,created)
                    VALUES ('m','u','c','assistant','preserved',2)""")
            for migrate, revision in [
                (command.upgrade, "head"),
                (command.downgrade, "0003"),
                (command.upgrade, "head"),
            ]:
                migrate(config, revision)
                with isolated.connect() as db:
                    assert db.exec_driver_sql(
                        "SELECT id,content,outcome FROM messages"
                    ).one() == ("m", "preserved", "ok")
                    if revision == "head":
                        assert db.exec_driver_sql(
                            "SELECT provider,model FROM messages"
                        ).one() == (None, None)
        finally:
            isolated.dispose()
            admin.exec_driver_sql(f'DROP DATABASE "{name}" WITH (FORCE)')
