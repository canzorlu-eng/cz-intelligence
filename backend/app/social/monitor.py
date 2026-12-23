"""Saved monitors: keyword alerts, and face alerts (self or with consent only)."""
import logging

from .. import db
from ..faces import crawler, index
from . import sources
from ..i18n import tr

log = logging.getLogger(__name__)
FACE_MIN_SCORE = 75
RECRAWL_PAGES = 20


def _keyword_alerts(m: dict) -> list[tuple]:
    posts, errors = sources.search(m["query"], m["networks"])
    if errors and not posts:
        raise RuntimeError("; ".join(f"{k}: {v}" for k, v in errors.items()))
    return [(m["id"], p["url"], f"{p['network']} · {p['author']}: {p['text'][:140]}", p["url"]) for p in posts]


def _face_alerts(m: dict) -> list[tuple]:
    if m["seed_url"]:
        crawler.crawl(m["seed_url"], RECRAWL_PAGES)
    return [(m["id"], f"face:{h['id']}", tr("Face match {score}% · {domain}", score=round(h["score"]), domain=h["domain"]), h["page_url"])
            for h in index.nearest(m["face_vec"], FACE_MIN_SCORE)]


def run(m: dict) -> int:
    """Runs a monitor. Whatever the first run finds is the baseline and is stored as read."""
    first = not m["baselined"]
    before = db.one("SELECT count(*) AS n FROM alerts WHERE monitor_id = %s", (m["id"],))["n"]
    error = None
    try:
        found = _keyword_alerts(m) if m["kind"] == "keyword" else _face_alerts(m)
        db.many("INSERT INTO alerts (monitor_id, ref, title, url, read) VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                [(*f, first) for f in found])
    except Exception as exc:  # the monitor loop must survive; the UI shows the error
        log.warning("monitor %s failed: %s", m["id"], exc)
        error = str(exc)[:300]
    # last_run is set even on error: wait for the interval instead of hammering the source
    db.rows("UPDATE monitors SET last_run = now(), last_error = %s, baselined = baselined OR %s WHERE id = %s", (error, error is None, m["id"]))
    return db.one("SELECT count(*) AS n FROM alerts WHERE monitor_id = %s", (m["id"],))["n"] - before


def run_due() -> None:
    for m in db.rows("""SELECT * FROM monitors WHERE active AND
                        (last_run IS NULL OR last_run < now() - make_interval(mins => interval_min))"""):
        run(m)
