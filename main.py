"""Könyvtári Rendszer API — 1.1 csontváz.

Minimális, futtatható alap: életjel-végpontok és adatbázis-kapcsolat ellenőrzése.
Az üzleti modulok (hitelesítés/RBAC, olvasó, katalógus, kölcsönzés) a következő
részfeladatokban épülnek rá. Itt szándékosan csak az alap van meg.
"""

import os
from contextlib import asynccontextmanager

import asyncpg
from fastapi import FastAPI

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://library:library_dev@db:5432/library",
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Kapcsolat-pool létrehozása induláskor, bezárása leálláskor.
    app.state.pool = await asyncpg.create_pool(DATABASE_URL, min_size=1, max_size=10)
    yield
    await app.state.pool.close()


app = FastAPI(title="Könyvtári Rendszer API", version="0.1.0", lifespan=lifespan)


@app.get("/health")
async def health():
    """Életjel — az API fut."""
    return {"status": "ok"}


@app.get("/health/db")
async def health_db():
    """Adatbázis-kapcsolat ellenőrzése."""
    async with app.state.pool.acquire() as conn:
        value = await conn.fetchval("SELECT 1")
        roles = await conn.fetchval("SELECT count(*) FROM roles")
    return {"database": "ok" if value == 1 else "error", "seeded_roles": roles}
