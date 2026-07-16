"""Közös teszt-segédletek.

A tesztek **élő adatbázis nélkül** futnak: a poolt egy ``FakePool`` helyettesíti,
a hitelesítést pedig FastAPI ``dependency_overrides`` váltja ki. Ez a conftest az
``api/`` könyvtárban van, így a ``db``/``security``/``deps`` modulok importálhatók.
"""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from db import get_pool
from embeddings import EMBEDDING_DIM, get_embedder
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


class FakeEmbedder:
    """Determinisztikus embedder a tesztekhez — nem tölt be valódi modellt.

    A 2.3 óta a rekord-létrehozás/import embeddinget is számol; a tesztekben ezt
    egy fix, helyes hosszú vektorra cseréljük, hogy ne kelljen torch/modell.
    """

    def embed(self, text: str) -> list[float]:
        return [0.1] * EMBEDDING_DIM


class FakePool:
    """Minimális asyncpg-pool helyettesítő a tesztekhez.

    A ``handler(query, args)`` függvény dönti el, mit adjon vissza; a query
    szövegéből választhat a különböző lekérdezések között. A ``fetch`` lista,
    a ``fetchrow`` egyetlen sor (vagy ``None``) visszaadására szolgál.
    """

    def __init__(self, handler):
        self._handler = handler

    async def fetchrow(self, query, *args):
        return self._handler(query, args)

    async def fetch(self, query, *args):
        result = self._handler(query, args)
        return result if result is not None else []

    async def fetchval(self, query, *args):
        return self._handler(query, args)

    async def execute(self, query, *args):
        # A díjfrissítő kötegelt UPDATE-jéhez; a handler dönti el a hatást.
        return self._handler(query, args)


def build_app() -> FastAPI:
    """Minimális teszt-app a routerekkel, lifespan (és DB-kapcsolat) nélkül."""
    app = FastAPI()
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
    return app


@pytest.fixture
def app():
    app = build_app()
    # A valódi embedding-modell helyett determinisztikus fake (2.3).
    app.dependency_overrides[get_embedder] = lambda: FakeEmbedder()
    return app


@pytest.fixture
def client(app):
    return TestClient(app)


@pytest.fixture
def use_pool(app):
    """Beállít egy FakePool-t a kapott handlerrel az app-hoz."""

    def _set(handler):
        app.dependency_overrides[get_pool] = lambda: FakePool(handler)

    return _set
