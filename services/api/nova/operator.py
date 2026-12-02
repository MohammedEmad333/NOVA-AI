"""Invoke using the migration-owner login on the private data network."""

import argparse
import os

from sqlalchemy import create_engine, text


def bootstrap(db, email):
    # Permanent marker is independent of the promoted account's lifetime.
    if not db.scalar(
        text(
            "INSERT INTO admin_bootstrap VALUES(true,extract(epoch from now())::bigint) ON CONFLICT DO NOTHING RETURNING singleton"
        )
    ):
        raise ValueError("Bootstrap already consumed")
    user = db.scalar(
        text(
            "UPDATE users SET role='admin' WHERE email=:email AND verified AND active RETURNING id"
        ),
        {"email": email.lower()},
    )
    if not user:
        raise ValueError("An active, verified account is required")
    db.execute(text("DELETE FROM sessions WHERE owner=:id"), {"id": user})
    db.execute(
        text(
            "INSERT INTO audit VALUES(gen_random_uuid()::text,:id,'admin.bootstrap',extract(epoch from now())::bigint)"
        ),
        {"id": user},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("email")
    args = parser.parse_args()
    with create_engine(os.environ["DATABASE_URL"], hide_parameters=True).begin() as db:
        bootstrap(db, args.email)
