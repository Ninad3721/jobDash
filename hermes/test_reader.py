"""Checks the reader against sample pages on this PC. No real job site is opened.

Run with: uv run --no-project --with-requirements hermes/requirements.txt --with pytest pytest hermes
"""
import http.server
import os
import threading

import pytest

os.environ["JOBDASH_TEST"] = "1"
import reader  # noqa: E402

FILL = "<p>" + "Real page content about engineering work. " * 60 + "</p>"
LINKEDIN = "<ul class='jobs-search__results-list'>" + "".join(
    f"<li><div class='base-search-card'><a href='/jobs/view/dev-{i}00000{i}?trk=1'>.</a><h3 class='base-search-card__title'>React Developer {i}</h3>"
    f"<h4 class='base-search-card__subtitle'>Acme {i}</h4><span class='job-search-card__location'>Bengaluru</span><time datetime='2026-12-17'>today</time></div></li>"
    for i in range(1, 9)) + "</ul>"
CHANGED = "<main>" + "".join(
    f"<section class='z{i}'><div><a href='/jobs/view/{i}'>Backend Engineer {i}</a><p>Company {i}</p><p>Pune</p></div></section>" for i in range(1, 5)) + "</main>"
TWEETS = "<a data-testid='AppTabBar_Home_Link' href='/home'>Home</a>" + "".join(
    f"<article data-testid='tweet'><div data-testid='User-Name'><a href='/ravi{i}'><span>Ravi {i}</span></a></div>"
    f"<a href='/ravi{i}/status/10{i}'><time datetime='2026-12-17T10:00:00Z'>1h</time></a>"
    f"<div data-testid='tweetText'>We're hiring a React developer in Pune, apply now {i}</div></article>" for i in range(1, 5))
PAGES = {
    "/linkedin": LINKEDIN, "/changed": CHANGED, "/tweets": TWEETS, "/blank": FILL,
    "/none": "<h1>0 jobs found for your search</h1>" + FILL, "/human": "<h1>Verify you are human</h1>", "/login": "<form>Sign in</form>",
    "/blog": "<h1>Jobs</h1>" + FILL + "<p>Our CAPTCHA team studies unusual traffic</p>" + LINKEDIN,
}


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/wall":
            self.send_response(302)
            self.send_header("Location", "/login")
            self.end_headers()
            return
        body = PAGES.get(path)
        if not body and path.startswith("/jobs/view/"):
            body = f"<div class='description__text'>{'Full description here. ' * 20}</div>"
        self.send_response(200 if body else 429)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write((body or "").encode())

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def page():
    from playwright.sync_api import sync_playwright

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page()
        pg.base = f"http://127.0.0.1:{server.server_port}"
        yield pg
        browser.close()
    server.shutdown()


def go(page, path, site="linkedin_jobs", limit=5, queries=1, **change):
    rule = {**reader.rules()[site], "url": page.base + path + "?q={role}", "remote_extra": "", **change}
    return reader.read_site(page, site, rule, [{"role": f"Dev {i}", "location": "Pune", "years": 3} for i in range(queries)], limit)


def test_reads_cards_with_full_text_and_keeps_to_the_limit(page):
    items = go(page, "/linkedin", limit=3)
    assert len(items) == 3
    assert items[0]["title"] == "React Developer 1" and items[0]["company"] == "Acme 1" and items[0]["posted_at"] == "2026-12-17"
    assert items[0]["description"].startswith("Full description") and items[0]["partial"] is False


def test_limit_holds_across_searches(page):
    assert len(go(page, "/linkedin", limit=5, queries=3, detail=[])) == 5


def test_still_works_when_class_names_change(page):
    items = go(page, "/changed", detail=[])
    assert [i["title"] for i in items] == [f"Backend Engineer {n}" for n in range(1, 5)]
    assert "Company 1" in items[0]["description"]


def test_posts(page):
    items = go(page, "/tweets", "x", login=page.base + "/tweets")
    assert items[0]["kind"] == "post" and items[0]["poster_name"] == "Ravi 1"
    assert items[0]["url"].endswith("/ravi1/status/101") and items[0]["poster_url"].endswith("/ravi1")


@pytest.mark.parametrize("path,word", [("/human", "warning"), ("/wall", "sign-in"), ("/refused", "429")])
def test_stops_when_the_site_objects(page, path, word):
    with pytest.raises(reader.Stop, match=word):
        go(page, path)


def test_not_signed_in_is_a_stop(page):
    with pytest.raises(reader.Stop, match="Not signed in"):
        go(page, "/tweets", "x", login=page.base + "/blank", signed_in=["#never"])


def test_unreadable_page_is_reported_but_no_results_is_fine(page):
    with pytest.raises(reader.Broken):
        go(page, "/blank")
    assert go(page, "/none") == []


def test_ordinary_text_about_captchas_is_not_a_warning(page):
    assert len(go(page, "/blog", detail=[])) == 5


def test_every_address_fills_in():
    for name, rule in reader.rules().items():
        for where in ("Bengaluru", "Remote"):
            url = reader.address(rule, {"role": "Full Stack Developer", "location": where, "years": 0})
            assert url.startswith("https://") and "{" not in url and " " not in url, name
