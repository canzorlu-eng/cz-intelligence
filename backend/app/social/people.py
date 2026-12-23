"""Profile search by name and username scan (WhatsMyName list)."""
import re
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from urllib.parse import quote

import httpx

from .. import net
from .sources import WEB_NETWORKS, searx, visible
from ..i18n import tr

WMN = "https://raw.githubusercontent.com/WebBreacher/WhatsMyName/main/wmn-data.json"
# Categories that could reveal special-category data (GDPR art. 9, KVKK art. 6) are not scanned
EXCLUDED = {"xx NSFW xx", "dating", "health", "political", "archived"}
USERNAME = re.compile(r"^[A-Za-z0-9._-]{2,40}$")


def _profile(network: str, handle: str, name: str, url: str, avatar: str | None, bio: str = "") -> dict:
    return {"network": network, "handle": handle, "name": name or handle, "url": url, "avatar": avatar or None, "bio": (bio or "")[:300]}


def _bluesky(name: str) -> list[dict]:
    data = net.get_json("https://public.api.bsky.app/xrpc/app.bsky.actor.searchActors", params={"q": name, "limit": 25})
    return [_profile("bluesky", a["handle"], a.get("displayName"), f"https://bsky.app/profile/{a['handle']}", a.get("avatar"), a.get("description"))
            for a in data["actors"] if visible(a)]


def _mastodon(name: str) -> list[dict]:
    data = net.get_json("https://mastodon.social/api/v2/search", params={"q": name, "type": "accounts", "limit": 20})
    return [_profile("mastodon", a["acct"], a["display_name"], a["url"], a["avatar"], re.sub(r"<[^>]+>", " ", a["note"])) for a in data["accounts"]]


def _github(name: str) -> list[dict]:
    data = net.get_json("https://api.github.com/search/users", params={"q": f"{name} in:name,login", "per_page": 20})
    return [_profile("github", u["login"], u["login"], u["html_url"], u["avatar_url"]) for u in data["items"]]


def _web(name: str) -> list[dict]:
    """Networks behind a login: only the title and thumbnail shown by the search engine are used."""
    sites = {site: net_name for net_name, site in WEB_NETWORKS.items() if net_name not in ("reddit", "youtube")}
    hits = searx(f'"{name}" (' + " OR ".join(f"site:{s}" for s in sites) + ")", 40)
    found = []
    for h in hits:
        network = next((n for s, n in sites.items() if net.domain_of(h["url"]).endswith(s)), None)
        if network:
            thumb = h.get("thumbnail") or h.get("img_src") or ""
            found.append(_profile(network, h["url"].rstrip("/").rsplit("/", 1)[-1], h.get("title", ""), h["url"],
                                  thumb if thumb.startswith("http") else None, h.get("content", "")))
    return found


def search(name: str) -> tuple[list[dict], list[str]]:
    found, errors = [], []
    jobs = {"bluesky": _bluesky, "mastodon": _mastodon, "github": _github, "web": _web}
    with ThreadPoolExecutor(len(jobs)) as pool:
        for key, future in {k: pool.submit(f, name) for k, f in jobs.items()}.items():
            try:
                found += future.result()
            except (httpx.HTTPError, ValueError, KeyError) as exc:
                errors.append(f"{key}: {str(exc)[:150]}")
    return list({p["url"]: p for p in found}.values()), errors


@lru_cache(maxsize=1)
def wmn_sites() -> tuple[dict, ...]:
    return tuple(s for s in net.get_json(WMN)["sites"] if s["cat"] not in EXCLUDED and s.get("valid", True))


def _fill(template: str, username: str) -> str:
    return template.replace("{account}", quote(username))


def _check(site: dict, username: str) -> dict | None:
    """Returns the account if found. A connection error gives {'error': True} so it is not mistaken for "not found"."""
    if any(c in username for c in site.get("strip_bad_char", "")):
        return None
    body = site.get("post_body")
    try:
        resp = net.request("POST" if body else "GET", _fill(site["uri_check"], username), timeout=10, max_bytes=3 * 1024 * 1024,
                           headers=site.get("headers") or {}, content=_fill(body, username) if body else None)
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        return {"error": True}
    if resp.status_code != site["e_code"] or site["e_string"] not in resp.text:
        return None
    if site.get("m_string") and site["m_string"] in resp.text:
        return None
    return {"site": site["name"], "category": site["cat"], "url": _fill(site.get("uri_pretty") or site["uri_check"], username)}


def scan_username(username: str) -> dict:
    if not USERNAME.match(username):
        raise ValueError(tr("A username is 2-40 characters: letters, digits, dot, dash and underscore"))
    sites = wmn_sites()
    with ThreadPoolExecutor(40) as pool:
        results = [r for r in pool.map(lambda s: _check(s, username), sites) if r]
    found = sorted((r for r in results if "site" in r), key=lambda r: r["site"].casefold())
    return {"username": username, "checked": len(sites), "unreachable": len(results) - len(found), "found": found}
