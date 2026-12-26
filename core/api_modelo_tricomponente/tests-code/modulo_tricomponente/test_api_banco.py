"""
La API del banco de pruebas, de punta a punta.

LO QUE SE DEFIENDE
------------------
**1. Que el banco corra el MISMO modelo que producción.** Si tuviera un camino
propio probaría el banco, no lo que se usa con pacientes. Hay un test que compara
ambas rutas sobre la misma tabla y exige resultados idénticos.

**2. Que la verdad no entre en el ajuste.** Se envía la verdad para comparar
DESPUÉS. Si se colara al modelo, el banco estaría midiendo su propia sugerencia y
siempre acertaría.

**3. Que los escenarios patológicos salgan marcados.** Un banco que sólo pasa los
casos fáciles confirma; uno que falla donde debe, prueba.

**4. Que el sorteo devuelva la semilla.** Sin ella, un caso interesante se pierde
en cuanto se pulsa el botón otra vez.

Uso:
    pytest tests-code/modulo_tricomponente/test_api_banco.py -v
"""
import os
import sys

import numpy as np
import pytest
from fastapi.testclient import TestClient

_AQUI = os.path.dirname(os.path.abspath(__file__))
_RAIZ = os.path.abspath(os.path.join(_AQUI, "..", ".."))
for _p in (_RAIZ, os.path.join(_RAIZ, "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import simulador_t2 as sim                                            # noqa: E402
from app.main import create_app                                       # noqa: E402

API = "/api/v1/test"


@pytest.fixture(scope="module")
def cli():
    return TestClient(create_app())


# ── Catálogo ─────────────────────────────────────────────────────────────────

def test_el_catalogo_lista_todos_los_escenarios(cli):
    r = cli.get(f"{API}/escenarios")
    assert r.status_code == 200
    fichas = r.json()
    assert {f["clave"] for f in fichas} == set(sim.ESCENARIOS)


def test_cada_escenario_dice_que_debe_pasar(cli):
    """Un escenario sin criterio es una demo. Esto lo impide desde la API."""
    for f in cli.get(f"{API}/escenarios").json():
        assert f["espera"], f"{f['clave']} no declara qué debe pasar"
        assert f["familia"] in ("sano", "patologico")


def test_hay_escenarios_de_las_dos_familias(cli):
    fam = {f["familia"] for f in cli.get(f"{API}/escenarios").json()}
    assert fam == {"sano", "patologico"}, (
        "Sin escenarios patológicos el banco sólo puede confirmar, no probar.")


# ── Simulación ───────────────────────────────────────────────────────────────

def test_simular_devuelve_serie_y_verdad(cli):
    r = cli.post(f"{API}/simular",
                 json={"escenario": "S1_tricomponente_sano", "semilla": 7})
    assert r.status_code == 200
    d = r.json()
    assert d["semilla"] == 7
    assert len(d["serie"]["te_us"]) == sim.TE_PROTOCOLO.size
    assert d["verdad"]["T2_bw"] == sim.VERDAD_CORTICAL["T2_bw"]
    assert d["validacion"]["valida"] is True


def test_el_sorteo_siempre_devuelve_la_semilla(cli):
    """
    Sin semilla en la petición, se sortea — y se informa de cuál salió.

    Es lo que permite volver a un caso interesante. Sin esto el botón de
    aleatorio produce hallazgos irrepetibles.
    """
    d = cli.post(f"{API}/simular", json={}).json()
    assert isinstance(d["semilla"], int)
    assert d["escenario"] in sim.ESCENARIOS

    # Y repetirlo con esa semilla y ese escenario da lo mismo.
    d2 = cli.post(f"{API}/simular", json={
        "escenario": d["escenario"], "semilla": d["semilla"],
        "params": d["params"]}).json()
    assert d2["serie"]["promedio"] == d["serie"]["promedio"]


def test_el_sorteo_respeta_la_familia(cli):
    for _ in range(6):
        d = cli.post(f"{API}/simular", json={"familia": "patologico"}).json()
        assert sim.ESCENARIOS[d["escenario"]]["familia"] == "patologico"


def test_un_escenario_inventado_da_404(cli):
    r = cli.post(f"{API}/simular", json={"escenario": "no_existe", "semilla": 1})
    assert r.status_code == 404


# ── Validación ───────────────────────────────────────────────────────────────

def test_validar_acepta_una_serie_sana(cli):
    serie = cli.post(f"{API}/simular",
                     json={"escenario": "S1_tricomponente_sano",
                           "semilla": 0}).json()["serie"]
    v = cli.post(f"{API}/validar", json=serie).json()
    assert v["valida"] is True and not v["errores"]


def test_validar_caza_el_TE_corrupto_que_el_ajuste_no_ve(cli):
    """
    El caso real: 12,2 ms escrito como 812,2.

    El AJUSTE no lo detecta —sale con R² alto y un T2* casi exacto, porque el
    punto queda tan lejos que apenas pesa— así que si la validación no avisara,
    nadie se enteraría. Es un aviso, no un error: se puede analizar igual.
    """
    serie = cli.post(f"{API}/simular",
                     json={"escenario": "P5_te_corrupto", "semilla": 0}).json()["serie"]
    v = cli.post(f"{API}/validar", json=serie).json()
    assert v["valida"] is True
    assert any("por encima del protocolo" in a for a in v["avisos"]), v["avisos"]


def test_validar_rechaza_lo_que_no_se_puede_ajustar(cli):
    v = cli.post(f"{API}/validar", json={"te_us": [20, 50], "promedio": [10, 5]}).json()
    assert v["valida"] is False
    assert v["errores"]


# ── Ejecución ────────────────────────────────────────────────────────────────

def _simular(cli, escenario, semilla=0, **extra):
    return cli.post(f"{API}/simular",
                    json={"escenario": escenario, "semilla": semilla, **extra}).json()


def test_ejecutar_un_sano_recupera_la_verdad(cli):
    d = _simular(cli, "S1_tricomponente_sano")
    r = cli.post(f"{API}/ejecutar", json={"serie": d["serie"], "verdad": d["verdad"]})
    assert r.status_code == 200
    out = r.json()

    assert out["results"]["modelo_principal"] == "3-Comp-CS"
    assert out["comparacion"], "Con verdad conocida debe haber comparación"
    t2bw = next(c for c in out["comparacion"] if c["parametro"] == "T2_bw")
    assert t2bw["error_relativo"] < 0.25, (
        f"T2_bw se desvía un {t2bw['error_relativo']*100:.0f} % en un caso sano")
    assert out["veredicto_global"]


def test_sin_verdad_no_se_inventa_comparacion(cli):
    """
    El caso del Excel del usuario: hay ajuste, no hay verdad.

    La comparación se queda VACÍA en vez de rellenarse con guiones — enseñar una
    tabla de errores sin nada contra qué compararlos sería peor que no enseñarla.
    """
    d = _simular(cli, "S1_tricomponente_sano")
    out = cli.post(f"{API}/ejecutar", json={"serie": d["serie"]}).json()
    assert out["comparacion"] == []
    assert out["veredicto_global"] is None
    assert out["results"]["t2_bw_us"] is not None      # pero el ajuste sí está


def test_la_verdad_no_entra_en_el_ajuste(cli):
    """
    Enviar una verdad ABSURDA no puede cambiar el resultado.

    Si el modelo la usara —aunque fuera como valor inicial— el banco mediría su
    propia sugerencia y siempre acertaría. Este test es el que lo impide.
    """
    d = _simular(cli, "S1_tricomponente_sano")
    sin = cli.post(f"{API}/ejecutar", json={"serie": d["serie"]}).json()
    con_mentira = cli.post(f"{API}/ejecutar", json={
        "serie": d["serie"],
        "verdad": {"T2_bw": 99_999.0, "T2_pw": 1.0, "T2_bm": 12345.0},
    }).json()
    assert sin["results"]["t2_bw_us"] == con_mentira["results"]["t2_bw_us"]
    assert sin["results"]["t2_pw_us"] == con_mentira["results"]["t2_pw_us"]


@pytest.mark.parametrize("escenario", [
    "P1_sin_agua_ligada", "P2_serie_plana", "P6_ruido_puro", "P7_senal_aplanada",
])
def test_los_patologicos_salen_marcados(cli, escenario):
    """
    La mitad que da valor al banco.

    No se exige que el ajuste acierte —no puede, los datos están rotos— sino que
    NO devuelva un número con cara de medida sin avisar de nada.
    """
    d = _simular(cli, escenario)
    out = cli.post(f"{API}/ejecutar", json={"serie": d["serie"]}).json()
    res = out["results"]
    marcado = (res.get("fiable") is False
               or bool(res.get("params_en_tope"))
               or res.get("serie_monotona") is False)
    assert marcado, (
        f"{escenario} pasó sin ninguna marca: fiable={res.get('fiable')}, "
        f"topes={res.get('params_en_tope')}, monotona={res.get('serie_monotona')}")


def test_los_priors_llegan_y_se_registran(cli):
    """Los mismos priors que producción, y devueltos en `priors_usados`."""
    d = _simular(cli, "S1_tricomponente_sano")
    out = cli.post(f"{API}/ejecutar", json={
        "modo_bandas_t2": "contiguas", "origen_t2_bm": "fijo",
        "serie": d["serie"], "t2_bw_pw_split_us": 900.0, "t2_bm_fijo_us": 70_000.0,
    }).json()
    p = out["priors_usados"]
    assert p["t2_bw_pw_split_us"] == 900.0
    assert p["t2_bm_fijo_us"] == 70_000.0
    # Y el prior manda de verdad: T2_bw no puede superar la frontera.
    assert out["results"]["t2_bw_us"] <= 900.0 * 1.000001


def test_los_priors_extendidos_llegan_y_mandan(cli):
    """
    P2-P6 añadieron 8 priors más; el banco se quedó en los 4 históricos y los
    ignoraba EN SILENCIO: el panel los dejaba editar y el ajuste corría con los
    defectos. Este test es el que lo habría cazado.
    """
    d = _simular(cli, "S1_tricomponente_sano")
    # La verdad de S1: T2_bw=280 µs. Con el suelo en 400 el ajuste NO puede
    # devolver 280 aunque lo vea — el prior manda, y eso es lo observable.
    out = cli.post(f"{API}/ejecutar", json={
        "serie": d["serie"],
        "modo_bandas_t2": "contiguas", "origen_t2_bm": "fijo",
        "t2_bw_suelo_us": 400.0,
        "t2_pw_techo_us": 80_000.0,
        "ventana_prior_relativa": 0.3,
        "t2_mono_factor_suelo": 0.8,
        "t2_bm_rango_fisiologico_us": [40_000.0, 90_000.0],
        "t2_bw_pw_split_rango_edicion_us": [300.0, 5_000.0],
    }).json()
    p = out["priors_usados"]
    assert p["t2_bw_suelo_us"] == 400.0
    assert p["t2_pw_techo_us"] == 80_000.0
    assert p["ventana_prior_relativa"] == 0.3
    assert p["t2_mono_factor_suelo"] == 0.8
    assert list(p["t2_bm_rango_fisiologico_us"]) == [40_000.0, 90_000.0]
    # El suelo manda de verdad: la verdad (280 µs) queda DEBAJO y el ajuste
    # tiene que subir hasta él.
    assert out["results"]["t2_bw_us"] >= 400.0 * 0.9999


def test_una_serie_invalida_da_422(cli):
    r = cli.post(f"{API}/ejecutar",
                 json={"serie": {"te_us": [20, 50], "promedio": [10, 5]}})
    assert r.status_code == 422


# ── La prueba que justifica todo el diseño ───────────────────────────────────

def test_el_banco_y_produccion_dan_LO_MISMO(cli):
    """
    Misma tabla por las dos rutas → mismos números.

    Es el test más importante del fichero. Si el banco divergiera de producción,
    todo lo que enseñe dejaría de significar algo sobre el modelo que se usa con
    pacientes — y la divergencia sería invisible: dos números plausibles y
    distintos.
    """
    from relajacionTransversalTri import RelajacionTransversal
    from app.services.extraction_service import _extract_results

    df, verdad = sim.generar_serie("S1_tricomponente_sano", semilla=3)

    # Ruta "producción": inyectar la tabla y analizar, tal cual.
    an = RelajacionTransversal(
        tipo_tejido="cortical",
        configuracion_personalizada={"origen_t2_bm": "fijo",
                                     "t2_bm_fijo_us": 50_000.0,
                                     "t2_bw_pw_split_us": 1_500.0,
                                     "delta_f_hz": 82.0})
    an.datos_originales = df
    an.analizar_modelos()
    esperado = _extract_results(an, n_imagenes=len(df))

    # Ruta del banco, por HTTP.
    from app.services.test_modelo_service import df_a_serie
    obtenido = cli.post(f"{API}/ejecutar", json={
        "serie": df_a_serie(df).model_dump(), "verdad": verdad, "origen_t2_bm": "fijo",
    }).json()["results"]

    for campo in ("t2_bw_us", "t2_pw_us", "t2_bm_us", "r2_tricomp"):
        assert obtenido[campo] == pytest.approx(getattr(esperado, campo), rel=1e-9), (
            f"{campo}: el banco da {obtenido[campo]} y producción "
            f"{getattr(esperado, campo)}. Han divergido.")


# ── Monte Carlo ──────────────────────────────────────────────────────────────

def test_montecarlo_completa_y_reporta_sesgo(cli):
    """
    Sesgo y dispersión son cosas distintas y se reportan por separado: un método
    puede ser muy repetible y estar sistemáticamente desplazado.
    """
    r = cli.post(f"{API}/montecarlo", json={
        "escenario": "S1_tricomponente_sano", "n": 5, "semilla_inicial": 100})
    assert r.status_code == 202
    job_id = r.json()["job_id"]

    # TestClient ejecuta las BackgroundTasks al cerrar la petición.
    d = cli.get(f"{API}/montecarlo/{job_id}").json()
    assert d["status"] == "COMPLETED", d
    res = d["resultado"]
    assert res["n_completadas"] == 5
    assert res["veredicto"]

    t2bw = next(e for e in res["estadisticos"] if e["parametro"] == "T2_bw")
    assert t2bw["n_validos"] == 5
    assert t2bw["desviacion"] is not None        # dispersión
    assert t2bw["sesgo_relativo"] is not None    # sesgo, que es otra cosa


def test_montecarlo_de_un_escenario_inexistente_da_404(cli):
    r = cli.post(f"{API}/montecarlo", json={"escenario": "no_existe", "n": 3})
    assert r.status_code == 404


def test_un_job_desconocido_da_404(cli):
    assert cli.get(f"{API}/montecarlo/mc_inventado").status_code == 404


def test_un_T2_bm_congelado_no_se_puntua_como_error(cli):
    """
    El ancla es una decisión, no una medida — y no se cobra como fallo.

    En modo `fijo` T2_bm vale lo que se declaró. Compararlo con la verdad daba un
    "error" del 16,7 % en TODOS los escenarios (ancla 50 ms contra verdad 60 ms),
    incluidos los sanos: un ruido de fondo constante que ensuciaba el veredicto
    global sin decir nada del modelo.

    Misma regla que en los topes: un valor declarado no se juzga como medida.
    """
    d = _simular(cli, "S1_tricomponente_sano")

    fijo = cli.post(f"{API}/ejecutar", json={
        "serie": d["serie"], "verdad": d["verdad"], "origen_t2_bm": "fijo"}).json()
    params = {c["parametro"] for c in fijo["comparacion"]}
    assert "T2_bm" not in params, (
        "Con el ancla congelada, T2_bm no debe puntuarse contra la verdad")
    # Pero los que SÍ se ajustan siguen comparándose.
    assert {"T2_bw", "T2_pw"} <= params


def test_con_prior_medido_T2_bm_si_se_compara(cli):
    """
    Con `roi_medula` el T2_bm SÍ sale de un ajuste, así que sí se juzga.

    La exclusión anterior es específica del modo congelado; si se aplicara
    siempre, se dejaría de vigilar un parámetro que en ese modo sí es una medida.
    """
    d = _simular(cli, "S1_tricomponente_sano", con_medula=True)
    out = cli.post(f"{API}/ejecutar", json={
        "serie": d["serie"], "verdad": d["verdad"],
        "origen_t2_bm": "roi_medula"}).json()
    if out["results"].get("origen_t2_bm") == "roi_medula":
        assert any(c["parametro"] == "T2_bm" for c in out["comparacion"])


@pytest.mark.parametrize("escenario", sorted(sim.ESCENARIOS))
def test_simulacion_y_analisis_julia(cli, escenario):
    d = _simular(cli, escenario, semilla=12, con_medula=True)
    assert d["verdad"]["generador"].startswith("Julia ")
    r = cli.post(f"{API}/ejecutar", json={"serie": d["serie"], "verdad": d["verdad"]})
    assert r.status_code == 200, r.text
    assert r.json()["results"]["motor_ajuste"] == "Julia"


def test_escenario_sin_semilla_conserva_parametros(cli):
    name = "S5_ruido_rss"
    d = cli.post(f"{API}/simular", json={"escenario": name}).json()
    assert d["verdad"]["n_canales"] == sim.ESCENARIOS[name]["params"]["n_canales"]
    assert d["serie"] == _simular(cli, name, semilla=d["semilla"])["serie"]


def test_prior_medular_map_y_desactivacion(cli):
    d = _simular(cli, "S1_tricomponente_sano", semilla=2, con_medula=True)
    def run(width, **kw):
        r = cli.post(f"{API}/ejecutar", json=dict(
            serie=d["serie"], modo_bandas_t2="contiguas", origen_t2_bm="roi_medula",
            sigma_prior_bm_relativa=width, **kw))
        assert r.status_code == 200, r.text
        return r.json()["results"]
    mle = run(0)
    default = cli.post(f"{API}/ejecutar", json=dict(
        serie=d["serie"], modo_bandas_t2="contiguas", origen_t2_bm="roi_medula")).json()["results"]
    assert default["estimador_tricomp"] == "MLE"
    assert default["t2_bm_us"] == mle["t2_bm_us"]
    reg = run(.1)
    assert mle["estimador_tricomp"] == "MLE"
    assert reg["estimador_tricomp"] == "MAP"
    ref = reg["t2_medula_medido_us"]
    assert reg["sigma_ancla_us"] == pytest.approx(ref*.1)
    assert abs(reg["t2_bm_us"]-ref) < abs(mle["t2_bm_us"]-ref)
    assert not reg["fiable"] and reg["params_en_tope"]
    assert run(.1, congelar_ancla_medida=True)["sigma_ancla_us"] is None
    assert run(.1, t2_bm_rango_fisiologico_us=[80000,120000])["sigma_ancla_us"] is None


def test_orden_aguas_en_julia_con_medula_congelada():
    from t2_julia import fit
    te = sim.TE_PROTOCOLO
    signal = sim.senal_ideal(sim.VERDAD_CORTICAL, te, 82.) / 200
    # Iniciar con PW (60/200) en la primera posición y BW (100/200) en la segunda.
    start = [.3, 6000., 100/140, 280., 1.]
    result = fit("tri", te, signal, [(0.,1.),(20.,120000.),(0.,1.),(20.,120000.),(0.,3.)],
                 sigma=.0001, hz=82., starts=[start], full=start+[60000.], unbounded=True)
    np.testing.assert_allclose(result.result["params"], [.5,280.,.3,6000.,.2,60000.], rtol=1e-4)
    assert result.result["RMSE"] < 1e-6

def test_joint_from_model_bench(cli):
    response = cli.post(f"{API}/simular", json={
        "escenario": "S1_tricomponente_sano", "semilla": 33,
        "params": {"t2_bw_us": 2200., "sigma": .1}, "con_medula": True})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["verdad"]["T2_bw"] == 2200
    result = cli.post(f"{API}/ejecutar", json={
        "serie": data["serie"], "ajuste_conjunto": True,
        "t2_bw_pw_split_us": 3000., "tipo_tejido": "cortical"})
    assert result.status_code == 200, result.text
    fit = result.json()["results"]["conjunto"]
    assert fit["pw"]["cutoff"] > 3.84
    assert fit["pw"]["closed"] and fit["bm"]["closed"]
    assert fit["bw_us"] == pytest.approx(2200, rel=.2)

@pytest.mark.parametrize("angle,clockwise", [(180,True),(0,False),(37,True)])
def test_regional_orientation_and_free_band(cli,angle,clockwise):
    response = cli.post(f"{API}/regional", json=dict(mode="anatomical4", synthetic=True, seed=0, sigma=.5,
                        anterior_deg=angle, lateral_clockwise=clockwise))
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["free"] == [0,200000]
    assert [s["name"] for s in result["sectors"]] == ["anterior","posterior","medial","lateral"]
    for s,v in zip(result["sectors"],result["truth"]["bw"]):
        assert s["fit"]["bw_us"] == pytest.approx(v,rel=.15)
        assert s["fit"]["pw_us"] == pytest.approx(6000,rel=.15)
    np.testing.assert_allclose(result["mean"], np.average(
        [s["y"] for s in result["sectors"]], axis=0, weights=[s["count"] for s in result["sectors"]]))


def test_regional_requires_spatial_input(cli):
    assert cli.post(f"{API}/regional", json=dict(sigma=2., anterior_deg=0.,
                    lateral_clockwise=True)).status_code == 422


def test_free_defaults_in_bench(cli):
    d = _simular(cli, "S1_tricomponente_sano", semilla=3)
    data = cli.post(f"{API}/ejecutar", json={"serie": d["serie"]}).json()
    p = data["priors_usados"]
    assert p["modo_bandas_t2"] == "libre"
    assert [p["t2_libre_suelo_us"], p["t2_libre_techo_us"]] == [0,200000]
    assert not data["results"]["t2_bm_congelado"]

def test_reloj_ocho_sectores(cli):
    r = cli.post(f"{API}/regional", json=dict(synthetic=True, sigma=.3, seed=2))
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["geometry"]["offset"] % 360 == 0
    assert [s["name"] for s in data["sectors"]] == [f"S{i}" for i in range(8)]
    for i, s in enumerate(data["sectors"]):
        assert s["count"] == data["geometry"]["ids"].count(i)
        assert s["fit"]["bw_us"] == pytest.approx(data["truth"]["bw"][i], rel=.15)
        assert s["fit"]["pw_us"] == pytest.approx(6000, rel=.15)
    assert cli.post(f"{API}/regional/mapas",json={"id":"../"}).status_code == 422

def test_jerarquia_reloj(cli):
    pw = [4000, 4500, 6000, 9000, 11000, 7500, 5000, 4000]
    payload = dict(synthetic=True, seed=3, sigma=.4, hierarchical=True,
                   spatial_tau=.25, pw_by_sector=pw, free=[0, 200000])
    out = cli.post(f"{API}/regional", json=payload)
    assert out.status_code == 200, out.text
    data = out.json()
    h = data["hierarchical"]
    assert data["truth"]["pw_by_sector"] == pw
    assert h["converged"] and h["tau"] == .25
    assert h["bm_us"] == pytest.approx(60000, rel=.05)
    for i, sector in enumerate(h["sectors"]):
        assert sector["name"] == f"S{i}"
        assert sector["pw_us"] == pytest.approx(pw[i], rel=.15)
        for interval in (sector["interval"], sector["independent"]):
            assert interval["closed"] and interval["sd"] > 0
        if sector["usable"]:
            assert sector["supported"] and sector["interval"]["sd"] <= .5


@pytest.mark.parametrize("options", [{"mode": "anatomical4"}, {"spatial_tau": 0},
                                     {"pw_by_sector": [1,2]}, {"spatial_tau": 5}])
def test_jerarquia_valida_parametros(cli, options):
    payload = dict(synthetic=True, sigma=2, hierarchical=True, **options)
    assert cli.post(f"{API}/regional", json=payload).status_code == 422

def test_banco_fase_pareada(cli):
    args = dict(synthetic=True, seed=7, sigma=.4, use_phase=True, sim_b0_hz=12)
    response = cli.post(f"{API}/regional", json=args)
    assert response.status_code == 200, response.text
    data = response.json()
    fit = data["phase_result"]
    assert fit["converged"] and fit["phase_sign"] == -1
    assert fit["marrow_b0_hz"] == pytest.approx(16, abs=1)
    assert data["free"] == [0.,200000.]
    for i,s in enumerate(fit["sectors"]):
        assert s["b0_hz"] == pytest.approx(12+4*np.cos(i*np.pi/4),abs=1)
        assert not s["field_jump"]
        assert s["pw_us"] == pytest.approx(6000,rel=.15)
        assert s["interval"]["closed"]
    args.update(use_phase=False)
    baseline = cli.post(f"{API}/regional", json=args).json()
    np.testing.assert_allclose(data["mean"],baseline["mean"],rtol=1e-12)
    assert baseline["phase_result"] is None


def test_fase_exige_complejos_reales(cli):
    payload = dict(use_phase=True, sigma=1, pixels=[[0,0]+[1]*16],
                   marrow_xy=[[1,1]], marrow=[1]*16)
    assert cli.post(f"{API}/regional", json=payload).status_code == 422
    payload.update(pixel_complex=[[0]*32],marrow_complex=[[1]*32])
    assert cli.post(f"{API}/regional", json=payload).status_code == 422
    assert cli.post(f"{API}/regional", json=dict(synthetic=True, use_phase=True,
                    sigma=1., phase_sign=0)).status_code == 422

def test_correccion_b0_regional(cli):
    args = dict(synthetic=True, sigma=.4, seed=7, use_fieldmap=True, sim_gradient_hz=18)
    out = cli.post(f"{API}/regional", json=args)
    assert out.status_code == 200, out.text
    data = out.json()
    fit = data["field_result"]
    assert fit["source"] == "synthetic" and len(fit["reference_hz"]) == 9
    assert len(fit["sectors"]) == 8 and data["phase_result"]
    assert all(0 < a < b <= 1.000001 for a,b in zip(fit["coherence_before"],fit["coherence_after"]))
    args.update(sim_gradient_hz=0)
    uniform = cli.post(f"{API}/regional", json=args).json()["field_result"]
    assert uniform["coherence_before"] == uniform["coherence_after"]
    args.update(pixel_b0_hz=[1])
    assert cli.post(f"{API}/regional", json=args).status_code == 422


def test_hmrgc_exige_misma_serie(tmp_path):
    from app.services.sector_maps import matched_field
    import json
    import numpy as np
    import pytest
    seg = tmp_path/"date"/"study"/"seg_A"
    wf = seg.parent/"wf_A"
    wf.mkdir(parents=True)
    echoes = [(60, tmp_path/"cs"/"numpy"/"complex_fase_alineadas"/"mid01.npy")]
    mask = np.ones((2,3), bool)
    np.save(wf/"df_hz.npy", np.ones(mask.shape))
    meta = dict(input=dict(date="date",folder="study",algoritmo="cs",te_us_list=[60],
                           entrada_hmrgc=dict(carpeta=str(echoes[0][1].parent),archivos=["mid01.npy"],
                                              fase_preservada=True)),
                params=dict(include_marrow_in_mask=True), refs=dict(segmentation_ref=seg.name))
    (wf/"metadata.json").write_text(json.dumps(meta))
    assert matched_field(seg,echoes,mask)[0] == wf.name
    for wrong in [[(50,echoes[0][1])],[(60,echoes[0][1].with_name("mid02.npy"))]]:
        with pytest.raises(ValueError):
            matched_field(seg,wrong,mask)
    np.save(wf/"df_hz.npy",np.full(mask.shape,np.nan))
    with pytest.raises(ValueError):
        matched_field(seg,echoes,mask)


def test_motor_unificado_seis_picos(cli):
    payload = dict(synthetic=True, sigma=2, seed=3, sim_six=True, sim_gradient_hz=18,
                   engine=dict(use_fieldmap=True, spectrum="six", seed=42, starts=3, draws=2))
    response = cli.post(f"{API}/regional", json=payload)
    assert response.status_code == 200, response.text
    fit = response.json()["unified"]
    assert fit["source"] == "synthetic" and len(fit["starts"]) == 3
    assert fit["draws"] == 2 and 50000 < fit["fat"]["us"] < 70000
    assert all(5000 < s["pw"]["us"] < 7000 for s in fit["sectors"])
    payload["engine"]["draws"] = 1
    assert cli.post(f"{API}/regional", json=payload).status_code == 422
