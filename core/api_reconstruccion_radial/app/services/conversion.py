"""
Servicio de conversión de trayectorias .mat → .npz.

Envuelve convert_mat_to_npz.py sin modificarlo.
Se detecta automáticamente si el archivo ya existe en formato .npz.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from typing import List

from app.core.config import DATA_DIR, KTRAJ_MAT_NAME, KTRAJ_NPZ_NAME

# Rutas candidatas donde puede estar convert_mat_to_npz.py
# (en Docker el WORKDIR es /workspace, en local puede variar)
for _candidate in [
    "/workspace",
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../../")),
]:
    if os.path.isfile(os.path.join(_candidate, "convert_mat_to_npz.py")) and _candidate not in sys.path:
        sys.path.insert(0, _candidate)
        break


@dataclass
class ConversionResult:
    success: bool
    npz_path: str
    keys_found: List[str] = field(default_factory=list)
    message: str = ""


def _resolve_path(path: str, base_dir: str = DATA_DIR) -> str:
    """
    Devuelve ruta absoluta.
    - Si path ya es absoluto → lo usa tal cual.
    - Si es relativo → lo resuelve respecto a base_dir (/data por defecto).
    """
    if os.path.isabs(path):
        return path
    return os.path.join(base_dir, path)


def convert_single(mat_path: str) -> ConversionResult:
    """
    Convierte un archivo .mat específico a .npz.

    Args:
        mat_path: Ruta al .mat (absoluta o relativa a /data).

    Returns:
        ConversionResult con el resultado de la operación.
    """
    abs_mat = _resolve_path(mat_path)

    if not os.path.exists(abs_mat):
        return ConversionResult(
            success=False,
            npz_path="",
            message=f"Archivo no encontrado: {abs_mat}",
        )

    npz_path = abs_mat[:-4] + ".npz"

    try:
        from convert_mat_to_npz import convert_mat_to_npz  # import lazy — sys.path ya configurado
        ok = convert_mat_to_npz(abs_mat, npz_path)
        if not ok:
            return ConversionResult(
                success=False,
                npz_path="",
                message="La conversión falló. Revisa los logs del contenedor.",
            )

        # Leer claves del .npz generado para incluirlas en la respuesta
        import numpy as np
        keys: List[str] = list(np.load(npz_path).keys())

        return ConversionResult(
            success=True,
            npz_path=npz_path,
            keys_found=keys,
            message=f"Conversión exitosa: {os.path.basename(abs_mat)} → {os.path.basename(npz_path)}",
        )

    except Exception as exc:
        return ConversionResult(
            success=False,
            npz_path="",
            message=f"Error inesperado durante la conversión: {exc}",
        )


def ensure_npz(input_folder: str) -> tuple[bool, str, str]:
    """
    Verifica que exista ktraj_data.npz en la carpeta de entrada.
    Si no existe pero hay ktraj_data.mat, lo convierte automáticamente.

    Args:
        input_folder: Carpeta que contiene los archivos de datos.

    Returns:
        (ok, npz_path, message)
        - ok: True si el .npz está disponible al finalizar.
        - npz_path: Ruta absoluta al .npz.
        - message: Descripción del resultado.
    """
    abs_folder = _resolve_path(input_folder)
    npz_path = os.path.join(abs_folder, KTRAJ_NPZ_NAME)
    mat_path = os.path.join(abs_folder, KTRAJ_MAT_NAME)

    # Caso 1: ya existe el .npz → no hacer nada
    if os.path.exists(npz_path):
        return True, npz_path, f"{KTRAJ_NPZ_NAME} encontrado, no se requiere conversión."

    # Caso 2: existe el .mat → convertir
    if os.path.exists(mat_path):
        result = convert_single(mat_path)
        if result.success:
            return True, result.npz_path, f"{KTRAJ_MAT_NAME} convertido a .npz automáticamente."
        return False, "", result.message

    # Caso 3: ninguno de los dos existe
    return (
        False,
        "",
        f"No se encontró {KTRAJ_NPZ_NAME} ni {KTRAJ_MAT_NAME} en: {abs_folder}",
    )
