"""Post-foundation schema objects introduced by later migrations."""

import sqlalchemy as s

from .schema_v1 import meta

google_cloud_links = s.Table(
    "google_cloud_links",
    meta,
    s.Column(
        "credential",
        s.ForeignKey("credentials.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    s.Column(
        "owner",
        s.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    ),
    s.Column("sealed_refresh_token", s.LargeBinary, nullable=False),
    s.Column("project_number", s.String, nullable=False),
    s.Column("billing_enabled", s.Boolean, nullable=False),
    s.Column("billing_account_linked", s.Boolean, nullable=False),
    s.Column("checked_at", s.BigInteger, nullable=False),
)
