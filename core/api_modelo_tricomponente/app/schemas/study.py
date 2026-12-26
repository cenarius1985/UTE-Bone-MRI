"""Schemas para el registro de estudios MRI (Etapa 6)."""
from __future__ import annotations
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel


class EstadoEstudio(str, Enum):
    PENDIENTE      = "pendiente"
    RECONSTRUYENDO = "reconstruyendo"
    COMPLETADO     = "completado"
    ERROR          = "error"


class EstudioCreate(BaseModel):
    paciente_id:    str
    codigo_estudio: str
    archivos_dat:   List[str]
    archivo_npz:    str
    ruta_relativa:  str   # input_path para reconstruction-api


class EstudioResponse(BaseModel):
    object_id:              str
    codigo_estudio:         str
    paciente_id:            str
    fecha_carga:            str
    archivos_dat:           List[str]
    archivo_npz:            str
    estado:                 EstadoEstudio
    job_id_reconstruccion:  Optional[str] = None
    ruta_relativa:          str
    error_msg:              Optional[str] = None
    created_at:             Optional[str] = None


class EstudioListResponse(BaseModel):
    total:    int
    estudios: List[EstudioResponse]
