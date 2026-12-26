"""
CRUD de la configuración remota (clase Parse RemoteStorageConfig).

Patrón httpx + Master Key (igual que registro_paciente_service.py).
La config es un singleton por provider ("neon"): se reutiliza el doc existente.
El connection string (con la password) se guarda SIEMPRE cifrado
(crypto.encrypt) y nunca se devuelve en claro; `neon_host` es solo un
display sin secreto (host/base). El doc viejo provider="convex" queda
huérfano e ignorado (la migración a Neon crea un doc nuevo).
"""

from __future__ import annotations

import json
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlparse

import httpx

from app.core import crypto
from app.core.config import (
    NEON_DATABASE_URL_DEFAULT,
    PARSE_APP_ID,
    PARSE_CLASS_REMOTE_CONFIG,
    PARSE_MASTER_KEY,
    PARSE_SERVER_URL,
)

_PROVIDER = "neon"
_TIMEOUT = 15.0


def _headers() -> Dict[str, str]:
    return {
        "X-Parse-Application-Id": PARSE_APP_ID,
        "X-Parse-Master-Key": PARSE_MASTER_KEY,
        "Content-Type": "application/json",
    }


def _base_url() -> str:
    return f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_REMOTE_CONFIG}"


def _get_doc() -> Optional[Dict[str, Any]]:
    """Devuelve el doc de config (provider=neon) o None."""
    params = {"where": json.dumps({"provider": _PROVIDER}), "limit": 1}
    r = httpx.get(_base_url(), headers=_headers(), params=params, timeout=_TIMEOUT)
    r.raise_for_status()
    results = r.json().get("results", [])
    return results[0] if results else None


def _host_display(dsn: str) -> str:
    """Host/base para mostrar (sin credenciales): ep-xxx.neon.tech/neondb."""
    try:
        parsed = urlparse(dsn)
        return f"{parsed.hostname}{parsed.path}"
    except Exception:
        return dsn


def get_status() -> Dict[str, Any]:
    """Estado de la config remota, sin secretos. Mongo manda; si no hay, usa env."""
    doc = _get_doc()
    if doc:
        return {
            "configured": True,
            "enabled": bool(doc.get("enabled", False)),
            "neon_host": doc.get("neon_host"),
            "has_credentials": bool(doc.get("neon_dsn")),
            "updated_at": doc.get("updatedAt"),
        }
    # Fallback por entorno (desarrollo/testing)
    if NEON_DATABASE_URL_DEFAULT:
        return {
            "configured": True,
            "enabled": True,
            "neon_host": _host_display(NEON_DATABASE_URL_DEFAULT),
            "has_credentials": True,
            "updated_at": None,
        }
    return {"configured": False, "enabled": False, "neon_host": None,
            "has_credentials": False, "updated_at": None}


def save_config(
    neon_dsn: str,
    enabled: bool,
    updated_by: Optional[str],
) -> Dict[str, Any]:
    """
    Crea o actualiza la config remota (doc provider=neon). El DSN completo
    (password incluida) se guarda cifrado; el host es derivado para display.
    """
    body: Dict[str, Any] = {
        "provider": _PROVIDER,
        "neon_host": _host_display(neon_dsn),
        "enabled": enabled,
        "neon_dsn": crypto.encrypt(neon_dsn),
    }
    if updated_by:
        body["updated_by"] = updated_by

    doc = _get_doc()
    if doc:
        url = f"{_base_url()}/{doc['objectId']}"
        httpx.put(url, headers=_headers(), json=body, timeout=_TIMEOUT).raise_for_status()
    else:
        httpx.post(_base_url(), headers=_headers(), json=body, timeout=_TIMEOUT).raise_for_status()

    return get_status()


def get_neon_host() -> Optional[str]:
    doc = _get_doc()
    return doc.get("neon_host") if doc else None


def get_decrypted_dsn() -> Optional[str]:
    """Devuelve el connection string en claro SOLO para uso interno (doc Mongo o env)."""
    doc = _get_doc()
    enc = doc.get("neon_dsn") if doc else None
    if enc:
        return crypto.decrypt(enc)
    return NEON_DATABASE_URL_DEFAULT or None


def reveal_secret() -> Dict[str, Any]:
    """
    Devuelve el host y el connection string EN CLARO para que un admin pueda
    copiarlos. El acceso está restringido a la página admin (AdminGuard),
    igual que guardar la config.
    """
    dsn, host = get_connection()
    return {"neon_host": host, "neon_dsn": dsn, "has_credentials": bool(dsn)}


def get_connection() -> Tuple[Optional[str], Optional[str]]:
    """
    Devuelve (dsn_en_claro, host_display) en una sola lectura de Parse.
    Uso interno para abrir la conexión Postgres.
    """
    doc = _get_doc()
    if doc and doc.get("neon_dsn"):
        dsn = crypto.decrypt(doc.get("neon_dsn"))
        return dsn, doc.get("neon_host")
    # Fallback por entorno (desarrollo/testing): Mongo no tiene config.
    if NEON_DATABASE_URL_DEFAULT:
        return NEON_DATABASE_URL_DEFAULT, _host_display(NEON_DATABASE_URL_DEFAULT)
    return None, None
