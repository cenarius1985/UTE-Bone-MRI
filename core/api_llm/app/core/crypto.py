"""
Cifrado en reposo de las API keys de los proveedores LLM.

Deriva una clave Fernet (AES) a partir de LLM_CONFIG_SECRET. La API key nunca se
persiste en claro ni se devuelve al frontend: hacia fuera sólo se expone
`has_key: bool` y un `key_hint` con los últimos caracteres.

Mismo patrón que `core/api_remote_sync/app/core/crypto.py`, que ya resuelve esto
para el token de Convex. Se duplica en vez de compartirse porque los cores no
comparten paquete Python; si algún día se factoriza una librería común, este es
uno de los candidatos.

⚠️ LLM_CONFIG_SECRET debe ser estable y estar respaldado: si cambia, TODAS las
claves guardadas dejan de poder descifrarse y hay que volver a introducirlas.
"""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import LLM_CONFIG_SECRET


class CryptoNoConfigurado(RuntimeError):
    """LLM_CONFIG_SECRET no está definido."""


class CryptoIlegible(RuntimeError):
    """El valor almacenado no se puede descifrar con el secreto actual."""


def _fernet() -> Fernet:
    if not LLM_CONFIG_SECRET:
        raise CryptoNoConfigurado(
            "LLM_CONFIG_SECRET no está configurado: no se pueden guardar ni leer "
            "las API keys de los proveedores."
        )
    # Fernet exige una clave urlsafe-base64 de 32 bytes; se deriva del secreto.
    key = base64.urlsafe_b64encode(hashlib.sha256(LLM_CONFIG_SECRET.encode()).digest())
    return Fernet(key)


def encrypt(plaintext: str) -> str:
    """Cifra un valor. Devuelve string base64."""
    return _fernet().encrypt(plaintext.encode()).decode()


def decrypt(token: str) -> str:
    """
    Descifra un valor cifrado con encrypt().

    Lanza CryptoIlegible si el secreto cambió o el dato está corrupto. Se
    distingue de "no hay clave guardada" a propósito: son dos problemas
    distintos y el mensaje que necesita el usuario no es el mismo.
    """
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise CryptoIlegible(
            "No se pudo descifrar la API key guardada. Lo más probable es que "
            "LLM_CONFIG_SECRET haya cambiado desde que se guardó; hay que volver "
            "a introducirla."
        ) from exc


def key_hint(plaintext: str, visibles: int = 4) -> str:
    """
    Pista para que el usuario reconozca qué clave guardó, sin revelarla.

    Devuelve sólo los últimos caracteres. Con claves muy cortas devuelve '…'
    entero: mostrar la mitad de un secreto corto es peor que no mostrar nada.
    """
    if not plaintext or len(plaintext) <= visibles * 2:
        return "…"
    return f"…{plaintext[-visibles:]}"
