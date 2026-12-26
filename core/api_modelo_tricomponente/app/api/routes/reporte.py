"""
Informe PDF del análisis T2* (tamaño oficio).

GET  /api/v1/analysis/{analysis_id}/report-pdf

El PDF se arma en el servidor con matplotlib (`app.services.reporte_service`):
mismo lenguaje que el informe del módulo de mapas-t2 (oficio, cabecera,
secciones, imágenes dibujadas, cada número con su escala). Antes salía del
navegador con react-pdf: una hoja carta sin cabecera ni secciones y con «—»
donde iban los priors del ajuste.

La generación va al pool de hilos: lee de Parse y del disco. El servicio
genera un informe a la vez (su medidor de texto no es seguro entre hilos).
"""

import logging

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response

from app.api.routes.analysis import _validate_analysis_id
from app.services.reporte_service import AnalisisNoEncontrado, reporte_de_analisis

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get(
    "/analysis/{analysis_id}/report-pdf",
    summary="Informe PDF del análisis T2* (tamaño oficio)",
    description=(
        "Informe imprimible en tamaño oficio (legal, 8,5 × 14 in): identificación "
        "del análisis, la reconstrucción y el sujeto; anatomía con las ROIs, zoom y "
        "serie de ecos; ajuste T2* (avisos, decaimiento, médula, residuos, métricas "
        "por modelo y por pool); señal por eco con índices y ruido; comparación de "
        "modelos por AICc, supuestos (ancla de médula y priors que actuaron) y "
        "notas. Todo sale del documento guardado: no se recalcula nada. El archivo "
        "se llama `<id_análisis>_<id_sujeto>.pdf`. Con `inline=1` se abre en el "
        "visor del navegador en vez de descargarse."
    ),
    responses={
        200: {"content": {"application/pdf": {}}},
        400: {"description": "analysis_id inválido"},
        404: {"description": "Análisis no encontrado"},
    },
)
async def get_report_pdf(
    analysis_id: str,
    inline: int = Query(0, ge=0, le=1, description="1: abrir en el navegador; 0: descargar"),
) -> Response:
    _validate_analysis_id(analysis_id)
    try:
        data, filename = await run_in_threadpool(reporte_de_analisis, analysis_id)
    except AnalisisNoEncontrado as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    disposition = "inline" if inline else "attachment"
    return Response(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": f'{disposition}; filename="{filename}"'},
    )
