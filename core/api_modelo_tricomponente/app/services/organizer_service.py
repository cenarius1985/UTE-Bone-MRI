"""
Servicio de organizacion de archivos para la carga masiva.

Toma un ScanResult ya confirmado (estado='listo') y copia los archivos
desde el directorio temporal de upload a la estructura definitiva:

  {RECONSTRUCTION_DATA_PATH}/{codigo_estudio}/
    rawdata_TE10000.dat        ← .dat con nombre destino (TE en us, 5 digitos)
    rawdata_TE05000.dat
    {npz_original}.npz         ← .npz original sin modificar
    ktraj_data.npz             ← COPIA del .npz con nombre que espera reconstruction-api
    otros/
      imagen1.dcm
      ...

Restricciones criticas:
  - El .npz original NO se mueve, se copia dos veces (original + ktraj_data.npz)
  - Los .dat se copian con el nombre_destino (ya incluye TE zero-padeado en us)
  - NO se modifica ningun archivo del directorio de origen
  - RECONSTRUCTION_DATA_PATH es el volumen /data_upload montado en el contenedor
    (host: reconstruccion_radial/data, reconstruction-api lo ve como /data:ro)
"""

from __future__ import annotations

import logging
import shutil
from pathlib import Path
from typing import Dict, List

from app.core.config import RECONSTRUCTION_DATA_PATH
from app.schemas.scan import OrganizerResult, ScanResult

KTRAJ_NAME = "ktraj_data.npz"  # nombre fijo que espera reconstruction-api

logger = logging.getLogger(__name__)


def organize(
    scan_result: ScanResult,
    codigo_estudio: str,
    archivos_origen: Dict[str, Path],
) -> OrganizerResult:
    """
    Organiza los archivos en reconstruccion_radial/data/{codigo_estudio}/.

    Args:
        scan_result:     ScanResult con estado='listo' (todos los .dat tienen nombre_destino).
        codigo_estudio:  UUID del estudio (subcarpeta destino).
        archivos_origen: Mapa {nombre_original: Path} de los archivos en el temp dir.
                         Para .dat, usar nombre_original; el nombre destino viene en DatInfo.

    Returns:
        OrganizerResult con resultado de la operacion.
    """
    errores: List[str] = []
    dat_copiados: List[str] = []
    otros_copiados: List[str] = []

    # ── Directorio destino ───────────────────────────────────────────────────
    base = Path(RECONSTRUCTION_DATA_PATH)
    destino = base / codigo_estudio
    destino_otros = destino / "otros"

    try:
        destino.mkdir(parents=True, exist_ok=True)
        destino_otros.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        return OrganizerResult(
            ok=False, codigo_estudio=codigo_estudio,
            ruta_relativa=codigo_estudio, ruta_absoluta=str(destino),
            archivos_dat_copiados=[], archivo_npz_ktraj=KTRAJ_NAME,
            archivos_otros=[], errores=[f"No se pudo crear directorio destino: {e}"],
        )

    # ── Copiar .dat con nombre destino ───────────────────────────────────────
    for dat in scan_result.archivos_dat:
        if dat.te_faltante or not dat.nombre_destino:
            errores.append(f"'{dat.nombre}' no tiene nombre destino asignado.")
            continue
        origen = archivos_origen.get(dat.nombre)
        if not origen or not origen.exists():
            errores.append(f"Archivo de origen no encontrado: '{dat.nombre}'.")
            continue
        dst = destino / dat.nombre_destino
        try:
            shutil.copy2(str(origen), str(dst))
            dat_copiados.append(dat.nombre_destino)
            logger.info("DAT copiado: %s → %s", origen.name, dst.name)
        except OSError as e:
            errores.append(f"Error al copiar '{dat.nombre}': {e}")

    # ── Copiar .npz: original + copia ktraj_data.npz ─────────────────────────
    npz_ktraj_nombre = ""
    if scan_result.archivo_npz:
        npz_nombre = scan_result.archivo_npz.nombre
        origen_npz = archivos_origen.get(npz_nombre)
        if not origen_npz or not origen_npz.exists():
            errores.append(f"Archivo .npz no encontrado en directorio temporal: '{npz_nombre}'.")
        else:
            # Copia 1: nombre original (referencia, sin modificar)
            dst_original = destino / npz_nombre
            try:
                shutil.copy2(str(origen_npz), str(dst_original))
                logger.info("NPZ original copiado: %s", npz_nombre)
            except OSError as e:
                errores.append(f"Error al copiar NPZ original: {e}")

            # Copia 2: nombre fijo que espera reconstruction-api
            dst_ktraj = destino / KTRAJ_NAME
            try:
                shutil.copy2(str(origen_npz), str(dst_ktraj))
                npz_ktraj_nombre = KTRAJ_NAME
                logger.info("NPZ ktraj copiado como: %s", KTRAJ_NAME)
            except OSError as e:
                errores.append(f"Error al copiar ktraj_data.npz: {e}")
    else:
        errores.append("No hay archivo .npz en el resultado del escaneo.")

    # ── Copiar .dcm y otros a subcarpeta otros/ ───────────────────────────────
    archivos_otros_meta = list(scan_result.archivos_dcm) + list(scan_result.archivos_otros)
    for archivo in archivos_otros_meta:
        origen = archivos_origen.get(archivo.nombre)
        if not origen or not origen.exists():
            logger.warning("Archivo otros/ no encontrado en temp: '%s' (ignorado)", archivo.nombre)
            continue
        dst = destino_otros / archivo.nombre
        try:
            shutil.copy2(str(origen), str(dst))
            otros_copiados.append(archivo.nombre)
        except OSError as e:
            logger.warning("Error al copiar '%s' a otros/: %s", archivo.nombre, e)

    ok = len(errores) == 0 and len(dat_copiados) > 0 and bool(npz_ktraj_nombre)

    return OrganizerResult(
        ok=ok,
        codigo_estudio=codigo_estudio,
        ruta_relativa=codigo_estudio,
        ruta_absoluta=str(destino),
        archivos_dat_copiados=dat_copiados,
        archivo_npz_ktraj=npz_ktraj_nombre or KTRAJ_NAME,
        archivos_otros=otros_copiados,
        errores=errores,
    )
