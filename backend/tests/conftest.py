import os

import sqlalchemy as sa

# Tests always use their own database, never the real one.
url = sa.make_url(os.environ["DATABASE_URL"]).set(database="jobdash_test")
admin = sa.create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
with admin.connect() as c:
    if not c.scalar(sa.text("select 1 from pg_database where datname='jobdash_test'")):
        c.execute(sa.text("create database jobdash_test"))
os.environ["DATABASE_URL"] = url.render_as_string(hide_password=False)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import config, security  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.models import ApiToken  # noqa: E402

assert engine.url.database == "jobdash_test"
Base.metadata.drop_all(engine)
Base.metadata.create_all(engine)
from app.main import app  # noqa: E402

PROFILE = {
    "name": "Asha Rao", "email": "asha@mail.test", "phone": "+91 98765 43210", "location": "Bengaluru", "headline": "Full Stack Developer",
    "summary": "Full stack developer who builds web products.", "years": 3, "roles": ["Full Stack Developer", "Backend Engineer"],
    "skills": [{"name": n, "level": lv} for n, lv in [("React", "core"), ("Node.js", "core"), ("Python", "core"), ("FastAPI", "good"),
                                                      ("PostgreSQL", "good"), ("Docker", "good"), ("Kubernetes", "learning")]],
    "entries": [
        {"id": "e1", "kind": "experience", "title": "Software Engineer", "org": "Acme", "start": "Jan 2023", "end": "Present",
         "bullets": [{"id": "e1b1", "text": "Built a React dashboard used by 40 clients"}, {"id": "e1b2", "text": "Cut API response time by 35% with FastAPI and PostgreSQL"}]},
        {"id": "e2", "kind": "education", "title": "B.Tech Computer Science", "org": "VTU", "start": "2018", "end": "2022", "bullets": []}],
    "locations": ["Bangalore"], "work_modes": ["remote", "hybrid", "onsite"], "country": "India", "authorized": [], "languages": ["English", "Hindi"],
    "salary_min": 1200000, "currency": "INR", "avoid_companies": ["BadCorp"], "avoid_keywords": ["night shift"], "avoid_levels": ["intern"],
}


@pytest.fixture
def db():
    with engine.begin() as c:
        c.execute(sa.text("truncate " + ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables) + " restart identity cascade"))
    security.login_limit.hits.clear()
    with SessionLocal() as s:
        yield s


@pytest.fixture
def anon(db):
    return TestClient(app, headers={"X-JobDash": "1"})


@pytest.fixture
def api(anon):
    r = anon.post("/api/auth/setup", json={"token": config.SETUP_TOKEN, "username": "asha", "password": "correct horse"})
    assert r.status_code == 200, r.text
    r = anon.put("/api/profile", json={"data": PROFILE, "step": 5, "onboarded": True})
    assert r.status_code == 200, r.text
    return anon


@pytest.fixture
def token(db):
    def make(kind):
        db.add(ApiToken(kind=kind, token_hash=security.digest(f"t-{kind}")))
        db.commit()
        return {"Authorization": f"Bearer t-{kind}"}

    return make
