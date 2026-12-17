import hashlib
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, defer

from .. import config
from ..db import get_db
from ..models import Application, Contact, Document, Job, JobSource, now
from ..security import require_user
from ..services import contacts, cv, extract, fetch, ingest, store
from ..sources.registry import SOURCES

router = APIRouter(prefix="/api/jobs", dependencies=[Depends(require_user)])


def brief(j: Job) -> dict:
    return {
        "id": j.id, "kind": j.kind, "title": j.title, "company": j.company, "location": j.location, "work_mode": j.work_mode,
        "url": j.url, "score": j.score, "confidence": j.confidence, "match": j.match, "blocked": j.blocked, "partial": j.partial,
        "salary_min": j.salary_min, "salary_max": j.salary_max, "currency": j.currency, "exp_min": j.exp_min, "exp_max": j.exp_max,
        "posted_at": j.posted_at, "first_seen": j.first_seen, "repost": bool(j.repost_of), "status": j.status, "poster_name": j.poster_name,
        "has_email": bool(j.emails), "sources": [{"key": s.source, "label": SOURCES.get(s.source, (s.source,))[0], "url": s.url} for s in j.sources],
    }


@router.get("")
def listing(
    status: str = "new", q: str = "", source: str = "", mode: str = "", min_score: int = 0, days: int = 0,
    sort: str = "score", offset: int = 0, limit: int = 30, db: Session = Depends(get_db),
):
    base = db.query(Job)
    if status == "filtered":
        base = base.filter(Job.blocked != "", Job.status == "new")
    else:
        base = base.filter(Job.status == status)
        if status == "new":
            base = base.filter(Job.blocked == "")
    if q:
        like = f"%{q.replace('%', '').replace('_', '')}%"
        base = base.filter(or_(Job.title.ilike(like), Job.company.ilike(like), Job.location.ilike(like), Job.description.ilike(like)))
    if source:
        base = base.filter(Job.id.in_(db.query(JobSource.job_id).filter_by(source=source)))
    if mode:
        base = base.filter(Job.work_mode == mode)
    if min_score:
        base = base.filter(Job.score >= min_score)
    when = func.coalesce(Job.posted_at, Job.first_seen)
    if days:
        base = base.filter(when >= now() - timedelta(days=days))
    total = base.count()
    order = [when.desc(), Job.score.desc()] if sort == "date" else [Job.score.desc(), when.desc()]
    rows = base.options(defer(Job.description)).order_by(*order, Job.id.desc()).offset(max(0, offset)).limit(min(limit, 600)).all()
    return {"total": total, "items": [brief(j) for j in rows]}


@router.get("/counts")
def counts(db: Session = Depends(get_db)):
    by = dict(db.query(Job.status, func.count()).group_by(Job.status).all())
    filtered = db.query(Job).filter(Job.blocked != "", Job.status == "new").count()
    sources = dict(db.query(JobSource.source, func.count()).join(Job, Job.id == JobSource.job_id).filter(Job.status == "new", Job.blocked == "").group_by(JobSource.source).all())
    fresh = db.query(Job).filter(Job.status == "new", Job.blocked == "", Job.first_seen >= now() - timedelta(hours=24)).count()
    return {"new": by.get("new", 0) - filtered, "saved": by.get("saved", 0), "skipped": by.get("skipped", 0), "filtered": filtered, "fresh": fresh,
            "sources": [{"key": k, "label": SOURCES.get(k, (k,))[0], "count": n} for k, n in sorted(sources.items(), key=lambda x: -x[1])]}


def _get(db: Session, job_id: int) -> Job:
    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(404, "That job no longer exists")
    return job


@router.get("/{job_id}")
def detail(job_id: int, db: Session = Depends(get_db)):
    j = _get(db, job_id)
    app = db.query(Application).filter_by(job_id=j.id).first()
    doc = db.query(Document).filter_by(job_id=j.id).order_by(Document.id.desc()).first()
    reuse = None if doc else cv.reusable(db, j)
    domain = contacts.suggest_domain(db, j)
    return {**brief(j), "description": j.description, "skills": j.skills, "tags": j.tags, "poster_url": j.poster_url, "emails": j.emails,
            "application_id": app.id if app else None, "domain": domain,
            "contacts_known": db.query(Contact).filter_by(domain=domain).count() if domain else 0,
            "document": {"id": doc.id, "status": doc.status, "note": doc.note} if doc else None,
            "reuse": {"id": reuse.id, "label": reuse.label} if reuse else None}


class Bulk(BaseModel):
    ids: list[int] = Field(max_length=500)
    action: str = Field(pattern="^(new|saved|skipped|queue_cv)$")
    letter: bool = False


@router.post("/bulk")
def bulk(body: Bulk, db: Session = Depends(get_db)):
    done = 0
    for job in db.query(Job).filter(Job.id.in_(body.ids)):
        if body.action == "queue_cv":
            cv.queue(db, job, body.letter)
            if job.status == "new":
                job.status = "saved"
        elif job.status != "applied":  # the tracker owns applied jobs
            job.status = body.action
        else:
            continue
        done += 1
    db.commit()
    return {"done": done}


class Text(BaseModel):
    description: str = Field(min_length=20, max_length=60000)


@router.put("/{job_id}/description")
def set_description(job_id: int, body: Text, db: Session = Depends(get_db)):
    """Pasting the full posting turns a thin listing into a properly scored one."""
    job = _get(db, job_id)
    profile = store.profile(db).data
    job.description = extract.to_text(body.description)
    job.partial = len(job.description) < 400
    job.emails = extract.emails(job.description) or job.emails
    job.exp_min, job.exp_max = extract.experience(job.title, job.description)
    if not job.salary_max:
        job.salary_min, job.salary_max, job.currency = extract.salary(job.description)
    job.work_mode = job.work_mode or extract.work_mode(job.description[:1500])
    ingest.rescore(job, profile)
    db.commit()
    return brief(job)


class Share(BaseModel):
    url: str = Field(default="", max_length=3000)
    title: str = Field(default="", max_length=500)
    company: str = Field(default="", max_length=200)
    location: str = Field(default="", max_length=200)
    text: str = Field(default="", max_length=60000)


@router.post("/share")
def share(body: Share, db: Session = Depends(get_db)):
    """Saves a link or pasted post from the phone's share menu."""
    page, note = {}, ""
    if body.url and len(body.text) < 200:
        try:
            page = fetch.read_job(body.url)
        except Exception as e:  # any site can fail in any way; the link is still worth saving
            note = str(e) if isinstance(e, fetch.Unsafe) else "The page could not be read"
        if not page.get("description") and len(body.text) < 60:
            note = note or "Saved the link. Paste the full text to get a proper match score."
    text = body.text if len(body.text) >= 200 else page.get("description") or body.text
    if not (body.url or text):
        raise HTTPException(422, "Share a link or paste some text")
    if not body.url and len(text) < 40:
        raise HTTPException(422, "Paste the whole post, or add its link")
    post = not page and not body.title and bool(text)
    url = body.url or f"{config.PUBLIC_URL}/pasted/{hashlib.sha1(text.encode()).hexdigest()[:16]}"
    try:
        raw = ingest.RawJob(url=url, title=body.title or page.get("title", ""), company=body.company or page.get("company", ""),
                            location=body.location or page.get("location", ""), description=text, work_mode=page.get("work_mode", ""),
                            kind="post" if post else "job", posted_at=now())
    except ValueError as e:
        raise HTTPException(422, "That does not look like a web link") from e
    result, job = ingest.add(db, "shared", raw, store.profile(db).data, force=True)
    if job.status in ("new", "skipped"):
        job.status = "saved"
    db.commit()
    return {"result": result, "note": note, "job": brief(job)}


class Find(BaseModel):
    company: str = Field(default="", max_length=200)
    domain: str = Field(max_length=200)
    name: str = Field(default="", max_length=120)
    again: bool = False


@router.post("/{job_id}/contacts")
def find_contacts(job_id: int, body: Find, db: Session = Depends(get_db)):
    job = _get(db, job_id)
    domain = contacts.clean_domain(body.domain)
    if not domain:
        raise HTTPException(422, "Enter the company's website, such as example.com")
    result = contacts.find(db, body.company or job.company, domain, body.name.strip(), body.again)
    people = [{"id": c.id, "name": c.name, "title": c.title, "email": c.email, "confidence": c.confidence, "guess": c.guess, "provider": c.provider,
               "mail": contacts.compose(db, job, c.name, c.email)} for c in result["contacts"]]
    return {"contacts": people, "tried": result["tried"], "cached": result["cached"], "domain": domain}


class Mail(BaseModel):
    email: str = Field(max_length=200, pattern=r"^[\w.+-]+@([\w-]+\.)+[A-Za-z]{2,}$")
    name: str = Field(default="", max_length=120)


@router.post("/{job_id}/mail")
def mail(job_id: int, body: Mail, db: Session = Depends(get_db)):
    return contacts.compose(db, _get(db, job_id), body.name, body.email)
