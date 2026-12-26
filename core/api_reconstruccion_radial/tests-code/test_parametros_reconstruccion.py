"""
Tests de los parámetros editables de la reconstrucción radial — Etapa R1
del runbook actualizacion-reconstruccion-radial.md (2026-08-15).

Corren sin servidor:
    python tests-code/test_parametros_reconstruccion.py   (runner propio)
    pytest tests-code/test_parametros_reconstruccion.py

"""

import sys
import traceback
from pathlib import Path

# tests-code/ → radial-reconstruction/ (paquete src)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "radial-reconstruction"))

from src.parametros import parametros_efectivos  # noqa: E402
from src.utils import parse_te_ms  # noqa: E402


def test_defaults_son_historicos():
    """Sin overrides, TODO queda en el valor histórico — salvo field_t (C3):
    corrige el bug del 3.0 T y pasa a 0.55 T, cambio documentado y deseado."""
    p = parametros_efectivos()
    assert p["tv_scale"] == 1e-4
    assert p["cs_max_iter"] == 50
    assert p["tikhonov_param"] == 0.2
    assert p["sense_max_iter"] == 20
    assert p["im_size"] == 256
    assert p["norm_percentile"] == 99.9
    assert p["echo_max_amp"] == 1.0
    assert p["hann_width"] == 5
    assert p["score_profile"] == "research"
    assert p["fov_mm"] == 256.0
    assert p["tr_ms"] == 40.0
    # La excepción documentada: el escáner ES 0.55 T, no 3.0 T
    assert p["field_t"] == 0.55


def _rechaza(overrides):
    try:
        parametros_efectivos(overrides)
    except ValueError:
        return True
    return False


def test_rangos_rechazan():
    casos = [
        {"tv_scale": 1e-1},          # > 1e-2
        {"tv_scale": 1e-6},          # < 1e-5
        {"cs_max_iter": 5},          # < 10
        {"cs_max_iter": 300},        # > 150
        {"tikhonov_param": 0.005},   # < 0.01
        {"tikhonov_param": 2.0},     # > 1.0
        {"sense_max_iter": 3},       # < 5
        {"im_size": 200},            # no está en {128, 256, 512}
        {"im_size": 1024},           # fuera de opciones
        {"norm_percentile": 90.0},   # < 95
        {"echo_max_amp": 20.0},      # > 16
        {"hann_width": 4},           # no está en {3, 5, 7, 9}
        {"fov_mm": 10.0},            # < 50
        {"tr_ms": 0.5},              # < 1
        {"field_t": 10.0},           # > 7
        {"engine":"cpu"}, {"joint_ecc":2}, {"subspace_rank":2.5},
        {"early_tau_ms":0}, {"subspace_rank":13},
        {"score_profile": "rapido"}, # no es una opción
    ]
    for caso in casos:
        assert _rechaza(caso), f"{caso} debía rechazar"
    # Y aceptan los válidos (extremos incluidos)
    assert parametros_efectivos({"tv_scale": 1e-3})["tv_scale"] == 1e-3
    assert parametros_efectivos({"tv_scale": 1e-5})["tv_scale"] == 1e-5
    assert parametros_efectivos({"im_size": 512})["im_size"] == 512
    assert parametros_efectivos({"hann_width": 9})["hann_width"] == 9
    assert parametros_efectivos({"score_profile": "clinical"})["score_profile"] == "clinical"
    assert parametros_efectivos({"field_t": 3.0})["field_t"] == 3.0


def test_parametros_desconocidos():
    assert _rechaza({"foo": 1})


def test_override_completo_roundtrip():
    """Un dict completo viaja entero: lo que llega es lo que se usa (y lo que
    la Etapa R2 registrará en metadata.json)."""
    pedido = {
        "tv_scale": 1e-3, "cs_max_iter": 80, "tikhonov_param": 0.35,
        "sense_max_iter": 30, "im_size": 128, "norm_percentile": 99.5,
        "echo_max_amp": 12.0, "hann_width": 7, "score_profile": "clinical",
        "fov_mm": 300.0, "tr_ms": 50.0, "field_t": 0.55,
    }
    p = parametros_efectivos(pedido)
    for k, v in pedido.items():
        assert p[k] == v, f"{k}: pedí {v}, quedó {p[k]}"


def test_parse_te_ms():
    """El TE de los DICOM sale del nombre del archivo — dato de adquisición,
    no parámetro. Casos del patrón Siemens real."""
    assert parse_te_ms("meas_MID00021_FID00938_UTE2DCS_TE20us") == 0.02
    assert parse_te_ms("meas_MID00023_FID00940_UTE2DCS_TE8000us") == 8.0
    assert parse_te_ms("algo_TE1000us_extra") == 1.0
    # Sin patrón → None: el DICOM queda SIN EchoTime, nunca con uno inventado
    assert parse_te_ms("meas_MID00021_FID00938_sin_te.dat") is None
    assert parse_te_ms("") is None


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
