import io
import json
from datetime import date, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from docx import Document as Docx
from pypdf import PdfReader

from app import config
from app.models import Document, Job, Setting
from app.services import contacts, cv, cvparse, ingest, store

from .conftest import PROFILE
from .test_jobs import LONG, raw


def test_sign_in_rules(anon):
    assert anon.get("/api/jobs").status_code == 401
    assert anon.post("/api/auth/setup", json={"token": "wrong", "username": "a", "password": "long enough pw"}).status_code == 403
    assert anon.post("/api/auth/setup", json={"token": config.SETUP_TOKEN, "username": "a", "password": "long enough pw"}).status_code == 200
    assert anon.get("/api/jobs").status_code == 200
    assert anon.post("/api/auth/setup", json={"token": config.SETUP_TOKEN, "username": "b", "password": "long enough pw"}).status_code == 409
    assert anon.post("/api/jobs/bulk", json={"ids": [], "action": "saved"}, headers={"X-JobDash": ""}).status_code == 403
    anon.post("/api/auth/logout")
    assert anon.get("/api/jobs").status_code == 401
    codes = [anon.post("/api/auth/login", json={"username": "a", "password": "nope"}).status_code for _ in range(9)]
    assert codes[0] == 401 and codes[-1] == 429


def test_tokens_only_open_their_own_door(api, token):
    hermes, claude = token("hermes"), token("claude")
    assert api.get("/api/hermes/plan", headers=hermes).status_code == 200
    assert api.get("/api/hermes/plan", headers=claude).status_code == 401
    ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    assert api.post("/mcp", json=ping, headers=claude).status_code == 200
    assert api.post("/mcp", json=ping, headers=hermes).status_code == 401
    api.cookies.clear()
    assert api.get("/api/jobs", headers=claude).status_code == 401
    assert api.get("/api/profile", headers=hermes).status_code == 401


def test_secrets_are_encrypted_and_hidden(api, db):
    api.put("/api/settings", json={"secrets": {"hunter_key": "super-secret"}})
    assert api.get("/api/settings").json()["secrets"]["hunter_key"] is True
    assert "super-secret" not in api.get("/api/settings").text
    assert "super-secret" not in str(db.get(Setting, "secret:hunter_key").value)
    assert store.get_secret(db, "hunter_key") == "super-secret"


def make_job(db, **kw) -> Job:
    ingest.run(db, "remoteok", [raw(**kw)])
    return db.query(Job).order_by(Job.id.desc()).first()


def test_tracker_and_stats(api, db):
    job = make_job(db)
    a = api.post("/api/applications", json={"job_id": job.id}).json()
    assert a["status"] == "applied" and a["next_action"] == "Follow up" and a["match"] == job.score
    assert api.post("/api/applications", json={"job_id": job.id}).json()["id"] == a["id"]  # no double entry
    assert api.get("/api/jobs").json()["total"] == 0
    today = date.fromisoformat(api.get("/api/stats").json()["date"])
    for back in (1, 2, 5):
        api.post("/api/applications", json={"role": f"Role {back}", "company": "=HYPERLINK()", "applied_on": str(today - timedelta(days=back))})
    api.patch(f"/api/applications/{a['id']}", json={"status": "interview"})
    s = api.get("/api/stats").json()
    assert (s["today"], s["total"], s["streak"], s["best_streak"]) == (1, 4, 3, 3)
    assert [f["count"] for f in s["funnel"]] == [4, 1, 1, 0]
    assert api.get("/api/applications").json()[0]["events"][-1]["status"] == "interview"
    assert "'=HYPERLINK()" in api.get("/api/applications/export.csv").text
    api.delete(f"/api/applications/{a['id']}")
    assert api.get("/api/jobs?status=saved").json()["total"] == 1


# ---------- CV ----------

def content(**kw):
    return {"headline": "Full Stack Developer", "summary": "Full stack developer with 3 years of experience.", "skills": ["React", "FastAPI"],
            "entries": [{"id": "e1", "bullets": [{"ref": "e1b2", "text": "Sped up APIs by 35% using FastAPI and PostgreSQL"}]}], "letter": [], **kw}


def levels(c, job=None):
    return [x["text"] for x in cv.check(c, PROFILE, job) if x["level"] == "block"]


def test_honest_cv_passes():
    assert levels(content()) == []


@pytest.mark.parametrize("change,word", [
    ({"skills": ["React", "Rust"]}, "Rust"), ({"summary": "Developer with 9 years"}, "9"), ({"summary": "Expert in Terraform"}, "Terraform"),
    ({"entries": [{"id": "e9", "bullets": []}]}, "e9"), ({"entries": [{"id": "e1", "bullets": [{"ref": "e2b7", "text": "Led a team"}]}]}, "Led a team"),
    ({"entries": [{"id": "e1", "bullets": [{"ref": "e1b2", "text": "Sped up APIs by 80%"}]}]}, "80"),
    ({"entries": [{"id": "e1", "bullets": [{"ref": "e1b1", "text": "Built a dashboard on AWS"}]}]}, "AWS")])
def test_invented_claims_are_blocked(change, word):
    assert any(word in t for t in levels(content(**change)))


def test_blocked_cv_cannot_be_exported_until_fixed(api, db):
    job = make_job(db)
    doc = api.post("/api/documents", json={"job_id": job.id, "how": "manual"}).json()
    assert doc["status"] == "ready"
    bad = api.put(f"/api/documents/{doc['id']}", json=content(skills=["Rust"])).json()
    assert bad["status"] == "blocked" and api.get(f"/api/documents/{doc['id']}/resume.pdf").status_code == 409
    api.put(f"/api/documents/{doc['id']}", json=content(letter=["Dear team,", "I would like to join."]))
    pdf = api.get(f"/api/documents/{doc['id']}/resume.pdf")
    reader = PdfReader(io.BytesIO(pdf.content))
    text = reader.pages[0].extract_text()
    assert len(reader.pages) == 1 and "Asha Rao" in text and "35%" in text and "40 clients" not in text
    order = [text.index(x) for x in ("Asha Rao", "Software Engineer, Acme", "Jan 2023", "35%", "B.Tech", "2018")] if "B.Tech" in text else [text.index(x) for x in ("Asha Rao", "Software Engineer, Acme", "Jan 2023", "35%")]
    assert order == sorted(order)  # dates must stay next to their job for tracking systems
    long = "".join(p.extract_text() for p in PdfReader(io.BytesIO(api.get(f"/api/documents/{doc['id']}/cv.pdf").content)).pages)
    assert "40 clients" in long
    assert any("Asha Rao" in p.text for p in Docx(io.BytesIO(api.get(f"/api/documents/{doc['id']}/resume.docx").content)).paragraphs)
    assert "join" in PdfReader(io.BytesIO(api.get(f"/api/documents/{doc['id']}/letter.pdf").content)).pages[0].extract_text()


def test_mcp_tailor_round_trip(api, db, token):
    head = token("claude")

    def call(name, **args):
        r = api.post("/mcp", headers=head, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}}).json()["result"]
        return r["isError"], json.loads(r["content"][0]["text"]) if r["content"][0]["text"][:1] in "{[" else r["content"][0]["text"]

    job = make_job(db)
    api.post("/api/jobs/bulk", json={"ids": [job.id], "action": "queue_cv"})
    _, work = call("next_jobs", limit=5)
    assert work["jobs"][0]["title"] == job.title and "asha@mail.test" not in json.dumps(work)  # contact details aren't needed, so aren't sent
    doc_id = work["jobs"][0]["document_id"]
    _, r = call("submit_cv", document_id=doc_id, content=content(skills=["Rust"]))
    assert r["status"] == "blocked" and "Rust" in r["fix"][0]
    _, r = call("submit_cv", document_id=doc_id, content=content())
    assert r["status"] == "ready"
    assert call("next_jobs")[1]["jobs"] == []
    err, message = call("submit_cv", document_id="x")
    assert err and "content" in message
    _, r = call("submit_posts", posts=[{"url": "https://linkedin.com/posts/1", "text": "We're hiring a React Developer at Gamma in Pune, apply now"}, {"url": "ftp://x", "text": "y"}])
    assert r["added"] == 1 and r["bad_links"] == 1


def test_reuse_is_suggested(api, db):
    first = make_job(db)
    doc = api.post("/api/documents", json={"job_id": first.id, "how": "manual"}).json()
    second = make_job(db, url="https://c.test/1", external_id="c1", company="Gamma")
    assert api.get(f"/api/jobs/{second.id}").json()["reuse"]["id"] == doc["id"]


def test_cv_parsing():
    text = """ASHA RAO
asha@mail.test | +91 98765 43210 | Bengaluru | github.com/asharao
Summary
Full stack developer.
Experience
Software Engineer at Acme  Jan 2023 - Present
• Built a React dashboard for 40 clients
• Cut API time by 35% with FastAPI
Junior Developer | Beta Labs | Jun 2021 - Dec 2022
- Wrote Node.js services
Projects
Job Tracker
- Built with Docker and PostgreSQL
Education
B.Tech Computer Science, VTU 2017 - 2021
Skills
React, Node.js, Python"""
    d = cvparse.draft(text)
    assert (d["name"], d["email"], d["location"], d["phone"]) == ("Asha Rao", "asha@mail.test", "Bengaluru", "+91 98765 43210")
    assert [(e["kind"], e["title"], e["org"], len(e["bullets"])) for e in d["entries"]] == [
        ("experience", "Software Engineer", "Acme", 2), ("experience", "Junior Developer", "Beta Labs", 1), ("project", "Job Tracker", "", 1),
        ("education", "B.Tech Computer Science", "VTU", 0)]
    assert d["years"] > 3 and {"React", "Docker"} <= {s["name"] for s in d["skills"]}


def test_cv_upload(api):
    buffer = io.BytesIO()
    doc = Docx()
    doc.add_paragraph("Asha Rao")
    doc.add_paragraph("Experienced Python and React developer with 3 years of experience building web products for many clients.")
    doc.save(buffer)
    r = api.post("/api/profile/cv", files={"file": ("cv.docx", buffer.getvalue())})
    assert r.status_code == 200 and r.json()["years"] == 3
    assert api.post("/api/profile/cv", files={"file": ("cv.pdf", b"not a pdf")}).status_code == 422


# ---------- email finder ----------

def test_provider_chain_moves_on_when_credits_run_out(api, db, monkeypatch):
    api.put("/api/settings", json={"gmail": "asha@gmail.com", "secrets": {"hunter_key": "h", "apollo_key": "a", "tomba_key": "t", "tomba_secret": "s"}})
    calls = []

    def empty(*a):
        calls.append("hunter")
        raise contacts.OutOfCredits()

    def works(key, secret, domain, company, name):
        calls.append("apollo")
        return [contacts._person("Ravi Kumar", "Recruiter", "ravi.kumar@acme.test", 90), contacts._person("CTO Person", "CTO", "cto.person@acme.test", 95)], ""

    monkeypatch.setattr(contacts, "CALLS", {**contacts.CALLS, "hunter": empty, "apollo": works, "tomba": lambda *a: pytest.fail("not needed")})
    job = make_job(db)
    r = api.post(f"/api/jobs/{job.id}/contacts", json={"domain": "https://www.acme.test/careers"}).json()
    assert r["contacts"][0]["name"] == "Ravi Kumar"  # recruiters first
    assert r["tried"][0] == {"provider": "Hunter", "result": "out of free credits"}
    url = r["contacts"][0]["mail"]["url"]
    q = parse_qs(urlsplit(url).query)
    assert q["to"] == ["ravi.kumar@acme.test"] and q["authuser"] == ["asha@gmail.com"] and "Asha Rao" in q["body"][0] and "{" not in q["body"][0]
    n = len(calls)
    again = api.post(f"/api/jobs/{job.id}/contacts", json={"domain": "acme.test"}).json()
    assert again["cached"] and len(calls) == n  # no credits spent twice
    named = api.post(f"/api/jobs/{job.id}/contacts", json={"domain": "acme.test", "name": "Meera Shah"}).json()
    hit = next(c for c in named["contacts"] if c["name"] == "Meera Shah")
    assert hit["email"] == "meera.shah@acme.test" and hit["guess"] and len(calls) == n


# ---------- Hermes ----------

def test_hermes_flow(api, db, token):
    head = token("hermes")
    assert api.get("/api/hermes/plan", headers=head).json()["due"] == []  # off until accepted
    assert api.post("/api/hermes/jobs/x", headers=head, json={"items": []}).status_code == 409
    api.put("/api/settings", json={"hermes_consent": True, "fetch_time": "00:00"})
    plan = api.get("/api/hermes/plan", headers=head).json()
    assert "linkedin_posts" in plan["due"] and plan["limit"] == 5 and plan["queries"][0]["role"] == "Full Stack Developer"
    item = {"url": "https://x.com/a/status/1", "external_id": "1", "kind": "post", "description": "We're hiring a Full Stack Developer (React) in Bengaluru! DM me your CV", "poster_name": "Ravi"}
    r = api.post("/api/hermes/jobs/x", headers=head, json={"items": [item, {"url": "javascript:1"}]}).json()
    assert r["added"] == 1 and r["unreadable"] == 1
    assert "x" not in api.get("/api/hermes/plan", headers=head).json()["due"]
    api.post("/api/hermes/report/naukri", headers=head, json={"status": "stopped", "message": "CAPTCHA shown"})
    api.put("/api/settings", json={"hermes_consent": True})
    assert "naukri" not in api.get("/api/hermes/plan", headers=head).json()["due"]
    assert api.post("/api/hermes/jobs/nope", headers=head, json={"items": []}).status_code == 404
