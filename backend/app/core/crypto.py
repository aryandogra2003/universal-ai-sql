"""Symmetric encryption for secrets stored in the app database.

Customer database passwords must be recoverable (we log in with them), so they are
encrypted, not hashed. Fernet = AES-CBC + HMAC with a random IV: tampering is
detected and identical inputs produce different tokens. The key lives only in the
environment, never in the database.
"""

from functools import lru_cache

from cryptography.fernet import Fernet

from app.core.config import get_settings


@lru_cache
def _fernet() -> Fernet:
    return Fernet(get_settings().encryption_key)


def encrypt_secret(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode()).decode()


def decrypt_secret(token: str) -> str:
    """Raises cryptography.fernet.InvalidToken if tampered with or encrypted under another key."""
    return _fernet().decrypt(token.encode()).decode()
