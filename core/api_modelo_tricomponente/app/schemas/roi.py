"""
Schemas para selección y validación de ROI.
"""

from typing import List, Literal, Optional, Tuple
from pydantic import BaseModel, field_validator


class ROICircle(BaseModel):
    """ROI circular definida por centro y radio en coordenadas de imagen original."""
    tipo: Literal["circulo"] = "circulo"
    library_id: Optional[int] = None
    library_revision: Optional[int] = None
    library_label: Optional[str] = None
    nombre: Literal["TEJIDO", "MEDULA", "RUIDO"]
    cx: int          # coordenada x del centro (píxeles imagen original)
    cy: int          # coordenada y del centro (píxeles imagen original)
    r: int           # radio (píxeles imagen original)


class ROIPolygon(BaseModel):
    """ROI de forma libre (polígono) en coordenadas de imagen original."""
    tipo: Literal["libre"] = "libre"
    library_id: Optional[int] = None
    library_revision: Optional[int] = None
    library_label: Optional[str] = None
    nombre: Literal["TEJIDO", "MEDULA", "RUIDO"]
    points: List[List[int]]   # [[x1,y1],[x2,y2],...] en píxeles originales


class ROIPixelSet(BaseModel):
    """
    ROI de TEJIDO definida como un conjunto de píxeles dispersos — feature
    "selección por decaimiento rápido" y, desde el PRD 11, también las LÍNEAS
    de la segmentación (perfil de porosidad a lo largo del hueso).

    Procedencia según `origen`:
      - Mapa T2: las posiciones provienen de `GET /pixel-analysis/{id}/select`
        de api_mapas_t2 (el P% de píxeles con T2 más corto) y están en
        coordenadas de la imagen ALINEADA. Por eso el análisis fuerza
        `usar_alineadas=True` cuando llega este tipo.
      - Líneas de segmentación (PRD 11): los píxeles del trayecto cortical
        (borde interno → externo) de las líneas interpoladas sobre una máscara
        confirmada de api_segmentacion, en coordenadas de la imagen ORIGINAL
        de la recon de esa máscara (`mask_ref` dice cuál). La geometría PNG↔NPY
        de una misma recon es idéntica (el echo_scale_factor del PNG cambia
        intensidades, no posiciones), así que se leen igual sobre el NPY crudo
        sin reescalado.
    Sólo aplica a TEJIDO (cortical); MEDULA y RUIDO siguen como círculo o
    polígono manual.
    """
    tipo: Literal["pixeles"] = "pixeles"
    nombre: Literal["TEJIDO"] = "TEJIDO"
    pixels: List[List[int]]              # [[x,y],...] (alineada si Mapa T2, original si líneas)
    # Trazabilidad (se copia a metadata / Excel; no afecta el ajuste):
    source_pixel_analysis_id: Optional[str] = None
    percentile: Optional[float] = None
    threshold_t2_us: Optional[float] = None
    # PRD 11: procedencia de las líneas de segmentación (None = Mapa T2).
    origen: Optional[str] = None         # 'lineas_segmentacion' | None
    mask_ref: Optional[str] = None       # máscara de api_segmentacion origen
    tramo_ref: Optional[str] = None      # job pln_ del preview de líneas (opcional)


class ROIValidateRequest(BaseModel):
    """
    Request de validación de ROI.

    Las coordenadas deben estar en espacio de imagen original (no reescalada).
    Si el canvas aplicó un factor de escala al mostrar la imagen,
    el frontend debe dividir todas las coords por ese factor antes de enviar.
    """
    date: str
    folder: str
    algorithm: str
    image_type: str
    filename: str          # imagen de referencia para obtener dimensiones
    tipo_tejido: Literal["cortical", "medula", "tejido", "grasa"]
    rois: List[ROICircle]  # por ahora solo círculos; polígonos en futura etapa
    escala_canvas: float = 1.0   # factor informativo (la API trabaja en coords originales)

    @field_validator("rois")
    @classmethod
    def validate_rois_count(cls, v, info):
        # Validación básica: deben enviarse las ROIs requeridas
        nombres = {r.nombre for r in v}
        if not nombres:
            raise ValueError("Se requiere al menos una ROI.")
        return v


class ROIAdjusted(BaseModel):
    """ROI ajustada después de la validación."""
    nombre: str
    tipo: str
    cx: int
    cy: int
    r: int
    fue_ajustada: bool = False


class ROIValidateResponse(BaseModel):
    """Resultado de la validación de ROI."""
    valid: bool
    rois_ajustadas: List[ROIAdjusted]
    errores: List[str] = []
    advertencias: List[str] = []
    image_width: int
    image_height: int
