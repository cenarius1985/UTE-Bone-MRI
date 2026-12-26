"""
Cifrado/descifrado del token Convex en reposo.

Deriva una clave Fernet (AES) a partir de REMOTE_CONFIG_SECRET. El token nunca se
persiste en claro ni se devuelve al frontend.
"""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet

from app.core.config import REMOTE_CONFIG_SECRET


def _fernet() -> Fernet:
    if not REMOTE_CONFIG_SECRET:
        raise RuntimeError(
            "REMOTE_CONFIG_SECRET no está configurado: no se puede cifrar el token remoto."
        )
    # Fernet requiere una clave urlsafe-base64 de 32 bytes; la derivamos del secreto.
    key = base64.urlsafe_b64encode(hashlib.sha256(REMOTE_CONFIG_SECRET.encode()).digest())
    return Fernet(key)


def encrypt(plaintext: str) -> str:
    """Cifra un valor (devuelve string base64)."""
    return _fernet().encrypt(plaintext.encode()).decode()


def decrypt(token: str) -> str:
    """Descifra un valor previamente cifrado con encrypt()."""
    return _fernet().decrypt(token.encode()).decode()
