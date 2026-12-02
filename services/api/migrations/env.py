import os

from alembic import context
from nova.schema_v1 import meta
from sqlalchemy import create_engine

with create_engine(
    os.environ["DATABASE_URL"], hide_parameters=True
).begin() as connection:
    context.configure(connection=connection, target_metadata=meta)
    context.run_migrations()
