from fastapi import APIRouter, Depends, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import CompanyBoard, Document, Job, Source, Task
from ..security import require_user
from ..services import cv, cvparse, store
from ..sources.registry import SOURCES, STARTER_BOARDS

router = APIRouter(prefix="/api/profile", dependencies=[Depends(require_user)])


class Link(BaseModel):
    label: str = Field(default="", max_length=60)
    url: str = Field(max_length=500, pattern=r"^https?://")


class Skill(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    level: str = Field(default="good", pattern="^(core|good|learning)$")


class Line(BaseModel):
    id: str = Field(max_length=20)
    text: str = Field(max_length=800)


class Entry(BaseModel):
    id: str = Field(max_length=20)
    kind: str = Field(pattern="^(experience|project|education|certification)$")
    title: str = Field(default="", max_length=200)
    org: str = Field(default="", max_length=200)
    start: str = Field(default="", max_length=40)
    end: str = Field(default="", max_length=40)
    bullets: list[Line] = []


class ProfileData(BaseModel):
    name: str = Field(default="", max_length=120)
    email: str = Field(default="", max_length=200)
    phone: str = Field(default="", max_length=40)
    location: str = Field(default="", max_length=120)
    links: list[Link] = []
    headline: str = Field(default="", max_length=150)
    summary: str = Field(default="", max_length=2000)
    years: float | None = Field(default=None, ge=0, le=60)
    roles: list[str] = Field(default=[], max_length=15)
    skills: list[Skill] = Field(default=[], max_length=120)
    entries: list[Entry] = Field(default=[], max_length=60)
    locations: list[str] = Field(default=[], max_length=30)
    work_modes: list[str] = ["remote", "hybrid", "onsite"]
    relocate: bool = False
    country: str = Field(default="India", max_length=60)
    authorized: list[str] = []
    languages: list[str] = ["English", "Hindi"]
    salary_min: float | None = Field(default=None, ge=0)
    currency: str = Field(default="INR", max_length=5)
    notice: str = Field(default="", max_length=60)
    avoid_companies: list[str] = []
    avoid_keywords: list[str] = []
    avoid_levels: list[str] = []


class Update(BaseModel):
    data: ProfileData
    step: int = Field(default=0, ge=0, le=10)
    onboarded: bool = False


def number_entries(data: dict):
    """Gives every entry and bullet a stable, unique ID. Tailored CVs point at these."""
    seen: set[str] = set()

    def unique(current: str, prefix: str) -> str:
        n = 1
        while not current or current in seen:
            current = f"{prefix}{n}"
            n += 1
        seen.add(current)
        return current

    for e in data["entries"]:
        e["id"] = unique(e["id"], "e")
        e["bullets"] = [b for b in e["bullets"] if b["text"].strip()]
        for b in e["bullets"]:
            b["id"] = unique(b["id"], f"{e['id']}b")


def _out(row):
    return {"data": ProfileData(**row.data).model_dump(), "step": row.step, "onboarded": row.onboarded, "has_cv": bool(row.cv_text)}


@router.get("")
def read(db: Session = Depends(get_db)):
    return _out(store.profile(db))


@router.put("")
def update(body: Update, db: Session = Depends(get_db)):
    row = store.profile(db)
    data = body.data.model_dump()
    number_entries(data)
    first_time = body.onboarded and not row.onboarded
    changed = data != row.data
    row.data, row.step, row.onboarded = data, body.step, body.onboarded or row.onboarded
    if first_time:
        have = {s.key for s in db.query(Source)}
        db.add_all(Source(key=k, enabled=True) for k in SOURCES if k not in have)
        if not db.query(CompanyBoard).count():
            db.add_all(CompanyBoard(ats=a, slug=s, name=n) for a, s, n in STARTER_BOARDS)
        db.add(Task(kind="fetch"))
    elif changed and row.onboarded:
        if not db.query(Task).filter_by(kind="rescore", status="queued").first():
            db.add(Task(kind="rescore"))
        for doc in db.query(Document).filter(Document.status != "queued"):
            cv.refresh(doc, data, db.get(Job, doc.job_id) if doc.job_id else None)
    db.commit()
    return _out(row)


@router.post("/cv")
async def upload(file: UploadFile, db: Session = Depends(get_db)):
    """Returns a draft for the user to review. Nothing on the profile changes until they save."""
    data = await file.read(8_000_001)
    if len(data) > 8_000_000:
        raise HTTPException(413, "Please use a file under 8 MB")
    try:
        text = cvparse.read(file.filename or "", data)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    except Exception as e:  # damaged or password-protected files fail in many different ways
        raise HTTPException(422, "That file could not be read. Try exporting it as a PDF again.") from e
    if len(text) < 100:
        raise HTTPException(422, "No text was found. Scanned CVs need to be exported as text first.")
    store.profile(db).cv_text = text
    db.commit()
    return cvparse.draft(text)
