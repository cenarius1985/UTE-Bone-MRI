"""Schemas de discovery (modelos disponibles, healthcheck extendido)."""

from typing import List, Optional

from pydantic import BaseModel


class ModelEntry(BaseModel):
    name: str
    size_gb: Optional[float] = None
    loaded: bool = False
    digest: Optional[str] = None
    modified_at: Optional[str] = None


class ModelListResponse(BaseModel):
    active: str
    available: List[ModelEntry]


class HealthResponse(BaseModel):
    ok: bool
    service: str
    version: str
    ollama_up: bool
    model_loaded: Optional[str] = None
    error: Optional[str] = None
