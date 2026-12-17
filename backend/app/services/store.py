"""Settings and profile helpers shared by the API and worker."""
from sqlalchemy.orm import Session

from ..models import Profile, Setting
from ..security import decrypt, encrypt

DEFAULTS = {
    "daily_goal": 25,
    "target": 800,
    "fetch_time": "07:00",
    "gmail": "",
    "email_subject": "",
    "email_body": "",
    "hermes_consent": False,
    "hermes_limit": 5,
    "hermes_requested": False,
    "imap_user": "",
    "imap_label": "job-alerts",
    "providers": ["hunter", "apollo", "tomba", "prospeo"],
    "providers_paused": [],
    "last_fetch": "",
}


def get(db: Session, key: str):
    row = db.get(Setting, key)
    return DEFAULTS.get(key) if row is None else row.value


def put(db: Session, key: str, value):
    row = db.get(Setting, key)
    if row:
        row.value = value
    else:
        db.add(Setting(key=key, value=value))
        db.flush()


def get_secret(db: Session, key: str) -> str:
    value = get(db, f"secret:{key}")
    return decrypt(value) if value else ""


def put_secret(db: Session, key: str, value: str):
    put(db, f"secret:{key}", encrypt(value) if value else "")


def profile(db: Session) -> Profile:
    row = db.get(Profile, 1)
    if not row:
        row = Profile(id=1, data={}, cv_text="", step=0, onboarded=False)
        db.add(row)
        db.flush()
    return row
