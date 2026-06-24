"""Jelszó-hash (argon2) és JWT — tiszta, adatbázis-független segédfüggvények.

Ezek szándékosan nem függenek FastAPI-tól vagy a pooltól, így egységtesztben
közvetlenül hívhatók (lásd ``tests/test_auth.py``).
"""

import os
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHashError

# --- Jelszó-hash (argon2id, a könyvtár ajánlott alapbeállításaival) ---
_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    """Argon2id hash előállítása (a só a kimenet része)."""
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Jelszó ellenőrzése a tárolt hash ellen. Hibás jelszónál False."""
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


# --- JWT (HS256) ---
JWT_SECRET = os.environ.get("JWT_SECRET", "change-me-in-production")
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_MINUTES = int(os.environ.get("JWT_EXPIRE_MINUTES", "60"))


def create_access_token(subject: str, expires_minutes: int | None = None) -> str:
    """Aláírt access token a felhasználó azonosítójára (``sub``)."""
    minutes = JWT_EXPIRE_MINUTES if expires_minutes is None else expires_minutes
    now = datetime.now(timezone.utc)
    payload = {
        "sub": subject,
        "iat": now,
        "exp": now + timedelta(minutes=minutes),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
    """Token dekódolása és aláírás/lejárat ellenőrzése.

    :raises jwt.PyJWTError: érvénytelen vagy lejárt token esetén.
    """
    return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
