"""Background loop: the daily fetch, "Fetch now", and re-scoring after profile changes."""
import logging
import time
from datetime import datetime

from sqlalchemy.orm import Session

from .config import TZ
from .db import SessionLocal
from .models import Job, Source, Task, now
from .services import ingest, store
from .sources import email_alerts
from .sources.feeds import FEEDS, fresh

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("worker")


def fetch_all(db: Session) -> str:
    jobs = {**FEEDS, "email_alerts": email_alerts.fetch}
    total = 0
    for key, fn in jobs.items():
        row = db.get(Source, key)
        if row and not row.enabled:
            continue
        if key == "email_alerts" and not store.get_secret(db, "imap_password"):
            continue
        try:
            items = fresh(fn(db))
            counts = ingest.run(db, key, items)
            ingest.mark(db, key, "ok", "", len(items), counts["added"])
            total += counts["added"]
            log.info("%s: %s found, %s", key, len(items), counts)
        except Exception as e:  # one broken source must never stop the others
            db.rollback()
            log.exception("%s failed", key)
            ingest.mark(db, key, "error", f"{type(e).__name__}: {e}")
    return f"{total} new jobs"


def rescore_all(db: Session) -> str:
    profile = store.profile(db).data
    ids = [i for (i,) in db.query(Job.id).filter(Job.status != "applied")]
    for start in range(0, len(ids), 200):
        for job in db.query(Job).filter(Job.id.in_(ids[start: start + 200])):
            ingest.rescore(job, profile)
        db.commit()
    return f"{len(ids)} jobs re-scored"


WORK = {"fetch": fetch_all, "rescore": rescore_all}


def due(db: Session) -> bool:
    """True once per day after the chosen time, including after the machine was off."""
    if not store.profile(db).onboarded:
        return False
    local = datetime.now(TZ)
    return local.strftime("%H:%M") >= store.get(db, "fetch_time") and store.get(db, "last_fetch") != local.date().isoformat()


def tick():
    with SessionLocal() as db:
        if due(db):
            store.put(db, "last_fetch", datetime.now(TZ).date().isoformat())
            if not db.query(Task).filter_by(kind="fetch", status="queued").first():
                db.add(Task(kind="fetch"))
            db.commit()
        task = db.query(Task).filter_by(status="queued").order_by(Task.id).with_for_update(skip_locked=True).first()
        if not task:
            db.commit()
            return
        task.status = "running"
        db.commit()
        try:
            task.detail, status = WORK[task.kind](db), "done"
        except Exception as e:
            log.exception("task %s failed", task.kind)
            db.rollback()
            task.detail, status = f"{type(e).__name__}: {e}"[:500], "failed"
        task.status, task.finished_at = status, now()
        db.commit()


def main():
    with SessionLocal() as db:  # anything left "running" was cut off by a restart
        db.query(Task).filter_by(status="running").update({"status": "queued"})
        db.commit()
    log.info("worker started")
    while True:
        try:
            tick()
        except Exception:
            log.exception("tick failed")
        time.sleep(3)


if __name__ == "__main__":
    main()
