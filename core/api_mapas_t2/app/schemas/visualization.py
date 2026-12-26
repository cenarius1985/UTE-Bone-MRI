"""
Schemas para Etapa 8 — Visualización, stats, comparación y export Excel.
"""

from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field

# Encuadre de las imágenes: «mascara» recorta a la caja cuadrada de la
# segmentación con 30 % de margen (el zoom, la misma caja del informe PDF);
# «completa» deja el campo de visión entero.
Encuadre = Literal["mascara", "completa"]

_DESC_ENCUADRE = (
    "Encuadre de la imagen. `mascara` (por defecto): recortada a la caja "
    "cuadrada de la segmentación con 30 % de margen a cada lado —el zoom— y "
    "agrandada sin interpolar (bloques de píxeles exactos). `completa`: la "
    "imagen entera, como antes del encuadre."
)


class OverlayRequest(BaseModel):
    """Body de POST /api/v1/t2-map/{t2_map_id}/overlay."""

    vmin_us: Optional[float] = Field(
        default=None,
        description="Si None, se calcula como percentil 5 de los píxeles válidos.",
    )
    vmax_us: Optional[float] = Field(
        default=None,
        description="Si None, se calcula como percentil 95 de los píxeles válidos.",
    )
    colormap: Literal["viridis", "magma", "inferno", "turbo", "plasma", "cividis"] = "viridis"
    alpha: float = Field(default=0.65, ge=0.0, le=1.0)
    base_te_us: Optional[int] = Field(
        default=None,
        description="TE (µs) a usar como anatomía. Si None, primer TE (más corto).",
    )
    encuadre: Encuadre = Field(default="mascara", description=_DESC_ENCUADRE)


class OverlayResponse(BaseModel):
    overlay_url: str
    colorbar_url: str
    params: Dict[str, object]


# ── PRD 12 — Índice de porosidad dual-eco por píxel ──────────────────────────


class PiOverlayRequest(BaseModel):
    """Body de POST /api/v1/t2-map/{t2_map_id}/pi-overlay."""

    te_corto_us: float = Field(
        ..., gt=0,
        description="TE corto objetivo (µs). Se ancla al eco disponible más cercano.",
    )
    te_largo_us: float = Field(
        ..., gt=0,
        description="TE largo objetivo (µs). Se ancla al eco disponible más cercano.",
    )
    vmin_pi: Optional[float] = Field(
        default=None,
        description=(
            "Límite inferior del rango de color, en %. Si se dan `vmin_pi` y "
            "`vmax_pi`, el rango es manual; si falta alguno, ese lado sale de `escala`."
        ),
    )
    vmax_pi: Optional[float] = Field(
        default=None,
        description="Límite superior del rango de color, en % (ver `vmin_pi`).",
    )
    escala: Literal["0-100", "auto"] = Field(
        default="0-100",
        description=(
            "Rango de color cuando no se da uno manual. `0-100`: la escala natural "
            "del PI, la MISMA en todos los mapas — un color es el mismo PI en "
            "cualquier mapa o sujeto. `auto`: p5–p95 de los píxeles del propio mapa, "
            "más contraste, pero los colores dejan de ser comparables entre mapas."
        ),
    )
    colormap: Literal["viridis", "magma", "inferno", "turbo", "plasma", "cividis"] = "viridis"
    alpha: float = Field(default=0.65, ge=0.0, le=1.0)
    base_te_us: Optional[int] = Field(
        default=None,
        description="TE (µs) de la anatomía base. Si None, primer TE (más corto).",
    )
    encuadre: Encuadre = Field(default="mascara", description=_DESC_ENCUADRE)


class PiStats(BaseModel):
    n_pixels: int
    pi_mean: Optional[float] = None
    pi_median: Optional[float] = None
    pi_p05: Optional[float] = None
    pi_p95: Optional[float] = None
    # Píxeles con PI > 100 %: en la escala 0–100 se pintan saturados (como 100),
    # así que se cuentan en vez de quedarse invisibles. Ausente en los PI
    # generados antes de contarlo.
    n_sobre_100: int = 0


class PiOverlayResponse(BaseModel):
    t2_map_id: str
    overlay_url: str
    colorbar_url: str
    pi_map_url: str
    # Figura de publicación (mapa + colorbar vertical derecha, 4x, inglés).
    # None en pi_previo de generaciones anteriores a la figura.
    figura_url: Optional[str] = None
    te_corto_efectivo_us: float
    te_largo_efectivo_us: float
    # De qué espacio de señal salió el PI (npy crudo / png con echo_scale) —
    # mismo contrato que la marca `fuente` de los mapas T2.
    fuente: Dict[str, object] = Field(default_factory=dict)
    stats: PiStats
    params: Dict[str, object]


class PiInfoResponse(BaseModel):
    """GET /t2-map/{id}/pi-info — rejilla de TEs de la serie del mapa + último
    PI generado (recálculo persistido), para poblar los SELECTS y mostrar el
    PI ya calculado sin repetir el cálculo."""
    t2_map_id: str
    tes_us: List[float]
    pi_previo: Optional[PiOverlayResponse] = None


class T2HistogramData(BaseModel):
    bins_us: List[float]
    counts: List[int]


class RecorteMascara(BaseModel):
    """Caja cuadrada (píxeles de la imagen original) en la que se encuadran
    las imágenes del mapa: encierra la segmentación con 30 % de margen."""
    y0: int
    y1: int
    x0: int
    x1: int


class T2StatsResponse(BaseModel):
    t2_map_id: str
    n_pixels_cortical: int
    n_pixels_fitted: int
    #: Píxeles válidos cuyo T2 superó el techo físico (1e9 µs): ajuste
    #: divergido (visto: 1e18). Se EXCLUYEN de mean/percentiles/histograma
    #: y se reportan acá — la divergencia se cuenta, no se esconde.
    n_pixels_diverged: int = 0

    t2_mean_us: Optional[float]
    t2_median_us: Optional[float]
    t2_std_us: Optional[float]
    t2_p05_us: Optional[float]
    t2_p25_us: Optional[float]
    t2_p75_us: Optional[float]
    t2_p95_us: Optional[float]
    r2_mean: Optional[float]

    histogram: T2HistogramData

    #: Caja en la que se encuadran las imágenes del mapa cuando el encuadre es
    #: «mascara». None si el mapa no tiene ninguna máscara que encuadrar.
    recorte_mascara: Optional[RecorteMascara] = None
    #: Parámetros con los que está pintado el overlay T2* guardado: los del
    #: último repintado o, si nunca se repintó, los del cálculo. `encuadre` es
    #: None en los mapas anteriores al encuadre (la imagen está completa).
    overlay_params: Optional[Dict[str, object]] = None


class DatosLog(BaseModel):
    """Fracción de píxeles por bin del histograma logarítmico (bins comunes a
    todas las series de la sesión)."""
    centros_us: List[float]
    fraccion: List[float]


class DatosAcumulada(BaseModel):
    """Distribución acumulada: porcentaje de píxeles con T2* ≤ cada valor."""
    t2_us: List[float]
    porcentaje: List[float]


class SenalPorEco(BaseModel):
    """Señal (cuentas) de los píxeles ajustados en cada eco: media ± 1 desviación
    estándar —la entrada real del ajuste."""
    te_us: List[float]
    media: List[float]
    std: List[float]


class SerieDistribucion(BaseModel):
    t2_map_id: str
    serie: str
    label: str
    #: Píxeles con los que están hechas las curvas (ajustados y no divergidos).
    n_pixels: int
    t2_median_us: Optional[float] = None
    #: El histograma propio de la serie (50 bins entre su mínimo y su máximo).
    histograma: Optional[T2HistogramData] = None
    #: None si la serie no tiene píxeles o el histograma logarítmico no se
    #: puede construir (ver `log_no_disponible`).
    log: Optional[DatosLog] = None
    acumulada: Optional[DatosAcumulada] = None
    #: None si la serie con la que se calculó el mapa ya no está en disco.
    senal_por_eco: Optional[SenalPorEco] = None


class DistribucionResponse(BaseModel):
    """GET /t2-map/{id}/distribucion — los datos de las gráficas de distribución
    de la sesión del mapa (Total, Water, Fat): las mismas series que dibuja el
    informe PDF."""
    t2_map_id: str
    series: List[SerieDistribucion]
    #: Por qué no se pudo construir el histograma logarítmico (None si salió).
    log_no_disponible: Optional[str] = None
    #: Qué corrección aplica el ajuste sobre la señal graficada.
    nota_senal: str


class ComparisonRow(BaseModel):
    metrica: str
    total: Optional[object] = None
    water: Optional[object] = None
    fat: Optional[object] = None


class ComparisonResponse(BaseModel):
    t2_id: Optional[str] = None
    t2_water_id: Optional[str] = None
    t2_fat_id: Optional[str] = None
    rows: List[ComparisonRow]
    overlays: Dict[str, Optional[str]] = Field(
        default_factory=dict,
        description="URLs de overlays para los 3 mapas (claves: total/water/fat).",
    )
