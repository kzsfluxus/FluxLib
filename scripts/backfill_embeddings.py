#!/usr/bin/env python3
"""Szemantikus embeddingek visszamenőleges feltöltése (2.3).

Minden olyan ``bibliographic_records`` rekordhoz kiszámítja és elmenti az
embeddinget, ahol az még ``NULL``. Önállóan futtatható (ops/karbantartás);
ugyanazt a logikát használja, mint a ``POST /catalog/embeddings/backfill``
végpont, de bejelentkezés nélkül, közvetlenül a poolon.

Futtatás az API-konténerben:
    docker compose exec api python /app/scripts/backfill_embeddings.py

A modell első betöltése lassú lehet (letöltés + inicializálás).
"""

import asyncio
import logging
import os
import sys

# A szkript a repo gyökeréből és a konténerből is fusson: az api/ a path-ra kerül.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))
sys.path.insert(0, "/app")  # konténer-elrendezés

from db import create_pool  # noqa: E402
from embeddings import backfill_missing, get_embedder  # noqa: E402


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    pool = await create_pool()
    try:
        result = await backfill_missing(pool, get_embedder())
        print(
            f"Embedding-backfill kész: feldolgozva={result['processed']} "
            f"sikeres={result['embedded']} hibás={result['failed']}"
        )
    finally:
        await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
