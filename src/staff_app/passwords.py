"""Passwords and tokens: how they are made, kept and checked."""
import asyncio
import base64
import hashlib
import hmac
import os
import secrets
import unicodedata
from typing import Optional

N, R, P = 2 ** 14, 8, 1        # scrypt: about 16 MB and 50 ms for every guess
TOKEN_PREFIX = "scz_"          # so the guard can tell a sign-in from an API key
LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"  # nothing that looks like something else

_at_once = asyncio.Semaphore(2)  # many sign-ins together must not take all the memory


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    plain = unicodedata.normalize("NFKC", password).encode()
    return hashlib.scrypt(plain, salt=salt, n=n, r=r, p=p, dklen=32, maxmem=64 * 1024 * 1024)


def _hash(password: str) -> str:
    salt = os.urandom(16)
    key = _scrypt(password, salt, N, R, P)
    return "$".join(["scrypt", str(N), str(R), str(P), base64.b64encode(salt).decode(), base64.b64encode(key).decode()])


def _matches(password: str, kept: str) -> bool:
    _, n, r, p, salt, key = kept.split("$")
    return hmac.compare_digest(_scrypt(password, base64.b64decode(salt), int(n), int(r), int(p)), base64.b64decode(key))


# Checked when there is no such account, so "no such email" takes as long as "wrong password".
_NOBODY = _hash(secrets.token_urlsafe(16))


async def hash_password(password: str) -> str:
    async with _at_once:
        return await asyncio.to_thread(_hash, password)


async def password_ok(password: str, kept: Optional[str]) -> bool:
    async with _at_once:
        right = await asyncio.to_thread(_matches, password, kept or _NOBODY)
    return right and kept is not None


def temporary_password() -> str:
    """Easy to read out on the phone; used once, then the person chooses their own."""
    return "-".join("".join(secrets.choice(LETTERS) for _ in range(4)) for _ in range(4))


def new_token() -> str:
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
