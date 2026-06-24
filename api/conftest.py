"""Közös teszt-segédletek.

A tesztek **élő adatbázis nélkül** futnak: a poolt egy ``FakePool`` helyettesíti,
a hitelesítést pedig FastAPI ``dependency_overrides`` váltja ki. Ez a conftest az
``api/`` könyvtárban van, így a ``db``/``security``/``deps`` modulok importálhatók.
"""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from db import get_pool
from routers import audit, auth, catalog, loans, marc_import, readers, reservations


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
    app.include_router(audit.router)
    return app


@pytest.fixture
def app():
    return build_app()


@pytest.fixture
def client(app):
    return TestClient(app)


@pytest.fixture
def use_pool(app):
    """Beállít egy FakePool-t a kapott handlerrel az app-hoz."""

    def _set(handler):
        app.dependency_overrides[get_pool] = lambda: FakePool(handler)

    return _set
