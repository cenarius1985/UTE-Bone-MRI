"""
Credenciales de proveedores LLM y selección activa — POR USUARIO.

Dos clases Parse:

  · LLMProviderConfig — una fila por (usuario, proveedor). Guarda la API key
    cifrada (ver core/crypto.py). `user = null` es la fila de SISTEMA, la que
    usan los procesos sin sesión (core:*, script).

  · LLMActiveConfig — una fila por usuario. Qué proveedor y modelo tiene activos.

INVARIANTE QUE SOSTIENE TODO ESTO
---------------------------------
**Ninguna consulta puede salir sin filtro de usuario.** Un `where` incompleto no
falla ni avisa: simplemente devuelve la fila de otra persona y su API key. Es el
fallo más probable de todo el diseño, así que el filtro se construye en un solo
sitio —`_where_usuario()`— y todas las lecturas pasan por ahí.

La API key NUNCA sale de este módulo en claro salvo por `get_api_key()`, que
existe para que el cliente del proveedor pueda usarla. Todo lo que va hacia el
frontend pasa por `_to_estado()`, que sólo expone `has_key` y `key_hint`.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

import httpx

from app.core import crypto
from app.core.config import (
    PARSE_APP_ID,
    PARSE_CLASS_ACTIVE_CONFIG,
    PARSE_CLASS_PROVIDER_CONFIG,
    PARSE_MASTER_KEY,
    PARSE_SERVER_URL,
    PROVIDER_CUSTOM,
    PROVIDER_LOCAL,
    PROVIDERS_SOPORTADOS,
)

logger = logging.getLogger(__name__)

_TIMEOUT = 15.0


class ProviderConfigError(Exception):
    """Fallo hablando con Parse o configuración inválida."""


# ── Helpers de acceso a Parse ────────────────────────────────────────────────

def _headers() -> Dict[str, str]:
    return {
        "X-Parse-Application-Id": PARSE_APP_ID,
        "X-Parse-Master-Key": PARSE_MASTER_KEY,
        "Content-Type": "application/json",
    }


def _url(clase: str, object_id: Optional[str] = None) -> str:
    base = f"{PARSE_SERVER_URL}/classes/{clase}"
    return f"{base}/{object_id}" if object_id else base


def _puntero_usuario(user_id: str) -> Dict[str, str]:
    return {"__type": "Pointer", "className": "_User", "objectId": user_id}


def _where_usuario(user_id: Optional[str]) -> Dict[str, Any]:
    """
    Filtro por usuario. **Único sitio donde se construye.**

    `user_id = None` es la fila de SISTEMA y se busca explícitamente por
    `user == null`, no omitiendo el campo: omitirlo devolvería las filas de
    todos los usuarios, que es exactamente el fallo que hay que evitar.
    """
    if user_id is None:
        return {"user": {"$exists": False}}
    return {"user": _puntero_usuario(user_id)}


def _get(clase: str, where: Dict[str, Any], limit: int = 1) -> List[Dict[str, Any]]:
    try:
        r = httpx.get(
            _url(clase),
            headers=_headers(),
            params={"where": json.dumps(where), "limit": limit},
            timeout=_TIMEOUT,
        )
        r.raise_for_status()
    except httpx.HTTPError as exc:
        raise ProviderConfigError(f"Parse no respondió al leer {clase}: {exc}") from exc
    return r.json().get("results", [])


def _upsert(clase: str, where: Dict[str, Any], body: Dict[str, Any]) -> None:
    existentes = _get(clase, where)
    try:
        if existentes:
            r = httpx.put(
                _url(clase, existentes[0]["objectId"]),
                headers=_headers(), json=body, timeout=_TIMEOUT,
            )
        else:
            r = httpx.post(_url(clase), headers=_headers(), json=body, timeout=_TIMEOUT)
        r.raise_for_status()
    except httpx.HTTPError as exc:
        raise ProviderConfigError(f"Parse no respondió al guardar en {clase}: {exc}") from exc


# ── Credenciales de proveedor ────────────────────────────────────────────────

def _to_estado(provider: str, doc: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Vista pública de una credencial. **Sin la clave.**

    Todo lo que viaje al frontend tiene que pasar por aquí. Si algún día hace
    falta un campo nuevo, se añade en esta función y no construyendo el dict a
    mano en la ruta, que es como se filtran los secretos.
    """
    if not doc:
        return {
            "provider": provider,
            "configurado": False,
            "has_key": False,
            "key_hint": None,
            "enabled": False,
            "base_url": None,
            "updated_at": None,
        }
    return {
        "provider": provider,
        "configurado": True,
        "has_key": bool(doc.get("api_key_cifrada")),
        "key_hint": doc.get("key_hint"),
        "enabled": bool(doc.get("enabled", True)),
        "base_url": doc.get("base_url"),
        "updated_at": doc.get("updatedAt"),
    }


def _doc_provider(user_id: Optional[str], provider: str) -> Optional[Dict[str, Any]]:
    where = {**_where_usuario(user_id), "provider": provider}
    docs = _get(PARSE_CLASS_PROVIDER_CONFIG, where)
    return docs[0] if docs else None


def validar_provider(provider: str) -> None:
    if provider not in PROVIDERS_SOPORTADOS:
        raise ProviderConfigError(
            f"Proveedor desconocido: {provider!r}. "
            f"Soportados: {', '.join(PROVIDERS_SOPORTADOS)}."
        )


def listar_estado(user_id: Optional[str]) -> List[Dict[str, Any]]:
    """Estado de TODOS los proveedores para ese usuario. Sin claves."""
    docs = _get(PARSE_CLASS_PROVIDER_CONFIG, _where_usuario(user_id), limit=100)
    por_provider = {d.get("provider"): d for d in docs}
    return [_to_estado(p, por_provider.get(p)) for p in PROVIDERS_SOPORTADOS]


def guardar_credencial(
    user_id: Optional[str],
    provider: str,
    api_key: Optional[str],
    enabled: bool = True,
    base_url: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Crea o actualiza la credencial de un proveedor para ese usuario.

    `api_key = None` conserva la que hubiera: permite togglear `enabled` o
    cambiar otros campos sin volver a escribir la clave. Cambiar de servidor exige reemplazarla o borrarla.
    """
    validar_provider(provider)

    if provider == PROVIDER_LOCAL and api_key:
        raise ProviderConfigError(
            f"{PROVIDER_LOCAL} es el modelo local y no usa API key."
        )

    if base_url and not base_url.strip().lower().startswith(("http://", "https://")):
        raise ProviderConfigError(
            f"base_url debe empezar con http:// o https:// (recibido: "
            f"{base_url[:60]!r})."
        )

    body: Dict[str, Any] = {"provider": provider, "enabled": enabled}
    if user_id is not None:
        body["user"] = _puntero_usuario(user_id)
    if base_url is not None:
        if provider == PROVIDER_CUSTOM and not api_key:
            previous = _doc_provider(user_id, provider) or {}
            if previous.get("api_key_cifrada") and previous.get("base_url") != base_url:
                raise ProviderConfigError("Borra la clave anterior o escribe otra antes de cambiar de servidor.")
        body["base_url"] = base_url
    if api_key:
        body["api_key_cifrada"] = crypto.encrypt(api_key)
        body["key_hint"] = crypto.key_hint(api_key)

    where = {**_where_usuario(user_id), "provider": provider}
    _upsert(PARSE_CLASS_PROVIDER_CONFIG, where, body)
    # Se relee en vez de devolver `body`: así lo que ve el usuario es lo que
    # quedó guardado de verdad, no lo que se pretendía guardar.
    return _to_estado(provider, _doc_provider(user_id, provider))


def borrar_credencial(user_id: Optional[str], provider: str) -> bool:
    """Borra la credencial. Devuelve False si no había nada que borrar."""
    validar_provider(provider)
    doc = _doc_provider(user_id, provider)
    if not doc:
        return False
    try:
        r = httpx.delete(
            _url(PARSE_CLASS_PROVIDER_CONFIG, doc["objectId"]),
            headers=_headers(), timeout=_TIMEOUT,
        )
        r.raise_for_status()
    except httpx.HTTPError as exc:
        raise ProviderConfigError(f"Parse no respondió al borrar: {exc}") from exc
    return True


def get_api_key(user_id: Optional[str], provider: str) -> Optional[str]:
    """
    Devuelve la API key EN CLARO para usarla contra el proveedor.

    Único punto por el que la clave sale de este módulo. No debe loguearse ni
    incluirse en respuestas HTTP.
    """
    return get_credencial(user_id, provider)["api_key"]


def get_credencial(user_id: Optional[str], provider: str) -> Dict[str, Any]:
    """
    Credencial completa para el cliente del proveedor: API key y base_url.

    Una sola lectura de Parse: el registry necesita ambas y pediríaselas por
    separado duplicaría el round-trip por análisis. La key sale en claro SOLO
    aquí y en `get_api_key`; hacia el frontend sigue pasando por
    `_to_estado()`.
    """
    doc = _doc_provider(user_id, provider)
    if not doc:
        return {"api_key": None, "base_url": None}
    key = crypto.decrypt(doc["api_key_cifrada"]) if doc.get("api_key_cifrada") else None
    return {"api_key": key, "base_url": doc.get("base_url")}


# ── Selección activa ─────────────────────────────────────────────────────────

def get_activo(user_id: Optional[str]) -> Dict[str, Any]:
    """Qué proveedor/modelo tiene activo ese usuario. Sin fila → local."""
    docs = _get(PARSE_CLASS_ACTIVE_CONFIG, _where_usuario(user_id))
    if not docs:
        return {"provider_activo": PROVIDER_LOCAL, "modelo_activo": None,
                "modo": "local", "configurado": False}
    d = docs[0]
    return {
        "provider_activo": d.get("provider_activo") or PROVIDER_LOCAL,
        "modelo_activo": d.get("modelo_activo"),
        "modo": d.get("modo") or "local",
        "configurado": True,
    }


def set_activo(
    user_id: Optional[str],
    provider_activo: str,
    modelo_activo: Optional[str],
) -> Dict[str, Any]:
    """
    Fija el proveedor y modelo activos.

    `modo` se deriva del proveedor en vez de aceptarse como parámetro: si fueran
    independientes podrían contradecirse (modo='local' con provider='gemini') y
    habría que decidir cuál gana. Derivarlo elimina el estado imposible.
    """
    validar_provider(provider_activo)

    if provider_activo == PROVIDER_CUSTOM:
        # custom no exige clave, pero sin URL del servidor no hay nada que
        # llamar: avisarlo aquí es mejor que activarlo y que falle en el
        # primer análisis.
        cred = get_credencial(user_id, PROVIDER_CUSTOM)
        if not cred["base_url"]:
            raise ProviderConfigError(
                "No se puede activar custom: falta la URL del servidor "
                "(base_url). Guardala primero en Ajustes → Personalizado."
            )
    elif provider_activo != PROVIDER_LOCAL and not get_api_key(user_id, provider_activo):
        raise ProviderConfigError(
            f"No se puede activar {provider_activo}: no hay API key guardada "
            f"para este usuario. Guardala primero."
        )

    body: Dict[str, Any] = {
        "provider_activo": provider_activo,
        "modelo_activo": modelo_activo,
        "modo": "local" if provider_activo == PROVIDER_LOCAL else "remoto",
    }
    if user_id is not None:
        body["user"] = _puntero_usuario(user_id)

    _upsert(PARSE_CLASS_ACTIVE_CONFIG, _where_usuario(user_id), body)
    return get_activo(user_id)
