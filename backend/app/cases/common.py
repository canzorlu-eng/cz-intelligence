from fastapi import HTTPException

from .. import db
from ..i18n import tr


def require_case(case_id: int) -> dict:
    found = db.one("SELECT id, title, description, status, report, report_at, created_at FROM cases WHERE id = %s", (case_id,))
    if not found:
        raise HTTPException(404, tr("Case not found"))
    return found
