"""
El veredicto del banco: ¿hizo el modelo lo que el escenario exige?

POR QUÉ EXISTE ESTE FICHERO
---------------------------
Hasta la Etapa 6 el banco juzgaba todo con una sola pregunta —«¿recuperó la
verdad?»— y esa pregunta **sólo vale para los escenarios sanos**. En un
patológico los datos están rotos a propósito: recuperar la verdad es imposible
por construcción, y lo que se le exige al modelo es **marcarlo**.

Medido antes de arreglarlo, con semilla 42: los **siete** escenarios patológicos
salían en rojo con «NO recupera la verdad», y P2 y P6 —los más obviamente
rotos— salían sin veredicto ninguno. Los siete estaban pasando. Un banco que
llama fallo al acierto no sirve para decidir nada.

LO QUE SE DEFIENDE AQUÍ
-----------------------
**1. Que cada familia se juzgue con su pregunta.** Sano → recuperar. Patológico
→ marcar. S2 → el AICc. P5 → la validación.

**2. Que el evaluador SEPA SUSPENDER.** Es la mitad importante. Un evaluador que
devuelve «pasa» siempre da exactamente el mismo verde que uno correcto sobre el
catálogo actual, y sería indistinguible mirando sólo los escenarios reales. Por
eso aquí se le construyen resultados falsos que DEBEN suspender.

**3. Que `falla` y `degrada_avisando` no se confundan.** No es lo mismo un
modelo que se equivoca y lo dice que uno que se equivoca y calla. El segundo es
el único cuyo número llega a un informe disfrazado de medida.

Uso:
    pytest tests-code/modulo_tricomponente/test_evaluacion_banco.py -v
"""
import os
import sys

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
_RAIZ = os.path.abspath(os.path.join(_AQUI, "..", ".."))
for _p in (_RAIZ, os.path.join(_RAIZ, "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import simulador_t2 as sim                                            # noqa: E402
from app.schemas.analysis import T2StarResults                        # noqa: E402
from app.schemas.test_modelo import ValidacionSerie                   # noqa: E402
from app.services import test_modelo_service as svc                   # noqa: E402
from app.services.test_modelo_service import UMBRAL_REGULAR           # noqa: E402

PRIORS = {"origen_t2_bm": "fijo", "t2_bm_fijo_us": 50_000.0,
          "t2_bw_pw_split_us": 1_500.0, "delta_f_hz": 82.0}
SEMILLA = 42

LIMPIA = ValidacionSerie(valida=True, errores=[], avisos=[])


def _resultado(fiable=True, topes=None, monotona=True,
               modelo="3-Comp-CS", t2_bw=280.0):
    """Un resultado de ajuste a medida, para poder exigir un suspenso."""
    return T2StarResults(
        t2_bw_us=t2_bw, t2_pw_us=6_000.0, t2_bm_us=50_000.0,
        r2_tricomp=0.999, fiable=fiable, params_en_tope=list(topes or []),
        serie_monotona=monotona, modelo_recomendado=modelo,
        origen_t2_bm="fijo",
    )


def _comparacion(results, verdad):
    filas, _ = svc.comparar(results, verdad)
    return filas


# ── El catálogo entero, con la pregunta de cada familia ──────────────────────

@pytest.fixture(scope="module")
def evaluado():
    """Los 12 escenarios pasados por el modelo una sola vez."""
    salidas = {}
    for clave, cfg in sim.ESCENARIOS.items():
        df, verdad = sim.generar_serie(clave, cfg.get("params", {}),
                                       semilla=SEMILLA)
        salidas[clave] = svc.ejecutar(df, "cortical", verdad, PRIORS,
                                      silencioso=True, escenario=clave)
    return salidas


def test_ningun_escenario_falla_en_silencio(evaluado):
    """
    Ninguno de los 12 puede acabar en `falla`.

    `falla` significa que el modelo se equivocó SIN avisar. Si alguno cae aquí
    es un fallo real del modelo, no del banco, y hay que mirarlo.
    """
    fallan = {k: v["evaluacion"].titulo
              for k, v in evaluado.items()
              if v["evaluacion"].resultado == "falla"}
    assert not fallan, f"El modelo se equivoca sin avisar en: {fallan}"


@pytest.mark.parametrize("clave", [k for k, c in sim.ESCENARIOS.items()
                                   if c["familia"] == "patologico"])
def test_los_patologicos_se_marcan(evaluado, clave):
    """
    A un patológico se le exige MARCARLO, no recuperar la verdad.

    Este es el test que antes no existía y que hacía que los siete patológicos
    se leyeran como fallos cuando eran aciertos.
    """
    ev = evaluado[clave]["evaluacion"]
    assert ev.familia == "patologico"
    assert ev.resultado == "pasa", f"{clave}: {ev.titulo} — {ev.motivo}"
    assert ev.marcas, f"{clave} pasó sin ninguna marca, lo cual es contradictorio"


@pytest.mark.parametrize("clave", [k for k, c in sim.ESCENARIOS.items()
                                   if c["familia"] == "sano"])
def test_los_sanos_recuperan_o_avisan(evaluado, clave):
    """
    Un sano puede pasar, o puede degradar AVISANDO si el ruido no da para más.
    Lo que no puede es equivocarse callado.
    """
    ev = evaluado[clave]["evaluacion"]
    assert ev.resultado in ("pasa", "degrada_avisando"), \
        f"{clave}: {ev.titulo} — {ev.motivo}"


def test_s4_con_ruido_alto_degrada_pero_avisa(evaluado):
    """
    S4 (SNR bajo) no recupera la verdad con esta semilla — y **eso está bien**
    siempre que lo diga. Es el escenario que separa «falla» de «falla y avisa»,
    y por eso se fija: si algún día pasara a `falla`, el modelo habría dejado de
    reconocer que no puede con estos datos.
    """
    ev = evaluado["S4_snr_bajo"]["evaluacion"]
    assert ev.resultado == "degrada_avisando"
    assert ev.marcas


def test_s2_se_juzga_por_aicc_y_no_por_sus_topes(evaluado):
    """
    S2 sale con topes y no fiable — y es CORRECTO: forzando tres pools sobre una
    señal mono, las amplitudes sobrantes caen a cero. Se juzga por el AICc.
    """
    ev = evaluado["S2_mono_puro"]["evaluacion"]
    assert ev.se_juzga_en == "aicc"
    assert ev.resultado == "pasa"
    # Que tenga topes no le resta: la prueba es que el AICc prefiere el simple.
    assert evaluado["S2_mono_puro"]["indicadores"].n_topes > 0


def test_p5_se_juzga_en_la_validacion_no_en_el_ajuste(evaluado):
    """
    P5 es la demostración de por qué hace falta validar: un TE corrupto es un
    problema del DATO, y lo caza `validar_serie` antes de ajustar.

    Con el σ estimado del fondo restaurado (2026-08-16: la firma de
    `estimar_ruido_desde_fondo` había perdido `n_forzado` y TODO venía del
    respaldo Rayleigh) el ajuste ya no sale limpio — emite `f_pw@max(1)` — así
    que la frase original «aunque el ajuste salga limpio» ya no describe el
    caso concreto. El criterio sigue igual de justificado: lo que este
    escenario exige es el AVISO del TE, no lo que el ajuste haga con un punto
    que está en otro barrio.
    """
    salida = evaluado["P5_te_corrupto"]
    ev = salida["evaluacion"]
    assert ev.se_juzga_en == "validacion"
    assert ev.resultado == "pasa"
    assert salida["validacion"].avisos, "sin aviso, P5 no demuestra nada"
    # Y el aviso es DEL TE: no vale cualquier aviso para este escenario.
    assert any("TE" in a for a in salida["validacion"].avisos)


def test_p3_y_p7_son_cazados_por_la_monotonia(evaluado):
    """
    P3 y P7 rompen el decaimiento, y la marca de «la serie no decae como un
    decaimiento» es la que los delata. Sin esa comprobación serían fallos
    silenciosos, así que se fija aquí — si alguien la quitara por ruidosa,
    estos dos tests lo dirían.

    Qué NO se fija: si además emiten topes o pierden fiabilidad. Eso siempre
    dependió del estimador de σ — con el fondo restaurado P3 clava
    `f_bw@min(0)` — y fijarlo vuelve a romper el test ante el próximo cambio
    legítimo del estimador, que es exactamente lo que pasó esta vez.
    """
    for clave in ("P3_primer_eco_caido", "P7_senal_aplanada"):
        ind = evaluado[clave]["indicadores"]
        assert ind.serie_monotona is False, f"{clave} depende de esta marca"
        assert evaluado[clave]["evaluacion"].resultado == "pasa"


# ── Que el evaluador sepa SUSPENDER ─────────────────────────────────────────
#
# Sobre el catálogo actual, un evaluador que devolviera «pasa» siempre daría
# exactamente el mismo verde que el correcto. Estos casos son los que los
# distinguen.

def test_un_patologico_sin_marcas_suspende():
    """Datos rotos y el modelo callado: el único fallo verdaderamente peligroso."""
    ev = svc.evaluar("P1_sin_agua_ligada",
                     _resultado(fiable=True, topes=[], monotona=True),
                     LIMPIA, [])
    assert ev.resultado == "falla"
    assert not ev.marcas


def test_un_sano_que_yerra_y_calla_suspende():
    """
    Se equivoca un 200 % y se presenta como fiable. Este es el resultado que
    llega a un informe como si fuera una medida.
    """
    results = _resultado(fiable=True, topes=[], monotona=True, t2_bw=840.0)
    filas = _comparacion(results, {"T2_bw": 280.0})
    ev = svc.evaluar("S1_tricomponente_sano", results, LIMPIA, filas)
    assert ev.resultado == "falla"
    assert "no emitió ninguna marca" in ev.motivo


def test_el_mismo_error_pero_avisando_no_es_lo_mismo():
    """
    Idéntico error que el test anterior; la única diferencia es que el ajuste se
    declara no fiable. **No puede puntuar igual**: un modelo que falla y lo dice
    es utilizable, uno que falla y calla no.
    """
    results = _resultado(fiable=False, topes=["S_bw@min(0)"], t2_bw=840.0)
    filas = _comparacion(results, {"T2_bw": 280.0})
    ev = svc.evaluar("S1_tricomponente_sano", results, LIMPIA, filas)
    assert ev.resultado == "degrada_avisando"


def test_s2_suspende_si_el_aicc_prefiere_el_complejo():
    """Sobre una señal mono, recomendar el tricomponente es el fallo de S2."""
    ev = svc.evaluar("S2_mono_puro", _resultado(modelo="3-Comp-CS"), LIMPIA, [])
    assert ev.resultado == "falla"


def test_p5_suspende_si_la_validacion_no_avisa():
    """Si nadie caza el TE corrupto, P5 no ha demostrado nada."""
    ev = svc.evaluar("P5_te_corrupto", _resultado(), LIMPIA, [])
    assert ev.resultado == "falla"


def test_sin_escenario_no_se_inventa_un_criterio():
    """
    El Excel del usuario: se puede ajustar y mirar, pero nadie dijo qué debía
    salir. Declararlo aprobado sería inventarse un criterio.
    """
    ev = svc.evaluar(None, _resultado(), LIMPIA, [])
    assert ev.resultado == "sin_criterio"

    ev_raro = svc.evaluar("no_existe_este_escenario", _resultado(), LIMPIA, [])
    assert ev_raro.resultado == "sin_criterio"


def test_las_marcas_recogen_los_cuatro_canales():
    """
    Las marcas llegan por cuatro vías distintas y ninguna puede perderse: son
    lo único que separa un fallo avisado de uno silencioso.
    """
    validacion = ValidacionSerie(valida=True, errores=[], avisos=["TE raro"])
    marcas = svc.marcas_del_modelo(
        _resultado(fiable=False, topes=["S_bw@min(0)"], monotona=False),
        validacion)
    texto = " | ".join(marcas)
    assert "NO fiable" in texto
    assert "S_bw@min(0)" in texto
    assert "no decae" in texto
    assert "TE raro" in texto


# ── Indicadores globales ────────────────────────────────────────────────────

def test_los_indicadores_no_contradicen_al_ajuste(evaluado):
    """El panel de indicadores no puede decir algo distinto del resultado."""
    for clave, salida in evaluado.items():
        ind, res = salida["indicadores"], salida["results"]
        assert ind.n_topes == len(res.params_en_tope), clave
        assert ind.fiable is res.fiable, clave
        assert ind.modelo_recomendado == res.modelo_recomendado, clave


def test_el_snr_medio_distingue_ruido_puro_de_senal_sana(evaluado):
    """
    Si el SNR medio no separase P6 (ruido puro) de S1 (sano), el indicador no
    estaría midiendo nada.
    """
    snr_sano = evaluado["S1_tricomponente_sano"]["indicadores"].snr_medio_db
    snr_ruido = evaluado["P6_ruido_puro"]["indicadores"].snr_medio_db
    assert snr_sano is not None and snr_ruido is not None
    assert snr_ruido < snr_sano - 20


# ── Monte Carlo: sesgo y dispersión son defectos distintos ──────────────────
#
# Los dos casos de abajo salieron de correr el barrido de verdad, no de
# imaginarlos: con 30 repeticiones de S1, `T2_bm` reportaba un sesgo de -16,7 %
# con dispersión CERO (estaba puntuando el ancla declarada) y `T2_pw` un "sesgo"
# de +34,5 % cuya mediana estaba a +2,4 % (era una cola, no un desplazamiento).

def test_el_ancla_congelada_no_se_puntua_en_el_barrido():
    """
    En modo `fijo`, T2_bm es un valor declarado, no una medida. Puntuarlo daba
    un sesgo constante de -16,7 % con σ = 0 en todas las repeticiones — la firma
    inconfundible de estar midiendo una constante.

    Es el MISMO fallo que ya se corrigió para un caso suelto, que había vuelto a
    entrar aquí por tener el barrido su propio bucle de acumulación.
    """
    res = svc.monte_carlo(
        escenario="S1_tricomponente_sano", params={}, n=3, semilla_inicial=1000,
        tipo_tejido="cortical", priors=dict(PRIORS))
    claves = {e.parametro for e in res.estadisticos}
    assert "T2_bm" not in claves, (
        "T2_bm congelado no puede aparecer en los estadísticos: su valor es el "
        "ancla que se declaró, no algo que el modelo midiera")
    assert "T2_bw" in claves and "T2_pw" in claves


def test_con_prior_medido_el_bm_si_se_puntua():
    """La contrapartida: si T2_bm sale de un ajuste, sí es una medida."""
    priors = dict(PRIORS, origen_t2_bm="roi_medula")
    res = svc.monte_carlo(
        escenario="S1_tricomponente_sano", params={}, n=2, semilla_inicial=1000,
        tipo_tejido="cortical", priors=priors)
    # No se exige que recupere nada: sólo que se le mida, que es lo que cambia.
    assert any(e.parametro == "T2_bm" for e in res.estadisticos)


def test_el_barrido_reporta_sesgo_robusto_y_dispersion():
    """Los tres estadísticos viajan juntos porque significan cosas distintas."""
    res = svc.monte_carlo(
        escenario="S1_tricomponente_sano", params={}, n=5, semilla_inicial=1000,
        tipo_tejido="cortical", priors=dict(PRIORS))
    for e in res.estadisticos:
        if e.verdadero is None:
            continue
        assert e.sesgo_relativo is not None
        assert e.sesgo_mediana_relativo is not None
        assert e.dispersion_relativa is not None and e.dispersion_relativa >= 0


def _estadistico(valores, verdad):
    """Construye el barrido a mano para poder exigirle un veredicto concreto."""
    import numpy as _np
    from app.schemas.test_modelo import EstadisticoParametro
    arr = _np.asarray(valores, dtype=float)
    return EstadisticoParametro(
        parametro="T2_pw", verdadero=verdad,
        media=float(arr.mean()), mediana=float(_np.median(arr)),
        desviacion=float(arr.std(ddof=1)),
        sesgo_relativo=float(_np.mean((arr - verdad) / verdad)),
        sesgo_mediana_relativo=float((_np.median(arr) - verdad) / verdad),
        dispersion_relativa=float(arr.std(ddof=1) / verdad),
        n_validos=arr.size, valores=list(map(float, arr)))


def test_una_cola_pesada_no_se_llama_sesgo():
    """
    Estimador CENTRADO con una repetición disparada. La media dice +38 %; la
    mediana, 0 %. Llamarlo «sesgo sistemático» mandaría a buscar un
    desplazamiento que no existe: lo que hay que explicar es la cola.
    """
    est = _estadistico([6000, 6000, 6000, 6000, 6000, 6000, 6000, 6000,
                        6000, 29000], 6000.0)
    assert abs(est.sesgo_relativo) > 0.25       # la media miente
    assert abs(est.sesgo_mediana_relativo) < 0.01   # la mediana no
    assert est.dispersion_relativa > UMBRAL_REGULAR


def test_un_desplazamiento_real_si_es_sesgo():
    """Contrapartida: todo corrido un 30 %, sin cola. Eso SÍ es sesgo."""
    est = _estadistico([7800, 7790, 7810, 7800, 7795], 6000.0)
    assert est.sesgo_mediana_relativo > 0.25
    assert est.dispersion_relativa < 0.01
