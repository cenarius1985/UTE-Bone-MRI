"""
Esquemas para la sincronizacion de definiciones de campos dinamicos
(clase Parse `CampoPaciente` ⇄ tabla Neon `campos_paciente`).

Clave de idempotencia: `field_key` (slug inmutable). El lado Neon aplica
last-write-wins por `updated_at`. Runbook campos-dinamicos, Etapa 9.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class CampoRemoteIn(BaseModel):
    """Definicion de campo a replicar en Convex."""
    field_key: str = Field(..., min_length=2, description="Slug unico e inmutable (clave de sync)")
    label: str
    tipo_campo: str  # texto | numero | select | multiselect | booleano | fecha
    opciones: Optional[List[str]] = None
    unidad: Optional[str] = None
    min: Optional[float] = None
    max: Optional[float] = None
    requerido: bool = False
    orden: int = 0
    seccion: str = "otros"
    descripcion: Optional[str] = None
    activo: bool = True
    es_nucleo: bool = False
    storage: str = "campos_extra"  # "columna" (nucleo) | "campos_extra"
    depende_de: Optional[List[str]] = None
    origen: str = "proyecto-informatico"
    updated_at: str = Field(..., description="ISO — last-write-wins en Convex")


class CampoUpsertResult(BaseModel):
    success: bool
    action: Optional[str] = Field(None, description="'created' | 'updated' | 'skipped_older'")
    id: Optional[str] = None
    message: str = ""


class CampoRemoteList(BaseModel):
    count: int
    campos: List[Dict[str, Any]] = Field(default_factory=list)
