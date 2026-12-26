"""
Endpoint para explorar la carpeta /data del host.

GET /data/folders
    → Lista las subcarpetas disponibles en DATA_DIR (/data),
      con información de los archivos que contiene cada una.
"""

from __future__ import annotations

import os
from typing import List, Optional

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import DATA_DIR, HOST_DATA_DIR, HOST_RESULTS_DIR

router = APIRouter()


# ── Schemas ───────────────────────────────────────────────────────────────────

class InputFolder(BaseModel):
    name: str                     # nombre de la carpeta (relativo a /data)
    dat_files: int                # cantidad de archivos .dat encontrados
    has_npz: bool                 # ktraj_data.npz presente
    has_mat: bool                 # ktraj_data.mat presente (se puede convertir)
    ready: bool                   # True si tiene al menos un .dat y trayectorias


class DataFoldersResponse(BaseModel):
    data_dir: str                 # ruta absoluta dentro del contenedor (/data)
    host_data_dir: str            # ruta en el host (para mostrar al usuario)
    host_results_dir: str         # ruta de resultados en el host
    folders: List[InputFolder]


# ── Endpoint ──────────────────────────────────────────────────────────────────

@router.get(
    "/data/folders",
    response_model=DataFoldersResponse,
    summary="Listar carpetas de entrada disponibles",
    description=(
        "Devuelve las subcarpetas de DATA_DIR (/data) con información "
        "sobre los archivos que contienen. Útil para seleccionar la "
        "carpeta de entrada antes de lanzar una reconstrucción."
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
            has_npz = "ktraj_data.npz" in files_in_folder
            has_mat = "ktraj_data.mat" in files_in_folder

            folders.append(InputFolder(
                name=entry.name,
                dat_files=dat_count,
                has_npz=has_npz,
                has_mat=has_mat,
                ready=dat_count > 0 and (has_npz or has_mat),
            ))

    return DataFoldersResponse(
        data_dir=DATA_DIR,
        host_data_dir=HOST_DATA_DIR,
        host_results_dir=HOST_RESULTS_DIR,
        folders=folders,
    )


# ── Listado de archivos .dat de una carpeta (tipo cartesiana) ─────────────────

class DataFile(BaseModel):
    name: str                     # nombre del archivo .dat
    size_mb: float                # tamaño en MB


class DataFilesResponse(BaseModel):
    folder: str                   # carpeta consultada (relativa a /data)
    files: List[DataFile]


@router.get(
    "/data/files",
    response_model=DataFilesResponse,
    summary="Listar archivos .dat de una carpeta",
    description=(
        "Lista los .dat dentro de una subcarpeta de DATA_DIR. Es el selector "
        "de archivo del tipo de reconstrucción cartesiana (que trabaja sobre "
        "UN .dat: localizer, MPRAGE…), a diferencia del radial que procesa "
        "toda la carpeta."
    ),
)
async def list_data_files(folder: str) -> DataFilesResponse:
    from app.services.reconstruccion_cartesiana import listar_dat_carpeta

    files = [DataFile(**d) for d in listar_dat_carpeta(folder)]
    return DataFilesResponse(folder=folder, files=files)
