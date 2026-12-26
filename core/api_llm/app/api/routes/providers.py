"""
Configuración de proveedores LLM — credenciales por usuario.

Cada ruta resuelve la identidad con `resolve_identity` y opera SÓLO sobre las
credenciales de quien llama (`identidad.clave_config`). No hay ninguna ruta que
permita leer o tocar las de otro usuario: no es un permiso que falte, es que no
existe el camino.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.crypto import CryptoIlegible, CryptoNoConfigurado
from app.core.identity import Identidad, resolve_identity
from app.schemas.providers import (
    ActivoResponse,
    GuardarCredencialRequest,
    ProviderEstado,
    ProvidersResponse,
    SetActivoRequest,
)
from app.services import provider_config_service as svc
from app.services import provider_verify_service as verify_svc

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/providers", tags=["Proveedores"])


def _traducir(exc: Exception) -> HTTPException:
    """
    Convierte los errores del servicio en algo accionable.

    Importa distinguirlos: "falta configurar el secreto del servidor" y "tu
    clave está mal" se arreglan en sitios distintos y por personas distintas.
    """
    if isinstance(exc, CryptoNoConfigurado):
        return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    if isinstance(exc, CryptoIlegible):
        return HTTPException(status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, svc.ProviderConfigError):
        return HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc))
    logger.exception("Error inesperado en configuración de proveedores")
    return HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Error interno.")


@router.get("", response_model=ProvidersResponse)
async def listar(identidad: Identidad = Depends(resolve_identity)):
    """Estado de todos los proveedores del usuario + su selección activa."""
    try:
        estados = svc.listar_estado(identidad.clave_config)
        activo = svc.get_activo(identidad.clave_config)
    except Exception as exc:
        raise _traducir(exc) from exc
    return ProvidersResponse(
        providers=[ProviderEstado(**e) for e in estados],
        activo=ActivoResponse(**activo),
    )


# ── OJO CON EL ORDEN ─────────────────────────────────────────────────────────
# Las rutas de `/active` van ANTES que las de `/{provider}`. FastAPI resuelve por
# orden de declaración, así que con `/{provider}` primero un `PUT /active` se
# interpretaría como "guardar credencial del proveedor llamado 'active'" — y
# fallaría con un mensaje sobre proveedores desconocidos, sin pista de la causa
# real.

@router.get("/active", response_model=ActivoResponse)
async def get_activo(identidad: Identidad = Depends(resolve_identity)):
    try:
        return ActivoResponse(**svc.get_activo(identidad.clave_config))
    except Exception as exc:
        raise _traducir(exc) from exc


@router.put("/active", response_model=ActivoResponse)
async def set_activo(
    body: SetActivoRequest,
    identidad: Identidad = Depends(resolve_identity),
):
    """
    Fija el proveedor y modelo activos.

    Rechaza activar un proveedor remoto sin API key guardada: dejarlo activar
    para que falle en el primer análisis sería informar del problema en el peor
    momento posible.
    """
    try:
        return ActivoResponse(
            **svc.set_activo(
                identidad.clave_config, body.provider_activo, body.modelo_activo
            )
        )
    except Exception as exc:
        raise _traducir(exc) from exc


@router.post("/{provider}/verify")
async def verificar(provider: str, identidad: Identidad = Depends(resolve_identity)):
    """
    Comprueba que el proveedor sigue respondiendo como se espera — D9.

    Es lo que dispara el botón "Probar conexión". Devuelve un estado
    (`ok` / `degradado` / `roto`) y el detalle de cada comprobación, no un
    simple ✓/✗: cuando algo derive, lo útil es saber QUÉ derivó.

    `degradado` significa que responde pero ya no como se espera —por ejemplo,
    dejó de mandar los contadores de tokens—, que es el caso que ningún error
    haría visible por sí solo.
    """
    try:
        svc.validar_provider(provider)
    except Exception as exc:
        raise _traducir(exc) from exc
    return await verify_svc.verificar(provider, identidad.clave_config)


@router.put("/{provider}", response_model=ProviderEstado)
async def guardar(
    provider: str,
    body: GuardarCredencialRequest,
    identidad: Identidad = Depends(resolve_identity),
):
    """Guarda o actualiza la API key de un proveedor para el usuario que llama."""
    try:
        estado = svc.guardar_credencial(
            user_id=identidad.clave_config,
            provider=provider,
            api_key=body.api_key,
            enabled=body.enabled,
            base_url=body.base_url,
        )
    except Exception as exc:
        raise _traducir(exc) from exc
    # Se loguea el hecho, nunca la clave.
    logger.info("Credencial de %s actualizada (usuario=%s)", provider,
                identidad.clave_config or "SISTEMA")
    return ProviderEstado(**estado)


@router.delete("/{provider}", response_model=ProviderEstado)
async def borrar(provider: str, identidad: Identidad = Depends(resolve_identity)):
    """Borra la credencial. Idempotente: si no había, devuelve el estado vacío."""
    try:
        svc.borrar_credencial(identidad.clave_config, provider)
        estados = {e["provider"]: e for e in svc.listar_estado(identidad.clave_config)}
    except Exception as exc:
        raise _traducir(exc) from exc
    logger.info("Credencial de %s borrada (usuario=%s)", provider,
                identidad.clave_config or "SISTEMA")
    return ProviderEstado(**estados[provider])
