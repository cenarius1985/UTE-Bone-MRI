"""
Esquemas para el respaldo remoto de pacientes en Neon Postgres.

Los campos espejan la clase Parse `Paciente` y los args de la mutation
Convex `pacientes:upsert`. La clave de idempotencia es `codigo_estudio`.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class PacienteRemoteIn(BaseModel):
    """Registro de paciente a respaldar en Convex (segunda salida).
    Nucleo Optional (Etapa 9 campos-dinamicos): un campo desactivado en el
    panel puede faltar en pacientes nuevos — espejo del schema Convex ampliado."""
    codigo_estudio: str = Field(..., min_length=1, description="UUID/clave única (idempotencia)")
    sitio_anatomico: Optional[str] = None
    sexo: Optional[str] = None
    edad: Optional[int] = None
    peso_kg: Optional[float] = None
    talla_cm: Optional[float] = None
    imc: Optional[float] = None
    nivel_deporte: Optional[str] = None
    dias_ejercicio_semana: Optional[int] = None
    horas_ejercicio_dia: Optional[float] = None
    condicion_riesgo: Optional[List[str]] = None
    toma_farmaco: Optional[bool] = None
    fecha_adquisicion: Optional[str] = None
    frax_score: Optional[float] = None
    notas: Optional[str] = None
    enlace: Optional[str] = None
    # Parámetros de análisis (espejan el esquema local; opcionales)
    pi_us: Optional[float] = None
    pi_mri: Optional[float] = None
    ct_th_us: Optional[float] = None
    ct_th_mri: Optional[float] = None
    t2_corto: Optional[float] = None
    pct_senal_corto: Optional[float] = None
    pct_senal_largo: Optional[float] = None
    t2_largo: Optional[float] = None
    # Valores de campos dinamicos {field_key: valor} — viajan con el paciente
    # (runbook campos-dinamicos, Etapa 9). None = no tocar los extras remotos.
    campos_extra: Optional[Dict[str, Any]] = None


class UpsertResult(BaseModel):
    success: bool
    action: Optional[str] = Field(None, description="'created' | 'updated'")
    id: Optional[str] = None
    message: str = ""


class PacienteRemoteList(BaseModel):
    count: int
    pacientes: List[Dict[str, Any]] = Field(default_factory=list)
