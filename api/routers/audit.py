"""Audit-napló lekérdezése (1.10) — ``GET /audit``.

A napló *írása* a :mod:`audit` modulban, best-effort módon történik; ez a router
csak az **olvasást** fedi le. Csak ``USER_MANAGE`` jogosultsággal érhető el
(rendszer-adminisztrátori betekintés), opcionálisan szűrhető műveletre,
entitásra és felhasználóra, lapozható.
"""

import json
from datetime import datetime
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from db import get_pool
from deps import require_permission

router = APIRouter(prefix="/audit", tags=["audit"])

_COLUMNS = (
    "id, actor_user_id, action, entity_type, entity_id, details, created_at"
)


class AuditEntryResponse(BaseModel):
    id: int
    actor_user_id: str | None
    action: str
    entity_type: str | None
    entity_id: str | None
    details: dict | None
    created_at: datetime


def _loads(value):
    """JSONB normalizálása: asyncpg szövegként adhatja vissza."""
    if isinstance(value, str):
        return json.loads(value)
    return value


def _to_response(row) -> AuditEntryResponse:
    return AuditEntryResponse(
        id=row["id"],
        actor_user_id=str(row["actor_user_id"]) if row["actor_user_id"] else None,
        action=row["action"],
        entity_type=row["entity_type"],
        entity_id=str(row["entity_id"]) if row["entity_id"] else None,
        details=_loads(row["details"]),
        created_at=row["created_at"],
    )


@router.get(
    "",
    response_model=list[AuditEntryResponse],
    dependencies=[Depends(require_permission("USER_MANAGE"))],
)
async def list_audit(
    action: str | None = Query(default=None),
    entity_type: str | None = Query(default=None),
    entity_id: UUID | None = Query(default=None),
    actor_user_id: UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Audit-bejegyzések lapozható listája (legutóbbi elöl), opcionális szűrőkkel."""
    rows = await pool.fetch(
        f"""
        SELECT {_COLUMNS} FROM audit_log
        WHERE ($1::text IS NULL OR action = $1)
          AND ($2::text IS NULL OR entity_type = $2)
          AND ($3::uuid IS NULL OR entity_id = $3)
          AND ($4::uuid IS NULL OR actor_user_id = $4)
        ORDER BY id DESC
        LIMIT $5 OFFSET $6
        """,
        action,
        entity_type,
        entity_id,
        actor_user_id,
        limit,
        offset,
    )
    return [_to_response(r) for r in rows]
