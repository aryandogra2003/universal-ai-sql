"""
Passwords and tokens (Module 2).

PASSWORD HASHING
  We never store passwords, only a HASH: a one-way scramble. On login we hash what
  the user typed and compare. Argon2 is deliberately SLOW and memory-hungry, so an
  attacker who steals the users table can't try billions of guesses per second.
  Each hash includes a random SALT, so two users with the same password get
  different hashes. The salt and settings are stored inside the hash string itself.

JWT (JSON Web Token)
  After login we hand the client a token: base64(header).base64(payload).signature
  The payload ("claims") here: sub = user id, iat = issued at, exp = expires at.
  The signature is an HMAC of header+payload using JWT_SECRET. The payload is NOT
  encrypted (anyone can read it, so never put secrets in it), but nobody can CHANGE it
  without the secret, because the signature would no longer match.
  The server keeps no session state: every request proves who it is with the token.
"""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from app.core.config import get_settings

_hasher = PasswordHasher()

# A real hash of a random password, used to keep login timing the same when the email
# doesn't exist (otherwise "unknown email" answers faster than "wrong password", which
# tells an attacker which emails are registered).
_DUMMY_HASH = _hasher.hash("timing-equalizer-not-a-real-password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    """Check a password against a stored hash. Pass None when the user doesn't exist:
    we still do the (slow) work, then return False."""
    try:
        matches = _hasher.verify(password_hash or _DUMMY_HASH, password)
    except (VerifyMismatchError, InvalidHashError):
        return False
    return matches and password_hash is not None


def create_access_token(user_id: uuid.UUID) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_expire_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> uuid.UUID | None:
    """Return the user id inside a valid token, or None if invalid/expired/tampered."""
    settings = get_settings()
    try:
        # `algorithms` is a whitelist: never let the TOKEN choose how it's verified.
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "exp"]},
        )
        return uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, ValueError):
        return None
