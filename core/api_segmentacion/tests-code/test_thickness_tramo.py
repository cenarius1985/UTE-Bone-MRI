"""
Tests del modo TRAMO de grosor cortical — Etapa 1 del runbook
grosor-cortical-tramo.md.

Corren sin servidor (núcleo puro + máscaras sintéticas):
    python tests-code/test_thickness_tramo.py      (runner propio, sin pytest)
    pytest tests-code/test_thickness_tramo.py      (si hay pytest)

**Por qué paredes PARALELAS y no un anillo circular** (el runbook decía
"anillo de grosor conocido"): un rayo recto que cruza un anillo fuera del
centro mide la CUERDA oblicua, no el grosor radial — con radios 30/40 px, a
20 px del centro la cuerda vertical vale ~12 px en vez de 10. Paredes
paralelas dan grosor constante e independiente de la posición de la muestra,
que es justo lo que el test quiere verificar (recuperar 4,0 mm exactos).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np

from app.services.thickness_service import (
    _resolve_spacing,
    _tramo_core,
    grosor_en_linea,
)


# ── Sintéticos ────────────────────────────────────────────────────────────────

def mascara_hueso(w: int = 100, h: int = 100) -> np.ndarray:
    """Hueso 'plano' de dos paredes paralelas de 4 px de grosor con médula
    en el medio: pared superior filas 30..33, inferior 60..63."""
    m = np.zeros((h, w), dtype=np.uint8)
    m[30:34, :] = 1
    m[60:64, :] = 1
    return m


# ── Helper compartido (regresión del contrato de _measure_arm) ───────────────

def test_grosor_en_linea_paredes_paralelas():
    m = mascara_hueso()
    # Rayo hacia arriba desde la médula (y=47): interno en y=33, externo en y=29
    inner, outer, inner_pt, outer_pt = grosor_en_linea(m, 50, 47, 0.0, -1.0, 100)
    assert inner == 14 and outer == 18, f"esperaba inner=14 outer=18, got {inner}/{outer}"
    assert outer - inner == 4
    assert inner_pt == (50, 33) and outer_pt == (50, 29)
    # Rayo hacia abajo: simétrico
    inner, outer, _, _ = grosor_en_linea(m, 50, 47, 0.0, 1.0, 100)
    assert inner == 13 and outer == 17 and outer - inner == 4
    # Rayo que no cruza pared (médula pura hacia un lado sin hueso en el camino)
    m2 = np.zeros((50, 50), dtype=np.uint8)
    inner, outer, _, _ = grosor_en_linea(m2, 25, 25, 0.0, -1.0, 50)
    assert inner is None and outer is None


def test_grosor_en_linea_direccion_rotada():
    """Con rotación 90° el brazo 'up' apunta a la izquierda: mismas paredes
    vistas de costado en un hueso vertical."""
    m = np.zeros((100, 100), dtype=np.uint8)
    m[:, 30:34] = 1   # pared vertical izquierda
    m[:, 60:64] = 1   # pared vertical derecha
    # (dx, dy) del brazo 'up' rotado 90° horario: up=(0,-1) → (-(-1)*sin? ) el
    # servicio lo calcula; aquí usamos el vector equivalente (−1, 0).
    inner, outer, _, _ = grosor_en_linea(m, 47, 50, -1.0, 0.0, 100)
    assert outer - inner == 4, f"grosor rotado esperado 4, got {outer - inner}"


# ── Tramo: recuperación del grosor conocido (criterio de aceptación E1) ──────

def test_tramo_recupera_4mm_al_100pct():
    """Paredes de 4 px con spacing 1 mm/px (FOV=100, Nx=100): el tramo debe
    recuperar 4,0 ± 0,2 mm en AMBAS paredes con n_valid = n_total."""
    m = mascara_hueso()
    samples, sides, overall, warnings = _tramo_core(
        mask=m, start=(20, 47), end=(80, 47),
        rotation_deg=0.0, n_samples=21, arm_length_px=100,
        sy_sx=(1.0, 1.0),
    )
    assert len(samples) == 21
    assert not warnings
    for arm in ("up", "down"):
        s = sides[arm]
        assert s.n_total == 21 and s.n_valid == 21 and s.n_discarded == 0, (
            f"{arm}: {s.n_valid}/{s.n_total} válidas"
        )
        assert abs(s.mean_mm - 4.0) <= 0.2, f"{arm}: media {s.mean_mm} ≠ 4.0±0.2"
        assert s.std_mm == 0.0, f"{arm}: std {s.std_mm} ≠ 0 (paredes paralelas)"
    assert abs(overall.mean_mm - 4.0) <= 0.2
    # Extremos incluidos: primera y última muestra en inicio y término
    assert samples[0].center.x == 20 and samples[-1].center.x == 80
    assert samples[0].position_px == 0.0 and samples[-1].position_px == 60.0


def test_tramo_zona_sin_cortex_descarta_sin_contaminar():
    """Pared superior borrada en x∈[60,90): esas muestras se descartan
    CONTADAS en 'up', y la pared 'down' no se contamina (media sigue 4,0
    con todas válidas)."""
    m = mascara_hueso()
    m[30:34, 60:90] = 0   # ventana sin cortex superior
    samples, sides, overall, warnings = _tramo_core(
        mask=m, start=(20, 47), end=(80, 47),
        rotation_deg=0.0, n_samples=21, arm_length_px=100,
        sy_sx=(1.0, 1.0),
    )
    up = sides["up"]
    assert up.n_discarded > 0, "la zona sin cortex debía descartar muestras 'up'"
    assert up.n_valid + up.n_discarded == 21
    # Las válidas de 'up' siguen midiendo 4,0 (no se promedian con basura)
    assert abs(up.mean_mm - 4.0) <= 0.2
    # 'down' intacta: todas válidas, 4,0
    down = sides["down"]
    assert down.n_valid == 21 and down.n_discarded == 0
    assert abs(down.mean_mm - 4.0) <= 0.2
    # Las muestras descartadas llevan nota con el motivo
    descartadas = [s for s in samples if s.note]
    assert descartadas, "las muestras descartadas deben llevar nota"
    assert all("up" in s.note for s in descartadas)


def test_tramo_ninguna_muestra_valida_avisa():
    """Tramo fuera del hueso: cero válidas → warning explícito, sin crash."""
    m = mascara_hueso()
    samples, sides, overall, warnings = _tramo_core(
        mask=m, start=(20, 10), end=(80, 10),   # y=10: sobre la pared sup./fuera
        rotation_deg=0.0, n_samples=5, arm_length_px=100,
        sy_sx=(1.0, 1.0),
    )
    assert overall.mean_mm is None or all(s.note for s in samples)
    # Con warning o con todo descartado, la respuesta es honesta, no vacía-silenciosa
    assert sides["up"].n_discarded + sides["down"].n_discarded > 0


def test_tramo_dos_muestras_minimo():
    """n=2 → exactamente inicio y término (extremos incluidos)."""
    m = mascara_hueso()
    samples, _, _, _ = _tramo_core(
        mask=m, start=(20, 47), end=(80, 47),
        rotation_deg=0.0, n_samples=2, arm_length_px=100,
        sy_sx=(1.0, 1.0),
    )
    assert len(samples) == 2
    assert samples[0].center.x == 20 and samples[1].center.x == 80


# ── Helper de spacing (equivalencia de ramas, compartido cruz/tramo) ─────────

def test_resolve_spacing_ramas():
    meta = {"pixel_spacing_mm": [0.3, 0.35], "pixel_spacing_source": "dicom_header"}
    # 1) FOV/Nx manda
    sp, src = _resolve_spacing(100.0, 100, None, meta)
    assert sp == [1.0, 1.0] and src == "fov_nx_manual"
    # 2) manual directo
    sp, src = _resolve_spacing(None, None, [0.5, 0.6], meta)
    assert sp == [0.5, 0.6] and src == "manual"
    # 3) DICOM del metadata de la máscara
    sp, src = _resolve_spacing(None, None, None, meta)
    assert sp == [0.3, 0.35] and src == "dicom_header"
    # 4) nada → px only
    sp, src = _resolve_spacing(None, None, None, {})
    assert sp is None and src == "none"


def test_tramo_spacing_anisotropo_por_direccion():
    """DICOM anisótropo (sy=0.5, sx=1.0 mm/px): las paredes se miden con rayos
    VERTICALES → sy; el eje del tramo es HORIZONTAL → sx. Con paredes de 4 px:
    grosor = 4×0.5 = 2,0 mm y posición final = 60 px × 1,0 = 60 mm."""
    m = mascara_hueso()
    samples, sides, overall, _ = _tramo_core(
        mask=m, start=(20, 47), end=(80, 47),
        rotation_deg=0.0, n_samples=21, arm_length_px=100,
        sy_sx=(0.5, 1.0),
    )
    assert abs(sides["up"].mean_mm - 2.0) <= 0.05, f"up {sides['up'].mean_mm} ≠ 2.0"
    assert abs(sides["down"].mean_mm - 2.0) <= 0.05
    assert abs(overall.mean_mm - 2.0) <= 0.05
    # La posición avanza con sx (eje horizontal): último sample a 60 mm
    assert samples[-1].position_mm is not None
    assert abs(samples[-1].position_mm - 60.0) <= 0.1


# ── Runner propio (la imagen no trae pytest) ─────────────────────────────────

if __name__ == "__main__":
    import traceback

    pruebas = sorted(
        (v for k, v in globals().items() if k.startswith("test_") and callable(v)),
        key=lambda f: f.__name__,
    )
    fallos = 0
    for fn in pruebas:
        try:
            fn()
            print(f"PASS  {fn.__name__}")
        except Exception:
            fallos += 1
            print(f"FAIL  {fn.__name__}")
            traceback.print_exc()
    print(f"\n{len(pruebas) - fallos}/{len(pruebas)} pasan")
    sys.exit(1 if fallos else 0)
