"""
Servicio CRUD para la clase Paciente en Parse Server.

Sigue el mismo patron que parse_service.py:
  - httpx.Client (sync)
  - asyncio.to_thread() en route handlers
"""

from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import uuid4

import httpx

from app.core.config import (
    PARSE_APP_ID,
    PARSE_CLASS_PACIENTE,
    PARSE_MASTER_KEY,
    PARSE_SERVER_URL,
)
from app.schemas.registro_paciente import (
    PacienteCreate,
    PacienteListResponse,
    PacienteResponse,
    PacienteUpdate,
)
from app.services import campos_paciente_service

logger = logging.getLogger(__name__)


class ValidacionCamposError(ValueError):
    """Errores de la validacion data-driven (la ruta responde 422)."""


# ── Helpers ───────────────────────────────────────────────────────────────────

def _headers() -> Dict[str, str]:
    return {
        "X-Parse-Application-Id": PARSE_APP_ID,
        "X-Parse-Master-Key":     PARSE_MASTER_KEY,
        "Content-Type":           "application/json",
    }


def _is_configured() -> bool:
    return bool(PARSE_APP_ID and PARSE_MASTER_KEY and PARSE_SERVER_URL)


def _base_url() -> str:
    return f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_PACIENTE}"


def _doc_to_response(doc: Dict[str, Any]) -> PacienteResponse:
    # Tolerante a campos ausentes: un doc puede carecer de un campo nucleo
    # desactivado antes de su registro (los antiguos los tienen todos).
    return PacienteResponse(
        object_id=doc.get("objectId", ""),
        codigo_estudio=doc.get("codigo_estudio", ""),
        sitio_anatomico=doc.get("sitio_anatomico"),
        sexo=doc.get("sexo"),
        edad=doc.get("edad"),
        peso_kg=doc.get("peso_kg"),
        talla_cm=doc.get("talla_cm"),
        imc=doc.get("imc"),
        nivel_deporte=doc.get("nivel_deporte"),
        dias_ejercicio_semana=doc.get("dias_ejercicio_semana"),
        horas_ejercicio_dia=doc.get("horas_ejercicio_dia"),
        condicion_riesgo=doc.get("condicion_riesgo") or [],
        toma_farmaco=doc.get("toma_farmaco"),
        fecha_adquisicion=doc.get("fecha_adquisicion"),
        frax_score=doc.get("frax_score"),
        notas=doc.get("notas"),
        enlace=doc.get("enlace"),
        pi_us=doc.get("pi_us"),
        pi_mri=doc.get("pi_mri"),
        ct_th_us=doc.get("ct_th_us"),
        ct_th_mri=doc.get("ct_th_mri"),
        t2_corto=doc.get("t2_corto"),
        pct_senal_corto=doc.get("pct_senal_corto"),
        pct_senal_largo=doc.get("pct_senal_largo"),
        t2_largo=doc.get("t2_largo"),
        campos_extra=doc.get("campos_extra") or {},
        created_at=doc.get("createdAt"),
    )


def _enum_val(v: Any) -> Any:
    return v.value if hasattr(v, "value") else v


def _generar_codigo_estudio(data: PacienteCreate) -> str:
    """
    Puerto exacto del generador de la plataforma web (MRI-US, /api/pacientes):
    SITIO (solo letras, uppercase, máx 6) + '-' + timestamp UTC YYYYMMDDHHMMSS
    — p. ej. 'TIBIA-20000921234058'. Mismo formato en ambas plataformas para
    que un paciente creado en cualquiera se reconozca en la otra por su código
    (pedido 2026-09-21; antes Docker generaba un UUID tipo 66ba2396-df2b-…,
    imposible de leer). Sin sitio declarado se cae al UUID: no se inventa
    prefijo. 'Tibia+Radio' → 'TIBIAR', igual que la web.
    """
    sitio = _enum_val(data.sitio_anatomico) or ""
    prefijo = re.sub(r"[^A-Za-z]", "", sitio).upper()[:6]
    if not prefijo:
        return str(uuid4())
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    return f"{prefijo}-{stamp}"


def _build_doc(data: PacienteCreate, codigo_estudio: str) -> Dict[str, Any]:
    return {
        "codigo_estudio":        codigo_estudio,
        "sitio_anatomico":       _enum_val(data.sitio_anatomico),
        "sexo":                  _enum_val(data.sexo),
        "edad":                  data.edad,
        "peso_kg":               data.peso_kg,
        "talla_cm":              data.talla_cm,
        "imc":                   data.imc,
        "nivel_deporte":         _enum_val(data.nivel_deporte),
        "dias_ejercicio_semana": data.dias_ejercicio_semana,
        "horas_ejercicio_dia":   data.horas_ejercicio_dia,
        "condicion_riesgo":      [_enum_val(c) for c in (data.condicion_riesgo or [])],
        "toma_farmaco":          data.toma_farmaco,
        "fecha_adquisicion":     data.fecha_adquisicion.isoformat() if data.fecha_adquisicion else None,
        "frax_score":            data.frax_score,
        "notas":                 data.notas,
        "enlace":                data.enlace,
        "pi_us":                 data.pi_us,
        "pi_mri":                data.pi_mri,
        "ct_th_us":              data.ct_th_us,
        "ct_th_mri":             data.ct_th_mri,
        "t2_corto":              data.t2_corto,
        "pct_senal_corto":       data.pct_senal_corto,
        "pct_senal_largo":       data.pct_senal_largo,
        "t2_largo":              data.t2_largo,
        "campos_extra":          data.campos_extra or {},
    }


# ── Operaciones CRUD ──────────────────────────────────────────────────────────

def create_paciente(data: PacienteCreate) -> PacienteResponse:
    """
    Crea un nuevo registro de paciente en Parse.

    Con `codigo_estudio` provisto es una MIGRACIÓN remoto→local (se conserva el
    código del paciente de la web). Sin él, se genera SITIO-YYYYMMDDHHMMSS —
    mismo formato que la plataforma web (ver _generar_codigo_estudio).
    """
    codigo_previo = getattr(data, "codigo_estudio", None)
    codigo_estudio = codigo_previo or _generar_codigo_estudio(data)

    # Validacion data-driven. En MIGRACION se relaja la OBLIGATORIEDAD: el
    # registro de la web sólo exige sitio/sexo/edad, mientras que el alta local
    # exige peso/talla/deporte/… — exigirlos acá revienta el alta con 422 y el
    # paciente de Vercel nunca llega a local (bug 2026-09-21). Tipos y rangos
    # se siguen validando; los campos que falten se completan editando el
    # registro local, igual que en un update parcial.
    errores = campos_paciente_service.validar_valores(
        nucleo=data.model_dump(exclude={"campos_extra"}),
        campos_extra=data.campos_extra or {},
        es_creacion=codigo_previo is None,
        es_migracion=codigo_previo is not None,
    )
    if errores:
        raise ValidacionCamposError("; ".join(errores))

    doc = _build_doc(data, codigo_estudio)
    if codigo_previo is not None:
        # Flag EFIMERO para el beforeSave de Parse (backend/cloud/main.js): le
        # dice que es una migracion remoto->local y que no exija los requeridos
        # del alta local (la web sólo guarda sitio/sexo/edad). El cloud lo
        # remueve antes de guardar — nunca llega a Mongo.
        doc["migracion_remota"] = True
        # Sin condiciones declaradas se guarda AUSENTE, no []: un [] persistido
        # rebotaría cada edición posterior en el beforeSave ("array no vacio").
        if not doc.get("condicion_riesgo"):
            doc["condicion_riesgo"] = None

    if not _is_configured():
        # Modo offline: retornar respuesta simulada para testing
        logger.warning("Parse Server no configurado — paciente no persistido.")
        doc.pop("migracion_remota", None)
        return PacienteResponse(
            object_id="offline_" + codigo_estudio[:8],
            **{k: v for k, v in doc.items()},
        )

    with httpx.Client(timeout=30.0) as client:
        resp = client.post(_base_url(), headers=_headers(), json=doc)
        resp.raise_for_status()
        object_id: str = resp.json()["objectId"]

    doc.pop("migracion_remota", None)
    logger.info("Paciente creado en Parse: objectId=%s, codigo=%s", object_id, codigo_estudio)
    doc["objectId"] = object_id
    return _doc_to_response(doc)


def get_paciente(object_id: str) -> Optional[PacienteResponse]:
    """Obtiene un paciente por objectId de Parse."""
    if not _is_configured():
        return None

    url = f"{_base_url()}/{object_id}"
    with httpx.Client(timeout=30.0) as client:
        resp = client.get(url, headers=_headers())
        # Parse devuelve 404 (no encontrado) o 500 (objectId malformado, p.ej. un
        # _id de Convex de un paciente que sólo existe en remoto). En ambos casos
        # es "no es un paciente local" → None (el endpoint responde 404, no 500).
        if resp.status_code != 200:
            logger.warning("get_paciente: Parse devolvió %s para id '%s'", resp.status_code, object_id)
            return None
    return _doc_to_response(resp.json())


def list_pacientes(
    limit: int = 50,
    skip: int = 0,
    q: Optional[str] = None,
    sexo: Optional[str] = None,
    edad_min: Optional[int] = None,
    edad_max: Optional[int] = None,
    sitio: Optional[str] = None,
    codigo: Optional[str] = None,
) -> PacienteListResponse:
    """
    Lista pacientes con filtros opcionales, resueltos TODOS server-side en
    Parse (el `count` respeta el `where`, asi el paginador del frontend
    recibe el total de la consulta filtrada, no el global).

    q: busqueda textual case-insensitive sobre codigo_estudio, sitio, notas y
       enlace. Se escapa como literal (re.escape): el usuario busca "TIBIA-2026",
       no una expresion regular. Si q es todo digitos, tambien casa por edad
       exacta (edad es numerico en Parse: el $regex solo aplica a strings, se
       agrega como igualdad al $or).
    codigo: coincidencia EXACTA por codigo_estudio (clave de negocio, p.ej.
       para verificar si un paciente remoto ya existe en local sin depender
       del listado paginado).
    """
    if not _is_configured():
        return PacienteListResponse(total=0, pacientes=[])

    where: Dict[str, Any] = {}
    if codigo:
        where["codigo_estudio"] = codigo
    if q and q.strip():
        qs = q.strip()
        rx = {"$regex": re.escape(qs), "$options": "i"}
        where["$or"] = [
            {"codigo_estudio": rx},
            {"sitio_anatomico": rx},
            {"notas": rx},
            {"enlace": rx},
        ]
        if qs.isdigit():
            where["$or"].append({"edad": int(qs)})
    if sexo:
        where["sexo"] = sexo
    if sitio:
        where["sitio_anatomico"] = sitio
    edad: Dict[str, Any] = {}
    if edad_min is not None:
        edad["$gte"] = edad_min
    if edad_max is not None:
        edad["$lte"] = edad_max
    if edad:
        where["edad"] = edad

    params: Dict[str, Any] = {
        "limit": limit,
        "skip":  skip,
        "order": "-createdAt",
        "count": 1,
    }
    if where:
        params["where"] = json.dumps(where)
    with httpx.Client(timeout=30.0) as client:
        resp = client.get(_base_url(), headers=_headers(), params=params)
        resp.raise_for_status()
        data = resp.json()

    total    = data.get("count", 0)
    pacientes = [_doc_to_response(r) for r in data.get("results", [])]
    return PacienteListResponse(total=total, pacientes=pacientes)


def update_paciente(object_id: str, data: PacienteUpdate) -> Optional[PacienteResponse]:
    """Actualizacion parcial de un paciente existente."""
    if not _is_configured():
        return None

    update_doc: Dict[str, Any] = {}
    for field, value in data.model_dump(exclude_none=True).items():
        if isinstance(value, date):
            update_doc[field] = value.isoformat()
        elif isinstance(value, list):
            update_doc[field] = [v.value if hasattr(v, "value") else v for v in value]
        elif hasattr(value, "value"):
            update_doc[field] = value.value
        else:
            update_doc[field] = value

    # Validacion data-driven de los campos dinamicos (Parse reemplaza el
    # objeto campos_extra completo, asi que se valida completo)
    if "campos_extra" in update_doc:
        errores = campos_paciente_service.validar_valores(
            nucleo={}, campos_extra=update_doc["campos_extra"], es_creacion=False,
        )
        if errores:
            raise ValidacionCamposError("; ".join(errores))

    # Recalcular IMC si se actualiza peso o talla — precision COMPLETA
    # (runbook §1.2-bis: el redondeo es solo visual, nunca del dato guardado)
    existing = get_paciente(object_id)
    if existing:
        peso  = update_doc.get("peso_kg",  existing.peso_kg)
        talla = update_doc.get("talla_cm", existing.talla_cm)
        if peso and talla:
            update_doc["imc"] = peso / (talla / 100) ** 2

    url = f"{_base_url()}/{object_id}"
    with httpx.Client(timeout=30.0) as client:
        resp = client.put(url, headers=_headers(), json=update_doc)
        resp.raise_for_status()

    return get_paciente(object_id)


def delete_paciente(object_id: str) -> bool:
    """Elimina un paciente por objectId de Parse. Retorna True si se elimino."""
    if not _is_configured():
        return False

    url = f"{_base_url()}/{object_id}"
    with httpx.Client(timeout=30.0) as client:
        resp = client.delete(url, headers=_headers())
        if resp.status_code == 404:
            return False
        resp.raise_for_status()

    logger.info("Paciente eliminado de Parse: objectId=%s", object_id)
    return True
