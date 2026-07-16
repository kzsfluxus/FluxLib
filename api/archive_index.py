"""Metaadat + indexelés (4.5) — az archívum kereshetővé tétele.

Két lépésben zárkózik fel az archívum a katalógushoz:

- **Dublin Core**: az AI-metaadat — a trafilatura mezői (szerző, dátum,
  nyelv …) és az NLP-annotációk (kulcsszavak, entitások, téma) — DCMI-elemekké
  képződik le, a MARC-import ``dublin_core``-jával azonos formában (minden
  elem lista, az üresek kimaradnak; :func:`marc.record_to_dublin_core`).
- **Embedding**: a 2.3-as pipeline modellje (``get_embedder``) a dokumentum
  jelentés-vektorát a cím + kulcsszavak + szövegkezdet alapján számítja —
  ugyanaz a vektortér, mint a katalógusé, HNSW koszinusz-indexszel.

Az indexelés idempotens: az ``indexed_at`` jelzi a feldolgozottságot, és az
NLP-annotálás után (``nlp_at > indexed_at``) a dokumentum automatikusan
újraindexelődik, hogy a kulcsszavak a Dublin Core-ba (és az embedding-
bemenetbe) kerüljenek. Az embedding-hiba a tudásbázis-betöltés mintáját
követi (nem best-effort): a modell nélkül az indexelés értelmetlen, ezért
:class:`knowledge.EmbeddingUnavailableError` (router → 503) — a már
indexelt dokumentumok érintetlenek maradnak.

A teljes szöveges keresést (generált ``search_vector``) az adatbázis viszi;
ennek a modulnak csak a Dublin Core + embedding a dolga.
"""

import asyncio
import json
import logging

from embeddings import Embedder, to_vector_literal
from knowledge import EmbeddingUnavailableError

logger = logging.getLogger("archive_index")

# Az embedding-bemenetbe kerülő szövegkezdet hossza. A modell amúgy is rövid
# szekvenciát lát; a cím + kulcsszavak hordozzák a lényeget.
EMBED_TEXT_CHARS = 1000

# A térbeli lefedettségként (DCMI coverage) kezelt entitás-címkék.
_SPATIAL_LABELS = {"LOC", "GPE"}


def to_dublin_core(
    *,
    url: str,
    title: str | None,
    metadata: dict | None,
    keywords: list[dict] | None,
    entities: list[dict] | None,
    topic: dict | None,
) -> dict:
    """Az AI-metaadat Dublin Core (DCMI) leképezése — csak a kitöltött elemekkel.

    Minden elem lista (a DCMI-elemek ismételhetők), az üresek kimaradnak —
    a :func:`marc.record_to_dublin_core` formátumával megegyezően.
    """
    meta = metadata or {}
    dc: dict[str, list[str]] = {}

    def put(key: str, values: list) -> None:
        cleaned = [v for v in values if v]
        if cleaned:
            dc[key] = cleaned

    put("title", [title])
    put("creator", [meta.get("author")])
    put("date", [meta.get("date")])
    put("language", [meta.get("language")])
    put("publisher", [meta.get("sitename")])
    put("description", [meta.get("excerpt")])
    put("identifier", [url])
    put("source", [meta.get("hostname")])
    put("format", [meta.get("content_type")])
    put("type", ["Text"])

    # Tárgyszavak: a súlyozott kulcsszavak, kiegészítve a téma szavaival
    # (ismétlés nélkül, sorrendtartóan).
    subjects: list[str] = [k["keyword"] for k in (keywords or []) if k.get("keyword")]
    for word in (topic or {}).get("words", []):
        if word and word not in subjects:
            subjects.append(word)
    put("subject", subjects)

    # Térbeli lefedettség: a hely-típusú névelemek.
    put(
        "coverage",
        [
            e["text"]
            for e in (entities or [])
            if e.get("label") in _SPATIAL_LABELS and e.get("text")
        ],
    )
    return dc


def embedding_text(
    title: str | None, keywords: list[dict] | None, text: str | None
) -> str:
    """A dokumentum embedding-bemenete: cím + kulcsszavak + szövegkezdet.

    A :func:`embeddings.record_text` megfelelője az archívumra: a jelentést
    hordozó részek összefűzve.
    """
    keyword_line = ", ".join(
        k["keyword"] for k in (keywords or []) if k.get("keyword")
    )
    parts = [title, keyword_line, (text or "")[:EMBED_TEXT_CHARS]]
    return "\n".join(p for p in parts if p)


def _jsonb(value):
    """asyncpg a JSONB-t szövegként adja — egységesen dict/list lesz belőle."""
    return json.loads(value) if isinstance(value, str) else value


async def run_indexing(pool, embedder: Embedder) -> dict:
    """A még nem (vagy elavultan) indexelt dokumentumok feldolgozása.

    Sorra kerül minden szöveges dokumentum, amelynek nincs ``indexed_at``-ja,
    vagy amelyet az indexelés után annotált az NLP (``nlp_at > indexed_at``).
    A Dublin Core és az embedding együtt, egy UPDATE-ben íródik. Az embedding-
    hiba :class:`EmbeddingUnavailableError`-ként terjed tovább — a futás
    megszakad, a korábban indexelt dokumentumok érintetlenek.

    Visszatérés: ``{"indexed": <darab>}``.
    """
    rows = await pool.fetch(
        """
        SELECT id, url, title, text, metadata, keywords, entities, topic
        FROM archive_documents
        WHERE status IN ('extracted', 'ocr') AND text IS NOT NULL
          AND (indexed_at IS NULL
               OR (nlp_at IS NOT NULL AND nlp_at > indexed_at))
        ORDER BY extracted_at
        """
    )
    indexed = 0
    for row in rows:
        keywords = _jsonb(row["keywords"])
        dc = to_dublin_core(
            url=row["url"],
            title=row["title"],
            metadata=_jsonb(row["metadata"]),
            keywords=keywords,
            entities=_jsonb(row["entities"]),
            topic=_jsonb(row["topic"]),
        )
        try:
            vec = await asyncio.to_thread(
                embedder.embed, embedding_text(row["title"], keywords, row["text"])
            )
        except Exception as exc:  # noqa: BLE001 — modell nélkül nincs indexelés
            raise EmbeddingUnavailableError(str(exc)) from exc
        await pool.execute(
            """
            UPDATE archive_documents
            SET dublin_core = $2::jsonb, embedding = $3::vector, indexed_at = now()
            WHERE id = $1
            """,
            row["id"],
            json.dumps(dc),
            to_vector_literal(vec),
        )
        indexed += 1

    summary = {"indexed": indexed}
    logger.info("Indexelő futás kész: %s", summary)
    return summary
