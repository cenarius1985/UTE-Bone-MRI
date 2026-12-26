"""
Schemas para el registro de pacientes del estudio MRI-US.

Campos definidos por criterios del comite de etica:
  - Sin datos identificables (nombre, RUT)
  - codigo_estudio anonimizado (SITIO-YYYYMMDDHHMMSS, paridad con la web)
  - Solo variables demograficas cuantificables
"""

from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator, model_validator


# ── Enumeraciones ─────────────────────────────────────────────────────────────

class SitioAnatomico(str, Enum):
    TIBIA       = "Tibia"
    RADIO       = "Radio"
    TIBIA_RADIO = "Tibia+Radio"


class Sexo(str, Enum):
    M = "M"
    F = "F"


class NivelDeporte(str, Enum):
    SEDENTARIO = "Sedentario"
    LEVE       = "Leve"
    MODERADO   = "Moderado"
    INTENSO    = "Intenso"


class CondicionRiesgo(str, Enum):
    DIABETES      = "Diabetes"
    HIPERTENSION  = "Hipertension"
    OSTEOPOROSIS  = "Osteoporosis"
    OSTEOPENIA    = "Osteopenia"
    ALERGIA       = "Alergia"
    NINGUNA       = "Ninguna"


# ── Schemas de entrada / salida ───────────────────────────────────────────────

class PacienteCreate(BaseModel):
    # Se autogenera como SITIO-YYYYMMDDHHMMSS (paridad con la plataforma web,
    # ver _generar_codigo_estudio). Se permite pasarlo para "migrar a local"
    # un paciente remoto preservando el MISMO codigo (mismo paciente local⇄remoto).
    codigo_estudio:         Optional[str] = Field(None, description="Si se omite, se genera SITIO-YYYYMMDDHHMMSS (formato web).")
    # Nucleo: los tipos/rangos se validan aqui; la OBLIGATORIEDAD es data-driven
    # (defs activas de CampoPaciente, Etapa 3) — un campo nucleo desactivado
    # deja de exigirse sin tocar este schema.
    sitio_anatomico:        Optional[SitioAnatomico] = None
    sexo:                   Optional[Sexo] = None
    edad:                   Optional[int]   = Field(None, ge=20, le=100)
    peso_kg:                Optional[float] = Field(None, gt=0, le=300)
    talla_cm:               Optional[float] = Field(None, gt=0, le=250)
    nivel_deporte:          Optional[NivelDeporte] = None
    dias_ejercicio_semana:  Optional[int]   = Field(None, ge=0, le=7)
    horas_ejercicio_dia:    Optional[float] = Field(None, ge=0, le=24)
    condicion_riesgo:       Optional[List[CondicionRiesgo]] = None
    toma_farmaco:           Optional[bool] = None
    fecha_adquisicion:      Optional[date] = None
    frax_score:             Optional[float] = Field(None, ge=0, le=100)
    notas:                  Optional[str]   = Field(None, max_length=500)
    enlace:                 Optional[str]   = Field(None, max_length=200, description="Enlace/código de referencia externo (ej. 3456-234)")

    # ── Parametros de analisis (opcionales, se completan en distintas etapas) ──
    pi_us:                  Optional[float] = Field(None, ge=0, description="PI (US): Parametro de imagen por ultrasonido (adim)")
    pi_mri:                 Optional[float] = Field(None, ge=0, description="PI (MRI): Parametro de imagen por resonancia magnetica (adim)")
    ct_th_us:               Optional[float] = Field(None, ge=0, description="Ct.Th (US): Espesor cortical por ultrasonido (mm)")
    ct_th_mri:              Optional[float] = Field(None, ge=0, description="Ct.Th (MRI): Espesor cortical por resonancia magnetica (mm)")
    t2_corto:               Optional[float] = Field(None, ge=0, description="T2 Corto*: Componente corto de T2* (ms)")
    pct_senal_corto:        Optional[float] = Field(None, ge=0, le=100, description="% senal corto")
    pct_senal_largo:        Optional[float] = Field(None, ge=0, le=100, description="% senal largo")
    t2_largo:               Optional[float] = Field(None, ge=0, description="T2 Largo*: Componente largo de T2* (ms)")

    # Valores de campos dinamicos: {field_key: valor}. Se validan data-driven
    # contra las definiciones activas de CampoPaciente (tipo/opciones/rango).
    campos_extra:           Dict[str, Any] = Field(default_factory=dict)

    @field_validator("condicion_riesgo")
    @classmethod
    def validar_condicion_riesgo(
        cls, v: Optional[List[CondicionRiesgo]]
    ) -> Optional[List[CondicionRiesgo]]:
        if v is not None and CondicionRiesgo.NINGUNA in v and len(v) > 1:
            raise ValueError("'Ninguna' no puede combinarse con otras condiciones.")
        return v

    @property
    def imc(self) -> Optional[float]:
        # Precision COMPLETA al almacenar (runbook §1.2-bis): el redondeo a 2
        # decimales es solo visual (UI/PDF/Excel), nunca del dato guardado.
        if not self.peso_kg or not self.talla_cm:
            return None
        return self.peso_kg / (self.talla_cm / 100) ** 2


class PacienteUpdate(BaseModel):
    """Actualizacion parcial — todos los campos opcionales."""
    sitio_anatomico:        Optional[SitioAnatomico]          = None
    sexo:                   Optional[Sexo]                     = None
    edad:                   Optional[int]                      = Field(None, ge=20, le=100)
    peso_kg:                Optional[float]                    = Field(None, gt=0, le=300)
    talla_cm:               Optional[float]                    = Field(None, gt=0, le=250)
    nivel_deporte:          Optional[NivelDeporte]             = None
    dias_ejercicio_semana:  Optional[int]                      = Field(None, ge=0, le=7)
    horas_ejercicio_dia:    Optional[float]                    = Field(None, ge=0, le=24)
    condicion_riesgo:       Optional[List[CondicionRiesgo]]    = None
    toma_farmaco:           Optional[bool]                     = None
    fecha_adquisicion:      Optional[date]                     = None
    frax_score:             Optional[float]                    = Field(None, ge=0, le=100)
    notas:                  Optional[str]                      = Field(None, max_length=500)
    enlace:                 Optional[str]                      = Field(None, max_length=200)
    pi_us:                  Optional[float]                    = Field(None, ge=0)
    pi_mri:                 Optional[float]                    = Field(None, ge=0)
    ct_th_us:               Optional[float]                    = Field(None, ge=0)
    ct_th_mri:              Optional[float]                    = Field(None, ge=0)
    t2_corto:               Optional[float]                    = Field(None, ge=0)
    pct_senal_corto:        Optional[float]                    = Field(None, ge=0, le=100)
    pct_senal_largo:        Optional[float]                    = Field(None, ge=0, le=100)
    t2_largo:               Optional[float]                    = Field(None, ge=0)
    campos_extra:           Optional[Dict[str, Any]]           = None


class PacienteResponse(BaseModel):
    """Respuesta al crear o consultar un paciente.
    Los campos nucleo son opcionales: un doc puede carecer de un campo que fue
    desactivado antes de su registro (los antiguos los tienen todos)."""
    object_id:              str
    codigo_estudio:         str
    sitio_anatomico:        Optional[str] = None
    sexo:                   Optional[str] = None
    edad:                   Optional[int] = None
    peso_kg:                Optional[float] = None
    talla_cm:               Optional[float] = None
    imc:                    Optional[float] = None
    nivel_deporte:          Optional[str] = None
    dias_ejercicio_semana:  Optional[int] = None
    horas_ejercicio_dia:    Optional[float] = None
    condicion_riesgo:       List[str] = Field(default_factory=list)
    toma_farmaco:           Optional[bool] = None
    fecha_adquisicion:      Optional[str] = None
    frax_score:             Optional[float] = None
    notas:                  Optional[str] = None
    enlace:                 Optional[str] = None
    pi_us:                  Optional[float] = None
    pi_mri:                 Optional[float] = None
    ct_th_us:               Optional[float] = None
    ct_th_mri:              Optional[float] = None
    t2_corto:               Optional[float] = None
    pct_senal_corto:        Optional[float] = None
    pct_senal_largo:        Optional[float] = None
    t2_largo:               Optional[float] = None
    campos_extra:           Dict[str, Any] = Field(default_factory=dict)
    created_at:             Optional[str] = None


class PacienteListResponse(BaseModel):
    total:     int
    pacientes: List[PacienteResponse]
