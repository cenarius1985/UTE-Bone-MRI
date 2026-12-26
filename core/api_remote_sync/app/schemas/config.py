"""
Esquemas Pydantic para la configuración del respaldo remoto Neon Postgres.

El connection string (con password) NUNCA se devuelve al frontend; solo se
exponen el estado y el host (sin secreto).
"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field, field_validator


class RemoteConfigIn(BaseModel):
    """Entrada para guardar/actualizar la configuración remota."""
    neon_dsn: str = Field(
        ...,
        description="Connection string completo de Neon (postgresql://user:pass@host/db?sslmode=require).",
    )
    enabled: bool = Field(True, description="Activar el respaldo remoto.")
    updated_by: Optional[str] = Field(None, description="objectId del admin que actualiza.")

    @field_validator("neon_dsn")
    @classmethod
    def validate_dsn(cls, v: str) -> str:
        v = v.strip()
        if not (v.startswith("postgresql://") or v.startswith("postgres://")):
            raise ValueError("neon_dsn debe comenzar con postgresql:// (o postgres://)")
        return v


class RemoteConfigStatus(BaseModel):
    """Estado de la configuración remota (sin secretos)."""
    configured: bool = Field(..., description="True si existe configuración guardada.")
    enabled: bool = Field(..., description="True si el respaldo remoto está activo.")
    neon_host: Optional[str] = Field(None, description="Host/base de Neon (sin credenciales).")
    has_credentials: bool = Field(False, description="True si hay connection string almacenado (cifrado).")
    updated_at: Optional[str] = Field(None, description="Última actualización (ISO).")


class RemoteConfigSecret(BaseModel):
    """Credenciales en claro para que el admin las revele/copie (uso restringido)."""
    neon_host: Optional[str] = Field(None, description="Host/base de Neon.")
    neon_dsn: Optional[str] = Field(None, description="Connection string EN CLARO (incluye password).")
    has_credentials: bool = Field(False, description="True si hay connection string almacenado.")


class TestRequest(BaseModel):
    """Solicitud de prueba de conexión. Sin campos → usa la config guardada."""
    neon_dsn: Optional[str] = Field(None, description="DSN a probar; si se omite usa el guardado.")


class TestResult(BaseModel):
    success: bool
    message: str
