"""
Informe PDF de un análisis T2* — tamaño oficio.

POR QUÉ
-------
El módulo no tenía informe: para ver un análisis había que entrar al detalle
en pantalla, y lo único que se llevaba uno era el Excel. Un informe impreso
tiene que responder, sin la interfaz delante, tres cosas —de quién es, qué se
calculó y qué salió— con las imágenes a un tamaño en que se lean y cada
número junto a su escala.

CÓMO
----
- Tamaño oficio (legal): 8,5 × 14 in, vertical. Página EXACTA: se guarda sin
  `bbox_inches="tight"`, que recorta el tamaño del papel.
- Cuatro páginas: identificación + imágenes · distribución T2* (el gráfico de
  la interfaz, más eje logarítmico y acumulada) · señal por eco (la entrada
  del ajuste) · calidad del ajuste, mapas de hmrGC y notas.
- Las imágenes se dibujan desde los `.npy`, no incrustando los PNG: el overlay
  de disco mide 256×256 px y a 2 pulgadas serían 128 dpi borrosos; dibujado
  con `interpolation="nearest"` cada píxel es un bloque nítido a cualquier
  tamaño. Es el MISMO cálculo que `overlay_service.generate_overlay` (misma
  anatomía, mismo colormap, misma alpha, y la escala que el usuario dejó
  guardada al regenerar el overlay, si lo hizo).
- Los mapas van RECORTADOS alrededor de la segmentación: la ROI cortical es un
  anillo de unas decenas de píxel dentro de un campo de 256; a campo completo
  no se ve nada. La anatomía completa aparece una vez, como contexto.
- Diferencia deliberada con la interfaz: los píxeles con ajuste divergido
  (T2 ~1e18 µs) NO se pintan. En pantalla salen saturados «como el T2* más
  largo»; en un informe impreso eso es un dato falso con buen color. Se omite
  y se dice cuántos son.
- Nombre: `<id_análisis>_<id_sujeto>.pdf` (regla en `app/core/identidad.py`).

Sin reportlab ni fpdf en la imagen: se usa matplotlib (`PdfPages`).
"""

from __future__ import annotations

import io
import math
import textwrap
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle
from matplotlib.ticker import FuncFormatter, MaxNLocator, NullFormatter

from app.core.config import TIMEZONE
from app.core.identidad import nombre_archivo
from app.services.export_service import (
    SERIE_LABEL,
    MapaT2,
    cargar_mapa_np,
    hora_de,
    mapas_de_la_sesion,
    mascaras_segmentacion,
    separacion_de_la_sesion,
    serie_del_mapa,
)
from app.services.fuente_datos import NOTA_R2_COMPARTIDO
from app.services.distribucion_service import bordes_log, nota_senal, senal_media
from app.services.encuadre import recorte_de_mascara
from app.services.overlay_service import (
    AnatomiaNoDisponible,
    _normalize_to_8bit,
    auto_vmin_vmax,
    cargar_anatomia,
)
from app.services.stats_service import _load_meta


# ── Página y paleta ──────────────────────────────────────────────────────────

#: Tamaño oficio / legal, en pulgadas.
ANCHO_IN, ALTO_IN = 8.5, 14.0
MARGEN_IN = 0.45
W_IN = ANCHO_IN - 2 * MARGEN_IN

_ALTO_CABECERA = 1.0
_LADO = 1.95                     # lado de cada imagen de la galería
_ANCHO_CELDA = W_IN / 3
# título + imagen + pie (hasta 4 líneas de 6,7 pt) + separación
_ALTO_CELDA = 0.25 + _LADO + 0.05 + 0.50 + 0.12
# espacio bajo un gráfico para marcas y rótulo del eje x
_ALTO_EJES_X = 0.34

NAVY = "#1F3864"
AZUL = "#2563eb"
TEAL = "#0d9488"
NARANJO = "#ea580c"
TEXTO = "#111827"
GRIS = "#5B6475"
ZEBRA = "#F1F5FB"
BORDE = "#D5DBE6"
SERIE_COLOR = {"total": AZUL, "water": TEAL, "fat": NARANJO}


# ── Formato ──────────────────────────────────────────────────────────────────


def _num(v: Any, dec: int = 0) -> str:
    """Número con separador de miles (12 757); «—» si no hay dato finito."""
    if v is None:
        return "—"
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    if not math.isfinite(f):
        return "—"
    if abs(f) >= 1000:
        return f"{f:,.0f}".replace(",", "\u202f")
    return f"{f:,.{dec}f}".replace(",", "\u202f")


def _us(v: Any, dec: int = 0) -> str:
    return f"{_num(v, dec)} µs"


def _si_no(v: Any, falta: str = "—") -> str:
    if v is None or v == "" or (isinstance(v, float) and math.isnan(v)):
        return falta
    return "sí" if v else "no"


def _envolver(texto: Any, ancho_in: float, size: float) -> List[str]:
    """
    Texto en líneas que caben en `ancho_in` pulgadas a `size` puntos. Se estima
    0,52 em por carácter (DejaVu Sans); lo que aún no quepa —ids, rutas— se
    recorta con «…».
    """
    if texto is None:
        return [""]
    n = max(int(ancho_in * 72 / (size * 0.52)), 8)
    tope = max(int(ancho_in * 72 / (size * 0.50)), 10)
    lineas: List[str] = []
    for parrafo in str(texto).split("\n"):
        trozos = textwrap.wrap(parrafo, width=n, break_long_words=False, break_on_hyphens=False)
        lineas.extend(trozos or [""])
    return [l if len(l) <= tope else l[: tope - 1] + "…" for l in lineas]


def _decimas(vmin: float, vmax: float) -> int:
    """
    Decimales de las marcas de una escala según lo estrecha que sea: los cinco
    ticks tienen que distinguirse. R² va de 0,9999 a 1,0000 —con tres decimales
    imprimiría «1.000» cinco veces—; T2* en µs no necesita ninguno.
    """
    span = abs(vmax - vmin)
    if not math.isfinite(span) or span <= 0:
        return 3
    dec = math.ceil(-math.log10(span)) + 1
    return int(min(6, max(1 if span < 4 else 0, dec)))


def _formato_escala(vmin: float, vmax: float) -> FuncFormatter:
    dec = _decimas(vmin, vmax)

    def _marca(v: float, _pos=None) -> str:
        if abs(v) >= 1000:
            return f"{v:,.0f}".replace(",", "\u202f")
        return f"{v:.{dec}f}"

    return FuncFormatter(_marca)


def _marca_eje(v: float, _pos=None) -> str:
    """Marcas de eje sin notación científica (matplotlib pasa a 1e5 con valores
    como 300 000)."""
    if abs(v) >= 1000:
        return f"{v:,.0f}".replace(",", "\u202f")
    return f"{v:g}"


_MARCAS = FuncFormatter(_marca_eje)


# ── Una página ───────────────────────────────────────────────────────────────


class _Pagina:
    """Hoja oficio con cabecera, pie y cursor de altura (en pulgadas, desde arriba)."""

    def __init__(self, titulo: str, id_sujeto: str, id_analisis: str, generado: str):
        self.fig = Figure(figsize=(ANCHO_IN, ALTO_IN), dpi=100)
        self.fig.patch.set_facecolor("white")

        self.ejes(0, 0, ANCHO_IN, _ALTO_CABECERA).set_facecolor(NAVY)
        self.ejes(0, _ALTO_CABECERA - 0.07, ANCHO_IN, 0.07).set_facecolor(AZUL)
        self.texto(
            MARGEN_IN, 0.13, "INFORME T2*  ·  MAPAS DE AGUA Y GRASA  ·  HUESO CORTICAL",
            size=7.5, color="#B9C6E4", bold=True,
        )
        self.texto(MARGEN_IN, 0.33, f"Sujeto de prueba   {id_sujeto}", size=13.5, color="white", bold=True)
        self.texto(MARGEN_IN, 0.66, titulo, size=9.5, color="#DCE4F5")
        self.texto(ANCHO_IN - MARGEN_IN, 0.33, f"Análisis   {id_analisis}", size=9.5, color="white", bold=True, ha="right")
        self.texto(ANCHO_IN - MARGEN_IN, 0.60, f"Generado   {generado}", size=7.5, color="#B9C6E4", ha="right")
        self.y = _ALTO_CABECERA + 0.14

    def ejes(self, x: float, y: float, w: float, h: float, limpio: bool = True):
        """Ejes de w×h pulgadas en (x, y) desde la esquina superior izquierda."""
        ax = self.fig.add_axes([x / ANCHO_IN, (ALTO_IN - y - h) / ALTO_IN, w / ANCHO_IN, h / ALTO_IN])
        if limpio:
            ax.set_xticks([])
            ax.set_yticks([])
            for s in ax.spines.values():
                s.set_visible(False)
        return ax

    def texto(self, x: float, y: float, s: str, size: float = 8, color: str = TEXTO,
              ha: str = "left", bold: bool = False):
        return self.fig.text(
            x / ANCHO_IN, 1 - y / ALTO_IN, s, fontsize=size, color=color, ha=ha, va="top",
            fontweight="bold" if bold else "normal",
        )

    def parrafo(self, x: float, y: float, w: float, texto: str, size: float = 7.2,
                color: str = GRIS, inter: float = 1.32) -> float:
        """Párrafo ajustado a `w`; devuelve el alto que ocupa."""
        lineas = _envolver(texto, w, size)
        alto_linea = size * inter / 72
        for i, linea in enumerate(lineas):
            self.texto(x, y + i * alto_linea, linea, size=size, color=color)
        return len(lineas) * alto_linea

    def seccion(self, titulo: str, color: str = AZUL) -> None:
        self.texto(MARGEN_IN, self.y, titulo, size=11, color=NAVY, bold=True)
        self.ejes(MARGEN_IN, self.y + 0.245, 1.2, 0.032).set_facecolor(color)
        self.y += 0.42

    def pie(self, n: int, total: int) -> None:
        y = ALTO_IN - 0.38
        self.ejes(MARGEN_IN, y - 0.07, W_IN, 0.012).set_facecolor(BORDE)
        self.texto(MARGEN_IN, y, "MRI-US · mapas-t2 · Informe en tamaño oficio (8,5 × 14 in)",
                   size=7, color=GRIS)
        self.texto(ANCHO_IN - MARGEN_IN, y, f"Página {n} de {total}", size=7, color=GRIS, ha="right")


def _rect(x: float, y: float, w: float, h: float, color: str) -> Rectangle:
    return Rectangle((x, y), w, h, facecolor=color, edgecolor="none")


def _tabla(pag: _Pagina, x: float, y: float, w: float, columnas: Sequence[str],
           filas: Sequence[Sequence[Any]], anchos: Sequence[float], size: float = 8.0,
           alto: float = 0.235) -> float:
    """Tabla con cabecera y filas alternadas; devuelve el alto que ocupa."""
    anchos = [a / sum(anchos) * w for a in anchos]
    cuerpo = [
        [_envolver(v, a - 0.12, size) for v, a in zip(fila, anchos)]
        for fila in filas
    ]
    alto_cab = alto + 0.03
    alto_filas = [max(len(c) for c in celdas) * alto for celdas in cuerpo]
    h = alto_cab + sum(alto_filas)

    ax = pag.ejes(x, y, w, h)
    ax.set_xlim(0, w)
    ax.set_ylim(0, h)
    ax.set_axis_off()
    ax.add_patch(_rect(0, h - alto_cab, w, alto_cab, NAVY))
    cx = 0.0
    for c, a in zip(columnas, anchos):
        ax.text(cx + 0.06, h - alto_cab / 2, c, color="white", fontsize=size,
                fontweight="bold", va="center", ha="left")
        cx += a
    cy = h - alto_cab
    for i, (celdas, af) in enumerate(zip(cuerpo, alto_filas)):
        if i % 2 == 0:
            ax.add_patch(_rect(0, cy - af, w, af, ZEBRA))
        cx = 0.0
        for lineas, a in zip(celdas, anchos):
            n = len(lineas)
            for k, linea in enumerate(lineas):
                ax.text(cx + 0.06, cy - af / 2 + (n / 2 - k - 0.5) * alto, linea,
                        fontsize=size, va="center", ha="left", color=TEXTO)
            cx += a
        ax.plot([0, w], [cy - af, cy - af], color=BORDE, lw=0.5)
        cy -= af
    return h


# ── Imágenes ─────────────────────────────────────────────────────────────────


def _recorte(mascaras: Sequence[Optional[np.ndarray]], forma: Tuple[int, int],
             margen: float = 0.30, min_lado: int = 32) -> Tuple[int, int, int, int]:
    """
    (y0, y1, x0, x1): caja CUADRADA que encierra los píxeles marcados, con un
    margen a cada lado. Es el zoom de todos los mapas del informe. Las imágenes
    del módulo usan la misma regla (`encuadre.recorte_de_mascara`) sin el piso
    de 32 px: ese piso es sólo del informe, su salida no cambia.
    """
    return recorte_de_mascara(mascaras, forma, margen, min_lado)


def _anatomia(mapas: Sequence[MapaT2]) -> Optional[np.ndarray]:
    """
    La MISMA anatomía del overlay (primer eco alineado, uint16). Si la carpeta
    de anatomía ya no está, el primer eco de la serie con la que se calculó el
    mapa; si tampoco, None (las imágenes salen sobre fondo oscuro).
    """
    inp = mapas[0].meta.get("input") or {}
    date, folder, algorithm = inp.get("date"), inp.get("folder"), inp.get("algoritmo")
    shape = mapas[0].arrays()["T2"].shape
    if date and folder and algorithm:
        try:
            img = cargar_anatomia(date, folder, algorithm, inp.get("image_type", "magnitude"))
            if img.shape == shape:
                return img
        except AnatomiaNoDisponible:
            pass
    for m in mapas:
        serie = serie_del_mapa(m)
        if serie is not None and serie[0].shape[:2] == shape:
            return serie[0][:, :, 0]
    return None


def _panel_de_mapa(
    m: MapaT2, nombre: str, cmap: str, unidad: Optional[str], abs_: bool = False,
    simetrico: bool = False, vmax_fijo: Optional[float] = None, techo_vmin: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    """
    Un mapa `.npy` del job listo para dibujar: valores, máscara de píxeles
    ajustados y escala (p2–p98, para que un valor extremo no apriete todo el
    colormap). None si el archivo no existe.

    `vmax_fijo` / `techo_vmin`: para R², 1 arriba y nunca más de 0,99 abajo.
    En las series agua/grasa el R² es 1,000000 en casi todos los píxeles (la
    serie es mono-exponencial por construcción) y p2–p98 da una escala de
    10⁻⁶ donde los cinco ticks dicen lo mismo.
    """
    a = m.imagen(nombre)
    if a is None:
        return None
    valores = np.abs(a).astype(float) if abs_ else a.astype(float)
    mascara = m.arrays()["clasif"]["fitted_mask"] & np.isfinite(valores)
    v = valores[mascara]
    if v.size == 0:
        vmin, vmax = 0.0, 1.0
    elif simetrico:
        vmax = float(np.percentile(np.abs(v), 98))
        vmin, vmax = (-vmax, vmax) if vmax > 0 else (-1.0, 1.0)
    else:
        vmin, vmax = (float(x) for x in np.percentile(v, [2, 98]))
        if techo_vmin is not None:
            vmin = min(vmin, techo_vmin)
        if vmax_fijo is not None:
            vmax = vmax_fijo
        if vmax <= vmin:
            vmax = vmin + 1.0
    return _panel(valores, mascara, cmap, vmin, vmax, unidad, v)


def _panel(valores: np.ndarray, mascara: np.ndarray, cmap: str, vmin: float, vmax: float,
           unidad: Optional[str], v: np.ndarray, alpha: float = 1.0) -> Dict[str, Any]:
    """Panel listo para `_fila_paneles` más el resumen numérico de su pie."""
    dec = _decimas(vmin, vmax)
    resumen = (
        f"n = {v.size} · mediana {_num(np.median(v), dec)}"
        f" · p5–p95: {_num(np.percentile(v, 5), dec)} – {_num(np.percentile(v, 95), dec)}"
        if v.size else "Sin píxeles ajustados."
    )
    return {
        "valores": valores, "mascara": mascara, "cmap": cmap, "vmin": vmin,
        "vmax": vmax, "alpha": alpha, "unidad": unidad, "resumen": resumen, "v": v,
    }


def _panel_t2(m: MapaT2) -> Dict[str, Any]:
    """El overlay T2* del análisis: escala guardada (overlay_params) o p5–p95
    como la interfaz; divergidos fuera."""
    arr = m.arrays()
    fitted = arr["clasif"]["fitted_mask"]
    ov = m.meta.get("overlay_params")
    ov = ov if isinstance(ov, dict) else {}
    vmin, vmax = ov.get("vmin_us"), ov.get("vmax_us")
    try:
        ok_escala = vmin is not None and vmax is not None and float(vmax) > float(vmin) \
            and math.isfinite(float(vmin)) and math.isfinite(float(vmax))
    except (TypeError, ValueError):
        ok_escala = False
    if ok_escala:
        vmin, vmax = float(vmin), float(vmax)
    else:
        vmin, vmax = auto_vmin_vmax(arr["T2"], fitted)
    if vmax <= vmin:
        vmax = vmin + 1.0
    st = m.stats()
    p = _panel(arr["T2"].astype(float), fitted, ov.get("colormap") or "viridis", vmin, vmax,
               "µs", arr["T2"][fitted].astype(float),
               alpha=ov.get("alpha", 0.65) if ov.get("alpha") is not None else 0.65)
    p.update({
        "mediana": st["t2_median_us"], "p05": st["t2_p05_us"], "p95": st["t2_p95_us"],
        "n": st["n_pixels_fitted"], "divergidos": int(st["n_pixels_diverged"]),
        "personalizada": ok_escala,
    })
    return p


def _panel_pi(m: MapaT2) -> Optional[Dict[str, Any]]:
    pi = m.imagen("PI_map.npy")
    if pi is None:
        return None
    info = m.meta.get("pi")
    info = info if isinstance(info, dict) else {}
    valores = pi.astype(float)
    mascara = np.isfinite(valores)
    v = valores[mascara]
    vmin, vmax = info.get("vmin"), info.get("vmax")
    if vmin is None or vmax is None or not (float(vmax) > float(vmin)):
        vmin, vmax = (float(x) for x in np.percentile(v, [2, 98])) if v.size else (0.0, 1.0)
    p = _panel(valores, mascara, info.get("colormap") or "viridis", float(vmin), float(vmax), "%", v,
               alpha=info.get("alpha", 0.65) if info.get("alpha") is not None else 0.65)
    p["te"] = (info.get("te_corto_efectivo_us"), info.get("te_largo_efectivo_us"))
    return p


def _borde(ax) -> None:
    for s in ax.spines.values():
        s.set_visible(True)
        s.set_color(BORDE)


def _fila_paneles(
    pag: _Pagina, y: float, paneles: Sequence[Optional[Dict[str, Any]]],
    anatomia8: Optional[np.ndarray], forma: Tuple[int, int],
    recorte: Optional[Tuple[int, int, int, int]] = None,
) -> float:
    """
    Hasta tres imágenes por fila (imagen + barra de color a la derecha; título
    y pie los pone `_titulos_y_pies`). Con `recorte` se muestra sólo esa caja
    (zoom). Las celdas sin panel quedan vacías. Devuelve la y siguiente.
    """
    y0, y1, x0, x1 = recorte or (0, forma[0], 0, forma[1])
    base = anatomia8 if anatomia8 is not None else np.zeros(forma, np.uint8)
    for i in range(3):
        p = paneles[i] if i < len(paneles) else None
        if p is None:
            continue
        x = MARGEN_IN + i * _ANCHO_CELDA
        ax = pag.ejes(x, y + 0.25, _LADO, _LADO)
        ax.imshow(base[y0:y1, x0:x1], cmap="gray", vmin=0, vmax=255, interpolation="nearest")
        disp = np.full(p["valores"].shape, np.nan)
        disp[p["mascara"]] = p["valores"][p["mascara"]]
        im = ax.imshow(disp[y0:y1, x0:x1], cmap=p["cmap"], vmin=p["vmin"], vmax=p["vmax"],
                       alpha=p["alpha"], interpolation="nearest")
        _borde(ax)
        cax = pag.ejes(x + _LADO + 0.05, y + 0.25, 0.12, _LADO, limpio=False)
        cbar = pag.fig.colorbar(im, cax=cax)
        cbar.ax.tick_params(labelsize=6.5, length=2, pad=1.5)
        cbar.ax.yaxis.set_major_formatter(_formato_escala(p["vmin"], p["vmax"]))
        cbar.ax.yaxis.set_major_locator(MaxNLocator(5))
        # Sin rótulo de unidad en la barra: la unidad va en el pie de cada
        # panel. Un rótulo a la derecha de las marcas cae bajo el panel vecino.
    return y + _ALTO_CELDA


def _titulos_y_pies(pag: _Pagina, y: float, paneles: Sequence[Tuple[str, str, str]]) -> None:
    """(título, pie, color) de cada celda de la fila que empieza en `y`."""
    for i, (titulo, pie, color) in enumerate(paneles):
        x = MARGEN_IN + i * _ANCHO_CELDA
        pag.texto(x, y, titulo, size=8.8, color=color, bold=True)
        pag.parrafo(x, y + 0.25 + _LADO + 0.05, _ANCHO_CELDA - 0.12, pie, size=6.7)


def _celda_texto(pag: _Pagina, i: int, y: float, titulo: str, texto: str, color: str = NAVY) -> None:
    x = MARGEN_IN + i * _ANCHO_CELDA
    pag.texto(x, y, titulo, size=8.8, color=color, bold=True)
    pag.parrafo(x, y + 0.28, _ANCHO_CELDA - 0.12, texto, size=7.5, color=GRIS)


def _celda_series_que_faltan(series: Sequence[str]) -> Tuple[str, str]:
    """(título, texto) de la celda que queda libre cuando la sesión no tiene las tres series."""
    if list(series) == ["total"]:
        return (
            "Sin más series",
            "Este análisis se calculó sin separación agua/grasa: no hay mapas Water ni Fat en su sesión.",
        )
    presentes = [SERIE_LABEL[s] for s in series]
    faltan = [SERIE_LABEL[s] for s in ("total", "water", "fat") if s not in set(series)]
    return (
        "Series no calculadas",
        ("De esta sesión sólo está en disco el mapa " if len(presentes) == 1
         else "De esta sesión sólo están en disco los mapas ")
        + " y ".join(presentes)
        + f": no hay mapa {' ni '.join(faltan)} calculado."
    )


def _imagen(
    pag: _Pagina, i: int, y: float, base: np.ndarray, forma: Tuple[int, int],
    recorte: Optional[Tuple[int, int, int, int]] = None,
    capas: Sequence[Tuple[np.ndarray, str, float]] = (),
    lineas: Sequence[Tuple[List[List[float]], str]] = (),
) -> None:
    """Imagen sin colorbar (anatomía, segmentación) en la celda `i`."""
    y0, y1, x0, x1 = recorte or (0, forma[0], 0, forma[1])
    ax = pag.ejes(MARGEN_IN + i * _ANCHO_CELDA, y + 0.25, _LADO, _LADO)
    ax.imshow(base[y0:y1, x0:x1], cmap="gray", vmin=0, vmax=255, interpolation="nearest")
    for mascara, color, alpha in capas:
        capa = np.full(mascara.shape, np.nan)
        capa[mascara.astype(bool)] = 1.0
        ax.imshow(capa[y0:y1, x0:x1], cmap=_cmap_un_color(color), vmin=0, vmax=1,
                  alpha=alpha, interpolation="nearest")
    for pts, color in lineas:
        if len(pts) >= 2:
            # Coordenadas RELATIVAS al recorte: el eje muestra base[y0:y1, x0:x1]
            xs = [p[0] - x0 + 0.5 for p in pts] + [pts[0][0] - x0 + 0.5]
            ys = [p[1] - y0 + 0.5 for p in pts] + [pts[0][1] - y0 + 0.5]
            ax.plot(xs, ys, color=color, lw=1.1)
    # Un polígono que sale del recorte re-escalaba los ejes y dejaba la imagen
    # en una esquina: la vista es SIEMPRE el recorte.
    ax.set_xlim(-0.5, (x1 - x0) - 0.5)
    ax.set_ylim((y1 - y0) - 0.5, -0.5)
    _borde(ax)


def _cmap_un_color(color: str) -> LinearSegmentedColormap:
    return LinearSegmentedColormap.from_list("tinte", [color, color])


# ── Gráficos de distribución ─────────────────────────────────────────────────


def _ejes_chart(pag: _Pagina, x: float, y: float, w: float, h: float, titulo: str):
    pag.texto(x, y, titulo, size=9.3, color=NAVY, bold=True)
    ax = pag.ejes(x, y + 0.22, w, h, limpio=False)
    ax.tick_params(labelsize=7.3, length=2.5)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.grid(axis="y", color=BORDE, lw=0.6)
    ax.set_axisbelow(True)
    return ax


def _chart_histograma(pag: _Pagina, y: float, mapas: Sequence[MapaT2]) -> float:
    """EL gráfico de la interfaz: el histograma propio de cada serie (50 bins
    entre su mínimo y su máximo) sobre un eje lineal común."""
    alto = 2.75
    ax = _ejes_chart(pag, MARGEN_IN, y, W_IN, alto, "Distribución T2* (µs) — histogramas superpuestos")
    lo, hi, ymax = np.inf, -np.inf, 0.0
    for m in mapas:
        hist = m.stats()["histogram"]
        if not hist["counts"]:
            continue
        edges = np.asarray(hist["bins_us"], dtype=float)
        counts = np.asarray(hist["counts"], dtype=float)
        c = SERIE_COLOR[m.serie]
        ax.fill_between(edges, np.r_[counts, counts[-1]], 0, step="post", color=c, alpha=0.40, linewidth=0)
        ax.step(edges, np.r_[counts, counts[-1]], where="post", color=c, linewidth=1.5,
                label=f"{m.label()}  (n = {m.stats()['n_pixels_fitted']})")
        lo, hi, ymax = min(lo, edges[0]), max(hi, edges[-1]), max(ymax, counts.max())
    if np.isfinite(lo):
        ax.set_xlim(lo, hi)
        ax.set_ylim(0, ymax * 1.14)
        handles, labels = ax.get_legend_handles_labels()
        ax.legend(handles, labels, loc="upper right", frameon=False, fontsize=7.6)
    else:
        ax.text(0.5, 0.5, "Sin píxeles ajustados", transform=ax.transAxes,
                ha="center", va="center", color=GRIS)
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
    ax.set_xlabel("T2* (µs)", fontsize=8.3)
    ax.set_ylabel("Píxeles", fontsize=8.3)
    ax.xaxis.set_major_formatter(_MARCAS)
    ax.xaxis.set_major_locator(MaxNLocator(7))
    return y + 0.22 + alto + _ALTO_EJES_X


def _chart_log(pag: _Pagina, y: float, mapas: Sequence[MapaT2]) -> float:
    """Mismo dato con eje logarítmico y bins comunes: los T2* cruzan dos
    décadas y en lineal casi todo se apila en los primeros bins."""
    alto = 2.45
    ax = _ejes_chart(pag, MARGEN_IN, y, W_IN / 2 - 0.2, alto, "Escala logarítmica — fracción de píxeles")
    # Mismos bordes que la interfaz: rango real de las series (los del
    # histograma propio faltan si su rango era degenerado) y extremos exactos.
    edges = bordes_log(mapas)
    if edges is not None:
        lo, hi = float(edges[0]), float(edges[-1])
        centros = np.sqrt(edges[:-1] * edges[1:])
        for m in mapas:
            px = m.pixels()
            if px.size == 0:
                continue
            frac = np.histogram(px, bins=edges)[0] / px.size
            ax.step(centros, frac, where="mid", color=SERIE_COLOR[m.serie], linewidth=1.5)
            ax.plot(centros, frac, "o", color=SERIE_COLOR[m.serie], markersize=2.2)
        ax.set_xscale("log")
        ax.set_xlim(lo / 1.15, hi * 1.15)
    else:
        ax.text(0.5, 0.5, "No disponible (sin píxeles ajustados, valores ≤ 0 o rango degenerado)",
                transform=ax.transAxes, ha="center", va="center", color=GRIS, fontsize=7)
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
    ax.set_xlabel("T2* (µs)", fontsize=8)
    ax.set_ylabel("Fracción de píxeles", fontsize=8)
    ax.xaxis.set_major_formatter(_MARCAS)
    ax.xaxis.set_minor_formatter(NullFormatter())
    return y + 0.22 + alto + _ALTO_EJES_X


def _chart_ecdf(pag: _Pagina, y: float, mapas: Sequence[MapaT2]) -> float:
    """Distribución acumulada en el mismo eje lineal: la comparación sin bins."""
    alto = 2.45
    ax = _ejes_chart(pag, MARGEN_IN + W_IN / 2 + 0.2, y, W_IN / 2 - 0.2, alto, "Distribución acumulada")
    lo, hi = np.inf, -np.inf
    for m in mapas:
        px = m.pixels()
        if px.size == 0:
            continue
        xs = np.sort(px)
        ys = np.arange(1, xs.size + 1) / xs.size * 100
        ax.step(xs, ys, where="post", color=SERIE_COLOR[m.serie], linewidth=1.5, label=m.label())
        lo, hi = min(lo, xs[0]), max(hi, xs[-1])
    if np.isfinite(lo):
        if hi <= lo:
            # Un único T2* en toda la serie: el eje necesita algo de ancho.
            margen = max(abs(lo) * 0.1, 1.0)
            lo, hi = lo - margen, hi + margen
        ax.set_xlim(lo, hi)
        ax.legend(loc="lower right", frameon=False, fontsize=7.6)
    else:
        ax.text(0.5, 0.5, "Sin píxeles ajustados", transform=ax.transAxes,
                ha="center", va="center", color=GRIS)
        ax.set_xlim(0, 1)
    ax.set_ylim(0, 102)
    ax.set_xlabel("T2* (µs)", fontsize=8)
    ax.set_ylabel("Píxeles acumulados (%)", fontsize=8)
    ax.xaxis.set_major_formatter(_MARCAS)
    ax.xaxis.set_major_locator(MaxNLocator(5))
    return y + 0.22 + alto + _ALTO_EJES_X


# ── Contenido de texto ───────────────────────────────────────────────────────


def _texto(v: Any) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "—"
    return str(v)


def _pares_identidad(principal: MapaT2, mapas: Sequence[MapaT2],
                     wf: Optional[Dict[str, Any]]) -> List[List[str]]:
    """La tabla de identificación: a la izquierda el análisis, a la derecha su
    sesión y el origen de la serie."""
    m = principal
    meta = m.meta
    inp = meta.get("input") or {}
    params = meta.get("params") or {}
    fuente = inp.get("fuente") or {}
    st = m.stats()

    otros = [(x.label(), x.t2_map_id) for x in mapas if x is not m]
    r2c = (meta.get("modelo_serie") or {}).get("r2_compartido", fuente.get("r2_compartido"))
    if r2c is None:
        # Toda serie separada por hmrGC nace de un R2* compartido; la total es la medida
        r2c = bool(m.serie != "total" and wf is not None)

    izq: List[Tuple[str, Any]] = [
        ("Carpeta de reconstrucción", m.carpeta),
        ("Fecha de reconstrucción", m.fecha_recon),
        ("Hora de adquisición", hora_de(m.carpeta)),
        ("Algoritmo", (inp.get("algoritmo") or "").upper()),
        ("Tipo de imagen", inp.get("image_type")),
        ("Modelo de ajuste", params.get("modelo")),
        ("Umbral de SNR", _num(params.get("threshold_snr"), 1)),
        ("Ruido σ", f"{_num(params.get('noise_std'), 1)} cuentas"),
        ("Creado", (meta.get("created_at") or "")[:19].replace("T", "  ")),
        ("Duración del cálculo", f"{_num(meta.get('elapsed_s'), 1)} s"),
        ("Píxeles ajustados", f"{st['n_pixels_fitted']} de {st['n_pixels_cortical']} en la máscara"),
    ]
    der: List[Tuple[str, Any]] = [
        ("Serie de este informe", m.label()),
        ("Id del análisis", m.t2_map_id),
    ]
    der += [(f"T2* {label} (misma sesión)", jid) for label, jid in otros]
    inp_wf = (wf["meta"].get("input") or {}) if wf else {}
    entrada_hmrgc = inp_wf.get("entrada_hmrgc") or {}
    fase = entrada_hmrgc.get("fase_preservada")
    if fase is None:
        # Separaciones anteriores al registro explícito de qué entró a hmrGC.
        fase = inp_wf.get("fase_preservada")
    rejilla = ((wf["meta"].get("modelo_serie") or {}).get("rejilla_r2s_hmrgc") if wf else None) or {}
    paso = rejilla.get("r2s_paso_s_inv")
    residuo_ajuste = (
        ((wf["meta"].get("stats") or {}).get("residuo_ajuste")) if wf else None
    )
    der += [
        ("Separación agua/grasa", wf["wf_id"] if wf else "sin separación"),
        ("Segmentación", m.segmentation_ref or "—"),
        ("Serie leída de", {"png": "PNG (cuantizado)", "npy": "NumPy flotante"}.get(fuente.get("formato"), "—")),
        ("Imágenes alineadas", _si_no(fuente.get("alineadas"))),
        ("Decaimiento intacto", _si_no(fuente.get("decaimiento_intacto"))),
        ("R2* compartido agua/grasa", _si_no(r2c)),
        (
            "Qué entró a hmrGC",
            "—" if wf is None else
            "no registrado" if fase is None else
            "ecos complejos · fase conservada" if fase else "magnitud · fase = 0",
        ),
        (
            "Rejilla R2* de hmrGC",
            "—" if wf is None else
            "no registrada" if not paso else
            f"paso {_num(float(paso))} s⁻¹ · T2* máx. {_num(rejilla.get('t2_max_representable_ms'))} ms",
        ),
        (
            "Residuo del ajuste (mediana · peor eco)",
            "—" if wf is None else
            "no registrado" if residuo_ajuste is None else
            f"{_pct(residuo_ajuste.get('mediana'))} · {_num(residuo_ajuste.get('eco_peor_te_us'))} µs "
            f"({_pct(residuo_ajuste.get('eco_peor_residuo'))})",
        ),
    ]
    n = max(len(izq), len(der))
    izq += [("", "")] * (n - len(izq))
    der += [("", "")] * (n - len(der))
    return [[a, _texto(v), c, _texto(v2)] for (a, v), (c, v2) in zip(izq, der)]


def _ficha_sujeto(id_sujeto: str) -> List[Tuple[str, str]]:
    """
    Los datos descriptivos de `Paciente` (vacío si no hay ficha). Es un
    resumen: el Excel general lleva la ficha completa.
    """
    try:
        from app.services import parse_service
        fichas = {f.get("codigo_estudio"): f for f in parse_service.listar_pacientes()}
    except Exception:
        return []
    f = fichas.get(id_sujeto) or {}
    if not f:
        return []

    def v(clave: str, sufijo: str = "", dec: int = 1) -> str:
        x = f.get(clave)
        if x is None or x == "":
            return "—"
        if isinstance(x, bool):
            return "sí" if x else "no"
        if isinstance(x, (int, float)):
            return f"{_num(x, 0 if float(x).is_integer() else dec)}{sufijo}"
        x = str(x)
        return x if len(x) <= 24 else x[:23] + "…"

    riesgo = f.get("condicion_riesgo")
    if isinstance(riesgo, (list, tuple)):
        riesgo = ", ".join(str(r) for r in riesgo)
    return [
        ("Sexo", v("sexo")),
        ("Edad", v("edad", " años")),
        ("Sitio anatómico", v("sitio_anatomico")),
        ("IMC", v("imc", " kg/m²")),
        ("Nivel de deporte", v("nivel_deporte")),
        ("Días ejercicio/semana", v("dias_ejercicio_semana")),
        ("Horas ejercicio/día", v("horas_ejercicio_dia")),
        ("Toma fármaco", v("toma_farmaco")),
        ("Condición de riesgo", _texto(riesgo) if riesgo else "—"),
        ("FRAX", v("frax_score")),
        ("Grosor cortical (MRI)", v("ct_th_mri", " mm")),
        ("Fecha adquisición", v("fecha_adquisicion")),
    ]


def _tes_texto(inp: dict) -> str:
    tes = inp.get("te_us_list") or []
    if not tes:
        return "—"
    return f"{len(tes)} ecos:  " + " · ".join(_num(t) for t in tes) + " µs"


def _texto_recorte(recorte: Tuple[int, int, int, int]) -> str:
    y0, y1, x0, x1 = recorte
    return f"recorte {x1 - x0} × {y1 - y0} px"


def _pie_t2(m: MapaT2, p: Dict[str, Any], recorte: Tuple[int, int, int, int]) -> str:
    escala = "escala elegida en la interfaz" if p.get("personalizada") else "escala p5–p95"
    texto = (
        f"{m.t2_map_id}\n"
        f"n = {p['n']} píxeles · mediana {_us(p['mediana'])}\n"
        f"p5–p95: {_us(p['p05'])} – {_us(p['p95'])}\n"
        f"Color: {_us(p['vmin'])} – {_us(p['vmax'])} µs ({escala})"
    )
    if p.get("divergidos"):
        texto += f" · {p['divergidos']} divergidos sin dibujar"
    return texto


def _notas_distribucion(mapas: Sequence[MapaT2]) -> List[str]:
    notas = [
        "Histogramas tal como en la interfaz: 50 bins entre el mínimo y el máximo de cada serie. "
        "Los bins de una serie NO coinciden con los de otra; el eje logarítmico y la acumulada "
        "usan el mismo eje para todas y son la comparación directa.",
    ]
    partes = []
    for m in mapas:
        f = (m.meta.get("input") or {}).get("fuente") or {}
        partes.append(
            f"{m.label()}: "
            + {"png": "PNG cuantizado (decaimiento aplanado)",
               "npy": "NumPy flotante (decaimiento intacto)"}.get(f.get("formato"), "—")
        )
    notas.append("Serie con la que se calculó cada mapa — " + " · ".join(partes) + ".")
    if any(m.serie != "total" for m in mapas):
        notas.append(NOTA_R2_COMPARTIDO)
    divergidos = sum(int(m.stats()["n_pixels_diverged"]) for m in mapas)
    notas.append(
        "Los píxeles con ajuste divergido (T2* ≳ 10⁹ µs) no entran en ninguna de estas curvas ni en "
        f"la tabla. En esta sesión: {divergidos}."
    )
    return notas


def _notas_finales(principal: MapaT2, mapas: Sequence[MapaT2], wf: Optional[Dict[str, Any]],
                   recorte: Tuple[int, int, int, int], nombre_excel: str) -> List[str]:
    """
    Notas de cierre. Cortas a propósito: la página 4 lleva tres filas de
    imágenes y las notas tienen que caber debajo sin pasar a otra página.
    """
    st = principal.stats()
    notas = [
        f"Imágenes recortadas alrededor de la segmentación ({_texto_recorte(recorte)}); la anatomía "
        "completa sale a campo de vista. Cada mapa usa su propia escala de color (barra a la derecha): "
        "p5–p95 de sus píxeles ajustados, salvo que el overlay se haya regenerado con otra escala."
    ]
    if wf is not None:
        inp_wf = wf["meta"].get("input") or {}
        entrada = inp_wf.get("entrada_hmrgc") or {}
        fase = entrada.get("fase_preservada")
        if fase is None:
            # Separaciones anteriores al registro explícito de qué entró a hmrGC.
            fase = inp_wf.get("fase_preservada")
        if fase is None:
            notas.append(
                "Fase: a hmrGC entró la magnitud de los ecos alineados (fase = 0); esta separación es "
                "anterior al registro explícito del dato."
            )
        else:
            nota_fase = (
                "Fase: a hmrGC entró sólo la magnitud de los ecos alineados (fase = 0)."
                if not fase else
                "Fase: a hmrGC entraron los ecos complejos de la reconstrucción (archivos .npy, con su "
                "fase); ningún PNG participa en la separación."
            )
            if entrada.get("serie_compleja_disponible"):
                nota_fase += (
                    " La reconstrucción sí guarda los ecos complejos (numpy/complex_alineadas), "
                    "pero no entran al modelo."
                )
            notas.append(nota_fase)
        r2_perfecto = False
        if principal.serie != "total":
            r2a = principal.imagen("R2_map.npy")
            fitted = principal.arrays()["clasif"]["fitted_mask"]
            r2_perfecto = (
                r2a is not None and fitted.any()
                and float(np.nanpercentile(r2a[fitted].astype(float), 50)) >= 0.99999
            )
        notas.append(
            "Los cinco mapas de hmrGC van enmascarados a la región del ajuste. Las series Water y Fat "
            "se RECONSTRUYEN desde el mapa R2* —un solo R2* por píxel, común a agua y grasa—: el T2* "
            "de agua re-deriva 1/R2* y el de grasa arrastra la envolvente multi-pico de su espectro. "
            "Un T2* independiente para agua y grasa exige evaluar otro modelo de ajuste."
            + (" Por eso el R² de este mapa es 1,000000 en casi todos los píxeles: la serie es "
               "mono-exponencial por construcción; ese R² avala la reconstrucción, no una medida "
               "independiente." if r2_perfecto else "")
        )
        rejilla = (wf["meta"].get("modelo_serie") or {}).get("rejilla_r2s_hmrgc") or {}
        paso = rejilla.get("r2s_paso_s_inv")
        if paso:
            rango = rejilla.get("r2s_rango_s_inv") or [0, 0]
            nodos = ", ".join(_num(1e3 / (float(paso) * k)) for k in (1, 2, 3, 4))
            notas.append(
                f"Rejilla de hmrGC: el mapa R2* sólo toma múltiplos de {_num(float(paso))} s⁻¹ entre "
                f"{_num(float(rango[0]))} y {_num(float(rango[1]))} s⁻¹"
                + (f" ({rejilla['n_valores_distintos']} valores distintos aquí)"
                   if rejilla.get("n_valores_distintos") else "")
                + f": el T2* de origen está cuantizado ({nodos} ms…) y ninguno pasa de "
                f"{_num(rejilla.get('t2_max_representable_ms'))} ms; un T2* de agua en ese techo es "
                "hmrGC eligiendo su primer nodo distinto de cero."
            )
    if st["n_pixels_diverged"]:
        notas.append(
            f"{st['n_pixels_diverged']} píxel(es) con ajuste divergido: no se dibujan ni entran en las "
            "estadísticas; están listados en el Excel (hoja Pixeles_no_ajustados)."
        )
    notas.append(
        "PI = índice de porosidad dual-eco, 100·S(TE largo)/S(TE corto) sobre la señal cruda; sólo si "
        "se calculó en la interfaz."
    )
    if len(mapas) == 1 and principal.serie == "total":
        notas.append("Este análisis se calculó sin separación agua/grasa: no hay mapas Water ni Fat en su sesión.")
    elif len(mapas) < 3:
        presentes = [m.label() for m in mapas]
        faltan = [SERIE_LABEL[s] for s in ("total", "water", "fat") if s not in {m.serie for m in mapas}]
        notas.append(
            ("De esta sesión sólo está en disco el mapa " if len(presentes) == 1
             else "De esta sesión están en disco los mapas ")
            + " y ".join(presentes)
            + f": no hay mapa {' ni '.join(faltan)} calculado."
        )
    notas.append(
        "Datos completos (píxeles, bins, señal por eco, unión con hmrGC) en el Excel "
        f"«{nombre_excel}», con la misma base de nombre que este informe."
    )
    return notas


def _pct(v: Any) -> str:
    """Porcentaje con los decimales que hacen falta para verlo: 0,011 % · 35,4 %."""
    if v is None:
        return "—"
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    if not math.isfinite(f):
        return "—"
    return f"{_num(f, 3 if abs(f) < 1 else 2 if abs(f) < 10 else 1)} %"


def _trazabilidad(m: MapaT2, wf: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """
    De este T2* al R2* de hmrGC del que nació su serie: lo que el ajuste dejó en
    la metadata; en los análisis anteriores a ese registro se calcula ahora
    (comparar dos arrays que ya están en disco).
    """
    traza = (m.meta.get("stats") or {}).get("trazabilidad_r2_origen")
    if traza or wf is None or m.serie == "total":
        return traza
    try:
        from app.services.t2_pixel_service import _trazabilidad_r2_origen

        conv = np.load(m.job_dir / "converged_map.npy").astype(bool)
        return _trazabilidad_r2_origen(wf["wf_id"], m.arrays()["T2"], conv)
    except Exception:
        return None


def _resumen_trazabilidad(mapas: Sequence[MapaT2], wf: Optional[Dict[str, Any]]) -> str:
    """Lo esencial de la trazabilidad en una línea, para cuando no hay celda libre."""
    partes = []
    for m in mapas:
        dif = ((_trazabilidad(m, wf) or {}).get("dif_relativa_t2_vs_inverso_r2s_pct") or {})
        if dif:
            partes.append(f"{m.label()}: mediana {_pct(dif.get('mediana'))}, máx. {_pct(dif.get('max'))}")
    return (
        "Trazabilidad al R2* de origen —diferencia entre el T2* ajustado y 1/R2* de hmrGC, píxel a "
        "píxel—: " + "; ".join(partes) + " (detalle en el Excel)." if partes else ""
    )


def _caja_trazabilidad(pag: _Pagina, i: int, y: float, mapas: Sequence[MapaT2],
                       wf: Optional[Dict[str, Any]]) -> bool:
    """
    La trazabilidad de cada T2* hasta el R2* de hmrGC del que nace su serie, en
    la celda libre `i` de la fila `y` (junto a los mapas de hmrGC). False si no
    se dibujó: no hay trazabilidad para ninguna serie.
    """
    trazas = {
        m.serie: t for m in mapas if m.serie in ("water", "fat")
        for t in [_trazabilidad(m, wf)] if t
    }
    if not trazas:
        return False
    series = [s for s in ("water", "fat") if s in trazas]

    def rango(d: Optional[Dict[str, Any]], escala: float, dec: int) -> str:
        if not d:
            return "—"
        return " – ".join(_num(v / escala, dec if abs(v / escala) < 100 else 0) for v in (d["min"], d["max"]))

    def pct(s: str, clave: str) -> str:
        return _pct((trazas[s].get("dif_relativa_t2_vs_inverso_r2s_pct") or {}).get(clave))

    def techo(s: str) -> str:
        n = trazas[s].get("n_en_techo_rejilla")
        return "—" if n is None else str(n)

    filas: List[List[str]] = [
        ["Píxeles ajustados"] + [str(trazas[s].get("n_ajustados", "—")) for s in series],
        ["R2* de origen (s⁻¹)"] + [rango(trazas[s].get("r2s_origen_s_inv"), 1.0, 0) for s in series],
        ["T2* de origen (ms)"] + [rango(trazas[s].get("t2_origen_us"), 1000.0, 1) for s in series],
        ["Diferencia · mediana"] + [pct(s, "mediana") for s in series],
        ["Diferencia · p95"] + [pct(s, "p95") for s in series],
        ["Diferencia · máx."] + [pct(s, "max") for s in series],
        ["En el techo (rejilla)"] + [techo(s) for s in series],
    ]
    if any(trazas[s].get("n_r2s_cero") for s in series):
        filas.append(["Con R2* = 0 en origen"] + [str(trazas[s].get("n_r2s_cero", 0)) for s in series])

    x = MARGEN_IN + i * _ANCHO_CELDA
    w = _ANCHO_CELDA - 0.12
    pag.texto(x, y, "Trazabilidad al R2* de origen", size=8.8, color=TEAL, bold=True)
    alto = _tabla_en_caja(
        pag, x, y + 0.25, w, ["T2* frente a 1/R2*", "Water", "Fat"][: len(series) + 1],
        filas, [1.32, 0.56, 0.56][: len(series) + 1], size=6.9, alto=0.2, alto_max=_LADO + 0.05,
    )
    pag.parrafo(
        x, y + 0.25 + alto + 0.05, w,
        "Diferencia = |T2* ajustado − 1/R2*| / (1/R2*), sobre los píxeles con R2* > 0 en el mapa de "
        "hmrGC. «Techo»: píxeles con R2* en el primer nodo distinto de cero de la rejilla (el T2* "
        "equivalente más largo que hmrGC puede dar).",
        size=6.7,
    )
    return True


def _filas_percentiles(mapas: Sequence[MapaT2]) -> List[List[str]]:
    ps = [1, 5, 10, 25, 50, 75, 90, 95, 99]
    vals = {
        m.t2_map_id: (np.percentile(m.pixels(), ps) if m.pixels().size else None)
        for m in mapas
    }
    filas: List[List[str]] = []
    for clave, etiqueta in (
        ("n", "Píxeles ajustados"), ("div", "Píxeles con ajuste divergido"),
        ("media", "Media"), ("de", "Desviación estándar"),
        (1, "Percentil 1"), (5, "Percentil 5"), (10, "Percentil 10"), (25, "Percentil 25"),
        (50, "Mediana (percentil 50)"), (75, "Percentil 75"), (90, "Percentil 90"),
        (95, "Percentil 95"), (99, "Percentil 99"),
    ):
        fila: List[str] = [etiqueta]
        for m in mapas:
            st = m.stats()
            v = vals[m.t2_map_id]
            if clave == "n":
                fila.append(str(st["n_pixels_fitted"]))
            elif clave == "div":
                fila.append(str(st["n_pixels_diverged"]))
            elif clave == "media":
                fila.append(_us(st["t2_mean_us"]))
            elif clave == "de":
                fila.append(_us(st["t2_std_us"]))
            else:
                fila.append(_us(v[ps.index(clave)]) if v is not None else "—")
        filas.append(fila)
    return filas


def _paneles_hmrgc(wf: Optional[Dict[str, Any]], cache: Dict[Any, Any],
                   ) -> List[Tuple[str, str, Dict[str, Any]]]:
    """(título, pie, panel) de los cinco mapas de hmrGC, enmascarados a la
    región con la que se ajustó (cortical ∪ médula si se incluyó)."""
    if wf is None:
        return []
    d = wf["job_dir"]
    r2s = cargar_mapa_np(d, "R2s_s_inv.npy")
    if r2s is None:
        return []
    params = wf["meta"].get("params") or {}
    seg_ref = (wf["meta"].get("refs") or {}).get("segmentation_ref")
    cortical, medula, _ = mascaras_segmentacion(seg_ref, r2s.shape, cache)
    if cortical is None:
        region = np.ones(r2s.shape, bool)
    else:
        with_marrow = bool(params.get("include_marrow_in_mask", True)) and medula is not None
        region = cortical | (medula if with_marrow else False)

    out = []
    for titulo, archivo, cmap, unidad, abs_, simetrico, pie in (
        ("R2* — mapa de hmrGC", "R2s_s_inv.npy", "viridis", "s⁻¹", False, False,
         "Tasa de decaimiento R2*. Las series Water y Fat se reconstruyen desde este mapa."),
        ("PDFF — fracción de grasa", "PDFF_percent.npy", "plasma", "%", False, False,
         "Fracción de densidad protónica de grasa; negativa = ajuste no físico."),
        ("Δf — mapa de campo B0", "df_hz.npy", "RdBu_r", "Hz", False, True,
         "Desplazamiento off-resonance estimado por hmrGC."),
        ("Agua — |W|", "water_complex.npy", "magma", "a. u.", True, False,
         "Módulo del mapa de agua (unidades arbitrarias)."),
        ("Grasa — |F|", "fat_complex.npy", "magma", "a. u.", True, False,
         "Módulo del mapa de grasa (unidades arbitrarias)."),
    ):
        valores = cargar_mapa_np(d, archivo)
        if valores is None:
            continue
        v = np.abs(valores).astype(float) if abs_ else valores.astype(float)
        dentro = region & np.isfinite(v)
        vv = v[dentro]
        if vv.size == 0:
            vmin, vmax = 0.0, 1.0
        elif simetrico:
            vmax = float(np.percentile(np.abs(vv), 98))
            vmin, vmax = (-vmax, vmax) if vmax > 0 else (-1.0, 1.0)
        else:
            vmin, vmax = (float(x) for x in np.percentile(vv, [2, 98]))
            if vmax <= vmin:
                vmax = vmin + 1.0
        p = _panel(v, dentro, cmap, vmin, vmax, unidad, vv)
        out.append((titulo, f"{pie}\n{p['resumen']} {unidad or ''}".rstrip(), p))
    return out


# ── Señal por eco ────────────────────────────────────────────────────────────


def _senal_media(m: MapaT2, cache: Dict[Any, Any]) -> Optional[Tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """
    (te_us, media, desviación) de la señal de los píxeles AJUSTADOS del mapa en
    cada eco —la entrada real del ajuste, en cuentas. None si la serie con la
    que se calculó ya no está en disco. La misma función que alimenta la
    pestaña de gráficas de la interfaz.
    """
    return senal_media(m, cache)


def _nota_saturacion() -> str:
    """Qué corrección por saturación T1 aplica el ajuste sobre esta señal."""
    return nota_senal()


def _chart_decaimiento(
    pag: _Pagina, y: float, m: MapaT2, te_us: np.ndarray, media: np.ndarray, de: np.ndarray,
) -> float:
    """
    Señal media de los píxeles ajustados en cada eco (puntos) y la curva guía
    que decae con la T2* mediana del mapa (línea). En eje logarítmico una
    serie mono-exponencial es una recta: las desviaciones se ven a ojo.
    """
    alto = 1.5
    ax = _ejes_chart(pag, MARGEN_IN, y, W_IN, alto, f"Señal media por eco — {m.label()}")
    c = SERIE_COLOR[m.serie]
    te_ms = np.asarray(te_us, dtype=float) / 1000.0
    t2 = m.stats()["t2_median_us"]
    ax.errorbar(te_ms, media, yerr=de, fmt="o", color=c, markersize=4.2, capsize=2,
                elinewidth=0.8, capthick=0.8,
                label=f"Media de los {int(m.stats()['n_pixels_fitted'])} píxeles ajustados ± 1 desviación estándar")
    if t2 and np.isfinite(t2) and t2 > 0 and media[0] > 0:
        tt = np.linspace(te_ms[0], te_ms[-1], 240)
        ax.plot(tt, media[0] * np.exp(-(tt - te_ms[0]) * 1000.0 / t2), "--", color=TEXTO, lw=1.1,
                label=f"Curva guía: decae con la T2* mediana ({_us(t2)})")
    # Log sólo si todo el intervalo media ± de es positivo y hay décadas que ver
    logy = bool(np.all(media - de > 0)) and float(media.max() / media.min()) > 20
    if logy:
        ax.set_yscale("log")
        ax.yaxis.set_minor_formatter(NullFormatter())
    ax.set_xscale("linear")
    ax.set_xlim(0, te_ms[-1] * 1.04)
    ax.set_xlabel("TE (ms)", fontsize=8.3)
    ax.set_ylabel("Señal (cuentas)" + (" — escala log" if logy else ""), fontsize=8.3)
    ax.yaxis.set_major_formatter(_MARCAS)
    ax.xaxis.set_major_locator(MaxNLocator(12))
    handles, labels = ax.get_legend_handles_labels()
    ax.legend(handles, labels, loc="upper right", frameon=False, fontsize=7.4)
    return y + 0.22 + alto + _ALTO_EJES_X


def _filas_senal_por_eco(
    senales: Sequence[Tuple[MapaT2, Optional[Tuple[np.ndarray, np.ndarray, np.ndarray]]]],
) -> List[List[str]]:
    """Una fila por eco: TE y, para cada serie, la señal media ± desviación
    estándar de sus píxeles ajustados (vacío si una serie no está en disco)."""
    vivos = [(m, s) for m, s in senales if s is not None]
    if not vivos:
        return []
    n_ecos = max(len(s[0]) for _, s in vivos)
    filas: List[List[str]] = []
    for i in range(n_ecos):
        fila: List[str] = []
        for j, (m, s) in enumerate(vivos):
            if i < len(s[0]):
                if j == 0:
                    fila = [_num(s[0][i])]
                fila.append(f"{_num(s[1][i], 1)} ± {_num(s[2][i], 1)}")
            else:
                if j == 0:
                    fila = ["—"]
                fila.append("—")
        filas.append(fila)
    return filas


def _alto_de_notas(notas: Sequence[str], size: float = 7.4) -> float:
    """Lo que ocupan unas notas (viñeta + interlineado + separación)."""
    return sum(
        len(_envolver("•  " + n, W_IN, size)) * size * 1.32 / 72 + 0.05 for n in notas
    )


def _tabla_en_caja(
    pag: _Pagina, x: float, y: float, w: float, columnas: Sequence[str],
    filas: Sequence[Sequence[Any]], anchos: Sequence[float], size: float, alto: float,
    alto_max: float,
) -> float:
    """
    `_tabla` recortada a las filas que caben en `alto_max` (las últimas se
    omiten: es una caja de tamaño fijo, p. ej. la ficha junto a una imagen).
    Devuelve el alto que ocupa.
    """
    anchos_px = [a / sum(anchos) * w for a in anchos]
    lineas = [
        max(len(_envolver(v, a - 0.12, size)) for v, a in zip(f, anchos_px))
        for f in filas
    ]
    h, n = alto + 0.03, 0
    while n < len(filas) and h + lineas[n] * alto <= alto_max:
        h += lineas[n] * alto
        n += 1
    _tabla(pag, x, y, w, columnas, list(filas[:n]), anchos, size=size, alto=alto)
    return h


def _tabla_si_cabe(
    pag: _Pagina, columnas: Sequence[str], filas: Sequence[Sequence[Any]],
    anchos: Sequence[float], size: float = 8.0, reserva: float = 0.0,
) -> None:
    """
    Tabla en el cursor de la página dejando libres `reserva` pulgadas debajo,
    con filas más bajas si hace falta para no invadir el pie; si ni así cabe,
    se avisa en su lugar.
    """
    limite = ALTO_IN - 0.55 - reserva
    alto = 0.235
    if pag.y + (len(filas) + 1) * alto + 0.03 > limite:
        alto = max(0.15, (limite - pag.y - 0.03) / (len(filas) + 1))
    if pag.y + (len(filas) + 1) * alto + 0.03 > limite + 0.02:
        pag.y += pag.parrafo(MARGEN_IN, pag.y, W_IN,
                             "La tabla de señal por eco no cabe en esta página: está en el Excel.",
                             size=7.3) + 0.05
        return
    pag.y += _tabla(pag, MARGEN_IN, pag.y, W_IN, columnas, filas, anchos, size=size, alto=alto)


# ── Informe ──────────────────────────────────────────────────────────────────


def reporte_de_analisis(
    t2_map_id: str, diagnostico: Optional[Dict[str, Any]] = None,
) -> Tuple[bytes, str]:
    """
    PDF (tamaño oficio) del análisis `t2_map_id`: identificación e imágenes ·
    distribución T2* · señal por eco · calidad, mapas de hmrGC y notas —cuatro
    páginas; una más si las notas no caben. Devuelve (bytes del PDF, nombre de
    archivo `<id_análisis>_<id_sujeto>.pdf`).

    `diagnostico`, si se pasa, recibe el cursor final de cada página (para
    comprobar que nada invade el pie) y el recorte usado.

    Levanta StatsInvalidIdError / StatsNotFoundError si el id no es válido o el
    mapa no existe.
    """
    mapas = mapas_de_la_sesion(t2_map_id)        # valida el id y que exista
    principal = next(m for m in mapas if m.t2_map_id == t2_map_id)
    wf = separacion_de_la_sesion(mapas)
    cache: Dict[Any, Any] = {}
    forma = principal.arrays()["T2"].shape
    anatomia = _anatomia(mapas)
    anatomia8 = _normalize_to_8bit(anatomia) if anatomia is not None else None
    base = anatomia8 if anatomia8 is not None else np.zeros(forma, np.uint8)
    cortical, medula, seg_dir = mascaras_segmentacion(principal.segmentation_ref, forma, cache)
    try:
        seg_meta = _load_meta(seg_dir) if seg_dir is not None else {}
    except Exception:
        seg_meta = {}
    # El zoom de todos los mapas: la segmentación; sin ella, los píxeles ajustados.
    recorte = _recorte(
        [cortical, medula] if cortical is not None
        else [m.arrays()["clasif"]["fitted_mask"] for m in mapas],
        forma,
    )
    generado = datetime.now(tz=TIMEZONE).strftime("%d-%m-%Y  %H:%M")
    nombre = nombre_archivo(t2_map_id, principal.id_sujeto, "pdf")
    hm = _paneles_hmrgc(wf, cache)
    paginas: List[_Pagina] = []

    def nueva(titulo: str) -> _Pagina:
        return _Pagina(titulo, principal.id_sujeto, t2_map_id, generado)

    def cerrar(pag: _Pagina) -> None:
        paginas.append(pag)

    def escribir_notas(pag: _Pagina, titulo: str, notas: Sequence[str],
                       size: float = 7.4, color: str = TEXTO) -> _Pagina:
        """Notas en viñetas; las que no caben pasan a una página de continuación."""
        for i, nota in enumerate(notas):
            alto = _alto_de_notas([nota], size)
            if pag.y + alto > ALTO_IN - 0.55 and (i or pag.y > 2.1):
                cerrar(pag)
                pag = nueva("Notas (continuación)")
                pag.seccion(titulo + " — continuación", color=NARANJO)
            pag.y += pag.parrafo(MARGEN_IN, pag.y, W_IN, "•  " + nota, size=size, color=color) + 0.05
        return pag

    # ── Página 1: identificación + imágenes ────────────────────────────────
    pag = nueva("Identificación e imágenes")
    pag.seccion("1 · Identificación")
    h = _tabla(pag, MARGEN_IN, pag.y, W_IN,
               ["Análisis", "Valor", "Sesión y origen de la serie", "Valor"],
               _pares_identidad(principal, mapas, wf), [1.6, 2.2, 1.75, 2.05], size=7.8, alto=0.225)
    pag.y += h + 0.04
    pag.y += pag.parrafo(MARGEN_IN, pag.y, W_IN,
                         "TEs de la serie:  " + _tes_texto(principal.meta.get("input") or {}),
                         size=7.8, color=TEXTO)
    pag.y += 0.14

    pag.seccion("2 · Imágenes", color=TEAL)
    y = pag.y
    _titulos_y_pies(pag, y, [
        ("Anatomía — primer eco", _pie_anatomia(anatomia), NAVY),
        ("Segmentación — zoom", _pie_segmentacion(cortical, medula, recorte), NAVY),
        ("Sujeto de prueba — ficha", "", NAVY),
    ])
    _imagen(pag, 0, y, base, forma)
    polys = seg_meta.get("polygons") or {}
    _imagen(
        pag, 1, y, base, forma, recorte,
        capas=[(mk, c, 0.38) for mk, c in ((cortical, TEAL), (medula, NARANJO)) if mk is not None],
        lineas=[(polys.get(k) or [], c)
                for k, c in (("polygon_external", AZUL), ("polygon_internal", NARANJO))
                if isinstance(polys.get(k), list)],
    )
    ficha = _ficha_sujeto(principal.id_sujeto)
    if ficha:
        _tabla_en_caja(pag, MARGEN_IN + 2 * _ANCHO_CELDA, y + 0.25, _ANCHO_CELDA - 0.12,
                       ["Campo", "Dato"], ficha, [1.4, 1.0], size=6.9, alto=0.18,
                       alto_max=_LADO + 0.30)
    else:
        pag.parrafo(MARGEN_IN + 2 * _ANCHO_CELDA, y + 0.28, _ANCHO_CELDA - 0.12,
                    "Sin ficha registrada en Paciente para este id de sujeto.", size=7.5, color=GRIS)
    pag.y = y + _ALTO_CELDA

    y = pag.y
    paneles_t2 = [(m, _panel_t2(m)) for m in mapas]
    _titulos_y_pies(pag, y, [
        (f"T2* {m.label()}{'  ·  ESTE INFORME' if m is principal else ''}",
         _pie_t2(m, p, recorte), SERIE_COLOR[m.serie])
        for m, p in paneles_t2
    ])
    _fila_paneles(pag, y, [p for _, p in paneles_t2], anatomia8, forma, recorte)
    if len(paneles_t2) < 3:
        _celda_texto(pag, len(paneles_t2), y, *_celda_series_que_faltan([m.serie for m in mapas]))
    pag.y = y + _ALTO_CELDA
    cerrar(pag)

    # ── Página 2: distribución T2* ─────────────────────────────────────────
    pag = nueva("Distribución T2*")
    pag.seccion("3 · Distribución T2*")
    pag.y = _chart_histograma(pag, pag.y, mapas) + 0.06
    pag.y = max(_chart_log(pag, pag.y, mapas), _chart_ecdf(pag, pag.y, mapas)) + 0.06
    filas_pct = _filas_percentiles(mapas)
    notas2 = _notas_distribucion(mapas)
    limite = ALTO_IN - 0.55 - _alto_de_notas(notas2, 7.3) - 0.16
    alto_pct = min(0.235, max(0.15, (limite - pag.y - 0.03) / (len(filas_pct) + 1)))
    pag.y += _tabla(pag, MARGEN_IN, pag.y, W_IN, ["Métrica"] + [m.label() for m in mapas],
                    filas_pct, [2.6] + [1.6] * len(mapas), size=8, alto=alto_pct)
    pag.y += 0.16
    pag = escribir_notas(pag, "3 · Distribución T2*", notas2, size=7.3, color=GRIS)
    cerrar(pag)

    # ── Página 3: la señal que entró al ajuste, eco a eco ──────────────────
    pag = nueva("Señal por eco")
    pag.seccion("4 · Señal por eco — la entrada del ajuste")
    senales = [(m, _senal_media(m, cache)) for m in mapas]
    for m, senal in senales:
        if senal is not None:
            pag.y = _chart_decaimiento(pag, pag.y, m, *senal) + 0.04
    sin_serie = [m.label() for m, s in senales if s is None]
    separadas = any(m.serie != "total" for m, s in senales if s is not None)
    notas3 = [_nota_saturacion()]
    if separadas:
        notas3.append(
            NOTA_R2_COMPARTIDO + " Las curvas Water y Fat de arriba son, por eso, series "
            "RECONSTRUIDAS: el agua decae exactamente con 1/R2* del mapa de hmrGC y la grasa lleva "
            "además la envolvente multi-pico de su espectro."
        )
    if sin_serie:
        notas3.append(
            f"Sin serie en disco para: {', '.join(sin_serie)}. Su señal por eco no se grafica ni "
            "aparece en la tabla."
        )
    vivos = [(m.label(), s) for m, s in senales if s is not None]
    if not vivos:
        pag.y += pag.parrafo(MARGEN_IN, pag.y, W_IN,
                             "La serie con la que se calculó este análisis ya no está en disco; no se "
                             "puede graficar la señal por eco.", size=7.6) + 0.06
    else:
        _tabla_si_cabe(
            pag,
            ["TE (µs)"] + [f"Señal media {label} (cuentas)" for label, _ in vivos],
            _filas_senal_por_eco(senales),
            [1.1] + [2.1] * len(vivos),
            reserva=_alto_de_notas(notas3, 7.3) + 0.12,
        )
    pag.y += 0.12
    pag = escribir_notas(pag, "4 · Señal por eco", notas3, size=7.3, color=GRIS)
    cerrar(pag)

    # ── Página 4: calidad, hmrGC y notas ───────────────────────────────────
    pag = nueva("Calidad del ajuste y separación agua/grasa")
    n_seccion = 5
    pag.seccion(f"{n_seccion} · Calidad del ajuste — " + principal.label())
    n_seccion += 1
    y = pag.y
    sigma = _panel_de_mapa(principal, "T2_std_map.npy", "cividis", "µs")
    r2 = _panel_de_mapa(principal, "R2_map.npy", "YlGnBu", "R²", vmax_fijo=1.0, techo_vmin=0.99)
    pi = _panel_pi(principal)

    def _pie_calidad(p: Optional[Dict[str, Any]], intro: str) -> str:
        if p is None:
            return "Sin mapa en disco."
        # R² de las series reconstruidas: todos los percentiles son 1,000000
        resumen = p["resumen"]
        if p["unidad"] == "R²" and p["v"].size and float(np.percentile(p["v"], 5)) >= 0.99999:
            resumen = (f"n = {p['v'].size} · R² ≥ 0,99999 en el 95 % de los píxeles "
                       f"(mínimo {_num(p['v'].min(), 3)})")
            return f"{intro}\n{resumen}"
        return f"{intro}\n{resumen} {p['unidad'] or ''}".rstrip()

    _titulos_y_pies(pag, y, [
        ("Incertidumbre de T2*", _pie_calidad(sigma, "Desviación estándar del ajuste en cada píxel."), NAVY),
        ("Bondad del ajuste R²", _pie_calidad(r2, "Coeficiente de determinación por píxel (1 = perfecto)."), NAVY),
        ("Índice de porosidad (PI)",
         (f"PI dual-eco, TE {_num(pi['te'][0])} → {_num(pi['te'][1])} µs.\n{pi['resumen']} %"
          if pi else "No calculado para este análisis."), NAVY),
    ])
    _fila_paneles(pag, y, [sigma, r2, pi], anatomia8, forma, recorte)
    pag.y = y + _ALTO_CELDA

    dibujada_traza = False
    if hm:
        pag.seccion(f"{n_seccion} · Separación agua/grasa — mapas de hmrGC", color=TEAL)
        n_seccion += 1
        for desde in range(0, len(hm), 3):
            y = pag.y
            grupo = hm[desde: desde + 3]
            _titulos_y_pies(pag, y, [(t, c, TEAL) for t, c, _ in grupo])
            _fila_paneles(pag, y, [p for _, _, p in grupo], anatomia8, forma, recorte)
            if desde + 3 >= len(hm) and len(grupo) < 3:
                # La celda libre de la última fila: la trazabilidad al R2* de origen.
                dibujada_traza = _caja_trazabilidad(pag, len(grupo), y, mapas, wf)
            pag.y = y + _ALTO_CELDA

    notas_finales = _notas_finales(
        principal, mapas, wf, recorte, nombre.replace(".pdf", ".xlsx"),
    )
    if not dibujada_traza:
        # Sin celda libre junto a los mapas de hmrGC: lo esencial va en las notas.
        resumen_traza = _resumen_trazabilidad(mapas, wf)
        if resumen_traza:
            notas_finales.insert(1, resumen_traza)
    pag.seccion(f"{n_seccion} · Notas", color=NARANJO)
    pag = escribir_notas(pag, f"{n_seccion} · Notas", notas_finales)
    cerrar(pag)

    for i, p in enumerate(paginas, 1):
        p.pie(i, len(paginas))

    if diagnostico is not None:
        # Posición final del cursor de cada página (pulgadas desde arriba): si
        # pasa de ALTO_IN − 0.5 el contenido invade el pie.
        diagnostico["y_final"] = {i: p.y for i, p in enumerate(paginas, 1)}
        diagnostico["recorte"] = recorte
        diagnostico["id_sujeto"] = principal.id_sujeto

    buf = io.BytesIO()
    with PdfPages(
        buf,
        metadata={
            "Title": f"Informe T2* {t2_map_id} — sujeto {principal.id_sujeto}",
            "Author": "MRI-US · mapas-t2",
            "Subject": "Mapa T2* cortical: identificación, imágenes, distribución y separación agua/grasa",
            "Keywords": "T2*, hueso cortical, hmrGC, agua, grasa, PI",
            "Creator": "core/api_mapas_t2 — reporte_service",
        },
    ) as pdf:
        for p in paginas:
            pdf.savefig(p.fig)

    return buf.getvalue(), nombre


def _pie_anatomia(anatomia: Optional[np.ndarray]) -> str:
    if anatomia is None:
        return "Anatomía no disponible en disco: los mapas se muestran sobre fondo oscuro."
    return "Campo completo. Base gris de todos los overlays: primer eco alineado de la reconstrucción."


def _pie_segmentacion(cortical, medula, recorte: Tuple[int, int, int, int]) -> str:
    partes = []
    if cortical is not None:
        partes.append(f"cortical {int(cortical.sum())} px (verde)")
    if medula is not None:
        partes.append(f"médula {int(medula.sum())} px (naranja)")
    return (
        f"{_texto_recorte(recorte).capitalize()} alrededor de la segmentación; es el zoom de todos "
        "los mapas. Máscaras: "
        + (", ".join(partes) if partes else "sin máscaras en disco.")
        + ". Polígono externo (azul) e interno (naranja)."
    )
