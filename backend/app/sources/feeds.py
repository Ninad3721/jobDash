"""Free public feeds. Each function returns RawJob items that link back to the original listing."""
import logging
import re
import time
from datetime import datetime, timedelta, timezone

import feedparser
import httpx
from sqlalchemy.orm import Session

from ..models import CompanyBoard
from ..services import ingest, matching, places, store
from ..services.extract import line, to_text
from ..services.ingest import RawJob

log = logging.getLogger("feeds")
client = httpx.Client(
    timeout=40, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0 (compatible; PersonalJobFeedReader/1.0)"}
)


def _json(url: str, **params):
    r = client.get(url, params=params or None)
    r.raise_for_status()
    return r.json()


def _stamp(value) -> datetime | None:
    try:
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value / 1000 if value > 1e11 else value, timezone.utc)
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (ValueError, OverflowError):
        return None


def weworkremotely(db: Session) -> list[RawJob]:
    r = client.get("https://weworkremotely.com/remote-jobs.rss")
    r.raise_for_status()
    out = []
    for e in feedparser.parse(r.content).entries:
        company, _, title = e.title.partition(":")
        when = datetime(*e.published_parsed[:6], tzinfo=timezone.utc) if e.get("published_parsed") else None
        out.append(RawJob(
            external_id=e.get("id") or e.link, url=e.link, title=title or company, company=company if title else "",
            location=e.get("region", ""), work_mode="remote", description=e.get("summary", ""), posted_at=when,
        ))
    return out


def remoteok(db: Session) -> list[RawJob]:
    return [
        RawJob(
            external_id=str(j["id"]), url=j["url"], title=j.get("position", ""), company=j.get("company", ""),
            location=j.get("location") or "", work_mode="remote", description=j.get("description", ""),
            tags=j.get("tags", []), salary_min=j.get("salary_min") or None, salary_max=j.get("salary_max") or None,
            currency="USD" if j.get("salary_max") else "", posted_at=_stamp(j.get("date")),
        )
        for j in _json("https://remoteok.com/api")
        if j.get("id") and j.get("url")
    ]


def remotive(db: Session) -> list[RawJob]:
    return [
        RawJob(
            external_id=str(j["id"]), url=j["url"], title=j["title"], company=j["company_name"], work_mode="remote",
            location=(j.get("candidate_required_location") or "")[:500], description=j.get("description", ""),
            tags=j.get("tags", []), salary_text=(j.get("salary") or "")[:300], posted_at=_stamp(j.get("publication_date")),
        )
        for j in _json("https://remotive.com/api/remote-jobs")["jobs"]
    ]


def himalayas(db: Session) -> list[RawJob]:
    out = []
    for offset in range(0, 200, 20):  # newest first, 20 per page
        jobs = _json("https://himalayas.app/jobs/api", limit=20, offset=offset).get("jobs", [])
        for j in jobs:
            yearly = j.get("salaryPeriod") in (None, "annual", "yearly")
            out.append(RawJob(
                external_id=j["guid"], url=j.get("applicationLink") or j["guid"], title=j["title"],
                company=j.get("companyName", ""), work_mode="remote",
                location=(", ".join(j.get("locationRestrictions") or []) or "Worldwide")[:500],
                description=j.get("description") or j.get("excerpt", ""),
                tags=[c.replace("-", " ") for c in j.get("categories") or []], posted_at=_stamp(j.get("pubDate")),
                salary_min=j.get("minSalary") if yearly else None, salary_max=j.get("maxSalary") if yearly else None,
                currency=(j.get("currency") or "") if yearly else "",
            ))
        if len(jobs) < 20:
            break
        time.sleep(0.5)
    return out


def jobicy(db: Session) -> list[RawJob]:
    out = []
    for j in _json("https://jobicy.com/api/v2/remote-jobs", count=100).get("jobs", []):
        yearly = j.get("salaryPeriod") in (None, "", "yearly")
        out.append(RawJob(
            external_id=str(j["id"]), url=j["url"], title=j["jobTitle"], company=j.get("companyName", ""),
            work_mode="remote", location=j.get("jobGeo", "")[:500],
            description=j.get("jobDescription") or j.get("jobExcerpt", ""), tags=j.get("jobIndustry") or [],
            posted_at=_stamp(j.get("pubDate")), salary_min=j.get("salaryMin") if yearly else None,
            salary_max=j.get("salaryMax") if yearly else None, currency=(j.get("salaryCurrency") or "") if yearly else "",
        ))
    return out


def arbeitnow(db: Session) -> list[RawJob]:
    out = []
    for j in _json("https://www.arbeitnow.com/api/job-board-api")["data"]:
        where = j.get("location") or ""
        if not places.countries_in(where):  # the board is German and often gives only a town name
            where = f"{where}, Germany".strip(", ")
        out.append(RawJob(
            external_id=j["slug"], url=j["url"], title=j["title"], company=j.get("company_name", ""), location=where,
            work_mode="remote" if j.get("remote") else "", description=j.get("description", ""), tags=j.get("tags", []),
            posted_at=_stamp(j.get("created_at")),
        ))
    return out


_ROLE = re.compile(r"engineer|developer|designer|manager|scientist|analyst|lead|founding|devops|sre|full.?stack", re.I)


def hackernews(db: Session) -> list[RawJob]:
    hits = _json("https://hn.algolia.com/api/v1/search_by_date", tags="story,author_whoishiring", hitsPerPage=6)["hits"]
    story = next((h for h in hits if "who is hiring" in h["title"].lower()), None)
    if not story:
        return []
    out = []
    for c in _json(f"https://hn.algolia.com/api/v1/items/{story['objectID']}").get("children", []):
        text = to_text(c.get("text") or "")
        parts = [p.strip() for p in text.split("\n", 1)[0].split("|")]
        if len(parts) < 2:  # the thread's convention is "Company | Role | Location | ..."
            continue
        role = next((p for p in parts[1:] if _ROLE.search(p)), parts[1])
        where = next(
            (p for p in parts[1:] if p != role and (places.countries_in(p) or re.search(r"remote|onsite|hybrid", p, re.I))), ""
        )
        out.append(RawJob(
            external_id=str(c["id"]), url=f"https://news.ycombinator.com/item?id={c['id']}", title=line(role, 120),
            company=line(re.sub(r"\(.*?\)|https?://\S+", "", parts[0]), 80), location=line(where, 120), description=text,
            poster_name=c.get("author") or "", posted_at=_stamp(c.get("created_at")),
        ))
    return out


_MAX_DETAILS = 25  # per company per run, to stay light on their servers


def _greenhouse(b, known, wanted):
    base = f"https://boards-api.greenhouse.io/v1/boards/{b.slug}/jobs"
    out = []
    for j in _json(base)["jobs"]:
        key, where = f"greenhouse:{j['id']}", (j.get("location") or {}).get("name") or ""
        if key in known or not wanted(j["title"], where):
            continue
        out.append(RawJob(
            external_id=key, url=j["absolute_url"], title=j["title"], company=b.name, location=where[:500],
            description=_json(f"{base}/{j['id']}").get("content", ""),
            posted_at=_stamp(j.get("updated_at") or j.get("first_published")),
        ))
        if len(out) >= _MAX_DETAILS:
            break
        time.sleep(0.2)
    return out


def _lever(b, known, wanted):
    out = []
    for j in _json(f"https://api.lever.co/v0/postings/{b.slug}", mode="json"):
        cat = j.get("categories") or {}
        where = ", ".join(dict.fromkeys(filter(None, [*(cat.get("allLocations") or []), cat.get("location")])))
        if j.get("country") == "IN" and "India" not in places.countries_in(where):
            where = f"{where}, India".strip(", ")
        key = f"lever:{j['id']}"
        if key in known or not wanted(j["text"], where):
            continue
        lists = [f"<h3>{x['text']}</h3>{x['content']}" for x in j.get("lists", [])]
        mode = (j.get("workplaceType") or "").replace("on-site", "onsite")
        out.append(RawJob(
            external_id=key, url=j["hostedUrl"], title=j["text"], company=b.name, location=where[:500], work_mode=mode,
            description="\n".join([j.get("description", ""), *lists, j.get("additional", "")]), posted_at=_stamp(j.get("createdAt")),
        ))
    return out


def _ashby(b, known, wanted):
    out = []
    for j in _json(f"https://api.ashbyhq.com/posting-api/job-board/{b.slug}").get("jobs", []):
        extra = [x.get("location") if isinstance(x, dict) else str(x) for x in j.get("secondaryLocations") or []]
        where = ", ".join(filter(None, [j.get("location"), *extra]))
        key = f"ashby:{j['id']}"
        if key in known or j.get("isListed") is False or not wanted(j["title"], where):
            continue
        out.append(RawJob(
            external_id=key, url=j["jobUrl"], title=j["title"], company=b.name, location=where[:500],
            work_mode="remote" if j.get("isRemote") else "",
            description=j.get("descriptionHtml") or j.get("descriptionPlain", ""), posted_at=_stamp(j.get("publishedAt")),
        ))
    return out


_BOARDS = {"greenhouse": _greenhouse, "lever": _lever, "ashby": _ashby}


def companies(db: Session) -> list[RawJob]:
    p = store.profile(db).data
    known = ingest.known_ids(db, "companies")
    allowed = {p.get("country") or "India", *p.get("authorized", [])}

    def wanted(title: str, where: str) -> bool:
        if matching.title_score(title, p.get("roles", []), matching.core_skills(p)) < 0.55:
            return False
        countries = places.countries_in(where)
        return not countries or bool(countries & allowed) or places.is_worldwide(where)

    out, failed = [], []
    for b in db.query(CompanyBoard).order_by(CompanyBoard.name).all():
        try:
            out += _BOARDS[b.ats](b, known, wanted)
        except (httpx.HTTPError, KeyError, ValueError, TypeError) as e:
            log.warning("board %s failed: %s", b.name, e)
            failed.append(b.name)
    if failed and not out:
        raise RuntimeError("Could not read: " + ", ".join(failed))
    return out


FEEDS = {
    "weworkremotely": weworkremotely, "remoteok": remoteok, "remotive": remotive, "himalayas": himalayas,
    "jobicy": jobicy, "arbeitnow": arbeitnow, "hackernews": hackernews, "companies": companies,
}


def fresh(items: list[RawJob], days: int = 60) -> list[RawJob]:
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    def ok(when):
        return not when or (when if when.tzinfo else when.replace(tzinfo=timezone.utc)) > cutoff

    return [i for i in items if ok(i.posted_at)]
