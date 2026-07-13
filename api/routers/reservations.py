"""Előjegyzés (1.6) — cím szintű sorban állás.

Az előjegyzés **cím szintű** (a ``bibliographic_records`` ellen áll sorban, nem
egy konkrét példányra). Minden új előjegyzés a sor végére kerül
(``queue_position``); az olvasó címenként csak egyszer állhat sorba.

Jogosultság: ``LOAN_MANAGE``.
"""

from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from audit import (
    ENTITY_RESERVATION,
    RESERVATION_CANCEL,
    RESERVATION_CREATE,
    record_audit,
)
from db import get_pool
from deps import require_permission
from preferences import update_reader_preference

router = APIRouter(prefix="/reservations", tags=["reservations"])

# Aktív (sorban álló) előjegyzés-állapotok.
ACTIVE_STATUSES = ("waiting", "ready")

_RES_COLUMNS = (
    "id, bibliographic_record_id, reader_id, reserved_at, status, queue_position"
)


class ReservationCreate(BaseModel):
    bibliographic_record_id: UUID
    reader_id: UUID


class ReservationResponse(BaseModel):
    id: str
    bibliographic_record_id: str
    reader_id: str
    reserved_at: str
    status: str
    queue_position: int | None


def _to_response(row) -> ReservationResponse:
    return ReservationResponse(
        id=str(row["id"]),
        bibliographic_record_id=str(row["bibliographic_record_id"]),
        reader_id=str(row["reader_id"]),
        reserved_at=str(row["reserved_at"]),
        status=row["status"],
        queue_position=row["queue_position"],
    )


@router.post(
    "",
    response_model=ReservationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_reservation(
    data: ReservationCreate,
    user: dict = Depends(require_permission("LOAN_MANAGE")),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Előjegyzés a sor végére; ismétléskor 409."""
    record = await pool.fetchrow(
        "SELECT id FROM bibliographic_records WHERE id = $1",
        data.bibliographic_record_id,
    )
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Rekord nem található."
        )
    reader = await pool.fetchrow(
        "SELECT membership_status FROM readers WHERE id = $1", data.reader_id
    )
    if reader is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Olvasó nem található."
        )
    if reader["membership_status"] != "active":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Az olvasó tagsága nem aktív."
        )

    existing = await pool.fetchval(
        """
        SELECT 1 FROM reservations
        WHERE bibliographic_record_id = $1 AND reader_id = $2
          AND status = ANY($3)
        LIMIT 1
        """,
        data.bibliographic_record_id,
        data.reader_id,
        list(ACTIVE_STATUSES),
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Az olvasónak már van aktív előjegyzése erre a címre.",
        )

    active_count = await pool.fetchval(
        """
        SELECT count(*) FROM reservations
        WHERE bibliographic_record_id = $1 AND status = ANY($2)
        """,
        data.bibliographic_record_id,
        list(ACTIVE_STATUSES),
    )
    queue_position = (active_count or 0) + 1

    row = await pool.fetchrow(
        f"""
        INSERT INTO reservations
            (bibliographic_record_id, reader_id, queue_position)
        VALUES ($1, $2, $3)
        RETURNING {_RES_COLUMNS}
        """,
        data.bibliographic_record_id,
        data.reader_id,
        queue_position,
    )
    await record_audit(
        pool,
        actor_user_id=user["id"],
        action=RESERVATION_CREATE,
        entity_type=ENTITY_RESERVATION,
        entity_id=row["id"],
        details={
            "bibliographic_record_id": str(data.bibliographic_record_id),
            "reader_id": str(data.reader_id),
            "queue_position": queue_position,
        },
    )
    # Olvasói preferencia-vektor frissítése (3.1) — best-effort, mint az audit.
    await update_reader_preference(pool, data.reader_id)
    return _to_response(row)


@router.get(
    "/records/{record_id}",
    response_model=list[ReservationResponse],
    dependencies=[Depends(require_permission("LOAN_MANAGE"))],
)
async def list_reservations_for_record(
    record_id: UUID,
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Egy címhez tartozó előjegyzési sor (sorrend szerint)."""
    rows = await pool.fetch(
        f"""
        SELECT {_RES_COLUMNS} FROM reservations
        WHERE bibliographic_record_id = $1
        ORDER BY queue_position NULLS LAST, reserved_at
        """,
        record_id,
    )
    return [_to_response(r) for r in rows]


@router.post(
    "/{reservation_id}/cancel",
    response_model=ReservationResponse,
)
async def cancel_reservation(
    reservation_id: UUID,
    user: dict = Depends(require_permission("LOAN_MANAGE")),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Előjegyzés lemondása (``cancelled``)."""
    res = await pool.fetchrow(
        "SELECT status FROM reservations WHERE id = $1", reservation_id
    )
    if res is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Előjegyzés nem található."
        )
    if res["status"] not in ACTIVE_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A(z) '{res['status']}' állapotú előjegyzés nem mondható le.",
        )
    row = await pool.fetchrow(
        f"""
        UPDATE reservations SET status = 'cancelled'
        WHERE id = $1
        RETURNING {_RES_COLUMNS}
        """,
        reservation_id,
    )
    await record_audit(
        pool,
        actor_user_id=user["id"],
        action=RESERVATION_CANCEL,
        entity_type=ENTITY_RESERVATION,
        entity_id=reservation_id,
    )
    return _to_response(row)
