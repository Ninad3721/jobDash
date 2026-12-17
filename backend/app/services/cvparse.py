"""Reads a CV into a draft profile with plain rules. The user corrects it; Claude Code can refine it later."""
import io
import re
from datetime import date

from docx import Document as Docx
from pypdf import PdfReader

from .extract import EMAIL, to_text
from .places import cities_in
from .skills import find_skills


def read(filename: str, data: bytes) -> str:
    name = filename.lower()
    if name.endswith(".pdf") and data[:5] == b"%PDF-":
        pages = PdfReader(io.BytesIO(data)).pages
        return to_text("\n".join(p.extract_text() or "" for p in pages[:12]), 60000)
    if name.endswith(".docx") and data[:2] == b"PK":
        doc = Docx(io.BytesIO(data))
        lines = [("• " if "List" in (p.style.name or "") else "") + p.text for p in doc.paragraphs]
        lines += [c.text for t in doc.tables for row in t.rows for c in row.cells]
        return to_text("\n".join(lines), 60000)
    if name.endswith(".txt"):
        return to_text(data.decode("utf-8", "replace"), 60000)
    raise ValueError("Please upload a PDF, DOCX or TXT file")


_HEADS = {
    "experience": r"(work |professional |employment )?(experience|history|employment)|internships?",
    "project": r"(personal |key |selected |academic )?projects?",
    "education": r"education|academics?|qualifications?",
    "certification": r"certifications?|certificates|courses|achievements?|awards?",
    "skills": r"(technical |key |core )?(skills|competencies|technologies|tech stack)( .*)?",
    "summary": r"(professional |career )?(summary|profile|objective|about me|about)",
    "other": r"languages|interests|hobbies|references|publications|volunteering|contact",
}
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_POINT = rf"(?:{_MONTH}\s*,?\s*'?\d{{2,4}}|\d{{1,2}}/\d{{4}}|\d{{4}})"
_RANGE = re.compile(rf"({_POINT})\s*(?:-|–|—|to|until)\s*({_POINT}|present|current|now|ongoing|till date)", re.I)
_BULLET = re.compile(r"^\s*(?:[•●▪◦‣*·o-]|\d+\.)\s+")


def _section(line: str) -> str | None:
    text = line.strip().strip(":").strip().lower()
    if 2 < len(text) < 45:
        for key, pattern in _HEADS.items():
            if re.fullmatch(pattern, text):
                return key
    return None


def _year(point: str) -> float:
    if re.match(r"present|current|now|ongoing|till", point, re.I):
        return date.today().year + date.today().month / 12
    y = int(re.search(r"\d{4}|\d{2}$", point).group(0))
    y = y + 2000 if y < 100 else y
    months = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
    m = next((i for i, name in enumerate(months) if point.lower().startswith(name)), None)
    if m is None:
        mm = re.match(r"(\d{1,2})/", point)
        m = int(mm.group(1)) - 1 if mm else 0
    return y + m / 12


def _years(text: str, ranges: list[tuple[float, float]]) -> float | None:
    if m := re.search(r"(\d{1,2}(?:\.\d)?)\s*\+?\s*years?(?:'|’)?\s+(?:of\s+)?(?:\w+\s+){0,4}experience", text, re.I):
        return float(m.group(1))
    total, end = 0.0, 0.0
    for a, b in sorted(ranges):  # overlapping jobs count once
        total += max(0.0, b - max(a, end))
        end = max(end, b)
    return round(total, 1) if 0 < total < 50 else None


def draft(text: str) -> dict:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    sections: dict[str, list[str]] = {"top": []}
    current = "top"
    for ln in lines:
        if head := _section(ln):
            current = head
            sections.setdefault(current, [])
        else:
            sections[current].append(ln)

    entries, ranges = [], []
    for kind in ("experience", "project", "education", "certification"):
        entry = None
        for ln in sections.get(kind, []):
            bullet = bool(_BULLET.match(ln))
            body = _BULLET.sub("", ln).strip()
            when = _RANGE.search(body)
            if bullet and entry and kind != "certification":
                entry["bullets"].append(body)
            elif when or not entry or (kind != "experience" and len(body) < 90 and entry["bullets"]):
                if when and entry and not entry["start"] and not entry["bullets"]:
                    entry["start"], entry["end"] = when.group(1), when.group(2)  # date on its own line
                    rest = (body[: when.start()] + body[when.end():]).strip(" |,–—-()")
                    entry["org"] = entry["org"] or rest
                else:
                    head = (body[: when.start()] + body[when.end():]).strip(" |,–—-()") if when else body
                    bits = [b.strip() for b in re.split(r"\s+[|–—]\s+|\s{2,}|\s+at\s+|,\s+", head, maxsplit=1)]
                    entry = {"kind": kind, "title": bits[0][:200], "org": bits[1][:200] if len(bits) > 1 else "",
                             "start": when.group(1) if when else "", "end": when.group(2) if when else "", "bullets": []}
                    entries.append(entry)
                if when and kind == "experience":
                    ranges.append((_year(when.group(1)), _year(when.group(2))))
            elif entry["bullets"] and body[:1].islower():
                entry["bullets"][-1] += " " + body  # wrapped line
            elif not entry["org"] and not entry["bullets"] and len(body) < 90:
                entry["org"] = body
            else:
                entry["bullets"].append(body)
    for i, e in enumerate(entries, 1):
        e["id"] = f"e{i}"
        e["bullets"] = [{"id": f"e{i}b{n}", "text": b[:600]} for n, b in enumerate(e["bullets"], 1) if len(b) > 8]

    top = "\n".join(lines[:15])
    mail = EMAIL.search(text)
    phone = re.search(r"(?<![\w/.])\+?(?:\(?\d\)?[ -]?){9,13}\d(?![\w/])", top)
    links = [{"label": h.split(".")[0].title(), "url": f"https://{h}/{p}"} for h, p in
             re.findall(r"(linkedin\.com|github\.com|gitlab\.com|medium\.com)/([\w./%-]+)", text, re.I)]
    name = next((ln for ln in lines[:5] if re.fullmatch(r"[A-Za-z][A-Za-z.' -]{2,50}", ln) and not _section(ln) and len(ln.split()) <= 5), "")
    return {
        "name": name.title() if name.isupper() else name,
        "email": mail.group(0) if mail else "",
        "phone": phone.group(0).strip() if phone else "",
        "location": next(iter(sorted(cities_in(top))), ""),
        "links": list({x["url"].lower(): x for x in links}.values())[:6],
        "summary": " ".join(sections.get("summary", []))[:1200],
        "years": _years(text, ranges),
        "skills": [{"name": s, "level": "core" if i < 6 else "good"} for i, s in enumerate(find_skills(text)[:30])],
        "entries": entries,
    }
