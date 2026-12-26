"""
Servicio de cálculo T2* pixel-wise sobre máscara cortical (Etapa 5).

Para CADA píxel dentro de `mask_cortical & valid_mask`:
  - Construye el vector M[Ne] de magnitud a través de los TEs
  - Llama al fitter Rician seleccionado (`mono` o `mono-fat`)
  - Guarda T2, T2_std, R2 (y opcionalmente fat_fraction) en mapas (Ny, Nx) float32

Píxeles fuera de la máscara → NaN.
Píxeles dentro pero que no convergen → también NaN, con flag en converged_map.

Modelos soportados pixel-wise (Etapa 5):
  - "mono"      → mono Rician puro                          (3 params: S0, T2, σ)
  - "mono-fat"  → mono Rician + contaminación grasa 0.55 T  (4 params: +ff)
                  Δf=82 Hz, T2_fat=80 ms (médula).
                  Genera además `fat_fraction_map.npy` y overlay PDFF.

NO se exponen modelos multi-componente (3-Comp-CS / MLE-3-Comp-CS): requieren
calibración por ROI (T2 médula, σ global preciso) que no escala a Ny×Nx
ajustes independientes. El módulo `relajacionTransversalTri.py` fue ELIMINADO
de este core en la sesión 2026-05-19 — el modelo tri vive sólo en
`api_modelo_tricomponente`.
"""

import os
import json
import logging
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np
import pandas as pd

from app.core.julia_worker import execute

logger = logging.getLogger(__name__)

# ── Módulos científicos copiados verbatim (src/) ──────────────────────────────
SCIENTIFIC_SRC = Path(__file__).parent.parent.parent / "src"
if str(SCIENTIFIC_SRC) not in sys.path:
    sys.path.insert(0, str(SCIENTIFIC_SRC))

from saturacion_tr import (  # noqa: E402
    corregir_senal,
    descripcion as descripcion_saturacion,
)

from app.core.config import (
    MAPAS_T2_DIR,
    RESULTS_DIR,
    TIMEZONE,
    VALID_ALGORITHMS,
    VALID_IMAGE_TYPES,
)
from app.core.storage import build_job_path, public_file_url, resolve_job_path
from app.services.fuente_datos import (
    SERIES_DESCRIPTOR,
    describir_fuente,
    leer_descriptor_serie,
    modelo_de_serie_separada,
)
from app.core.t2_job_manager import T2MapJobManager, t2_job_manager
from app.services.encuadre import (
    ENCUADRE_COMPLETA,
    ENCUADRE_MASCARA,
    recorte_como_dict,
    recorte_de_segmentacion,
)
from app.services.overlay_service import (
    auto_vmin_vmax,
    generate_overlay,
    generate_preview_png,
)


def _encuadre_de_imagenes(recorte) -> Dict[str, object]:
    """`metadata.imagenes`: cómo se pintaron la vista previa y el overlay del
    mapa (en la máscara o la imagen completa) y qué caja ocupan."""
    return {
        "encuadre": ENCUADRE_MASCARA if recorte is not None else ENCUADRE_COMPLETA,
        "recorte": recorte_como_dict(recorte),
    }


# ── Errores ───────────────────────────────────────────────────────────────────


class T2PixelError(Exception):
    pass


class T2PixelAlignedNotFoundError(T2PixelError):
    pass


class T2PixelSegmentationNotFoundError(T2PixelError):
    pass


class T2PixelModelNotImplementedError(T2PixelError):
    pass


# ── Helpers ──────────────────────────────────────────────────────────────────


def _validate_path_components(date: str, folder: str, algorithm: str, image_type: str) -> None:
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        raise ValueError(f"Formato de fecha inválido: {date}")
    if "/" in folder or "\\" in folder or ".." in folder:
        raise ValueError(f"Nombre de carpeta inválido: {folder}")
    if algorithm.lower() not in VALID_ALGORITHMS:
        raise ValueError(f"Algoritmo inválido: {algorithm}")
    if image_type.lower() not in VALID_IMAGE_TYPES:
        raise ValueError(f"Tipo de imagen inválido: {image_type}")


def _aligned_folder(date: str, folder: str, algorithm: str, image_type: str) -> Path:
    return (
        Path(RESULTS_DIR)
        / date
        / folder
        / algorithm.lower()
        / "png"
        / f"{image_type.lower()}_alineadas"
    )


def resolver_serie(
    date: str, folder: str, algorithm: str, image_type: str,
    preferir_alineadas: bool = True,
    exigir_alineadas: bool = False,
) -> Path:
    """
    Carpeta de la que leer la serie — Etapa 2 del runbook de migración.

    Mismo criterio que `resolve_image_folder` del tricomponente, por orden de
    preferencia:

        1. numpy/complex_alineadas   crudo + alineado (lo mejor)
        2. numpy/complex             crudo sin alinear
        3. png/{tipo}_alineadas      alineado, pero con el decaimiento aplanado
        4. png/{tipo}                ni una cosa ni la otra

    PRIORIZA NPY porque los PNG llevan el `echo_scale_factor` de la
    reconstrucción, que aplana el decaimiento e infla el T2 tanto más cuanto más
    largo sea: medido en el banco de imagen virtual, ~1 % en agua ligada, 11 %
    en agua de poro y 55× en médula.

    Se prefiere `complex` a `magnitude` por lo mismo que en el tricomponente: el
    `magnitude` guardado en reconstrucciones antiguas LLEVA el factor por eco; el
    `complex` nunca lo llevó (se guarda con `normalize_16bit=False`).

    `exigir_alineadas=True` descarta las carpetas SIN alinear. Existe para no
    cambiar en silencio un contrato: el mapa T2 pixel-wise siempre ha exigido
    alineación previa, y relajarlo obligaría a elegir entre "decaimiento intacto
    sin corregir movimiento" (numpy/complex) y "corregido pero aplanado"
    (png/..._alineadas) — una decisión clínica que no corresponde tomar aquí de
    oficio. El pixel-analysis, en cambio, ya deja esa elección al usuario con su
    propio `usar_alineadas`.

    Si no hay nada, devuelve la ruta PNG histórica para que el error posterior
    sea el de siempre y no uno nuevo y confuso.
    """
    raiz = Path(RESULTS_DIR) / date / folder / algorithm.lower()
    base_npy, base_png = raiz / "numpy", raiz / "png"
    tipo = image_type.lower()

    candidatos: List[Tuple[Path, str]] = []
    if preferir_alineadas:
        candidatos.append((base_npy / "complex_alineadas", "*.npy"))
    if not exigir_alineadas:
        candidatos.append((base_npy / "complex", "*.npy"))
    if preferir_alineadas:
        candidatos.append((base_png / f"{tipo}_alineadas", "*.png"))
    if not exigir_alineadas:
        candidatos.append((base_png / tipo, "*.png"))

    for ruta, patron in candidatos:
        if ruta.exists() and any(ruta.glob(patron)):
            if patron == "*.png":
                logger.warning(
                    "Serie leída de %s: es PNG y lleva echo_scale_factor, así que "
                    "el T2 saldrá inflado (más cuanto más largo). Reconstruir para "
                    "generar numpy/ y recalcular.", ruta,
                )
            else:
                logger.info("Serie leída de %s (crudo, decaimiento intacto).", ruta)
            return ruta

    return base_png / f"{tipo}_alineadas"


# Patrones de extracción de TE — orden CRÍTICO.
# `TE(\d+)us` debe ir PRIMERO: el reconstructor radial produce nombres como
# `..._UTE2DCS_TE20us_TE00020_..._magnitude.png` — el patrón genérico `TE_?(\d+)`
# capturaría `2` (de `UTE2DCS`) antes de llegar a `TE20us`.
_TE_PATTERNS = [
    re.compile(r"TE(\d+)us", re.IGNORECASE),        # formato real (PRIORITARIO)
    re.compile(r"_(\d+)_US", re.IGNORECASE),         # _50_US
    re.compile(r"_(\d+)US[_\.]", re.IGNORECASE),     # _50US_ o _50US.
    re.compile(r"TE_?(\d+)", re.IGNORECASE),         # fallback genérico
    re.compile(r"echo_?(\d+)", re.IGNORECASE),
]


def _extract_te_us(filename: str) -> Optional[float]:
    for pat in _TE_PATTERNS:
        m = pat.search(filename)
        if m:
            return float(m.group(1))
    return None


def _load_npy_series(series_dir: Path) -> Tuple[np.ndarray, np.ndarray]:
    """
    Lee la serie desde `numpy/complex[_alineadas]/` — Etapa 3 del runbook.

    El complejo crudo lleva la magnitud en su módulo. Está en unidades físicas
    (~1e-6), no en cuentas 16-bit, y esa diferencia de seis órdenes de magnitud
    es la que rompió el tricomponente en su día: todo umbral absoluto deja de
    significar lo mismo. Aquí se devuelve tal cual y la normalización se hace
    en `_escalar_a_cuentas`, antes de calcular la máscara.
    """
    npys = sorted(series_dir.glob("*.npy"))
    if not npys:
        raise T2PixelError(f"No hay NPYs en: {series_dir}")

    images, te_list = [], []
    for p in npys:
        te = _extract_te_us(p.name)
        if te is None:
            continue
        datos = np.load(str(p))
        img = np.abs(datos) if np.iscomplexobj(datos) else datos.astype(np.float64)
        images.append(img.astype(np.float64))
        te_list.append(te)

    if len(images) < 4:
        raise T2PixelError(
            f"Se requieren >=4 TEs distintos para ajuste pixel-wise "
            f"(encontrados: {len(te_list)})"
        )

    order = np.argsort(te_list)
    images = [images[i] for i in order]
    te_sorted = np.array([te_list[i] for i in order], dtype=np.float64)
    return np.stack(images, axis=-1), te_sorted


def _load_series(series_dir: Path) -> Tuple[np.ndarray, np.ndarray]:
    """Carga la serie del formato que sea. NPY si la carpeta los tiene, si no PNG."""
    if any(series_dir.glob("*.npy")):
        return _load_npy_series(series_dir)
    return _load_png_series(series_dir)


def _escalar_a_cuentas(signal: np.ndarray) -> Tuple[np.ndarray, float]:
    """
    Lleva la serie a una escala comparable a la de un uint16.

    POR QUE
    -------
    El resto del modulo esta pensado en CUENTAS: `threshold_snr` compara contra
    valores de ~1e4 y el fitter Rician recibe un sigma en esas unidades. El NPY
    viene en unidades fisicas (~1e-6). Sin reescalar, cada umbral absoluto pasa
    a significar algo distinto — exactamente el problema que rompio el
    tricomponente al migrar.

    Se escala para que el maximo quede en 50000: dentro del rango uint16 y con
    headroom, de modo que los umbrales existentes sigan significando lo mismo.

    OJO CON LA CONFUSION FACIL: esto es UN factor para TODA la serie, asi que
    las razones entre ecos —de donde sale T2— quedan intactas. NO tiene nada
    que ver con el `echo_scale_factor`, que es un factor POR ECO y por eso si
    destruye el decaimiento.

    Si la serie ya viene en cuentas (PNG), no se toca.

    Returns:
        (signal_escalada, factor_aplicado)
    """
    maximo = float(np.nanmax(signal)) if signal.size else 0.0
    if not np.isfinite(maximo) or maximo <= 0 or maximo > 100.0:
        return signal, 1.0
    factor = 50_000.0 / maximo
    logger.info(
        "Serie en unidades fisicas (max=%.3e): se escala x%.3e para que los "
        "umbrales en cuentas sigan siendo validos.", maximo, factor,
    )
    return signal * factor, factor


def _load_png_series(series_dir: Path) -> Tuple[np.ndarray, np.ndarray]:
    """
    Lee todos los PNGs 16-bit de la carpeta y los apila en (Ny, Nx, Ne) float64,
    ordenados ascendente por TE extraído del nombre. Retorna también el vector
    TE (Ne,) en µs.
    """
    pngs = sorted(series_dir.glob("*.png"))
    if not pngs:
        raise T2PixelError(f"No hay PNGs en: {series_dir}")

    images = []
    te_list = []
    for p in pngs:
        te = _extract_te_us(p.name)
        if te is None:
            continue
        img = cv2.imread(str(p), cv2.IMREAD_UNCHANGED)
        if img is None:
            raise T2PixelError(f"No se pudo leer: {p.name}")
        if img.dtype != np.uint16:
            raise T2PixelError(
                f"PNG no es uint16 (dtype={img.dtype}): {p.name}"
            )
        images.append(img.astype(np.float64))
        te_list.append(te)

    if len(images) < 4:
        raise T2PixelError(
            f"Se requieren ≥4 TEs distintos para ajuste pixel-wise (encontrados: {len(te_list)})"
        )

    order = np.argsort(te_list)
    images = [images[i] for i in order]
    te_sorted = np.array([te_list[i] for i in order], dtype=np.float64)
    signal = np.stack(images, axis=-1)  # (Ny, Nx, Ne)
    return signal, te_sorted


def _load_anatomy_first_te(aligned_dir: Path) -> np.ndarray:
    """Lee el primer TE de `magnitude_alineadas/` como referencia anatómica (uint16)."""
    pngs = sorted(aligned_dir.glob("*.png"))
    if not pngs:
        raise T2PixelError(f"No hay PNGs en: {aligned_dir}")
    te_list = [(_extract_te_us(p.name), p) for p in pngs]
    te_list = [(t, p) for t, p in te_list if t is not None]
    if not te_list:
        raise T2PixelError(f"No se pudo extraer TE de los nombres en {aligned_dir}")
    te_list.sort(key=lambda x: x[0])
    first_png = te_list[0][1]
    img = cv2.imread(str(first_png), cv2.IMREAD_UNCHANGED)
    if img is None or img.dtype != np.uint16:
        raise T2PixelError(f"Anatomía no es uint16: {first_png.name}")
    return img.astype(np.uint16)


def _load_aligned_series(aligned_dir: Path) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Carga la serie (NPY o PNG) + la anatomía del primer eco.

    La anatomía se usa sólo para VER (overlays, previews), así que se normaliza
    a uint16 aunque venga de NPY: para mirar una imagen, el rango de cuentas es
    mejor que las unidades físicas.
    """
    signal, te_sorted = _load_series(aligned_dir)
    primero = signal[:, :, 0]
    maximo = float(np.nanmax(primero)) if primero.size else 0.0
    if maximo > 0 and maximo <= 100.0:          # viene de NPY, en unidades físicas
        primero = primero * (50_000.0 / maximo)
    anatomy = np.clip(primero, 0, 65535).astype(np.uint16)
    return signal, te_sorted, anatomy


def _load_cortical_mask(seg_id: str, expected_shape: Tuple[int, int]) -> np.ndarray:
    """Carga `mask_cortical.npy` y valida shape vs imagen."""
    seg_dir = resolve_job_path(seg_id)
    if seg_dir is None:
        raise T2PixelSegmentationNotFoundError(
            f"Segmentación '{seg_id}' no encontrada en {MAPAS_T2_DIR}"
        )
    mask_path = seg_dir / "mask_cortical.npy"
    if not mask_path.exists():
        raise T2PixelSegmentationNotFoundError(
            f"mask_cortical.npy no existe en {seg_dir}"
        )
    mask = np.load(mask_path)
    if mask.shape != expected_shape:
        raise T2PixelError(
            f"mask_cortical shape={mask.shape} != imagen {expected_shape}. "
            "La segmentación es incompatible con esta reconstrucción."
        )
    return mask.astype(bool)


def _compute_valid_mask(
    signal: np.ndarray,
    mask_cortical: np.ndarray,
    threshold_snr: float,
) -> Tuple[np.ndarray, float]:
    """
    Combina `mask_cortical` con un filtro SNR del primer eco.
    Retorna `(valid_mask, noise_std)`.
    """
    first_echo = signal[:, :, 0]
    bg = first_echo < np.percentile(first_echo, 5)
    if bg.sum() < 10:
        # Casi todos los píxeles son altos — usar SD global
        noise_std = float(np.std(first_echo) * 0.1)
    else:
        noise_std = float(np.std(first_echo[bg])) or 1.0
    if os.getenv("MRI_SHARED_SRC") and first_echo.dtype in (np.float32, np.float64):
        from app.core.julia_worker import execute
        # Match the original dtype and strict threshold even at an SNR boundary.
        pixels = first_echo[mask_cortical]
        valid_mask = np.zeros_like(mask_cortical, dtype=bool)
        if pixels.size:
            valid_mask[mask_cortical] = execute(
                "snr", np.r_[float(noise_std), float(threshold_snr), float(first_echo.itemsize), pixels],
                pixels.size).astype(bool)
        return valid_mask, noise_std
    snr = first_echo / max(noise_std, 1e-8)
    valid_mask = (snr > threshold_snr) & mask_cortical
    return valid_mask, noise_std


# ── Ajuste pixel-wise con el módulo C-V ──────────────────────────────────────


def fit_pixels(
    signal: np.ndarray,          # (Ny, Nx, Ne) float64
    te_us: np.ndarray,           # (Ne,) float64
    valid_mask: np.ndarray,      # (Ny, Nx) bool — píxeles a ajustar
    noise_std: float,            # σ del ruido del fondo (Rician)
    modelo: str = "mono",        # "mono" | "mono-fat"
    downsampling: int = 1,
    start_shift: float = 0.,
) -> Dict[str, object]:
    """
    Ajuste T2* pixel-wise sobre `valid_mask`. Núcleo compartido entre:
      - `run_t2_no_separation`         (máscara = cortical ∩ SNR de un seg_id)
      - `run_t2_on_separated_series`   (máscara = cortical ∩ SNR sobre serie W/F)
      - `/pixel-analysis` (Etapa 3)    (máscara arbitraria del módulo de segmentación)

    Envía lotes de curvas completas al motor Rician de Julia. Píxeles fuera de la máscara → NaN;
    dentro pero que no convergen → NaN + flag en `converged_map`.

    Retorna dict con los mapas (Ny,Nx) y contadores. `fat_fraction_map` es None
    salvo modelo == "mono-fat".
    """
    Ny, Nx, Ne = signal.shape

    # ── Compensación del TR variable — TEMPORAL, se quita al cerrar el estudio ──
    #
    # El protocolo en uso se adquirió con un generador que encogía el TR al subir
    # el TE (`TR = 58.040 ms − TE` en vez de 60 ms fijos). Eso mete saturación T1
    # CRECIENTE con el eco, que el ajuste absorbe como decaimiento y devuelve un
    # T2* corto: hasta un 32 % de pérdida en el último eco sin que el T2*
    # intervenga.
    #
    # Se corrige aquí, en el único punto por el que pasan las TRES rutas
    # pixel-wise (`run_t2_no_separation`, `run_t2_on_separated_series` y
    # `/pixel-analysis`), para no tener que tocar cada una.
    #
    # La secuencia YA está arreglada (commit 192470b). En cuanto se adquiera con
    # ella, esta corrección sobra y hay que desactivarla — pasaría a inflar el
    # T2* justo lo que hoy lo desinfla. Ver `src/saturacion_tr.py`, sección
    # "CÓMO DESHACERLO": es poner una bandera a False.
    signal = corregir_senal(te_us, signal)
    logger.info("fit_pixels: %s", descripcion_saturacion())

    # DataFrame base mínimo para reusar el módulo científico C-V (una copia por píxel).
    base_df = pd.DataFrame({
        "TE": te_us,
        "Promedio": np.zeros(Ne),               # se sobrescribe por píxel
        "STD Ruido": np.full(Ne, noise_std),    # ruido global del fondo
    })

    T2_map = np.full((Ny, Nx), np.nan, dtype=np.float32)
    T2_std_map = np.full((Ny, Nx), np.nan, dtype=np.float32)
    R2_map = np.full((Ny, Nx), np.nan, dtype=np.float32)
    converged_map = np.zeros((Ny, Nx), dtype=bool)
    # Fiabilidad POR PIXEL. `converged` solo dice que el optimizador termino;
    # esto dice si el T2* de ese pixel es una medida o el borde del rango de
    # busqueda. Sin el mapa, una region entera pegada al limite se pinta igual
    # que el resto y el mapa se ve perfectamente sano.
    fiable_map = np.zeros((Ny, Nx), dtype=bool)
    # Sólo se llena cuando modelo == 'mono-fat'; para 'mono' queda en None.
    is_mono_fat = modelo == "mono-fat"
    fat_fraction_map = (
        np.full((Ny, Nx), np.nan, dtype=np.float32) if is_mono_fat else None
    )
    if modelo not in ("mono", "mono-fat"):
        raise T2PixelModelNotImplementedError(modelo)
    if Ne != len(te_us) or valid_mask.shape != (Ny, Nx) or Ne == 0:
        raise T2PixelError("Dimensiones incompatibles de serie, TE y máscara")
    ys, xs = np.where(valid_mask)
    step = max(1, downsampling)
    ys, xs = ys[::step], xs[::step]
    qc = {
        "max_std_relativa": float(os.getenv("T2_QC_MAX_REL_STD", "0.5")),
        "min_r2": float(os.getenv("T2_QC_MIN_R2", "0.8")),
        "min_snr": float(os.getenv("T2_QC_MIN_SNR", "3")),
    }
    flags = np.zeros((Ny, Nx), dtype=np.uint8)
    for start in range(0, len(xs), 8192):
        y, x = ys[start:start+8192], xs[start:start+8192]
        data = np.concatenate(([*qc.values(), Ne, noise_std], te_us, signal[y, x, :].ravel()))
        operation = "qc-" + modelo
        if start_shift:
            operation = "restart-" + operation
            data = np.r_[start_shift,data]
        fits = execute(operation, data, 6*len(x)).reshape(-1, 6)
        flags[y, x] = np.nan_to_num(fits[:, 5]).astype(np.uint8)
        T2_map[y, x], T2_std_map[y, x], R2_map[y, x] = fits[:, :3].T
        converged_map[y, x] = np.isfinite(fits[:, 0])
        fiable_map[y, x] = fits[:, 3] == 1
        if is_mono_fat:
            fat_fraction_map[y, x] = fits[:, 4]
    n_failed = len(xs) - int(converged_map.sum())

    return {
        "T2_map": T2_map,
        "T2_std_map": T2_std_map,
        "R2_map": R2_map,
        "converged_map": converged_map,
        "fiable_map": fiable_map,
        "fat_fraction_map": fat_fraction_map,
        "n_fitted": int(converged_map.sum()),
        # Cuantos pixeles ajustaron pero contra una pared. Es el numero que hay
        # que mirar antes de creerse un mapa.
        "n_en_tope": int(np.count_nonzero(flags & 1)),
        "qc_flags": flags,
        "control_calidad": {
            **qc,
            "version": 2,
            "fiables": int(fiable_map.sum()),
            "no_fiables_convergentes": int((converged_map & ~fiable_map).sum()),
            "motivos_no_excluyentes": {
                key: int(np.count_nonzero(flags & bit))
                for key, bit in (("tope", 1), ("incertidumbre", 2), ("r2", 4), ("snr", 8))
            },
        },
        "n_failed": n_failed,
        "base_df": base_df,
    }


# ── Pipeline principal ───────────────────────────────────────────────────────


def repeated_maps(out_dir, base_fit, signal, te, mask, noise, model, step, count, seed, source=None):
    """Same data and bounds. Vary only the optimizer's starting log T2*."""
    if count<=1:
        return None
    import warnings
    shifts=[0.,*np.random.default_rng(seed).uniform(-1.5,1.5,count-1).tolist()]
    ys,xs=np.where(mask)
    ys,xs=ys[::step],xs[::step]
    samples=[]
    runs=[]
    for i,shift in enumerate(shifts):
        fit=base_fit if not i else fit_pixels(signal,te,mask,noise,modelo=model,downsampling=step,start_shift=shift)
        if i and source is not None:
            _flag_source_decay(fit,source)
        values=fit["T2_map"][ys,xs].copy()
        valid=fit["fiable_map"][ys,xs] & np.isfinite(values)
        values[~valid]=np.nan
        samples.append(values)
        runs.append(dict(start_factor=float(np.exp(shift)),usable=int(valid.sum()),
                         median_us=float(np.median(values[valid])) if valid.any() else None))
    samples=np.asarray(samples)
    np.savez_compressed(out_dir/"T2_runs.npz",x=xs,y=ys,t2_us=samples)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore",RuntimeWarning)
        stats=np.nanpercentile(samples,[25,50,75],axis=0) if len(xs) else np.empty((3,0))
    for key,data in zip(("q25","median","q75","count"),[*stats,np.isfinite(samples).sum(axis=0)]):
        image=np.full(mask.shape,np.nan,dtype=np.float32)
        image[ys,xs]=data
        np.save(out_dir/f"T2_runs_{key}.npy",image)
    medians=[r["median_us"] for r in runs if r["median_us"] is not None]
    summary=dict(seed=seed,runs=runs,quartiles_us=np.percentile(medians,[25,50,75]).tolist() if medians else None)
    (out_dir/"T2_runs.json").write_text(json.dumps(summary,allow_nan=False),encoding="utf8")
    return summary


def run_t2_no_separation(
    job_id: str,
    request,
    manager: T2MapJobManager = t2_job_manager,
) -> None:
    """
    Tarea de fondo: lanza el pipeline pixel-wise completo y actualiza el job.
    Diseñado para ser invocado desde BackgroundTasks de FastAPI.
    """
    manager.mark_running(job_id)
    t_start = time.time()

    try:
        if request.modelo not in ("mono", "mono-fat"):
            raise T2PixelModelNotImplementedError(
                f"Modelo '{request.modelo}' no soportado pixel-wise. "
                "Opciones: 'mono' (Rician puro) | 'mono-fat' (Rician + "
                "contaminación grasa a 0.55 T, Δf=82 Hz, T2_fat=80 ms)."
            )

        _validate_path_components(
            request.date, request.folder, request.algorithm, request.image_type
        )

        # 1. Carpeta alineada (Etapa 3 prerequisito)
        # Fuente resuelta por preferencia (Etapa 2): NPY crudo antes que PNG.
        # Se exige espacio ALINEADO, como siempre: lo que cambia es que ahora se
        # prefiere `numpy/complex_alineadas` (crudo) sobre `png/..._alineadas`.
        # Relajar la exigencia seria otro cambio distinto — ver resolver_serie.
        from app.services.alignment_service import ensure_alignment, get_original_folder
        key=(request.date,request.folder,request.algorithm,request.image_type)
        if get_original_folder(*key).is_dir():
            ensure_alignment(*key)
        aligned_dir = resolver_serie(
            request.date, request.folder, request.algorithm, request.image_type,
            exigir_alineadas=True,
        )
        if not aligned_dir.exists() or not (
            any(aligned_dir.glob("*.npy")) or any(aligned_dir.glob("*.png"))
        ):
            raise T2PixelAlignedNotFoundError(
                f"No se encontró serie alineada: {aligned_dir}. Se buscó "
                f"`numpy/complex_alineadas/` y `png/{{tipo}}_alineadas/`. "
                f"Prerequisito: ejecutar POST /api/v1/align antes."
            )

        # 2. Cargar serie + TEs
        signal, te_us, anatomy = _load_aligned_series(aligned_dir)
        # Antes de la mascara: `threshold_snr` esta en cuentas y el ruido se
        # deriva de la propia senal, asi que escalar aqui deja todo consistente.
        signal, _factor_escala = _escalar_a_cuentas(signal)
        Ny, Nx, Ne = signal.shape
        logger.info(
            "T2 pixel-wise job=%s — signal=%sx%sx%s, TEs=%s",
            job_id, Ny, Nx, Ne, te_us.tolist(),
        )

        # 3. Máscara cortical (Etapa 4 prerequisito)
        mask_cortical = _load_cortical_mask(request.segmentation_id, (Ny, Nx))

        # 4. Máscara SNR ∩ cortical
        valid_mask, noise_std = _compute_valid_mask(
            signal, mask_cortical, request.threshold_snr
        )

        # 5-6. Ajuste pixel-wise (núcleo compartido `fit_pixels` — Etapa 2).
        #      Sólo se persiste `fat_fraction_map` cuando modelo == 'mono-fat'.
        is_mono_fat = request.modelo == "mono-fat"
        fit_res = fit_pixels(
            signal, te_us, valid_mask, noise_std,
            modelo=request.modelo, downsampling=request.downsampling,
        )
        T2_map           = fit_res["T2_map"]
        T2_std_map       = fit_res["T2_std_map"]
        R2_map           = fit_res["R2_map"]
        converged_map    = fit_res["converged_map"]
        fat_fraction_map = fit_res["fat_fraction_map"]
        n_fitted         = fit_res["n_fitted"]
        n_failed         = fit_res["n_failed"]

        # 7. Persistir a disco — layout JERÁRQUICO {date}/{folder}/{job_id}/
        out_dir = build_job_path(job_id, request.date, request.folder)
        out_dir.mkdir(parents=True, exist_ok=True)
        repeat_info=repeated_maps(out_dir,fit_res,signal,te_us,valid_mask,noise_std,request.modelo,
                                  request.downsampling,getattr(request,"repeats",1),getattr(request,"seed",42))
        np.save(out_dir / "T2_map.npy", T2_map)
        np.save(out_dir / "T2_std_map.npy", T2_std_map)
        np.save(out_dir / "R2_map.npy", R2_map)
        np.save(out_dir / "valid_mask.npy", valid_mask)
        np.save(out_dir / "converged_map.npy", converged_map)
        np.save(out_dir / "fiable_map.npy", fit_res["fiable_map"])
        if is_mono_fat:
            np.save(out_dir / "fat_fraction_map.npy", fat_fraction_map)

        # 8. Preview (sólo mapa) y overlay (mapa + anatomía), encuadrados en la
        #    máscara: la segmentación si existe, si no los píxeles ajustados.
        preview_path = out_dir / "T2_map.png"
        overlay_path = out_dir / "T2_overlay.png"
        recorte = recorte_de_segmentacion(request.segmentation_id, (Ny, Nx), valid_mask)
        generate_preview_png(T2_map, valid_mask, preview_path, recorte=recorte)
        vmin, vmax = auto_vmin_vmax(T2_map, valid_mask)
        generate_overlay(
            T2_map, anatomy, valid_mask, overlay_path,
            vmin_us=vmin, vmax_us=vmax, recorte=recorte,
        )

        # 9. metadata.json
        elapsed = time.time() - t_start
        meta = {
            "motor_ajuste": "Julia",
            "repetitions": repeat_info,
            "control_calidad": fit_res["control_calidad"],
            "backend_julia": os.getenv("JULIA_BACKEND", "cpu"),
            "job_id": job_id,
            "tipo": "t2_no_separation",
            "created_at": datetime.now(tz=TIMEZONE).isoformat(),
            "elapsed_s": round(elapsed, 2),
            "input": {
                "date": request.date,
                "folder": request.folder,
                "algoritmo": request.algorithm.lower(),
                "image_type": request.image_type.lower(),
                "te_us_list": te_us.tolist(),
                # De que espacio salio el calculo. Sin esto, un mapa sobre PNG y
                # otro sobre NPY se mezclan sin poder distinguirlos, y no son
                # comparables en el rango de T2 largo (ver fuente_datos.py).
                "fuente": describir_fuente(aligned_dir),
            },
            "params": {
                "modelo": request.modelo,
                "threshold_snr": request.threshold_snr,
                "downsampling": request.downsampling,
                "noise_std": noise_std,
                # Parámetros físicos fijos del modelo mono-fat (sólo informativos
                # para 'mono'; útiles para el frontend cuando modelo == 'mono-fat').
                "delta_f_hz_055T": 82.0,
                "t2_fat_fixed_us": 80_000.0 if is_mono_fat else None,
                "out_of_phase_first_ms": 6.1,
            },
            "refs": {
                "segmentation_ref": request.segmentation_id,
                "wf_ref": None,
            },
            "files": {
                "t2_map":    "T2_map.npy",
                "t2_std":    "T2_std_map.npy",
                "r2":        "R2_map.npy",
                "mask":      "valid_mask.npy",
                "converged": "converged_map.npy",
                "fiable": "fiable_map.npy",
                "preview":   "T2_map.png",
                "overlay":   "T2_overlay.png",
                **({"fat_fraction": "fat_fraction_map.npy"} if is_mono_fat else {}),
            },
            "stats": {
                "n_pixels_cortical": int(mask_cortical.sum()),
                "n_pixels_valid":    int(valid_mask.sum()),
                "n_pixels_fitted":   n_fitted,
                "n_pixels_failed":   n_failed,
                "vmin_us":           vmin,
                "vmax_us":           vmax,
            },
            # Con qué encuadre se pintaron la vista previa y el overlay al
            # calcular el mapa, y qué caja de la imagen original ocupan.
            "imagenes": _encuadre_de_imagenes(recorte),
        }
        (out_dir / "metadata.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        # Persistencia opcional en Parse (Etapa 10)
        parse_oid = None
        try:
            from app.services import parse_service as _ps
            parse_oid = _ps.save_t2_map(job_id, meta, serie=None)
        except Exception:
            pass

        # 10. Marcar job COMPLETED
        manager.mark_completed(
            job_id,
            t2_map_url=public_file_url(out_dir, "T2_map.npy"),
            fiable_url=public_file_url(out_dir, "fiable_map.npy"),
            fat_fraction_url=public_file_url(out_dir, "fat_fraction_map.npy") if is_mono_fat else None,
            t2_std_url=public_file_url(out_dir, "T2_std_map.npy"),
            r2_url=public_file_url(out_dir, "R2_map.npy"),
            mask_url=public_file_url(out_dir, "valid_mask.npy"),
            preview_url=public_file_url(out_dir, "T2_map.png"),
            overlay_url=public_file_url(out_dir, "T2_overlay.png"),
            n_pixels_fit=n_fitted,
            n_pixels_failed=n_failed,
            elapsed_s=round(elapsed, 2),
            parse_object_id=parse_oid,
        )

    except Exception as exc:
        logger.exception("Job T2 %s falló: %s", job_id, exc)
        manager.mark_failed(job_id, error=str(exc))


# ── Pipeline generalizado para Etapa 7 (water-only / fat-only) ────────────────


def _cargar_serie_separada(series_dir: Path, serie: str) -> Dict[str, object]:
    """
    Lee una serie separada (only_water / only_fat) y deja constancia de cómo se leyó.

    Prefiere los `.npy` float32 por eco que escribe la Etapa 6 (`_load_series`):
    son la amplitud exacta del modelo. Si la separación es anterior a ese formato
    sólo hay PNG 16-bit, y se lee eso —cuantizado y reescalado a [0, 65535] con
    un rango distinto por serie— igual que siempre.

    Los TE no se aceptan a ciegas: si la carpeta trae `series.json`, los TE
    extraídos de los nombres de archivo tienen que coincidir con los TE
    registrados. Un descriptor que dijera una cosa y archivos otra sería peor
    que no tener descriptor.

    Returns:
        signal (Ny,Nx,Ne) float64 ya escalada a cuentas, te_us (Ne,), y un dict
        `lectura` para la metadata.
    """
    if not series_dir.exists():
        raise T2PixelError(
            f"Serie '{serie}' no encontrada: {series_dir}. "
            f"Prerequisito: ejecutar POST /api/v1/wf-separation (Etapa 6) antes."
        )
    hay_npy = any(series_dir.glob("*.npy"))
    if not hay_npy and not any(series_dir.glob("*.png")):
        raise T2PixelError(
            f"Serie '{serie}' vacía (sin .npy ni .png): {series_dir}. "
            f"Prerequisito: ejecutar POST /api/v1/wf-separation (Etapa 6) antes."
        )

    formato_leido = "npy" if hay_npy else "png"
    signal, te_us = _load_series(series_dir)
    signal, factor_escala = _escalar_a_cuentas(signal)

    descriptor = leer_descriptor_serie(series_dir)
    te_descriptor: Optional[List[float]] = None
    if descriptor is not None and isinstance(descriptor.get("te_us"), list):
        te_descriptor = [float(t) for t in descriptor["te_us"]]
        leidos = [float(t) for t in te_us]
        if len(te_descriptor) != len(leidos) or any(
            abs(a - b) > 1e-6 for a, b in zip(te_descriptor, leidos)
        ):
            raise T2PixelError(
                f"Los TE de los archivos de '{series_dir.name}' ({leidos}) no "
                f"coinciden con los de {SERIES_DESCRIPTOR} ({te_descriptor}). "
                f"La serie y su descriptor están desincronizados."
            )

    dtype_serie = None
    if hay_npy:
        dtype_serie = str(np.load(str(sorted(series_dir.glob("*.npy"))[0])).dtype)

    lectura: Dict[str, object] = {
        "formato": formato_leido,
        "dtype": dtype_serie,
        "factor_escala": factor_escala,
        "n_archivos": int(len(te_us)),
        # Procedencia registrada junto a los ecos (None si la separación es
        # anterior al descriptor).
        "series_json": (
            {
                "wf_id": descriptor.get("wf_id"),
                "origen": descriptor.get("origen"),
                "r2_compartido": descriptor.get("r2_compartido"),
                "unidades": descriptor.get("unidades"),
            }
            if descriptor is not None else None
        ),
    }
    return {"signal": signal, "te_us": te_us, "lectura": lectura}


def _trazabilidad_r2_origen(
    wf_id: str, T2_map: np.ndarray, converged_map: np.ndarray,
) -> Optional[Dict[str, object]]:
    """
    Lleva cada T2* ajustado sobre una serie separada hasta el R2* de hmrGC del
    que nació esa serie.

    La serie es `|W|·exp(−R2*·TE)` (agua) o lo mismo por el espectro de grasa, con
    el R2* del mapa `R2s_s_inv.npy` del job de separación. Para cada píxel ajustado
    se compara el T2* obtenido con `1/R2*` de origen:

      · sobre agua deberían coincidir casi exactamente —el ajuste mono re-deriva
        el R2* que otro método ya estimó, no mide uno nuevo—;
      · sobre grasa no, porque la serie lleva la envolvente multi-pico.

    None si el job de separación o su mapa R2* ya no existen: la trazabilidad es
    un dato añadido, nunca un requisito para ajustar.
    """
    wf_dir = resolve_job_path(wf_id)
    r2s_path = wf_dir / "R2s_s_inv.npy" if wf_dir is not None else None
    if r2s_path is None or not r2s_path.exists():
        return None
    try:
        R2s = np.load(r2s_path).astype(np.float64)
    except Exception:
        return None
    if R2s.shape != T2_map.shape:
        return None

    ajustado = converged_map & np.isfinite(T2_map)
    r2s_px = R2s[ajustado]
    t2_px = T2_map[ajustado].astype(np.float64)
    con_r2s = r2s_px > 0
    t2_origen = np.full(r2s_px.shape, np.nan)
    t2_origen[con_r2s] = 1e6 / r2s_px[con_r2s]          # µs
    dif = np.abs(t2_px[con_r2s] - t2_origen[con_r2s]) / t2_origen[con_r2s] * 100.0

    # La rejilla de R2* de hmrGC, si la Etapa 6 la registró.
    rejilla = _modelo_serie_del_job(wf_id) or {}
    rejilla = rejilla.get("rejilla_r2s_hmrgc") or {}

    paso = float(rejilla.get("r2s_paso_s_inv") or 0.0) or None
    rango = rejilla.get("r2s_rango_s_inv")
    traza: Dict[str, object] = {
        "mapa_r2s_origen": f"{wf_id}/R2s_s_inv.npy",
        "n_ajustados": int(ajustado.sum()),
        # R2* = 0 en el mapa de origen: la serie es plana y no tiene T2* de
        # origen con qué comparar.
        "n_r2s_cero": int((~con_r2s).sum()),
    }
    if con_r2s.any():
        traza["r2s_origen_s_inv"] = {
            "min": float(r2s_px[con_r2s].min()),
            "max": float(r2s_px[con_r2s].max()),
        }
        traza["t2_origen_us"] = {
            "min": float(np.nanmin(t2_origen)),
            "max": float(np.nanmax(t2_origen)),
        }
        traza["dif_relativa_t2_vs_inverso_r2s_pct"] = {
            "mediana": float(np.median(dif)),
            "p95": float(np.percentile(dif, 95)),
            "max": float(dif.max()),
        }
    if paso:
        # Píxeles en el primer nodo distinto de cero: el T2* equivalente más
        # largo que la rejilla de hmrGC puede representar.
        techo = (float(rango[0]) if rango else 0.0) + paso
        traza["n_en_techo_rejilla"] = int(np.sum(np.isclose(r2s_px, techo, atol=1e-6)))
        traza["t2_techo_rejilla_us"] = 1e6 / techo
    return traza


def _flag_source_decay(fit_res, r2s):
    """No finite relaxation time exists for nonpositive source R2*."""
    ok = fit_res["converged_map"]
    if r2s.shape != ok.shape:
        raise T2PixelError("R2* de origen y mapa con dimensiones distintas")
    invalid = ok & (~np.isfinite(r2s) | (r2s <= 0))
    reliable = fit_res["fiable_map"]
    reliable[invalid] = False
    fit_res["qc_flags"][invalid] |= 16
    qc = fit_res["control_calidad"]
    qc.update(version=3, fiables=int(reliable.sum()),
              no_fiables_convergentes=int((ok & ~reliable).sum()))
    qc["motivos_no_excluyentes"]["r2s_origen_no_positivo"] = int(invalid.sum())


def run_t2_on_separated_series(
    job_id: str,
    series_dir: Path,                 # {MAPAS_T2_DIR}/{wf_id}/only_water/  o  /only_fat/
    aligned_dir: Path,                 # {RESULTS_DIR}/.../magnitude_alineadas/ (para anatomía)
    segmentation_id: str,
    wf_id: str,
    serie: str,                        # "water" | "fat"
    modelo: str,
    threshold_snr: float,
    date: str,
    folder: str,
    algorithm: str,
    image_type: str,
    manager: T2MapJobManager = t2_job_manager,
    repeats: int = 1, seed: int = 42,
) -> None:
    """
    Pipeline pixel-wise sobre una serie ya separada (water-only o fat-only).
    Comparte la lógica de Etapa 5 pero:
      - La serie viene de `{MAPAS_T2_DIR}/{wf_id}/only_{serie}/`: `.npy` float32
        por eco si la Etapa 6 los escribió, si no los PNG 16-bit (separaciones
        anteriores) con la normalización global aplicada en Etapa 6.
      - La anatomía para el overlay sigue viniendo de `magnitude_alineadas/`
        (primer TE) — esto garantiza que water/fat/total se comparen sobre la
        MISMA referencia anatómica visual.
      - La máscara cortical es la MISMA usada en Etapa 5/6 (segmentation_id).

    OJO A QUÉ SE AJUSTA. La serie no es de ecos medidos: la reconstruye hmrGC con
    un R2* compartido —un solo valor por píxel, el mismo para el agua y la
    grasa—. El ajuste mono no produce por tanto un T2* independiente de cada
    componente. Queda por escrito en la metadata (`modelo_serie`) y cada T2* se
    lleva hasta su R2* de origen (`stats.trazabilidad_r2_origen`).
    """
    manager.mark_running(job_id)
    t_start = time.time()

    try:
        if modelo != "mono":
            raise T2PixelModelNotImplementedError(
                f"Modelo '{modelo}' no implementado en pipeline pixel-wise. "
                f"Sólo 'mono' está soportado."
            )

        # Cargar serie: .npy flotante si la hay, si no PNG (ver _cargar_serie_separada)
        cargada = _cargar_serie_separada(series_dir, serie)
        signal = cargada["signal"]
        te_us = cargada["te_us"]
        lectura = cargada["lectura"]
        Ny, Nx, Ne = signal.shape

        # Anatomía SIEMPRE desde magnitude_alineadas/ (misma referencia para los 3 mapas)
        anatomy = _load_anatomy_first_te(aligned_dir)
        if anatomy.shape != (Ny, Nx):
            raise T2PixelError(
                f"Anatomía shape {anatomy.shape} != serie {(Ny, Nx)}. "
                f"Posible mismatch entre wf_id y date/folder/algoritmo."
            )

        # Máscara cortical (misma que Etapas 5 y 6 — garantiza comparabilidad 1:1)
        mask_cortical = _load_cortical_mask(segmentation_id, (Ny, Nx))

        # Máscara SNR ∩ cortical
        valid_mask, noise_std = _compute_valid_mask(
            signal, mask_cortical, threshold_snr
        )

        # Ajuste pixel-wise (núcleo compartido `fit_pixels` — sólo modelo mono aquí)
        fit_res = fit_pixels(signal, te_us, valid_mask, noise_std, modelo="mono")
        source_r2 = series_dir.parent / "R2s_s_inv.npy"
        if source_r2.is_file():
            _flag_source_decay(fit_res, np.load(source_r2))
        T2_map        = fit_res["T2_map"]
        T2_std_map    = fit_res["T2_std_map"]
        R2_map        = fit_res["R2_map"]
        converged_map = fit_res["converged_map"]
        n_fitted      = fit_res["n_fitted"]
        n_failed      = fit_res["n_failed"]

        # Persistir — layout JERÁRQUICO {date}/{folder}/{job_id}/
        out_dir = build_job_path(job_id, date, folder)
        out_dir.mkdir(parents=True, exist_ok=True)
        repeat_info=repeated_maps(out_dir,fit_res,signal,te_us,valid_mask,noise_std,"mono",1,repeats,seed,
                                  np.load(source_r2) if repeats>1 and source_r2.is_file() else None)
        np.save(out_dir / "T2_map.npy", T2_map)
        np.save(out_dir / "T2_std_map.npy", T2_std_map)
        np.save(out_dir / "R2_map.npy", R2_map)
        np.save(out_dir / "valid_mask.npy", valid_mask)
        np.save(out_dir / "converged_map.npy", converged_map)
        np.save(out_dir / "fiable_map.npy", fit_res["fiable_map"])

        # Preview + overlay, encuadrados en la máscara (la segmentación; si no
        # existe, los píxeles ajustados)
        preview_path = out_dir / "T2_map.png"
        overlay_path = out_dir / "T2_overlay.png"
        recorte = recorte_de_segmentacion(segmentation_id, (Ny, Nx), valid_mask)
        generate_preview_png(T2_map, valid_mask, preview_path, recorte=recorte)
        vmin, vmax = auto_vmin_vmax(T2_map, valid_mask)
        generate_overlay(
            T2_map, anatomy, valid_mask, overlay_path,
            vmin_us=vmin, vmax_us=vmax, recorte=recorte,
        )

        # metadata.json
        elapsed = time.time() - t_start
        fuente = describir_fuente(series_dir)
        # El modelo con el que hmrGC reconstruyó la serie, tal como lo registró
        # la Etapa 6 (o el genérico si esa separación es anterior a la marca).
        modelo_serie = _modelo_serie_del_job(wf_id) or modelo_de_serie_separada()
        meta = {
            "motor_ajuste": "Julia",
            "repetitions": repeat_info,
            "control_calidad": fit_res["control_calidad"],
            "backend_julia": os.getenv("JULIA_BACKEND", "cpu"),
            "job_id": job_id,
            "tipo": f"t2_{serie}_on_separation",
            "serie": serie,                          # "water" | "fat"
            "created_at": datetime.now(tz=TIMEZONE).isoformat(),
            "elapsed_s": round(elapsed, 2),
            "input": {
                "date": date,
                "folder": folder,
                "algoritmo": algorithm.lower(),
                "image_type": image_type.lower(),
                "te_us_list": te_us.tolist(),
                "series_dir": str(series_dir.relative_to(Path(MAPAS_T2_DIR))),
                "fuente": fuente,
                # Cómo se leyó la serie en este ajuste: flotante o PNG.
                "lectura_serie": lectura,
            },
            "params": {
                "modelo": modelo,
                "threshold_snr": threshold_snr,
                "noise_std": noise_std,
            },
            "refs": {
                "segmentation_ref": segmentation_id,
                "wf_ref": wf_id,
            },
            # De dónde sale la serie que se ajustó. No es un eco medido: es el
            # modelo de hmrGC evaluado en cada TE, con un R2* compartido.
            "derivado_de": {
                "wf_id": wf_id,
                "mapas": ["water_complex.npy", "fat_complex.npy", "df_hz.npy", "R2s_s_inv.npy"],
                "descriptor": (
                    f"{wf_id}/{series_dir.name}/{SERIES_DESCRIPTOR}"
                    if lectura["series_json"] is not None else None
                ),
            },
            "modelo_serie": modelo_serie,
            "files": {
                "t2_map":    "T2_map.npy",
                "t2_std":    "T2_std_map.npy",
                "r2":        "R2_map.npy",
                "mask":      "valid_mask.npy",
                "converged": "converged_map.npy",
                "fiable": "fiable_map.npy",
                "preview":   "T2_map.png",
                "overlay":   "T2_overlay.png",
            },
            "stats": {
                "n_pixels_cortical": int(mask_cortical.sum()),
                "n_pixels_valid":    int(valid_mask.sum()),
                "n_pixels_fitted":   n_fitted,
                "n_pixels_failed":   n_failed,
                "vmin_us":           vmin,
                "vmax_us":           vmax,
                # Cada T2* hasta el R2* de hmrGC del que nació.
                "trazabilidad_r2_origen": _trazabilidad_r2_origen(
                    wf_id, T2_map, converged_map,
                ),
            },
            # Con qué encuadre se pintaron la vista previa y el overlay al
            # calcular el mapa, y qué caja de la imagen original ocupan.
            "imagenes": _encuadre_de_imagenes(recorte),
        }
        (out_dir / "metadata.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        # Persistencia opcional en Parse (Etapa 10) — serie="water"|"fat"
        parse_oid = None
        try:
            from app.services import parse_service as _ps
            parse_oid = _ps.save_t2_map(job_id, meta, serie=serie)
        except Exception:
            pass

        manager.mark_completed(
            job_id,
            t2_map_url=public_file_url(out_dir, "T2_map.npy"),
            fiable_url=public_file_url(out_dir, "fiable_map.npy"),
            t2_std_url=public_file_url(out_dir, "T2_std_map.npy"),
            r2_url=public_file_url(out_dir, "R2_map.npy"),
            mask_url=public_file_url(out_dir, "valid_mask.npy"),
            preview_url=public_file_url(out_dir, "T2_map.png"),
            overlay_url=public_file_url(out_dir, "T2_overlay.png"),
            n_pixels_fit=n_fitted,
            n_pixels_failed=n_failed,
            elapsed_s=round(elapsed, 2),
            parse_object_id=parse_oid,
        )

    except Exception as exc:
        logger.exception("Job T2-%s %s falló: %s", serie, job_id, exc)
        manager.mark_failed(job_id, error=str(exc))


def _modelo_serie_del_job(wf_id: str) -> Optional[Dict[str, object]]:
    """`modelo_serie` tal como lo registró la Etapa 6 en el job de separación."""
    wf_dir = resolve_job_path(wf_id)
    if wf_dir is None:
        return None
    meta_path = wf_dir / "metadata.json"
    if not meta_path.exists():
        return None
    try:
        modelo = json.loads(meta_path.read_text(encoding="utf-8")).get("modelo_serie")
    except Exception:
        return None
    return modelo if isinstance(modelo, dict) else None
