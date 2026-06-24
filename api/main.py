"""Könyvtári Rendszer API.

1.1 — futtatható csontváz (életjel + DB-ellenőrzés).
1.3 — hitelesítés + RBAC (JWT, argon2, ``require_permission``).
A további üzleti modulok (olvasó, katalógus, kölcsönzés) a következő
részfeladatokban épülnek rá.
"""

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI

from db import create_pool
from routers import auth, catalog, loans, readers, reservations
from security import hash_password


async def bootstrap_admin(pool) -> None:
    """Üres adatbázis esetén admin fiók létrehozása env-változókból.

    Az argon2-hash az alkalmazásrétegben készül, ezért nem tehető a SQL-seedbe;
    az első induláskor itt hozzuk létre, ha még egyetlen felhasználó sincs.
    A jelszó-hash sosem kerül logba.
    """
    username = os.environ.get("BOOTSTRAP_ADMIN_USER", "admin")
    password = os.environ.get("BOOTSTRAP_ADMIN_PASSWORD", "")
    if not password:
        return  # nincs jelszó megadva → kihagyjuk

    async with pool.acquire() as conn:
        existing = await conn.fetchval("SELECT count(*) FROM users")
        if existing:
            return
        await conn.execute(
            """
            INSERT INTO users (username, password_hash, role_id)
            SELECT $1, $2, r.id FROM roles r WHERE r.name = 'admin'
            """,
            username,
            hash_password(password),
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Kapcsolat-pool létrehozása induláskor, bezárása leálláskor.
    app.state.pool = await create_pool()
    await bootstrap_admin(app.state.pool)
    yield
    await app.state.pool.close()


app = FastAPI(title="Könyvtári Rendszer API", version="0.3.0", lifespan=lifespan)

app.include_router(auth.router)
app.include_router(readers.router)
app.include_router(catalog.router)
app.include_router(loans.router)
app.include_router(reservations.router)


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
