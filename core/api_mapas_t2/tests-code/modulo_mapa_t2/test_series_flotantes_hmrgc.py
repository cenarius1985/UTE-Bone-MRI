"""
Series separadas de hmrGC en punto flotante, con sus TE y su procedencia — y
cada T2* hasta el R2* de origen.

LO QUE AQUÍ SE PROTEGE
----------------------
La Etapa 6 (hmrGC) reconstruye las series water-only / fat-only con **un solo
R2* por píxel, el mismo para el agua y la grasa**. Hasta ahora sólo quedaban
como PNG 16-bit —cuantizado y reescalado con un rango distinto por serie— y sin
TE ni procedencia registrados, así que un mapa T2* de 499,70 ms no tenía camino
de vuelta a su causa. Ahora:

  · queda por escrito QUÉ entra a hmrGC: la magnitud del PNG alineado con fase
    0. La serie compleja de la reconstrucción existe en disco y no se lee;
  · la rejilla de R2* con la que trabaja hmrGC viaja con el resultado: R2* sólo
    toma múltiplos del paso (2 s⁻¹ por defecto), así que el T2* de origen está
    cuantizado y ninguno pasa de 1/paso (500 ms);
  · cada eco se guarda además como `.npy` float32 (la amplitud exacta del
    modelo) y `series.json` registra TE, archivo de cada eco y procedencia;
  · la Etapa 7 prefiere el `.npy`, rechaza una serie cuyo TE no coincida con su
    descriptor, y deja en la metadata que la serie nace de un R2* compartido;
  · con el protocolo repetido (dos adquisiciones por TE) a hmrGC entran las
    dos, y la serie separada trae un eco por TE, con su descriptor a la par;
  · cada T2* ajustado se compara con `1/R2*` de origen: sobre agua coinciden
    (el ajuste mono re-deriva el R2* que hmrGC ya estimó), sobre grasa no.

hmrGC no hace falta: se reemplaza sólo en `_run_hmrgc`, su punto de entrada.
Todo lo demás —lectura de los PNG alineados, máscara, series por eco,
`series.json`, metadata, ajuste T2*— es el código real. Los TEs son los 16 del
piloto `221657_TIBIA-20000921234058`.
"""

import io
import json
import re
import shutil
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from openpyxl import load_workbook
from PIL import Image


CORE = Path(__file__).resolve().parents[2]
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))


# ── Constantes de los fixtures ───────────────────────────────────────────────

# Los 16 TEs del piloto real (rejilla del protocolo).
TE_PILOTO_US = [30, 50, 100, 200, 500, 600, 800, 1000,
                2500, 4000, 8000, 10000, 12200, 16000, 20000, 25000]

TE_6 = [50, 100, 200, 500, 1000, 2000]

# Reconstrucción de prueba con los 16 ecos (imagen 16×16).
PACIENTE = {
    "date": "2026-05-18",
    "folder": "170000_Paciente-1616",
    "algorithm": "cs",
    "image_type": "magnitude",
}
ID_SUJETO_1616 = "1616"

SEG_EXT = [(2, 2), (14, 2), (14, 14), (2, 14)]
SEG_INT = [(7, 7), (9, 7), (9, 9), (7, 9)]

# Píxeles con R2* señalado dentro del anillo cortical.
PX_TECHO = (3, 3)        # R2* = 2 s⁻¹ → primer nodo de la rejilla → 500 ms
PX_LARGO = (12, 12)      # R2* = 6 s⁻¹ → 166,7 ms


class _MultiEchoFalso:
    """Los atributos que `MultiEcho` deja tras `perform()`, con los valores por
    defecto de la librería: R2* de 0 a 500 s⁻¹, paso 2 s⁻¹."""

    range_r2s = [0.0, 500.0]
    sampling_stepsize_r2s = 2.0
    range_fm_ppm = [-2.5, 2.5]
    sampling_stepsize_fm = 2.0


# ── Los servicios, importados DESPUÉS del parcheo de rutas ───────────────────
#
# Los servicios copian `RESULTS_DIR` y `MAPAS_T2_DIR` al importarse, y el
# fixture de la sesión (`patch_dirs`, en conftest) los apunta a carpetas
# temporales. Un import a nivel de módulo correría antes que ese fixture y
# dejaría a estos tests —y a toda la suite que corre en la misma sesión—
# mirando las rutas de producción.


@pytest.fixture(scope="module", autouse=True)
def _modulos(client):
    global wfs, T2PixelError, WFAlignedNotFoundError, WFError
    global AVISO_SERIE_SEPARADA, FORMULA_SERIE_SEPARADA, NOTA_R2_COMPARTIDO
    global ORIGEN_SERIE_SINTETICA, SERIES_DESCRIPTOR
    global describir_fuente, escribir_descriptor_serie, leer_descriptor_serie
    global modelo_de_serie_separada
    global excel_analisis, excel_general
    global ALTO_IN, ANCHO_IN, reporte_de_analisis
    global _cargar_serie_separada, _trazabilidad_r2_origen

    from app.services import wf_separation_service as wfs
    from app.services.export_service import excel_analisis, excel_general
    from app.services.fuente_datos import (
        AVISO_SERIE_SEPARADA, FORMULA_SERIE_SEPARADA, NOTA_R2_COMPARTIDO,
        ORIGEN_SERIE_SINTETICA, SERIES_DESCRIPTOR,
        describir_fuente, escribir_descriptor_serie, leer_descriptor_serie,
        modelo_de_serie_separada,
    )
    from app.services.reporte_service import ALTO_IN, ANCHO_IN, reporte_de_analisis
    from app.services.t2_pixel_service import (
        T2PixelError, _cargar_serie_separada, _trazabilidad_r2_origen,
    )
    from app.services.wf_separation_service import WFAlignedNotFoundError, WFError


# ── Helpers ──────────────────────────────────────────────────────────────────


def _esperar_job(client, url, timeout_s=120.0):
    deadline = time.time() + timeout_s
    last = None
    while time.time() < deadline:
        r = client.get(url)
        assert r.status_code == 200, r.text
        last = r.json()
        estado = last.get("overall_status") or last.get("status")
        if estado in ("COMPLETED", "FAILED", "PARTIAL"):
            return last
        time.sleep(0.1)
    pytest.fail(f"{url} no terminó en {timeout_s} s. Último: {last}")


def _paginas_pdf(data: bytes):
    """(nº de páginas, [ancho, alto] de cada una en puntos) leyendo el PDF sin
    más librerías: matplotlib escribe las cajas de página en claro."""
    paginas = len(re.findall(rb"/Type\s*/Page\b", data))
    cajas = [
        (float(w), float(h))
        for w, h in re.findall(
            rb"/MediaBox\s*\[\s*0\s+0\s+([\d.]+)\s+([\d.]+)\s*\]", data
        )
    ]
    return paginas, cajas


def _leer_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


# ══ 1. Qué entra a hmrGC ══════════════════════════════════════════════════════


def _png_alineados(raiz: Path, tes, lado: int = 8) -> Path:
    """`png/magnitude_alineadas/` de una reconstrucción: un valor por eco.
    Existe para probar que hmrGC NO la lee."""
    d = raiz / "2026-05-18" / "180000_Paciente-808" / "cs" / "png" / "magnitude_alineadas"
    d.mkdir(parents=True)
    for i, te in enumerate(tes):
        arr = np.full((lado, lado), 999 + i, dtype=np.uint16)
        Image.fromarray(arr).save(d / f"meas_TE{te}us.png")
    return d


def _eco_complejo(i: int, lado: int = 8) -> np.ndarray:
    """Un eco complejo de prueba: amplitud que crece con el índice y fase 0.7·i."""
    z = (30000 + i * 1000) * np.exp(1j * 0.7 * i) * np.ones((lado, lado))
    z[0, 0] = (12345 + i) * np.exp(1j * 0.7 * i)
    return z


def _complejos_alineados(raiz: Path, tes, lado: int = 8, mid: bool = False) -> Path:
    """`numpy/complex_fase_alineadas/` de una reconstrucción: los ecos complejos
    de la reconstrucción, con su fase. Es la entrada de hmrGC."""
    d = (
        raiz / "2026-05-18" / "180000_Paciente-808" / "cs" / "numpy"
        / "complex_fase_alineadas"
    )
    d.mkdir(parents=True)
    for i, te in enumerate(tes):
        nombre = f"meas_MID{i + 1:05d}_TE{te}us_complex.npy" if mid else f"meas_TE{te}us_complex.npy"
        np.save(d / nombre, _eco_complejo(i, lado))
    return d


_ARGS_808 = ("2026-05-18", "180000_Paciente-808", "cs", "magnitude")


def test_a_hmrgc_entran_los_ecos_complejos_con_su_fase(tmp_path, monkeypatch):
    _complejos_alineados(tmp_path, TE_6)
    monkeypatch.setattr(wfs, "RESULTS_DIR", str(tmp_path))

    S, TE_s, anatomy, entrada = wfs._load_signal_stack(*_ARGS_808)

    assert S.dtype == np.complex64
    assert S.shape == (6, 8, 8)
    esperado = np.stack([_eco_complejo(i) for i in range(6)]).astype(np.complex64)
    assert np.array_equal(S, esperado)                        # módulo Y fase, sin tocar
    assert np.all(S[1:].imag != 0.0)                      # el primer eco tiene fase 0

    # La anatomía es para VER: el módulo del primer eco, con el máximo en 50000.
    assert anatomy.dtype == np.uint16
    assert int(anatomy.max()) == 50000
    assert abs(int(anatomy[0, 0]) - 50000 * 12345 / 30000) <= 1
    assert np.allclose(TE_s, np.array(TE_6) * 1e-6, rtol=1e-12, atol=0)

    # Y la procedencia viaja con la señal.
    assert entrada["tipo"] == "complejo"
    assert entrada["formato"] == "npy"
    assert entrada["dtype"] == "complex64"
    assert entrada["n_archivos"] == 6
    assert entrada["archivos"] == [f"meas_TE{te}us_complex.npy" for te in TE_6]
    assert 0.0 < entrada["parte_imaginaria"] < 1.0           # hay energía imaginaria
    assert entrada["fase_preservada"] is True
    assert entrada["decaimiento_intacto"] is True            # crudo, sin echo_scale_factor
    assert entrada["carpeta"].endswith("complex_fase_alineadas")
    assert "PNG" in entrada["nota"]


def test_los_png_alineados_no_entran_a_hmrgc(tmp_path, monkeypatch):
    """Con los PNG alineados y SIN la serie compleja, la separación no corre: no
    hay recorrido de respaldo por PNG. Y con las dos carpetas, gana el complejo."""
    _png_alineados(tmp_path, TE_6)
    monkeypatch.setattr(wfs, "RESULTS_DIR", str(tmp_path))

    with pytest.raises(WFAlignedNotFoundError) as exc:
        wfs._load_signal_stack(*_ARGS_808)
    assert "compleja" in str(exc.value)
    assert "align" in str(exc.value)
    assert "complex_fase_alineadas" in str(exc.value)

    _complejos_alineados(tmp_path, TE_6)
    S, _, _, entrada = wfs._load_signal_stack(*_ARGS_808)
    assert np.all(np.abs(S) > 1000.0)                        # no son los 999… del PNG
    assert entrada["carpeta"].endswith("complex_fase_alineadas")


def test_sin_carpeta_alineada_el_error_dice_el_prerequisito(tmp_path, monkeypatch):
    monkeypatch.setattr(wfs, "RESULTS_DIR", str(tmp_path))
    with pytest.raises(WFAlignedNotFoundError, match="align"):
        wfs._load_signal_stack(*_ARGS_808)


def test_con_menos_de_4_ecos_hmrgc_no_alcanza(tmp_path, monkeypatch):
    _complejos_alineados(tmp_path, [50, 100, 200])
    monkeypatch.setattr(wfs, "RESULTS_DIR", str(tmp_path))
    with pytest.raises(WFError, match="4 TEs"):
        wfs._load_signal_stack(*_ARGS_808)


def test_una_serie_sin_fase_se_rechaza_y_no_pasa_por_alto(tmp_path, monkeypatch):
    """Si en la carpeta de complejos hubiera sólo magnitudes, no hay separación
    posible y se dice; no se sigue con fase 0 como si nada."""
    d = _complejos_alineados(tmp_path, TE_6)
    np.save(d / "meas_TE2000us_complex.npy", np.full((8, 8), 35000.0, dtype=np.float32))
    monkeypatch.setattr(wfs, "RESULTS_DIR", str(tmp_path))
    with pytest.raises(WFError, match="no es complejo"):
        wfs._load_signal_stack(*_ARGS_808)


def test_ecos_de_distinto_tamano_o_con_nan_se_rechazan(tmp_path, monkeypatch):
    monkeypatch.setattr(wfs, "RESULTS_DIR", str(tmp_path))

    d = _complejos_alineados(tmp_path, TE_6)
    np.save(d / "meas_TE2000us_complex.npy", _eco_complejo(5, lado=6))
    with pytest.raises(WFError, match="no se pueden apilar"):
        wfs._load_signal_stack(*_ARGS_808)

    z = _eco_complejo(5)
    z[3, 3] = np.nan + 0j
    np.save(d / "meas_TE2000us_complex.npy", z)
    with pytest.raises(WFError, match="NaN"):
        wfs._load_signal_stack(*_ARGS_808)


def test_un_eco_que_no_es_una_imagen_2d_se_rechaza(tmp_path, monkeypatch):
    """hmrGC ajusta por píxel: un archivo que no es una imagen 2D no sirve, y
    se dice aquí. Si pasara, el job moriría después con un error sin nombre
    del archivo —es lo que hacía un phantom de prueba que guardaba un escalar
    por eco, todos de la misma forma, así que el control de forma no lo veía."""
    monkeypatch.setattr(wfs, "RESULTS_DIR", str(tmp_path))

    d = _complejos_alineados(tmp_path, TE_6)
    for i, te in enumerate(TE_6):
        np.save(d / f"meas_TE{te}us_complex.npy", np.complex64(30000 + 1000 * i))
    with pytest.raises(WFError, match="meas_TE50us_complex.npy tiene 0 dimensiones"):
        wfs._load_signal_stack(*_ARGS_808)

    # Un volumen 3D por eco, aunque sea complejo: tampoco es una imagen.
    for i, te in enumerate(TE_6):
        np.save(d / f"meas_TE{te}us_complex.npy", np.full((4, 8, 8), 30000 + 1000 * i, dtype=np.complex64))
    with pytest.raises(WFError, match="tiene 3 dimensiones"):
        wfs._load_signal_stack(*_ARGS_808)


def test_los_ecos_se_ordenan_por_te_y_un_te_repetido_es_otro_punto(tmp_path, monkeypatch):
    """Orden numérico por TE —no alfabético: TE9 antes que TE10— y, con el
    protocolo repetido, las dos adquisiciones del mismo TE en orden de MID."""
    d = (
        tmp_path / "2026-05-18" / "180000_Paciente-808" / "cs" / "numpy"
        / "complex_fase_alineadas"
    )
    d.mkdir(parents=True)
    adquisiciones = [(11, 9), (12, 10), (13, 50), (14, 9), (15, 100), (16, 10)]
    for i, (mid, te) in enumerate(adquisiciones):
        z = np.full((8, 8), 1000 + i, dtype=np.complex64)
        np.save(d / f"meas_MID{mid:05d}_TE{te}us_complex.npy", z)

    monkeypatch.setattr(wfs, "RESULTS_DIR", str(tmp_path))
    S, TE_s, _, entrada = wfs._load_signal_stack(*_ARGS_808)

    assert np.round(TE_s * 1e6).astype(int).tolist() == [9, 9, 10, 10, 50, 100]
    # `1000 + i` con i el orden de adquisición: el primer 9 µs es el MID 11.
    assert S.real[:, 0, 0].astype(int).tolist() == [1000, 1003, 1001, 1005, 1002, 1004]
    assert entrada["n_archivos"] == 6


# ══ 2. La rejilla de R2* de hmrGC ════════════════════════════════════════════


def _mapa_r2s():
    """(R2s, máscara): tres píxeles en máscara y uno fuera."""
    mask = np.zeros((4, 4), dtype=bool)
    mask[0, :3] = True
    R2s = np.zeros((4, 4), dtype=np.float32)
    R2s[0, 0], R2s[0, 1], R2s[0, 2] = 2.0, 50.0, 126.0
    R2s[3, 3] = 999.0
    return R2s, mask


def test_rejilla_r2s_de_hmrgc():
    R2s, mask = _mapa_r2s()
    rejilla = wfs._rejilla_hmrgc(_MultiEchoFalso(), R2s, mask)
    assert rejilla["r2s_rango_s_inv"] == [0.0, 500.0]
    assert rejilla["r2s_paso_s_inv"] == 2.0
    # El T2* equivalente más largo que la rejilla representa es 1/paso, y el
    # más corto 1/rango máximo.
    assert rejilla["t2_max_representable_ms"] == 500.0
    assert rejilla["t2_min_representable_ms"] == 2.0
    assert rejilla["n_nodos_r2s"] == 251
    # Sólo los píxeles dentro de la máscara.
    assert rejilla["r2s_valores_presentes_s_inv"] == [2.0, 50.0, 126.0]
    assert rejilla["n_valores_distintos"] == 3
    assert rejilla["distancia_max_a_nodo"] == 0.0      # todos son nodos exactos


def test_rejilla_mide_cuando_un_r2s_no_es_nodo():
    R2s, mask = _mapa_r2s()
    R2s[0, 2] = 51.0                                   # a medio paso de un nodo
    rejilla = wfs._rejilla_hmrgc(_MultiEchoFalso(), R2s, mask)
    assert rejilla["distancia_max_a_nodo"] == pytest.approx(0.5)


def test_rejilla_sin_los_atributos_de_la_libreria_no_rompe():
    """Si una versión cambia el nombre de un atributo falta el dato, no la
    separación."""
    R2s, mask = _mapa_r2s()

    class _SinAtributos:
        pass

    rejilla = wfs._rejilla_hmrgc(_SinAtributos(), R2s, mask)
    assert rejilla["r2s_rango_s_inv"] is None
    assert rejilla["r2s_paso_s_inv"] is None
    assert "t2_max_representable_ms" not in rejilla
    assert rejilla["distancia_max_a_nodo"] is None
    assert rejilla["n_valores_distintos"] == 3          # esto se mide, no se lee

    nulos = SimpleNamespace(range_r2s=None, sampling_stepsize_r2s=None)
    assert wfs._rejilla_hmrgc(nulos, R2s, mask)["r2s_paso_s_inv"] is None


# ══ 3. series.json y describir_fuente ════════════════════════════════════════


_ENTRADA = {
    "tipo": "magnitud", "formato": "png", "n_archivos": 6,
    "parte_imaginaria": 0.0, "fase_preservada": False,
    "serie_compleja_disponible": True, "decaimiento_intacto": False,
}


def _serie_en_disco(
    series_dir: Path, serie: str = "water", tes=TE_6, amplitud=None,
    wf_id: str = "wf_20260518_120000_abc123", descriptor: bool = True,
    tes_descriptor=None, modelo=None,
):
    """Una serie separada como la deja la Etapa 6: `.npy` float32 por eco y, si
    `descriptor`, su `series.json`. `amplitud(te, i)` da el valor de cada eco."""
    series_dir.mkdir(parents=True, exist_ok=True)
    amplitud = amplitud or (lambda te, i: 1000.0 * (i + 1))
    prefijo = f"{serie}_only"
    ecos = []
    for i, te in enumerate(tes):
        npy = f"{prefijo}_TE{te:05d}us.npy"
        np.save(series_dir / npy, np.full((4, 4), amplitud(te, i), dtype=np.float32))
        ecos.append({"i": i, "te_us": te, "te_s": te * 1e-6, "npy": npy,
                     "png": f"{prefijo}_TE{te:05d}us.png"})
    if descriptor:
        escribir_descriptor_serie(
            series_dir, serie=serie, ecos=ecos, entrada_hmrgc=_ENTRADA,
            modelo=modelo or modelo_de_serie_separada(
                wfs._rejilla_hmrgc(_MultiEchoFalso(), *_mapa_r2s())
            ),
            wf_id=wf_id, rango_png=[0.0, 6000.0],
        )
    return ecos


def test_series_json_guarda_te_archivo_de_cada_eco_y_procedencia(tmp_path):
    d = tmp_path / "wf_x" / "only_water"
    ecos = _serie_en_disco(d)

    descriptor = leer_descriptor_serie(d)
    assert descriptor == _leer_json(d / SERIES_DESCRIPTOR)
    assert descriptor["serie"] == "water"
    assert descriptor["componente"] == "water"
    assert descriptor["wf_id"] == "wf_20260518_120000_abc123"
    assert descriptor["dtype"] == "float32"
    assert descriptor["te_us"] == TE_6
    assert [e["npy"] for e in descriptor["ecos"]] == [e["npy"] for e in ecos]
    assert all((d / e["npy"]).is_file() for e in ecos)
    # El R2* compartido, dicho con todas las letras.
    assert descriptor["r2_compartido"] is True
    assert descriptor["origen"] == ORIGEN_SERIE_SINTETICA
    assert descriptor["nota"] == NOTA_R2_COMPARTIDO
    assert descriptor["formula"] == FORMULA_SERIE_SEPARADA
    # Qué entró a hmrGC y con qué rejilla trabajó.
    assert descriptor["entrada_hmrgc"] == _ENTRADA
    assert descriptor["modelo"]["r2_compartido"] is True
    assert descriptor["modelo"]["rejilla_r2s_hmrgc"]["r2s_paso_s_inv"] == 2.0
    assert descriptor["rango_png"] == [0.0, 6000.0]
    # Sin la copia compleja (separaciones sin ella) no se nombra.
    assert "dtype_complejo" not in descriptor
    assert "npy_complejo" not in descriptor["ecos"][0]


def test_series_json_nombra_la_copia_compleja_cuando_existe(tmp_path):
    d = tmp_path / "wf_x" / "only_water"
    d.mkdir(parents=True)
    ecos = [{
        "i": 0, "te_us": 50, "te_s": 50e-6, "npy": "water_only_TE00050us.npy",
        "png": "water_only_TE00050us.png",
        "npy_complejo": "complejo/water_only_TE00050us.npy",
    }]
    escribir_descriptor_serie(
        d, serie="water", ecos=ecos, entrada_hmrgc=_ENTRADA,
        modelo=modelo_de_serie_separada(), wf_id="wf_x", rango_png=[0.0, 1.0],
        con_copia_compleja=True,
    )

    descriptor = leer_descriptor_serie(d)

    assert descriptor["dtype_complejo"] == "complex64"
    assert descriptor["carpeta_complejo"] == "complejo/"
    assert descriptor["ecos"][0]["npy_complejo"] == "complejo/water_only_TE00050us.npy"
    assert descriptor["dtype"] == "float32"          # la raíz sigue siendo la magnitud


def test_la_copia_compleja_hereda_la_procedencia_de_su_serie(tmp_path):
    d = tmp_path / "wf_x" / "only_water"
    _serie_en_disco(d)

    fuente = describir_fuente(d / "complejo")

    assert fuente["formato"] == "npy"
    assert fuente["origen"] == ORIGEN_SERIE_SINTETICA
    assert fuente["carpeta"] == "only_water/complejo"
    assert fuente["r2_compartido"] is True
    assert fuente["decaimiento_intacto"] is False       # lo mismo que entró: aquí, PNG


def test_series_json_de_grasa_nombra_su_componente(tmp_path):
    d = tmp_path / "wf_x" / "only_fat"
    _serie_en_disco(d, serie="fat")
    descriptor = leer_descriptor_serie(d)
    assert descriptor["componente"] == "fat"
    assert descriptor["ecos"][0]["npy"].startswith("fat_only_")


@pytest.mark.parametrize("contenido", [None, "{no es json", "[1, 2, 3]", '"texto"'])
def test_series_json_ilegible_o_ausente_es_none(tmp_path, contenido):
    """El descriptor es una garantía añadida, nunca un requisito para leer los
    ecos: una separación anterior no lo trae."""
    d = tmp_path / "only_water"
    d.mkdir()
    if contenido is not None:
        (d / SERIES_DESCRIPTOR).write_text(contenido, encoding="utf-8")
    assert leer_descriptor_serie(d) is None


def test_describir_fuente_de_una_serie_separada_flotante(tmp_path):
    d = tmp_path / "only_water"
    _serie_en_disco(d)

    fuente = describir_fuente(d)

    assert fuente["formato"] == "npy"
    assert fuente["alineadas"] is True
    assert fuente["carpeta"] == "only_water"
    assert fuente["origen"] == ORIGEN_SERIE_SINTETICA
    assert fuente["r2_compartido"] is True
    assert fuente["descriptor"] is True
    # Se hereda de lo que entró a hmrGC (el PNG lleva echo_scale_factor).
    assert fuente["decaimiento_intacto"] is False
    assert fuente["aviso"] == AVISO_SERIE_SEPARADA
    assert "R2* compartido" in fuente["aviso"]


def test_describir_fuente_de_una_separacion_anterior_solo_png(tmp_path):
    d = tmp_path / "only_fat"
    _serie_en_disco(d, serie="fat", descriptor=False)
    for p in d.glob("*.npy"):
        p.unlink()
    Image.fromarray(np.full((4, 4), 500, dtype=np.uint16)).save(d / "fat_only_TE00050us.png")

    fuente = describir_fuente(d)

    assert fuente["formato"] == "png"
    assert fuente["descriptor"] is False
    # Sin descriptor se asume lo mismo: la Etapa 6 siempre leyó ese PNG.
    assert fuente["r2_compartido"] is True
    assert fuente["decaimiento_intacto"] is False
    assert "anterior al formato flotante" in fuente["aviso"]


@pytest.mark.parametrize("carpeta, formato, intacto", [
    ("magnitude_alineadas", "png", False),
    ("magnitude", "png", False),
    ("numpy/complex_alineadas", "npy", True),
    ("numpy/complex_fase_alineadas", "npy", True),
    ("numpy/complex", "npy", True),
])
def test_describir_fuente_de_ecos_medidos_no_cambia(tmp_path, carpeta, formato, intacto):
    """Lo que ya estaba: los ecos medidos se describen por su carpeta."""
    fuente = describir_fuente(tmp_path / "160000_Paciente-999" / "cs" / "png" / carpeta)
    assert fuente["formato"] == formato
    assert fuente["decaimiento_intacto"] is intacto
    assert "origen" not in fuente            # sólo las series separadas nacen de un modelo
    assert "r2_compartido" not in fuente
    if formato == "png":
        assert "echo_scale_factor" in fuente["aviso"]
    else:
        assert fuente["aviso"] is None


# ══ 4. Leer la serie para ajustarla ══════════════════════════════════════════


def test_el_ajuste_prefiere_el_npy_flotante_al_png(tmp_path):
    d = tmp_path / "only_water"
    _serie_en_disco(d)
    # El PNG de cada eco dice otra cosa: no es lo que se debe leer.
    for te in TE_6:
        Image.fromarray(np.full((4, 4), 555, dtype=np.uint16)).save(d / f"water_only_TE{te:05d}us.png")

    cargada = _cargar_serie_separada(d, "water")

    assert cargada["signal"].shape == (4, 4, 6)
    assert cargada["signal"].dtype == np.float64
    assert cargada["te_us"].tolist() == [float(t) for t in TE_6]
    assert np.all(cargada["signal"][..., 0] == 1000.0)
    assert np.all(cargada["signal"][..., 5] == 6000.0)
    assert not np.any(cargada["signal"] == 555.0)

    lectura = cargada["lectura"]
    assert lectura["formato"] == "npy"
    assert lectura["dtype"] == "float32"
    assert lectura["factor_escala"] == 1.0          # ya viene en cuentas
    assert lectura["n_archivos"] == 6
    assert lectura["series_json"] == {
        "wf_id": "wf_20260518_120000_abc123",
        "origen": ORIGEN_SERIE_SINTETICA,
        "r2_compartido": True,
        "unidades": lectura["series_json"]["unidades"],
    }


def test_el_npy_en_unidades_fisicas_se_escala_con_un_solo_factor(tmp_path):
    """Un factor para TODA la serie: las razones entre ecos —de donde sale T2—
    quedan intactas."""
    d = tmp_path / "only_water"
    tes = [50, 100, 200, 500, 1000, 2000]
    _serie_en_disco(d, tes=tes, amplitud=lambda te, i: 1e-3 * np.exp(-te / 800.0))

    cargada = _cargar_serie_separada(d, "water")

    factor = 50_000.0 / (1e-3 * np.exp(-50 / 800.0))
    assert cargada["lectura"]["factor_escala"] == pytest.approx(factor)
    razones = cargada["signal"][0, 0, :] / cargada["signal"][0, 0, 0]
    assert np.allclose(razones, np.exp(-(np.array(tes) - tes[0]) / 800.0), rtol=1e-5)


def test_una_separacion_anterior_se_lee_de_sus_png(tmp_path):
    d = tmp_path / "only_fat"
    d.mkdir()
    for i, te in enumerate(TE_6):
        Image.fromarray(np.full((4, 4), 1000 * (i + 1), dtype=np.uint16)).save(
            d / f"fat_only_TE{te:05d}us.png"
        )

    cargada = _cargar_serie_separada(d, "fat")

    assert cargada["lectura"]["formato"] == "png"
    assert cargada["lectura"]["dtype"] is None
    assert cargada["lectura"]["series_json"] is None
    assert np.all(cargada["signal"][..., 2] == 3000.0)


def test_los_te_del_descriptor_tienen_que_coincidir_con_los_archivos(tmp_path):
    """Un descriptor que dijera una cosa y los archivos otra sería peor que no
    tener descriptor."""
    d = tmp_path / "only_water"
    _serie_en_disco(d)
    descriptor = _leer_json(d / SERIES_DESCRIPTOR)
    descriptor["te_us"] = [30 if t == 50 else t for t in descriptor["te_us"]]
    (d / SERIES_DESCRIPTOR).write_text(json.dumps(descriptor), encoding="utf-8")

    with pytest.raises(T2PixelError, match="no coinciden"):
        _cargar_serie_separada(d, "water")


def test_un_descriptor_con_otro_numero_de_ecos_se_rechaza(tmp_path):
    d = tmp_path / "only_water"
    _serie_en_disco(d)
    descriptor = _leer_json(d / SERIES_DESCRIPTOR)
    descriptor["te_us"] = descriptor["te_us"][:5]
    (d / SERIES_DESCRIPTOR).write_text(json.dumps(descriptor), encoding="utf-8")

    with pytest.raises(T2PixelError, match="desincronizados"):
        _cargar_serie_separada(d, "water")


def test_serie_separada_ausente_o_vacia_error_claro(tmp_path):
    with pytest.raises(T2PixelError, match="wf-separation"):
        _cargar_serie_separada(tmp_path / "only_water", "water")
    (tmp_path / "only_fat").mkdir()
    with pytest.raises(T2PixelError, match="sin .npy ni .png"):
        _cargar_serie_separada(tmp_path / "only_fat", "fat")


# ══ 5. Trazabilidad al R2* de origen ═════════════════════════════════════════




def _wf_de_prueba(build_job_path_fn, wf_id: str = "wf_20260518_120000_tra001", con_modelo: bool = True):
    d = build_job_path_fn(wf_id, "2026-05-18", "180000_Paciente-808")
    d.mkdir(parents=True, exist_ok=True)
    R2s = np.zeros((4, 4), dtype=np.float32)
    R2s[0, :4] = [1250.0, 500.0, 2.0, 0.0]     # 800 µs · 2 ms · techo (500 ms) · serie plana
    R2s[1, 0] = 100.0
    R2s[1, 1] = 0.0
    np.save(d / "R2s_s_inv.npy", R2s)
    meta = {"job_id": wf_id, "tipo": "wf_separation"}
    if con_modelo:
        meta["modelo_serie"] = modelo_de_serie_separada(
            wfs._rejilla_hmrgc(_MultiEchoFalso(), *_mapa_r2s())
        )
    (d / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")

    T2 = np.full((4, 4), np.nan, dtype=np.float32)
    T2[0, :4] = [800.0, 2000.0, 500_000.0, 12_345.0]    # el de R2* = 0 no tiene origen
    T2[1, 0] = 9_900.0                                  # 1 % por debajo de 1/R2*
    conv = np.zeros((4, 4), dtype=bool)
    conv[0, :4] = True
    conv[1, 0] = True                                   # (1,1) no convergió: no cuenta
    return wf_id, T2, conv


def test_cada_t2_se_compara_con_el_inverso_de_su_r2s(build_job_path_fn):
    wf_id, T2, conv = _wf_de_prueba(build_job_path_fn)

    traza = _trazabilidad_r2_origen(wf_id, T2, conv)

    assert traza["mapa_r2s_origen"] == f"{wf_id}/R2s_s_inv.npy"
    assert traza["n_ajustados"] == 5
    assert traza["n_r2s_cero"] == 1                     # sólo entre los ajustados
    assert traza["r2s_origen_s_inv"] == {"min": 2.0, "max": 1250.0}
    assert traza["t2_origen_us"] == {"min": 800.0, "max": 500_000.0}
    dif = traza["dif_relativa_t2_vs_inverso_r2s_pct"]
    assert dif["mediana"] == 0.0
    assert dif["p95"] == pytest.approx(0.85)            # [0, 0, 0, 1] al 95 %
    assert dif["max"] == pytest.approx(1.0)
    # El píxel del techo: R2* en el primer nodo distinto de cero de la rejilla.
    assert traza["n_en_techo_rejilla"] == 1
    assert traza["t2_techo_rejilla_us"] == 500_000.0


def test_separacion_anterior_sin_rejilla_registrada_no_da_techo(build_job_path_fn):
    wf_id, T2, conv = _wf_de_prueba(
        build_job_path_fn, "wf_20260518_120001_tra002", con_modelo=False,
    )

    traza = _trazabilidad_r2_origen(wf_id, T2, conv)

    assert "n_en_techo_rejilla" not in traza
    assert "t2_techo_rejilla_us" not in traza
    assert traza["dif_relativa_t2_vs_inverso_r2s_pct"]["max"] == pytest.approx(1.0)


def test_sin_mapa_r2s_de_origen_no_hay_trazabilidad_pero_no_falla(build_job_path_fn):
    # Job desconocido.
    assert _trazabilidad_r2_origen("wf_20260518_999999_aaaaaa", np.zeros((4, 4)), np.ones((4, 4), bool)) is None
    # Job sin R2s_s_inv.npy.
    d = build_job_path_fn("wf_20260518_120002_tra003", "2026-05-18", "180000_Paciente-808")
    d.mkdir(parents=True)
    assert _trazabilidad_r2_origen("wf_20260518_120002_tra003", np.zeros((4, 4)), np.ones((4, 4), bool)) is None
    # El mapa de origen no tiene la forma del ajustado.
    wf_id, T2, conv = _wf_de_prueba(build_job_path_fn)
    assert _trazabilidad_r2_origen(wf_id, T2[:2, :2], conv[:2, :2]) is None


def test_todo_el_mapa_con_r2s_cero(build_job_path_fn):
    """Serie plana en todos lados: nada con qué comparar, y sin claves vacías."""
    wf_id = "wf_20260518_120003_tra004"
    d = build_job_path_fn(wf_id, "2026-05-18", "180000_Paciente-808")
    d.mkdir(parents=True)
    np.save(d / "R2s_s_inv.npy", np.zeros((4, 4), np.float32))
    traza = _trazabilidad_r2_origen(wf_id, np.full((4, 4), 9.0), np.ones((4, 4), bool))
    assert traza["n_ajustados"] == 16
    assert traza["n_r2s_cero"] == 16
    assert "dif_relativa_t2_vs_inverso_r2s_pct" not in traza


# ══ 6. Etapa 6 → Etapa 7 completas, con hmrGC sustituido ═════════════════════
#
# El banco: R2* sólo en nodos de la rejilla (20…120 s⁻¹ → T2* de 50 a 8,3 ms,
# como en el piloto), un píxel en el techo (2 s⁻¹ → 500 ms) y uno largo
# (6 s⁻¹ → 166,7 ms). Fuera de la máscara hmrGC no estima: R2* = 0 y amplitud
# casi nula, como en los datos.


def _hmrgc_falso(llamadas):
    def run(S_complex, mask_2d, TE_s, field_strength_T, center_freq_Hz, r2s_correction):
        llamadas.append({
            "S": S_complex.copy(), "mask": mask_2d.copy(), "TE_s": np.array(TE_s),
            "field_strength_T": field_strength_T, "r2s_correction": r2s_correction,
        })
        rng = np.random.default_rng(1616)
        yy, xx = np.mgrid[:mask_2d.shape[0], :mask_2d.shape[1]]
        r2s = 20.0 * (1 + xx % 6)
        r2s[PX_TECHO] = 2.0
        r2s[PX_LARGO] = 6.0
        R2s = np.where(mask_2d, r2s, 0.0).astype(np.float32)
        mag_w = np.where(mask_2d, 40000.0, rng.uniform(100.0, 140.0, mask_2d.shape))
        mag_f = np.where(mask_2d, 12000.0, rng.uniform(30.0, 50.0, mask_2d.shape))
        # Agua y grasa con fase propia: de la serie sólo importa su módulo.
        W = (mag_w * np.exp(0.3j)).astype(np.complex64)
        F = (mag_f * np.exp(-0.5j)).astype(np.complex64)
        df = np.full(mask_2d.shape, 5.0, dtype=np.float32)
        PDFF = (np.abs(F) / (np.abs(W) + np.abs(F) + 1e-8) * 100.0).astype(np.float32)
        return W, F, df, R2s, PDFF, wfs._rejilla_hmrgc(_MultiEchoFalso(), R2s, mask_2d)

    return run


@pytest.fixture(scope="module")
def paciente_1616(shared_results_dir):
    """Reconstrucción de prueba con los 16 TEs del piloto: los PNG alineados
    (anatomía) y la serie compleja alineada con fase, que es la que lee hmrGC."""
    raiz = shared_results_dir / PACIENTE["date"] / PACIENTE["folder"] / "cs"
    d = raiz / "png" / "magnitude_alineadas"
    d.mkdir(parents=True, exist_ok=True)
    c = raiz / "numpy" / "complex_fase_alineadas"
    c.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(1616)
    for te in TE_PILOTO_US:
        senal = 50000.0 * np.exp(-te / 8000.0)
        img = np.full((16, 16), senal) + rng.normal(0, senal * 0.005, (16, 16))
        Image.fromarray(np.clip(img, 1, 65535).astype(np.uint16)).save(
            d / f"meas_MID00023_TE{te}us.png"
        )
        # Con fase: la de la bobina (0,4 rad) más la de un campo de 5 Hz.
        fase = 0.4 + 2 * np.pi * 5.0 * te * 1e-6
        np.save(c / f"meas_MID00023_TE{te}us_complex.npy", (img * np.exp(1j * fase)).astype(np.complex64))
    return d


@pytest.fixture(scope="module")
def seg_1616(client, paciente_1616):
    r = client.post(
        "/api/v1/segmentation/cortical",
        json={
            "date": PACIENTE["date"],
            "folder": PACIENTE["folder"],
            "algorithm": "cs",
            "image_type": "magnitude",
            "reference_te_us": 50,
            "polygon_external": SEG_EXT,
            "polygon_internal": SEG_INT,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["segmentation_id"]


@pytest.fixture(scope="module")
def n_cortical_1616(seg_1616, find_job_dir):
    """Píxeles del anillo cortical de la segmentación de prueba."""
    return int(np.load(find_job_dir(seg_1616) / "mask_cortical.npy").sum())


@pytest.fixture(scope="module")
def wf_flotante(client, seg_1616, find_job_dir):
    """La Etapa 6 completa, con hmrGC sustituido en su punto de entrada."""
    llamadas = []
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(wfs, "_run_hmrgc", _hmrgc_falso(llamadas))
        r = client.post("/api/v1/wf-separation", json={**PACIENTE, "segmentation_id": seg_1616})
        assert r.status_code == 202, r.text
        job_id = r.json()["job_id"]
        final = _esperar_job(client, f"/api/v1/wf-separation/{job_id}")
    assert final["status"] == "COMPLETED", final.get("error") or final
    return SimpleNamespace(
        job_id=job_id, job_dir=find_job_dir(job_id), respuesta=final, llamadas=llamadas,
    )


class _Mapa:
    """Un mapa T2* de disco: su carpeta, su metadata y sus arrays."""

    def __init__(self, t2_map_id: str, job_dir: Path):
        self.t2_map_id = t2_map_id
        self.job_dir = job_dir

    @property
    def meta(self) -> dict:
        return _leer_json(self.job_dir / "metadata.json")

    @property
    def traza(self) -> dict:
        return self.meta["stats"]["trazabilidad_r2_origen"]

    @property
    def dif(self) -> dict:
        """Diferencia entre el T2* ajustado y `1/R2*` de origen, en %."""
        return self.traza["dif_relativa_t2_vs_inverso_r2s_pct"]

    def array(self, nombre: str) -> np.ndarray:
        return np.load(self.job_dir / nombre)


def _correr_etapa7(client, wf_id, seg_id, find_job_dir):
    r = client.post(
        "/api/v1/t2-map/with-separation",
        json={"wf_id": wf_id, "segmentation_id": seg_id, "modelo": "mono", "threshold_snr": 5.0},
    )
    assert r.status_code == 202, r.text
    ids = r.json()
    final = _esperar_job(
        client, f"/api/v1/t2-map/with-separation/{ids['t2_water_id']}/{ids['t2_fat_id']}",
    )
    assert final["overall_status"] == "COMPLETED", final
    return SimpleNamespace(
        water=_Mapa(t2_map_id=ids["t2_water_id"], job_dir=find_job_dir(ids["t2_water_id"])),
        fat=_Mapa(t2_map_id=ids["t2_fat_id"], job_dir=find_job_dir(ids["t2_fat_id"])),
    )


@pytest.fixture(scope="module")
def mapas_flotantes(client, wf_flotante, seg_1616, find_job_dir):
    return _correr_etapa7(client, wf_flotante.job_id, seg_1616, find_job_dir)


@pytest.fixture(scope="module")
def mapa_total_1616(client, seg_1616, find_job_dir):
    """El mapa Total de la misma reconstrucción y segmentación: cierra la sesión
    Total / Water / Fat."""
    r = client.post(
        "/api/v1/t2-map/no-separation",
        json={**PACIENTE, "segmentation_id": seg_1616, "modelo": "mono", "threshold_snr": 5.0},
    )
    assert r.status_code == 202, r.text
    job_id = r.json()["job_id"]
    final = _esperar_job(client, f"/api/v1/t2-map/{job_id}")
    assert final["status"] == "COMPLETED", final
    return _Mapa(t2_map_id=job_id, job_dir=find_job_dir(job_id))


@pytest.fixture(scope="module")
def mapas_png_legacy(client, wf_flotante, find_job_dir, build_job_path_fn):
    """La MISMA separación como la dejaba la Etapa 6 antigua: sólo PNG 16-bit,
    sin `.npy` ni `series.json`. Con segmentación propia, para que no se mezcle
    con la sesión flotante."""
    r = client.post(
        "/api/v1/segmentation/cortical",
        json={
            "date": PACIENTE["date"], "folder": PACIENTE["folder"], "algorithm": "cs",
            "image_type": "magnitude", "reference_te_us": 50,
            "polygon_external": SEG_EXT, "polygon_internal": SEG_INT,
        },
    )
    assert r.status_code == 201, r.text
    seg_id = r.json()["segmentation_id"]

    wf_id = "wf_20260518_120000_1e9ac1"
    d = build_job_path_fn(wf_id, PACIENTE["date"], PACIENTE["folder"])
    d.mkdir(parents=True)
    for carpeta in ("only_water", "only_fat"):
        (d / carpeta).mkdir()
        for p in sorted((wf_flotante.job_dir / carpeta).glob("*.png")):
            shutil.copy(p, d / carpeta / p.name)
    shutil.copy(wf_flotante.job_dir / "R2s_s_inv.npy", d / "R2s_s_inv.npy")
    (d / "metadata.json").write_text(json.dumps({
        "job_id": wf_id, "tipo": "wf_separation",
        "input": {
            "date": PACIENTE["date"], "folder": PACIENTE["folder"],
            "algoritmo": "cs", "image_type": "magnitude", "te_us_list": TE_PILOTO_US,
        },
        "refs": {"segmentation_ref": seg_id},
        "stats": {"n_echoes": 16, "Ny": 16, "Nx": 16},
    }), encoding="utf-8")
    return _correr_etapa7(client, wf_id, seg_id, find_job_dir)


# ── 6.1 Etapa 6 ─────────────────────────────────────────────────────────────


def test_hmrgc_recibe_los_ecos_complejos_alineados_con_su_fase(
    wf_flotante, seg_1616, find_job_dir, paciente_1616,
):
    """Lo que llegó al punto de entrada de la librería en la corrida real de la
    Etapa 6: los `.npy` complejos alineados, con su fase, ordenados por TE."""
    (llamada,) = wf_flotante.llamadas
    S = llamada["S"]
    assert S.dtype == np.complex64
    assert S.shape == (len(TE_PILOTO_US), 16, 16)
    assert np.all(S[1:].imag != 0.0)                      # el primer eco tiene fase 0
    carpeta = paciente_1616.parent.parent / "numpy" / "complex_fase_alineadas"
    esperado = np.stack([
        np.load(carpeta / f"meas_MID00023_TE{te}us_complex.npy") for te in TE_PILOTO_US
    ])
    assert np.array_equal(S, esperado)
    # …y NO los PNG alineados, que están ahí para la anatomía.
    pngs = sorted(
        paciente_1616.glob("*.png"),
        key=lambda p: int(re.search(r"TE(\d+)us", p.name).group(1)),
    )
    assert not np.array_equal(np.abs(S).astype(np.float64), np.stack([
        cv2.imread(str(p), cv2.IMREAD_UNCHANGED).astype(np.float64) for p in pngs
    ]))
    assert np.allclose(llamada["TE_s"], np.array(TE_PILOTO_US) * 1e-6, rtol=1e-12, atol=0)

    # La máscara que recibe es la cortical, más la médula si la segmentación la trae.
    seg_dir = find_job_dir(seg_1616)
    mascara = np.load(seg_dir / "mask_cortical.npy").astype(bool)
    if (seg_dir / "mask_marrow.npy").is_file():
        mascara |= np.load(seg_dir / "mask_marrow.npy").astype(bool)
    assert np.array_equal(llamada["mask"], mascara)
    assert llamada["field_strength_T"] == 0.55
    assert llamada["r2s_correction"] is False


def test_la_separacion_deja_npy_flotante_y_su_descriptor(client, wf_flotante):
    r = client.get(f"/api/v1/wf-separation/{wf_flotante.job_id}")
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["status"] == "COMPLETED"
    assert len(cuerpo["water_series_npy_urls"]) == len(TE_PILOTO_US)
    assert all(u.endswith(".npy") for u in cuerpo["water_series_npy_urls"] + cuerpo["fat_series_npy_urls"])
    assert cuerpo["water_series_descriptor_url"].endswith("only_water/series.json")
    assert cuerpo["fat_series_descriptor_url"].endswith("only_fat/series.json")

    for carpeta, prefijo, componente in (("only_water", "water", "water"), ("only_fat", "fat", "fat")):
        d = wf_flotante.job_dir / carpeta
        descriptor = _leer_json(d / SERIES_DESCRIPTOR)
        assert descriptor["te_us"] == TE_PILOTO_US
        assert descriptor["wf_id"] == wf_flotante.job_id
        assert descriptor["componente"] == componente
        assert descriptor["r2_compartido"] is True
        assert descriptor["entrada_hmrgc"]["fase_preservada"] is True
        assert descriptor["dtype_complejo"] == "complex64"
        assert descriptor["carpeta_complejo"] == "complejo/"
        assert descriptor["modelo"]["r2_compartido"] is True
        assert descriptor["modelo"]["rejilla_r2s_hmrgc"]["r2s_paso_s_inv"] == 2.0
        assert len(descriptor["ecos"]) == len(TE_PILOTO_US)
        for i, (eco, te) in enumerate(zip(descriptor["ecos"], TE_PILOTO_US)):
            assert eco["i"] == i
            assert eco["te_us"] == te
            assert eco["npy"] == f"{prefijo}_only_TE{te:05d}us.npy"
            arr = np.load(d / eco["npy"])
            assert arr.dtype == np.float32
            assert arr.shape == (16, 16)
            assert (d / eco["png"]).is_file()        # la copia para ver sigue ahí
            # La copia compleja, en su subcarpeta: su módulo es el `.npy` de la raíz.
            assert eco["npy_complejo"] == f"complejo/{prefijo}_only_TE{te:05d}us.npy"
            cplx = np.load(d / eco["npy_complejo"])
            assert cplx.dtype == np.complex64
            assert np.allclose(np.abs(cplx), arr, rtol=1e-6, atol=0)
        # La raíz sólo tiene las magnitudes: el ajuste T2* lee `*.npy` de ahí.
        assert not any(p.dtype.kind == "c" for p in map(np.load, d.glob("*.npy")))
        # El flotante NO es el PNG reescalado: trae los decimales del modelo.
        assert np.mean(np.load(d / descriptor["ecos"][0]["npy"]) % 1.0 != 0) > 0.9


def test_el_npy_es_la_amplitud_del_modelo_con_un_r2s_por_pixel(wf_flotante):
    """agua(TE) = |W|·exp(−R2*·TE); grasa(TE) = |F|·exp(−R2*·TE)·|espectro(TE)|.
    El mismo R2* —el del mapa `R2s_s_inv.npy`— para las dos."""
    d = wf_flotante.job_dir
    W = np.load(d / "water_complex.npy")
    F = np.load(d / "fat_complex.npy")
    R2s = np.load(d / "R2s_s_inv.npy")
    TE_s = np.array(TE_PILOTO_US) * 1e-6

    f_hz = wfs._FAT_FREQS_PPM * (42.577e6 * 0.55) / 1e6
    espectro = np.abs(np.sum(
        wfs._FAT_REL_AMPS[:, None] * np.exp(1j * 2 * np.pi * f_hz[:, None] * TE_s[None, :]),
        axis=0,
    ))

    for i, te in enumerate(TE_PILOTO_US):
        etiqueta = f"TE{te:05d}us"
        agua = np.load(d / "only_water" / f"water_only_{etiqueta}.npy")
        grasa = np.load(d / "only_fat" / f"fat_only_{etiqueta}.npy")
        decaimiento = np.exp(-R2s.astype(np.float64) * te * 1e-6)
        assert np.allclose(agua, np.abs(W) * decaimiento, rtol=1e-5, atol=1e-3)
        assert np.allclose(grasa, np.abs(F) * decaimiento * espectro[i], rtol=1e-5, atol=1e-3)

    # El R2* del banco, sin tocar: sólo nodos de la rejilla.
    assert set(np.unique(R2s[R2s > 0])) <= {float(v) for v in range(2, 501, 2)}


def test_metadata_de_la_separacion(wf_flotante):
    meta = _leer_json(wf_flotante.job_dir / "metadata.json")
    assert meta["input"]["te_us_list"] == TE_PILOTO_US

    entrada = meta["input"]["entrada_hmrgc"]
    assert entrada["tipo"] == "complejo"
    assert entrada["formato"] == "npy"
    assert entrada["dtype"] == "complex64"
    assert 0.0 < entrada["parte_imaginaria"] < 1.0
    assert entrada["fase_preservada"] is True
    assert entrada["decaimiento_intacto"] is True
    assert entrada["carpeta"].endswith("complex_fase_alineadas")
    assert len(entrada["archivos"]) == len(TE_PILOTO_US)
    assert "serie_compleja_disponible" not in entrada      # la serie compleja ES la entrada

    modelo = meta["modelo_serie"]
    assert modelo["origen"] == ORIGEN_SERIE_SINTETICA
    assert modelo["r2_compartido"] is True
    assert modelo["nota"] == NOTA_R2_COMPARTIDO
    rejilla = modelo["rejilla_r2s_hmrgc"]
    assert rejilla["r2s_rango_s_inv"] == [0.0, 500.0]
    assert rejilla["r2s_paso_s_inv"] == 2.0
    assert rejilla["t2_max_representable_ms"] == 500.0
    assert rejilla["t2_min_representable_ms"] == 2.0
    assert rejilla["n_nodos_r2s"] == 251
    assert rejilla["distancia_max_a_nodo"] == 0.0
    assert 2.0 in rejilla["r2s_valores_presentes_s_inv"]

    stats = meta["stats"]
    assert stats["n_echoes"] == len(TE_PILOTO_US)
    assert stats["r2s_en_mascara_s_inv"] == [2.0, 120.0]         # el mínimo es el píxel del techo
    assert stats["t2_equivalente_ms"] == pytest.approx([1000.0 / 120.0, 500.0])
    assert stats["n_pixels_r2s_cero"] == 0                        # dentro de la máscara todo es > 0
    assert meta["files"]["series_descriptor_agua"] == "only_water/series.json"
    assert meta["files"]["series_descriptor_grasa"] == "only_fat/series.json"
    assert meta["files"]["only_water_complejo"] == "only_water/complejo/"
    assert meta["files"]["residuo_ajuste"] == "residuo_ajuste.npy"


# ── 6.1b Qué tan bien el modelo explica los ecos medidos ─────────────────────


def test_el_residuo_es_cero_cuando_el_modelo_reproduce_la_senal():
    """Con el modelo IGUAL a lo medido no queda nada sin explicar, y fuera de la
    máscara NaN: un 0 allí se leería como ajuste perfecto."""
    rng = np.random.default_rng(7)
    S = rng.normal(size=(6, 5, 5)) + 1j * rng.normal(size=(6, 5, 5))
    mascara = np.zeros((5, 5), dtype=bool)
    mascara[1:4, 1:4] = True
    cortical = mascara.copy()
    cortical[2:, :] = False

    residuo, por_eco = wfs._residuo_ajuste(
        S, S * 0.7, S * 0.3, mascara, cortical, np.array(TE_6)
    )

    assert residuo.dtype == np.float32
    assert np.all(np.isnan(residuo[~mascara]))
    assert np.allclose(residuo[mascara], 0.0, atol=1e-12)
    assert [f["te_us"] for f in por_eco] == TE_6
    assert all(abs(f["mascara"]) < 1e-12 for f in por_eco)
    assert all(abs(f["cortical"]) < 1e-12 for f in por_eco)
    assert all(abs(f["medula"]) < 1e-12 for f in por_eco)


def test_el_residuo_es_la_fraccion_de_energia_no_explicada():
    S = np.full((2, 3, 3), 4.0 + 0j)
    mascara = np.ones((3, 3), dtype=bool)
    # El modelo reproduce el primer eco y deja la mitad de la amplitud del
    # segundo sin explicar: residuo = (0 + 4) / (16 + 16).
    agua = np.stack([np.full((3, 3), 4.0 + 0j), np.full((3, 3), 2.0 + 0j)])
    grasa = np.zeros_like(agua)

    residuo, por_eco = wfs._residuo_ajuste(
        S, agua, grasa, mascara, mascara, np.array([50, 100])
    )

    assert np.allclose(residuo, 0.125)
    assert [f["mascara"] for f in por_eco] == [0.0, pytest.approx(0.25)]
    assert [f["cortical"] for f in por_eco] == [0.0, pytest.approx(0.25)]
    # Sin médula en la máscara no hay región: None, no 0.
    assert [f["medula"] for f in por_eco] == [None, None]


def test_el_residuo_de_la_separacion_sale_de_los_archivos(
    wf_flotante, seg_1616, find_job_dir, paciente_1616
):
    """El mapa de disco es el que se recalcula con lo medido y el modelo
    guardado; el resumen y la tabla por eco, los de la metadata."""
    d = wf_flotante.job_dir
    residuo = np.load(d / "residuo_ajuste.npy")
    meta = _leer_json(d / "metadata.json")
    entrada_dir = paciente_1616.parent.parent / "numpy" / "complex_fase_alineadas"

    def medido(te):
        return np.load(entrada_dir / f"meas_MID00023_TE{te}us_complex.npy")

    seg_dir = find_job_dir(seg_1616)
    mascara = np.load(seg_dir / "mask_cortical.npy").astype(bool)
    if (seg_dir / "mask_marrow.npy").is_file():
        mascara |= np.load(seg_dir / "mask_marrow.npy").astype(bool)
    assert np.all(np.isnan(residuo[~mascara]))
    en_mascara = residuo[mascara].astype(float)
    assert np.all(en_mascara >= 0)

    num = np.zeros(int(mascara.sum()))
    den = np.zeros(int(mascara.sum()))
    for te in TE_PILOTO_US:
        etiqueta = f"TE{te:05d}us"
        modelo = (
            np.load(d / "only_water" / "complejo" / f"water_only_{etiqueta}.npy")
            + np.load(d / "only_fat" / "complejo" / f"fat_only_{etiqueta}.npy")
        )
        num += (np.abs(medido(te) - modelo) ** 2)[mascara]
        den += (np.abs(medido(te)) ** 2)[mascara]
    assert np.allclose(en_mascara, num / den, rtol=1e-4, atol=1e-6)

    stats = meta["stats"]
    resumen = stats["residuo_ajuste"]
    assert resumen["mediana"] == pytest.approx(float(np.median(en_mascara)), rel=1e-5)
    assert resumen["p10"] <= resumen["mediana"] <= resumen["p90"]
    peor = max(stats["residuo_por_eco"], key=lambda f: f["mascara"])
    assert resumen["eco_peor_te_us"] == peor["te_us"]
    assert resumen["eco_peor_residuo"] == pytest.approx(peor["mascara"])
    assert [f["te_us"] for f in stats["residuo_por_eco"]] == TE_PILOTO_US
    assert all(f["mascara"] >= 0.0 for f in stats["residuo_por_eco"])


# ── 6.1.b Protocolo repetido ─────────────────────────────────────────────────
#
# Un sujeto real (TIBIA-20000519211328) se adquirió con el protocolo repetido:
# 22 ecos que son 11 TEs, cada uno dos veces. En hmrGC las dos adquisiciones
# del mismo TE son dos puntos del ajuste; en la serie separada son el mismo
# eco y comparten nombre de archivo.

PACIENTE_REPETIDO = {
    "date": "2026-12-11",
    "folder": "170000_Paciente-2424",
    "algorithm": "cs",
    "image_type": "magnitude",
}
TE_REPETIDO_US = [50, 100, 200, 1000, 2500, 8000]   # dos adquisiciones: MID 23 y MID 24
TE_REPETIDO_DOBLE = [te for te in TE_REPETIDO_US for _ in range(2)]


@pytest.fixture(scope="module")
def paciente_repetido(shared_results_dir):
    """Reconstrucción con el protocolo repetido: 6 TEs, cada uno con dos
    adquisiciones (MID 23 y MID 24) de señal distinta."""
    raiz = shared_results_dir / PACIENTE_REPETIDO["date"] / PACIENTE_REPETIDO["folder"] / "cs"
    d = raiz / "png" / "magnitude_alineadas"
    d.mkdir(parents=True, exist_ok=True)
    c = raiz / "numpy" / "complex_fase_alineadas"
    c.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(2424)
    for mid in (23, 24):
        for te in TE_REPETIDO_US:
            senal = 50000.0 * np.exp(-te / 8000.0)
            img = np.full((16, 16), senal) + rng.normal(0, senal * 0.005, (16, 16))
            Image.fromarray(np.clip(img, 1, 65535).astype(np.uint16)).save(
                d / f"meas_MID{mid:05d}_TE{te}us.png"
            )
            fase = 0.4 + 2 * np.pi * 5.0 * te * 1e-6
            np.save(
                c / f"meas_MID{mid:05d}_TE{te}us_complex.npy",
                (img * np.exp(1j * fase)).astype(np.complex64),
            )
    return c


@pytest.fixture(scope="module")
def wf_repetido(client, paciente_repetido, find_job_dir):
    """La Etapa 6 sobre el protocolo repetido, con hmrGC sustituido en su punto
    de entrada. Segmenta su propia reconstrucción con los polígonos de prueba."""
    r = client.post(
        "/api/v1/segmentation/cortical",
        json={
            "date": PACIENTE_REPETIDO["date"], "folder": PACIENTE_REPETIDO["folder"],
            "algorithm": "cs", "image_type": "magnitude", "reference_te_us": 50,
            "polygon_external": SEG_EXT, "polygon_internal": SEG_INT,
        },
    )
    assert r.status_code == 201, r.text
    seg_id = r.json()["segmentation_id"]

    llamadas = []
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(wfs, "_run_hmrgc", _hmrgc_falso(llamadas))
        r = client.post(
            "/api/v1/wf-separation", json={**PACIENTE_REPETIDO, "segmentation_id": seg_id},
        )
        assert r.status_code == 202, r.text
        job_id = r.json()["job_id"]
        final = _esperar_job(client, f"/api/v1/wf-separation/{job_id}")
    assert final["status"] == "COMPLETED", final.get("error") or final
    return SimpleNamespace(
        job_id=job_id, job_dir=find_job_dir(job_id), respuesta=final,
        llamadas=llamadas, seg_id=seg_id,
    )


def test_hmrgc_recibe_las_dos_adquisiciones_del_te_repetido(wf_repetido):
    """El protocolo repetido no se recorta antes del ajuste: a hmrGC entran los
    12 ecos, ordenados por TE y, dentro de cada TE, en orden de adquisición."""
    (llamada,) = wf_repetido.llamadas
    assert llamada["S"].shape == (len(TE_REPETIDO_DOBLE), 16, 16)
    assert np.round(llamada["TE_s"] * 1e6).astype(int).tolist() == TE_REPETIDO_DOBLE
    # Son dos puntos, no una copia: la señal difiere entre adquisiciones.
    assert not np.array_equal(llamada["S"][0], llamada["S"][len(TE_REPETIDO_US)])


def test_la_serie_separada_escribe_un_eco_por_te_y_el_descriptor_dice_lo_mismo(
    client, wf_repetido,
):
    """Las dos adquisiciones del mismo TE dan el mismo eco separado, con el
    mismo nombre de archivo: se escribe una vez y `series.json` registra UNA
    entrada. Archivos y descriptor tienen que contar lo mismo."""
    r = client.get(f"/api/v1/wf-separation/{wf_repetido.job_id}")
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["status"] == "COMPLETED"
    assert len(cuerpo["water_series_npy_urls"]) == len(TE_REPETIDO_US)
    assert len(cuerpo["fat_series_npy_urls"]) == len(TE_REPETIDO_US)

    for carpeta, prefijo, componente in (
        ("only_water", "water", "water"), ("only_fat", "fat", "fat"),
    ):
        d = wf_repetido.job_dir / carpeta
        descriptor = _leer_json(d / SERIES_DESCRIPTOR)
        assert descriptor["te_us"] == TE_REPETIDO_US
        assert descriptor["componente"] == componente
        # `i` es el índice del eco en la serie medida (12 ecos): la segunda
        # adquisición de cada TE no tiene entrada propia.
        assert [eco["i"] for eco in descriptor["ecos"]] == list(
            range(0, 2 * len(TE_REPETIDO_US), 2)
        )
        for eco, te in zip(descriptor["ecos"], TE_REPETIDO_US):
            assert eco["te_us"] == te
            assert eco["npy"] == f"{prefijo}_only_TE{te:05d}us.npy"
            assert (d / eco["png"]).is_file()
            assert np.load(d / eco["npy"]).shape == (16, 16)
        assert len(list(d.glob("*.npy"))) == len(TE_REPETIDO_US)
        assert len(list((d / "complejo").glob("*.npy"))) == len(TE_REPETIDO_US)
        assert len(list(d.glob("*.png"))) == len(TE_REPETIDO_US)

    # Lo medido sigue siendo de a 12: la separación no pierde las adquisiciones.
    meta = _leer_json(wf_repetido.job_dir / "metadata.json")
    assert meta["stats"]["n_echoes"] == len(TE_REPETIDO_DOBLE)
    assert meta["input"]["te_us_list"] == TE_REPETIDO_DOBLE
    assert [f["te_us"] for f in meta["stats"]["residuo_por_eco"]] == TE_REPETIDO_DOBLE


def test_los_mapas_water_y_fat_se_crean_sobre_el_protocolo_repetido(
    client, wf_repetido, find_job_dir,
):
    """Lo que falló en producción: con 12 entradas en el descriptor y 6
    archivos, la Etapa 7 rechazaba la serie («desincronizados») y los mapas
    Water y Fat nunca se creaban."""
    for carpeta in ("only_water", "only_fat"):
        leida = _cargar_serie_separada(wf_repetido.job_dir / carpeta, carpeta)
        assert np.round(leida["te_us"]).astype(int).tolist() == TE_REPETIDO_US
        assert leida["signal"].shape == (16, 16, len(TE_REPETIDO_US))
        assert leida["lectura"]["n_archivos"] == len(TE_REPETIDO_US)

    mapas = _correr_etapa7(client, wf_repetido.job_id, wf_repetido.seg_id, find_job_dir)
    for mapa in (mapas.water, mapas.fat):
        inp = mapa.meta["input"]
        assert inp["te_us_list"] == TE_REPETIDO_US
        assert inp["lectura_serie"]["n_archivos"] == len(TE_REPETIDO_US)


# ── 6.2 Etapa 7 sobre las series flotantes ───────────────────────────────────


def test_el_ajuste_le_el_npy_y_deja_constancia(mapas_flotantes, wf_flotante):
    for mapa in (mapas_flotantes.water, mapas_flotantes.fat):
        meta = mapa.meta
        inp = meta["input"]
        assert inp["te_us_list"] == TE_PILOTO_US
        assert inp["fuente"]["formato"] == "npy"
        assert inp["fuente"]["origen"] == ORIGEN_SERIE_SINTETICA
        assert inp["fuente"]["r2_compartido"] is True
        assert inp["fuente"]["descriptor"] is True
        lectura = inp["lectura_serie"]
        assert lectura["formato"] == "npy"
        assert lectura["dtype"] == "float32"
        assert lectura["n_archivos"] == len(TE_PILOTO_US)
        assert lectura["series_json"]["wf_id"] == wf_flotante.job_id
        assert lectura["series_json"]["r2_compartido"] is True
        # El modelo con el que nació la serie viaja con el mapa.
        assert meta["modelo_serie"]["r2_compartido"] is True
        assert meta["modelo_serie"]["rejilla_r2s_hmrgc"]["r2s_paso_s_inv"] == 2.0
        assert meta["derivado_de"]["wf_id"] == wf_flotante.job_id
        assert meta["derivado_de"]["descriptor"] == f"{wf_flotante.job_id}/only_{meta['serie']}/series.json"
        assert meta["refs"]["wf_ref"] == wf_flotante.job_id


def test_t2_de_agua_es_el_inverso_del_r2s_compartido(mapas_flotantes, wf_flotante, n_cortical_1616):
    """El ajuste mono sobre la serie de agua no mide un T2* nuevo: re-deriva
    `1/R2*` del mapa de hmrGC."""
    agua = mapas_flotantes.water
    R2s = np.load(wf_flotante.job_dir / "R2s_s_inv.npy").astype(np.float64)
    T2 = agua.array("T2_map.npy").astype(np.float64)
    conv = agua.array("converged_map.npy")

    assert conv.sum() == n_cortical_1616             # todo el anillo cortical
    dentro = conv & (R2s > 0)
    assert np.all(np.isfinite(T2[conv]))
    assert np.allclose(T2[dentro], 1e6 / R2s[dentro], rtol=1e-3)

    traza = agua.traza
    assert traza["mapa_r2s_origen"] == f"{wf_flotante.job_id}/R2s_s_inv.npy"
    assert traza["n_ajustados"] == n_cortical_1616
    assert traza["r2s_origen_s_inv"] == {"min": 2.0, "max": 120.0}
    assert traza["t2_origen_us"]["min"] == pytest.approx(1e6 / 120.0)
    assert traza["t2_origen_us"]["max"] == 500_000.0
    dif = traza["dif_relativa_t2_vs_inverso_r2s_pct"]
    assert dif["mediana"] < 0.1
    assert dif["p95"] < 0.5


def test_el_pixel_de_500_ms_es_el_techo_de_la_rejilla_de_hmrgc(mapas_flotantes):
    """El píxel de 499,70 ms del piloto: hmrGC eligió su primer nodo distinto de
    cero (R2* = 2 s⁻¹), y 1/2 s⁻¹ = 500 ms. El ajuste lo re-deriva."""
    agua = mapas_flotantes.water
    y, x = PX_TECHO
    t2_px = float(agua.array("T2_map.npy")[y, x])
    assert agua.array("converged_map.npy")[y, x]
    assert t2_px == pytest.approx(500_000.0, rel=1e-3)

    traza = agua.traza
    assert traza["n_en_techo_rejilla"] == 1
    assert traza["t2_techo_rejilla_us"] == 500_000.0

    y, x = PX_LARGO
    assert float(agua.array("T2_map.npy")[y, x]) == pytest.approx(1e6 / 6.0, rel=1e-3)


def test_t2_de_grasa_no_es_el_inverso_del_r2s(mapas_flotantes, n_cortical_1616):
    """La serie de grasa lleva además la envolvente multi-pico de su espectro:
    el ajuste mono da otro T2*. Un T2* propio de la grasa exige otro modelo."""
    grasa = mapas_flotantes.fat
    assert grasa.array("converged_map.npy").sum() == n_cortical_1616

    dif_grasa, dif_agua = grasa.dif, mapas_flotantes.water.dif
    assert dif_grasa["mediana"] > 10.0
    assert dif_grasa["mediana"] > 100 * dif_agua["mediana"]
    assert dif_grasa["p95"] > dif_grasa["mediana"]


def test_agua_y_grasa_comparten_mascara(mapas_flotantes):
    assert np.array_equal(
        mapas_flotantes.water.array("valid_mask.npy"),
        mapas_flotantes.fat.array("valid_mask.npy"),
    )


# ── 6.3 La separación de antes (sólo PNG) sigue leyéndose ────────────────────


def test_separacion_anterior_se_lee_del_png_y_lo_dice(mapas_png_legacy, n_cortical_1616):
    for mapa in (mapas_png_legacy.water, mapas_png_legacy.fat):
        meta = mapa.meta
        assert meta["input"]["fuente"]["formato"] == "png"
        assert meta["input"]["fuente"]["descriptor"] is False
        assert "anterior al formato flotante" in meta["input"]["fuente"]["aviso"]
        lectura = meta["input"]["lectura_serie"]
        assert lectura["formato"] == "png"
        assert lectura["dtype"] is None
        assert lectura["series_json"] is None
        assert meta["derivado_de"]["descriptor"] is None
        # Aun así la serie nace de un R2* compartido.
        assert meta["modelo_serie"]["r2_compartido"] is True
        assert meta["input"]["te_us_list"] == TE_PILOTO_US
        assert mapa.array("converged_map.npy").sum() == n_cortical_1616


def test_el_flotante_es_mas_fiel_al_r2s_de_origen_que_el_png(mapas_flotantes, mapas_png_legacy):
    """Misma separación, dos copias de cada eco. El PNG está cuantizado a
    65536 niveles y reescalado: se aleja más de `1/R2*` que el flotante."""
    for serie in ("water", "fat"):
        flotante, png = getattr(mapas_flotantes, serie), getattr(mapas_png_legacy, serie)
        assert flotante.dif["p95"] < png.dif["p95"]
        # Sin rejilla registrada no hay techo, pero la comparación se hace igual.
        assert "n_en_techo_rejilla" not in png.traza
        assert png.traza["t2_origen_us"]["max"] == 500_000.0

    y, x = PX_TECHO
    err_flotante = abs(float(mapas_flotantes.water.array("T2_map.npy")[y, x]) - 500_000.0)
    err_png = abs(float(mapas_png_legacy.water.array("T2_map.npy")[y, x]) - 500_000.0)
    assert err_flotante < 500.0                              # < 0,1 %
    assert err_png > 5 * err_flotante


# ── 6.4 Historial, Excel e informe de la sesión nueva ════════════════════════


def test_el_historial_lleva_el_id_del_sujeto(client, wf_flotante, mapas_flotantes, mapa_total_1616):
    r = client.get("/api/v1/history", params={"limit": 500})
    assert r.status_code == 200, r.text
    por_job = {it["job_id"]: it for it in r.json()["items"]}
    for job_id in (wf_flotante.job_id, mapas_flotantes.water.t2_map_id,
                   mapas_flotantes.fat.t2_map_id, mapa_total_1616.t2_map_id):
        assert job_id in por_job, job_id
        assert por_job[job_id]["id_sujeto"] == ID_SUJETO_1616
        assert por_job[job_id]["carpeta_reconstruccion"] == PACIENTE["folder"]


def test_excel_general_por_sujeto(mapas_flotantes, mapa_total_1616):
    data, nombre = excel_general(id_sujeto=ID_SUJETO_1616)
    assert re.fullmatch(rf"mapas_t2_todos_{ID_SUJETO_1616}_\d{{8}}-\d{{4}}\.xlsx", nombre)

    wb = load_workbook(io.BytesIO(data))

    # La fila del sujeto, con su ficha y el recuento de sus análisis.
    sujetos = wb["Sujetos"]
    cabecera = [c.value for c in sujetos[1]]
    filas = [dict(zip(cabecera, [c.value for c in fila])) for fila in sujetos.iter_rows(min_row=2)]
    (fila_1616,) = [f for f in filas if f["id_sujeto"] == ID_SUJETO_1616]
    assert fila_1616["n_mapas_t2"] >= 3                 # Total + Water + Fat de la sesión flotante
    assert json.loads(fila_1616["carpetas_reconstruccion"]) == [PACIENTE["folder"]]

    # Toda hoja de datos lleva el id del sujeto, y sólo hay uno.
    for hoja in ("Mapas", "Distribucion", "Percentiles", "Pixeles_T2"):
        ws = wb[hoja]
        cab = [c.value for c in ws[1]]
        assert "id_sujeto" in cab, hoja
        assert {fila[cab.index("id_sujeto")].value for fila in ws.iter_rows(min_row=2)} == {ID_SUJETO_1616}

    mapas = wb["Mapas"]
    cab = [c.value for c in mapas[1]]
    assert {"id_sujeto", "carpeta_reconstruccion", "t2_map_id", "serie"} <= set(cab)
    series = {fila[cab.index("serie")].value for fila in mapas.iter_rows(min_row=2)}
    assert series == {"Total", "Water", "Fat"}                   # las etiquetas del gráfico


def test_excel_del_analisis_lleva_la_trazabilidad(mapas_flotantes, mapa_total_1616, n_cortical_1616):
    data, nombre = excel_analisis(mapas_flotantes.water.t2_map_id)
    assert nombre == f"{mapas_flotantes.water.t2_map_id}_{ID_SUJETO_1616}.xlsx"

    wb = load_workbook(io.BytesIO(data))
    resumen = {
        fila[0].value: fila[1].value
        for fila in wb["Resumen"].iter_rows(min_row=2, max_col=2)
    }
    assert resumen["id_sujeto"] == ID_SUJETO_1616
    assert resumen["t2_map_id"] == mapas_flotantes.water.t2_map_id
    assert resumen["t2_map_id_total"] == mapa_total_1616.t2_map_id
    assert resumen["t2_map_id_fat"] == mapas_flotantes.fat.t2_map_id
    assert resumen["modelo_serie.r2_compartido"] is True
    assert resumen["hmrgc_entrada"] == "complejo"
    assert resumen["hmrgc_fase_preservada"] is True
    # La bandera «la serie compleja existía y no entró» es de las separaciones
    # por magnitud: aquí la serie compleja ES la entrada y la fila no va.
    assert "hmrgc_serie_compleja_disponible" not in resumen
    assert resumen["hmrgc_residuo_ajuste_mediana"] is not None
    assert resumen["hmrgc_residuo_eco_peor_te_us"] in TE_PILOTO_US
    assert resumen["hmrgc_rejilla.r2s_paso_s_inv"] == 2.0
    assert resumen["trazabilidad_r2_origen.n_en_techo_rejilla"] == 1
    assert resumen["trazabilidad_r2_origen.t2_techo_rejilla_us"] == 500_000.0

    # Los datos por píxel, con su R2* de origen al lado.
    pixels = wb["T2_pixels"]
    cab = [c.value for c in pixels[1]]
    filas = [dict(zip(cab, [c.value for c in fila])) for fila in pixels.iter_rows(min_row=2)]
    assert len(filas) == n_cortical_1616
    assert all(f["id_sujeto"] == ID_SUJETO_1616 for f in filas)
    y, x = PX_TECHO
    (techo,) = [f for f in filas if f["x"] == x and f["y"] == y]
    assert techo["R2s_origen_s_inv"] == 2.0
    assert techo["T2_us"] == pytest.approx(500_000.0, rel=1e-3)
    assert abs(techo["dif_T2_vs_origen_pct"]) < 0.1


def test_informe_de_la_sesion_en_oficio(mapas_flotantes):
    diagnostico: dict = {}
    data, nombre = reporte_de_analisis(mapas_flotantes.water.t2_map_id, diagnostico)
    assert nombre == f"{mapas_flotantes.water.t2_map_id}_{ID_SUJETO_1616}.pdf"
    assert data.startswith(b"%PDF")

    paginas, cajas = _paginas_pdf(data)
    assert paginas >= 4
    assert len(cajas) == paginas
    assert all((w, h) == (ANCHO_IN * 72.0, ALTO_IN * 72.0) for w, h in cajas)

    # Nada invade el pie en ninguna página.
    y_final = diagnostico["y_final"]
    assert set(y_final) == set(range(1, paginas + 1))
    assert all(y <= ALTO_IN - 0.55 + 1e-6 for y in y_final.values())
    assert diagnostico["id_sujeto"] == ID_SUJETO_1616


def test_informe_de_una_separacion_anterior_tambien_da_trazabilidad(mapas_png_legacy):
    """Sin metadata nueva, la trazabilidad se calcula sobre los mapas en disco."""
    data, nombre = reporte_de_analisis(mapas_png_legacy.fat.t2_map_id)
    paginas, cajas = _paginas_pdf(data)
    assert paginas >= 4
    assert all((w, h) == (ANCHO_IN * 72.0, ALTO_IN * 72.0) for w, h in cajas)
    assert nombre == f"{mapas_png_legacy.fat.t2_map_id}_{ID_SUJETO_1616}.pdf"
