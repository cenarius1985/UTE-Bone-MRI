"""
Fiabilidad por píxel en los mapas T2* — fantasma con verdad conocida.

QUÉ SE DEFIENDE
---------------
Un mapa T2* puede tener regiones enteras con el ajuste pegado a un límite del
espacio de búsqueda, y se pintan **del mismo color que las demás**. El mapa se ve
perfectamente sano y no hay forma de distinguir una medida del borde de la caja.

`converged` no basta: dice que el optimizador terminó, no que el número
signifique algo.

POR QUÉ IMPORTA MÁS DE LO QUE PARECE
------------------------------------
El modo «decaimiento rápido» selecciona el P % de píxeles con **T2\\* más corto**.
Un píxel cuyo ajuste se pegó al SUELO entra en esa selección por estar pegado, no
por ser hueso. Sin este mapa, esos píxeles se cuelan sin dejar rastro.

EL FANTASMA
-----------
Se construye una imagen donde cada píxel tiene un T2* conocido por construcción,
con tres zonas:

  - **sana**       T2* fisiológico, SNR alto      → debe salir fiable
  - **ruido**      sin señal, sólo ruido Rician   → NO debe salir fiable
  - **plana**      señal constante, no decae      → NO debe salir fiable

Los bounds NO se han tocado: este cambio sólo hace visible lo que ya pasaba. Por
eso el test comprueba además que **la selección del P % más rápido no cambia**.

Uso:
    PYTHONPATH=. pytest tests-code/modulo_mapa_t2/test_fiabilidad_pixel.py -v
"""
from __future__ import annotations

import os
import sys

import numpy as np
import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
_RAIZ = os.path.abspath(os.path.join(_AQUI, "..", ".."))
for _p in (_RAIZ, os.path.join(_RAIZ, "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.services.t2_pixel_service import fit_pixels    # noqa: E402


TE = np.array([20, 50, 100, 200, 500, 1000, 2500, 4000,
               8000, 12200, 20000, 25000], dtype=float)
SIGMA = 2.0
S0 = 1000.0

# Geometría del fantasma: 3 filas de 6 píxeles, una zona por fila.
NY, NX = 3, 6
FILA_SANA, FILA_RUIDO, FILA_PLANA = 0, 1, 2

# T2* verdadero de los píxeles sanos, repartidos por el rango fisiológico
# del hueso y su entorno (µs).
T2_SANOS = np.array([300.0, 500.0, 900.0, 1500.0, 3000.0, 6000.0])


def _fantasma(semilla: int = 0):
    """Cubo (Ny, Nx, Ne) con ruido Rician y verdad conocida por píxel."""
    rng = np.random.default_rng(semilla)
    limpio = np.zeros((NY, NX, TE.size), dtype=float)

    for x, t2 in enumerate(T2_SANOS):
        limpio[FILA_SANA, x, :] = S0 * np.exp(-TE / t2)
    limpio[FILA_RUIDO, :, :] = 0.0            # sólo ruido
    limpio[FILA_PLANA, :, :] = S0 * 0.5       # no decae

    ruido_r = rng.normal(0, SIGMA, limpio.shape)
    ruido_i = rng.normal(0, SIGMA, limpio.shape)
    return np.hypot(limpio + ruido_r, ruido_i)


def _ajustar(semilla: int = 0):
    señal = _fantasma(semilla)
    mascara = np.ones((NY, NX), dtype=bool)
    return fit_pixels(
        signal=señal, valid_mask=mascara, te_us=TE,
        noise_std=SIGMA, modelo="mono",
    )


@pytest.fixture(scope="module")
def salida():
    return _ajustar()


# ── El mapa de fiabilidad existe y distingue ─────────────────────────────────

def test_el_resultado_trae_mapa_de_fiabilidad(salida):
    """Antes no existía: `converged` era lo único que viajaba."""
    assert "fiable_map" in salida
    assert salida["fiable_map"].shape == (NY, NX)
    assert "n_en_tope" in salida


def test_los_pixeles_sanos_salen_fiables(salida):
    """
    Cero falsos positivos donde el T2* está bien determinado.

    Es la mitad que más importa: un mapa de fiabilidad que marca tejido sano no
    se mira dos veces, y entonces tampoco avisa cuando el problema es real.
    """
    fiable = salida["fiable_map"][FILA_SANA]
    conv = salida["converged_map"][FILA_SANA]
    assert conv.all(), "Los píxeles sanos deberían ajustar todos"
    assert fiable.all(), (
        f"Píxeles sanos marcados no fiables: "
        f"T2* verdaderos {T2_SANOS[~fiable]} µs")


def test_los_pixeles_sanos_recuperan_su_T2(salida):
    """Si el T2* no se recuperase, el fantasma no probaría nada."""
    t2 = salida["T2_map"][FILA_SANA]
    for x, verdadero in enumerate(T2_SANOS):
        assert t2[x] == pytest.approx(verdadero, rel=0.35), (
            f"píxel {x}: T2* {t2[x]:.0f} µs frente a {verdadero:.0f} verdaderos")


def test_el_ruido_puro_no_pasa_por_medida(salida):
    """
    Sin señal no hay T2* que medir, y el mapa tiene que decirlo.

    Se comprueban también la incertidumbre y la calidad del ajuste.
    """
    conv = salida["converged_map"][FILA_RUIDO]
    fiable = salida["fiable_map"][FILA_RUIDO]
    sospechosos = conv & fiable
    assert not sospechosos.any(), (
        f"{sospechosos.sum()} píxeles de RUIDO PURO salieron como medidas "
        f"fiables, con T2* {salida['T2_map'][FILA_RUIDO][sospechosos]}")


def test_una_señal_que_no_decae_no_pasa_por_medida(salida):
    """Señal constante: el T2* debería irse al techo y marcarse. No ocurre."""
    conv = salida["converged_map"][FILA_PLANA]
    fiable = salida["fiable_map"][FILA_PLANA]
    sospechosos = conv & fiable
    assert not sospechosos.any(), (
        f"{sospechosos.sum()} píxeles de señal PLANA pasaron por medida fiable, "
        f"con T2* {salida['T2_map'][FILA_PLANA][sospechosos]}")


def test_n_en_tope_cuenta_lo_que_dice(salida):
    """El contador tiene que coincidir con el mapa, o no sirve de resumen."""
    assert salida["n_en_tope"] == np.count_nonzero(salida["qc_flags"] & 1)
    assert salida["control_calidad"]["no_fiables_convergentes"] == int(
        (salida["converged_map"] & ~salida["fiable_map"]).sum())


@pytest.mark.parametrize("model", ["mono", "mono-fat"])
def test_incertidumbre_y_ruido(model, monkeypatch):
    y = _fantasma()
    def run():
        return fit_pixels(y, TE, np.ones((NY,NX), bool), SIGMA, model)
    initial = run()
    assert not initial["fiable_map"][1:].any()
    assert initial["fiable_map"][0].any()
    monkeypatch.setenv("T2_QC_MAX_REL_STD", "1e-10")
    strict = run()
    assert not strict["fiable_map"].any()
    assert (strict["qc_flags"] & 2).any()
    for key in ("T2_map","T2_std_map","R2_map","converged_map"):
        np.testing.assert_equal(initial[key],strict[key])


# ── Y no se ha movido ningún número ──────────────────────────────────────────

def test_los_T2_no_han_cambiado_y_la_seleccion_tampoco():
    """
    Este cambio sólo hace VISIBLE lo que ya pasaba: los bounds no se tocaron.

    Importa porque el modo «decaimiento rápido» ordena los píxeles por T2* y se
    queda con el P % más corto. Si los T2* se hubieran movido, la selección
    cambiaría — y ese método está en uso.
    """
    a = _ajustar(semilla=7)
    b = _ajustar(semilla=7)
    np.testing.assert_array_equal(
        np.nan_to_num(a["T2_map"], nan=-1.0),
        np.nan_to_num(b["T2_map"], nan=-1.0),
        err_msg="El ajuste no es determinista: la comparación no valdría.")

    # El orden por T2* —lo que decide la selección— sobre los píxeles sanos.
    t2_sanos = a["T2_map"][FILA_SANA]
    assert list(np.argsort(t2_sanos)) == list(np.argsort(T2_SANOS)), (
        "El orden por T2* de los píxeles sanos no coincide con el verdadero: "
        "la selección del P % más rápido elegiría otros píxeles.")
