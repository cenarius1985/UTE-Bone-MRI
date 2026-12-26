"""
Servicio para servir imágenes PNG desde el volumen de resultados.

NUNCA modifica los archivos originales.
Lee los bytes tal como están en disco y los retorna.
"""

from pathlib import Path
from typing import Optional

from app.core.config import RESULTS_DIR, VALID_ALGORITHMS, VALID_IMAGE_TYPES


class ImageNotFoundError(Exception):
    pass


class InvalidPathError(Exception):
    pass


def _safe_path(date: str, folder: str, algorithm: str, image_type: str, filename: str) -> Path:
    """
    Construye la ruta al PNG validando cada componente para prevenir
    directory traversal. Lanza InvalidPathError si algún componente es inválido.
    """
    import re
    # Validar componentes de ruta
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        raise InvalidPathError(f"Formato de fecha inválido: {date}")
    if "/" in folder or "\\" in folder or ".." in folder:
        raise InvalidPathError(f"Nombre de carpeta inválido: {folder}")
    if algorithm.lower() not in VALID_ALGORITHMS:
        raise InvalidPathError(f"Algoritmo inválido: {algorithm}")
    if image_type.lower() not in VALID_IMAGE_TYPES:
        raise InvalidPathError(f"Tipo de imagen inválido: {image_type}")
    if "/" in filename or "\\" in filename or ".." in filename:
        raise InvalidPathError(f"Nombre de archivo inválido: {filename}")
    if not filename.lower().endswith(".png"):
        raise InvalidPathError(f"Solo se permiten archivos PNG: {filename}")

    path = (
        Path(RESULTS_DIR)
        / date
        / folder
        / algorithm.lower()
        / "png"
        / image_type.lower()
        / filename
    )
    # Verificar que la ruta resultante está dentro de RESULTS_DIR
    try:
        path.resolve().relative_to(Path(RESULTS_DIR).resolve())
    except ValueError:
        raise InvalidPathError("Ruta fuera del directorio de resultados")

    return path


def get_image_path(
    date: str,
    folder: str,
    algorithm: str,
    image_type: str,
    filename: str,
) -> Path:
    """
    Retorna la ruta al archivo PNG si existe.
    Lanza ImageNotFoundError si no existe, InvalidPathError si la ruta es inválida.
    """
    path = _safe_path(date, folder, algorithm, image_type, filename)
    if not path.exists() or not path.is_file():
        raise ImageNotFoundError(f"Imagen no encontrada: {filename}")
    return path
