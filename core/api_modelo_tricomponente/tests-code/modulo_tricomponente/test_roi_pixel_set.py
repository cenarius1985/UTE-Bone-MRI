"""
Tests de la feature "selección por decaimiento rápido" — Etapa 5.

Valida la cadena de inyección del modo "píxeles dispersos" para TEJIDO en el
análisis tri-componente, SIN necesitar el pipeline HTTP completo:

- El schema discrimina `tipo="pixeles"` → ROIPixelSet.
- `_parse_rois` extrae `pixeles_tejido` y fuerza el modo.
- `ExtractorROI.crear_mascara_pixeles` produce la máscara correcta y
  `extraer_estadisticas_roi` promedia SÓLO esos píxeles (el punto que hace que
  el ajuste tri-componente corra sobre la selección sin tocar el algoritmo).
"""

import sys
from pathlib import Path

import numpy as np


_CORE = Path(__file__).resolve().parents[2]
_SRC = _CORE / "src"
for p in (str(_CORE), str(_SRC)):
    if p not in sys.path:
        sys.path.insert(0, p)


# ── Schema ────────────────────────────────────────────────────────────────────


def test_analysis_request_discriminates_pixeles():
    from app.schemas.analysis import AnalysisRequest
    from app.schemas.roi import ROIPixelSet

    req = AnalysisRequest.model_validate({
        "date": "2026-05-18",
        "folder": "160000_Paciente-999",
        "algorithm": "cs",
        "image_type": "magnitude",
        "tipo_tejido": "cortical",
        "rois": [
            {"tipo": "pixeles", "nombre": "TEJIDO",
             "pixels": [[1, 1], [2, 2]], "percentile": 20},
            {"tipo": "circulo", "nombre": "MEDULA", "cx": 8, "cy": 8, "r": 2},
            {"tipo": "circulo", "nombre": "RUIDO", "cx": 5, "cy": 5, "r": 2},
        ],
    })
    tejido = next(r for r in req.rois if r.nombre == "TEJIDO")
    assert isinstance(tejido, ROIPixelSet)
    assert tejido.tipo == "pixeles"
    assert tejido.pixels == [[1, 1], [2, 2]]
    assert tejido.percentile == 20


# ── _parse_rois ───────────────────────────────────────────────────────────────


def test_parse_rois_extracts_pixeles_tejido():
    from app.schemas.roi import ROICircle, ROIPixelSet
    from app.services.extraction_service import _parse_rois

    rois = [
        ROIPixelSet(pixels=[[3, 4], [5, 6]]),
        ROICircle(nombre="RUIDO", cx=5, cy=5, r=2),
        ROICircle(nombre="MEDULA", cx=8, cy=8, r=3),
    ]
    result = _parse_rois(rois)
    pixeles_tejido = result[-1]           # último elemento de la tupla
    assert pixeles_tejido == [(3, 4), (5, 6)]

    # Sin ROIPixelSet → pixeles_tejido None (modo clásico intacto)
    rois_clasico = [
        ROICircle(nombre="TEJIDO", cx=4, cy=4, r=2),
        ROICircle(nombre="RUIDO", cx=5, cy=5, r=2),
    ]
    assert _parse_rois(rois_clasico)[-1] is None


# ── ExtractorROI.crear_mascara_pixeles + media ────────────────────────────────


def test_crear_mascara_pixeles_and_mean(tmp_path):
    from extraerRoi import ConfiguracionROI, ExtractorROI

    ext = ExtractorROI(str(tmp_path), ConfiguracionROI())

    shape = (8, 8)
    pixeles = [(1, 2), (3, 4), (100, 100)]  # el último cae fuera → ignorado
    mask = ext.crear_mascara_pixeles(shape, pixeles)

    assert mask.dtype == bool
    assert mask.shape == (8, 8)
    assert mask.sum() == 2
    assert mask[2, 1] and mask[4, 3]        # (x=1,y=2) y (x=3,y=4)

    # La media se calcula SÓLO sobre los píxeles seleccionados
    img = np.zeros((8, 8), dtype=np.uint16)
    img[2, 1] = 100
    img[4, 3] = 300
    stats = ext.extraer_estadisticas_roi(img, mask)
    assert stats["num_pixeles"] == 2
    assert stats["promedio"] == 200.0       # (100 + 300) / 2


def test_configuracion_roi_has_pixeles_tejido_field():
    from extraerRoi import ConfiguracionROI

    cfg = ConfiguracionROI(pixeles_tejido=[(1, 1)])
    assert cfg.pixeles_tejido == [(1, 1)]
    # default no rompe el modo clásico
    assert ConfiguracionROI().pixeles_tejido is None


# ── Regresión (bug encontrado en verificación E2E, Etapa 8) ───────────────────
# parse_service accedía a roi.cx sobre un ROIPixelSet → AttributeError. El
# ROIPixelSet no tiene geometría; debe resolverse por centroide + trazabilidad.


def test_parse_service_handles_pixel_set():
    from app.schemas.roi import ROIPixelSet
    from app.services.parse_service import _roi_cx_cy_r, _roi_to_dict

    roi = ROIPixelSet(
        pixels=[[10, 20], [12, 22], [14, 24]],
        percentile=20,
        threshold_t2_us=500.0,
        source_pixel_analysis_id="px_20260710_000000_abcdef",
    )

    cx, cy, r = _roi_cx_cy_r(roi)          # antes: AttributeError 'cx'
    assert cx == 12 and cy == 22 and r >= 5

    d = _roi_to_dict(roi)
    assert d["tipo"] == "pixeles"
    assert d["n_pixeles"] == 3
    assert d["percentile"] == 20
    assert d["threshold_t2_us"] == 500.0
    assert d["source_pixel_analysis_id"] == "px_20260710_000000_abcdef"
    assert d["cx"] == 12 and d["cy"] == 22   # círculo equivalente para compat


# ── Excel de post-proceso (Etapa 9) ───────────────────────────────────────────


def test_excel_resultados_has_derived_and_selection_columns():
    """La hoja ResultadosT2 debe incluir fraccion_agua/grasa + trazabilidad."""
    import pandas as pd
    from app.api.routes.roi_data import _build_single_analysis_workbook

    doc = {
        "fraccion_bw": 50.0, "fraccion_pw": 50.0, "fraccion_bm": 99.9,
        "modo_tejido": "pixeles", "seleccion_percentil": 20,
        "seleccion_umbral_t2_us": 27097.1, "seleccion_n_pixeles": 1350,
        "seleccion_source_id": "px_test",
        "roi_tejido": {"tipo": "pixeles"},
    }
    buf = _build_single_analysis_workbook("t2_x", [], doc)
    df = pd.read_excel(buf, sheet_name="ResultadosT2")
    d = dict(zip(df["campo"], df["valor"]))

    assert abs(d["fraccion_agua (bw+pw)"] - 100.0) < 1e-6   # bw + pw
    assert abs(d["fraccion_grasa (bm)"] - 99.9) < 1e-6
    assert d["modo_tejido"] == "pixeles"
    assert d["seleccion_percentil"] == 20
    assert d["seleccion_n_pixeles"] == 1350
    assert d["seleccion_source_id"] == "px_test"


def test_excel_derived_falls_back_for_classic_roi():
    """Para ROI clásica (sin selección) fraccion_agua se calcula y modo cae al roi_tejido."""
    import pandas as pd
    from app.api.routes.roi_data import _build_single_analysis_workbook

    doc = {
        "fraccion_bw": 30.0, "fraccion_pw": 20.0, "fraccion_bm": 73.0,
        "roi_tejido": {"tipo": "circulo"},   # sin campos top-level de selección
    }
    df = pd.read_excel(_build_single_analysis_workbook("t2_y", [], doc), sheet_name="ResultadosT2")
    d = dict(zip(df["campo"], df["valor"]))
    assert abs(d["fraccion_agua (bw+pw)"] - 50.0) < 1e-6
    assert d["modo_tejido"] == "circulo"
    assert pd.isna(d["seleccion_percentil"])   # no aplica en modo clásico
