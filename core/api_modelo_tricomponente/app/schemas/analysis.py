"""
Schemas para el servicio de extracción ROI + Análisis T2* (Etapa 4).
"""

from datetime import datetime
from enum import Enum
from typing import Annotated, Any, Dict, List, Literal, Optional, Union

from app.core.config import ReconstructionAlgorithm
from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.roi import ROICircle, ROIPixelSet, ROIPolygon

# Union discriminada por el campo 'tipo'
ROIDefinition = Annotated[
    Union[ROICircle, ROIPolygon, ROIPixelSet],
    Field(discriminator="tipo"),
]


class AnalysisStatus(str, Enum):
    PENDING   = "PENDING"
    RUNNING   = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED    = "FAILED"


class BatchStatus(str, Enum):
    """Estado AGREGADO de un lote multi-recon: derivado de sus hijos.

    PARTIAL es el estado honesto cuando unas recons terminaron bien y otras
    no: el lote no miente con un FAILED global (escondiendo lo que sí salió)
    ni con un COMPLETED (escondiendo lo que falló).
    """
    PENDING   = "PENDING"
    RUNNING   = "RUNNING"
    PARTIAL   = "PARTIAL"      # mezcla de éxitos y fallos, todos terminales
    COMPLETED = "COMPLETED"    # todos los hijos COMPLETED
    FAILED    = "FAILED"       # todos los hijos FAILED


# ── Request ───────────────────────────────────────────────────────────────────

from app.schemas.engine import Engine


class AnalysisRequestBase(BaseModel):
    engine: Engine | None = None
    """Campos comunes del análisis T2*: todo lo que NO depende de la recon.

    Single y lote comparten fecha/carpeta, tipo de tejido, ROIs y priors; sólo
    difiere si la reconstrucción es una (`algorithm`, POST /analysis) o varias
    (`algorithms`, POST /analysis/batch).
    """
    date: str
    folder: str
    image_type: str = "magnitude"
    usar_alineadas: bool = False  # si True, usa la carpeta {image_type}_alineadas/
    tipo_tejido: Literal["cortical", "medula", "tejido", "grasa"]
    rois: List[ROIDefinition]      # círculos o polígonos libres en píxeles originales
    usar_mle_rician: bool = True
    # ── Sitio anatómico del análisis (M7-A) ──────────────────────────────────
    # Sobre qué hueso cayó ESTE análisis (tibia/peroné/…): en una misma imagen
    # conviven ambos. None = sin declarar → se usa el sitio del registro del
    # paciente (comportamiento histórico). String libre alineado al vocabulario
    # del registro, sin enum cerrado.
    sitio_anatomico: Optional[str] = None

    # ── Origen del prior de médula (modelo tricomponente) ─────────────────────
    # `fijo` (defecto): T2_bm se congela en `t2_bm_fijo_us` y el ajuste queda con
    # 5 parámetros libres en vez de 6. Sólo hacen falta 2 ROIs: cortical + ruido.
    #
    # `roi_medula`: T2_bm se acota a ±50 % del valor medido en la ROI de médula
    # del sujeto. Requiere las 3 ROIs, y si la de médula no llega el análisis
    # FALLA — no cae al valor fijo por su cuenta.
    #
    # El defecto es `fijo` porque la vía medida ya fallaba en el 61 % de los
    # casos: el prior se salía del rango y lo aplastaba un clip silencioso, así
    # que el comportamiento habitual ya era un valor fijo, sólo que arbitrario.
    origen_t2_bm: Literal["fijo", "roi_medula"] = "roi_medula"

    # Congelar T2_bm en el valor MEDIDO por el bi-componente de la ROI de
    # médula (sólo con origen 'roi_medula'): el ajuste queda en 5 libres con
    # un ancla del propio sujeto, sin la ventana ±50 %. El bi-comp ya curó el
    # sesgo del mono (que absorbía la oscilación de la grasa como decaimiento
    # aparente) — es lo que vuelve defendible congelar una MEDIDA. Si el
    # bi-comp no califica (compuertas) el análisis falla ruidosamente: nunca
    # se congela el ancla legado sesgado.
    congelar_ancla_medida: bool = False

    # Ancla de T2* de médula en modo `fijo`, en µs. 50 ms por defecto: el centro
    # del rango [30, 120] ms que el código ya usaba. Ver src/priors.py.
    t2_bm_fijo_us: float = Field(
        default=50_000.0, ge=10_000.0, le=150_000.0,
        description="T2* de médula asumido (µs) en modo fijo. 20-150 ms.",
    )

    # ── Resto de priors del modelo tricomponente ──────────────────────────────
    # Se exponen porque **cambiarlos cambia el resultado**, y un supuesto que
    # decide el resultado tiene que estar a la vista. El criterio para que un
    # campo entre aquí es ese y sólo ese: un control que no hace nada, puesto
    # entre otros que sí lo hacen, erosiona la confianza en todos.
    #
    # La frontera BW/PW es **el prior más influyente del modelo**, más que el de
    # médula: se ha observado `T2_bw` pegado exactamente a ella en 2 de los 3
    # sujetos de la verificación.
    #
    # Desde P6 el rango pydantic es el CINTURÓN EXTERNO (50–50000 µs); el
    # rango fino de edición es editable (t2_bw_pw_split_rango_edicion_us,
    # defecto [300, 5000]) y lo valida priors_efectivos, que conoce el perfil.
    t2_bw_pw_split_us: float = Field(
        default=1_500.0, ge=50.0, le=50_000.0,
        description="Frontera agua ligada / agua de poro (µs). Rango de edición configurable.",
    )
    # Δf NO es un parámetro de ajuste: sale de la física a 0,55 T
    # (3,5 ppm × 42,577 MHz/T × 0,55 T = 81,96 Hz). Editable porque el campo
    # real no es exactamente el nominal, con un rango estrecho a propósito.
    delta_f_hz: float = Field(
        default=82.0, ge=60.0, le=110.0,
        description="Desplazamiento agua-grasa (Hz). 82 Hz a 0,55 T.",
    )

    # ── Priors extendidos (2026-08-15): los ex-bounds hardcodeados ──────────
    # Suelo del pool ultrashort, factor del techo del pool corto, ventana del
    # prior de médula, rango fisiológico y los tres factores del mono. Los
    # DEFAULTS son los valores históricos: usar los defectos no cambia ningún
    # ajuste. Rangos y validación en src/priors.py (fuente única).
    t2_bw_suelo_us: float = Field(
        default=20.0, ge=5.0, le=500.0,
        description="Suelo de T2* del pool ultrashort (µs). Antes 20 fijo.",
    )
    t2_pw_techo_factor: float = Field(
        default=2.0, ge=1.0, le=10.0,
        description="Techo de T2* del pool corto = max(suelo BM, split × este). Rango fijo 1-10×.",
    )
    ajuste_conjunto: bool = Field(default=False, description="Comparar con ajuste conjunto cortical y medular con perfiles de T2*.")
    media_roi: bool = Field(default=False, description="Estimar ruido de la media de magnitudes de la ROI en el refinamiento tricomponente.")
    sigma_prior_bm_relativa: float = Field(default=0.0, ge=0, le=1)
    ventana_prior_relativa: float = Field(
        default=0.5, ge=0.1, le=0.9,
        description="Ventana ± relativa del prior de médula medido (modo roi_medula).",
    )
    t2_bm_rango_fisiologico_us: Optional[List[float]] = Field(
        default=None,
        description="Rango fisiológico de médula [lo, hi] µs. Defecto [30000, 120000].",
    )
    t2_mono_factor_techo: float = Field(
        default=8.0, ge=4.0, le=20.0,
        description="Mono: techo de T2* = este × TE máximo.",
    )
    t2_mono_factor_suelo: float = Field(
        default=0.5, ge=0.2, le=1.0,
        description="Mono: suelo de T2* = este × TE mínimo.",
    )
    t2_mono_techo_absoluto_us: float = Field(
        default=300_000.0, ge=100_000.0, le=1_000_000.0,
        description="Mono: tope absoluto de cordura (µs).",
    )

    # ── P6 (2026-08-15): el techo del pool largo, visible y editable ──────────
    # Un ajuste real clavó T2_pw en 15.000 ms — el techo DERIVADO
    # max(suelo_BM, frontera × 2 estructural), invisible en cualquier panel.
    # El tope explícito entra al max() como ingrediente más: sólo puede
    # levantarlo, nunca abrir huecos en el eje T2*. El FACTOR del techo dejó
    # de ser prior (redundante con el tope explícito): constante estructural.
    t2_pw_techo_us: float = Field(
        default=0.0, ge=0.0, le=200_000.0,
        description="Tope explícito del pool largo (µs). 0 = desactivado.",
    )
    t2_bw_pw_split_rango_edicion_us: Optional[List[float]] = Field(
        default=None,
        description="Rango de edición de la frontera BW/PW [lo, hi] µs. Defecto [300, 5000].",
    )

    # ── P7 (2026-08-24): modo de bandas libres ──────────────────────────────
    # `libre` anula bandas y prior de médula: los TRES T2* ajustan en el
    # rango único [t2_libre_suelo_us, t2_libre_techo_us]. Referencia
    # diagnóstica: si libre y contiguo coinciden, los priors no están
    # decidiendo el resultado. Los análisis de un modo y otro NO son
    # comparables entre sí (queda sellado en priors_usados).
    modo_bandas_t2: Literal["contiguas", "libre"] = Field(
        default="libre",
        description="Bandas de T2*: contiguas (histórico) o libre (P7).",
    )
    t2_libre_suelo_us: float = Field(
        default=0.0, ge=0.0, le=5000.0,
        description="Suelo del rango único de T2* en modo libre (µs). "
                    "Defecto 0 µs (extremo abierto).",
    )
    t2_libre_techo_us: float = Field(
        default=200_000.0, ge=10_000.0, le=300_000.0,
        description="Techo del rango único de T2* en modo libre (µs). "
                    "Defecto 200 ms, por encima del suelo.",
    )

    @field_validator("image_type")
    @classmethod
    def validate_image_type(cls, v: str) -> str:
        allowed = {"magnitude", "phase", "real", "imaginary"}
        if v.lower() not in allowed:
            raise ValueError(f"image_type debe ser uno de: {allowed}")
        return v.lower()

    @field_validator("rois")
    @classmethod
    def validate_rois_not_empty(cls, v):
        if not v:
            raise ValueError("Se requiere al menos una ROI.")
        return v

    @model_validator(mode="after")
    def validate_roi_medula_si_se_pide(self):
        """
        Pedir el prior de la ROI de médula sin mandar esa ROI es un error, no
        algo que resolver cayendo al valor fijo.

        Se comprueba aquí, en el borde del sistema, para que el fallo llegue
        como un 422 con motivo en vez de como un análisis que corrió con un
        supuesto distinto del que se pidió y no lo dijo.

        En modo de bandas LIBRES no aplica: el prior de médula está anulado
        y pedir `roi_medula` (o dejarlo de una sesión anterior) no debería
        exigir una ROI que el ajuste no va a consultar.
        """
        if self.engine is not None:
            if self.tipo_tejido != "cortical" or self.modo_bandas_t2 != "libre":
                raise ValueError("El ajuste complejo requiere cortical y banda libre")
            if not any(r.nombre == "MEDULA" for r in self.rois):
                raise ValueError("El motor complejo requiere la ROI MEDULA")
            if self.engine.use_fieldmap and not self.usar_alineadas:
                raise ValueError("El B₀ hmrGC requiere activar imágenes alineadas")
        if (self.origen_t2_bm == "roi_medula"
                and self.modo_bandas_t2 != "libre"
                and not any(r.nombre == "MEDULA" for r in self.rois)):
            raise ValueError(
                "origen_t2_bm='roi_medula' exige una ROI llamada 'MEDULA'. "
                "Con 2 ROIs (TEJIDO + RUIDO) usar origen_t2_bm='fijo'."
            )
        return self


class AnalysisRequest(AnalysisRequestBase):
    """Análisis sobre UNA reconstrucción — contrato histórico de POST /analysis,
    idéntico al de siempre (sólo hereda de la base para compartir validación)."""
    algorithm: ReconstructionAlgorithm


# ── M9: recálculo desde series extraídas ─────────────────────────────────────

class RecalcularRequest(BaseModel):
    """
    Recalcular un análisis existente con sus propias series (sin re-extraer).

    Sin `priors` (o sin cuerpo) se usa el PERFIL ACTIVO al momento de
    recalcular (lo que esté encendido en el panel, p.ej. bandas libres); si
    nunca se guardó perfil, los del propio análisis. Con priors explícitos,
    esos. El doc nuevo siempre guarda los suyos.

    `batch_id`/`batch_total`: para agrupar un recálculo de lote — los genera el
    frontend (uno por grupo) y viajan a cada doc hijo.

    `fecha_desde`/`fecha_hasta` (masivo): rango EXCLUSIVAMENTE por fecha de
    CREACIÓN del análisis (createdAt, UTC, inclusivo) — la misma semántica que
    el export masivo. Vacíos = todo el histórico.
    `max_docs` (masivo, pruebas): recalcular sólo los primeros N.
    """
    priors: Optional[Dict[str, Any]] = None
    batch_id: Optional[str] = None
    batch_total: Optional[int] = None
    fecha_desde: Optional[str] = None
    fecha_hasta: Optional[str] = None
    max_docs: Optional[int] = None


class RecalcularResponse(BaseModel):
    """Resumen del doc nuevo — la lista/tarjetas se refrescan desde el historial."""
    analysis_id: str
    recalculo_de: Optional[str] = None
    object_id: Optional[str] = None
    #: Sólo para rss sin media del fondo persistida (ver recalc_service).
    aviso_ruido: Optional[str] = None
    t2_bw_us: Optional[float] = None
    t2_pw_us: Optional[float] = None
    t2_bm_us: Optional[float] = None
    fraccion_bw: Optional[float] = None
    fraccion_pw: Optional[float] = None
    fraccion_bm: Optional[float] = None
    fiable: Optional[bool] = None
    params_en_tope: List[str] = []
    motivos_fiabilidad: List[str] = []
    r2_ajuste: Optional[float] = None


class AnalysisBatchRequest(AnalysisRequestBase):
    """Lote multi-recon (POST /analysis/batch): la MISMA definición —ROI, priors,
    tipo de tejido, alineación— replicada a varias reconstrucciones de la misma
    carpeta.

    El orden de `algorithms` es el orden de ejecución; el PRIMERO es la recon
    de REFERENCIA sobre la que se definió la ROI. Cada hijo queda en el
    historial como un análisis independiente (unidos sólo por `batch_id`).
    """
    algorithms: List[ReconstructionAlgorithm]

    # ── Multi-ROI cortical (R7): N secciones del mismo hueso ─────────────────
    # Cada sección es una ROI clásica (círculo/polígono, nombre TEJIDO) que se
    # analiza en cada recon marcada. MÉDULA y RUIDO viven en `rois` y viajan
    # compartidas con todos los hijos. None = flujo M1/M2 (el TEJIDO de rois).
    rois_tejido: Optional[List[ROIDefinition]] = None
    # Etiqueta por sección (misma longitud): lo que distingue los N×M items
    # del historial. Opcional; el backend pone "ROI {i+1}" si no viene.
    etiquetas_tejido: Optional[List[str]] = None
    # ── Sitio anatómico POR SECCIÓN (M7-A) ───────────────────────────────────
    # Paralelo a rois_tejido (misma longitud): las secciones pueden vivir en
    # huesos distintos (tibia + peroné en el mismo lote). Entrada vacía = sin
    # declarar → cae al sitio del análisis o del registro.
    sitios_tejido: Optional[List[str]] = None
    # ── Mapa T2 multi-recon (M7-B) ───────────────────────────────────────────
    # Selección por decaimiento rápido PROPIA por recon: pixel-analysis y
    # selectPixels(P) corren sobre el mapa de CADA recon (misma máscara, mismo
    # percentil). Claves = las recons marcadas; los píxeles nunca se comparten.
    pixeles_por_recon: Optional[Dict[str, ROIPixelSet]] = None

    @field_validator("algorithms")
    @classmethod
    def validate_algorithms(cls, v):
        if not v:
            raise ValueError(
                "algorithms no puede estar vacío: marca al menos una "
                "reconstrucción (1-3)."
            )
        if len(v) != len(set(v)):
            raise ValueError(
                f"algorithms con duplicados: {v}. Cada reconstrucción va una sola vez."
            )
        return v

    @field_validator("rois")
    @classmethod
    def validate_rois_sin_pixeles(cls, v):
        # El modo "Mapa T2" (ROIPixelSet) trae coordenadas de la imagen ALINEADA
        # de UNA reconstrucción concreta y un pixel-analysis asociado: no son
        # transferibles a las demás recons del lote. Se rechaza en la frontera
        # (422) en vez de dejar pasar píxeles que otra recon leería en otra
        # geometría.
        con_pixeles = [r.nombre for r in v if getattr(r, "tipo", "") == "pixeles"]
        if con_pixeles:
            raise ValueError(
                "El lote multi-recon sólo admite ROI clásica (círculo/polígono): "
                f"llegaron ROIs de píxeles ({con_pixeles}) del modo Mapa T2, cuyas "
                "coordenadas pertenecen a la imagen alineada de una sola recon. "
                "Ese modo se lanza por recon individual."
            )
        return v

    @model_validator(mode="after")
    def validate_rois_tejido(self):
        """Reglas del set de secciones y del reparto rois/rois_tejido.

        None = flujo M1/M2, sin cambios. Todo se comprueba aquí (mode=after)
        porque depende de DOS campos a la vez.
        """
        tejidos = [r for r in self.rois if r.nombre == "TEJIDO"]
        if self.rois_tejido is not None and tejidos:
            raise ValueError(
                "rois_tejido y una ROI TEJIDO en rois son excluyentes: las "
                "secciones van en rois_tejido y en rois quedan sólo las "
                "compartidas (RUIDO[, MEDULA])."
            )
        if self.rois_tejido is None and len(tejidos) > 1:
            # _parse_rois resuelve por nombre: varios TEJIDO en un mismo
            # request dejarían ver sólo el último. El lote de N secciones
            # existe justamente para que esto no pase en silencio.
            raise ValueError(
                f"rois trae {len(tejidos)} ROIs TEJIDO: usa rois_tejido para "
                "lanzar una por sección."
            )
        if self.rois_tejido is None:
            return self

        bands = [r for r in self.rois_tejido if getattr(r, "origen", None) in ("franjas_t2","capas_t2")]
        if bands:
            if len({r.origen for r in bands}) != 1 or len(bands)!=len(self.rois_tejido) or len(self.algorithms)!=1:
                raise ValueError("Las capas o franjas requieren una sola reconstrucción y un lote propio.")
            if bands[0].origen=="capas_t2":
                from app.services.depth import validate_layers
                validate_layers(self,bands)
            seen = set()
            for r in bands:
                if not r.pixels:
                    raise ValueError("Franja vacía.")
                for point in r.pixels:
                    if len(point)!=2 or tuple(point) in seen:
                        raise ValueError("Píxel inválido o duplicado en el barrido.")
                    seen.add(tuple(point))
        MAX_SECCIONES = 400 if bands and bands[0].origen=="franjas_t2" else 20
        if not self.rois_tejido:
            raise ValueError("rois_tejido no puede estar vacío: quítalo o manda 1..20.")
        if len(self.rois_tejido) > MAX_SECCIONES:
            raise ValueError(
                f"rois_tejido trae {len(self.rois_tejido)} secciones (máx {MAX_SECCIONES})."
            )
        mal_nombre = [i for i, r in enumerate(self.rois_tejido) if r.nombre != "TEJIDO"]
        if mal_nombre:
            raise ValueError(
                f"rois_tejido[{mal_nombre}]: toda sección debe llamarse TEJIDO "
                "(las compartidas RUIDO/MEDULA van en rois)."
            )
        # Tipos de sección: círculo/polígono siempre; píxeles SÓLO con UNA
        # recon marcada (PRD 11 — líneas de segmentación). La razón del
        # rechazo histórico se preserva: las coordenadas de un set de píxeles
        # pertenecen a UNA recon concreta y no son transferibles a las demás.
        permitidos = ("circulo", "libre") + (
            ("pixeles",) if len(self.algorithms) == 1 else ()
        )
        mal_tipo = [i for i, r in enumerate(self.rois_tejido)
                    if getattr(r, "tipo", "") not in permitidos]
        if mal_tipo:
            detalle = (
                "sólo círculo o polígono" if len(self.algorithms) > 1
                else "sólo círculo, polígono o píxeles"
            )
            extra = (
                " Los píxeles sueltos sólo se admiten con UNA reconstrucción "
                "(algorithms=[una]): sus coordenadas pertenecen a esa recon y "
                "no son transferibles a las demás." if len(self.algorithms) > 1 else ""
            )
            raise ValueError(f"rois_tejido[{mal_tipo}]: {detalle}.{extra}")
        if self.etiquetas_tejido is not None:
            if len(self.etiquetas_tejido) != len(self.rois_tejido):
                raise ValueError(
                    f"etiquetas_tejido trae {len(self.etiquetas_tejido)} etiquetas "
                    f"para {len(self.rois_tejido)} secciones: misma longitud."
                )
            vacias = [i for i, e in enumerate(self.etiquetas_tejido) if not e.strip()]
            if vacias:
                raise ValueError(f"etiquetas_tejido[{vacias}]: etiqueta vacía.")
        if self.sitios_tejido is not None:
            if self.rois_tejido is None:
                raise ValueError(
                    "sitios_tejido exige rois_tejido: es el sitio POR SECCIÓN "
                    "(usa sitio_anatomico para declararlo a nivel análisis)."
                )
            if len(self.sitios_tejido) != len(self.rois_tejido):
                raise ValueError(
                    f"sitios_tejido trae {len(self.sitios_tejido)} sitios para "
                    f"{len(self.rois_tejido)} secciones: misma longitud."
                )
            # vacío permitido (= esa sección no declara); el resto se normaliza
            self.sitios_tejido = [s.strip() for s in self.sitios_tejido]
        return self

    @model_validator(mode="after")
    def validate_pixeles_por_recon(self):
        """Mapa T2 multi-recon (M7-B): un set por recon marcada, excluyente
        con rois_tejido (dos formas de definir el TEJIDO sería ambigüedad)."""
        if self.pixeles_por_recon is None:
            return self
        if self.rois_tejido is not None:
            raise ValueError(
                "pixeles_por_recon y rois_tejido son excluyentes: el modo Mapa "
                "T2 define UN TEJIDO por recon; las secciones clásicas van sin él."
            )
        claves, marcadas = set(self.pixeles_por_recon), set(self.algorithms)
        if claves != marcadas:
            raise ValueError(
                f"pixeles_por_recon debe traer un set por recon marcada — "
                f"faltan {sorted(marcadas - claves)}, sobran {sorted(claves - marcadas)}."
            )
        for algo, ps in self.pixeles_por_recon.items():
            if not ps.pixels:
                raise ValueError(f"pixeles_por_recon[{algo}]: set de píxeles vacío.")
        return self


# ── Resultados del análisis T2* ───────────────────────────────────────────────

class T2StarResults(BaseModel):
    """
    Resultados del análisis de relajación transversal T2*.

    Para tejido cortical el modelo principal es '3-Comp-CS' (tricomponente).
    Para otros tejidos se usa 'Mono' (mono-exponencial).
    """

    # ── Modelo tri-componente (cortical) ──────────────────────────────────────
    t2_bw_us: Optional[float] = None      # Bound Water (µs)
    t2_pw_us: Optional[float] = None      # Pore Water  (µs)
    t2_bm_us: Optional[float] = None      # Bone Marrow (µs)
    fraccion_bw: Optional[float] = None   # % respecto a agua cortical
    fraccion_pw: Optional[float] = None   # % respecto a agua cortical
    fraccion_bm: Optional[float] = None   # % contaminación médula/total
    r2_tricomp: Optional[float] = None
    rmse_tricomp: Optional[float] = None

    # ── Modelo mono-exponencial (todos los tejidos) ───────────────────────────
    t2_mono_us: Optional[float] = None
    r2_mono: Optional[float] = None
    rmse_mono: Optional[float] = None

    # ── Datos de señal (los que irían al Excel) ───────────────────────────────
    datos_te_us: List[float] = []
    datos_promedio_tejido: List[float] = []
    datos_std_ruido: Optional[List[float]] = None
    datos_promedio_medula: Optional[List[float]] = None
    # M9: la MEDIA del fondo, para que el recálculo reproduzca la estimación
    # de N del ruido (chi-N en rss). Los análisis previos no la llevan: su
    # recálculo cae a Rician N=1 — avisado, nunca silencioso.
    datos_promedio_ruido: Optional[List[float]] = None

    # ── Modelo 2-componentes (referencia para comparar) ───────────────────────
    t2_w_us: Optional[float] = None       # Agua (pool único), µs
    t2_bm_2comp_us: Optional[float] = None
    r2_bicomp: Optional[float] = None

    # ── Metadatos del análisis ────────────────────────────────────────────────
    modelo_principal: str = "Mono"      # "3-Comp-CS" | "Mono"
    converged: bool = False
    motor_ajuste: Optional[str] = None
    estimador_tricomp: Optional[str] = None
    sigma_ancla_us: Optional[float] = None
    n_imagenes: int = 0

    # ── De dónde salió T2_bm ──────────────────────────────────────────────────
    # Sin esto, dos análisis con el mismo `t2_bm_us` son indistinguibles: uno
    # puede haberlo MEDIDO en la ROI del sujeto y el otro haberlo ASUMIDO. Es la
    # diferencia entre un dato y una decisión, y tiene que viajar con el número.
    # Los análisis guardados antes de 2026-07-22 no llevan estos campos: en
    # todos ellos el origen fue `roi_medula`.
    origen_t2_bm: Optional[str] = None      # 'fijo' | 'roi_medula' | 'libre'
    t2_bm_ancla_us: Optional[float] = None  # el ancla, sólo en modo 'fijo'
    #: Si el T2_bm quedó CONGELADO (no fue parámetro): ancla declarada (fijo) o
    #: ancla bi-comp medida (roi+cong / híbrido). Sin esto, el banco y la UI no
    #: pueden distinguir un pool congelado de uno libre que salió vacío.
    t2_bm_congelado: Optional[bool] = None

    # ── Ancla de médula MEDIDA en la ROI del sujeto (modo roi_medula) ─────────
    # Desde 2026-08-29 el ancla la mide el bi-componente |agua +
    # grasa·e^(j2πΔfTE)| en bandas libres — el mono histórico absorbe la
    # oscilación de la grasa como decaimiento aparente y ancla sesgado. El
    # mono queda como referencia visible y respaldo avisado
    # (`modelo_prior_medula='mono'`). Viaja con las compuertas que dispararon
    # para que el informe y el Excel muestren no sólo el número sino su
    # verificación. Los análisis previos no llevan estos campos: su ancla, si
    # la hubo, salió del mono.
    modelo_prior_medula: Optional[str] = None       # 'bi-comp' | 'mono' | None
    t2_medula_medido_us: Optional[float] = None     # medido, antes del recorte fisiológico
    r2_prior_medula: Optional[float] = None
    t2_w_medula_us: Optional[float] = None          # bi-comp: pool de agua de la médula
    fraccion_grasa_medula: Optional[float] = None   # bi-comp: S_bm/(S_w+S_bm)·100
    r2_bicomp_medula: Optional[float] = None        # R² del bi-comp aunque no anclara
    aviso_prior_medula: Optional[str] = None        # compuertas: recorte/topes/R²/legado

    # ── Priors con los que se ajustó ──────────────────────────────────────────
    # Condición innegociable de que los priors sean editables: un prior que se
    # puede cambiar y no se registra hace los resultados IRREPRODUCIBLES, que es
    # peor que tenerlo escondido — al menos escondido era siempre el mismo.
    # Se guarda el diccionario completo, no campo a campo, para que añadir un
    # prior nuevo no exija tocar el esquema de persistencia otra vez.
    unified: Optional[Dict[str, Any]] = None
    conjunto: Optional[Dict[str, Any]] = None
    priors_usados: Optional[Dict[str, Any]] = None

    # ── Fiabilidad del ajuste ─────────────────────────────────────────────────
    # `converged` solo dice que el optimizador terminó bien. Un ajuste puede
    # "converger" con parámetros pegados a los límites del espacio de búsqueda,
    # y entonces el valor devuelto NO es una medida: es el límite que puso el
    # programador. Eso pasó inadvertido durante meses (T2_bw clavado en 1 ms).
    # `fiable` es el campo que hay que mirar.
    fiable: Optional[bool] = None
    params_en_tope: List[str] = []
    motivos_fiabilidad: List[str] = []

    # ── Pools podados por AICc (modo libre) ───────────────────────────────────
    # La poda (relajacionTransversalTri) fija la fracción de un pool en 0 cuando
    # no paga sus grados de libertad (ΔAICc ≤ 2): es una DECISIÓN estadística
    # activa, distinta de un pool que el ajuste dejó ~0 % por sí solo. Sin este
    # campo, las dos cosas son indistinguibles en pantalla y la UI solo puede
    # mostrar el síntoma genérico ("pool vacío"). Nombres: 'BW' | 'PW' | 'BM'.
    pool_podado: List[str] = []

    # ── ¿Los datos son un decaimiento? ────────────────────────────────────────
    # Pregunta DISTINTA de los topes, y por eso viaja aparte. Un tope dice que
    # el ajuste chocó con un límite; esto dice que la serie no decae, y entonces
    # ningún modelo puede ajustarla con sentido por bueno que salga el R².
    #
    # Sólo se juzga TE < 1/(8·Δf) (1.5 ms a 82 Hz): por encima, la grasa
    # volviendo a fase PUEDE subir la magnitud de verdad, y marcarlo seria un
    # falso positivo sobre datos sanos.
    serie_monotona: Optional[bool] = None
    aviso_decaimiento: Optional[str] = None

    # ── Comparación de modelos por criterio de información ────────────────────
    # El R² del 3-comp SIEMPRE será ≥ al del 2-comp: tiene dos parámetros libres
    # más. Por eso la elección entre ellos se hace por AICc, que penaliza esa
    # libertad. Con 12 ecos y 6 parámetros la penalización es grande (~17
    # puntos), así que el tricomponente necesita mejorar mucho para justificarse.
    modelo_recomendado: Optional[str] = None   # '3-Comp-CS' | '2-Comp-CS'
    delta_aicc: Optional[float] = None         # AICc(3comp) − AICc(2comp)
    veredicto_modelos: Optional[str] = None


# ── Datos serializables para el gráfico Plotly del frontend ───────────────────

class FitCurve(BaseModel):
    """Curva de ajuste lista para Plotly."""
    name: str                      # Etiqueta para la leyenda
    color: str                     # Color hex (#rrggbb)
    dash: str = "solid"            # 'solid' | 'dash' | 'dot' | 'dashdot'
    axis: str = "main"             # 'main' = eje Y izq | 'twin' = eje Y der (marrow)
    y: List[float] = []            # Valores evaluados en T2StarPlotData.te_fit_us


class ModelMetric(BaseModel):
    """Resumen numérico de un modelo (con std cuando está disponible)."""
    name: str                                     # "Mono-exp LS", "3-Comp+CS MLE — Short", etc.
    t2_us: Optional[float] = None
    t2_std_us: Optional[float] = None             # Hessiana o bootstrap
    fraccion_pct: Optional[float] = None
    # Amplitud S_i del pool en TE=0 (unidades arbitrarias de señal). Permite
    # calcular el índice de porosidad y las fracciones sobre el total de forma
    # DIRECTA desde las intensidades del ajuste (S_bw/(S_bw+S_pw)·100) y no vía
    # las fracciones pre-normalizadas. Los análisis previos a este campo no lo
    # traen; el frontend cae entonces a la razón de fracciones (numéricamente
    # idéntica con las definiciones actuales).
    amplitud: Optional[float] = None
    r2: Optional[float] = None
    rmse: Optional[float] = None
    color: Optional[str] = None                   # color para tarjeta en frontend
    # True SOLO en el slot BM cuando su T2* quedó congelado en el ancla
    # (congelar_ancla_medida): aunque la fracción en esta ROI sea 0, el
    # valor sigue siendo la medida del bi-comp de la ROI de médula — la
    # tarjeta y el Excel lo muestran en vez del n/d de pool vacío.
    t2_congelado: Optional[bool] = None
    extra: Dict[str, float] = {}                  # NLL, etc.


class T2StarPlotData(BaseModel):
    """
    Datos serializados para renderizar el gráfico T2* + SNR con Plotly en el frontend.
    Toda la información que antes iba al PNG matplotlib ahora viaja como JSON.
    """
    # Eje X
    te_us: List[float] = []                       # Puntos experimentales (uno por imagen)
    te_fit_us: List[float] = []                   # Densamente sampleado para curvas suaves

    # Datos experimentales del tejido
    signal_tejido: List[float] = []
    signal_std: List[float] = []                  # Barras de error (STD intra-ROI)
    snr_db: List[float] = []

    # Datos del marrow (eje Y derecho, opcional)
    marrow_signal: Optional[List[float]] = None

    # Referencia de ruido
    # sigma_ruido es la σ GAUSSIANA estimada del fondo (estimar_ruido_desde_
    # fondo), la misma que usa el ajuste — no el STD crudo. n_coils_efectivo
    # dice el modelo de ruido que los datos delatan: <1.5 Rician, ≥1.5 chi
    # (combinación tipo RSS). El floor es σ·√2·g(N), coherente con N.
    sigma_ruido: Optional[float] = None
    noise_floor: Optional[float] = None
    n_coils_efectivo: Optional[float] = None

    # Curvas de ajuste y métricas por modelo
    fits: List[FitCurve] = []
    metrics: List[ModelMetric] = []

    # Metadatos
    tipo_tejido: str = ""

    # ── Veredicto AICc y poda, para que el gráfico pueda marcarlo ──────────────
    # El modelo que el criterio de información respalda ('3-Comp-CS' |
    # '2-Comp-CS'), espejo de T2StarResults.modelo_recomendado: el frontend lo
    # usa para marcar (★) la curva recomendada. Los análisis previos a este
    # campo no lo traen y simplemente no marcan nada. `pool_podado` permite a
    # las cards distinguir "podado por parsimonia" del pool vacío genérico.
    modelo_recomendado: Optional[str] = None
    pool_podado: List[str] = []


# ── Launch / polling responses ────────────────────────────────────────────────

class AnalysisLaunchResponse(BaseModel):
    """Respuesta 202 al lanzar un análisis."""
    analysis_id: str
    poll_url: str
    message: str = "Análisis iniciado."


class BatchChildLaunchInfo(BaseModel):
    """Un hijo del lote: un análisis T2* normal y corriente sobre SU recon y
    SU sección cortical (roi_indice 0 / etiqueta "ROI 1" en el flujo simple)."""
    algorithm: ReconstructionAlgorithm
    analysis_id: str
    poll_url: str
    roi_indice: int = 0
    etiqueta: Optional[str] = None


class AnalysisBatchLaunchResponse(BaseModel):
    """Respuesta 202 al lanzar un lote multi-recon."""
    batch_id: str
    poll_url: str                      # GET /analysis/batch/{batch_id} (Etapa M2)
    jobs: List[BatchChildLaunchInfo]   # en el orden de ejecución pedido
    message: str = (
        "Lote iniciado. Haz polling a poll_url (o a cada job) cada 3 s."
    )


class BatchChildStatus(BaseModel):
    """Estado de un hijo del lote — un análisis T2* normal y corriente."""
    algorithm: ReconstructionAlgorithm
    analysis_id: str
    status: AnalysisStatus
    poll_url: str
    error: Optional[str] = None
    roi_indice: int = 0
    etiqueta: Optional[str] = None


class AnalysisBatchJobResponse(BaseModel):
    """Estado agregado de un lote (GET /analysis/batch/{batch_id})."""
    batch_id: str
    status: BatchStatus
    poll_url: str
    created_at: datetime
    completed_at: Optional[datetime] = None
    jobs: List[BatchChildStatus]
    message: str


class AnalysisJobResponse(BaseModel):
    """Estado completo de un job de análisis (polling)."""
    analysis_id: str
    status: AnalysisStatus
    poll_url: str
    created_at: datetime
    completed_at: Optional[datetime] = None
    results: Optional[T2StarResults] = None
    plot_data: Optional[T2StarPlotData] = None  # Datos JSON para Plotly en frontend
    preview_roi_url: Optional[str] = None       # URL del JPEG con preview de ROIs
    parse_object_id: Optional[str] = None       # ID en Parse Server (Etapa 5)
    error: Optional[str] = None
    message: str
