"""
Schemas para las definiciones de campos dinamicos del registro de pacientes.

Patron "form-definition registry" (runbook campos-dinamicos, Etapa 2):
  - Cada definicion describe UN campo del formulario (nucleo sembrado o dinamico).
  - `field_key` es un slug estable e INMUTABLE: es la clave de sincronizacion
    PI <-> Convex y la clave del valor en `Paciente.campos_extra`.
  - Los campos nucleo (`es_nucleo=True`) guardan su valor en columna propia de
    `Paciente` (`storage="columna"`); los dinamicos en `campos_extra`
    (`storage="campos_extra"`).
"""

from __future__ import annotations

import re
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


# ── Enumeraciones ─────────────────────────────────────────────────────────────

class TipoCampo(str, Enum):
    TEXTO       = "texto"
    NUMERO      = "numero"
    SELECT      = "select"
    MULTISELECT = "multiselect"
    BOOLEANO    = "booleano"
    FECHA       = "fecha"


class StorageCampo(str, Enum):
    COLUMNA      = "columna"        # nucleo: columna tipada de Paciente
    CAMPOS_EXTRA = "campos_extra"   # dinamico: Paciente.campos_extra{field_key}


# field_keys que un campo DINAMICO no puede usar: columnas del nucleo + claves
# de sistema de Parse/API. (El seed del nucleo los crea via servicio, no via API.)
FIELD_KEYS_RESERVADOS = frozenset({
    "codigo_estudio", "sitio_anatomico", "sexo", "edad", "peso_kg", "talla_cm",
    "imc", "nivel_deporte", "dias_ejercicio_semana", "horas_ejercicio_dia",
    "condicion_riesgo", "toma_farmaco", "fecha_adquisicion", "frax_score",
    "notas", "enlace", "pi_us", "pi_mri", "ct_th_us", "ct_th_mri",
    "t2_corto", "t2_largo", "pct_senal_corto", "pct_senal_largo",
    "objectId", "object_id", "createdAt", "created_at", "updatedAt",
    "updated_at", "campos_extra",
})

_FIELD_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{1,49}$")


# ── Schemas de entrada / salida ───────────────────────────────────────────────

class CampoPacienteCreate(BaseModel):
    field_key:   str = Field(..., description="Slug unico e inmutable [a-z0-9_], ej. 'densidad_osea'")
    label:       str = Field(..., min_length=1, max_length=100)
    tipo_campo:  TipoCampo
    opciones:    Optional[List[str]] = Field(None, description="Solo select/multiselect")
    unidad:      Optional[str] = Field(None, max_length=20)
    min:         Optional[float] = Field(None, description="Solo tipo numero")
    max:         Optional[float] = Field(None, description="Solo tipo numero")
    requerido:   bool = False
    orden:       int = 0
    seccion:     str = Field("otros", min_length=1, max_length=50)
    descripcion: Optional[str] = Field(None, max_length=300)
    activo:      bool = True

    @field_validator("field_key")
    @classmethod
    def validar_field_key(cls, v: str) -> str:
        if not _FIELD_KEY_RE.match(v):
            raise ValueError(
                "field_key invalido: minusculas/digitos/guion_bajo, inicia con letra, 2-50 chars."
            )
        if v in FIELD_KEYS_RESERVADOS:
            raise ValueError(f"field_key '{v}' esta reservado (campo del nucleo o de sistema).")
        return v

    @model_validator(mode="after")
    def validar_coherencia(self) -> "CampoPacienteCreate":
        if self.tipo_campo in (TipoCampo.SELECT, TipoCampo.MULTISELECT):
            if not self.opciones:
                raise ValueError("Los campos select/multiselect requieren 'opciones'.")
            limpias = [o.strip() for o in self.opciones if o.strip()]
            if len(limpias) < 2:
                raise ValueError("Se requieren al menos 2 opciones no vacias.")
            if len(set(limpias)) != len(limpias):
                raise ValueError("Las opciones no pueden repetirse.")
            self.opciones = limpias
        elif self.opciones:
            raise ValueError(f"'opciones' no aplica al tipo '{self.tipo_campo.value}'.")

        if self.tipo_campo != TipoCampo.NUMERO and (self.min is not None or self.max is not None):
            raise ValueError("'min'/'max' solo aplican al tipo 'numero'.")
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError("'min' no puede ser mayor que 'max'.")
        return self


class CampoPacienteUpdate(BaseModel):
    """Actualizacion parcial. `field_key`, `es_nucleo` y `storage` son inmutables.
    Cambiar `tipo_campo` solo se permite (en el servicio) si el campo es dinamico
    y ningun paciente tiene valor guardado."""
    label:       Optional[str] = Field(None, min_length=1, max_length=100)
    tipo_campo:  Optional[TipoCampo] = None
    opciones:    Optional[List[str]] = None
    unidad:      Optional[str] = Field(None, max_length=20)
    min:         Optional[float] = None
    max:         Optional[float] = None
    requerido:   Optional[bool] = None
    orden:       Optional[int] = None
    seccion:     Optional[str] = Field(None, min_length=1, max_length=50)
    descripcion: Optional[str] = Field(None, max_length=300)


class CampoPacienteResponse(BaseModel):
    object_id:   str
    field_key:   str
    label:       str
    tipo_campo:  str
    opciones:    Optional[List[str]] = None
    unidad:      Optional[str] = None
    min:         Optional[float] = None
    max:         Optional[float] = None
    requerido:   bool = False
    orden:       int = 0
    seccion:     str = "otros"
    descripcion: Optional[str] = None
    activo:      bool = True
    es_nucleo:   bool = False
    storage:     str = StorageCampo.CAMPOS_EXTRA.value
    depende_de:  Optional[List[str]] = None
    origen:      str = "proyecto-informatico"
    updated_at:  Optional[str] = None
    created_at:  Optional[str] = None


class CampoPacienteListResponse(BaseModel):
    total:  int
    campos: List[CampoPacienteResponse]


class ReorderRequest(BaseModel):
    """Nuevo orden completo: lista de field_keys tal como deben quedar."""
    field_keys: List[str] = Field(..., min_length=1)


class CampoImportIn(BaseModel):
    """Definicion COMPLETA que llega del remoto (pull) — sin validar reservados:
    el import es la via legitima para que defs del nucleo/otras maquinas entren.
    tipo_campo como str libre: se valida en el servicio (invalido → conflicto)."""
    field_key:   str
    label:       str
    tipo_campo:  str
    opciones:    Optional[List[str]] = None
    unidad:      Optional[str] = None
    min:         Optional[float] = None
    max:         Optional[float] = None
    requerido:   bool = False
    orden:       int = 0
    seccion:     str = "otros"
    descripcion: Optional[str] = None
    activo:      bool = True
    es_nucleo:   bool = False
    storage:     str = StorageCampo.CAMPOS_EXTRA.value
    depende_de:  Optional[List[str]] = None
    origen:      str = "mri-us"
    updated_at:  str = ""


class ImportRequest(BaseModel):
    campos: List[CampoImportIn] = Field(..., min_length=1)


class ImportResumen(BaseModel):
    """Resultado del pull: que se creo/actualizo/omitio (LWW) o choco."""
    creados:      List[str] = Field(default_factory=list)
    actualizados: List[str] = Field(default_factory=list)
    omitidos:     List[str] = Field(default_factory=list)   # remoto igual o mas viejo
    conflictos:   List[str] = Field(default_factory=list)   # tipo invalido / cambio de tipo prohibido


class SeedResponse(BaseModel):
    creados:    List[str]
    existentes: List[str]
