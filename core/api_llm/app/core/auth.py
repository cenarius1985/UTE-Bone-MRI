"""
Autenticación mínima.

Reglas:
  • Header `X-Source` es OBLIGATORIO en todos los POST de inferencia.
    Valores válidos: "frontend" | "core:<nombre>" | "script".
  • Si `LLM_INTERNAL_API_KEY` está seteado en el env, se exige `X-API-Key`
    salvo que el request traiga `X-Internal-Service: 1` (llamadas entre cores
    en la red Docker interna `mri-net`).
  • Si `LLM_INTERNAL_API_KEY` está vacío, la API está abierta — útil en dev
    y cuando el laboratorio confía en su red interna.
"""

from fastapi import Header, HTTPException, status

from app.core.config import INTERNAL_API_KEY, VALID_SOURCE_PREFIXES


def _is_valid_source(source: str) -> bool:
    if source in ("frontend", "script"):
        return True
    if source.startswith("core:") and len(source) > len("core:"):
        return True
    return False


async def require_source(
    x_source: str = Header(..., alias="X-Source"),
) -> str:
    """Valida el header X-Source y lo retorna."""
    if not _is_valid_source(x_source):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Header X-Source inválido: {x_source!r}. "
                f"Esperado: 'frontend', 'script' o 'core:<nombre>' "
                f"(prefijos válidos: {VALID_SOURCE_PREFIXES})."
            ),
        )
    return x_source


async def require_api_key(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    x_internal_service: str | None = Header(default=None, alias="X-Internal-Service"),
) -> None:
    """Aplica la política de auth definida arriba."""
    if not INTERNAL_API_KEY:
        return  # API abierta
    if x_internal_service == "1":
        return  # llamada entre cores en mri-net
    if x_api_key and x_api_key == INTERNAL_API_KEY:
        return
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="API key requerida (X-API-Key) o header X-Internal-Service: 1.",
    )
