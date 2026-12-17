from datetime import timedelta

import pytest

from app import worker
from app.models import Job, Source, Task, now
from app.services import fetch, ingest
from app.services.ingest import RawJob
from app.sources import email_alerts

from .conftest import PROFILE

LONG = "We are looking for a full stack developer with 2-4 years of experience in React, Node.js, Python and PostgreSQL. You will build features end to end, own quality, and work with designers and product managers every day to ship improvements. " * 2


def raw(**kw):
    return RawJob(**{"url": "https://a.test/1", "external_id": "1", "title": "Full Stack Developer", "company": "Acme Pvt Ltd", "location": "Bengaluru",
                     "description": LONG, **kw})


def test_same_job_never_repeats(api, db):
    assert ingest.run(db, "remoteok", [raw()])["added"] == 1
    assert ingest.run(db, "remoteok", [raw()]) == {"added": 0, "duplicate": 1, "irrelevant": 0}
    # another site, another link, slightly different wording
    again = [raw(url="https://b.test/9", external_id="9", company="ACME", title="Full-Stack Developer", location="Bangalore, India")]
    assert ingest.run(db, "jobicy", again)["duplicate"] == 1
    job = db.query(Job).one()
    assert {s.source for s in job.sources} == {"remoteok", "jobicy"}


def test_different_jobs_stay_apart(api, db):
    items = [raw(), raw(url="https://a.test/2", external_id="2", title="Senior Full Stack Developer"),
             raw(url="https://a.test/3", external_id="3", location="Pune"), raw(url="https://a.test/4", external_id="4", title="Full Stack Developer II")]
    assert ingest.run(db, "remoteok", items)["added"] == 4


def test_skipped_job_stays_hidden_and_old_one_is_a_repost(api, db):
    ingest.run(db, "remoteok", [raw()])
    job = db.query(Job).one()
    api.post("/api/jobs/bulk", json={"ids": [job.id], "action": "skipped"})
    ingest.run(db, "remoteok", [raw(url="https://a.test/new", external_id="new")])
    assert api.get("/api/jobs").json()["total"] == 0
    db.refresh(job)
    job.last_seen = now() - timedelta(days=60)
    db.commit()
    ingest.run(db, "remoteok", [raw(url="https://a.test/later", external_id="later")])
    item = api.get("/api/jobs").json()["items"][0]
    assert item["repost"] and item["id"] != job.id


def build(**kw):
    return ingest.build(raw(**kw), PROFILE)


def test_scoring_order_and_reasons():
    good = build()
    assert good.score >= 85 and good.confidence == "high" and "React" in good.match["have"]
    weak = build(description=LONG.replace("React, Node.js, Python and PostgreSQL", "Java, Spring Boot, Angular and Oracle"), title="Java Developer")
    assert weak.score < good.score - 25 and "Java" in weak.match["missing"]
    thin = build(description="", partial=True)
    assert thin.confidence == "low" and thin.score <= 75


@pytest.mark.parametrize("change,reason", [
    ({"company": "BadCorp India"}, "avoid list"), ({"description": LONG + " Night shift only."}, "deal-breaker"), ({"title": "Full Stack Developer Intern"}, "Intern"),
    ({"location": "USA only", "work_mode": "remote"}, "only for people in"), ({"location": "Berlin"}, "no work authorization"),
    ({"description": LONG + " Fluent German required."}, "German")])
def test_hard_filters(change, reason):
    assert reason in build(**change).blocked


def test_worldwide_remote_is_fine():
    assert build(location="Anywhere in the World", work_mode="remote").blocked == ""
    assert build(location="India, Germany", work_mode="remote").blocked == ""


def test_irrelevant_jobs_are_left_out(api, db):
    assert ingest.run(db, "remoteok", [raw(title="Nurse", description="Hospital work")])["irrelevant"] == 1


def test_listing_filters_and_description_update(api, db):
    ingest.run(db, "remoteok", [raw(), raw(url="https://a.test/5", external_id="5", title="Backend Engineer", company="Beta", description="", location="Berlin")])
    assert api.get("/api/jobs").json()["total"] == 1
    hidden = api.get("/api/jobs?status=filtered").json()["items"][0]
    assert "Berlin" in hidden["blocked"]
    assert api.get("/api/jobs?q=acme&source=remoteok&min_score=80").json()["total"] == 1
    r = api.put(f"/api/jobs/{hidden['id']}/description", json={"description": LONG})
    assert r.json()["partial"] is False
    c = api.get("/api/jobs/counts").json()
    assert c["new"] == 1 and c["filtered"] == 1


def test_profile_change_rescores(api, db):
    ingest.run(db, "remoteok", [raw()])
    before = db.query(Job).one().score
    api.put("/api/profile", json={"data": {**PROFILE, "skills": [], "roles": ["Accountant"]}, "step": 5, "onboarded": True})
    assert db.query(Task).filter_by(kind="rescore").count() == 1
    worker.rescore_all(db)
    db.expire_all()
    assert db.query(Job).one().score < before


def test_one_broken_source_does_not_stop_others(api, db, monkeypatch):
    def broken(_):
        raise RuntimeError("boom")

    monkeypatch.setattr(worker, "FEEDS", {"remoteok": broken, "jobicy": lambda _: [raw()]})
    worker.fetch_all(db)
    assert db.get(Source, "remoteok").status == "error" and db.get(Source, "jobicy").added == 1


def test_share_pasted_post(api):
    r = api.post("/api/jobs/share", json={"text": "Acme Labs is hiring a React Developer in Pune. 2-4 years. Send your CV to jobs@acmelabs.test and mention this post please."})
    job = r.json()["job"]
    assert r.status_code == 200 and job["title"] == "React Developer" and job["status"] == "saved" and job["has_email"]
    assert api.post("/api/jobs/share", json={"url": "javascript:alert(1)", "title": "x"}).status_code == 422


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://localhost:8000/", "http://db:5432/", "http://169.254.169.254/latest", "file:///etc/passwd", "http://[::1]/"])
def test_private_addresses_are_refused(url):
    with pytest.raises(fetch.Unsafe):
        fetch.get(url)


def test_restricted_sites_are_not_fetched(monkeypatch):
    monkeypatch.setattr(fetch, "get", lambda u: pytest.fail("should not fetch"))
    assert fetch.read_job("https://www.linkedin.com/jobs/view/1") == {} and fetch.read_job("https://in.indeed.com/viewjob?jk=1") == {}


ALERT = """<table><tr><td><a href="https://www.linkedin.com/comm/jobs/view/4011111111/?trk=eml">React Developer</a>
<p>Acme Labs · Bengaluru, Karnataka, India (Hybrid)</p></td></tr>
<tr><td><a href="https://www.linkedin.com/comm/jobs/view/4022222222/?trk=eml">Backend Engineer</a><p>Beta Systems · Pune, India</p></td></tr>
<tr><td><a href="https://www.linkedin.com/jobs/search">See all jobs</a><a href="https://www.linkedin.com/unsub">Unsubscribe</a></td></tr></table>"""


def test_alert_email():
    jobs = email_alerts.parse("LinkedIn <jobalerts-noreply@linkedin.com>", ALERT, None)
    assert [(j.title, j.company) for j in jobs] == [("React Developer", "Acme Labs"), ("Backend Engineer", "Beta Systems")]
    assert "Bengaluru" in jobs[0].location and jobs[0].partial
    assert email_alerts.parse("someone@shop.test", ALERT, None) == []
