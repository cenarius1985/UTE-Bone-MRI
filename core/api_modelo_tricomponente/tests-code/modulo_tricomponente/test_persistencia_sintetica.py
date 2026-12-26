"""
El aislamiento de los resultados sintéticos.

QUÉ SE DEFIENDE, Y POR QUÉ NO ES NEGOCIABLE
-------------------------------------------
En Parse conviven análisis de **pacientes reales**. Un fantasma guardado sin
marcar es un dato inventado **indistinguible de una medida**, y a diferencia de
casi cualquier otro fallo de este proyecto **no se puede deshacer**: una vez
mezclado, nadie sabe cuál era.

Las cuatro garantías del §1 del runbook:

1. Colección separada (`AnalisisSintetico`), nunca `AnalisisT2Star`.
2. `es_sintetico: true` **y** `verdad_conocida` en cada documento.
3. El historial clínico no los lista.
4. `paciente_id` con el prefijo reservado `SIM-`.

LO QUE HACE ÚTILES A ESTOS TESTS
--------------------------------
No comprueban que el camino feliz funcione: comprueban que el camino **infeliz
se bloquea**. Un servicio que escribiera siempre pasaría igual de bien un test
de «guardar funciona». Lo que lo distingue de uno correcto es que **se niegue**
cuando falta una marca.

Los dos tests que tocan Parse de verdad se saltan si no está configurado — no se
inventan un Parse falso, porque lo que hay que demostrar es que la colección
clínica REAL no crece.

Uso:
    pytest tests-code/modulo_tricomponente/test_persistencia_sintetica.py -v
"""
import os
import sys

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
_RAIZ = os.path.abspath(os.path.join(_AQUI, "..", ".."))
for _p in (_RAIZ, os.path.join(_RAIZ, "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.core.config import (                                         # noqa: E402
    PARSE_CLASS_ANALYSIS,
    PARSE_CLASS_SINTETICO,
    PREFIJO_PACIENTE_SINTETICO,
)
from app.services import sintetico_service as sint                    # noqa: E402

sin_parse = pytest.mark.skipif(
    not sint.esta_configurado(),
    reason="Necesita Parse configurado: la prueba es que la colección clínica "
           "REAL no crece, y con un Parse falso no demostraría nada.")


def _doc(**cambios):
    base = sint.construir_documento(
        analysis_id="SIM-S1_tricomponente_sano-42",
        escenario="S1_tricomponente_sano", familia="sano", semilla=42,
        verdad={"T2_bw": 280.0, "T2_pw": 6000.0},
        resultados={"t2_bw_us": 289.3}, comparacion=[],
        evaluacion={"resultado": "pasa"}, indicadores={"fiable": True},
        priors={"origen_t2_bm": "fijo"},
    )
    base.update(cambios)
    return base


# ── Las colecciones son distintas, y eso es lo que aísla ────────────────────

def test_la_coleccion_sintetica_no_es_la_clinica():
    """
    Si algún día alguien igualara estas dos constantes, todo lo demás daría
    igual. Por eso se fija aquí, antes que nada.
    """
    assert PARSE_CLASS_SINTETICO == "AnalisisSintetico"
    assert PARSE_CLASS_ANALYSIS == "AnalisisT2Star"
    assert PARSE_CLASS_SINTETICO != PARSE_CLASS_ANALYSIS


def test_el_documento_nace_con_las_cuatro_marcas():
    doc = _doc()
    assert doc["es_sintetico"] is True
    assert "verdad_conocida" in doc and doc["verdad_conocida"]
    assert doc["paciente_id"].startswith(PREFIJO_PACIENTE_SINTETICO)
    sint.verificar_garantias(doc, PARSE_CLASS_SINTETICO)   # no lanza


def test_el_prefijo_no_se_duplica():
    """`SIM-SIM-...` sería feo y además rompería cualquier búsqueda por prefijo."""
    assert sint.paciente_sintetico("SIM-abc") == "SIM-abc"
    assert sint.paciente_sintetico("abc") == "SIM-abc"


# ── Que el servicio SEPA NEGARSE ────────────────────────────────────────────
#
# Esta es la mitad que importa. Un servicio que escribiera siempre pasaría igual
# de bien un test de «guardar funciona»; lo que lo separa de uno correcto es que
# se niegue cuando falta una marca.

def test_se_niega_a_escribir_en_la_coleccion_clinica():
    """La garantía sin arreglo posible: si esto se escapa, no hay vuelta atrás."""
    with pytest.raises(sint.GarantiaSinteticoRota, match="clínica|AnalisisSintetico"):
        sint.verificar_garantias(_doc(), PARSE_CLASS_ANALYSIS)


def test_se_niega_sin_la_marca_es_sintetico():
    with pytest.raises(sint.GarantiaSinteticoRota, match="es_sintetico"):
        sint.verificar_garantias(_doc(es_sintetico=False), PARSE_CLASS_SINTETICO)

    doc = _doc()
    del doc["es_sintetico"]
    with pytest.raises(sint.GarantiaSinteticoRota, match="es_sintetico"):
        sint.verificar_garantias(doc, PARSE_CLASS_SINTETICO)


def test_se_niega_sin_verdad_conocida():
    """
    Un sintético sin su verdad no sirve para nada Y ADEMÁS parece un análisis
    normal, que es lo peligroso.
    """
    doc = _doc()
    del doc["verdad_conocida"]
    with pytest.raises(sint.GarantiaSinteticoRota, match="verdad_conocida"):
        sint.verificar_garantias(doc, PARSE_CLASS_SINTETICO)


def test_se_niega_sin_el_prefijo_reservado():
    with pytest.raises(sint.GarantiaSinteticoRota, match="paciente_id"):
        sint.verificar_garantias(_doc(paciente_id="153711"), PARSE_CLASS_SINTETICO)


def test_guardar_lanza_antes_de_tocar_la_red():
    """
    Las guardas corren ANTES de mirar si Parse está configurado. Si corrieran
    después, un entorno sin Parse aceptaría en silencio documentos inválidos y el
    fallo aparecería el día del despliegue.
    """
    with pytest.raises(sint.GarantiaSinteticoRota):
        sint.guardar(_doc(paciente_id="paciente-real-007"))


def test_el_caso_guarda_la_serie_para_poder_reajustarlo():
    """
    La semilla sólo reproduce el caso mientras el simulador no cambie. Con la
    serie dentro, el caso sobrevive a un cambio del generador — que es
    justamente cuando hace falta poder mirar atrás.
    """
    doc = sint.construir_documento(
        analysis_id="SIM-x", escenario="S1", familia="sano", semilla=1,
        verdad={"T2_bw": 280.0}, resultados={}, comparacion=[], evaluacion=None,
        indicadores=None, priors={},
        serie={"te_us": [500, 1000], "promedio": [100, 50]})
    assert doc["serie"]["te_us"] == [500, 1000]


# ── Contra Parse de verdad ──────────────────────────────────────────────────

@sin_parse
def test_la_coleccion_clinica_no_crece_al_guardar_un_sintetico():
    """
    La prueba que el runbook exige: se cuenta `AnalisisT2Star` antes y después.
    """
    antes = sint.contar(PARSE_CLASS_ANALYSIS)
    assert antes is not None

    oid = sint.guardar(_doc(analysis_id="SIM-test-aislamiento"))
    try:
        despues = sint.contar(PARSE_CLASS_ANALYSIS)
        assert despues == antes, (
            f"La colección clínica pasó de {antes} a {despues} documentos al "
            f"guardar un sintético. El aislamiento está roto.")
    finally:
        if oid:
            sint.borrar(oid)


@sin_parse
def test_el_historial_clinico_no_los_devuelve():
    """
    La otra prueba que el runbook exige. El historial consulta `AnalisisT2Star`,
    así que un sintético no puede aparecer — pero se comprueba en vez de
    suponerlo, que es lo que distingue una garantía de una intención.
    """
    from app.services.parse_service import ParseService

    oid = sint.guardar(_doc(analysis_id="SIM-test-historial"))
    try:
        historial = ParseService().list_analyses(limit=100)
        ids = {getattr(i, "analysis_id", None) for i in historial.items}
        assert "SIM-test-historial" not in ids

        pacientes = {str(getattr(i, "paciente_id", "") or "")
                     for i in historial.items}
        colados = [p for p in pacientes
                   if p.startswith(PREFIJO_PACIENTE_SINTETICO)]
        assert not colados, f"Sintéticos colados en el historial clínico: {colados}"
    finally:
        if oid:
            sint.borrar(oid)


@sin_parse
def test_el_sintetico_si_aparece_en_su_propia_lista():
    """Contrapartida: si no apareciera en ningún sitio, no se habría guardado."""
    oid = sint.guardar(_doc(analysis_id="SIM-test-listado"))
    try:
        assert oid
        lista = sint.listar(limit=100)
        ids = {i.get("analysis_id") for i in lista["items"]}
        assert "SIM-test-listado" in ids
    finally:
        if oid:
            sint.borrar(oid)
