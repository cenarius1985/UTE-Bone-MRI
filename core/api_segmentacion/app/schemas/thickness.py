"""
Schemas de la medición de grosor cortical con la cruz (Etapa 11).

El usuario centra una cruz en la cavidad medular; en los 4 brazos (arriba, abajo,
izquierda, derecha) se mide la distancia entre el borde interno y el externo del
hueso cortical → 4 grosores, convertidos a mm con el tamaño del píxel.
"""

from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field, field_validator, model_validator


class Center(BaseModel):
    x: int = Field(..., ge=0)
    y: int = Field(..., ge=0)


class ArmThickness(BaseModel):
    """Grosor medido en un brazo de la cruz."""
    inner_px: Optional[float] = None   # distancia centro → borde interno (px)
    outer_px: Optional[float] = None   # distancia centro → borde externo (px)
    thickness_px: Optional[float] = None
    thickness_mm: Optional[float] = None
    note: Optional[str] = None          # advertencia si el brazo no cruzó ambos bordes


class ThicknessSummary(BaseModel):
    mean_mm: Optional[float] = None
    min_mm: Optional[float] = None
    max_mm: Optional[float] = None
    std_mm: Optional[float] = None
    mean_px: Optional[float] = None


class ThicknessMeasureRequest(BaseModel):
    mask_id: str                                   # máscara final confirmada (Etapa 10)
    center: Center                                  # centro de la cruz (coords px original)
    # El tamaño de píxel se deriva del FOV y los puntos por rayo (Nx) que ingresa
    # el usuario, igual que en mapas_t2: pixel_spacing [mm/px] = FOV [mm] / Nx.
    fov_mm: Optional[float] = None                  # campo de visión (mm)
    nx: Optional[int] = None                         # puntos por rayo = tamaño de matriz
    pixel_spacing_mm: Optional[List[float]] = None  # [sx, sy] directo (fallback opcional)
    arm_length_px: Optional[int] = None             # largo máx de búsqueda por brazo
    rotation_deg: float = Field(0.0, ge=-180.0, le=180.0)  # rotación de la cruz (°, horario)
    analysis_id: Optional[str] = None               # id del análisis (Etapa 12)
    sujeto_id: Optional[str] = None                 # id único del sujeto (Etapa 12)


class ThicknessResponse(BaseModel):
    thk_id: str
    mask_ref: str
    center: Center
    pixel_spacing_mm: Optional[List[float]] = None   # [sy(row), sx(col)] mm/px
    pixel_spacing_source: Optional[str] = None        # fov_nx_manual | dicom_header | manual | none
    rotation_deg: float = 0.0                        # rotación aplicada a la cruz (°)
    thicknesses: Dict[str, ArmThickness]            # up / down / left / right (rotados)
    summary: ThicknessSummary
    overlay_url: str
    excel_url: str
    analysis_id: Optional[str] = None
    sujeto_id: Optional[str] = None
    warnings: List[str] = []
    parse_id: Optional[str] = None


class ThicknessOverlayRequest(BaseModel):
    """Regeneración del overlay de la cruz (Etapa 13) — no recalcula grosores."""
    alpha: float = Field(0.5, ge=0.0, le=1.0)
    mask_color: str = "red"
    cross_color: str = "yellow"
    show_labels: bool = True


class ThicknessOverlayResponse(BaseModel):
    thk_id: str
    overlay_url: str
    alpha: float
    mask_color: str
    cross_color: str
    show_labels: bool


# ── Modo TRAMO (runbook grosor-cortical-tramo.md, Etapa 1) ────────────────────


class TramoMeasureRequest(BaseModel):
    """Medición del grosor PROMEDIO sobre un tramo: dos líneas (inicio y
    término) con rotación COMPARTIDA; se interpolan n_samples líneas de
    medición entre ambas, cada una medida igual que un brazo de la cruz."""
    mask_id: str
    center_start: Center                       # línea de inicio (coords px original)
    center_end: Center                         # línea de término
    rotation_deg: float = Field(0.0, ge=-180.0, le=180.0)  # COMPARTIDA por ambas líneas
    n_samples: Optional[int] = Field(None, ge=2, le=200)   # None = auto (1 cada ~3 px)
    fov_mm: Optional[float] = None
    nx: Optional[int] = None
    pixel_spacing_mm: Optional[List[float]] = None
    arm_length_px: Optional[int] = None
    analysis_id: Optional[str] = None
    sujeto_id: Optional[str] = None


class TramoSample(BaseModel):
    """Una línea de medición del tramo: un centro interpolado y el grosor de
    cada pared (los brazos 'up'/'down' rotados, mismos colores que la cruz)."""
    index: int
    center: Center
    position_px: float                          # distancia al inicio sobre el eje del tramo
    position_mm: Optional[float] = None
    thickness_px_up: Optional[float] = None     # pared del lado 'up' rotado
    thickness_mm_up: Optional[float] = None
    thickness_px_down: Optional[float] = None   # pared del lado 'down' rotado
    thickness_mm_down: Optional[float] = None
    note: Optional[str] = None                  # motivo si alguna pared no cruzó


class TramoSideStats(BaseModel):
    """Estadística de UNA pared a lo largo del tramo (sólo muestras válidas)."""
    n_total: int
    n_valid: int
    n_discarded: int
    mean_mm: Optional[float] = None
    std_mm: Optional[float] = None
    min_mm: Optional[float] = None
    max_mm: Optional[float] = None
    mean_px: Optional[float] = None


class TramoResponse(BaseModel):
    thk_id: str
    mask_ref: str
    center_start: Center
    center_end: Center
    rotation_deg: float
    n_samples: int
    pixel_spacing_mm: Optional[List[float]] = None
    pixel_spacing_source: Optional[str] = None
    sides: Dict[str, TramoSideStats]            # 'up' / 'down' (rotados)
    overall: ThicknessSummary                   # ambas paredes combinadas
    samples: List[TramoSample]
    overlay_url: str = ""                       # banda + líneas muestrales
    excel_url: str = ""                         # Resumen + Distribución
    analysis_id: Optional[str] = None
    sujeto_id: Optional[str] = None
    warnings: List[str] = []
    parse_id: Optional[str] = None              # doc GrosorCortical (si Parse ok)


# ── Método PERPENDICULAR (test.m) — runbook grosor-cortical-perpendicular.md ──
# Tercera opción del paso 5, ADITIVA a Punto (cruz) y Tramo: no usa la máscara,
# mide sobre la intensidad original con perfiles perpendiculares al borde.


class Roi(BaseModel):
    """Rectángulo de interés en píxeles originales; esquinas inclusivas."""
    x0: int = Field(..., ge=0)
    y0: int = Field(..., ge=0)
    x1: int = Field(..., ge=0)
    y1: int = Field(..., ge=0)


class PerpendicularParams(BaseModel):
    """Parámetros del método perpendicular. Todos viajan a la UI (nada oculto);
    los topes de cada campo son los límites de validación y se muestran en su
    texto de ayuda."""
    thr: float = Field(
        100.0, ge=0.0,
        description="Umbral de intensidad (unidades crudas de la imagen): píxel oscuro si I < umbral.",
    )
    length_px: float = Field(
        35.0, gt=0.0, le=500.0,
        description="Largo de cada perfil perpendicular, en píxeles desde el borde hacia la banda oscura.",
    )
    start_offset_px: float = Field(
        3.0, ge=0.0, le=50.0,
        description="Cuántos píxeles arranca el perfil ANTES del borde (lado claro).",
    )
    step_px: float = Field(
        0.1, gt=0.0, le=1.0,
        description="Paso de muestreo del perfil, en píxeles (sólo muestreo sub-píxel).",
    )
    min_mm: float = Field(1.0, ge=0.0, description="Grosor mínimo válido (mm).")
    max_mm: float = Field(7.0, gt=0.0, description="Grosor máximo válido (mm).")
    statistic: Literal["mean_all", "n_smallest", "median"] = Field(
        "mean_all",
        description="Estadística principal: media de todos los válidos | N menores | mediana.",
    )
    n_smallest: int = Field(10, ge=1, le=500, description="N de la estadística «N menores».")
    sampling: Literal["subpixel", "replica"] = Field(
        "subpixel",
        description="subpixel = normal local + interpolación; replica = muestreo literal de test.m.",
    )
    normals: Literal["local", "global"] = Field(
        "local", description="Normal LOCAL por punto del borde o la de la recta global (sólo sub-píxel).",
    )
    window: int = Field(
        4, ge=1, le=50,
        description="Puntos del borde a cada lado para la normal local (sólo normales locales).",
    )
    resid_max_px: float = Field(
        3.0, gt=0.0, le=50.0,
        description="Residuo máximo (px) del punto del borde respecto a la recta ajustada; sobre esto el perfil es atípico.",
    )
    salto_max: int = Field(
        15, ge=1, le=200,
        description="Salto máximo (px) del borde entre dos líneas consecutivas; si se pasa, el rastreo se corta.",
    )

    @model_validator(mode="after")
    def _rango_coherente(self) -> "PerpendicularParams":
        if self.max_mm <= self.min_mm:
            raise ValueError("max_mm debe ser mayor que min_mm (rango válido de grosor).")
        return self


class PerpendicularRequest(BaseModel):
    """Entrada común de preview y medición: rectángulo + punto semilla + límites
    del tramo + tamaño de píxel + parámetros. Coordenadas en píxeles originales."""
    mask_id: str                                   # máscara confirmada del paso 4 (da la imagen)
    roi: Roi
    seed: Center                                   # punto junto al borde cortical (lado claro)
    limit_a: Optional[int] = None                  # límites del tramo sobre el eje de rastreo
    limit_b: Optional[int] = None                  # (fila a fila → filas; None = todo lo rastreado)
    pixel_spacing_mm: Optional[List[float]] = Field(
        None, min_length=2, max_length=2,
        description="[fila, columna] mm/px. Omitir → el del header guardado en la máscara.",
    )
    params: PerpendicularParams = Field(default_factory=PerpendicularParams)
    analysis_id: Optional[str] = None
    sujeto_id: Optional[str] = None

    @field_validator("pixel_spacing_mm")
    @classmethod
    def _spacing_positivo(cls, v: Optional[List[float]]) -> Optional[List[float]]:
        if v is not None and any((x is None or x <= 0) for x in v):
            raise ValueError("el tamaño de píxel debe ser [fila, columna] en mm/px, ambos > 0")
        return v


class PerpendicularPreviewRequest(PerpendicularRequest):
    """Preview sin persistir: devuelve las intensidades de UN sólo perfil."""
    detail_index: Optional[int] = Field(None, ge=0)


class PerpendicularStats(BaseModel):
    """Estadística de un conjunto de perfiles: value_mm = media (mean_all /
    n_smallest) o mediana; std_mm = None con n < 2 y en 'median'."""
    value_mm: Optional[float] = None
    std_mm: Optional[float] = None
    min_mm: Optional[float] = None
    max_mm: Optional[float] = None
    mean_px: Optional[float] = None
    n: int = 0
    members: List[int] = Field(default_factory=list)   # índices de perfil que entran


class PerpendicularProfile(BaseModel):
    """Un perfil perpendicular: punto del borde, cruces de entrada/salida del
    umbral, grosor y estado (valid | out_of_range | outlier | invalid)."""
    index: int
    edge_x: int                                   # píxel del borde (último claro), px originales
    edge_y: int
    dist_mm: float                                # distancia al primer punto del tramo (mm)
    status: str
    reason: Optional[str] = None                  # motivo cuando no es valid
    thickness_px: Optional[float] = None
    thickness_mm: Optional[float] = None
    start: List[float] = Field(..., min_length=2, max_length=2)   # [x, y] inicio del perfil
    end: List[float] = Field(..., min_length=2, max_length=2)     # [x, y] fin del perfil
    entry: Optional[List[float]] = None           # [x, y] cruce de entrada (borde → banda)
    exit: Optional[List[float]] = None            # [x, y] cruce de salida (banda → claro)
    in_statistic: bool = False                    # entra en la estadística principal
    # Intensidades muestreadas (None si no se pidieron); None por muestra fuera de la imagen.
    intensity: Optional[List[Optional[float]]] = None


class PerpendicularHeadline(BaseModel):
    statistic: str
    value_mm: Optional[float] = None
    std_mm: Optional[float] = None
    n: int = 0


class PerpendicularReplica(BaseModel):
    """Valor comparable con test.m: «N menores» con el muestreo literal."""
    available: bool
    reason: Optional[str] = None
    n_total: int = 0
    n_valid: int = 0
    stats: Optional[PerpendicularStats] = None
    # Distancia (mm) entre dos muestras del muestreo literal en este tramo: una
    # línea entera del eje de rastreo por paso. Crece cuando el borde es casi
    # paralelo a ese eje; None si la réplica no está disponible.
    step_mm: Optional[float] = None


class PerpendicularResult(BaseModel):
    """Resultado del método perpendicular (preview y medición comparten forma)."""
    roi: Roi
    seed: Center
    frame: str                                    # 'rows' (fila a fila) | 'cols' (columna a columna)
    limit_a: int                                  # límites del tramo aplicados (px, eje de rastreo)
    limit_b: int
    traced_from: int                              # alcance del rastreo (px, eje de rastreo)
    traced_to: int
    stop_before: Optional[str] = None             # motivo del corte hacia atrás (None = llegó al rectángulo)
    stop_after: Optional[str] = None              # motivo del corte hacia adelante
    edge: List[List[int]]                         # puntos del borde dentro del tramo [[x, y], ...]
    edge_all: List[List[int]]                     # puntos del borde rastreado completo
    fit_line: List[List[float]]                   # recta ajustada: [[x0, y0], [x1, y1]]
    angle_deg: float                              # inclinación del borde (°, 0 = horizontal)
    profile_x_mm: List[float]                     # eje común de los perfiles (mm): origen en el borde, arranca en
                                                  # −start_offset_px (lado claro)
    profiles: List[PerpendicularProfile]
    stats: Dict[str, PerpendicularStats]          # mean_all | n_smallest | median
    headline: PerpendicularHeadline               # estadística principal elegida
    replica: PerpendicularReplica
    representative_index: int                     # perfil mostrado como ejemplo
    warnings: List[str] = Field(default_factory=list)


class RoiHistogram(BaseModel):
    """Histograma de intensidades crudas dentro del rectángulo (ayuda para elegir
    el umbral): 64 cubas entre el mínimo y el máximo del rectángulo."""
    counts: List[int]
    edges: List[float]                      # len(counts) + 1 bordes de cuba
    dark_fraction: float                    # fracción de píxeles con intensidad < umbral


class PerpendicularThresholdRequest(BaseModel):
    """Ayuda para elegir el umbral: qué queda «oscuro» dentro del rectángulo."""
    mask_id: str
    roi: Roi
    thr: float = Field(100.0, ge=0.0)


class PerpendicularThresholdPreview(BaseModel):
    roi: Roi
    thr: float
    thr_mask_png: str                       # data URL PNG del tamaño del rectángulo
    roi_hist: RoiHistogram


class PerpendicularResponse(PerpendicularResult):
    """Resultado + contexto de la medición guardada (thk_id vacío en preview)."""
    thk_id: str = ""
    mask_ref: str = ""
    image_width: int = 0
    image_height: int = 0
    pixel_spacing_mm: List[float] = Field(..., min_length=2, max_length=2)   # [fila, columna]
    pixel_spacing_source: str                    # dicom_header | manual | <otro heredado>
    params: PerpendicularParams = Field(default_factory=PerpendicularParams)
    overlay_url: str = ""
    excel_url: str = ""
    figure_url: str = ""
    analysis_id: Optional[str] = None
    sujeto_id: Optional[str] = None
    parse_id: Optional[str] = None
    created_at: Optional[str] = None   # fecha de guardado (ISO); None en la vista previa
