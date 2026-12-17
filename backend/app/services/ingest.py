"""Takes postings from any source, removes repeats, scores them and stores them."""
import hashlib
import re
from datetime import datetime, timedelta, timezone

from pydantic import BaseModel, Field, field_validator
from rapidfuzz import fuzz
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..models import Job, JobSource, Source, now
from . import extract, matching, places, store
from .skills import find_skills

REPOST_DAYS = 45


class RawJob(BaseModel):
    external_id: str = Field(default="", max_length=500)
    url: str = Field(max_length=3000)
    title: str = Field(default="", max_length=500)
    company: str = Field(default="", max_length=300)
    location: str = Field(default="", max_length=500)
    description: str = Field(default="", max_length=200_000)
    work_mode: str = ""
    kind: str = "job"
    tags: list[str] = []
    salary_text: str = Field(default="", max_length=300)
    salary_min: float | None = None
    salary_max: float | None = None
    currency: str = Field(default="", max_length=5)
    experience_text: str = Field(default="", max_length=200)
    posted_at: datetime | None = None
    poster_name: str = Field(default="", max_length=300)
    poster_url: str = Field(default="", max_length=2000)
    partial: bool = False

    @field_validator("url", "poster_url")
    @classmethod
    def http_only(cls, v: str) -> str:
        # Stops "javascript:" links from ever reaching the page.
        if v and not re.match(r"https?://", v, re.I):
            raise ValueError("must be an http(s) link")
        return v


def _norm(value: str) -> str:
    value = re.sub(r"\b(pvt|private|ltd|limited|inc|llc|gmbh|corp|corporation|technologies|india)\b\.?", " ", value.lower())
    return " ".join(re.sub(r"[^a-z0-9+#]", " ", value).split())


def _markers(title: str) -> frozenset:
    """Words that make two near-identical titles different jobs, such as II and III."""
    return frozenset(re.findall(r"\b(i{1,3}|iv|v|\d+|senior|sr|junior|jr|lead|staff|principal|intern|manager)\b", title.lower()))


def fingerprint(kind: str, company: str, title: str, location: str, description: str) -> str:
    if kind == "post" or not company:
        body = _norm(description)[:220] or _norm(f"{title} {location}")
        return "post:" + hashlib.sha1(body.encode()).hexdigest()[:20]
    cities = places.cities_in(location)
    where = sorted(cities)[0].lower() if cities else _norm(location)[:40]
    return f"{_norm(company)}|{_norm(title)}|{where}"


def _near_match(db: Session, job: Job) -> Job | None:
    """Same company, near-identical title, same or unknown place."""
    key = _norm(job.company)
    if not key or job.kind == "post":
        return None
    recent = now() - timedelta(days=REPOST_DAYS)
    mine = places.cities_in(job.location)
    for other in db.query(Job).filter(Job.fingerprint.startswith(key + "|", autoescape=True), Job.last_seen > recent):
        if _markers(other.title) != _markers(job.title) or fuzz.token_sort_ratio(_norm(other.title), _norm(job.title)) < 93:
            continue
        theirs = places.cities_in(other.location)
        similar = fuzz.token_set_ratio(job.location.lower(), other.location.lower()) >= 85
        if not job.location or not other.location or mine & theirs or similar:
            return other
    return None


def build(raw: RawJob, profile: dict) -> Job:
    """A scored, unsaved Job."""
    description = extract.to_text(raw.description)
    title, company, location = extract.line(raw.title), extract.line(raw.company, 120), extract.line(raw.location)
    if raw.kind == "post":
        title = title or extract.post_title(description, profile.get("roles", []))
        company = company or extract.post_company(description)
        location = location or ", ".join(sorted(places.cities_in(description)))
    mode = raw.work_mode if raw.work_mode in ("remote", "hybrid", "onsite") else ""
    mode = mode or extract.work_mode(title, location) or extract.work_mode(description if raw.kind == "post" else description[:1500])
    low, high, currency = raw.salary_min or None, raw.salary_max or None, raw.currency
    if not high and raw.salary_text:
        low, high, currency = extract.salary(raw.salary_text)
    if not high:
        low, high, currency = extract.salary(description)
    tags = [extract.line(t, 60) for t in raw.tags if t][:20]
    exp_min, exp_max = extract.experience(title, f"{raw.experience_text}\n{description}" if raw.experience_text else description)
    posted = raw.posted_at
    if posted:
        posted = min(posted if posted.tzinfo else posted.replace(tzinfo=timezone.utc), now())
    job = Job(
        kind="post" if raw.kind == "post" else "job",
        title=title or "Untitled role",
        company=company,
        location=location,
        work_mode=mode,
        url=raw.url,
        canonical_url=extract.canonical_url(raw.url),
        fingerprint=fingerprint(raw.kind, company, title, location, description),
        description=description,
        partial=raw.partial or len(description) < 400,
        tags=tags,
        exp_min=exp_min,
        exp_max=exp_max,
        salary_min=low,
        salary_max=high,
        currency=currency or "",
        poster_name=extract.line(raw.poster_name, 120),
        poster_url=raw.poster_url,
        emails=extract.emails(description),
        posted_at=posted,
        status="new",
    )
    rescore(job, profile)
    return job


def rescore(job: Job, profile: dict):
    mine = [s["name"] for s in profile.get("skills", [])]
    job.skills = find_skills("\n".join([job.title, " , ".join(job.tags), job.description]), mine)
    for key, value in matching.score(job, profile).items():
        setattr(job, key, value)


_FILL = ["company", "location", "work_mode", "salary_min", "salary_max", "currency", "poster_name", "poster_url",
         "posted_at", "exp_min", "exp_max"]


def _merge(old: Job, new: Job, profile: dict):
    """Adds anything the newer copy knows that the stored one doesn't."""
    old.last_seen = now()
    changed = False
    if old.partial and len(new.description) > len(old.description) * 1.2:
        old.description, old.partial, changed = new.description, new.partial, True
        old.tags = list(dict.fromkeys([*old.tags, *new.tags]))
    for field in _FILL:
        if getattr(old, field) in (None, "") and getattr(new, field) not in (None, ""):
            setattr(old, field, getattr(new, field))
            changed = True
    if new.emails and not old.emails:
        old.emails = new.emails
    if changed:
        rescore(old, profile)


def add(db: Session, source: str, raw: RawJob, profile: dict, force: bool = False) -> tuple[str, Job | None]:
    """Returns ("added" | "duplicate" | "irrelevant", job)."""
    external = raw.external_id or extract.canonical_url(raw.url)
    link = db.query(JobSource).filter_by(source=source, external_id=external).first()
    new = build(raw, profile)
    old = db.get(Job, link.job_id) if link else None
    if not old:
        old = db.query(Job).filter(Job.canonical_url == new.canonical_url).order_by(Job.id.desc()).first()
    repost_of = None
    if not old:
        same = db.query(Job).filter(Job.fingerprint == new.fingerprint).order_by(Job.id.desc()).first() or _near_match(db, new)
        if same and now() - same.last_seen > timedelta(days=REPOST_DAYS):
            repost_of = same.id
        else:
            old = same
    if old:
        _merge(old, new, profile)
        if not link:
            db.add(JobSource(job_id=old.id, source=source, external_id=external, url=raw.url))
        db.flush()
        return "duplicate", old
    if not force and not matching.relevant(new.match):
        return "irrelevant", None
    new.repost_of = repost_of
    new.sources = [JobSource(source=source, external_id=external, url=raw.url)]
    db.add(new)
    db.flush()
    return "added", new


def run(db: Session, source: str, items: list[RawJob], force: bool = False) -> dict:
    # Uploads and the worker can overlap; taking turns keeps the duplicate check reliable.
    db.execute(text("select pg_advisory_xact_lock(4242)"))
    profile = store.profile(db).data
    counts = {"added": 0, "duplicate": 0, "irrelevant": 0}
    for raw in items:
        if raw.kind == "post" and not force and not extract.is_hiring_post(raw.description):
            counts["irrelevant"] += 1
            continue
        counts[add(db, source, raw, profile, force)[0]] += 1
    db.commit()
    return counts


def known_ids(db: Session, source: str) -> set[str]:
    return {x for (x,) in db.query(JobSource.external_id).filter_by(source=source)}


def mark(db: Session, key: str, status: str, message: str = "", found: int = 0, added: int = 0):
    row = db.get(Source, key)
    if not row:
        row = Source(key=key, enabled=True)
        db.add(row)
    row.status, row.message, row.last_run, row.found, row.added = status, message[:500], now(), found, added
    if status == "ok":
        row.last_ok = now()
    db.commit()
