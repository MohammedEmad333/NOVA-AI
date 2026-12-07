"""Post-foundation schema objects introduced by later migrations."""

import sqlalchemy as s

from . import schema_v1

meta = s.MetaData()

google_cloud_links = s.Table(
    "google_cloud_links",
    meta,
    s.Column(
        "credential",
        s.String,
        primary_key=True,
    ),
    s.Column(
        "owner",
        s.ForeignKey(schema_v1.users.c.id, ondelete="CASCADE"),
        nullable=False,
        index=True,
    ),
    s.Column("sealed_refresh_token", s.LargeBinary, nullable=False),
    s.Column("project_number", s.String, nullable=False),
    s.Column("billing_enabled", s.Boolean, nullable=False),
    s.Column("billing_account_linked", s.Boolean, nullable=False),
    s.Column("checked_at", s.BigInteger, nullable=False),
    s.ForeignKeyConstraint(
        ("credential", "owner"),
        (schema_v1.credentials.c.id, schema_v1.credentials.c.owner),
        ondelete="CASCADE",
    ),
)
