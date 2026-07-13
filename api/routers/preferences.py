"""Olvasói preferencia-embedding végpontok (3.1).

A preferencia-vektor magától frissül kölcsönzéskor és előjegyzéskor
(best-effort, lásd :mod:`preferences`); itt a lekérdezés és a kézi
újraszámítás érhető el:

- ``GET /readers/{id}/preference`` — a tárolt vektor és a frissítés ideje;
- ``POST /readers/{id}/preference/rebuild`` — egy olvasó újraszámítása
  (pl. embedding-backfill után);
- ``POST /readers/preferences/rebuild`` — minden előzménnyel rendelkező
  olvasó újraszámítása.

Jogosultságok: ``READER_READ`` a lekérdezéshez, ``READER_WRITE`` az újraszámításhoz.
"""

from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from audit import ENTITY_READER, PREFERENCE_REBUILD, record_audit
from db import get_pool
from deps import require_permission
from embeddings import parse_vector
from preferences import rebuild_all, update_reader_preference

router = APIRouter(prefix="/readers", tags=["preferences"])


class PreferenceResponse(BaseModel):
    """Az olvasó tárolt preferencia-vektora (ha már kiszámítható volt)."""

    reader_id: str
    embedding: list[float] | None
    updated_at: str | None


class PreferenceRebuildResult(BaseModel):
    """Egy olvasó újraszámításának eredménye."""

    reader_id: str
    events: int
    updated: bool


class PreferenceRebuildAllResult(BaseModel):
    """A kötegelt újraszámítás eredménye."""

    processed: int
    updated: int


@router.post(
    "/preferences/rebuild",
    response_model=PreferenceRebuildAllResult,
)
async def rebuild_all_preferences(
    user: dict = Depends(require_permission("READER_WRITE")),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Minden előzménnyel rendelkező olvasó preferencia-vektorának újraszámítása.

    Best-effort: az egyenként sikertelen olvasók kimaradnak az ``updated``
    számból, a futás nem szakad meg. (Tipikusan embedding-backfill után érdemes
    futtatni, hogy az újonnan vektorizált címek is beszámítsanak.)
    """
    result = await rebuild_all(pool)
    await record_audit(
        pool,
        actor_user_id=user["id"],
        action=PREFERENCE_REBUILD,
        entity_type=ENTITY_READER,
        details=result,
    )
    return PreferenceRebuildAllResult(**result)


@router.get(
    "/{reader_id}/preference",
    response_model=PreferenceResponse,
    dependencies=[Depends(require_permission("READER_READ"))],
)
async def get_preference(
    reader_id: UUID,
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Az olvasó tárolt preferencia-vektora és a frissítés ideje.

    Ha az olvasónak még nincs értékelhető előzménye (vagy a címeihez nincs
    embedding), a vektor ``null`` — ez nem hiba, csak még nincs miből számolni.
    """
    row = await pool.fetchrow(
        """
        SELECT id, preference_embedding::text AS embedding, preference_updated_at
        FROM readers WHERE id = $1
        """,
        reader_id,
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Olvasó nem található."
        )
    embedding = row["embedding"]
    return PreferenceResponse(
        reader_id=str(row["id"]),
        embedding=parse_vector(embedding) if embedding is not None else None,
        updated_at=(
            str(row["preference_updated_at"])
            if row["preference_updated_at"] is not None
            else None
        ),
    )


@router.post(
    "/{reader_id}/preference/rebuild",
    response_model=PreferenceRebuildResult,
)
async def rebuild_preference(
    reader_id: UUID,
    user: dict = Depends(require_permission("READER_WRITE")),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Egy olvasó preferencia-vektorának kézi újraszámítása az előzményeiből."""
    reader = await pool.fetchrow("SELECT id FROM readers WHERE id = $1", reader_id)
    if reader is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Olvasó nem található."
        )
    result = await update_reader_preference(pool, reader_id)
    await record_audit(
        pool,
        actor_user_id=user["id"],
        action=PREFERENCE_REBUILD,
        entity_type=ENTITY_READER,
        entity_id=reader_id,
        details=result,
    )
    return PreferenceRebuildResult(reader_id=str(reader_id), **result)
