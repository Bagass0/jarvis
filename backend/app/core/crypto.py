"""Chiffrement des secrets stockés en base (ex. : mot de passe d'un NAS).

Clé dérivée de JWT_SECRET : si JWT_SECRET change, les mots de passe enregistrés devront être
ressaisis dans l'interface.
"""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings


def _fernet() -> Fernet:
    digest = hashlib.sha256(("jarvis-secrets:" + get_settings().jwt_secret).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(token: str) -> str | None:
    """Mot de passe en clair, ou None s'il ne peut plus être déchiffré (JWT_SECRET changé)."""
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        return None
