"""
Endpoint para explorar la carpeta /data del host.

GET /data/folders
    → Lista las subcarpetas de DATA_DIR (/data) con el número de .dat
      que contiene cada una. Útil para seleccionar la carpeta de entrada
      antes de lanzar una extracción.
"""

from __future__ import annotations

import os
from typing import List

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import DATA_DIR, HOST_DATA_DIR, HOST_EXTRACTED_DIR

router = APIRouter()


class InputFolder(BaseModel):
    name: str          # nombre de la carpeta (relativo a /data)
    dat_files: int     # cantidad de archivos .dat encontrados
    ready: bool        # True si tiene al menos un .dat


class DataFoldersResponse(BaseModel):
    data_dir: str
    host_data_dir: str
    host_extracted_dir: str
    folders: List[InputFolder]


@router.get(
    "/data/folders",
    response_model=DataFoldersResponse,
    summary="Listar carpetas de entrada disponibles",
    description=(
        "Devuelve las subcarpetas de DATA_DIR (/data) con el número de "
        "archivos .dat que contienen. Útil para seleccionar la carpeta "
        "de entrada antes de lanzar una extracción."
    ),
)
async def list_data_folders() -> DataFoldersResponse:
    folders: List[InputFolder] = []

    if os.path.isdir(DATA_DIR):
        for entry in sorted(os.scandir(DATA_DIR), key=lambda e: e.name):
            if not entry.is_dir():
                continue
            files_in_folder = os.listdir(entry.path)
            dat_count = sum(1 for f in files_in_folder if f.endswith(".dat"))
            folders.append(InputFolder(
                name=entry.name,
                dat_files=dat_count,
                ready=dat_count > 0,
            ))

    return DataFoldersResponse(
        data_dir=DATA_DIR,
        host_data_dir=HOST_DATA_DIR,
        host_extracted_dir=HOST_EXTRACTED_DIR,
        folders=folders,
    )
