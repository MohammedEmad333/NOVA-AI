import os

from alembic import context
from nova import schema_v1, schema_v2
from sqlalchemy import create_engine

with create_engine(
    os.environ["DATABASE_URL"], hide_parameters=True
).begin() as connection:
    context.configure(connection=connection, target_metadata=[schema_v1.meta, schema_v2.meta])
    context.run_migrations()
