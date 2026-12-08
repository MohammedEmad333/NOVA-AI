"""Offline, atomic rewrap of credential ciphertext. Run in maintenance mode."""

import base64
import os
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import create_engine, select, text

from . import schema_v1 as s
from .eligibility import TOKEN_BINDING
from .schema_v2 import google_cloud_links
from .security import aad, cipher


def rewrap(db, old, new):
    db.execute(text("LOCK TABLE credentials IN ACCESS EXCLUSIVE MODE"))
    for row in db.execute(select(s.credentials)):
        binding = aad(row.owner, row.provider, row.id)
        plain = old.decrypt(row.sealed[:12], row.sealed[12:], binding)
        iv = os.urandom(12)
        db.execute(
            s.credentials.update()
            .where(s.credentials.c.owner == row.owner, s.credentials.c.id == row.id)
            .values(sealed=iv + new.encrypt(iv, plain, binding))
        )

    if db.scalar(text("SELECT to_regclass('public.google_cloud_links')")):
        db.execute(text("LOCK TABLE google_cloud_links IN ACCESS EXCLUSIVE MODE"))
        for row in db.execute(select(google_cloud_links)):
            binding = aad(row.owner, TOKEN_BINDING, row.credential)
            value = row.sealed_refresh_token
            plain = old.decrypt(value[:12], value[12:], binding)
            iv = os.urandom(12)
            db.execute(
                google_cloud_links.update()
                .where(google_cloud_links.c.credential == row.credential)
                .values(sealed_refresh_token=iv + new.encrypt(iv, plain, binding))
            )


if __name__ == "__main__":
    key = base64.b64decode(
        Path(os.environ["NEXT_MASTER_KEY_FILE"]).read_text().strip(), validate=True
    )
    if len(key) != 32:
        raise ValueError("Expected 32 bytes")
    with create_engine(os.environ["DATABASE_URL"], hide_parameters=True).begin() as db:
        rewrap(db, cipher(), AESGCM(key))
