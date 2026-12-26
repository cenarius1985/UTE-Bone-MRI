"""Schemas de identidad (ver core/identity.py)."""

from typing import Optional

from pydantic import BaseModel, Field


class IdentityResponse(BaseModel):
    """
    Identidad resuelta del llamante.

    No lleva nada secreto: el frontend ya conoce su propio usuario. Sirve para
    diagnosticar ("¿me reconoce?") y para que Settings sepa si puede ofrecer
    guardar credenciales.
    """

    user_id: Optional[str] = Field(
        default=None,
        description="objectId del usuario en Parse. None si es SISTEMA.",
    )
    username: Optional[str] = Field(default=None)
    es_sistema: bool = Field(
        description=(
            "True para llamantes sin sesión (core:*, script). Usan la fila de "
            "credenciales de sistema, no las de una persona."
        ),
    )
    clave_config: Optional[str] = Field(
        default=None,
        description=(
            "Con qué valor de `user` se buscan las credenciales. None = fila de "
            "sistema. Se expone porque es exactamente lo que decide qué API key "
            "se va a usar, y hace el diagnóstico inmediato."
        ),
    )
