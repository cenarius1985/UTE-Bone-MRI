"""
Tests de M9 — recálculo de análisis desde las series extraídas
(runbook automatizacion-analisis-t2.md §12).

Corren sin servidor ni Parse: lo que se prueba es la reconstrucción del
DataFrame, la copia de identidad del doc nuevo y el etiquetado canónico del
recálculo en modo libre. La persistencia queda para el smoke (M9-e).
"""

import sys
import traceback
from pathlib import Path

_CORE = Path(__file__).resolve().parents[2]
if str(_CORE) not in sys.path:
    sys.path.insert(0, str(_CORE))

import numpy as np

from app.services.recalc_service import (
    CAMPOS_IDENTIDAD,
    df_desde_doc,
    recalcular_analisis,
    validar_priors,
)


def _doc_sintetico(**extra):
    """Doc tipo AnalisisT2Star con la serie del caso real del 25-08: 13,5 %
    rápido (1,65 ms) + 86,5 % lento (15,3 ms), sin médula apreciable."""
    te = [30.0, 30.0, 60.0, 60.0, 100.0, 100.0, 200.0, 200.0, 500.0, 500.0,
          1000.0, 1000.0, 2500.0, 2500.0, 4000.0, 4000.0, 8000.0, 8000.0,
          12200.0, 12200.0, 20000.0, 20000.0]
    te = np.array(te)
    m = 0.135 * np.exp(-te / 1648.0) + 0.865 * np.exp(-te / 15334.0)
    doc = {
        "analysis_id": "t2_20260825_004641_88dba2",
        "objectId": "AmCPwdTHzW",
        "paciente_id": "004641_TIBIA-20260825",
        "fecha_reconstruccion": "2026-08-25",
        "carpeta_reconstruccion": "004641_TIBIA-20260825",
        "algoritmo": "sense",
        "tipo_tejido": "cortical",
        "usar_alineadas": True,
        "usar_mle_rician": True,
        "etiqueta_roi": "ROI 1",
        "roi_indice": 0,
        "sitio_anatomico": "tibia",
        "sitio_anatomico_origen": "analisis",
        "plot_url": "/results/preview_viejo.jpg",
        "datos_te_us": [float(v) for v in te],
        "datos_promedio_tejido": [float(v) for v in m],
        "datos_std_ruido": [1e-5] * len(te),
        "priors_usados": {"modo_bandas_t2": "contiguas"},
    }
    doc.update(extra)
    return doc


def test_df_desde_doc_reconstruye_columnas():
    df = df_desde_doc(_doc_sintetico())
    assert list(df.columns) == ["TE", "Promedio", "Desviación Estándar", "STD Ruido", "SNR"]
    # SNR por eco (dB) = 20·log10(Promedio/STD Ruido): mismo fallback del banco
    import math
    assert abs(df["SNR"].iloc[0] - 20.0 * math.log10(df["Promedio"].iloc[0] / df["STD Ruido"].iloc[0])) < 1e-6
    assert len(df) == 22
    # La desviación va a cero: lectura vestigial del pipeline, no alimenta nada
    assert (df["Desviación Estándar"] == 0.0).all()
    # Con ruido y médula, las columnas entran
    doc = _doc_sintetico(datos_promedio_ruido=[1.2e-5] * 22,
                         datos_promedio_medula=[2e-4] * 22)
    df2 = df_desde_doc(doc)
    assert "Promedio Ruido" in df2.columns and "Promedio Medula" in df2.columns


def test_df_desde_doc_rechaza_incompleto():
    doc = _doc_sintetico()
    del doc["datos_promedio_tejido"]
    try:
        df_desde_doc(doc)
        raise AssertionError("sin series debía rechazar")
    except ValueError:
        pass
    doc2 = _doc_sintetico(datos_te_us=[1.0, 2.0])   # longitudes distintas
    try:
        df_desde_doc(doc2)
        raise AssertionError("series inconsistentes debía rechazar")
    except ValueError:
        pass


def test_validar_priors_rechaza_roto():
    assert validar_priors({"modo_bandas_t2": "libre"})["modo_bandas_t2"] == "libre"
    try:
        validar_priors({"modo_bandas_t2": "anarquico"})
        raise AssertionError("modo inválido debía rechazar")
    except ValueError:
        pass


def test_recalculo_copia_identidad_y_vincula():
    doc = _doc_sintetico()
    nuevo, aviso = recalcular_analisis(doc, priors={"modo_bandas_t2": "libre"},
                                       batch_id="recalc_test", batch_total=3)
    # Identidad: mismo hueso, misma ROI, misma recon — otra lectura
    for k in ("paciente_id", "carpeta_reconstruccion", "algoritmo",
              "etiqueta_roi", "roi_indice", "sitio_anatomico", "plot_url"):
        assert nuevo[k] == doc[k], f"identidad {k} no copiada"
    assert nuevo["recalculo_de"] == doc["analysis_id"]
    assert nuevo["analysis_id"] != doc["analysis_id"]
    assert nuevo["analysis_id"].startswith("t2r_")
    assert nuevo["batch_id"] == "recalc_test" and nuevo["batch_total"] == 3
    # Salidas presentes y priors propios registrados
    assert nuevo["priors_usados"]["modo_bandas_t2"] == "libre"
    assert nuevo["t2_bw_us"] is not None and nuevo["plot_data_json"]
    # sense → N=1 por física: sin aviso de ruido
    assert aviso is None


def test_recalculo_libre_sale_canonico():
    """La señal del caso desordenado del 25-08: el recálculo en libre tiene
    que entregar el rápido en Short y el lento en Long (P7-bis)."""
    nuevo, _ = recalcular_analisis(_doc_sintetico(),
                                   priors={"modo_bandas_t2": "libre"})
    assert nuevo["t2_bw_us"] < nuevo["t2_pw_us"], "aguas desordenadas"
    assert 1000.0 <= nuevo["t2_bw_us"] <= 2300.0, (
        f"Short debía ser el rápido (~1,65 ms), salió {nuevo['t2_bw_us']/1000:.2f}"
    )
    assert 13_000.0 <= nuevo["t2_pw_us"] <= 18_000.0, (
        f"Long debía ser el lento (~15,3 ms), salió {nuevo['t2_pw_us']/1000:.2f}"
    )
    fbw, fpw = nuevo["fraccion_bw"], nuevo["fraccion_pw"]
    assert fbw is not None and 8.0 <= fbw <= 20.0, f"fracción BW {fbw}"
    assert fpw is not None and 80.0 <= fpw <= 92.0, f"fracción PW {fpw}"


def test_aviso_ruido_solo_rss_sin_fondo():
    # rss SIN media del fondo persistida → aviso (chi-N → Rician N=1)
    _, aviso = recalcular_analisis(_doc_sintetico(algoritmo="rss"),
                                   priors={"modo_bandas_t2": "contiguas",
                                           "origen_t2_bm": "fijo"})
    assert aviso is not None and "Rician" in aviso
    # rss CON media del fondo (docs post-M9-a) → sin aviso
    doc = _doc_sintetico(algoritmo="rss", datos_promedio_ruido=[1.2e-5] * 22)
    _, aviso2 = recalcular_analisis(doc, priors={"origen_t2_bm": "fijo"})
    assert aviso2 is None
    # cs/sense → N=1 por física, nunca aviso
    _, aviso3 = recalcular_analisis(_doc_sintetico(algoritmo="cs"),
                                    priors={"origen_t2_bm": "fijo"})
    assert aviso3 is None


if __name__ == "__main__":
    pruebas = [(k, v) for k, v in sorted(globals().items())
               if k.startswith("test_") and callable(v)]
    fallos = 0
    for nombre, fn in pruebas:
        try:
            fn()
            print(f"PASS  {nombre}")
        except Exception:
            fallos += 1
            print(f"FAIL  {nombre}")
            traceback.print_exc()
    print(f"\n{len(pruebas) - fallos}/{len(pruebas)} pasan")
    sys.exit(1 if fallos else 0)
