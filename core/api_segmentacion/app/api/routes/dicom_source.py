"""
Endpoints de la fuente de imagen DICOM (Etapa 5 de la 3ª actualización).

Flujo de "preparación de imagen" previo al protocolo de segmentación:
  GET  /dicom/subjects                          → sujetos con .dcm en "Imágenes"
  GET  /dicom/subjects/{codigo}/files           → sus .dcm (con metadatos)
  GET  /dicom/files/{file_id}/info              → 2D/3D + ejes + spacing (sin materializar)
  GET  /dicom/files/{file_id}/preview?eje&indice → PNG 8-bit del corte (visor; no crea job)
  POST /dicom/files/{file_id}/materialize       → crea el job src_ (corte → image.png 16-bit)

La materialización deja la imagen preparada que el input_resolver (Etapa 6) enchufa al
mismo protocolo de segmentación que hoy usa la reconstrucción UTE.
Ver runbook docs/runbooks/contexto-segmentacion-fuente-dicom-t1-localizer.md.
"""

import cv2
from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import Response

from app.core.id_utils import gen_id
from app.schemas.dicom_source import (
    DicomFileInfo,
    DicomFilesResponse,
    DicomSubjectsResponse,
    MaterializeRequest,
    MaterializeResponse,
)
from app.schemas.source import SliceAxis
from app.services import dicom_service as dcm
from app.services import patient_dicom_service as pds

router = APIRouter()


def _resolve_or_http(file_id: str):
    """resolve_dicom_path → (path, doc), traduciendo errores a HTTP."""
    try:
        return pds.resolve_dicom_path(file_id)
    except pds.InvalidPatientPathError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    except pds.PatientFileError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc))


@router.get(
    "/dicom/subjects",
    response_model=DicomSubjectsResponse,
    summary="Sujetos con imágenes DICOM cargadas",
    description=(
        "Pacientes registrados que tienen al menos un .dcm en la categoría 'Imágenes' "
        "(registro-paciente). Disponibles para iniciar una segmentación desde DICOM."
    ),
)
async def list_dicom_subjects() -> DicomSubjectsResponse:
    subs = pds.list_subjects_with_dicom()
    return DicomSubjectsResponse(total=len(subs), subjects=subs)


@router.get(
    "/dicom/subjects/{codigo_estudio}/files",
    response_model=DicomFilesResponse,
    summary="Archivos DICOM de un sujeto",
)
async def list_subject_dicom_files(codigo_estudio: str) -> DicomFilesResponse:
    files = pds.list_subject_dicom_files(codigo_estudio)
    return DicomFilesResponse(total=len(files), files=files)


@router.get(
    "/dicom/files/{file_id}/info",
    response_model=DicomFileInfo,
    summary="Inspección del .dcm (2D/3D, ejes, spacing) — sin materializar",
)
async def dicom_file_info(file_id: str) -> DicomFileInfo:
    path, doc = _resolve_or_http(file_id)
    try:
        ds = dcm.load_dicom(path)
        if dcm.is_volume(ds):
            info = dcm.volume_info(path)
            return DicomFileInfo(
                file_id=file_id,
                es_3d=True,
                modality=info["modality"],
                nombre_original=doc.get("nombre_original"),
                volumen_shape=info["shape"],
                pixel_spacing=info["pixel_spacing_in_plane"],
                spacing_between_slices=info["spacing_between_slices"],
                ejes=info["ejes"],
            )
        desc = dcm.describe(ds)
        return DicomFileInfo(
            file_id=file_id,
            es_3d=False,
            modality=desc["modality"],
            nombre_original=doc.get("nombre_original"),
            image_shape=[desc["rows"], desc["cols"]],
            pixel_spacing=desc["pixel_spacing"],
        )
    except dcm.DicomError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))


@router.get(
    "/dicom/files/{file_id}/preview",
    summary="Preview PNG (8-bit) de un corte — para el visor/slider",
    responses={
        200: {"content": {"image/png": {}}},
        404: {"description": "Archivo no encontrado"},
        422: {"description": "DICOM ilegible o corte fuera de rango"},
    },
)
async def dicom_preview(
    file_id: str,
    eje: SliceAxis = Query("axial", description="Eje de reformateo (sólo 3D)"),
    indice: int = Query(0, ge=0, description="Índice de corte (sólo 3D)"),
):
    path, _doc = _resolve_or_http(file_id)
    try:
        ds = dcm.load_dicom(path)
        if dcm.is_volume(ds):
            prev8 = dcm.slice_preview8(path, eje, indice)
        else:
            prev8 = dcm.robust_preview8(dcm.rescaled_uint16(ds.pixel_array, ds))
    except dcm.DicomError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))

    ok, buf = cv2.imencode(".png", prev8)
    if not ok:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "No se pudo codificar el preview.")
    return Response(
        content=buf.tobytes(),
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=120"},
    )


@router.post(
    "/dicom/files/{file_id}/materialize",
    response_model=MaterializeResponse,
    summary="Materializa el corte elegido como imagen preparada (job src_)",
    description=(
        "Para un localizer 2D la conversión es automática (eje/indice se ignoran). "
        "Para un volumen 3D se materializa el corte (eje + indice) elegido. El job src_ "
        "resultante alimenta el protocolo de segmentación (metaheurístico y manual)."
    ),
)
async def materialize_dicom(file_id: str, req: MaterializeRequest) -> MaterializeResponse:
    path, doc = _resolve_or_http(file_id)
    try:
        ds = dcm.load_dicom(path)
        source = dcm.source_from_doc(doc, ds)
        src_id = gen_id("src")
        if dcm.is_volume(ds):
            res = dcm.materialize_3d_slice(
                path, src_id=src_id, source=source, eje=req.eje, indice=req.indice
            )
        else:
            res = dcm.materialize_2d(ds, src_id=src_id, source=source)
        return MaterializeResponse(**res)
    except dcm.DicomError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))
