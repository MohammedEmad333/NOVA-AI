import time

from sqlalchemy import text

from .mail import deliver
from .main import engine, now


def work():
    with engine.begin() as db:
        item = db.execute(
            text("""WITH job AS (
            SELECT owner,purpose FROM mail_queue WHERE eligible<=:stamp AND attempts<6
            ORDER BY eligible LIMIT 1 FOR UPDATE SKIP LOCKED)
            UPDATE mail_queue q SET attempts=attempts+1,eligible=:lease FROM job,users u
            WHERE q.owner=job.owner AND q.purpose=job.purpose AND u.id=q.owner
            RETURNING q.owner,q.purpose,u.email,q.eligible"""),
            {"stamp": now(), "lease": now() + 90},
        ).first()
    if not item:
        return False
    try:
        deliver(item.email, item.purpose)
    except Exception:
        return True
    with engine.begin() as db:
        db.execute(
            text(
                "DELETE FROM mail_queue WHERE owner=:owner AND purpose=:purpose AND eligible=:eligible"
            ),
            dict(item._mapping),
        )
    return True


if __name__ == "__main__":
    while True:
        try:
            if work():
                continue
        except Exception:
            pass
        time.sleep(2)
