"""Local face index and opt-out list."""
import hashlib

import numpy as np

from .. import db
from ..net import domain_of
from . import engine

OPTOUT_COS = 0.45
_SOCIAL = {"instagram.com", "facebook.com", "x.com", "twitter.com", "tiktok.com", "linkedin.com", "vk.com", "bsky.app",
           "reddit.com", "youtube.com", "github.com", "t.me", "pinterest.com", "threads.net", "mastodon.social"}
_BLOG = ("medium.com", "wordpress", "blogspot", "substack", "blog.")
_NEWS = ("news", "haber", "gazete", "times", "post", "bbc", "cnn", "reuters")


def category(url: str) -> str:
    domain = domain_of(url)
    if any(domain == s or domain.endswith("." + s) for s in _SOCIAL):
        return "social"
    if any(k in domain for k in _BLOG):
        return "blog"
    return "news" if any(k in domain for k in _NEWS) else "web"


def is_opted_out(vec: np.ndarray) -> bool:
    return db.one("SELECT 1 FROM optouts WHERE 1 - (embedding <=> %s) >= %s LIMIT 1", (vec, OPTOUT_COS)) is not None


def add_optout(vec: np.ndarray, note: str) -> int:
    """Adds a person to the list and deletes their indexed faces and old results. Returns the number of faces deleted."""
    db.rows("INSERT INTO optouts (note, embedding) VALUES (%s, %s)", (note, vec))
    db.rows("DELETE FROM face_hits WHERE provider = 'local' AND ref IN (SELECT id::text FROM faces WHERE 1 - (embedding <=> %s) >= %s)",
            (vec, OPTOUT_COS))
    db.rows("""WITH mine AS (UPDATE face_searches SET query_vec = NULL, query_thumb = NULL
                             WHERE query_vec IS NOT NULL AND 1 - (query_vec <=> %s) >= %s RETURNING id)
               DELETE FROM face_hits WHERE search_id IN (SELECT id FROM mine)""", (vec, OPTOUT_COS))
    db.rows("DELETE FROM monitors WHERE face_vec IS NOT NULL AND 1 - (face_vec <=> %s) >= %s", (vec, OPTOUT_COS))
    return len(db.rows("DELETE FROM faces WHERE 1 - (embedding <=> %s) >= %s RETURNING id", (vec, OPTOUT_COS)))


def add_image(data: bytes, image_url: str | None = None, page_url: str | None = None, title: str = "", revive: bool = False) -> dict:
    """Indexes adult faces that are not on the opt-out list. revive: a deleted photo may be added back by hand."""
    sha = hashlib.sha256(data).hexdigest()
    if revive:
        db.rows("DELETE FROM images WHERE sha256 = %s AND deleted", (sha,))
    if db.one("SELECT 1 FROM images WHERE sha256 = %s", (sha,)):
        return {"added": 0, "minors": 0, "duplicate": True}
    faces = engine.detect(data)
    keep = [f for f in faces if not f.minor and f.quality != "poor" and not is_opted_out(f.embedding)]
    if keep:
        url = page_url or image_url or ""
        image = db.one(
            """INSERT INTO images (sha256, image_url, page_url, domain, category, title) VALUES (%s,%s,%s,%s,%s,%s)
               ON CONFLICT (sha256) DO NOTHING RETURNING id""",
            (sha, image_url, page_url, domain_of(url) or "local", category(url) if url else "local", title[:300]))
        if image is None:
            return {"added": 0, "minors": 0, "duplicate": True}
        db.many("INSERT INTO faces (image_id, quality, age, sex, thumb, embedding) VALUES (%s,%s,%s,%s,%s,%s)",
                [(image["id"], f.quality, f.age, f.sex, f.thumb, f.embedding) for f in keep])
        # Also apply opt-outs added between the check and the insert
        db.rows("DELETE FROM faces f USING optouts o WHERE f.image_id = %s AND 1 - (f.embedding <=> o.embedding) >= %s", (image["id"], OPTOUT_COS))
    return {"added": len(keep), "minors": sum(f.minor for f in faces), "duplicate": False}


def nearest(vec: np.ndarray, min_score: float, limit: int = 100, after_id: int = 0) -> list[dict]:
    found = db.rows(
        """WITH near AS MATERIALIZED (
             SELECT id, image_id, thumb, age, sex, quality, 1 - (embedding <=> %(v)s) AS cos
             FROM faces WHERE id > %(after)s ORDER BY embedding <=> %(v)s LIMIT %(n)s)
           SELECT near.*, i.image_url, i.page_url, i.domain, i.category, i.title, i.created_at
           FROM near JOIN images i ON i.id = near.image_id ORDER BY cos DESC""",
        {"v": vec, "after": after_id, "n": limit})
    scored = [{**r, "score": engine.to_score(r["cos"])} for r in found]
    return [r for r in scored if r["score"] >= min_score]
