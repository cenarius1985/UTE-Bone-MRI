"""Lo que la web recibe de un análisis RESTAURADO: los mismos supuestos que en vivo.

Al abrir un análisis desde el historial su job ya no está en memoria: el GET lo
reconstruye desde el documento de Parse. Ese camino mapeaba los números del ajuste
pero no con qué supuestos salieron —los priors, el ancla de médula y sus avisos, la
serie que no decae, la media del ruido—, así que el reporte web de un análisis
restaurado perdía bloques que el mismo análisis recién terminado sí mostraba.

Sin Parse ni disco: el documento se inyecta (el mismo del informe, con las mismas
fixtures). Los campos son aditivos: un documento anterior a ellos se sirve igual,
con los campos en None —nunca inventando un supuesto que no se guardó.

Uso:
    pytest tests-code/modulo_tricomponente/test_reporte_restaurado.py -v
"""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import test_reporte_pdf as t
from app.main import create_app
from app.services.parse_service import parse_service

API = t.API

PRIORS = {"origen_t2_bm": "fijo", "congelar_ancla_medida": False,
          "t2_bm_fijo_us": 21912.3, "modo_bandas_t2": "libre"}
ANCLA_BICOMP = {
    "origen_t2_bm": "roi_medula", "t2_bm_ancla_us": 41230.0, "t2_bm_congelado": False,
    "modelo_prior_medula": "bi-comp", "t2_medula_medido_us": 47890.0, "r2_prior_medula": 0.981,
    "t2_w_medula_us": 41000.0, "fraccion_grasa_medula": 12.5, "r2_bicomp_medula": 0.981,
    "aviso_prior_medula": "recortado al rango fisiológico",
}
#: Lo que se guardó a partir del 22-07 (origen del T2_bm) y del 29-08 (ancla bi-comp).
CAMPOS_NUEVOS = ("t2_bm_ancla_us", "t2_bm_congelado", "modelo_prior_medula",
                 "t2_medula_medido_us", "r2_prior_medula", "t2_w_medula_us", "fraccion_grasa_medula",
                 "r2_bicomp_medula", "aviso_prior_medula", "priors_usados", "serie_monotona",
                 "aviso_decaimiento")
ID_CORTICAL, ID_MEDULA = t.ID_CORTICAL, t.ID_MEDULA


@pytest.fixture
def cli(monkeypatch):
    """La app con dos análisis inyectados (uno cortical, uno de médula) y sin red:
    al no estar en memoria, el GET los reconstruye desde el documento."""
    docs = {ID_CORTICAL: t._doc_cortical(), ID_MEDULA: t._doc_medula()}
    monkeypatch.setattr(parse_service, "get_analysis_by_analysis_id", lambda aid: docs.get(aid))
    return SimpleNamespace(client=TestClient(create_app()), docs=docs)


def _get(cli, analysis_id=ID_CORTICAL):
    respuesta = cli.client.get(f"{API}/{analysis_id}")
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["results"]


def test_un_analisis_restaurado_traje_los_priors_con_que_se_ajusto(cli):
    """Un prior que se puede cambiar y no viaja hace que el resultado no se pueda
    reproducir: el reporte de un análisis del historial tiene que decir con qué
    supuestos salió, igual que el de uno recién terminado."""
    results = _get(cli)
    assert results["priors_usados"] == PRIORS
    assert results["t2_bm_ancla_us"] == 21912.3
    assert results["t2_bm_congelado"] is True
    # La media del fondo por eco (M9): sin ella el recálculo no reproduce la
    # estimación del número de coils del ruido.
    assert results["datos_promedio_ruido"][0] == pytest.approx(1.9e-05, rel=1e-3)


def test_el_ancla_de_medula_viaja_con_su_modelo_y_sus_avisos(cli):
    """La misma T2* de médula puede salir del bi-componente o del mono histórico:
    sin `modelo_prior_medula` las dos se leen igual, y el aviso de la compuerta
    que disparó es lo que dice si el número es una medida o un recorte."""
    cli.docs[ID_CORTICAL].update(ANCLA_BICOMP)
    results = _get(cli)
    for campo, valor in ANCLA_BICOMP.items():
        assert results[campo] == valor, campo
    assert results["priors_usados"] == PRIORS


def test_la_serie_que_no_decae_viaja_como_bandera(cli):
    """`aviso_decaimiento` no se guarda en el documento: lo que viaja es la
    bandera, y con ella basta para que el reporte no lo pase por alto."""
    cli.docs[ID_CORTICAL]["serie_monotona"] = False
    results = _get(cli)
    assert results["serie_monotona"] is False
    assert results["aviso_decaimiento"] is None


def test_un_documento_anterior_a_estos_campos_se_sirve_igual(cli):
    """Los análisis de julio no traen ninguna de estas claves: se sirven igual,
    con los campos en None —afirmar un supuesto que no se guardó sería inventarlo."""
    doc = cli.docs[ID_MEDULA]
    for clave in CAMPOS_NUEVOS:
        doc.pop(clave, None)
    results = _get(cli, ID_MEDULA)
    for clave in CAMPOS_NUEVOS:
        assert results[clave] is None, clave
    assert results["t2_mono_us"] == 4820.0 and results["fiable"] is True


def test_un_documento_mal_formado_en_estos_campos_no_rompe_la_respuesta(cli):
    """Lo que venga con una forma que no es la esperada se deja en None: mejor
    un bloque sin dato en el reporte que un error 500 sobre un análisis que
    sí tiene sus números."""
    cli.docs[ID_CORTICAL].update(
        priors_usados=["no", "es", "un", "diccionario"], t2_bm_congelado=None,
        modelo_prior_medula="", aviso_prior_medula="", serie_monotona=None)
    results = _get(cli)
    assert results["priors_usados"] is None
    assert results["t2_bm_congelado"] is None and results["serie_monotona"] is None
    assert results["t2_bw_us"] == 549.7, "los números del ajuste no dependen de esto"
