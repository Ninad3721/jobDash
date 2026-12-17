"""Rule-based match score. Uses no AI, so every job gets one for free."""
import re

from rapidfuzz import fuzz

from . import places
from .extract import NO_SPONSOR, USD, level_of, required_languages
from .skills import canonical, find_skills

WEIGHTS = {"skills": 45, "experience": 20, "title": 15, "location": 15, "salary": 5}
LEVEL_WEIGHT = {"core": 1.0, "good": 0.85, "learning": 0.4}
_SYN = [
    (r"\b(sde|swe|software development engineer)\b", "software engineer"),
    (r"\b(programmer|developer|dev)\b", "engineer"),
    (r"\bfront[ -]end\b", "frontend"),
    (r"\bback[ -]end\b", "backend"),
    (r"\bfull[ -]?stack\b", "fullstack"),
    (r"\bml\b", "machine learning"),
    (r"\b(artificial intelligence|genai|generative ai|llm)\b", "ai"),
    (r"\bsr\b", "senior"),
    (r"\bjr\b", "junior"),
    (r"\b(react|node|python|java|golang|django|next)(\.?js)? engineer\b", r"\1 software engineer"),
]
_NOISE = re.compile(
    r"\b(senior|junior|lead|staff|principal|associate|intern|i{1,3}|iv|[1-5]|remote|hybrid|onsite|full time|contract|m w d|the|a|and|of|for)\b"
)
# Sharing only these words says little about the kind of work.
_GENERIC = {"engineer", "manager", "analyst", "designer", "software", "consultant", "specialist"}


_COMMON = {"Git", "Agile", "REST APIs", "Jira", "Linux", "CI/CD", "Unit Testing", "Design Patterns", "Data Structures", "Microservices", "OOP",
           "System Design", "Mentoring", "Stakeholder Management", "Project Management", "Excel", "QA", "Technical Writing", "HTML", "CSS"}


def norm_title(title: str) -> str:
    t = title.lower()
    for pattern, to in _SYN:
        t = re.sub(pattern, to, t)
    t = re.sub(r"[^a-z0-9+#. ]", " ", t)
    return " ".join(_NOISE.sub(" ", t).split())


def core_skills(p: dict) -> list[str]:
    return [s["name"] for s in p.get("skills", []) if s.get("level") == "core"]


def title_score(title: str, roles: list[str], core: list[str] | tuple = ()) -> float:
    """1.0 means the title contains one of the target roles; 0 means unrelated."""
    t = norm_title(title)
    best = 0.0
    for role in roles:
        r = norm_title(role)
        rw, tw = set(r.split()), set(t.split())
        shared = rw & tw
        if not shared:
            continue
        cover = len(shared) / len(rw)
        if shared <= _GENERIC and shared != rw:
            cover *= 0.6
        best = max(best, 0.75 * cover + 0.25 * fuzz.token_sort_ratio(r, t) / 100)
    # "React Developer" suits a full stack developer whose core skill is React.
    generic = any(_GENERIC & set(norm_title(r).split()) & set(t.split()) for r in roles)
    if core and generic and {canonical(c) for c in core} & set(find_skills(title, core)):
        best = max(best, 0.7)
    return round(min(best, 1.0), 2)


def _skills(job, levels: dict[str, str]):
    wanted = job.skills[:10]
    if not wanted:
        return None, [], []
    hit = [s for s in wanted if s.lower() in levels]
    miss = [s for s in wanted if s.lower() not in levels]
    # Skills named first or most often matter more, and everyday ones matter less.
    weight = {s: (0.35 if s in _COMMON else 1.0) / (1 + 0.15 * i) for i, s in enumerate(wanted)}
    share = sum(weight[s] * LEVEL_WEIGHT.get(levels[s.lower()], 0.85) for s in hit) / sum(weight.values())
    return min(1.0, share / 0.75), hit, miss  # postings list wishes; covering three quarters is a full match


def _experience(job, years):
    if years is None or (job.exp_min is None and job.exp_max is None):
        return None, ""
    low, high = job.exp_min or 0, job.exp_max
    note = f"Asks for {low:g}-{high:g} years, you have {years:g}" if high else f"Asks for {low:g}+ years, you have {years:g}"
    if years < low:
        return max(0.0, 1 - 0.3 * (low - years)), note
    if high and years > high:
        return (0.85 if years - high <= 2 else 0.55), note
    return 1.0, note


def _location(job, p):
    """Returns (score or None, note, hard-filter reason)."""
    allowed = {p.get("country") or "India", *p.get("authorized", [])}
    modes = p.get("work_modes") or ["remote", "hybrid", "onsite"]
    text = job.location
    short = text[:60]
    countries = places.countries_in(text)
    open_to_all = places.is_worldwide(text)
    if job.work_mode == "remote":
        if countries and not open_to_all and not countries & allowed:
            return 0.0, "", f"Remote, but only for people in {short}"
        score = 1.0 if "remote" in modes else 0.5
        if not countries and not open_to_all:
            return score * 0.8, "Remote, region not stated", ""
        return score, "Remote and open to your country", ""
    if not text:
        return None, "", ""
    if countries and not countries & allowed and not open_to_all:
        return 0.0, "", f"Based in {short}, where you have no work authorization"
    chosen = [loc.strip() for loc in p.get("locations", []) if loc.strip()]
    wanted = {c for loc in chosen for c in places.cities_in(loc)}
    if wanted & places.NCR:
        wanted |= places.NCR
    if places.cities_in(text) & wanted or any(loc.lower() in text.lower() for loc in chosen):
        if job.work_mode and job.work_mode not in modes:
            return 0.5, f"In {short}, but {job.work_mode}", ""
        return 1.0, f"In {short}", ""
    if p.get("relocate"):
        return 0.7, f"In {short}, would need relocation", ""
    return 0.2, f"In {short}, outside your chosen locations", ""


def _salary(job, p):
    want = p.get("salary_min")
    if not want or not job.salary_max or not job.currency:
        return None
    have = job.salary_max * USD.get(job.currency, 0)
    need = want * USD.get(p.get("currency") or "INR", 0)
    return min(1.0, have / need) if have and need else None


def _blocked(job, p) -> str:
    text = job.description
    for c in filter(None, map(str.strip, p.get("avoid_companies", []))):
        if re.search(rf"(?<!\w){re.escape(c)}(?!\w)", job.company, re.I):
            return f"Company on your avoid list: {c}"
    for k in filter(None, map(str.strip, p.get("avoid_keywords", []))):
        if re.search(rf"(?<!\w){re.escape(k)}(?!\w)", f"{job.title}\n{text}", re.I):
            return f'Contains a deal-breaker: "{k}"'
    if (level := level_of(job.title)) in p.get("avoid_levels", []):
        return f"{level.title()}-level role"
    spoken = {x.strip().lower() for x in p.get("languages") or ["English"]}
    if missing := sorted(x for x in required_languages(text) if x.lower() not in spoken):
        return f"Requires {', '.join(missing)}"
    countries = places.countries_in(job.location)
    allowed = {p.get("country") or "India", *p.get("authorized", [])}
    if countries and not countries & allowed and (m := NO_SPONSOR.search(text)):
        return f'Work authorization: "{m.group(0)[:80]}"'
    return ""


def score(job, p: dict) -> dict:
    """`job` needs the Job columns; `p` is the profile data. Returns the fields to store."""
    levels = {}
    for s in p.get("skills", []):
        levels[s["name"].lower()] = levels[canonical(s["name"]).lower()] = s.get("level", "good")
    skill, hit, miss = _skills(job, levels)
    exp, exp_note = _experience(job, p.get("years"))
    roles = p.get("roles", [])
    loc, loc_note, loc_block = _location(job, p)
    parts = {
        "skills": skill,
        "experience": exp,
        "title": title_score(job.title, roles, core_skills(p)) if roles else None,
        "location": loc,
        "salary": _salary(job, p),
    }
    known = {k: v for k, v in parts.items() if v is not None}
    coverage = sum(WEIGHTS[k] for k in known)
    raw = 100 * sum(WEIGHTS[k] * v for k, v in known.items()) / coverage if coverage else 0
    if coverage >= 80 and not job.partial and len(job.skills) >= 3:
        confidence, cap = "high", 100
    elif coverage >= 60 and len(job.skills) >= 2:
        confidence, cap = "medium", 80 if job.partial else 90
    else:
        confidence, cap = "low", 75  # a bare title shouldn't outrank a full posting
    if hit:
        notes = [f"You have {len(hit)} of {len(hit) + len(miss)} key skills"]
    elif miss:
        notes = ["None of the listed skills are on your profile"]
    else:
        notes = ["No specific skills were listed"]
    notes += [n for n in (exp_note, loc_note) if n]
    if raw > cap:
        notes.append(f"Held at {cap}% because the posting gives little detail")
    return {
        "score": round(min(raw, cap)),
        "confidence": confidence,
        "blocked": _blocked(job, p) or loc_block,
        "match": {
            "parts": {k: None if v is None else round(v * 100) for k, v in parts.items()},
            "have": hit,
            "missing": miss,
            "notes": notes,
        },
    }


def relevant(match: dict) -> bool:
    """Keeps unrelated jobs from big feeds out of the inbox."""
    title, have = match["parts"]["title"], len(match["have"])
    return title is None or title >= 55 or (title >= 30 and have >= 2) or have >= 5
