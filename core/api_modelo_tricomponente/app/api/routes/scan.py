"""
Endpoints de clasificacion de archivos para carga masiva.

POST /carga/scan          → clasificar lista de archivos enviados desde el frontend
POST /carga/scan/te-update → aplicar TEs ingresados manualmente por el usuario
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from app.schemas.scan import ScanRequest, ScanResult, TeUpdateRequest
from app.services.scan_service import apply_te_asignaciones, classify_files

router = APIRouter()


@router.post(
    "/carga/scan",
    response_model=ScanResult,
    summary="Clasificar archivos para carga masiva",
    description=(
        "Recibe metadatos de archivos seleccionados por el usuario "
        "(nombre + tamano). Clasifica en .dat, .npz, .dcm y otros. "
        "Si algun .dat no tiene el tiempo de eco en el nombre, "
        "el estado retornado es 'requiere_intervencion'."
    ),
    tags=["Carga Masiva"],
)
async def scan_folder(body: ScanRequest) -> ScanResult:
    result = classify_files(body.archivos)
    return result


@router.post(
    "/carga/scan/te-update",
    response_model=ScanResult,
    summary="Aplicar TEs ingresados por el usuario",
    description=(
        "Recibe el resultado previo del escaneo y los TEs asignados manualmente "
        "por el usuario para los .dat sin tiempo de eco. "
        "Los valores de TE deben estar en MICROSEGUNDOS (convencion Siemens). "
        "Retorna el resultado actualizado con estado 'listo' si todos los TEs "
        "fueron asignados correctamente y no hay colisiones de nombre."
    ),
    tags=["Carga Masiva"],
)
async def update_te(
    scan_result: ScanResult,
    te_body: TeUpdateRequest,
) -> ScanResult:
    resultado_actualizado, errores = apply_te_asignaciones(
        scan_result, te_body.asignaciones
    )
    if errores:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"errores": errores},
        )
    return resultado_actualizado


from app.schemas.scan import OrganizerRequest, OrganizerResult
from app.services import organizer_service
import asyncio as _asyncio


@router.post(
    "/carga/organizar",
    response_model=OrganizerResult,
    summary="Organizar archivos en reconstruccion_radial/data/",
    description=(
        "Crea la estructura de carpetas en reconstruccion_radial/data/{codigo_estudio}/ "
        "a partir de un ScanResult confirmado. "
        "Solo se usa para pruebas o reorganizacion manual; "
        "el flujo normal llama al organizador automaticamente en POST /carga/upload/finalizar."
    ),
    tags=["Carga Masiva"],
)
async def organizar(body: OrganizerRequest) -> OrganizerResult:
    from pathlib import Path as _Path
    # En este endpoint de prueba, se asume que los archivos ya estan
    # en el directorio temporal estandar bajo /tmp/carga/{codigo_estudio}/
    from app.core.config import UPLOAD_TEMP_DIR
    temp_base = _Path(UPLOAD_TEMP_DIR) / body.codigo_estudio
    archivos_origen = {}
    if temp_base.exists():
        for f in temp_base.iterdir():
            archivos_origen[f.name] = f
    result = await _asyncio.to_thread(
        organizer_service.organize,
        body.scan_result, body.codigo_estudio, archivos_origen,
    )
    return result
