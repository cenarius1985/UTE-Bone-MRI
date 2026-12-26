"""
Servicio CRUD para la clase CampoPaciente en Parse Server (definiciones de
campos dinamicos del registro de pacientes).

Mismo patron que registro_paciente_service.py: httpx.Client sync +
asyncio.to_thread en los route handlers.

Reglas de negocio (runbook campos-dinamicos §3.1 y §6):
  - `field_key` es unico e inmutable.
  - Nucleo (`es_nucleo=True`): sin borrado en duro, sin cambio de tipo,
    `codigo_estudio` ni se desactiva ni se edita.
  - Dinamicos: borrado en duro / cambio de tipo SOLO si ningun paciente
    tiene valor en `campos_extra.<field_key>`; con datos -> desactivar.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx

from app.core.config import (
    PARSE_APP_ID,
    PARSE_CLASS_CAMPO_PACIENTE,
    PARSE_CLASS_PACIENTE,
    PARSE_MASTER_KEY,
    PARSE_SERVER_URL,
)
from app.schemas.campos_paciente import (
    CampoImportIn,
    CampoPacienteCreate,
    CampoPacienteListResponse,
    CampoPacienteResponse,
    CampoPacienteUpdate,
    ImportResumen,
    SeedResponse,
    StorageCampo,
    TipoCampo,
)

logger = logging.getLogger(__name__)

ORIGEN_LOCAL = "proyecto-informatico"


# ── Errores de negocio (las rutas los mapean a HTTP) ──────────────────────────

class CampoNoEncontrado(Exception):
    pass


class CampoDuplicado(Exception):
    pass


class CampoProtegido(Exception):
    """Operacion prohibida sobre el nucleo o codigo_estudio."""


class CampoConDatos(Exception):
    """Borrado/cambio de tipo con valores existentes en pacientes."""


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
    return f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_CAMPO_PACIENTE}"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _doc_to_response(doc: Dict[str, Any]) -> CampoPacienteResponse:
    return CampoPacienteResponse(
        object_id=doc.get("objectId", ""),
        field_key=doc.get("field_key", ""),
        label=doc.get("label", ""),
        tipo_campo=doc.get("tipo_campo", ""),
        opciones=doc.get("opciones"),
        unidad=doc.get("unidad"),
        min=doc.get("min"),
        max=doc.get("max"),
        requerido=bool(doc.get("requerido", False)),
        orden=int(doc.get("orden", 0)),
        seccion=doc.get("seccion", "otros"),
        descripcion=doc.get("descripcion"),
        activo=bool(doc.get("activo", True)),
        es_nucleo=bool(doc.get("es_nucleo", False)),
        storage=doc.get("storage", StorageCampo.CAMPOS_EXTRA.value),
        depende_de=doc.get("depende_de"),
        origen=doc.get("origen", ORIGEN_LOCAL),
        updated_at=doc.get("updated_at") or doc.get("updatedAt"),
        created_at=doc.get("createdAt"),
    )


def _find_doc(field_key: str) -> Optional[Dict[str, Any]]:
    if not _is_configured():
        return None
    params = {"where": json.dumps({"field_key": field_key}), "limit": 1}
    with httpx.Client(timeout=30.0) as client:
        resp = client.get(_base_url(), headers=_headers(), params=params)
        resp.raise_for_status()
        results = resp.json().get("results", [])
    return results[0] if results else None


def field_key_tiene_datos(field_key: str) -> bool:
    """True si algun Paciente tiene valor en campos_extra.<field_key>."""
    if not _is_configured():
        return False
    url = f"{PARSE_SERVER_URL}/classes/{PARSE_CLASS_PACIENTE}"
    where = {f"campos_extra.{field_key}": {"$exists": True}}
    params = {"where": json.dumps(where), "limit": 0, "count": 1}
    with httpx.Client(timeout=30.0) as client:
        resp = client.get(url, headers=_headers(), params=params)
        resp.raise_for_status()
        return resp.json().get("count", 0) > 0


# ── Operaciones CRUD ──────────────────────────────────────────────────────────

def list_campos(solo_activos: bool = False) -> CampoPacienteListResponse:
    if not _is_configured():
        return CampoPacienteListResponse(total=0, campos=[])

    where: Dict[str, Any] = {"activo": True} if solo_activos else {}
    params = {
        "where": json.dumps(where),
        "order": "orden,createdAt",
        "limit": 500,
        "count": 1,
    }
    with httpx.Client(timeout=30.0) as client:
        resp = client.get(_base_url(), headers=_headers(), params=params)
        resp.raise_for_status()
        data = resp.json()
    return CampoPacienteListResponse(
        total=data.get("count", 0),
        campos=[_doc_to_response(d) for d in data.get("results", [])],
    )


def create_campo(
    data: CampoPacienteCreate,
    es_nucleo: bool = False,
    storage: str = StorageCampo.CAMPOS_EXTRA.value,
    depende_de: Optional[List[str]] = None,
    origen: str = ORIGEN_LOCAL,
) -> CampoPacienteResponse:
    if _find_doc(data.field_key) is not None:
        raise CampoDuplicado(f"Ya existe un campo con field_key '{data.field_key}'.")

    doc: Dict[str, Any] = {
        "field_key":   data.field_key,
        "label":       data.label,
        "tipo_campo":  data.tipo_campo.value,
        "opciones":    data.opciones,
        "unidad":      data.unidad,
        "min":         data.min,
        "max":         data.max,
        "requerido":   data.requerido,
        "orden":       data.orden,
        "seccion":     data.seccion,
        "descripcion": data.descripcion,
        "activo":      data.activo,
        "es_nucleo":   es_nucleo,
        "storage":     storage,
        "depende_de":  depende_de,
        "origen":      origen,
        "updated_at":  _now_iso(),
    }
    with httpx.Client(timeout=30.0) as client:
        resp = client.post(_base_url(), headers=_headers(), json=doc)
        resp.raise_for_status()
        doc["objectId"] = resp.json()["objectId"]

    logger.info("CampoPaciente creado: %s (nucleo=%s)", data.field_key, es_nucleo)
    return _doc_to_response(doc)


def get_campo(field_key: str) -> CampoPacienteResponse:
    doc = _find_doc(field_key)
    if doc is None:
        raise CampoNoEncontrado(f"No existe el campo '{field_key}'.")
    return _doc_to_response(doc)


def update_campo(field_key: str, data: CampoPacienteUpdate) -> CampoPacienteResponse:
    doc = _find_doc(field_key)
    if doc is None:
        raise CampoNoEncontrado(f"No existe el campo '{field_key}'.")

    if field_key == "codigo_estudio":
        raise CampoProtegido("'codigo_estudio' es un campo de sistema: no se edita.")

    cambios = data.model_dump(exclude_none=True)
    if "tipo_campo" in cambios and cambios["tipo_campo"] != doc.get("tipo_campo"):
        if doc.get("es_nucleo", False):
            raise CampoProtegido("El nucleo no admite cambio de tipo (valores en columna tipada).")
        if field_key_tiene_datos(field_key):
            raise CampoConDatos(
                "Hay pacientes con valor en este campo: crear un campo nuevo y desactivar este."
            )
        cambios["tipo_campo"] = cambios["tipo_campo"].value if hasattr(cambios["tipo_campo"], "value") else cambios["tipo_campo"]
    elif "tipo_campo" in cambios:
        cambios["tipo_campo"] = doc.get("tipo_campo")

    cambios["updated_at"] = _now_iso()

    url = f"{_base_url()}/{doc['objectId']}"
    with httpx.Client(timeout=30.0) as client:
        resp = client.put(url, headers=_headers(), json=cambios)
        resp.raise_for_status()

    return get_campo(field_key)


def toggle_activo(field_key: str) -> CampoPacienteResponse:
    doc = _find_doc(field_key)
    if doc is None:
        raise CampoNoEncontrado(f"No existe el campo '{field_key}'.")
    if field_key == "codigo_estudio":
        raise CampoProtegido("'codigo_estudio' es un campo de sistema: no se desactiva.")

    nuevo_estado = not bool(doc.get("activo", True))
    url = f"{_base_url()}/{doc['objectId']}"
    with httpx.Client(timeout=30.0) as client:
        resp = client.put(url, headers=_headers(),
                          json={"activo": nuevo_estado, "updated_at": _now_iso()})
        resp.raise_for_status()
    return get_campo(field_key)


def delete_campo(field_key: str) -> None:
    doc = _find_doc(field_key)
    if doc is None:
        raise CampoNoEncontrado(f"No existe el campo '{field_key}'.")
    if doc.get("es_nucleo", False):
        raise CampoProtegido("El nucleo no se borra en duro: desactivarlo si no se necesita.")
    if field_key_tiene_datos(field_key):
        raise CampoConDatos(
            "Hay pacientes con valor en este campo: desactivarlo en lugar de borrarlo."
        )

    url = f"{_base_url()}/{doc['objectId']}"
    with httpx.Client(timeout=30.0) as client:
        resp = client.delete(url, headers=_headers())
        resp.raise_for_status()
    logger.info("CampoPaciente eliminado: %s", field_key)


def reorder(field_keys: List[str]) -> CampoPacienteListResponse:
    """Asigna orden = posicion*10 segun la lista recibida (claves ausentes: intactas)."""
    for pos, fk in enumerate(field_keys):
        doc = _find_doc(fk)
        if doc is None:
            raise CampoNoEncontrado(f"No existe el campo '{fk}'.")
        url = f"{_base_url()}/{doc['objectId']}"
        with httpx.Client(timeout=30.0) as client:
            resp = client.put(url, headers=_headers(),
                              json={"orden": pos * 10, "updated_at": _now_iso()})
            resp.raise_for_status()
    return list_campos()


# ── Pull desde remoto (Etapa 10) ─────────────────────────────────────────────

# Campos que un pull puede sobreescribir en una def local existente.
# es_nucleo/storage son inmutables; tipo_campo tiene reglas propias.
_PATCHABLES_IMPORT = (
    "label", "opciones", "unidad", "min", "max", "requerido",
    "orden", "seccion", "descripcion", "activo", "depende_de",
    "origen", "updated_at",
)

_TIPOS_VALIDOS = {t.value for t in TipoCampo}


def _ts(valor: str) -> datetime:
    """Normaliza un ISO timestamp para comparar LWW ('Z' vs '+00:00', con o sin
    microsegundos). Ilegible/vacio → epoca (pierde siempre)."""
    try:
        return datetime.fromisoformat(str(valor).replace("Z", "+00:00"))
    except ValueError:
        return datetime.fromtimestamp(0, tz=timezone.utc)


def import_defs(defs: list[CampoImportIn]) -> ImportResumen:
    """
    Upsert local de definiciones traidas del remoto, con LAST-WRITE-WINS por
    `updated_at` (remoto igual o mas viejo → omitido). Cambios de tipo sobre
    nucleo o campos con datos → conflicto (no se aplica nada de esa def).
    `codigo_estudio` jamas se desactiva.
    """
    resumen = ImportResumen()
    for d in defs:
        if d.tipo_campo not in _TIPOS_VALIDOS:
            resumen.conflictos.append(f"{d.field_key} (tipo '{d.tipo_campo}' invalido)")
            continue

        doc = _find_doc(d.field_key)
        if doc is None:
            nuevo = d.model_dump()
            if d.field_key == "codigo_estudio":
                nuevo["activo"] = True
            with httpx.Client(timeout=30.0) as client:
                resp = client.post(_base_url(), headers=_headers(), json=nuevo)
                resp.raise_for_status()
            resumen.creados.append(d.field_key)
            continue

        if _ts(d.updated_at) <= _ts(doc.get("updated_at") or ""):
            resumen.omitidos.append(d.field_key)
            continue

        if d.tipo_campo != doc.get("tipo_campo"):
            if doc.get("es_nucleo", False) or field_key_tiene_datos(d.field_key):
                resumen.conflictos.append(
                    f"{d.field_key} (cambio de tipo {doc.get('tipo_campo')}→{d.tipo_campo} prohibido)"
                )
                continue

        cambios = {k: getattr(d, k) for k in _PATCHABLES_IMPORT}
        cambios["tipo_campo"] = d.tipo_campo
        if d.field_key == "codigo_estudio":
            cambios["activo"] = True
        url = f"{_base_url()}/{doc['objectId']}"
        with httpx.Client(timeout=30.0) as client:
            resp = client.put(url, headers=_headers(), json=cambios)
            resp.raise_for_status()
        resumen.actualizados.append(d.field_key)

    logger.info(
        "Import de defs: %d creados, %d actualizados, %d omitidos, %d conflictos",
        len(resumen.creados), len(resumen.actualizados),
        len(resumen.omitidos), len(resumen.conflictos),
    )
    return resumen


# ── Siembra del nucleo (idempotente) ─────────────────────────────────────────
# Los 24 campos actuales del formulario (23 visibles + codigo_estudio de sistema),
# con labels/tipos/rangos identicos a PatientForm.tsx y registro_paciente.py.

_D = "demografico"
_EV = "estilo_vida"
_AN = "analisis"
_OT = "otros"

# (field_key, label, tipo, opciones, unidad, min, max, requerido, orden, seccion, depende_de)
_NUCLEO: List[tuple] = [
    ("codigo_estudio", "Código de estudio", TipoCampo.TEXTO, None, None, None, None, True, 0, "sistema", None),
    ("sitio_anatomico", "Sitio anatómico", TipoCampo.SELECT, ["Tibia", "Radio", "Tibia+Radio"], None, None, None, True, 10, _D, None),
    ("sexo", "Sexo biológico", TipoCampo.SELECT, ["M", "F"], None, None, None, True, 20, _D, None),
    ("edad", "Edad", TipoCampo.NUMERO, None, "años", 20, 100, True, 30, _D, None),
    ("peso_kg", "Peso", TipoCampo.NUMERO, None, "kg", 0, 300, True, 40, _D, None),
    ("talla_cm", "Talla", TipoCampo.NUMERO, None, "cm", 0, 250, True, 50, _D, None),
    ("imc", "IMC (calculado)", TipoCampo.NUMERO, None, "kg/m²", None, None, False, 60, _D, ["peso_kg", "talla_cm"]),
    ("nivel_deporte", "Nivel de actividad física", TipoCampo.SELECT, ["Sedentario", "Leve", "Moderado", "Intenso"], None, None, None, True, 70, _EV, None),
    ("dias_ejercicio_semana", "Días de ejercicio / semana", TipoCampo.NUMERO, None, None, 0, 7, True, 80, _EV, None),
    ("horas_ejercicio_dia", "Horas de ejercicio / día", TipoCampo.NUMERO, None, None, 0, 24, True, 90, _EV, None),
    ("toma_farmaco", "¿Toma algún fármaco?", TipoCampo.BOOLEANO, None, None, None, None, True, 100, _D, None),
    ("condicion_riesgo", "Condición de riesgo", TipoCampo.MULTISELECT, ["Diabetes", "Hipertension", "Osteoporosis", "Osteopenia", "Alergia", "Ninguna"], None, None, None, True, 110, _D, None),
    ("fecha_adquisicion", "Fecha de adquisición", TipoCampo.FECHA, None, None, None, None, True, 120, _D, None),
    ("frax_score", "FRAX score", TipoCampo.NUMERO, None, "%", 0, 100, False, 130, _D, None),
    ("pi_us", "PI (US)", TipoCampo.NUMERO, None, "adim", 0, None, False, 140, _AN, None),
    ("pi_mri", "PI (MRI)", TipoCampo.NUMERO, None, "adim", 0, None, False, 150, _AN, None),
    ("ct_th_us", "Ct.Th (US)", TipoCampo.NUMERO, None, "mm", 0, None, False, 160, _AN, None),
    ("ct_th_mri", "Ct.Th (MRI)", TipoCampo.NUMERO, None, "mm", 0, None, False, 170, _AN, None),
    ("t2_corto", "T2 Corto*", TipoCampo.NUMERO, None, "ms", 0, None, False, 180, _AN, None),
    ("t2_largo", "T2 Largo*", TipoCampo.NUMERO, None, "ms", 0, None, False, 190, _AN, None),
    ("pct_senal_corto", "% señal corto", TipoCampo.NUMERO, None, "%", 0, 100, False, 200, _AN, None),
    ("pct_senal_largo", "% señal largo", TipoCampo.NUMERO, None, "%", 0, 100, False, 210, _AN, None),
    ("enlace", "Enlace", TipoCampo.TEXTO, None, None, None, None, False, 220, _OT, None),
    ("notas", "Notas", TipoCampo.TEXTO, None, None, None, None, False, 230, _OT, None),
]


def validar_valores(
    nucleo: Dict[str, Any],
    campos_extra: Dict[str, Any],
    es_creacion: bool,
    es_migracion: bool = False,
) -> List[str]:
    """
    Validacion data-driven del registro de paciente contra las definiciones.

    - `campos_extra`: cada clave debe tener definicion dinamica ACTIVA; el valor
      se valida por tipo/opciones/rango. Los requeridos dinamicos se exigen
      siempre que `campos_extra` se este escribiendo (create o update con el
      objeto completo — Parse lo reemplaza entero).
    - `nucleo`: la obligatoriedad de los campos nucleo se decide por sus defs
      activas (solo en creacion; el update es parcial). Tipos/rangos del nucleo
      los valida Pydantic — aqui no se repiten.
    - `es_migracion=True`: NO se exige ningún requerido (nucleo ni dinámicos).
      Es el alta de un paciente creado en la plataforma web, que exige menos
      campos que el alta local: se validan tipos/rangos de lo que venga y los
      huecos se completan editando después (bug 2026-09-21: el 422 no dejaba
      migrar nada).

    Retorna lista de errores (vacia = valido). Si Parse no esta configurado
    (modo offline/tests) no valida contra defs.
    """
    if not _is_configured():
        return []

    defs = {c.field_key: c for c in list_campos().campos}
    errores: List[str] = []

    # ── Valores dinamicos ──────────────────────────────────────────────────
    for fk, valor in campos_extra.items():
        d = defs.get(fk)
        if d is None or d.storage != StorageCampo.CAMPOS_EXTRA.value:
            errores.append(f"'{fk}': no existe un campo dinamico con esa clave.")
            continue
        if not d.activo:
            errores.append(f"'{fk}': el campo esta desactivado.")
            continue
        if valor is None:
            continue  # None = sin valor; la obligatoriedad se chequea abajo

        tipo = d.tipo_campo
        if tipo == TipoCampo.NUMERO.value:
            if isinstance(valor, bool) or not isinstance(valor, (int, float)):
                errores.append(f"'{fk}': se esperaba un numero.")
            else:
                if d.min is not None and valor < d.min:
                    errores.append(f"'{fk}': {valor} es menor que el minimo {d.min}.")
                if d.max is not None and valor > d.max:
                    errores.append(f"'{fk}': {valor} es mayor que el maximo {d.max}.")
        elif tipo == TipoCampo.TEXTO.value:
            if not isinstance(valor, str):
                errores.append(f"'{fk}': se esperaba texto.")
        elif tipo == TipoCampo.SELECT.value:
            if valor not in (d.opciones or []):
                errores.append(f"'{fk}': '{valor}' no esta en las opciones {d.opciones}.")
        elif tipo == TipoCampo.MULTISELECT.value:
            if not isinstance(valor, list) or not set(valor).issubset(set(d.opciones or [])):
                errores.append(f"'{fk}': se esperaba una lista con valores de {d.opciones}.")
        elif tipo == TipoCampo.BOOLEANO.value:
            if not isinstance(valor, bool):
                errores.append(f"'{fk}': se esperaba true/false.")
        elif tipo == TipoCampo.FECHA.value:
            try:
                datetime.strptime(str(valor), "%Y-%m-%d")
            except ValueError:
                errores.append(f"'{fk}': se esperaba fecha 'YYYY-MM-DD'.")

    # ── Requeridos dinamicos (campos_extra se escribe completo) ───────────
    if not es_migracion:
        for d in defs.values():
            if (d.storage == StorageCampo.CAMPOS_EXTRA.value and d.activo and d.requerido
                    and campos_extra.get(d.field_key) is None):
                errores.append(f"'{d.field_key}': campo requerido.")

    # ── Requeridos del nucleo (solo en creacion; autogenerados/derivados no) ──
    if es_creacion and not es_migracion:
        for d in defs.values():
            if (d.es_nucleo and d.activo and d.requerido
                    and d.field_key not in ("codigo_estudio", "imc")
                    and nucleo.get(d.field_key) is None):
                errores.append(f"'{d.field_key}': campo requerido.")

    return errores


def seed_nucleo() -> SeedResponse:
    """Crea las definiciones del nucleo que falten. Re-ejecutar no duplica."""
    creados: List[str] = []
    existentes: List[str] = []
    for fk, label, tipo, opciones, unidad, vmin, vmax, req, orden, seccion, depende in _NUCLEO:
        if _find_doc(fk) is not None:
            existentes.append(fk)
            continue
        # Se construye el doc directamente (CampoPacienteCreate rechaza los
        # field_key reservados a proposito — la reserva es solo para dinamicos).
        doc: Dict[str, Any] = {
            "field_key": fk, "label": label, "tipo_campo": tipo.value,
            "opciones": opciones, "unidad": unidad, "min": vmin, "max": vmax,
            "requerido": req, "orden": orden, "seccion": seccion,
            "descripcion": None, "activo": True,
            "es_nucleo": True, "storage": StorageCampo.COLUMNA.value,
            "depende_de": depende, "origen": ORIGEN_LOCAL, "updated_at": _now_iso(),
        }
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(_base_url(), headers=_headers(), json=doc)
            resp.raise_for_status()
        creados.append(fk)

    logger.info("Seed nucleo CampoPaciente: %d creados, %d existentes",
                len(creados), len(existentes))
    return SeedResponse(creados=creados, existentes=existentes)
