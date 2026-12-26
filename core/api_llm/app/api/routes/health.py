"""Health & readiness."""

from fastapi import APIRouter

from app.core.config import APP_TITLE, APP_VERSION, LLM_MODEL, OLLAMA_URL
from app.schemas.model_info import HealthResponse
from app.services import ollama_client


router = APIRouter()


@router.get("/health", response_model=HealthResponse, tags=["Sistema"])
async def health():
    """Estado de la fachada y del backend Ollama."""
    ollama_up = bool(OLLAMA_URL) and await ollama_client.ping()
    loaded = None
    if ollama_up:
        try:
            if await ollama_client.is_model_loaded(LLM_MODEL):
                loaded = LLM_MODEL
        except Exception:
            pass
    return HealthResponse(
        ok=True,
        service=APP_TITLE,
        version=APP_VERSION,
        ollama_up=ollama_up,
        model_loaded=loaded,
    )


@router.get("/ready", tags=["Sistema"])
async def ready():
    """El acceso al servidor de inferencia se comprueba por usuario."""
    return {"ready": True, "model": LLM_MODEL or None}
