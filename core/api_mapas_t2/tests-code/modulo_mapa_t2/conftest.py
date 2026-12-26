"""
Fixtures compartidas para toda la suite del módulo mapas_t2.

Razón de existir:
- Los services (`patient_service.py`, `alignment_service.py`) hacen
  `from app.core.config import RESULTS_DIR` en import-time → la variable queda
  ligada como atributo de módulo. Un `monkeypatch` posterior sobre
  `config.RESULTS_DIR` NO actualiza esas copias.
- Solución: un único `RESULTS_DIR` temporal con TODOS los pacientes de fixtures
  inicializado con `scope="session"` ANTES de que `app.main` se importe por
  primera vez. Así, cuando los services copian `RESULTS_DIR` en su import,
  reciben directamente el valor temporal.

Pacientes pre-creados:
  2026-05-18/120000_Paciente-555/cs/png/magnitude/             → 6 PNGs 16-bit (elegible)
  2026-05-18/130000_Paciente-666/cs/png/magnitude/             → 3 PNGs 16-bit (te_count<4)
  2026-05-18/130000_Paciente-666/rss/png/magnitude/            → 5 PNGs 8-bit  (bit_depth<16)
  2026-05-18/140000_Paciente-777/cs/png/magnitude/             → 5 PNGs 16-bit con shifts
                                                                  (para alineación ECC — Etapa 3)
  2026-05-18/150000_Paciente-888/cs/png/magnitude/             → 4 PNGs 16-bit
  2026-05-18/150000_Paciente-888/cs/png/magnitude_alineadas/   → mismas 4 imágenes
                                                                  (para Etapa 4 — segmentación,
                                                                  no depende de que Etapa 3 corra)
  2026-05-18/160000_Paciente-999/cs/png/magnitude_alineadas/   → 6 PNGs 16-bit con DECAIMIENTO
                                                                  mono-exponencial sintético
                                                                  T2 ≈ 800 µs en el círculo
                                                                  (para Etapa 5 — cálculo T2)
  2026-05-18/160000_Paciente-999/cs/numpy/complex_fase_alineadas/
                                                                → los mismos 6 ecos, complejos y
                                                                  con fase (entrada de Etapa 6 — hmrGC,
                                                                  que no lee PNG)
"""

import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image


CORE = Path(__file__).resolve().parents[2]
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))


# ── Helpers de generación de imágenes ─────────────────────────────────────────

def _write_png16(path: Path, w: int = 32, h: int = 32, base: int = 30000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    arr = (np.ones((h, w), dtype=np.uint16) * base)
    Image.fromarray(arr, mode="I;16").save(path)


def _write_png8(path: Path, w: int = 32, h: int = 32, base: int = 120) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    arr = (np.ones((h, w), dtype=np.uint8) * base)
    Image.fromarray(arr, mode="L").save(path)


def _make_phantom_uint16(h: int = 16, w: int = 16, intensity: int = 40000) -> np.ndarray:
    img = np.full((h, w), 2000, dtype=np.uint16)
    yy, xx = np.ogrid[:h, :w]
    cy, cx, r = h // 2, w // 2, min(h, w) // 4
    mask = (xx - cx) ** 2 + (yy - cy) ** 2 <= r ** 2
    img[mask] = intensity
    return img


def _shift_uint16(img: np.ndarray, dx: int, dy: int) -> np.ndarray:
    out = np.full_like(img, img.min())
    h, w = img.shape
    y0_src, y1_src = max(0, -dy), min(h, h - dy)
    x0_src, x1_src = max(0, -dx), min(w, w - dx)
    y0_dst, y1_dst = max(0, dy), min(h, h + dy)
    x0_dst, x1_dst = max(0, dx), min(w, w + dx)
    out[y0_dst:y1_dst, x0_dst:x1_dst] = img[y0_src:y1_src, x0_src:x1_src]
    return out


# ── Fixture raíz (scope=session) ─────────────────────────────────────────────

@pytest.fixture(scope="session")
def shared_results_dir(tmp_path_factory):
    """
    Árbol único de RESULTS_DIR para toda la sesión. Pobla con los 3 pacientes
    que usan los tests de Etapas 2 y 3.
    """
    root = tmp_path_factory.mktemp("mapas_t2_results")
    base_date = root / "2026-05-18"

    # ── Paciente 555 — serie elegible (Etapa 2) ─────────────────────────────
    elig = base_date / "120000_Paciente-555" / "cs" / "png" / "magnitude"
    for te in (50, 100, 200, 500, 1000, 2000):
        _write_png16(elig / f"meas_MID00023_TE{te}us.png")

    # ── Paciente 666 — series inelegibles (Etapa 2) ─────────────────────────
    inelig_te = base_date / "130000_Paciente-666" / "cs" / "png" / "magnitude"
    for te in (50, 100, 200):
        _write_png16(inelig_te / f"meas_MID00023_TE{te}us.png")

    inelig_bd = base_date / "130000_Paciente-666" / "rss" / "png" / "magnitude"
    for te in (50, 100, 200, 500, 1000):
        _write_png8(inelig_bd / f"meas_MID00023_TE{te}us.png")

    # ── Paciente 777 — serie con shifts (Etapa 3 — alineación ECC) ─────────
    align_dir = base_date / "140000_Paciente-777" / "cs" / "png" / "magnitude"
    phantom = _make_phantom_uint16()
    shifts = [(0, 0), (1, 0), (-1, 1), (2, -1), (0, 2)]
    tes_align = [50, 100, 200, 500, 1000]
    for te, (dx, dy) in zip(tes_align, shifts):
        arr = _shift_uint16(phantom, dx, dy) if (dx, dy) != (0, 0) else phantom
        align_dir.mkdir(parents=True, exist_ok=True)
        Image.fromarray(arr, mode="I;16").save(align_dir / f"meas_MID00023_TE{te}us.png")

    # ── Paciente 888 — magnitude_alineadas pre-poblada (Etapa 4) ───────────
    # Imagen 32×32 sin shifts. Existe TANTO en magnitude/ como en magnitude_alineadas/
    # para que el test de segmentación no dependa de la ejecución previa de Etapa 3.
    p888_mag = base_date / "150000_Paciente-888" / "cs" / "png" / "magnitude"
    p888_align = base_date / "150000_Paciente-888" / "cs" / "png" / "magnitude_alineadas"
    seg_phantom = _make_phantom_uint16(h=32, w=32, intensity=40000)
    for te in (50, 100, 200, 500):
        p888_mag.mkdir(parents=True, exist_ok=True)
        p888_align.mkdir(parents=True, exist_ok=True)
        Image.fromarray(seg_phantom, mode="I;16").save(p888_mag / f"meas_MID00023_TE{te}us.png")
        Image.fromarray(seg_phantom, mode="I;16").save(p888_align / f"meas_MID00023_TE{te}us.png")

    # ── Paciente 999 — serie con DECAIMIENTO sintético (Etapa 5 — T2 pixel-wise) ──
    # Imagen 16×16 donde TODOS los píxeles decaen mono-exponencialmente con
    # T2_true = 800 µs partiendo de S0 = 50000 (uint16 con headroom). Ruido
    # gaussiano del 0.5% para evitar singularidades sin degenerar el ajuste.
    # Esto permite verificar end-to-end que el ajuste pixel-wise recupera T2 con
    # tolerancia ±20% sobre cualquier región cortical.
    p999_align = base_date / "160000_Paciente-999" / "cs" / "png" / "magnitude_alineadas"
    p999_align.mkdir(parents=True, exist_ok=True)
    H = W = 16
    T2_TRUE_US = 800.0
    S0 = 50000.0
    NOISE_PCT = 0.005

    tes_t2 = [50, 100, 200, 500, 1000, 2000]  # µs
    rng = np.random.default_rng(42)
    for te in tes_t2:
        signal_te = S0 * np.exp(-te / T2_TRUE_US)
        # Decay uniforme; sólo ruido para variabilidad pixel-a-pixel
        img = np.full((H, W), signal_te, dtype=np.float64)
        img += rng.normal(0, max(signal_te * NOISE_PCT, 1.0), img.shape)
        img = np.clip(img, 1, 65535).astype(np.uint16)
        Image.fromarray(img, mode="I;16").save(p999_align / f"meas_MID00023_TE{te}us.png")

    # La misma serie, compleja y con fase: es lo que entra a hmrGC (Etapa 6).
    # Misma amplitud que el PNG —misma semilla, mismo ruido— y una fase que
    # crece con el TE (5 Hz), para que sea un complejo de verdad y no una
    # magnitud disfrazada.
    p999_cplx = (
        base_date / "160000_Paciente-999" / "cs" / "numpy" / "complex_fase_alineadas"
    )
    p999_cplx.mkdir(parents=True, exist_ok=True)
    rng_cplx = np.random.default_rng(42)
    for te in tes_t2:
        senal_te = S0 * np.exp(-te / T2_TRUE_US)
        cplx = np.full((H, W), senal_te, dtype=np.float64)
        cplx += rng_cplx.normal(0, max(senal_te * NOISE_PCT, 1.0), cplx.shape)
        fase = 0.4 + 2 * np.pi * 5.0 * te * 1e-6
        np.save(
            p999_cplx / f"meas_MID00023_TE{te}us_complex.npy",
            (cplx * np.exp(1j * fase)).astype(np.complex64),
        )

    return root


@pytest.fixture(scope="session")
def shared_mapas_t2_dir(tmp_path_factory):
    """
    Salida temporal para MAPAS_T2_DIR (segmentaciones, mapas T2, separaciones, etc.).
    """
    return tmp_path_factory.mktemp("mapas_t2_output")


@pytest.fixture(scope="session", autouse=True)
def patch_dirs(shared_results_dir, shared_mapas_t2_dir):
    """
    Aplica el monkeypatch a `app.core.config.{RESULTS_DIR, MAPAS_T2_DIR}` UNA VEZ
    por sesión, antes de que cualquier service importe las variables.

    `autouse=True` garantiza que se aplique aunque un test no lo pida explícito.

    Además re-punta las copias que ya existan. Un archivo de pruebas que importe
    la app al recolectarse —antes de que esta fixture corrija `config`— deja en
    los servicios el valor POR DEFECTO, y desde ahí toda la corrida lee de
    `/results` en vez del directorio temporal: cada archivo pasa por separado y
    la suite junta no. Se tocan sólo los módulos `app.*` que todavía traen el
    valor original; los que se importen después copian el valor temporal, como
    siempre.
    """
    from app.core import config
    original_results = config.RESULTS_DIR
    original_mapas = config.MAPAS_T2_DIR
    config.RESULTS_DIR = str(shared_results_dir)
    config.MAPAS_T2_DIR = str(shared_mapas_t2_dir)

    repuntados = []
    for nombre, modulo in list(sys.modules.items()):
        if not (nombre == "app" or nombre.startswith("app.")):
            continue
        for attr, original in (
            ("RESULTS_DIR", original_results),
            ("MAPAS_T2_DIR", original_mapas),
        ):
            if attr in vars(modulo) and getattr(modulo, attr) == original:
                setattr(modulo, attr, getattr(config, attr))
                repuntados.append((modulo, attr, original))

    yield (str(shared_results_dir), str(shared_mapas_t2_dir))
    for modulo, attr, original in repuntados:
        setattr(modulo, attr, original)
    config.RESULTS_DIR = original_results
    config.MAPAS_T2_DIR = original_mapas


@pytest.fixture(scope="session")
def client(patch_dirs):
    """TestClient compartido con los monkeypatches ya aplicados."""
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app)


@pytest.fixture(scope="session")
def find_job_dir(patch_dirs):
    """
    Helper para tests: resuelve la ruta de un job sin importar el layout
    (jerárquico nuevo `{date}/{folder}/{job_id}/` o plano legacy `{job_id}/`).
    Reemplaza `Path(shared_mapas_t2_dir) / job_id` que asumía layout plano.
    """
    from app.core.storage import resolve_job_path
    return resolve_job_path


@pytest.fixture(scope="session")
def build_job_path_fn(patch_dirs):
    """Expone `build_job_path` para tests que CREAN jobs sintéticos en disco."""
    from app.core.storage import build_job_path
    return build_job_path
