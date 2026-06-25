"""MARC21 import végpont (1.8) — ``.mrc`` feltöltés → katalógus.

A feltöltött MARC21 állomány rekordjai a :mod:`marc` tiszta leképezésén át
kerülnek a katalógusba. Rekordonként **atomikusan** (egyetlen data-modifying
CTE) jön létre a bibliográfiai rekord és az összes hozzá tartozó példány. Egy
hibás rekord (hiányzó cím, duplikált vonalkód) nem állítja meg az importot:
kimarad, és bekerül a hibalistába.

Jogosultság: ``CATALOG_WRITE``.
"""

import json

import asyncpg
from fastapi import APIRouter, Depends, File, UploadFile
from pydantic import BaseModel

from audit import MARC_IMPORT, record_audit
from db import get_pool
from deps import require_permission
from embeddings import Embedder, get_embedder, update_record_embedding
from marc import parse_records, record_to_bib, record_to_instances

router = APIRouter(prefix="/catalog/import", tags=["catalog-import"])


class ImportItemError(BaseModel):
    index: int
    detail: str


class ImportResult(BaseModel):
    records_imported: int
    instances_imported: int
    skipped: int
    errors: list[ImportItemError]


_IMPORT_SQL = """
WITH new_rec AS (
    INSERT INTO bibliographic_records
        (title, author, publisher, publication_year, isbn,
         language, description, dublin_core, marc_source)
    VALUES ($1, $2, $3, $4, $5, $6, $7, $8::jsonb, $9)
    RETURNING id
), ins AS (
    INSERT INTO book_instances (bibliographic_record_id, barcode)
    SELECT (SELECT id FROM new_rec), b.barcode
    FROM unnest($10::text[]) AS b(barcode)
    RETURNING id
)
SELECT (SELECT id FROM new_rec) AS record_id,
       (SELECT count(*) FROM ins) AS instance_count
"""


@router.post(
    "/marc",
    response_model=ImportResult,
)
async def import_marc(
    file: UploadFile = File(...),
    user: dict = Depends(require_permission("CATALOG_WRITE")),
    pool: asyncpg.Pool = Depends(get_pool),
    embedder: Embedder = Depends(get_embedder),
):
    """MARC21 (.mrc) állomány importja: címek és példányok betöltése."""
    data = await file.read()

    records_imported = 0
    instances_imported = 0
    skipped = 0
    errors: list[ImportItemError] = []
    imported: list[tuple] = []  # (record_id, title, author, description) az embeddinghez

    for index, record in enumerate(parse_records(data)):
        try:
            bib = record_to_bib(record)
        except ValueError as exc:
            skipped += 1
            errors.append(ImportItemError(index=index, detail=str(exc)))
            continue

        barcodes = [inst["barcode"] for inst in record_to_instances(record)]
        try:
            row = await pool.fetchrow(
                _IMPORT_SQL,
                bib["title"],
                bib["author"],
                bib["publisher"],
                bib["publication_year"],
                bib["isbn"],
                bib["language"],
                bib["description"],
                json.dumps(bib["dublin_core"]),
                bib["marc_source"],
                barcodes,
            )
        except asyncpg.UniqueViolationError:
            skipped += 1
            errors.append(
                ImportItemError(index=index, detail="Duplikált vonalkód, a rekord kimaradt.")
            )
            continue

        records_imported += 1
        instances_imported += row["instance_count"]
        imported.append((row["record_id"], bib["title"], bib["author"], bib["description"]))

    # Szemantikus embedding (2.3) a behozott rekordokhoz — best-effort.
    for record_id, title, author, description in imported:
        await update_record_embedding(
            pool, embedder, record_id,
            title=title, author=author, description=description,
        )

    await record_audit(
        pool,
        actor_user_id=user["id"],
        action=MARC_IMPORT,
        details={
            "filename": file.filename,
            "records_imported": records_imported,
            "instances_imported": instances_imported,
            "skipped": skipped,
        },
    )
    return ImportResult(
        records_imported=records_imported,
        instances_imported=instances_imported,
        skipped=skipped,
        errors=errors,
    )
