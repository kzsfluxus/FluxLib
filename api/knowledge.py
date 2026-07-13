"""RAG tudásbázis (3.4) — szövegek darabolása, embeddingelése, keresése.

Szabályzat / GYIK / nyitvatartás jellegű dokumentumok kerülnek ide: a szöveg
bekezdés-határok mentén darabokra (chunk) esik, minden darab a 2.3-as
többnyelvű modellel embeddingelődik a ``knowledge_chunks`` táblába (pgvector).
A keresés koszinusz-hasonlósággal ad vissza darabokat **forrásmegjelöléssel**
(``source`` + ``title`` + ``chunk_index``) — a 3.5 RAG-chatbot erre épül.

**Tervezési elvek**

- A darabolás tiszta, determinisztikus függvény (:func:`chunk_text`):
  bekezdéseket gyűjt legfeljebb ``KNOWLEDGE_CHUNK_CHARS`` hosszú darabokba,
  a túl hosszú bekezdést szóhatáron vágja. Bekezdés-határon darabolva a
  darabok önmagukban is értelmes szövegek maradnak.
- Az ingest a rekord-embeddingekkel ellentétben **nem** best-effort: egy
  embedding nélküli darab láthatatlan a keresésnek, ezért hibánál az ingest
  elszáll (a router 503-ra fordítja). A vektorok a régi tartalom törlése
  *előtt* készülnek el — ha a modell nem elérhető, a meglévő tudásbázis
  érintetlen marad.
- Az ingest forrásonként idempotens: ugyanazzal a ``source``-szal újratöltve
  a régi darabok törlődnek, az újak kerülnek a helyükre.
"""

import asyncio
import os
import re

from embeddings import Embedder, to_vector_literal

# Egy tudásbázis-darab célhossza karakterben (env-ből hangolható).
KNOWLEDGE_CHUNK_CHARS = int(os.environ.get("KNOWLEDGE_CHUNK_CHARS", "1000"))


class EmbeddingUnavailableError(RuntimeError):
    """Az embedding-modell nem elérhető — az ingest nem végezhető el.

    Külön típus, hogy a router csak ezt fordítsa 503-ra; egy DB-hiba ne
    álcázza magát modell-hiánynak.
    """


def chunk_text(text: str, max_chars: int = KNOWLEDGE_CHUNK_CHARS) -> list[str]:
    """Szöveg darabolása bekezdés-határok mentén, legfeljebb ``max_chars``-os
    darabokba.

    Az üres bemenet üres listát ad. A ``max_chars``-nál hosszabb bekezdés
    szóhatáron (annak híján keményen) törik el.
    """
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    current = ""
    for paragraph in paragraphs:
        # Túl hosszú bekezdés: szóhatáron vágva önálló darabokra esik.
        while len(paragraph) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            cut = paragraph.rfind(" ", 0, max_chars + 1)
            cut = cut if cut > 0 else max_chars
            chunks.append(paragraph[:cut].strip())
            paragraph = paragraph[cut:].strip()
        if not paragraph:
            continue
        if not current:
            current = paragraph
        elif len(current) + 2 + len(paragraph) <= max_chars:
            current += "\n\n" + paragraph
        else:
            chunks.append(current)
            current = paragraph
    if current:
        chunks.append(current)
    return chunks


async def ingest_document(
    pool,
    embedder: Embedder,
    *,
    source: str,
    text: str,
    title: str | None = None,
) -> dict:
    """Egy dokumentum darabolása, embeddingelése és (újra)betöltése.

    Forrásonként idempotens: a ``source`` régi darabjait lecseréli. A vektorok
    a törlés *előtt* készülnek — :class:`EmbeddingUnavailableError` esetén a
    meglévő tartalom érintetlen marad; üres (darabolhatatlan) szövegnél sem
    törlünk, csak 0 darabot jelzünk.

    Visszatér: ``{"source", "chunks"}``.
    """
    chunks = chunk_text(text)
    if not chunks:
        return {"source": source, "chunks": 0}
    try:
        vectors = [
            await asyncio.to_thread(embedder.embed, chunk) for chunk in chunks
        ]
    except Exception as exc:  # noqa: BLE001 — modell-hiba, a hívó 503-ra fordítja
        raise EmbeddingUnavailableError(str(exc)) from exc
    await pool.execute("DELETE FROM knowledge_chunks WHERE source = $1", source)
    for index, (chunk, vector) in enumerate(zip(chunks, vectors)):
        await pool.execute(
            """
            INSERT INTO knowledge_chunks (source, title, chunk_index, content, embedding)
            VALUES ($1, $2, $3, $4, $5::vector)
            """,
            source,
            title,
            index,
            chunk,
            to_vector_literal(vector),
        )
    return {"source": source, "chunks": len(chunks)}


async def search_chunks(pool, query_vector: str, limit: int):
    """A lekérdezés-vektorhoz legközelebbi darabok, forrásmegjelöléssel."""
    return await pool.fetch(
        """
        SELECT id, source, title, chunk_index, content,
               1 - (embedding <=> $1::vector) AS score
        FROM knowledge_chunks
        WHERE embedding IS NOT NULL
        ORDER BY embedding <=> $1::vector
        LIMIT $2
        """,
        query_vector,
        limit,
    )
