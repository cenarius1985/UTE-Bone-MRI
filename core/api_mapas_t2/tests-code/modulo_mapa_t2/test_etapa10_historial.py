"""
Tests de Etapa 10 — Persistencia Parse + historial + DELETE en cascada.

En el entorno de dev local Parse Server NO está configurado (PARSE_APP_ID
vacío), por lo que:
  - Las funciones de persistencia son no-op silenciosos (devuelven None)
  - Los endpoints de historial devuelven listas vacías sin error
  - Los DELETE igual borran disco y memoria del job manager

También verificamos el comportamiento con Parse SIMULADO via monkeypatch.
"""

import sys
import time
from pathlib import Path
from unittest.mock import patch

import pytest


CORE = Path(__file__).resolve().parents[2]
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))


SEG_EXT = [(2, 2), (14, 2), (14, 14), (2, 14)]
SEG_INT = [(7, 7), (9, 7), (9, 9), (7, 9)]


# ── Sin Parse configurado — comportamiento no-op ────────────────────────────


def test_parse_service_is_not_configured_in_test_env():
    """En el entorno de tests no hay PARSE_APP_ID — todas las ops son no-op."""
    from app.services import parse_service
    # Sin Parse, las funciones devuelven None / lista vacía
    assert parse_service._is_configured() is False
    assert parse_service.list_history() == []
    assert parse_service.delete_t2_map_doc("t2_20260518_000000_aaaaaa") == 0


def test_history_endpoint_returns_empty_when_parse_not_configured(client):
    r = client.get("/api/v1/history")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 0
    assert body["items"] == []


def test_history_facets_returns_empty_when_parse_not_configured(client):
    r = client.get("/api/v1/history/facets")
    assert r.status_code == 200
    assert r.json()["total"] == 0


def test_history_facets_is_resolved_as_static_route(client):
    """`/history/facets` no debe ser capturado por `/history/{object_id}`."""
    # Si la ruta dinámica capturara, recibiríamos un 404 (objectId 'facets')
    # En su lugar debe responder 200 con HistoryFacetsResponse (total=0).
    r = client.get("/api/v1/history/facets")
    assert r.status_code == 200
    assert "items" in r.json()


def test_history_item_404_when_parse_not_configured(client):
    """GET /history/{objectId}?kind=t2_map devuelve 404 (no hay Parse)."""
    r = client.get("/api/v1/history/abc123?kind=t2_map")
    assert r.status_code == 404


def test_history_item_requires_kind_param(client):
    """`kind` es required como query param."""
    r = client.get("/api/v1/history/abc123")
    assert r.status_code == 422


# ── DELETE en cascada (sin Parse — sólo disco) ──────────────────────────────


def test_delete_t2_map_borra_disco_y_memoria(client, shared_mapas_t2_dir, find_job_dir):
    """Crear seg + T2, luego DELETE del T2 → carpeta debe desaparecer."""
    # Crear segmentación
    r_seg = client.post(
        "/api/v1/segmentation/cortical",
        json={
            "date": "2026-05-18",
            "folder": "160000_Paciente-999",
            "algorithm": "cs",
            "image_type": "magnitude",
            "reference_te_us": 50,
            "polygon_external": SEG_EXT,
            "polygon_internal": SEG_INT,
        },
    )
    seg_id = r_seg.json()["segmentation_id"]

    # Lanzar T2
    r_t2 = client.post(
        "/api/v1/t2-map/no-separation",
        json={
            "date": "2026-05-18",
            "folder": "160000_Paciente-999",
            "algorithm": "cs",
            "image_type": "magnitude",
            "segmentation_id": seg_id,
            "modelo": "mono",
            "threshold_snr": 3.0,
        },
    )
    t2_id = r_t2.json()["job_id"]
    # Esperar COMPLETED
    deadline = time.time() + 30
    while time.time() < deadline:
        if client.get(f"/api/v1/t2-map/{t2_id}").json()["status"] == "COMPLETED":
            break
        time.sleep(0.1)

    t2_dir = find_job_dir(t2_id)
    assert t2_dir.exists()

    # DELETE
    r_del = client.delete(f"/api/v1/t2-map/{t2_id}")
    assert r_del.status_code == 200
    body = r_del.json()
    assert body["disk_deleted"] is True
    assert body["job_removed_from_memory"] is True
    assert not t2_dir.exists()

    # Segundo DELETE → 404
    r_del2 = client.delete(f"/api/v1/t2-map/{t2_id}")
    assert r_del2.status_code == 404


def test_delete_t2_map_rejects_invalid_id(client):
    r = client.delete("/api/v1/t2-map/not_a_valid_id")
    assert r.status_code == 400


def test_delete_segmentation_borra_disco(client, shared_mapas_t2_dir, find_job_dir):
    # Crear seg sólo (sin jobs derivados)
    r_seg = client.post(
        "/api/v1/segmentation/cortical",
        json={
            "date": "2026-05-18",
            "folder": "150000_Paciente-888",
            "algorithm": "cs",
            "image_type": "magnitude",
            "reference_te_us": 500,        # TE distinto al usado en otros tests
            "polygon_external": [(4, 4), (28, 4), (28, 28), (4, 28)],
            "polygon_internal": [(12, 12), (20, 12), (20, 20), (12, 20)],
        },
    )
    seg_id = r_seg.json()["segmentation_id"]
    seg_dir = find_job_dir(seg_id)
    assert seg_dir.exists()

    r_del = client.delete(f"/api/v1/segmentation/{seg_id}")
    assert r_del.status_code == 200
    assert not seg_dir.exists()
    # parse_deleted=0 porque Parse no está configurado
    assert r_del.json().get("parse_deleted", 0) == 0


def test_delete_wf_separation_borra_disco_sin_parse(client, shared_mapas_t2_dir, build_job_path_fn):
    """
    Como hmrGC no está disponible localmente, simulamos un wf_id manualmente
    (mismo patrón que test_etapa7) y luego ejecutamos DELETE.
    """
    import json

    wf_id = "wf_20260518_999000_de0001"
    wf_dir = build_job_path_fn(wf_id, "2026-05-18", "160000_Paciente-999")
    wf_dir.mkdir(parents=True, exist_ok=True)
    (wf_dir / "metadata.json").write_text(
        json.dumps({
            "job_id": wf_id, "tipo": "wf_separation",
            "input": {"date": "2026-05-18", "folder": "160000_Paciente-999",
                      "algoritmo": "cs", "image_type": "magnitude"},
        }), encoding="utf-8",
    )

    r = client.delete(f"/api/v1/wf-separation/{wf_id}")
    assert r.status_code == 200
    body = r.json()
    assert body["disk_deleted"] is True
    assert not wf_dir.exists()


def test_delete_wf_rejects_invalid_id(client):
    r = client.delete("/api/v1/wf-separation/not_valid")
    assert r.status_code == 400


# ── Persistencia con Parse SIMULADO via monkeypatch ─────────────────────────


def test_persistence_save_segmentation_called_when_parse_mocked(client):
    """
    Mockear `parse_service._is_configured` para que devuelva True y verificar
    que la cadena de persistencia se invoca.
    """
    from app.services import parse_service

    captured = {}

    def fake_post(class_name, doc):
        captured["class"] = class_name
        captured["doc"]   = doc
        return "MOCK_OID_123"

    with patch.object(parse_service, "_is_configured", return_value=True), \
         patch.object(parse_service, "_post", side_effect=fake_post):
        r = client.post(
            "/api/v1/segmentation/cortical",
            json={
                "date": "2026-05-18",
                "folder": "160000_Paciente-999",
                "algorithm": "cs",
                "image_type": "magnitude",
                "reference_te_us": 1000,
                "polygon_external": SEG_EXT,
                "polygon_internal": SEG_INT,
            },
        )
        assert r.status_code == 201
        body = r.json()
        # parse_object_id debe haberse capturado
        assert body["parse_object_id"] == "MOCK_OID_123"
        # Verificación de que se llamó al colección correcta
        assert captured["class"] == "SegmentacionCortical"
        assert "polygon_external" in captured["doc"]
        assert captured["doc"]["paciente_id"] == "999"


def test_history_endpoint_with_mocked_parse_returns_items(client, build_job_path_fn):
    """
    Con Parse simulado, /history devuelve los docs combinados.

    Nota: tras el filtro de huérfanos (un doc Parse sin carpeta en disco se
    descarta), los tests con mocks DEBEN crear carpetas placeholder para que
    los docs no sean filtrados.
    """
    from app.services import parse_service

    # Crear carpetas placeholder en disco para los 3 jobs mockeados
    DATE = "2026-05-18"
    FOLDER = "160000_Paciente-999"
    for jid in ("seg_20260518_120000_aaaaaa",
                "t2_20260518_130000_bbbbbb",
                "t2w_20260518_140000_cccccc"):
        d = build_job_path_fn(jid, DATE, FOLDER)
        d.mkdir(parents=True, exist_ok=True)

    fake_docs = {
        "SegmentacionCortical": [
            {"objectId": "S1", "segmentation_id": "seg_20260518_120000_aaaaaa",
             "paciente_id": "999", "fecha_reconstruccion": DATE,
             "carpeta_reconstruccion": FOLDER,
             "createdAt": "2026-05-18T12:00:00Z"},
        ],
        "MapasT2": [
            {"objectId": "T1", "t2_map_id": "t2_20260518_130000_bbbbbb",
             "paciente_id": "999", "fecha_reconstruccion": DATE,
             "carpeta_reconstruccion": FOLDER,
             "createdAt": "2026-05-18T13:00:00Z", "modo": "no_separation"},
            {"objectId": "T2", "t2_map_id": "t2w_20260518_140000_cccccc",
             "paciente_id": "999", "fecha_reconstruccion": DATE,
             "carpeta_reconstruccion": FOLDER,
             "createdAt": "2026-05-18T14:00:00Z", "serie": "water"},
        ],
        "SeparacionAguaGrasa": [],
    }

    def fake_query(class_name, where=None, limit=100, order="-createdAt"):
        return fake_docs.get(class_name, [])

    with patch.object(parse_service, "_is_configured", return_value=True), \
         patch.object(parse_service, "_query", side_effect=fake_query):
        r = client.get("/api/v1/history")
        assert r.status_code == 200
        body = r.json()
        assert body["total"] == 3
        kinds_in_order = [it["kind"] for it in body["items"]]
        assert kinds_in_order == ["t2_map", "t2_map", "segmentation"]


def test_history_facets_filters_by_date_range_with_mock(client, build_job_path_fn):
    from app.services import parse_service

    # Crear carpetas placeholder válidas (el filtro de huérfanos las requiere)
    seg_a_id = "seg_20260510_120000_aaaaaa"
    seg_b_id = "seg_20260520_120000_bbbbbb"
    build_job_path_fn(seg_a_id, "2026-05-10", "folder_a").mkdir(parents=True, exist_ok=True)
    build_job_path_fn(seg_b_id, "2026-05-20", "folder_b").mkdir(parents=True, exist_ok=True)

    fake_docs = {
        "SegmentacionCortical": [
            {"objectId": "S1", "segmentation_id": seg_a_id,
             "paciente_id": "001", "fecha_reconstruccion": "2026-05-10",
             "carpeta_reconstruccion": "folder_a",
             "createdAt": "2026-05-10T12:00:00Z"},
            {"objectId": "S2", "segmentation_id": seg_b_id,
             "paciente_id": "002", "fecha_reconstruccion": "2026-05-20",
             "carpeta_reconstruccion": "folder_b",
             "createdAt": "2026-05-20T12:00:00Z"},
        ],
        "MapasT2": [],
        "SeparacionAguaGrasa": [],
    }
    with patch.object(parse_service, "_is_configured", return_value=True), \
         patch.object(parse_service, "_query",
                      side_effect=lambda c, where=None, limit=100, order="-createdAt": fake_docs.get(c, [])):
        # Filtrar desde 2026-05-15 → sólo seg_b
        r = client.get("/api/v1/history/facets?fecha_desde=2026-05-15")
        assert r.status_code == 200
        body = r.json()
        assert body["total"] == 1
        assert body["items"][0]["job_id"] == seg_b_id


def test_history_item_get_by_object_id_with_mock(client):
    from app.services import parse_service

    fake_doc = {
        "objectId": "OBJ123",
        "t2_map_id": "t2_20260518_120000_aaaaaa",
        "paciente_id": "999",
        "modo": "no_separation",
        "createdAt": "2026-05-18T12:00:00Z",
    }
    with patch.object(parse_service, "_is_configured", return_value=True), \
         patch.object(parse_service, "_get_by_id", return_value=fake_doc):
        r = client.get("/api/v1/history/OBJ123?kind=t2_map")
        assert r.status_code == 200
        body = r.json()
        assert body["object_id"] == "OBJ123"
        assert body["job_id"] == "t2_20260518_120000_aaaaaa"
        assert body["kind"] == "t2_map"
