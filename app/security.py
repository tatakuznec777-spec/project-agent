# -*- coding: utf-8 -*-
"""Пароли и токены: хэширование (pbkdf2) и криптостойкие токены."""
import hashlib
import hmac
import secrets

from app import config

_ITERATIONS = 120_000


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), _ITERATIONS)
    return f"pbkdf2${salt}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt, expected = stored.split("$")
    except ValueError:
        return False
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), _ITERATIONS)
    return hmac.compare_digest(dk.hex(), expected)


def new_token(nbytes: int = 24) -> str:
    """Криптостойкий токен (24 байта ≈ 32 символа base64url) — не перечисляется."""
    return secrets.token_urlsafe(nbytes)


def bearer(raw_header: str) -> str:
    """Извлекает токен из заголовка Authorization: Bearer <token>."""
    parts = raw_header.split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return raw_header.strip()
