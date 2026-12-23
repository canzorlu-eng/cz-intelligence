"""Face search: gates, providers, EagleEye-style profile matching, retention."""
import logging
from concurrent.futures import ThreadPoolExecutor

import httpx
import numpy as np

from .. import audit, db, net
from ..social import people
from . import engine, index, providers
from ..i18n import tr

log = logging.getLogger(__name__)
BASES = ("self", "consent", "public_figure", "legal")
RETENTION_HOURS = 48
MAX_PROFILES = 40


class SearchRefused(ValueError):
    pass


def pick_faces(images: list[bytes], face_index: int) -> list[engine.Face]:
    """Picks one face per photo. face_index only applies to the first photo."""
    chosen = []
    for n, data in enumerate(images):
        faces = engine.detect(data)
        want = face_index if n == 0 else 0
        if want >= len(faces):
            raise SearchRefused(tr("No face found in photo {n}", n=n + 1))
        chosen.append(faces[want])
    if any(f.minor for f in chosen):
        raise SearchRefused(tr("Faces that look young enough to be under age are not searched (estimated age under 21)"))
    first = chosen[0].embedding
    if any(float(first @ f.embedding) < 0.25 for f in chosen[1:]):
        raise SearchRefused(tr("The photos seem to show different people"))
    if index.is_opted_out(engine.mean_vector(chosen)):
        raise SearchRefused(tr("This person is on the opt-out list"))
    return chosen


def _save_hits(search_id: int, hits: list[dict]) -> None:
    db.many("""INSERT INTO face_hits (search_id, provider, ref, score, page_url, image_url, domain, category, title, thumb, meta)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (search_id, provider, ref) DO UPDATE SET score = excluded.score""",
            [(search_id, h["provider"], h["ref"], h["score"], h["page_url"], h["image_url"], h["domain"], h["category"],
              h["title"], h["thumb"], db.js(h["meta"])) for h in hits])


def local_hits(vec: np.ndarray, min_score: float) -> list[dict]:
    return [{"provider": "local", "ref": str(r["id"]), "score": r["score"], "page_url": r["page_url"], "image_url": r["image_url"],
             "domain": r["domain"], "category": r["category"], "title": r["title"], "thumb": r["thumb"],
             "meta": {"age": r["age"], "sex": r["sex"], "quality": r["quality"]}} for r in index.nearest(vec, min_score)]


def _match_profile(profile: dict, vec: np.ndarray, min_score: float) -> dict | None:
    try:
        faces = engine.detect(net.get(profile["avatar"]).content)
    except (httpx.HTTPError, engine.BadImage):
        return None
    adults = [f for f in faces if not f.minor and not index.is_opted_out(f.embedding)]
    if not adults:
        return None
    best = max(adults, key=lambda f: float(vec @ f.embedding))
    score = engine.to_score(float(vec @ best.embedding))
    if score < min_score:
        return None
    return {"provider": "profiles", "ref": profile["url"], "score": score, "page_url": profile["url"], "image_url": profile["avatar"],
            "domain": net.domain_of(profile["url"]), "category": "social", "title": profile["name"], "thumb": best.thumb,
            "meta": {"network": profile["network"], "handle": profile["handle"]}}


def profile_hits(name: str, vec: np.ndarray, min_score: float) -> tuple[list[dict], list[str]]:
    """EagleEye flow: name -> candidate profiles -> compare each profile photo with the reference face."""
    found, warnings = people.search(name)
    with_avatar = [p for p in found if p["avatar"]][:MAX_PROFILES]
    with ThreadPoolExecutor(8) as pool:
        hits = [h for h in pool.map(lambda p: _match_profile(p, vec, min_score), with_avatar) if h]
    return hits, warnings + [tr("Compared the photos of {n} out of {total} candidate profiles", n=len(with_avatar), total=len(found))]


def run(case_id: int, images: list[bytes], basis: str, basis_note: str, wanted: list[str], *, face_index: int = 0,
        min_score: float = 50, name: str = "", s4f_source: str = "vk_wall") -> int:
    chosen = pick_faces(images, face_index)
    vec = engine.mean_vector(chosen)
    warnings = [tr("The photo quality is low, results may be misleading")] if all(f.quality == "poor" for f in chosen) else []
    search_id = db.one(
        "INSERT INTO face_searches (case_id, basis, basis_note, providers, query_vec, query_thumb) VALUES (%s,%s,%s,%s,%s,%s) RETURNING id",
        (case_id, basis, basis_note, wanted, vec, chosen[0].thumb))["id"]
    audit.log("face_search", search_id=search_id, case_id=case_id, basis=basis, note=basis_note, providers=wanted, name=name)
    if "local" in wanted:
        _save_hits(search_id, local_hits(vec, min_score))
    if "profiles" in wanted:
        hits, notes = profile_hits(name, vec, min_score)
        _save_hits(search_id, hits)
        warnings += notes
    # External services get only the crop of the chosen face, not the whole photo
    crops = [f.thumb for f in chosen]
    external = {"facecheck": lambda: providers.facecheck(crops), "search4faces": lambda: providers.search4faces(crops[0], s4f_source)}
    for key in (k for k in external if k in wanted):
        try:
            _save_hits(search_id, [h for h in external[key]() if h["score"] >= min_score])
        except (providers.ProviderError, httpx.HTTPError, ValueError, KeyError) as exc:
            log.warning("%s failed: %s", key, exc)
            warnings.append(f"{key}: {exc}")
    db.rows("UPDATE face_searches SET warnings = %s WHERE id = %s", (warnings, search_id))
    return search_id


def rerun_local(search_id: int, min_score: float = 50) -> list[dict]:
    search = db.one("SELECT query_vec FROM face_searches WHERE id = %s", (search_id,))
    if not search or search["query_vec"] is None:
        raise SearchRefused(tr("This search has expired, upload the photo again"))
    vec = np.asarray(search["query_vec"].to_numpy() if hasattr(search["query_vec"], "to_numpy") else search["query_vec"])
    if index.is_opted_out(vec):
        raise SearchRefused(tr("This person is on the opt-out list"))
    hits = local_hits(vec, min_score)
    _save_hits(search_id, hits)
    return hits


def purge() -> int:
    """Deletes expired query photos and vectors."""
    return len(db.rows("""UPDATE face_searches SET query_vec = NULL, query_thumb = NULL
                          WHERE query_vec IS NOT NULL AND created_at < now() - make_interval(hours => %s) RETURNING id""", (RETENTION_HOURS,)))
