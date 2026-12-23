from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import audit, db, net
from ..agent import llm
from ..cases.common import require_case
from ..exports import csv_response
from ..faces import index
from ..ontology import store
from . import analytics, monitor, people, sources
from ..i18n import tr

router = APIRouter(prefix="/api")
Network = Literal[sources.NETWORKS]


class Search(BaseModel):
    query: str = Field(min_length=1, max_length=300)
    networks: list[Network] = Field(min_length=1)
    channels: list[str] = Field([], max_length=10)
    sentiment: bool = True


@router.get("/social/networks")
def networks():
    return {"direct": [*sources.DIRECT, "telegram"], "via_search": list(sources.WEB_NETWORKS)}


@router.post("/social/search")
def search(body: Search):
    audit.log("social_search", query=body.query, networks=body.networks)
    posts, errors = sources.search(body.query, body.networks, body.channels)
    if body.sentiment and posts:
        try:
            posts = analytics.label(posts)
        except llm.LLMError as exc:
            errors = {**errors, "sentiment": str(exc)}
    return {"posts": posts, "stats": analytics.summarize(posts), "errors": errors}


class Ids(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=2000)


@router.post("/social/csv")
def export(body: Ids):
    cols = ["published_at", "network", "author", "text", "sentiment", "likes", "shares", "replies", "url"]
    return csv_response("social-search.csv", cols, db.rows("SELECT * FROM posts WHERE id = ANY(%s) ORDER BY published_at DESC", (body.ids,)))


@router.get("/social/trends")
def trends():
    return [{"tag": t["name"], "url": t["url"], "uses": sum(int(h["uses"]) for h in t["history"][:2])}
            for t in net.get_json("https://mastodon.social/api/v1/trends/tags", params={"limit": 20})]


class Pin(BaseModel):
    case_id: int
    post_id: int


@router.post("/social/pin")
def pin(body: Pin):
    require_case(body.case_id)
    p = db.one("SELECT * FROM posts WHERE id = %s", (body.post_id,))
    if not p:
        raise HTTPException(404, tr("Post not found"))
    evidence = store.add_evidence(body.case_id, p["network"], f"{p['author']}: {p['text'][:100]}", p["text"], p["url"])
    doc = store.add_entity(body.case_id, "Document", p["url"], {"title": p["text"][:120], "network": p["network"]})
    if p["author"]:
        account = store.add_entity(body.case_id, "Account", f"{p['network']}:{p['author']}")
        store.add_relation(body.case_id, "published", account, doc, evidence)
    return {"evidence_id": evidence}


class Name(BaseModel):
    name: str = Field(min_length=2, max_length=100)


@router.post("/people/search")
def people_search(body: Name):
    audit.log("profile_search", name=body.name)
    found, errors = people.search(body.name)
    return {"profiles": found, "errors": errors}


class Username(BaseModel):
    username: str = Field(pattern=people.USERNAME.pattern)


@router.post("/people/username")
def username(body: Username):
    audit.log("username_scan", username=body.username)
    return people.scan_username(body.username)


class NewMonitor(BaseModel):
    case_id: int
    kind: Literal["keyword", "face"]
    name: str = Field(min_length=1, max_length=100)
    query: str = Field("", max_length=300)
    networks: list[Network] = []
    search_id: int | None = None
    seed_url: str | None = Field(None, max_length=2000, pattern=r"^https?://")
    interval_min: int = Field(60, ge=15, le=10080)


@router.post("/monitors")
def create(body: NewMonitor):
    require_case(body.case_id)
    vec = basis = None
    if body.kind == "face":
        found = db.one("SELECT query_vec, basis FROM face_searches WHERE id = %s AND case_id = %s", (body.search_id, body.case_id))
        if not found or found["query_vec"] is None:
            raise HTTPException(400, tr("A valid face search (under 48 hours old) is required"))
        if found["basis"] not in ("self", "consent"):
            raise HTTPException(403, tr("Face alerts can only be set for yourself or people who gave consent"))
        if index.is_opted_out(found["query_vec"]):
            raise HTTPException(403, tr("This person is on the opt-out list"))
        vec, basis = found["query_vec"], found["basis"]
        if body.seed_url:
            from ..faces import crawler
            crawler.check_seed(body.seed_url)
    elif not body.networks:
        raise HTTPException(400, tr("Choose at least one network"))
    else:
        sources.parse(body.query)
    row = db.one("""INSERT INTO monitors (case_id, kind, name, query, networks, face_vec, basis, seed_url, interval_min)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                 (body.case_id, body.kind, body.name, body.query, list(body.networks), vec, basis, body.seed_url, body.interval_min))
    audit.log("monitor_create", monitor_id=row["id"], kind=body.kind, name=body.name)
    return row


@router.get("/monitors")
def list_monitors():
    return db.rows("""SELECT m.id, m.case_id, m.kind, m.name, m.query, m.networks, m.basis, m.seed_url, m.interval_min, m.active,
                      m.last_run, m.last_error, count(a.id) FILTER (WHERE NOT a.read) AS unread
                      FROM monitors m LEFT JOIN alerts a ON a.monitor_id = m.id GROUP BY m.id ORDER BY m.id DESC""")


@router.post("/monitors/{monitor_id}/run")
def run_now(monitor_id: int):
    found = db.one("SELECT * FROM monitors WHERE id = %s", (monitor_id,))
    if not found:
        raise HTTPException(404, tr("Monitor not found"))
    return {"new": monitor.run(found)}


@router.delete("/monitors/{monitor_id}")
def delete(monitor_id: int):
    db.rows("DELETE FROM monitors WHERE id = %s", (monitor_id,))
    audit.log("monitor_delete", monitor_id=monitor_id)
    return {"ok": True}


@router.get("/alerts")
def alerts():
    return db.rows("""SELECT a.id, a.title, a.url, a.read, a.created_at, m.name AS monitor, m.kind FROM alerts a
                      JOIN monitors m ON m.id = a.monitor_id ORDER BY a.read, a.id DESC LIMIT 200""")


@router.post("/alerts/read")
def mark_read():
    db.rows("UPDATE alerts SET read = true WHERE NOT read")
    return {"ok": True}
