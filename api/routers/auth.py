"""Hitelesítési végpontok: bejelentkezés, saját profil, és egy demó védett út.

A bejelentkezés OAuth2 "password" flow szerint (űrlap: ``username`` + ``password``),
hogy a /docs "Authorize" gombja közvetlenül használható legyen.
"""

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel

from audit import AUTH_LOGIN, ENTITY_USER, record_audit
from db import get_pool
from deps import get_current_user, require_permission
from security import create_access_token, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserResponse(BaseModel):
    id: str
    username: str
    role: str
    permissions: list[str]


@router.post("/login", response_model=TokenResponse)
async def login(
    form: OAuth2PasswordRequestForm = Depends(),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Bejelentkezés: helyes adatok esetén JWT, egyébként 401."""
    row = await pool.fetchrow(
        "SELECT id, password_hash, is_active FROM users WHERE username = $1",
        form.username,
    )

    # Egységes hibaüzenet és -kód: ne áruljuk el, hogy a felhasználó létezik-e.
    if (
        row is None
        or not row["is_active"]
        or not verify_password(form.password, row["password_hash"])
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Hibás felhasználónév vagy jelszó",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = create_access_token(subject=str(row["id"]))
    await record_audit(
        pool,
        actor_user_id=row["id"],
        action=AUTH_LOGIN,
        entity_type=ENTITY_USER,
        entity_id=row["id"],
    )
    return TokenResponse(access_token=token)


@router.get("/me", response_model=UserResponse)
async def me(user: dict = Depends(get_current_user)):
    """Az aktuálisan bejelentkezett felhasználó adatai."""
    return UserResponse(
        id=user["id"],
        username=user["username"],
        role=user["role"],
        permissions=sorted(user["permissions"]),
    )


@router.get(
    "/protected",
    dependencies=[Depends(require_permission("USER_MANAGE"))],
)
async def protected_demo():
    """Demó: csak USER_MANAGE jogosultsággal érhető el (egyébként 403)."""
    return {"ok": True, "message": "USER_MANAGE jogosultság igazolva"}
