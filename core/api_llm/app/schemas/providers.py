"""
Schemas de configuración de proveedores.

Regla que atraviesa todo el fichero: **ningún schema de salida lleva la API
key**. Sólo `has_key` y `key_hint`. Si algún día hace falta un campo nuevo, que
no sea la clave.
"""

from typing import List, Optional

from pydantic import BaseModel, Field


class ProviderEstado(BaseModel):
    """Estado de un proveedor para el usuario que consulta. Sin secretos."""

    provider: str
    configurado: bool = Field(description="¿Hay fila guardada para este usuario?")
    has_key: bool = Field(description="¿Tiene API key? Nunca se devuelve el valor.")
    key_hint: Optional[str] = Field(
        default=None,
        description="Últimos caracteres, para que el usuario reconozca cuál puso.",
    )
    enabled: bool = True
    base_url: Optional[str] = None
    updated_at: Optional[str] = None


class ProvidersResponse(BaseModel):
    providers: List[ProviderEstado]
    activo: "ActivoResponse"


class GuardarCredencialRequest(BaseModel):
    api_key: Optional[str] = Field(
        default=None,
        max_length=512,
        description=(
            "API key en claro. Se cifra antes de persistir. Omitirla conserva la "
            "que hubiera, para poder cambiar `enabled` o `base_url` sin "
            "reescribirla."
        ),
    )
    enabled: bool = True
    base_url: Optional[str] = Field(default=None, max_length=512)


class ActivoResponse(BaseModel):
    provider_activo: str
    modelo_activo: Optional[str] = None
    modo: str = Field(description="'local' | 'remoto' — derivado del proveedor.")
    configurado: bool = Field(
        description="False = nunca se eligió; se está usando el local por defecto."
    )


class SetActivoRequest(BaseModel):
    provider_activo: str = Field(max_length=32)
    modelo_activo: Optional[str] = Field(default=None, max_length=128)


ProvidersResponse.model_rebuild()
