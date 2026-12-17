import re

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Document, Job
from ..security import require_user
from ..services import cv, store

router = APIRouter(prefix="/api/documents", dependencies=[Depends(require_user)])


def out(d: Document, job: Job | None) -> dict:
    return {"id": d.id, "job_id": d.job_id, "label": d.label, "status": d.status, "want_letter": d.want_letter, "has_letter": bool(d.content.get("letter")),
            "blocks": sum(c["level"] == "block" for c in d.checks), "warnings": sum(c["level"] == "warn" for c in d.checks),
            "score": job.score if job else None, "created_at": d.created_at, "updated_at": d.updated_at, "note": d.note}


def _get(db: Session, doc_id: int) -> Document:
    d = db.get(Document, doc_id)
    if not d:
        raise HTTPException(404, "That CV version no longer exists")
    return d


@router.get("")
def listing(db: Session = Depends(get_db)):
    return [out(d, db.get(Job, d.job_id) if d.job_id else None) for d in db.query(Document).order_by(Document.updated_at.desc())]


class Create(BaseModel):
    job_id: int | None = None
    how: str = Field(default="queue", pattern="^(queue|manual)$")
    letter: bool = False


@router.post("")
def create(body: Create, db: Session = Depends(get_db)):
    job = db.get(Job, body.job_id) if body.job_id else None
    profile = store.profile(db).data
    if not profile.get("entries"):
        raise HTTPException(422, "Add your experience to your profile first")
    if body.how == "queue":
        if not job:
            raise HTTPException(422, "Choose a job to tailor for")
        doc = cv.queue(db, job, body.letter)
        doc.note = ""
    else:
        doc = Document(job_id=job.id if job else None, label=f"{job.title}, {job.company}".strip(", ") if job else "General CV",
                       content=cv.default_content(profile))
        db.add(doc)
        cv.refresh(doc, profile, job)
    db.commit()
    return out(doc, job)


@router.get("/{doc_id}")
def detail(doc_id: int, db: Session = Depends(get_db)):
    d = _get(db, doc_id)
    job = db.get(Job, d.job_id) if d.job_id else None
    return {**out(d, job), "content": d.content or cv.Content().model_dump(), "checks": d.checks, "job_title": job.title if job else "",
            "job_company": job.company if job else ""}


@router.put("/{doc_id}")
def update(doc_id: int, body: cv.Content, db: Session = Depends(get_db)):
    d = _get(db, doc_id)
    cv.save(db, d, body)
    db.commit()
    return detail(doc_id, db)


@router.delete("/{doc_id}")
def delete(doc_id: int, db: Session = Depends(get_db)):
    db.delete(_get(db, doc_id))
    db.commit()


TYPES = {"pdf": "application/pdf", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


@router.get("/{doc_id}/{kind}.{ext}")
def download(doc_id: int, kind: str, ext: str, inline: bool = False, db: Session = Depends(get_db)):
    d = _get(db, doc_id)
    if kind not in ("resume", "cv", "letter") or ext not in TYPES or not d.content:
        raise HTTPException(404)
    if kind == "letter" and not d.content.get("letter"):
        raise HTTPException(404, "This version has no cover letter")
    if d.status == "blocked":
        raise HTTPException(409, "Fix the lines that don't match your profile before exporting")
    profile = store.profile(db).data
    data = (cv.pdf if ext == "pdf" else cv.docx)(d.content, profile, kind)
    company = (db.get(Job, d.job_id).company if d.job_id and db.get(Job, d.job_id) else "") or ""
    name = re.sub(r"[^A-Za-z0-9]+", "_", f"{profile.get('name', 'CV')} {kind} {company}").strip("_")
    return Response(data, media_type=TYPES[ext], headers={"Content-Disposition": f'{"inline" if inline else "attachment"}; filename="{name}.{ext}"'})
