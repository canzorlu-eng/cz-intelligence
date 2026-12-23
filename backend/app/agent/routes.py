import threading

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import db
from ..cases.common import require_case
from ..ontology.validator import ONTOLOGY
from . import runner
from ..i18n import tr

router = APIRouter(prefix="/api/agent")


def _spawn(run_id: int, job, *args) -> None:
    threading.Thread(target=runner.guarded, args=(run_id, job, *args), daemon=True).start()


class Ask(BaseModel):
    case_id: int
    request: str = Field(min_length=3, max_length=2000)


@router.get("/ontology")
def ontology():
    return ONTOLOGY


@router.post("/runs")
def ask(body: Ask):
    require_case(body.case_id)
    run = db.one("INSERT INTO agent_runs (case_id, request) VALUES (%s,%s) RETURNING id", (body.case_id, body.request))
    _spawn(run["id"], runner.plan)
    return run


@router.get("/runs")
def runs(case_id: int):
    return db.rows("SELECT id, request, status, created_at FROM agent_runs WHERE case_id = %s ORDER BY id DESC LIMIT 50", (case_id,))


@router.get("/runs/{run_id}")
def run(run_id: int):
    found = db.one("SELECT * FROM agent_runs WHERE id = %s", (run_id,))
    if not found:
        raise HTTPException(404, tr("Run not found"))
    return found


class Approve(BaseModel):
    steps: list[int] = Field(max_length=8)


@router.post("/runs/{run_id}/approve")
def approve(run_id: int, body: Approve):
    # Conditional update: a double click cannot run the same plan twice
    if not db.one("UPDATE agent_runs SET status = 'running' WHERE id = %s AND status = 'awaiting_approval' RETURNING id", (run_id,)):
        raise HTTPException(409, tr("This run is not waiting for approval"))
    _spawn(run_id, runner.execute, body.steps)
    return {"ok": True}


@router.post("/runs/{run_id}/proposals/{idx}/accept")
def accept(run_id: int, idx: int):
    return runner.accept(run_id, idx)
