"""FFT centrada, RMS y Walsh en Julia/CUDA.jl."""
import logging
from typing import Iterable, Optional, Sequence, Tuple

import numpy as np

from ..reconstruccion import ENGINE, operator

logger = logging.getLogger(__name__)

#: Epsilon relativo del denominador del filtro adaptado: estabiliza las
#: zonas con sensitividad ~0 (fondo) que dividirían por cero.
COMB_EPS_REL = 1e-3


def motor() -> str:
    return ENGINE


def _ifftnd_np(kspace: np.ndarray, axes) -> np.ndarray:
    """Ruta numpy (idéntica al reference; respaldo y paridad de tests)."""
    from numpy.fft import fftshift, ifftshift, ifftn

    axes = list(range(kspace.ndim)) if axes is None else list(axes)
    if isinstance(axes, int):
        axes = [axes]
    img = ifftn(ifftshift(kspace, axes=axes), axes=axes, norm="ortho")
    return fftshift(img, axes=axes)


def ifftnd(kspace: np.ndarray, axes: Optional[Iterable[int]] = None) -> np.ndarray:
    """IFFT centrada (ifftshift → ifftn ortho → fftshift) en los ejes dados."""
    axes = tuple(range(kspace.ndim) if axes is None else axes)
    if any(ax >= kspace.ndim or ax < -kspace.ndim for ax in axes):
        raise ValueError(
            "Eje inválido: debe ser menor que la dimensión del k-space.")
    # Dividir sólo por bobina conserva íntegra la codificación kz de los volúmenes grandes.
    if kspace.ndim == 4 and kspace.nbytes > 256 * 1024**2 and all(i % 4 != 1 for i in axes):
        result = np.empty_like(kspace, dtype=np.complex64)
        for ch in range(kspace.shape[1]):
            result[:, ch:ch+1] = operator("ifft", kspace[:, ch:ch+1], axes)
        return result
    return operator("ifft", kspace, axes)


# ── Combinación de bobinas ───────────────────────────────────────────────────

def rms_comb(sig: np.ndarray, axis: int = 1) -> np.ndarray:
    """Combinación RMS (raíz de la media de cuadrados) — baseline `fft`."""
    if axis >= sig.ndim or axis < -sig.ndim:
        raise ValueError(
            f"Eje {axis} inválido para un array de {sig.ndim} dimensiones.")
    if sig.ndim == 4 and sig.nbytes > 256 * 1024**2 and axis == 1:
        return np.concatenate([operator("rms", chunk, [axis])
                               for chunk in np.array_split(sig, min(sig.shape[3], 10), axis=3)], axis=2)
    return operator("rms", sig, [axis])


def reconstruir_imagen(kspace: np.ndarray) -> np.ndarray:
    """Baseline `fft`: IFFT (línea, columna) + RMS de canales → [L, N, S]."""
    logger.info("Reconstruyendo (IFFT + RMS, motor %s)...", motor())
    imagen = ifftnd(kspace, [0, 2])
    imagen = rms_comb(imagen, axis=1)
    logger.info("Forma de la imagen reconstruida: %s", imagen.shape)
    return imagen


# ── SENSE avanzado: sensibilidades Walsh + filtro adaptado ───────────────────

def ventana_hann2d(n_line: int, n_col: int) -> np.ndarray:
    """Ventana Hann separable [n_line, 1, n_col] para el k-space [L,C,N].

    Igual rol que el Hann del radial: la imagen para estimar
    sensibilidades debe ser low-res (suave) o Walsh estima ruido — la
    apodización con anchura completa da justo esa imagen suave. El eje
    canal (dim 1) queda en 1 para transmitir por broadcast.
    """
    def _hann(n):
        return 0.5 * (1.0 - np.cos(2.0 * np.pi * np.arange(n) / max(n - 1, 1)))
    w = np.outer(_hann(n_line), _hann(n_col)).astype(np.float32)
    return w[:, np.newaxis, :]  # [L, 1, N] → broadcast sobre [L, C, N]


def _walsh_sensitivities(coil_low: np.ndarray) -> np.ndarray:
    return operator("walsh", coil_low)


def combinar_slice(coil_low: np.ndarray, coil_full: np.ndarray) -> np.ndarray:
    """Combinación SENSE de UN slice (matched filter, Walsh).

    Args:
        coil_low:  imágenes por bobina desde k-space apodizado [L, C, N]
                   (sólo para ESTIMAR sensibilidades).
        coil_full: imágenes por bobina a resolución completa [L, C, N]
                   (las que se combinan).

    Returns:
        imagen combinada COMPLEJA [L, N]: Σ conj(s)·x / (Σ|s|² + eps),
        con s las Walsh unitarias → equivale a g·ρ (ρ la imagen "plana").
    """
    sens = _walsh_sensitivities(coil_low)                     # [L,C,N]
    num = np.sum(np.conj(sens) * coil_full, axis=1)           # [L,N]
    den = np.sum(np.abs(sens) ** 2, axis=1)                   # [L,N]
    den = den + COMB_EPS_REL * float(den.max())
    return num / np.maximum(den, 1e-30)


#: σ del suavizado gaussiano de la envolvente de bobina, como fracción del
#: FOV (típico en correcciones surface-coil: el perfil de bobina es lento,
#: la anatomía rápida).
ENVOLVENTE_SIGMA_FRACCION = 0.08
#: Piso de la envolvente (no dividir por ~0 en el fondo).
ENVOLVENTE_PISO_FRACCION = 0.05


def normalizar_perfil(
    combinada: np.ndarray,
    coil_low: np.ndarray,
) -> np.ndarray:
    """Corrección de intensidad tipo "prescan normalize" SIN prescan.

    El matched filter con Walsh unitarias devuelve g·ρ, con g el perfil
    total de bobina (periferia atenuada — la limitación declarada del
    reference frente al vendor). El vendor lo corrige con un prescan de
    bobina cuerpo; acá se estima la envolvente desde los PROPIOS datos:
    g_env = gauss(RSS de las imágenes low-res) — a baja resolución y con
    suavizado pesado domina el perfil (lento) sobre la anatomía. La
    salida plana es combinada / g_env, escalada para conservar la media.

    Args:
        combinada: [L, N] compleja (salida de combinar_slice).
        coil_low:  [L, C, N] imágenes low-res (mismo slice).
    """
    from scipy.ndimage import gaussian_filter

    rss_low = np.sqrt(np.sum(np.abs(coil_low) ** 2, axis=1))  # [L,N] ≈ g·|ρ_low|
    sigma = max(ENVOLVENTE_SIGMA_FRACCION * max(rss_low.shape), 1.0)
    env = gaussian_filter(rss_low.astype(np.float32), sigma)
    piso = ENVOLVENTE_PISO_FRACCION * float(env.max()) if env.max() > 0 else 1.0
    env = np.maximum(env, piso)
    env = env / env.mean()  # conserva la escala media de la imagen
    return combinada / env.astype(combinada.dtype)


def combinar_sense(
    kspace: np.ndarray,
    coil_full: np.ndarray,
    on_progreso=None, profile_correction=False, walsh_steps=10,
) -> Tuple[np.ndarray, np.ndarray]:
    """Algoritmo `sense` completo: Walsh + filtro adaptado + corrección de perfil opcional.

    Por slice (las sensibilidades se estiman por slice — el localizer
    mezcla 3 orientaciones y el perfil efectivo de bobina difiere entre
    ellas): IFFT del k-space apodizado → Walsh → matched filter →
    división opcional por la envolvente suave (corrección de intensidad). El coste
    extra por slice es una IFFT 2D + un Walsh + un gaussiano.

    Args:
        kspace:    [L, C, N, S] (con zerofill ya aplicado).
        coil_full: imágenes completas [L, C, N, S] (reutiliza la del fft).
        on_progreso: callback opcional (frac 0-1, mensaje).

    Returns:
        (magnitud [L, N, S] float32, compleja [L, N, S] complex64) — la
        compleja es la imagen combinada (con fase); la magnitud es |plana|.
    """
    n_slices = kspace.shape[3]

    mags, cpxs = [], []
    for s in range(n_slices):
        # Partir de la imagen ya transformada en kz, también para MPRAGE.
        comb, low_rss = operator("cart_sense", coil_full[:, :, :, s], steps=int(walsh_steps))
        plana = normalizar_perfil(comb, low_rss.real[:, None, :]) if profile_correction else comb
        cpxs.append(plana)
        mags.append(np.abs(plana))
        if on_progreso and (s % max(1, n_slices // 10) == 0 or s == n_slices - 1):
            on_progreso((s + 1) / n_slices,
                        f"SENSE: Walsh por slice {s + 1}/{n_slices}")
    logger.info("SENSE combinado: %d slices (Walsh + filtro adaptado + "
                "normalización de perfil)", n_slices)
    return np.stack(mags, axis=-1), np.stack(cpxs, axis=-1)


def corregir_homodyne(kspace: np.ndarray, coil_full: np.ndarray) -> np.ndarray:
    """Corrección HOMODYNE por Partial Fourier (estándar del vendor).

    El zero-fill del PF deja errores de FASE que borran detalle: la
    corrección clásica es x_corr = x_zf · conj(fase(x_low)) con x_low la
    reconstrucción de la porción SIMÉTRICA del k-space (filas adquiridas
    simétricas alrededor del DC). Se detecta PF por eje (filas
    completamente en cero en un extremo) y se corrige por bobina.

    Args:
        kspace:    [L, C, N, S] (eje 0 = ky; eje 3 = slices/kz).
        coil_full: imágenes por bobina del k-space completo (zero-filled).

    Returns:
        imágenes por bobina CORREGIDAS (misma forma que coil_full).
    """
    n_line = kspace.shape[0]
    energias = np.sum(np.abs(kspace) ** 2, axis=(1, 2, 3))  # por fila ky
    filas = np.where(energias > 1e-9 * float(energias.max() or 1.0))[0]
    if len(filas) == 0 or len(filas) >= n_line:
        return coil_full  # muestreo completo: no hay PF que corregir
    centro = int(np.argmax(energias))  # fila del DC (CenterLin+offset)
    lo, hi = int(filas.min()), int(filas.max())
    # mayor bloque simétrico alrededor del DC totalmente adquirido
    sym_lo = max(lo, 2 * centro - hi)
    sym_hi = min(hi, 2 * centro - lo)
    if sym_hi - sym_lo + 1 < 8:
        return coil_full
    low = np.zeros_like(kspace)
    low[sym_lo:sym_hi + 1] = kspace[sym_lo:sym_hi + 1]
    low_img = ifftnd(low, [0, 2])                    # fase de referencia
    fase = low_img / (np.abs(low_img) + 1e-9 * float(np.abs(low_img).max()))
    logger.info("homodyne: PF %d/%d filas (DC=%d, simétrico %d-%d)",
                len(filas), n_line, centro, sym_lo, sym_hi)
    return coil_full * np.conj(fase)


def zerofill_central(
    kspace: np.ndarray,
    factor: int,
    axes: Sequence[int] = (0, 2),
) -> np.ndarray:
    """Rellena el k-space con ceros alrededor del centro (factor 1 = tal cual).

    Extensión PROPIA (el reference no zerofillea): interpola a matriz
    mayor antes de la IFFT para más muestras por píxel de tejido. Por
    defecto NO se aplica (factor=1 → comportamiento del reference); el
    PixelSpacing del DICOM se ajusta al dividir por el factor.
    """
    if factor <= 1:
        return kspace
    pads = []
    for ax in range(kspace.ndim):
        n = kspace.shape[ax]
        add = n * (factor - 1) if ax in axes else 0
        pads.append((add // 2, add - add // 2))
    return np.pad(kspace, pads, mode="constant")
