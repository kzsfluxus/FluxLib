"""Katalógus (1.5) — bibliográfiai rekordok és könyvpéldányok CRUD-ja.

Két szint:

- **Bibliográfiai rekord** (``bibliographic_records``): cím szintű leírás
  (cím, szerző, ISBN, Dublin Core JSONB, eredeti MARC).
- **Könyvpéldány** (``book_instances``): fizikai darab, önálló ``barcode``,
  ``status`` (``available`` / ``on_loan`` / ``reserved`` / ``withdrawn`` /
  ``lost``), állapot és telephely (``branch_id``).

Egy címhez több példány tartozhat, mindegyik saját állapottal és vonalkóddal.

Jogosultságok: ``CATALOG_READ`` az olvasáshoz, ``CATALOG_WRITE`` a módosításhoz.
"""

import asyncio
import json
from datetime import date
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from audit import (
    ENTITY_INSTANCE,
    ENTITY_RECORD,
    INSTANCE_CREATE,
    INSTANCE_DELETE,
    INSTANCE_UPDATE,
    RECORD_CREATE,
    RECORD_DELETE,
    RECORD_UPDATE,
    record_audit,
)
from db import get_pool
from deps import require_permission
from embeddings import (
    Embedder,
    backfill_missing,
    get_embedder,
    to_vector_literal,
    update_record_embedding,
)

router = APIRouter(prefix="/catalog", tags=["catalog"])

INSTANCE_STATUS = "^(available|on_loan|reserved|withdrawn|lost)$"
INSTANCE_CONDITION = "^(new|good|worn|damaged)$"

_REC_COLUMNS = (
    "id, title, author, publisher, publication_year, isbn, language, "
    "description, dublin_core, marc_source, created_at, updated_at"
)
_INST_COLUMNS = (
    "id, bibliographic_record_id, barcode, branch_id, status, condition, acquired_at"
)
# A bibliográfiai oszlopok ``br.`` előtaggal — a hibrid JOIN-ban (2.5) az ``id``
# különben kétértelmű volna a fúziós CTE és a tábla között.
_REC_COLUMNS_BR = ", ".join(f"br.{c.strip()}" for c in _REC_COLUMNS.split(","))

# Reciprocal Rank Fusion állandó (2.5) — a szokásos k=60.
_RRF_K = 60


# --- Pydantic sémák: bibliográfiai rekord -------------------------------

class BibRecordCreate(BaseModel):
    title: str = Field(min_length=1)
    author: str | None = None
    publisher: str | None = None
    publication_year: int | None = Field(default=None, ge=0, le=2100)
    isbn: str | None = Field(default=None, max_length=20)
    language: str | None = Field(default=None, max_length=10)
    description: str | None = None
    dublin_core: dict | None = None
    marc_source: str | None = None


class BibRecordUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1)
    author: str | None = None
    publisher: str | None = None
    publication_year: int | None = Field(default=None, ge=0, le=2100)
    isbn: str | None = Field(default=None, max_length=20)
    language: str | None = Field(default=None, max_length=10)
    description: str | None = None
    dublin_core: dict | None = None
    marc_source: str | None = None


class BibRecordResponse(BaseModel):
    id: str
    title: str
    author: str | None
    publisher: str | None
    publication_year: int | None
    isbn: str | None
    language: str | None
    description: str | None
    dublin_core: dict | None
    marc_source: str | None
    created_at: str
    updated_at: str


# --- Pydantic sémák: könyvpéldány ---------------------------------------

class BookInstanceCreate(BaseModel):
    barcode: str = Field(min_length=1, max_length=255)
    branch_id: UUID | None = None
    status: str = Field(default="available", pattern=INSTANCE_STATUS)
    condition: str | None = Field(default=None, pattern=INSTANCE_CONDITION)
    acquired_at: date | None = None


class BookInstanceUpdate(BaseModel):
    barcode: str | None = Field(default=None, min_length=1, max_length=255)
    branch_id: UUID | None = None
    status: str | None = Field(default=None, pattern=INSTANCE_STATUS)
    condition: str | None = Field(default=None, pattern=INSTANCE_CONDITION)
    acquired_at: date | None = None


class BookInstanceResponse(BaseModel):
    id: str
    bibliographic_record_id: str
    barcode: str
    branch_id: str | None
    status: str
    condition: str | None
    acquired_at: date | None


class BibRecordDetail(BibRecordResponse):
    """Rekord a hozzá tartozó példányokkal — a cím→több példány nézethez."""

    instances: list[BookInstanceResponse]


class BibRecordSearchResult(BibRecordResponse):
    """Találati elem a teljes szöveges keresésből, relevancia-ponttal (2.1)."""

    rank: float


class BibRecordSemanticResult(BibRecordResponse):
    """Szemantikus találat: koszinusz-hasonlóság [0..1] (2.4)."""

    score: float


class BibRecordHybridResult(BibRecordResponse):
    """Hibrid találat: az FTS és a szemantikus rangsor RRF-fúziós pontja (2.5)."""

    score: float


# --- Pydantic sémák: fazettás böngészés (2.2) ---------------------------

class FacetBucket(BaseModel):
    """Egy fazetta-érték és a hozzá tartozó találatszám."""

    value: str
    count: int


class BrowseFacets(BaseModel):
    author: list[FacetBucket]
    publication_year: list[FacetBucket]
    language: list[FacetBucket]
    availability: list[FacetBucket]


class BrowseResponse(BaseModel):
    """Szűrt találati lista + a fazetták darabszámmal (2.2)."""

    total: int
    results: list[BibRecordResponse]
    facets: BrowseFacets


class BackfillResult(BaseModel):
    """Embedding-backfill eredménye (2.3)."""

    processed: int
    embedded: int
    failed: int


# --- Sor → válasz segédfüggvények ---------------------------------------

def _loads(value):
    """JSONB-mező normalizálása: asyncpg szövegként adja vissza, dict-té alakítjuk."""
    if isinstance(value, str):
        return json.loads(value)
    return value


def _uuid_or_none(value):
    return str(value) if value is not None else None


def _record_to_response(row) -> BibRecordResponse:
    return BibRecordResponse(
        id=str(row["id"]),
        title=row["title"],
        author=row["author"],
        publisher=row["publisher"],
        publication_year=row["publication_year"],
        isbn=row["isbn"],
        language=row["language"],
        description=row["description"],
        dublin_core=_loads(row["dublin_core"]),
        marc_source=row["marc_source"],
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def _instance_to_response(row) -> BookInstanceResponse:
    return BookInstanceResponse(
        id=str(row["id"]),
        bibliographic_record_id=str(row["bibliographic_record_id"]),
        barcode=row["barcode"],
        branch_id=_uuid_or_none(row["branch_id"]),
        status=row["status"],
        condition=row["condition"],
        acquired_at=row["acquired_at"],
    )


def _build_update(fields: dict, json_cols: set[str]) -> tuple[str, list]:
    """Dinamikus SET-lista a megadott mezőkből; a JSONB-oszlopok castolva.

    A ``dublin_core`` JSON-string formában megy a ``$n::jsonb`` paraméterbe.
    Visszatér: a ``"a = $1, b = $2"`` töredék és az érték-lista.
    """
    set_parts = []
    values = []
    for i, (name, value) in enumerate(fields.items(), start=1):
        if name in json_cols:
            set_parts.append(f"{name} = ${i}::jsonb")
            values.append(json.dumps(value) if value is not None else None)
        else:
            set_parts.append(f"{name} = ${i}")
            values.append(value)
    return ", ".join(set_parts), values


# Egy példány akkor "elérhető", ha van legalább egy `available` állapotú darabja.
_AVAILABLE_EXISTS = (
    "EXISTS (SELECT 1 FROM book_instances bi "
    "WHERE bi.bibliographic_record_id = br.id AND bi.status = 'available')"
)


def _browse_conditions(
    *, author, publication_year, language, availability, q, exclude=None
) -> tuple[list[str], list]:
    """A böngészés szűrőfeltételei pozicionális paraméterekkel.

    A fazettánál a saját dimenzió kihagyható (``exclude``), hogy a fazetta a
    *többi* aktív szűrő mellett mutassa az összes választható értéket — ettől
    marad böngészhető a katalógus akkor is, ha az adott dimenzióban már szűrtünk.
    A ``q`` (FTS) nem fazetta, hanem mindig érvényes keresési megszorítás.
    """
    conds: list[str] = []
    params: list = []

    def p(value) -> str:
        params.append(value)
        return f"${len(params)}"

    if author and exclude != "author":
        conds.append(f"br.author = {p(author)}")
    if publication_year is not None and exclude != "publication_year":
        conds.append(f"br.publication_year = {p(publication_year)}")
    if language and exclude != "language":
        conds.append(f"br.language = {p(language)}")
    if q and q.strip():
        conds.append(
            f"br.search_vector @@ websearch_to_tsquery('hungarian_unaccent', {p(q)})"
        )
    if availability and exclude != "availability":
        conds.append(_AVAILABLE_EXISTS if availability == "available"
                     else f"NOT {_AVAILABLE_EXISTS}")
    return conds, params


def _where(conds: list[str]) -> str:
    return ("WHERE " + " AND ".join(conds)) if conds else ""


def _facet_buckets(rows) -> list[FacetBucket]:
    """Fazetta-sorok (``value``/``count``) → ``FacetBucket`` lista; a ``value``
    egységesen szöveg (az évszám is)."""
    return [
        FacetBucket(value=str(r["value"]), count=r["count"])
        for r in rows
        if r["value"] is not None
    ]


# ========================================================================
# Bibliográfiai rekordok
# ========================================================================

@router.post(
    "/records",
    response_model=BibRecordResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_record(
    data: BibRecordCreate,
    user: dict = Depends(require_permission("CATALOG_WRITE")),
    pool: asyncpg.Pool = Depends(get_pool),
    embedder: Embedder = Depends(get_embedder),
):
    """Új bibliográfiai (cím szintű) rekord rögzítése."""
    row = await pool.fetchrow(
        f"""
        INSERT INTO bibliographic_records
            (title, author, publisher, publication_year, isbn, language,
             description, dublin_core, marc_source)
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8::jsonb, $9)
        RETURNING {_REC_COLUMNS}
        """,
        data.title,
        data.author,
        data.publisher,
        data.publication_year,
        data.isbn,
        data.language,
        data.description,
        json.dumps(data.dublin_core) if data.dublin_core is not None else None,
        data.marc_source,
    )
    await record_audit(
        pool,
        actor_user_id=user["id"],
        action=RECORD_CREATE,
        entity_type=ENTITY_RECORD,
        entity_id=row["id"],
        details={"title": row["title"]},
    )
    # Szemantikus embedding (2.3) — best-effort, a backfill később pótolja.
    await update_record_embedding(
        pool, embedder, row["id"],
        title=row["title"], author=row["author"], description=row["description"],
    )
    return _record_to_response(row)


@router.get(
    "/records",
    response_model=list[BibRecordResponse],
    dependencies=[Depends(require_permission("CATALOG_READ"))],
)
async def list_records(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Bibliográfiai rekordok lapozható listája (legutóbb létrehozott elöl)."""
    rows = await pool.fetch(
        f"""
        SELECT {_REC_COLUMNS} FROM bibliographic_records
        ORDER BY created_at DESC
        LIMIT $1 OFFSET $2
        """,
        limit,
        offset,
    )
    return [_record_to_response(r) for r in rows]


@router.get(
    "/search",
    response_model=list[BibRecordSearchResult],
    dependencies=[Depends(require_permission("CATALOG_READ"))],
)
async def search_records(
    q: str = Query(min_length=1, description="Keresőkifejezés (cím / szerző / leírás)"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Teljes szöveges keresés a katalógusban, relevancia szerint rangsorolva.

    A keresés ékezet-toleráns (``hungarian_unaccent`` konfiguráció): az
    "arvizturo" megtalálja az "árvíztűrő"-t és fordítva. A felhasználói
    bemenetet a ``websearch_to_tsquery`` értelmezi (idézőjeles kifejezés,
    ``or``, ``-`` kizárás), így nem dob hibát rosszul formált lekérdezésre.
    A rangsor a súlyozott ``search_vector`` (cím > szerző > leírás) alapján
    ``ts_rank``-kal készül.
    """
    if not q.strip():
        return []
    rows = await pool.fetch(
        f"""
        SELECT {_REC_COLUMNS}, ts_rank(search_vector, query) AS rank
        FROM bibliographic_records,
             websearch_to_tsquery('hungarian_unaccent', $1) AS query
        WHERE search_vector @@ query
        ORDER BY rank DESC, created_at DESC
        LIMIT $2 OFFSET $3
        """,
        q,
        limit,
        offset,
    )
    return [
        BibRecordSearchResult(
            **_record_to_response(r).model_dump(), rank=float(r["rank"])
        )
        for r in rows
    ]


async def _query_vector(embedder: Embedder, q: str) -> str:
    """A keresőkifejezés embeddingje pgvector-literálként (2.4/2.5).

    Ha a modell nem elérhető vagy az inferencia elszáll, 503-at adunk — a
    szemantikus/hibrid keresés ilyenkor érdemben nem szolgálható ki.
    """
    try:
        vec = await asyncio.to_thread(embedder.embed, q)
    except Exception:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="A szemantikus keresés átmenetileg nem elérhető.",
        )
    return to_vector_literal(vec)


@router.get(
    "/search/semantic",
    response_model=list[BibRecordSemanticResult],
    dependencies=[Depends(require_permission("CATALOG_READ"))],
)
async def semantic_search(
    q: str = Query(min_length=1, description="Jelentés szerinti keresőkifejezés"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    pool: asyncpg.Pool = Depends(get_pool),
    embedder: Embedder = Depends(get_embedder),
):
    """Szemantikus keresés: a lekérdezés embeddingje → pgvector koszinusz-
    hasonlóság (2.4).

    A normalizált vektorokon a ``<=>`` koszinusz-távolság szerint rendezünk; a
    ``score`` a hasonlóság (``1 - távolság``, [0..1]). Jelentés szerinti
    találatokat ad, nem csak kulcsszó-egyezést.
    """
    if not q.strip():
        return []
    qvec = await _query_vector(embedder, q)
    rows = await pool.fetch(
        f"""
        SELECT {_REC_COLUMNS}, 1 - (embedding <=> $1::vector) AS score
        FROM bibliographic_records
        WHERE embedding IS NOT NULL
        ORDER BY embedding <=> $1::vector
        LIMIT $2 OFFSET $3
        """,
        qvec,
        limit,
        offset,
    )
    return [
        BibRecordSemanticResult(
            **_record_to_response(r).model_dump(), score=float(r["score"])
        )
        for r in rows
    ]


@router.get(
    "/search/hybrid",
    response_model=list[BibRecordHybridResult],
    dependencies=[Depends(require_permission("CATALOG_READ"))],
)
async def hybrid_search(
    q: str = Query(min_length=1, description="Keresőkifejezés (kulcsszó + jelentés)"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    pool: asyncpg.Pool = Depends(get_pool),
    embedder: Embedder = Depends(get_embedder),
):
    """Hibrid keresés: az FTS és a szemantikus rangsor összefésülése egyetlen,
    súlyozott listába **Reciprocal Rank Fusion**-nel (2.5).

    Mindkét keresés a saját rangsorát adja; egy rekord pontja a két listában
    elfoglalt helyéből ``sum(1 / (k + rang))`` (k=60). Az RRF nem igényli a
    pontszámok normalizálását, és robusztusan jobb relevanciát ad, mint külön-
    külön az FTS vagy a szemantikus lista.
    """
    if not q.strip():
        return []
    qvec = await _query_vector(embedder, q)
    rows = await pool.fetch(
        f"""
        WITH fts AS (
            SELECT id, row_number() OVER (
                ORDER BY ts_rank(search_vector, query) DESC) AS rnk
            FROM bibliographic_records,
                 websearch_to_tsquery('hungarian_unaccent', $1) AS query
            WHERE search_vector @@ query
            LIMIT 100
        ),
        sem AS (
            SELECT id, row_number() OVER (ORDER BY embedding <=> $2::vector) AS rnk
            FROM bibliographic_records
            WHERE embedding IS NOT NULL
            ORDER BY embedding <=> $2::vector
            LIMIT 100
        ),
        fused AS (
            SELECT id, sum(1.0 / ($3 + rnk)) AS score
            FROM (SELECT id, rnk FROM fts UNION ALL SELECT id, rnk FROM sem) u
            GROUP BY id
        )
        SELECT {_REC_COLUMNS_BR}, f.score
        FROM fused f JOIN bibliographic_records br ON br.id = f.id
        ORDER BY f.score DESC, br.title
        LIMIT $4 OFFSET $5
        """,
        q,
        qvec,
        _RRF_K,
        limit,
        offset,
    )
    return [
        BibRecordHybridResult(
            **_record_to_response(r).model_dump(), score=float(r["score"])
        )
        for r in rows
    ]


@router.get(
    "/browse",
    response_model=BrowseResponse,
    dependencies=[Depends(require_permission("CATALOG_READ"))],
)
async def browse_records(
    author: str | None = Query(default=None),
    publication_year: int | None = Query(default=None, ge=0, le=2100),
    language: str | None = Query(default=None, max_length=10),
    availability: str | None = Query(default=None, pattern="^(available|unavailable)$"),
    q: str | None = Query(default=None, description="Opcionális FTS-szűrés"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Fazettás böngészés: szűrés szerző / kiadási év / nyelv / elérhetőség
    szerint, opcionális teljes szöveges szűréssel, fazetta-darabszámokkal.

    A találati lista az összes aktív szűrőt alkalmazza; minden fazetta a *saját*
    dimenziója nélkül számol (lásd :func:`_browse_conditions`), így a felhasználó
    a már kiválasztott érték mellett is látja a többi lehetőséget és a számukat.
    """
    kwargs = dict(
        author=author,
        publication_year=publication_year,
        language=language,
        availability=availability,
        q=q,
    )

    # Találati lista + összesen (minden szűrővel).
    conds, params = _browse_conditions(**kwargs)
    where = _where(conds)
    total = await pool.fetchval(
        f"SELECT count(*) AS total FROM bibliographic_records br {where}", *params
    )
    rows = await pool.fetch(
        f"""
        SELECT {_REC_COLUMNS} FROM bibliographic_records br {where}
        ORDER BY title
        LIMIT ${len(params) + 1} OFFSET ${len(params) + 2}
        """,
        *params,
        limit,
        offset,
    )

    # Fazetták — mindegyik a saját dimenziója nélkül.
    async def facet(field: str, expr: str, group: str, order: str):
        f_conds, f_params = _browse_conditions(**kwargs, exclude=field)
        f_rows = await pool.fetch(
            f"""
            SELECT {expr} AS value, count(*) AS count
            FROM bibliographic_records br {_where(f_conds)}
            GROUP BY {group}
            ORDER BY {order}
            LIMIT 50
            """,
            *f_params,
        )
        return _facet_buckets(f_rows)

    facets = BrowseFacets(
        author=await facet("author", "br.author", "br.author",
                           "count(*) DESC, br.author"),
        publication_year=await facet("publication_year", "br.publication_year",
                                     "br.publication_year", "br.publication_year DESC"),
        language=await facet("language", "br.language", "br.language",
                             "count(*) DESC, br.language"),
        availability=await facet(
            "availability",
            f"(CASE WHEN {_AVAILABLE_EXISTS} THEN 'available' ELSE 'unavailable' END)",
            "1", "value",
        ),
    )
    return BrowseResponse(
        total=total or 0,
        results=[_record_to_response(r) for r in rows],
        facets=facets,
    )


@router.get(
    "/records/{record_id}",
    response_model=BibRecordDetail,
    dependencies=[Depends(require_permission("CATALOG_READ"))],
)
async def get_record(
    record_id: UUID,
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Egy rekord a hozzá tartozó összes példánnyal."""
    row = await pool.fetchrow(
        f"SELECT {_REC_COLUMNS} FROM bibliographic_records WHERE id = $1", record_id
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Rekord nem található."
        )
    instances = await pool.fetch(
        f"""
        SELECT {_INST_COLUMNS} FROM book_instances
        WHERE bibliographic_record_id = $1
        ORDER BY barcode
        """,
        record_id,
    )
    base = _record_to_response(row)
    return BibRecordDetail(
        **base.model_dump(),
        instances=[_instance_to_response(i) for i in instances],
    )


@router.patch(
    "/records/{record_id}",
    response_model=BibRecordResponse,
)
async def update_record(
    record_id: UUID,
    data: BibRecordUpdate,
    user: dict = Depends(require_permission("CATALOG_WRITE")),
    pool: asyncpg.Pool = Depends(get_pool),
    embedder: Embedder = Depends(get_embedder),
):
    """Bibliográfiai rekord részleges módosítása."""
    fields = data.model_dump(exclude_unset=True)
    if not fields:
        existing = await pool.fetchrow(
            f"SELECT {_REC_COLUMNS} FROM bibliographic_records WHERE id = $1",
            record_id,
        )
        if existing is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Rekord nem található."
            )
        return _record_to_response(existing)

    set_sql, values = _build_update(fields, json_cols={"dublin_core"})
    values.append(record_id)
    row = await pool.fetchrow(
        f"""
        UPDATE bibliographic_records
        SET {set_sql}, updated_at = now()
        WHERE id = ${len(values)}
        RETURNING {_REC_COLUMNS}
        """,
        *values,
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Rekord nem található."
        )
    await record_audit(
        pool,
        actor_user_id=user["id"],
        action=RECORD_UPDATE,
        entity_type=ENTITY_RECORD,
        entity_id=record_id,
        details={"changed": sorted(fields)},
    )
    # Ha a jelentést hordozó mező változott, frissítjük az embeddinget (2.3).
    if fields.keys() & {"title", "author", "description"}:
        await update_record_embedding(
            pool, embedder, record_id,
            title=row["title"], author=row["author"], description=row["description"],
        )
    return _record_to_response(row)


@router.delete(
    "/records/{record_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_record(
    record_id: UUID,
    user: dict = Depends(require_permission("CATALOG_WRITE")),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Rekord törlése — csak ha nincs hozzá példány (különben 409)."""
    instance_count = await pool.fetchval(
        "SELECT count(*) FROM book_instances WHERE bibliographic_record_id = $1",
        record_id,
    )
    if instance_count:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A rekord nem törölhető, amíg tartozik hozzá példány.",
        )
    row = await pool.fetchrow(
        "DELETE FROM bibliographic_records WHERE id = $1 RETURNING id", record_id
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Rekord nem található."
        )
    await record_audit(
        pool,
        actor_user_id=user["id"],
        action=RECORD_DELETE,
        entity_type=ENTITY_RECORD,
        entity_id=record_id,
    )


@router.post(
    "/embeddings/backfill",
    response_model=BackfillResult,
)
async def backfill_embeddings(
    user: dict = Depends(require_permission("CATALOG_WRITE")),
    pool: asyncpg.Pool = Depends(get_pool),
    embedder: Embedder = Depends(get_embedder),
):
    """Hiányzó szemantikus embeddingek visszamenőleges pótlása (2.3).

    Minden ``embedding IS NULL`` rekordhoz kiszámítja és elmenti a vektort.
    Best-effort: az egyenként sikertelen rekordok a ``failed`` számba kerülnek,
    a futás nem szakad meg. (A modell első hívása betölti a modellt, ami lassú.)
    """
    return BackfillResult(**await backfill_missing(pool, embedder))


# ========================================================================
# Könyvpéldányok
# ========================================================================

@router.post(
    "/records/{record_id}/instances",
    response_model=BookInstanceResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_instance(
    record_id: UUID,
    data: BookInstanceCreate,
    user: dict = Depends(require_permission("CATALOG_WRITE")),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Új fizikai példány felvétele egy címhez (egyedi vonalkóddal)."""
    record = await pool.fetchrow(
        "SELECT id FROM bibliographic_records WHERE id = $1", record_id
    )
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Rekord nem található."
        )
    try:
        row = await pool.fetchrow(
            f"""
            INSERT INTO book_instances
                (bibliographic_record_id, barcode, branch_id, status,
                 condition, acquired_at)
            VALUES ($1, $2, $3, $4, $5, $6)
            RETURNING {_INST_COLUMNS}
            """,
            record_id,
            data.barcode,
            data.branch_id,
            data.status,
            data.condition,
            data.acquired_at,
        )
    except asyncpg.UniqueViolationError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ez a vonalkód már létezik.",
        )
    except asyncpg.ForeignKeyViolationError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A megadott telephely (branch_id) nem létezik.",
        )
    await record_audit(
        pool,
        actor_user_id=user["id"],
        action=INSTANCE_CREATE,
        entity_type=ENTITY_INSTANCE,
        entity_id=row["id"],
        details={"barcode": row["barcode"], "record_id": str(record_id)},
    )
    return _instance_to_response(row)


@router.get(
    "/records/{record_id}/instances",
    response_model=list[BookInstanceResponse],
    dependencies=[Depends(require_permission("CATALOG_READ"))],
)
async def list_instances(
    record_id: UUID,
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Egy címhez tartozó példányok listája."""
    rows = await pool.fetch(
        f"""
        SELECT {_INST_COLUMNS} FROM book_instances
        WHERE bibliographic_record_id = $1
        ORDER BY barcode
        """,
        record_id,
    )
    return [_instance_to_response(r) for r in rows]


@router.get(
    "/instances/{instance_id}",
    response_model=BookInstanceResponse,
    dependencies=[Depends(require_permission("CATALOG_READ"))],
)
async def get_instance(
    instance_id: UUID,
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Egy példány lekérdezése azonosító alapján."""
    row = await pool.fetchrow(
        f"SELECT {_INST_COLUMNS} FROM book_instances WHERE id = $1", instance_id
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Példány nem található."
        )
    return _instance_to_response(row)


@router.patch(
    "/instances/{instance_id}",
    response_model=BookInstanceResponse,
)
async def update_instance(
    instance_id: UUID,
    data: BookInstanceUpdate,
    user: dict = Depends(require_permission("CATALOG_WRITE")),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Példány módosítása (állapot, telephely, vonalkód, beszerzés)."""
    fields = data.model_dump(exclude_unset=True)
    if not fields:
        existing = await pool.fetchrow(
            f"SELECT {_INST_COLUMNS} FROM book_instances WHERE id = $1", instance_id
        )
        if existing is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Példány nem található."
            )
        return _instance_to_response(existing)

    set_sql, values = _build_update(fields, json_cols=set())
    values.append(instance_id)
    try:
        row = await pool.fetchrow(
            f"""
            UPDATE book_instances SET {set_sql}
            WHERE id = ${len(values)}
            RETURNING {_INST_COLUMNS}
            """,
            *values,
        )
    except asyncpg.UniqueViolationError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ez a vonalkód már létezik.",
        )
    except asyncpg.ForeignKeyViolationError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A megadott telephely (branch_id) nem létezik.",
        )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Példány nem található."
        )
    await record_audit(
        pool,
        actor_user_id=user["id"],
        action=INSTANCE_UPDATE,
        entity_type=ENTITY_INSTANCE,
        entity_id=instance_id,
        details={"changed": sorted(fields)},
    )
    return _instance_to_response(row)


@router.delete(
    "/instances/{instance_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_instance(
    instance_id: UUID,
    user: dict = Depends(require_permission("CATALOG_WRITE")),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Példány törlése — ha kölcsönzés hivatkozik rá, 409."""
    try:
        row = await pool.fetchrow(
            "DELETE FROM book_instances WHERE id = $1 RETURNING id", instance_id
        )
    except asyncpg.ForeignKeyViolationError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A példány nem törölhető, mert kölcsönzés hivatkozik rá.",
        )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Példány nem található."
        )
    await record_audit(
        pool,
        actor_user_id=user["id"],
        action=INSTANCE_DELETE,
        entity_type=ENTITY_INSTANCE,
        entity_id=instance_id,
    )
