# -*- coding: utf-8 -*-
"""
Cola persistente del recálculo masivo (M9-bis).

EL PROBLEMA QUE GOBIERNA ESTE FICHERO
------------------------------------
El job de recálculo masivo vivía en un dict del proceso (`analysis.py`):
si el contenedor reiniciaba (deploy, OOM, caída), el job DESAPARECÍA —
perdías el progreso visible, y re-lanzar recalculaba TODO otra vez,
duplicando los t2r_ ya escritos por el batch muerto.

Kubernetes revive el POD; la COLA tiene que sobrevivir al pod para que la
ejecución se REANUDE y no se repita. Por eso el job vive en Parse/MongoDB
(clase `RecalcJobT2`), igual que los análisis que produce:

- `refs_pendientes` ES la cola. Cada ítem se saca ANTES de procesarlo y
  viaja en `item_en_curso`: una caída a mitad de ítem pierde SÓLO ese ítem,
  que vuelve al frente en la recuperación.
- `heartbeat` se actualiza en cada ítem. Un job EJECUTANDO con heartbeat
  más viejo que `STALE_SEG` es de un proceso muerto — el siguiente arranque
  lo reanuda donde quedó.
- Idempotencia por ítem: antes de recalcular se mira si ya existe un t2r_
  de ESTE batch para ese original (`recalculo_de` + `batch_id`). Si el
  proceso murió justo después de guardar el resultado, el reintento SALTA
  el ítem en vez de duplicarlo.

El runner sigue siendo un hilo del proceso uvicorn (mismo modelo de
concurrencia que el BackgroundTask anterior); lo que cambia es el DUEÑO
del estado: la base, no la RAM.

Estados: PENDIENTE → EJECUTANDO → COMPLETADO | CANCELADO.
La UI sigue viendo RUNNING/COMPLETED (mapeo en `estado_publico`).
"""

from __future__ import annotations

import logging
import os
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from app.services.parse_service import parse_service

logger = logging.getLogger(__name__)

#: Un heartbeat más viejo que esto (segundos) significa que el proceso que
#: ejecutaba el job murió. Cada ítem tarda segundos, no minutos: 90 s sin
#: latir son ~30 ítems de silencio, nadie vivo tarda eso.
STALE_SEG = 90

#: Tope de fallos guardados en el doc (el contador `fallidos_count` lleva
#: el total; la lista es para inspección, no para repetir el batch entero).
MAX_FALLOS_GUARDADOS = 100

#: Un sólo masivo a la vez — la misma promesa del 409 anterior.
_ejecucion_lock = threading.Lock()
_hilo_activo: Optional[threading.Thread] = None


def _ahora_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _heartbeat_viejo(doc: Dict[str, Any], stale_seg: int = STALE_SEG) -> bool:
    hb = doc.get("heartbeat")
    if not hb:
        return True
    try:
        dt = datetime.fromisoformat(str(hb).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return datetime.now(timezone.utc) - dt > timedelta(seconds=stale_seg)
    except ValueError:
        return True


def estado_publico(estado: str) -> str:
    """Mapea el estado interno al que la UI ya conoce (RUNNING/COMPLETED)."""
    return {
        "PENDIENTE": "RUNNING",
        "EJECUTANDO": "RUNNING",
        "COMPLETADO": "COMPLETED",
        "CANCELADO": "CANCELLED",
    }.get(estado, estado)


# ── Creación ─────────────────────────────────────────────────────────────────

def crear_job(refs: List[Dict[str, Any]], priors: Optional[Dict[str, Any]],
              priors_modo: Optional[str]) -> Optional[Dict[str, Any]]:
    """
    Crea el job persistente con la cola completa. Devuelve el dict público
    (job_id, total, batch_id) o None si Parse no está configurado.
    """
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    job_id = f"recalc_masivo_{ts}"
    batch_id = f"recalc_{ts}"
    doc = {
        "job_id": job_id,
        "batch_id": batch_id,
        "tipo": "recalc_masivo",
        "estado": "PENDIENTE",
        "total": len(refs),
        "done": 0,
        "ok": 0,
        "fallidos_count": 0,
        "fallidos": [],
        "avisos": [],
        "refs_pendientes": refs,
        "item_en_curso": None,
        "priors": priors,
        "priors_modo": priors_modo,
        "owner": None,
        "heartbeat": None,
        "creado_en": _ahora_iso(),
        "iniciado_en": None,
        "terminado_en": None,
        "recuperaciones": 0,
    }
    object_id = parse_service.save_recalc_job(doc)
    if not object_id:
        return None
    doc["objectId"] = object_id
    logger.info("Job de recálculo persistente creado: %s (%d ítems)",
                job_id, len(refs))
    return doc


# ── Consulta ─────────────────────────────────────────────────────────────────

def estado_job(job_id: str) -> Optional[Dict[str, Any]]:
    """
    El estado PÚBLICO del job (compatible con la forma del dict en memoria
    que la UI ya consumía + campos nuevos de recuperación).
    """
    doc = parse_service.get_recalc_job_by_job_id(job_id)
    if not doc:
        return None
    return _doc_a_publico(doc)


def _doc_a_publico(doc: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "job_id": doc.get("job_id"),
        "status": estado_publico(doc.get("estado", "")),
        "estado": doc.get("estado"),
        "total": doc.get("total", 0),
        "done": doc.get("done", 0),
        "ok": doc.get("ok", 0),
        "fallidos_count": doc.get("fallidos_count", len(doc.get("fallidos") or [])),
        "fallidos": doc.get("fallidos") or [],
        "avisos": doc.get("avisos") or [],
        "batch_id": doc.get("batch_id"),
        "priors_modo": doc.get("priors_modo"),
        "owner": doc.get("owner"),
        "heartbeat": doc.get("heartbeat"),
        "recuperaciones": doc.get("recuperaciones", 0),
        "creado_en": doc.get("creado_en"),
        "terminado_en": doc.get("terminado_en"),
    }


def hay_job_activo() -> Optional[Dict[str, Any]]:
    """Algún job PENDIENTE o EJECUTANDO con heartbeat vivo (para el 409)."""
    for estado in ("EJECUTANDO", "PENDIENTE"):
        for doc in parse_service.find_recalc_jobs({"estado": estado}):
            if estado == "PENDIENTE" or not _heartbeat_viejo(doc):
                return doc
    return None


# ── Ejecución ────────────────────────────────────────────────────────────────

def lanzar_en_hilo(object_id: str) -> bool:
    """
    Arranca el runner del job en un hilo daemon (si no hay otro corriendo).
    Un sólo runner por proceso: la exclusión real es la transición de estado
    del doc (claim), el lock sólo evita hilos huérfanos locales.
    """
    global _hilo_activo
    with _ejecucion_lock:
        if _hilo_activo is not None and _hilo_activo.is_alive():
            return False
        _hilo_activo = threading.Thread(
            target=_ejecutar, args=(object_id,), daemon=True,
            name=f"recalc-queue-{object_id[:8]}")
        _hilo_activo.start()
        return True


def _ejecutar(object_id: str) -> None:
    """
    El runner: claim del doc → un ítem a la vez → progreso+heartbeat en el
    doc → COMPLETADO. Diseñado para poder morir en CUALQUIER línea y ser
    re-lanzado sin duplicar trabajo (ver el docstring del módulo).
    """
    from app.services import recalc_service

    doc = parse_service.get_recalc_job(object_id)
    if not doc:
        logger.error("Job %s desapareció antes de arrancar.", object_id)
        return

    # Claim: sólo corre si nadie más lo tomó. PENDIENTE siempre es tomable;
    # EJECUTANDO con heartbeat viejo es un proceso muerto (éste lo hereda).
    # COMPLETADO/CANCELADO son terminales: revivirlos sería re-correr un job
    # que alguien decidió parar.
    estado = doc.get("estado")
    if estado in ("COMPLETADO", "CANCELADO"):
        logger.info("Job %s ya está %s — no se re-ejecuta.",
                    doc.get("job_id"), estado)
        return
    if estado == "EJECUTANDO" and not _heartbeat_viejo(doc):
        logger.info("Job %s ya lo está ejecutando otro proceso vivo.", doc.get("job_id"))
        return
    recuperado = estado == "EJECUTANDO"
    owner = f"{os.environ.get('HOSTNAME', 'localhost')}:{os.getpid()}"
    parse_service.update_recalc_job(object_id, {
        "estado": "EJECUTANDO", "owner": owner,
        "iniciado_en": doc.get("iniciado_en") or _ahora_iso(),
        "recuperaciones": int(doc.get("recuperaciones", 0)) + (1 if recuperado else 0),
    })
    if recuperado:
        logger.info("Job %s RECUPERADO tras caída — reanuda donde quedó "
                    "(done=%s/%s).", doc.get("job_id"), doc.get("done"),
                    doc.get("total"))
    logger.info("Job %s EJECUTANDO (%s ítems pendientes, owner=%s).",
                doc.get("job_id"), len(doc.get("refs_pendientes") or []),
                owner)

    # El ítem en curso de una corrida muerta vuelve AL FRENTE de la cola.
    pendientes: List[Dict[str, Any]] = list(doc.get("refs_pendientes") or [])
    item_en_curso = doc.get("item_en_curso")
    if item_en_curso:
        pendientes.insert(0, item_en_curso)

    done = int(doc.get("done", 0))
    ok = int(doc.get("ok", 0))
    fallidos: List[Dict[str, Any]] = list(doc.get("fallidos") or [])
    fallidos_count = int(doc.get("fallidos_count", len(fallidos)))
    avisos: List[str] = list(doc.get("avisos") or [])
    batch_id = doc.get("batch_id")
    priors = doc.get("priors")

    while pendientes:
        # ¿Lo cancelaron mientras trabajábamos? El doc es la verdad.
        fresco = parse_service.get_recalc_job(object_id)
        if fresco and fresco.get("estado") == "CANCELADO":
            parse_service.update_recalc_job(object_id, {
                "refs_pendientes": pendientes, "item_en_curso": None,
                "terminado_en": _ahora_iso(),
            })
            logger.info("Job %s CANCELADO (%d/%s hechos).",
                        doc.get("job_id"), done, doc.get("total"))
            return

        ref = pendientes.pop(0)
        # Ítem marcado en curso ANTES de procesar: si morimos acá, la
        # recuperación lo encuentra y lo repite (idempotente por batch).
        parse_service.update_recalc_job(object_id, {
            "refs_pendientes": pendientes, "item_en_curso": ref,
        })

        try:
            ya_hecho = parse_service.existe_recalculo_en_batch(
                ref.get("analysis_id", ""), batch_id)
            if ya_hecho:
                # El resultado se guardó pero el job murió antes de
                # contarlo (caída entre save y update): contar y saltar.
                ok += 1
                logger.info("Ítem %s ya recalculado en %s — salto idempotente.",
                            ref.get("analysis_id"), batch_id)
            else:
                original = parse_service.get_analysis(ref["object_id"])
                if not original:
                    raise ValueError("documento desapareció de Parse")
                nuevo, aviso = recalc_service.recalcular_analisis(
                    original, priors=priors, batch_id=batch_id,
                    batch_total=int(doc.get("total", 0)))
                parse_service.save_raw_analysis(nuevo)
                ok += 1
                if aviso and aviso not in avisos:
                    avisos.append(aviso)
        except Exception as exc:  # noqa: BLE001 — un ítem malo no tira el lote
            fallidos_count += 1
            if len(fallidos) < MAX_FALLOS_GUARDADOS:
                fallidos.append({"analysis_id": ref.get("analysis_id", ""),
                                 "error": str(exc)[:160]})

        done += 1
        parse_service.update_recalc_job(object_id, {
            "done": done, "ok": ok, "fallidos": fallidos,
            "fallidos_count": fallidos_count, "avisos": avisos,
            "item_en_curso": None, "heartbeat": _ahora_iso(),
        })

    parse_service.update_recalc_job(object_id, {
        "estado": "COMPLETADO", "heartbeat": _ahora_iso(),
        "terminado_en": _ahora_iso(),
    })
    logger.info("Job %s COMPLETADO: ok=%d, fallidos=%d, recuperaciones=%d.",
                doc.get("job_id"), ok, fallidos_count,
                int(doc.get("recuperaciones", 0)) + (1 if recuperado else 0))


# ── Cancelación y recuperación ───────────────────────────────────────────────

def cancelar_job(job_id: str) -> Optional[str]:
    """
    Marca el job CANCELADO. El runner lo ve en su próxima verificación y
    guarda la cola restante tal cual (re-lanzable después si se quiere).
    Devuelve el nuevo estado o None si el job no existe.
    """
    doc = parse_service.get_recalc_job_by_job_id(job_id)
    if not doc:
        return None
    if doc.get("estado") in ("COMPLETADO", "CANCELADO"):
        return estado_publico(doc["estado"])
    parse_service.update_recalc_job(doc["objectId"], {
        "estado": "CANCELADO", "terminado_en": _ahora_iso()})
    return "CANCELLED"


def recuperar_al_arrancar() -> None:
    """
    El punto de entrada de la RECUPERACIÓN: al levantar el proceso, los
    jobs de procesos muertos vuelven a correrse donde quedaron.

    - PENDIENTE: nunca arrancó (o lo encolaron justo antes de morir) → correr.
    - EJECUTANDO con heartbeat viejo: su proceso murió → correr (el runner
      hace el claim y suma una `recuperacion`).
    - EJECUTANDO con heartbeat vivo: en un despliegue multi-réplica podría
      ser OTRO proceso legítimo — no tocarlo.

    Se llama desde el startup de FastAPI (hilo, sin bloquear el arranque).
    """
    try:
        for estado in ("PENDIENTE", "EJECUTANDO"):
            for doc in parse_service.find_recalc_jobs({"estado": estado}):
                if estado == "EJECUTANDO" and not _heartbeat_viejo(doc):
                    continue
                logger.info("Recuperación: job %s (%s, done=%s/%s) se reanuda.",
                            doc.get("job_id"), estado, doc.get("done"),
                            doc.get("total"))
                lanzar_en_hilo(doc["objectId"])
                return  # uno a la vez — el siguiente lo toma al terminar
    except Exception as exc:  # noqa: BLE001 — la recuperación nunca tira el arranque
        logger.warning("Recuperación de jobs al arrancar falló: %s", exc)
