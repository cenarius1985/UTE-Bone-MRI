"""
Endpoint de historial de análisis T2*.

GET  /api/v1/history?paciente_id={id}&limit=20
    → Lista análisis T2* previos desde Parse Server / MongoDB.
    → Ordenados por fecha de creación descendente.

GET  /api/v1/history/facets?fecha_desde=&fecha_hasta=
    → Lista plana {fecha, paciente_id, analysis_id, created_at} para poblar
      selectores en cascada en el frontend (fecha → paciente → análisis).

GET  /api/v1/history/{object_id}
    → Retorna el documento completo de un análisis por objectId de Parse.
"""

import asyncio
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.schemas.history import AnalysisHistoryItem, HistoryResponse
from app.services import registro_paciente_service as registro_svc
from app.services.history_export import build_export_workbook
from app.services.parse_service import _parse_doc_to_history_item, parse_service

router = APIRouter()


# ── Schemas locales para facetas ──────────────────────────────────────────────

class AnalysisFacet(BaseModel):
    """Entrada compacta para los selectores en cascada del historial."""
    analysis_id: str
    paciente_id: str
    fecha_reconstruccion: str
    tipo_tejido: str
    algoritmo: str
    modelo_principal: str = "Mono"
    created_at: Optional[str] = None


class AnalysisFacetsResponse(BaseModel):
    total: int
    items: List[AnalysisFacet]


@router.get(
    "/history",
    response_model=HistoryResponse,
    summary="Historial de análisis T2*",
    description=(
        "Retorna análisis T2* previos almacenados en Parse Server / MongoDB, "
        "ordenados por fecha de creación (más reciente primero). "
        "Si Parse Server no está configurado, retorna lista vacía sin error. "
        "Filtrar por `paciente_id` para ver solo los análisis de un paciente."
    ),
)
async def list_history(
    paciente_id: Optional[str] = Query(None, description="Filtrar por ID de paciente"),
    limit: int = Query(20, ge=1, le=500, description="Número máximo de resultados"),
) -> HistoryResponse:
    # Ejecutar llamada HTTP síncrona en thread pool para no bloquear el event loop
    return await asyncio.to_thread(
        parse_service.list_analyses,
        paciente_id=paciente_id,
        limit=limit,
    )


@router.get(
    "/history/facets",
    response_model=AnalysisFacetsResponse,
    summary="Facetas del historial (fecha / paciente / análisis)",
    description=(
        "Retorna una lista plana con los campos necesarios para poblar "
        "selectores en cascada (fecha → paciente → análisis) desde el frontend. "
        "Filtrable por rango de fecha de reconstrucción en formato YYYY-MM-DD. "
        "El frontend agrupa en memoria — evita sobreconsultar Parse."
    ),
)
async def list_history_facets(
    fecha_desde: Optional[str] = Query(None, description="Fecha mínima (YYYY-MM-DD, inclusiva)"),
    fecha_hasta: Optional[str] = Query(None, description="Fecha máxima (YYYY-MM-DD, inclusiva)"),
    limit: int = Query(500, ge=1, le=2000),
) -> AnalysisFacetsResponse:
    # Reusa list_analyses (sin paciente_id) con límite alto y mapea a formato compacto
    resp = await asyncio.to_thread(parse_service.list_analyses, paciente_id=None, limit=limit)
    items: List[AnalysisFacet] = []
    for r in resp.items:
        fecha = r.fecha_reconstruccion or ""
        if fecha_desde and fecha < fecha_desde:
            continue
        if fecha_hasta and fecha > fecha_hasta:
            continue
        items.append(AnalysisFacet(
            analysis_id=r.analysis_id,
            paciente_id=r.paciente_id,
            fecha_reconstruccion=fecha,
            tipo_tejido=r.tipo_tejido,
            algoritmo=r.algoritmo,
            modelo_principal=r.modelo_principal,
            created_at=r.created_at,
        ))
    return AnalysisFacetsResponse(total=len(items), items=items)


# ── Export masivo a Excel ─────────────────────────────────────────────────────

def _todos_los_pacientes() -> Dict[str, Any]:
    """
    Pacientes del registro indexados por codigo_estudio (paginado hasta agotar
    la clase). Sirve para cruzar cada análisis con su sujeto en una sola pasada.
    """
    out: Dict[str, Any] = {}
    skip = 0
    while True:
        resp = registro_svc.list_pacientes(200, skip)
        if not resp.pacientes:
            break
        for p in resp.pacientes:
            out[p.codigo_estudio] = p
        skip += len(resp.pacientes)
        if skip >= resp.total or len(resp.pacientes) < 200:
            break
    return out


@router.get(
    "/history/tes-disponibles",
    summary="TEs disponibles en el historial (para el selector del PI clásico)",
    description=(
        "Unión de los tiempos de eco usados por los análisis más recientes, con "
        "cuántos análisis usan cada uno. Alimenta los selects de TE corto/largo "
        "del export masivo: la elección se aplica a TODOS los análisis del rango "
        "(cada uno usa su eco más cercano y reporta el efectivo)."
    ),
    responses={200: {"description": "Lista de TEs (µs) ordenada"}},
)
async def history_tes_disponibles(
    limit: int = Query(500, ge=1, le=2000, description="Cuántos análisis recientes considerar"),
) -> Dict[str, Any]:
    docs = await asyncio.to_thread(parse_service.list_raw_analyses, limit)
    object_ids = [d.get("objectId") for d in docs if d.get("objectId")]
    tes_por_id = await asyncio.to_thread(parse_service.get_tes_por_object_ids, object_ids)
    conteo: Dict[float, int] = {}
    for tes in tes_por_id.values():
        if not isinstance(tes, list):
            continue
        for t in set(tes):
            try:
                tf = float(t)
            except (TypeError, ValueError):
                continue
            if tf != tf:      # NaN
                continue
            conteo[tf] = conteo.get(tf, 0) + 1
    return {
        "tes": [
            {"te_us": t, "n_analisis": n} for t, n in sorted(conteo.items())
        ],
        "n_analisis_considerados": len(tes_por_id),
    }


@router.get(
    "/history/export/excel",
    summary="Exportar TODOS los análisis a Excel (métricas + registro + links)",
    description=(
        "Descarga un .xlsx con **una fila por análisis** de la colección "
        "AnalisisT2Star, ordenados del más reciente al más antiguo:\n"
        "- Marca temporal completa (fecha + hora:min:seg del análisis y de la carpeta).\n"
        "- Métricas T2* en formato ancho (LSQ/MLE Short/Long/BM, fracciones "
        "renormalizadas al total, Marrow, NLL, **Porosidad % S/(S+L)**).\n"
        "- Cruce con el registro del paciente (sexo, edad, peso, talla, IMC, … "
        "sin campos adjuntos).\n"
        "- Links clicables al **Preview ROIs**, al reporte imprimible y al Excel "
        "individual.\n"
        "- Hoja **Diccionario** con la descripción de cada columna.\n\n"
        "Filtros opcionales `fecha_desde`/`fecha_hasta` (YYYY-MM-DD, inclusivos, "
        "EXCLUSIVAMENTE sobre la fecha de CREACIÓN del análisis — no la de "
        "reconstrucción de la carpeta). "
        "`base_url` (p. ej. http://localhost:5770) convierte los links en "
        "absolutos y clicables."
    ),
    responses={
        200: {"content": {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {}}},
        404: {"description": "Sin análisis en el rango"},
    },
)
async def export_history_excel(
    fecha_desde: Optional[str] = Query(None, description="Fecha mínima (YYYY-MM-DD, inclusiva)"),
    fecha_hasta: Optional[str] = Query(None, description="Fecha máxima (YYYY-MM-DD, inclusiva)"),
    limit: int = Query(1000, ge=1, le=5000, description="Máximo de análisis a exportar (los más recientes primero)"),
    base_url: str = Query("", description="Origen público para links absolutos (p. ej. http://localhost:5770)"),
    pi_te_corto_us: Optional[float] = Query(None, gt=0, description="PI clásico: TE corto objetivo en µs (defecto 30)"),
    pi_te_largo_us: Optional[float] = Query(None, gt=0, description="PI clásico: TE largo objetivo en µs (defecto 12200 = en-fase a 0,55 T)"),
) -> StreamingResponse:
    from datetime import datetime

    # Rango invertido (desde > hasta): caería al 404 "Sin análisis en el
    # rango indicado", que dice otra cosa — con el rango invertido NO HAY
    # fecha posible que cumpla ambas condiciones. 422 con la causa real
    # (visto en producción: desde=2026-11-11, hasta=2026-07-01).
    if fecha_desde and fecha_hasta and fecha_desde > fecha_hasta:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(f"Rango de fechas invertido: 'desde' ({fecha_desde}) es "
                    f"posterior a 'hasta' ({fecha_hasta})."),
        )

    # PI clásico: ambos TEs o ninguno, y nunca iguales — un target suelto sería
    # mezclar la elección del usuario con un default silencioso.
    if (pi_te_corto_us is None) != (pi_te_largo_us is None):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="El PI clásico necesita AMBOS TEs (corto y largo) o ninguno (defaults canónicos).",
        )
    if pi_te_corto_us is not None and pi_te_corto_us == pi_te_largo_us:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="El TE corto y el largo del PI clásico no pueden ser iguales.",
        )

    def _build() -> Any:
        docs = parse_service.list_raw_analyses(limit=limit)
        pacientes = _todos_los_pacientes()
        return build_export_workbook(
            docs, pacientes, fecha_desde, fecha_hasta, base_url.rstrip("/"),
            pi_te_corto_us=pi_te_corto_us, pi_te_largo_us=pi_te_largo_us,
        )

    try:
        buffer = await asyncio.to_thread(_build)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Error generando el Excel de análisis: {exc}",
        )

    suffix = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"analisis_t2_export_{suffix}.xlsx"
    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/history/{object_id}",
    response_model=AnalysisHistoryItem,
    summary="Detalle de un análisis por objectId de Parse",
    description=(
        "Retorna el documento completo de un análisis T2* desde Parse Server. "
        "Incluye todos los datos de señal y resultados del ajuste."
    ),
    responses={
        200: {"description": "Documento encontrado"},
        404: {"description": "Análisis no encontrado en Parse Server"},
    },
)
async def get_history_item(object_id: str) -> AnalysisHistoryItem:
    doc = await asyncio.to_thread(parse_service.get_analysis, object_id)
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Análisis '{object_id}' no encontrado en Parse Server.",
        )
    return _parse_doc_to_history_item(doc)
