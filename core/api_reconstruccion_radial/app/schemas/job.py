"""
Esquemas Pydantic para el ciclo de vida de un Job de reconstrucción.
"""

from __future__ import annotations

from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field


class JobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    ERROR = "error"


class JobSummary(BaseModel):
    """Información resumida de un job — usada en listados."""
    job_id: str = Field(..., description="UUID único del job")
    job_name: str = Field(..., description="Nombre descriptivo (ej: 'paciente_01')")
    status: JobStatus
    input_path: str = Field(..., description="Ruta de entrada dentro de /data")
    output_path: str = Field(..., description="Ruta de salida dentro de /results")
    created_at: str = Field(..., description="ISO 8601 con timezone Chile")
    algorithms: List[str] = Field(..., description="Algoritmos solicitados")


class JobDetail(JobSummary):
    """Detalle completo de un job — usado en GET /jobs/{job_id}."""
    progress: int = Field(0, ge=0, le=100, description="Porcentaje completado (0-100)")
    started_at: Optional[str] = Field(None, description="Inicio de ejecución (ISO 8601)")
    finished_at: Optional[str] = Field(None, description="Fin de ejecución (ISO 8601)")
    error_msg: Optional[str] = Field(None, description="Mensaje de error si status=error")
    algorithms_completed: List[str] = Field(
        default_factory=list,
        description="Algoritmos ya procesados"
    )
