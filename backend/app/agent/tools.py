"""Implementations of the tools defined in the ontology. Each returns evidence: (source, title, content, url)."""
import json

from .. import db
from ..faces import search as face_search
from ..faces.routes import start_crawl
from ..social import people, sources
from ..tracking import service
from ..i18n import tr

DEFAULT_NETWORKS = ["bluesky", "mastodon", "hackernews", "news"]
Item = tuple[str, str, str, str | None]


def _text(value) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _notes(errors: dict | list) -> list[Item]:
    """Source errors become evidence too, so the model does not read missing data as "none"."""
    return [("system", tr("Sources that did not respond"), _text(errors), None)] if errors else []


def graph_search(case_id: int, text: str) -> list[Item]:
    like = "%" + text.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_") + "%"
    ents = db.rows("SELECT type, name, props FROM entities WHERE case_id = %s AND name ILIKE %s LIMIT 100", (case_id, like))
    evid = db.rows("SELECT source, title, left(content, 400) AS content, source_url FROM evidence WHERE case_id = %s AND (title ILIKE %s OR content ILIKE %s) ORDER BY id DESC LIMIT 40",
                   (case_id, like, like))
    return [("case", tr("In the case: '{text}'", text=text), _text({"entities": ents, "evidence": evid}), None)]


def social_search(case_id: int, query: str) -> list[Item]:
    posts, errors = sources.search(query, DEFAULT_NETWORKS, limit=25)
    return [(p["network"], f"{p['author']}: {p['text'][:100]}", f"{p['published_at'] or tr('date unknown')} · {p['text'][:1000]}", p["url"]) for p in posts[:40]] + _notes(errors)


def web_search(case_id: int, query: str) -> list[Item]:
    return [("web", r.get("title", ""), sources.clean(r.get("content", "")), r["url"]) for r in sources.searx(query, 15)]


def profile_search(case_id: int, name: str) -> list[Item]:
    found, errors = people.search(name)
    return [(p["network"], f"{p['name']} (@{p['handle']})", p["bio"] or tr("no bio"), p["url"]) for p in found[:40]] + _notes(errors)


def username_scan(case_id: int, username: str) -> list[Item]:
    res = people.scan_username(username)
    summary = tr("Scanned {checked} sites: {found} matches, {unreachable} unreachable. The same name does not mean the same person.",
                 checked=res["checked"], found=len(res["found"]), unreachable=res["unreachable"])
    return [("username", tr("Scan for '{username}'", username=username), summary, None)] + [("username", f"{r['site']} ({r['category']})", f"{username} · {r['site']}", r["url"]) for r in res["found"][:60]]


def tracking_snapshot(case_id: int, military_only: bool) -> list[Item]:
    return [("tracking", tr("Traffic summary"), _text(service.snapshot(military_only)), None)]


def formation_analysis(case_id: int, kind: str) -> list[Item]:
    return [("tracking", tr("Moving together ({kind})", kind=kind), _text(service.formations(kind)[:10]), None)]


def index_site(case_id: int, url: str) -> list[Item]:
    job = start_crawl(case_id, url, 20)
    return [("index", tr("Site crawl #{job} started", job=job), tr("{url} is being crawled in the background; results appear on the Faces screen", url=url), url)]


def run_face_search(case_id: int, search_id: int) -> list[Item]:
    hits = face_search.rerun_local(search_id)
    return [("face", tr("Candidate match {score}%", score=round(h["score"])), f"{h['title']} · {h['domain']} · {tr('identity not verified')}", h["page_url"]) for h in hits[:20]] or \
           [("face", tr("No match in the local index"), f"#{search_id}", None)]


RUN = {"graph_search": graph_search, "social_search": social_search, "web_search": web_search, "profile_search": profile_search, "username_scan": username_scan,
       "tracking_snapshot": tracking_snapshot, "formation_analysis": formation_analysis, "index_site": index_site, "face_search": run_face_search}
