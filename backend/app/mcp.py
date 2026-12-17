"""A small MCP server for Claude Code: read queued work, hand in results, nothing else.

Plain JSON-RPC over HTTP with no session state, which is all these few request/response tools need.
"""
import json

from fastapi import APIRouter, Depends, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session

from .api.hermes import queries
from .api.profile import ProfileData, number_entries
from .db import get_db
from .models import Document, Job
from .security import require_token
from .services import cv, ingest, store

router = APIRouter()


class NoArgs(BaseModel):
    pass


class NextJobs(BaseModel):
    limit: int = Field(default=3, ge=1, le=5)


class SubmitCv(BaseModel):
    document_id: int
    content: cv.Content


class SubmitProfile(BaseModel):
    profile: ProfileData


class Post(BaseModel):
    url: str = Field(description="Direct link to the post or job")
    title: str = ""
    company: str = ""
    location: str = ""
    text: str = Field(description="The post's own wording, copied from the search result", max_length=8000)
    is_post: bool = True


class SubmitPosts(BaseModel):
    posts: list[Post] = Field(max_length=40)


def next_jobs(db: Session, a: NextJobs):
    docs = db.query(Document).filter_by(status="queued").order_by(Document.id).limit(a.limit).all()
    if not docs:
        return {"jobs": [], "note": "Nothing is queued."}
    jobs = []
    for d in docs:
        j = db.get(Job, d.job_id) if d.job_id else None
        if not j:
            d.status, d.note = "blocked", "The job was removed"
            continue
        jobs.append({"document_id": d.id, "title": j.title, "company": j.company, "want_letter": d.want_letter,
                     "you_have": j.match.get("have", []), "gaps": j.match.get("missing", []), "posting": cv.requirements(j.description)})
    return {"profile": cv.compact_profile(store.profile(db).data), "jobs": jobs,
            "more_waiting": max(0, db.query(Document).filter_by(status="queued").count() - len(jobs))}


def submit_cv(db: Session, a: SubmitCv):
    doc = db.get(Document, a.document_id)
    if not doc:
        return {"error": "No such document"}
    cv.save(db, doc, a.content)
    problems = [c for c in doc.checks if c["level"] != "ok"]
    return {"status": doc.status, "fix": [f"{c['where']}: {c['text']}".strip(": ") for c in problems if c["level"] == "block"],
            "advice": [c["text"] for c in problems if c["level"] == "warn"]}


def get_cv_text(db: Session, _):
    row = store.profile(db)
    return {"cv_text": row.cv_text[:30000], "current_profile": row.data}


def submit_profile(db: Session, a: SubmitProfile):
    row = store.profile(db)
    data = a.profile.model_dump()
    number_entries(data)
    # Preferences are the user's own choices, so Claude's reading of the CV never replaces them.
    for key in ("locations", "work_modes", "relocate", "country", "authorized", "salary_min", "currency", "notice",
                "avoid_companies", "avoid_keywords", "avoid_levels"):
        if key in row.data:
            data[key] = row.data[key]
    row.data = data
    return {"saved": True, "entries": len(data["entries"]), "skills": len(data["skills"])}


def search_plan(db: Session, _):
    """Deliberately holds no personal details, because it is used for web searches."""
    p = store.profile(db).data
    return {"searches": queries(p), "top_skills": [s["name"] for s in p.get("skills", []) if s.get("level") == "core"][:6]}


def submit_posts(db: Session, a: SubmitPosts):
    items, bad = [], 0
    for p in a.posts:
        try:
            items.append(ingest.RawJob(url=p.url, title=p.title, company=p.company, location=p.location, description=p.text,
                                       kind="post" if p.is_post else "job", partial=True))
        except ValidationError:
            bad += 1
    counts = ingest.run(db, "hunt", items)
    ingest.mark(db, "hunt", "ok", "", len(a.posts), counts["added"])
    return {**counts, "bad_links": bad}


TOOLS = {
    "next_jobs": (next_jobs, NextJobs, "Get the candidate profile and the next jobs waiting for a tailored CV."),
    "submit_cv": (submit_cv, SubmitCv, "Hand in the tailored changes for one job. Returns anything that must be fixed."),
    "get_cv_text": (get_cv_text, NoArgs, "Get the text of the uploaded CV and the profile as it stands."),
    "submit_profile": (submit_profile, SubmitProfile, "Save the profile read from the CV."),
    "search_plan": (search_plan, NoArgs, "Get the roles and places to search hiring posts for."),
    "submit_posts": (submit_posts, SubmitPosts, "Hand in hiring posts found on the web. Duplicates are removed automatically."),
}


def _tool_call(db: Session, params: dict) -> dict:
    def result(data, error=False):
        text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False, default=str)
        return {"content": [{"type": "text", "text": text}], "isError": error}

    entry = TOOLS.get(params.get("name"))
    if not entry:
        return result("Unknown tool", True)
    fn, model, _ = entry
    try:
        args = model.model_validate(params.get("arguments") or {})
    except ValidationError as e:
        return result("; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()[:8]), True)
    data = fn(db, args)
    db.commit()
    return result(data, "error" in data)


@router.post("/mcp", dependencies=[Depends(require_token("claude"))])
async def mcp(request: Request, db: Session = Depends(get_db)):
    try:
        msg = await request.json()
    except ValueError:
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
    if not isinstance(msg, dict):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Send one request at a time"}}
    if "id" not in msg:  # notifications need no answer
        return Response(status_code=202)
    method, params = msg.get("method"), msg.get("params") or {}
    reply = {"jsonrpc": "2.0", "id": msg["id"]}
    if method == "initialize":
        return {**reply, "result": {"protocolVersion": params.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}},
                                    "serverInfo": {"name": "jobdash", "version": "1.0.0"}}}
    if method == "ping":
        return {**reply, "result": {}}
    if method == "tools/list":
        return {**reply, "result": {"tools": [{"name": n, "description": d, "inputSchema": m.model_json_schema()} for n, (_, m, d) in TOOLS.items()]}}
    if method == "tools/call":
        return {**reply, "result": await run_in_threadpool(_tool_call, db, params)}
    return {**reply, "error": {"code": -32601, "message": "Method not found"}}


@router.get("/mcp")
def no_stream():
    return Response(status_code=405)
