"""One-time administrator provisioning through the protected migration-owner connection."""

import argparse
import getpass
import os
import re
from uuid import uuid4

from sqlalchemy import create_engine, text

from . import schema_v1 as s
from .security import hasher


def bootstrap(db, email):
    # The permanent marker is independent of the promoted account's lifetime.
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
    return user


def create_first_admin(db, email, password):
    """Create the initial verified operator only from the private DB-owner CLI."""
    email = email.strip().lower()
    if not re.fullmatch(r"[^@\\s]+@[^@\\s]+\\.[^@\\s]+", email):
        raise ValueError("A valid operator email is required")
    if not 12 <= len(password) <= 128:
        raise ValueError("Password must contain 12 to 128 characters")
    if db.scalar(text("SELECT 1 FROM users WHERE email=:email"), {"email": email}):
        raise ValueError("Account already exists; use the verified-account bootstrap path")
    ident = str(uuid4())
    db.execute(
        s.users.insert().values(
            id=ident,
            email=email,
            password=hasher.hash(password),
            role="user",
            active=True,
            verified=True,
        )
    )
    return bootstrap(db, email)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--create-first-admin",
        action="store_true",
        help="Create the first verified operator account locally without opening public registration.",
    )
    parser.add_argument("email")
    args = parser.parse_args()

    if args.create_first_admin:
        password = getpass.getpass("Initial NOVA AI admin password (12-128 chars): ")
        confirmation = getpass.getpass("Confirm password: ")
        if password != confirmation:
            raise SystemExit("Passwords did not match.")
        if not 12 <= len(password) <= 128:
            raise SystemExit("Password must contain 12 to 128 characters.")
    else:
        password = None

    with create_engine(os.environ["DATABASE_URL"], hide_parameters=True).begin() as db:
        if args.create_first_admin:
            create_first_admin(db, args.email, password)
        else:
            bootstrap(db, args.email)
    print("Initial administrator provisioned successfully.")
