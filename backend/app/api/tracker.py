import csv
import io
from collections import Counter
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import TZ
from ..db import get_db
from ..models import Application, ApplicationEvent, Document, Job
from ..security import require_user
from ..services import store
from ..sources.registry import SOURCES

router = APIRouter(prefix="/api", dependencies=[Depends(require_user)])
STATUSES = ["saved", "applied", "screening", "interview", "offer", "rejected", "ghosted"]
STATUS = "^(" + "|".join(STATUSES) + ")$"
FOLLOW_UP_DAYS, GHOST_DAYS = 7, 30


def today() -> date:
    return datetime.now(TZ).date()


class New(BaseModel):
    job_id: int | None = None
    company: str = Field(default="", max_length=200)
    role: str = Field(default="", max_length=300)
    location: str = Field(default="", max_length=200)
    url: str = Field(default="", max_length=3000, pattern=r"^(https?://.*)?$")
    status: str = Field(default="applied", pattern=STATUS)
    applied_on: date | None = None
    document_id: int | None = None


class Patch(BaseModel):
    company: str | None = Field(default=None, max_length=200)
    role: str | None = Field(default=None, min_length=1, max_length=300)
    location: str | None = Field(default=None, max_length=200)
    url: str | None = Field(default=None, max_length=3000, pattern=r"^(https?://.*)?$")
    status: str | None = Field(default=None, pattern=STATUS)
    applied_on: date | None = None
    salary: str | None = Field(default=None, max_length=200)
    contact_name: str | None = Field(default=None, max_length=200)
    contact_email: str | None = Field(default=None, max_length=200)
    document_id: int | None = None
    next_action: str | None = Field(default=None, max_length=300)
    next_action_on: date | None = None
    notes: str | None = Field(default=None, max_length=10000)


def out(a: Application, labels: dict[int, str]) -> dict:
    last = a.events[-1].at.astimezone(TZ).date() if a.events else a.applied_on
    quiet = (today() - max(filter(None, [last, a.applied_on]), default=today())).days
    waiting = a.status in ("applied", "screening", "interview")
    return {
        "id": a.id, "job_id": a.job_id, "company": a.company, "role": a.role, "location": a.location, "url": a.url, "source": a.source,
        "source_label": SOURCES.get(a.source, ("Added by you",))[0], "match": a.match, "status": a.status, "applied_on": a.applied_on,
        "salary": a.salary, "contact_name": a.contact_name, "contact_email": a.contact_email, "document_id": a.document_id,
        "document_label": labels.get(a.document_id), "next_action": a.next_action, "next_action_on": a.next_action_on, "notes": a.notes,
        "has_description": bool(a.description), "quiet_days": quiet if waiting else None,
        "due": bool(a.next_action_on and a.next_action_on <= today() and waiting),
        "maybe_ghosted": waiting and quiet >= GHOST_DAYS, "events": [{"status": e.status, "at": e.at} for e in a.events],
    }


def _labels(db: Session) -> dict[int, str]:
    return dict(db.query(Document.id, Document.label).all())


def _salary(job: Job) -> str:
    if not job.salary_max:
        return ""
    low, high = job.salary_min or job.salary_max, job.salary_max
    if job.currency == "INR":
        return f"₹{low / 1e5:g}-{high / 1e5:g} LPA"
    return f"{job.currency} {low:,.0f}-{high:,.0f}"


def _set_status(db: Session, a: Application, status: str):
    if a.events and a.status == status:
        return
    a.status = status
    a.events.append(ApplicationEvent(status=status))
    if status != "saved" and not a.applied_on:
        a.applied_on = today()
    if status == "applied" and not a.next_action_on:
        a.next_action, a.next_action_on = "Follow up", a.applied_on + timedelta(days=FOLLOW_UP_DAYS)
    if a.job_id and (job := db.get(Job, a.job_id)):
        job.status = "saved" if status == "saved" else "applied"


@router.get("/applications")
def listing(db: Session = Depends(get_db)):
    labels = _labels(db)
    rows = db.query(Application).order_by(Application.applied_on.desc().nulls_last(), Application.id.desc())
    return [out(a, labels) for a in rows]


@router.post("/applications")
def create(body: New, db: Session = Depends(get_db)):
    if body.document_id and not db.get(Document, body.document_id):
        raise HTTPException(422, "That CV version no longer exists")
    if body.job_id:
        job = db.query(Job).filter_by(id=body.job_id).with_for_update().first()
        if not job:
            raise HTTPException(404, "That job no longer exists")
        a = db.query(Application).filter_by(job_id=job.id).first()
        if not a:
            a = Application(job_id=job.id, company=job.company, role=job.title, location=job.location, url=job.url, match=job.score,
                            source=job.sources[0].source if job.sources else "manual", description=job.description, salary=_salary(job),
                            contact_name=job.poster_name, contact_email=job.emails[0] if job.emails else "")
            db.add(a)
    elif body.role.strip():
        a = Application(company=body.company.strip(), role=body.role.strip(), location=body.location, url=body.url, source="manual")
        db.add(a)
    else:
        raise HTTPException(422, "Enter the job title")
    a.document_id = body.document_id or a.document_id
    a.applied_on = body.applied_on or a.applied_on
    _set_status(db, a, body.status)
    db.commit()
    return out(a, _labels(db))


def _get(db: Session, app_id: int) -> Application:
    a = db.get(Application, app_id)
    if not a:
        raise HTTPException(404, "That application no longer exists")
    return a


@router.get("/applications/export.csv")
def export(db: Session = Depends(get_db)):
    labels, buffer = _labels(db), io.StringIO()
    cols = ["company", "role", "location", "status", "applied_on", "match", "source_label", "salary", "contact_name", "contact_email",
            "document_label", "next_action", "next_action_on", "url", "notes"]
    writer = csv.writer(buffer)
    writer.writerow(cols)

    def safe(value):  # stops spreadsheet apps from running text as a formula
        text = "" if value is None else str(value)
        return "'" + text if text[:1] in "=+-@\t\r" else text

    for a in db.query(Application).order_by(Application.id):
        row = out(a, labels)
        writer.writerow([safe(row[c]) for c in cols])
    return Response("﻿" + buffer.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="applications-{today()}.csv"'})


@router.get("/applications/{app_id}")
def detail(app_id: int, db: Session = Depends(get_db)):
    a = _get(db, app_id)
    return {**out(a, _labels(db)), "description": a.description}


@router.patch("/applications/{app_id}")
def update(app_id: int, body: Patch, db: Session = Depends(get_db)):
    a = _get(db, app_id)
    data = body.model_dump(exclude_unset=True)
    status = data.pop("status", None)
    if data.get("document_id") and not db.get(Document, data["document_id"]):
        raise HTTPException(422, "That CV version no longer exists")
    for k, v in data.items():
        setattr(a, k, v if v is not None or k in ("applied_on", "document_id", "next_action_on") else "")
    if status:
        _set_status(db, a, status)
    db.commit()
    return out(a, _labels(db))


@router.delete("/applications/{app_id}")
def delete(app_id: int, db: Session = Depends(get_db)):
    a = _get(db, app_id)
    if a.job_id and (job := db.get(Job, a.job_id)):
        job.status = "saved"
    db.delete(a)
    db.commit()


@router.get("/stats")
def stats(db: Session = Depends(get_db)):
    apps = [a for a in db.query(Application) if a.status != "saved" and a.applied_on]
    per_day = Counter(a.applied_on for a in apps)
    now_day = today()

    # Today not being done yet doesn't break a streak.
    streak, day = 0, now_day if per_day[now_day] else now_day - timedelta(days=1)
    while per_day[day]:
        streak, day = streak + 1, day - timedelta(days=1)
    best = run = 0
    previous = None
    for d in sorted(d for d in per_day if per_day[d]):
        run = run + 1 if previous and d - previous == timedelta(days=1) else 1
        best, previous = max(best, run), d

    def reached(a: Application, *names: str) -> bool:
        return a.status in names or any(e.status in names for e in a.events)

    def group(key, label):
        rows: dict = {}
        for a in apps:
            k = key(a)
            if k is None:
                continue
            r = rows.setdefault(k, {"label": label(k), "applied": 0, "replied": 0, "interview": 0})
            r["applied"] += 1
            r["replied"] += reached(a, "screening", "interview", "offer", "rejected")
            r["interview"] += reached(a, "interview", "offer")
        return sorted(rows.values(), key=lambda r: -r["applied"])[:10]

    labels = _labels(db)
    week = sum(n for d, n in per_day.items() if d > now_day - timedelta(days=7))
    waiting = [a for a in apps if a.status in ("applied", "screening", "interview")]
    return {
        "today": per_day[now_day], "date": now_day, "goal": store.get(db, "daily_goal"), "target": store.get(db, "target"), "total": len(apps),
        "week": week, "streak": streak, "best_streak": best, "days": {d.isoformat(): n for d, n in per_day.items() if d > now_day - timedelta(days=371)},
        "due": sum(1 for a in waiting if a.next_action_on and a.next_action_on <= now_day),
        "funnel": [
            {"label": "Applied", "count": len(apps)},
            {"label": "Heard back", "count": sum(reached(a, "screening", "interview", "offer", "rejected") for a in apps)},
            {"label": "Interview", "count": sum(reached(a, "interview", "offer") for a in apps)},
            {"label": "Offer", "count": sum(reached(a, "offer") for a in apps)},
        ],
        "by_source": group(lambda a: a.source, lambda k: SOURCES.get(k, ("Added by you",))[0]),
        "by_cv": group(lambda a: a.document_id, lambda k: labels.get(k, "Removed version")),
    }
