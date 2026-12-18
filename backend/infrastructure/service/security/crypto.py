import base64
import hashlib
from cryptography.fernet import Fernet, InvalidToken
from infrastructure.database.config.config import settings


def _get_fernet() -> Fernet:
    secret = (settings.ENCRYPTION_KEY or settings.JWT_SECRET_KEY).encode("utf-8")
    digest = hashlib.sha256(secret).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(plain_text: str) -> str:
    if not plain_text:
        return ""
    if plain_text.startswith("gAAAAA"):
        return plain_text
    return _get_fernet().encrypt(plain_text.encode("utf-8")).decode("utf-8")


def decrypt_secret(cipher_text: str) -> str:
    if not cipher_text:
        return ""
    try:
        return _get_fernet().decrypt(cipher_text.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        return cipher_text
