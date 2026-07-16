"""Könyvtári Rendszer API.

1.1 — futtatható csontváz (életjel + DB-ellenőrzés).
1.3 — hitelesítés + RBAC (JWT, argon2, ``require_permission``).
1.4–1.6 — olvasó / katalógus / kölcsönzés modulok.
1.7 — éjszakai késedelmi-díj háttérfeladat (APScheduler).
1.10 — audit-napló (lényeges műveletek naplózása + ``GET /audit``).
4.1–4.5 — éjszakai webarchívum-futás (letöltés + WARC + kinyerés + OCR +
NLP + Dublin Core/embedding indexelés).
"""

import logging
import os
from contextlib import asynccontextmanager

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import FastAPI

from archive import run_archive
from archive_index import run_indexing
from db import create_pool
from embeddings import get_embedder
from extract import run_extraction
from fees import apply_overdue_fees
from knowledge import EmbeddingUnavailableError
from nlp import NLPUnavailableError, run_nlp
from ocr import OCRUnavailableError, run_ocr
from routers import (
    ai,
    archive,
    audit,
    auth,
    catalog,
    chat,
    knowledge,
    loans,
    marc_import,
    preferences,
    readers,
    recommendations,
    reservations,
)
from security import hash_password

# Az éjszakai díjszámítás órája (helyi idő szerint), env-ből felülírható.
OVERDUE_FEE_HOUR = int(os.environ.get("OVERDUE_FEE_HOUR", "2"))

# Az éjszakai webarchívum-futás órája (4.1). Üres cél-lista mellett a futás
# nem csinál semmit, így alapból is biztonságosan ütemezhető.
ARCHIVE_CRAWL_HOUR = int(os.environ.get("ARCHIVE_CRAWL_HOUR", "3"))


async def nightly_web_archive(pool) -> None:
    """Éjszakai archív menet: letöltés + WARC-mentés (4.1), a friss letöltések
    tartalomkinyerése (4.2), a képi/PDF anyagok OCR-je (4.3), a
    kulcsszó/entitás/téma annotálás (4.4), végül a Dublin Core + embedding
    indexelés (4.5). Minden lépés a maradékot is felszedi (pl. egy korábbi
    félbeszakadt futásból) — idempotens. A hiányzó Tesseract/NLP-/embedding-
    modell nem dönti be a menetet: az érintett dokumentumok a következő
    futáskor újra sorra kerülnek."""
    await run_archive(pool)
    await run_extraction(pool)
    try:
        await run_ocr(pool)
    except OCRUnavailableError as exc:
        logging.getLogger("ocr").warning("OCR kihagyva: %s", exc)
    try:
        await run_nlp(pool)
    except NLPUnavailableError as exc:
        logging.getLogger("nlp").warning("NLP kihagyva: %s", exc)
    try:
        await run_indexing(pool, get_embedder())
    except EmbeddingUnavailableError as exc:
        logging.getLogger("archive_index").warning("Indexelés kihagyva: %s", exc)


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

    # 1.7 — éjszakai késedelmi-díj háttérfeladat. A díjlogika az
    # alkalmazásrétegben (fees.apply_overdue_fees) él; itt csak ütemezzük.
    scheduler = AsyncIOScheduler()
    scheduler.add_job(
        apply_overdue_fees,
        CronTrigger(hour=OVERDUE_FEE_HOUR, minute=0),
        args=[app.state.pool],
        id="overdue_fees",
        replace_existing=True,
    )
    # 4.1–4.2 — éjszakai webarchívum-futás (crawl + kinyerés). A logika az
    # alkalmazásrétegben (archive.py / extract.py) él; itt csak ütemezzük.
    scheduler.add_job(
        nightly_web_archive,
        CronTrigger(hour=ARCHIVE_CRAWL_HOUR, minute=0),
        args=[app.state.pool],
        id="web_archive",
        replace_existing=True,
    )
    scheduler.start()
    app.state.scheduler = scheduler

    yield

    scheduler.shutdown(wait=False)
    await app.state.pool.close()


app = FastAPI(title="Könyvtári Rendszer API", version="0.4.0", lifespan=lifespan)

app.include_router(auth.router)
app.include_router(readers.router)
app.include_router(catalog.router)
app.include_router(marc_import.router)
app.include_router(loans.router)
app.include_router(reservations.router)
app.include_router(preferences.router)
app.include_router(recommendations.router)
app.include_router(ai.router)
app.include_router(chat.router)
app.include_router(knowledge.router)
app.include_router(archive.router)
app.include_router(audit.router)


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
