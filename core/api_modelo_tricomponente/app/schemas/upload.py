"""
Schemas para la carga masiva de archivos con seguimiento de progreso.

Los TEs se expresan en microsegundos (us), consistente con el sistema.
"""

from __future__ import annotations

from enum import Enum
from typing import Dict, List, Optional

from pydantic import BaseModel, Field

from app.schemas.scan import OrganizerResult, ScanResult


class EstadoSesion(str, Enum):
    ACTIVA      = "activa"
    COMPLETADA  = "completada"
    ERROR       = "error"
    CANCELADA   = "cancelada"


# ── Input ────────────────────────────────────────────────────────────────────

class UploadSessionCreate(BaseModel):
    """Datos para iniciar una sesion de carga."""
    paciente_id:    str            # objectId del Paciente en Parse
    codigo_estudio: str            # UUID del estudio (= subcarpeta en /data_upload/)
    scan_result:    ScanResult     # resultado del escaneo confirmado (estado='listo')


# ── Estado de sesion ──────────────────────────────────────────────────────────

class ArchivoUploadStatus(BaseModel):
    nombre_original: str
    nombre_destino:  Optional[str]
    tamano_bytes:    int
    bytes_recibidos: int = 0
    completado:      bool = False


class UploadSessionResponse(BaseModel):
    session_id:     str
    estado:         EstadoSesion
    paciente_id:    str
    codigo_estudio: str
    archivos:       List[ArchivoUploadStatus]
    progreso_pct:   float = 0.0
    mensaje:        str = "Sesion iniciada"


# ── Chunk ack ─────────────────────────────────────────────────────────────────

class ChunkAck(BaseModel):
    session_id:      str
    nombre_destino:  str
    bytes_recibidos: int
    completado:      bool
    progreso_pct:    float


# ── Finalize ─────────────────────────────────────────────────────────────────

class FinalizeResult(BaseModel):
    session_id:       str
    codigo_estudio:   str
    organizer_result: OrganizerResult
