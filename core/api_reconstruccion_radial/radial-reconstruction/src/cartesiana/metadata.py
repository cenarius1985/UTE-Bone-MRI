"""
Metadata de serie desde el protocolo Phoenix del scan.

Puerto de siemensfile/domain/metadata.py. phoenix_get camina el dict del
protocolo en memoria (acceso puro a datos, sin I/O).

Regla de grosor (del reference):
  - 2D multi-slice: dThickness ES el grosor de cada slice.
  - 3D (un solo asSlice y lPartitions > 1): dThickness es el grosor del
    SLAB; el grosor de cada partición es slab / lImagesPerSlab.
"""

import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


def phoenix_get(scan: dict, *path: str, default: Any = None) -> Any:
    """Acceso seguro a claves anidadas del protocolo Phoenix."""
    value = scan["hdr"].get("Phoenix", {})
    for key in path:
        if not isinstance(value, dict):
            return default
        value = value.get(key)
        if value is None:
            return default
    return value


def _primero(lista: Optional[List[float]]) -> Optional[float]:
    """Primer elemento de una lista Phoenix (alTR/alTE) o None."""
    if isinstance(lista, (list, tuple)) and len(lista) > 0:
        return float(lista[0])
    return None


def metadata_serie(
    scan: dict,
    kspace_shape: tuple,
    zerofill: int = 1,
) -> Dict[str, Any]:
    """Construye la metadata de la serie desde el protocolo Phoenix.

    Args:
        scan:         scan twix seleccionado (con hdr).
        kspace_shape: (línea, canal, columna, slice) ANTES del zerofill.
        zerofill:     factor de zerofill aplicado a (línea, columna) — el
                      PixelSpacing se divide por él.

    Returns:
        dict plano con las claves que consumen los exportadores (PNG/DICOM
        /NPY) y metadata.json: protocolo, TR, TE (ms), pixel_spacing
        [readout, fase] mm, slice_thickness mm, fov, normal del slice,
        is_3d, n_reconstructed_slices.
    """
    n_column = kspace_shape[2]
    n_slice = kspace_shape[3]
    n_line = kspace_shape[0]

    as_slice = phoenix_get(scan, "sSliceArray", "asSlice", default=[]) or []
    s0 = as_slice[0] if as_slice else {}
    is_3d = (
        len(as_slice) <= 1
        and (phoenix_get(scan, "sKSpace", "lPartitions", default=1) or 1) > 1
    )

    if is_3d:
        slab_thickness = float(s0.get("dThickness", 0) or 0)
        n_partitions = int(
            phoenix_get(scan, "sKSpace", "lImagesPerSlab", default=n_slice) or n_slice
        )
        thickness = (
            slab_thickness / n_partitions
            if slab_thickness and n_partitions else 1.0
        )
    else:
        thickness = float(s0.get("dThickness", 1.0) or 1.0)

    fov_readout = float(s0.get("dReadoutFOV", 0) or 0)
    fov_phase = float(s0.get("dPhaseFOV", 0) or 0)
    pixel_readout = (
        fov_readout / (n_column * zerofill) if fov_readout and n_column else 1.0
    )
    pixel_phase = (
        fov_phase / (n_line * zerofill) if fov_phase and n_line else pixel_readout
    )

    tr_us = _primero(phoenix_get(scan, "alTR", default=None))
    te_us = _primero(phoenix_get(scan, "alTE", default=None))
    tr = tr_us / 1000.0 if tr_us is not None else 0.0   # µs → ms
    te = te_us / 1000.0 if te_us is not None else 0.0   # µs → ms

    normal = s0.get("sNormal", {}) or {}

    meta: Dict[str, Any] = {
        "protocol_name": phoenix_get(scan, "tProtocolName", default="Unknown"),
        "tr_ms": tr,
        "te_ms": te,
        "pixel_size": pixel_readout,
        # DICOM PixelSpacing es [entre filas, entre columnas] = [fase, readout]
        "pixel_spacing": [pixel_phase, pixel_readout],
        "slice_thickness": thickness,
        "fov": [fov_readout, fov_phase],
        "slice_normal": [
            float(normal.get("dSag", 0.0) or 0.0),
            float(normal.get("dCor", 0.0) or 0.0),
            float(normal.get("dTra", 0.0) or 0.0),
        ],
        "is_3d": is_3d,
        "n_reconstructed_slices": n_slice,
        "zerofill": zerofill,
    }
    logger.info(
        "Metadata de serie: %s (3D=%s, pixels %.2f×%.2f mm, slices %.2f mm)",
        meta["protocol_name"], is_3d, pixel_phase, pixel_readout, thickness,
    )
    return meta
