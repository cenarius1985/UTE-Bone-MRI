"""
Esquemas Pydantic para requests y responses de extracción de raw data.
"""

from __future__ import annotations

from typing import List

from pydantic import BaseModel, Field, field_validator


# ── Extracción ──────────────────────────────────────────────────────────────────

class ExtractRequest(BaseModel):
    """
    Solicitud para lanzar una extracción de raw data.

    input_path: ruta relativa dentro de /data (ej: "paciente_11111111")
                o absoluta dentro del contenedor (ej: "/data/paciente_11111111").
                Debe contener al menos un archivo .dat de Siemens.
    job_name:   identificador legible para la carpeta de salida.
    last_measurement_only: replica el comportamiento del código científico, que
                usa siempre la última medición (twix_obj[-1]). Hoy solo se admite
                True (informativo); se mantiene para compatibilidad futura.
    """
    input_path: str = Field(
        ...,
        description="Ruta de la carpeta de entrada (relativa a /data o absoluta)",
    )
    job_name: str = Field(
        ...,
        min_length=1,
        max_length=80,
        description="Nombre de la extracción (se usa en la carpeta de salida)",
    )
    last_measurement_only: bool = Field(
        True,
        description="Usar la última medición (twix_obj[-1]). Único modo soportado.",
    )

    @field_validator("job_name")
    @classmethod
    def sanitize_job_name(cls, v: str) -> str:
        # Reemplazar caracteres no seguros para nombres de carpeta
        for ch in r'/\:*?"<>|':
            v = v.replace(ch, "_")
        return v.strip()


class ExtractResponse(BaseModel):
    """Respuesta al lanzar una extracción."""
    job_id: str
    status: str
    output_path: str = Field(..., description="Ruta de salida que se creará en /extracted")
    message: str


# ── Archivos extraídos ──────────────────────────────────────────────────────────

class ExtractedFile(BaseModel):
    """Un archivo .npy generado a partir de un .dat."""
    original_file: str = Field(..., description="Nombre del .dat de origen")
    output_file: str = Field(..., description="Nombre del .npy generado")
    channel_ids: List[int] = Field(default_factory=list)
    shape: List[int] = Field(..., description="Forma final del k-space")
    timestamp: str = Field(..., description="Momento de la extracción")


# ── Listado de resultados ─────────────────────────────────────────────────────

class ExtractionSummary(BaseModel):
    """Resumen de una extracción para listados."""
    extraction_id: str
    job_name: str
    date: str
    created_at: str
    n_extracted: int
    output_path: str


class ExtractionDetail(BaseModel):
    """Detalle completo de una extracción (archivos generados)."""
    backend: str = "twixtools"
    extraction_id: str
    job_name: str
    date: str
    created_at: str
    output_path: str
    files: List[ExtractedFile] = Field(default_factory=list)
    failed_files: List[str] = Field(default_factory=list)
