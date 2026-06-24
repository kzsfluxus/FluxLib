"""Hitelesítési és jogosultsági FastAPI-függőségek.

- :func:`get_current_user` — a Bearer tokenből feloldja az aktuális felhasználót
  (jogosultság-kódokkal együtt). Hiányzó/érvénytelen token: **401**.
- :func:`require_permission` — végpont-szintű jogosultság-ellenőrzés. Hiányzó
  jogosultság: **403**.
"""

import asyncpg
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer

from db import get_pool
from security import decode_access_token

# A /docs "Authorize" gombja és a Bearer-token kinyerése ezen keresztül megy.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/login")


async def get_current_user(
    token: str = Depends(oauth2_scheme),
    pool: asyncpg.Pool = Depends(get_pool),
) -> dict:
    """A tokenhez tartozó aktív felhasználó betöltése a jogosultságaival.

    A visszaadott dict mezői: ``id``, ``username``, ``role`` és
    ``permissions`` (jogosultság-kódok halmaza).
    """
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Érvénytelen vagy hiányzó hitelesítő adatok",
        headers={"WWW-Authenticate": "Bearer"},
    )

    try:
        payload = decode_access_token(token)
        user_id = payload.get("sub")
    except jwt.PyJWTError:
        raise credentials_error
    if not user_id:
        raise credentials_error

    row = await pool.fetchrow(
        """
        SELECT u.id,
               u.username,
               u.is_active,
               r.name AS role_name,
               COALESCE(
                   array_agg(p.code) FILTER (WHERE p.code IS NOT NULL),
                   '{}'
               ) AS permissions
        FROM users u
        JOIN roles r ON r.id = u.role_id
        LEFT JOIN role_permissions rp ON rp.role_id = r.id
        LEFT JOIN permissions p ON p.id = rp.permission_id
        WHERE u.id = $1
        GROUP BY u.id, r.name
        """,
        user_id,
    )

    if row is None or not row["is_active"]:
        raise credentials_error

    return {
        "id": str(row["id"]),
        "username": row["username"],
        "role": row["role_name"],
        "permissions": set(row["permissions"]),
    }


def require_permission(code: str):
    """Függőség-gyár: olyan végpontokhoz, amelyek a megadott jogot igénylik.

    Használat::

        @router.get("/users", dependencies=[Depends(require_permission("USER_MANAGE"))])
    """

    async def checker(user: dict = Depends(get_current_user)) -> dict:
        if code not in user["permissions"]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Hiányzó jogosultság: {code}",
            )
        return user

    return checker
