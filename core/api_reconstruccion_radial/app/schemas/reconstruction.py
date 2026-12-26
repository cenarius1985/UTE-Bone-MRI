"""
Esquemas Pydantic para requests y responses de reconstrucción y conversión.
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, field_validator

from app.core.config import (
    AVAILABLE_ALGORITHMS,
    DEFAULT_ALGORITHMS,
    TIPO_DEFECTO,
    TIPOS_RECONSTRUCCION,
)


# ── Reconstrucción ─────────────────────────────────────────────────────────────

class ReconstructRequest(BaseModel):
    """
    Solicitud para lanzar una reconstrucción.

    input_path: ruta relativa dentro de /data (ej: "paciente_01")
                o absoluta dentro del contenedor (ej: "/data/paciente_01").
                Radial: carpeta con los .dat y el ktraj_data.npz (o .mat).
                Cartesiana: carpeta que CONTIENE el .dat indicado en dat_file.
    job_name: identificador legible para la carpeta de salida.
    algorithms: por defecto cs, sense y rss. Los conjuntos se solicitan explícitamente.
                (En cartesiana se admite fft, sense y mrireco.)
    params: overrides de los parámetros editables del pipeline (R2), p.ej.
            {"tv_scale": 1e-3, "sense_max_iter": 30}. Claves y rangos en
            radial-reconstruction/src/parametros.py (radial) o
            parametros_cartesiana.py (cartesiana); se validan en el borde
            (422 con campo y motivo) y el dict EFECTIVO queda registrado en
            metadata.json como `parametros_usados`. None = todos los defectos
            del catálogo.
    reconstruction_type: "radial" (defecto, CUDA.jl) o "cartesiana" (puerto de SIEMENSFile: localizer 2D multi-stack y 3D).
    dat_file: OBLIGATORIO en cartesiana — nombre del archivo .dat DENTRO de
            input_path que se va a reconstruir (p.ej. "meas_MID00062_...dat").
    """
    input_path: str = Field(
        ...,
        description="Ruta de la carpeta de entrada (relativa a /data o absoluta)"
    )
    job_name: str = Field(
        ...,
        min_length=1,
        max_length=80,
        description="Nombre del análisis (se usa en el nombre de la carpeta de salida)"
    )
    algorithms: Optional[List[str]] = Field(
        default=None,
        description="Algoritmos a ejecutar. None (defecto) = según el tipo: "
                    "radial → cs, sense, rss; cartesiana → fft, sense. "
                    "Radial opcional: control, m1, m2, m3, m4, w4d, uniform, weighted, fisher. "
                    "Motor radial params.engine: cuda o mrireco. En cartesiana también se admite mrireco."
    )
    params: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Parámetros editables del pipeline (ver GET /params/defaults). "
                    "None = valores por defecto."
    )
    reconstruction_type: str = Field(
        default=TIPO_DEFECTO,
        description="Tipo de reconstrucción: radial (UTE multi-eco, CUDA.jl) o "
                    "cartesiana (2D multi-stack / 3D, motor Julia/CUDA.jl)"
    )
    dat_file: Optional[str] = Field(
        default=None,
        description="En tipo cartesiana: nombre del .dat dentro de input_path"
    )

    @field_validator("algorithms")
    @classmethod
    def validate_algorithms(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        if v is None:
            return None
        invalid = set(v) - set(AVAILABLE_ALGORITHMS)
        if invalid:
            raise ValueError(
                f"Algoritmos no válidos: {invalid}. "
                f"Disponibles: {AVAILABLE_ALGORITHMS}"
            )
        if not v:
            raise ValueError("Se debe especificar al menos un algoritmo.")
        return v

    @field_validator("reconstruction_type")
    @classmethod
    def validate_reconstruction_type(cls, v: str) -> str:
        if v not in TIPOS_RECONSTRUCCION:
            raise ValueError(
                f"Tipo de reconstrucción no válido: {v!r}. "
                f"Disponibles: {TIPOS_RECONSTRUCCION}"
            )
        return v

    @field_validator("dat_file")
    @classmethod
    def validate_dat_file(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and (os.sep in v or "/" in v or ".." in v):
            raise ValueError(
                "dat_file debe ser un NOMBRE de archivo (sin rutas): "
                "la carpeta se elige en input_path."
            )
        return v

    @field_validator("job_name")
    @classmethod
    def sanitize_job_name(cls, v: str) -> str:
        # Reemplazar caracteres no seguros para nombres de carpeta
        for ch in r'/\:*?"<>|':
            v = v.replace(ch, "_")
        return v.strip()


class ReconstructResponse(BaseModel):
    """Respuesta al lanzar una reconstrucción."""
    job_id: str
    status: str
    output_path: str = Field(..., description="Ruta de salida que se creará en /results")
    message: str


# ── Conversión .mat → .npz ────────────────────────────────────────────────────

class ConvertRequest(BaseModel):
    """
    Solicitud para convertir un archivo .mat a .npz.
    mat_path: ruta al archivo .mat dentro del volumen /data.
    """
    mat_path: str = Field(
        ...,
        description="Ruta al archivo .mat (relativa a /data o absoluta)"
    )

    @field_validator("mat_path")
    @classmethod
    def must_be_mat(cls, v: str) -> str:
        if not v.lower().endswith(".mat"):
            raise ValueError("El archivo debe tener extensión .mat")
        return v


class ConvertResponse(BaseModel):
    """Resultado de la conversión .mat → .npz."""
    npz_path: str = Field(..., description="Ruta absoluta del .npz generado")
    success: bool
    keys_found: List[str] = Field(
        default_factory=list,
        description="Claves de arrays encontradas en el .mat"
    )
    message: str


# ── Listado de resultados ─────────────────────────────────────────────────────

class FileTree(BaseModel):
    """Árbol de archivos para un algoritmo dentro de una reconstrucción."""
    magnitude: List[str] = Field(default_factory=list)
    phase: List[str] = Field(default_factory=list)
    real: List[str] = Field(default_factory=list)
    imaginary: Optional[List[str]] = None   # Solo en numpy
    complex_: Optional[List[str]] = Field(None, alias="complex")


class AlgorithmFiles(BaseModel):
    """Archivos generados por un algoritmo (cs, sense o rss)."""
    png: FileTree = Field(default_factory=FileTree)
    numpy: FileTree = Field(default_factory=FileTree)
    dcm: FileTree = Field(default_factory=FileTree)


class ReconstructionDetail(BaseModel):
    """Detalle completo de una reconstrucción (árbol de archivos)."""
    reconstruction_id: str
    job_name: str
    date: str
    created_at: str
    algorithms_completed: List[str]
    output_path: str
    parametros_usados: Dict[str, Any] = Field(default_factory=dict)
    reconstruction: Dict[str, Any] = Field(default_factory=dict)
    files: Dict[str, AlgorithmFiles] = Field(
        default_factory=dict,
        description="Clave = algoritmo ('cs', 'sense', 'rss')"
    )


class ReconstructionSummary(BaseModel):
    """Resumen de una reconstrucción para listados."""
    reconstruction_id: str
    job_name: str
    date: str
    created_at: str
    algorithms_completed: List[str]
    output_path: str
