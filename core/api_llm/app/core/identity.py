"""
Identidad del llamante — quién está pidiendo el análisis.

POR QUÉ EXISTE
--------------
Las credenciales de los proveedores LLM son POR USUARIO: cada persona guarda su
propia API key. Para leer la clave correcta hay que saber quién llama, y hasta
ahora este módulo no lo sabía: `auth.py` sólo validaba el header `X-Source` y,
opcionalmente, una API key de servicio compartida. Ninguno de los dos identifica
a una persona.

CÓMO
----
No se inventa un sistema de sesiones nuevo. El frontend ya usa el SDK de Parse
en el navegador (`frontend/src/utils/parseClient.ts`, `AuthGuard.tsx`), así que
tiene un session token válido. Se envía en `X-Parse-Session-Token` y aquí se
valida consultando la clase `_Session` con la Master Key:

    GET {PARSE_SERVER_URL}/sessions?where={"sessionToken": "..."}

POR QUÉ ASÍ Y NO CON /users/me
------------------------------
`/users/me` es el camino obvio y fue el primer intento, pero **no funciona desde
este core**: devuelve 403 `{"error":"unauthorized"}` incluso con un token válido
y sin expirar. Parse exige para esa ruta la Javascript Key que usa el navegador
(`NEXT_PUBLIC_PARSE_JS_KEY`), y `llm-api` no la tiene — comprobado contra el
servidor real.

Consultar `_Session` con la Master Key resuelve eso y encima es mejor:

  · La Master Key ya está configurada en este core (`parse_service.py` la usa),
    así que no se añade ningún privilegio nuevo ni una clave más que gestionar.
  · Devuelve `expiresAt`, de modo que la expiración se comprueba explícitamente
    en vez de confiar en que el servidor la aplique.
  · Es una sola llamada.

LLAMANTES SIN USUARIO
---------------------
`scripts/coordinador.py` y otros cores no tienen sesión: corren solos. Se
resuelven como SISTEMA, y usarán la fila de credenciales con `user = null`. Si
no, los procesos automáticos se quedarían sin poder llamar a nada.

    origen                        →  identidad
    ────────────────────────────────────────────────────────
    frontend + token válido       →  usuario (su objectId)
    frontend sin token / inválido →  401, no se adivina
    core:* / script               →  SISTEMA

CACHÉ
-----
Sin caché, cada análisis haría dos llamadas a Parse (validar + el análisis).
Se cachea la validación unos minutos. El coste de la caché es que revocar una
sesión tarda hasta el TTL en surtir efecto aquí; con un TTL corto y siendo una
herramienta de laboratorio en red local, es un intercambio razonable.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, Optional, Tuple

import httpx
from fastapi import Header, HTTPException, status

from app.core.config import (
    IDENTITY_CACHE_TTL_S,
    PARSE_APP_ID,
    PARSE_MASTER_KEY,
    PARSE_SERVER_URL,
)


def _ya_expiro(iso: str) -> bool:
    """
    ¿La fecha ISO-8601 de Parse queda en el pasado?

    Ante una fecha ilegible devuelve False —no se invalida la sesión— porque un
    fallo de parseo es un problema nuestro, no del usuario, y echarlo de la
    sesión por eso sería peor que ignorar la comprobación.
    """
    try:
        fecha = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return False
    if fecha.tzinfo is None:
        fecha = fecha.replace(tzinfo=timezone.utc)
    return fecha <= datetime.now(timezone.utc)


# ── Identidad resuelta ────────────────────────────────────────────────────────

#: `user_id = None` significa SISTEMA (procesos sin sesión), no "desconocido":
#: los desconocidos no llegan hasta aquí, se rechazan antes con 401.
@dataclass(frozen=True)
class Identidad:
    user_id: Optional[str]
    username: Optional[str]
    es_sistema: bool

    @property
    def clave_config(self) -> Optional[str]:
        """Con qué `user` buscar las credenciales. None = fila de sistema."""
        return None if self.es_sistema else self.user_id


SISTEMA = Identidad(user_id=None, username=None, es_sistema=True)


# ── Caché de validaciones ─────────────────────────────────────────────────────

# token → (identidad, momento de expiración). En memoria del proceso: si el
# contenedor se reinicia se revalida, que es lo correcto.
_cache: Dict[str, Tuple[Identidad, float]] = {}


def _cache_get(token: str) -> Optional[Identidad]:
    entrada = _cache.get(token)
    if not entrada:
        return None
    identidad, expira = entrada
    if time.monotonic() >= expira:
        _cache.pop(token, None)
        return None
    return identidad


def _cache_put(token: str, identidad: Identidad) -> None:
    _cache[token] = (identidad, time.monotonic() + IDENTITY_CACHE_TTL_S)


def limpiar_cache() -> None:
    """Vacía la caché. Para tests y para forzar revalidación tras un cambio."""
    _cache.clear()


# ── Validación contra Parse ───────────────────────────────────────────────────

class IdentityError(Exception):
    """Parse no pudo consultarse (caído, mal configurado, red)."""


async def validar_session_token(token: str) -> Optional[Identidad]:
    """
    Valida el token contra Parse. Devuelve la Identidad, o None si el token no
    es válido.

    Distingue "token inválido" (None) de "no pude preguntar" (IdentityError). No
    son lo mismo: lo primero es culpa del llamante y lo segundo del servicio, y
    tratarlos igual haría que una caída de Parse pareciera un problema de
    credenciales.
    """
    cacheada = _cache_get(token)
    if cacheada is not None:
        return cacheada

    url = f"{PARSE_SERVER_URL}/sessions"
    headers = {
        "X-Parse-Application-Id": PARSE_APP_ID,
        "X-Parse-Master-Key": PARSE_MASTER_KEY,
    }
    params = {"where": json.dumps({"sessionToken": token}), "limit": 1}
    try:
        async with httpx.AsyncClient(timeout=10.0) as cli:
            r = await cli.get(url, headers=headers, params=params)
    except httpx.HTTPError as exc:
        raise IdentityError(f"No se pudo validar la sesión contra Parse: {exc}") from exc

    if r.status_code >= 400:
        raise IdentityError(
            f"Parse respondió {r.status_code} al validar la sesión: {r.text[:200]}"
        )

    resultados = r.json().get("results", [])
    if not resultados:
        return None  # el token no corresponde a ninguna sesión

    sesion = resultados[0]

    # Expiración comprobada aquí y no delegada: la consulta con Master Key
    # devuelve la sesión aunque haya caducado.
    expira_iso = (sesion.get("expiresAt") or {}).get("iso")
    if expira_iso and _ya_expiro(expira_iso):
        return None

    user_id = (sesion.get("user") or {}).get("objectId")
    if not user_id:
        raise IdentityError("La sesión de Parse no apunta a ningún usuario.")

    identidad = Identidad(
        user_id=user_id,
        username=None,  # `_Session` sólo trae el puntero; el nombre no hace falta
        es_sistema=False,
    )
    _cache_put(token, identidad)
    return identidad


# ── Dependencia FastAPI ───────────────────────────────────────────────────────

async def resolve_identity(
    x_source: str = Header(..., alias="X-Source"),
    x_parse_session_token: Optional[str] = Header(
        default=None, alias="X-Parse-Session-Token"
    ),
) -> Identidad:
    """
    Resuelve quién llama, según la tabla del docstring del módulo.

    Se apoya en `X-Source`, que `require_source` ya valida en las rutas de
    inferencia. Aquí sólo se usa para decidir si se espera una sesión.
    """
    es_frontend = x_source == "frontend"

    if not es_frontend:
        # core:* y script no tienen sesión: son procesos, no personas.
        return SISTEMA

    if not x_parse_session_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=(
                "Falta el header X-Parse-Session-Token. Las credenciales de los "
                "proveedores LLM son por usuario, así que el frontend debe "
                "identificarse con su sesión de Parse."
            ),
        )

    try:
        identidad = await validar_session_token(x_parse_session_token)
    except IdentityError as exc:
        # 503, no 401: el token puede ser perfectamente válido; el problema es
        # que no se pudo comprobar.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    if identidad is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sesión inválida o expirada. Volvé a iniciar sesión.",
        )
    return identidad
