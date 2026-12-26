"""
Tests del método PERPENDICULAR de grosor cortical (método de test.m) — Etapa 0
del runbook grosor-cortical-perpendicular.md.

Corren sin servidor (núcleo puro + bandas sintéticas + un job sintético en un
directorio temporal):
    python tests-code/test_thickness_perpendicular.py   (runner propio, sin pytest)
    pytest tests-code/test_thickness_perpendicular.py   (si hay pytest)

Prueba dorada (opcional, gated): con SEG_PERP_DICOM_DIR apuntando a la carpeta
con los `.dcm` de la cohorte se reproduce, con el muestreo literal de test.m,
los cuatro valores de MATLAB (media ± DE anotadas a 3 decimales en las figuras
de test.m). Si además está SEG_PERP_MAT_DIR (o existe `../resultados` junto a
los .dcm) se compara perfil a perfil con los `dist` / `dist_ref` de los
`<id>_dist.mat` / `<id>_dist2.mat`. Sin la variable se omite con SKIP.
"""

import json
import math
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2
import numpy as np

from app.schemas.thickness import (
    Center,
    PerpendicularParams,
    PerpendicularRequest,
    Roi,
)
from app.services import perpendicular_service as ps


# ── Sintéticos ────────────────────────────────────────────────────────────────

SP = (0.3, 0.3)            # mm/px isotrópico
BANDA_PX = 12.0            # grosor verdadero de la banda → 3,6 mm
ROI = (60, 60, 140, 140)   # rectángulo de trabajo en una imagen 200×200
THR_SINTETICO = 410.0      # nivel medio de la banda de dos niveles (20 / 800)


def banda(angulo_deg: float, grosor_px: float = BANDA_PX, n: int = 200):
    """Imagen con una banda oscura (20) de grosor `grosor_px` sobre fondo claro
    (800). El borde es una rampa lineal de 1 px centrada en el borde verdadero
    (volumen parcial, como en una imagen real); su nivel medio es
    THR_SINTETICO. La normal forma `angulo_deg` con el eje x (y crece hacia
    abajo). Devuelve (img, semilla): la semilla es un píxel claro a 6 px del
    borde de la banda, del lado de donde viene la normal."""
    yy, xx = np.mgrid[0:n, 0:n].astype(float)
    c = (n - 1) / 2.0
    th = np.radians(angulo_deg)
    # distancia al plano medio de la banda (coordenada sobre la normal, en valor absoluto)
    d = np.abs((xx - c) * np.cos(th) + (yy - c) * np.sin(th))
    medio = grosor_px / 2.0
    img = np.where(
        d <= medio - 0.5, 20.0,
        np.where(d >= medio + 0.5, 800.0, 20.0 + (d - (medio - 0.5)) * 780.0))
    seed = (int(round(c - math.cos(th) * (grosor_px / 2.0 + 6.0))),
            int(round(c - math.sin(th) * (grosor_px / 2.0 + 6.0))))
    return img.astype(np.float32), seed


def P(**kw) -> PerpendicularParams:
    """Parámetros con el umbral del nivel medio de la banda sintética: el grosor
    medido es la distancia entre los cruces DEL UMBRAL, así que sólo con el
    nivel medio da exactamente el grosor verdadero (ver
    test_umbral_cerca_del_nivel_oscuro_recorta)."""
    kw.setdefault("thr", THR_SINTETICO)
    return PerpendicularParams(**kw)


def medir(img, seed, roi=ROI, spacing=SP, **kw):
    params = kw.pop("params", P())
    return ps.measure_core(img, roi, seed, kw.pop("limit_a", None), kw.pop("limit_b", None),
                           params, spacing, **kw)


def espera_error(fn, texto: str):
    try:
        fn()
    except ps.PerpendicularGeometryError as e:
        assert texto in str(e), f"el mensaje '{e}' no contiene '{texto}'"
        return str(e)
    raise AssertionError("se esperaba PerpendicularGeometryError")


# ── Precisión con bandas de grosor conocido ──────────────────────────────────

def test_banda_vertical_0_grados():
    img, seed = banda(0)
    r = medir(img, seed)
    assert r.frame == ps.FRAME_ROWS, r.frame
    assert r.profiles and all(p.status == ps.STATUS_VALID for p in r.profiles), \
        [p.status for p in r.profiles if p.status != ps.STATUS_VALID][:5]
    assert abs(r.headline.value_mm - 3.6) <= 0.05, r.headline.value_mm
    assert r.headline.std_mm is not None and r.headline.std_mm <= 0.02, r.headline.std_mm
    # borde vertical: la perpendicular de test.m (−1/B1, 1) no está definida
    assert not r.replica.available and "pendiente" in r.replica.reason, r.replica.reason
    assert any("Réplica exacta" in w for w in r.warnings)


def test_banda_30_grados_b1_negativo():
    """Geometría de test.m: el borde baja hacia la derecha (B1 < 0)."""
    img, seed = banda(30)
    r = medir(img, seed)
    assert r.frame == ps.FRAME_ROWS
    assert abs(r.headline.value_mm - 3.6) <= 0.1, r.headline.value_mm
    assert r.replica.available, r.replica.reason
    # la perpendicular de test.m, (−1/B1, 1), ES la normal de la banda → mide el
    # grosor verdadero; su muestreo por filas enteras cuantiza cada cruce
    rep = r.replica.stats.value_mm
    assert abs(rep - 3.6) <= SP[0], rep
    assert r.replica.n_valid == len(r.profiles), (r.replica.n_valid, len(r.profiles))


def test_banda_menos30_grados_b1_positivo():
    """Espejo de la anterior: B1 > 0. El sub-píxel mide igual; test.m no serviría."""
    img, seed = banda(-30)
    r = medir(img, seed)
    assert r.frame == ps.FRAME_ROWS
    assert abs(r.headline.value_mm - 3.6) <= 0.1, r.headline.value_mm
    assert not r.replica.available, "con B1 > 0 la perpendicular de test.m sale de la banda"


def test_banda_horizontal_90_grados():
    """Borde horizontal: el rastreo debe pasar a columna por columna."""
    img, seed = banda(90)
    r = medir(img, seed)
    assert r.frame == ps.FRAME_COLS, r.frame
    assert abs(r.headline.value_mm - 3.6) <= 0.05, r.headline.value_mm
    # los límites del tramo son columnas (eje x) y cubren el rectángulo
    assert r.limit_a == ROI[0] and r.limit_b == ROI[2], (r.limit_a, r.limit_b)


def test_banda_menos90():
    img, seed = banda(-90)
    r = medir(img, seed)
    assert r.frame == ps.FRAME_COLS
    assert abs(r.headline.value_mm - 3.6) <= 0.05, r.headline.value_mm


def test_barrido_de_angulos():
    """Grosor recuperado en todo el cuadrante: error ≤ 0,1 mm (criterio Etapa 0)."""
    peores = []
    for ang in (-80, -60, -45, -30, -15, 0, 15, 30, 45, 60, 80, 100, 135, 180, -135):
        img, seed = banda(ang)
        r = medir(img, seed)
        validos = [p.thickness_mm for p in r.profiles if p.status == ps.STATUS_VALID]
        err = abs(r.headline.value_mm - 3.6)
        assert len(validos) >= 10, (ang, len(validos))
        assert max(abs(v - 3.6) for v in validos) <= 0.1, (ang, min(validos), max(validos))
        assert err <= 0.1, (ang, r.headline.value_mm)
        peores.append((ang, round(float(err), 4)))
    # sin advertencias de descarte: la banda es limpia en todos los ángulos
    print("      error máximo por ángulo:", peores)


def test_umbral_cerca_del_nivel_oscuro_recorta():
    """El grosor es la distancia entre los cruces DEL UMBRAL. En una banda de dos
    niveles (20 / 800) la interpolación reparte el salto a lo largo de un píxel:
    con thr = 100 (pegado al oscuro) cada cruce entra 0,4 px → 11,2 px en vez
    de 12; con el nivel medio da los 12 y con 700 se sale 0,37 px por lado.
    En una imagen real el umbral decide qué isointensidad se llama «borde»."""
    img, seed = banda(0)

    def px(r):
        return float(np.mean([p.thickness_px for p in r.profiles if p.thickness_px is not None]))

    bajo = medir(img, seed, params=P(thr=100.0))
    medio = medir(img, seed)
    alto = medir(img, seed, params=P(thr=700.0))
    assert abs(px(bajo) - 11.205) < 0.02, px(bajo)
    assert abs(px(medio) - 12.0) < 0.02, px(medio)
    assert abs(px(alto) - 12.744) < 0.02, px(alto)
    assert px(bajo) < px(medio) < px(alto)


def test_espaciado_anisotropo():
    """Cada eje convierte con SU mm/px: 12 px son 3,0 mm en x y 6,0 mm en y."""
    img, seed = banda(0)
    r = medir(img, seed, spacing=(0.5, 0.25))
    assert abs(r.headline.value_mm - 3.0) <= 0.05, r.headline.value_mm
    img, seed = banda(90)
    r = medir(img, seed, spacing=(0.5, 0.25))
    assert abs(r.headline.value_mm - 6.0) <= 0.1, r.headline.value_mm
    # diagonal: la normal se calcula en mm, no en píxeles
    img, seed = banda(30)
    r = medir(img, seed, spacing=(0.5, 0.25))
    # grosor verdadero a lo largo de la normal: banda definida en píxeles →
    # distancia entre los planos |d| < 6 medida con la métrica anisótropa
    nx, ny = math.cos(math.radians(30)), math.sin(math.radians(30))
    esperado = 12.0 / math.hypot(nx / 0.25, ny / 0.5)
    assert abs(r.headline.value_mm - esperado) <= 0.1, (r.headline.value_mm, esperado)


def test_limites_del_tramo():
    img, seed = banda(0)
    todo = medir(img, seed)
    assert (todo.limit_a, todo.limit_b) == (ROI[1], ROI[3])
    assert len(todo.profiles) == ROI[3] - ROI[1] + 1
    parte = medir(img, seed, limit_a=100, limit_b=120)
    assert (parte.limit_a, parte.limit_b) == (100, 120)
    assert len(parte.profiles) == 21 and parte.profiles[0].edge_y == 100
    # límites invertidos se ordenan; fuera del rastro se recortan al rastro
    inv = medir(img, seed, limit_a=120, limit_b=100)
    assert (inv.limit_a, inv.limit_b) == (100, 120)
    rec = medir(img, seed, limit_a=0, limit_b=90)
    assert (rec.limit_a, rec.limit_b) == (ROI[1], 90)
    espera_error(lambda: medir(img, seed, limit_a=100), "los dos límites")
    espera_error(lambda: medir(img, seed, limit_a=100, limit_b=100), "una sola línea")


def test_salto_max_detiene_el_rastreo():
    """La banda se desplaza 40 px de golpe: el borde no puede seguir y el
    rastreo se corta con su motivo (nunca sigue en silencio)."""
    img, seed = banda(0)
    img[60:100, 94:106] = 800.0       # arriba de la fila 100 la banda desaparece…
    img[60:100, 134:146] = 20.0       # …y reaparece 40 px más a la derecha
    r = medir(img, seed)              # semilla en (88, 100): justo en la fila del salto
    assert r.stop_before is not None and "salta" in r.stop_before, r.stop_before
    assert r.traced_from == 100 and r.traced_to == ROI[3], (r.traced_from, r.traced_to)
    assert any("se cortó" in w for w in r.warnings)
    assert abs(r.headline.value_mm - 3.6) <= 0.05


def test_borde_que_se_aleja_no_atrapa_el_rastreo():
    """La banda se ensancha de golpe 6 px hacia el lado claro: el borde de la
    línea anterior quedó dentro de lo oscuro. test.m ahí avanza 1 px por línea
    (escalera falsa dentro de la banda); aquí se retrocede hasta el borde real
    en la misma línea. Si se aleja más que `salto_max`, el rastreo se corta."""
    img, seed = banda(0)
    img[110:ROI[3] + 1, 88:94] = 20.0   # desde la fila 110 la banda empieza 6 px antes
    r = medir(img, seed)
    assert r.stop_before is None and r.stop_after is None, (r.stop_before, r.stop_after)
    assert all(p.edge_x == (87 if p.edge_y >= 110 else 93) for p in r.profiles), \
        sorted({(p.edge_y, p.edge_x) for p in r.profiles if 108 <= p.edge_y <= 112})

    def grosores(desde, hasta):
        return [p.thickness_mm for p in r.profiles
                if desde <= p.edge_y < hasta and p.status == ps.STATUS_VALID]

    # lejos del escalón cada tramo mide su grosor verdadero (el escalón en sí
    # inclina las normales locales: esos perfiles no se exigen)
    fino, grueso = grosores(ROI[1], 104), grosores(116, ROI[3] + 1)
    assert len(fino) == 44 and all(abs(v - 3.6) < 0.02 for v in fino), (len(fino), fino[:3])
    assert len(grueso) == 25 and all(abs(v - 5.4) < 0.02 for v in grueso), (len(grueso), grueso[:3])
    # 20 px de golpe (> salto_max = 15): corte con su motivo, sin seguir en silencio
    img, seed = banda(0)
    img[110:ROI[3] + 1, 74:94] = 20.0
    r2 = medir(img, seed)
    assert r2.stop_after is not None and "retrocede" in r2.stop_after, r2.stop_after
    assert r2.traced_from == ROI[1] and r2.traced_to == 109, (r2.traced_from, r2.traced_to)
    assert any("se cortó" in w for w in r2.warnings)


def test_rastreo_se_corta_al_terminar_la_banda():
    """La banda termina dentro del rectángulo: el rastreo se corta con su
    motivo en ese lado y del otro llega hasta el borde del rectángulo."""
    img, seed = banda(0)
    img[120:141, 94:106] = 800.0        # la banda existe sólo hasta la fila 119
    r = medir(img, seed)
    assert r.stop_after is not None and "píxel oscuro" in r.stop_after, r.stop_after
    assert r.stop_before is None
    assert r.traced_to == 119
    assert any("se cortó" in w for w in r.warnings)
    assert len(r.profiles) == 60 and abs(r.headline.value_mm - 3.6) <= 0.05


def test_perfiles_fuera_de_rango():
    img, seed = banda(0, grosor_px=4.0)     # 1,2 mm
    r = medir(img, seed, params=P(min_mm=2.0, max_mm=7.0))
    assert all(p.status == ps.STATUS_RANGE for p in r.profiles)
    assert all("fuera del rango" in p.reason for p in r.profiles)
    assert r.headline.value_mm is None and r.headline.n == 0
    assert not any(p.in_statistic for p in r.profiles)
    assert any("fuera de" in w for w in r.warnings)


def test_borde_atipico():
    """Un blob oscuro pegado a la banda desvía el borde en 5 filas: esos
    perfiles quedan marcados como atípicos y no entran en la estadística."""
    img, seed = banda(0)
    img[95:100, 89:94] = 20.0              # el primer oscuro salta de la col 94 a la 89
    r = medir(img, seed)
    atipicos = [p for p in r.profiles if p.status == ps.STATUS_OUTLIER]
    assert len(atipicos) == 5, [(p.index, p.status) for p in r.profiles if p.status != ps.STATUS_VALID]
    assert all("residuo" in p.reason for p in atipicos)
    # los vecinos NO se contaminan: su normal se ajusta sin los puntos corridos
    assert all(p.status == ps.STATUS_VALID for p in r.profiles if p.status != ps.STATUS_OUTLIER)
    assert abs(r.headline.value_mm - 3.6) <= 0.01, r.headline.value_mm
    assert r.headline.std_mm is not None and r.headline.std_mm <= 0.01, r.headline.std_mm
    # el atípico sí tiene medida (aquí mide el blob pegado a la banda), pero queda fuera
    for p in atipicos:
        assert p.thickness_mm is not None and p.thickness_mm > 4.0, p.thickness_mm
        assert not p.in_statistic


def test_estadisticas():
    """«N menores» toma exactamente los N más finos; la mediana es la mediana;
    la elegida manda en el titular y en la marca `in_statistic`."""
    img, seed = banda(20)
    r = medir(img, seed, params=P(statistic="n_smallest", n_smallest=5))
    vals = sorted(p.thickness_mm for p in r.profiles if p.status == ps.STATUS_VALID)
    assert r.stats["n_smallest"].n == 5 and len(r.stats["n_smallest"].members) == 5
    assert abs(r.stats["n_smallest"].value_mm - float(np.mean(vals[:5]))) <= 1e-3
    assert abs(r.stats["median"].value_mm - float(np.median(vals))) <= 1e-3
    assert r.headline.statistic == "n_smallest"
    assert abs(r.headline.value_mm - r.stats["n_smallest"].value_mm) <= 1e-9
    assert sum(p.in_statistic for p in r.profiles) == 5
    r2 = medir(img, seed, params=P(statistic="median"))
    assert abs(r2.headline.value_mm - float(np.median(vals))) <= 1e-3
    assert r2.headline.std_mm is None
    assert all(p.in_statistic for p in r2.profiles if p.status == ps.STATUS_VALID)


def test_muestreo_replica_como_principal():
    img, seed = banda(30)
    r = medir(img, seed, params=P(sampling="replica", statistic="n_smallest"))
    assert all(p.thickness_mm is not None for p in r.profiles)
    assert r.replica.available and r.replica.stats is not None
    assert abs(r.headline.value_mm - r.replica.stats.value_mm) <= 1e-9
    assert 2.9 <= r.headline.value_mm <= 4.5, r.headline.value_mm
    # con B1 > 0 la réplica se rechaza con motivo y sugiere el sub-píxel
    img, seed = banda(-30)
    espera_error(
        lambda: medir(img, seed, params=P(sampling="replica")),
        "réplica exacta")


def banda_ondulada(angulo_deg: float, amplitud_px: float = 1.5, onda: float = 0.15):
    """Como banda(), con el borde ondulado a lo largo de su dirección (amplitud
    pequeña: ningún punto queda «atípico»). Así la normal local de cada punto se
    aparta de la de la recta ajustada del tramo."""
    n = 200
    yy, xx = np.mgrid[0:n, 0:n].astype(float)
    c = (n - 1) / 2.0
    th = math.radians(angulo_deg)
    d = (xx - c) * math.cos(th) + (yy - c) * math.sin(th)       # sobre la normal
    t = -(xx - c) * math.sin(th) + (yy - c) * math.cos(th)      # a lo largo del borde
    medio = BANDA_PX / 2.0
    d = np.abs(d - amplitud_px * np.sin(onda * t))
    img = np.where(
        d <= medio - 0.5, 20.0,
        np.where(d >= medio + 0.5, 800.0, 20.0 + (d - (medio - 0.5)) * 780.0))
    seed = (int(round(c - math.cos(th) * (BANDA_PX / 2.0 + 6.0))),
            int(round(c - math.sin(th) * (BANDA_PX / 2.0 + 6.0))))
    return img.astype(np.float32), seed


def test_replica_dibuja_sobre_la_linea_muestreada():
    """Con la réplica, los cruces y los extremos de cada perfil van sobre la línea
    que se MUESTREÓ (perpendicular a la recta ajustada del tramo), digan lo que
    digan «Dirección del perfil» y «Ventana de la normal local»: esas dos
    opciones no intervienen en ese muestreo. Con la normal local —el valor por
    defecto— los perfiles quedaban dibujados varios píxeles fuera de donde se
    midieron."""
    img, seed = banda_ondulada(30)
    local = medir(img, seed, params=P(sampling="replica", statistic="n_smallest"))
    glob = medir(img, seed, params=P(sampling="replica", statistic="n_smallest", normals="global"))
    assert local.replica.available and local.headline.n > 0, (local.replica.reason, local.headline)
    # la medida es la misma (las opciones no tocan el muestreo)…
    assert [p.thickness_mm for p in local.profiles] == [p.thickness_mm for p in glob.profiles]
    # …y también los puntos con que se dibuja cada perfil
    dibujo = lambda r: [(p.start, p.end, p.entry, p.exit) for p in r.profiles]  # noqa: E731
    assert dibujo(local) == dibujo(glob)
    con_cruces = [p for p in local.profiles if p.entry and p.exit]
    assert con_cruces
    (x0, y0), (x1, y1) = local.fit_line
    recta = np.array([(x1 - x0) * SP[1], (y1 - y0) * SP[0]])
    recta /= np.linalg.norm(recta)
    for p in local.profiles:
        # cada perfil arranca en su punto del borde y es perpendicular a la recta
        assert abs(p.start[0] - p.edge_x) <= 0.51 and abs(p.start[1] - p.edge_y) <= 0.51, p.index
        linea = np.array([(p.end[0] - p.start[0]) * SP[1], (p.end[1] - p.start[1]) * SP[0]])
        assert np.linalg.norm(linea) > 10.0
        assert abs(float(np.dot(linea, recta)) / float(np.linalg.norm(linea))) <= 0.01, p.index
    # el borde ondulado sí hace que las normales locales se aparten de la recta:
    # en sub-píxel las dos opciones dan perfiles (y medidas) distintos
    sub_loc = medir(img, seed, params=P(statistic="n_smallest"))
    sub_glob = medir(img, seed, params=P(statistic="n_smallest", normals="global"))
    assert dibujo(sub_loc) != dibujo(sub_glob)
    assert abs(sub_loc.headline.value_mm - sub_glob.headline.value_mm) > 1e-6


def test_paso_del_muestreo_de_la_replica():
    """`replica.step_mm` es la distancia entre dos muestras del muestreo literal:
    una línea entera del eje de rastreo por paso, así que crece como 1/|B1|
    cuando el borde se acerca a la dirección del eje de rastreo. A partir de
    PASO_REPLICA_AVISO_PX píxeles por muestra se avisa, con el paso a la vista."""
    aviso_paso = "muestreo de test.m avanza"
    # a 30° del eje de rastreo: 2 px por muestra (los tramos de referencia de
    # test.m andan entre 1,1 y 1,6) → el paso se informa, sin aviso
    img, seed = banda(30)
    r = medir(img, seed)
    esperado = SP[0] * math.hypot(1.0, 1.0 / math.tan(math.radians(30.0)))
    assert abs(r.replica.step_mm - esperado) <= 2e-3 * esperado, (r.replica.step_mm, esperado)
    assert r.replica.step_mm <= ps.PASO_REPLICA_AVISO_PX * SP[0]
    assert not any(aviso_paso in w for w in r.warnings), r.warnings
    # y en la réplica es el paso del eje de las intensidades
    rep = medir(img, seed, params=P(sampling="replica"))
    assert abs((rep.profile_x_mm[1] - rep.profile_x_mm[0]) - rep.replica.step_mm) <= 1e-3
    # borde a 10° del eje de rastreo: ~5,8 px por muestra → se avisa (el borde
    # rastreado son columnas enteras: la pendiente ajustada sale unos 3 por mil
    # apartada de la teórica)
    img, seed = banda(10)
    r = medir(img, seed)
    assert r.replica.available, r.replica.reason
    esperado = SP[0] * math.hypot(1.0, 1.0 / math.tan(math.radians(10.0)))
    assert abs(r.replica.step_mm - esperado) <= 1e-2 * esperado, (r.replica.step_mm, esperado)
    avisos = [w for w in r.warnings if aviso_paso in w]
    assert len(avisos) == 1, r.warnings
    assert f"{r.replica.step_mm:.2f} mm por muestra" in avisos[0] and "filas" in avisos[0], avisos[0]
    assert "valor comparable con test.m no es fiable" in avisos[0], avisos[0]
    # como muestreo principal, el aviso manda al sub-píxel
    rep = medir(img, seed, params=P(sampling="replica", statistic="n_smallest"))
    assert rep.replica.step_mm == r.replica.step_mm
    assert any("usa el muestreo sub-píxel" in w for w in rep.warnings), rep.warnings
    # sin réplica disponible (B1 ≥ 0) no hay paso ni aviso
    img, seed = banda(-30)
    r = medir(img, seed)
    assert not r.replica.available and r.replica.step_mm is None
    assert not any(aviso_paso in w for w in r.warnings), r.warnings


def test_normales_globales():
    img, seed = banda(45)
    r = medir(img, seed, params=P(normals="global"))
    assert abs(r.headline.value_mm - 3.6) <= 0.1, r.headline.value_mm


def test_intensidades_segun_pedido():
    img, seed = banda(0)
    nada = medir(img, seed)
    assert all(p.intensity is None for p in nada.profiles)
    uno = medir(img, seed, intensities="index", detail_index=5)
    con = [p.index for p in uno.profiles if p.intensity is not None]
    assert con == [5], con
    assert len(uno.profiles[5].intensity) == len(uno.profile_x_mm)
    todos = medir(img, seed, intensities="all")
    assert all(p.intensity is not None for p in todos.profiles)
    # el perfil arranca claro, baja bajo el umbral y vuelve a subir
    y = todos.profiles[10].intensity
    assert y[0] > 100 and min(y) < 100 and y[-1] > 100


def test_eje_del_perfil_origen_en_el_borde():
    """`profile_x_mm` (el eje de las intensidades) tiene su origen en el BORDE y
    arranca `start_offset_px` antes, en negativo. Un cruce posicionado sobre ese
    eje (`_axis_mm`) cae donde la curva cruza el umbral; posicionado con la sola
    distancia al inicio del perfil queda corrido un margen de arranque hacia la
    banda (el defecto que tenía la barra roja de la figura)."""
    for margen, sp in ((3.0, SP), (0.0, SP), (10.0, (0.3, 0.4))):
        img, seed = banda(0)
        r = medir(img, seed, params=P(start_offset_px=margen), intensities="all", spacing=sp)
        sy, sx = sp
        x = r.profile_x_mm
        assert abs(x[0] + margen * sx) <= 1e-6, (margen, x[0])        # arranca antes del borde
        paso = x[1] - x[0]
        con_cruces = [p for p in r.profiles if p.entry and p.exit]
        assert con_cruces and all(p.intensity is not None for p in con_cruces)
        for p in con_cruces:
            x_in = ps._axis_mm(p.entry, p.start, sy, sx, x[0])
            x_out = ps._axis_mm(p.exit, p.start, sy, sx, x[0])
            assert abs((x_out - x_in) - p.thickness_mm) <= 1e-3        # el grosor no cambia
            # donde la curva cruza el umbral (a lo sumo un paso de muestreo)
            bajo = [i for i, v in enumerate(p.intensity) if v is not None and v < THR_SINTETICO]
            assert x[bajo[0] - 1] <= x_in <= x[bajo[0]], (margen, x_in)
            assert x[bajo[-1]] <= x_out <= x[bajo[-1] + 1], (margen, x_out)
            assert 0.0 <= x_in <= sx + paso, x_in                      # la banda empieza en el borde
            # con la distancia al inicio sola, el corrimiento es el margen de arranque
            solo_inicio = ps._along_mm(p.entry, p.start, sy, sx)
            assert abs((solo_inicio - x_in) - margen * sx) <= 1e-6, (margen, solo_inicio - x_in)


# ── Errores de entrada ───────────────────────────────────────────────────────

def test_errores_de_entrada():
    img, seed = banda(0)
    espera_error(lambda: medir(img, (250, 100)), "fuera de la imagen")
    espera_error(lambda: medir(img, seed, roi=(100, 100, 102, 140)), "demasiado pequeño")
    espera_error(lambda: medir(img, (10, 10), roi=(0, 0, 40, 40)), "píxel oscuro")
    # semilla dentro del rectángulo en x pero fuera en y → el rectángulo manda
    espera_error(lambda: medir(img, seed, roi=(60, 110, 140, 140)), "fuera del rectángulo")


def test_semilla_dentro_de_la_banda():
    """Clic dentro de la banda oscura: se retrocede al borde del lado más cercano
    y se mide igual (test.m aquí rastrea una escalera falsa)."""
    img, _ = banda(0)
    r = medir(img, (96, 100))           # dentro de la banda (94–105), más cerca del lado izquierdo
    assert r.frame == ps.FRAME_ROWS
    assert abs(r.headline.value_mm - 3.6) <= 0.05, r.headline.value_mm
    assert all(p.edge_x == 93 for p in r.profiles), {p.edge_x for p in r.profiles}
    # y del otro lado mide lo mismo partiendo de la pared derecha
    r2 = medir(img, (104, 100))
    assert all(p.edge_x == 106 for p in r2.profiles), {p.edge_x for p in r2.profiles}
    assert abs(r2.headline.value_mm - 3.6) <= 0.05, r2.headline.value_mm


def test_mround_es_round_de_matlab():
    assert ps.mround(0.5) == 1 and ps.mround(-0.5) == -1
    assert ps.mround(2.5) == 3 and ps.mround(2.4) == 2 and ps.mround(-2.5) == -3
    assert ps.mround(0.49999) == 0


def test_origen_del_tamano_de_pixel():
    """D4: manda el valor del .dcm; si se ingresa otro es manual; sin ninguno
    no se mide (imágenes UTE sin PixelSpacing)."""
    hdr = {"pixel_spacing_mm": [0.3125, 0.3125], "pixel_spacing_source": "dicom_header"}
    assert ps._resolve_perp_spacing(None, hdr) == ([0.3125, 0.3125], "dicom_header")
    # repetir a mano el valor del header es el mismo dato, no uno manual
    assert ps._resolve_perp_spacing([0.3125, 0.3125], hdr) == ([0.3125, 0.3125], "dicom_header")
    assert ps._resolve_perp_spacing([0.33, 0.33], hdr) == ([0.33, 0.33], "manual")
    assert ps._resolve_perp_spacing([0.5, 0.6], {}) == ([0.5, 0.6], "manual")
    msg = espera_error(lambda: ps._resolve_perp_spacing(None, {}), "Falta el tamaño de píxel")
    assert "a mano" in msg
    # header sin espaciado (UTE): sólo se mide si se ingresa
    ute = {"pixel_spacing_mm": None, "pixel_spacing_source": "none"}
    espera_error(lambda: ps._resolve_perp_spacing(None, ute), "Falta el tamaño de píxel")
    assert ps._resolve_perp_spacing([0.3125, 0.3125], ute)[1] == "manual"


# ── I/O con un job sintético en un directorio temporal ───────────────────────

def _sin_parse():
    """Deja Parse como «sin servidor» y devuelve `_is_configured` para
    restaurar. Las pruebas guardan mediciones sintéticas: corridas en un
    contenedor con Parse configurado, sin esto las escribirían en la base
    real. `build_grosor_doc` (sin red) sigue disponible para las aserciones."""
    from app.services import parse_service

    real = parse_service._is_configured
    parse_service._is_configured = lambda: False
    return real


def _restaurar(viejo):
    """Deshace `_job_sintetico`."""
    import app.core.storage as storage
    from app.services import parse_service

    (storage.SEGMENTACION_DIR, ps._load_image, ps._read_image_file,
     parse_service._is_configured) = viejo


def _job_sintetico(tmp: Path):
    """Parchea el almacenamiento y la carga de imagen para medir sin servidor."""
    import app.core.storage as storage

    img, seed = banda(0)
    mask_meta = {
        "input": {"date": "2026-01-01", "folder": "sintetico", "algoritmo": "sintetico",
                  "image_type": "sintetico", "filename": "sintetico.png"},
        "pixel_spacing_mm": [0.3, 0.3], "pixel_spacing_source": "dicom_header",
        "modo": "manual", "sujeto_id": "sujeto_de_prueba", "analysis_id": "analisis_sintetico",
        "refs": {"seg_ref": None},
    }
    viejo = (storage.SEGMENTACION_DIR, ps._load_image, ps._read_image_file, _sin_parse())
    storage.SEGMENTACION_DIR = str(tmp)
    ps._load_image = lambda mask_id: (img, dict(mask_meta))
    ps._read_image_file = lambda img_path: img.copy()
    return img, seed, mask_meta, viejo


def test_medicion_persistida_completa():
    tmp = Path(tempfile.mkdtemp(prefix="seg_perp_"))
    img, seed, mask_meta, viejo = _job_sintetico(tmp)
    import app.core.storage as storage
    try:
        req = PerpendicularRequest(
            mask_id="mask_20260101_120000_abc123", roi=Roi(x0=ROI[0], y0=ROI[1], x1=ROI[2], y1=ROI[3]),
            seed=Center(x=seed[0], y=seed[1]), params=P())
        resp = ps.measure_perpendicular(req)
        assert resp.thk_id.startswith("thk_") and resp.overlay_url and resp.excel_url and resp.figure_url
        assert not resp.warnings or all("No se pudo" not in w for w in resp.warnings), resp.warnings
        assert resp.pixel_spacing_source == "dicom_header"
        job = storage.resolve_job_path(resp.thk_id)
        assert job is not None and job.is_dir()
        for nombre in ("metadata.json", ps.DOC_NAME, "thickness_overlay.png", ps.FIGURE_NAME, "thickness.xlsx"):
            assert (job / nombre).is_file(), nombre
        meta = json.loads((job / "metadata.json").read_text(encoding="utf-8"))
        assert meta["medicion"] == "perpendicular" and meta["modo"] == "manual"
        assert abs(meta["stats"]["summary"]["mean_mm"] - 3.6) <= 0.05
        assert meta["stats"]["perpendicular"]["counts"]["valid"] == len(resp.profiles)
        assert meta["refs"]["mask_ref"] == req.mask_id

        # la vista relee sin recalcular y devuelve lo mismo
        vista = ps.get_perpendicular_view(resp.thk_id)
        assert abs(vista.headline.value_mm - resp.headline.value_mm) <= 1e-9
        assert vista.frame == resp.frame and len(vista.profiles) == len(resp.profiles)
        assert vista.figure_url.endswith(ps.FIGURE_NAME)
        # la última medición perpendicular de la máscara es ésta
        assert ps.find_last_perpendicular(req.mask_id) is not None
        assert ps.find_last_perpendicular("mask_20260101_120000_ffffff") is None
        # el Excel tiene las cuatro hojas
        from openpyxl import load_workbook
        wb = load_workbook(str(ps.build_perpendicular_excel(resp.thk_id)))
        assert wb.sheetnames == ["Resumen", "Perfiles", "Intensidades", "Diccionario"], wb.sheetnames
        assert wb["Perfiles"].max_row - 1 == len(resp.profiles)
        # el overlay se regenera sin recalcular
        assert ps.regenerate_perpendicular_overlay(resp.thk_id).overlay_url == resp.overlay_url
        # la figura se redibuja desde el resultado guardado, y su barra de grosor
        # cae sobre la banda oscura de la curva (eje con origen en el borde,
        # margen de arranque de 3 px): con la sola distancia al inicio del perfil
        # quedaría corrida 0.9 mm hacia la banda
        from unittest import mock
        import matplotlib.axes as maxes
        trazos = []
        trazar = maxes.Axes.plot

        def trazar_y_capturar(self, *args, **kw):
            if kw.get("color") == "red" and kw.get("lw") == 3.5:
                trazos.append([float(v) for v in args[0]])
            return trazar(self, *args, **kw)

        with mock.patch.object(maxes.Axes, "plot", trazar_y_capturar):
            ps._draw_figure(job / ps.FIGURE_NAME, img, vista, req.params, (0.3, 0.3))
        assert len(trazos) == 1, trazos
        eje = vista.profile_x_mm
        rp = next(p for p in vista.profiles if p.index == vista.representative_index)
        oscuro = [i for i, v in enumerate(rp.intensity) if v is not None and v < req.params.thr]
        assert eje[0] < 0 and eje[oscuro[0] - 1] <= trazos[0][0] <= eje[oscuro[0]], (trazos, eje[oscuro[0]])
        assert eje[oscuro[-1]] <= trazos[0][1] <= eje[oscuro[-1] + 1], (trazos, eje[oscuro[-1]])
        assert abs((trazos[0][1] - trazos[0][0]) - rp.thickness_mm) <= 1e-3

        # espaciado manual (UTE sin PixelSpacing): se registra como manual
        ps._load_image = lambda mask_id, _m=dict(mask_meta): (
            img, {**_m, "pixel_spacing_mm": None, "pixel_spacing_source": "none"})
        espera_error(lambda: ps.preview_perpendicular(ps.PerpendicularPreviewRequest(
            mask_id=req.mask_id, roi=req.roi, seed=req.seed)), "Falta el tamaño de píxel")
        resp2 = ps.measure_perpendicular(ps.PerpendicularRequest(
            mask_id=req.mask_id, roi=req.roi, seed=req.seed, pixel_spacing_mm=[0.33, 0.33], params=P()))
        assert resp2.pixel_spacing_source == "manual"
        assert abs(resp2.headline.value_mm - 12 * 0.33) <= 0.06, resp2.headline.value_mm
        # nada válido → no se guarda nada
        espera_error(lambda: ps.measure_perpendicular(ps.PerpendicularRequest(
            mask_id=req.mask_id, roi=req.roi, seed=req.seed, pixel_spacing_mm=[0.33, 0.33],
            params=P(min_mm=9.0, max_mm=20.0))), "no hay nada que guardar")
    finally:
        _restaurar(viejo)
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)


def test_preview_no_persiste():
    tmp = Path(tempfile.mkdtemp(prefix="seg_perp_"))
    img, seed, _, viejo = _job_sintetico(tmp)
    try:
        req = ps.PerpendicularPreviewRequest(
            mask_id="mask_20260101_120000_abc123",
            roi=Roi(x0=ROI[0], y0=ROI[1], x1=ROI[2], y1=ROI[3]), seed=Center(x=seed[0], y=seed[1]),
            params=P())
        resp = ps.preview_perpendicular(req)
        assert resp.thk_id == "" and resp.overlay_url == "" and resp.excel_url == ""
        assert sum(p.intensity is not None for p in resp.profiles) == 1
        assert list(tmp.iterdir()) == []            # el preview no escribe nada
    finally:
        _restaurar(viejo)
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)


def test_ayuda_de_umbral():
    """`threshold_preview` no mide: devuelve la máscara de píxeles oscuros del
    rectángulo (PNG del tamaño del rectángulo) y el histograma crudo."""
    import base64
    tmp = Path(tempfile.mkdtemp(prefix="seg_perp_"))
    img, _, _, viejo = _job_sintetico(tmp)
    try:
        r = ps.threshold_preview(ps.PerpendicularThresholdRequest(
            mask_id="mask_20260101_120000_abc123", roi=Roi(x0=ROI[2], y0=ROI[3], x1=ROI[0], y1=ROI[1]), thr=THR_SINTETICO))
        # el rectángulo se ordena aunque venga con las esquinas invertidas
        assert (r.roi.x0, r.roi.y0, r.roi.x1, r.roi.y1) == ROI
        assert r.thr_mask_png.startswith("data:image/png;base64,")
        png = cv2.imdecode(np.frombuffer(base64.b64decode(r.thr_mask_png.split(",", 1)[1]), np.uint8), cv2.IMREAD_UNCHANGED)
        assert png.shape == (ROI[3] - ROI[1] + 1, ROI[2] - ROI[0] + 1, 4), png.shape
        oscuro = img[ROI[1]:ROI[3] + 1, ROI[0]:ROI[2] + 1] < THR_SINTETICO
        assert int((png[..., 3] > 0).sum()) == int(oscuro.sum()) == 81 * 12
        assert sum(r.roi_hist.counts) == 81 * 81 and len(r.roi_hist.edges) == 65
        assert abs(r.roi_hist.dark_fraction - 972 / 6561) < 1e-3
        # umbral que no selecciona nada: máscara vacía y fracción 0
        r0 = ps.threshold_preview(ps.PerpendicularThresholdRequest(
            mask_id="mask_20260101_120000_abc123", roi=Roi(x0=ROI[0], y0=ROI[1], x1=ROI[2], y1=ROI[3]), thr=0.0))
        assert r0.roi_hist.dark_fraction == 0.0
        # rectángulo degenerado → error de geometría
        espera_error(lambda: ps.threshold_preview(ps.PerpendicularThresholdRequest(
            mask_id="mask_20260101_120000_abc123", roi=Roi(x0=10, y0=10, x1=11, y1=40), thr=THR_SINTETICO)),
            "demasiado pequeño")
    finally:
        _restaurar(viejo)
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)


def test_rutas_endpoints_perpendiculares():
    """Smoke de las rutas HTTP con un job DICOM sintético en disco (imagen
    16-bit + máscara confirmada): Punto sigue igual, Perpendicular funciona de
    punta a punta y el historial la reconoce. Necesita las dependencias completas
    de la API (en el host de desarrollo sin `mealpy` se omite)."""
    try:
        import app.core.storage as storage
        import app.services.input_resolver as input_resolver
        tmp = Path(tempfile.mkdtemp(prefix="seg_perp_rutas_"))
        viejo = (storage.SEGMENTACION_DIR, input_resolver.SEGMENTACION_DIR)
        storage.SEGMENTACION_DIR = input_resolver.SEGMENTACION_DIR = str(tmp)
        # la app escanea el directorio al importarse: ya debe apuntar al temporal
        from fastapi.testclient import TestClient
        from app.main import app
        from app.core.config import API_PREFIX
        from app.services.analysis_service import invalidate_jobs_cache
        from openpyxl import load_workbook
    except Exception as exc:  # noqa: BLE001
        print(f"      SKIP rutas: {type(exc).__name__}: {exc}")
        return
    # Parse queda «sin servidor»: las mediciones sintéticas de esta prueba no se
    # escriben en la base real aunque el contenedor lo tenga configurado
    viejo = viejo + (_sin_parse(),)
    try:
        client = TestClient(app)
        img, seed = banda(0)                      # 200×200: banda oscura vertical de 12 px
        src_id, mask_id = "src_20260101_120000_abc123", "mask_20260101_120000_abc123"
        src_dir = tmp / "dicom" / src_id
        src_dir.mkdir(parents=True)
        cv2.imwrite(str(src_dir / "image.png"), img.astype(np.uint16))
        (src_dir / "metadata.json").write_text(json.dumps({
            "source": {"codigo_estudio": "sujeto_de_prueba", "file_id": "f1",
                       "nombre_original": "sintetico.dcm", "modality": "MR", "es_3d": False},
            "corte": {"eje": "axial", "indice": 0},
            "pixel_spacing_mm": [0.3, 0.3], "pixel_spacing_source": "dicom_header",
        }), encoding="utf-8")
        inp = {"source_type": "dicom", "date": "dicom", "folder": src_id, "algoritmo": None,
               "image_type": "dicom", "filename": "sintetico.dcm", "dicom": {"src_id": src_id}}

        def mascara(mid: str, spacing) -> str:
            """Máscara confirmada con dos paredes verticales de 4 px (para la cruz)."""
            m = np.zeros(img.shape, dtype=np.uint8)
            m[:, 80:84] = 1
            m[:, 116:120] = 1
            d = src_dir / mid
            d.mkdir()
            np.save(d / "mask_final.npy", m)
            (d / "metadata.json").write_text(json.dumps({
                "job_id": mid, "tipo": "mascara", "estado": "confirmada", "modo": "manual",
                "created_at": "2026-01-01T12:00:00-03:00", "input": inp,
                "pixel_spacing_mm": spacing, "pixel_spacing_source": "dicom_header" if spacing else "none",
                "sujeto_id": "sujeto_de_prueba", "analysis_id": "analisis_sintetico",
                "refs": {"seg_ref": None}, "params": {}, "stats": {"area_px": int(m.sum())},
            }), encoding="utf-8")
            return mid

        mask_ute = mascara("mask_20260101_120000_def456", None)   # sin PixelSpacing (caso UTE)
        mascara(mask_id, [0.3, 0.3])
        invalidate_jobs_cache()

        # ── Punto (cruz): intacto ──
        r = client.post(f"{API_PREFIX}/thickness/measure", json={"mask_id": mask_id, "center": {"x": 100, "y": 100}})
        assert r.status_code == 200, r.text
        cruz = r.json()
        assert abs(cruz["summary"]["mean_mm"] - 4 * 0.3) < 1e-6 and cruz["pixel_spacing_source"] == "dicom_header"
        assert client.get(f"{API_PREFIX}/thickness/{cruz['thk_id']}/view").status_code == 200
        assert client.get(f"{API_PREFIX}/thickness/{cruz['thk_id']}/export-excel").status_code == 200
        r = client.get(f"{API_PREFIX}/thickness/{cruz['thk_id']}/view-perpendicular")
        assert r.status_code == 404 and "no es una medición perpendicular" in r.json()["detail"]

        roi = {"x0": ROI[0], "y0": ROI[1], "x1": ROI[2], "y1": ROI[3]}
        base = {"mask_id": mask_id, "roi": roi, "seed": {"x": seed[0], "y": seed[1]}, "params": P().model_dump()}

        # ── ayuda de umbral ──
        r = client.post(f"{API_PREFIX}/thickness/perpendicular/threshold-preview",
                        json={"mask_id": mask_id, "roi": roi, "thr": THR_SINTETICO})
        assert r.status_code == 200, r.text
        assert r.json()["thr_mask_png"].startswith("data:image/png;base64,") and sum(r.json()["roi_hist"]["counts"]) == 81 * 81
        assert client.post(f"{API_PREFIX}/thickness/perpendicular/threshold-preview",
                           json={"mask_id": "mask_20260101_120000_ffffff", "roi": roi, "thr": 1}).status_code == 404

        # ── preview: mide sin persistir; los errores de geometría llegan como texto ──
        n0 = len(list((src_dir).iterdir()))
        r = client.post(f"{API_PREFIX}/thickness/perpendicular/preview", json=base)
        assert r.status_code == 200, r.text
        prev = r.json()
        assert prev["thk_id"] == "" and abs(prev["headline"]["value_mm"] - 3.6) <= 0.05
        assert prev["pixel_spacing_source"] == "dicom_header" and len(list((src_dir).iterdir())) == n0
        r = client.post(f"{API_PREFIX}/thickness/perpendicular/preview", json={**base, "seed": {"x": 150, "y": 100}})
        assert r.status_code == 422 and isinstance(r.json()["detail"], str) and "fuera del rectángulo" in r.json()["detail"], r.text

        # ── medición: persiste, se lee, se descarga y el historial la reconoce ──
        r = client.post(f"{API_PREFIX}/thickness/perpendicular/measure", json=base)
        assert r.status_code == 200, r.text
        perp = r.json()
        assert perp["thk_id"].startswith("thk_") and perp["overlay_url"] and perp["excel_url"] and perp["figure_url"]
        assert perp["figure_url"].endswith(ps.FIGURE_NAME)
        tid = perp["thk_id"]
        assert perp["created_at"] and prev["created_at"] is None      # la vista previa no tiene fecha: no está guardada
        r = client.get(f"{API_PREFIX}/thickness/{tid}/view-perpendicular")
        assert r.status_code == 200 and abs(r.json()["headline"]["value_mm"] - perp["headline"]["value_mm"]) < 1e-9
        assert r.json()["created_at"] == perp["created_at"]
        assert sum(p["intensity"] is not None for p in r.json()["profiles"]) == len(r.json()["profiles"])
        r = client.get(f"{API_PREFIX}/thickness/{tid}/view")
        assert r.status_code == 404 and "PERPENDICULAR" in r.json()["detail"]
        r = client.get(f"{API_PREFIX}/thickness/{tid}/export-excel")
        assert r.status_code == 200 and "spreadsheetml" in r.headers["content-type"]
        import io
        assert load_workbook(io.BytesIO(r.content)).sheetnames == ["Resumen", "Perfiles", "Intensidades", "Diccionario"]
        assert client.post(f"{API_PREFIX}/thickness/{tid}/overlay", json={"alpha": 0.5, "mask_color": "red",
                                                                          "cross_color": "yellow", "show_labels": True}).status_code == 200
        # la metadata guarda el `input` completo de la máscara (source_type DICOM incluido)
        meta_perp = json.loads(storage.resolve_job_path(tid).joinpath("metadata.json").read_text(encoding="utf-8"))
        assert meta_perp["input"]["source_type"] == "dicom" and meta_perp["input"]["dicom"]["src_id"] == src_id
        # doc de Parse (sin servidor): claves aditivas por tipo de medición
        from app.services import parse_service
        d = parse_service.build_grosor_doc(tid)
        assert d["medicion"] == "perpendicular" and d["modo"] == "manual"
        assert d["roi"] == roi and d["limit_a"] == perp["limit_a"] and d["limit_b"] == perp["limit_b"]
        assert d["perpendicular"]["statistic"] == "mean_all" and d["perpendicular"]["n"] == perp["headline"]["n"]
        assert d["files"]["figura"].endswith(ps.FIGURE_NAME) and d["files"]["overlay"].endswith("thickness_overlay.png")
        assert d["source_type"] == "dicom" and d["pixel_spacing_source"] == "dicom_header"
        assert d["summary"]["mean_mm"] == perp["headline"]["value_mm"]
        d_cruz = parse_service.build_grosor_doc(cruz["thk_id"])
        assert d_cruz["medicion"] == "punto" and d_cruz["roi"] is None and d_cruz["perpendicular"] is None
        assert d_cruz["files"]["figura"] is None and d_cruz["center"] == {"x": 100, "y": 100}
        r = client.get(f"{API_PREFIX}/thickness/last-perpendicular", params={"mask_id": mask_id})
        assert r.status_code == 200 and r.json()["thk_id"] == tid
        r = client.get(f"{API_PREFIX}/thickness/last-perpendicular", params={"mask_id": "mask_20260101_120000_ffffff"})
        assert r.status_code == 404 and "no tiene mediciones perpendiculares" in r.json()["detail"]
        r = client.get(f"{API_PREFIX}/analysis")
        assert r.status_code == 200, r.text
        resumen = next(a for a in r.json()["analyses"] if a["analysis_id"] == "analisis_sintetico")
        assert resumen["medicion"] == "perpendicular" and resumen["last_thk_id"] == tid
        assert abs(resumen["thickness_summary"]["mean_mm"] - perp["headline"]["value_mm"]) < 1e-6
        assert resumen["thickness_summary"]["std_mm"] == perp["headline"]["std_mm"]
        assert resumen["last_overlay_url"].endswith("thickness_overlay.png")

        # ── sin PixelSpacing (UTE): sin valor manual no se mide; con él, origen «manual» ──
        ute = {**base, "mask_id": mask_ute}
        r = client.post(f"{API_PREFIX}/thickness/perpendicular/preview", json=ute)
        assert r.status_code == 422 and "Falta el tamaño de píxel" in r.json()["detail"], r.text
        r = client.post(f"{API_PREFIX}/thickness/perpendicular/measure", json={**ute, "pixel_spacing_mm": [0.33, 0.33]})
        assert r.status_code == 200 and r.json()["pixel_spacing_source"] == "manual", r.text
        assert abs(r.json()["headline"]["value_mm"] - 12 * 0.33) <= 0.06

        # ── borrado ──
        assert client.delete(f"{API_PREFIX}/thickness/{tid}").status_code == 200
        assert client.get(f"{API_PREFIX}/thickness/{tid}/view-perpendicular").status_code == 404
    finally:
        from app.services import parse_service
        (storage.SEGMENTACION_DIR, input_resolver.SEGMENTACION_DIR,
         parse_service._is_configured) = viejo
        invalidate_jobs_cache()
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)


# ── Prueba dorada: los cuatro valores de MATLAB (gated) ──────────────────────

GOLDEN = [
    # id .dcm, filas del tramo, (fila, columna) del barrido de MATLAB, Ct.Th de MATLAB (media ± DE, mm),
    # .mat de referencia, px que la fila semilla quedó corrida respecto de la regla de continuidad
    ("6426", (126, 143), (143, 246), 5.415, 0.374, "6426_dist.mat", 1),
    ("6426", (126, 145), (145, 243), 5.407, 0.417, "6426_dist2.mat", 0),     # = figura number15
    ("2338", (126, 156), (156, 183), 3.929, 0.088, "2338_dist.mat", 0),
    ("2338", (125, 163), (163, 182), 3.867, 0.117, "2338_dist2.mat", 0),     # = figura number4
]


def _semilla_clara(img, fila, col):
    """test.m barre desde `col`; si ese píxel es oscuro su borde es col−1. La
    semilla equivalente es el píxel claro justo antes de la banda."""
    c0 = int(col)
    while c0 > 0 and img[fila, c0 - 1] < 100:
        c0 -= 1
    return (c0 - 1, int(fila))


def _replica_matlab(img, seed, filas, corrimiento=0):
    """Réplica literal con el contorno tal como lo rastreó MATLAB. En 6426_dist
    el clic cayó en el 2.º píxel oscuro de la banda: test.m barre desde él y
    la fila semilla quedó 1 px a la derecha de la regla de continuidad (se
    deduce de dist_ref y lo confirman los 18 grosores del .mat)."""
    traza_real = ps.trace_edge

    def traza(img_, frame, sign, roi, seed_, thr, salto_max):
        tr = traza_real(img_, frame, sign, roi, seed_, thr, salto_max)
        tr["s"][filas[1] - tr["i_lo"]] += corrimiento * sign
        return tr

    ps.trace_edge = traza
    try:
        return ps.measure_core(
            img, (0, filas[0], img.shape[1] - 1, filas[1]), seed, None, None,
            PerpendicularParams(sampling="replica", statistic="n_smallest", n_smallest=10,
                                min_mm=1.0, max_mm=7.0),
            (0.33, 0.33))
    finally:
        ps.trace_edge = traza_real


def test_golden_vectores_de_matlab():
    base = os.environ.get("SEG_PERP_DICOM_DIR", "")
    if not base or not Path(base).is_dir():
        print("      SKIP (define SEG_PERP_DICOM_DIR con la carpeta de los .dcm)")
        return
    import pydicom
    dir_mat = Path(os.environ.get("SEG_PERP_MAT_DIR", str(Path(base).parent / "resultados")))
    volc = {}
    for sid, (r0, r1), (fila, col), ex_m, ex_s, mat, corr in GOLDEN:
        if sid not in volc:
            volc[sid] = pydicom.dcmread(str(Path(base) / f"{sid}.dcm")).pixel_array
        img = np.asarray(volc[sid][59], dtype=np.float32)          # corte 60 (zind = 60)
        h, w = img.shape
        seed = _semilla_clara(img, fila, col)
        r = _replica_matlab(img, seed, (r0, r1), corr)
        assert r.frame == ps.FRAME_ROWS, r.frame
        assert (r.traced_from, r.traced_to) == (r0, r1), (r.traced_from, r.traced_to)
        assert len(r.profiles) == r1 - r0 + 1, len(r.profiles)
        # los valores de MATLAB están anotados a 3 decimales: media y DE deben caer en esa cifra
        err_m = abs(r.headline.value_mm - ex_m)
        err_s = abs(r.headline.std_mm - ex_s)
        assert err_m < 5.1e-4 and err_s < 5.1e-4, (sid, r0, r1, r.headline.value_mm, r.headline.std_mm)
        assert r.headline.n == 10, r.headline.n
        print(f"      {sid} filas {r0}-{r1}: replica {r.headline.value_mm:.4f} +- {r.headline.std_mm:.4f} mm "
              f"(MATLAB {ex_m} +- {ex_s})")
        if (dir_mat / mat).is_file():
            # perfil a perfil con el .mat (guardado a 4 decimales), NaN incluidos
            from scipy.io import loadmat
            ref = loadmat(str(dir_mat / mat))
            dist, dist_ref = ref["dist"].ravel(), ref["dist_ref"].ravel()
            mios = np.array([np.nan if p.thickness_mm is None else p.thickness_mm for p in r.profiles])
            assert mios.shape == dist.shape, (mios.shape, dist.shape)
            assert np.array_equal(np.isnan(mios), np.isnan(dist)), (sid, r0, r1)
            dif = float(np.nanmax(np.abs(mios - dist)))
            assert dif < 5.1e-5, (sid, r0, r1, dif)
            e0 = r.profiles[0]
            propios = 0.33 * np.hypot(
                [p.edge_y - e0.edge_y for p in r.profiles], [p.edge_x - e0.edge_x for p in r.profiles])
            assert np.max(np.abs(propios - dist_ref)) < 5.1e-5, (sid, r0, r1)
            print(f"      {sid} filas {r0}-{r1}: {mios.size} grosores y dist_ref iguales al .mat (max dif {dif:.1e})")
        else:
            print(f"      (sin {mat}: no se comparó perfil a perfil)")

        # el contorno por la regla de continuidad del motor (sin el artefacto del clic)
        limpio = _replica_matlab(img, seed, (r0, r1), 0)
        print(f"      {sid} filas {r0}-{r1}: contorno por continuidad {limpio.headline.value_mm:.4f} +- "
              f"{limpio.headline.std_mm:.4f} mm")
        assert abs(limpio.headline.value_mm - ex_m) <= 0.02, (sid, r0, r1, limpio.headline.value_mm)

        # el muestreo por defecto (sub-píxel, normal local) queda informativo
        sub = ps.measure_core(img, (0, r0, w - 1, r1), seed, None, None,
                              PerpendicularParams(), (0.3125, 0.3125))
        print(f"      {sid} filas {r0}-{r1}: sub-pixel {sub.headline.value_mm:.3f} +- "
              f"{sub.headline.std_mm:.3f} mm (n = {sub.headline.n}) a 0,3125 mm/px")
        assert 0.5 * ex_m <= sub.headline.value_mm <= 1.5 * ex_m


# ── Runner propio (la imagen no trae pytest) ─────────────────────────────────

if __name__ == "__main__":
    import traceback

    pruebas = sorted(
        (v for k, v in globals().items() if k.startswith("test_") and callable(v)),
        key=lambda f: f.__name__,
    )
    fallos = 0
    for fn in pruebas:
        try:
            fn()
            print(f"PASS  {fn.__name__}")
        except Exception:
            fallos += 1
            print(f"FAIL  {fn.__name__}")
            traceback.print_exc()
    print(f"\n{len(pruebas) - fallos}/{len(pruebas)} pasan")
    sys.exit(1 if fallos else 0)
