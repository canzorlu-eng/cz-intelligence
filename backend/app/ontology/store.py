"""Store for entities, relations and evidence. A relation without evidence cannot be written."""
import hashlib

from .. import db
from .validator import ONTOLOGY, check_relation
from ..i18n import tr


class OntologyError(ValueError):
    pass


def add_evidence(case_id: int, source: str, title: str, content: str, url: str | None = None) -> int:
    digest = hashlib.sha256(f"{source}\n{url or ''}\n{content}".encode()).hexdigest()
    return db.one(
        """INSERT INTO evidence (case_id, source, source_url, title, content, content_hash) VALUES (%s,%s,%s,%s,%s,%s)
           ON CONFLICT (case_id, content_hash) DO UPDATE SET title = excluded.title RETURNING id""",
        (case_id, source, url, title[:300], content, digest))["id"]


def add_entity(case_id: int, type_: str, name: str, props: dict | None = None) -> int:
    name = name.strip()
    if type_ not in ONTOLOGY["entities"]:
        raise OntologyError(tr("Undefined entity type: {type}", type=type_))
    if not name:
        raise OntologyError(tr("The entity name cannot be empty"))
    return db.one(
        """INSERT INTO entities (case_id, type, name, props) VALUES (%s,%s,%s,%s)
           ON CONFLICT (case_id, type, name) DO UPDATE SET props = entities.props || excluded.props RETURNING id""",
        (case_id, type_, name[:300], db.js(props or {})))["id"]


def add_relation(case_id: int, type_: str, src: int, dst: int, evidence_id: int) -> int:
    ends = {r["id"]: r["type"] for r in db.rows(
        "SELECT id, type FROM entities WHERE case_id = %s AND id = ANY(%s)", (case_id, [src, dst]))}
    if src == dst or len(ends) != 2:
        raise OntologyError(tr("A relation must join two different entities of the same case"))
    if not db.one("SELECT 1 FROM evidence WHERE id = %s AND case_id = %s", (evidence_id, case_id)):
        raise OntologyError(tr("A relation needs evidence from this case"))
    error = check_relation(type_, ends[src], ends[dst])
    if error:
        raise OntologyError(error)
    return db.one(
        """INSERT INTO relations (type, src, dst, evidence_id) VALUES (%s,%s,%s,%s)
           ON CONFLICT (type, src, dst) DO UPDATE SET evidence_id = excluded.evidence_id RETURNING id""",
        (type_, src, dst, evidence_id))["id"]


def graph(case_id: int) -> dict:
    return {
        "entities": db.rows("SELECT id, type, name, props FROM entities WHERE case_id = %s ORDER BY id", (case_id,)),
        "relations": db.rows(
            """SELECT r.id, r.type, r.src, r.dst, r.evidence_id, v.title AS evidence_title, v.source_url
               FROM relations r JOIN entities e ON e.id = r.src JOIN evidence v ON v.id = r.evidence_id
               WHERE e.case_id = %s ORDER BY r.id""", (case_id,)),
    }
