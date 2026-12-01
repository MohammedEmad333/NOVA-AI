"""Operator-triggered delivery until an asynchronous mail queue is available."""

import argparse
import os
import secrets
import smtplib
import ssl
from email.message import EmailMessage

from sqlalchemy import select

from . import schema_v1 as s
from .main import engine, now
from .security import digest, setting


def deliver(email, purpose):
    with engine.begin() as db:
        owner = db.scalar(
            select(s.users.c.id)
            .where(
                s.users.c.email == email.lower(),
                s.users.c.active,
                s.users.c.verified.is_(purpose == "recover"),
            )
            .with_for_update()
        )
        if not owner:
            return
        raw = secrets.token_urlsafe(32)
        db.execute(
            s.tokens.delete().where(
                s.tokens.c.owner == owner, s.tokens.c.purpose == purpose
            )
        )
        db.execute(
            s.tokens.insert().values(
                id=digest(raw), owner=owner, purpose=purpose, expires=now() + 900
            )
        )
        message = EmailMessage()
        message["To"] = email
        message["From"] = os.environ["MAIL_FROM"]
        message["Subject"] = "NOVA AI account " + purpose
        message.set_content(
            "Your single-use NOVA AI code expires in 15 minutes.\n\n" + raw
        )
        with smtplib.SMTP_SSL(
            os.environ["SMTP_HOST"],
            465,
            context=ssl.create_default_context(),
            timeout=10,
        ) as smtp:
            smtp.login(os.environ["SMTP_USER"], setting("SMTP_PASSWORD"))
            smtp.send_message(message)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("purpose", choices=("verify", "recover"))
    parser.add_argument("email")
    args = parser.parse_args()
    deliver(args.email, args.purpose)
