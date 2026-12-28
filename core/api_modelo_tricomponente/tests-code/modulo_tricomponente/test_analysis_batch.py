"""
Tests del lote multi-recon del análisis T2* — Etapa M1 del runbook
automatizacion-analisis-t2.md (2026-08-22).

LO QUE SE DEFIENDE
------------------
**1. Que un lote sean N análisis normales, no un camino nuevo.** Cada hijo
   debe ser exactamente el request del single con `algorithm` cambiado. Si el
   lote tuviera su propio pipeline, probaría el lote, no lo que se usa con
   pacientes.

**2. Que el fallo sea por recon y a la vista.** Un hijo que cae no arrastra a
   los demás ni se esconde: el lote queda PARTIAL con el error de ese hijo.

**3. Que la frontera rechace lo que no puede cumplir.** Algoritmos sin
   imágenes en la carpeta, ROIs que no caben en alguna recon, duplicados,
   lista vacía, y el modo Mapa T2 (píxeles de una sola recon) — todo 422 con
   nombres, no ajustes con supuestos distintos de los pedidos.

Uso:
    pytest tests-code/modulo_tricomponente/test_analysis_batch.py -v
"""
import os
import sys
from shutil import rmtree

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

_AQUI = os.path.dirname(os.path.abspath(__file__))
_RAIZ = os.path.abspath(os.path.join(_AQUI, "..", ".."))
for _p in (_RAIZ, os.path.join(_RAIZ, "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.main import create_app                                       # noqa: E402
from app.core.analysis_job_manager import analysis_job_manager        # noqa: E402
from app.core.batch_job_manager import batch_job_manager              # noqa: E402
from app.schemas.analysis import (                                    # noqa: E402
    AnalysisBatchRequest,
    AnalysisRequest,
    T2StarResults,
)
from app.schemas.roi import ROICircle                                 # noqa: E402
from app.services import extraction_service, patient_service          # noqa: E402
from app.services.parse_service import build_parse_document           # noqa: E402

DATE = "2026-01-01"
FOLDER = "090000_Paciente-TIBIA"


# ── Fixture: carpeta de resultados sintética ──────────────────────────────────

@pytest.fixture
def recons_sinteticas(tmp_path, monkeypatch):
    """Las 3 recons con PNGs 64x64 legibles y TEs en el nombre.

    Sólo para la FRONTERA del lote (validación y creación de jobs): ningún
    test de M1 corre el pipeline científico — eso ya lo defienden las suites
    del módulo. `sense` se borra en el test que necesita una recon ausente.
    """
    base = tmp_path / "results"
    for algo in ("cs", "rss", "sense"):
        d = base / DATE / FOLDER / algo / "png" / "magnitude"
        d.mkdir(parents=True)
        for i, te in enumerate((20, 100, 500, 2000)):
            cv2.imwrite(str(d / f"eco{i}_TE{te}us.png"),
                        np.full((64, 64), 128, np.uint16))
    monkeypatch.setattr(patient_service, "RESULTS_DIR", str(base))
    return base


@pytest.fixture
def cli(monkeypatch):
    """TestClient con la tarea de fondo neutralizada.

    Estos tests prueban la frontera (qué se crea, qué se rechaza, con qué
    mapeo); la ejecución secuencial se prueba contra `run_analysis_batch`
    directamente, con un `run_analysis` de prueba.
    """
    captured = {}

    def _fake_batch(batch_id, base, children, **kw):
        captured["batch_id"] = batch_id
        captured["children"] = dict(children)

    monkeypatch.setattr(
        "app.api.routes.analysis.run_analysis_batch", _fake_batch
    )
    return TestClient(create_app()), captured


def _rois_clasicas():
    return [
        {"tipo": "circulo", "nombre": "TEJIDO", "cx": 32, "cy": 32, "r": 8},
        {"tipo": "circulo", "nombre": "RUIDO", "cx": 8, "cy": 8, "r": 4},
    ]


def _payload(algorithms, rois=None, **extra):
    return {
        "date": DATE,
        "folder": FOLDER,
        "algorithms": algorithms,
        "image_type": "magnitude",
        "tipo_tejido": "cortical",
        "rois": rois if rois is not None else _rois_clasicas(),
        **extra,
    }


# ── Frontera: creación del lote ───────────────────────────────────────────────

def test_batch_crea_n_jobs_hijos_en_orden(recons_sinteticas, cli):
    client, captured = cli
    r = client.post("/api/v1/analysis/batch",
                    json=_payload(["sense", "cs", "rss"]))   # orden no trivial
    assert r.status_code == 202, r.text
    body = r.json()
    assert [j["algorithm"] for j in body["jobs"]] == ["sense", "cs", "rss"]
    ids = [j["analysis_id"] for j in body["jobs"]]
    assert len(set(ids)) == 3
    assert all(i.startswith("t2_") for i in ids)
    assert body["batch_id"].startswith("t2batch_")
    assert body["poll_url"].endswith(body["batch_id"])
    assert all(j["poll_url"].startswith("/api/v1/analysis/t2_") for j in body["jobs"])
    # La tarea de fondo recibió el mismo lote y el mapeo (algorithm, roi)→hijo pedido
    assert captured["batch_id"] == body["batch_id"]
    esperado = [(a, 0, i) for a, i in zip(["sense", "cs", "rss"], ids)]
    assert [(k[0], k[1], v) for k, v in captured["children"].items()] == esperado


def test_batch_de_un_algorithm_equivalente_al_single(recons_sinteticas, cli, monkeypatch):
    client, captured = cli
    r = client.post("/api/v1/analysis/batch", json=_payload(["cs"]))
    assert r.status_code == 202, r.text
    body = r.json()
    assert len(body["jobs"]) == 1
    assert body["jobs"][0]["algorithm"] == "cs"
    assert len(captured["children"]) == 1

    # Y el endpoint single sigue vivo e intacto en su contrato
    monkeypatch.setattr("app.api.routes.analysis.run_analysis",
                        lambda job_id, request, **kw: None)
    r1 = client.post("/api/v1/analysis", json={
        "date": DATE, "folder": FOLDER, "algorithm": "cs",
        "tipo_tejido": "cortical", "rois": _rois_clasicas(),
    })
    assert r1.status_code == 202, r1.text
    assert r1.json()["analysis_id"].startswith("t2_")


# ── Frontera: rechazos ────────────────────────────────────────────────────────

def test_algorithm_sin_imagenes_422(recons_sinteticas, cli):
    client, _ = cli
    rmtree(recons_sinteticas / DATE / FOLDER / "sense")
    r = client.post("/api/v1/analysis/batch", json=_payload(["cs", "sense"]))
    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    assert detail["algorithms_invalidos"] == ["sense"]
    assert "cs" in detail["disponibles"] and "rss" in detail["disponibles"]


def test_duplicados_422(recons_sinteticas, cli):
    client, _ = cli
    r = client.post("/api/v1/analysis/batch", json=_payload(["cs", "cs"]))
    assert r.status_code == 422, r.text
    assert "duplicados" in str(r.json()["detail"])


def test_lista_vacia_422(recons_sinteticas, cli):
    client, _ = cli
    r = client.post("/api/v1/analysis/batch", json=_payload([]))
    assert r.status_code == 422, r.text


def test_roi_fuera_de_limites_en_cualquier_recon_422(recons_sinteticas, cli):
    client, _ = cli
    rois = [
        {"tipo": "circulo", "nombre": "TEJIDO", "cx": 32, "cy": 32, "r": 60},
        {"tipo": "circulo", "nombre": "RUIDO", "cx": 8, "cy": 8, "r": 4},
    ]
    r = client.post("/api/v1/analysis/batch", json=_payload(["cs", "rss"], rois=rois))
    assert r.status_code == 422, r.text
    errores = r.json()["detail"]["errores"]
    # La ROI no cabe ni en la referencia ni en la otra marcada: ambas reportan
    # (desde M3 con etiqueta de sección: [ROI 1])
    assert any(e.startswith("cs [ROI 1]:") for e in errores)
    assert any(e.startswith("rss [ROI 1]:") for e in errores)


def test_batch_rechaza_roi_pixeles_mapa_t2(recons_sinteticas, cli):
    client, _ = cli
    rois = [
        {"tipo": "pixeles", "nombre": "TEJIDO",
         "pixels": [[30, 30], [31, 31]], "percentile": 5},
        {"tipo": "circulo", "nombre": "RUIDO", "cx": 8, "cy": 8, "r": 4},
    ]
    r = client.post("/api/v1/analysis/batch", json=_payload(["cs"], rois=rois))
    assert r.status_code == 422, r.text
    assert "Mapa T2" in str(r.json()["detail"])


# ── Ejecución secuencial (contra run_analysis_batch) ─────────────────────────

def _base_batch(tipo_tejido="cortical"):
    return AnalysisBatchRequest(
        date=DATE, folder=FOLDER, tipo_tejido=tipo_tejido,
        algorithms=["cs", "rss", "sense"],
        rois=[ROICircle(nombre="TEJIDO", cx=32, cy=32, r=8),
              ROICircle(nombre="RUIDO", cx=8, cy=8, r=4)],
    )


def _base_single(algorithm="cs"):
    """El request single equivalente a la base del lote (sin `algorithms`)."""
    return AnalysisRequest(
        **_base_batch().model_dump(exclude={"algorithms"}), algorithm=algorithm
    )


def _crear_hijos(algorithms, secciones=1):
    """{(algorithm, roi_indice): analysis_id} en orden ROI-externo."""
    children = {}
    for roi in range(secciones):
        for algo in algorithms:
            job = analysis_job_manager.create(
                date=DATE, folder=FOLDER, algorithm=algo,
                image_type="magnitude", tipo_tejido="cortical",
            )
            children[(algo, roi)] = job.job_id
    return children


def _spec_de(children):
    """4-tuplas para batch_job_manager.create a partir del dict de hijos."""
    return [(algo, aid, roi, f"ROI {roi + 1}")
            for (algo, roi), aid in children.items()]


def _correr_lote(monkeypatch, algorithms, falla_en=None):
    """run_analysis de prueba: registra cada (job_id, request, kwargs) y marca
    el job según toque. `falla_en` = (algorithm, roi_indice) simula un hijo que
    cae, como haría el pipeline real (marca FAILED en el manager, no raisea)."""
    pedidos = []

    def _fake_run(job_id, request, manager=None, batch_id=None, batch_total=None,
                  roi_indice=None, etiqueta_roi=None):
        pedidos.append((job_id, request, batch_id, batch_total,
                        roi_indice, etiqueta_roi))
        if falla_en is not None and (request.algorithm, roi_indice) == falla_en:
            manager.mark_failed(job_id, error=f"boom-{falla_en[0]}-roi{falla_en[1]}")
        else:
            manager.mark_completed(job_id, results=T2StarResults())

    monkeypatch.setattr(extraction_service, "run_analysis", _fake_run)
    children = _crear_hijos(algorithms)
    batch = batch_job_manager.create(_spec_de(children))
    extraction_service.run_analysis_batch(
        batch_id=batch.batch_id, base=_base_batch(), children=children
    )
    return pedidos, batch.batch_id, children


def test_hijos_difieron_solo_en_algorithm(monkeypatch):
    pedidos, batch_id, children = _correr_lote(monkeypatch, ["cs", "rss", "sense"])
    assert [req.algorithm for _, req, _, _, _, _ in pedidos] == ["cs", "rss", "sense"]
    assert [jid for jid, _, _, _, _, _ in pedidos] == \
        [children[(a, 0)] for a in ("cs", "rss", "sense")]
    dumps = [{k: v for k, v in req.model_dump().items() if k != "algorithm"}
             for _, req, _, _, _, _ in pedidos]
    assert dumps[0] == dumps[1] == dumps[2], "el lote cambió algo más que la recon"
    # La trazabilidad del lote llegó a CADA hijo (con su sección y etiqueta)
    assert all(bid == batch_id for _, _, bid, _, _, _ in pedidos)
    assert all(bt == 3 for _, _, _, bt, _, _ in pedidos)
    assert all(ri == 0 for _, _, _, _, ri, _ in pedidos)
    assert all(et == "ROI 1" for _, _, _, _, _, et in pedidos)
    assert batch_job_manager.get(batch_id).status.value == "COMPLETED"


def test_fallo_de_un_hijo_no_aborta_el_lote(monkeypatch):
    pedidos, batch_id, children = _correr_lote(
        monkeypatch, ["cs", "rss", "sense"], falla_en=("rss", 0)
    )
    # Los tres corrieron — sense DESPUÉS del fallo de rss
    assert [req.algorithm for _, req, _, _, _, _ in pedidos] == ["cs", "rss", "sense"]
    estados = {algo: analysis_job_manager.get(jid).status.value
               for (algo, roi), jid in children.items()}
    assert estados == {"cs": "COMPLETED", "rss": "FAILED", "sense": "COMPLETED"}
    batch = batch_job_manager.get(batch_id)
    assert batch.status.value == "PARTIAL"
    hijo_rss = next(c for c in batch.children if c.algorithm == "rss")
    assert hijo_rss.error == "boom-rss-roi0"


def test_lote_todo_fallado_es_failed(monkeypatch):
    pedidos = []

    def _fake_run(job_id, request, manager=None, batch_id=None, batch_total=None,
                  roi_indice=None, etiqueta_roi=None):
        pedidos.append(request.algorithm)
        manager.mark_failed(job_id, error=f"boom-{request.algorithm}")

    monkeypatch.setattr(extraction_service, "run_analysis", _fake_run)
    children = _crear_hijos(["cs", "rss"])
    batch = batch_job_manager.create(_spec_de(children))
    extraction_service.run_analysis_batch(
        batch_id=batch.batch_id, base=_base_batch(), children=children
    )
    assert pedidos == ["cs", "rss"]      # el segundo corrió igual
    assert batch_job_manager.get(batch.batch_id).status.value == "FAILED"


def test_batch_mono_propaga_el_tipo_tejido(monkeypatch):
    """R5: el lote sirve igual para mono (médula/tejido/grasa) que para tri."""
    pedidos = {}

    def _fake_run(job_id, request, manager=None, batch_id=None, batch_total=None,
                  roi_indice=None, etiqueta_roi=None):
        pedidos[request.algorithm] = request
        manager.mark_completed(job_id, results=T2StarResults())

    monkeypatch.setattr(extraction_service, "run_analysis", _fake_run)
    children = _crear_hijos(["cs", "rss"])
    batch = batch_job_manager.create(_spec_de(children))
    extraction_service.run_analysis_batch(
        batch_id=batch.batch_id, base=_base_batch(tipo_tejido="tejido"),
        children=children,
    )
    assert all(req.tipo_tejido == "tejido" for req in pedidos.values())


# ── Parse: trazabilidad del lote ──────────────────────────────────────────────

def test_parse_doc_lleva_batch_por_hijo():
    for algo in ("cs", "rss"):
        req = _base_single(algorithm=algo)
        doc = build_parse_document(
            request=req, results=T2StarResults(), analysis_id="t2_x",
            plot_url=None, batch_id="t2batch_1", batch_total=3,
        )
        assert doc["algoritmo"] == algo
        assert doc["batch_id"] == "t2batch_1"
        assert doc["batch_total"] == 3


def test_parse_doc_single_sin_campos_de_lote():
    req = _base_single(algorithm="cs")
    doc = build_parse_document(
        request=req, results=T2StarResults(), analysis_id="t2_x", plot_url=None,
    )
    assert "batch_id" not in doc
    assert "batch_total" not in doc


# ── M2: polling agregado + fallback Parse + DELETE cascada ───────────────────

from app.services.parse_service import (                                 # noqa: E402
    _parse_doc_to_history_item,
    parse_service,
)


@pytest.fixture
def cli_simple():
    """TestClient sin tocar la tarea de fondo (GET/DELETE no la usan)."""
    return TestClient(create_app())


def _lote_en_memoria(algorithms, secciones=1):
    children = _crear_hijos(algorithms, secciones=secciones)
    batch = batch_job_manager.create(_spec_de(children))
    return children, batch


def test_get_batch_agrega_running_parcial_completado(cli_simple):
    children, batch = _lote_en_memoria(["cs", "rss", "sense"])
    url = f"/api/v1/analysis/batch/{batch.batch_id}"

    r = cli_simple.get(url)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "PENDING" and len(body["jobs"]) == 3
    # M3: cada hijo declara su sección y etiqueta
    assert all(j["roi_indice"] == 0 and j["etiqueta"] == "ROI 1" for j in body["jobs"])

    analysis_job_manager.mark_running(children[("cs", 0)])
    assert cli_simple.get(url).json()["status"] == "RUNNING"

    analysis_job_manager.mark_completed(children[("cs", 0)], results=T2StarResults())
    analysis_job_manager.mark_running(children[("rss", 0)])
    assert cli_simple.get(url).json()["status"] == "RUNNING"

    analysis_job_manager.mark_completed(children[("rss", 0)], results=T2StarResults())
    analysis_job_manager.mark_failed(children[("sense", 0)], error="boom")
    body = cli_simple.get(url).json()
    assert body["status"] == "PARTIAL"
    assert body["completed_at"] is not None
    sense = next(j for j in body["jobs"] if j["algorithm"] == "sense")
    assert sense["status"] == "FAILED" and sense["error"] == "boom"

    # ...y si el fallido se recupera, el agregado deja de ser PARTIAL
    analysis_job_manager.mark_completed(children[("sense", 0)], results=T2StarResults())
    assert cli_simple.get(url).json()["status"] == "COMPLETED"


def test_get_batch_fallback_parse_tras_reinicio(cli_simple, monkeypatch):
    """El lote ya no está en memoria (contenedor reiniciado): se reconstruye
    desde Parse — guardados COMPLETED, los que no corrieron FAILED con motivo."""
    batch_id = "t2batch_reinicio_01"
    docs = [
        {"algoritmo": "cs", "analysis_id": "t2_a", "batch_total": 3,
         "createdAt": "2026-01-01T00:00:01.000Z"},
        {"algoritmo": "rss", "analysis_id": "t2_b", "batch_total": 3,
         "createdAt": "2026-01-01T00:00:02.000Z"},
    ]
    monkeypatch.setattr(
        parse_service, "get_analyses_by_batch_id",
        lambda bid: docs if bid == batch_id else [],
    )
    r = cli_simple.get(f"/api/v1/analysis/batch/{batch_id}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "PARTIAL"
    por_algo = {j["algorithm"]: j for j in body["jobs"]}
    assert por_algo["cs"]["status"] == "COMPLETED"
    assert por_algo["cs"]["poll_url"].endswith("t2_a")
    assert por_algo["rss"]["status"] == "COMPLETED"
    # sense no está en Parse → derivado como no corrido, con motivo visible
    assert por_algo["sense"]["status"] == "FAILED"
    assert "reinicio" in por_algo["sense"]["error"]
    assert body["message"]


def test_get_batch_404(cli_simple, monkeypatch):
    monkeypatch.setattr(parse_service, "get_analyses_by_batch_id", lambda bid: [])
    r = cli_simple.get("/api/v1/analysis/batch/t2batch_inexistente")
    assert r.status_code == 404


def _monkear_borrado(monkeypatch, tmp_path):
    """Aísla el borrado de Parse/red: cascade fake que registra, sin httpx."""
    borrados = []
    monkeypatch.setattr(
        parse_service, "delete_analysis_cascade",
        lambda aid: (borrados.append(aid) or
                     {"analysis_id": aid, "analysis_deleted": True,
                      "roi_deleted": 22, "not_found": False, "errors": []}),
    )
    monkeypatch.setattr(parse_service, "get_analysis_by_analysis_id", lambda aid: None)
    # Directorios de disco sintéticos para cada job
    for job_id, job in list(analysis_job_manager._store.items()):
        d = tmp_path / job_id
        d.mkdir(exist_ok=True)
        (d / "preview_rois.jpg").write_bytes(b"x")
    monkeypatch.setattr("app.api.routes.analysis.ANALYSIS_DIR", str(tmp_path))
    return borrados


def test_delete_batch_cascada_por_hijo(cli_simple, monkeypatch, tmp_path):
    children, batch = _lote_en_memoria(["cs", "rss", "sense"])
    borrados = _monkear_borrado(monkeypatch, tmp_path)

    r = cli_simple.delete(f"/api/v1/analysis/batch/{batch.batch_id}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["deleted_count"] == 3
    assert sorted(borrados) == sorted(children.values())
    # Cada hijo cayó por la MISMA cascada que el single: Parse + disco + job
    assert {c["algorithm"] for c in body["children"]} == {"cs", "rss", "sense"}
    assert all(c["disk_deleted"] for c in body["children"])
    assert all(c["job_removed"] for c in body["children"])
    # El lote desapareció del manager y los jobs hijos del suyo
    assert batch_job_manager.get(batch.batch_id) is None
    assert all(analysis_job_manager.get(j) is None for j in children.values())


def test_delete_batch_fallback_parse(cli_simple, monkeypatch, tmp_path):
    docs = [
        {"algoritmo": "cs", "analysis_id": "t2_a", "batch_total": 2},
        {"algoritmo": "rss", "analysis_id": "t2_b", "batch_total": 2},
    ]
    monkeypatch.setattr(parse_service, "get_analyses_by_batch_id",
                        lambda bid: docs if bid == "t2batch_fb" else [])
    borrados = _monkear_borrado(monkeypatch, tmp_path)

    r = cli_simple.delete("/api/v1/analysis/batch/t2batch_fb")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["deleted_count"] == 2
    assert sorted(borrados) == ["t2_a", "t2_b"]


def test_delete_batch_sin_hijos_404(cli_simple, monkeypatch):
    monkeypatch.setattr(parse_service, "get_analyses_by_batch_id", lambda bid: [])
    r = cli_simple.delete("/api/v1/analysis/batch/t2batch_nada")
    assert r.status_code == 404


def test_historial_expone_batch_id():
    """M2: la proyección del historial ya no tapa batch_id/batch_total."""
    doc = {
        "objectId": "objX", "analysis_id": "t2_x", "paciente_id": "TIBIA",
        "fecha_reconstruccion": DATE, "carpeta_reconstruccion": FOLDER,
        "algoritmo": "cs", "tipo_tejido": "cortical",
        "createdAt": "2026-01-01T00:00:00.000Z",
        "batch_id": "t2batch_1", "batch_total": 6,
        "roi_indice": 1, "etiqueta_roi": "diafisis",
    }
    item = _parse_doc_to_history_item(doc)
    assert item.batch_id == "t2batch_1"
    assert item.batch_total == 6
    assert item.roi_indice == 1 and item.etiqueta_roi == "diafisis"
    # Y sin lote, los campos quedan en None (compat con lo existente)
    for k in ("batch_id", "batch_total", "roi_indice", "etiqueta_roi"):
        doc.pop(k)
    item = _parse_doc_to_history_item(doc)
    assert item.batch_id is None and item.batch_total is None
    assert item.roi_indice is None and item.etiqueta_roi is None


# ── M3: expansión multi-ROI (N secciones × M recons) ──────────────────────────

def _payload_multi(n_secciones=2, algorithms=None, etiquetas=None, **extra):
    p = {
        "date": DATE, "folder": FOLDER,
        "algorithms": algorithms or ["cs", "rss", "sense"],
        "image_type": "magnitude", "tipo_tejido": "cortical",
        # comunes: RUIDO (la médula es opcional y compartida igual)
        "rois": [{"tipo": "circulo", "nombre": "RUIDO", "cx": 8, "cy": 8, "r": 4}],
        "rois_tejido": [
            {"tipo": "circulo", "nombre": "TEJIDO",
             "cx": 32 + 10 * i, "cy": 32, "r": 6}
            for i in range(n_secciones)
        ],
    }
    if etiquetas is not None:
        p["etiquetas_tejido"] = etiquetas
    p.update(extra)
    return p


def test_batch_expande_n_secciones_por_m_recons(recons_sinteticas, cli):
    client, captured = cli
    r = client.post("/api/v1/analysis/batch",
                    json=_payload_multi(n_secciones=2,
                                        algorithms=["cs", "sense"],
                                        etiquetas=["diafisis", "metafisis"]))
    assert r.status_code == 202, r.text
    body = r.json()
    # Orden ROI-externo: sección 0 en ambas recons, luego sección 1
    assert [(j["roi_indice"], j["algorithm"]) for j in body["jobs"]] == \
        [(0, "cs"), (0, "sense"), (1, "cs"), (1, "sense")]
    assert [j["etiqueta"] for j in body["jobs"]] == \
        ["diafisis", "diafisis", "metafisis", "metafisis"]
    ids = [j["analysis_id"] for j in body["jobs"]]
    assert len(set(ids)) == 4
    # La tarea de fondo recibió el mapeo (algorithm, roi_indice) pedido
    assert list(captured["children"].items()) == list(zip(
        [("cs", 0), ("sense", 0), ("cs", 1), ("sense", 1)], ids))


def test_hijos_multi_roi_llevan_su_seccion_y_las_comunes(monkeypatch):
    """El request de cada hijo lleva UN solo TEJIDO (el SUYO) + las ROIs
    compartidas — varios TEJIDO en un mismo request se comerían los primeros
    (_parse_rois resuelve por nombre)."""
    pedidos = []

    def _fake_run(job_id, request, manager=None, batch_id=None, batch_total=None,
                  roi_indice=None, etiqueta_roi=None):
        pedidos.append((request, roi_indice, etiqueta_roi))
        manager.mark_completed(job_id, results=T2StarResults())

    monkeypatch.setattr(extraction_service, "run_analysis", _fake_run)
    base = AnalysisBatchRequest(
        date=DATE, folder=FOLDER, tipo_tejido="cortical",
        algorithms=["cs", "sense"],
        rois=[ROICircle(nombre="RUIDO", cx=8, cy=8, r=4),
              ROICircle(nombre="MEDULA", cx=40, cy=40, r=5)],
        rois_tejido=[ROICircle(nombre="TEJIDO", cx=32, cy=32, r=6),
                     ROICircle(nombre="TEJIDO", cx=48, cy=48, r=6)],
        etiquetas_tejido=["diafisis", "metafisis"],
    )
    children = _crear_hijos(["cs", "sense"], secciones=2)
    batch = batch_job_manager.create(_spec_de(children))
    extraction_service.run_analysis_batch(
        batch_id=batch.batch_id, base=base, children=children
    )

    assert len(pedidos) == 4
    for request, roi_indice, etiqueta in pedidos:
        tejidos = [r for r in request.rois if r.nombre == "TEJIDO"]
        assert len(tejidos) == 1, "un hijo con varios TEJIDO sería el bug silencioso"
        assert tejidos[0].cx == 32 + 16 * roi_indice      # SU sección
        nombres = {r.nombre for r in request.rois}
        assert nombres == {"TEJIDO", "RUIDO", "MEDULA"}   # comunes viajan
        assert etiqueta == ("diafisis" if roi_indice == 0 else "metafisis")
    # ROI-externo: (cs,0) (sense,0) (cs,1) (sense,1)
    assert [(r.algorithm, ri) for r, ri, _ in pedidos] == \
        [("cs", 0), ("sense", 0), ("cs", 1), ("sense", 1)]


def test_bounds_por_seccion_422_con_etiqueta(recons_sinteticas, cli):
    client, _ = cli
    # Sección 2 fuera de la imagen 64x64; la 1 sana. El error debe nombrar
    # CUÁL sección cayó (etiqueta) y en cuál recon — si no, no sirve para corregir.
    payload = _payload_multi(n_secciones=2, algorithms=["cs"],
                             etiquetas=["diafisis", "metafisis"])
    payload["rois_tejido"][1] = {
        "tipo": "circulo", "nombre": "TEJIDO", "cx": 32, "cy": 32, "r": 60}
    r = client.post("/api/v1/analysis/batch", json=payload)
    assert r.status_code == 422, r.text
    errores = r.json()["detail"]["errores"]
    assert any("metafisis" in e and "cs" in e for e in errores), errores
    assert not any("diafisis" in e for e in errores), "la sección sana no culpa"


def test_rechazos_de_frontera_multi_roi(recons_sinteticas, cli):
    client, _ = cli
    # TEJIDO en rois Y rois_tejido a la vez
    p = _payload_multi(n_secciones=1)
    p["rois"].append({"tipo": "circulo", "nombre": "TEJIDO", "cx": 30, "cy": 30, "r": 5})
    assert client.post("/api/v1/analysis/batch", json=p).status_code == 422
    # varios TEJIDO dentro de rois sin usar rois_tejido
    p = _payload_multi()
    p.pop("rois_tejido")
    p["rois"].append({"tipo": "circulo", "nombre": "TEJIDO", "cx": 32, "cy": 32, "r": 6})
    p["rois"].append({"tipo": "circulo", "nombre": "TEJIDO", "cx": 44, "cy": 44, "r": 6})
    assert client.post("/api/v1/analysis/batch", json=p).status_code == 422
    # etiquetas mal alineadas
    p = _payload_multi(etiquetas=["solo-una"])
    assert client.post("/api/v1/analysis/batch", json=p).status_code == 422
    # etiqueta vacía
    p = _payload_multi(etiquetas=["ok", "  "])
    assert client.post("/api/v1/analysis/batch", json=p).status_code == 422
    # tope anti-descuido
    p = _payload_multi(n_secciones=21)
    assert client.post("/api/v1/analysis/batch", json=p).status_code == 422


def test_fallo_de_una_seccion_no_aborta_el_lote(monkeypatch):
    children = _crear_hijos(["cs", "sense"], secciones=2)
    contador = {"n": 0}

    def _fake_run(job_id, request, manager=None, batch_id=None, batch_total=None,
                  roi_indice=None, etiqueta_roi=None):
        contador["n"] += 1
        if (request.algorithm, roi_indice) == ("cs", 1):
            manager.mark_failed(job_id, error="boom-cs-roi1")
        else:
            manager.mark_completed(job_id, results=T2StarResults())

    monkeypatch.setattr(extraction_service, "run_analysis", _fake_run)
    base = AnalysisBatchRequest(
        date=DATE, folder=FOLDER, tipo_tejido="cortical", algorithms=["cs", "sense"],
        rois=[ROICircle(nombre="RUIDO", cx=8, cy=8, r=4)],
        rois_tejido=[ROICircle(nombre="TEJIDO", cx=32, cy=32, r=6),
                     ROICircle(nombre="TEJIDO", cx=48, cy=48, r=6)],
    )
    batch = batch_job_manager.create(_spec_de(children))
    extraction_service.run_analysis_batch(
        batch_id=batch.batch_id, base=base, children=children
    )
    assert contador["n"] == 4          # el lote siguió tras la sección caída
    assert batch_job_manager.get(batch.batch_id).status.value == "PARTIAL"


def test_parse_doc_lleva_roi_indice_y_etiqueta():
    req = _base_single(algorithm="cs")
    doc = build_parse_document(
        request=req, results=T2StarResults(), analysis_id="t2_x", plot_url=None,
        batch_id="t2batch_1", batch_total=6, roi_indice=2, etiqueta_roi="metafisis",
    )
    assert doc["roi_indice"] == 2 and doc["etiqueta_roi"] == "metafisis"
    # Sin batch_id no viajan (single intacto)
    doc = build_parse_document(
        request=req, results=T2StarResults(), analysis_id="t2_x", plot_url=None,
        roi_indice=0, etiqueta_roi="x",
    )
    assert "roi_indice" not in doc and "etiqueta_roi" not in doc


def test_get_batch_fallback_multi_roi_no_inventa_identidad(cli_simple, monkeypatch):
    """Con varios hijos por algoritmo, el complemento ya no identifica a los
    no corridos: se listan los guardados y el message dice cuántos faltan."""
    batch_id = "t2batch_multi_fb"
    docs = [
        {"algoritmo": "cs", "analysis_id": "t2_a", "roi_indice": 0,
         "etiqueta_roi": "diafisis", "batch_total": 6,
         "createdAt": "2026-01-01T00:00:01.000Z"},
        {"algoritmo": "cs", "analysis_id": "t2_b", "roi_indice": 1,
         "etiqueta_roi": "metafisis", "batch_total": 6,
         "createdAt": "2026-01-01T00:00:02.000Z"},
        {"algoritmo": "sense", "analysis_id": "t2_c", "roi_indice": 0,
         "etiqueta_roi": "diafisis", "batch_total": 6,
         "createdAt": "2026-01-01T00:00:03.000Z"},
    ]
    monkeypatch.setattr(
        parse_service, "get_analyses_by_batch_id",
        lambda bid: docs if bid == batch_id else [],
    )
    r = cli_simple.get(f"/api/v1/analysis/batch/{batch_id}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["jobs"]) == 3          # sin hijos sintéticos
    assert all(j["status"] == "COMPLETED" for j in body["jobs"])
    por_id = {j["analysis_id"]: j for j in body["jobs"]}
    assert por_id["t2_b"]["roi_indice"] == 1
    assert por_id["t2_b"]["etiqueta"] == "metafisis"
    assert "3 de 6" in body["message"]
    assert body["status"] == "COMPLETED"  # los guardados, todos bien


# ── M5: el Excel masivo expone la trazabilidad del lote ──────────────────────

def test_export_lleva_columnas_de_lote():
    from app.services.history_export import _fila_analisis
    doc = {
        "analysis_id": "t2_x", "paciente_id": "TIBIA", "tipo_tejido": "cortical",
        "algoritmo": "cs", "createdAt": "2026-01-01T00:00:00.000Z",
        "batch_id": "t2batch_1", "batch_total": 6,
        "roi_indice": 2, "etiqueta_roi": "metafisis",
    }
    fila = _fila_analisis(doc, None, "")
    assert fila["Etiqueta ROI"] == "metafisis"
    assert fila["ROI indice"] == 2
    assert fila["Lote"] == "t2batch_1"
    assert fila["Lote total"] == 6
    # y sin lote, las columnas quedan vacías (el Excel de siempre no cambia)
    doc2 = {k: v for k, v in doc.items()
            if k not in ("batch_id", "batch_total", "roi_indice", "etiqueta_roi")}
    fila2 = _fila_analisis(doc2, None, "")
    assert fila2["Lote"] == ""
    assert fila2["Etiqueta ROI"] == ""
    assert fila2["ROI indice"] is None


# ── M7-A: sitio anatómico del análisis/sección ────────────────────────────────

from app.services.parse_service import _aplicar_sitio_anatomico          # noqa: E402
import app.services.parse_service as _parse_mod                          # noqa: E402


def test_sitio_del_analisis_pisa_al_registro(monkeypatch):
    """El análisis declara peroné aunque el registro diga tibia: el override
    gana y queda registrado de dónde salió."""
    monkeypatch.setattr(_parse_mod, "_lookup_sitio_anatomico",
                        lambda pid: "tibia")
    doc = {"paciente_id": "TIBIA-2026"}
    _aplicar_sitio_anatomico(doc, "peroné")
    assert doc["sitio_anatomico"] == "peroné"
    assert doc["sitio_anatomico_origen"] == "analisis"


def test_sitio_sin_declarar_cae_al_registro(monkeypatch):
    monkeypatch.setattr(_parse_mod, "_lookup_sitio_anatomico",
                        lambda pid: "tibia")
    doc = {"paciente_id": "TIBIA-2026"}
    _aplicar_sitio_anatomico(doc, None)
    assert doc["sitio_anatomico"] == "tibia"
    assert doc["sitio_anatomico_origen"] == "registro"

    # y sin registro tampoco: nada se inventa (docs anteriores quedan igual)
    monkeypatch.setattr(_parse_mod, "_lookup_sitio_anatomico", lambda pid: None)
    doc2 = {"paciente_id": "X"}
    _aplicar_sitio_anatomico(doc2, "  ")
    assert "sitio_anatomico" not in doc2 and "sitio_anatomico_origen" not in doc2


def test_sitios_tejido_por_seccion(monkeypatch):
    """La sección declara SU sitio; vacío cae al del análisis."""
    pedidos = []

    def _fake_run(job_id, request, manager=None, batch_id=None, batch_total=None,
                  roi_indice=None, etiqueta_roi=None):
        pedidos.append((request.algorithm, roi_indice, request.sitio_anatomico))
        manager.mark_completed(job_id, results=T2StarResults())

    monkeypatch.setattr(extraction_service, "run_analysis", _fake_run)
    base = AnalysisBatchRequest(
        date=DATE, folder=FOLDER, tipo_tejido="cortical", algorithms=["cs"],
        sitio_anatomico="tibia",
        rois=[ROICircle(nombre="RUIDO", cx=8, cy=8, r=4)],
        rois_tejido=[ROICircle(nombre="TEJIDO", cx=32, cy=32, r=6),
                     ROICircle(nombre="TEJIDO", cx=48, cy=48, r=6)],
        sitios_tejido=["peroné", ""],      # sección 2 sin declarar → tibia
    )
    children = _crear_hijos(["cs"], secciones=2)
    batch = batch_job_manager.create(_spec_de(children))
    extraction_service.run_analysis_batch(
        batch_id=batch.batch_id, base=base, children=children
    )
    assert pedidos == [("cs", 0, "peroné"), ("cs", 1, "tibia")]


def test_rechazos_de_frontera_sitios(recons_sinteticas, cli):
    client, _ = cli
    p = _payload_multi(n_secciones=2, algorithms=["cs"])
    # longitud mal
    p["sitios_tejido"] = ["tibia"]
    assert client.post("/api/v1/analysis/batch", json=p).status_code == 422
    # sitios sin rois_tejido no tiene sentido
    p2 = _payload_multi(n_secciones=2, algorithms=["cs"])
    p2.pop("rois_tejido")
    p2["sitios_tejido"] = ["tibia", "peroné"]
    assert client.post("/api/v1/analysis/batch", json=p2).status_code == 422


def test_excel_columna_sitio_analisis():
    from app.services.history_export import _fila_analisis
    doc = {
        "analysis_id": "t2_x", "paciente_id": "TIBIA", "tipo_tejido": "cortical",
        "algoritmo": "cs", "createdAt": "2026-01-01T00:00:00.000Z",
        "sitio_anatomico": "peroné", "sitio_anatomico_origen": "analisis",
    }
    fila = _fila_analisis(doc, None, "")
    assert fila["Sitio anatomico analisis"] == "peroné"
    assert fila["Sitio anatomico origen"] == "analisis"
    # sin sitio (análisis anterior), columnas vacías — el Excel no cambia
    doc.pop("sitio_anatomico"); doc.pop("sitio_anatomico_origen")
    fila2 = _fila_analisis(doc, None, "")
    assert fila2["Sitio anatomico analisis"] == ""


# ── M8: PI clásico dual-eco en el export MASIVO ───────────────────────────────

def test_pi_clasico_de_arrays_agrupa_y_aproxima():
    from app.services.history_export import pi_clasico_de_arrays
    # rejilla con TE repetido (2 imágenes): 30µs→[1.0, 1.2] promedia 1.1;
    # 12.2ms no existe → eco más cercano 12.0ms
    te =   [30, 30, 12000, 12000, 8000]
    sen =  [1.0, 1.2, 0.5, 0.7, 0.9]
    r = pi_clasico_de_arrays(te, sen, 30.0, 12200.0)
    assert r is not None
    assert r["te_corto"] == 30 and abs(r["s_corto"] - 1.1) < 1e-9
    assert r["te_largo"] == 12000 and abs(r["s_largo"] - 0.6) < 1e-9
    assert abs(r["pi"] - round(0.6 / 1.1 * 100, 2)) < 1e-9

    # degenerados: sin arrays, un solo TE, targets que caen al MISMO eco
    assert pi_clasico_de_arrays(None, None, 30, 12200) is None
    assert pi_clasico_de_arrays([30], [1.0], 30, 12200) is None
    assert pi_clasico_de_arrays(te, sen, 11000, 12500) is None  # ambos → 12000
    # ...y targets válidos que caen a ecos distintos funcionan
    assert pi_clasico_de_arrays(te, sen, 30, 8000) is not None


def test_fila_analisis_con_pi_clasico():
    from app.services.history_export import _fila_analisis
    doc = {
        "analysis_id": "t2_x", "paciente_id": "TIBIA", "tipo_tejido": "cortical",
        "algoritmo": "cs", "createdAt": "2026-01-01T00:00:00.000Z",
    }
    pi = {"pi": 62.81, "te_corto": 30.0, "te_largo": 12200.0,
          "s_corto": 1.786e-4, "s_largo": 1.122e-4}
    fila = _fila_analisis(doc, None, "", pi_clasico=pi)
    assert fila["PI clasico TE corto→largo (%)"] == 62.81
    assert fila["TE corto efectivo (µs)"] == 30.0
    assert fila["TE largo efectivo (µs)"] == 12200.0
    assert abs(fila["S TE corto"] - 1.786e-4) < 1e-12
    # sin pi (análisis sin arrays): las claves ni existen — la fila de siempre
    fila2 = _fila_analisis(doc, None, "")
    assert "PI clasico TE corto→largo (%)" not in fila2


def test_tes_disponibles_endpoint(cli_simple, monkeypatch):
    """M8-c: la lista de TEs del historial (unión, con nº de análisis) para
    los selects del export masivo."""
    monkeypatch.setattr(
        parse_service, "list_raw_analyses",
        lambda limit=500: [{"objectId": "a"}, {"objectId": "b"}],
    )
    monkeypatch.setattr(
        parse_service, "get_tes_por_object_ids",
        lambda ids: {"a": [30, 30, 60, 12200], "b": [30, 100, 12200]},
    )
    r = cli_simple.get("/api/v1/history/tes-disponibles")
    assert r.status_code == 200, r.text
    body = r.json()
    # unión ordenada; réplicas dentro de un análisis cuentan UNA vez
    assert [t["te_us"] for t in body["tes"]] == [30, 60, 100, 12200]
    por_te = {t["te_us"]: t["n_analisis"] for t in body["tes"]}
    assert por_te == {30: 2, 60: 1, 100: 1, 12200: 2}
    assert body["n_analisis_considerados"] == 2


# ── M7-B: Mapa T2 multi-recon (pixeles_por_recon) ─────────────────────────────

from app.schemas.roi import ROIPixelSet                                     # noqa: E402


def _set_pixeles(seed=0):
    """20 píxeles alrededor de (30+seed, 30): distintos por recon, dentro de 64×64."""
    return ROIPixelSet(
        nombre="TEJIDO",
        pixels=[[30 + seed + (i % 10), 30 + i // 10] for i in range(20)],
        percentile=20.0,
        threshold_t2_us=500.0 + seed,
        source_pixel_analysis_id=f"px_{seed}",
    )


def _payload_mapa(algorithms, sets=None):
    return {
        "date": DATE, "folder": FOLDER,
        "algorithms": algorithms,
        "image_type": "magnitude", "tipo_tejido": "cortical",
        "rois": [{"tipo": "circulo", "nombre": "RUIDO", "cx": 8, "cy": 8, "r": 4}],
        "pixeles_por_recon": sets or {
            a: {
                "tipo": "pixeles", "nombre": "TEJIDO",
                "pixels": [[30 + i + (j % 10), 30 + j // 10] for j, i in [(k, k) for k in range(20)]],
                "percentile": 20.0,
            }
            for a in algorithms
        },
    }


def test_batch_mapa_un_hijo_por_recon(recons_sinteticas, cli):
    client, captured = cli
    sets = {a: _set_pixeles(seed=i).model_dump() for i, a in enumerate(["cs", "rss", "sense"])}
    r = client.post("/api/v1/analysis/batch",
                    json=_payload_mapa(["cs", "rss", "sense"], sets=sets))
    assert r.status_code == 202, r.text
    body = r.json()
    # 1 hijo por recon (roi_indice 0), etiqueta del modo
    assert [(j["algorithm"], j["roi_indice"], j["etiqueta"]) for j in body["jobs"]] == \
        [("cs", 0, "Mapa T2"), ("rss", 0, "Mapa T2"), ("sense", 0, "Mapa T2")]
    assert list(captured["children"].keys()) == [("cs", 0), ("rss", 0), ("sense", 0)]


def test_hijos_mapa_llevan_SU_set_y_las_comunes(monkeypatch):
    """Cada hijo mide los píxeles del mapa de SU recon (nunca compartidos) y
    viaja el source_pixel_analysis_id propio para citar el pixel-analysis."""
    pedidos = {}

    def _fake_run(job_id, request, manager=None, batch_id=None, batch_total=None,
                  roi_indice=None, etiqueta_roi=None):
        pedidos[request.algorithm] = request
        manager.mark_completed(job_id, results=T2StarResults())

    monkeypatch.setattr(extraction_service, "run_analysis", _fake_run)
    sets = {"cs": _set_pixeles(seed=0), "sense": _set_pixeles(seed=5)}
    base = AnalysisBatchRequest(
        date=DATE, folder=FOLDER, tipo_tejido="cortical", algorithms=["cs", "sense"],
        rois=[ROICircle(nombre="RUIDO", cx=8, cy=8, r=4)],
        pixeles_por_recon=sets,
    )
    children = _crear_hijos(["cs", "sense"], secciones=1)
    batch = batch_job_manager.create(_spec_de(children))
    extraction_service.run_analysis_batch(
        batch_id=batch.batch_id, base=base, children=children
    )
    for algo in ("cs", "sense"):
        req = pedidos[algo]
        pixeles = [r for r in req.rois if getattr(r, "tipo", "") == "pixeles"]
        assert len(pixeles) == 1, "el TEJIDO del hijo mapa es SU pixel set"
        seed = 0 if algo == "cs" else 5
        assert pixeles[0].pixels[0][0] == 30 + seed          # SU selección
        assert pixeles[0].source_pixel_analysis_id == f"px_{seed}"
        nombres = {r.nombre for r in req.rois}
        assert nombres == {"TEJIDO", "RUIDO"}                # comunes viajan


def test_rechazos_de_frontera_mapa(recons_sinteticas, cli):
    client, _ = cli
    buenos = {a: _set_pixeles(seed=i).model_dump() for i, a in enumerate(["cs", "rss"])}
    # falta una recon marcada
    p = _payload_mapa(["cs", "rss"], sets={"cs": buenos["cs"]})
    r = client.post("/api/v1/analysis/batch", json=p)
    assert r.status_code == 422 and "faltan" in str(r.json()["detail"])
    # clave que no está marcada
    p = _payload_mapa(["cs"], sets={"cs": buenos["cs"], "rss": buenos["rss"]})
    assert client.post("/api/v1/analysis/batch", json=p).status_code == 422
    # excluyente con rois_tejido
    p = _payload_mapa(["cs"], sets={"cs": buenos["cs"]})
    p["rois_tejido"] = [{"tipo": "circulo", "nombre": "TEJIDO", "cx": 32, "cy": 32, "r": 6}]
    assert client.post("/api/v1/analysis/batch", json=p).status_code == 422
    # set vacío
    p = _payload_mapa(["cs"], sets={"cs": {"tipo": "pixeles", "nombre": "TEJIDO",
                                           "pixels": [], "percentile": 20.0}})
    assert client.post("/api/v1/analysis/batch", json=p).status_code == 422


def test_mapa_pixeles_fuera_de_bounds_422(recons_sinteticas, cli):
    client, _ = cli
    fuera = ROIPixelSet(nombre="TEJIDO",
                        pixels=[[60 + i, 30] for i in range(5)], percentile=20.0)
    p = _payload_mapa(["cs"], sets={"cs": fuera.model_dump()})
    r = client.post("/api/v1/analysis/batch", json=p)
    assert r.status_code == 422, r.text
    assert any("Mapa T2" in e and "cs" in e for e in r.json()["detail"]["errores"])


def test_single_con_pixeles_sigue_intacto(recons_sinteticas, cli, monkeypatch):
    """Regresión: el endpoint single con pixeles en rois (modo mapa 1 recon)."""
    client, _ = cli
    monkeypatch.setattr("app.api.routes.analysis.run_analysis",
                        lambda job_id, request, **kw: None)
    r = client.post("/api/v1/analysis", json={
        "date": DATE, "folder": FOLDER, "algorithm": "cs",
        "tipo_tejido": "cortical",
        "rois": [
            {"tipo": "pixeles", "nombre": "TEJIDO",
             "pixels": [[30, 30], [31, 31]], "percentile": 20},
            {"tipo": "circulo", "nombre": "RUIDO", "cx": 8, "cy": 8, "r": 4},
        ],
    })
    assert r.status_code == 202, r.text


# ── PRD 11: secciones de PÍXELES (líneas de segmentación) ─────────────────────

def _payload_lineas(n_grupos=3, algorithms=("cs",), pixeles_extra=None):
    """Lote de líneas de segmentación: rois_tejido = un ROIPixelSet por grupo
    de líneas (origen 'lineas_segmentacion'), RUIDO círculo compartido."""
    secciones = []
    for g in range(n_grupos):
        px = [[30 + g * 5 + (i % 10), 30 + i // 10] for i in range(20)]
        if pixeles_extra:
            px = pixeles_extra(g)
        secciones.append({
            "tipo": "pixeles", "nombre": "TEJIDO",
            "pixels": px,
            "origen": "lineas_segmentacion",
            "mask_ref": "mask_20260101_000000_abc123",
            "tramo_ref": "pln_20260101_000000_def456",
        })
    return {
        "date": DATE, "folder": FOLDER,
        "algorithms": list(algorithms),
        "image_type": "magnitude", "tipo_tejido": "cortical",
        "rois": [{"tipo": "circulo", "nombre": "RUIDO", "cx": 8, "cy": 8, "r": 4}],
        "rois_tejido": secciones,
        "etiquetas_tejido": [f"L{2 * g + 1}–L{2 * g + 2} · up" for g in range(n_grupos)],
    }


def test_batch_lineas_una_recon_202(recons_sinteticas, cli):
    """rois_tejido de PÍXELES con UNA recon: un hijo por grupo, con su
    etiqueta de líneas — el camino nuevo reusa el lote tal cual."""
    client, captured = cli
    r = client.post("/api/v1/analysis/batch", json=_payload_lineas(n_grupos=3))
    assert r.status_code == 202, r.text
    body = r.json()
    assert [(j["algorithm"], j["roi_indice"]) for j in body["jobs"]] == \
        [("cs", 0), ("cs", 1), ("cs", 2)]
    assert [j["etiqueta"] for j in body["jobs"]] == \
        ["L1–L2 · up", "L3–L4 · up", "L5–L6 · up"]
    assert list(captured["children"].keys()) == [("cs", 0), ("cs", 1), ("cs", 2)]


def test_batch_lineas_rechaza_multi_recon(recons_sinteticas, cli):
    """La razón del rechazo histórico se preserva: los píxeles pertenecen a UNA
    recon y no son transferibles a las demás — 422 que lo explica."""
    client, _ = cli
    r = client.post("/api/v1/analysis/batch",
                    json=_payload_lineas(algorithms=("cs", "rss")))
    assert r.status_code == 422, r.text
    detail = str(r.json()["detail"])
    assert "UNA reconstrucción" in detail and "no son transferibles" in detail


def test_hijos_lineas_llevan_sus_pixeles_y_trazabilidad(monkeypatch):
    """Cada hijo mide SU grupo de líneas (pixels propios) con el RUIDO común,
    y la trazabilidad origen/mask_ref viaja hasta el request del hijo."""
    pedidos = {}

    def _fake_run(job_id, request, manager=None, batch_id=None, batch_total=None,
                  roi_indice=None, etiqueta_roi=None):
        pedidos[roi_indice] = request
        manager.mark_completed(job_id, results=T2StarResults())

    monkeypatch.setattr(extraction_service, "run_analysis", _fake_run)
    base = AnalysisBatchRequest(
        date=DATE, folder=FOLDER, tipo_tejido="cortical", algorithms=["cs"],
        rois=[ROICircle(nombre="RUIDO", cx=8, cy=8, r=4)],
        rois_tejido=[
            ROIPixelSet(nombre="TEJIDO",
                        pixels=[[30 + g * 5 + (i % 10), 30 + i // 10] for i in range(20)],
                        origen="lineas_segmentacion",
                        mask_ref="mask_20260101_000000_abc123")
            for g in range(2)
        ],
        etiquetas_tejido=["L1–L2 · up", "L3–L4 · down"],
    )
    children = _crear_hijos(["cs"], secciones=2)
    batch = batch_job_manager.create(_spec_de(children))
    extraction_service.run_analysis_batch(
        batch_id=batch.batch_id, base=base, children=children
    )
    for roi_indice, req in pedidos.items():
        tejidos = [r for r in req.rois if r.nombre == "TEJIDO"]
        assert len(tejidos) == 1 and tejidos[0].tipo == "pixeles"
        assert tejidos[0].origen == "lineas_segmentacion"
        assert tejidos[0].mask_ref == "mask_20260101_000000_abc123"
        assert tejidos[0].pixels[0][0] == 30 + roi_indice * 5   # SU grupo
        assert {r.nombre for r in req.rois} == {"TEJIDO", "RUIDO"}


def test_lineas_pixeles_fuera_de_bounds_422(recons_sinteticas, cli):
    """Un píxel fuera de la imagen: 422 nombrando la sección (etiqueta) —
    la envolvente del set, igual que el modo Mapa T2."""
    client, _ = cli

    def fuera(g):
        return [[30 + (i % 10), 30 + i // 10] for i in range(19)] + [[500, 30]]
    r = client.post("/api/v1/analysis/batch",
                    json=_payload_lineas(n_grupos=2, pixeles_extra=fuera))
    assert r.status_code == 422, r.text
    errores = r.json()["detail"]["errores"]
    assert any("L1–L2 · up" in e and "píxeles" in e for e in errores), errores


def test_lineas_set_vacio_422(recons_sinteticas, cli):
    client, _ = cli

    def vacios(g):
        return []
    r = client.post("/api/v1/analysis/batch",
                    json=_payload_lineas(n_grupos=1, pixeles_extra=vacios))
    assert r.status_code == 422, r.text
    assert any("set vacío" in e for e in r.json()["detail"]["errores"])


def test_roipixelset_trazabilidad_opcional_compat():
    """Los campos nuevos son OPCIONALES: el modo Mapa T2 y los análisis
    históricos siguen parseando igual (round-trip del dump)."""
    viejo = {"tipo": "pixeles", "nombre": "TEJIDO",
             "pixels": [[1, 2]], "percentile": 5.0}
    ps = ROIPixelSet(**viejo)
    assert ps.origen is None and ps.mask_ref is None and ps.tramo_ref is None
    dump = ps.model_dump()
    assert dump["origen"] is None
    # y el parseo de vuelta no se rompe (campos nuevos en None)
    assert ROIPixelSet(**dump).pixels == [[1, 2]]


# ── ±1σ de cada T2* en el export (2026-09-20) ─────────────────────────────────

def test_fila_metricas_lleva_t2_std():
    """Las columnas T2* ± replican el matching por patrón de los T2 y exponen
    el valor absoluto en ms; el bloque va al FINAL (no desplaza hojas armadas)
    y sin plot_data nada revienta."""
    import json as _json
    from app.services.history_export import fila_metricas
    plot = {"metrics": [
        {"name": "3-Comp+SENSE LSQ — Short", "t2_us": 320.0, "t2_std_us": 55.0,
         "fraccion_pct": 20.0, "amplitud": 0.4},
        {"name": "3-Comp+SENSE LSQ — Long", "t2_us": 4000.0, "t2_std_us": 0.0,
         "fraccion_pct": 80.0, "amplitud": 0.6},
        {"name": "3-Comp+SENSE LSQ — BM", "t2_us": 40000.0, "fraccion_pct": 15.0},
        {"name": "3-Comp+SENSE MLE — Short", "t2_us": 300.0, "t2_std_us": 24000.0},
        {"name": "3-Comp+SENSE MLE — Long", "t2_us": 3800.0},
        {"name": "3-Comp+SENSE MLE — BM", "t2_us": 39000.0, "t2_std_us": 3.0},
        {"name": "Marrow Prior", "t2_us": 45000.0, "t2_std_us": 2100.0},
    ]}
    fila = fila_metricas(_json.dumps(plot))
    assert fila["T2* ± LSQ Short (ms)"] == 0.055
    assert fila["T2* ± LSQ Long (ms)"] == 0.0      # std 0 persistida → 0
    assert fila["T2* ± LSQ BM (ms)"] is None        # métrica sin t2_std_us
    assert fila["T2* ± MLE Short (ms)"] == 24.0     # T2 0.3 ms con ± 24 → ruido, a la vista
    assert fila["T2* ± MLE Long (ms)"] is None
    assert fila["T2* ± MLE BM (ms)"] == 0.003
    assert fila["T2* ± Marrow (ms)"] == 2.1
    # bloque después de las porosidades: columnas nuevas al final
    claves = list(fila.keys())
    assert claves.index("Porosidad % MLE (S/(S+L))") < claves.index("T2* ± LSQ Short (ms)")
    # análisis previo a la feature: columnas vacías, sin excepción
    assert fila_metricas(None)["T2* ± LSQ Short (ms)"] is None


def test_continuous_bands(recons_sinteticas, cli, monkeypatch):
    client, _ = cli
    chunks = []
    def capture(children, total_children, **kwargs):
        chunks.append((list(children),total_children))
    monkeypatch.setattr("app.api.routes.analysis.run_analysis_batch", capture)
    path = "/api/v1/analysis/bands/preview"
    box = dict(nombre="TEJIDO",tipo="libre",points=[[10,10],[12,10],[12,12],[10,12]])
    params = dict(width=64,height=64,start=[10,10],end=[12,10],angle=0,count=2,rois=[box])
    result = client.post(path,json=params).json()
    assert result["total"]==9
    assert [g["n_px"] for g in result["grupos"]]==[3,6]
    assert client.post(path,json=dict(params,rois=[box,box])).status_code==422
    other = dict(box,points=[[20,10],[22,10],[22,12],[20,12]])
    assert client.post(path,json=dict(params,rois=[box,other])).status_code==422
    assert client.post(path,json=dict(params,angle=90)).status_code==422
    circle = dict(tipo="circulo",nombre="TEJIDO",cx=11,cy=26,r=1)
    assert client.post(path,json=dict(params,rois=[circle])).json()["total"]==5
    rotated = client.post(path,json=dict(params,angle=45,end=[12,12],rois=[box])).json()
    assert rotated["total"]==9
    rectangle = dict(box, points=[[10,10],[32,10],[32,12],[10,12]])
    data = client.post(path,json=dict(params,count=26,end=[35,10],rois=[dict(rectangle,points=[[10,10],[35,10],[35,12],[10,12]])])).json()
    assert data["total"]==78 and len(data["grupos"])==26
    payload = _payload(["cs"], rois=_rois_clasicas()[1:])
    payload["rois_tejido"] = [dict(tipo="pixeles",nombre="TEJIDO",origen="franjas_t2",pixels=g["pixels"])
                              for g in data["grupos"]]
    r = client.post("/api/v1/analysis/batch",json=payload)
    assert r.status_code==202,r.text
    assert [len(keys) for keys,total in chunks]==[20,6]
    assert [i for keys,total in chunks for a,i in keys]==list(range(26))
    assert all(total==26 for keys,total in chunks)
    payload["rois_tejido"].append(payload["rois_tejido"][0])
    assert client.post("/api/v1/analysis/batch",json=payload).status_code==422


def test_cortical_depth(cli, monkeypatch, tmp_path):
    import numpy as np
    from app.services import sector_maps
    from app.services.depth import layers
    from app.schemas.analysis import AnalysisBatchRequest
    import json
    import pytest
    client, _ = cli
    y,x=np.indices((64,64))
    m=(x-34)**2+(y-32)**2<=8**2
    c=((x-32)**2+(y-32)**2<=18**2)&~m
    for label,mask in [('cortical',c),('marrow',m)]:
        np.save(tmp_path/f'mask_{label}.npy',mask)
    payload=_payload(['cs'],rois=_rois_clasicas()[1:])
    info=dict(date=payload['date'],folder=payload['folder'],algorithm='cs',id='seg_test')
    monkeypatch.setattr(sector_maps,'sources',lambda: [(tmp_path,None,info)])
    path='/api/v1/analysis/depth/preview'
    params=dict(**info,width=64,height=64,count=3)
    for bad in [dict(count=0),dict(count=21),dict(width=63),dict(algorithm='m2'),dict(id='seg_other')]:
        assert client.post(path,json={**params,**bad}).status_code==422
    groups=client.post(path,json=params).json()['sectors']
    assert [50,32] in groups[0] and [43,32] in groups[-1]
    for count in [1,3,7,20]:
        points=np.concatenate(layers(c,m,count))
        assert len(points)==c.sum()
        assert set(map(tuple,points))==set(zip(*np.nonzero(c)[::-1]))
    broken=c.copy()
    broken[32,42:]=False
    with pytest.raises(ValueError):
        layers(broken,m,3)
    payload.update(usar_alineadas=True,rois_tejido=[
        dict(tipo='pixeles',nombre='TEJIDO',origen='capas_t2',mask_ref=info['id'],pixels=g,
             tramo_ref=json.dumps(dict(method='edt_v1',layer=i+1,count=3))) for i,g in enumerate(groups)])
    AnalysisBatchRequest(**payload)
    payload['rois_tejido'][0]['pixels'].pop()
    with pytest.raises(ValueError):
        AnalysisBatchRequest(**payload)
