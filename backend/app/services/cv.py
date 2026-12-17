"""Builds tailored resumes, CVs and letters from a small set of changes, and checks nothing was invented.

The draft, check and "never invent a skill" approach is adapted from ai-job-search (MIT),
https://github.com/ai-job-search-dev/ai-job-search
"""
import io
import re

from docx import Document as Docx
from docx.shared import Pt, RGBColor
from jinja2 import Environment, FileSystemLoader
from pydantic import BaseModel, Field
from pypdf import PdfReader
from sqlalchemy.orm import Session
from weasyprint import HTML

from ..models import Document, Job
from . import store
from .matching import norm_title
from .skills import canonical, find_skills

_env = Environment(loader=FileSystemLoader("app/templates"), autoescape=True)
SECTIONS = [("experience", "Experience"), ("project", "Projects"), ("education", "Education"), ("certification", "Certifications")]


class Bullet(BaseModel):
    ref: str = Field(max_length=20, description="ID of the profile bullet this line is based on, such as e1b2")
    text: str = Field(max_length=600)


class Entry(BaseModel):
    id: str = Field(max_length=20)
    bullets: list[Bullet] = []


class Content(BaseModel):
    """Only the changes. Names, titles and dates always come from the profile."""

    headline: str = Field(default="", max_length=150)
    summary: str = Field(default="", max_length=1200)
    skills: list[str] = []
    entries: list[Entry] = []
    letter: list[str] = Field(default=[], description="Cover letter paragraphs, empty if not wanted")


def default_content(profile: dict) -> dict:
    """The untailored CV, used as a starting point when editing by hand."""
    return Content(
        headline=profile.get("headline") or (profile.get("roles") or [""])[0],
        summary=profile.get("summary", ""),
        skills=[s["name"] for s in profile.get("skills", []) if s.get("level") != "learning"],
        entries=[
            Entry(id=e["id"], bullets=[Bullet(ref=b["id"], text=b["text"]) for b in e.get("bullets", [])[:5]])
            for e in profile.get("entries", [])
        ],
    ).model_dump()


# ---------- checks ----------

_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_WORD = re.compile(r"[a-z0-9+#.]+")


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in _NUMBER.findall(text)}


def _lifts(text: str, posting: str, n: int = 6) -> list[str]:
    """Runs of six or more words copied from the posting."""
    words = _WORD.findall(posting.lower())
    grams = {tuple(words[i: i + n]) for i in range(len(words) - n + 1)}
    mine = _WORD.findall(text.lower())
    return [" ".join(mine[i: i + n]) for i in range(len(mine) - n + 1) if tuple(mine[i: i + n]) in grams]


def check(content: dict, profile: dict, job: Job | None) -> list[dict]:
    """`block` stops the export, `warn` is advice, `ok` is a pass."""
    out: list[dict] = []

    def add(level: str, text: str, where: str = ""):
        out.append({"level": level, "text": text, "where": where})

    entries = {e["id"]: e for e in profile.get("entries", [])}
    mine = [s["name"] for s in profile.get("skills", [])]
    owned = {canonical(s).lower() for s in mine} | {s.lower() for s in mine}
    everything = " ".join(
        [profile.get("summary", ""), profile.get("headline", ""), f"{profile.get('years') or 0:g}", *mine]
        + [f"{e.get('title')} {e.get('org')} {e.get('start')} {e.get('end')} " + " ".join(b["text"] for b in e.get("bullets", []))
           for e in entries.values()]
    )
    owned |= {s.lower() for s in find_skills(everything, mine)}

    for s in content.get("skills", []):
        if canonical(s).lower() not in owned and s.lower() not in owned:
            add("block", f'"{s}" is not on your profile. Remove it, or add it to your profile if it is true.', "skills")

    for e in content.get("entries", []):
        source = entries.get(e["id"])
        if not source:
            add("block", f'Entry "{e["id"]}" does not exist on your profile.', e["id"])
            continue
        texts = {b["id"]: b["text"] for b in source.get("bullets", [])}
        for b in e.get("bullets", []):
            original = texts.get(b["ref"])
            if original is None:
                add("block", f'"{b["text"][:70]}" does not point to anything on your profile.', b["ref"])
                continue
            if extra := _numbers(b["text"]) - _numbers(original):
                add("block", f'Number {", ".join(sorted(extra))} is not in your original line: "{original[:70]}"', b["ref"])
            if new := [s for s in find_skills(b["text"], mine) if s.lower() not in owned]:
                add("block", f'{", ".join(new)} is mentioned but not on your profile.', b["ref"])

    letter = " ".join(content.get("letter", []))
    posting = f"{job.title} {job.company} {job.description}" if job else ""
    for label, text, allowed in (("summary", content.get("summary", ""), everything), ("letter", letter, f"{everything} {posting}")):
        if extra := _numbers(text) - _numbers(allowed):
            add("block", f"The {label} uses {', '.join(sorted(extra))}, which is not on your profile.", label)
        if new := [s for s in find_skills(text, mine) if s.lower() not in owned]:
            # A letter may name a gap honestly, so there it is only a warning.
            add("block" if label == "summary" else "warn", f"The {label} mentions {', '.join(new)}, which is not on your profile.", label)

    body = " ".join([content.get("summary", ""), letter, *[b["text"] for e in content.get("entries", []) for b in e.get("bullets", [])]])
    if job and job.description:
        if copied := _lifts(body, job.description):
            add("warn", f'Copied from the posting: "{copied[0]}". Say it in your own words.')
        have = job.match.get("have", [])
        shown = {s.lower() for s in find_skills(" , ".join(content.get("skills", [])) + " " + body, mine)} | {s.lower() for s in content.get("skills", [])}
        if absent := [s for s in have if s.lower() not in shown]:
            add("warn", f"You have these skills and the job asks for them, but the CV doesn't show them: {', '.join(absent)}")
        elif have:
            add("ok", f"Shows all {len(have)} skills you share with the posting")
    return out


def check_render(content: dict, profile: dict) -> list[dict]:
    """Checks the finished PDF the way an applicant tracking system reads it."""
    reader = PdfReader(io.BytesIO(pdf(content, profile, "resume")))
    text = re.sub(r"\s+", " ", " ".join(page.extract_text() for page in reader.pages))
    out = []
    if len(reader.pages) == 1:
        out.append({"level": "ok", "text": "Resume fits on one page", "where": ""})
    else:
        out.append({"level": "warn", "text": f"Resume runs to {len(reader.pages)} pages. Remove a few lines.", "where": ""})
    missing = [v for v in (profile.get("name"), profile.get("email")) if v and v.lower() not in text.lower()]
    if missing:
        out.append({"level": "warn", "text": f"Not readable in the PDF text: {', '.join(missing)}", "where": ""})
    else:
        out.append({"level": "ok", "text": "Text is readable by applicant tracking systems", "where": ""})
    return out


def refresh(doc: Document, profile: dict, job: Job | None):
    doc.checks = check(doc.content, profile, job) + check_render(doc.content, profile)
    doc.status = "blocked" if any(c["level"] == "block" for c in doc.checks) else "ready"


# ---------- output ----------

def _view(content: dict, profile: dict, kind: str) -> dict:
    source = {e["id"]: e for e in profile.get("entries", [])}
    chosen = {e["id"]: [b["text"] for b in e.get("bullets", [])] for e in content.get("entries", []) if e["id"] in source}
    if kind == "cv":  # the long version adds back everything the one-page resume left out
        for eid, e in source.items():
            used = {b["ref"] for c in content.get("entries", []) if c["id"] == eid for b in c.get("bullets", [])}
            chosen[eid] = chosen.get(eid, []) + [b["text"] for b in e.get("bullets", []) if b["id"] not in used]
    sections = []
    for key, label in SECTIONS:
        rows = [
            {"title": e.get("title", ""), "org": e.get("org", ""), "bullets": chosen[eid],
             "when": " - ".join(filter(None, [e.get("start", ""), e.get("end", "")]))}
            for eid, e in source.items() if e.get("kind") == key and eid in chosen
        ]
        if rows:
            sections.append((label, rows))
    links = [re.sub(r"^https?://(www\.)?", "", x["url"]).rstrip("/") for x in profile.get("links", [])]
    return {
        "p": profile,
        "headline": content.get("headline", ""),
        "summary": content.get("summary", ""),
        "skills": content.get("skills", []),
        "sections": sections,
        "letter": content.get("letter") if kind == "letter" else None,
        "contact": [x for x in [profile.get("email"), profile.get("phone"), profile.get("location"), *links] if x],
    }


def _no_fetch(url, *args, **kwargs):
    raise ValueError("External resources are not allowed in documents")


def pdf(content: dict, profile: dict, kind: str) -> bytes:
    view = _view(content, profile, kind)
    limit = {"resume": 1, "letter": 1, "cv": 2}[kind]
    data = b""
    for size, margin in ((10.5, 16), (10, 14), (9.5, 13), (9, 11)):  # shrink a little before giving up on the page limit
        html = _env.get_template("cv.html").render(**view, size=size, margin=margin)
        rendered = HTML(string=html, url_fetcher=_no_fetch).render()
        data = rendered.write_pdf()
        if len(rendered.pages) <= limit:
            break
    return data


def docx(content: dict, profile: dict, kind: str) -> bytes:
    view = _view(content, profile, kind)
    doc = Docx()
    for s in doc.sections:
        s.top_margin = s.bottom_margin = s.left_margin = s.right_margin = Pt(44)
    doc.styles["Normal"].font.name, doc.styles["Normal"].font.size = "Calibri", Pt(10.5)
    doc.styles["Normal"].paragraph_format.space_after = Pt(3)
    blue = RGBColor(0x1B, 0x4F, 0xA0)

    def heading(text):
        p = doc.add_paragraph()
        p.paragraph_format.space_before, p.paragraph_format.keep_with_next = Pt(8), True
        run = p.add_run(text)
        run.bold, run.font.size, run.font.color.rgb = True, Pt(11.5), blue

    run = doc.add_paragraph().add_run(profile.get("name", ""))
    run.bold, run.font.size = True, Pt(20)
    if view["headline"]:
        run = doc.add_paragraph().add_run(view["headline"])
        run.bold, run.font.color.rgb = True, blue
    doc.add_paragraph("  |  ".join(view["contact"]))
    if view["letter"]:
        for para in view["letter"]:
            doc.add_paragraph(para).paragraph_format.space_after = Pt(9)
    else:
        if view["summary"]:
            heading("Summary")
            doc.add_paragraph(view["summary"])
        if view["skills"]:
            heading("Skills")
            doc.add_paragraph(", ".join(view["skills"]))
        for label, rows in view["sections"]:
            heading(label)
            for e in rows:
                p = doc.add_paragraph()
                p.paragraph_format.keep_with_next = bool(e["bullets"])
                p.add_run(e["title"]).bold = True
                p.add_run("".join([f", {e['org']}" if e["org"] else "", f"  ({e['when']})" if e["when"] else ""]))
                for b in e["bullets"]:
                    doc.add_paragraph(b, style="List Bullet")
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


# ---------- fewer tokens ----------

_DROP = re.compile(
    r"equal opportunit|regardless of|accommodation|benefits|perks|insurance|parental|about us|who we are|our mission|privacy|"
    r"e-verify|compensation range|we celebrate|diversity|401|wellness|paid time off|founded in|investors|recruitment agenc", re.I)


def requirements(text: str, limit: int = 2200) -> str:
    """The part of a posting that matters for a CV, so Claude reads less."""
    lines = [ln.strip() for ln in text.splitlines() if len(ln.strip()) > 3 and not _DROP.search(ln)]
    points = [ln for ln in lines if ln.startswith("- ") or re.search(r"experience|skill|require|responsib|you will|you have|must", ln, re.I)]
    picked = points if sum(map(len, points)) > 500 else lines
    out, size = [], 0
    for ln in dict.fromkeys(picked):
        size += len(ln) + 1
        if size > limit:
            break
        out.append(ln[:400])
    return "\n".join(out)


def compact_profile(profile: dict) -> dict:
    return {
        "headline": profile.get("headline", ""),
        "summary": profile.get("summary", ""),
        "years": profile.get("years"),
        "skills": [s["name"] for s in profile.get("skills", []) if s.get("level") != "learning"],
        "entries": [
            {"id": e["id"], "kind": e.get("kind"), "title": e.get("title"), "org": e.get("org"),
             "when": f"{e.get('start', '')}-{e.get('end', '')}", "bullets": {b["id"]: b["text"] for b in e.get("bullets", [])}}
            for e in profile.get("entries", [])
        ],
    }


def reusable(db: Session, job: Job) -> Document | None:
    """An existing version that already fits this job, which costs nothing to send."""
    need = {s.lower() for s in job.match.get("have", [])}
    role = set(norm_title(job.title).split())
    if len(need) < 2:
        return None
    best, best_score = None, 0.0
    for doc in db.query(Document).filter(Document.status == "ready", Document.job_id != job.id):
        other = db.get(Job, doc.job_id) if doc.job_id else None
        if not other or not role & set(norm_title(other.title).split()):
            continue
        score = len(need & {s.lower() for s in doc.content.get("skills", [])}) / len(need)
        if score > best_score:
            best, best_score = doc, score
    return best if best_score >= 0.85 else None


def queue(db: Session, job: Job, letter: bool) -> Document:
    doc = db.query(Document).filter_by(job_id=job.id).order_by(Document.id.desc()).first()
    if not doc:
        doc = Document(job_id=job.id)
        db.add(doc)
    doc.label, doc.status, doc.want_letter = f"{job.title}, {job.company}".strip(", "), "queued", letter
    db.flush()
    return doc


def save(db: Session, doc: Document, content: Content):
    doc.content = content.model_dump()
    refresh(doc, store.profile(db).data, db.get(Job, doc.job_id) if doc.job_id else None)
    db.flush()
