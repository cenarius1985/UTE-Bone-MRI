"""
Lector twix: traduce un .dat Siemens (VD/VE) a registros Adquisicion.

twixtools supplies Cartesian metadata. MRITwixTools.jl supplies VD/VE samples.

La separación sag/cor/tra del localizer NO usa el orden temporal de los
mdb: cada línea se coloca por sus contadores (cLin) y se agrupa por la
clave de slice = posición espacial SlicePos (mm) + (cSli, cPar):
  - 2D multi-stack (sag+cor+tra): cSli se repite entre stacks, la
    posición en mm los distingue.
  - 3D: todas las particiones comparten la posición del slab, las separa
    cPar.
"""

import logging
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Dict, List, Optional, Tuple

import numpy as np

from .datos import Adquisicion, ClaveSlice

logger = logging.getLogger(__name__)


def leer_twix(ruta_dat: str) -> Tuple[list, List[dict]]:
    """Lee el .dat completo y aplana las cabeceras de cada scan.

    Returns:
        (twix, headers): la lista de scans de twixtools y una lista de
        dicts planos (claves punto: "Phoenix.alTR", ...) — uno por scan.

    Raises:
        ValueError: si el archivo no se puede leer.
    """
    logger.info("Leyendo archivo twix: %s", ruta_dat)
    # Import diferido: twixtools es pesado y así los tests unitarios (y el
    # arranque de la API) pueden usar este módulo sin twixtools instalado.
    from twixtools import read_twix  # noqa: PLC0415

    try:
        twix = read_twix(ruta_dat, parse_pmu=False)
    except Exception as exc:
        raise ValueError(f"No se pudo leer el archivo twix {ruta_dat}: {exc}")
    logger.info("Twix leído. Nº de scans: %d", len(twix))
    headers = [extraer_metadata_recursivo(scan["hdr"]) for scan in twix]
    return twix, headers


def extraer_metadata_recursivo(hdr: dict, prefix: str = "") -> dict:
    """Aplana la cabecera twix anidada a claves punto.

    (El reference usaba pandas.isna; acá basta un chequeo de None/nan de
    numpy — menos dependencias para el mismo resultado.)
    """
    flat: Dict[str, object] = {}
    for key, value in hdr.items():
        new_key = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            flat.update(extraer_metadata_recursivo(value, new_key))
        else:
            try:
                if value is None or (
                    isinstance(value, float) and np.isnan(value)
                ):
                    value = "Unknown"
                flat[new_key] = value
            except Exception:
                flat[new_key] = "Unsupported value"
    return flat


def seleccionar_scan(twix: list) -> dict:
    """Elige el espacio con MÁS adquisiciones de imagen (normalmente twix[1]).

    Evita confiar en un índice fijo: los AdjScan (ruido, dummies) también
    son "scans" y su posición varía entre protocolos.
    """
    def n_images(scan):
        return sum(1 for mdb in scan["mdb"] if mdb.is_image_scan())

    scan = max(twix, key=n_images)
    if n_images(scan) == 0:
        raise ValueError("Ningún espacio contiene adquisiciones de imagen válidas")
    return scan


def clave_slice(mdb) -> ClaveSlice:
    """Clave que asigna un mdb a un slice: (Sag, Cor, Tra, cSli, cPar).

    La posición viene del header del mdb (SliceData.SlicePos, mm, presente
    en cabeceras VD/VE). Si no está disponible queda en cero y separan los
    contadores.
    """
    try:
        pos = mdb.mdh.SliceData.SlicePos
        position = (
            round(float(pos.Sag), 2),
            round(float(pos.Cor), 2),
            round(float(pos.Tra), 2),
        )
    except (AttributeError, TypeError):
        position = (0.0, 0.0, 0.0)
    return (*position, mdb.cSlc, mdb.cPar)  # type: ignore[return-value]


def extraer_adquisiciones(scan: dict) -> List[Adquisicion]:
    """Filtra los mdb de imagen del scan y los traduce a Adquisicion.

    CenterLin/CenterCol son constantes del scan: se toman del primer mdb
    que las exponga.

    Raises:
        ValueError: si el scan no tiene mdb de imagen.
    """
    image_mdbs = [mdb for mdb in scan["mdb"] if mdb.is_image_scan()]
    if not image_mdbs:
        raise ValueError("No hay adquisiciones de imagen en el espacio seleccionado")
    logger.info("Adquisiciones de imagen encontradas: %d", len(image_mdbs))

    samples = None
    scan["signal_reader"] = "twixtools"
    if (os.getenv("DIIA_TWIX_READER", "twix") != "native"
            and all(m.version_is_ve for m in image_mdbs)):
        from ..reconstruccion import _request
        with TemporaryDirectory() as folder:
            offsets = np.asarray([m.mem_pos for m in image_mdbs], dtype=np.int64)
            np.save(Path(folder) / "offsets.npy", offsets)
            result = _request(dict(op="twix", cartesian=True, dir=folder,
                                   source=str(image_mdbs[0].fid.name)))
            samples = np.load(Path(folder) / "raw.npy", allow_pickle=False)
            if samples.shape != (image_mdbs[0].mdh.SamplesInScan,
                                 len(result["ids"]), len(image_mdbs)):
                raise ValueError("VD/VE ADC dimensions / Dimensiones ADC VD/VE")
            scan["signal_reader"] = "MRITwixTools.jl"

    center_line = next(
        (int(mdb.mdh.CenterLin) for mdb in image_mdbs
         if getattr(getattr(mdb, "mdh", None), "CenterLin", None) is not None),
        None,
    )
    center_col = next(
        (int(mdb.mdh.CenterCol) for mdb in image_mdbs
         if getattr(getattr(mdb, "mdh", None), "CenterCol", None) is not None),
        None,
    )
    return [
        Adquisicion(
            line=mdb.cLin,
            slice_key=clave_slice(mdb),
            data=mdb.data if samples is None else samples[:, :, index].T,
            center_line=center_line,
            center_col=center_col,
        )
        for index, mdb in enumerate(image_mdbs)
    ]


def nombre_base(ruta_dat: str) -> str:
    """Nombre del archivo sin extensión (para los archivos de salida)."""
    return os.path.splitext(os.path.basename(ruta_dat))[0]
