"""
Tests de los parámetros editables de la secuencia UTE — Etapa S1 del runbook
actualizacion-secuencia.md (2026-08-16).

Corren sin servidor:
    python tests-code/test_parametros_secuencia.py   (runner propio)
    pytest tests-code/test_parametros_secuencia.py

El test estrella genera secuencias REALES (PyPulseq) — sólo en contenedor.
OJO: el nombre del .seq lleva timestamp y se incrusta como definición `Name`
dentro del archivo; la comparación de identidad la filtra.
"""

import sys
import traceback
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))            # app/
sys.path.insert(0, str(BASE / "src"))    # módulos científicos

from parametros import catalogo, parametros_efectivos  # noqa: E402


def test_defaults_son_historicos():
    """Sin overrides, TODO queda en el valor histórico exacto."""
    p = parametros_efectivos()
    assert p["rf_duration"] == 0.5e-3
    assert p["ro_duration"] == 0.2e-3
    assert p["Ndummy"] == 20
    assert p["rfSpoilingInc"] == 117.0
    assert p["ro_discard"] == 0
    assert p["ro_spoil"] == 1
    assert p["random_seed"] == 42
    assert p["max_grad"] == 18.0
    assert p["max_slew"] == 30.0
    assert p["rf_ringdown_time"] == 20e-6
    assert p["rf_dead_time"] == 100e-6
    assert p["adc_dead_time"] == 10e-6
    assert p["apodization"] == 0.5
    assert p["time_bw_product"] == 2
    assert p["spoil_amplitude_fraction"] == 0.20
    assert p["spoil_duration_cap"] == 1e-3
    assert p["spoil_time_fraction"] == 0.3
    # Los que el pipeline necesita como int llegan como int
    assert isinstance(p["Ndummy"], int)
    assert isinstance(p["ro_spoil"], int)
    assert isinstance(p["random_seed"], int)


def _rechaza(overrides):
    try:
        parametros_efectivos(overrides)
    except ValueError:
        return True
    return False


def test_rangos_rechazan():
    casos = [
        {"rf_duration": 5e-3},        # > 2 ms
        {"ro_duration": 2e-3},        # > 1 ms
        {"Ndummy": 200},              # > 100
        {"rfSpoilingInc": 360.0},     # >= 360
        {"ro_discard": -1},           # < 0
        {"ro_spoil": 4},              # no está en {1, 2, 3}
        {"ro_spoil": 0},              # < 1
        {"random_seed": 0},           # < 1
        {"max_grad": 40.0},           # > 35 mT/m
        {"max_slew": 200.0},          # > 180 T/m/s
        {"rf_ringdown_time": 1e-3},   # > 100 µs
        {"rf_dead_time": 1e-3},       # > 500 µs
        {"adc_dead_time": 1e-4},      # > 50 µs
        {"apodization": 1.5},         # > 1
        {"time_bw_product": 3},       # no está en {1, 2, 4, 6}
        {"spoil_amplitude_fraction": 0.6},
        {"spoil_duration_cap": 5e-3},
        {"spoil_time_fraction": 0.05},
    ]
    for caso in casos:
        assert _rechaza(caso), f"{caso} debía rechazar"
    # Y aceptan los válidos (extremos incluidos)
    assert parametros_efectivos({"ro_duration": 1e-3})["ro_duration"] == 1e-3
    assert parametros_efectivos({"ro_spoil": 3})["ro_spoil"] == 3
    assert parametros_efectivos({"time_bw_product": 6})["time_bw_product"] == 6
    assert parametros_efectivos({"max_slew": 180.0})["max_slew"] == 180.0


def test_parametros_desconocidos():
    assert _rechaza({"gamma": 42e6})       # grupo E: ni existe ni debe
    assert _rechaza({"B0": 1.5})
    assert _rechaza({"foo": 1})


def test_override_completo_roundtrip():
    pedido = {
        "rf_duration": 1e-3, "ro_duration": 0.4e-3, "Ndummy": 10,
        "rfSpoilingInc": 90.0, "ro_discard": 5, "ro_spoil": 2,
        "random_seed": 7, "max_grad": 25.0, "max_slew": 100.0,
        "rf_ringdown_time": 30e-6, "rf_dead_time": 200e-6,
        "adc_dead_time": 5e-6, "apodization": 0.7, "time_bw_product": 4,
        "spoil_amplitude_fraction": 0.35, "spoil_duration_cap": 2e-3,
        "spoil_time_fraction": 0.4,
    }
    p = parametros_efectivos(pedido)
    for k, v in pedido.items():
        assert p[k] == v, f"{k}: pedí {v}, quedó {p[k]}"


def test_catalogo_en_unidades_display():
    """El catálogo que consumirá el panel (S4) ya viene convertido."""
    cat = {c["clave"]: c for c in catalogo()}
    assert abs(cat["rf_duration"]["defecto"] - 0.5) < 1e-12      # s → ms
    assert cat["rf_duration"]["unidad"] == "ms"
    assert abs(cat["rf_ringdown_time"]["defecto"] - 20.0) < 1e-9  # s → µs
    assert abs(cat["spoil_duration_cap"]["defecto"] - 1.0) < 1e-12
    assert cat["ro_spoil"]["opciones"] == [1, 2, 3]
    assert cat["time_bw_product"]["opciones"] == [1, 2, 4, 6]
    # Todos traen grupo y nota (el panel colapsa B/C/D)
    assert all(c["grupo"] in "ABCD" and c["nota"] for c in catalogo())


def _contenido_seq_sin_timestamp(path):
    """Bytes del .seq sin la definición Name ni la firma md5: el nombre lleva
    timestamp y la firma [SIGNATURE] cubre ese nombre — dos corridas a
    segundos de distancia difieren SÓLO en esas dos líneas."""
    texto = Path(path).read_text(encoding="utf-8", errors="replace")
    lineas = [l for l in texto.splitlines()
              if "UTE2DCS_" not in l and not l.startswith("Hash ")]
    return "\n".join(lineas)


def test_pipeline_defaults_identico_y_ro_duration_cambia():
    """El criterio estrella de S1: generar con y sin `params` produce el
    MISMO .seq (defaults = históricos exactos), y un `ro_duration` distinto
    produce un .seq DISTINTTO cuyo metadata registra el valor usado."""
    import hashlib
    import tempfile

    import matplotlib
    matplotlib.use("Agg")  # headless, antes de cualquier import científico

    from app.schemas.sequence import SequenceRequest
    from app.services.generation import run_sequence

    req = SequenceRequest(fov=0.180, Nx0=500, minRF_to_ADC_time_us=12200.0)

    d1, d2, d3 = (tempfile.mkdtemp(prefix="s1_") for _ in range(3))
    r1 = run_sequence(req, d1)                          # sin extra_params
    r2 = run_sequence(req, d2, extra_params={})         # dict vacío
    r3 = run_sequence(req, d3, extra_params={"ro_duration": 0.4e-3})

    c1 = _contenido_seq_sin_timestamp(r1["seq_path"])
    c2 = _contenido_seq_sin_timestamp(r2["seq_path"])
    c3 = _contenido_seq_sin_timestamp(r3["seq_path"])
    h1, h2, h3 = (hashlib.sha256(c.encode()).hexdigest() for c in (c1, c2, c3))

    assert h1 == h2, "sin params y con {} debían ser idénticos (defaults)"
    assert h1 != h3, "ro_duration 0.4 ms debía producir un .seq distinto"

    # Y el metadata registra lo que produjo cada uno
    assert r1["metadata"]["params"]["ro_duration"] == 0.2e-3
    assert r1["metadata"]["params"]["rfSpoilingInc"] == 117.0
    assert r1["metadata"]["params"]["max_grad"] == 18.0
    assert r3["metadata"]["params"]["ro_duration"] == 0.4e-3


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
