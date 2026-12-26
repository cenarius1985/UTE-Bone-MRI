"""
Endpoints CRUD para el registro de pacientes del estudio MRI-US.

POST   /registro/pacientes               → crear paciente
GET    /registro/pacientes               → listar pacientes
GET    /registro/pacientes/export/excel  → exportar Excel (DEBE ir antes de {id})
GET    /registro/pacientes/{id}          → obtener paciente
PUT    /registro/pacientes/{id}          → actualizar paciente (parcial)
DELETE /registro/pacientes/{id}          → eliminar paciente
"""

from __future__ import annotations

import asyncio
import io

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import Response, StreamingResponse

from app.schemas.registro_paciente import (
    PacienteCreate,
    PacienteListResponse,
    PacienteResponse,
    PacienteUpdate,
)
from app.services import registro_paciente_service as svc

router = APIRouter()


@router.post(
    "/registro/pacientes",
    response_model=PacienteResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar nuevo paciente",
    tags=["Registro Pacientes"],
)
async def create_paciente(body: PacienteCreate) -> PacienteResponse:
    try:
        return await asyncio.to_thread(svc.create_paciente, body)
    except svc.ValidacionCamposError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Error al guardar en Parse Server: {exc}",
        )


@router.get(
    "/registro/pacientes",
    response_model=PacienteListResponse,
    summary="Listar pacientes registrados (con filtros y paginación)",
    tags=["Registro Pacientes"],
)
async def list_pacientes(
    limit: int = Query(50, ge=1, le=200),
    skip:  int = Query(0,  ge=0),
    q: str | None = Query(
        None, max_length=100,
        description="Búsqueda textual case-insensitive (código de estudio, sitio, notas)",
    ),
    sexo: str | None = Query(None, pattern="^(M|F)$", description="Filtro exacto de sexo"),
    edad_min: int | None = Query(None, ge=0, le=120, description="Edad mínima (inclusive)"),
    edad_max: int | None = Query(None, ge=0, le=120, description="Edad máxima (inclusive)"),
    sitio: str | None = Query(None, max_length=50, description="Filtro exacto de sitio anatómico"),
    codigo: str | None = Query(None, max_length=100, description="Coincidencia exacta por código de estudio"),
) -> PacienteListResponse:
    try:
        return await asyncio.to_thread(
            svc.list_pacientes, limit, skip, q, sexo, edad_min, edad_max, sitio, codigo
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Error al consultar Parse Server: {exc}",
        )


# ── Exportacion Excel — DEBE estar ANTES de /{object_id} ─────────────────────
# FastAPI resuelve rutas en orden de definicion. Si {object_id} va primero,
# captura la URL "export" como parametro y nunca llega aqui.

@router.get(
    "/registro/pacientes/export/excel",
    summary="Exportar todos los pacientes a Excel",
    description="Genera y descarga un archivo .xlsx con todos los registros de pacientes.",
    tags=["Registro Pacientes"],
)
async def export_pacientes_excel() -> StreamingResponse:
    import pandas as pd
    from datetime import datetime

    try:
        data = await asyncio.to_thread(svc.list_pacientes, 200, 0)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    # Columnas dinamicas (campos_extra): defs activas + inactivas CON datos en
    # el lote exportado, ordenadas por `orden`. Los registros existentes sin
    # extras exportan celdas vacias. Valores SIN redondear (precision completa;
    # el redondeo es cosa del formato de celda, no del dato).
    try:
        from app.services import campos_paciente_service as campos_svc
        defs = (await asyncio.to_thread(campos_svc.list_campos)).campos
    except Exception:
        defs = []
    usadas: set = set()
    for p in data.pacientes:
        usadas.update((p.campos_extra or {}).keys())
    extra_defs = [
        d for d in sorted(defs, key=lambda d: d.orden)
        if d.storage == "campos_extra" and (d.activo or d.field_key in usadas)
    ]
    # Claves con datos cuya def ya no exista (no deberia ocurrir): columna cruda
    huerfanas = sorted(usadas - {d.field_key for d in extra_defs})

    def _col_extra(d) -> str:
        return f"{d.label} ({d.unidad})" if d.unidad else d.label

    def _val_extra(v):
        if v is None:
            return ""
        if isinstance(v, bool):
            return "Si" if v else "No"
        if isinstance(v, list):
            return ", ".join(str(x) for x in v)
        return v

    rows = []
    for p in data.pacientes:
        rows.append({
            "Codigo Estudio":        p.codigo_estudio,
            "Sitio Anatomico":       p.sitio_anatomico,
            "Sexo":                  p.sexo,
            "Edad (anos)":           p.edad,
            "Peso (kg)":             p.peso_kg,
            "Talla (cm)":            p.talla_cm,
            "IMC (kg/m2)":           p.imc,
            "Nivel Deporte":         p.nivel_deporte,
            "Dias Ejercicio/semana": p.dias_ejercicio_semana,
            "Horas Ejercicio/dia":   p.horas_ejercicio_dia,
            "Condicion Riesgo":      ", ".join(p.condicion_riesgo),
            "Toma Farmaco":          "Si" if p.toma_farmaco else "No",
            "FRAX Score (%)":        p.frax_score if p.frax_score is not None else "",
            "PI (US) (adim)":        p.pi_us if p.pi_us is not None else "",
            "PI (MRI) (adim)":       p.pi_mri if p.pi_mri is not None else "",
            "Ct.Th (US) (mm)":       p.ct_th_us if p.ct_th_us is not None else "",
            "Ct.Th (MRI) (mm)":      p.ct_th_mri if p.ct_th_mri is not None else "",
            "T2 Corto* (ms)":        p.t2_corto if p.t2_corto is not None else "",
            "% Senal Corto":         p.pct_senal_corto if p.pct_senal_corto is not None else "",
            "% Senal Largo":         p.pct_senal_largo if p.pct_senal_largo is not None else "",
            "T2 Largo* (ms)":        p.t2_largo if p.t2_largo is not None else "",
            "Fecha Adquisicion":     p.fecha_adquisicion,
            "Enlace":                p.enlace or "",
            "Notas":                 p.notas or "",
            "Fecha Registro":        p.created_at or "",
            **{_col_extra(d): _val_extra((p.campos_extra or {}).get(d.field_key))
               for d in extra_defs},
            **{fk: _val_extra((p.campos_extra or {}).get(fk)) for fk in huerfanas},
        })

    df = pd.DataFrame(rows)
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Pacientes")
    buffer.seek(0)

    filename = f"pacientes_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ── Rutas dinamicas — DESPUES de las estaticas ────────────────────────────────

@router.get(
    "/registro/pacientes/{object_id}",
    response_model=PacienteResponse,
    summary="Obtener paciente por ID",
    tags=["Registro Pacientes"],
)
async def get_paciente(object_id: str) -> PacienteResponse:
    try:
        paciente = await asyncio.to_thread(svc.get_paciente, object_id)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Error al consultar Parse Server: {exc}",
        )
    if paciente is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Paciente '{object_id}' no encontrado.",
        )
    return paciente


@router.put(
    "/registro/pacientes/{object_id}",
    response_model=PacienteResponse,
    summary="Actualizar paciente (parcial)",
    description="Actualiza solo los campos proporcionados. Recalcula IMC si cambia peso o talla.",
    tags=["Registro Pacientes"],
)
async def update_paciente(object_id: str, body: PacienteUpdate) -> PacienteResponse:
    try:
        paciente = await asyncio.to_thread(svc.update_paciente, object_id, body)
    except svc.ValidacionCamposError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Error al actualizar en Parse Server: {exc}",
        )
    if paciente is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Paciente '{object_id}' no encontrado.",
        )
    return paciente


@router.delete(
    "/registro/pacientes/{object_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Eliminar paciente",
    description="Elimina permanentemente un registro de paciente.",
    tags=["Registro Pacientes"],
)
async def delete_paciente(object_id: str):
    try:
        deleted = await asyncio.to_thread(svc.delete_paciente, object_id)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Error al eliminar en Parse Server: {exc}",
        )
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Paciente '{object_id}' no encontrado.",
        )
