#!/usr/bin/env python3
"""RAG tudásbázis betöltése a ``db/knowledge/*.md`` fájlokból (3.4).

Minden markdown-fájl egy forrás (``source`` = fájlnév): a szöveg darabolódik,
embeddingelődik és a ``knowledge_chunks`` táblába kerül. Forrásonként
idempotens — újrafuttatva a meglévő források frissülnek. Önállóan futtatható
(ops/karbantartás); ugyanazt a logikát használja, mint a
``POST /knowledge/documents`` végpont, de bejelentkezés nélkül, közvetlenül
a poolon.

Futtatás az API-konténerben:
    docker compose exec api python /app/scripts/load_knowledge.py

A modell első betöltése lassú lehet (letöltés + inicializálás).
"""

import asyncio
import logging
import os
import sys
from pathlib import Path

# A szkript a repo gyökeréből és a konténerből is fusson: az api/ a path-ra kerül.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))
sys.path.insert(0, "/app")  # konténer-elrendezés

from db import create_pool  # noqa: E402
from embeddings import get_embedder  # noqa: E402
from knowledge import ingest_document  # noqa: E402

# A tudásbázis-források könyvtára (repo-gyökér vagy konténer).
CANDIDATE_DIRS = [
    Path(__file__).resolve().parent.parent / "db" / "knowledge",
    Path("/app/db/knowledge"),
]


def _first_heading(text: str) -> str | None:
    """A dokumentum címe az első markdown-fejlécből (ha van)."""
    for line in text.splitlines():
        if line.startswith("#"):
            return line.lstrip("#").strip()
    return None


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    directory = next((d for d in CANDIDATE_DIRS if d.is_dir()), None)
    if directory is None:
        print("Nem található a db/knowledge könyvtár.", file=sys.stderr)
        sys.exit(1)

    files = sorted(directory.glob("*.md"))
    if not files:
        print(f"Nincs betölthető .md fájl itt: {directory}", file=sys.stderr)
        sys.exit(1)

    pool = await create_pool()
    embedder = get_embedder()
    try:
        for path in files:
            text = path.read_text(encoding="utf-8")
            result = await ingest_document(
                pool,
                embedder,
                source=path.name,
                text=text,
                title=_first_heading(text),
            )
            print(f"Betöltve: {result['source']} ({result['chunks']} darab)")
    finally:
        await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
