"""
Endpoints de datos ROI por TE (Etapa 7).

GET  /api/v1/roi-data
     → Lista paginada de filas DatosROI, filtrable por analysis_id / paciente_id.

GET  /api/v1/roi-data/export?analysis_id={id}
     → Excel (.xlsx) rico de UN análisis (DatosROI + Resultados + Curvas + Métricas).
GET  /api/v1/roi-data/export?paciente_id={id}
     → Excel con TODOS los análisis de un sujeto (DatosROI combinado + ResultadosT2).

GET  /api/v1/roi-data/export-all[?fecha_desde&fecha_hasta]
     → Excel con TODA la base de datos ROI (para el análisis final).

GET  /api/v1/roi-data/file/{analysis_id}
     → Sirve el Excel guardado en disco en /analysis/{id}/datos_roi.xlsx.
"""

import asyncio
import io
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd
from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import FileResponse, StreamingResponse

from app.core.config import ANALYSIS_DIR, API_PREFIX
from app.schemas.roi_data import ROIDataResponse
from app.services.parse_service import parse_service

router = APIRouter()


@router.get(
    "/roi-data",
    response_model=ROIDataResponse,
    summary="Datos ROI por TE — paginados",
    description=(
        "Retorna los datos de señal extraídos por ROI para cada imagen/TE, "
        "filtrados por analysis_id y/o paciente_id. "
        "Paginación con `limit` y `skip`."
    ),
)
async def list_roi_data(
    analysis_id: Optional[str] = Query(None, description="Filtrar por ID de análisis"),
    paciente_id: Optional[str] = Query(None, description="Filtrar por ID de paciente"),
    skip:  int = Query(0,  ge=0),
    limit: int = Query(20, ge=1, le=200),
) -> ROIDataResponse:
    return await asyncio.to_thread(
        parse_service.list_roi_data,
        analysis_id=analysis_id,
        paciente_id=paciente_id,
        skip=skip,
        limit=limit,
    )


def _build_single_analysis_workbook(
    analysis_id: str,
    rows: List[Any],
    analysis_doc: Optional[Dict[str, Any]],
) -> io.BytesIO:
    """Excel multi-hoja rico de UN análisis (DatosROI + Resultados + Curvas + Métricas)."""
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        # Hoja 1: DatosROI
        if rows:
            df_roi = pd.DataFrame([r.model_dump(exclude={"object_id"}) for r in rows])
            df_roi.to_excel(writer, sheet_name="DatosROI", index=False)

        # Hojas 2-4: derivadas del documento AnalisisT2Star
        if analysis_doc is not None:
            # Hoja 2: ResultadosT2 (resumen escalar en formato clave/valor)
            summary_keys = [
                "paciente_id", "fecha_reconstruccion", "carpeta_reconstruccion",
                "algoritmo", "tipo_tejido", "usar_alineadas", "usar_mle_rician",
                "modelo_principal", "converged",
                "t2_bw_us", "t2_pw_us", "t2_bm_us", "t2_medula_us",
                "fraccion_bw", "fraccion_pw", "fraccion_bm",
                "r2_ajuste", "rmse", "r2_medula",
            ]
            summary = [{"campo": k, "valor": analysis_doc.get(k)} for k in summary_keys]

            # ── Derivadas + trazabilidad del modo "decaimiento rápido" ────────
            # Robusto a docs viejos: cae al roi_tejido anidado si faltan los
            # campos top-level (persistidos a partir de esta versión).
            roi_t = analysis_doc.get("roi_tejido") or {}

            def _pick(top_key: str, nested_key: str):
                v = analysis_doc.get(top_key)
                return v if v is not None else roi_t.get(nested_key)

            fbw = analysis_doc.get("fraccion_bw")
            fpw = analysis_doc.get("fraccion_pw")
            fbm = analysis_doc.get("fraccion_bm")
            fraccion_agua = analysis_doc.get("fraccion_agua")
            if fraccion_agua is None and not (fbw is None and fpw is None):
                fraccion_agua = (fbw or 0.0) + (fpw or 0.0)

            summary += [
                {"campo": "fraccion_agua (bw+pw)", "valor": fraccion_agua},
                {"campo": "fraccion_grasa (bm)",   "valor": analysis_doc.get("fraccion_grasa") if analysis_doc.get("fraccion_grasa") is not None else fbm},
                {"campo": "modo_tejido",            "valor": _pick("modo_tejido", "tipo")},
                {"campo": "seleccion_percentil",    "valor": _pick("seleccion_percentil", "percentile")},
                {"campo": "seleccion_umbral_t2_us", "valor": _pick("seleccion_umbral_t2_us", "threshold_t2_us")},
                {"campo": "seleccion_n_pixeles",    "valor": _pick("seleccion_n_pixeles", "n_pixeles")},
                {"campo": "seleccion_source_id",    "valor": _pick("seleccion_source_id", "source_pixel_analysis_id")},
            ]
            pd.DataFrame(summary).to_excel(writer, sheet_name="ResultadosT2", index=False)

            # Hojas 3-4: curvas de ajuste + métricas (desde plot_data_json si existe)
            raw_plot = analysis_doc.get("plot_data_json")
            if raw_plot:
                try:
                    plot = json.loads(raw_plot)
                except Exception:
                    plot = None
                if isinstance(plot, dict):
                    # Hoja 3: CurvasAjuste — te_fit_us + columna por cada fit + experimentales
                    te_fit: List[float] = plot.get("te_fit_us") or []
                    fits: List[Dict[str, Any]] = plot.get("fits") or []
                    if te_fit:
                        df_fit = pd.DataFrame({"te_fit_us": te_fit})
                        for f in fits:
                            col = f.get("name") or f.get("axis") or "fit"
                            y = f.get("y") or []
                            if len(y) == len(te_fit):
                                df_fit[f"fit_{col}"] = y
                        df_fit.to_excel(writer, sheet_name="CurvasAjuste", index=False)

                    # Hoja 3b: datos experimentales usados en el gráfico
                    te_us = plot.get("te_us") or []
                    if te_us:
                        df_exp = pd.DataFrame({
                            "te_us": te_us,
                            "signal_tejido": plot.get("signal_tejido") or [None] * len(te_us),
                            "signal_std":    plot.get("signal_std") or [None] * len(te_us),
                            "snr_db":        plot.get("snr_db") or [None] * len(te_us),
                        })
                        if plot.get("marrow_signal"):
                            df_exp["marrow_signal"] = plot["marrow_signal"]
                        df_exp.to_excel(writer, sheet_name="SeñalExperimental", index=False)

                    # Hoja 4: Métricas numéricas por modelo
                    metrics: List[Dict[str, Any]] = plot.get("metrics") or []
                    if metrics:
                        rows_m = []
                        for m in metrics:
                            extra = m.get("extra") or {}
                            rows_m.append({
                                "modelo":       m.get("name"),
                                "t2_us":        m.get("t2_us"),
                                "t2_std_us":    m.get("t2_std_us"),
                                "fraccion_pct": m.get("fraccion_pct"),
                                "r2":           m.get("r2"),
                                "rmse":         m.get("rmse"),
                                "NLL":          extra.get("NLL"),
                            })
                        pd.DataFrame(rows_m).to_excel(writer, sheet_name="Metricas", index=False)
    buf.seek(0)
    return buf


def _build_bulk_workbook(rows: List[Any], analyses: List[Any]) -> io.BytesIO:
    """
    Excel para export masivo (por sujeto o base completa):
      - Hoja **DatosROI**: TODAS las filas por TE (ya traen analysis_id/paciente_id/fecha…).
      - Hoja **ResultadosT2**: una fila por análisis (resumen desde el historial).

    No incluye CurvasAjuste/Metricas por análisis (eso queda en el export individual).
    """
    # Una fila por análisis → permite comparar fast-decay vs baseline (P=100%)
    # y entre percentiles del mismo sujeto en post-proceso.
    summary_keys = [
        "analysis_id", "paciente_id", "fecha_reconstruccion", "carpeta_reconstruccion",
        "algoritmo", "tipo_tejido", "usar_alineadas", "modelo_principal", "converged",
        "modo_tejido", "seleccion_percentil", "seleccion_umbral_t2_us", "seleccion_n_pixeles",
        "t2_bw_us", "t2_pw_us", "t2_bm_us", "t2_mono_us",
        "fraccion_agua", "fraccion_grasa",
        "r2_ajuste", "rmse", "created_at",
    ]
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        if rows:
            df_roi = pd.DataFrame([r.model_dump(exclude={"object_id"}) for r in rows])
            df_roi.to_excel(writer, sheet_name="DatosROI", index=False)
        if analyses:
            df_sum = pd.DataFrame([
                {k: getattr(a, k, None) for k in summary_keys} for a in analyses
            ])
            df_sum.to_excel(writer, sheet_name="ResultadosT2", index=False)
        # Garantiza al menos una hoja para que el archivo sea válido.
        if not rows and not analyses:
            pd.DataFrame([{"info": "sin datos"}]).to_excel(writer, sheet_name="Vacio", index=False)
    buf.seek(0)
    return buf


def _xlsx_response(buf: io.BytesIO, filename: str) -> StreamingResponse:
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/roi-data/export",
    summary="Exportar a Excel: un análisis (analysis_id) o todos los de un sujeto (paciente_id)",
    description=(
        "Genera un Excel (.xlsx) desde Parse Server. Dos modos (mutuamente excluyentes):\n"
        "- **analysis_id**: libro rico de un análisis (DatosROI + ResultadosT2 + CurvasAjuste + Metricas).\n"
        "- **paciente_id**: TODOS los análisis del sujeto en un solo archivo "
        "(DatosROI combinado + ResultadosT2 con una fila por análisis).\n\n"
        "Para exportar **toda la base**, usar `/roi-data/export-all`."
    ),
    responses={
        200: {"content": {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {}}},
        404: {"description": "Sin datos"},
        422: {"description": "Parámetros inválidos"},
    },
)
async def export_roi_data(
    analysis_id: Optional[str] = Query(None, description="ID del análisis a exportar"),
    paciente_id: Optional[str] = Query(None, description="ID del sujeto: exporta TODOS sus análisis"),
):
    if analysis_id and paciente_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Especifica 'analysis_id' O 'paciente_id', no ambos.",
        )

    # ── Modo sujeto: todos los análisis del paciente ──
    if paciente_id:
        rows, history = await asyncio.gather(
            asyncio.to_thread(parse_service.get_roi_data_for_bulk_export, paciente_id),
            asyncio.to_thread(parse_service.list_analyses, paciente_id, 10000),
        )
        if not rows and not history.items:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No hay datos para el sujeto '{paciente_id}'.",
            )
        buf = _build_bulk_workbook(rows, history.items)
        return _xlsx_response(buf, f"analisis_paciente_{paciente_id}.xlsx")

    # ── Modo análisis individual (comportamiento original) ──
    if not analysis_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Falta 'analysis_id' o 'paciente_id'. Para toda la base usa /roi-data/export-all.",
        )

    rows = await asyncio.to_thread(parse_service.get_all_roi_data_for_export, analysis_id)
    analysis_doc = await asyncio.to_thread(parse_service.get_analysis_by_analysis_id, analysis_id)
    if not rows and analysis_doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No hay datos para el análisis '{analysis_id}'.",
        )
    buf = _build_single_analysis_workbook(analysis_id, rows, analysis_doc)
    return _xlsx_response(buf, f"analisis_{analysis_id}.xlsx")


@router.get(
    "/roi-data/export-all",
    summary="Exportar TODA la base de datos ROI a Excel (para el análisis final)",
    description=(
        "Genera un Excel (.xlsx) con todas las filas DatosROI de la base y un resumen "
        "ResultadosT2 (una fila por análisis). Filtros opcionales por rango de fecha de "
        "reconstrucción (`fecha_desde` / `fecha_hasta`, formato YYYY-MM-DD)."
    ),
    responses={
        200: {"content": {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {}}},
        404: {"description": "Base vacía"},
    },
)
async def export_all_roi_data(
    fecha_desde: Optional[str] = Query(None, description="Filtro: fecha >= (YYYY-MM-DD)"),
    fecha_hasta: Optional[str] = Query(None, description="Filtro: fecha <= (YYYY-MM-DD)"),
):
    rows, history = await asyncio.gather(
        asyncio.to_thread(
            parse_service.get_roi_data_for_bulk_export, None, fecha_desde, fecha_hasta,
        ),
        asyncio.to_thread(parse_service.list_analyses, None, 10000),
    )

    # El historial no filtra por fecha en Parse aquí; lo acotamos en memoria si aplica.
    analyses = history.items
    if fecha_desde or fecha_hasta:
        def _in_range(a: Any) -> bool:
            f = getattr(a, "fecha_reconstruccion", None) or ""
            if fecha_desde and f < fecha_desde:
                return False
            if fecha_hasta and f > fecha_hasta:
                return False
            return True
        analyses = [a for a in analyses if _in_range(a)]

    if not rows and not analyses:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No hay datos ROI en la base para el rango indicado.",
        )
    buf = _build_bulk_workbook(rows, analyses)
    return _xlsx_response(buf, "analisis_base_completa.xlsx")


@router.get(
    "/roi-data/file/{analysis_id}",
    summary="Descargar Excel guardado en disco junto al análisis",
    description=(
        "Sirve el archivo `datos_roi.xlsx` guardado en `/analysis/{analysis_id}/` "
        "durante la ejecución del pipeline. Más rápido que el export desde Parse."
    ),
    responses={
        200: {"content": {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {}}},
        404: {"description": "Archivo no encontrado"},
    },
)
async def get_roi_data_file(analysis_id: str):
    excel_path = Path(ANALYSIS_DIR) / analysis_id / "datos_roi.xlsx"
    if not excel_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Excel de análisis '{analysis_id}' no encontrado en disco.",
        )
    return FileResponse(
        path=str(excel_path),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=f"datos_roi_{analysis_id}.xlsx",
    )
