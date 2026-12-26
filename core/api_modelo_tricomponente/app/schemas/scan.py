"""
Schemas para el escaneo y clasificacion de archivos de carga masiva.

Los tiempos de eco (TE) se expresan SIEMPRE en microsegundos (us),
consistente con la convencion Siemens y el resto del sistema.
"""

from __future__ import annotations

from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


class EstadoEscaneo(str, Enum):
    LISTO                  = "listo"
    REQUIERE_INTERVENCION  = "requiere_intervencion"
    ERROR                  = "error"


# ── Input ────────────────────────────────────────────────────────────────────

class ArchivoMeta(BaseModel):
    """Metadatos de un archivo enviado desde el frontend (sin bytes)."""
    nombre:       str
    tamano_bytes: int = Field(..., ge=0)


class ScanRequest(BaseModel):
    archivos: List[ArchivoMeta] = Field(..., min_length=1)


# ── Resultados por tipo ───────────────────────────────────────────────────────

class DatInfo(BaseModel):
    """Un archivo .dat clasificado."""
    nombre:         str
    tamano_mb:      float
    te_us:          Optional[float]   # TE en microsegundos; None si no se encontro en nombre
    te_faltante:    bool
    nombre_destino: Optional[str]     # nombre con TE (si ya se conoce), None si faltante


class NpzInfo(BaseModel):
    """El archivo .npz de trayectorias seleccionado."""
    nombre:    str
    tamano_mb: float


class OtroArchivo(BaseModel):
    nombre:    str
    tamano_mb: float
    extension: str


# ── Respuesta del escaneo ─────────────────────────────────────────────────────

class ScanResult(BaseModel):
    estado:          EstadoEscaneo
    archivos_dat:    List[DatInfo]
    archivo_npz:     Optional[NpzInfo]
    archivos_dcm:    List[OtroArchivo]
    archivos_otros:  List[OtroArchivo]
    tamano_total_mb: float
    errores:         List[str] = []
    advertencias:    List[str] = []


# ── Request para actualizar TE de archivos faltantes ─────────────────────────

class TeAsignacion(BaseModel):
    """
    TE asignado manualmente por el usuario a un .dat sin TE en el nombre.
    El valor se ingresa en MICROSEGUNDOS (convencion Siemens).
    Rango tipico UTE: 100 us – 50000 us.
    """
    nombre_original: str
    te_us:           float = Field(..., gt=0, le=500_000)


class TeUpdateRequest(BaseModel):
    asignaciones: List[TeAsignacion] = Field(..., min_length=1)


# ── Resultados de organizacion ────────────────────────────────────────────────

class OrganizerRequest(BaseModel):
    """Solicitud de organizacion: scan result ya confirmado + codigo_estudio."""
    scan_result:    ScanResult
    codigo_estudio: str          # UUID generado al crear el Paciente


class OrganizerResult(BaseModel):
    """Resultado de la organizacion de archivos en reconstruccion_radial/data/."""
    ok:                    bool
    codigo_estudio:        str
    ruta_relativa:         str           # ej: "abc12345" — input_path para reconstruction-api
    ruta_absoluta:         str           # ruta completa en host
    archivos_dat_copiados: List[str]     # nombres destino de .dat
    archivo_npz_ktraj:     str           # siempre "ktraj_data.npz"
    archivos_otros:        List[str]     # archivos en otros/
    errores:               List[str] = []
