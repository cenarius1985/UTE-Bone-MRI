"""
Quién soy — resolución de identidad del llamante.

Existe por dos motivos:

  1. Diagnóstico. Cuando las credenciales por usuario no funcionen, la primera
     pregunta será "¿me está reconociendo?". Sin este endpoint habría que
     deducirlo del comportamiento de otra ruta.
  2. La UI de Settings necesita saber si hay sesión válida ANTES de ofrecer
     guardar una API key, para no dejar al usuario escribirla y perderla.

No devuelve nada sensible: sólo el objectId y el username, que el frontend ya
conoce por su propia sesión.
"""

from fastapi import APIRouter, Depends

from app.core.identity import Identidad, resolve_identity
from app.schemas.identity import IdentityResponse


router = APIRouter(prefix="/identity", tags=["Identidad"])


@router.get("", response_model=IdentityResponse)
async def whoami(identidad: Identidad = Depends(resolve_identity)):
    """
    Resuelve la identidad del llamante.

    - `frontend` con sesión válida → el usuario.
    - `frontend` sin sesión o inválida → 401 (lo levanta la dependencia).
    - `core:*` / `script` → identidad de SISTEMA.
    """
    return IdentityResponse(
        user_id=identidad.user_id,
        username=identidad.username,
        es_sistema=identidad.es_sistema,
        clave_config=identidad.clave_config,
    )
