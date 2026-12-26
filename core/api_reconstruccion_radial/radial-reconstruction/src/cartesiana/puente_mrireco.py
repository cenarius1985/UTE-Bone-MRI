"""
Puente Python↔Julia para el core de reconstrucción **MRIReco.jl**.

El core Julia vive en el contenedor de KomaMRI (`core/api_koma/src/mrireco.jl`,
ruta POST /mrireco/reconstruct) — el MISMO contenedor donde KomaMRI ya corre,
con MRIReco promovida a dependencia directa. Python orquesta y Julia computa:

  1. Este puente escribe el k-space en un staging HDF5 dentro del volumen
     COMPARTIDO entre reconstruction-api y koma-api (/mrireco_staging).
  2. POST HTTP interno contenedor-a-contenedor (mri-net, SIN nginx).
  3. Julia reconstruye con MRIReco (AcquisitionData cartesiano 6D + reco).
  4. Python lee la magnitud de vuelta y la devuelve en la MISMA convención
     que fft/sense ([línea, columna, slice]) para reusar el guardar.py.

La llamada es SÍNCRONA (bloqueante dentro del thread del job, como todo el
servicio) y el staging se limpia siempre en el finally.
"""

import json
import logging
import os
import shutil
import tempfile
import urllib.error
import urllib.request
from typing import Callable, Optional

import numpy as np

logger = logging.getLogger(__name__)

#: URL interna del koma-api (mri-net; no pasa por nginx ni sus timeouts).
KOMA_API_URL = os.environ.get("KOMA_API_URL", "http://koma-api:8007")
#: Volumen compartido con koma-api (montado igual en ambos contenedores).
MRIRECO_STAGING = os.environ.get("MRIRECO_STAGING_DIR", "/mrireco_staging")
#: Timeout del POST (s): el MPRAGE con multiCoil puede tardar minutos.
MRIRECO_TIMEOUT_S = int(os.environ.get("MRIRECO_TIMEOUT_S", "1800"))


def mrireco_disponible(timeout_s: float = 3.0) -> bool:
    """¿El core Julia responde? (para que los tests se salten si no hay koma)"""
    try:
        with urllib.request.urlopen(
            f"{KOMA_API_URL}/health", timeout=timeout_s
        ) as r:
            return r.status == 200
    except Exception:
        return False


def reconstruir_mrireco(
    kspace: np.ndarray,
    is_3d: bool,
    on_progreso: Optional[Callable[[str], None]] = None,
    reco: Optional[str] = None,
) -> np.ndarray:
    """Reconstruye un k-space cartesiano con el core Julia MRIReco.

    Args:
        kspace:  [línea(ky), canal, columna(kx), slice] complex64 — la
                 matriz del construir_kspace, SIN zerofill (MRIReco usa
                 la matriz de encoding real y deduce el Partial Fourier
                 de las entradas no cero).
        is_3d:   False → 3ª dim son slices 2D (localizer; reco multiCoil).
                 True  → codificación 3D (MPRAGE; trayectoria 3D → la IFFT
                 de MRIReco incluye kz, reconstrucción completa).
        on_progreso: callback opcional (mensaje).
        reco:    solver MRIReco explícito; None = el default del core.

    Returns:
        magnitud [línea, columna, slice] float32 (misma convención que
        reconstruir_imagen / combinar_sense).

    Raises:
        RuntimeError: si el core falla o no está accesible.
    """
    def _p(msg: str) -> None:
        logger.info("[mrireco] %s", msg)
        if on_progreso:
            on_progreso(msg)

    if not mrireco_disponible():
        raise RuntimeError(
            f"Core MRIReco no accesible en {KOMA_API_URL}/health "
            "(¿koma-api arriba? ¿volumen compartido montado?)"
        )

    os.makedirs(MRIRECO_STAGING, exist_ok=True)
    staging = tempfile.mkdtemp(prefix="job_", dir=MRIRECO_STAGING)
    try:
        # ── 1. input.h5 en la convención MRIBase [x, y, z|slices, ch, eco, rep]
        # Nuestra matriz es [L(ky), C, N(kx), S] → [N(kx), L(ky), S, C, 1, 1].
        # El complejo viaja como real/imag float32 SEPARADOS (el tipo
        # complejo de HDF5 no es portable entre h5py y HDF5.jl), y —CLAVE—
        # h5py escribe C-order pero HDF5.jl lee column-major: se escriben
        # las dims INVERTIDAS para que Julia lea su orden natural.
        k6 = np.transpose(kspace, (2, 0, 3, 1))[:, :, :, :, np.newaxis, np.newaxis]
        k6_h5 = np.ascontiguousarray(np.transpose(k6, (5, 4, 3, 2, 1, 0)))
        import h5py
        with h5py.File(os.path.join(staging, "input.h5"), "w") as f:
            d = f.create_dataset("kspace_real", data=k6_h5.real.astype(np.float32))
            f.create_dataset("kspace_imag", data=k6_h5.imag.astype(np.float32))
            d.attrs["enc2d"] = not is_3d
        _p(f"staging listo ({k6.shape[0]}×{k6.shape[1]}×{k6.shape[2]} "
           f"×{k6.shape[3]} bobinas, enc2d={not is_3d})")

        # ── 2. POST al core Julia (síncrono, sin nginx en el medio)
        body = json.dumps({
            "staging_dir": staging,
            "enc2d": not is_3d,
            **({"reco": reco} if reco else {}),
        }).encode("utf-8")
        req = urllib.request.Request(
            f"{KOMA_API_URL}/mrireco/reconstruct", data=body,
            headers={"Content-Type": "application/json"}, method="POST")
        _p("reconstruyendo en el core Julia (MRIReco)...")
        with urllib.request.urlopen(req, timeout=MRIRECO_TIMEOUT_S) as r:
            resp = json.loads(r.read().decode("utf-8"))
        if not resp.get("done"):
            raise RuntimeError(f"core MRIReco: {resp.get('error', '?')}")
        _p(f"core Julia OK: shape {resp.get('shape')} con "
           f"{resp.get('reco')} en {resp.get('elapsed_s')} s")

        # ── 3. output.h5: Julia escribe [x(kx), y(ky), slices] column-major
        # → h5py la lee como (slices, y, x). Se transpone de vuelta a
        # [línea(ky), columna(kx), slice] (misma convención que fft/sense).
        with h5py.File(os.path.join(staging, "output.h5"), "r") as f:
            mag = np.asarray(f["magnitude"][...], dtype=np.float32)
        return np.transpose(mag, (1, 2, 0))

    finally:
        shutil.rmtree(staging, ignore_errors=True)
