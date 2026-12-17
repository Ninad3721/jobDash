"""Turns messy posting text into fields, using plain rules."""
import html
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from bs4 import BeautifulSoup

_BLOCKS = ["p", "div", "li", "br", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "ul", "ol"]


def to_text(value: str, limit: int = 20000) -> str:
    """Postings are stored as plain text only, so nothing in them can run in the browser."""
    if not value:
        return ""
    if re.search(r"&lt;\w+", value):
        value = html.unescape(value)
    if re.search(r"<\w+[^>]*>", value):
        soup = BeautifulSoup(value, "lxml")
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        for tag in soup.find_all(_BLOCKS):
            tag.insert_before("\n- " if tag.name == "li" else "\n")
        value = soup.get_text()
    value = html.unescape(value).replace("\x00", "").replace("\xa0", " ")
    value = re.sub(r"[​-‏‪-‮⁠﻿]", "", value)  # invisible characters
    value = re.sub(r"[ \t]+", " ", value)
    value = re.sub(r" ?\n ?", "\n", value)
    value = re.sub(r"\n-\s*\n+", "\n- ", value)
    value = re.sub(r"\n+- ", "\n- ", value)
    return re.sub(r"\n{3,}", "\n\n", value).strip()[:limit]


def line(value: str, limit: int = 200) -> str:
    return re.sub(r"\s+", " ", to_text(value or "")).strip()[:limit]


_NUM = r"(\d{1,2}(?:\.\d)?)"
_EXP = [
    re.compile(rf"{_NUM}\s*(?:-|–|—|to)\s*{_NUM}\s*\+?\s*(?:years?|yrs?)", re.I),
    re.compile(rf"(?:at least|minimum(?: of)?|min\.?|over)\s*{_NUM}\s*\+?\s*(?:years?|yrs?)", re.I),
    re.compile(rf"{_NUM}\s*\+\s*(?:years?|yrs?)", re.I),
    re.compile(rf"{_NUM}\s*(?:years?|yrs?)(?:'|’)?\s*(?:of\s+)?(?:\w+\s+){{0,3}}(?:experience|exp\b)", re.I),
    re.compile(rf"(?:experience|exp)\s*:?\s*{_NUM}\s*\+?\s*(?:years?|yrs?)", re.I),
]
LEVELS = [  # title word -> typical years, used only when the posting gives no number
    (r"\b(intern|internship|trainee)\b", "intern", (0, 1)),
    (r"\b(junior|jr\.?|entry[- ]level|graduate|fresher|associate)\b", "junior", (0, 2)),
    (r"\b(principal|distinguished|staff)\b", "staff", (8, None)),
    (r"\b(director|head of|vp|vice president|chief)\b", "director", (10, None)),
    (r"\b(lead|manager|architect)\b", "lead", (7, None)),
    (r"\b(senior|sr\.?|iii)\b", "senior", (4, 9)),
]


def level_of(title: str) -> str:
    return next((name for pattern, name, _ in LEVELS if re.search(pattern, title, re.I)), "mid")


def experience(title: str, text: str) -> tuple[float | None, float | None]:
    for i, pattern in enumerate(_EXP):
        # Skip "our 20 years of history" style numbers.
        for m in pattern.finditer(text[:8000]):
            low = float(m.group(1))
            if low <= 15:
                return low, float(m.group(2)) if i == 0 else None
    for pattern, _, years in LEVELS:
        if re.search(pattern, title, re.I):
            return years
    return None, None


# Rough yearly rates to USD. Only used to compare against the salary you asked for.
USD = {"USD": 1, "INR": 0.0115, "EUR": 1.1, "GBP": 1.28, "CAD": 0.72, "AUD": 0.65, "SGD": 0.76, "AED": 0.27, "PHP": 0.017}
_SYMBOL = {"₹": "INR", "rs": "INR", "inr": "INR", "$": "USD", "usd": "USD", "us$": "USD", "€": "EUR", "eur": "EUR", "£": "GBP", "gbp": "GBP"}
_AMOUNT = r"(\d[\d,]*(?:\.\d+)?)\s*(k|lpa|lakhs?|lacs?|l|cr)?\b"
_SALARY = re.compile(rf"(₹|rs\.?|inr|us\$|\$|usd|€|eur|£|gbp)?\s*{_AMOUNT}(?:\s*(?:-|–|—|to)\s*(?:₹|rs\.?|inr|\$|€|£)?\s*{_AMOUNT})?", re.I)
_PERIOD = [(r"per\s*month|/\s*mo(nth)?\b|p\.?m\.?\b|monthly", 12), (r"per\s*hour|/\s*h(ou)?r\b|hourly", 2000)]


def salary(text: str) -> tuple[float | None, float | None, str]:
    """Yearly salary range. Needs a currency sign or "LPA", so stray numbers aren't taken for pay."""
    for m in _SALARY.finditer(text[:12000]):
        sign, a, ua, b, ub = m.groups()
        unit = (ub or ua or "").lower()
        lakh = unit in ("lpa", "lakh", "lakhs", "lac", "lacs") or (unit == "l" and (sign or "").lower().strip(".") in ("₹", "rs", "inr"))
        if not sign and not lakh:
            continue
        currency = "INR" if lakh or unit == "cr" else _SYMBOL.get((sign or "").lower().strip("."), "")
        factor = 1e5 if lakh else 1e7 if unit == "cr" else 1e3 if unit == "k" else 1
        low = float(a.replace(",", "")) * factor
        high = float(b.replace(",", "")) * factor if b else low
        tail = text[m.end(): m.end() + 25]
        for pattern, times in _PERIOD:
            if re.match(rf"\s*(?:[a-z]{{3}}\s*)?(?:{pattern})", tail, re.I):
                low, high = low * times, high * times
        floor = 1e5 if currency == "INR" else 8e3
        if floor <= low <= high <= floor * 1500:
            return low, high, currency
    return None, None, ""


def work_mode(*texts: str) -> str:
    t = " ".join(texts).lower()
    if re.search(r"\bhybrid\b", t):
        return "hybrid"
    if re.search(r"\b(not|no|isn't|non)[- ](a )?remote\b", t):
        return "onsite"
    if re.search(r"\b(remote|work from home|wfh|work from anywhere)\b", t):
        return "remote"
    if re.search(r"\b(on-?site|in[- ]office|work from office|wfo)\b", t):
        return "onsite"
    return ""


LANGUAGES = ["English", "Hindi", "German", "French", "Spanish", "Portuguese", "Italian", "Dutch", "Polish", "Russian", "Japanese",
             "Mandarin", "Chinese", "Korean", "Arabic", "Turkish", "Swedish", "Danish", "Norwegian", "Finnish", "Czech", "Hebrew"]
_LANG = "|".join(LANGUAGES)
_LANG_REQ = re.compile(
    rf"(?:fluent|fluency|native|proficien\w+|business[- ]level|c1|c2|b2)\s+(?:level\s+)?(?:in\s+|speaker\s+of\s+)?(?:\w+\s+(?:and\s+)?)?({_LANG})\b"
    rf"|\b({_LANG})\s*(?:\((?:c1|c2|b2|native|fluent)[^)]*\)|(?:is\s+)?(?:required|mandatory|is a must)|speaking|speaker|fluency|native)", re.I)
_SOFT = re.compile(r"\b(plus|bonus|nice to have|preferred|advantage|beneficial|optional)\b", re.I)


def required_languages(text: str) -> set[str]:
    found = set()
    for m in _LANG_REQ.finditer(text):
        end = min([i for i in (text.find(c, m.end()) for c in ".\n;") if i >= 0] or [m.end() + 80])
        if not _SOFT.search(text[max(0, m.start() - 40): min(end, m.end() + 80)]):
            found.add((m.group(1) or m.group(2)).title())
    # Long text with German gendered title markers is written for German speakers.
    if len(re.findall(r"\b(und|oder|für|mit|wir|deine?|ihre?)\b", text, re.I)) > 25:
        found.add("German")
    return found


NO_SPONSOR = re.compile(
    r"(unable to|not able to|cannot|can't|do(?:es)? not|will not|won't|no)\s+(?:\w+\s+){0,3}(?:visa\s+)?sponsor\w*"
    r"|without (?:visa )?sponsorship|must be (?:a )?(?:us|u\.s\.|uk|eu|canadian|american) citizen|security clearance (?:is )?required"
    r"|must be authorized to work in", re.I)

EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]{1,64}@(?:[\w-]+\.)+[a-z]{2,12}\b", re.I)


def emails(text: str) -> list[str]:
    skip = ("example.", "sentry.", "noreply", "no-reply", "accommodation")
    return list(dict.fromkeys(e.lower().rstrip(".") for e in EMAIL.findall(text) if not any(s in e.lower() for s in skip)))[:5]


_TRACK = re.compile(r"^(utm_\w+|ref|refid|trk\w*|tracking\w*|source|src|gh_src|lever-source.*|fbclid|gclid|position|pagenum|originalsubdomain|s|t|from|sid|xp|px|vjs|tk|advn|lipi|mid\w*|otptoken|eid)$", re.I)


def canonical_url(url: str) -> str:
    p = urlsplit(url.strip())
    host = p.netloc.lower().removeprefix("www.")
    path = p.path.rstrip("/")
    if host.endswith("linkedin.com"):
        if m := re.search(r"/jobs/view/(?:.*?-)?(\d{6,})", path):
            return f"linkedin.com/jobs/view/{m.group(1)}"
        host = "linkedin.com"
    if "indeed." in host:
        if jk := dict(parse_qsl(p.query)).get("jk"):
            return f"indeed.com/viewjob?jk={jk}"
    if host in ("twitter.com", "mobile.twitter.com"):
        host = "x.com"
    query = urlencode(sorted((k, v) for k, v in parse_qsl(p.query) if not _TRACK.match(k)))
    return urlunsplit(("", host, path, query, "")).lstrip("/")


_HIRING = re.compile(r"\b(hiring|we'?re looking for|we are looking for|looking to hire|join our team|open (?:role|position)s?|job opening|vacanc(?:y|ies)|now recruiting|dm me your (?:cv|resume)|send (?:your |me your )?(?:cv|resume)|apply (?:here|now|at)|is hiring)\b", re.I)
_SEEKING = re.compile(r"\b(open to work|#opentowork|i(?:'m| am) (?:currently )?(?:looking for|seeking|searching)|please hire me|hire me\b|looking for (?:a )?(?:new )?(?:job|opportunit\w+)|would be a great fit|immediate joiner here|got hired|i was hired|not hiring|stopped hiring|hiring process is|hiring is broken)", re.I)


def is_hiring_post(text: str) -> bool:
    return bool(_HIRING.search(text)) and not _SEEKING.search(text)


_POST_TITLE = re.compile(r"(?:hiring|looking for|looking to hire|opening for|role:|position:|vacancy for)[\s:!*-]*(?:an?\s+|for\s+(?:an?\s+)?|our\s+(?:next\s+)?)?([A-Z][^\n.!|•(]{3,70})")
_ROLE_WORD = re.compile(r"\b(engineer|developer|designer|manager|analyst|scientist|architect|lead|intern|consultant|sde|administrator|tester|specialist|writer|marketer)s?\b", re.I)


def post_title(text: str, roles: list[str]) -> str:
    for m in _POST_TITLE.finditer(text):
        if w := _ROLE_WORD.search(m.group(1)):
            return line(m.group(1)[: w.end()], 80)
    low = text.lower()
    for role in roles:
        if role.lower() in low:
            return role
    return line(next((ln for ln in text.splitlines() if ln.strip()), "Hiring post"), 80)


def post_company(text: str) -> str:
    m = re.search(r"(?:\bat|\bjoin|@)\s+@?([A-Z][\w&.-]*(?:\s+[A-Z][\w&.-]*){0,2})", text)
    if not m:
        m = re.match(r"\W*([A-Z][\w&.-]*(?:\s+[A-Z][\w&.-]*){0,2}) is hiring", text)
    name = m.group(1).rstrip(".") if m else ""
    return "" if name.lower() in ("we", "our", "us", "the", "team", "our team", "company") else name
