import threading
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field

from .. import audit, db
from ..cases.common import require_case
from ..config import settings
from ..exports import csv_response
from . import crawler, engine, index, providers, search
from ..i18n import TAKEDOWN_KEY, tr

router = APIRouter(prefix="/api/faces")
MAX_UPLOAD = 10 * 1024 * 1024
Basis = Literal["self", "consent", "public_figure", "legal"]
JPEG = {"Cache-Control": "private, max-age=3600"}
HIT_COLS = ("id, search_id, provider, score, page_url, image_url, domain, category, title, meta, found_at, status, "
            "thumb IS NOT NULL AS has_thumb")


def _read(files: list[UploadFile]) -> list[bytes]:
    if len(files) > 20:
        raise HTTPException(400, tr("Upload at most 20 photos"))
    data = [f.file.read(MAX_UPLOAD + 1) for f in files]
    if any(len(d) > MAX_UPLOAD for d in data):
        raise HTTPException(413, tr("A photo can be at most 10 MB"))
    return data


@router.get("/options")
def options():
    return {"facecheck": bool(settings.facecheck_token), "facecheck_testing": settings.facecheck_testing,
            "search4faces": bool(settings.search4faces_key), "s4f_sources": providers.S4F_SOURCES,
            "indexed": db.one("SELECT count(*) AS n FROM faces")["n"]}


@router.post("/detect")
def detect(file: UploadFile):
    data = _read([file])[0]
    h, w = engine.load(data).shape[:2]
    return {"width": w, "height": h, "faces": [
        {"box": f.box, "age": f.age, "sex": f.sex, "quality": f.quality, "minor": f.minor} for f in engine.detect(data)]}


@router.post("/search")
def run_search(files: Annotated[list[UploadFile], File()], case_id: Annotated[int, Form()], basis: Annotated[Basis, Form()],
               providers_: Annotated[str, Form(alias="providers")] = "local", basis_note: Annotated[str, Form(max_length=500)] = "",
               face_index: Annotated[int, Form(ge=0)] = 0, min_score: Annotated[float, Form(ge=0, le=100)] = 50,
               name: Annotated[str, Form(max_length=100)] = "", s4f_source: Annotated[str, Form()] = "vk_wall"):
    require_case(case_id)
    wanted = [p for p in providers_.split(",") if p in ("local", "profiles", "facecheck", "search4faces")]
    if not wanted:
        raise HTTPException(400, tr("Choose at least one source"))
    if basis != "self" and len(basis_note.strip()) < 10:
        raise HTTPException(400, tr("Write a justification of at least 10 characters for this basis"))
    if "profiles" in wanted and not name.strip():
        raise HTTPException(400, tr("Profile matching needs a name"))
    search_id = search.run(case_id, _read(files), basis, basis_note.strip(), wanted, face_index=face_index,
                           min_score=min_score, name=name.strip(), s4f_source=s4f_source)
    return get_search(search_id)


@router.get("/searches/{search_id}")
def get_search(search_id: int):
    found = db.one("""SELECT id, case_id, basis, basis_note, providers, warnings, created_at, query_vec IS NOT NULL AS active
                      FROM face_searches WHERE id = %s""", (search_id,))
    if not found:
        raise HTTPException(404, tr("Search not found"))
    return {**found, "hits": db.rows(f"SELECT {HIT_COLS} FROM face_hits WHERE search_id = %s ORDER BY score DESC", (search_id,))}


@router.get("/searches")
def list_searches(case_id: int):
    return db.rows("""SELECT s.id, s.basis, s.providers, s.created_at, s.query_vec IS NOT NULL AS active,
                      count(h.id) AS hits FROM face_searches s LEFT JOIN face_hits h ON h.search_id = s.id
                      WHERE s.case_id = %s GROUP BY s.id ORDER BY s.id DESC""", (case_id,))


@router.get("/searches/{search_id}/csv")
def export(search_id: int):
    found = get_search(search_id)["hits"]
    return csv_response(f"face-search-{search_id}.csv", ["score", "provider", "status", "title", "page_url", "image_url", "category", "found_at"], found)


@router.get("/hits/{hit_id}/thumb")
def hit_thumb(hit_id: int):
    found = db.one("SELECT thumb FROM face_hits WHERE id = %s", (hit_id,))
    if not found or not found["thumb"]:
        raise HTTPException(404, tr("No thumbnail"))
    return Response(bytes(found["thumb"]), media_type="image/jpeg", headers=JPEG)


class HitStatus(BaseModel):
    status: Literal["candidate", "rejected", "hidden"]


@router.patch("/hits/{hit_id}")
def set_status(hit_id: int, body: HitStatus):
    if not db.one("UPDATE face_hits SET status = %s WHERE id = %s RETURNING id", (body.status, hit_id)):
        raise HTTPException(404, tr("Result not found"))
    return {"ok": True}


@router.delete("/hits/{hit_id}/source")
def delete_source(hit_id: int):
    """Removes the photo behind a local match, and every face found in it, from the index."""
    hit = db.one("SELECT ref FROM face_hits WHERE id = %s AND provider = 'local'", (hit_id,))
    if not hit:
        raise HTTPException(404, tr("Local result not found"))
    faces = db.rows("SELECT id::text AS id FROM faces WHERE image_id = (SELECT image_id FROM faces WHERE id = %s)", (int(hit["ref"]),))
    db.rows("""WITH gone AS (DELETE FROM faces WHERE image_id = (SELECT image_id FROM faces WHERE id = %s) RETURNING image_id)
               UPDATE images SET deleted = true, image_url = NULL, page_url = NULL, title = '', domain = ''
               WHERE id IN (SELECT image_id FROM gone)""", (int(hit["ref"]),))
    db.rows("DELETE FROM face_hits WHERE provider = 'local' AND ref = ANY(%s)", ([f["id"] for f in faces] + [hit["ref"]],))
    audit.log("face_source_delete", hit_id=hit_id, faces=len(faces))
    return {"removed": len(faces)}


class Confirm(BaseModel):
    person: str = Field(min_length=2, max_length=200)


@router.post("/hits/{hit_id}/confirm")
def confirm(hit_id: int, body: Confirm):
    """The user confirms a match: person, source and evidence are written to the graph."""
    from ..ontology import store
    hit = db.one("""SELECT h.*, s.case_id FROM face_hits h JOIN face_searches s ON s.id = h.search_id WHERE h.id = %s""", (hit_id,))
    if not hit:
        raise HTTPException(404, tr("Result not found"))
    case_id, url = hit["case_id"], hit["page_url"]
    evidence = store.add_evidence(case_id, f"face:{hit['provider']}", tr("Face match {score}%: {person}", score=round(hit["score"]), person=body.person),
                                  f"{body.person} · {hit['score']:.1f} · {hit['title']} · {url or 'local file'}", url)
    person = store.add_entity(case_id, "Person", body.person)
    if hit["category"] == "social" and url:
        store.add_relation(case_id, "owns_account", person, store.add_entity(case_id, "Account", url, {"title": hit["title"]}), evidence)
    else:
        target = store.add_entity(case_id, "Document", url or hit["title"] or f"Local image {hit['ref']}", {"title": hit["title"]})
        store.add_relation(case_id, "mentioned_in", person, target, evidence)
    db.rows("UPDATE face_hits SET status = 'confirmed' WHERE id = %s", (hit_id,))
    audit.log("face_confirm", hit_id=hit_id, case_id=case_id, person=body.person)
    return {"evidence_id": evidence, "person_id": person}


@router.get("/hits/{hit_id}/takedown")
def takedown(hit_id: int):
    found = db.one("SELECT page_url FROM face_hits WHERE id = %s", (hit_id,))
    if not found or not found["page_url"]:
        raise HTTPException(404, tr("This result has no source address"))
    return {"text": tr(TAKEDOWN_KEY, url=found["page_url"]), "domain": index.domain_of(found["page_url"])}


@router.post("/index")
def add_to_index(files: Annotated[list[UploadFile], File()], title: Annotated[str, Form(max_length=200)] = "",
                 source_url: Annotated[str, Form(max_length=2000)] = ""):
    if source_url and not source_url.startswith(("http://", "https://")):
        raise HTTPException(400, tr("The source address must start with http:// or https://"))
    results = [index.add_image(d, None, source_url or None, title or (f.filename or ""), revive=True) for d, f in zip(_read(files), files)]
    audit.log("face_index", files=len(files), added=sum(r["added"] for r in results))
    return {"added": sum(r["added"] for r in results), "minors": sum(r["minors"] for r in results),
            "duplicates": sum(r["duplicate"] for r in results)}


class Crawl(BaseModel):
    case_id: int
    url: str = Field(max_length=2000, pattern=r"^https?://")
    max_pages: int = Field(20, ge=1, le=200)


def start_crawl(case_id: int, url: str, max_pages: int) -> int:
    crawler.check_seed(url)
    job = db.one("INSERT INTO crawl_jobs (case_id, url, max_pages) VALUES (%s,%s,%s) RETURNING id", (case_id, url, max_pages))["id"]
    audit.log("crawl", job_id=job, case_id=case_id, url=url, max_pages=max_pages)
    threading.Thread(target=crawler.run_job, args=(job,), daemon=True).start()
    return job


@router.post("/crawl")
def crawl(body: Crawl):
    require_case(body.case_id)
    return {"id": start_crawl(body.case_id, body.url, body.max_pages)}


@router.get("/crawl")
def crawl_jobs(case_id: int):
    return db.rows("SELECT * FROM crawl_jobs WHERE case_id = %s ORDER BY id DESC LIMIT 20", (case_id,))


@router.post("/optout")
def optout(file: UploadFile, note: Annotated[str, Form(max_length=200)] = ""):
    faces = engine.detect(_read([file])[0])
    if len(faces) != 1:
        raise HTTPException(400, tr("The photo must contain exactly one face"))
    removed = index.add_optout(faces[0].embedding, note)
    audit.log("optout", note=note, removed=removed)
    return {"removed": removed}


@router.get("/optout")
def optouts():
    return db.rows("SELECT id, note, created_at FROM optouts ORDER BY id DESC")
