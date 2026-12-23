"""Single-site image crawler ("deep search"). Obeys robots.txt, one request per second."""
import time
from collections import deque
from urllib.parse import urldefrag, urljoin
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup

from .. import db, net
from ..config import USER_AGENT
from . import index
from .engine import BadImage
from ..i18n import tr

DELAY_S = 1.0
MAX_IMAGES_PER_PAGE = 30
_SKIP_EXT = (".svg", ".gif", ".ico", ".pdf", ".zip", ".mp4")


class CrawlError(ValueError):
    pass


def check_seed(url: str) -> None:
    if index.category(url) == "social":
        raise CrawlError(tr("Social networks are not crawled; use profile search instead"))
    net.public_ip(net.domain_of(url), 443)


def _robots(url: str) -> RobotFileParser:
    rules = RobotFileParser()
    resp = net.get(urljoin(url, "/robots.txt"))
    if resp.status_code >= 500 or resp.status_code in (401, 403):
        rules.disallow_all = True
    else:
        rules.parse(resp.text.splitlines() if resp.status_code == 200 else [])
    return rules


def parse(html: str, url: str) -> tuple[str, list[str], list[str]]:
    """Extracts (title, images, same-domain links) from a page."""
    soup = BeautifulSoup(html, "html.parser")
    metas = [m.get("content") for m in soup.select('meta[property="og:image"]')]
    srcs = metas + [i.get("src") or i.get("data-src") for i in soup.find_all("img")]
    images = [urljoin(url, s) for s in dict.fromkeys(filter(None, srcs))
              if not s.startswith("data:") and not s.lower().split("?")[0].endswith(_SKIP_EXT)]
    hrefs = (urldefrag(urljoin(url, a["href"]))[0] for a in soup.find_all("a", href=True))
    links = [h for h in dict.fromkeys(hrefs) if net.domain_of(h) == net.domain_of(url) and not h.lower().endswith(_SKIP_EXT)]
    return (soup.title.get_text(strip=True) if soup.title else ""), images[:MAX_IMAGES_PER_PAGE], links


def _index_images(images: list[str], page: str, title: str, rules, seen: set[str]) -> int:
    added = 0
    for src in images:
        same_site = net.domain_of(src) == net.domain_of(page)
        if src in seen or (same_site and not rules.can_fetch(USER_AGENT, src)):
            continue
        seen.add(src)
        time.sleep(DELAY_S)
        try:
            resp = net.get(src)
            if resp.status_code == 200 and resp.headers.get("content-type", "").startswith("image/"):
                added += index.add_image(resp.content, src, page, title)["added"]
        except (httpx.HTTPError, BadImage):
            continue  # one broken image must not stop the crawl
    return added


def crawl(url: str, max_pages: int, on_progress=lambda pages, faces: None) -> dict:
    check_seed(url)
    rules = _robots(url)
    queue, seen_pages, seen_images = deque([url]), {url}, set()
    pages = faces = 0
    while queue and pages < max_pages:
        page = queue.popleft()
        if not rules.can_fetch(USER_AGENT, page):
            if page == url:
                raise CrawlError(tr("The site does not allow crawling in robots.txt"))
            continue
        time.sleep(DELAY_S)
        try:
            resp = net.get(page)
        except httpx.HTTPError as exc:
            if page == url:
                raise CrawlError(tr("Could not open the page: {error}", error=exc)) from exc
            continue
        if resp.status_code != 200 or "html" not in resp.headers.get("content-type", ""):
            if page == url:
                raise CrawlError(tr("The page did not return HTML (HTTP {status})", status=resp.status_code))
            continue
        title, images, links = parse(resp.text, page)
        faces += _index_images(images, page, title, rules, seen_images)
        pages += 1
        fresh = [link for link in links if link not in seen_pages]
        seen_pages.update(fresh)
        queue.extend(fresh)
        on_progress(pages, faces)
    return {"pages": pages, "faces": faces}


def run_job(job_id: int) -> None:
    job = db.one("UPDATE crawl_jobs SET status = 'running' WHERE id = %s RETURNING url, max_pages", (job_id,))
    try:
        crawl(job["url"], job["max_pages"],
              lambda p, f: db.rows("UPDATE crawl_jobs SET pages = %s, faces = %s WHERE id = %s", (p, f, job_id)))
        db.rows("UPDATE crawl_jobs SET status = 'done' WHERE id = %s", (job_id,))
    except Exception as exc:  # background job: the user sees the error on the job record
        db.rows("UPDATE crawl_jobs SET status = 'failed', error = %s WHERE id = %s", (str(exc)[:500], job_id))
