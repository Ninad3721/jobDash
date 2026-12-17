import pytest

from app.services import extract as x
from app.services import places
from app.services.matching import title_score
from app.services.skills import find_skills


@pytest.mark.parametrize("text,want", [
    ("We need 3-5 years of experience", (3, 5)), ("Minimum 4 years in backend", (4, None)), ("5+ yrs experience in Java", (5, None)),
    ("2 to 4 Yrs", (2, 4)), ("Our company has 25 years of experience", (None, None)), ("Great team", (None, None))])
def test_experience(text, want):
    assert x.experience("Developer", text) == want


def test_experience_from_title():
    assert x.experience("Senior Backend Engineer", "Join us") == (4, 9)


@pytest.mark.parametrize("text,want", [
    ("CTC: 12-18 LPA", (1.2e6, 1.8e6, "INR")), ("₹8,00,000 - ₹12,00,000 a year", (8e5, 1.2e6, "INR")), ("$120k - $150k", (120e3, 150e3, "USD")),
    ("₹50,000 per month", (6e5, 6e5, "INR")), ("$60 per hour", (120e3, 120e3, "USD")), ("raised $20 million from 40 investors", (None, None, "")),
    ("we serve 12000 clients", (None, None, "")), ("15 - 25 Lacs P.A.", (1.5e6, 2.5e6, "INR"))])
def test_salary(text, want):
    assert x.salary(text) == want


def test_skills_are_whole_words():
    found = find_skills("We use ReactJS, NodeJS and Postgres. You will react quickly, go far and express ideas. Java needed, not JavaScript.")
    assert {"React", "Node.js", "PostgreSQL", "Java", "JavaScript"} == set(found)
    assert "C++" in find_skills("Strong C++ and C# skills") and "C#" in find_skills("Strong C++ and C# skills")


def test_places():
    assert places.countries_in("Remote - US") == {"United States"}
    assert places.countries_in("San Francisco, CA") == {"United States"}
    assert "India" in places.countries_in("Gurgaon") and "India" in places.countries_in("APAC")
    assert places.countries_in("Contact us") == set() or places.countries_in("Contact us") == {"United States"}
    assert places.cities_in("Bangalore / Bombay") == {"Bengaluru", "Mumbai"}


def test_canonical_url():
    assert x.canonical_url("https://in.linkedin.com/jobs/view/react-dev-at-acme-4012345678?trk=abc&refId=9") == "linkedin.com/jobs/view/4012345678"
    assert x.canonical_url("https://in.indeed.com/rc/clk?jk=abc123&from=ja") == "indeed.com/viewjob?jk=abc123"
    assert x.canonical_url("https://stripe.com/jobs/search?gh_jid=77&utm_source=x") == "stripe.com/jobs/search?gh_jid=77"


def test_posts():
    assert x.is_hiring_post("We're hiring a React developer in Pune. DM me your CV")
    assert not x.is_hiring_post("I'm currently looking for a job as a React developer #opentowork hiring managers please help")
    assert x.post_title("We're hiring a Senior React Developer in Pune!", []) == "Senior React Developer"
    assert x.post_company("Acme Labs is hiring! Join us") == "Acme Labs"


def test_languages():
    assert x.required_languages("Fluent German required. English is fine.") == {"German"}
    assert x.required_languages("German speaking is a plus") == set()
    assert x.required_languages("Fluent in English") == {"English"}


def test_text_is_made_safe():
    text = x.to_text("<p>Hello<script>alert(1)</script></p><ul><li>One</li><li>Two​</li></ul>")
    assert text == "Hello\n- One\n- Two"
    assert x.to_text("&lt;p&gt;Escaped&lt;/p&gt;") == "Escaped"


def test_titles():
    roles = ["Full Stack Developer"]
    assert title_score("Senior Full-Stack Engineer (React/Node)", roles) >= 0.8
    assert title_score("Account Executive", roles) == 0
    assert title_score("Mechanical Engineer", roles) < 0.55
    assert title_score("Software Development Engineer II", ["Software Engineer"]) >= 0.8
