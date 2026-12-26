"""
La alineación deja los ecos COMPLEJOS alineados, con su fase.

POR QUÉ
-------
La separación agua/grasa (hmrGC) distingue el agua de la grasa por la FASE con
la que cada una precesa; sin fase no puede. Hasta ahora sólo entraba la
magnitud del PNG, y en el piloto la fracción de grasa de la médula salía en
~8 % (con la fase, 87 %). El PNG, además, está cuantizado y lleva un factor de
escala distinto por eco.

La alineación (Etapa 3) estima el movimiento sobre el PNG y ya aplicaba la
misma corrección al NPY, pero guardando sólo el MÓDULO
(`numpy/complex_alineadas/`): `cv2.warpAffine` no admite dtype complejo. Ahora
escribe además `numpy/complex_fase_alineadas/`, aplicando la MISMA matriz a la
parte real y a la imaginaria por separado —interpolar un campo complejo es
interpolar sus dos componentes—. Esa carpeta es la entrada de hmrGC.

`numpy/complex_alineadas/` no se toca: es la que leen el mapa T2* total y el
tricomponente, y esperan una magnitud.

EL MARCADOR
-----------
Una alineación anterior a este cambio tiene los PNG y no la serie. Para que
esos estudios la consigan sin que nadie tenga que acordarse de forzar nada,
`check_existing_alignment` no da por buena una alineación cuya `metrics.json`
no diga cuántos complejos con fase dejó escritos: la repite (es determinista,
los PNG alineados salen iguales). El dato va como clave propia de
`metrics.json` y no como campo de `AlignMetrics`, que es copia literal del
schema de tricomponent y un test lo exige byte a byte.

Uso:
    PYTHONPATH=. pytest tests-code/modulo_mapa_t2/test_alineacion_complejos_con_fase.py -v
"""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from app.schemas.alignment import AlignMetrics
from app.services import alignment_service as svc
from alineacion_imagenes import AlineadorImagenes, ConfiguracionAlineacion  # noqa: E402


TES = [50, 100, 200, 500, 1000, 2000]
LADO = 24
DESPLAZAMIENTO = (1.5, -0.75)     # sub-píxel: obliga a interpolar de verdad
CLAVE = svc.CLAVE_COMPLEJOS_ALINEADOS


# ── Monigotes ────────────────────────────────────────────────────────────────


def _eco(i: int, lado: int = LADO) -> np.ndarray:
    """Un eco complejo: amplitud en forma de campana (suave, para que
    interpolar no invente nada) y una fase que da una vuelta por FOV y crece
    un poco con el índice, como la de un eco real."""
    y, x = np.mgrid[0:lado, 0:lado].astype(np.float64)
    c = (lado - 1) / 2
    amplitud = 1000.0 * (1 - 0.1 * i) * np.exp(-((x - c) ** 2 + (y - c) ** 2) / (2 * 6.0 ** 2))
    # Una vuelta de fase por FOV: lenta, como la desaparidad en un tejido. Con
    # tres vueltas el interpolador atenúa la oscilación un ~2 % —mido de la
    # señal de mentira, no de los datos— y la comparación con el módulo deja
    # de ser limpia.
    fase = 0.3 + 2 * np.pi * 1.0 * x / lado + 0.05 * i
    return (amplitud * np.exp(1j * fase)).astype(np.complex64)


class _AlineadorConTraslacion:
    """El primer eco es la referencia (identidad 3×3, como los deja
    `alinear_serie`) y el resto lleva la misma traslación. Aplica la
    transformación con el método REAL de la clase científica."""

    def __init__(self, n: int, desplazamiento=DESPLAZAMIENTO):
        dx, dy = desplazamiento
        self.transformaciones = [
            np.eye(3, dtype=np.float32) if idx == 0
            else np.array([[1, 0, dx], [0, 1, dy]], dtype=np.float32)
            for idx in range(n)
        ]
        self.metricas_alineacion = [{"metodo": "ECC"} for _ in range(n)]
        self._real = AlineadorImagenes(config=ConfiguracionAlineacion(metodo="ecc"))

    def _aplicar_transformacion(self, img, matriz, metodo):
        return self._real._aplicar_transformacion(img, matriz, metodo)


def _redirige_carpetas(tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "get_numpy_folder",
                        lambda d, f, a, s="complex": tmp_path / "numpy" / s)
    monkeypatch.setattr(svc, "get_aligned_numpy_folder",
                        lambda d, f, a, s="complex": tmp_path / "numpy" / f"{s}_alineadas")


def _montar(tmp_path, monkeypatch, n_npy=len(TES), n_png=len(TES), sin_fase=()):
    """Estudio de mentira con `numpy/complex/`: `n_npy` ecos —los de índice en
    `sin_fase` guardados como float32, es decir sin fase— y una lista de
    `n_png` PNG emparejados por MID."""
    origen = tmp_path / "numpy" / "complex"
    origen.mkdir(parents=True)
    crudos = {}
    for i in range(n_npy):
        nombre = f"meas_MID{i + 1:05d}_TE{TES[i]}us_complex.npy"
        z = _eco(i)
        if i in sin_fase:
            z = np.abs(z).astype(np.float32)
        np.save(origen / nombre, z)
        crudos[nombre] = z

    _redirige_carpetas(tmp_path, monkeypatch)
    png_files = [Path(f"meas_MID{i + 1:05d}_TE{TES[i]}us_magnitude.png") for i in range(n_png)]
    return crudos, _AlineadorConTraslacion(n_png), png_files, tmp_path / "numpy"


# ── La serie con fase ────────────────────────────────────────────────────────


def test_es_la_misma_transformacion_sobre_la_parte_real_y_la_imaginaria(tmp_path, monkeypatch):
    crudos, alineador, png_files, numpy_dir = _montar(tmp_path, monkeypatch)
    con_fase = numpy_dir / "complex_fase_alineadas"

    escritos = svc._alinear_npy_con_transformaciones(
        "2026-05-18", "estudio", "cs", alineador, png_files
    )

    assert escritos == len(TES)
    assert sorted(p.name for p in con_fase.glob("*.npy")) == sorted(crudos)
    for idx, (nombre, z) in enumerate(crudos.items()):
        salida = np.load(con_fase / nombre)
        assert salida.dtype == np.complex64
        assert salida.shape == z.shape

        # Lo esperado, calculado aparte: la matriz de este eco sobre cada
        # componente. La referencia llega en 3×3 y el servicio la recorta.
        matriz = alineador.transformaciones[idx]
        matriz = matriz[:2, :] if matriz.shape == (3, 3) else matriz
        esperado = (
            alineador._aplicar_transformacion(z.real.astype(np.float32), matriz, "ECC")
            + 1j * alineador._aplicar_transformacion(z.imag.astype(np.float32), matriz, "ECC")
        )
        np.testing.assert_allclose(salida, esperado, rtol=1e-5, atol=1e-3)

        # La fase viaja con el píxel: no salió real ni con la fase puesta a cero.
        assert np.abs(salida.imag).max() > 0.5 * np.abs(salida).max()

        # Y su módulo es el módulo alineado de siempre: interpolar las
        # componentes en vez del módulo apenas se nota con fase lenta (en el
        # piloto real, 0.09 % de mediana).
        modulo = np.load(numpy_dir / "complex_alineadas" / nombre)
        interior = modulo > 0.5 * modulo.max()
        assert interior.sum() > 50
        rel = np.abs(np.abs(salida) - modulo)[interior] / modulo[interior]
        assert rel.max() < 0.02, f"{nombre}: |warp(z)| y warp(|z|) difieren en {rel.max():.4f}"


def test_el_modulo_alineado_de_siempre_no_cambia_de_tipo(tmp_path, monkeypatch):
    """`complex_alineadas/` sigue siendo magnitud float32: es lo que leen el
    mapa T2* total y el tricomponente."""
    _, alineador, png_files, numpy_dir = _montar(tmp_path, monkeypatch)

    svc._alinear_npy_con_transformaciones("2026-05-18", "estudio", "cs", alineador, png_files)

    carpeta = numpy_dir / "complex_alineadas"
    assert len(list(carpeta.glob("*.npy"))) == len(TES)
    for p in carpeta.glob("*.npy"):
        arr = np.load(p)
        assert arr.dtype == np.float32 and not np.iscomplexobj(arr)
    # El eco de referencia no se mueve: sale idéntico al crudo, píxel a píxel.
    np.testing.assert_array_equal(
        np.load(carpeta / "meas_MID00001_TE50us_complex.npy"),
        np.abs(_eco(0)).astype(np.float32),
    )


def test_sin_complejos_en_la_reconstruccion_no_se_crea_la_carpeta(tmp_path, monkeypatch):
    """Una reconstrucción que sólo guardó magnitudes no deja serie con fase, y
    el alineador dice que escribió 0: la separación avisará de lo que falta."""
    origen = tmp_path / "numpy" / "magnitude"
    origen.mkdir(parents=True)
    for i, te in enumerate(TES):
        np.save(origen / f"meas_MID{i + 1:05d}_TE{te}us_magnitude.npy",
                np.abs(_eco(i)).astype(np.float32))
    _redirige_carpetas(tmp_path, monkeypatch)
    png_files = [Path(f"meas_MID{i + 1:05d}_TE{TES[i]}us_magnitude.png") for i in range(len(TES))]
    alineador = _AlineadorConTraslacion(len(png_files))

    escritos = svc._alinear_npy_con_transformaciones(
        "2026-05-18", "estudio", "cs", alineador, png_files
    )

    assert escritos == 0
    assert not (tmp_path / "numpy" / "complex_fase_alineadas").exists()
    assert not (tmp_path / "numpy" / "complex_alineadas").exists()
    assert len(list((tmp_path / "numpy" / "magnitude_alineadas").glob("*.npy"))) == len(TES)


def test_un_eco_sin_fase_no_entra_a_la_serie_con_fase(tmp_path, monkeypatch):
    """Si entre los complejos hubiera un fichero que sólo es magnitud, a hmrGC
    no llega —sin fase no hay separación posible—, pero sí se alinea como
    módulo, igual que los demás."""
    _, alineador, png_files, numpy_dir = _montar(tmp_path, monkeypatch, sin_fase=(2,))
    con_fase = numpy_dir / "complex_fase_alineadas"

    escritos = svc._alinear_npy_con_transformaciones(
        "2026-05-18", "estudio", "cs", alineador, png_files
    )

    sin_fase = "meas_MID00003_TE200us_complex.npy"
    assert escritos == len(TES) - 1
    assert sin_fase not in {p.name for p in con_fase.glob("*.npy")}
    assert len(list(con_fase.glob("*.npy"))) == len(TES) - 1
    assert len(list((numpy_dir / "complex_alineadas").glob("*.npy"))) == len(TES)
    assert all(np.load(p).dtype == np.complex64 for p in con_fase.glob("*.npy"))


def test_un_huerfano_de_la_serie_con_fase_se_borra(tmp_path, monkeypatch):
    """Esa carpeta entra ENTERA a hmrGC: un eco que sobrara de una ejecución
    anterior contaría como un punto más del ajuste."""
    _, alineador, png_files, numpy_dir = _montar(tmp_path, monkeypatch)
    con_fase = numpy_dir / "complex_fase_alineadas"
    con_fase.mkdir(parents=True)
    huerfano = con_fase / "meas_MID00099_TE99900us_complex.npy"
    np.save(huerfano, _eco(0))
    vecino = numpy_dir / "complex_alineadas" / "otro_huerfano.npy"
    vecino.parent.mkdir(parents=True)
    np.save(vecino, np.ones((LADO, LADO), np.float32))

    svc._alinear_npy_con_transformaciones("2026-05-18", "estudio", "cs", alineador, png_files)

    assert not huerfano.exists()
    assert len(list(con_fase.glob("*.npy"))) == len(TES)
    # Las otras dos carpetas se dejan como están: no es su contrato.
    assert vecino.exists()


def test_cobertura_parcial_tampoco_deja_la_serie_con_fase(tmp_path, monkeypatch):
    """Menos transformaciones que ecos: nada de la rama compleja queda en pie,
    con fase o sin ella. Una serie corta no se distingue de una legítima."""
    _, alineador, png_files, numpy_dir = _montar(tmp_path, monkeypatch, n_png=4)
    con_fase = numpy_dir / "complex_fase_alineadas"
    con_fase.mkdir(parents=True)
    np.save(con_fase / "meas_MID00001_TE50us_complex.npy", _eco(0))

    with pytest.raises(RuntimeError, match="Cobertura parcial"):
        svc._alinear_npy_con_transformaciones(
            "2026-05-18", "estudio", "cs", alineador, png_files
        )

    assert not con_fase.exists()
    assert not (numpy_dir / "complex_alineadas").exists()


# ── El marcador de `metrics.json` ────────────────────────────────────────────


def _alineada_previa(tmp_path, monkeypatch, **claves) -> Path:
    """Una carpeta `_alineadas` con un PNG y una `metrics.json` con `claves`."""
    carpeta = tmp_path / "png" / "magnitude_alineadas"
    carpeta.mkdir(parents=True)
    cv2.imwrite(str(carpeta / "meas_MID00001_TE50us.png"), np.full((8, 8), 30000, np.uint16))
    datos = {"desplazamiento_promedio": 1.0, "desplazamiento_max": 2.0, "n_imagenes": 1}
    datos.update(claves)
    (carpeta / "metrics.json").write_text(json.dumps(datos), encoding="utf-8")
    monkeypatch.setattr(svc, "get_aligned_folder", lambda *a, **k: carpeta)
    return carpeta


ARGS = ("2026-05-18", "estudio", "cs", "magnitude")


@pytest.mark.parametrize("claves, vale", [
    pytest.param({CLAVE: 16}, True, id="con_la_serie"),
    pytest.param({CLAVE: 0}, True, id="reconstruccion_sin_complejos"),
    pytest.param({CLAVE: None}, False, id="rama_compleja_fallada"),
    pytest.param({CLAVE: "16"}, False, id="no_es_un_entero"),
    pytest.param({}, False, id="anterior_al_marcador"),
])
def test_una_alineacion_cuenta_como_existente_segun_el_marcador(tmp_path, monkeypatch, claves, vale):
    _alineada_previa(tmp_path, monkeypatch, **claves)

    existe, metrics = svc.check_existing_alignment(*ARGS)

    assert existe is vale
    # Las métricas de siempre se devuelven igual, para mostrarlas.
    assert isinstance(metrics, AlignMetrics)
    assert metrics.n_imagenes == 1


def test_sin_metrics_json_no_hay_marcador_que_valga(tmp_path, monkeypatch):
    carpeta = _alineada_previa(tmp_path, monkeypatch)
    (carpeta / "metrics.json").unlink()

    assert svc.check_existing_alignment(*ARGS) == (False, None)


# ── El job de alineación, de punta a punta ───────────────────────────────────


class _ManagerQueAnota:
    """Lo que `run_alignment` le pide al manager de jobs, sin jobs de verdad."""

    def __init__(self):
        self.llamadas = []

    def mark_running(self, job_id):
        self.llamadas.append(("running", job_id))

    def mark_completed(self, job_id, aligned_folder, metrics):
        self.llamadas.append(("completed", job_id, metrics))

    def mark_failed(self, job_id, error):
        self.llamadas.append(("failed", job_id, error))


SHIFTS = [(0, 0), (1, 0), (-1, 1), (2, -1), (0, 2)]
ECO_PNG = "meas_MID{:05d}_TE{}us.png"
ECO_NPY = "meas_MID{:05d}_TE{}us_complex.npy"


def _fantasma(lado: int) -> np.ndarray:
    yy, xx = np.ogrid[:lado, :lado]
    c, r = lado // 2, lado // 4
    img = np.full((lado, lado), 2000.0)
    img[(xx - c) ** 2 + (yy - c) ** 2 <= r ** 2] = 40000.0
    return img


def _corrida(img: np.ndarray, dx: int, dy: int) -> np.ndarray:
    out = np.full_like(img, img.min())
    h, w = img.shape
    out[max(0, dy):min(h, h + dy), max(0, dx):min(w, w + dx)] = (
        img[max(0, -dy):min(h, h - dy), max(0, -dx):min(w, w - dx)]
    )
    return out


def _estudio_en_disco(raiz: Path, n_complejos=None, lado: int = 32) -> Path:
    """`2026-05-18/estudio/cs` con 5 PNG de magnitud corridos y, si se pide,
    `n_complejos` complejos crudos con los mismos desplazamientos, como los
    deja la reconstrucción. La fase da una vuelta por FOV."""
    raiz_alg = raiz / "2026-05-18" / "estudio" / "cs"
    fantasma = _fantasma(lado)
    yy, xx = np.mgrid[:lado, :lado].astype(np.float64)

    png_dir = raiz_alg / "png" / "magnitude"
    png_dir.mkdir(parents=True)
    for i, (dx, dy) in enumerate(SHIFTS):
        cv2.imwrite(str(png_dir / ECO_PNG.format(i + 21, 50 * (i + 1))),
                    _corrida(fantasma, dx, dy).astype(np.uint16))
    if n_complejos is None:
        return raiz_alg

    cplx_dir = raiz_alg / "numpy" / "complex"
    cplx_dir.mkdir(parents=True)
    for i in range(n_complejos):
        dx, dy = SHIFTS[i] if i < len(SHIFTS) else SHIFTS[-1]
        z = _corrida(fantasma, dx, dy) * (1 + 0.02 * i) * np.exp(1j * (0.2 + 0.4 * i + 2 * np.pi * xx / lado))
        np.save(cplx_dir / ECO_NPY.format(i + 21, 50 * (i + 1)), z.astype(np.complex64))
    return raiz_alg


def _alinear(tmp_path, monkeypatch, manager) -> Path:
    """Corre `run_alignment` sobre un RESULTS_DIR propio y devuelve
    `…/estudio/cs`. El redireccionamiento sigue vigente para el test."""
    monkeypatch.setattr(svc, "RESULTS_DIR", str(tmp_path))
    svc.run_alignment("align_prueba", *ARGS, manager=manager)
    assert manager.llamadas[-1][0] == "completed", (
        f"la alineación falló: {manager.llamadas[-1]}"
    )
    return tmp_path / "2026-05-18" / "estudio" / "cs"


def _metrics_json(raiz_alg: Path) -> dict:
    return json.loads(
        (raiz_alg / "png" / "magnitude_alineadas" / "metrics.json").read_text(encoding="utf-8")
    )


def test_el_job_deja_la_serie_con_fase_y_lo_deja_por_escrito(tmp_path, monkeypatch):
    manager = _ManagerQueAnota()
    _estudio_en_disco(tmp_path, n_complejos=5)

    raiz_alg = _alinear(tmp_path, monkeypatch, manager)
    con_fase = raiz_alg / "numpy" / "complex_fase_alineadas"

    assert [c[0] for c in manager.llamadas] == ["running", "completed"]
    assert len(list(con_fase.glob("*.npy"))) == 5
    assert all(np.load(p).dtype == np.complex64 for p in con_fase.glob("*.npy"))

    # El marcador va en metrics.json, al lado de las métricas de siempre…
    assert set(_metrics_json(raiz_alg)) == {
        "desplazamiento_promedio", "desplazamiento_max", "n_imagenes", CLAVE,
    }
    assert _metrics_json(raiz_alg)[CLAVE] == 5
    audit=json.loads((raiz_alg/"png"/"magnitude_alineadas"/"registro.json").read_text())
    assert len(audit["orden_png"])==len(audit["matrices"])==5
    assert audit["backend"] in {"cpu","cuda","opencv"}
    # …y NO en `AlignMetrics`, que sigue siendo la copia literal de tricomponent.
    metrics = manager.llamadas[-1][2]
    assert isinstance(metrics, AlignMetrics)
    assert CLAVE not in metrics.model_dump()
    assert set(metrics.model_dump()) == {
        "desplazamiento_promedio", "desplazamiento_max", "n_imagenes",
    }

    assert svc.check_existing_alignment(*ARGS) == (True, metrics)


def test_los_complejos_reciben_la_misma_correccion_que_los_png(tmp_path, monkeypatch):
    """PNG y complejo de un mismo eco alineados con matrices distintas sería el
    fallo silencioso: los dos se verían bien, cada uno por su lado."""
    manager = _ManagerQueAnota()
    _estudio_en_disco(tmp_path, n_complejos=5)

    raiz_alg = _alinear(tmp_path, monkeypatch, manager)

    alineadas = raiz_alg / "png" / "magnitude_alineadas"
    for i in range(len(SHIFTS)):
        te = 50 * (i + 1)
        png = cv2.imread(str(alineadas / ECO_PNG.format(i + 21, te)), cv2.IMREAD_UNCHANGED).astype(np.float64)
        cplx = np.abs(np.load(
            raiz_alg / "numpy" / "complex_fase_alineadas" / ECO_NPY.format(i + 21, te)
        )).astype(np.float64)
        assert np.corrcoef(png.ravel(), cplx.ravel())[0, 1] > 0.999, (
            f"eco {i}: PNG y complejo no recibieron la misma corrección"
        )
    # Y sin la fase no son lo mismo: la parte imaginaria no es cero.
    assert np.abs(np.load(
        raiz_alg / "numpy" / "complex_fase_alineadas" / ECO_NPY.format(21, 50)
    ).imag).max() > 0.3 * 40000.0


def test_una_reconstruccion_sin_complejos_queda_alineada_del_todo(tmp_path, monkeypatch):
    manager = _ManagerQueAnota()
    _estudio_en_disco(tmp_path)

    raiz_alg = _alinear(tmp_path, monkeypatch, manager)

    assert not (raiz_alg / "numpy").exists()
    assert _metrics_json(raiz_alg)[CLAVE] == 0
    assert svc.check_existing_alignment(*ARGS)[0] is True


def test_si_la_rama_compleja_falla_el_png_se_alinea_igual_y_se_repetira(tmp_path, monkeypatch):
    """Un complejo más que PNG (el caso de 203802): la rama compleja se
    descarta entera. El job NO falla —el frontend depende de los PNG— pero
    queda dicho que falta la serie, así que la próxima alineación la repite."""
    manager = _ManagerQueAnota()
    _estudio_en_disco(tmp_path, n_complejos=6)

    raiz_alg = _alinear(tmp_path, monkeypatch, manager)

    assert [c[0] for c in manager.llamadas] == ["running", "completed"]
    assert len(list((raiz_alg / "png" / "magnitude_alineadas").glob("*.png"))) == 5
    assert not (raiz_alg / "numpy" / "complex_fase_alineadas").exists()
    assert not (raiz_alg / "numpy" / "complex_alineadas").exists()
    assert CLAVE not in _metrics_json(raiz_alg)
    existe, metrics = svc.check_existing_alignment(*ARGS)
    assert existe is False and isinstance(metrics, AlignMetrics)

def test_repara_un_eco_ausente_y_reutiliza_bajo_concurrencia(tmp_path,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    manager=_ManagerQueAnota()
    _estudio_en_disco(tmp_path,n_complejos=5)
    root=_alinear(tmp_path,monkeypatch,manager)
    missing=next((root/"numpy/complex_fase_alineadas").glob("*.npy"))
    missing.unlink()
    assert not svc.check_existing_alignment(*ARGS)[0]
    calls=[]
    compute=svc._compute_alignment
    def counted(*args):
        calls.append(1)
        return compute(*args)
    monkeypatch.setattr(svc,"_compute_alignment",counted)
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda job:svc.run_alignment(job,*ARGS,manager),["a","b"]))
    assert calls==[1] and missing.exists()
    assert svc.check_existing_alignment(*ARGS)[0]
    svc.run_alignment("again",*ARGS,manager)
    assert calls==[1]
