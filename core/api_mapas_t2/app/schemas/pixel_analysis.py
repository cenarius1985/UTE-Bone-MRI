"""
Schemas para el análisis T2* pixel-wise sobre una máscara ARBITRARIA
(feature "selección por decaimiento rápido" — ver
`docs/runbooks/contexto-analisis-t2-seleccion-decaimiento-rapido.md`).

A diferencia de Etapa 5 (`t2_map.py`), aquí la máscara NO viene de un
`segmentation_id` de mapas-t2 sino que se envía directamente en el request —
producida por cualquier opción del módulo `/admin/segmentacion`. El servicio
ajusta el T2 por píxel UNA sola vez y persiste la tabla `{x, y, T2_us, R2}`;
la selección del percentil (Etapa 4) opera sobre esa tabla cacheada.
"""

from datetime import datetime
from typing import List, Literal, Optional

from app.core.config import ReconstructionAlgorithm
from pydantic import BaseModel, Field, model_validator


class PixelMask(BaseModel):
    """
    Máscara de píxeles en espacio de imagen ORIGINAL/ALINEADA. Tres formatos para
    cubrir todas las salidas del módulo de segmentación:

      - "coords"   → `coords`: [[x,y], ...] de los píxeles en primer plano.
      - "polygons" → `polygon_external` (obligatorio) + `polygon_internal`
                     (opcional). Anillo cortical = externo AND NOT interno.
      - "rle"      → `shape`: [H,W] + `counts`: run-length row-major (alterna
                     background/foreground empezando por background).
    """

    format: Literal["coords", "polygons", "rle"]

    coords: Optional[List[List[int]]] = None

    polygon_external: Optional[List[List[int]]] = None
    polygon_internal: Optional[List[List[int]]] = None

    shape: Optional[List[int]] = None
    counts: Optional[List[int]] = None

    @model_validator(mode="after")
    def _check_payload(self) -> "PixelMask":
        if self.format == "coords" and not self.coords:
            raise ValueError("format='coords' requiere `coords` no vacío.")
        if self.format == "polygons" and not self.polygon_external:
            raise ValueError("format='polygons' requiere `polygon_external`.")
        if self.format == "rle" and (not self.shape or self.counts is None):
            raise ValueError("format='rle' requiere `shape` y `counts`.")
        if self.format == "rle" and self.shape is not None and len(self.shape) != 2:
            raise ValueError("`shape` debe ser [H, W].")
        return self


class PixelAnalysisRequest(BaseModel):
    """Body de POST /api/v1/pixel-analysis."""

    date: str
    folder: str
    algorithm: ReconstructionAlgorithm
    image_type: str = "magnitude"

    mask: PixelMask

    modelo: Literal["mono", "mono-fat"] = "mono"
    threshold_snr: float = Field(
        default=5.0,
        ge=0.0,
        description="SNR mínimo del primer eco para considerar el píxel ajustable.",
    )
    usar_alineadas: bool = Field(
        default=True,
        description=(
            "Preferir la serie ALINEADA (`{image_type}_alineadas/`) si existe. "
            "Si es False, o la carpeta alineada no existe, se usan las imágenes "
            "CRUDAS (`{image_type}/`) — mismo criterio que la ROI clásica. La "
            "alineación no es obligatoria: si el paciente no se movió, las crudas "
            "evitan manipular la imagen (que puede sesgar el ajuste de relajación)."
        ),
    )


class AlignSpaceInfo(BaseModel):
    """
    De qué espacio salió la serie usada por el ajuste pixel-wise. Alimenta la
    advertencia de la UI (crudas vs alineadas + detalle técnico).
    """

    espacio: Literal["alineadas", "crudas"]
    metodo: Optional[str] = None                       # "ECC" cuando alineadas
    desplazamiento_promedio_px: Optional[float] = None
    desplazamiento_max_px: Optional[float] = None
    n_imagenes: Optional[int] = None
    fecha: Optional[str] = None                         # ISO 8601 (mtime de metrics.json)


class PixelAnalysisLaunchResponse(BaseModel):
    """Respuesta 202 al lanzar un análisis pixel-wise sobre máscara."""

    pixel_analysis_id: str
    poll_url: str
    message: str = "Análisis pixel-wise iniciado."


class SelectedPixel(BaseModel):
    """Un píxel seleccionado por percentil de decaimiento."""

    x: int
    y: int
    t2_us: float
    r2: float


class PixelSelectionResponse(BaseModel):
    """
    Respuesta de GET /pixel-analysis/{id}/select?percentile=P.

    Ordena la tabla cacheada por T2 y devuelve el P% más rápido (T2 más corto)
    con un overlay que muestra dónde caen esos píxeles sobre la anatomía.
    """

    pixel_analysis_id: str
    percentile: float
    order: Literal["asc", "desc"]
    threshold_t2_us: Optional[float] = None   # T2 del último píxel incluido
    n_selected: int
    n_total: int
    pixels: List[SelectedPixel] = []
    overlay_url: Optional[str] = None


class PixelAnalysisJobResponse(BaseModel):
    """Estado de un job de análisis pixel-wise (polling)."""

    pixel_analysis_id: str
    status: Literal["PENDING", "RUNNING", "COMPLETED", "FAILED"]
    poll_url: str
    created_at: datetime
    completed_at: Optional[datetime] = None

    # Resultados (sólo cuando status=COMPLETED)
    n_pixels_mask: Optional[int] = None      # píxeles dentro de la máscara de entrada
    n_pixels_total: Optional[int] = None     # píxeles convergidos (filas de la tabla)
    t2_min_us: Optional[float] = None
    t2_median_us: Optional[float] = None
    t2_max_us: Optional[float] = None
    pixel_table_url: Optional[str] = None
    modelo: Optional[str] = None
    elapsed_s: Optional[float] = None
    parse_object_id: Optional[str] = None
    error: Optional[str] = None
    message: str

    # Espacio efectivo usado por el ajuste (crudas vs alineadas) + detalle técnico.
    usar_alineadas_efectivo: Optional[bool] = None
    align_info: Optional[AlignSpaceInfo] = None
