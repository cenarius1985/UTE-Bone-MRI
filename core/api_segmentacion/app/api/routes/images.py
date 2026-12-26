"""
Endpoints para listado y servicio de imágenes PNG.

GET /images/{date}/{folder}/{algorithm}/{image_type}
    → lista los PNGs disponibles con metadatos (TE, dimensiones)

GET /images/{date}/{folder}/{algorithm}/{image_type}/{filename}
    → sirve el PNG original sin modificación

GET /images/{date}/{folder}/{algorithm}/{image_type}/dimensions
    → dimensiones de la serie (width, height, count)
"""

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import FileResponse

from app.schemas.patient import ImageDimensions, ImageListResponse
from app.services.image_service import ImageNotFoundError, InvalidPathError, get_image_path
from app.services.patient_service import get_image_dimensions, list_images

router = APIRouter()


@router.get(
    "/images/{date}/{folder}/{algorithm}/{image_type}",
    response_model=ImageListResponse,
    summary="Listar imágenes de una serie",
    description=(
        "Retorna la lista de PNGs disponibles para una combinación "
        "reconstrucción/algoritmo/tipo. Las imágenes se ordenan por TE (µs). "
        "Los campos `width` y `height` corresponden a las dimensiones ORIGINALES "
        "de cada imagen — nunca se reescalan."
    ),
)
async def list_series_images(
    date: str,
    folder: str,
    algorithm: str,
    image_type: str,
) -> ImageListResponse:
    images = list_images(date, folder, algorithm, image_type)
    if not images:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No se encontraron imágenes para {date}/{folder}/{algorithm}/{image_type}",
        )
    patient_id = folder.split("_Paciente-")[-1] if "_Paciente-" in folder else folder
    return ImageListResponse(
        date=date,
        folder=folder,
        patient_id=patient_id,
        algorithm=algorithm,
        image_type=image_type,
        images=images,
        total=len(images),
    )


@router.get(
    "/images/{date}/{folder}/{algorithm}/{image_type}/dimensions",
    response_model=ImageDimensions,
    summary="Dimensiones de la serie de imágenes",
    description=(
        "Retorna width, height y cantidad de imágenes de la serie. "
        "Útil para configurar el canvas de selección de ROI con las dimensiones reales."
    ),
)
async def get_series_dimensions(
    date: str,
    folder: str,
    algorithm: str,
    image_type: str,
) -> ImageDimensions:
    dims = get_image_dimensions(date, folder, algorithm, image_type)
    if dims is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No se encontraron imágenes para {date}/{folder}/{algorithm}/{image_type}",
        )
    return dims


@router.get(
    "/images/{date}/{folder}/{algorithm}/{image_type}/{filename}",
    summary="Servir imagen PNG original",
    description=(
        "Sirve el archivo PNG original tal como está en disco, sin ninguna modificación. "
        "Nunca reescala ni altera los píxeles. "
        "Para descargas directas sin pasar por la API, usar la URL de nginx (/resultados/...)."
    ),
    responses={
        200: {"content": {"image/png": {}}},
        404: {"description": "Imagen no encontrada"},
        400: {"description": "Ruta inválida"},
    },
)
async def serve_image(
    date: str,
    folder: str,
    algorithm: str,
    image_type: str,
    filename: str,
):
    try:
        path = get_image_path(date, folder, algorithm, image_type, filename)
    except InvalidPathError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except ImageNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))

    return FileResponse(
        path=str(path),
        media_type="image/png",
        filename=filename,
        headers={"Cache-Control": "public, max-age=3600"},
    )
