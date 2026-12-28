"""
Endpoints de medición de grosor cortical.

Cruz (Etapa 11):
  POST /thickness/measure            → grosor en los 4 brazos de la cruz
Tramo:
  POST /thickness/measure-tramo      → grosor promedio sobre un tramo
Perpendicular (método de test.m; runbook grosor-cortical-perpendicular.md):
  POST /thickness/perpendicular/threshold-preview → qué selecciona el umbral
  POST /thickness/perpendicular/preview      → calcula sin persistir
  POST /thickness/perpendicular/measure      → mide y guarda
  GET  /thickness/last-perpendicular?mask_id → última medición de una máscara
Comunes a los tres: /{thk_id}/view*, /{thk_id}/overlay, /{thk_id}/export-excel
y DELETE /{thk_id} (ramifican por tipo de medición).
"""

from typing import NoReturn, Literal
from fastapi import Response
from app.services import cortical_guide, cortical_figure, perpendicular_service, confirmed_slice

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import FileResponse

from app.schemas.thickness import (
    PerpendicularPreviewRequest,
    PerpendicularResponse,
    PerpendicularRequest,
    PerpendicularThresholdPreview,
    PerpendicularThresholdRequest,
    ThicknessMeasureRequest,
    ThicknessOverlayRequest,
    ThicknessOverlayResponse,
    ThicknessResponse,
    TramoMeasureRequest,
    TramoResponse,
)
from app.services.perpendicular_service import (
    PerpendicularGeometryError,
    build_perpendicular_excel,
    find_last_perpendicular,
    get_perpendicular_view,
    measure_perpendicular,
    preview_perpendicular,
    regenerate_perpendicular_overlay,
    threshold_preview,
)
from app.services.thickness_service import (
    ThicknessMaskNotFoundError,
    ThicknessNotFoundError,
    build_rich_thickness_excel,
    build_tramo_excel,
    delete_thickness,
    get_thickness_view,
    get_tramo_view,
    measure_thickness,
    measure_tramo,
    regenerate_thickness_overlay,
)

router = APIRouter()

# Errores de datos (máscara o medición ausente) → 404; el resto son errores de
# geometría del método perpendicular → 422 con el motivo en texto.


def _respuesta_de_error(exc: Exception) -> NoReturn:
    if isinstance(exc, (ThicknessMaskNotFoundError, ThicknessNotFoundError)):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))


def _medicion(thk_id: str) -> str:
    """Tipo de medición guardada ('punto' | 'tramo' | 'perpendicular')."""
    from app.services.thickness_service import _read_meta, _resolve_thk

    return _read_meta(_resolve_thk(thk_id)).get("medicion") or "punto"


@router.post(
    "/thickness/measure",
    response_model=ThicknessResponse,
    summary="Medir grosor cortical con la cruz (Etapa 11)",
    description=(
        "Mide el grosor del hueso cortical en los 4 brazos (arriba, abajo, "
        "izquierda, derecha) de una cruz centrada por el usuario en la cavidad "
        "medular. Para cada brazo detecta el borde interno (médula→hueso) y el "
        "externo (hueso→tejido) sobre la máscara final y calcula grosor en px y "
        "mm (con `pixel_spacing_mm`). Genera overlay con la cruz + Excel."
    ),
    responses={
        200: {"description": "Grosores medidos"},
        404: {"description": "Máscara no encontrada o no confirmada"},
    },
)
async def thickness_measure(req: ThicknessMeasureRequest) -> ThicknessResponse:
    try:
        return measure_thickness(req)
    except ThicknessMaskNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.post(
    "/thickness/measure-tramo",
    response_model=TramoResponse,
    summary="Medir grosor cortical PROMEDIO sobre un tramo (dos líneas)",
    description=(
        "Modo tramo (runbook grosor-cortical-tramo.md): el usuario marca una "
        "línea de inicio y una de término (rotación COMPARTIDA, mismo sistema "
        "de la cruz); se interpolan `n_samples` líneas de medición entre ambas "
        "(default auto: 1 cada ~3 px) y cada una mide las dos paredes "
        "corticales con el mismo detector de bordes de la cruz. Devuelve "
        "promedio ± SD por pared, n válidas/descartadas y la distribución "
        "completa por muestra. Las muestras sin ambos bordes se descartan "
        "contadas, nunca en silencio."
    ),
    responses={
        200: {"description": "Distribución y promedio del tramo"},
        404: {"description": "Máscara no encontrada / no confirmada / centros fuera de imagen"},
    },
)
async def thickness_measure_tramo(req: TramoMeasureRequest) -> TramoResponse:
    try:
        return measure_tramo(req)
    except ThicknessMaskNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


# ── Método PERPENDICULAR (test.m): perfiles perpendiculares al borde ─────────


@router.get("/thickness/perpendicular/confirmed", response_model=list[confirmed_slice.ResumeMask])
def confirmed_for_slice(src_id: str):
    return confirmed_slice.confirmed(src_id)


@router.post("/thickness/perpendicular/guide", response_model=cortical_guide.Guide)
def guide_perpendicular(req: cortical_guide.GuideRequest, lang: Literal["en","es"]="es"):
    try:
        return cortical_guide.from_mask(req)
    except (ThicknessMaskNotFoundError, ThicknessNotFoundError, PerpendicularGeometryError) as e:
        if lang == "en":
            raise HTTPException(404 if isinstance(e, ThicknessMaskNotFoundError) else 422,
                                "Check the confirmed mask, pixel spacing and threshold.") from e
        _respuesta_de_error(e)


@router.post("/thickness/perpendicular/figure")
def figure_perpendicular(req: PerpendicularPreviewRequest,
                         fmt: Literal["preview","png","pdf"]="preview",
                         lang: Literal["en","es"]="es", saved: str | None = None):
    try:
        ps = perpendicular_service
        img, meta = ps._load_image(req.mask_id)
        spacing, _ = ps._resolve_perp_spacing(req.pixel_spacing_mm,meta)
        if saved:
            result = ps.get_perpendicular_view(saved)
            if result.mask_ref != req.mask_id:
                raise HTTPException(409, "Mask mismatch" if lang=="en" else "Máscara distinta")
            spacing = result.pixel_spacing_mm
            params = result.params
        else:
            result = ps._calc(req,img,spacing,intensities="index",detail_index=req.detail_index)
            params = req.params
        data = cortical_figure.render(img,result,params,spacing,req.detail_index,lang,fmt)
        return Response(data, media_type="application/pdf" if fmt=="pdf" else "image/png",
                        headers={"Cache-Control":"no-store"})
    except (ThicknessMaskNotFoundError, ThicknessNotFoundError, PerpendicularGeometryError) as e:
        if lang == "en":
            raise HTTPException(404 if isinstance(e, ThicknessMaskNotFoundError) else 422,
                                "Check the mask and select a valid profile.") from e
        _respuesta_de_error(e)


@router.post(
    "/thickness/perpendicular/threshold-preview",
    response_model=PerpendicularThresholdPreview,
    summary="Ver qué selecciona el umbral dentro del rectángulo (no mide)",
    description=(
        "Ayuda para elegir el umbral del método perpendicular: devuelve, para el "
        "rectángulo pedido, la máscara de los píxeles oscuros (intensidad < umbral) "
        "como PNG y el histograma de intensidades crudas del rectángulo."
    ),
    responses={404: {"description": "Máscara no encontrada / no confirmada / sin imagen"}},
)
async def thickness_perpendicular_threshold(req: PerpendicularThresholdRequest) -> PerpendicularThresholdPreview:
    try:
        return threshold_preview(req)
    except ThicknessMaskNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except PerpendicularGeometryError as e:
        _respuesta_de_error(e)


@router.post(
    "/thickness/perpendicular/preview",
    response_model=PerpendicularResponse,
    summary="Previsualizar el grosor por perfiles perpendiculares (sin guardar)",
    description=(
        "Método de test.m: sobre la intensidad original (sin máscara) rastrea el "
        "borde cortical desde un rectángulo y un punto semilla, y mide el grosor "
        "con perfiles perpendiculares al borde. No escribe nada; devuelve las "
        "intensidades de un sólo perfil (el pedido o el representativo)."
    ),
    responses={
        200: {"description": "Resultado del cálculo"},
        404: {"description": "Máscara no encontrada / no confirmada / sin imagen"},
        422: {"description": "Geometría imposible: el motivo llega en texto"},
    },
)
async def thickness_perpendicular_preview(req: PerpendicularPreviewRequest) -> PerpendicularResponse:
    try:
        return preview_perpendicular(req)
    except (ThicknessMaskNotFoundError, ThicknessNotFoundError, PerpendicularGeometryError) as e:
        _respuesta_de_error(e)


@router.post(
    "/thickness/perpendicular/measure",
    response_model=PerpendicularResponse,
    summary="Medir el grosor por perfiles perpendiculares y guardar",
    description=(
        "Igual al preview, pero persiste la medición (overlay, figura, Excel y "
        "doc Parse best-effort). No toca ninguna otra medición guardada. El "
        "tamaño de píxel manda en este orden: el del .dcm guardado en la "
        "máscara; el ingresado a mano (`pixel_spacing_mm`) para imágenes sin "
        "PixelSpacing (p. ej. UTE); sin ninguno → 422."
    ),
    responses={
        200: {"description": "Medición guardada"},
        404: {"description": "Máscara no encontrada / no confirmada / sin imagen"},
        422: {"description": "Geometría imposible, sin tamaño de píxel o sin perfiles válidos"},
    },
)
async def thickness_perpendicular_measure(req: PerpendicularRequest) -> PerpendicularResponse:
    try:
        return measure_perpendicular(req)
    except (ThicknessMaskNotFoundError, ThicknessNotFoundError, PerpendicularGeometryError) as e:
        _respuesta_de_error(e)


@router.get(
    "/thickness/last-perpendicular",
    response_model=PerpendicularResponse,
    summary="Última medición perpendicular de una máscara",
    description=(
        "Devuelve la medición perpendicular más reciente guardada para `mask_id` "
        "(para recargarla al entrar al paso 5), o 404 si no hay ninguna."
    ),
    responses={404: {"description": "La máscara no tiene mediciones perpendiculares"}},
)
async def thickness_last_perpendicular(mask_id: str) -> PerpendicularResponse:
    resp = find_last_perpendicular(mask_id)
    if resp is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"La máscara '{mask_id}' no tiene mediciones perpendiculares guardadas.")
    return resp


@router.get(
    "/thickness/{thk_id}/view-perpendicular",
    response_model=PerpendicularResponse,
    summary="Vista de una medición PERPENDICULAR (sin recalcular)",
    description="Lee metadata + perpendicular.json: borde, perfiles, estadísticas y artefactos.",
    responses={404: {"description": "Medición perpendicular no encontrada"}},
)
async def thickness_view_perpendicular(thk_id: str) -> PerpendicularResponse:
    try:
        return get_perpendicular_view(thk_id)
    except ThicknessNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.get(
    "/thickness/{thk_id}/view",
    response_model=ThicknessResponse,
    summary="Vista de una medición de grosor (Etapa 13)",
    description="Devuelve overlay, grosores, resumen y URL del Excel sin recalcular.",
    responses={404: {"description": "Medición no encontrada"}},
)
async def thickness_view(thk_id: str) -> ThicknessResponse:
    try:
        if _medicion(thk_id) == "perpendicular":
            raise ThicknessNotFoundError(
                f"'{thk_id}' es una medición PERPENDICULAR: use /thickness/{thk_id}/view-perpendicular.")
        return get_thickness_view(thk_id)
    except ThicknessNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.get(
    "/thickness/{thk_id}/view-tramo",
    response_model=TramoResponse,
    summary="Vista de una medición TRAMO (sin recalcular)",
    description=(
        "Devuelve la medición de tramo persistida: distribuciones por pared, "
        "resumen y las N muestras individuales, leyendo tramo.json de disco."
    ),
    responses={404: {"description": "Medición tramo no encontrada"}},
)
async def thickness_view_tramo(thk_id: str) -> TramoResponse:
    try:
        return get_tramo_view(thk_id)
    except ThicknessNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.post(
    "/thickness/{thk_id}/overlay",
    response_model=ThicknessOverlayResponse,
    summary="Regenerar overlay de la cruz (Etapa 13)",
    description=(
        "Regenera el overlay in-place con `alpha`, `mask_color`, `cross_color` y "
        "`show_labels` configurables. NO recalcula los grosores."
    ),
    responses={404: {"description": "Medición no encontrada"}},
)
async def thickness_overlay(thk_id: str, req: ThicknessOverlayRequest) -> ThicknessOverlayResponse:
    try:
        # El overlay perpendicular no lleva máscara ni cruz: se ignora su estilo
        if _medicion(thk_id) == "perpendicular":
            return regenerate_perpendicular_overlay(thk_id)
        return regenerate_thickness_overlay(
            thk_id, alpha=req.alpha, mask_color=req.mask_color,
            cross_color=req.cross_color, show_labels=req.show_labels,
        )
    except ThicknessNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.get(
    "/thickness/{thk_id}/export-excel",
    summary="Descargar Excel de grosor (Etapa 13)",
    description="Regenera el Excel con hojas Resumen + Grosores + Máscara y lo descarga.",
    responses={
        200: {"content": {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {}}},
        404: {"description": "Medición no encontrada"},
    },
)
async def thickness_export_excel(thk_id: str):
    try:
        # El formato del Excel depende del tipo de medición: punto → Resumen +
        # Grosores + Máscara; tramo → Resumen + Distribución; perpendicular →
        # Resumen + Perfiles + Intensidades + Diccionario.
        from app.services.thickness_service import _read_meta, _resolve_thk
        medicion = _read_meta(_resolve_thk(thk_id)).get("medicion")
        if medicion == "perpendicular":
            path = build_perpendicular_excel(thk_id)
        elif medicion == "tramo":
            path = build_tramo_excel(thk_id)
        else:
            path = build_rich_thickness_excel(thk_id)
    except ThicknessNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    return FileResponse(
        path=str(path),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=f"{thk_id}_grosor.xlsx",
    )


@router.delete(
    "/thickness/{thk_id}",
    summary="Eliminar una medición de grosor (Etapa 15)",
    description="Borra la carpeta del job y el doc Parse (best-effort).",
    responses={200: {"description": "Medición eliminada"}, 404: {"description": "No encontrada"}},
)
async def thickness_delete(thk_id: str) -> dict:
    try:
        return delete_thickness(thk_id)
    except ThicknessNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
