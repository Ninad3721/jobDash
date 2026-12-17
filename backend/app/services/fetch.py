"""Fetches a link the user shared, without letting it reach private networks."""
import ipaddress
import json
import re
import socket
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup

from .extract import line, to_text

MAX_BYTES = 3_000_000
# These are read by you or by Hermes on your PC, never by the server.
NO_FETCH = re.compile(r"(^|\.)(linkedin\.com|lnkd\.in|x\.com|twitter\.com|t\.co|naukri\.com|indeed\.\w+(\.\w+)?|foundit\.in|instahyre\.com|wellfound\.com|facebook\.com|instagram\.com)$", re.I)


class Unsafe(ValueError):
    pass


def _address(host: str, port: int) -> str:
    """One public address for the host. Refuses if any answer is private."""
    try:
        found = {i[4][0] for i in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}
    except (OSError, UnicodeError) as e:
        raise Unsafe("That address could not be found") from e
    ips = [ipaddress.ip_address(a.split("%")[0]) for a in found]
    if not ips or any(not ip.is_global or ip.is_multicast for ip in ips):
        raise Unsafe("That address is not a public website")
    return str(min(ips, key=lambda ip: ip.version))


def get(url: str) -> str:
    for _ in range(5):
        p = urlsplit(url)
        if p.scheme not in ("http", "https") or not p.hostname or p.port not in (None, 80, 443):
            raise Unsafe("Only normal http and https links can be opened")
        port = p.port or (443 if p.scheme == "https" else 80)
        ip = _address(p.hostname, port)
        # Connect to the address that was checked, so a second DNS answer can't redirect us inside.
        target = f"{p.scheme}://{f'[{ip}]' if ':' in ip else ip}:{port}{p.path or '/'}{'?' + p.query if p.query else ''}"
        headers = {"Host": p.netloc.split("@")[-1], "User-Agent": "Mozilla/5.0 (compatible; PersonalJobSaver/1.0)", "Accept": "text/html"}
        with httpx.Client(timeout=12, trust_env=False) as c, \
                c.stream("GET", target, headers=headers, extensions={"sni_hostname": p.hostname}) as r:
            if r.is_redirect:
                url = urljoin(url, r.headers.get("location", ""))
                continue
            r.raise_for_status()
            if "html" not in r.headers.get("content-type", ""):
                raise Unsafe("That link is not a web page")
            data = b""
            for chunk in r.iter_bytes():
                data += chunk
                if len(data) > MAX_BYTES:
                    break
            return data.decode(r.encoding or "utf-8", "replace")
    raise Unsafe("Too many redirects")


def _postings(node):
    if isinstance(node, list):
        for n in node:
            yield from _postings(n)
    elif isinstance(node, dict):
        kind = node.get("@type")
        if kind == "JobPosting" or (isinstance(kind, list) and "JobPosting" in kind):
            yield node
        yield from _postings(node.get("@graph", []))


def read_job(url: str) -> dict:
    """Job fields from a page, using its structured data when it has any."""
    if NO_FETCH.search(urlsplit(url).hostname or ""):
        return {}
    soup = BeautifulSoup(get(url), "lxml")
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            job = next(_postings(json.loads(tag.string or "")), None)
        except ValueError:
            continue
        if job:
            org, places = job.get("hiringOrganization") or {}, job.get("jobLocation") or []
            names = []
            for pl in places if isinstance(places, list) else [places]:
                a = pl.get("address") if isinstance(pl, dict) else None
                if isinstance(a, dict):
                    names.append(", ".join(str(a[k]) for k in ("addressLocality", "addressRegion", "addressCountry") if isinstance(a.get(k), str)))
            return {"title": line(str(job.get("title") or "")), "company": line(org.get("name") or "" if isinstance(org, dict) else str(org)),
                    "location": line("; ".join(names)), "description": to_text(str(job.get("description") or "")),
                    "work_mode": "remote" if job.get("jobLocationType") == "TELECOMMUTE" else ""}
    heading = soup.find("h1")
    title = line((heading or soup.title).get_text() if (heading or soup.title) else "")
    for tag in soup(["nav", "header", "footer", "aside", "form", "script", "style"]):
        tag.decompose()
    return {"title": title, "description": to_text(str(soup.find("main") or soup.body or ""), 12000)}
