"""
Carga de k-spaces inyectables (.npy/.h5/.mat) con mapeo de ejes declarado.

El usuario (o el asistente) declara:
  - dims: rol → índice de eje. Roles: kx, ky, kz, bobina, slice, frame, eco.
  - orden: "C" (numpy, defecto) o "F" — si el archivo se guardó en Fortran
    (MATLAB), los índices que el usuario describe están en orden inverso al
    que numpy reporta: se revertan los índices declarados.
  - dtype_interpretacion:
      "complex"             el array YA es complejo (o float que se respeta)
      "real"                magnitud/real tal cual (se respeta)
      "real_imag_2up"       el ÚLTIMO eje (len 2) separa real/imag → complejo
      "real_imag_interleaved" el último eje intercala [re, im] por muestra

Salida canon: array complex64/float32 con ejes en orden FIJO
[kx, ky, kz, bobina, slice, frame] (ausentes → 1) + tamaños nombrados.
"""

import logging
import os
from typing import Dict, List, Optional, Tuple

import numpy as np

logger = logging.getLogger(__name__)

ROLES = ("kx", "ky", "kz", "bobina", "slice", "frame", "eco")
#: Orden fijo del canon (eco se pliega a frame si ambos vienen).
ORDEN_CANON = ("kx", "ky", "kz", "bobina", "slice", "frame")


def cargar_array(ruta: str) -> Tuple[np.ndarray, Dict]:
    """Carga npy/h5/mat devolviendo (array, meta con claves/source)."""
    ext = os.path.splitext(ruta)[1].lower()
    if ext == ".npy":
        return np.load(ruta, allow_pickle=False), {"fuente": "npy"}
    if ext in (".h5", ".hdf5"):
        import h5py
        with h5py.File(ruta, "r") as f:
            if f.attrs.get("format") in ("epi_blipped_v1", b"epi_blipped_v1"):
                keys = ("Nx","Ny","ADCSamples","AcquiredLines","NumSlices","NumRepetitions",
                        "SliceThickness_mm","SliceGap_mm","TeEffective_ms","TrEffective_ms",
                        "TI_ms","PhaseEncoding","PFEighths","fov_mm")
                epi = {k: f.attrs[k].item() for k in keys}
                shape = tuple(epi[k] for k in ("NumRepetitions","NumSlices","AcquiredLines","ADCSamples"))
                if (f["epi_real"].shape != shape or f["epi_imag"].shape != shape
                        or f["epi_real"].size > 12_000_000 or not epi["PhaseEncoding"]):
                    raise ValueError("epi_signal_shape")
                signal = f["epi_real"][...] + 1j*f["epi_imag"][...]
                return signal, {"fuente": "h5", "epi": epi}
            nombre = sorted(f.keys())[0] if len(f.keys()) == 1 else max(
                f.keys(), key=lambda k: np.prod(f[k].shape) if hasattr(f[k], "shape") else 0)
            arr = np.asarray(f[nombre][...])
            meta = {"fuente": "h5", "dataset": nombre,
                    "datasets": list(f.keys())}
        return arr, meta
    if ext == ".mat":
        from scipy.io import loadmat
        datos = loadmat(ruta)
        candidatos = [(k, v) for k, v in datos.items()
                      if not k.startswith("__") and isinstance(v, np.ndarray)
                      and v.ndim >= 2]
        if not candidatos:
            raise ValueError("el .mat no contiene arrays 2D+")
        # el más grande gana (el k-space, no un vector de trazas)
        k, v = max(candidatos, key=lambda kv: int(np.prod(kv[1].shape)))
        return v, {"fuente": "mat", "variable": k,
                   "variables": [kk for kk, _ in candidatos]}
    raise ValueError(f"formato no soportado: {ext} (use .npy/.h5/.mat)")


def _interpretar_dtype(arr: np.ndarray, modo: str) -> np.ndarray:
    if modo == "complex":
        return arr.astype(np.complex64)
    if modo == "real":
        return arr.astype(np.float32)
    if modo == "real_imag_2up":
        if arr.shape[-1] != 2:
            raise ValueError("real_imag_2up exige último eje == 2")
        return (arr[..., 0] + 1j * arr[..., 1]).astype(np.complex64)
    if modo == "real_imag_interleaved":
        if arr.shape[-1] % 2 != 0:
            raise ValueError("real_imag_interleaved exige último eje par")
        par = arr.reshape(arr.shape[:-1] + (-1, 2))
        return (par[..., 0] + 1j * par[..., 1]).astype(np.complex64)
    raise ValueError(f"dtype_interpretacion desconocida: {modo}")


def canonizar(
    arr: np.ndarray,
    dims: Dict[str, Optional[int]],
    orden: str = "C",
    dtype_interpretacion: str = "complex",
) -> Dict[str, object]:
    """Aplica interpretación de dtype + mapeo de roles → array canon.

    Args:
        dims: {rol: índice de eje} sobre el array INTERPRETADO (post-dtype).
              Con orden="F" los índices se interpretan en orden Fortran
              (se invierten antes de aplicar).

    Returns:
        {"array": canon [kx,ky,kz,bobina,slice,frame], "sizes": {rol: n}}
    """
    arr = _interpretar_dtype(arr, dtype_interpretacion)
    nd = arr.ndim
    idx = {}
    for rol, ax in dims.items():
        if ax is None:
            continue
        if rol not in ROLES:
            raise ValueError(f"rol desconocido: {rol} (válidos: {ROLES})")
        ax = int(ax)
        if orden.upper() == "F":
            ax = nd - 1 - ax
        if not (0 <= ax < nd):
            raise ValueError(f"{rol}: eje {ax} fuera de rango (ndim={nd})")
        idx[rol] = ax

    # Validar roles sin repetir eje
    usados = list(idx.values())
    if len(usados) != len(set(usados)):
        repetidos = [a for a in usados if usados.count(a) > 1]
        raise ValueError(f"ejes repetidos en el mapeo: {sorted(set(repetidos))}")

    # Permuta: ejes declarados en orden canon, luego el resto al final
    declarados = [idx[r] for r in ORDEN_CANON if r in idx]
    resto = [a for a in range(nd) if a not in declarados]
    perm = declarados + resto
    arr = np.transpose(arr, perm)

    # Ejes canon ausentes → 1; los sobrantes se aplanan al ÚLTIMO canon
    # declarado (adyacente a los sobrantes en perm — reshape válido).
    sizes: Dict[str, int] = {}
    pos = 0
    for rol in ORDEN_CANON:
        if rol in idx:
            sizes[rol] = int(arr.shape[pos])
            pos += 1
        else:
            sizes[rol] = 1
    n_decl = len(declarados)
    if resto:
        # fusiona el ÚLTIMO declarado con los sobrantes (adyacentes en perm)
        arr = arr.reshape(arr.shape[:n_decl - 1] + (-1,))
        ult = [r for r in ORDEN_CANON if r in idx][-1]
        sizes[ult] = int(arr.shape[-1])
    arr = arr.reshape([sizes[r] for r in ORDEN_CANON])

    # 'eco' sin 'frame' → frame (serie multi-eco = serie temporal)
    if "frame" not in idx and dims.get("eco") is not None:
        pass  # el eje eco quedó aplanado; se declara frame directamente

    logger.info("canon %s dims=%s", arr.shape, sizes)
    return {"array": np.ascontiguousarray(arr), "sizes": sizes}


def matriz_cartesiana(canon: Dict[str, object]) -> np.ndarray:
    """canon → matriz [ky, bobina, kx, slice·kz, frame] (kz como slices,
    misma aproximación del módulo 12 documentada)."""
    a = canon["array"]  # [kx, ky, kz, bobina, slice, frame]
    # [kx, ky, kz, C, S, F] → [ky, C, kx, kz, S, F] → fusiona kz·S
    m = np.transpose(a, (1, 3, 0, 2, 4, 5))
    ky, c, kx, kz, s, f = m.shape
    return m.reshape(ky, c, kx, kz * s, f)


def por_bobina(canon: Dict[str, object]) -> np.ndarray:
    """canon → [bobina, muestra, frame] (todo eje no-bobina/frame aplanado
    a 'muestra'; la trayectoria define su significado físico)."""
    a = canon["array"]  # [kx, ky, kz, bobina, slice, frame]
    m = np.transpose(a, (3, 0, 1, 2, 4, 5))  # [C, kx, ky, kz, S, F]
    c = m.shape[0]
    f = m.shape[-1]
    return m.reshape(c, -1, f)
