"""Finds work emails. Tries one free service after another and remembers every answer."""
import logging
import re
from datetime import timedelta
from urllib.parse import quote, urlencode, urlsplit

import httpx
from sqlalchemy.orm import Session

from ..models import CompanyDomain, Contact, Job, now
from . import store
from .ingest import _norm

log = logging.getLogger("contacts")
client = httpx.Client(timeout=60)
RECRUITING = re.compile(r"recruit|talent|human resources|\bhr\b|people|hiring|staffing", re.I)
BOSS = re.compile(r"head|director|vp|chief|cto|ceo|founder|lead|manager", re.I)
PROVIDERS = {
    "hunter": {"label": "Hunter", "fields": ["key"], "url": "https://hunter.io/api-keys", "note": "Free plan includes the API"},
    "apollo": {"label": "Apollo", "fields": ["key"], "url": "https://developer.apollo.io/keys",
               "note": "Free API access needs an account registered with a work email address"},
    "tomba": {"label": "Tomba", "fields": ["key", "secret"], "url": "https://app.tomba.io/api", "note": "Free plan: 25 searches a month"},
    "prospeo": {"label": "Prospeo", "fields": ["key"], "url": "https://app.prospeo.io/api", "note": "Free plan has a small monthly allowance"},
}


class OutOfCredits(Exception):
    pass


class ProviderError(Exception):
    pass


def _call(method: str, url: str, **kw) -> dict:
    try:
        r = client.request(method, url, **kw)
    except httpx.HTTPError as e:
        raise ProviderError(type(e).__name__) from e
    try:
        body = r.json()
    except ValueError:
        body = {}
    text = r.text[:600].lower()
    if r.status_code in (402, 429) or (r.status_code >= 400 and re.search(r"insufficient|quota|credit|usage.?limit|limit.?exceeded", text)):
        raise OutOfCredits()
    if r.status_code >= 400:
        raise ProviderError("the key was refused" if r.status_code in (401, 403) else f"error {r.status_code}")
    return body


def _person(name="", title="", email="", confidence=None):
    return {"name": name or "", "title": title or "", "email": (email or "").lower(), "confidence": confidence}


def hunter(key: str, _secret: str, domain: str, company: str, name: str):
    if name and " " in name:
        d = _call("GET", "https://api.hunter.io/v2/email-finder", params={"domain": domain, "full_name": name, "api_key": key}).get("data") or {}
        return [_person(name, d.get("position"), d.get("email"), d.get("score"))], ""
    d = _call("GET", "https://api.hunter.io/v2/domain-search", params={"domain": domain, "limit": 10, "type": "personal", "api_key": key}).get("data") or {}
    people = [_person(" ".join(filter(None, [e.get("first_name"), e.get("last_name")])), e.get("position"), e.get("value"), e.get("confidence"))
              for e in d.get("emails", [])]
    return people, d.get("pattern") or ""


def tomba(key: str, secret: str, domain: str, company: str, name: str):
    headers = {"X-Tomba-Key": key, "X-Tomba-Secret": secret}
    if name and " " in name:
        first, last = name.split(" ", 1)
        d = _call("GET", "https://api.tomba.io/v1/email-finder", params={"domain": domain, "first_name": first, "last_name": last}, headers=headers).get("data") or {}
        return [_person(name, d.get("position"), d.get("email"), d.get("score"))], ""
    d = _call("GET", "https://api.tomba.io/v1/domain-search", params={"domain": domain, "limit": 10}, headers=headers).get("data") or {}
    people = [_person(" ".join(filter(None, [e.get("first_name"), e.get("last_name")])), e.get("position"), e.get("email"), e.get("score"))
              for e in d.get("emails", [])]
    return people, (d.get("organization") or {}).get("pattern") or ""


def apollo(key: str, _secret: str, domain: str, company: str, name: str):
    headers = {"X-Api-Key": key, "Content-Type": "application/json"}
    match = "https://api.apollo.io/api/v1/people/match"
    if name and " " in name:
        p = _call("POST", match, params={"name": name, "domain": domain}, headers=headers).get("person") or {}
        return [_person(p.get("name"), p.get("title"), p.get("email"), 90 if p.get("email_status") == "verified" else 60)], ""
    found = _call("POST", "https://api.apollo.io/api/v1/mixed_people/api_search", headers=headers, json={
        "q_organization_domains_list": [domain], "person_titles": ["recruiter", "talent acquisition", "hr manager", "engineering manager"], "per_page": 5})
    out = []
    for hit in (found.get("people") or [])[:2]:  # each reveal costs a credit
        p = _call("POST", match, params={"id": hit["id"]}, headers=headers).get("person") or {}
        out.append(_person(p.get("name"), p.get("title"), p.get("email"), 90 if p.get("email_status") == "verified" else 60))
    return out, ""


def prospeo(key: str, _secret: str, domain: str, company: str, name: str):
    headers = {"X-KEY": key, "Content-Type": "application/json"}

    def reveal(data: dict):
        try:
            r = _call("POST", "https://api.prospeo.io/enrich-person", headers=headers, json={"data": data})
        except ProviderError:  # "no match" also arrives as an error status
            return None
        p = r.get("person") or {}
        mail = p.get("email") or {}
        return _person(p.get("full_name") or name, p.get("current_job_title") or p.get("job_title"), mail.get("email"),
                       95 if mail.get("status") == "VERIFIED" else 60)

    if name and " " in name:
        hit = reveal({"full_name": name, "company_website": domain})
        return [hit] if hit else [], ""
    found = _call("POST", "https://api.prospeo.io/search-person", headers=headers, json={"page": 1, "filters": {
        "company": {"websites": {"include": [domain]}}, "person_job_title": {"include": ["recruiter"], "match_mode": "CONTAINS"}}})
    ids = [r["person"].get("person_id") or r["person"].get("id") for r in (found.get("results") or [])[:2] if r.get("person")]
    return [h for h in (reveal({"person_id": i}) for i in ids if i) if h], ""


CALLS = {"hunter": hunter, "apollo": apollo, "tomba": tomba, "prospeo": prospeo}


def credits(provider: str, key: str, secret: str) -> int | None:
    """Searches left this month, where the service can tell us for free."""
    try:
        if provider == "hunter":
            u = _call("GET", "https://api.hunter.io/v2/account", params={"api_key": key})["data"]["requests"]
            box = u.get("credits") or u["searches"]
            return int(box["available"] - box["used"])
        if provider == "prospeo":
            return int(_call("GET", "https://api.prospeo.io/account-information", headers={"X-KEY": key})["response"]["remaining_credits"])
        if provider == "tomba":
            s = _call("GET", "https://api.tomba.io/v1/me", headers={"X-Tomba-Key": key, "X-Tomba-Secret": secret})["data"]["requests"]["domains"]
            return int(s["available"] - s["used"])
    except (ProviderError, OutOfCredits, KeyError, TypeError, ValueError):
        return None
    return None


def _parts(name: str):
    words = re.sub(r"[^a-z ]", "", name.lower()).split()
    return (words[0], words[-1]) if len(words) >= 2 else None


def learn_pattern(name: str, email: str) -> str:
    if not (p := _parts(name)):
        return ""
    (first, last), local = p, email.split("@")[0].lower()
    options = {"{first}.{last}": f"{first}.{last}", "{first}{last}": first + last, "{f}{last}": first[0] + last, "{first}": first,
               "{first}_{last}": f"{first}_{last}", "{first}{l}": first + last[0], "{f}.{last}": f"{first[0]}.{last}", "{last}": last}
    return next((k for k, v in options.items() if v == local), "")


def guess(name: str, pattern: str, domain: str) -> str:
    if not pattern or not (p := _parts(name)):
        return ""
    first, last = p
    return pattern.format(first=first, last=last, f=first[0], l=last[0]) + "@" + domain


_SHARED = ("linkedin.", "indeed.", "naukri.", "foundit.", "instahyre.", "wellfound.", "x.com", "twitter.", "weworkremotely.", "remoteok.",
           "remotive.", "himalayas.", "jobicy.", "arbeitnow.", "ycombinator.", "greenhouse.", "lever.", "ashbyhq.", "google.", "gmail.",
           "yahoo.", "outlook.", "hotmail.", "t.co", "lnkd.in", "bit.ly", "youtube.", "github.", "workable.", "myworkdayjobs.", "facebook.")


def clean_domain(value: str) -> str:
    host = urlsplit(value if "//" in value else f"//{value}").hostname or ""
    host = host.lower().removeprefix("www.")
    return host if re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,}", host) else ""


def suggest_domain(db: Session, job: Job) -> str:
    key = _norm(job.company)
    if key and (row := db.query(CompanyDomain).filter_by(company_key=key).first()):
        return row.domain
    hosts = [e.split("@")[1] for e in job.emails] + [clean_domain(u) for u in [job.url, *re.findall(r"https?://[^\s)>\"']+", job.description)]]
    hosts = [h.removeprefix("careers.").removeprefix("jobs.") for h in hosts if h and not any(h.startswith(s) or f".{s}" in f".{h}" for s in _SHARED)]
    compact = key.replace(" ", "")
    return next((h for h in hosts if compact and compact[:5] in h), "")


def _rank(c: Contact):
    return (bool(RECRUITING.search(c.title)), bool(BOSS.search(c.title)), not c.guess, c.confidence or 0)


def saved(db: Session, domain: str) -> list[Contact]:
    return sorted(db.query(Contact).filter_by(domain=domain), key=_rank, reverse=True)


def _keep(db: Session, domain, company, person, provider, is_guess=False) -> Contact | None:
    if not re.fullmatch(r"[\w.+'-]+@(?:[\w-]+\.)+[a-z]{2,}", person["email"]):
        return None
    row = db.query(Contact).filter_by(domain=domain, email=person["email"]).first()
    if not row:
        row = Contact(domain=domain, company=company, provider=provider, guess=is_guess, **person)
        db.add(row)
        db.flush()
    elif row.guess and not is_guess:
        row.guess, row.provider, row.confidence = False, provider, person["confidence"]
    return row


def find(db: Session, company: str, domain: str, name: str = "", again: bool = False) -> dict:
    """Looks up one company (or one named person there). Saved answers cost nothing."""
    info = db.get(CompanyDomain, domain)
    if not info:
        info = CompanyDomain(domain=domain, company_key=_norm(company), pattern="")
        db.add(info)
    have = saved(db, domain)
    tried: list[dict] = []
    if name:
        hit = next((c for c in have if c.name.lower() == name.lower() and not c.guess), None)
        if hit:
            return {"contacts": have, "tried": tried, "cached": True}
        if not again and (address := guess(name, info.pattern, domain)):
            _keep(db, domain, company, _person(name, "", address), "pattern", True)
            db.commit()
            return {"contacts": saved(db, domain), "tried": tried, "cached": True}
    elif not again and have and info.searched_at and now() - info.searched_at < timedelta(days=90):
        return {"contacts": have, "tried": tried, "cached": True}

    paused = store.get(db, "providers_paused")
    for provider in store.get(db, "providers"):
        key = store.get_secret(db, f"{provider}_key")
        if provider in paused or not key:
            continue
        label = PROVIDERS[provider]["label"]
        try:
            people, pattern = CALLS[provider](key, store.get_secret(db, f"{provider}_secret"), domain, company, name)
        except OutOfCredits:
            tried.append({"provider": label, "result": "out of free credits"})
            continue
        except (ProviderError, KeyError, TypeError) as e:
            tried.append({"provider": label, "result": str(e) or "unexpected answer"})
            continue
        kept = [c for c in (_keep(db, domain, company, p, provider) for p in people) if c]
        tried.append({"provider": label, "result": f"{len(kept)} found"})
        if re.fullmatch(r"(?:\{(?:first|last|f|l)\}|[._-])+", pattern or ""):
            info.pattern = pattern
        for c in kept:
            info.pattern = info.pattern or learn_pattern(c.name, c.email)
        if kept:
            break
    if name and info.pattern and not any(c.name.lower() == name.lower() for c in saved(db, domain)):
        _keep(db, domain, company, _person(name, "", guess(name, info.pattern, domain)), "pattern", True)
    if tried and any("found" in t["result"] for t in tried):
        info.searched_at = now()
    db.commit()
    return {"contacts": saved(db, domain), "tried": tried, "cached": False}


SUBJECT = "{role} at {company}: application from {my_name}"
BODY = """Hi {first_name},

I came across the {role} opening at {company} and would like to be considered.

I have {years} years of experience, with hands-on work in {skills}, which lines up with what the role asks for.

My CV is attached. I'd be glad to share more detail or set up a short call at a time that suits you.

Thank you,
{my_name}
{my_phone}
{my_link}"""


def compose(db: Session, job: Job | None, contact_name: str, email: str, role: str = "", company: str = "") -> dict:
    p = store.profile(db).data
    role, company = (job.title if job else role) or "open", (job.company if job else company) or "your company"
    matched = (job.match.get("have") if job else None) or [s["name"] for s in p.get("skills", [])]
    years = p.get("years")
    values = {"first_name": contact_name.split(" ")[0] if contact_name else "there", "role": role, "company": company,
              "years": f"{years:g}" if years else "several", "skills": ", ".join(matched[:3]) or "this area", "my_name": p.get("name", ""),
              "my_phone": p.get("phone", ""), "my_link": next((x["url"] for x in p.get("links", [])), "")}

    def fill(template: str) -> str:
        return re.sub(r"\{(\w+)\}", lambda m: str(values.get(m.group(1), m.group(0))), template).strip()

    subject = re.sub(r"\s+", " ", fill(store.get(db, "email_subject") or SUBJECT))
    body = fill(store.get(db, "email_body") or BODY)
    account = store.get(db, "gmail")
    query = {"view": "cm", "fs": "1", **({"authuser": account} if account else {}), "to": email, "su": subject, "body": body}
    return {"to": email, "subject": subject, "body": body, "url": "https://mail.google.com/mail/?" + urlencode(query, quote_via=quote)}
