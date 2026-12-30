"""For what we must be able to read back, but nobody with a copy of the database may"""

import base64
import hashlib

from cryptography.fernet import Fernet

from backend.app.core.config import settings


def _box() -> Fernet:
    key = hashlib.sha256(settings.ENCRYPTION_KEY.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt(secret: bytes) -> str:
    return _box().encrypt(secret).decode()


def decrypt(encrypted: str) -> bytes:
    """Raises cryptography.fernet.InvalidToken when it was saved with another key"""
    return _box().decrypt(encrypted.encode())
