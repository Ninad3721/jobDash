"""What the page reader on the PC may do: ask what to search for, hand in postings, report trouble."""
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import TZ
from ..db import get_db
from ..models import Source, now
from ..security import require_token
from ..services import ingest, store
from ..sources.registry import HERMES

router = APIRouter(prefix="/api/hermes", dependencies=[Depends(require_token("hermes"))])


def queries(profile: dict) -> list[dict]:
    """Up to four searches: your main roles, each with your main place or remote."""
    roles = profile.get("roles", [])[:3]
    places = profile.get("locations", [])[:2]
    modes = profile.get("work_modes") or []
    spots = [*places, *(["Remote"] if "remote" in modes else [])] or [profile.get("country") or "India"]
    pairs = [(r, s) for s in spots for r in roles]
    years = profile.get("years")
    return [{"role": r, "location": s, "years": int(years) if years is not None else None} for r, s in pairs[:4]]


@router.get("/ping")
def ping():
    return {"ok": True}


@router.get("/plan")
def plan(db: Session = Depends(get_db)):
    if not store.get(db, "hermes_consent"):
        return {"due": [], "queries": [], "limit": 0, "reason": "Not switched on in the app yet"}
    row = store.profile(db)
    asked, local = store.get(db, "hermes_requested"), datetime.now(TZ)
    after_time = local.strftime("%H:%M") >= store.get(db, "fetch_time")
    due = []
    for key in HERMES:
        s = db.get(Source, key)
        if s and (not s.enabled or s.status == "stopped"):
            continue
        # A failed reader waits for the next day too, so a broken page is never hammered.
        ran_today = s and s.last_run and s.last_run.astimezone(TZ).date() == local.date()
        recently = s and s.last_run and now() - s.last_run < timedelta(hours=1)
        if (asked and not recently) or (after_time and not ran_today):
            due.append(key)
    store.put(db, "hermes_requested", False)
    db.commit()
    return {"due": due, "queries": queries(row.data), "limit": store.get(db, "hermes_limit"), "reason": ""}


class Upload(BaseModel):
    items: list[dict] = Field(max_length=60)


def _source(key: str) -> str:
    if key not in HERMES:
        raise HTTPException(404, "Unknown source")
    return key


@router.post("/jobs/{source}")
def upload(source: str, body: Upload, db: Session = Depends(get_db)):
    _source(source)
    if not store.get(db, "hermes_consent"):
        raise HTTPException(409, "Not switched on in the app")
    good, bad = [], 0
    for item in body.items:
        try:
            good.append(ingest.RawJob(**item))
        except ValueError:
            bad += 1
    counts = ingest.run(db, source, good)
    ingest.mark(db, source, "ok", f"{bad} unreadable items skipped" if bad else "", len(body.items), counts["added"])
    return {**counts, "unreadable": bad}


class Report(BaseModel):
    status: str = Field(pattern="^(error|stopped)$")
    message: str = Field(default="", max_length=400)


@router.post("/report/{source}")
def report(source: str, body: Report, db: Session = Depends(get_db)):
    """`stopped` means the site showed a warning, sign-in page or CAPTCHA. It stays off until the user turns it back on."""
    ingest.mark(db, _source(source), body.status, body.message)
