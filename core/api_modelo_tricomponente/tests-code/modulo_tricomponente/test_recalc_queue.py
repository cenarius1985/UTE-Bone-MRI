# -*- coding: utf-8 -*-
"""
La cola persistente del recálculo masivo (M9-bis).

QUÉ SE DEFIENDE AQUÍ
--------------------
El job vivía en un dict del proceso y moría con el contenedor: se perdía el
progreso y re-lanzar DUPLICABA los t2r_ ya escritos. Ahora el job es un
documento en Parse con la cola adentro. Tres propiedades no se pueden romper
en silencio:

1. **La caída no pierde información**: un job EJECUTANDO con heartbeat viejo
   se REANUDA donde quedó; el ítem en curso vuelve al frente de la cola.
2. **La reanudación no duplica**: si el resultado del ítem se guardó justo
   antes de morir, el reintento lo SALTA (recalculo_de + batch_id ya existe).
3. **Lo terminal es terminal**: COMPLETADO/CANCELADO no se re-ejecutan, y el
   409 (un masivo a la vez) se decide contra el estado PERSISTENTE, no contra
   la RAM de un proceso que ya no existe.

Uso:
    pytest tests-code/modulo_tricomponente/test_recalc_queue.py -v
"""
import os
import sys
from datetime import datetime, timedelta, timezone

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
_SRC = os.path.abspath(os.path.join(_AQUI, "..", ".."))
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)
sys.path.insert(0, os.path.join(_SRC, "app"))

from app.services import recalc_queue                      # noqa: E402


class FakeParse:
    """
    Parse en memoria con SOLO lo que la cola usa. Los docs se mutan en el
    mismo dict que devuelve `update` — el runner lee lo último, como contra
    Parse real.
    """

    def __init__(self):
        self.jobs = {}          # object_id → doc
        self.resultados = set()   # (analysis_id_original, batch_id) guardados
        self.analisis = {}        # object_id → doc original
        self._n = 0

    # ── CRUD del job ──
    def save_recalc_job(self, doc):
        self._n += 1
        oid = f"joboid{self._n}"
        doc = dict(doc)
        doc["objectId"] = oid   # Parse real siempre devuelve objectId en el doc
        self.jobs[oid] = doc
        return oid

    def get_recalc_job(self, oid):
        return self.jobs.get(oid)

    def find_recalc_jobs(self, where=None, limit=100):
        out = []
        for d in self.jobs.values():
            if not where or all(d.get(k) == v for k, v in where.items()):
                out.append(d)
        return out[:limit]

    def update_recalc_job(self, oid, fields):
        if oid not in self.jobs:
            return False
        self.jobs[oid].update(fields)
        return True

    def get_recalc_job_by_job_id(self, job_id):
        docs = self.find_recalc_jobs({"job_id": job_id}, limit=1)
        return docs[0] if docs else None

    # ── Análisis ──
    def save_raw_analysis(self, doc):
        self.resultados.add((doc["origen"], doc["batch_id"]))
        return f"resultado{len(self.resultados)}"

    def existe_recalculo_en_batch(self, analysis_id, batch_id):
        return (analysis_id, batch_id) in self.resultados

    def get_analysis(self, oid):
        return self.analisis.get(oid)


@pytest.fixture
def cola(monkeypatch):
    fake = FakeParse()
    # Sustituir el cliente completo. Un método nuevo nunca debe llegar a Parse real.
    monkeypatch.setattr(recalc_queue, "parse_service", fake)
    return fake


def _refs(n):
    return [{"object_id": f"oid{i}", "analysis_id": f"an_{i}"} for i in range(n)]


def _parchar_recalc(monkeypatch, fake, llamadas=None):
    """recalcular_analisis de mentira: guarda el resultado y cuenta llamadas."""
    from app.services import recalc_service

    def _fake(doc, priors=None, batch_id=None, batch_total=0):
        if llamadas is not None:
            llamadas.append(doc.get("analysis_id"))
        return {"analysis_id": "t2r_x", "origen": doc["analysis_id"], "batch_id": batch_id}, None

    monkeypatch.setattr(recalc_service, "recalcular_analisis", _fake)


def _cargar_originales(fake, refs):
    for r in refs:
        fake.analisis[r["object_id"]] = {"analysis_id": r["analysis_id"]}


# ── 1. La corrida feliz ──────────────────────────────────────────────────────

def test_el_job_completa_y_el_estado_es_publico(cola, monkeypatch):
    refs = _refs(3)
    _cargar_originales(cola, refs)
    _parchar_recalc(monkeypatch, cola)

    doc = recalc_queue.crear_job(refs, priors=None, priors_modo="contiguas")
    assert doc and doc["total"] == 3
    oid = doc["objectId"]

    recalc_queue._ejecutar(oid)

    assert cola.resultados == {(r["analysis_id"], doc["batch_id"]) for r in refs}
    final = cola.jobs[oid]
    assert final["estado"] == "COMPLETADO"
    assert final["done"] == 3 and final["ok"] == 3
    assert final["refs_pendientes"] == [] and final["item_en_curso"] is None

    publico = recalc_queue.estado_job(doc["job_id"])
    assert publico["status"] == "COMPLETED"      # lo que la UI ya conoce
    assert publico["fallidos_count"] == 0


# ── 2. La caída a mitad: reanudar SIN duplicar ───────────────────────────────

def test_la_caida_a_mitad_reanuda_donde_quedo_sin_duplicar(cola, monkeypatch):
    refs = _refs(3)
    _cargar_originales(cola, refs)
    llamadas = []
    _parchar_recalc(monkeypatch, cola, llamadas)

    # El doc TAL COMO lo dejó un proceso muerto: ítem 0 hecho y contado,
    # ítem 1 en curso CON SU RESULTADO YA GUARDADO (murió entre el save y
    # el update del job), ítem 2 sin tocar.
    doc = recalc_queue.crear_job(refs, priors=None, priors_modo=None)
    oid = doc["objectId"]
    batch = cola.jobs[oid]["batch_id"]
    cola.resultados.add((refs[0]["analysis_id"], batch))   # ítem 0: guardado
    cola.resultados.add((refs[1]["analysis_id"], batch))   # ítem 1: guardado
    cola.update_recalc_job(oid, {
        "estado": "EJECUTANDO", "done": 1, "ok": 1,
        "refs_pendientes": [refs[2]],
        "item_en_curso": refs[1],
        "heartbeat": (datetime.now(timezone.utc)
                      - timedelta(seconds=recalc_queue.STALE_SEG * 10)
                      ).isoformat(),          # heartbeat VIEJO = dueño muerto
    })

    recalc_queue._ejecutar(oid)   # el "siguiente arranque" lo hereda

    final = cola.jobs[oid]
    assert final["estado"] == "COMPLETADO"
    assert final["recuperaciones"] == 1
    assert final["done"] == 3 and final["ok"] == 3
    # La idempotencia: el ítem 1 (resultado ya guardado) NO se recalcula —
    # sólo se cuenta. El 0 tampoco. Se recalcula EXACTAMENTE el 2.
    assert llamadas == [refs[2]["analysis_id"]]


# ── 3. Terminal es terminal + cancelación + 409 persistente ──────────────────

def test_un_job_completado_no_se_revierte_ni_recorre(cola, monkeypatch):
    refs = _refs(2)
    _cargar_originales(cola, refs)
    llamadas = []
    _parchar_recalc(monkeypatch, cola, llamadas)

    doc = recalc_queue.crear_job(refs, priors=None, priors_modo=None)
    cola.update_recalc_job(doc["objectId"], {"estado": "COMPLETADO"})
    recalc_queue._ejecutar(doc["objectId"])
    assert llamadas == []                       # no tocó nada
    assert cola.jobs[doc["objectId"]]["estado"] == "COMPLETADO"


def test_cancelar_deja_lo_hecho_y_el_409_lo_ve(cola, monkeypatch):
    refs = _refs(2)
    _cargar_originales(cola, refs)
    _parchar_recalc(monkeypatch, cola)

    doc = recalc_queue.crear_job(refs, priors=None, priors_modo=None)
    oid = doc["objectId"]

    # Con heartbeat FRESCO el job está vivo → hay_job_activo lo encuentra
    # (el 409 se decide contra el estado PERSISTENTE, no contra la RAM).
    cola.update_recalc_job(oid, {
        "estado": "EJECUTANDO",
        "heartbeat": datetime.now(timezone.utc).isoformat(),
    })
    assert recalc_queue.hay_job_activo() is not None

    assert recalc_queue.cancelar_job(doc["job_id"]) == "CANCELLED"
    assert recalc_queue.hay_job_activo() is None

    # Y el runner no lo reviviría por accidente.
    recalc_queue._ejecutar(oid)
    assert cola.jobs[oid]["estado"] == "CANCELADO"


def test_heartbeat_viejo_se_detecta():
    vivo = datetime.now(timezone.utc).isoformat()
    muerto = (datetime.now(timezone.utc)
              - timedelta(seconds=recalc_queue.STALE_SEG * 3)).isoformat()
    assert recalc_queue._heartbeat_viejo({"heartbeat": muerto}) is True
    assert recalc_queue._heartbeat_viejo({"heartbeat": vivo}) is False
    assert recalc_queue._heartbeat_viejo({}) is True
