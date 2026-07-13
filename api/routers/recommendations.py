"""Tartalom-alapú ajánló (3.2) — a preferencia-vektorhoz legközelebbi címek.

Az olvasó tárolt preferencia-vektorához (3.1) legközelebbi katalógusrekordokat
ajánlja pgvector koszinusz-hasonlósággal (2.4 mintájára), kiszűrve a **már
ismert** címeket:

- amit az olvasó valaha kölcsönzött (visszahozottat is — már ismeri);
- amire aktív előjegyzése van (``waiting``/``ready`` — már várja).

Ha az olvasónak még nincs preferencia-vektora (nincs értékelhető előzménye),
az ajánlás üres lista — nem hiba, csak még nincs miből ajánlani.

Jogosultság: ``READER_READ`` (mint a preferencia-lekérdezés).
"""

from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query, status

from db import get_pool
from deps import require_permission
from routers.catalog import (
    _AVAILABLE_EXISTS,
    _REC_COLUMNS_BR,
    BibRecordResponse,
    _record_to_response,
)
from routers.reservations import ACTIVE_STATUSES

router = APIRouter(prefix="/readers", tags=["recommendations"])


class RecommendationResult(BibRecordResponse):
    """Ajánlott cím: koszinusz-hasonlóság az olvasó preferencia-vektorához [0..1]."""

    score: float


@router.get(
    "/{reader_id}/recommendations",
    response_model=list[RecommendationResult],
    dependencies=[Depends(require_permission("READER_READ"))],
)
async def get_recommendations(
    reader_id: UUID,
    limit: int = Query(default=10, ge=1, le=50),
    available_only: bool = Query(
        default=False, description="Csak elérhető példánnyal bíró címek"
    ),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Az olvasó ízléséhez legközelebbi, még nem ismert címek, pont szerint.

    A preferencia-vektor egységhosszú (3.1), így a ``<=>`` koszinusz-távolság
    szerint rendezünk, a ``score`` a hasonlóság (``1 - távolság``). A már
    kölcsönzött és az aktívan előjegyzett címek kimaradnak; ``available_only``
    esetén csak az elérhető példánnyal bíró címek jönnek vissza.
    """
    reader = await pool.fetchrow(
        "SELECT id, preference_embedding::text AS embedding FROM readers WHERE id = $1",
        reader_id,
    )
    if reader is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Olvasó nem található."
        )
    if reader["embedding"] is None:
        return []  # még nincs preferencia-vektor → nincs miből ajánlani

    availability = f"AND {_AVAILABLE_EXISTS}" if available_only else ""
    rows = await pool.fetch(
        f"""
        SELECT {_REC_COLUMNS_BR}, 1 - (br.embedding <=> $2::vector) AS score
        FROM bibliographic_records br
        WHERE br.embedding IS NOT NULL
          AND NOT EXISTS (
              SELECT 1 FROM loans l
              JOIN book_instances bi ON bi.id = l.book_instance_id
              WHERE l.reader_id = $1 AND bi.bibliographic_record_id = br.id)
          AND NOT EXISTS (
              SELECT 1 FROM reservations res
              WHERE res.reader_id = $1 AND res.bibliographic_record_id = br.id
                AND res.status = ANY($4))
          {availability}
        ORDER BY br.embedding <=> $2::vector
        LIMIT $3
        """,
        reader_id,
        reader["embedding"],
        limit,
        list(ACTIVE_STATUSES),
    )
    return [
        RecommendationResult(
            **_record_to_response(r).model_dump(), score=float(r["score"])
        )
        for r in rows
    ]
