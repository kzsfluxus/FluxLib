"""Webarchívum végpontok (4.1–4.2).

- ``POST /archive/targets`` — archiválandó URL felvétele.
- ``GET /archive/targets`` — a cél-lista.
- ``PATCH /archive/targets/{id}`` — megnevezés / aktív állapot módosítása
  (szüneteltetés a napló megtartásával).
- ``DELETE /archive/targets/{id}`` — cél törlése (a naplósorai megmaradnak).
- ``POST /archive/run`` — manuális archív futás (ugyanaz, amit az éjszakai
  háttérfeladat hív).
- ``GET /archive/captures`` — a letöltések naplója, szűrhetően.
- ``POST /archive/extract/run`` — tartalomkinyerés a még feldolgozatlan
  letöltésekből (4.2; az éjszakai feladat a crawl után ezt is futtatja).
- ``POST /archive/ocr/run`` — képi/PDF anyagok szövegesítése Tesseracttal
  (4.3; hiányzó Tesseract → 503).
- ``POST /archive/nlp/run`` — kulcsszó + entitás + téma annotálás (4.4;
  hiányzó modell → 503).
- ``POST /archive/index/run`` — Dublin Core + embedding indexelés (4.5).
- ``GET /archive/documents`` (+ ``/{id}``) — a kinyert szövegek + metaadat,
  NLP-annotációk és Dublin Core.
- ``GET /archive/search`` (+ ``/semantic``) — teljes szöveges / szemantikus
  keresés az archívumban (4.5), a katalógus-keresés mintájára.

A kezelő végpontok ``USER_MANAGE``-hez kötöttek (az archívum rendszer-
infrastruktúra, mint a tudásbázis-kezelés); a keresés és a dokumentum-nézet
(``/documents/{id}``) ``CATALOG_READ`` — az olvasói/kutatói irány, amelyre a
4.6 keresőfelület épül. A dokumentum-lista admin-nézet marad
(``USER_MANAGE``): a pipeline állapotát mutatja, kimenetel-státuszokkal.
"""

import json
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, HttpUrl

from archive import run_archive
from archive_index import run_indexing
from audit import (
    ARCHIVE_EXTRACT_RUN,
    ARCHIVE_INDEX_RUN,
    ARCHIVE_NLP_RUN,
    ARCHIVE_OCR_RUN,
    ARCHIVE_RUN,
    ARCHIVE_TARGET_CREATE,
    ARCHIVE_TARGET_DELETE,
    ARCHIVE_TARGET_UPDATE,
    ENTITY_ARCHIVE_TARGET,
    record_audit,
)
from db import get_pool
from deps import require_permission
from embeddings import Embedder, get_embedder
from extract import run_extraction
from knowledge import EmbeddingUnavailableError
from nlp import NLPEngine, NLPUnavailableError, get_nlp, run_nlp
from ocr import OCRUnavailableError, run_ocr
from routers.catalog import _query_vector

router = APIRouter(prefix="/archive", tags=["archive"])


class TargetCreate(BaseModel):
    url: HttpUrl
    title: str | None = Field(default=None, max_length=255)
    is_active: bool = True


class TargetUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    is_active: bool | None = None


class TargetResponse(BaseModel):
    id: str
    url: str
    title: str | None
    is_active: bool
    created_at: str


class CaptureResponse(BaseModel):
    """Egy letöltés naplósora (az `archive_captures` táblából)."""

    id: int
    target_id: str | None
    url: str
    status: str
    http_status: int | None
    content_type: str | None
    content_length: int | None
    warc_file: str | None
    warc_record_id: str | None
    error: str | None
    captured_at: str


class ArchiveRunResult(BaseModel):
    targets: int
    archived: int
    failed: int
    warc_file: str | None


class ExtractionRunResult(BaseModel):
    scanned: int
    extracted: int
    empty: int
    unsupported: int
    missing_warc: int


class OCRRunResult(BaseModel):
    scanned: int
    ocr: int
    text_layer: int
    empty: int
    missing_warc: int


class NLPRunResult(BaseModel):
    scanned: int
    annotated: int
    failed: int
    corpus: int
    topics_run: bool
    topics_assigned: int


class IndexRunResult(BaseModel):
    indexed: int


class ArchiveSearchResult(BaseModel):
    """Találat az archívumból — teljes szöveges kereséshez rangsorral."""

    id: str
    url: str
    title: str | None
    status: str
    rank: float
    extracted_at: str


class ArchiveSemanticResult(BaseModel):
    """Találat az archívumból — szemantikus kereséshez hasonlósági score-ral."""

    id: str
    url: str
    title: str | None
    status: str
    score: float
    extracted_at: str


class DocumentSummary(BaseModel):
    """Egy kinyert dokumentum összegzése (szövegtörzs nélkül)."""

    id: str
    capture_id: int
    url: str
    title: str | None
    status: str
    text_chars: int
    extracted_at: str


class DocumentResponse(DocumentSummary):
    """Teljes kinyert dokumentum: tiszta szöveg + metaadat + NLP-annotációk."""

    text: str | None
    metadata: dict | None
    keywords: list[dict] | None
    entities: list[dict] | None
    topic: dict | None
    dublin_core: dict | None


def _target_to_response(row) -> TargetResponse:
    return TargetResponse(
        id=str(row["id"]),
        url=row["url"],
        title=row["title"],
        is_active=row["is_active"],
        created_at=str(row["created_at"]),
    )


# --- Célok (URL-lista) -----------------------------------------------------

@router.post(
    "/targets",
    response_model=TargetResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_target(
    data: TargetCreate,
    user: dict = Depends(require_permission("USER_MANAGE")),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Új archiválandó URL felvétele a cél-listára."""
    try:
        row = await pool.fetchrow(
            """
            INSERT INTO archive_targets (url, title, is_active)
            VALUES ($1, $2, $3)
            RETURNING id, url, title, is_active, created_at
            """,
            str(data.url),
            data.title,
            data.is_active,
        )
    except asyncpg.UniqueViolationError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ez az URL már szerepel a cél-listán.",
        )
    await record_audit(
        pool,
        actor_user_id=user["id"],
        action=ARCHIVE_TARGET_CREATE,
        entity_type=ENTITY_ARCHIVE_TARGET,
        entity_id=row["id"],
        details={"url": row["url"]},
    )
    return _target_to_response(row)


@router.get(
    "/targets",
    response_model=list[TargetResponse],
    dependencies=[Depends(require_permission("USER_MANAGE"))],
)
async def list_targets(pool: asyncpg.Pool = Depends(get_pool)):
    """Az archiválandó célok listája."""
    rows = await pool.fetch(
        """
        SELECT id, url, title, is_active, created_at
        FROM archive_targets
        ORDER BY created_at
        """
    )
    return [_target_to_response(r) for r in rows]


@router.patch(
    "/targets/{target_id}",
    response_model=TargetResponse,
)
async def update_target(
    target_id: UUID,
    data: TargetUpdate,
    user: dict = Depends(require_permission("USER_MANAGE")),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Cél megnevezésének / aktív állapotának módosítása.

    Az ``is_active = false`` szünetelteti a cél archiválását a naplója
    megtartásával. (A nem küldött mező változatlan marad.)
    """
    row = await pool.fetchrow(
        """
        UPDATE archive_targets
        SET title = COALESCE($2, title), is_active = COALESCE($3, is_active)
        WHERE id = $1
        RETURNING id, url, title, is_active, created_at
        """,
        target_id,
        data.title,
        data.is_active,
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="A cél nem található."
        )
    await record_audit(
        pool,
        actor_user_id=user["id"],
        action=ARCHIVE_TARGET_UPDATE,
        entity_type=ENTITY_ARCHIVE_TARGET,
        entity_id=row["id"],
        details={"title": row["title"], "is_active": row["is_active"]},
    )
    return _target_to_response(row)


@router.delete(
    "/targets/{target_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_target(
    target_id: UUID,
    user: dict = Depends(require_permission("USER_MANAGE")),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Cél törlése. A hozzá tartozó naplósorok megmaradnak (target_id → NULL)."""
    row = await pool.fetchrow(
        "DELETE FROM archive_targets WHERE id = $1 RETURNING id, url", target_id
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="A cél nem található."
        )
    await record_audit(
        pool,
        actor_user_id=user["id"],
        action=ARCHIVE_TARGET_DELETE,
        entity_type=ENTITY_ARCHIVE_TARGET,
        entity_id=row["id"],
        details={"url": row["url"]},
    )


# --- Futás + napló ---------------------------------------------------------

@router.post(
    "/run",
    response_model=ArchiveRunResult,
)
async def run(
    user: dict = Depends(require_permission("USER_MANAGE")),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Archív futás manuális indítása (ugyanaz, amit az éjszakai háttérfeladat
    hív). Az aktív célok egy új WARC állományba töltődnek le; minden letöltés
    naplózódik, egy hibás URL nem állítja meg a futást."""
    result = await run_archive(pool)
    await record_audit(
        pool,
        actor_user_id=user["id"],
        action=ARCHIVE_RUN,
        details=result,
    )
    return result


@router.get(
    "/captures",
    response_model=list[CaptureResponse],
    dependencies=[Depends(require_permission("USER_MANAGE"))],
)
async def list_captures(
    target_id: UUID | None = Query(default=None),
    capture_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """A letöltések naplója (legfrissebb elöl), cél és állapot szerint szűrhetően."""
    conditions, args = [], []
    if target_id is not None:
        args.append(target_id)
        conditions.append(f"target_id = ${len(args)}")
    if capture_status is not None:
        args.append(capture_status)
        conditions.append(f"status = ${len(args)}")
    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    args.extend([limit, offset])
    rows = await pool.fetch(
        f"""
        SELECT id, target_id, url, status, http_status, content_type,
               content_length, warc_file, warc_record_id, error, captured_at
        FROM archive_captures
        {where}
        ORDER BY captured_at DESC, id DESC
        LIMIT ${len(args) - 1} OFFSET ${len(args)}
        """,
        *args,
    )
    return [
        CaptureResponse(
            id=r["id"],
            target_id=str(r["target_id"]) if r["target_id"] is not None else None,
            url=r["url"],
            status=r["status"],
            http_status=r["http_status"],
            content_type=r["content_type"],
            content_length=r["content_length"],
            warc_file=r["warc_file"],
            warc_record_id=r["warc_record_id"],
            error=r["error"],
            captured_at=str(r["captured_at"]),
        )
        for r in rows
    ]


# --- Tartalomkinyerés (4.2) --------------------------------------------------

def _document_fields(row) -> dict:
    return {
        "id": str(row["id"]),
        "capture_id": row["capture_id"],
        "url": row["url"],
        "title": row["title"],
        "status": row["status"],
        "text_chars": row["text_chars"],
        "extracted_at": str(row["extracted_at"]),
    }


@router.post(
    "/extract/run",
    response_model=ExtractionRunResult,
)
async def run_extract(
    user: dict = Depends(require_permission("USER_MANAGE")),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Tartalomkinyerés a még feldolgozatlan letöltésekből (ugyanaz, amit az
    éjszakai háttérfeladat futtat a crawl után). Idempotens: a már feldolgozott
    letöltések — az üres és nem-HTML kimenetelűek is — kimaradnak."""
    result = await run_extraction(pool)
    await record_audit(
        pool,
        actor_user_id=user["id"],
        action=ARCHIVE_EXTRACT_RUN,
        details=result,
    )
    return result


@router.post(
    "/ocr/run",
    response_model=OCRRunResult,
)
async def run_ocr_pass(
    user: dict = Depends(require_permission("USER_MANAGE")),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """A képi/PDF anyagok szövegesítése Tesseracttal (4.3; az éjszakai feladat
    a kinyerés után ezt is futtatja). A PDF-szövegréteg OCR nélkül kerül át
    (``text_layer``); a szkennelt oldal/kép Tesseracttal (``ocr``). Idempotens:
    csak a képi/PDF ``unsupported`` dokumentumok kerülnek sorra."""
    try:
        result = await run_ocr(pool)
    except OCRUnavailableError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Az OCR átmenetileg nem elérhető (Tesseract hiányzik).",
        )
    await record_audit(
        pool,
        actor_user_id=user["id"],
        action=ARCHIVE_OCR_RUN,
        details=result,
    )
    return result


@router.post(
    "/nlp/run",
    response_model=NLPRunResult,
)
async def run_nlp_pass(
    user: dict = Depends(require_permission("USER_MANAGE")),
    pool: asyncpg.Pool = Depends(get_pool),
    engine: NLPEngine = Depends(get_nlp),
):
    """Kulcsszó + entitás + téma annotálás (4.4; az éjszakai feladat az OCR
    után ezt is futtatja). A kulcsszó+entitás dokumentumonként idempotens; a
    témamodell a teljes korpuszon illeszkedik újra (küszöb alatt kimarad)."""
    try:
        result = await run_nlp(pool, engine=engine)
    except NLPUnavailableError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Az NLP-feldolgozás átmenetileg nem elérhető (modell hiányzik).",
        )
    await record_audit(
        pool,
        actor_user_id=user["id"],
        action=ARCHIVE_NLP_RUN,
        details=result,
    )
    return result


@router.post(
    "/index/run",
    response_model=IndexRunResult,
)
async def run_index_pass(
    user: dict = Depends(require_permission("USER_MANAGE")),
    pool: asyncpg.Pool = Depends(get_pool),
    embedder: Embedder = Depends(get_embedder),
):
    """Dublin Core + embedding indexelés (4.5; az éjszakai feladat az NLP után
    ezt is futtatja). Idempotens: az NLP-annotálás után a dokumentum
    újraindexelődik, hogy a kulcsszavak a Dublin Core-ba kerüljenek. A modell
    hiánya 503 — a már indexelt dokumentumok érintetlenek maradnak."""
    try:
        result = await run_indexing(pool, embedder)
    except EmbeddingUnavailableError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Az indexelés átmenetileg nem elérhető (embedding-modell).",
        )
    await record_audit(
        pool,
        actor_user_id=user["id"],
        action=ARCHIVE_INDEX_RUN,
        details=result,
    )
    return result


@router.get(
    "/search",
    response_model=list[ArchiveSearchResult],
    dependencies=[Depends(require_permission("CATALOG_READ"))],
)
async def search_archive(
    q: str = Query(min_length=1, description="Keresőkifejezés (cím / szöveg)"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Teljes szöveges keresés az archivált tartalmakban (4.5), a katalógus-
    keresés mintájára: ékezet-toleráns (``hungarian_unaccent``), a bemenetet a
    ``websearch_to_tsquery`` értelmezi, a rangsor a súlyozott ``search_vector``
    (cím > szöveg) alapján ``ts_rank``-kal készül."""
    if not q.strip():
        return []
    rows = await pool.fetch(
        """
        SELECT id, url, title, status, extracted_at,
               ts_rank(search_vector, query) AS rank
        FROM archive_documents,
             websearch_to_tsquery('hungarian_unaccent', $1) AS query
        WHERE search_vector @@ query
        ORDER BY rank DESC, extracted_at DESC
        LIMIT $2 OFFSET $3
        """,
        q,
        limit,
        offset,
    )
    return [
        ArchiveSearchResult(
            id=str(r["id"]),
            url=r["url"],
            title=r["title"],
            status=r["status"],
            rank=float(r["rank"]),
            extracted_at=str(r["extracted_at"]),
        )
        for r in rows
    ]


@router.get(
    "/search/semantic",
    response_model=list[ArchiveSemanticResult],
    dependencies=[Depends(require_permission("CATALOG_READ"))],
)
async def semantic_search_archive(
    q: str = Query(min_length=1, description="Jelentés szerinti keresőkifejezés"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    pool: asyncpg.Pool = Depends(get_pool),
    embedder: Embedder = Depends(get_embedder),
):
    """Szemantikus keresés az archívumban (4.5), a katalógus 2.4-es keresésének
    mintájára: a lekérdezés embeddingje → pgvector koszinusz-hasonlóság a
    dokumentum-vektorokon (``score = 1 - távolság``)."""
    if not q.strip():
        return []
    qvec = await _query_vector(embedder, q)
    rows = await pool.fetch(
        """
        SELECT id, url, title, status, extracted_at,
               1 - (embedding <=> $1::vector) AS score
        FROM archive_documents
        WHERE embedding IS NOT NULL
        ORDER BY embedding <=> $1::vector
        LIMIT $2 OFFSET $3
        """,
        qvec,
        limit,
        offset,
    )
    return [
        ArchiveSemanticResult(
            id=str(r["id"]),
            url=r["url"],
            title=r["title"],
            status=r["status"],
            score=float(r["score"]),
            extracted_at=str(r["extracted_at"]),
        )
        for r in rows
    ]


@router.get(
    "/documents",
    response_model=list[DocumentSummary],
    dependencies=[Depends(require_permission("USER_MANAGE"))],
)
async def list_documents(
    doc_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """A kinyert dokumentumok listája (legfrissebb elöl), állapot szerint
    szűrhetően — a szövegtörzs helyett annak hosszával."""
    conditions, args = [], []
    if doc_status is not None:
        args.append(doc_status)
        conditions.append(f"status = ${len(args)}")
    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    args.extend([limit, offset])
    rows = await pool.fetch(
        f"""
        SELECT id, capture_id, url, title, status,
               coalesce(length(text), 0) AS text_chars, extracted_at
        FROM archive_documents
        {where}
        ORDER BY extracted_at DESC, capture_id DESC
        LIMIT ${len(args) - 1} OFFSET ${len(args)}
        """,
        *args,
    )
    return [DocumentSummary(**_document_fields(r)) for r in rows]


@router.get(
    "/documents/{document_id}",
    response_model=DocumentResponse,
    dependencies=[Depends(require_permission("CATALOG_READ"))],
)
async def get_document(
    document_id: UUID,
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Egy kinyert dokumentum teljes tartalma: tiszta szöveg + metaadat +
    NLP-annotációk (kulcsszavak, entitások, téma — 4.4). ``CATALOG_READ``,
    mint a keresés: a 4.6 kutatói felület a találatból ide navigál."""
    row = await pool.fetchrow(
        """
        SELECT id, capture_id, url, title, status, text, metadata,
               keywords, entities, topic, dublin_core,
               coalesce(length(text), 0) AS text_chars, extracted_at
        FROM archive_documents
        WHERE id = $1
        """,
        document_id,
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="A dokumentum nem található."
        )

    def _jsonb(value):
        return json.loads(value) if isinstance(value, str) else value

    return DocumentResponse(
        **_document_fields(row),
        text=row["text"],
        metadata=_jsonb(row["metadata"]),
        keywords=_jsonb(row["keywords"]),
        entities=_jsonb(row["entities"]),
        topic=_jsonb(row["topic"]),
        dublin_core=_jsonb(row["dublin_core"]),
    )
