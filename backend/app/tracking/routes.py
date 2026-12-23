from typing import Literal

from fastapi import APIRouter, HTTPException, Query

from .. import audit
from ..agent import llm
from ..config import settings
from . import feeds, service
from ..i18n import tr

router = APIRouter(prefix="/api/tracking")
Kind = Literal["air", "sea"]
BRIEF = """You are an air and sea traffic analyst. Write a situation briefing of at most 180 words from the numbers given.
Sections: Overall picture, Notable, Limits. Translate the section titles into the output language. Use only what is in the data; do not invent intent or mission.
Scores for moving together are heuristic; do not present them as certain links. Coverage is limited, say so."""


@router.get("/live")
def live(kind: Kind | None = None, military: bool = False):
    return {"items": service.live(kind, military), "feeds": feeds.status, "areas": settings.track_areas}


@router.get("/craft/{kind}/{ident}")
def craft(kind: Kind, ident: str, minutes: int = Query(30, ge=5, le=60)):
    found = service.detail(kind, ident, minutes)
    if not found:
        raise HTTPException(404, tr("Craft not found"))
    return found


@router.get("/formations")
def formations(kind: Kind = "air"):
    return service.formations(kind)


def _brief_input() -> dict:
    groups = [{"kind": g["kind"], "score": g["score"], "military": g["military"], "max_gap_nm": g["max_gap_nm"], "center": [round(g["lat"], 1), round(g["lon"], 1)],
               "members": [f"{m['name']} ({m['model']})" for m in g["members"]][:8]} for k in ("air", "sea") for g in service.formations(k)[:8]]
    return {"snapshot": service.snapshot(), "formations": groups, "feeds": feeds.status}


@router.post("/brief")
def brief():
    audit.log("tracking_brief")
    data = _brief_input()
    return {"text": llm.text(BRIEF, data), "data": data}
