"""Open social sources. Each one maps a query to a list of posts; nothing logs in to scrape."""
import html
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx
from bs4 import BeautifulSoup
from defusedxml import ElementTree

from .. import db, i18n, net
from ..config import settings
from .query import Query, parse
from ..i18n import tr

WEB_NETWORKS = {"instagram": "instagram.com", "facebook": "facebook.com", "x": "x.com", "tiktok": "tiktok.com",
                "linkedin": "linkedin.com", "reddit": "reddit.com", "youtube": "youtube.com"}
NEWS_EDITION = {"English": {"hl": "en-US", "gl": "US", "ceid": "US:en"}, "Turkish": {"hl": "tr", "gl": "TR", "ceid": "TR:tr"}}
_TAG = re.compile(r"#(\w{2,50})")
_HANDLE = re.compile(r"^@?[A-Za-z0-9_]{4,32}$")


def clean(raw: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(BeautifulSoup(raw or "", "html.parser").get_text(" "))).strip()


def when(raw) -> datetime | None:
    if not raw:
        return None
    try:
        found = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    return found if found.tzinfo else found.replace(tzinfo=timezone.utc)


def post(network: str, url: str, author: str, text: str, published=None, likes=0, shares=0, replies=0) -> dict:
    return {"network": network, "url": url, "author": author or "", "text": text[:4000], "published_at": published,
            "hashtags": sorted({t.replace("İ", "i").casefold() for t in _TAG.findall(text)}), "likes": likes or 0, "shares": shares or 0, "replies": replies or 0}


def bluesky(q: Query, limit: int) -> list[dict]:
    data = net.get_json("https://api.bsky.app/xrpc/app.bsky.feed.searchPosts", params={"q": q.plain, "limit": min(limit, 100), "sort": "latest"})
    return [post("bluesky", f"https://bsky.app/profile/{p['author']['handle']}/post/{p['uri'].rsplit('/', 1)[-1]}", p["author"]["handle"],
                 p["record"].get("text", ""), when(p["record"].get("createdAt")), p.get("likeCount"), p.get("repostCount"), p.get("replyCount"))
            for p in data["posts"] if visible(p["author"])]


def visible(author: dict) -> bool:
    """Leaves out Bluesky accounts that asked not to be shown to logged-out visitors."""
    return not any(label.get("val") == "!no-unauthenticated" for label in author.get("labels") or [])


def mastodon(q: Query, limit: int) -> list[dict]:
    tag = re.sub(r"\W", "", q.first_term)
    if not tag:
        return []
    data = net.get_json(f"https://mastodon.social/api/v1/timelines/tag/{tag}", params={"limit": 40})
    return [post("mastodon", p["url"] or p["uri"], p["account"]["acct"], clean(p["content"]), when(p["created_at"]),
                 p["favourites_count"], p["reblogs_count"], p["replies_count"]) for p in data[:limit]]


def hackernews(q: Query, limit: int) -> list[dict]:
    data = net.get_json("https://hn.algolia.com/api/v1/search_by_date", params={"query": q.plain, "hitsPerPage": min(limit, 100), "tags": "(story,comment)"})
    return [post("hackernews", f"https://news.ycombinator.com/item?id={h['objectID']}", h.get("author"),
                 clean(h.get("title") or h.get("comment_text") or ""), when(h.get("created_at")), h.get("points"), 0, h.get("num_comments"))
            for h in data["hits"]]


def news(q: Query, limit: int) -> list[dict]:
    resp = net.get("https://news.google.com/rss/search", params={"q": q.raw, **NEWS_EDITION[i18n.language()]}).raise_for_status()
    items = ElementTree.fromstring(resp.content).iter("item")
    return [post("news", i.findtext("link"), i.findtext("source") or "", i.findtext("title") or "",
                 parsedate_to_datetime(i.findtext("pubDate")) if i.findtext("pubDate") else None) for i in list(items)[:limit]]


def telegram(channel: str, q: Query, limit: int) -> list[dict]:
    if not _HANDLE.match(channel):
        raise ValueError(tr("Invalid Telegram channel: {channel}", channel=channel))
    name = channel.lstrip("@")
    soup = BeautifulSoup(net.get(f"https://t.me/s/{name}", params={"q": q.plain}).raise_for_status().text, "html.parser")
    found = []
    for msg in soup.select("div.tgme_widget_message[data-post]")[-limit:]:
        text, stamp = msg.select_one(".tgme_widget_message_text"), msg.select_one("time[datetime]")
        if text:
            found.append(post("telegram", f"https://t.me/{msg['data-post']}", name, clean(str(text)), when(stamp and stamp["datetime"])))
    return found


def searx(query: str, limit: int = 30, categories: str = "general") -> list[dict]:
    """Raw SearXNG results. It is an internal service, so this uses httpx directly instead of net.py."""
    resp = httpx.get(f"{settings.searxng_url}/search", params={"q": query, "format": "json", "categories": categories}, timeout=25)
    data = resp.raise_for_status().json()
    if not data["results"] and data.get("unresponsive_engines"):
        raise httpx.TransportError(tr("search engines did not respond: ") + ", ".join(e[0] for e in data["unresponsive_engines"]))
    return data["results"][:limit]


def web(network: str, q: Query, limit: int) -> list[dict]:
    site = WEB_NETWORKS[network]
    hits = searx(f"{q.raw} site:{site}", limit * 2)
    return [post(network, h["url"], h.get("title", ""), clean(f"{h.get('title', '')} — {h.get('content', '')}"), when(h.get("publishedDate")))
            for h in hits if net.domain_of(h["url"]).endswith(site)][:limit]


DIRECT = {"bluesky": bluesky, "mastodon": mastodon, "hackernews": hackernews, "news": news}
NETWORKS = (*DIRECT, "telegram", *WEB_NETWORKS)


def _jobs(q: Query, networks: list[str], channels: list[str], limit: int) -> dict:
    def each(fetch) -> list[dict]:
        return [p for v in q.variants() for p in fetch(v, limit)]

    # Google News understands OR itself; the others get each alternative separately
    jobs = {n: (lambda n=n: news(q, limit) if n == "news" else each(DIRECT[n])) for n in networks if n in DIRECT}
    jobs |= {n: (lambda n=n: web(n, q, limit)) for n in networks if n in WEB_NETWORKS}
    if "telegram" in networks:
        jobs |= {f"telegram:{c}": (lambda c=c: each(lambda v, m: telegram(c, v, m))) for c in channels[:10]}
    return jobs


def search(raw: str, networks: list[str], channels: list[str] = (), limit: int = 50) -> tuple[list[dict], dict[str, str]]:
    """Queries the sources in parallel and stores the results. Returns (posts, source -> error); one failing source does not stop the rest."""
    q = parse(raw)
    jobs = _jobs(q, list(networks), list(channels), limit)
    found, errors = [], {}
    with ThreadPoolExecutor(max(1, len(jobs))) as pool:
        for name, future in {n: pool.submit(j) for n, j in jobs.items()}.items():
            try:
                found += future.result()
            except (httpx.HTTPError, ValueError, KeyError, ElementTree.ParseError) as exc:
                errors[name] = str(exc)[:200]
    # Search engine snippets are truncated, so only exclusions are applied to them
    kept = [p for p in found if p["text"] and p["url"] and
            (not q.excluded(p["text"]) if p["network"] in WEB_NETWORKS or p["network"] == "news" else q.matches(p["text"]))]
    return save(kept), errors


def save(posts: list[dict]) -> list[dict]:
    unique = list({(p["network"], p["url"]): p for p in posts}.values())
    db.many("""INSERT INTO posts (network, url, author, text, hashtags, published_at, likes, shares, replies)
               VALUES (%(network)s, %(url)s, %(author)s, %(text)s, %(hashtags)s, %(published_at)s, %(likes)s, %(shares)s, %(replies)s)
               ON CONFLICT (network, url) DO UPDATE SET likes = excluded.likes, shares = excluded.shares, replies = excluded.replies""", unique)
    return by_urls([p["url"] for p in unique])


def by_urls(urls: list[str]) -> list[dict]:
    return db.rows("SELECT * FROM posts WHERE url = ANY(%s) ORDER BY published_at DESC NULLS LAST, id DESC", (urls,))
