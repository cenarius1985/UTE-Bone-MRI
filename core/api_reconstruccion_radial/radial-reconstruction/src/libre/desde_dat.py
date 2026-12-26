"""
Puente .dat → k-space para el módulo LIBRE (etapa O9).

Reutiliza SIN tocarlos el extractor iterativo validado del módulo
cartesiano (`lector_twix` + `construir_kspace`): selección del espacio de
imagen por nº de adquisiciones, separación de stacks por posición MDH,
Partial Fourier 6/8 y 1/2, centrado del readout, averages sumados.

Devuelve la matriz [ky, bobina, kx, slice·frame] MÁS la metadata del
protocolo Phoenix — con eso la huella del asistente pasa de inferir a SABER
(nombre de protocolo, TR/TE, matriz, is_3d).

Alcance v1: .dat CARTESIANOS (localizer, MPRAGE, cine/MOLLI cartesianos —
las familias del motor cartesiano del módulo libre). Los .dat radiales
siguen por su flujo dedicado (carpeta + ktraj): su k-space no es una
matriz y extraerlo como si lo fuera la corrompería.
"""

import logging
from typing import Dict, Optional, Tuple

import numpy as np

from ..cartesiana.kspace import construir_kspace
from ..cartesiana.lector_twix import (
    extraer_adquisiciones,
    leer_twix,
    seleccionar_scan,
)
from ..cartesiana.metadata import phoenix_get

logger = logging.getLogger(__name__)

#: Dims CANÓNICAS de la matriz extraída sobre el array [ky, bobina, kx, S·F].
DIMS_AUTOMATICAS = {"kx": 2, "ky": 0, "bobina": 1, "slice": 3}


def extraer_de_dat(ruta_dat: str) -> Tuple[np.ndarray, Dict]:
    """Extrae el k-space cartesiano de un .dat Siemens.

    Returns:
        (matriz [ky, bobina, kx, slice·frame] complex64, info del twix).

    Raises:
        ValueError: si el .dat no contiene adquisiciones de imagen.
    """
    twix, _headers = leer_twix(ruta_dat)
    scan = seleccionar_scan(twix)
    adquisiciones = extraer_adquisiciones(scan)
    n_line_full = phoenix_get(scan, "sKSpace", "lPhaseEncodingLines")
    kspace = construir_kspace(adquisiciones, n_line_full=n_line_full)

    as_slice = phoenix_get(scan, "sSliceArray", "asSlice", default=[]) or []
    is_3d = (len(as_slice) <= 1
             and (phoenix_get(scan, "sKSpace", "lPartitions", default=1) or 1) > 1)

    def _primero_ms(clave):
        v = phoenix_get(scan, clave, default=None)
        try:
            return float(v[0]) / 1000.0 if v else None
        except (TypeError, ValueError):
            return None

    info = {
        "protocolo": phoenix_get(scan, "tProtocolName", default=""),
        "tr_ms": _primero_ms("alTR"),
        "te_ms": _primero_ms("alTE"),
        "is_3d": bool(is_3d),
        "n_lineas_ky": int(kspace.shape[0]),
        "n_columnas_kx": int(kspace.shape[2]),
        "n_canales": int(kspace.shape[1]),
        "n_slices_o_frames": int(kspace.shape[3]),
        "matriz": [int(kspace.shape[0]), int(kspace.shape[2])],
        "dims_automaticas": dict(DIMS_AUTOMATICAS),
        "fuente": "twix (lector iterativo del módulo cartesiano)",
    }
    logger.info("extraer_de_dat: %s → %s %s", info["protocolo"],
                kspace.shape, "(3D)" if is_3d else "(2D)")
    return kspace.matrix, info
