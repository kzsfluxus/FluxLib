"""A jelszó-hash és JWT segédfüggvények egységtesztjei (DB nélkül)."""

import jwt
import pytest

from security import (
    JWT_SECRET,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def test_hash_verify_roundtrip():
    h = hash_password("titkos-jelszo")
    assert h != "titkos-jelszo"          # nem tárolunk nyílt jelszót
    assert verify_password("titkos-jelszo", h) is True


def test_verify_wrong_password():
    h = hash_password("helyes")
    assert verify_password("helytelen", h) is False


def test_verify_invalid_hash_is_false():
    # Sérült/ismeretlen formátumú hash nem dob, hanem False.
    assert verify_password("barmi", "nem-egy-argon2-hash") is False


def test_jwt_roundtrip():
    token = create_access_token(subject="user-42")
    payload = decode_access_token(token)
    assert payload["sub"] == "user-42"
    assert "exp" in payload


def test_expired_token_rejected():
    token = create_access_token(subject="user-1", expires_minutes=-1)
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_access_token(token)


def test_tampered_token_rejected():
    token = create_access_token(subject="user-1")
    # Más titokkal aláírt token nem fogadható el.
    forged = jwt.encode({"sub": "hacker"}, JWT_SECRET + "x", algorithm="HS256")
    with pytest.raises(jwt.InvalidSignatureError):
        decode_access_token(forged)
