import re

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import ApiToken, CompanyBoard, Source, Task
from ..security import require_user
from ..services import contacts, store
from ..sources.registry import HERMES, SOURCES

router = APIRouter(prefix="/api", dependencies=[Depends(require_user)])
PLAIN = ["daily_goal", "target", "fetch_time", "gmail", "email_subject", "email_body", "hermes_consent", "hermes_limit", "imap_user",
         "imap_label", "providers", "providers_paused"]
MAIL = r"^([\w.+-]+@([\w-]+\.)+[A-Za-z]{2,})?$"


class Settings(BaseModel):
    daily_goal: int | None = Field(default=None, ge=1, le=200)
    target: int | None = Field(default=None, ge=10, le=10000)
    fetch_time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    gmail: str | None = Field(default=None, pattern=MAIL)
    email_subject: str | None = Field(default=None, max_length=300)
    email_body: str | None = Field(default=None, max_length=5000)
    hermes_consent: bool | None = None
    hermes_limit: int | None = Field(default=None, ge=1, le=50)
    imap_user: str | None = Field(default=None, pattern=MAIL)
    imap_label: str | None = Field(default=None, max_length=100)
    providers: list[str] | None = None
    providers_paused: list[str] | None = None
    secrets: dict[str, str] = {}


SECRETS = ["imap_password", *[f"{p}_{f}" for p, v in contacts.PROVIDERS.items() for f in v["fields"]]]


@router.get("/settings")
def read(db: Session = Depends(get_db)):
    return {
        **{k: store.get(db, k) for k in PLAIN},
        "email_subject": store.get(db, "email_subject") or contacts.SUBJECT,
        "email_body": store.get(db, "email_body") or contacts.BODY,
        # Only whether a secret exists. The value itself never leaves the server.
        "secrets": {k: bool(store.get(db, f"secret:{k}")) for k in SECRETS},
        "provider_info": contacts.PROVIDERS,
    }


@router.put("/settings")
def update(body: Settings, db: Session = Depends(get_db)):
    data = body.model_dump(exclude_none=True)
    secrets = data.pop("secrets")
    if "providers" in data and sorted(data["providers"]) != sorted(contacts.PROVIDERS):
        raise HTTPException(422, "Unknown email finder")
    for k, v in data.items():
        store.put(db, k, v)
    for k, v in secrets.items():
        if k not in SECRETS:
            raise HTTPException(422, "Unknown key name")
        store.put_secret(db, k, re.sub(r"\s", "", v))  # Google shows app passwords with spaces
    db.commit()
    return read(db)


@router.get("/providers/credits")
def provider_credits(db: Session = Depends(get_db)):
    out = {}
    for p in store.get(db, "providers"):
        if key := store.get_secret(db, f"{p}_key"):
            out[p] = contacts.credits(p, key, store.get_secret(db, f"{p}_secret"))
    return out


@router.get("/sources")
def sources(db: Session = Depends(get_db)):
    rows = {s.key: s for s in db.query(Source)}
    hermes = db.query(ApiToken).filter_by(kind="hermes").first()
    task = db.query(Task).filter_by(kind="fetch").order_by(Task.id.desc()).first()
    items = []
    for key, (label, via, note) in SOURCES.items():
        s = rows.get(key)
        items.append({
            "key": key, "label": label, "via": via, "note": note, "enabled": s.enabled if s else True, "status": s.status if s else "idle",
            "message": s.message if s else "", "last_run": s.last_run if s else None, "last_ok": s.last_ok if s else None,
            "found": s.found if s else 0, "added": s.added if s else 0,
        })
    return {
        "items": items, "fetching": bool(task and task.status in ("queued", "running")), "last_fetch": task.finished_at if task else None,
        "last_result": task.detail if task else "", "hermes_connected": bool(hermes), "hermes_seen": hermes.last_used_at if hermes else None,
        "hermes_requested": store.get(db, "hermes_requested"), "email_ready": bool(store.get(db, "secret:imap_password")),
    }


class Toggle(BaseModel):
    enabled: bool


@router.patch("/sources/{key}")
def toggle(key: str, body: Toggle, db: Session = Depends(get_db)):
    if key not in SOURCES:
        raise HTTPException(404)
    if key in HERMES and body.enabled and not store.get(db, "hermes_consent"):
        raise HTTPException(409, "Please accept the account-risk note first")
    row = db.get(Source, key)
    if not row:
        row = Source(key=key)
        db.add(row)
    row.enabled = body.enabled
    if body.enabled and row.status == "stopped":
        row.status, row.message = "idle", ""
    db.commit()


@router.post("/sources/fetch")
def fetch_now(db: Session = Depends(get_db)):
    if not db.query(Task).filter(Task.kind == "fetch", Task.status.in_(["queued", "running"])).first():
        db.add(Task(kind="fetch"))
    if store.get(db, "hermes_consent"):
        store.put(db, "hermes_requested", True)
    db.commit()


class Board(BaseModel):
    url: str = Field(max_length=300)
    name: str = Field(default="", max_length=100)


@router.get("/boards")
def boards(db: Session = Depends(get_db)):
    return [{"id": b.id, "ats": b.ats, "slug": b.slug, "name": b.name} for b in db.query(CompanyBoard).order_by(CompanyBoard.name)]


_BOARD = [("greenhouse", r"greenhouse\.io/(?:embed/job_board\?for=)?([\w-]+)", "https://boards-api.greenhouse.io/v1/boards/{}"),
          ("lever", r"lever\.co/([\w-]+)", "https://api.lever.co/v0/postings/{}?mode=json&limit=1"),
          ("ashby", r"ashbyhq\.com/([\w.-]+)", "https://api.ashbyhq.com/posting-api/job-board/{}")]


@router.post("/boards")
def add_board(body: Board, db: Session = Depends(get_db)):
    ats, slug, api = next(((a, m.group(1), u) for a, p, u in _BOARD if (m := re.search(p, body.url, re.I))), (None, None, None))
    if not ats:
        raise HTTPException(422, "Paste a careers link from greenhouse.io, lever.co or ashbyhq.com")
    if db.query(CompanyBoard).filter_by(ats=ats, slug=slug).first():
        raise HTTPException(409, "That company is already on your list")
    try:
        ok = httpx.get(api.format(slug), timeout=20).status_code == 200
    except httpx.HTTPError:
        ok = False
    if not ok:
        raise HTTPException(422, "No open careers page was found at that link")
    db.add(CompanyBoard(ats=ats, slug=slug, name=body.name.strip() or slug.replace("-", " ").title()))
    db.commit()


@router.delete("/boards/{board_id}")
def remove_board(board_id: int, db: Session = Depends(get_db)):
    db.query(CompanyBoard).filter_by(id=board_id).delete()
    db.commit()
