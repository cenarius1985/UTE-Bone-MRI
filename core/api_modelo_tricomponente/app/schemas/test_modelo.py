"""
Schemas del banco de pruebas del modelo T2.

El banco entra por el MISMO camino que producción: una tabla TE + señal que va a
`cargar_datos`. Por eso reutiliza `T2StarResults` y `T2StarPlotData` sin
envolverlos — si el banco tuviera sus propios tipos de salida, empezarían a
divergir de lo que ve el clínico y dejaría de probar lo que se usa.

Lo único propio es la **comparación con la verdad**, que en producción no existe
porque allí no hay verdad contra la que comparar.
"""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from app.schemas.analysis import T2StarPlotData, T2StarResults


# ── Catálogo ─────────────────────────────────────────────────────────────────

class ParametroEscenario(BaseModel):
    """Un parámetro ajustable, con su rango para el sorteo aleatorio."""
    nombre: str
    valor_defecto: float
    minimo: Optional[float] = None
    maximo: Optional[float] = None
    entero: bool = False


class EscenarioInfo(BaseModel):
    """Ficha de un escenario del catálogo."""
    clave: str
    titulo: str
    familia: str                      # 'sano' | 'patologico'
    descripcion: str
    #: Qué DEBE pasar. Es lo que convierte el escenario en prueba y no en demo.
    espera: str
    #: Dónde se juzga, cuando no es en el ajuste tricomponente:
    #: 'aicc' (S2) o 'validacion' (P5). Ausente = se juzga en el ajuste.
    se_juzga_en: Optional[str] = None
    parametros: List[ParametroEscenario] = []


# ── Serie de datos (el contrato) ─────────────────────────────────────────────

class SerieT2(BaseModel):
    """
    Una tabla TE + señal. El contrato compartido por simulación, Excel y
    producción — mismas columnas que escribe el extractor desde imágenes.
    """
    te_us: List[float] = Field(..., description="Tiempos de eco (µs)")
    promedio: List[float] = Field(..., description="Señal media de la ROI de tejido")
    #: STD del FONDO (aire). Ojo: es Rayleigh, vale 0,655·σ y NO σ.
    std_ruido: Optional[List[float]] = None
    promedio_ruido: Optional[List[float]] = None
    #: Dispersión INTRA-ROI del tejido. Distinta de `std_ruido`; ver el aviso
    #: del módulo `simulador_t2`.
    desviacion_estandar: Optional[List[float]] = None
    promedio_medula: Optional[List[float]] = None
    std_medula: Optional[List[float]] = None


class ValidacionSerie(BaseModel):
    """
    Resultado de validar una serie.

    Los **errores** impiden ajustar; los **avisos** no. La distinción importa: un
    TE fuera de rango es raro pero puede querer analizarse igual — lo que no
    puede es pasar desapercibido.
    """
    valida: bool
    errores: List[str] = []
    avisos: List[str] = []


# ── Simulación ───────────────────────────────────────────────────────────────

class SimularRequest(BaseModel):
    escenario: Optional[str] = Field(
        None, description="Clave del catálogo. Si falta, se sortea uno.")
    params: Dict[str, float] = {}
    semilla: Optional[int] = Field(
        None, ge=0, description="Si falta, se sortea. Siempre se devuelve la usada.")
    familia: Optional[str] = Field(
        None, description="Restringe el sorteo: 'sano' | 'patologico'.")
    con_medula: bool = False
    delta_f_hz: float = 82.0


class SimularResponse(BaseModel):
    escenario: str
    titulo: str
    familia: str
    espera: str
    #: **Siempre presente.** Sin la semilla, un caso interesante no se puede
    #: volver a mirar en cuanto se pulsa el botón otra vez.
    semilla: int
    params: Dict[str, float] = {}
    serie: SerieT2
    verdad: Dict[str, Any] = {}
    validacion: ValidacionSerie


# ── Ejecución ────────────────────────────────────────────────────────────────

class EjecutarRequest(BaseModel):
    """
    Ajusta una serie. La serie puede venir de `/simular`, de un Excel o
    escrita a mano — al ajuste le da igual, que es justo el objetivo.
    """
    serie: SerieT2
    tipo_tejido: str = "cortical"
    #: La verdad, si se conoce. Sólo sirve para la comparación; NO entra en el
    #: ajuste. Pasarla al modelo sería hacer trampa.
    verdad: Optional[Dict[str, Any]] = None
    #: De qué escenario salió, si salió de uno. **No toca el ajuste**: sólo dice
    #: QUÉ PREGUNTA hay que hacerle al resultado. Sin él no se puede evaluar un
    #: patológico, porque en un patológico acertar no es recuperar la verdad
    #: sino marcarla — y las dos cosas se leen igual en los números.
    escenario: Optional[str] = None

    # Los mismos priors que producción (ver runbook de actualización del core),
    # con las mismas cotas. El banco quedó en los 4 históricos cuando P2-P6
    # añadió el resto: el panel los dejaba editar pero viajaban 4, así que el
    # ajuste corría con supuestos distintos de los pedidos sin decirlo.
    # `usar_mle_rician` no entra: en producción sólo filtra filas MLE de las
    # impresiones clínicas, y el banco lee resultados estructurados.
    origen_t2_bm: str = "roi_medula"
    #: Congelar T2_bm al ancla MEDIDA por el bi-comp de la ROI de médula (sólo
    #: con origen 'roi_medula'): el modo híbrido con el que se analizan los
    #: sujetos. Sin este campo aquí, el panel lo dejaba pedir pero el ajuste
    #: corría libre puro (6 libres) en su lugar — medido 26-09: S1 sano pasaba
    #: de 1 % de error a 599 % sin que la pantalla dijera nada.
    congelar_ancla_medida: bool = False
    t2_bm_fijo_us: float = Field(default=50_000.0, ge=10_000.0, le=150_000.0)
    t2_bw_pw_split_us: float = Field(default=1_500.0, ge=50.0, le=50_000.0)
    delta_f_hz: float = Field(default=82.0, ge=60.0, le=110.0)
    t2_bw_suelo_us: float = Field(default=20.0, ge=5.0, le=500.0)
    t2_pw_techo_factor: float = Field(default=2.0, ge=1.0, le=10.0)
    ajuste_conjunto: bool = Field(default=False, description="Comparar con ajuste conjunto cortical y medular con perfiles de T2*.")
    media_roi: bool = Field(default=False, description="Estimar ruido de la media de magnitudes de la ROI en el refinamiento tricomponente.")
    sigma_prior_bm_relativa: float = Field(default=0.0, ge=0, le=1)
    ventana_prior_relativa: float = Field(default=0.5, ge=0.1, le=0.9)
    t2_bm_rango_fisiologico_us: Optional[List[float]] = Field(default=None)
    t2_mono_factor_techo: float = Field(default=8.0, ge=4.0, le=20.0)
    t2_mono_factor_suelo: float = Field(default=0.5, ge=0.2, le=1.0)
    t2_mono_techo_absoluto_us: float = Field(default=300_000.0,
                                             ge=100_000.0, le=1_000_000.0)
    t2_pw_techo_us: float = Field(default=0.0, ge=0.0, le=200_000.0)
    t2_bw_pw_split_rango_edicion_us: Optional[List[float]] = Field(default=None)
    # ── P7: modo de bandas libres + rango único ──
    modo_bandas_t2: str = "libre"
    t2_libre_suelo_us: float = Field(default=0.0, ge=0.0, le=5000.0)
    t2_libre_techo_us: float = Field(default=200_000.0, ge=10_000.0, le=300_000.0)


class ComparacionParametro(BaseModel):
    """Verdad contra ajuste, para un parámetro."""
    parametro: str
    verdadero: Optional[float] = None
    ajustado: Optional[float] = None
    error_relativo: Optional[float] = None      # fracción, no porcentaje
    #: 'ok' <10 % · 'regular' 10-25 % · 'malo' >25 % · 'sin_verdad'
    veredicto: str = "sin_verdad"


class IndicadoresGlobales(BaseModel):
    """
    Los indicadores que no son de un parámetro concreto sino del ajuste entero.

    Se agrupan aquí en vez de dejar que cada uno se lea suelto de `results`
    porque **sólo juntos significan algo**. Un R² de 0,99 con dos parámetros en
    tope no es un buen ajuste: es un ajuste que chocó con los límites del
    espacio de búsqueda y describió bien la curva con valores que no son
    medidas. Mirar el R² solo es exactamente cómo T2_bw estuvo clavado en 1 ms
    durante meses sin que nadie lo notara.
    """
    r2_tricomp: Optional[float] = None
    r2_mono: Optional[float] = None
    r2_bicomp: Optional[float] = None
    #: Qué modelo prefiere el AICc. El R² del 3-comp siempre gana por tener más
    #: libertad; el AICc es el que la penaliza.
    modelo_recomendado: Optional[str] = None
    delta_aicc: Optional[float] = None
    n_topes: int = 0
    params_en_tope: List[str] = []
    #: El campo que hay que mirar. `converged` sólo dice que el optimizador
    #: terminó, no que el resultado sea una medida.
    fiable: Optional[bool] = None
    #: Pregunta DISTINTA de los topes: si la serie no decae, ningún modelo la
    #: puede ajustar con sentido por bueno que salga el R².
    serie_monotona: Optional[bool] = None
    snr_medio_db: Optional[float] = None
    #: QUÉ variante del modelo corrió de verdad ('fijo (5 par)', 'roi ±50 %
    #: (6 par)', 'roi+cong (5 par)', 'roi+cong+libre (5 par)', 'libre (6
    #: par)'…). Sin esto, un `degrada_avisando` se lee como «el modelo falla»
    #: cuando lo que pasó es que corrió OTRO modelo que el pedido — el caso
    #: 26-09: la semilla 1156934107 «fallaba» con SNR de 35 dB porque el banco
    #: corría libre puro sin que nada lo dijera.
    modo_ajuste: Optional[str] = None
    #: El ancla de T2_bm con la que corrió el ajuste (congelada o declarada),
    #: en µs. `None` si T2_bm fue libre o ventana.
    t2_bm_ancla_us: Optional[float] = None


class Evaluacion(BaseModel):
    """
    ¿Hizo el modelo lo que este escenario exige?

    POR QUÉ NO BASTA CON «¿RECUPERÓ LA VERDAD?»
    -------------------------------------------
    Esa pregunta sólo vale para los escenarios **sanos**. En un **patológico**
    acertar es exactamente lo contrario: los datos están rotos a propósito, así
    que recuperar la verdad sería imposible y lo que se le exige al modelo es
    **marcarlo**. Evaluar los dos con la misma regla pinta en rojo los siete
    patológicos cuando los siete están pasando — y un banco que llama fallo al
    acierto no se puede usar para decidir nada.

    LOS TRES RESULTADOS, Y POR QUÉ SON TRES Y NO DOS
    ------------------------------------------------
    - `pasa` — hizo lo que el escenario pide.
    - `degrada_avisando` — no recuperó la verdad, **pero se declaró no fiable**.
      Con ruido alto esto es el comportamiento honesto y correcto: el modelo no
      puede acertar, y lo dice.
    - `falla` — el caso peligroso: se equivoca **y se calla**. Un número
      plausible sin ninguna marca es lo único que llega a un informe clínico
      como si fuera una medida.

    Fundir los dos últimos en un «no pasa» perdería justo la distinción que
    importa: no es lo mismo un modelo que falla que uno que engaña.
    """
    familia: Optional[str] = None            # 'sano' | 'patologico'
    #: 'ajuste' | 'aicc' | 'validacion' — dónde se juzga este escenario.
    se_juzga_en: str = "ajuste"
    #: 'pasa' | 'degrada_avisando' | 'falla' | 'sin_criterio'
    resultado: str = "sin_criterio"
    titulo: str = ""
    motivo: str = ""
    #: Las señales que el modelo emitió por su cuenta (topes, no fiable, serie
    #: que no decae, avisos de validación). En un patológico son la prueba.
    marcas: List[str] = []


class EjecutarResponse(BaseModel):
    results: T2StarResults
    plot_data: T2StarPlotData
    validacion: ValidacionSerie
    #: Vacía cuando la serie viene de un Excel sin verdad conocida. No se
    #: rellena con guiones: si no hay verdad, no hay comparación que enseñar.
    comparacion: List[ComparacionParametro] = []
    #: Resumen de la recuperación de la verdad. `None` si no hay verdad.
    #: Responde «¿se acercó?», no «¿pasa el escenario?» — eso es `evaluacion`.
    veredicto_global: Optional[str] = None
    #: Los indicadores del ajuste entero.
    indicadores: Optional[IndicadoresGlobales] = None
    #: El veredicto que convierte la página en una prueba.
    evaluacion: Optional[Evaluacion] = None
    priors_usados: Dict[str, Any] = {}


# ── Monte Carlo ──────────────────────────────────────────────────────────────

class MonteCarloRequest(BaseModel):
    """
    N repeticiones del mismo escenario con semillas distintas.

    Es lo único que distingue «el modelo funciona» de «esta semilla salió bien»:
    un ajuste aislado puede acertar por suerte, y un sesgo pequeño y sistemático
    sólo se ve al promediar.
    """
    escenario: str
    params: Dict[str, float] = {}
    n: int = Field(30, ge=2, le=500)
    semilla_inicial: int = Field(0, ge=0)
    tipo_tejido: str = "cortical"
    # Los mismos priors que `EjecutarRequest`: el barrido usa EXACTAMENTE lo
    # que se acaba de mirar en el caso suelto. Si aquí faltara alguno, el
    # barrido describiría otro modelo que el de la pantalla.
    origen_t2_bm: str = "roi_medula"
    congelar_ancla_medida: bool = False
    t2_bm_fijo_us: float = Field(default=50_000.0, ge=10_000.0, le=150_000.0)
    t2_bw_pw_split_us: float = Field(default=1_500.0, ge=50.0, le=50_000.0)
    delta_f_hz: float = Field(default=82.0, ge=60.0, le=110.0)
    t2_bw_suelo_us: float = Field(default=20.0, ge=5.0, le=500.0)
    t2_pw_techo_factor: float = Field(default=2.0, ge=1.0, le=10.0)
    ajuste_conjunto: bool = Field(default=False, description="Comparar con ajuste conjunto cortical y medular con perfiles de T2*.")
    media_roi: bool = Field(default=False, description="Estimar ruido de la media de magnitudes de la ROI en el refinamiento tricomponente.")
    sigma_prior_bm_relativa: float = Field(default=0.0, ge=0, le=1)
    ventana_prior_relativa: float = Field(default=0.5, ge=0.1, le=0.9)
    t2_bm_rango_fisiologico_us: Optional[List[float]] = Field(default=None)
    t2_mono_factor_techo: float = Field(default=8.0, ge=4.0, le=20.0)
    t2_mono_factor_suelo: float = Field(default=0.5, ge=0.2, le=1.0)
    t2_mono_techo_absoluto_us: float = Field(default=300_000.0,
                                             ge=100_000.0, le=1_000_000.0)
    t2_pw_techo_us: float = Field(default=0.0, ge=0.0, le=200_000.0)
    t2_bw_pw_split_rango_edicion_us: Optional[List[float]] = Field(default=None)
    # ── P7: modo de bandas libres + rango único ──
    modo_bandas_t2: str = "libre"
    t2_libre_suelo_us: float = Field(default=0.0, ge=0.0, le=5000.0)
    t2_libre_techo_us: float = Field(default=200_000.0, ge=10_000.0, le=300_000.0)


class EstadisticoParametro(BaseModel):
    parametro: str
    verdadero: Optional[float] = None
    media: Optional[float] = None
    mediana: Optional[float] = None
    desviacion: Optional[float] = None
    #: Media del error relativo. **Una cola pesada la arrastra**: en S1 daba
    #: +34,5 % para T2_pw cuando la mediana estaba a +2,4 %. Se conserva porque
    #: la diferencia entre las dos es justamente lo que delata la cola.
    sesgo_relativo: Optional[float] = None
    #: Error relativo de la MEDIANA: robusto, y el que dice de verdad si el
    #: estimador está centrado. Es el que manda en el veredicto.
    sesgo_mediana_relativo: Optional[float] = None
    #: σ como fracción de la verdad. Defecto DISTINTO del sesgo: un estimador
    #: puede estar centrado y ser inservible por disperso.
    dispersion_relativa: Optional[float] = None
    n_validos: int = 0
    valores: List[float] = []


class MonteCarloResultado(BaseModel):
    escenario: str
    n_pedidas: int
    n_completadas: int
    n_fallidas: int
    #: Cuántas repeticiones salieron con algún parámetro en tope.
    n_con_topes: int = 0
    estadisticos: List[EstadisticoParametro] = []
    veredicto: Optional[str] = None


# ── Persistencia aislada ─────────────────────────────────────────────────────

class GuardarSinteticoRequest(BaseModel):
    """
    Guarda un caso del banco en la colección `AnalisisSintetico`.

    **Nunca** en `AnalisisT2Star`: un fantasma entre los análisis reales es un
    dato inventado indistinguible de una medida. Se guarda también la serie
    completa, para que el caso se pueda volver a ajustar aunque el simulador
    cambie — la semilla sola sólo lo reproduce mientras el generador no se toque.
    """
    analysis_id: str
    escenario: Optional[str] = None
    familia: Optional[str] = None
    semilla: Optional[int] = None
    verdad: Dict[str, Any] = {}
    serie: Optional[SerieT2] = None
    resultados: Dict[str, Any] = {}
    comparacion: List[Dict[str, Any]] = []
    evaluacion: Optional[Dict[str, Any]] = None
    indicadores: Optional[Dict[str, Any]] = None
    priors_usados: Dict[str, Any] = {}
    nota: Optional[str] = None


class GuardarSinteticoResponse(BaseModel):
    object_id: Optional[str] = None
    #: Siempre `AnalisisSintetico`. Se devuelve para que quede constancia de
    #: dónde acabó, no como configuración.
    coleccion: str
    paciente_id: str
    persistido: bool
    message: str = ""


class SinteticoItem(BaseModel):
    object_id: str
    analysis_id: Optional[str] = None
    escenario: Optional[str] = None
    familia: Optional[str] = None
    semilla: Optional[int] = None
    veredicto: Optional[str] = None
    nota: Optional[str] = None
    guardado_en: Optional[str] = None
    es_sintetico: bool = True


class SinteticoListResponse(BaseModel):
    total: int = 0
    items: List[SinteticoItem] = []
    coleccion: str = "AnalisisSintetico"


class TestJobStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class MonteCarloLaunchResponse(BaseModel):
    job_id: str
    poll_url: str
    message: str = "Monte Carlo iniciado."


class MonteCarloJobResponse(BaseModel):
    job_id: str
    status: TestJobStatus
    poll_url: str
    created_at: datetime
    completed_at: Optional[datetime] = None
    progreso: float = 0.0                 # 0..1
    resultado: Optional[MonteCarloResultado] = None
    error: Optional[str] = None
    message: str = ""
