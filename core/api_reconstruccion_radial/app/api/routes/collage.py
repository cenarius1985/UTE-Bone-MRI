"""
Collage UTE para la plataforma (skill collage-ute incorporado).

POST /collage/generate  → genera collage de N ecos + hoja (hero) en la
                          carpeta de la recon, servibles por /resultados/
GET  /collage/check      → verifica el formato del collage generado
"""

from typing import Optional

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from app.services import collage_ute_service as cu

router = APIRouter()


class CollageRequest(BaseModel):
    carpeta: str = Field(..., description="Carpeta de la recon (HHMMSS_TIBIA-...)")
    algoritmo: str = Field(default="cs", description="Algoritmo (cs/sense/rss)")
    fecha: Optional[str] = Field(default=None, description="YYYY-MM-DD (opcional)")


def _url_desde_ruta(ruta_abs: str) -> str:
    """Ruta absoluta /results/... → URL relativa que sirve nginx."""
    idx = ruta_abs.find("/results/")
    return "/resultados/" + ruta_abs[idx + len("/results/"):].replace("\\", "/")


@router.post(
    "/collage/generate",
    summary="Generar collage UTE (N ecos auto-adaptativo + hoja con primer eco grande)",
    description=(
        "Puerto del skill collage-ute: fuente npy COMPLEJOS, ventana global "
        "p99.5 del primer eco. Grilla auto-adaptativa al número de ecos "
        "(12 → 3×4 canónico congelado 2051×1538; otro N → cols=ceil(sqrt(N)), "
        "celdas sobrantes transparentes al final). Genera dos PNG en "
        "<algo>/png/collage/ (carpeta PROPIA: png/magnitude/ lo lista el "
        "análisis T2* y un collage ahí lo contamina): `collage_ute.png` "
        "y `primer_corte.png` (primer eco ×4, 1024 px, hoja separada). "
        "Idempotente: regenerar sobreescribe."
    ),
    tags=["Collage UTE"],
)
async def generate(body: CollageRequest) -> dict:
    import re as _re
    # defensa: carpeta sin rutas (misma regla que dat_file del cartesiano)
    if _re.search(r"[/\\]|\.\.", body.carpeta):
        raise HTTPException(422, "carpeta debe ser un nombre, sin rutas")
    ruta = cu.buscar_recon(body.carpeta, body.algoritmo, body.fecha)
    if not ruta:
        raise HTTPException(
            404, f"no se encontró {body.algoritmo}/numpy/complex para "
                 f"'{body.carpeta}'" + (f" en {body.fecha}" if body.fecha else ""))
    try:
        res = cu.generar_collages(ruta)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    return {
        "ok": True,
        "carpeta": body.carpeta,
        "algoritmo": body.algoritmo,
        "ventana": res["ventana"],
        "urls": {
            "collage": _url_desde_ruta(res["canonico"]),
            "primer_corte": _url_desde_ruta(res["primer_corte"]),
        },
    }


class CollageCheckRequest(BaseModel):
    carpeta: str
    algoritmo: str = "cs"
    fecha: Optional[str] = None


@router.get(
    "/collage/check",
    summary="Verificar formato canónico de un collage generado",
    tags=["Collage UTE"],
)
async def check(carpeta: str, algoritmo: str = "cs", fecha: Optional[str] = None) -> dict:
    ruta = cu.buscar_recon(carpeta, algoritmo, fecha)
    if not ruta:
        raise HTTPException(404, "recon no encontrada")
    import os
    png = os.path.join(ruta, "png", "collage", "collage_ute.png")
    if not os.path.isfile(png):
        raise HTTPException(404, "collage no generado aún (POST /collage/generate)")
    res = cu.verificar_canonico(png)
    return res
