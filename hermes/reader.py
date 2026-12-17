"""Reads job sites in a normal browser window on your PC and sends what it finds to JobDash.

It reads and nothing else: no likes, messages, connection requests or applications. It works at an
unhurried pace, keeps to the daily limit set in the app, and stops a site at the first warning,
sign-in page or CAPTCHA. It makes no attempt to hide from or get around a site's checks.

    python reader.py login           sign in to LinkedIn and X yourself, once
    python reader.py run             run now if the app says something is due (what Hermes calls)
    python reader.py check           see whether the app answers
    python reader.py test <site>     show what one site returns, without sending it
    python reader.py upload <site> <file.json>   send items another tool collected
"""
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote, urljoin, urlsplit

HERE = Path(__file__).resolve().parent
STATE = HERE / "state"
LOCK = STATE / "running.lock"
MAX_DETAILS = 10  # full descriptions opened per site per run

STOP_URL = re.compile(r"/(checkpoint|authwall|uas/login|login|signin|signup|captcha|challenge|i/flow/login|account/access)\b|/cdn-cgi/challenge", re.I)
STOP_TEXT = re.compile(
    r"verify (?:that )?you(?:'|’)?re (?:a )?human|verify you are human|are you a robot|unusual (?:activity|traffic)|complete the security check|"
    r"additional verification required|temporarily (?:restricted|limited|locked)|account (?:has been )?(?:restricted|suspended|locked)|"
    r"access denied|request blocked|you have been blocked|performing security verification|just a moment\.\.\.|too many requests", re.I)
STOP_FRAME = re.compile(r"recaptcha/(?:api2|enterprise)/bframe|hcaptcha\.com/.*challenge|challenges\.cloudflare\.com|arkoselabs|datadome|perimeterx|px-captcha", re.I)


class Stop(Exception):
    """The site doesn't want automated reading right now. Leave it alone until the user decides."""


class Broken(Exception):
    """The page loaded but nothing could be read, so its layout has probably changed."""


# ---------- the app ----------

def config() -> dict:
    path = HERE / "config.json"
    if not path.exists():
        sys.exit("Not connected yet. Create a connection code in JobDash, Settings, Job sources.")
    return json.loads(path.read_text("utf-8-sig"))


def call(method: str, path: str, body=None):
    cfg = config()
    req = urllib.request.Request(
        cfg["url"].rstrip("/") + "/api/hermes" + path, method=method, data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {cfg['token']}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read() or "null")


# ---------- reading a page ----------

def rules() -> dict:
    return {k: v for k, v in json.loads((HERE / "readers.json").read_text("utf-8")).items() if not k.startswith("_")}


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def address(rule: dict, q: dict) -> str:
    remote = q["location"].lower() == "remote"
    template = rule.get("remote_url") if remote and rule.get("remote_url") else rule["url"] + (rule.get("remote_extra", "") if remote else "")
    where = rule.get("remote_location", q["location"]) if remote else q["location"]
    years = q.get("years")
    return template.format(role=quote(q["role"]), location=quote(where), role_slug=slug(q["role"]), location_slug=slug(where), years=2 if years is None else years)


def check(page, response=None):
    """Raises Stop on any sign the site objects. Never tries to get past it."""
    if response is not None and response.status in (401, 403, 407, 429, 451, 999):
        raise Stop(f"The site answered with {response.status}, which means it refused the visit")
    if STOP_URL.search(urlsplit(page.url).path):
        raise Stop("The site asked for a sign-in or a check")
    if any(STOP_FRAME.search(f.url) and f.frame_element().is_visible() for f in page.frames[1:]):
        raise Stop("The site showed a CAPTCHA")
    # Long pages are real content; warnings are short pages or sit at the top.
    body = page.evaluate("() => (document.title + '\\n' + (document.body ? document.body.innerText : '')).slice(0, 1500)")
    if m := STOP_TEXT.search(body):
        raise Stop(f'The site showed a warning: "{m.group(0)}"')


def pause(low=2.5, high=6.0):
    time.sleep(0 if os.environ.get("JOBDASH_TEST") else random.uniform(low, high))


# Runs in the page. Finds cards by selector, or failing that by the shape of the site's job links.
EXTRACT = r"""
([rule, limit]) => {
  const clean = (s) => (s || "").replace(/[ \t ]+/g, " ").replace(/\s*\n\s*/g, "\n").trim();
  const link = new RegExp(rule.link, "i");
  const anchors = (el) => [...(el.matches("a[href]") ? [el] : []), ...el.querySelectorAll("a[href]")].filter((a) => link.test(a.getAttribute("href")));
  let cards = [], how = "selector";
  for (const s of rule.card || []) { cards = [...document.querySelectorAll(s)]; if (cards.length) break; }
  if (!cards.length) {
    how = "links";
    const seen = new Set();
    for (const a of document.querySelectorAll("a[href]")) {
      if (!link.test(a.getAttribute("href")) || clean(a.innerText).length < 4) continue;
      let box = a;  // climb while the box still holds just this one job
      while (box.parentElement && box.parentElement !== document.body && clean(box.parentElement.innerText).length < 1500 &&
             new Set(anchors(box.parentElement).map((x) => x.href.split("?")[0])).size <= 1) box = box.parentElement;
      if (!seen.has(box)) { seen.add(box); cards.push(box); }
    }
  }
  const read = (card, names) => {
    for (const n of names || []) {
      const [sel, attr] = n.split("@");
      const el = card.querySelector(sel);
      const v = el && (attr ? el.getAttribute(attr) : el.innerText);
      if (v && v.trim()) return clean(v);
    }
    return "";
  };
  const out = [];
  for (const card of cards) {
    if (out.length >= limit) break;
    const f = rule.fields || {}, item = {};
    for (const k of Object.keys(f)) item[k] = k === "tags"
      ? f.tags.map((s) => [...card.querySelectorAll(s)].map((e) => clean(e.innerText))).find((x) => x.length) || []
      : read(card, f[k]);
    const a = anchors(card)[0];
    const id = rule.id_attr && (card.getAttribute(rule.id_attr) || "");
    item.url = a ? a.href : id && rule.id_url ? rule.id_url.replace("{id}", id) : "";
    const text = clean(card.innerText);
    if (!item.title && rule.kind !== "post") item.title = clean(a && a.innerText).split("\n")[0] || text.split("\n")[0];
    item.all = text.slice(0, 5000);
    if (item.url && text.length > 15) out.push(item);
  }
  return { items: out, how, cards: cards.length, empty: /no (?:matching )?(?:jobs|results|posts)|0 jobs|did not match|couldn.t find/i.test(document.body.innerText.slice(0, 4000)) };
}
"""


def to_item(raw: dict, rule: dict) -> dict:
    post = rule.get("kind") == "post"
    text = raw.get("text") or raw.get("all", "")
    item = {"url": raw["url"], "kind": "post" if post else "job", "description": text if post else "\n".join(dict.fromkeys([text, raw.get("all", "")])), "partial": not post,
            "title": raw.get("title", "").split("\n")[0][:300]}
    for k in ("company", "location", "salary_text", "experience_text", "poster_name"):
        if raw.get(k):
            item[k] = raw[k].split("\n")[0][:200]
    if raw.get("tags"):
        item["tags"] = raw["tags"][:15]
    if raw.get("poster_url"):
        item["poster_url"] = urljoin(raw["url"], raw["poster_url"]).split("?")[0]
    if re.match(r"\d{4}-\d\d-\d\d", raw.get("posted", "")):
        item["posted_at"] = raw["posted"]
    return item


def read_site(page, name: str, rule: dict, queries: list[dict], limit: int) -> list[dict]:
    if rule.get("login"):
        page.goto(rule["login"], wait_until="domcontentloaded", timeout=45000)
        pause()
        check(page)
        try:
            page.wait_for_selector(", ".join(rule["signed_in"]), timeout=15000, state="attached")
        except Exception:
            raise Stop("Not signed in. Run: hermes\\signin.cmd") from None
    found: dict[str, dict] = {}
    read_anything = said_empty = False
    for n, q in enumerate(queries):
        if len(found) >= limit:
            break
        if n:
            pause(5, 12)
        response = page.goto(address(rule, q), wait_until="domcontentloaded", timeout=45000)
        pause()
        check(page, response)
        share = limit if n == len(queries) - 1 else max(1, -(-limit // len(queries)))  # spread the limit over the searches
        target, result = min(limit, len(found) + share), {"items": []}
        for _ in range(4):
            result = page.evaluate(EXTRACT, [rule, limit * 2])
            if len(result["items"]) >= share or (result.get("empty") and not result["items"]):
                break
            page.mouse.wheel(0, 1600)
            pause(1.5, 3)
            check(page)
        read_anything |= bool(result["items"])
        said_empty |= bool(result.get("empty"))
        for raw in result["items"]:
            if len(found) >= target:
                break
            found.setdefault(raw["url"].split("?")[0] if "jk=" not in raw["url"] else raw["url"], to_item(raw, rule))
    if not read_anything and not said_empty:
        raise Broken("The page opened but no jobs could be read. Its layout has probably changed. Run /fix-reader in Claude Code")
    items = list(found.values())
    for item in items[:MAX_DETAILS] if rule.get("detail") else []:
        pause(3, 7)
        response = page.goto(item["url"], wait_until="domcontentloaded", timeout=45000)
        check(page, response)
        text = page.evaluate("(sels) => { for (const s of sels) { const e = document.querySelector(s); if (e && e.innerText.trim()) return e.innerText.trim(); } return ''; }", rule["detail"])
        if len(text) > 200:
            item["description"], item["partial"] = text[:20000], False
    return items


# ---------- running ----------

def browser(play):
    """A separate profile, so nothing from your everyday browser is ever visible to this."""
    return play.chromium.launch_persistent_context(str(STATE / "profile"), headless=bool(os.environ.get("JOBDASH_TEST")), viewport={"width": 1280, "height": 850})


def lock() -> bool:
    STATE.mkdir(exist_ok=True)
    if LOCK.exists() and time.time() - LOCK.stat().st_mtime > 7200:
        LOCK.unlink(missing_ok=True)  # left behind by a crash or a shutdown
    try:
        os.close(os.open(LOCK, os.O_CREAT | os.O_EXCL))
        return True
    except FileExistsError:
        return False


def run():
    from playwright.sync_api import sync_playwright

    if not lock():
        return
    try:
        try:
            plan = call("GET", "/plan")
        except urllib.error.HTTPError as e:
            if e.code == 401:
                sys.exit("JobDash refused the connection code. Create a new one in Settings and run setup again.")
            raise
        except (urllib.error.URLError, OSError):
            return  # the app isn't running; try again at the next check
        if not plan["due"] or not plan["queries"]:
            return  # printing nothing keeps Hermes quiet
        every, lines = rules(), []
        with sync_playwright() as play:
            context = browser(play)
            for name in plan["due"]:
                if name not in every:
                    continue
                page = context.new_page()
                try:
                    items = read_site(page, name, every[name], plan["queries"], plan["limit"])
                    result = call("POST", f"/jobs/{name}", {"items": items})
                    lines.append(f"{name}: {len(items)} read, {result['added']} new")
                except Stop as e:
                    call("POST", f"/report/{name}", {"status": "stopped", "message": str(e)})
                    lines.append(f"{name}: stopped. {e}")
                except Exception as e:
                    message = str(e) if isinstance(e, Broken) else f"{type(e).__name__}: {str(e).splitlines()[0] if str(e) else ''}"
                    call("POST", f"/report/{name}", {"status": "error", "message": message[:400]})
                    lines.append(f"{name}: failed. {message[:200]}")
                finally:
                    page.close()
                pause(4, 10)
            context.close()
        print("JobDash daily read\n" + "\n".join(lines))
    finally:
        LOCK.unlink(missing_ok=True)


def login():
    from playwright.sync_api import sync_playwright

    if not lock():
        sys.exit("The reader is running. Try again in a few minutes.")
    try:
        with sync_playwright() as play:
            context = browser(play)
            for rule in rules().values():
                if rule.get("login"):
                    page = context.new_page()
                    page.goto(rule["login"], wait_until="domcontentloaded", timeout=60000)
            print("\nSign in to LinkedIn and X in the window that opened.\nUse your email and password: Google and Apple sign-in don't work in this window.")
            input("Press Enter here when both show your home page... ")
            for name, rule in rules().items():
                if rule.get("login"):
                    page = context.new_page()
                    page.goto(rule["login"], wait_until="domcontentloaded", timeout=60000)
                    page.wait_for_timeout(4000)
                    ok = any(page.query_selector(s) for s in rule["signed_in"])
                    print(f"  {name}: {'signed in' if ok else 'NOT signed in'}")
            context.close()
    finally:
        LOCK.unlink(missing_ok=True)


def test(name: str):
    from playwright.sync_api import sync_playwright

    rule = rules().get(name) or sys.exit(f"Unknown site. Choose from: {', '.join(rules())}")
    plan = json.loads(os.environ["JOBDASH_PLAN"]) if os.environ.get("JOBDASH_PLAN") else None
    queries = plan or [{"role": "Software Engineer", "location": "Bengaluru", "years": 3}]
    with sync_playwright() as play:
        context = browser(play)
        page = context.new_page()
        try:
            items = read_site(page, name, rule, queries[:1], 3)
            print(json.dumps(items, indent=2, ensure_ascii=False))
        except (Stop, Broken) as e:
            STATE.mkdir(exist_ok=True)
            (STATE / f"{name}.html").write_text(page.content(), "utf-8")
            print(f"{type(e).__name__}: {e}\nThe page was saved to {STATE / f'{name}.html'}")
        context.close()


def check_connection():
    try:
        call("GET", "/ping")
        print("JobDash answered. The connection works.")
    except urllib.error.HTTPError as e:
        sys.exit("JobDash refused the code. Create a new one in Settings." if e.code == 401 else f"JobDash answered with error {e.code}")
    except OSError as e:
        sys.exit(f"Could not reach JobDash: {e}")


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    command, rest = (sys.argv[1] if len(sys.argv) > 1 else "run"), sys.argv[2:]
    if command == "run":
        run()
    elif command == "login":
        login()
    elif command == "check":
        check_connection()
    elif command == "test" and rest:
        test(rest[0])
    elif command == "upload" and len(rest) == 2:
        items = json.loads(Path(rest[1]).read_text("utf-8-sig"))
        print(call("POST", f"/jobs/{rest[0]}", {"items": items[:60]}))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
