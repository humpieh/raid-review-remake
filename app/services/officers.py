"""Officers' passwords and the tokens of their sign-ins (app/routers/auth.py).

No third-party library: the standard library's scrypt, memory-hard and slow by design, with a random salt
per password. A sign-in's token is random and only its hash is kept (app/store.py).
"""
import base64
import hashlib
import hmac
import os
import re
import secrets
from typing import Optional

# scrypt's cost: 16 MB of memory and some 50 ms per password on this hardware.
_N, _R, _P = 2 ** 14, 8, 1
MIN_LENGTH, MAX_LENGTH = 10, 200
_USERNAME = re.compile(r"[a-z0-9][a-z0-9._-]{2,31}")
_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"     # no i, l, o, 0, 1: read aloud without mistakes


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _raw(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int, length: int) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=length)


_DUMMY_HASH = "$".join(("scrypt", str(_N), str(_R), str(_P), _b64(bytes(16)), _b64(bytes(32))))


def password_problem(password: str) -> Optional[str]:
    """Why a password can't be used, or None when it can."""
    if not MIN_LENGTH <= len(password) <= MAX_LENGTH:
        return f"A password has {MIN_LENGTH} to {MAX_LENGTH} characters."
    return None


def hash_password(password: str) -> str:
    problem = password_problem(password)
    if problem:
        raise ValueError(problem)
    salt = os.urandom(16)
    digest = _scrypt(password, salt, _N, _R, _P, 32)
    return "$".join(("scrypt", str(_N), str(_R), str(_P), _b64(salt), _b64(digest)))


def check_password(password: str, stored: Optional[str]) -> bool:
    """Is this the password whose hash was stored? A stored hash of None does the same work and says no."""
    stored = stored or _DUMMY_HASH
    try:
        algorithm, n, r, p, salt, digest = stored.split("$")
        if algorithm != "scrypt":
            return False
        other = _scrypt(password, _raw(salt), int(n), int(r), int(p), len(_raw(digest)))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(other, _raw(digest))


def temporary_password(length: int = 16) -> str:
    """A password made up here for an officer to sign in with once, then change."""
    return "".join(secrets.choice(_ALPHABET) for _ in range(length))


def username_problem(username: str) -> Optional[str]:
    """Why a username can't be used, or None when it can. Stored and matched in lower case."""
    if not _USERNAME.fullmatch((username or "").strip().lower()):
        return "A username has 3 to 32 characters: letters, digits, dots, underscores or dashes."
    return None


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
