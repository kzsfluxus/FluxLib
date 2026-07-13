"""Szemantikus embedding (2.3) — katalógusrekordok vektorizálása.

Egy többnyelvű mondat-embedding modell (``sentence-transformers``,
alapértelmezetten ``paraphrase-multilingual-MiniLM-L12-v2`` → 384 dimenzió)
állítja elő a rekordok jelentés-vektorát; ez kerül a ``bibliographic_records.
embedding`` ``vector(384)`` oszlopba (pgvector). A 2.4 szemantikus keresés ezen
a vektoron végez hasonlósági lekérdezést.

**Tervezési elvek**

- A ``sentence_transformers`` import **lusta** (csak a tényleges modellbetöltéskor),
  hogy a modult importáló tesztek és a könnyű kódutak ne húzzák be a torch-ot.
- A modell **singleton** (``get_embedder``), és a tesztekben felülírható
  (``FastAPI dependency_overrides``) egy determinisztikus fake embedderre.
- A rekord-embedding írása **best-effort** (mint az audit): ha a modell nem
  elérhető vagy az inferencia elszáll, a fő művelet (rekord-létrehozás, import)
  zavartalanul folytatódik — a rekord embedding nélkül marad, és a backfill
  később pótolja.
- Az inferencia (CPU-igényes, blokkoló) ``asyncio.to_thread``-ben fut, hogy ne
  akassza meg az eseményhurkot.
"""

import asyncio
import logging
import os
from typing import Protocol

logger = logging.getLogger("embeddings")

EMBEDDING_DIM = 384
MODEL_NAME = os.environ.get(
    "EMBEDDING_MODEL",
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
)


def record_text(title: str, author: str | None = None, description: str | None = None) -> str:
    """A rekord embedding-bemenete: a jelentést hordozó mezők összefűzve."""
    parts = [p for p in (title, author, description) if p]
    return "\n".join(parts)


def to_vector_literal(vec) -> str:
    """Lebegőpontos lista → pgvector szövegliterál (``[0.1,0.2,...]``).

    Így ``$1::vector`` paraméterként mehet asyncpg-vel, külön típuskodek nélkül.
    """
    return "[" + ",".join(f"{float(x):.7g}" for x in vec) + "]"


def parse_vector(text: str) -> list[float]:
    """pgvector szövegliterál (``[0.1,0.2,...]``) → lebegőpontos lista.

    A :func:`to_vector_literal` párja: asyncpg típuskodek nélkül szövegként
    adja vissza a ``vector`` oszlopot, ezzel olvassuk vissza (3.1).
    """
    body = text.strip().strip("[]")
    return [float(x) for x in body.split(",")] if body else []


class Embedder(Protocol):
    """Egy szöveget fix hosszú vektorrá alakít."""

    def embed(self, text: str) -> list[float]:
        ...


class SentenceTransformerEmbedder:
    """Helyi ``sentence-transformers`` modell (lustán betöltve, normalizált)."""

    def __init__(self, model_name: str = MODEL_NAME):
        self._model_name = model_name
        self._model = None

    def _load(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer  # lusta import

            logger.info("Embedding-modell betöltése: %s", self._model_name)
            self._model = SentenceTransformer(self._model_name)
        return self._model

    def embed(self, text: str) -> list[float]:
        model = self._load()
        # normalize_embeddings=True → egységvektor, koszinusz-hasonlósághoz ideális.
        return model.encode(text, normalize_embeddings=True).tolist()


_embedder: Embedder | None = None


def get_embedder() -> Embedder:
    """FastAPI-függőség: a megosztott embedder (singleton).

    A tesztekben ``dependency_overrides`` egy determinisztikus fake-re cseréli,
    így ott nem töltődik be a valódi modell.
    """
    global _embedder
    if _embedder is None:
        _embedder = SentenceTransformerEmbedder()
    return _embedder


async def update_record_embedding(
    pool,
    embedder: Embedder,
    record_id,
    *,
    title: str,
    author: str | None = None,
    description: str | None = None,
) -> bool:
    """Egy rekord embeddingjének kiszámítása és mentése (best-effort).

    Visszatér: sikerült-e. Hiba esetén csak naplóz, nem dob — a hívó művelet
    nem bukhat el az embedding miatt.
    """
    try:
        text = record_text(title, author, description)
        if not text:
            return False
        vec = await asyncio.to_thread(embedder.embed, text)
        await pool.execute(
            "UPDATE bibliographic_records SET embedding = $1::vector WHERE id = $2",
            to_vector_literal(vec),
            record_id,
        )
        return True
    except Exception:  # noqa: BLE001 — az embedding sosem buktatja a fő műveletet
        logger.warning("Embedding sikertelen: record=%s", record_id, exc_info=True)
        return False


async def backfill_missing(pool, embedder: Embedder) -> dict:
    """Embedding pótlása minden olyan rekordhoz, ahol még hiányzik.

    Visszatér: ``{"processed", "embedded", "failed"}`` darabszámok.
    """
    rows = await pool.fetch(
        """
        SELECT id, title, author, description
        FROM bibliographic_records
        WHERE embedding IS NULL
        ORDER BY created_at
        """
    )
    embedded = 0
    failed = 0
    for r in rows:
        ok = await update_record_embedding(
            pool,
            embedder,
            r["id"],
            title=r["title"],
            author=r["author"],
            description=r["description"],
        )
        embedded += int(ok)
        failed += int(not ok)
    return {"processed": len(rows), "embedded": embedded, "failed": failed}
