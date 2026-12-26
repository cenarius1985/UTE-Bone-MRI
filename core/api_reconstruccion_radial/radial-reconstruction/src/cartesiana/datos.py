"""
Contratos de datos del módulo cartesiano.

Puerto de siemensfile/domain/data.py, reducido a lo que usa este pipeline.
El resto del módulo habla Adquisicion/KSpaceData, nunca objetos twixtools
— así la lógica numérica es testeable sin archivos .dat (mismo patrón de
los tests del reference).
"""

from dataclasses import dataclass
from typing import List, Optional, Tuple

import numpy as np

#: Posición espacial + contadores que identifican UN slice reconstruido:
#: (Sag, Cor, Tra, cSli, cPar) — ver lector_twix.clave_slice.
ClaveSlice = Tuple[float, float, float, int, int]


@dataclass(frozen=True)
class Adquisicion:
    """Una adquisición de imagen (mdb) traducida fuera del formato twix.

    El lector (lector_twix) produce estos registros; la construcción del
    k-space los consume. Ninguna capa toca twixtools salvo el lector.
    """

    #: Línea de phase-encoding (contador cLin del mdb).
    line: int
    #: Clave que asigna la línea a un slice (posición mm + contadores).
    slice_key: ClaveSlice
    #: Datos crudos [canal, columna], complex64.
    data: np.ndarray
    #: CenterLin — línea del DC del k-space (constante del scan).
    center_line: Optional[int] = None
    #: CenterCol — muestra del eco (DC) en el readout.
    center_col: Optional[int] = None


@dataclass
class KSpaceData:
    """Matriz de k-space construida + la distribución de sus slices."""

    #: [línea, canal, columna, slice] complex64.
    matrix: np.ndarray
    #: Una clave por posición del eje slice, en el orden de la matriz.
    slice_keys: List[ClaveSlice]
    #: CenterLin efectivo usado para el mapeo.
    center_line: int
    #: Nº de líneas adquiridas (≤ matrix.shape[0] si hubo Partial Fourier).
    n_lines_acquired: int

    @property
    def shape(self) -> Tuple[int, int, int, int]:
        return self.matrix.shape  # type: ignore[return-value]

    @property
    def n_slices(self) -> int:
        return self.matrix.shape[3]
