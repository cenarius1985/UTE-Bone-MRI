"""
Endpoint de dashboard MRI-UTE.

GET  /api/v1/dashboard/stats
    -> Consolida estadisticas de pacientes, estudios y analisis T2*
       invocando Cloud Functions de Parse Server.
"""

import asyncio
import logging
from datetime import datetime

import httpx
from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.core.config import PARSE_APP_ID, PARSE_MASTER_KEY, PARSE_SERVER_URL
from app.schemas.dashboard import DashboardStats, PatientStats, StudyStats, T2Stats

logger = logging.getLogger(__name__)
router = APIRouter()


def _headers() -> dict:
    return {
        "X-Parse-Application-Id": PARSE_APP_ID,
        "X-Parse-Master-Key": PARSE_MASTER_KEY,
        "Content-Type": "application/json",
    }


def _call_cloud_function(name: str) -> dict:
    """Call a Parse Cloud Function and return the result dict."""
    url = f"{PARSE_SERVER_URL}/functions/{name}"
    try:
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(url, headers=_headers(), json={})
            resp.raise_for_status()
            return resp.json().get("result", {})
    except Exception as exc:
        logger.warning("Cloud Function %s failed: %s", name, exc)
        return {}


@router.get(
    "/dashboard/stats",
    response_model=DashboardStats,
    summary="Estadisticas del dashboard MRI-UTE",
    description=(
        "Consolida estadisticas de pacientes, estudios y analisis T2* "
        "desde Parse Server."
    ),
)
async def get_dashboard_stats():
    try:
        patient_raw, study_raw, t2_raw = await asyncio.gather(
            asyncio.to_thread(_call_cloud_function, "getDashboardPatientStats"),
            asyncio.to_thread(_call_cloud_function, "getDashboardStudyStats"),
            asyncio.to_thread(_call_cloud_function, "getDashboardT2Stats"),
        )
        return DashboardStats(
            pacientes=PatientStats(**patient_raw) if patient_raw else PatientStats(),
            estudios=StudyStats(**study_raw) if study_raw else StudyStats(),
            t2star=T2Stats(**t2_raw) if t2_raw else T2Stats(),
            generado_en=datetime.utcnow().isoformat() + "Z",
        )
    except Exception as exc:
        logger.error("Dashboard stats error: %s", exc)
        return JSONResponse(
            status_code=503,
            content={"detail": f"Parse Server no disponible: {exc}"},
        )
