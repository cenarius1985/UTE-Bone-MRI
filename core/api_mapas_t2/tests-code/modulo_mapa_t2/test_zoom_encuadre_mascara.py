"""
Tests del encuadre de las imágenes en la máscara (2026-12-10).

Cubre:
- `recorte_de_mascara`: caja cuadrada por el eje mayor del hueso, 30 % de
  margen, SIN piso (se adapta al tamaño de cada hueso), recorte en los bordes,
  máscara vacía = imagen completa. El informe conserva su piso de 32 px.
- `recorte_del_job`: la caja sale de la segmentación del job; sin ella, de los
  píxeles del propio job; sin ninguna, None (imagen completa).
- Generadores: con recorte la imagen es exactamente el recorte de la imagen
  completa agrandado con NEAREST (ningún píxel inventado).
- Rutas: `encuadre` por defecto «mascara»; «completa» deja la imagen entera;
  valor inválido → 422; stats devuelve `recorte_mascara` y `overlay_params`.
- Mapas anteriores al encuadre: se leen como «completa» (overlay y PI), y la
  vista previa de una segmentación y el collage de una separación se rehacen
  con el encuadre pedido (`POST …/segmentation/{id}/preview`,
  `POST …/wf-separation/{id}/collage`) sin recalcular nada.
- El archivo se llama `test_zoom_…` a propósito: ordena AL FINAL de la suite.
  Sus jobs del fantasma llenan el historial en disco, y los tests de Etapa 10
  suponen encontrarlo vacío.
"""

import json
import sys
import time
from pathlib import Path

import matplotlib
import numpy as np
import pytest
from PIL import Image


CORE = Path(__file__).resolve().parents[2]
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))

from app.services.collage_service import (  # noqa: E402
    _normalize_to_8bit as _norm8_collage,
)
from app.services.collage_service import generate_wf_collage  # noqa: E402
from app.services.encuadre import (  # noqa: E402
    ENCUADRE_COMPLETA,
    ENCUADRE_MASCARA,
    ampliar,
    factor_de_ampliacion,
    recorte_como_dict,
    recorte_con_encuadre,
    recorte_de_mascara,
    recorte_del_job,
    recortar,
)
from app.services.overlay_service import (  # noqa: E402
    _normalize_to_8bit,
    generate_overlay,
    generate_pi_figure_png,
    generate_preview_png,
)
from app.services.segmentation_service import _write_preview  # noqa: E402


# Mismos polígonos que Etapa 5/8 (Paciente-999)
SEG_EXT = [(2, 2), (14, 2), (14, 14), (2, 14)]
SEG_INT = [(7, 7), (9, 7), (9, 9), (7, 9)]


# ── Helpers ──────────────────────────────────────────────────────────────────


def _mascara(forma, r0, r1, c0, c1):
    m = np.zeros(forma, bool)
    m[r0:r1, c0:c1] = True
    return m


def _sintetico(forma=(200, 200), seed=7):
    """Anatomía uint16 + máscara (filas 80:101, columnas 60:151) + mapa con NaN fuera."""
    rng = np.random.default_rng(seed)
    anatomia = rng.integers(0, 4096, forma, dtype=np.uint16)
    mascara = _mascara(forma, 80, 101, 60, 151)
    mapa = np.full(forma, np.nan, np.float32)
    mapa[mascara] = rng.uniform(100, 900, int(mascara.sum())).astype(np.float32)
    return anatomia, mascara, mapa


def _caja_sintetica(forma=(200, 200)):
    # 21 de alto × 91 de ancho → manda el ancho: round(91·1,6) = 146 de lado
    return recorte_de_mascara([_mascara(forma, 80, 101, 60, 151)], forma)


def _png(path):
    with Image.open(path) as im:
        return np.array(im)


# ── La caja ──────────────────────────────────────────────────────────────────


def test_la_caja_sigue_al_hueso_sin_piso():
    """
    Tres huesos de distinto tamaño en la misma imagen 256×256 (los tamaños
    reales del proyecto): cada uno tiene su PROPIA caja y ocupa lo mismo en la
    ventana (su eje mayor cabe con el 30 % de margen a cada lado).
    """
    forma = (256, 256)
    lados = {}
    for nombre, (h, w) in [("chico", (20, 23)), ("mediano", (21, 27)), ("piloto", (27, 23))]:
        caja = recorte_de_mascara([_mascara(forma, 100, 100 + h, 60, 60 + w)], forma)
        lado = caja[1] - caja[0]
        lados[nombre] = lado
        assert caja[3] - caja[2] == lado, "la caja es cuadrada"
        assert caja[0] <= 100 and caja[1] >= 100 + h, "encierra el hueso en alto"
        assert caja[2] <= 60 and caja[3] >= 60 + w, "encierra el hueso en ancho"
        assert 0.60 <= max(h, w) / lado <= 0.65, "mismo lugar en la ventana en los tres"
    assert lados == {"chico": 37, "mediano": 43, "piloto": 43}
    # Con el zoom a 512 px cada hueso se agranda con un factor distinto
    assert factor_de_ampliacion(37, 512) == 14
    assert factor_de_ampliacion(43, 512) == 12


def test_el_informe_conserva_su_piso_de_32_px():
    """El PDF sigue con su regla de siempre (caja mínima 51 px); la pantalla no."""
    from app.services.reporte_service import _recorte

    forma = (256, 256)
    chico = _mascara(forma, 100, 120, 60, 83)       # 20 × 23: bajo el piso
    caja_pdf = _recorte([chico], forma)
    assert caja_pdf[1] - caja_pdf[0] == 51
    assert caja_pdf == recorte_de_mascara([chico], forma, 0.30, 32)
    assert recorte_de_mascara([chico], forma) == (92, 129, 53, 90)


def test_caja_en_los_bordes_y_en_imagen_no_cuadrada():
    # Máscara pegada a la esquina superior izquierda: la caja no sale de la imagen
    assert recorte_de_mascara([_mascara((200, 300), 0, 3, 0, 3)], (200, 300)) == (0, 5, 0, 5)
    # Hueso que ya llena el alto: la caja no puede pasar de la imagen
    assert recorte_de_mascara([_mascara((200, 300), 10, 190, 120, 150)], (200, 300)) == (0, 200, 35, 235)
    # Imagen no cuadrada (120 × 300), hueso de 21 de alto × 41 de ancho: manda el ancho
    assert recorte_de_mascara([_mascara((120, 300), 50, 71, 100, 141)], (120, 300)) == (28, 94, 88, 154)


def test_caja_vacia_o_de_otra_forma_es_la_imagen_completa():
    forma = (64, 48)
    completa = (0, 64, 0, 48)
    assert recorte_de_mascara([np.zeros(forma, bool)], forma) == completa
    assert recorte_de_mascara([None], forma) == completa
    # Una máscara de otra forma no se mezcla con la imagen
    assert recorte_de_mascara([np.ones((32, 32), bool)], forma) == completa


def test_encuadre_completa_no_recorta():
    assert recorte_con_encuadre(Path("inexistente"), ENCUADRE_COMPLETA) is None


def test_factor_y_ampliacion_nearest():
    assert factor_de_ampliacion(256, 512) == 2
    assert factor_de_ampliacion(400, 512) == 1      # ya es mayor: no se reduce
    assert factor_de_ampliacion(0, 512) == 1

    a = np.arange(6, dtype=np.float32).reshape(2, 3)
    amp = ampliar(a, 3)
    assert amp.shape == (6, 9)
    for i in range(2):
        for j in range(3):
            assert (amp[i * 3:(i + 1) * 3, j * 3:(j + 1) * 3] == a[i, j]).all()
    rgb = np.zeros((2, 2, 3), np.uint8)
    rgb[0, 0] = (10, 20, 30)
    assert ampliar(rgb, 2)[1, 1].tolist() == [10, 20, 30]    # el color viaja con el píxel
    assert ampliar(a, 1) is a
    assert recortar(amp, (0, 6, 3, 9)).shape == (6, 6)
    assert recorte_como_dict((1, 2, 3, 4)) == {"y0": 1, "y1": 2, "x0": 3, "x1": 4}
    assert recorte_como_dict(None) is None


# ── Generadores: ningún píxel inventado ───────────────────────────────────────


def test_overlay_con_recorte_es_el_recorte_agrandado(tmp_path):
    anatomia, mascara, mapa = _sintetico()
    caja = _caja_sintetica()
    assert caja == (18, 164, 32, 178)
    lado = caja[1] - caja[0]
    factor = factor_de_ampliacion(lado, 512)
    assert (lado, factor) == (146, 4)

    entera = tmp_path / "entera.png"
    zoom = tmp_path / "zoom.png"
    generate_overlay(mapa, anatomia, mascara, entera, 0, 1000)
    generate_overlay(mapa, anatomia, mascara, zoom, 0, 1000, recorte=caja)

    full = _png(entera)
    assert full.shape == (200, 200, 3)
    with Image.open(zoom) as im:
        assert im.mode == "RGB"
        assert im.size == (lado * factor, lado * factor)
    assert np.array_equal(_png(zoom), ampliar(recortar(full, caja), factor))


def test_preview_del_mapa_con_recorte(tmp_path):
    _, mascara, mapa = _sintetico()
    caja = _caja_sintetica()
    completa = tmp_path / "preview_completa.png"
    zoom = tmp_path / "preview_zoom.png"
    assert generate_preview_png(mapa, mascara, completa) == completa
    assert generate_preview_png(mapa, mascara, zoom, recorte=caja) == zoom
    for p in (completa, zoom):
        assert p.is_file()
        with Image.open(p) as im:
            assert im.size[0] >= 250 and im.size[1] >= 250
    # La preview con zoom sólo tiene la caja: el hueso ocupa ~62 % del ancho del mapa
    with Image.open(zoom) as im:
        arr = np.array(im.convert("RGB"))
    assert (arr < 250).any(), "la preview no puede salir en blanco"


def test_figura_pi_con_recorte_bloques_exactos(tmp_path):
    """
    Figura de publicación: el mapa mide lado × factor píxeles exactos y cada
    bloque tiene el color de SU píxel —anatomía en gris fuera de la máscara,
    PI mezclado dentro— sin interpolación entre vecinos.
    """
    anatomia, mascara, mapa = _sintetico()
    caja = _caja_sintetica()
    lado = caja[1] - caja[0]
    factor = factor_de_ampliacion(lado, 1024)
    assert factor == 7
    out = tmp_path / "PI_figura.png"
    generate_pi_figure_png(
        mapa, anatomia, mascara, out, vmin=0, vmax=1000, alpha=0.65,
        te_corto_us=30, te_largo_us=12200, recorte=caja,
    )
    fig = _png(out)[..., :3]
    lado_px = lado * factor
    # Bandas de la figura: 6 px de margen izq./inf., 50 px de título arriba,
    # colorbar a la derecha (1,22 in) → el mapa ocupa un cuadrado exacto
    assert fig.shape == (lado_px + 56, lado_px + int((1.28 * 100) + 0.5), 3)
    mapa_px = fig[50:50 + lado_px, 6:6 + lado_px]

    gris8 = ampliar(recortar(_normalize_to_8bit(anatomia), caja), factor)
    masc = ampliar(recortar(mascara, caja), factor)
    cmap = matplotlib.colormaps["viridis"]

    def bloque(i, j):
        return mapa_px[i * factor:(i + 1) * factor, j * factor:(j + 1) * factor]

    # Fuera de la máscara, TODO el interior es el gris de su píxel, bloque a
    # bloque (±1 del redondeo de 8 bits). La fila y la columna más externas del
    # mapa llevan un degradado de ≤5 niveles con el que matplotlib suaviza el
    # borde de la imagen.
    dentro = slice(factor, lado_px - factor)
    fuera = ~masc[dentro, dentro]
    assert np.abs(
        mapa_px[dentro, dentro][fuera].astype(int)
        - gris8[dentro, dentro][fuera, None].astype(int)
    ).max() <= 1

    # Dentro de la máscara: todo el bloque es un solo color = PI + gris
    # mezclados (±2 del redondeo de 8 bits al componer)
    y0, _, x0, _ = caja
    for i, j in [(82 - y0, 70 - x0), (100 - y0, 120 - x0)]:
        p = mapa[y0 + i, x0 + j]
        color = np.array(cmap(np.clip((p - 0) / 1000, 0, 1))[:3])
        esperado = 0.65 * color * 255 + 0.35 * float(gris8[i * factor, j * factor])
        b = bloque(i, j)
        assert (b == b[0, 0]).all(), "el bloque es de un solo color"
        assert np.allclose(b[0, 0], esperado, atol=2.0)


def test_collage_con_recorte(tmp_path):
    forma = (200, 200)
    rng = np.random.default_rng(3)
    W = (rng.normal(size=forma) + 1j * rng.normal(size=forma)).astype(np.complex64) * 1000
    F = (rng.normal(size=forma) + 1j * rng.normal(size=forma)).astype(np.complex64) * 500
    df = rng.normal(5, 2, forma).astype(np.float32)
    R2s = rng.uniform(10, 60, forma).astype(np.float32)
    PDFF = rng.uniform(0, 100, forma).astype(np.float32)
    TE_s = np.array([30e-6, 12200e-6])
    caja = _caja_sintetica(forma)
    lado = caja[1] - caja[0]
    factor = factor_de_ampliacion(lado, 256)
    assert factor == 2

    completa_dir, zoom_dir = tmp_path / "completa", tmp_path / "zoom"
    p_c, r_c = generate_wf_collage(completa_dir, W, F, df, R2s, PDFF, TE_s)
    p_z, r_z = generate_wf_collage(zoom_dir, W, F, df, R2s, PDFF, TE_s, recorte=caja)

    panel = lado * factor
    with Image.open(p_c) as im:
        assert im.size == (600, 400)                      # 3 × 2 paneles de 200
    with Image.open(p_z) as im:
        assert im.size == (3 * panel, 2 * panel)
    collage = _png(p_z)

    # Primer panel (|W|): misma media mitad que la imagen completa recortada y
    # agrandada (el pie del panel lleva el rótulo, se evita)
    p8 = _norm8_collage(np.abs(W), 99.5)
    esperado = ampliar(recortar(p8, caja), factor)[:panel // 2]
    assert np.array_equal(collage[:panel // 2, :panel], esperado)

    texto = r_z.read_text(encoding="utf-8")
    assert "Encuadre: zoom en la máscara" in texto
    assert "filas 18:164, columnas 32:178" in texto
    assert f"Dimensiones de cada panel: {panel} × {panel}" in texto
    assert "Dimensiones de la imagen original: 200 × 200" in texto
    assert "Encuadre: imagen completa" in r_c.read_text(encoding="utf-8")


def test_preview_de_segmentacion_con_recorte(tmp_path):
    forma = (200, 200)
    base = np.random.default_rng(5).integers(0, 4096, forma, dtype=np.uint16)
    ext = [(60, 80), (150, 80), (150, 100), (60, 100)]
    inn = [(100, 85), (140, 85), (140, 95), (100, 95)]
    cortical = _mascara(forma, 80, 101, 60, 151) & ~_mascara(forma, 85, 96, 100, 141)
    caja = _caja_sintetica(forma)
    factor = factor_de_ampliacion(caja[1] - caja[0], 512)
    assert factor == 4

    completa, zoom = tmp_path / "completa.png", tmp_path / "zoom.png"
    _write_preview(completa, base, ext, inn, cortical)
    _write_preview(zoom, base, ext, inn, cortical, recorte=caja)

    full, z = _png(completa), _png(zoom)
    assert full.shape == (200, 200, 3)
    assert z.shape == (146 * factor, 146 * factor, 3)

    # Polígonos en rojo y amarillo
    rojos = (z[..., 0] == 255) & (z[..., 1] == 0) & (z[..., 2] == 0)
    amarillos = (z[..., 0] == 255) & (z[..., 1] == 255) & (z[..., 2] == 0)
    assert rojos.any() and amarillos.any()
    # El vértice (60, 80) es el CENTRO de su píxel: su bloque es el de la esquina
    # superior izquierda del anillo, y la línea pasa por el medio del bloque
    by, bx = (80 - caja[0]) * factor, (60 - caja[2]) * factor
    assert rojos[by + factor // 2, bx + factor // 2]

    # El sombreado del anillo es el de la imagen completa, bloque a bloque
    esperado = ampliar(recortar(full, caja), factor)
    for r, c in [(81, 70), (81, 130), (90, 62), (99, 120)]:
        fila, col = (r - caja[0]) * factor + factor // 2, (c - caja[2]) * factor + factor // 2
        assert z[fila, col].tolist() == esperado[fila, col].tolist()


# ── La caja de un job ────────────────────────────────────────────────────────


def test_la_caja_del_job_sale_de_la_segmentacion(build_job_path_fn):
    forma = (64, 64)
    seg_dir = build_job_path_fn("seg_20260101_000000_aaaa01", "2026-05-18", "160000_Paciente-999")
    seg_dir.mkdir(parents=True, exist_ok=True)
    np.save(seg_dir / "mask_cortical.npy", _mascara(forma, 2, 7, 2, 7))
    np.save(seg_dir / "mask_marrow.npy", np.zeros(forma, bool))

    job = build_job_path_fn("t2_20260101_000000_bbbb01", "2026-05-18", "160000_Paciente-999")
    job.mkdir(parents=True, exist_ok=True)
    # Los píxeles del mapa están en OTRO lado que la segmentación
    np.save(job / "valid_mask.npy", _mascara(forma, 10, 15, 40, 61))

    def refs(ref):
        (job / "metadata.json").write_text(json.dumps({"refs": {"segmentation_ref": ref}}))

    refs("seg_20260101_000000_aaaa01")
    assert recorte_del_job(job) == (0, 8, 0, 8), "manda la segmentación"

    # La segmentación existe pero está vacía: tampoco hay nada que encuadrar en ella
    np.save(seg_dir / "mask_cortical.npy", np.zeros(forma, bool))
    assert recorte_del_job(job) == (0, 34, 30, 64), "replica en los píxeles del mapa"
    np.save(seg_dir / "mask_cortical.npy", _mascara(forma, 2, 7, 2, 7))

    refs("seg_20260101_000000_zzzzzz")            # la segmentación ya no existe
    assert recorte_del_job(job) == (0, 34, 30, 64), "replica en los píxeles del mapa"

    # Y si los propios píxeles tampoco tienen señal: nada que encuadrar
    np.save(job / "valid_mask.npy", np.zeros(forma, bool))
    assert recorte_del_job(job) is None

    (job / "valid_mask.npy").unlink()
    assert recorte_del_job(job) is None           # nada que encuadrar → imagen completa


def test_la_caja_de_una_separacion_sin_segmentacion(build_job_path_fn):
    """Separación agua/grasa sin segmentación registrada: caja por la señal del propio job."""
    forma = (64, 64)
    job = build_job_path_fn("wf_20260101_000000_dddd01", "2026-05-18", "160000_Paciente-999")
    job.mkdir(parents=True, exist_ok=True)
    W = np.zeros(forma, np.complex64)
    W[20:30, 20:40] = 1000 + 500j
    np.save(job / "water_complex.npy", W)
    np.save(job / "df_hz.npy", np.zeros(forma, np.float32))
    assert recorte_del_job(job) == (9, 41, 14, 46)
    np.save(job / "water_complex.npy", np.zeros(forma, np.complex64))
    assert recorte_del_job(job) is None


# ── Jobs y rutas (fantasma 16×16 de Paciente-999) ────────────────────────────


@pytest.fixture(scope="module")
def job_t2(client):
    """Crea una segmentación y lanza un mapa T2 sobre Paciente-999; devuelve (seg_id, t2_id)."""
    r_seg = client.post(
        "/api/v1/segmentation/cortical",
        json={
            "date": "2026-05-18",
            "folder": "160000_Paciente-999",
            "algorithm": "cs",
            "image_type": "magnitude",
            "reference_te_us": 50,
            "polygon_external": SEG_EXT,
            "polygon_internal": SEG_INT,
        },
    )
    assert r_seg.status_code in (200, 201), r_seg.text
    seg_id = r_seg.json()["segmentation_id"]

    r_t2 = client.post(
        "/api/v1/t2-map/no-separation",
        json={
            "date": "2026-05-18",
            "folder": "160000_Paciente-999",
            "algorithm": "cs",
            "image_type": "magnitude",
            "segmentation_id": seg_id,
            "modelo": "mono",
            "threshold_snr": 3.0,
        },
    )
    job_id = r_t2.json()["job_id"]
    deadline = time.time() + 30
    while time.time() < deadline:
        r = client.get(f"/api/v1/t2-map/{job_id}")
        if r.json()["status"] == "COMPLETED":
            break
        time.sleep(0.1)
    return seg_id, job_id


def _meta(job):
    return json.loads((job / "metadata.json").read_text(encoding="utf-8"))


def test_job_nuevo_sale_encuadrado_y_lo_registra(client, job_t2, find_job_dir):
    seg_id, t2_id = job_t2
    job = find_job_dir(t2_id)
    # En el fantasma la caja es la imagen completa (12 px de hueso en 16: con
    # margen se pasa del borde) agrandada ×32 → 512 px
    assert _meta(job)["imagenes"] == {
        "encuadre": ENCUADRE_MASCARA, "recorte": {"y0": 0, "y1": 16, "x0": 0, "x1": 16},
    }
    assert (job / "T2_map.png").is_file()
    with Image.open(job / "T2_overlay.png") as im:
        assert im.mode == "RGB" and im.size == (512, 512)

    seg = find_job_dir(seg_id)
    assert _meta(seg)["preview"] == {
        "encuadre": ENCUADRE_MASCARA, "recorte": {"y0": 0, "y1": 16, "x0": 0, "x1": 16},
    }
    with Image.open(seg / "preview.png") as im:
        assert im.size == (512, 512)


def test_overlay_por_defecto_en_mascara_y_completa(client, job_t2, find_job_dir):
    _, t2_id = job_t2
    job = find_job_dir(t2_id)
    caja = {"y0": 0, "y1": 16, "x0": 0, "x1": 16}

    r = client.post(f"/api/v1/t2-map/{t2_id}/overlay", json={})
    assert r.status_code == 200, r.text
    assert r.json()["params"]["encuadre"] == ENCUADRE_MASCARA
    with Image.open(job / "T2_overlay.png") as im:
        assert im.size == (512, 512)
    assert _meta(job)["overlay_params"]["encuadre"] == ENCUADRE_MASCARA
    # El encuadre de las imágenes del mapa queda registrado (la vista previa
    # T2_map.png se rehace con el mismo).
    assert _meta(job)["imagenes"] == {"encuadre": "mascara", "recorte": caja}
    assert (job / "T2_map.png").is_file()

    r = client.post(f"/api/v1/t2-map/{t2_id}/overlay", json={"encuadre": "completa"})
    assert r.status_code == 200, r.text
    assert r.json()["params"]["encuadre"] == ENCUADRE_COMPLETA
    with Image.open(job / "T2_overlay.png") as im:
        assert im.size == (16, 16)
    assert _meta(job)["overlay_params"]["encuadre"] == ENCUADRE_COMPLETA
    assert _meta(job)["imagenes"] == {"encuadre": "completa", "recorte": None}


@pytest.mark.parametrize("ruta", ["overlay", "pi-overlay"])
def test_encuadre_invalido_422(client, job_t2, ruta):
    _, t2_id = job_t2
    body = {"encuadre": "zoom"}
    if ruta == "pi-overlay":
        body.update({"te_corto_us": 30, "te_largo_us": 1900})
    r = client.post(f"/api/v1/t2-map/{t2_id}/{ruta}", json=body)
    assert r.status_code == 422, r.text


def test_pi_por_defecto_en_mascara_y_completa(client, job_t2, find_job_dir):
    _, t2_id = job_t2
    job = find_job_dir(t2_id)
    tes = {"te_corto_us": 30, "te_largo_us": 1900}

    r = client.post(f"/api/v1/t2-map/{t2_id}/pi-overlay", json=tes)
    assert r.status_code == 200, r.text
    assert r.json()["params"]["encuadre"] == ENCUADRE_MASCARA
    with Image.open(job / "PI_overlay.png") as im:
        assert im.size == (512, 512)
    assert _meta(job)["pi"]["encuadre"] == ENCUADRE_MASCARA
    # La figura de publicación conserva su tamaño (mapa de ~1024 px)
    with Image.open(job / "PI_figura.png") as im:
        assert im.size[0] >= 1024 and im.size[1] >= 1024

    r = client.post(f"/api/v1/t2-map/{t2_id}/pi-overlay", json={**tes, "encuadre": "completa"})
    assert r.status_code == 200, r.text
    assert r.json()["params"]["encuadre"] == ENCUADRE_COMPLETA
    with Image.open(job / "PI_overlay.png") as im:
        assert im.size == (16, 16)
    assert _meta(job)["pi"]["encuadre"] == ENCUADRE_COMPLETA


def test_stats_devuelve_la_caja_y_como_esta_pintado_el_mapa(client, job_t2, find_job_dir):
    _, t2_id = job_t2
    find_job_dir(t2_id)
    client.post(f"/api/v1/t2-map/{t2_id}/overlay", json={})

    r = client.get(f"/api/v1/t2-map/{t2_id}/stats")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["recorte_mascara"] == {"y0": 0, "y1": 16, "x0": 0, "x1": 16}
    assert body["overlay_params"]["encuadre"] == ENCUADRE_MASCARA


def test_mapa_anterior_al_encuadre_se_lee_como_imagen_completa(client, job_t2, find_job_dir):
    """
    Un mapa calculado antes del encuadre no tiene `imagenes`, ni
    `overlay_params`, ni el encuadre del PI: su imagen está completa y así se
    reporta —la interfaz lo vuelve a pintar en la máscara al abrirlo—.
    """
    _, t2_id = job_t2
    job = find_job_dir(t2_id)
    meta_path = job / "metadata.json"
    original = meta_path.read_text(encoding="utf-8")
    meta = json.loads(original)
    client.post(f"/api/v1/t2-map/{t2_id}/pi-overlay", json={"te_corto_us": 30, "te_largo_us": 1900})
    meta = _meta(job)
    for clave in ("imagenes", "overlay_params"):
        meta.pop(clave, None)
    meta["pi"].pop("encuadre", None)
    meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    try:
        r = client.get(f"/api/v1/t2-map/{t2_id}/pi-info")
        assert r.status_code == 200, r.text
        assert r.json()["pi_previo"]["params"]["encuadre"] == ENCUADRE_COMPLETA

        r = client.get(f"/api/v1/t2-map/{t2_id}/stats")
        assert r.status_code == 200, r.text
        body = r.json()
        # Nunca repintado: los parámetros son los del cálculo, sin encuadre
        assert body["overlay_params"] == {
            "vmin_us": meta["stats"]["vmin_us"],
            "vmax_us": meta["stats"]["vmax_us"],
            "colormap": "viridis",
            "alpha": 0.65,
            "base_te_us": None,
            "encuadre": None,
        }
        assert body["recorte_mascara"] == {"y0": 0, "y1": 16, "x0": 0, "x1": 16}
    finally:
        meta_path.write_text(original, encoding="utf-8")


def test_pi_previo_con_encuadre_guardado(client, job_t2, find_job_dir):
    _, t2_id = job_t2
    job = find_job_dir(t2_id)
    client.post(f"/api/v1/t2-map/{t2_id}/pi-overlay", json={"te_corto_us": 30, "te_largo_us": 1900})
    assert _meta(job)["pi"]["encuadre"] == ENCUADRE_MASCARA
    r = client.get(f"/api/v1/t2-map/{t2_id}/pi-info")
    assert r.json()["pi_previo"]["params"]["encuadre"] == ENCUADRE_MASCARA
    # Un valor guardado que no sea uno de los dos encuadres no se propaga
    meta = _meta(job)
    meta["pi"]["encuadre"] = "zoom"
    (job / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")
    r = client.get(f"/api/v1/t2-map/{t2_id}/pi-info")
    assert r.json()["pi_previo"]["params"]["encuadre"] == ENCUADRE_COMPLETA


def test_collage_regenerado_toma_la_caja_del_job(client, build_job_path_fn):
    forma = (64, 64)
    job = build_job_path_fn("wf_20260101_000000_cccc01", "2026-05-18", "160000_Paciente-999")
    job.mkdir(parents=True, exist_ok=True)
    W = np.zeros(forma, np.complex64)
    W[20:30, 20:40] = 1000 + 500j
    F = np.zeros(forma, np.complex64)
    F[20:30, 20:40] = 300 - 100j
    np.save(job / "water_complex.npy", W)
    np.save(job / "fat_complex.npy", F)
    np.save(job / "df_hz.npy", np.zeros(forma, np.float32))
    np.save(job / "R2s_s_inv.npy", np.full(forma, 20.0, np.float32))
    np.save(job / "PDFF_percent.npy", np.full(forma, 50.0, np.float32))
    (job / "metadata.json").write_text(
        json.dumps({"input": {"te_us_list": [50, 100, 200]}}), encoding="utf-8",
    )

    r = client.post("/api/v1/wf-separation/wf_20260101_000000_cccc01/collage")
    assert r.status_code == 200, r.text
    # Sin segmentación registrada: caja por la señal del job (20 px de ancho →
    # lado 32, ×8 = 256 por panel)
    with Image.open(job / "collage_wf.png") as im:
        assert im.size == (768, 512)
    resumen = (job / "collage_wf_resumen.txt").read_text(encoding="utf-8")
    assert "Encuadre: zoom en la máscara" in resumen
    assert "filas 9:41, columnas 14:46" in resumen
    # La URL que devuelve es la ruta real del job en disco (layout jerárquico),
    # y el encuadre con que quedó pintado se registra en la metadata.
    cuerpo = r.json()
    assert cuerpo["encuadre"] == "mascara"
    assert cuerpo["recorte"] == {"y0": 9, "y1": 41, "x0": 14, "x1": 46}
    assert cuerpo["collage_url"].endswith(
        "160000_Paciente-999/wf_20260101_000000_cccc01/collage_wf.png"
    ), cuerpo["collage_url"]
    assert _meta(job)["collage"] == {
        "encuadre": "mascara", "recorte": {"y0": 9, "y1": 41, "x0": 14, "x1": 46},
    }

    # Con «completa» cada panel es la imagen entera (64 px, ×4 = 256).
    r = client.post(
        "/api/v1/wf-separation/wf_20260101_000000_cccc01/collage",
        json={"encuadre": "completa"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["recorte"] is None
    resumen = (job / "collage_wf_resumen.txt").read_text(encoding="utf-8")
    assert "Encuadre: imagen completa" in resumen
    assert _meta(job)["collage"] == {"encuadre": "completa", "recorte": None}

    r = client.post(
        "/api/v1/wf-separation/wf_20260101_000000_cccc01/collage",
        json={"encuadre": "zoom"},
    )
    assert r.status_code == 422


def test_la_vista_previa_de_una_segmentacion_se_rehace_con_el_encuadre(
    client, job_t2, find_job_dir,
):
    """Una segmentación anterior al encuadre (vista previa completa) se rehace
    con zoom sin tocar sus máscaras; y se puede volver a la imagen completa."""
    seg_id, _ = job_t2
    job = find_job_dir(seg_id)
    mascaras = [(job / n).read_bytes() for n in ("mask_cortical.npy", "mask_marrow.npy")]
    meta = _meta(job)
    areas = meta["areas_px"]
    meta["preview"] = {"encuadre": "completa", "recorte": None}   # como antes del encuadre
    (job / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")

    # Sin body el encuadre es «mascara»
    r = client.post(f"/api/v1/segmentation/{seg_id}/preview")
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["segmentation_id"] == seg_id
    assert cuerpo["encuadre"] == "mascara"
    assert cuerpo["recorte"] == {"y0": 0, "y1": 16, "x0": 0, "x1": 16}
    assert cuerpo["preview_url"].endswith(f"{seg_id}/preview.png")
    with Image.open(job / "preview.png") as im:
        assert im.size == (512, 512)
    assert _meta(job)["preview"] == {
        "encuadre": "mascara", "recorte": {"y0": 0, "y1": 16, "x0": 0, "x1": 16},
    }
    assert _meta(job)["areas_px"] == areas
    assert mascaras == [(job / n).read_bytes() for n in ("mask_cortical.npy", "mask_marrow.npy")]

    r = client.post(f"/api/v1/segmentation/{seg_id}/preview", json={"encuadre": "completa"})
    assert r.status_code == 200, r.text
    assert r.json()["recorte"] is None
    with Image.open(job / "preview.png") as im:
        assert im.size == (16, 16)
    assert _meta(job)["preview"] == {"encuadre": "completa", "recorte": None}

    r = client.post(f"/api/v1/segmentation/{seg_id}/preview", json={"encuadre": "zoom"})
    assert r.status_code == 422
    assert client.post("/api/v1/segmentation/seg_malo/preview").status_code == 400
    assert client.post(
        "/api/v1/segmentation/seg_20260101_000000_eeeeee/preview"
    ).status_code == 404


def test_vista_previa_avisa_si_la_imagen_de_referencia_ya_no_existe(
    client, build_job_path_fn,
):
    job = build_job_path_fn("seg_20260101_000000_ffffff", "2026-05-18", "999999_Paciente-999")
    job.mkdir(parents=True, exist_ok=True)
    meta = {
        "input": {
            "date": "2026-05-18", "folder": "999999_Paciente-999", "algoritmo": "cs",
            "image_type": "magnitude", "reference_png": "meas_TE50us.png",
        },
        "polygons": {"polygon_external": SEG_EXT, "polygon_internal": SEG_INT},
    }
    (job / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")
    r = client.post("/api/v1/segmentation/seg_20260101_000000_ffffff/preview")
    assert r.status_code == 409, r.text
    assert "No se pudo leer la imagen de referencia" in r.json()["detail"]

    # Sin el dato de dónde salir para rehacerla, se dice cuál falta.
    meta["input"] = {"date": "2026-05-18"}
    (job / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")
    r = client.post("/api/v1/segmentation/seg_20260101_000000_ffffff/preview")
    assert r.status_code == 400, r.text
    assert "folder" in r.json()["detail"]
