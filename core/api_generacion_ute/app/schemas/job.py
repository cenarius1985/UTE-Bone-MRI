"""
Schemas Pydantic para el estado y respuesta de los jobs de generación.
"""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel


class JobStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    COMPLETED_WITH_WARNINGS = "COMPLETED_WITH_WARNINGS"
    COMPLETED_WITH_ERRORS = "COMPLETED_WITH_ERRORS"
    FAILED = "FAILED"


class ValidationResult(BaseModel):
    """Resultado de validación física y de timing de la secuencia."""
    timing_ok: bool
    errors: List[str] = []
    warnings: List[str] = []
    hardware_limits: Dict[str, Any] = {}
    sequence_report: Optional[str] = None
    console_log: Optional[str] = None


class FileInfo(BaseModel):
    """Información de un archivo generado."""

    filename: str
    file_type: str          # "seq" | "npz" | "metadata"
    size_bytes: int
    download_url: str       # URL nginx directa (recomendada para archivos grandes)
    api_url: str            # URL a través de la API FastAPI


class BatchSequenceResult(BaseModel):
    """Resultado por secuencia individual dentro de un job batch."""
    te_us: float
    validation: Optional[ValidationResult] = None
    files: List[FileInfo] = []


class JobResponse(BaseModel):
    """Respuesta de creación o consulta de un job."""

    job_id: str
    status: JobStatus
    created_at: datetime
    completed_at: Optional[datetime] = None
    params: Dict[str, Any]
    files: List[FileInfo] = []
    error: Optional[str] = None
    message: Optional[str] = None
    poll_url: Optional[str] = None
    validation: Optional[ValidationResult] = None
    batch_results: Optional[List[BatchSequenceResult]] = None


class JobListResponse(BaseModel):
    """Lista paginada de jobs."""

    total: int
    jobs: List[JobResponse]


class GenerateResponse(BaseModel):
    """Respuesta inmediata al POST /generate (job encolado)."""

    job_id: str
    status: JobStatus
    message: str
    poll_url: str
