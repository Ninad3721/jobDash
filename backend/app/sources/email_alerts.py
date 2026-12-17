"""Reads job-alert emails from one Gmail label. Opened read-only: nothing is marked, moved or deleted."""
import email
import email.policy
import hashlib
import imaplib
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

from bs4 import BeautifulSoup
from sqlalchemy.orm import Session

from ..services import places, store
from ..services.extract import _ROLE_WORD, canonical_url, line
from ..services.ingest import RawJob

# sender domain -> a link that certainly points at a job on that site
SITES = {
    "linkedin.com": r"linkedin\.com/(?:comm/)?jobs/view/\d+",
    "indeed.com": r"indeed\.com/.*jk=",
    "naukri.com": r"naukri\.com/(?:job-listings|jd/)",
    "foundit": r"foundit\.in/(?:job|srp)/",
    "instahyre.com": r"instahyre\.com/job",
    "wellfound.com": r"wellfound\.com/jobs/\d+",
    "cutshort.io": r"cutshort\.io/job/",
    "glassdoor": r"glassdoor\.\w+/.*job",
}
_BUTTON = re.compile(r"^(view|apply|see|show|click|unsubscribe|manage|edit|more|easy apply|help|privacy|update|save|similar)\b", re.I)


def parse(sender: str, html: str, when: datetime | None) -> list[RawJob]:
    site = next((p for d, p in SITES.items() if d in sender.lower()), None)
    if not site:
        return []
    soup = BeautifulSoup(html, "lxml")
    out, seen = [], set()
    for a in soup.find_all("a", href=re.compile(r"^https?://", re.I)):
        lines = [s.strip() for s in a.get_text("\n").splitlines() if s.strip()]
        if not lines or _BUTTON.match(lines[0]) or len(lines[0]) > 140:
            continue
        direct = re.search(site, a["href"], re.I)
        # Many alerts wrap links in redirects, so a link that reads like a job title also counts.
        if not direct and not (_ROLE_WORD.search(lines[0]) and len(lines[0]) < 100):
            continue
        box = a
        for _ in range(6):  # climb to the block that also holds the company and place
            if not box.parent or len(box.parent.get_text(" ", strip=True)) > 500:
                break
            box = box.parent
        around = [s.strip() for s in box.get_text("\n").splitlines() if s.strip()]
        around = [s for s in around if not _BUTTON.match(s)]
        start = around.index(lines[0]) + 1 if lines[0] in around else 0
        details = [p.strip() for s in around[start: start + 6] for p in re.split(r"\s+[·|•]\s+", s)]
        title = lines[0]
        company = next((d for d in details if d != title and len(d) < 80 and not places.countries_in(d)
                        and not re.search(r"\d\s*(?:yrs|years|lpa|lac|day|hour)|remote|₹|hiring|\$", d, re.I)), "")
        where = next((d for d in details if d != company and (places.countries_in(d) or re.search(r"remote|hybrid", d, re.I))), "")
        key = canonical_url(a["href"]) if direct else hashlib.sha1(f"{title}|{company}|{where}".lower().encode()).hexdigest()
        if key in seen:
            continue
        seen.add(key)
        out.append(RawJob(external_id=key[:500], url=a["href"][:3000], title=line(title), company=line(company, 80), location=line(where, 120),
                          description="\n".join(dict.fromkeys([title, *details])), posted_at=when, partial=True))
    return out


def fetch(db: Session, days: int = 4) -> list[RawJob]:
    user, password = store.get(db, "imap_user"), store.get_secret(db, "imap_password")
    if not user or not password:
        return []
    label = store.get(db, "imap_label") or "job-alerts"
    box = imaplib.IMAP4_SSL("imap.gmail.com", timeout=40)
    try:
        box.login(user, password)
        if box.select('"' + re.sub(r'["\\\r\n]', "", label) + '"', readonly=True)[0] != "OK":
            raise RuntimeError(f'No Gmail label called "{label}"')
        since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%d-%b-%Y")
        ids = box.search(None, "SINCE", since)[1][0].split()
        out = []
        for i in ids[-80:]:
            msg = email.message_from_bytes(box.fetch(i, "(BODY.PEEK[])")[1][0][1], policy=email.policy.default)
            body = msg.get_body(("html",))
            if not body:
                continue
            try:
                when = parsedate_to_datetime(msg["date"])
            except (TypeError, ValueError):
                when = None
            out += parse(str(msg["from"]), body.get_content(), when)
        return out
    finally:
        try:
            box.logout()
        except (imaplib.IMAP4.error, OSError):
            pass
