"""
Construcción del k-space cartesiano desde registros de adquisición.

Puerto LITERAL de siemensfile/domain/kspace.py::build_kspace — la lógica
numérica no se toca porque está validada contra el escáner (comparaciones
visuales localizer/MPRAGE del reference). Toda la lógica vive acá y
depende sólo de numpy + los contratos de datos.

Decisiones del reference que se conservan:
  - Partial Fourier 6/8: las líneas no adquiridas quedan en CERO
    (zero-fill, sin homodyne) — desenfoque leve, documentado.
  - Partial Fourier 1/2 entrelazado: si sólo hay líneas pares, las impares
    se interpolan como media de vecinas (elimina el ghost de Nyquist).
  - El readout se centra con un roll circular (CenterCol → columna central).
  - Líneas repetidas en el mismo slice (averages) se SUMAN.
"""

import logging
from collections import defaultdict
from typing import List, Optional

import numpy as np

from .datos import Adquisicion, KSpaceData

logger = logging.getLogger(__name__)


def construir_kspace(
    adquisiciones: List[Adquisicion],
    n_line_full: Optional[int] = None,
) -> KSpaceData:
    """Construye la matriz de k-space [línea, canal, columna, slice].

    Los slices se identifican por su clave (ver lector_twix.clave_slice):
    2D multi-slice, 2D multi-stack (localizer sag+cor+tra) y 3D (cada
    partición como un slice) se procesan IGUAL.

    La dirección de phase-encoding se mapea sobre la matriz completa con
    CenterLin: fila = cLin + (N/2 - CenterLin). Esto resuelve el Partial
    Fourier (las líneas ausentes quedan en cero) sin truncar la banda
    central. N sale de n_line_full (p.ej. lPhaseEncodingLines del
    protocolo) o se infiere como 2*max(CenterLin, cLin_max+1-CenterLin).

    Raises:
        ValueError: si no hay adquisiciones.
    """
    if not adquisiciones:
        raise ValueError("No hay adquisiciones para construir el k-space")

    groups = defaultdict(list)
    for acq in adquisiciones:
        groups[acq.slice_key].append(acq)

    slice_keys = sorted(groups.keys())
    n_slice = len(slice_keys)
    n_line_max = 1 + max(acq.line for acq in adquisiciones)
    n_channel, n_column = adquisiciones[0].data.shape

    center_line = next(
        (a.center_line for a in adquisiciones if a.center_line is not None), None)
    if center_line is None:
        center_line = n_line_max // 2
        n_line_inferred = n_line_max
    else:
        n_line_inferred = 2 * max(center_line, n_line_max - center_line)
    if n_line_full is None or n_line_full < n_line_inferred:
        n_line_full = n_line_inferred
    offset = n_line_full // 2 - center_line

    logger.info(
        "Dimensiones: n_line=%d (adquiridas %d, CenterLin=%d, offset=%d), "
        "n_canal=%d, n_col=%d, n_slice=%d",
        n_line_full, n_line_max, center_line, offset, n_channel, n_column, n_slice,
    )

    matrix = np.zeros([n_line_full, n_channel, n_column, n_slice], dtype=np.complex64)
    slice_index = {key: i for i, key in enumerate(slice_keys)}
    n_repeated = 0
    n_outside = 0
    for key, acqs in groups.items():
        i = slice_index[key]
        for acq in acqs:
            if acq.data.shape != (n_channel, n_column):
                continue
            row = acq.line + offset
            if not (0 <= row < n_line_full):
                n_outside += 1
                continue
            if matrix[row, :, :, i].any():
                n_repeated += 1
            matrix[row, :, :, i] += acq.data
    if n_repeated:
        logger.info("Líneas repetidas acumuladas (averages): %d", n_repeated)
    if n_outside:
        logger.info("Líneas fuera de la matriz (descartadas): %d", n_outside)

    # Partial Fourier 1/2: sólo se adquirieron las líneas PARES. Las impares
    # se rellenan interpolando entre pares vecinas para eliminar el ghost de
    # Nyquist que produce el zero-fill en este patrón entrelazado.
    n_lines = matrix.shape[0]
    if n_lines >= 4 and n_lines % 2 == 0:
        odd_empty = not matrix[1::2].any()
        even_has_data = matrix[0::2].any()
        if odd_empty and even_has_data:
            even_lines = matrix[0::2]
            interpolated = (even_lines[:-1] + even_lines[1:]) / 2
            matrix[1::2] = np.concatenate([interpolated, even_lines[-1:]], axis=0)
            logger.info("Partial Fourier 1/2 detectado: líneas impares interpoladas")

    # Centrado del readout: CenterCol es la muestra del eco (DC). El readout
    # está completamente muestreado, así que un roll circular lleva el DC a
    # n_column//2, como asume la IFFT centrada.
    center_col = next(
        (a.center_col for a in adquisiciones if a.center_col is not None), None)
    if center_col is not None and center_col != n_column // 2:
        matrix = np.roll(matrix, n_column // 2 - center_col, axis=2)
        logger.info("Readout centrado: CenterCol=%d -> %d (roll %d)",
                    center_col, n_column // 2, n_column // 2 - center_col)

    logger.info("Forma del k-space %s", matrix.shape)
    return KSpaceData(
        matrix=matrix,
        slice_keys=slice_keys,
        center_line=center_line,
        n_lines_acquired=n_line_max,
    )
