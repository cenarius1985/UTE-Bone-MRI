"""
Banco de pruebas del modelo T2 — API REST.

GET  /api/v1/test/escenarios          → catálogo con sus criterios
POST /api/v1/test/simular             → escenario + semilla → serie + verdad
POST /api/v1/test/validar             → comprueba una serie sin ajustarla
POST /api/v1/test/ejecutar            → serie + priors → mono + tri + comparación
POST /api/v1/test/montecarlo          → lanza el barrido (202 + job_id)
GET  /api/v1/test/montecarlo/{job_id} → progreso y resultado

QUÉ HACE ESTO Y QUÉ NO
----------------------
Permite comprobar que los modelos funcionan **sin un paciente delante**: se
generan datos con la verdad conocida por construcción y se compara lo recuperado
con lo verdadero.

Lo que NO hace: tocar datos de pacientes. Estos endpoints no leen ni escriben
`AnalisisT2Star`. La persistencia de resultados sintéticos va en una colección
aparte y es una etapa posterior — hasta entonces, el banco vive en memoria. Es
preferible perder un resultado a meter un dato falso entre los reales.
"""

import logging
from typing import Any, Dict, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

from fastapi import APIRouter, BackgroundTasks, HTTPException, status

import simulador_t2 as sim
from app.services.regional import RegionalRequest
from app.services.sector_maps import MapRequest, sources
from t2_julia import T2EngineError

from app.core.config import PARSE_CLASS_SINTETICO
from app.core.test_job_manager import test_job_manager
from app.schemas.test_modelo import (
    EjecutarRequest,
    EjecutarResponse,
    EscenarioInfo,
    GuardarSinteticoRequest,
    GuardarSinteticoResponse,
    MonteCarloJobResponse,
    MonteCarloLaunchResponse,
    MonteCarloRequest,
    SerieT2,
    SimularRequest,
    SimularResponse,
    SinteticoItem,
    SinteticoListResponse,
    TestJobStatus,
    ValidacionSerie,
)
from app.services import sintetico_service as sint
from app.services import test_modelo_service as svc

logger = logging.getLogger(__name__)
router = APIRouter()


#: Los priors que viajan al ajuste, con los nombres de producción. `EjecutarRequest`
#: y `MonteCarloRequest` declaran los mismos campos que `AnalysisRequest`, así que
#: esta lista es lo ÚNICO que hay que tocar si mañana entra un prior nuevo — antes
#: había que acordarse de tres sitios (schema, aquí y el front) y el banco se quedó
#: en los 4 históricos cuando P2-P6 añadió el resto.
_CAMPOS_PRIORS = (
    "origen_t2_bm",
    "congelar_ancla_medida",
    "t2_bm_fijo_us",
    "t2_bw_pw_split_us",
    "delta_f_hz",
    "t2_bw_suelo_us",
    "t2_pw_techo_factor",
    "ajuste_conjunto",
    "media_roi",
    "sigma_prior_bm_relativa",
    "ventana_prior_relativa",
    "t2_bm_rango_fisiologico_us",
    "t2_mono_factor_techo",
    "t2_mono_factor_suelo",
    "t2_mono_techo_absoluto_us",
    "t2_pw_techo_us",
    "t2_bw_pw_split_rango_edicion_us",
    # ── P7: modo de bandas libres + rango único ──
    "modo_bandas_t2",
    "t2_libre_suelo_us",
    "t2_libre_techo_us",
)


def _priors_de(req) -> Dict[str, Any]:
    """Los mismos priors que producción, con los mismos nombres."""
    return {c: getattr(req, c) for c in _CAMPOS_PRIORS}


# ── Catálogo ─────────────────────────────────────────────────────────────────

@router.get("/test/escenarios", response_model=list[EscenarioInfo],
            summary="Catálogo de escenarios")
async def listar_escenarios():
    """
    Cada escenario dice **qué debe pasar**, no sólo qué genera. Eso es lo que
    convierte el catálogo en una prueba: hay casos sanos que el modelo debe
    acertar y casos patológicos que debe **marcar**.
    """
    return svc.catalogo()


# ── Simulación ───────────────────────────────────────────────────────────────

@router.post("/test/simular", response_model=SimularResponse,
             summary="Generar una serie con verdad conocida")
def simular(req: SimularRequest):
    escenario = req.escenario
    params = dict(req.params or {})
    semilla = req.semilla

    # Sin escenario o sin semilla se sortea — y se DEVUELVE lo sorteado. Sin la
    # semilla, un caso interesante se pierde al pulsar el botón otra vez.
    if escenario is None or semilla is None:
        sorteado, params_sorteo, semilla_sorteo = sim.escenario_aleatorio(
            semilla=req.semilla, familia=req.familia)
        escenario = escenario or sorteado
        semilla = semilla if semilla is not None else semilla_sorteo
        if req.escenario is None and not params:
            params = params_sorteo

    if escenario not in sim.ESCENARIOS:
        raise HTTPException(status.HTTP_404_NOT_FOUND,
                            detail=f"Escenario '{escenario}' no existe.")
    try:
        df, verdad = sim.generar_serie(
            escenario, params, semilla=int(semilla),
            delta_f_hz=req.delta_f_hz, con_medula=req.con_medula)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    cfg = sim.ESCENARIOS[escenario]
    return SimularResponse(
        escenario=escenario, titulo=cfg["titulo"], familia=cfg["familia"],
        espera=cfg["espera"], semilla=int(semilla),
        params={k: float(v) for k, v in params.items()},
        serie=svc.df_a_serie(df),
        verdad={k: v for k, v in verdad.items() if not isinstance(v, (list, dict))},
        validacion=svc.validar(df),
    )


# ── Validación ───────────────────────────────────────────────────────────────

@router.post("/test/validar", response_model=ValidacionSerie,
             summary="Comprobar una serie sin ajustarla")
async def validar(serie: SerieT2):
    """
    Separa **errores** de **avisos**: lo primero impide ajustar, lo segundo no.

    Un TE fuera del rango del protocolo es un aviso, no un error — puede querer
    analizarse igual. Lo que no puede es pasar desapercibido: es exactamente el
    caso del TE de 12,2 ms escrito como 812,2 que apareció en producción y que
    el ajuste no detecta por sí solo.
    """
    return svc.validar(svc.serie_a_df(serie))


# ── Ejecución ────────────────────────────────────────────────────────────────

@router.get("/test/regional/mapas")
def listar_mapas_regionales(folder: str | None = None):
    return [info for seg, _, info in sources()
            if folder is None or seg.parent.name == folder]


@router.get("/test/regional/mapas/{seg_id}/preview")
def regional_preview(seg_id: str):
    from app.services.sector_maps import preview
    try:
        return preview(seg_id)
    except (OSError,ValueError,T2EngineError,TypeError) as exc:
        raise HTTPException(422,detail=str(exc)) from exc


@router.post("/test/regional/mapas")
def regional_desde_mapa(req: MapRequest):
    try:
        data = req.load()
    except (ValueError, OSError) as exc:
        raise HTTPException(422, detail=str(exc)) from exc
    return regional(data)


@router.post("/test/regional")
def regional(req: RegionalRequest):
    try:
        return req.fit()
    except T2EngineError as exc:
        if any(word in str(exc) for word in ("sectores sin píxeles", "Datos conjuntos inválidos", "Máscara", "Punta sin soporte")):
            raise HTTPException(422, detail=str(exc)) from exc
        raise


@router.post("/test/ejecutar", response_model=EjecutarResponse,
             summary="Ajustar una serie y compararla con la verdad")
async def ejecutar(req: EjecutarRequest):
    """
    Corre el **mismo** camino que producción: la tabla entra por `cargar_datos` y
    se llama a `analizar_modelos()`. Por eso lo que se valida aquí es lo que se
    usa con pacientes.

    La verdad, si se envía, **no entra en el ajuste**: sólo se usa después para
    comparar. Pasarla al modelo sería medir su propia sugerencia.

    El `escenario`, si se envía, tampoco toca el ajuste: sólo decide **qué
    pregunta** se le hace al resultado. En un escenario sano la pregunta es si
    recuperó la verdad; en uno patológico, si supo marcar unos datos rotos.
    """
    df = svc.serie_a_df(req.serie)
    try:
        salida = svc.ejecutar(df, req.tipo_tejido, req.verdad, _priors_de(req),
                              escenario=req.escenario)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    except Exception as exc:
        logger.exception("Fallo ejecutando el banco")
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))
    return EjecutarResponse(**salida)


# ── Monte Carlo ──────────────────────────────────────────────────────────────

def _correr_montecarlo(job_id: str, req: MonteCarloRequest) -> None:
    test_job_manager.mark_running(job_id)
    try:
        resultado = svc.monte_carlo(
            escenario=req.escenario, params=dict(req.params or {}),
            n=req.n, semilla_inicial=req.semilla_inicial,
            tipo_tejido=req.tipo_tejido, priors=_priors_de(req),
            on_progress=lambda p: test_job_manager.set_progress(job_id, p),
        )
        test_job_manager.mark_completed(job_id, resultado)
    except Exception as exc:
        logger.exception("Monte Carlo falló")
        test_job_manager.mark_failed(job_id, str(exc))


@router.post("/test/montecarlo", response_model=MonteCarloLaunchResponse,
             status_code=status.HTTP_202_ACCEPTED,
             summary="Lanzar un barrido de N repeticiones")
async def lanzar_montecarlo(req: MonteCarloRequest, tareas: BackgroundTasks):
    """
    N repeticiones del mismo escenario con semillas distintas.

    Va como job porque con N alto tarda minutos, y también porque el progreso
    importa: un barrido sin barra es indistinguible de uno colgado.
    """
    if req.escenario not in sim.ESCENARIOS:
        raise HTTPException(status.HTTP_404_NOT_FOUND,
                            detail=f"Escenario '{req.escenario}' no existe.")
    job = test_job_manager.create()
    tareas.add_task(_correr_montecarlo, job.job_id, req)
    return MonteCarloLaunchResponse(job_id=job.job_id, poll_url=job.poll_url)


# ── Persistencia aislada ─────────────────────────────────────────────────────

@router.post("/test/guardar", response_model=GuardarSinteticoResponse,
             summary="Guardar un caso del banco (colección aparte)")
async def guardar_sintetico(req: GuardarSinteticoRequest):
    """
    Persiste en **`AnalisisSintetico`**, jamás en `AnalisisT2Star`.

    Las cuatro garantías del aislamiento se **comprueban** antes de escribir, y
    si alguna falla no se escribe nada: colección separada, `es_sintetico: true`,
    `verdad_conocida` presente y `paciente_id` con el prefijo reservado `SIM-`.

    El aislamiento frente al historial clínico es **estructural**: son
    colecciones distintas, así que el historial no puede devolverlos ni por
    error. Un filtro se podría quitar; una colección aparte no se olvida.
    """
    doc = sint.construir_documento(
        analysis_id=req.analysis_id, escenario=req.escenario,
        familia=req.familia, semilla=req.semilla, verdad=req.verdad,
        resultados=req.resultados, comparacion=req.comparacion,
        evaluacion=req.evaluacion, indicadores=req.indicadores,
        priors=req.priors_usados,
        serie=req.serie.model_dump() if req.serie else None,
        nota=req.nota,
    )
    try:
        oid = sint.guardar(doc)
    except sint.GarantiaSinteticoRota as exc:
        # 422 y no 500: no es un fallo del servidor, es una petición que habría
        # metido un dato ambiguo entre los reales.
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    except Exception as exc:
        logger.exception("Fallo guardando el caso sintético")
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))

    return GuardarSinteticoResponse(
        object_id=oid, coleccion=PARSE_CLASS_SINTETICO,
        paciente_id=doc["paciente_id"], persistido=oid is not None,
        message=("Guardado en la colección de sintéticos." if oid else
                 "Parse no está configurado: el caso no se persistió."),
    )


@router.get("/test/guardados", response_model=SinteticoListResponse,
            summary="Casos del banco guardados")
async def listar_sinteticos(limit: int = 50, escenario: str | None = None):
    """Sólo mira `AnalisisSintetico`. Nunca toca la colección clínica."""
    datos = sint.listar(limit=limit, escenario=escenario)
    items = [
        SinteticoItem(
            object_id=d.get("objectId", ""), analysis_id=d.get("analysis_id"),
            escenario=d.get("escenario"), familia=d.get("familia"),
            semilla=d.get("semilla"), veredicto=d.get("veredicto"),
            nota=d.get("nota"), guardado_en=d.get("guardado_en"),
            es_sintetico=bool(d.get("es_sintetico", True)),
        )
        for d in datos.get("items", [])
    ]
    return SinteticoListResponse(total=datos.get("total", 0), items=items,
                                 coleccion=PARSE_CLASS_SINTETICO)


@router.delete("/test/guardados/{object_id}", summary="Borrar un caso guardado")
async def borrar_sintetico(object_id: str):
    """
    Borra de `AnalisisSintetico`. Por construcción no puede alcanzar un análisis
    clínico: la ruta tiene la colección fijada, no la recibe.
    """
    if not sint.borrar(object_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND,
                            detail=f"No se pudo borrar '{object_id}'.")
    return {"borrado": True, "object_id": object_id,
            "coleccion": PARSE_CLASS_SINTETICO}


@router.get("/test/montecarlo/{job_id}", response_model=MonteCarloJobResponse,
            summary="Progreso y resultado del barrido")
async def estado_montecarlo(job_id: str):
    job = test_job_manager.get(job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND,
                            detail=f"Job '{job_id}' no encontrado.")
    return MonteCarloJobResponse(
        job_id=job.job_id, status=job.status, poll_url=job.poll_url,
        created_at=job.created_at, completed_at=job.completed_at,
        progreso=job.progreso, resultado=job.resultado,
        error=job.error, message=job.message,
    )



class BatchTri(BaseModel):
    """Tiempos en us y amplitudes en las mismas unidades que sigma."""
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    backend: Literal["cpu", "cuda"] = "cpu"
    mode: Literal["monte_carlo", "bootstrap", "roi"] = "monte_carlo"
    te: list[float] = Field(min_length=7, max_length=128)
    truth: list[float] = Field(min_length=6, max_length=6)
    bounds: list[tuple[float, float]] = Field(min_length=6, max_length=6)
    observed: list[list[float]] = Field(default_factory=list, max_length=128)
    residual: list[float] = Field(default_factory=list, max_length=128)
    sigma: float = Field(gt=0)
    channels: int = Field(default=1, ge=1, le=64)
    hz: float = 82.
    seed: int = Field(default=42, ge=0, le=2147483647)
    candidates: int = Field(default=4096, ge=32, le=32768)
    starts: int = Field(default=3, ge=1, le=8)
    samples: int = Field(default=8, ge=1, le=128)
    mle: bool = False

    @model_validator(mode="after")
    def dimensions(self):
        if min(self.te)<0 or len(set(self.te))<7:
            raise ValueError("Se requieren 7 TE distintos no negativos")
        for i,(a,b) in enumerate(self.bounds):
            if not 0<=a<b or (i in (0,2) and b>1) or (i in (1,3,5) and a<=0):
                raise ValueError("Limites incompatibles con el modelo")
            if not a<=self.truth[i]<=b:
                raise ValueError("Parametro de simulacion fuera de limites")
        if (self.mode=="roi") != bool(self.observed) or any(
                len(y)!=len(self.te) or min(y)<0 for y in self.observed):
            raise ValueError("Curvas de ROI incompatibles")
        if self.mode=="bootstrap" and len(self.residual)!=len(self.te):
            raise ValueError("Se requiere un residuo por eco")
        return self


@router.post("/test/tri-lote", summary="Banco experimental de ajustes tricomponente en lote")
def tri_lote(request: BatchTri):
    """Orden de parámetros f_bw, T2_bw, f_pw condicional, T2_pw, S0, T2_bm."""
    from t2_julia import evaluate, T2EngineError
    try:
        return evaluate("batch_tri", **request.model_dump())
    except T2EngineError as exc:
        raise HTTPException(503, detail=str(exc)) from exc
