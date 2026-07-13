"""RAG tudásbázis végpontok (3.4).

- ``POST /knowledge/documents`` — dokumentum betöltése (darabolás +
  embedding); forrásonként idempotens csere. ``USER_MANAGE``: a tudásbázis
  rendszerszintű tartalom (szabályzat, GYIK), nem katalógusadat.
- ``GET /knowledge/documents`` — betöltött források darabszámmal (kezelés).
- ``DELETE /knowledge/documents/{source}`` — egy forrás eltávolítása.
- ``GET /knowledge/search`` — szemantikus keresés a darabok közt,
  **forrásmegjelöléssel** (``CATALOG_READ``: a 3.5 chatbot olvasói irány).

Az embedding-modell hiánya itt 503 (mint a szemantikus keresésnél): a
tudásbázis embedding nélkül nem tölthető és nem kereshető érdemben.
"""

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from audit import (
    ENTITY_KNOWLEDGE,
    KNOWLEDGE_DELETE,
    KNOWLEDGE_INGEST,
    record_audit,
)
from db import get_pool
from deps import require_permission
from embeddings import Embedder, get_embedder
from knowledge import EmbeddingUnavailableError, ingest_document, search_chunks
from routers.catalog import _query_vector

router = APIRouter(prefix="/knowledge", tags=["knowledge"])


class DocumentIngest(BaseModel):
    source: str = Field(min_length=1, max_length=255, description="Dokumentum-azonosító (pl. fájlnév)")
    title: str | None = Field(default=None, max_length=255)
    text: str = Field(min_length=1)


class DocumentIngestResult(BaseModel):
    source: str
    chunks: int


class DocumentInfo(BaseModel):
    """Egy betöltött forrás összegzése."""

    source: str
    title: str | None
    chunks: int


class KnowledgeSearchResult(BaseModel):
    """Találat a tudásbázisból, forrásmegjelöléssel."""

    id: str
    source: str
    title: str | None
    chunk_index: int
    content: str
    score: float


@router.post(
    "/documents",
    response_model=DocumentIngestResult,
    status_code=status.HTTP_201_CREATED,
)
async def ingest(
    data: DocumentIngest,
    user: dict = Depends(require_permission("USER_MANAGE")),
    pool: asyncpg.Pool = Depends(get_pool),
    embedder: Embedder = Depends(get_embedder),
):
    """Dokumentum (újra)betöltése a tudásbázisba.

    A szöveg bekezdés-határok mentén darabolódik, minden darab embeddinget
    kap. Ugyanazzal a ``source``-szal újratöltve a régi darabok cserélődnek.
    Ha nincs darabolható tartalom → 422; ha a modell nem elérhető → 503, és a
    meglévő tartalom érintetlen marad.
    """
    try:
        result = await ingest_document(
            pool, embedder, source=data.source, text=data.text, title=data.title
        )
    except EmbeddingUnavailableError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="A tudásbázis betöltése átmenetileg nem elérhető (embedding-modell).",
        )
    if result["chunks"] == 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A dokumentum nem tartalmaz darabolható szöveget.",
        )
    await record_audit(
        pool,
        actor_user_id=user["id"],
        action=KNOWLEDGE_INGEST,
        entity_type=ENTITY_KNOWLEDGE,
        details=result,
    )
    return DocumentIngestResult(**result)


@router.get(
    "/documents",
    response_model=list[DocumentInfo],
    dependencies=[Depends(require_permission("USER_MANAGE"))],
)
async def list_documents(pool: asyncpg.Pool = Depends(get_pool)):
    """A betöltött források listája darabszámmal."""
    rows = await pool.fetch(
        """
        SELECT source, min(title) AS title, count(*) AS chunks
        FROM knowledge_chunks
        GROUP BY source
        ORDER BY source
        """
    )
    return [
        DocumentInfo(source=r["source"], title=r["title"], chunks=r["chunks"])
        for r in rows
    ]


@router.delete(
    "/documents/{source}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_document(
    source: str,
    user: dict = Depends(require_permission("USER_MANAGE")),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Egy forrás összes darabjának törlése a tudásbázisból."""
    deleted = await pool.fetchval(
        """
        WITH gone AS (
            DELETE FROM knowledge_chunks WHERE source = $1 RETURNING 1
        )
        SELECT count(*) FROM gone
        """,
        source,
    )
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="A forrás nem található."
        )
    await record_audit(
        pool,
        actor_user_id=user["id"],
        action=KNOWLEDGE_DELETE,
        entity_type=ENTITY_KNOWLEDGE,
        details={"source": source, "chunks": deleted},
    )


@router.get(
    "/search",
    response_model=list[KnowledgeSearchResult],
    dependencies=[Depends(require_permission("CATALOG_READ"))],
)
async def search(
    q: str = Query(min_length=1, description="Szemantikus keresőkifejezés"),
    limit: int = Query(default=5, ge=1, le=20),
    pool: asyncpg.Pool = Depends(get_pool),
    embedder: Embedder = Depends(get_embedder),
):
    """Szemantikus keresés a tudásbázisban, forrásmegjelöléssel.

    A találat a darab szövege + honnan való (``source``, ``title``,
    ``chunk_index``) + hasonlósági ``score`` — a 3.5 chatbot ebből építi a
    kontextust és a forráshivatkozást.
    """
    if not q.strip():
        return []
    qvec = await _query_vector(embedder, q)
    rows = await search_chunks(pool, qvec, limit)
    return [
        KnowledgeSearchResult(
            id=str(r["id"]),
            source=r["source"],
            title=r["title"],
            chunk_index=r["chunk_index"],
            content=r["content"],
            score=float(r["score"]),
        )
        for r in rows
    ]
