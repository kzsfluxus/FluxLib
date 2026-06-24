"""Adatbázis-kapcsolat — asyncpg connection pool.

A pool a FastAPI lifespanben jön létre, és az ``app.state.pool``-ban él.
A végpontok a :func:`get_pool` függőségen keresztül érik el.
"""

import os

import asyncpg
from fastapi import Request

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://library:library_dev@db:5432/library",
)


async def create_pool() -> asyncpg.Pool:
    """Kapcsolat-pool létrehozása (lifespan indításkor hívja)."""
    return await asyncpg.create_pool(DATABASE_URL, min_size=1, max_size=10)


def get_pool(request: Request) -> asyncpg.Pool:
    """FastAPI-függőség: a megosztott pool elérése a kérésből."""
    return request.app.state.pool
