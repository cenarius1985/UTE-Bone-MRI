"""Schemas de los endpoints de inferencia LLM."""

from datetime import datetime
from typing import Any, Dict, Literal, Optional

from pydantic import BaseModel, Field, field_validator


class AnalyzeParams(BaseModel):
    """Parámetros de generación pasados al modelo (todos opcionales)."""

    temperature: Optional[float] = Field(default=None, ge=0.0, le=2.0)
    top_p: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    max_tokens: Optional[int] = Field(default=None, ge=1, le=8192)
    stop: Optional[list[str]] = Field(default=None, max_length=8)
    # Permite overridear el modelo activo para este request específico.
    model: Optional[str] = Field(default=None, max_length=128)
    # Si False, NO se prepende el system prompt por defecto del config.
    use_default_system: bool = True
    # System prompt adicional (se concatena al default si use_default_system).
    extra_system: Optional[str] = Field(default=None, max_length=4096)


class AnalyzeRequest(BaseModel):
    """Body de POST /api/v1/analyze (sync, stream y async)."""

    prompt: str = Field(..., min_length=1, max_length=64_000)
    context: Optional[Dict[str, Any]] = Field(
        default=None,
        description=(
            "Payload estructurado del consumer. Se persiste en context.json "
            "y NO se concatena al prompt automáticamente — el consumer debe "
            "haberlo serializado en el prompt si quiere que el modelo lo vea."
        ),
    )
    params: Optional[AnalyzeParams] = None
    persist: bool = Field(
        default=True,
        description=(
            "Si False, no escribe nada en disco ni en Parse. Útil para tests "
            "y para llamadas efímeras (ej. preview interactivo del frontend)."
        ),
    )

    @field_validator("prompt")
    @classmethod
    def _trim_prompt(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("prompt no puede estar vacío")
        return v


class AnalyzeResponse(BaseModel):
    """Respuesta de POST /api/v1/analyze (sync)."""

    job_id: str
    #: Modelo y proveedor que respondieron DE VERDAD. Tras un fallback no son
    #: los que se pidieron, y esa diferencia es la que hay que poder ver.
    model: str
    provider: Optional[str] = None
    response: str
    tokens_input: Optional[int] = None
    tokens_output: Optional[int] = None
    latency_ms: float
    parse_object_id: Optional[str] = None
    # ── Fallback (D4) ────────────────────────────────────────────────────────
    # Si el proveedor remoto falló se responde con el LOCAL, pero nunca en
    # silencio: el texto lo generó un modelo distinto del elegido y el consumidor
    # está obligado a poder decirlo.
    fallback: bool = False
    fallback_desde: Optional[str] = None
    fallback_motivo: Optional[str] = None
    persisted: bool = True


class AnalyzeAsyncResponse(BaseModel):
    """Respuesta 202 de POST /api/v1/analyze/async."""

    job_id: str
    poll_url: str
    message: str = "Análisis encolado."


class JobStatusResponse(BaseModel):
    """Estado completo de un job LLM (polling)."""

    job_id: str
    status: Literal["PENDING", "RUNNING", "COMPLETED", "FAILED"]
    poll_url: str
    source: str
    model: str
    consumer_ref: Optional[str] = None
    prompt_preview: Optional[str] = None
    response: Optional[str] = None
    tokens_input: Optional[int] = None
    tokens_output: Optional[int] = None
    latency_ms: Optional[float] = None
    parse_object_id: Optional[str] = None
    error: Optional[str] = None
    created_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    # Edición humana (PUT /analyze/{id}/response). Si False/None,
    # el response sigue siendo el original del modelo.
    edited: Optional[bool] = None
    edited_at: Optional[datetime] = None
    edited_by: Optional[str] = None


class UpdateResponseRequest(BaseModel):
    """Body de PUT /api/v1/analyze/{job_id}/response — edición humana del texto."""

    response: str = Field(..., min_length=1, max_length=64_000)
    edited_by: Optional[str] = Field(default="frontend", max_length=64)
    note: Optional[str] = Field(default=None, max_length=512)

    @field_validator("response")
    @classmethod
    def _trim_response(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("response no puede estar vacío")
        return v


class UpdateResponseResult(BaseModel):
    """Respuesta de PUT /analyze/{job_id}/response."""

    job_id: str
    response: str
    edited: bool = True
    edited_at: datetime
    edited_by: str
    note: Optional[str] = None
