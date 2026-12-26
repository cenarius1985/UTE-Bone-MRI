# -*- coding: utf-8 -*-
"""
Excel masivo v2 (PRD 14): correcciones y columnas AICc.

QUÉ SE DEFIENDE AQUÍ
--------------------
1. **Que el RMSE vuelva a decir algo.** El crudo vive en la escala de señal
   (~1e-5) y round(...,4) lo llevaba a 0 en TODAS las filas: una columna
   que parece dato y es un cero constante. Ahora es relativo al primer
   eco (adimensional, comparable entre análisis).
2. **Que no haya columnas duplicadas.** «T2 agua medula (ms)» existía DOS
   veces (doc de Parse y métricas del bi-comp) con nombres casi iguales y
   el mismo valor — dos columnas que hay que descubrir que son lo mismo.
3. **Que el veredicto AICc llegue COMPLETO.** «Modelo recomendado» sin
   ΔAICc ni los números del 2-comp es un veredicto sin fuerza y sin
   números; la poda y las banderas de calidad son la diferencia entre
   leer la fila y adivinarla.
4. **Que el Diccionario cubra el 100 % de las columnas** (había dos de la
   P7 sin entrada).

Uso:
    pytest tests-code/modulo_tricomponente/test_excel_masivo_v2.py -v
"""
import os
import sys

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
_RAIZ = os.path.abspath(os.path.join(_AQUI, "..", ".."))
if _RAIZ not in sys.path:
    sys.path.insert(0, _RAIZ)

from app.services.history_export import (                     # noqa: E402
    _DICCIONARIO,
    _fila_analisis,
    fila_metricas,
)


# ── 5. Rango de fechas invertido (limpieza 2026-11-11) ────────────────────────
#
# Visto en producción: desde=2026-11-11&hasta=2026-07-01 caía al 404 «Sin
# análisis en el rango indicado» — un mensaje que dice OTRA cosa (con el
# rango invertido ninguna fecha puede cumplir ambas). Ahora: 422 con la
# causa real, y la validación dispara ANTES de tocar Parse (no necesita
# base de datos para fallar).

def test_excel_rango_invertido_responde_422_claro():
    from fastapi.testclient import TestClient
    from app.main import create_app

    client = TestClient(create_app())
    r = client.get(
        "/api/v1/history/export/excel",
        params={"fecha_desde": "2026-11-11", "fecha_hasta": "2026-07-01"},
    )
    assert r.status_code == 422
    assert "invertido" in r.json()["detail"]


def test_excel_rango_normal_no_dispara_la_validacion():
    from fastapi.testclient import TestClient
    from app.main import create_app

    client = TestClient(create_app())
    # Rango válido: la validación de fechas NO dispara (llegará más lejos
    # y fallará por Parse o por vacío, pero nunca con "invertido").
    r = client.get(
        "/api/v1/history/export/excel",
        params={"fecha_desde": "2026-07-01", "fecha_hasta": "2026-11-11"},
    )
    assert r.status_code != 422 or "invertido" not in str(r.json())


def _doc(**extra):
    """Documento de Parse mínimo con los campos que el PRD 14 añadió."""
    base = {
        "paciente_id": "181956_TIBIA-1",
        "analysis_id": "t2_20261111_195220_51444d",
        "createdAt": "2026-11-11T19:52:20.000Z",
        "carpeta_reconstruccion": "181956_TIBIA-1",
        "tipo_tejido": "cortical",
        "algoritmo": "cs",
        "converged": True,
        "fiable": False,
        "params_en_tope": ["f_pw@max(1)"],
        "modelo_principal": "3-Comp-CS",
        "modelo_recomendado": "2-Comp-CS",
        "rmse": 6.3e-06,
        "r2_ajuste": 0.945,
        # ── PRD 13 ──
        "delta_aicc": 3.8665,
        "t2_w_us": 1567.252,
        "t2_bm_2comp_us": 18914.5,
        "r2_bicomp": 0.9434,
        "pool_podado": ["BM"],
        "serie_monotona": False,
        "t2_bm_congelado": True,
    }
    base.update(extra)
    return base


# ── 1. RMSE relativo ──────────────────────────────────────────────────────────

def test_rmse_relativo_no_es_cero():
    fila = _fila_analisis(_doc(), paciente=None, base_url="",
                          s0_senal=1.0e-3)
    # 6.3e-6 / 1e-3 = 0.0063 — antes era 0.0 redondeado del crudo.
    assert fila["RMSE (rel S/S₀)"] == pytest.approx(0.0063, abs=1e-4)
    assert "RMSE" not in fila  # el header viejo (crudo) ya no existe


def test_rmse_sin_s0_queda_vacio():
    fila = _fila_analisis(_doc(), paciente=None, base_url="", s0_senal=None)
    assert fila["RMSE (rel S/S₀)"] is None


# ── 2. Duplicados fuera ───────────────────────────────────────────────────────

def test_fila_metricas_sin_duplicados_del_doc():
    fila = fila_metricas(None)
    assert "T2* agua medula (ms)" not in fila
    assert "Frac % grasa medula" not in fila
    # El T2 de grasa del bi-comp SÍ se queda (sólo existe ahí).
    assert "T2* Marrow bi-comp (ms)" in fila


def test_agua_medula_aparece_una_vez_en_la_fila_final():
    fila = _fila_analisis(
        _doc(t2_w_medula_us=16000.0, fraccion_grasa_medula=70.0),
        paciente=None, base_url="")
    claves = [k for k in fila if "agua medula" in k.lower()]
    assert claves == ["T2 agua medula (ms)"]
    assert fila["T2 agua medula (ms)"] == pytest.approx(16.0)


# ── 3. Bloque AICc / 2-Comp / trazabilidad ────────────────────────────────────

def test_columnas_nuevas_con_valores():
    fila = _fila_analisis(_doc(), paciente=None, base_url="")
    assert fila["Delta AICc (3-2)"] == pytest.approx(3.87, abs=0.01)
    assert fila["T2* 2-Comp agua (ms)"] == pytest.approx(1.567, abs=0.001)
    assert fila["T2* 2-Comp BM (ms)"] == pytest.approx(18.915, abs=0.001)
    assert fila["R2 2-Comp"] == pytest.approx(0.9434, abs=0.0001)
    assert fila["Pool podado (AICc)"] == "BM"
    assert fila["Serie monotona"] == "No"
    assert fila["T2 BM congelado"] == "Si"
    assert fila["Recalculo de"] == ""


def test_columnas_nuevas_vacias_en_docs_previos():
    previo = _doc()
    for k in ("delta_aicc", "t2_w_us", "t2_bm_2comp_us", "r2_bicomp",
              "pool_podado", "serie_monotona", "t2_bm_congelado"):
        previo.pop(k, None)
    fila = _fila_analisis(previo, paciente=None, base_url="")
    for k in ("Delta AICc (3-2)", "T2* 2-Comp agua (ms)",
              "T2* 2-Comp BM (ms)", "R2 2-Comp"):
        assert fila[k] is None, f"{k} debería ser None en doc previo"
    # Las banderas Si/No usan '' para "no comprobado" (análisis previo).
    assert fila["Serie monotona"] == ""
    assert fila["T2 BM congelado"] == ""
    assert fila["Pool podado (AICc)"] == ""
    # Y la fila no revienta: header completo.
    assert "Recalculo de" in fila


def test_recalculo_tracea_al_original():
    fila = _fila_analisis(
        _doc(analysis_id="t2r_20261111_195109_9d9321",
             recalculo_de="t2_20261017_154011_c5621a"),
        paciente=None, base_url="")
    assert fila["Recalculo de"] == "t2_20261017_154011_c5621a"


# ── 4. Encabezados y Diccionario ──────────────────────────────────────────────

def test_encabezados_corregidos():
    fila = _fila_analisis(_doc(), paciente=None, base_url="")
    assert "Convergió" in fila and "Convergio" not in fila


def test_diccionario_cubre_todas_las_columnas():
    fila = _fila_analisis(_doc(), paciente=None, base_url="", s0_senal=1e-3)
    # El bloque PI clásico sólo existe con señal persistida: se añade a
    # mano para que el chequeo de coverage lo incluya.
    fila["PI clasico TE corto→largo (%)"] = 50.0
    fila["TE corto efectivo (µs)"] = 30.0
    fila["TE largo efectivo (µs)"] = 12200.0
    fila["S TE corto"] = 1e-3
    fila["S TE largo"] = 5e-4
    descritas = {nombre for nombre, _ in _DICCIONARIO}
    sin_descripcion = [k for k in fila if k not in descritas]
    assert not sin_descripcion, f"Columnas sin entrada en Diccionario: {sin_descripcion}"
    # Y las entradas de columnas que ya no existen, fuera.
    vivas = set(fila)
    fantasma = [nombre for nombre, _ in _DICCIONARIO if nombre not in vivas]
    assert not fantasma, f"Entradas de Diccionario sin columna: {fantasma}"
    # Las dos de la P7 que faltaban, ahora están.
    assert "Modo bandas T2" in descritas
    assert "Rango libre T2* (ms)" in descritas
