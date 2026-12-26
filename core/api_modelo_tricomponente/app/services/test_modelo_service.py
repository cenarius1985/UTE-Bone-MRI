"""
Servicio del banco de pruebas: ejecutar el modelo sobre una tabla y comparar.

LA REGLA QUE GOBIERNA ESTE FICHERO
----------------------------------
El banco **no puede tener su propio camino de ajuste**. Entra por
`cargar_datos` con un DataFrame y llama a `analizar_modelos()` — exactamente lo
que hace producción un paso más abajo. Los resultados se extraen con
`_extract_results` y `_build_plot_data` de `extraction_service`, sin copiarlas.

Si algún día hubiera que tocar esas funciones «para el banco», sería la señal de
que el banco ha dejado de probar producción y ha empezado a probarse a sí mismo.

LA VERDAD NO ENTRA EN EL AJUSTE
-------------------------------
`verdad` sólo se usa DESPUÉS, para comparar. Pasarla al modelo —aunque fuera
como valor inicial— haría que el banco midiera su propia sugerencia.
"""

from __future__ import annotations

import logging
import sys
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from relajacionTransversalTri import RelajacionTransversal
import simulador_t2 as sim
from t2_julia import evaluate, T2EngineError

from app.schemas.analysis import T2StarPlotData, T2StarResults
from app.schemas.test_modelo import (
    ComparacionParametro,
    EscenarioInfo,
    EstadisticoParametro,
    Evaluacion,
    IndicadoresGlobales,
    MonteCarloResultado,
    ParametroEscenario,
    SerieT2,
    ValidacionSerie,
)
from app.services.extraction_service import _build_plot_data, _extract_results

logger = logging.getLogger(__name__)


# ── Umbrales del veredicto ───────────────────────────────────────────────────
#
# Un error del 10 % en T2* es asumible con este SNR; a partir del 25 % el número
# ya no sirve para comparar sujetos. Están aquí, con nombre, en vez de repartidos
# por el código — es la misma lección de `priors.py`.
UMBRAL_OK = 0.10
UMBRAL_REGULAR = 0.25

#: Qué parámetros se comparan y cómo se llaman en la verdad y en el ajuste.
#: Las amplitudes NO se comparan: dependen de la escala de la señal, así que un
#: error ahí no dice nada del modelo.
PARES_COMPARABLES = (
    ("T2_bw", "T2_bw"),
    ("T2_pw", "T2_pw"),
    ("T2_bm", "T2_bm"),
)


# ── Conversión serie ↔ DataFrame ─────────────────────────────────────────────

_COLUMNAS = {
    "te_us": "TE",
    "promedio": "Promedio",
    "std_ruido": "STD Ruido",
    "promedio_ruido": "Promedio Ruido",
    "desviacion_estandar": "Desviación Estándar",
    "promedio_medula": "Promedio Medula",
    "std_medula": "STD Medula",
}


def serie_a_df(serie: SerieT2) -> pd.DataFrame:
    """La serie de la API se convierte en la tabla que entiende el ajuste."""
    datos: Dict[str, Any] = {}
    for campo, columna in _COLUMNAS.items():
        valores = getattr(serie, campo, None)
        if valores:
            datos[columna] = np.asarray(valores, dtype=float)
    df = pd.DataFrame(datos)
    if "SNR" not in df.columns and {"Promedio", "STD Ruido"} <= set(df.columns):
        piso = np.maximum(df["STD Ruido"].to_numpy(), 1e-12)
        with np.errstate(divide="ignore", invalid="ignore"):
            df["SNR"] = 20.0 * np.log10(
                np.maximum(df["Promedio"].to_numpy(), 1e-12) / piso)
    return df


def df_a_serie(df: pd.DataFrame) -> SerieT2:
    """La tabla vuelve al formato de la API."""
    def col(nombre: str) -> Optional[List[float]]:
        if nombre not in df.columns:
            return None
        return [float(v) for v in df[nombre].to_numpy()]

    return SerieT2(
        te_us=col("TE") or [],
        promedio=col("Promedio") or [],
        std_ruido=col("STD Ruido"),
        promedio_ruido=col("Promedio Ruido"),
        desviacion_estandar=col("Desviación Estándar"),
        promedio_medula=col("Promedio Medula"),
        std_medula=col("STD Medula"),
    )


def validar(df: pd.DataFrame) -> ValidacionSerie:
    v = sim.validar_serie(df)
    return ValidacionSerie(valida=not v["errores"],
                           errores=v["errores"], avisos=v["avisos"])


# ── Catálogo ─────────────────────────────────────────────────────────────────

def catalogo() -> List[EscenarioInfo]:
    fichas: List[EscenarioInfo] = []
    for clave, cfg in sim.ESCENARIOS.items():
        rangos = cfg.get("rangos", {})
        params = []
        for nombre, valor in cfg.get("params", {}).items():
            lo, hi = rangos.get(nombre, (None, None))
            params.append(ParametroEscenario(
                nombre=nombre, valor_defecto=float(valor),
                minimo=None if lo is None else float(lo),
                maximo=None if hi is None else float(hi),
                entero=isinstance(valor, int) and not isinstance(valor, bool),
            ))
        if clave == "S1_tricomponente_sano":
            params.append(ParametroEscenario(nombre="t2_bw_us", valor_defecto=280.,
                                             minimo=30., maximo=5000., entero=False))
        fichas.append(EscenarioInfo(
            clave=clave, titulo=cfg["titulo"], familia=cfg["familia"],
            descripcion=cfg["descripcion"], espera=cfg["espera"],
            se_juzga_en=cfg.get("se_juzga_en"), parametros=params,
        ))
    return sorted(fichas, key=lambda f: f.clave)


# ── Ejecución del modelo ─────────────────────────────────────────────────────

class _SilenciarStdout:
    """
    El módulo científico imprime mucho. En un job de 200 repeticiones eso ahoga
    el log y ralentiza. Se silencia sólo durante el ajuste.
    """

    def __enter__(self):
        import io
        self._orig = sys.stdout
        sys.stdout = io.StringIO()
        return self

    def __exit__(self, *exc):
        sys.stdout = self._orig
        return False


def ajustar_tabla(df: pd.DataFrame,
                  tipo_tejido: str = "cortical",
                  priors: Optional[Dict[str, Any]] = None,
                  silencioso: bool = False) -> RelajacionTransversal:
    """
    Corre el modelo sobre la tabla. **El mismo camino que producción.**

    No hay `if es_banco` en ninguna parte: se construye el analizador, se le
    inyecta la tabla y se llama a `analizar_modelos()`.
    """
    an = RelajacionTransversal(
        tipo_tejido=tipo_tejido,
        configuracion_personalizada=dict(priors or {}),
    )
    an.datos_originales = df
    if silencioso:
        with _SilenciarStdout():
            an.analizar_modelos()
    else:
        an.analizar_modelos()
    return an


def _veredicto(error_rel: Optional[float]) -> str:
    if error_rel is None or not np.isfinite(error_rel):
        return "sin_verdad"
    if error_rel < UMBRAL_OK:
        return "ok"
    if error_rel < UMBRAL_REGULAR:
        return "regular"
    return "malo"


def comparar(results: T2StarResults,
             verdad: Optional[Dict[str, Any]]) -> Tuple[List[ComparacionParametro],
                                                        Optional[str]]:
    """
    Verdad contra ajuste, parámetro a parámetro.

    Devuelve `([], None)` si no hay verdad — el caso del Excel del usuario. No se
    inventa una comparación con guiones: si no hay contra qué comparar, no hay
    nada que enseñar.
    """
    if not verdad:
        return [], None

    ajustado = {
        "T2_bw": results.t2_bw_us,
        "T2_pw": results.t2_pw_us,
        "T2_bm": results.t2_bm_us,
        "T2": results.t2_mono_us,
    }

    # T2_bm CONGELADO no se compara. En modo `fijo` su valor es el ancla que se
    # declaró, no algo que el modelo haya medido: puntuarlo contra la verdad es
    # cobrarle al ajuste una decisión de quien lo lanzó.
    #
    # Medido: con el ancla en 50 ms y una verdad de 60 ms salía un "error" del
    # 16,7 % en TODOS los escenarios, incluidos los sanos — un ruido de fondo
    # constante que ensuciaba el veredicto global sin decir nada del modelo.
    #
    # Es la misma regla que ya rige en los topes: un valor declarado no es una
    # medida, y no se juzga como tal.
    congelado = (bool(getattr(results, "t2_bm_congelado", False))
                 or getattr(results, "origen_t2_bm", None) == "fijo")

    filas: List[ComparacionParametro] = []
    for clave_verdad, clave_ajuste in PARES_COMPARABLES + (("T2", "T2"),):
        if clave_verdad == "T2_bm" and congelado:
            continue
        v = verdad.get(clave_verdad)
        a = ajustado.get(clave_ajuste)
        if v is None or a is None:
            continue
        v, a = float(v), float(a)
        err = abs(a - v) / abs(v) if v else None
        filas.append(ComparacionParametro(
            parametro=clave_verdad, verdadero=v, ajustado=a,
            error_relativo=err, veredicto=_veredicto(err)))

    if not filas:
        return [], None

    # El veredicto global lo marca el PEOR parámetro: un modelo que acierta dos
    # de tres no ha recuperado la verdad.
    peor = max(filas, key=lambda f: f.error_relativo or 0.0)
    if peor.veredicto == "ok":
        global_ = "Recupera la verdad dentro de tolerancia (<10 % en todos)."
    elif peor.veredicto == "regular":
        global_ = (f"Aceptable con reservas: el peor es {peor.parametro} con "
                   f"{(peor.error_relativo or 0)*100:.0f} % de error.")
    else:
        global_ = (f"NO recupera la verdad: {peor.parametro} se desvía un "
                   f"{(peor.error_relativo or 0)*100:.0f} %.")
    return filas, global_


# ── Indicadores globales ─────────────────────────────────────────────────────

def modo_ajuste_legible(results: T2StarResults,
                        priors_usados: Optional[Dict[str, Any]]) -> str:
    """
    QUÉ variante del modelo corrió de verdad, en lenguaje llano.

    Lo construye cruzando lo PEDIDO (`priors_usados`) con lo que el ajuste
    REPORTA (`results`), porque ninguno de los dos basta solo: el ajuste
    colapsa `origen_t2_bm` a 'fijo'/'roi_medula'/'libre' y no distingue un
    congelado pedido de uno declarado, y los priors dicen lo que se pidió, no
    lo que corrió (una ROI de médula que no califica deja el congelado sin
    efecto). Es la pieza que faltó el 26-09: un `degrada_avisando` se leyó
    como «el modelo falla con ruido» cuando el banco estaba corriendo libre
    puro (6 libres) sin decirlo.
    """
    priors_usados = priors_usados or {}
    corrido = str(getattr(results, "origen_t2_bm", "") or "")
    pedido = str(priors_usados.get("origen_t2_bm") or corrido)
    congelado = bool(getattr(results, "t2_bm_congelado", False))
    pidio_congelar = bool(priors_usados.get("congelar_ancla_medida"))
    ancla = getattr(results, "t2_bm_ancla_us", None)
    nota_ancla = "" if ancla is None else f" · ancla {float(ancla)/1000:.1f} ms"

    if corrido == "libre":
        if congelado:
            modo = ("roi+cong+libre (5 par)" if pedido == "roi_medula"
                    else "fijo+libre (5 par)")
        else:
            modo = "libre (6 par)"
            if pedido == "roi_medula" and pidio_congelar:
                modo += " · congelar NO aplicó (sin ancla bi-comp)"
    elif congelado:
        modo = ("roi+cong (5 par)" if pedido == "roi_medula" else "fijo (5 par)")
    elif corrido == "roi_medula":
        modo = "roi ±50 % (6 par)"
        if pidio_congelar:
            modo += " · congelar NO aplicó (ancla no bi-comp)"
    else:
        modo = "fijo (5 par)"
    return modo + nota_ancla


def indicadores(results: T2StarResults,
                plot_data: Optional[T2StarPlotData] = None,
                priors_usados: Optional[Dict[str, Any]] = None) -> IndicadoresGlobales:
    """
    Los indicadores del ajuste entero, juntos.

    Van juntos porque sueltos engañan: un R² de 0,99 con parámetros en tope
    describe bien la curva con valores que no son medidas, sino los límites que
    puso el programador.
    """
    snr = None
    if plot_data is not None and getattr(plot_data, "snr_db", None):
        finitos = [v for v in plot_data.snr_db if np.isfinite(v)]
        if finitos:
            snr = float(np.mean(finitos))

    return IndicadoresGlobales(
        r2_tricomp=results.r2_tricomp,
        r2_mono=results.r2_mono,
        r2_bicomp=results.r2_bicomp,
        modelo_recomendado=results.modelo_recomendado,
        delta_aicc=results.delta_aicc,
        n_topes=len(results.params_en_tope or []),
        params_en_tope=list(results.params_en_tope or []),
        fiable=results.fiable,
        serie_monotona=results.serie_monotona,
        snr_medio_db=snr,
        modo_ajuste=modo_ajuste_legible(results, priors_usados),
        t2_bm_ancla_us=getattr(results, "t2_bm_ancla_us", None),
    )


def marcas_del_modelo(results: T2StarResults,
                      validacion: ValidacionSerie) -> List[str]:
    """
    Las señales que el modelo emitió **por su cuenta**, en lenguaje llano.

    En un escenario patológico esto no es decoración: es la prueba. El escenario
    exige que el modelo marque unos datos rotos, y estas son las marcas. Si la
    lista sale vacía sobre datos que sabemos rotos, el modelo se ha equivocado
    en silencio, que es el único fallo que llega a un informe disfrazado de
    medida.
    """
    marcas: List[str] = []
    if results.fiable is False:
        marcas.append("el ajuste se declara NO fiable")
        marcas.extend(getattr(results, "motivos_fiabilidad", None) or [])
    if results.params_en_tope:
        marcas.append(f"{len(results.params_en_tope)} parámetro(s) pegados al "
                      f"límite: {', '.join(results.params_en_tope)}")
    if results.serie_monotona is False:
        marcas.append("la serie no decae como un decaimiento")
    for aviso in validacion.avisos:
        marcas.append(f"la validación avisa: {aviso}")
    return marcas


def evaluar(escenario: Optional[str],
            results: T2StarResults,
            validacion: ValidacionSerie,
            filas: List[ComparacionParametro]) -> Evaluacion:
    """
    ¿Hizo el modelo lo que este escenario exige?

    **Cada familia se juzga con su propia pregunta**, y ese es el punto entero:

    - `sano` → ¿recuperó la verdad?
    - `patologico` → ¿lo MARCÓ? Recuperar la verdad aquí es imposible por
      construcción: los datos están rotos a propósito.

    Medido antes de escribir esto: con la regla única de «¿recuperó la verdad?»
    los **siete** escenarios patológicos salían en rojo, y P2 y P6 —los más
    obviamente rotos— salían sin veredicto ninguno. Los siete estaban pasando.
    """
    cfg = sim.ESCENARIOS.get(escenario or "")
    marcas = marcas_del_modelo(results, validacion)

    # Sin escenario no hay criterio, y no se inventa uno. Es el caso del Excel
    # del usuario: se puede ajustar y mirar, pero no hay nada que declarar
    # aprobado o suspendido porque nadie dijo qué debía salir.
    if cfg is None:
        return Evaluacion(
            se_juzga_en="ajuste", resultado="sin_criterio",
            titulo="Sin escenario no hay veredicto",
            motivo=("Estos datos no vienen de un escenario con verdad conocida, "
                    "así que no hay contra qué juzgar el ajuste. Los indicadores "
                    "y las marcas siguen valiendo."),
            marcas=marcas)

    familia = cfg["familia"]
    juzga = cfg.get("se_juzga_en") or "ajuste"

    # ── Escenarios que NO se juzgan en el ajuste tricomponente ───────────────
    if juzga == "aicc":
        # S2 mono puro: forzado por el tricomponente sale con topes, y es
        # CORRECTO — no hay tres pools que separar, así que las amplitudes
        # sobrantes caen a cero. Lo que se le pide es que el AICc prefiera el
        # modelo simple.
        acierta = results.modelo_recomendado == "2-Comp-CS"
        return Evaluacion(
            familia=familia, se_juzga_en="aicc",
            resultado="pasa" if acierta else "falla",
            titulo=("PASA · el AICc prefiere el modelo simple" if acierta
                    else "FALLA · el AICc no prefiere el modelo simple"),
            motivo=("Este escenario se juzga por el AICc, no por si el "
                    "tricomponente sale limpio: no hay tres pools que separar, "
                    "así que las amplitudes sobrantes caen a cero y sus topes "
                    f"son correctos. El AICc recomienda "
                    f"{results.modelo_recomendado or '—'}."),
            marcas=marcas)

    if juzga == "validacion":
        # P5 TE corrupto: el ajuste sale LIMPIO porque el punto corrupto está
        # tan lejos que apenas pesa. Lo caza la validación, no el ajuste — y por
        # eso este escenario es la demostración de por qué hace falta validar.
        acierta = bool(validacion.avisos)
        return Evaluacion(
            familia=familia, se_juzga_en="validacion",
            resultado="pasa" if acierta else "falla",
            titulo=("PASA · la validación lo cazó" if acierta
                    else "FALLA · nadie cazó los datos rotos"),
            motivo=("Se juzga en la VALIDACIÓN, no en el ajuste: el ajuste sale "
                    "limpio porque el punto corrupto está tan lejos que apenas "
                    "pesa. Es justo la demostración de por qué hace falta "
                    "validar antes de ajustar."),
            marcas=marcas)

    # ── Patológico: se le exige MARCARLO ─────────────────────────────────────
    if familia == "patologico":
        acierta = bool(marcas)
        return Evaluacion(
            familia=familia, se_juzga_en="ajuste",
            resultado="pasa" if acierta else "falla",
            titulo=("PASA · el modelo marcó estos datos" if acierta
                    else "FALLA · datos rotos y el modelo no dijo nada"),
            motivo=("Los datos están rotos a propósito, así que recuperar la "
                    "verdad es imposible: lo que se le exige al modelo es "
                    "MARCARLO, y lo hizo." if acierta else
                    "Los datos están rotos a propósito y el ajuste no emitió "
                    "ninguna marca. Un número plausible sin aviso es el único "
                    "fallo que llega a un informe como si fuera una medida."),
            marcas=marcas)

    # ── Sano: se le exige RECUPERAR la verdad ────────────────────────────────
    if not filas:
        return Evaluacion(
            familia=familia, se_juzga_en="ajuste", resultado="sin_criterio",
            titulo="Sin verdad no hay veredicto",
            motivo="No llegó la verdad conocida, así que no hay qué comparar.",
            marcas=marcas)

    peor = max(filas, key=lambda f: f.error_relativo or 0.0)
    err_pct = (peor.error_relativo or 0.0) * 100

    if peor.veredicto != "malo":
        return Evaluacion(
            familia=familia, se_juzga_en="ajuste", resultado="pasa",
            titulo="PASA · recupera la verdad",
            motivo=(f"Todos los parámetros dentro de tolerancia; el peor es "
                    f"{peor.parametro} con {err_pct:.0f} % "
                    f"(el límite está en {UMBRAL_REGULAR*100:.0f} %)."),
            marcas=marcas)

    # No la recuperó. La pregunta que queda es si AVISÓ — y esa distinción es la
    # que importa de verdad: un modelo que falla y lo dice es utilizable; uno que
    # falla y calla, no.
    if marcas:
        return Evaluacion(
            familia=familia, se_juzga_en="ajuste", resultado="degrada_avisando",
            titulo="DEGRADA AVISANDO · falla, pero lo dice",
            motivo=(f"No recupera la verdad ({peor.parametro} se desvía un "
                    f"{err_pct:.0f} %), pero el ajuste NO se vende como bueno: "
                    f"emitió marcas. Con ruido alto este es el comportamiento "
                    f"honesto — el modelo no puede acertar y lo reconoce."),
            marcas=marcas)

    return Evaluacion(
        familia=familia, se_juzga_en="ajuste", resultado="falla",
        titulo="FALLA EN SILENCIO · se equivoca y no avisa",
        motivo=(f"{peor.parametro} se desvía un {err_pct:.0f} % y el ajuste no "
                f"emitió ninguna marca: se presenta como fiable. Este es el "
                f"único fallo verdaderamente peligroso, porque un número "
                f"plausible sin aviso llega a un informe como si fuera una "
                f"medida."),
        marcas=marcas)


def ejecutar(df: pd.DataFrame,
             tipo_tejido: str,
             verdad: Optional[Dict[str, Any]],
             priors: Dict[str, Any],
             silencioso: bool = False,
             escenario: Optional[str] = None) -> Dict[str, Any]:
    """Valida, ajusta, extrae, compara y evalúa. Es lo que consume `/test/ejecutar`."""
    validacion = validar(df)
    if not validacion.valida:
        raise ValueError(" | ".join(validacion.errores))

    an = ajustar_tabla(df, tipo_tejido, priors, silencioso=silencioso)

    results = _extract_results(an, n_imagenes=len(df))
    plot_data = _build_plot_data(an)
    filas, global_ = comparar(results, verdad)
    priors_usados = getattr(an, "configuracion", {}).get("priors_usados") or {}

    return {
        "results": results,
        "plot_data": plot_data,
        "validacion": validacion,
        "comparacion": filas,
        "veredicto_global": global_,
        "indicadores": indicadores(results, plot_data, priors_usados),
        "evaluacion": evaluar(escenario, results, validacion, filas),
        "priors_usados": priors_usados,
    }


# ── Monte Carlo ──────────────────────────────────────────────────────────────

def monte_carlo(escenario: str,
                params: Dict[str, float],
                n: int,
                semilla_inicial: int,
                tipo_tejido: str,
                priors: Dict[str, Any],
                on_progress=None) -> MonteCarloResultado:
    """
    N repeticiones con semillas distintas → sesgo y dispersión.

    **El sesgo y la dispersión son cosas distintas**, y por eso se reportan por
    separado: un método puede ser muy repetible y estar sistemáticamente
    desplazado. Mirar sólo la media esconde lo segundo; mirar sólo la desviación
    esconde lo primero.

    LA MEDIA NO BASTA PARA HABLAR DE SESGO
    --------------------------------------
    Medido sobre S1 con 30 repeticiones: `T2_pw` daba **media 8070 µs** frente a
    una verdad de 6000 —un «sesgo» del +34,5 %— pero la **mediana era 6144**, un
    2,4 %. El estimador está prácticamente centrado; lo que pasa es que unas
    pocas repeticiones se disparan y arrastran la media (σ = 5558).

    Llamar a eso «sesgo sistemático» señala el defecto equivocado: no hay que
    corregir un desplazamiento, hay que explicar una **cola**. Por eso se reporta
    el sesgo por la mediana —robusto— junto al de la media, y el veredicto
    distingue los dos casos.
    """
    # El ancla congelada NO se puntúa, igual que en `comparar`. Sin esto el
    # barrido reporta un sesgo de -16,7 % con dispersión CERO en todas las
    # repeticiones: la firma inconfundible de estar midiendo una constante
    # declarada en vez de una medida. Es el mismo fallo que ya se corrigió en la
    # comparación de un caso suelto, que aquí había vuelto a entrar por tener
    # esta función su propio bucle de acumulación.
    congelado = str(priors.get("origen_t2_bm", "fijo")) == "fijo"

    # Si el prior se MIDE, la serie tiene que traer ROI de médula. Sin esto el
    # barrido corría con `origen_t2_bm='roi_medula'` sobre series sin médula y
    # se comportaba **en silencio** como si no se hubiera pedido: ni error, ni
    # aviso, y T2_bm simplemente no aparecía en los estadísticos.
    con_medula = not congelado

    acum: Dict[str, List[float]] = {}
    verdad_ref: Dict[str, Any] = {}
    n_ok = n_fallo = n_topes = 0

    for i in range(int(n)):
        semilla = int(semilla_inicial) + i
        try:
            df, verdad = sim.generar_serie(escenario, params, semilla=semilla,
                                           delta_f_hz=priors.get("delta_f_hz", sim.DELTA_F_HZ_055T),
                                           con_medula=con_medula)
            verdad_ref = verdad
            an = ajustar_tabla(df, tipo_tejido, priors, silencioso=True)
            results = _extract_results(an, n_imagenes=len(df))

            if results.params_en_tope:
                n_topes += 1

            for clave, _ in PARES_COMPARABLES:
                if clave == "T2_bm" and congelado:
                    continue
                valor = {"T2_bw": results.t2_bw_us,
                         "T2_pw": results.t2_pw_us,
                         "T2_bm": results.t2_bm_us}.get(clave)
                if valor is not None and np.isfinite(valor):
                    acum.setdefault(clave, []).append(float(valor))
            if results.t2_mono_us is not None and np.isfinite(results.t2_mono_us):
                acum.setdefault("T2", []).append(float(results.t2_mono_us))
            n_ok += 1
        except T2EngineError:
            raise
        except Exception as exc:                      # una repetición mala no
            n_fallo += 1                              # tumba el barrido entero
            logger.debug("Monte Carlo: repetición %d falló: %s", i, exc)

        if on_progress:
            on_progress((i + 1) / float(n))

    estadisticos: List[EstadisticoParametro] = []
    for clave, valores in sorted(acum.items()):
        v = verdad_ref.get(clave)
        stats = evaluate("simulate", mode="summary", values=valores, reference=v)
        estadisticos.append(EstadisticoParametro(
            parametro=clave,
            verdadero=None if v is None else float(v),
            media=stats["m"], mediana=stats["med"],
            desviacion=stats["sd"],
            sesgo_relativo=stats["bias"],
            sesgo_mediana_relativo=stats["robust"],
            dispersion_relativa=stats["spread"],
            n_validos=len(valores),
            valores=valores,
        ))

    # El veredicto separa DOS defectos que la media sola confunde:
    #   · sesgo      → el estimador está corrido (la mediana lo delata)
    #   · dispersión → está centrado pero unas repeticiones se disparan
    # Corregir uno no arregla el otro, así que llamarlos igual manda a quien lee
    # a buscar el problema donde no está.
    veredicto = None
    if estadisticos:
        con_sesgo = [e for e in estadisticos
                     if e.sesgo_mediana_relativo is not None
                     and abs(e.sesgo_mediana_relativo) > UMBRAL_OK]
        dispersos = [e for e in estadisticos
                     if e.dispersion_relativa is not None
                     and e.dispersion_relativa > UMBRAL_REGULAR]

        if con_sesgo:
            peor = max(con_sesgo, key=lambda e: abs(e.sesgo_mediana_relativo or 0))
            veredicto = (f"Sesgo sistemático en {peor.parametro}: la mediana se "
                         f"desvía {(peor.sesgo_mediana_relativo or 0)*100:+.1f} % "
                         f"de la verdad sobre {peor.n_validos} repeticiones.")
        elif dispersos:
            peor = max(dispersos, key=lambda e: e.dispersion_relativa or 0)
            veredicto = (f"Sin sesgo, pero {peor.parametro} es MUY DISPERSO: "
                         f"σ = {(peor.dispersion_relativa or 0)*100:.0f} % de la "
                         f"verdad. El estimador está centrado (mediana "
                         f"{(peor.sesgo_mediana_relativo or 0)*100:+.1f} %) y son "
                         f"unas pocas repeticiones las que se disparan — el "
                         f"problema es la cola, no un desplazamiento.")
        else:
            veredicto = (f"Sin sesgo apreciable (<{UMBRAL_OK*100:.0f} %) ni "
                         f"dispersión alta en {n_ok} repeticiones.")

    return MonteCarloResultado(
        escenario=escenario, n_pedidas=int(n), n_completadas=n_ok,
        n_fallidas=n_fallo, n_con_topes=n_topes,
        estadisticos=estadisticos, veredicto=veredicto,
    )
