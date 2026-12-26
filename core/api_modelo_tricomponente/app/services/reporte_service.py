"""
Informe PDF del análisis T2* tricomponente — tamaño oficio.

POR QUÉ
-------
El PDF del módulo salía del navegador: una hoja carta armada con react-pdf a
partir de dos capturas del gráfico, sin cabecera, sin secciones y con «—»
donde iban los priors del ajuste (el GET del análisis no los servía). El
informe del módulo de mapas (`api_mapas_t2/app/services/reporte_service.py`)
se arma en el servidor con matplotlib, en oficio, con las imágenes dibujadas y
cada número junto a su escala —y ése es el formato que el usuario dio por
bueno. Este servicio repite ese lenguaje visual, adaptado a lo que ES un
análisis tricomponente: un ajuste sobre las ROIs de una reconstrucción.

CÓMO
----
- Tamaño oficio (legal): 8,5 × 14 in, vertical. Página EXACTA: se guarda sin
  `bbox_inches="tight"`, que recorta el tamaño del papel.
- Cinco páginas: identificación e imágenes · serie de ecos (el collage, solo y
  a todo el ancho) · ajuste T2* (avisos, decaimiento, residuos, métricas por
  modelo) · señal por eco (la entrada del ajuste) · comparación de modelos,
  índices, supuestos (ancla de médula y priors) y notas. Una más si una tabla o
  las notas no caben. Sin collage —no toda reconstrucción lo dejó guardado—
  no hay hoja de la serie.
- Lo que hace único a un ajuste viaja DENTRO del PDF: con qué priors se ajustó
  (`priors_usados`), qué parámetros quedaron en tope, qué pool podó el AICc,
  si la serie decrece y si la médula se congeló. El informe viejo los pedía y
  los imprimía vacíos.
- Las imágenes de la hoja 1 van en dos columnas. A la izquierda la anatomía del
  primer eco de la MISMA carpeta que leyó el extractor (`resolve_image_folder`,
  misma regla de máscara), limpia: sin nada dibujado encima. A la derecha la
  vista previa de las ROIs: el primer panel de la imagen con la que el extractor
  muestra dónde quedaron, sin su franja de títulos (`vista_previa_rois`). Es la
  imagen con la que se ven las ROIs —dibujarlas aquí sobre la anatomía no
  servía: la de tejido mide unos pocos píxeles dentro de un campo de 256—. Sólo
  cuando el extractor no guardó vista previa se dibujan sobre el primer eco,
  con su trazo y sus colores.
- Las imágenes se incrustan con sus píxeles completos (`interpolation="none"`):
  con cualquier otra interpolación matplotlib las remuestrea a la resolución de
  la figura (100 ppp) antes de meterlas al PDF —medido: un collage de 2 051 px
  entraba con 760—.
- Texto de los GRÁFICOS en inglés (ejes, leyendas, marcas): son material de
  tesis/paper. Títulos, tablas y notas del documento en español.
- Las cifras usan el mismo formato que el informe de mapas-t2: punto decimal
  y miles con espacio fino.
- Encuadre de investigación: «sujeto de prueba», sin lenguaje clínico.
- Nombre: `<id_análisis>_<id_sujeto>.pdf`.

Sin reportlab ni fpdf en la imagen: se usa matplotlib (`PdfPages`).
"""

from __future__ import annotations

import inspect
import io
import json
import logging
import math
import re
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import cv2
import matplotlib.image as mpimg
import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.patches import Circle, Polygon, Rectangle
from matplotlib.ticker import FuncFormatter, LogLocator, NullFormatter

from app.core.config import ANALYSIS_DIR, RESULTS_DIR, TIMEZONE, VALID_ALGORITHMS
from app.services import campos_paciente_service, registro_paciente_service
from app.services.extraction_service import resolve_image_folder
from app.services.parse_service import parse_service
from app.services.history_export import (
    POOL_VACIO_PCT,
    TE_CORTO_CANONICO_US,
    TE_LARGO_CANONICO_US,
    _es_tricomp,
    _frac_agua_sobre_total,
    _hora_de_carpeta,
    _porosidad,
    pi_clasico_de_arrays,
)
from app.services.vista_previa_rois import primer_panel, tes_del_documento


logger = logging.getLogger(__name__)

__all__ = ["AnalisisNoEncontrado", "reporte_de_analisis"]


# ── Página y paleta (las de api_mapas_t2/app/services/reporte_service.py) ────

#: Tamaño oficio / legal, en pulgadas.
ANCHO_IN, ALTO_IN = 8.5, 14.0
MARGEN_IN = 0.45
W_IN = ANCHO_IN - 2 * MARGEN_IN

_ALTO_CABECERA = 1.0
#: La sección «Imágenes» de la hoja 1, en dos columnas: a la izquierda la
#: anatomía con su pie y la tabla de las ROIs, a la derecha la vista previa de
#: las ROIs. Las dos miden lo que sobra en la hoja después de reservarle su
#: sitio a la ficha del sujeto, que va debajo: así la ficha no se va sola a
#: otra hoja. La vista previa, entre `_LADO_VISTA_MIN` y `_LADO_VISTA` (todo
#: el ancho de su columna); la anatomía, hasta ese mismo ancho, y nunca menos
#: de `_LADO_MIN`. Los mínimos son los que dejan la ficha entera en la hoja 1
#: en casi todos los análisis de la base (medido el 2026-12-10 sobre 95: el
#: 97 %; los que no caben son de un solo sujeto, con 20 variables).
_HUECO_COL = 0.30
_ANCHO_COL = (W_IN - _HUECO_COL) / 2
_LADO_VISTA = _ANCHO_COL
_LADO_VISTA_MIN = 2.6
_LADO_MIN = 1.65
#: Sin anatomía (la reconstrucción ya no está en disco) el hueco lleva un marco
#: con la explicación: de este alto, y nunca menos de `_ALTO_MARCO_MIN` si la
#: hoja está llena. Acompaña la altura de la otra columna cuando la hay.
_ALTO_MARCO = 1.2
_ALTO_MARCO_MIN = 0.9
# espacio bajo un gráfico para marcas y rótulo del eje x
_ALTO_EJES_X = 0.34
# …y bajo los gráficos por eco, cuyos rótulos de TE van rotados
_ALTO_EJES_X_ECOS = 0.64
#: el cursor de una página nunca baja de aquí: debajo va el pie
_LIMITE = ALTO_IN - 0.55
#: dónde arranca el cursor de una página (bajo la cabecera)
_ARRANQUE_Y = _ALTO_CABECERA + 0.14
#: Una hoja de continuación con menos contenido que esto queda casi sola («cola»):
#: la sección siguiente arranca en ella en vez de abrir otra hoja. Y una sección
#: que se derrama se vuelve a armar más compacta (`_APRIETE`, y sus gráficos más
#: bajos) antes que dejar una así: una hoja con una fila suelta no se lee.
_COLA_MINIMA = 1.5
_APRIETE = 0.02

NAVY = "#1F3864"
AZUL = "#2563eb"
TEAL = "#0d9488"
NARANJO = "#ea580c"
VERDE = "#15803d"
TEXTO = "#111827"
GRIS = "#5B6475"
ZEBRA = "#F1F5FB"
BORDE = "#D5DBE6"
# tintes de fondo de los avisos, uno por color
TINTE = {NARANJO: "#FFF3EA", AZUL: "#EEF4FF", TEAL: "#E9F8F5", VERDE: "#ECFDF3"}
#: Margen de redondeo al comparar alturas (pulgadas): lo que empalma con el
#: límite menos que esto, cabe.
_EPS = 1e-6

# Colores de las ROIs: los del preview del extractor (rojo = tejido, azul =
# ruido, amarillo = médula). El informe sólo las dibuja cuando el extractor no
# guardó vista previa.
ROI_COLOR = {"tejido": "red", "ruido": "blue", "medula": "yellow"}
ROI_NOMBRE = {"tejido": "Tejido", "ruido": "Ruido", "medula": "Médula"}

TEJIDO_TXT = {"cortical": "hueso cortical", "medula": "médula ósea",
              "tejido": "tejido", "grasa": "grasa"}
POOL_TXT = {"BW": "agua ligada (BW)", "PW": "agua de poro (PW)", "BM": "médula (BM)"}
_LS = {"solid": "-", "dash": "--", "dot": ":", "dashdot": "-."}
_SUP = str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")


class AnalisisNoEncontrado(Exception):
    """`analysis_id` no existe en `AnalisisT2Star` (o Parse no está configurado)."""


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


def _ms(v_us: Any, dec: int = 3) -> str:
    """T2* en ms —la unidad con la que se publican los resultados—, sin unidad."""
    if v_us is None:
        return "—"
    try:
        f = float(v_us) / 1000.0
    except (TypeError, ValueError):
        return "—"
    return "—" if not math.isfinite(f) else _num(f, dec)


def _delta_aicc(v: Any) -> str:
    """ΔAICc siempre con dos decimales: las diferencias que dejan a los modelos
    sin distinguirse son de centésimas, y con un decimal saldría «0.0»."""
    f = _finito(v)
    return "—" if f is None else _num(f, 2)


def _us(v: Any, dec: int = 0) -> str:
    return f"{_num(v, dec)} µs"


def _pct(v: Any, dec: int = 1) -> str:
    return "—" if _finito(v) is None else f"{_num(v, dec)} %"


def _cien(v: Any, dec: int = 2) -> str:
    """Magnitud pequeña en notación compacta — `1.15 ×10⁻⁵`—: un 0,0000115 no se lee,
    y con dos decimales salía «0.00»."""
    f = _finito(v)
    if f is None:
        return "—"
    if f == 0:
        return "0"
    e = int(math.floor(math.log10(abs(f))))
    return f"{_num(f / 10.0 ** e, dec)} ×10{str(e).translate(_SUP)}"


def _si_no(v: Any, falta: str = "—") -> str:
    if v is None or v == "" or (isinstance(v, float) and math.isnan(v)):
        return falta
    return "sí" if v else "no"


def _texto(v: Any) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "—"
    return str(v)


def _finito(v: Any) -> Optional[float]:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _es_senal(v: Any) -> bool:
    """Un valor que es señal de verdad (mayor que cero): con él se normaliza o se grafica una curva."""
    f = _finito(v)
    return f is not None and f > 0


def _lista(v: Any) -> List[float]:
    """Lista de floats; NaN donde un elemento no es número."""
    if not isinstance(v, (list, tuple)):
        return []
    out: List[float] = []
    for x in v:
        try:
            out.append(float(x))
        except (TypeError, ValueError):
            out.append(float("nan"))
    return out


def _entero(v: Any) -> Optional[int]:
    f = _finito(v)
    return None if f is None else int(round(f))


#: Renderer de matplotlib para medir texto (se crea la primera vez) y, por peso
#: de letra, el ancho en em de cada carácter ya medido.
_MEDIDOR: Dict[str, Any] = {}


def _ancho_em(s: str, negrita: bool = False) -> float:
    """
    Ancho de avance de `s` en em. Cada carácter se mide UNA vez con el renderer
    de matplotlib —ocho copias a 100 pt— y de ahí sale la tabla: la fuente
    sans-serif de matplotlib es la misma en el host y en la imagen del servicio.
    Con un promedio por carácter los ids llenos de dígitos no cabían en su celda.
    """
    if "ren" not in _MEDIDOR:
        fig = Figure(figsize=(1, 1), dpi=72)
        FigureCanvasAgg(fig)
        _MEDIDOR.update(fig=fig, ren=fig.canvas.get_renderer(), em={True: {}, False: {}})
    tabla = _MEDIDOR["em"][negrita]
    for c in set(s):
        if c not in tabla:
            t = _MEDIDOR["fig"].text(0, 0, c * 8, fontsize=100, fontweight="bold" if negrita else "normal")
            tabla[c] = t.get_window_extent(renderer=_MEDIDOR["ren"]).width / 8.0 / 100.0
            t.remove()
    return sum(tabla[c] for c in s)


def _envolver(texto: Any, ancho_in: float, size: float, negrita: bool = False) -> List[str]:
    """
    Texto en líneas que caben en `ancho_in` pulgadas a `size` puntos, con el
    ancho medido de cada carácter. Una palabra que sola no cabe —un id, una
    ruta— queda en su propia línea, recortada con «…» si aún se pasa del ancho.
    """
    if texto is None:
        return [""]
    max_em = ancho_in * 72.0 / size * 0.985
    lineas: List[str] = []
    for parrafo in str(texto).split("\n"):
        actual = ""
        for palabra in parrafo.split(" "):
            if actual and _ancho_em(f"{actual} {palabra}", negrita) > max_em:
                lineas.append(actual)
                actual = palabra
            else:
                actual = f"{actual} {palabra}" if actual else palabra
        lineas.append(actual)
    out: List[str] = []
    for linea in lineas:
        if _ancho_em(linea, negrita) <= max_em:
            out.append(linea)
            continue
        recorte = ""
        for ch in linea:
            if _ancho_em(recorte + ch + "…", negrita) > max_em:
                break
            recorte += ch
        out.append(recorte + "…")
    return out


def _texto_cabecera(ax, s: str, x: float, y: float, ancho_in: float, size: float) -> None:
    """Rótulo de columna, siempre en una línea: se reduce la letra hasta que
    cabe (como mínimo a 0,82×) y si aun así no cabe, se recorta con «…»."""
    fs = size
    while fs > size * 0.82 and _ancho_em(s, True) * fs > ancho_in * 72:
        fs -= 0.1
    if _ancho_em(s, True) * fs > ancho_in * 72:
        s = _envolver(s, ancho_in, fs, negrita=True)[0]
    ax.text(x, y, s, color="white", fontsize=fs, fontweight="bold", va="center", ha="left")


def _marca_eje(v: float, _pos=None) -> str:
    """Marcas de eje sin notación científica (matplotlib pasa a 1e5 con valores
    como 300 000)."""
    if abs(v) >= 1000:
        return f"{v:,.0f}".replace(",", "\u202f")
    return f"{v:g}"


_MARCAS = FuncFormatter(_marca_eje)


def _fecha_local(iso: Any, con_hora: bool = True) -> str:
    """Fecha de Parse (ISO, UTC) en la zona del proyecto."""
    if not isinstance(iso, str) or not iso:
        return "—"
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return iso[:19]
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=TIMEZONE)
    dt = dt.astimezone(TIMEZONE)
    return dt.strftime("%d-%m-%Y  %H:%M" if con_hora else "%d-%m-%Y")


def _exponente_escala(valores: Sequence[Optional[float]]) -> int:
    """Potencia de diez que deja las señales en [1, 1000): la tabla dice «×10⁻⁵»."""
    m = max((abs(v) for v in valores if v is not None and math.isfinite(v)), default=0.0)
    return int(math.floor(math.log10(m))) if m > 0 else 0


def _sufijo_escala(exp: int) -> str:
    return f" (×10{str(exp).translate(_SUP)})" if exp else ""


# ── Identidad ────────────────────────────────────────────────────────────────

# `^\d{6}_` — la hora de adquisición al inicio de la carpeta de reconstrucción.
_PREFIJO_HORA_RE = re.compile(r"^\d{6}_")
_MARCA_PACIENTE = "_Paciente-"
_NO_PERMITIDOS_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _id_sujeto_de(carpeta: Optional[str]) -> str:
    """
    Id del sujeto de prueba a partir de la carpeta de reconstrucción.

        221657_TIBIA-20000921234058  →  TIBIA-20000921234058
        160000_Paciente-999          →  999
    """
    if not carpeta:
        return ""
    if _MARCA_PACIENTE in carpeta:
        return carpeta.split(_MARCA_PACIENTE)[-1]
    return _PREFIJO_HORA_RE.sub("", carpeta, count=1)


def _nombre_archivo(id_analisis: str, id_sujeto: str, ext: str) -> str:
    """`<id_análisis>_<id_sujeto>.<ext>`; sólo el del análisis si ya contiene al
    sujeto o si no hay sujeto conocido."""
    analisis = _NO_PERMITIDOS_RE.sub("_", id_analisis).strip("._")
    sujeto = _NO_PERMITIDOS_RE.sub("_", id_sujeto or "").strip("._")
    extension = _NO_PERMITIDOS_RE.sub("_", ext).strip("._").lstrip(".")
    if sujeto and sujeto not in analisis:
        return f"{analisis}_{sujeto}.{extension}"
    return f"{analisis}.{extension}"


# ── Una página ───────────────────────────────────────────────────────────────


class _Pagina:
    """Hoja oficio con cabecera, pie y cursor de altura (en pulgadas, desde arriba)."""

    def __init__(self, titulo: str, linea: str, id_sujeto: str, id_analisis: str,
                 generado: str, pie: str):
        self.fig = Figure(figsize=(ANCHO_IN, ALTO_IN), dpi=100)
        self.fig.patch.set_facecolor("white")
        self.pie_txt = pie

        self.ejes(0, 0, ANCHO_IN, _ALTO_CABECERA).set_facecolor(NAVY)
        self.ejes(0, _ALTO_CABECERA - 0.07, ANCHO_IN, 0.07).set_facecolor(AZUL)
        self.texto(MARGEN_IN, 0.13, linea, size=7.5, color="#B9C6E4", bold=True)
        self.texto(MARGEN_IN, 0.33, f"Sujeto de prueba   {id_sujeto or '—'}",
                   size=13.5, color="white", bold=True)
        self.texto(MARGEN_IN, 0.66, titulo, size=9.5, color="#DCE4F5")
        self.texto(ANCHO_IN - MARGEN_IN, 0.33, f"Análisis   {id_analisis}",
                   size=9.5, color="white", bold=True, ha="right")
        self.texto(ANCHO_IN - MARGEN_IN, 0.60, f"Generado   {generado}",
                   size=7.5, color="#B9C6E4", ha="right")
        self.y = _ARRANQUE_Y
        #: Los títulos de sección de esta hoja, en el orden en que se dibujaron.
        self.secciones: List[str] = []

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
        self.secciones.append(titulo)
        self.texto(MARGEN_IN, self.y, titulo, size=11, color=NAVY, bold=True)
        self.ejes(MARGEN_IN, self.y + 0.245, 1.2, 0.032).set_facecolor(color)
        self.y += 0.42

    def cierre(self, n: int, total: int) -> None:
        y = ALTO_IN - 0.38
        self.ejes(MARGEN_IN, y - 0.07, W_IN, 0.012).set_facecolor(BORDE)
        self.texto(MARGEN_IN, y, self.pie_txt, size=7, color=GRIS)
        self.texto(ANCHO_IN - MARGEN_IN, y, f"Página {n} de {total}", size=7, color=GRIS, ha="right")


def _rect(x: float, y: float, w: float, h: float, color: str) -> Rectangle:
    return Rectangle((x, y), w, h, facecolor=color, edgecolor="none")


def _celda(v: Any) -> Tuple[str, str, bool]:
    """Una celda es texto, o {'t': texto, 'c': color, 'b': negrita}."""
    if isinstance(v, dict):
        return _texto(v.get("t")), v.get("c", TEXTO), bool(v.get("b", False))
    return _texto(v), TEXTO, False


def _celda_envuelta(v: Any, ancho_in: float, size: float) -> Tuple[Tuple[str, str, bool], List[str]]:
    """(texto, color, negrita) de una celda y sus líneas, medidas con su peso de letra."""
    c = _celda(v)
    return c, _envolver(c[0], ancho_in, size, c[2])


def _alturas_de_filas(filas: Sequence[Sequence[Any]], anchos: Sequence[float], w: float,
                      size: float, alto: float) -> List[float]:
    anchos_px = [a / sum(anchos) * w for a in anchos]
    return [
        max(len(_celda_envuelta(v, a - 0.12, size)[1]) for v, a in zip(f, anchos_px)) * alto
        for f in filas
    ]


def _tabla(pag: _Pagina, x: float, y: float, w: float, columnas: Sequence[str],
           filas: Sequence[Sequence[Any]], anchos: Sequence[float], size: float = 8.0,
           alto: float = 0.235) -> float:
    """Tabla con cabecera y filas alternadas; devuelve el alto que ocupa."""
    anchos = [a / sum(anchos) * w for a in anchos]
    cuerpo = [
        [_celda_envuelta(v, a - 0.12, size) for v, a in zip(fila, anchos)]
        for fila in filas
    ]
    alto_filas = [max(len(c[1]) for c in celdas) * alto for celdas in cuerpo]
    h = alto + 0.03 + sum(alto_filas)

    ax = pag.ejes(x, y, w, h)
    ax.set_xlim(0, w)
    ax.set_ylim(0, h)
    ax.set_axis_off()
    alto_cab = h - sum(alto_filas)
    ax.add_patch(_rect(0, sum(alto_filas), w, alto_cab, NAVY))
    cx = 0.0
    for c, a in zip(columnas, anchos):
        _texto_cabecera(ax, c, cx + 0.06, sum(alto_filas) + alto_cab / 2, a - 0.12, size)
        cx += a
    cy = sum(alto_filas)
    for i, (celdas, af) in enumerate(zip(cuerpo, alto_filas)):
        if i % 2 == 0:
            ax.add_patch(_rect(0, cy - af, w, af, ZEBRA))
        cx = 0.0
        for ((_, color, bold), lineas), a in zip(celdas, anchos):
            n = len(lineas)
            for k, linea in enumerate(lineas):
                ax.text(cx + 0.06, cy - af / 2 + (n / 2 - k - 0.5) * alto, linea,
                        fontsize=size, va="center", ha="left", color=color,
                        fontweight="bold" if bold else "normal")
            cx += a
        ax.plot([0, w], [cy - af, cy - af], color=BORDE, lw=0.5)
        cy -= af
    return h


def _en_dos_columnas(filas: Sequence[Sequence[Any]]) -> List[List[Any]]:
    """Las filas en una tabla de dos pares «Campo · Dato»: la primera mitad a la
    izquierda y la segunda a la derecha (así las relacionadas quedan en la misma
    columna y la tabla ocupa la mitad de alto)."""
    mitad = (len(filas) + 1) // 2
    izq, der = list(filas[:mitad]), list(filas[mitad:])
    return [i + d for i, d in zip(izq, der + [["", ""]] * (len(izq) - len(der)))]


def _alto_de_notas(notas: Sequence[str], size: float = 7.4, ancho: float = W_IN) -> float:
    """Lo que ocupan unas notas (viñeta + interlineado + separación)."""
    return sum(
        len(_envolver("•  " + n, ancho, size)) * size * 1.32 / 72 + 0.05 for n in notas
    )


def _holgura(apriete: float, h: float) -> float:
    """
    Hueco entre dos bloques de una sección. Con `apriete` (la sección se vuelve
    a armar porque se derramó a una hoja casi vacía) el hueco baja el doble de
    `apriete`, sin pasar de 0,04: el texto nunca se pega.
    """
    return max(0.04, h - 2.0 * apriete)


def _alto_parrafo(texto: str, size: float, w: float = W_IN) -> float:
    """Lo que ocupa un párrafo (`_Pagina.parrafo`): para saber si cabe antes de dibujarlo."""
    return len(_envolver(texto, w, size)) * size * 1.32 / 72


def _alto_de_tabla(filas: Sequence[Sequence[Any]], anchos: Sequence[float], size: float, alto: float,
                   w: float = W_IN) -> float:
    """Lo que ocupará una tabla que no fluye (hay que saberlo antes de dibujarla)."""
    return alto + 0.03 + sum(_alturas_de_filas(filas, anchos, w, size, alto))


def _borde(ax) -> None:
    for s in ax.spines.values():
        s.set_visible(True)
        s.set_color(BORDE)


def _cmap_un_color(color: str) -> LinearSegmentedColormap:
    return LinearSegmentedColormap.from_list("tinte", [color, color])


def _marco_sin_imagen(pag: _Pagina, x: float, y: float, w: float, h: float, texto: str) -> None:
    """
    El hueco de una imagen que no se pudo leer (la reconstrucción ya no está en
    disco): un marco con la explicación dentro, para que no quede en blanco.
    """
    ax = pag.ejes(x, y, w, h)
    ax.set_xlim(0, w)
    ax.set_ylim(0, h)
    ax.set_axis_off()
    ax.add_patch(Rectangle((0.03, 0.03), w - 0.06, h - 0.06, facecolor=ZEBRA, edgecolor=BORDE, lw=0.8))
    lineas = _envolver(texto, w - 0.5, 7.4)
    alto = 7.4 * 1.32 / 72
    for k, linea in enumerate(lineas):
        ax.text(w / 2, h / 2 + alto * ((len(lineas) - 1) / 2 - k), linea,
                fontsize=7.4, color=GRIS, ha="center", va="center")


def _subtitulo(pag: _Pagina, y: float, texto: str, color: str = NAVY) -> float:
    """Título de tabla o caja dentro de una sección."""
    pag.texto(MARGEN_IN, y, texto, size=8.8, color=color, bold=True)
    return y + 0.25


def _alto_aviso(texto: str) -> float:
    """Lo que ocupa un aviso con este texto: para saber si cabe antes de dibujarlo."""
    return 0.08 + 0.21 + len(_envolver(texto, W_IN - 0.32, 7.8)) * 7.8 * 1.32 / 72 + 0.07


def _aviso(pag: _Pagina, titulo: str, texto: str, color: str = NARANJO) -> float:
    """
    Caja con barra de color: lo que el lector debe ver ANTES que los números.
    Devuelve el alto que ocupa.
    """
    h = _alto_aviso(texto)
    alto_linea = 7.8 * 1.32 / 72
    ax = pag.ejes(MARGEN_IN, pag.y, W_IN, h)
    ax.set_xlim(0, W_IN)
    ax.set_ylim(0, h)
    ax.set_axis_off()
    ax.add_patch(_rect(0, 0, W_IN, h, TINTE.get(color, ZEBRA)))
    ax.add_patch(_rect(0, 0, 0.05, h, color))
    pag.texto(MARGEN_IN + 0.16, pag.y + 0.07, titulo, size=8.6, color=color, bold=True)
    for i, linea in enumerate(_envolver(texto, W_IN - 0.32, 7.8)):
        pag.texto(MARGEN_IN + 0.16, pag.y + 0.28 + i * alto_linea, linea, size=7.8, color=TEXTO)
    return h


def _ejes_chart(pag: _Pagina, x: float, y: float, w: float, h: float, titulo: str):
    pag.texto(x, y, titulo, size=9.3, color=NAVY, bold=True)
    ax = pag.ejes(x, y + 0.22, w, h, limpio=False)
    ax.tick_params(labelsize=7.3, length=2.5)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.grid(axis="y", color=BORDE, lw=0.6)
    ax.set_axisbelow(True)
    return ax


def _sin_datos(pag: _Pagina, x: float, y: float, w: float, h: float, titulo: str, texto: str) -> float:
    """Marco de gráfico vacío con su explicación: la celda nunca queda en blanco."""
    pag.texto(x, y, titulo, size=9.3, color=NAVY, bold=True)
    pag.parrafo(x, y + 0.26, w - 0.1, texto, size=7.5)
    return y + 0.22 + h + _ALTO_EJES_X


def _eje_te(ax, te_us: np.ndarray) -> str:
    """
    Eje x de TE: logarítmico cuando los ecos cruzan décadas (los de UTE van de
    30 µs a 25 ms y en escala lineal los nueve primeros quedan aplastados en el
    borde izquierdo); lineal si la serie es corta o angosta. Devuelve el rótulo.
    """
    te = te_us[np.isfinite(te_us) & (te_us > 0)]
    log = te.size >= 3 and float(te.max() / te.min()) >= 8
    if log:
        ax.set_xscale("log")
        ax.set_xlim(float(te.min()) / 1.35, float(te.max()) * 1.35)
        ax.xaxis.set_major_locator(LogLocator(base=10, subs=(1.0, 3.0), numticks=12))
        ax.xaxis.set_minor_formatter(NullFormatter())
        rotulo = "TE (µs) — log scale"
    else:
        ax.set_xlim(0, float(te.max()) * 1.08 if te.size else 1)
        rotulo = "TE (µs)"
    ax.xaxis.set_major_formatter(_MARCAS)
    return rotulo


# ── Datos: el documento del análisis y lo que se deriva de él ─────────────────


def _plot_de(doc: Dict[str, Any]) -> Dict[str, Any]:
    raw = doc.get("plot_data_json")
    if not raw:
        return {}
    if isinstance(raw, dict):
        return raw
    try:
        return json.loads(raw) or {}
    except (TypeError, ValueError):
        return {}


def _grupos(plot: Dict[str, Any]) -> Dict[str, Dict[str, Dict[str, Any]]]:
    """
    Métricas del gráfico agrupadas por ajuste y pool:

        LSQ / MLE → {Short, Long, BM}   (tricomponente por optimizador)
        2C         → {Water, BM}        (bi-componente, la referencia del AICc)
        MD         → {mono, bicomp}     (ancla medida en la ROI de médula)
        MONO       → {ls, mle}          (mono-exponencial, un ajuste por estimador)
    """
    g: Dict[str, Dict[str, Dict[str, Any]]] = {"LSQ": {}, "MLE": {}, "2C": {}, "MD": {}, "MONO": {}}
    for m in plot.get("metrics") or []:
        if not isinstance(m, dict):
            continue
        nombre = str(m.get("name") or "")
        for opt in ("LSQ", "MLE"):
            for sub in ("Short", "Long", "BM"):
                if _es_tricomp(nombre, opt, sub):
                    g[opt][sub] = m
        if nombre.startswith("2-Comp"):
            for sub in ("Water", "BM"):
                if nombre.endswith(f"— {sub}"):
                    g["2C"][sub] = m
        if nombre.startswith("Marrow"):
            g["MD"]["bicomp" if "Bi-Comp" in nombre else "mono"] = m
        if nombre.startswith("Mono"):
            g["MONO"]["mle" if "MLE" in nombre else "ls"] = m
    return g


def _completar_metricas_desde_documento(caso: "_Caso") -> None:
    """
    Sin gráfico guardado, las métricas del ajuste que publica el análisis son
    las que quedaron en el documento (sin ± 1σ). Se ponen bajo el optimizador
    que la petición indica, y el resto del informe las lee como si vinieran del
    gráfico.
    """
    doc = caso.doc
    if not caso.hay_tricomp or caso.grupos["LSQ"] or caso.grupos["MLE"]:
        return
    opt = "MLE" if doc.get("usar_mle_rician") is not False else "LSQ"
    for sub, t2_clave, frac_clave in (("Short", "t2_bw_us", "fraccion_bw"),
                                       ("Long", "t2_pw_us", "fraccion_pw"),
                                       ("BM", "t2_bm_us", "fraccion_bm")):
        if doc.get(t2_clave) is not None:
            caso.grupos[opt][sub] = {
                "t2_us": doc.get(t2_clave), "fraccion_pct": doc.get(frac_clave),
                "r2": doc.get("r2_ajuste"), "rmse": doc.get("rmse"),
                "t2_congelado": doc.get("t2_bm_congelado") if sub == "BM" else None,
            }


def _metrica_del_valor(grupos: Dict[str, Dict[str, Dict[str, Any]]], sub: str, valor_us: Any) -> Optional[Dict[str, Any]]:
    """
    La métrica del pool `sub` del ajuste cuyo T2* es `valor_us`: la del ajuste
    que publicó ese valor, y la que hay que leer para todo lo que lo acompaña
    —si quedó congelado, por ejemplo—. Los valores del documento salen de un
    solo ajuste (el de máxima verosimilitud en cuanto dejó resultados) y el
    otro describe OTRO resultado. Con los dos ajustes dando el mismo valor, el
    MLE. None si ningún ajuste guardado dio ese valor (espejo de
    `ajusteDelValor` en la web).
    """
    valor = _finito(valor_us)
    if valor is None:
        return None
    for opt in ("MLE", "LSQ"):
        m = grupos.get(opt, {}).get(sub)
        t2 = _finito((m or {}).get("t2_us"))
        if t2 is not None and abs(t2 - valor) <= 1e-9 * max(1.0, abs(valor)):
            return m
    return None


_RE_TOPE = re.compile(r"^([A-Za-z0-9_]+)@(min|max)\(([^)]*)\)$")


def _topes(lista: Any) -> List[Dict[str, str]]:
    """
    `f_bw@min(0)` → {'param': 'f_bw', 'lado': 'min', 'limite': '0'}.

    La entrada que no encaja con el formato se conserva tal cual (sin límite):
    imprimirla sin parsear antes que tragarse un aviso porque el formato cambió
    —misma regla que `parsearTopes` en la web—.
    """
    out: List[Dict[str, str]] = []
    for t in lista or []:
        crudo = str(t).strip()
        m = _RE_TOPE.match(crudo)
        if m:
            out.append({"param": m.group(1), "lado": m.group(2), "limite": m.group(3)})
        elif crudo:
            out.append({"param": crudo, "lado": "max", "limite": ""})
    return out


def _pool_del_param(param: str) -> Optional[str]:
    """
    De qué pool es un parámetro: `T2_pw`, `f_pw` y `S_pw` son el T2*, la fracción
    y la amplitud del MISMO pool. None si no nombra un pool (p. ej. `S_0`).
    Para saber qué pool deja SIN SEÑAL una marca de `f_*` usar `_pools_del_tope`,
    que no siempre es éste.
    """
    p = param.lower()
    if "bw" in p:
        return "BW"
    if "pw" in p:
        return "PW"
    if "bm" in p:
        return "BM"
    return None


def _pools_sin_senal(t: Dict[str, str]) -> List[str]:
    """
    Los pools que quedan SIN SEÑAL con una marca de fracción.

    Las fracciones del ajuste no son «la parte de cada pool»: reparten la señal
    por partes (núcleo, `_libre_a_completo`) —

        S_bw = S₀ · f_bw          S_pw = S₀ · (1 − f_bw) · f_pw
        S_bm = S₀ · (1 − f_bw) · (1 − f_pw)

    — y `f_pw` es la parte del AGUA RESTANTE (lo que no es agua ligada) que se
    lleva el agua de poro. Por eso una marca de `f_*` habla de pools que NO son
    sólo el del nombre:

        f_bw@min(0)   agua ligada sin señal
        f_pw@min(0)   agua de poro sin señal (todo el agua restante es médula)
        f_pw@max(1)   MÉDULA sin señal (todo el agua restante es agua de poro)
        f_bw@max(1)   agua de poro y médula sin señal (la ligada se quedó todo)

    La poda por parsimonia fija esos mismos bordes a propósito (BW → f_bw = 0,
    PW → f_pw = 0, BM → f_pw = 1), y una fracción que el ajuste dejó vacía cae
    en el mismo borde. Medido en la base del 2026-12-10: 1 863 de las 1 881
    marcas `f_pw@max(1)` traen menos de 0,5 % de médula. Leerlas por el pool del
    nombre atribuía la marca al pool equivocado en 1 881 de las 6 257 marcas
    (30 %), la más común de todas. Espejo de `poolsSinSenal` (topes.ts, web).
    """
    p, lado, limite = t["param"].lower(), t["lado"], _finito(t["limite"])
    if lado == "min" and limite == 0:
        return {"f_bw": ["BW"], "f_pw": ["PW"]}.get(p, [])
    if lado == "max" and limite == 1:
        return {"f_pw": ["BM"], "f_bw": ["PW", "BM"]}.get(p, [])
    return []


def _pools_del_tope(t: Dict[str, str]) -> List[str]:
    """
    A qué pools afecta una marca de límite. Con una fracción que deja pools sin
    señal, ésos; en un máximo, el pool de la propia fracción se queda con toda
    su parte —es un borde suyo también— y va primero. Las demás marcas (T2_*,
    S_*) son del pool que nombran; `S_0` y una entrada sin formato, de ninguno.
    """
    sin_senal = _pools_sin_senal(t)
    propio = _pool_del_param(t["param"])
    if sin_senal:
        return ([propio] + sin_senal) if t["lado"] == "max" and propio else sin_senal
    return [propio] if propio else []


def _fracciones_sin_determinar(topes: Sequence[Dict[str, str]]) -> List[str]:
    """
    Las fracciones que tocaron LOS DOS bordes (0 y 1), por nombre (`f_bw`).

    Un solo ajuste no puede dejar una fracción en 0 y en 1 a la vez: las marcas
    se guardan unidas de los dos del análisis, y éstas dicen que no coinciden —
    uno dejó el pool sin señal y el otro se lo quedó todo. La fracción no queda
    determinada por los datos, sea cual sea el valor que se publique. En la base
    del 2026-12-10: 25 análisis, todos con `f_bw` —leer sólo la última marca
    («se llevó toda la señal») decía justo lo contrario.
    """
    lados: Dict[str, set] = {}
    for t in topes:
        if not t["param"].lower().startswith("f_"):
            continue
        lados.setdefault(t["param"], set()).add(t["lado"])
    return [p for p, l in lados.items() if len(l) > 1]


def _etiquetas_campos() -> Dict[str, Tuple[str, str]]:
    """field_key → (label, unidad) de las variables de estudio (CampoPaciente)."""
    try:
        return {c.field_key: (c.label, c.unidad or "") for c in campos_paciente_service.list_campos().campos}
    except Exception as exc:  # noqa: BLE001 — sin catálogo se muestra la clave tal cual
        logger.warning("Informe: no se pudo leer CampoPaciente (%s)", exc)
        return {}


def _etiqueta_de_clave(clave: str) -> str:
    txt = clave.replace("_", " ").strip()
    return txt[:1].upper() + txt[1:]


def _valor_campo(x: Any, unidad: str = "") -> str:
    """Un valor de la ficha en texto (número con su unidad, lista, fecha)."""
    if x is None or x == "":
        return "—"
    if isinstance(x, bool):
        return "sí" if x else "no"
    if isinstance(x, (int, float)):
        if not math.isfinite(x):
            return "—"
        dec = 0 if float(x).is_integer() else (3 if abs(x) < 1 else 2)
        # Espacio duro: al partir la celda, la unidad no se separa de su número.
        return _num(x, dec) + (f"\u00a0{unidad}" if unidad else "")
    if isinstance(x, (list, tuple)):
        return ", ".join(_valor_campo(v) for v in x) or "—"
    if isinstance(x, dict):
        return " · ".join(f"{k}: {_valor_campo(v)}" for k, v in x.items()) or "—"
    return str(x)


def _ficha_del_registro(doc: Dict[str, Any], id_sujeto: str) -> Optional[Dict[str, Any]]:
    """La ficha del sujeto en `Paciente`, por `codigo_estudio` exacto (nunca
    contra el listado paginado); None si no está o no hay catálogo."""
    carpetas = doc.get("carpeta_reconstruccion") or ""
    for clave in (id_sujeto, _PREFIJO_HORA_RE.sub("", carpetas)):
        if not clave:
            continue
        try:
            res = registro_paciente_service.list_pacientes(codigo=clave)
        except Exception as exc:  # noqa: BLE001 — sin ficha el informe sigue
            logger.warning("Informe: no se pudo leer la ficha de %s (%s)", clave, exc)
            return None
        if res.pacientes:
            return res.pacientes[0].model_dump()
    return None


# ── Imágenes: el primer eco que leyó el extractor y la vista previa de las ROIs ──

#: TE en el nombre de archivo: `…_TE30us_TE00030_…` (UTE) o `…_10000_US_…` (serie vieja).
_TE_EN_NOMBRE_RE = re.compile(r"TE(\d+)us|TE(\d+)US|_(\d+)_US")
_FECHA_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _te_del_nombre(nombre: str) -> Optional[float]:
    m = _TE_EN_NOMBRE_RE.search(nombre)
    if not m:
        return None
    return float(next(g for g in m.groups() if g is not None))


def _carpeta_de_imagenes(doc: Dict[str, Any]) -> Optional[Tuple[Path, str]]:
    """
    (carpeta, qué se leyó) con la MISMA regla de preferencia del extractor
    (`resolve_image_folder`). Las partes de la ruta se validan antes: salen de
    un documento de la base y van al sistema de archivos.
    """
    fecha = str(doc.get("fecha_reconstruccion") or "")
    carpeta = str(doc.get("carpeta_reconstruccion") or "")
    algoritmo = str(doc.get("algoritmo") or "").strip().lower()
    if not _FECHA_RE.match(fecha) or not carpeta or any(c in carpeta for c in ("/", "\\", "..")) \
            or algoritmo not in VALID_ALGORITHMS:
        return None
    try:
        ruta = resolve_image_folder(fecha, carpeta, algoritmo, "magnitude", bool(doc.get("usar_alineadas")))
    except Exception as exc:  # noqa: BLE001 — sin imágenes el informe sigue
        logger.warning("Informe: no se resolvió la carpeta de imágenes (%s)", exc)
        return None
    if not ruta.is_dir():
        return None
    nombre = ruta.name
    if nombre == "complex_alineadas":
        que = "NumPy crudo alineado"
    elif nombre == "complex":
        que = "NumPy crudo sin alinear"
    elif nombre.endswith("_alineadas"):
        que = "PNG alineado (decaimiento aplanado por la reconstrucción)"
    else:
        que = "PNG (decaimiento aplanado por la reconstrucción)"
    return ruta, que


def _a_display_8bits(img: np.ndarray) -> np.ndarray:
    """El display del extractor: recorte p1–p99 y normalización a 8 bits."""
    p1, p99 = np.percentile(img, [1, 99])
    if not p99 > p1:
        return np.clip(img, 0, 255).astype(np.uint8)
    return (np.clip((np.clip(img, p1, p99) - p1) / (p99 - p1), 0, 1) * 255).astype(np.uint8)


def _primer_eco(doc: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    El primer eco (el de menor TE) de la carpeta que leyó el análisis, tal como
    lo ve el extractor: módulo si es NPY complejo, PNG con su profundidad si
    no, y el display en 8 bits sobre el que se dibujan las ROIs.
    """
    res = _carpeta_de_imagenes(doc)
    if res is None:
        return None
    carpeta, leido = res
    npys, pngs = sorted(carpeta.glob("*.npy")), sorted(carpeta.glob("*.png"))
    archivos = npys or pngs
    primero = None
    for a in archivos:
        te = _te_del_nombre(a.name)
        if te is not None and (primero is None or te < primero[0]):
            primero = (te, a)
    if primero is None:
        return None
    te, archivo = primero
    try:
        if archivo.suffix.lower() == ".npy":
            datos = np.load(str(archivo))
            img = np.abs(datos) if np.iscomplexobj(datos) else np.asarray(datos, dtype=float)
        else:
            img = cv2.imread(str(archivo), cv2.IMREAD_ANYDEPTH | cv2.IMREAD_GRAYSCALE)
    except Exception as exc:  # noqa: BLE001 — sin anatomía el informe sigue
        logger.warning("Informe: no se pudo leer %s (%s)", archivo.name, exc)
        return None
    if img is None or img.ndim != 2:
        return None
    return {"base8": _a_display_8bits(np.asarray(img, dtype=float)), "leido": leido, "te_us": te}


def _collage(doc: Dict[str, Any]) -> Optional[np.ndarray]:
    """El collage de la serie que genera el módulo de reconstrucción
    (`<algo>/png/collage/collage_ute.png`), si ya existe en disco."""
    fecha = str(doc.get("fecha_reconstruccion") or "")
    carpeta = str(doc.get("carpeta_reconstruccion") or "")
    algoritmo = str(doc.get("algoritmo") or "").strip().lower()
    if not _FECHA_RE.match(fecha) or not carpeta or any(c in carpeta for c in ("/", "\\", "..")) \
            or algoritmo not in VALID_ALGORITHMS:
        return None
    ruta = Path(RESULTS_DIR) / fecha / carpeta / algoritmo / "png" / "collage" / "collage_ute.png"
    if not ruta.is_file():
        return None
    try:
        return np.asarray(mpimg.imread(str(ruta)))
    except Exception as exc:  # noqa: BLE001 — sin collage el informe sigue
        logger.warning("Informe: no se pudo leer el collage (%s)", exc)
        return None


def _mascara_roi(roi: Dict[str, Any], forma: Tuple[int, int]) -> Optional[np.ndarray]:
    """La MISMA máscara que aplica el extractor: círculo `(x−cx)²+(y−cy)² ≤ r²`
    (x = columna, y = fila) o polígono relleno."""
    h, w = forma
    tipo = roi.get("tipo")
    if tipo == "circulo":
        cx, cy, r = _entero(roi.get("cx")), _entero(roi.get("cy")), _entero(roi.get("r"))
        if cx is None or cy is None or not r:
            return None
        y, x = np.ogrid[:h, :w]
        return (x - cx) ** 2 + (y - cy) ** 2 <= r ** 2
    if tipo == "libre":
        pts = _puntos(roi.get("points"))
        if len(pts) < 3:
            return None
        m = np.zeros((h, w), np.uint8)
        cv2.fillPoly(m, [np.array(pts, np.int32)], 1)
        return m.astype(bool)
    return None


def _puntos(points: Any) -> List[Tuple[int, int]]:
    out: List[Tuple[int, int]] = []
    for p in points or []:
        if isinstance(p, (list, tuple)) and len(p) >= 2 and _finito(p[0]) is not None and _finito(p[1]) is not None:
            out.append((int(round(float(p[0]))), int(round(float(p[1])))))
    return out


def _rois_del_analisis(doc: Dict[str, Any], forma: Optional[Tuple[int, int]]) -> List[Dict[str, Any]]:
    """
    Las ROIs del análisis con su máscara (si hay imagen sobre la que medirla) y
    su contorno. El modo «píxeles» no guarda los píxeles: sólo el círculo
    equivalente, que se dibuja DISCONTINUO porque no es la ROI.
    """
    out: List[Dict[str, Any]] = []
    for clave in ("tejido", "ruido", "medula"):
        roi = doc.get(f"roi_{clave}")
        if not isinstance(roi, dict):
            continue
        color = ROI_COLOR[clave]
        tipo = roi.get("tipo")
        cx, cy, r = _entero(roi.get("cx")), _entero(roi.get("cy")), _entero(roi.get("r"))
        d: Dict[str, Any] = {
            "clave": clave, "nombre": ROI_NOMBRE[clave], "color": color,
            "mascara": None, "contorno": None, "forma": "—", "centro": "—", "tam": "—", "n": None,
        }
        if tipo == "circulo":
            d["forma"] = "círculo"
            if cx is not None and cy is not None and r:
                d["centro"] = f"({cx}, {cy})"
                d["tam"] = f"radio {r} px"
                d["contorno"] = {"forma": "circulo", "cx": cx, "cy": cy, "r": r, "ls": "-"}
                if forma is not None:
                    d["mascara"] = _mascara_roi(roi, forma)
        elif tipo == "libre":
            pts = _puntos(roi.get("points"))
            d["forma"] = f"polígono · {len(pts)} vértices"
            if cx is not None and cy is not None:
                d["centro"] = f"({cx}, {cy})"
            if r:
                d["tam"] = f"radio máx. {r} px"
            if len(pts) >= 3:
                d["contorno"] = {"forma": "poligono", "pts": pts, "ls": "-"}
                if forma is not None:
                    d["mascara"] = _mascara_roi(roi, forma)
        elif tipo == "pixeles":
            origen = roi.get("origen") or doc.get("seleccion_origen")
            d["forma"] = {
                "lineas_segmentacion": "píxeles de las líneas de segmentación",
                "mapa_t2": "píxeles del mapa T2*",
            }.get(origen, "píxeles dispersos (decaimiento rápido)")
            if cx is not None and cy is not None:
                d["centro"] = f"({cx}, {cy})"
            if r:
                d["tam"] = f"círculo equivalente · radio {r} px"
                # Discontinuo: es el círculo que los contiene, no la selección.
                d["contorno"] = {"forma": "circulo", "cx": cx, "cy": cy, "r": r, "ls": (0, (4, 3))}
            d["n"] = _entero(roi.get("n_pixeles") or doc.get("seleccion_n_pixeles"))
        if d["mascara"] is not None:
            d["n"] = int(d["mascara"].sum())
        out.append(d)
    return out


def _vista_previa(doc: Dict[str, Any], analysis_id: str) -> Tuple[Optional[np.ndarray], str]:
    """
    El primer panel de la vista previa del extractor (el eco de menor TE, con
    las ROIs y la leyenda) y el id del análisis dueño de ese archivo: el propio
    o, en un recálculo —que no guarda vista previa—, el de su original, por
    `recalculo_de` (hasta cinco saltos, como el endpoint `preview-roi`).
    (None, "") si no hay archivo o no se reconoce.
    """
    actual, d = str(analysis_id), doc
    for _ in range(6):
        ruta = Path(ANALYSIS_DIR) / actual / "preview_rois.jpg"
        if ruta.is_file():
            return primer_panel(ruta), actual
        origen = (d or {}).get("recalculo_de")
        # Sale de la base y va al sistema de archivos: se valida como el id pedido.
        if not origen or any(c in str(origen) for c in ("/", "\\", "..")):
            break
        actual = str(origen)
        try:
            d = parse_service.get_analysis_by_analysis_id(actual)
        except Exception as exc:  # noqa: BLE001 — sin vista previa el informe sigue
            logger.warning("Informe: no se pudo seguir a %s (%s)", actual, exc)
            break
    return None, ""


def _patch_roi(roi: Dict[str, Any], lw: float = 1.6):
    """Contorno de una ROI. Un patch por ejes: un mismo artist no se puede
    añadir a dos."""
    c = roi["contorno"]
    if c["forma"] == "circulo":
        return Circle((c["cx"], c["cy"]), c["r"], fill=False, edgecolor=roi["color"], lw=lw, ls=c["ls"])
    return Polygon(c["pts"], closed=True, fill=False, edgecolor=roi["color"], lw=lw, ls=c["ls"])


def _imagen(pag: _Pagina, x: float, y: float, lado: float, img: np.ndarray,
            rois: Sequence[Dict[str, Any]] = (), alpha: float = 0.0, lw: float = 1.6) -> None:
    """
    Imagen centrada en el cuadrado de lado `lado` (pulgadas) que empieza en
    (x, y); a todo el ancho si es cuadrada. Con `rois`, se dibujan encima
    (rellenas con `alpha` y su contorno). La vista es SIEMPRE el campo completo:
    un contorno que sale de la imagen no re-escala los ejes.
    """
    h, w = img.shape[:2]
    ancho, alto = _encajar(w, h, lado, lado)
    ax = pag.ejes(x + (lado - ancho) / 2, y + (lado - alto) / 2, ancho, alto)
    if img.ndim == 2:
        ax.imshow(img, cmap="gray", vmin=0, vmax=255, interpolation="none")
    else:
        ax.imshow(img, interpolation="none")
    for roi in rois:
        if alpha and roi["mascara"] is not None:
            capa = np.full((h, w), np.nan)
            capa[roi["mascara"]] = 1.0
            ax.imshow(capa, cmap=_cmap_un_color(roi["color"]), vmin=0, vmax=1, alpha=alpha, interpolation="none")
    for roi in rois:
        if roi["contorno"] is not None:
            ax.add_patch(_patch_roi(roi, lw))
    ax.set_xlim(-0.5, w - 0.5)
    ax.set_ylim(h - 0.5, -0.5)
    _borde(ax)


def _encajar(w_px: int, h_px: int, w_max: float, h_max: float) -> Tuple[float, float]:
    f = min(w_max / w_px, h_max / h_px)
    return w_px * f, h_px * f


# ── Gráficos ─────────────────────────────────────────────────────────────────


def _ajuste_recomendado(plot: Dict[str, Any], recomendado: Any) -> Optional[Dict[str, Any]]:
    """La curva del modelo que el AICc recomienda (la principal si no hay veredicto)."""
    fits = [f for f in (plot.get("fits") or []) if isinstance(f, dict) and f.get("axis", "main") == "main"]
    if not fits:
        return None

    def buscar(prefijos: Sequence[str], con: Sequence[str] = ()):
        for f in fits:
            n = str(f.get("name") or "")
            if any(n.startswith(p) for p in prefijos) and all(c in n for c in con):
                return f
        return None

    rec = str(recomendado or "")
    if rec.startswith("2-Comp"):
        orden: Sequence[Tuple[Sequence[str], Sequence[str]]] = [(["2-Comp"], ())]
    elif rec.startswith("Mono"):
        orden = [(["Mono"], ())]
    else:
        orden = [(["3-Comp"], ("MLE",)), (["3-Comp"], ("LSQ",))]
    # Si la curva recomendada no quedó guardada, la del modelo principal.
    orden += [(["3-Comp"], ("MLE",)), (["3-Comp"], ("LSQ",)), (["3-Comp"], ()),
              (["2-Comp"], ()), (["Mono"], ())]
    for prefijos, con in orden:
        f = buscar(prefijos, con)
        if f is not None:
            return f
    return None


def _chart_decaimiento(pag: _Pagina, caso: "_Caso", alto: float = 2.25) -> float:
    """EL gráfico: señal de la ROI de tejido eco a eco y los modelos ajustados
    (los mismos colores y trazos de la interfaz; ★ en el recomendado)."""
    y = pag.y
    if not caso.te_us or not caso.senal[0]:
        return _sin_datos(pag, MARGEN_IN, y, W_IN, alto, "Decaimiento de la señal en la ROI de tejido",
                          "Este análisis no guardó la serie de señal del gráfico: no se puede dibujar.")
    ax = _ejes_chart(pag, MARGEN_IN, y, W_IN, alto,
                     f"Decaimiento de la señal en la ROI de tejido y modelos ajustados — {caso.tejido_txt}")
    te = np.asarray(caso.te_us, float)
    s0 = caso.senal[0]
    rotulo = _eje_te(ax, te)
    if caso.piso:
        ax.axhspan(0, caso.piso / s0, color="#dc2626", alpha=0.06, lw=0)
        ax.axhline(caso.piso / s0, color="#dc2626", lw=0.9, ls=(0, (5, 3)), label="Noise floor")
    err = np.asarray(caso.err_rois, float) / s0 if caso.err_rois else None
    ax.errorbar(te, np.asarray(caso.senal, float) / s0, yerr=err, fmt="o", color=TEXTO, ms=4.2,
                capsize=2, elinewidth=0.8, capthick=0.8,
                label="Measured signal (tissue ROI)" + (" ± 1 std" if err is not None else ""))
    te_fit = np.asarray(caso.te_fit, float)
    top = 1.0
    for f in caso.fits_main:
        y_fit = _lista(f.get("y"))
        if len(y_fit) != len(te_fit):
            continue
        yn = np.asarray(y_fit) / s0
        es_rec = f is caso.recomendada
        ax.plot(te_fit, yn, color=f.get("color") or AZUL, ls=_LS.get(f.get("dash") or "solid", "-"),
                lw=2.0 if es_rec else 1.3,
                label=("★ " if es_rec else "") + str(f.get("name") or "")
                + (" (recommended)" if es_rec else ""))
        top = max(top, float(np.nanmax(yn)))
    ax.set_ylim(0, top * 1.12)
    ax.set_xlabel(rotulo, fontsize=8.3)
    ax.set_ylabel("Normalized signal (S/S₀)", fontsize=8.3)
    ax.yaxis.set_major_formatter(_MARCAS)
    ax.legend(loc="upper right", frameon=False, fontsize=7.4)
    return y + 0.22 + alto + _ALTO_EJES_X


def _chart_medula(pag: _Pagina, x: float, y: float, w: float, caso: "_Caso", alto: float = 1.5) -> float:
    """Señal de la ROI de médula y su ajuste propio (si el análisis la tiene)."""
    m0 = caso.m0
    if m0 is None:
        return _sin_datos(pag, x, y, w, alto, "ROI de médula",
                          "Este análisis no tiene ROI de médula, o no guardó su señal.")
    ax = _ejes_chart(pag, x, y, w, alto, "ROI de médula — señal por eco")
    te = np.asarray(caso.te_us, float)
    rotulo = _eje_te(ax, te)
    ax.plot(te, np.asarray([(m if _es_senal(m) else np.nan) for m in caso.medula], float) / m0,
            "s", color="#7c3aed", ms=3.6, label="Measured signal (marrow ROI)")
    te_fit = np.asarray(caso.te_fit, float)
    for f in caso.fits_medula:
        y_fit = _lista(f.get("y"))
        if len(y_fit) == len(te_fit):
            ax.plot(te_fit, np.asarray(y_fit) / m0, color=f.get("color") or AZUL,
                    ls=_LS.get(f.get("dash") or "solid", "-"), lw=1.3, label=str(f.get("name") or ""))
    ax.set_ylim(0, 1.25)
    ax.set_xlabel(rotulo, fontsize=8)
    ax.set_ylabel("Normalized signal (S/S₀)", fontsize=8)
    ax.yaxis.set_major_formatter(_MARCAS)
    ax.legend(loc="upper right", frameon=False, fontsize=6.9)
    return y + 0.22 + alto + _ALTO_EJES_X


def _chart_residuos(pag: _Pagina, x: float, y: float, w: float, caso: "_Caso", alto: float = 1.5) -> float:
    """Lo que el modelo recomendado no explica, eco a eco (medido − modelo)."""
    rec = caso.recomendada or (caso.fits_main[0] if caso.fits_main else None)
    nombre = str((rec or {}).get("name") or "")
    y_fit = _lista((rec or {}).get("y"))
    if rec is None or not caso.te_us or len(y_fit) != len(caso.te_fit) or not caso.senal[0]:
        return _sin_datos(pag, x, y, w, alto, "Residuos del modelo",
                          "Sin curva ajustada guardada: no se pueden calcular los residuos.")
    ax = _ejes_chart(pag, x, y, w, alto, f"Residuos de «{nombre}»")
    te = np.asarray(caso.te_us, float)
    rotulo = _eje_te(ax, te)
    s0 = caso.senal[0]
    res = (np.asarray(caso.senal, float) - np.interp(te, np.asarray(caso.te_fit, float), np.asarray(y_fit))) / s0 * 100
    ax.axhline(0, color=GRIS, lw=0.8)
    ax.vlines(te, 0, res, color=AZUL, lw=1.2)
    ax.plot(te, res, "o", color=AZUL, ms=3.6, label="Measured − model")
    lim = max(2.0, float(np.nanmax(np.abs(res))) * 1.3)
    ax.set_ylim(-lim, lim)
    ax.text(0.015, 0.96, f"RMS = {_num(np.sqrt(np.mean(res ** 2)), 1)} % of S₀",
            transform=ax.transAxes, ha="left", va="top", fontsize=7.2, color=GRIS)
    ax.set_xlabel(rotulo, fontsize=8)
    ax.set_ylabel("Residual / S₀ (%)", fontsize=8)
    ax.xaxis.set_major_formatter(_MARCAS)
    ax.yaxis.set_major_formatter(_MARCAS)
    ax.legend(loc="lower right", frameon=False, fontsize=6.9)
    return y + 0.22 + alto + _ALTO_EJES_X


def _marcas_de_eco(ax, filas: Sequence[Dict[str, Any]]) -> None:
    """Cada eco con su TE en el eje x. Van rotados: dieciséis rótulos de cinco
    cifras no caben en horizontal en medio ancho de página."""
    xs = np.arange(len(filas))
    ax.set_xticks(xs)
    ax.set_xticklabels([_num(f["te"]) for f in filas], fontsize=6.4, rotation=55, ha="right",
                       rotation_mode="anchor")
    ax.set_xlim(-0.5, len(filas) - 0.5)


def _chart_ecos(pag: _Pagina, x: float, y: float, w: float, filas: Sequence[Dict[str, Any]],
                alto: float = 2.2) -> float:
    """Señal normalizada eco a eco, en el orden de la serie (cada eco con su TE)."""
    xs = np.arange(len(filas))
    s0 = next((f["senal"] for f in filas if _es_senal(f["senal"])), None)
    if s0 is None:
        return _sin_datos(pag, x, y, w, alto, "Señal normalizada, eco a eco",
                          "La señal de la ROI de tejido es cero en todos los ecos: no hay nada que normalizar.")
    ax = _ejes_chart(pag, x, y, w, alto, "Señal normalizada, eco a eco")
    ax.plot(xs, [f["senal"] / s0 for f in filas], "o-", color=TEXTO, ms=4, lw=1.2, label="Tissue ROI")
    med = [f["medula"] for f in filas]
    m0 = next((m for m in med if _es_senal(m)), None)
    if m0 is not None:
        ax.plot(xs, [(m if _es_senal(m) else np.nan) / m0 for m in med], "s-", color="#7c3aed", ms=3.4, lw=1.1,
                label="Marrow ROI")
    _marcas_de_eco(ax, filas)
    ax.set_ylim(0, 1.18)
    ax.set_xlabel("Echo (TE in µs)", fontsize=8)
    ax.set_ylabel("Normalized signal (S/S₀)", fontsize=8)
    ax.yaxis.set_major_formatter(_MARCAS)
    ax.legend(loc="upper right", frameon=False, fontsize=7.2)
    return y + 0.22 + alto + _ALTO_EJES_X_ECOS


def _chart_snr(pag: _Pagina, x: float, y: float, w: float, filas: Sequence[Dict[str, Any]],
               alto: float = 2.2) -> float:
    """SNR eco a eco, con las mismas franjas que el gráfico de la interfaz:
    rojo < 15 dB, ámbar 15–20, verde claro 20–25, verde ≥ 25."""
    snrs = [f["snr"] for f in filas]
    if all(s is None for s in snrs):
        return _sin_datos(pag, x, y, w, alto, "Relación señal/ruido, eco a eco",
                          "Este análisis no guardó el SNR por eco.")
    xs = np.arange(len(filas))
    ax = _ejes_chart(pag, x, y, w, alto, "Relación señal/ruido de la ROI de tejido, eco a eco")
    # Con señal por debajo del ruido el SNR es negativo: el eje baja hasta ahí,
    # para que esos ecos no queden fuera del gráfico.
    ymin = min(0.0, min((s or 0) for s in snrs)) * 1.15
    ymax = max(30.0, max((s or 0) for s in snrs) * 1.12)
    for lo, hi, color in ((ymin, 15, "#dc2626"), (15, 20, "#f59e0b"), (20, 25, "#4ade80"), (25, ymax + 20, "#16a34a")):
        ax.axhspan(lo, hi, color=color, alpha=0.10 if lo >= 20 else 0.14, lw=0)
    ax.plot(xs, [s if s is not None else np.nan for s in snrs], "-", color="#34495e", lw=1.4)
    ax.scatter(xs, [s if s is not None else np.nan for s in snrs],
               c=[("#16a34a" if (s or 0) >= 25 else "#22c55e" if (s or 0) >= 20 else "#f59e0b" if (s or 0) >= 15 else "#dc2626")
                  for s in snrs],
               s=26, edgecolors="black", linewidths=0.6, zorder=3, label="SNR")
    _marcas_de_eco(ax, filas)
    ax.set_ylim(ymin, ymax)
    ax.set_xlabel("Echo (TE in µs)", fontsize=8)
    ax.set_ylabel("SNR (dB)", fontsize=8)
    ax.legend(loc="upper right", frameon=False, fontsize=7.2)
    return y + 0.22 + alto + _ALTO_EJES_X_ECOS


# ── El caso: todo lo que el informe necesita, ya resuelto ─────────────────────


class _Caso:
    """El documento del análisis más lo que se deriva de él. Todo lo opcional
    queda en None si falta: el informe sale igual, diciendo qué no hay."""

    def __init__(self, analysis_id: str, doc: Dict[str, Any]):
        self.id = analysis_id
        self.doc = doc
        self.plot = _plot_de(doc)
        self.priors: Dict[str, Any] = doc.get("priors_usados") if isinstance(doc.get("priors_usados"), dict) else {}
        self.id_sujeto = _id_sujeto_de(doc.get("paciente_id") or doc.get("carpeta_reconstruccion"))
        self.ficha = _ficha_del_registro(doc, self.id_sujeto)
        self.etiquetas = _etiquetas_campos()
        self.grupos = _grupos(self.plot)

        tipo = str(doc.get("tipo_tejido") or "cortical")
        self.es_cortical = tipo == "cortical"
        self.tejido_txt = TEJIDO_TXT.get(tipo, tipo)
        # Hay tricomponente si el análisis es cortical y el ajuste llegó a algo:
        # por el gráfico, o por el modelo que registró.
        self.hay_tricomp = self.es_cortical and (
            bool(self.grupos["LSQ"] or self.grupos["MLE"]) or doc.get("modelo_principal") == "3-Comp-CS"
        )
        _completar_metricas_desde_documento(self)
        self.linea = ("INFORME T2*  ·  ANÁLISIS TRICOMPONENTE  ·  HUESO CORTICAL"
                      if self.hay_tricomp else f"INFORME T2*  ·  AJUSTE MONO-EXPONENCIAL  ·  {self.tejido_txt.upper()}")

        self.topes = _topes(doc.get("params_en_tope"))
        self.podados = [str(p) for p in (doc.get("pool_podado") or [])]
        self.recomendado = doc.get("modelo_recomendado")
        # ¿El T2* de médula quedó fijo en un ancla, sin ajustarse? Por tres
        # fuentes, porque ninguna alcanza sola (espejo de `t2BmCongelado` en la
        # web): la marca del documento —sólo se guarda desde 2026-11—, el ancla
        # declarada —que siempre se congela— y la marca de la métrica del ajuste
        # que publicó el T2*. `origen_t2_bm` no sirve para lo demás: en el modo
        # híbrido (bandas libres más ancla medida congelada) dice «libre» aunque
        # el T2* de médula esté fijo. Medido en la base del 2026-12-10: 615
        # análisis congelados según la métrica frente a 371 con la marca del
        # documento — 248 que sólo se ven por la tercera fuente.
        self.congelado = (
            doc.get("t2_bm_congelado") is True or doc.get("origen_t2_bm") == "fijo"
            or (_metrica_del_valor(self.grupos, "BM", doc.get("t2_bm_us")) or {}).get("t2_congelado") is True
        )
        # El ajuste por máxima verosimilitud sólo publica si dejó resultados en el
        # gráfico: sin su curva no corrió o no llegó a término, y los valores del
        # documento son los de mínimos cuadrados (el extractor prefiere al MLE
        # cuando existe). Lo mismo, por estimador, para el mono-exponencial.
        self.hay_mle = bool(self.grupos["MLE"] or self.grupos["MONO"].get("mle"))
        self.hay_lsq = bool(self.grupos["LSQ"] or self.grupos["MONO"].get("ls"))

        # ── Series: una fila por eco, del documento y —si falta— del gráfico ──
        self.filas_eco = _filas_por_eco(doc, self.plot)
        self.te_us = [f["te"] for f in self.filas_eco]
        self.senal = [f["senal"] for f in self.filas_eco]
        self.desv = [f["desv"] for f in self.filas_eco]
        self.medula = [f["medula"] for f in self.filas_eco]
        self.te_fit = _lista(self.plot.get("te_fit_us"))
        fits = [f for f in (self.plot.get("fits") or []) if isinstance(f, dict)]
        self.fits_main = [f for f in fits if f.get("axis", "main") == "main"]
        self.fits_medula = [f for f in fits if f.get("axis") == "twin"]
        self.recomendada = _ajuste_recomendado(self.plot, self.recomendado)
        self.piso = _finito(self.plot.get("noise_floor"))
        self.sigma = _finito(self.plot.get("sigma_ruido"))
        self.n_coils = _finito(self.plot.get("n_coils_efectivo"))

        # ── Imágenes ──
        eco = _primer_eco(doc)
        self.base8: Optional[np.ndarray] = eco["base8"] if eco else None
        self.leido: str = eco["leido"] if eco else ""
        self.te_primer_eco: Optional[float] = eco["te_us"] if eco else None
        self.collage = _collage(doc)
        forma = self.base8.shape[:2] if self.base8 is not None else None
        self.rois = _rois_del_analisis(doc, forma)
        # La vista previa de las ROIs es la que dibuja el extractor; `vista_de`
        # es el análisis dueño de ese archivo (otro, si éste es un recálculo).
        self.vista, self.vista_de = _vista_previa(doc, analysis_id)

    # ── Lecturas ──

    @property
    def fiable(self) -> Optional[bool]:
        return self.doc.get("fiable") if isinstance(self.doc.get("fiable"), bool) else None

    def metrica(self, grupo: str, sub: str) -> Optional[Dict[str, Any]]:
        return self.grupos.get(grupo, {}).get(sub)

    @property
    def hay_medula(self) -> bool:
        """Hay señal de médula que graficar: un eco con un valor mayor que cero."""
        return self.m0 is not None

    @property
    def m0(self) -> Optional[float]:
        """
        Señal de médula del primer eco que la tiene, normalizando la curva. Tiene
        que ser mayor que cero: los análisis anteriores a la ROI de médula
        guardaron un 0 en todos los ecos, y dividir por él no es normalizar.
        """
        return next((m for m in self.medula if _es_senal(m)), None)

    @property
    def err_rois(self) -> Optional[List[float]]:
        """± 1σ dentro de la ROI de tejido, eco a eco; None si no quedó guardada."""
        if len(self.desv) != len(self.senal) or not self.desv \
                or any(d is None or not math.isfinite(d) for d in self.desv) or not any(d > 0 for d in self.desv):
            return None
        return self.desv


def _filas_por_eco(doc: Dict[str, Any], plot: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Una fila por eco. Sale del documento del análisis, que guarda las series
    completas: los recálculos (`t2r_`) NO guardan filas `DatosROI`, y la tabla
    por eco del informe viejo les salía vacía. Lo que no quedó guardado va en
    None: la tabla omite la columna o pone «—».
    """
    te_all = _lista(doc.get("datos_te_us")) or _lista(plot.get("te_us"))
    senal_all = _lista(doc.get("datos_promedio_tejido")) or _lista(plot.get("signal_tejido"))
    sigma_all = _lista(doc.get("datos_std_ruido"))
    ruido_all = _lista(doc.get("datos_promedio_ruido"))
    medula_all = _lista(doc.get("datos_promedio_medula")) or _lista(plot.get("marrow_signal"))
    desv_all = _lista(plot.get("signal_std"))
    snr_all = _lista(plot.get("snr_db"))

    def en(lista: List[float], i: int) -> Optional[float]:
        return lista[i] if i < len(lista) and math.isfinite(lista[i]) else None

    filas: List[Dict[str, Any]] = []
    for i in range(min(len(te_all), len(senal_all))):
        te, s = en(te_all, i), en(senal_all, i)
        if te is None or s is None:
            continue
        sigma = en(sigma_all, i)
        snr = en(snr_all, i)
        if snr is None and sigma and s > 0:
            # Misma definición del extractor: 20·log10(señal media / σ del fondo).
            snr = 20.0 * math.log10(s / sigma)
        filas.append({
            "te": te, "senal": s, "desv": en(desv_all, i), "sigma": sigma,
            "ruido": en(ruido_all, i), "medula": en(medula_all, i), "snr": snr,
        })
    return filas


def _texto_rango(lo: Any, hi: Any, formato) -> str:
    if lo is None or hi is None:
        return "—"
    return f"{formato(lo)} – {formato(hi)}"


def _tes_texto(te_us: Sequence[float]) -> str:
    if not te_us:
        return "—"
    return f"{len(te_us)} ecos:  " + " · ".join(_num(t) for t in te_us) + " µs"


# ── Textos: identificación, avisos, tablas ────────────────────────────────────


def _nombre_modelo(nombre: Any) -> str:
    return {"3-Comp-CS": "3-Comp-CS (tricomponente)", "2-Comp-CS": "2-Comp-CS (bi-componente)",
            "Mono": "Mono-exponencial"}.get(nombre or "", _texto(nombre))


def _texto_optimizador(caso: "_Caso") -> str:
    """Cómo se optimizó el ajuste que publica el análisis."""
    mle = caso.doc.get("usar_mle_rician")
    if caso.hay_mle:
        return "máxima verosimilitud (MLE) con ruido Rician"
    if mle is True:
        # Se pidió el MLE y no dejó resultados: publican los mínimos cuadrados.
        return ("mínimos cuadrados (LSQ); el ajuste por máxima verosimilitud se pidió, "
                "pero no dejó resultados en este análisis")
    return "mínimos cuadrados (LSQ)" if mle is False else "—"


def _opt_corto(caso: "_Caso") -> str:
    """El optimizador por sus siglas, para la tabla de identificación; su nombre
    completo va en «Con qué se ajustó» y en la leyenda de la tabla de métricas."""
    if caso.hay_mle:
        return "MLE"
    if caso.hay_lsq:
        return "LSQ"
    mle = caso.doc.get("usar_mle_rician")
    return "MLE" if mle is True else "LSQ" if mle is False else "—"


def _texto_modo_roi(doc: Dict[str, Any], roi: Optional[Dict[str, Any]]) -> str:
    modo = (roi or {}).get("tipo") or doc.get("modo_tejido") or "—"
    return {"circulo": "círculo", "libre": "polígono libre",
            "pixeles": "píxeles (selección por decaimiento)"}.get(modo, _texto(modo))


def _pares_identidad(caso: _Caso) -> Tuple[List[Tuple[str, Any]], List[Tuple[str, Any]]]:
    """La tabla de identificación: a la izquierda el análisis, a la derecha su
    reconstrucción y su sujeto."""
    doc = caso.doc
    etiqueta, indice = doc.get("etiqueta_roi"), doc.get("roi_indice")
    roi_txt = str(etiqueta) if etiqueta else (f"ROI {int(indice) + 1}" if isinstance(indice, (int, float)) else "—")
    roi_txt += f"  ·  {_texto_modo_roi(doc, doc.get('roi_tejido'))}"

    # Una fila por dato: el id del análisis recalculado no cabe junto a la etiqueta.
    recalculo = doc.get("recalculo_de")
    izq: List[Tuple[str, Any]] = [
        ("Id del análisis", caso.id),
        ("Creado", _fecha_local(doc.get("createdAt"))),
        ("Tipo de análisis", "Recálculo" if recalculo else "Análisis original"),
    ]
    if recalculo:
        izq.append(("Recálculo de", recalculo))
    if caso.hay_tricomp:
        izq += [
            ("Modelo principal", f"{_nombre_modelo(doc.get('modelo_principal'))}  ·  {_opt_corto(caso)}"),
            ("Recomendado (AICc)", (
                f"{_nombre_modelo(caso.recomendado)}"
                + (f"  ·  ΔAICc {_delta_aicc(doc.get('delta_aicc'))}" if _finito(doc.get("delta_aicc")) is not None else "")
            ) if caso.recomendado else "—"),
        ]
    else:
        izq.append(("Modelo", "Mono-exponencial" + (f"  ·  {_opt_corto(caso)}" if _opt_corto(caso) != "—" else "")))
    izq.append(("Convergencia", _si_no(doc.get("converged"))))
    if caso.hay_tricomp:
        n_topes = len(caso.topes)
        if caso.fiable is False:
            fiable: Any = {"t": (f"no — {n_topes} parámetro{'s' if n_topes != 1 else ''} en el límite" if n_topes else "no"),
                           "c": NARANJO, "b": True}
        elif caso.fiable is True:
            fiable = {"t": "sí — ningún parámetro en el límite", "c": VERDE, "b": True}
        else:
            fiable = "—"
        monotona = doc.get("serie_monotona")
        izq += [
            ("Ajuste fiable", fiable),
            ("Serie decreciente", "sí" if monotona is True else {"t": "no", "c": NARANJO} if monotona is False else "—"),
        ]
    origen = {"analisis": "declarado en el análisis", "registro": "del registro del sujeto"}.get(
        doc.get("sitio_anatomico_origen"), "")
    sitio = doc.get("sitio_anatomico")
    sitio_txt = _texto(sitio)
    izq.append(("Sitio anatómico", f"{sitio_txt[:1].upper() + sitio_txt[1:]} ({origen})" if sitio and origen else sitio_txt))
    izq.append(("ROI del tejido", roi_txt))
    if doc.get("batch_id"):
        # En un renglón: con «lanzados juntos» ocupaba dos, y la fila de imágenes
        # de la hoja 1 perdía ese alto.
        izq.append(("Lote de lanzamiento", f"{_entero(doc.get('batch_total')) or '—'} análisis · {doc.get('batch_id')}"))

    algoritmo = str(doc.get("algoritmo") or "")
    # Las ROIs agrupadas por su forma («círculo (tejido, ruido, médula)»): una por
    # una no cabía en una línea. El detalle de cada una va en «ROIs del análisis».
    por_forma: Dict[str, List[str]] = {}
    for r in caso.rois:
        forma_corta = "polígono" if r["forma"].startswith("polígono") else "píxeles" if r["forma"].startswith("píxeles") else r["forma"]
        por_forma.setdefault(forma_corta, []).append(r["nombre"].lower())
    rois_txt = " · ".join(f"{forma} ({', '.join(nombres)})" for forma, nombres in por_forma.items()) or "—"
    der: List[Tuple[str, Any]] = [
        ("Sujeto de prueba", {"t": caso.id_sujeto or "—", "b": True}),
        ("Carpeta de reconstrucción", doc.get("carpeta_reconstruccion") or "—"),
        ("Fecha de reconstrucción", _fecha_local(doc.get("fecha_reconstruccion"), con_hora=False)),
        ("Hora de adquisición", _hora_de_carpeta(doc.get("carpeta_reconstruccion")) or "—"),
        ("Algoritmo", algoritmo.upper() or "—"),
        ("Imágenes alineadas", _si_no(doc.get("usar_alineadas"))),
        ("Ecos analizados", f"{len(caso.te_us)}" if caso.te_us else "—"),
        ("Imágenes leídas", caso.leido or "—"),
        ("Tipo de tejido", caso.tejido_txt.capitalize() if caso.tejido_txt else "—"),
        ("ROIs", rois_txt),
    ]
    return izq, der


#: Un valor más largo que esto no cabe en una línea de las tablas de la ficha:
#: va en la tabla de dos columnas del final, entero (nunca recortado).
_LARGO_FICHA = 30
#: Anchos de las tablas de la página 1 (las ROIs bajo la anatomía; la ficha en
#: dos pares de columnas, a todo el ancho).
#: En la de ROIs entran en una línea «círculo · centro (105, 123)» y el número
#: de píxeles hasta seis cifras («262 144»: la ROI de ruido pasa de 60 000 en
#: imágenes grandes).
_ANCHOS_ROIS = [0.47, 1.32, 0.505]
_ANCHOS_FICHA2 = [1.6, 1.25, 1.6, 1.25]


def _filas_ficha(caso: _Caso) -> Tuple[List[List[str]], List[List[str]], List[List[str]]]:
    """(principales, resto, textos largos) de la ficha del sujeto, con las
    variables de estudio etiquetadas con el nombre de su campo."""
    f = caso.ficha
    if not f:
        return [], [], []
    v = _valor_campo
    riesgo = f.get("condicion_riesgo") or []
    principales: List[List[str]] = [
        ["Sexo", {"M": "Masculino", "F": "Femenino"}.get(f.get("sexo"), v(f.get("sexo")))],
        ["Edad", v(f.get("edad"), "años")],
        ["Sitio anatómico (ficha)", v(f.get("sitio_anatomico"))],
        ["IMC", v(f.get("imc"), "kg/m²")],
        ["Condición de riesgo", ", ".join(map(str, riesgo)) if riesgo else "ninguna"],
    ]
    for clave, valor in (f.get("campos_extra") or {}).items():
        if valor is None or valor == "" or valor == []:
            continue
        etiqueta, unidad = caso.etiquetas.get(clave, (_etiqueta_de_clave(clave), ""))
        principales.append([etiqueta, v(valor, unidad)])
    resto: List[List[str]] = [
        ["Talla", v(f.get("talla_cm"), "cm")],
        ["Peso", v(f.get("peso_kg"), "kg")],
        ["Nivel de deporte", v(f.get("nivel_deporte"))],
        ["Ejercicio (días/semana)", v(f.get("dias_ejercicio_semana"))],
        ["Toma fármaco", _si_no(f.get("toma_farmaco"))],
        ["Grosor cortical (MRI)", v(f.get("ct_th_mri"), "mm")],
        ["Grosor cortical (US)", v(f.get("ct_th_us"), "mm")],
        ["FRAX", v(f.get("frax_score"))],
        ["Fecha de adquisición", _fecha_local(f.get("fecha_adquisicion"), con_hora=False) if f.get("fecha_adquisicion") else "—"],
        ["Registro creado", _fecha_local(f.get("created_at"), con_hora=False)],
        ["Enlace", v(f.get("enlace"))],
        ["Notas", v(f.get("notas"))],
    ]
    largos = [fila for fila in principales + resto if len(fila[1]) > _LARGO_FICHA]
    return ([fila for fila in principales if len(fila[1]) <= _LARGO_FICHA],
            [fila for fila in resto if len(fila[1]) <= _LARGO_FICHA], largos)


_DURO = "\u00a0"  # espacio duro: `_envolver` no corta la línea en él


def _filas_rois(caso: _Caso) -> List[List[str]]:
    """
    Una fila por ROI para la tabla angosta (bajo la anatomía): su nombre, la
    forma con el centro —y el percentil cuando la selección es por píxeles— y
    el número de píxeles. Las coordenadas y «N vértices» van con espacio duro:
    en una columna angosta un corte de línea no los parte. La forma que es una
    sola palabra («círculo») comparte renglón con el centro; las demás empiezan
    en el suyo.
    """
    filas: List[List[str]] = []
    for r in caso.rois:
        forma = re.sub(r"(\d) vértices$", r"\1" + _DURO + "vértices", r["forma"])
        lineas = [forma]
        if r["centro"] != "—":
            centro = "centro" + _DURO + r["centro"].replace(" ", _DURO)
            if " " in forma:
                lineas.append(centro)
            else:
                lineas[0] = f"{forma} · {centro}"
        if r["clave"] == "tejido" and caso.doc.get("modo_tejido") == "pixeles":
            percentil = caso.doc.get("seleccion_percentil")
            lineas.append("percentil" + _DURO + _texto(percentil))
        filas.append([r["nombre"], "\n".join(lineas), _num(r["n"])])
    return filas


# ── Avisos y notas del ajuste ─────────────────────────────────────────────────


def _texto_tope(t: Dict[str, str]) -> str:
    """El límite dicho corto, con su unidad: «T2_bw en el mínimo (1500 µs)»."""
    if not t["limite"]:
        return f"{t['param']}: en el límite del rango de búsqueda"
    borde = "mínimo" if t["lado"] == "min" else "máximo"
    unidad = " µs" if t["param"].lower().startswith("t2_") else ""
    return f"{t['param']} en el {borde} ({t['limite']}{unidad})"


def _lectura_fraccion_sin_determinar(param: str) -> str:
    """Lo que dice una fracción marcada en los dos bordes (`_fracciones_sin_determinar`)."""
    p = param.lower()
    if p == "f_bw":
        return (f"{param} en los dos bordes (0 y 1): los dos ajustes del análisis no coinciden — en uno el pool de "
                f"{POOL_TXT['BW']} no aporta señal y en el otro se llevó toda la señal (sin {POOL_TXT['PW']} ni "
                f"{POOL_TXT['BM']}); la fracción de agua ligada no queda determinada por los datos")
    if p == "f_pw":
        return (f"{param} en los dos bordes (0 y 1): los dos ajustes del análisis no coinciden — en uno el pool de "
                f"{POOL_TXT['PW']} no aporta señal y en el otro se quedó con toda el agua que no es agua ligada "
                f"(sin {POOL_TXT['BM']}); la fracción de agua de poro no queda determinada por los datos")
    return f"{param} en los dos bordes: los dos ajustes del análisis no coinciden — la fracción no queda determinada"


def _lectura_de_tope(t: Dict[str, str], podados: Sequence[str]) -> str:
    """
    Qué dice una marca de límite, en palabras: qué pool se queda sin señal (las
    de fracciones) o que el valor es el borde y no una medida (las demás).

    «En alguno de los ajustes» porque las marcas se guardan UNIDAS de los dos
    ajustes del análisis (mínimos cuadrados y máxima verosimilitud): en una
    minoría corta el borde lo tocó uno y el valor publicado salió del otro.
    `podados` distingue el pool vacío que DECIDIÓ la poda del que el ajuste dejó
    en nada por sí solo.
    """
    if not t["limite"]:
        return f"{t['param']}: en el límite del rango de búsqueda — es el límite fijado en el análisis, no una medida"
    sin_senal = _pools_sin_senal(t)
    if t["param"].lower().startswith("f_") and sin_senal:
        unico = sin_senal[0] if len(sin_senal) == 1 else None
        causa = ("es la marca que deja la poda por parsimonia: esa fracción quedó fijada en 0 a propósito"
                 if unico and unico in podados else "el ajuste dejó ese pool vacío")
        if t["lado"] == "min" and unico:
            return (f"{t['param']} en el mínimo (0): en alguno de los ajustes el pool de {POOL_TXT[unico]} no aporta "
                    f"señal — {causa}. El T2* que se le asigna no describe nada")
        if unico == "BM":
            return (f"{t['param']} en el máximo (1): en alguno de los ajustes toda la señal que no es agua ligada fue "
                    f"al agua de poro (PW) y el pool de médula (BM) quedó sin señal — {causa}")
        return (f"{t['param']} en el máximo (1): en alguno de los ajustes el pool de agua ligada (BW) se llevó toda la "
                "señal — agua de poro (PW) y médula (BM) quedaron sin señal")
    pool = _pool_del_param(t["param"])
    return f"{_texto_tope(t)}{' — ' + POOL_TXT[pool] if pool else ''}: es el límite fijado en el análisis, no una medida"


def _texto_topes(caso: _Caso) -> List[str]:
    """
    Una línea por marca de límite, diciendo a qué pool afecta y por qué importa
    (espejo de `lecturasDeTopes` en la web). Una fracción en los dos bordes se
    lee UNA vez, donde apareció su primera marca, y no como dos avisos
    contradictorios.
    """
    sin_determinar = _fracciones_sin_determinar(caso.topes)
    dichas: set = set()
    out: List[str] = []
    for t in caso.topes:
        if t["param"] in sin_determinar:
            if t["param"] in dichas:
                continue
            dichas.add(t["param"])
            out.append("• " + _lectura_fraccion_sin_determinar(t["param"]) + ".")
            continue
        out.append("• " + _lectura_de_tope(t, caso.podados) + ".")
    return out


#: Umbrales del núcleo (`comparar_modelos_ic`): por debajo del primero los
#: modelos no se distinguen y gana el más simple; desde el segundo, evidencia fuerte.
UMBRAL_INDISTINGUIBLES = 2.0
UMBRAL_EVIDENCIA_FUERTE = 7.0


def _nivel_evidencia(delta: Any) -> Optional[str]:
    """«indistinguibles» / «moderada» / «fuerte»; None sin diferencia guardada."""
    d = _finito(delta)
    if d is None:
        return None
    a = abs(d)
    if a < UMBRAL_INDISTINGUIBLES:
        return "indistinguibles"
    return "moderada" if a < UMBRAL_EVIDENCIA_FUERTE else "fuerte"


def _veredicto_aicc(caso: _Caso) -> str:
    """
    Lo que dice el criterio de información, en un texto: el que guardó el
    análisis; en los antiguos (sin texto guardado — 4 127 de los 4 501 de la
    base—), el que se deduce de ΔAICc y del modelo recomendado, con la misma
    escala de evidencia con la que el núcleo lo escribe (espejo de
    `veredictoAicc` en la web).
    """
    texto = str(caso.doc.get("veredicto_modelos") or "").strip()
    if texto:
        return texto.rstrip(".") + "."
    delta = _finito(caso.doc.get("delta_aicc"))
    rec = str(caso.recomendado or "")
    if not rec or delta is None:
        return ""
    nivel = _nivel_evidencia(delta)
    evidencia = {"moderada": "evidencia moderada", "fuerte": "evidencia fuerte"}.get(nivel or "", "")
    if rec.startswith("2-Comp"):
        if delta < 0:
            # Con ΔAICc negativo el tricomponente ajusta un poco mejor, pero menos
            # de 2 unidades: no se distinguen y gana el más simple.
            return (f"Con ΔAICc = {_delta_aicc(delta)} a favor del tricomponente los modelos no se distinguen "
                    f"(diferencia menor que {_num(UMBRAL_INDISTINGUIBLES)}): gana el más simple, el bi-componente.")
        if nivel == "indistinguibles":
            return (f"Modelos indistinguibles (ΔAICc menor que {_num(UMBRAL_INDISTINGUIBLES)}): por parsimonia se "
                    "recomienda el bi-componente.")
        return (f"El criterio de información recomienda el bi-componente (ΔAICc = {_delta_aicc(delta)} a su favor): "
                f"{evidencia}.")
    if rec.startswith("3-Comp"):
        if delta > 0:
            return (f"El criterio de información recomienda el tricomponente; con ΔAICc = {_delta_aicc(delta)} a favor "
                    f"del bi-componente los modelos no se distinguen (diferencia menor que "
                    f"{_num(UMBRAL_INDISTINGUIBLES)}).")
        # La evidencia sólo si la hay: un documento inconsistente (tricomponente
        # recomendado por menos de 2) no deja un hueco donde iría.
        cierre = f": {evidencia}" if evidencia else ""
        return (f"El criterio de información recomienda el tricomponente (ΔAICc = {_delta_aicc(-delta)} a su favor)"
                f"{cierre}.")
    return ""


def _notas_ajuste(caso: _Caso) -> List[str]:
    """Avisos del ajuste: (título, texto, color). Van ANTES que los números."""
    doc = caso.doc
    avisos: List[Tuple[str, str, str]] = []
    lineas = _texto_topes(caso)
    if doc.get("serie_monotona") is False:
        aviso = doc.get("aviso_decaimiento") or ""
        lineas.append(f"• La serie de señal no decrece de forma monótona{(': ' + aviso) if aviso else '.'}")
    if caso.fiable is False:
        titulo = "Ajuste NO fiable — parámetros en el límite del rango de búsqueda"
        if doc.get("motivos_fiabilidad"):
            titulo = "Ajuste NO fiable"
            lineas.extend("- " + reason for reason in doc["motivos_fiabilidad"])
        elif not lineas:
            lineas.append("• El ajuste quedó marcado como no fiable, sin detalle guardado de la causa.")
        elif doc.get("serie_monotona") is False and not caso.topes:
            titulo = "Ajuste NO fiable — la serie no es un decaimiento"
        avisos.append((titulo, "\n".join(lineas), NARANJO))
    elif caso.fiable is True:
        extra = " y ningún parámetro en el límite" if doc.get("serie_monotona") is not False else ""
        avisos.append(("Ajuste fiable", f"El ajuste convergió{extra}. Aun así, los T2* son estimaciones: "
                                        "su incertidumbre es la columna «± 1σ» de la tabla.", VERDE))

    if caso.recomendado and str(caso.recomendado).startswith("2-Comp"):
        w, bm = doc.get("t2_w_us"), doc.get("t2_bm_2comp_us")
        texto = _veredicto_aicc(caso) or "El criterio de información recomienda el bi-componente."
        if w is not None and bm is not None:
            texto += (f"\nEl modelo recomendado es el bi-componente: agua con T2* = {_ms(w)} ms y médula con "
                      f"T2* = {_ms(bm)} ms. Los T2* de agua ligada y de poro de la tabla son la descomposición "
                      f"en tres pools: el criterio dice que los datos no la respaldan.")
        avisos.append(("Los datos no respaldan tres pools (criterio de información AICc)", texto, AZUL))
    return avisos


def _texto_supuestos(caso: _Caso) -> str:
    """Con qué bandas y con qué médula se ajustó: lo que cambia entre dos
    análisis del mismo sujeto y sin esto queda fuera del informe."""
    doc, pr = caso.doc, caso.priors
    optim = _texto_optimizador(caso)
    lineas: List[str] = []
    if caso.hay_tricomp:
        libre = pr.get("modo_bandas_t2") == "libre"
        ancla = _finito(pr.get("t2_bm_fijo_us"))
        if libre:
            lineas.append(
                "Bandas libres: los T2* de agua ligada y de poro se buscaron en "
                f"{_texto_rango(pr.get('t2_libre_suelo_us'), pr.get('t2_libre_techo_us'), lambda x: _ms(x, 3) + ' ms')}."
            )
        elif _finito(pr.get("t2_bw_pw_split_us")) is not None:
            lineas.append(
                f"Bandas contiguas: agua ligada hasta la frontera de {_ms(pr['t2_bw_pw_split_us'], 1)} ms "
                "y agua de poro por encima de ella, hasta el techo derivado (frontera × factor del techo)."
            )
        medula = _lectura_medula(caso)
        if caso.congelado:
            valor = _finito(doc.get("t2_bm_ancla_us"))
            if valor is None:
                valor = ancla if ancla is not None else _finito(doc.get("t2_bm_us"))
            if medula["medida"]:
                cual = "ancla medida en la ROI de médula"
            elif medula["declarada"]:
                cual = "ancla fija declarada"
            else:
                # Congelado sin origen registrado: no se le atribuye a nadie.
                cual = "ancla"
            lineas.append(
                f"T2* de médula CONGELADO en {_ms(valor, 1)} ms ({cual}): no se ajustó en este análisis "
                "— quedan 5 parámetros libres."
            )
        elif medula["origen"] == "roi_medula":
            ventana = _finito(pr.get("ventana_prior_relativa"))
            lineas.append(
                "T2* de médula acotado alrededor del valor medido en la ROI de médula"
                + (f" (ventana ± {_num(ventana * 100, 0)} %)" if ventana is not None else "") + "."
            )
        elif libre:
            lineas.append("T2* de médula ajustado libre dentro del mismo rango.")
        else:
            lineas.append("T2* de médula ajustado dentro de su rango fisiológico.")
    else:
        lineas.append(f"Ajuste mono-exponencial sobre la ROI de {caso.tejido_txt}.")
    if optim != "—":
        lineas[0] += f"  Optimización por {optim}."
    return "\n".join(lineas)


def _notas_del_ajuste(caso: _Caso, marcas: Sequence[str] = ()) -> List[str]:
    notas = [
        "S/S₀: señal de la ROI de tejido normalizada por su primer eco. La intensidad de RM es arbitraria "
        "(unidades del escáner): entre análisis sólo se comparan proporciones y T2*.",
        "Las curvas son los modelos ajustados evaluados en "
        f"{len(caso.te_fit) or '—'} puntos, con la corrección por el piso de ruido que usa el propio ajuste. "
        "El eje de TE es logarítmico cuando los ecos cruzan décadas: en escala lineal los primeros quedarían aplastados.",
    ]
    if caso.hay_tricomp:
        notas.append(
            "«Señal (%)»: fracción de cada pool sobre la señal total de la ROI (BW y PW se guardan como % del agua "
            "cortical; aquí van sobre el total, para que sumen 100 %). «± 1σ»: desviación estándar del T2*; vacía "
            "si el ajuste no la calculó."
        )
        if marcas:
            notas.append("Marcas de «Lectura»: " + "; ".join(_MARCAS_LECTURA[m] for m in marcas) + ".")
    if caso.piso is not None and caso.senal and caso.senal[0]:
        notas.append(f"Línea roja discontinua: piso de ruido, la magnitud media con señal nula ({_pct(caso.piso / caso.senal[0] * 100)} de S₀).")
    if str(caso.leido).startswith("PNG"):
        notas.append(
            "Este análisis se hizo sobre PNG, que llevan el realce de contraste por eco de la reconstrucción: "
            "el decaimiento sale aplanado y los T2* largos, sobreestimados. Reconstruir para generar numpy/ y "
            "repetir el análisis."
        )
    return notas


def _notas_de_ecos(caso: _Caso) -> List[str]:
    filas = caso.filas_eco
    notas = [
        "SNR (dB) = 20·log10(señal media de la ROI de tejido / STD de la ROI de ruido), eco a eco. Franjas del "
        "gráfico: rojo por debajo de 15 dB, ámbar 15–20, verde claro 20–25, verde desde 25 —las mismas que en la "
        "interfaz—.",
        "«STD ROI ruido» y «Media ROI ruido»: desviación estándar y media de la ROI de ruido en cada eco, tal como las "
        "dejó el extractor. El ajuste no las toma eco a eco: con la media y la STD de toda la serie estima una sola σ "
        "de ruido"
        + (f" y un solo N = {_num(caso.n_coils, 1)}" if caso.n_coils is not None else "")
        + " —las de la tabla «Ruido del ajuste»—; el piso de ruido es la magnitud media con señal nula. Las magnitudes "
        "de señal van escaladas por potencias de diez (×10⁻⁵…): son unidades arbitrarias del escáner.",
    ]
    if not any((f["desv"] or 0) > 0 for f in filas):
        notas.append("La dispersión dentro de la ROI no quedó guardada en este análisis (columna «± σ ROI» omitida).")
    if not caso.hay_medula:
        notas.append(
            "Este análisis no tiene ROI de médula: no hay señal de médula por eco"
            + (" (guardó un 0 en todos los ecos; columna «Médula» omitida)."
               if any(f["medula"] is not None for f in filas) else ".")
        )
    return notas


# ── Tablas de resultados ──────────────────────────────────────────────────────

_COLS_METRICAS = ["Modelo", "Pool", "T2* (ms)", "± 1σ (ms)", "Señal (%)", "R²", "RMSE rel.", "Lectura"]
_ANCHOS_METRICAS = [1.85, 1.4, 0.72, 0.8, 0.75, 0.65, 0.78, 2.38]

#: Marcas de la columna «Lectura» y lo que significa cada una: la tabla las
#: abrevia para que no se parta entre dos páginas, las notas las explican.
_MARCAS_LECTURA: Dict[str, str] = {
    "podado": "podado: fracción fijada en 0 por parsimonia",
    "vacio": f"vacío: menos de {_num(POOL_VACIO_PCT, 1)} % de la señal; su T2* no es medible",
    "congelado": "congelado: fijado en el ancla, sin ajuste",
    "tope": "en el límite: en el borde de su rango de búsqueda",
    "sin determinar": ("sin determinar: la fracción tocó los dos bordes (0 y 1) y los dos ajustes del análisis no "
                       "coinciden; la fracción del pool no queda determinada por los datos"),
    "sigma": "±1σ > T2*: el ajuste no lo restringe",
}


def _relativo(v: Any, base: Optional[float]) -> Optional[float]:
    """RMSE relativo a la señal del primer eco, en % (la intensidad es arbitraria)."""
    f, b = _finito(v), _finito(base)
    return f / b * 100.0 if f is not None and b else None


def _lectura_de_pool(m: Dict[str, Any], pool: str, caso: _Caso) -> Tuple[str, List[str]]:
    """
    (texto de la columna «Lectura», marcas que trae) de un pool del tricomponente.

    Espejo de `lecturaDePool` en la web, en el mismo orden: podado → vacío →
    congelado → en el límite → sin determinar → ±1σ > T2*. La marca de límite se
    atribuye por el pool al que AFECTA (`_pools_del_tope`), no por el nombre del
    parámetro: `f_pw@max(1)` es la médula sin señal. Y la fracción del propio
    pool que tocó los dos bordes no se imprime como dos topes contradictorios:
    se lee una vez, como «sin determinar».
    """
    marcas: List[str] = []
    frac = _finito(m.get("fraccion_pct"))
    if pool in caso.podados:
        marcas.append("podado")
    elif frac is not None and frac < POOL_VACIO_PCT:
        marcas.append("vacio")
    if m.get("t2_congelado"):
        marcas.append("congelado")
    propia = next((p for p in _fracciones_sin_determinar(caso.topes) if _pool_del_param(p) == pool), None)
    topes = [t for t in caso.topes if pool in _pools_del_tope(t) and t["param"] != propia]
    if topes:
        # «En el límite», como en la web; con más de dos, la marca sola (la
        # explican las notas).
        marcas.append("en el límite: " + ", ".join(_texto_tope(t) for t in topes[:2]) if len(topes) <= 2 else "en el límite")
    if propia:
        marcas.append(f"sin determinar: {propia} en los dos bordes (0 y 1)")
    t2, std = _finito(m.get("t2_us")), _finito(m.get("t2_std_us"))
    if std is not None and t2 is not None and t2 > 0 and std > t2:
        marcas.append("±1σ > T2*")
    claves = ["tope" if m_.startswith("en el límite") else "sigma" if m_.startswith("±")
              else "sin determinar" if m_.startswith("sin determinar") else m_ for m_ in marcas]
    return " · ".join(marcas), claves


def _filas_metricas(caso: _Caso) -> Tuple[List[List[Any]], List[str]]:
    """
    (filas, marcas de «Lectura» que aparecen). Una fila por pool y por modelo:
    el tricomponente con sus dos optimizadores (LSQ y MLE), el bi-componente de
    referencia y, en tejidos no corticales, el mono-exponencial. R² y RMSE van
    una vez por modelo (son del ajuste completo).
    """
    filas: List[List[Any]] = []
    marcas: List[str] = []
    s0 = caso.senal[0] if caso.senal else None
    m0 = caso.m0

    def grupo(nombre_modelo: str, opt: str, pools: Sequence[Tuple[str, str]], base: Optional[float],
              principal: bool = False, color: str = TEXTO) -> None:
        """`principal`: en negrita (es el ajuste que publica el análisis);
        `color`: verde azulado cuando el AICc lo recomienda."""
        presentes = [(sub, txt) for sub, txt in pools if caso.metrica(opt, sub)]
        for k, (sub, txt) in enumerate(presentes):
            m = caso.metrica(opt, sub) or {}
            t2, std = _finito(m.get("t2_us")), _finito(m.get("t2_std_us"))
            frac = _finito(m.get("fraccion_pct"))
            if opt in ("LSQ", "MLE") and sub in ("Short", "Long"):
                frac = _frac_agua_sobre_total(frac, _finito((caso.metrica(opt, "BM") or {}).get("fraccion_pct")))
            lectura, claves = ("", [])
            if opt in ("LSQ", "MLE"):
                lectura, claves = _lectura_de_pool(m, {"Short": "BW", "Long": "PW", "BM": "BM"}.get(sub, ""), caso)
            marcas.extend(c for c in claves if c not in marcas)
            filas.append([
                {"t": nombre_modelo, "b": principal, "c": color} if k == 0 else "",
                txt,
                _ms(t2), _ms(std) if std is not None else "—",
                _pct(frac), _num(m.get("r2"), 4) if k == 0 else "",
                _pct(_relativo(m.get("rmse"), base), 2) if k == 0 else "",
                {"t": lectura, "c": GRIS},
            ])

    if caso.hay_tricomp:
        tres = [("Short", "Agua ligada (BW)"), ("Long", "Agua de poro (PW)"), ("BM", "Médula (BM)")]
        rec = str(caso.recomendado or "")
        # Con ★, el que recomienda el AICc: el bi-componente o —el que compitió
        # por él— el tricomponente por mínimos cuadrados.
        rec_3, es_rec = rec.startswith("3-Comp"), rec.startswith("2-Comp")
        grupo("3-Comp · LSQ" + (" ★ recomendado" if rec_3 else ""), "LSQ", tres, s0,
              principal=not caso.hay_mle, color=TEAL if rec_3 else TEXTO)
        if caso.hay_mle:
            grupo("3-Comp · MLE", "MLE", tres, s0, principal=True)
        grupo("2-Comp ★ recomendado" if es_rec else "2-Comp — referencia", "2C",
              [("Water", "Agua (un pool)"), ("BM", "Médula (BM)")], s0, color=TEAL if es_rec else TEXTO)
    # El mono-exponencial deja dos ajustes (mínimos cuadrados y máxima
    # verosimilitud): uno va en cada fila, en negrita el que publica el análisis.
    monos = [(sub, corto) for sub, corto in (("ls", "LS"), ("mle", "MLE")) if caso.metrica("MONO", sub)]
    if monos:
        principal = "mle" if caso.hay_mle else "ls"
        for sub, corto in monos:
            grupo("Mono-exponencial · " + corto, "MONO", [(sub, caso.tejido_txt.capitalize())], s0,
                  principal=not caso.hay_tricomp and sub == principal)
    elif not caso.hay_tricomp and _finito(caso.doc.get("t2_medula_us")) is not None:
        # Análisis antiguo sin gráfico guardado: lo que quedó en el documento.
        filas.append([{"t": "Mono-exponencial", "b": True}, caso.tejido_txt.capitalize(),
                      _ms(caso.doc.get("t2_medula_us")), "—",
                      "—", _num(caso.doc.get("r2_medula"), 4), "—", {"t": "", "c": GRIS}])
    for sub, txt in (("mono", "mono-exponencial"), ("bicomp", "bi-componente")):
        if caso.metrica("MD", sub):
            grupo("Ancla de médula", "MD", [(sub, txt)], m0)
    return filas, marcas


def _leyenda_metricas(caso: _Caso) -> str:
    """Cómo leer la tabla de métricas (una línea, entre los gráficos y la tabla)."""
    partes = ["★ recomendado por AICc"] if caso.recomendado else []
    partes.append("negrita: ajuste principal")
    if caso.grupos["LSQ"]:
        partes.append("LSQ: mínimos cuadrados")
    elif caso.grupos["MONO"].get("ls"):
        partes.append("LS: mínimos cuadrados")
    if caso.hay_mle:
        partes.append("MLE: máxima verosimilitud (ruido Rician)")
    return "  ·  ".join(partes) + "."


def _filas_indices(caso: _Caso) -> Tuple[List[List[str]], List[str]]:
    """(filas, notas): porosidad —directa desde las amplitudes— y PI clásico dual-eco."""
    filas: List[List[str]] = []
    notas: List[str] = []
    if caso.hay_tricomp:
        sin_calcular: List[str] = []
        for opt in ("LSQ", "MLE"):
            if caso.metrica(opt, "Short") is None and caso.metrica(opt, "Long") is None:
                continue
            p = _porosidad(caso.metrica(opt, "Short"), caso.metrica(opt, "Long"))
            filas.append([
                f"Porosidad · {opt}", f"{_pct(p, 2)}" if p is not None else "sin calcular",
                "S_short / (S_short + S_long) · 100, directa desde las amplitudes del ajuste",
            ])
            if p is None:
                sin_calcular.append(opt)
        if sin_calcular:
            # Una sola viñeta para los dos ajustes: decían lo mismo.
            notas.append(
                f"Porosidad «sin calcular» ({' y '.join(sin_calcular)}): uno de los dos pools de agua quedó con "
                f"menos de {_num(POOL_VACIO_PCT, 1)} % de la señal. El cociente describiría el hueco del ajuste, "
                "no el hueso."
            )
    doc = caso.doc
    pi = pi_clasico_de_arrays(
        doc.get("datos_te_us"), doc.get("datos_promedio_tejido"),
        _finito(doc.get("te_corto_efectivo_us")) or TE_CORTO_CANONICO_US,
        _finito(doc.get("te_largo_efectivo_us")) or TE_LARGO_CANONICO_US,
    )
    if pi:
        filas.append([
            "PI clásico dual-eco", f"{_pct(pi.get('pi'), 2)}",
            f"S(TE largo) / S(TE corto) · 100, con los ecos en-fase de la rejilla: {_us(pi['te_corto'])} y {_us(pi['te_largo'])}.",
        ])
    fbm = _finito(doc.get("fraccion_bm"))
    if fbm is not None:
        filas.append(["Señal de médula (BM)", _pct(fbm),
                      "Pool de médula sobre la señal total de la ROI de tejido, en el ajuste principal."])
    return filas, notas


def _t2_bicomp(caso: "_Caso") -> Tuple[Any, Any]:
    """T2* del agua y de la médula según el bi-componente: los del documento y,
    si no los lleva, los de su curva en el gráfico. None si nunca se guardaron."""
    doc = caso.doc
    agua = doc.get("t2_w_us")
    medula = doc.get("t2_bm_2comp_us")
    if _finito(agua) is None:
        agua = (caso.metrica("2C", "Water") or {}).get("t2_us")
    if _finito(medula) is None:
        medula = (caso.metrica("2C", "BM") or {}).get("t2_us")
    return agua, medula


def _bicomp_sin_guardar(caso: "_Caso") -> bool:
    """El bi-componente compitió por AICc, pero no dejó T2* guardados: pasa en
    los análisis anteriores a la versión que guarda su referencia."""
    agua, medula = _t2_bicomp(caso)
    compitio = (bool(caso.metrica("2C", "Water")) or _finito(caso.doc.get("delta_aicc")) is not None
                or str(caso.recomendado or "").startswith("2-Comp"))
    return compitio and _finito(agua) is None and _finito(medula) is None


def _filas_comparacion(caso: _Caso) -> Tuple[List[List[Any]], str]:
    """
    (filas, texto del veredicto): los modelos que compitieron por AICc. En
    negrita el ajuste principal (MLE si corrió); en verde azulado con ★, el que
    recomienda el criterio — las dos cosas no tienen que coincidir: con ΔAICc
    menor que 2 los modelos no se distinguen y gana el más simple. Con un solo
    modelo no hay comparación que hacer: la sección se omite.
    """
    doc = caso.doc
    delta = _finito(doc.get("delta_aicc"))
    rec = str(caso.recomendado or "")
    filas: List[List[Any]] = []
    s0 = caso.senal[0] if caso.senal else None
    if caso.hay_tricomp:
        lsq = caso.metrica("LSQ", "Short") or {}
        tres = "agua ligada + agua de poro + médula"
        rec_3 = rec.startswith("3-Comp")
        # ΔAICc = AICc(3-Comp) − AICc(2-Comp), comparado entre los ajustes por
        # mínimos cuadrados: 0 para el de AICc menor, la diferencia para el otro.
        filas += [[
            {"t": "3-Comp · LSQ" + ("  ★ recomendado" if rec_3 else ""), "c": TEAL if rec_3 else TEXTO,
             "b": not caso.hay_mle}, tres,
            " · ".join(_ms((caso.metrica("LSQ", s) or {}).get("t2_us")) for s in ("Short", "Long", "BM")),
            _num(lsq.get("r2"), 4), _pct(_relativo(lsq.get("rmse"), s0), 2),
            "—" if delta is None else "0" if delta < 0 else _delta_aicc(delta),
        ]]
        if caso.hay_mle:
            filas.append([
                {"t": "3-Comp · MLE", "b": True}, tres,
                " · ".join(_ms(x) for x in (doc.get("t2_bw_us"), doc.get("t2_pw_us"), doc.get("t2_bm_us"))),
                _num(doc.get("r2_ajuste"), 4), _pct(_relativo(doc.get("rmse"), s0), 2), "—",
            ])
    # El bi-componente compitió si dejó su curva, su ΔAICc o la recomendación.
    if caso.metrica("2C", "Water") or delta is not None or rec.startswith("2-Comp"):
        dos = caso.metrica("2C", "Water") or {}
        rec_2 = rec.startswith("2-Comp")
        agua, medula = _t2_bicomp(caso)
        t2_txt: Any = (" · ".join(_ms(x) for x in (agua, medula))
                       if _finito(agua) is not None or _finito(medula) is not None
                       else {"t": "no guardado", "c": GRIS})
        r2 = dos.get("r2") if _finito(dos.get("r2")) is not None else doc.get("r2_bicomp")
        filas.append([
            {"t": "2-Comp" + ("  ★ recomendado" if rec_2 else " — referencia"), "c": TEAL if rec_2 else TEXTO},
            "agua (un pool) + médula", t2_txt,
            _num(r2, 4), _pct(_relativo(dos.get("rmse"), s0), 2),
            "—" if delta is None else "0" if not (delta < 0) else _delta_aicc(-delta),
        ])
    # El mono-exponencial no compite por AICc: entra como referencia sólo cuando
    # hay otro modelo con el que compararlo.
    for sub, corto in (("ls", "LS"), ("mle", "MLE")):
        mono = caso.metrica("MONO", sub)
        if mono and filas:
            filas.append([f"Mono-exp · {corto}", "un solo T2*", _ms(mono.get("t2_us")), _num(mono.get("r2"), 4),
                          _pct(_relativo(mono.get("rmse"), s0), 2), "—"])
    if len(filas) < 2:
        return [], ""
    if delta is None:
        return filas, ("Este análisis no guardó la diferencia de AICc entre los modelos: "
                       "compárense por R² y por RMSE relativo.")
    veredicto = _veredicto_aicc(caso)
    # La escala es la del núcleo (`comparar_modelos_ic`): decía «desde 10» y el
    # código cuenta evidencia fuerte desde 7.
    regla = (f"Regla: ΔAICc menor que {_num(UMBRAL_INDISTINGUIBLES)}, los modelos no se distinguen y gana el más "
             f"simple; entre {_num(UMBRAL_INDISTINGUIBLES)} y {_num(UMBRAL_EVIDENCIA_FUERTE)}, evidencia moderada; "
             f"desde {_num(UMBRAL_EVIDENCIA_FUERTE)}, evidencia fuerte.")
    return filas, (veredicto + "  " if veredicto else "") + regla


_COLS_COMPARACION = ["Modelo", "Qué ajusta", "T2* (ms)", "R²", "RMSE rel.", "ΔAICc"]
_ANCHOS_COMPARACION = [1.7, 2.3, 1.55, 0.6, 0.75, 0.65]


def _leyenda_comparacion(caso: _Caso) -> str:
    partes = ["En negrita, el ajuste principal del análisis; con ★, el que recomienda el criterio de información",
              "T2* en el orden de los pools de la columna anterior",
              "ΔAICc = AICc del modelo − AICc del de menor AICc; «—» donde el modelo no compitió por este criterio"]
    if caso.grupos["LSQ"] and caso.grupos["MLE"]:
        partes.insert(1, "LSQ = mínimos cuadrados · MLE = máxima verosimilitud con ruido Rician")
    if _bicomp_sin_guardar(caso):
        partes.append("«No guardado»: de este análisis sólo quedó la diferencia de AICc del bi-componente; sus "
                      "T2*, su R² y su RMSE no se guardaron. Para tenerlos hay que repetir el análisis, que ya los guarda")
    return "; ".join(partes) + "."


# ── Priors ────────────────────────────────────────────────────────────────────

#: Priors que el ajuste NO consulta en bandas libres (los anula el propio modelo).
_ANULADOS_EN_LIBRE = {"t2_bw_pw_split_us", "t2_bw_suelo_us", "t2_pw_techo_factor",
                      "t2_pw_techo_us", "ventana_prior_relativa"}


def _filas_priors(caso: _Caso) -> Tuple[List[List[Any]], List[Tuple[str, List[str]]]]:
    """
    (priors que actuaron, priors que no). Los primeros, con su valor y lo que
    hacen en el ajuste. Los segundos —guardados en el análisis pero no
    consultados— van aparte, con su valor y el motivo: imprimirlos igual sin
    aclararlo sugeriría que moverlos cambia algo, y omitirlos los volvería
    invisibles.
    """
    pr, doc = caso.priors, caso.doc
    if not pr:
        return [], []
    libre = pr.get("modo_bandas_t2") == "libre"
    # Ancla declarada a mano: viaja en `t2_bm_fijo_us`. Con ancla medida queda en None.
    ancla = _finito(pr.get("t2_bm_fijo_us")) is not None
    # El ajuste se pidió con ancla medida en la ROI. Se lee de los priors —lo
    # que se pidió— antes que del documento, que en el modo híbrido (bandas
    # libres más ancla medida congelada) anota «libre»: el informe contaba la
    # ventana y el «congelar» como «no aplica» en un ajuste que sí los usó.
    con_ancla_medida = (_lectura_medula(caso)["origen"] == "roi_medula"
                        or doc.get("modelo_prior_medula") is not None)
    # El rango fisiológico recorta el ancla MEDIDA antes del ajuste —también en
    # el híbrido, si se pidió congelar— y es el límite de T2* de médula cuando no
    # hay ancla. No se consulta con ancla declarada (se valida contra su rango
    # de edición) ni en bandas libres sin ancla medida.
    mide_ancla = pr.get("origen_t2_bm") == "roi_medula" and (not libre or pr.get("congelar_ancla_medida") is True)

    def estado(clave: str) -> str:
        """'' si el prior actúa; si no, el motivo."""
        if clave in ("t2_libre_suelo_us", "t2_libre_techo_us") and not libre:
            return "No aplica: modo de bandas contiguas"
        if clave in ("ventana_prior_relativa", "congelar_ancla_medida") and not con_ancla_medida:
            return "No aplica: sólo con ancla medida en la ROI"
        if clave == "congelar_ancla_medida" and pr.get("congelar_ancla_medida") is True and not caso.congelado:
            # Se pidió con ancla medida y el T2* de médula no quedó fijo: el núcleo
            # sólo congela un ancla que salió del bi-componente; con cualquiera
            # otra corre con la ventana (o libre) y lo deja dicho en
            # `aviso_prior_medula`.
            return "Pedido, pero no aplicó en este ajuste: el ancla no salió del bi-componente"
        if clave == "ventana_prior_relativa" and caso.congelado:
            return "No consultado en este ajuste: el ancla quedó congelada"
        if clave in _ANULADOS_EN_LIBRE and libre:
            return "Anulados por el modo de bandas libres"
        if clave == "t2_bm_rango_fisiologico_us" and (ancla or (libre and not mide_ancla)):
            return "No consultado en este ajuste"
        if clave.startswith("t2_mono_") and caso.es_cortical:
            return "No aplica: análisis cortical"
        if clave == "t2_bw_pw_split_rango_edicion_us":
            return "No entra en el ajuste"
        # En un ajuste mono-exponencial las bandas y el ancla de médula no se
        # consultan: se listan aparte en vez de sugerir que actuaron.
        return "" if clave.startswith("t2_mono_") or caso.hay_tricomp else "No aplica: ajuste mono-exponencial"

    def rango_ms(v: Any) -> str:
        if isinstance(v, (list, tuple)) and len(v) == 2 and _finito(v[0]) is not None and _finito(v[1]) is not None:
            return f"{_ms(v[0], 1)} – {_ms(v[1], 1)} ms"
        return "—"

    def rango_us(v: Any) -> str:
        if isinstance(v, (list, tuple)) and len(v) == 2 and _finito(v[0]) is not None and _finito(v[1]) is not None:
            return f"{_us(v[0])} – {_us(v[1])}"
        return "—"

    def factor(v: Any) -> str:
        f = _finito(v)
        return "—" if f is None else f"{f:g} ×"

    def ventana(v: Any) -> str:
        f = _finito(v)
        return "—" if f is None else f"± {_num(f * 100, 0)} %"

    def con_unidad(unidad: str, dec: int = 0):
        def f(v: Any) -> str:
            x = _finito(v)
            return "—" if x is None else f"{_num(x, dec)} {unidad}".strip()
        return f

    def en_ms(dec: int):
        """Los priors de T2* viajan en µs; se publican en ms, como los resultados."""
        def f(v: Any) -> str:
            return "—" if _finito(v) is None else f"{_ms(v, dec)} ms"
        return f

    specs: List[Tuple[str, str, Any, str]] = [
        ("modo_bandas_t2", "Modo de bandas", lambda v: {"libre": "libre", "contiguas": "contiguas"}.get(v, _texto(v)),
         "En «libre» los T2* de agua buscan en un rango único y las bandas contiguas se anulan; en "
         "«contiguas» rigen la frontera y el techo derivado."),
        ("t2_libre_suelo_us", "Suelo del rango libre", _us,
         "Límite inferior compartido por los T2* de agua. El defecto (30 µs) es el primer eco: por debajo ya decayó antes de medirse."),
        ("t2_libre_techo_us", "Techo del rango libre", en_ms(1),
         "Límite superior compartido. Un T2* pegado aquí («en el máximo») es el borde del espacio buscado, no una medida."),
        ("t2_bm_fijo_us", "T2* de médula (ancla)", en_ms(3),
         "Congela el componente de médula en este T2* (5 parámetros libres en vez de 6). Subirlo o bajarlo cambia "
         "cuánta señal tardía se atribuye a médula."),
        ("t2_bm_rango_fisiologico_us", "Rango de médula (fisiológico)", rango_ms,
         "Banda donde un T2* se considera médula; respalda los límites de T2* de médula cuando no hay ancla."),
        ("t2_bw_pw_split_us", "Frontera agua ligada / poro", en_ms(2),
         "A la vez el TECHO del pool ultracorto y el SUELO del pool largo. El prior más influyente: si el T2* corto "
         "real queda por encima, el ajuste lo clava aquí."),
        ("t2_bw_suelo_us", "Suelo del pool ultracorto", _us,
         "Límite inferior permitido para el agua ligada. Por debajo el componente decae antes del primer eco y no es medible."),
        ("t2_pw_techo_factor", "Factor del techo del pool largo", factor,
         "El techo del agua de poro es la frontera × este factor (o el suelo de médula, si es mayor)."),
        ("t2_pw_techo_us", "Tope explícito del pool largo", en_ms(1),
         "Techo directo para el pool largo: sólo puede levantarlo, nunca abre huecos. Con 0 queda desactivado."),
        ("ventana_prior_relativa", "Ventana del prior de médula", ventana,
         "Con ancla medida en la ROI: cuánta libertad tiene T2* de médula alrededor del valor medido."),
        ("congelar_ancla_medida", "Congelar el ancla medida", _si_no,
         "Con ancla medida en la ROI: fija T2* de médula en el valor del bi-componente en vez de darle una ventana."),
        ("t2_bw_pw_split_rango_edicion_us", "Rango de edición de la frontera", rango_us,
         "Sólo acota lo que se puede teclear de la frontera en el panel de priors."),
        ("delta_f_hz", "Desplazamiento agua-grasa", con_unidad("Hz"),
         "Velocidad de oscilación del término de médula. No es un parámetro de ajuste: sale de la física a 0,55 T."),
        ("t2_mono_factor_techo", "Mono: factor del techo", factor,
         "Techo del ajuste mono-exponencial: este factor × el último eco."),
        ("t2_mono_factor_suelo", "Mono: factor del suelo", factor,
         "Suelo del ajuste mono-exponencial: este factor × el primer eco."),
        ("t2_mono_techo_absoluto_us", "Mono: tope absoluto", en_ms(0),
         "Cota de cordura del techo del mono aunque el último eco sea disparatado."),
    ]
    filas: List[List[Any]] = []
    fuera: List[Tuple[str, List[str]]] = []

    def apartar(motivo: str, item: str) -> None:
        for motivo_i, items in fuera:
            if motivo_i == motivo:
                items.append(item)
                return
        fuera.append((motivo, [item]))

    for clave, etiqueta, fmt, nota in specs:
        if clave not in pr or pr.get(clave) is None:
            continue
        if clave.startswith("t2_mono_") and caso.es_cortical:
            continue
        try:
            valor = fmt(pr.get(clave))
        except Exception:  # noqa: BLE001 — un valor raro no tumba el informe
            valor = _texto(pr.get(clave))
        est = estado(clave)
        if est:
            # La inicial sólo baja si la etiqueta no arranca en sigla (T2*, IMC).
            minuscula = etiqueta[0].lower() + etiqueta[1:] if len(etiqueta) > 1 and (etiqueta[1].islower() or etiqueta[1] == " ") else etiqueta
            apartar(est, f"{minuscula} ({valor})")
        else:
            filas.append([etiqueta, valor, {"t": nota, "c": GRIS}])
    return filas, fuera


def _notas_priors_fuera(fuera: Sequence[Tuple[str, List[str]]]) -> List[str]:
    """Una viñeta por motivo, con cada prior y su valor."""
    return [f"{motivo}: " + " · ".join(items) + "." for motivo, items in fuera]


def _lectura_medula(caso: _Caso) -> Dict[str, Any]:
    """
    De dónde salió el T2* de médula (espejo de `lecturaMedula` en la web):
    `congelado`; el `origen` —roi_medula, libre, fijo o None—; si hubo `medida`
    en la ROI; y el `texto` que lo dice.

    El origen se lee de los priors —lo que se pidió— antes que del documento,
    que en el modo híbrido anota «libre» aunque el T2* de médula esté fijo. El
    valor solo no lo dice: «T2* de médula = 21,9 ms» es la medida del
    bi-componente de la ROI cuando el ajuste la congeló, un valor declarado a
    mano cuando el ancla es fija, o un número sin respaldo cuando el pool no
    tiene señal.
    """
    doc, pr = caso.doc, caso.priors
    congelado = caso.congelado
    pedido, guardado = pr.get("origen_t2_bm"), doc.get("origen_t2_bm")
    # Lo que se pidió manda sobre lo que anota el documento.
    origen = next((o for o in (pedido, guardado) if o in ("roi_medula", "libre", "fijo")), None)
    # Con el ancla declarada el ajuste no mide la ROI de médula (el núcleo lo
    # salta), así que una medida guardada no sería el ancla: declarada manda.
    declarada = origen == "fijo"
    medida = (not declarada) and (origen == "roi_medula" or doc.get("modelo_prior_medula") is not None
                                  or doc.get("t2_medula_medido_us") is not None)
    ventana = _finito(pr.get("ventana_prior_relativa"))
    con_ventana = f" (ventana ± {_num(ventana * 100, 0)} %)" if ventana is not None else ""
    if congelado and medida:
        texto = "congelado en el ancla medida en la ROI de médula del propio sujeto — no se ajustó"
    elif congelado and declarada:
        texto = "congelado en el ancla fija declarada antes de ajustar — no se ajustó"
    elif congelado:
        # Congelado sin origen registrado: no se le atribuye a nadie.
        texto = "congelado en el ancla — no se ajustó"
    elif origen == "roi_medula":
        texto = f"ajustado alrededor del valor medido en la ROI de médula del propio sujeto{con_ventana}"
    elif origen == "libre":
        texto = "ajustado libre, sin ancla"
    else:
        texto = "sin origen registrado"
    return {"congelado": congelado, "origen": origen, "declarada": declarada,
            "medida": medida, "texto": texto}


def _filas_ancla(caso: _Caso) -> List[List[Any]]:
    """
    De dónde salió el T2* de médula: congelado en un ancla declarado o en la
    medida de la ROI del propio sujeto, ajustado alrededor de esa medida, o libre.
    """
    doc = caso.doc
    medula = _lectura_medula(caso)
    filas: List[List[Any]] = [["Origen del T2* de médula", medula["texto"]]]
    ancla = _finito(doc.get("t2_bm_ancla_us"))
    if ancla is None and caso.congelado:
        # Sin el ancla en el documento queda la declarada, que viaja en los priors.
        ancla = _finito(caso.priors.get("t2_bm_fijo_us"))
    if ancla is not None:
        filas.append(["Ancla de T2* de médula", f"{_ms(ancla, 2)} ms"
                      + ("  —  congelada: no se ajustó (5 parámetros libres)" if caso.congelado else "")])
    modelo = doc.get("modelo_prior_medula")
    if modelo:
        filas += [
            ["Ancla medida — modelo",
             "bi-componente: agua de médula + grasa con desplazamiento químico" if modelo == "bi-comp"
             else "mono-exponencial (ancla legada: absorbe la oscilación de la grasa como decaimiento)"],
            ["Ancla medida — T2* de médula (pool lento), antes del recorte fisiológico",
             f"{_ms(doc.get('t2_medula_medido_us'), 2)} ms"],
            ["Ancla medida — R² del ajuste de la ROI de médula", _num(doc.get("r2_prior_medula"), 4)],
        ]
        if _finito(doc.get("t2_w_medula_us")) is not None:
            filas.append(["Ancla medida — T2* del agua de médula (pool rápido)",
                          f"{_ms(doc.get('t2_w_medula_us'), 2)} ms"])
        if _finito(doc.get("fraccion_grasa_medula")) is not None:
            filas.append(["Ancla medida — fracción de la señal lenta en la ROI", _pct(doc.get("fraccion_grasa_medula"))])
        if doc.get("aviso_prior_medula"):
            filas.append([{"t": "Ancla medida — aviso", "c": NARANJO, "b": True},
                          {"t": str(doc.get("aviso_prior_medula")), "c": NARANJO}])
    return filas


def _notas_finales(caso: _Caso) -> List[str]:
    notas = [
        "Las cifras de este informe salen del documento guardado del análisis: no se recalcula nada al imprimir. "
        "El Excel del historial lleva las mismas métricas para todos los análisis, en una fila por análisis.",
    ]
    if caso.hay_tricomp:
        notas += [
            "Modelo: la señal de la ROI de tejido se descompone en tres pools — agua ligada (BW), agua de poro (PW) "
            "y médula (BM) — con desplazamiento químico agua-grasa.",
            "Poda por parsimonia: se reajustan las variantes con un pool anclado a cero y se adopta la de menor AICc "
            "si empata o gana al modelo completo (ΔAICc ≤ 2). El MLE refina después el modelo adoptado.",
        ]
    if caso.ficha:
        notas.append(
            "La ficha del sujeto reproduce los datos descriptivos de su registro; las variables de estudio van con "
            "el nombre de su campo, que es como se encuentran en el registro y en el Excel del historial."
        )
    if not caso.ficha:
        notas.append("Sin ficha en el registro para este id de sujeto: el análisis no está cruzado con `Paciente`.")
    if caso.collage is None:
        notas.append("Sin collage de la serie en disco. Los ecos que entraron al ajuste están en la tabla de la página de señal por eco.")
    notas.append(
        "Los datos corresponden a un sujeto de prueba de investigación. Es una aproximación de resultados de "
        "investigación — no reemplaza el criterio del investigador."
    )
    return notas


# ── El informe ────────────────────────────────────────────────────────────────

_PIE = "MRI-US · análisis-t2 · Informe en tamaño oficio (8,5 × 14 in)"


def _es_cola(pag: "_Pagina") -> bool:
    """Una hoja de continuación con menos contenido que `_COLA_MINIMA`: se lee
    como si faltara algo, y casi siempre se evita."""
    return pag.y - _ARRANQUE_Y < _COLA_MINIMA


class _Informe:
    """Las páginas del informe y el flujo del texto entre ellas."""

    def __init__(self, caso: _Caso):
        self.caso = caso
        self.paginas: List[_Pagina] = []
        #: La hoja abierta: donde escribió por última vez el informe y todavía
        #: no se cerró. La sección siguiente puede seguir en ella.
        self.actual: Optional[_Pagina] = None
        self.generado = datetime.now(tz=TIMEZONE).strftime("%d-%m-%Y  %H:%M")

    def nueva(self, titulo: str) -> _Pagina:
        return _Pagina(titulo, self.caso.linea, self.caso.id_sujeto, self.caso.id, self.generado, _PIE)

    def cerrar(self, pag: _Pagina) -> None:
        self.paginas.append(pag)

    def cabe(self, pag: _Pagina, titulo: str, alto: float) -> _Pagina:
        """
        La hoja en la que se puede dibujar, desde el cursor, un bloque de alto
        fijo (`alto`: un aviso, un gráfico). Es la misma, salvo que ahí no quepa
        entero: entonces es una hoja nueva con la banda de continuación.
        """
        if pag.y + alto > _LIMITE and pag.y > _ARRANQUE_Y + _EPS:
            self.cerrar(pag)
            pag = self.nueva(titulo)
            pag.seccion(titulo + " — continuación", color=NARANJO)
        return pag

    def cabe_entera(self, titulo: str, metodo: Callable[..., _Pagina], disponible: float,
                    **opciones: Any) -> bool:
        """
        Si la sección cabe entera en `disponible` pulgadas de una hoja que ya
        tiene contenido. Se la arma en una hoja borrador —que después se tira— y
        se mira dónde terminó: una sección corta (por ejemplo las notas solas de
        un ajuste mono-exponencial) no abre una hoja casi vacía al final.
        """
        borrador = self.nueva(titulo)
        borrador.borrador = True
        reales, self.paginas = self.paginas, []
        try:
            final = metodo(borrador, **opciones)
        finally:
            # Si el borrador se derramó, sus hojas de continuación tampoco valen.
            for p in self.paginas:
                p.fig.clear()
            self.paginas = reales
        return final is borrador and final.y - _ARRANQUE_Y <= disponible

    def armar_seccion(self, titulo: str, metodo: Callable[..., _Pagina], minimo: float = 0.63,
                      **opciones: Any) -> None:
        """
        Arma una sección que fluye (avisos, tablas, notas). La hoja en la que
        queda abierta (`self.actual`) la usa la sección siguiente.

        Dónde arranca, en este orden:
        1. En la hoja abierta de la sección anterior, si quedó casi vacía (era
           una hoja de continuación): para no dejarla así. Lo de alto fijo (los
           gráficos) salta entero a la hoja siguiente cuando no cabe (`cabe`).
        2. En esa misma hoja, si cabe entera en lo que le sobra (`cabe_entera`;
           sólo se prueba si sobran al menos `minimo` pulgadas, y si hace falta
           con las filas apretadas como en el punto 3).
        3. En hoja nueva. Si se derramó a otra hoja, se vuelve a armar más
           compacta (`_compacciones`: las filas un poco más bajas con `opciones`,
           p. ej. apriete=…, y si tiene gráficos, éstos también) y se queda con
           la que use menos hojas. Lo normal es que así quepa entera, sin una
           hoja de continuación con una fila suelta.

        Nunca se recorta contenido.
        """
        pag, self.actual = self.actual, None
        if pag is not None:
            disponible = _LIMITE - pag.y
            if _es_cola(pag):
                self.actual = metodo(pag)
                return
            if disponible >= minimo:
                for intento in ({}, opciones) if opciones else ({},):
                    if self.cabe_entera(titulo, metodo, disponible, **intento):
                        self.actual = metodo(pag, **intento)
                        return
            self.cerrar(pag)
        antes = len(self.paginas)
        self.actual = metodo(self.nueva(titulo))
        if len(self.paginas) == antes:
            return
        # Se derramó: se vuelve a armar, cada vez más compacta, y se queda con la
        # que use menos hojas (con empate, la primera: la menos apretada).
        primera, self.actual = self.paginas[antes:] + [self.actual], None
        del self.paginas[antes:]
        for intento in self._compacciones(metodo, opciones):
            final = metodo(self.nueva(titulo), **intento)
            # Las hojas que este intento fue cerrando salen de la lista: entran en
            # el informe si gana, o se descartan.
            paginas, self.paginas[antes:] = self.paginas[antes:] + [final], []
            if len(paginas) < len(primera):
                for p in primera:
                    p.fig.clear()
                primera = paginas
            else:
                for p in paginas:
                    p.fig.clear()
        self.paginas.extend(primera[:-1])
        self.actual = primera[-1]

    @staticmethod
    def _compacciones(metodo: Callable[..., _Pagina], opciones: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Los rearmados de una sección que se derramó a otra hoja, de menos a más
        compacta: con `opciones` (las filas un poco más bajas) y, si la sección
        tiene gráficos, además con éstos algo más bajos (`compacto`).
        """
        intentos: List[Dict[str, Any]] = []
        if opciones:
            intentos.append(dict(opciones))
        if "compacto" in inspect.signature(metodo).parameters:
            intentos.append(dict(opciones, compacto=True))
        return intentos


    def notas(self, pag: _Pagina, titulo: str, notas: Sequence[str], size: float = 7.3,
              color: str = GRIS) -> _Pagina:
        """Notas en viñetas; las que no caben pasan a una página de continuación."""
        for i, nota in enumerate(notas):
            alto = _alto_de_notas([nota], size)
            if pag.y + alto > _LIMITE and (i or pag.y > 2.1):
                self.cerrar(pag)
                pag = self.nueva("Notas (continuación)")
                pag.seccion(titulo + " — continuación", color=NARANJO)
            pag.y += pag.parrafo(MARGEN_IN, pag.y, W_IN, "•  " + nota, size=size, color=color) + 0.05
        return pag

    def tabla(self, pag: _Pagina, titulo: str, columnas: Sequence[str], filas: Sequence[Sequence[Any]],
              anchos: Sequence[float], size: float = 7.6, alto: float = 0.21, reserva: float = 0.0,
              alto_min: Optional[float] = None) -> _Pagina:
        """
        Tabla en el cursor dejando libres `reserva` pulgadas debajo (lo que va
        después en la misma página); si no cabe sigue en una página
        «— continuación». Devuelve la página en la que quedó el cursor.
        Con `alto_min`, si la tabla no cabe entera donde está el cursor sus filas
        se hacen más bajas (hasta ese mínimo) antes de partirse.
        """
        restantes = list(filas)
        limite = _LIMITE - reserva
        primera = True
        alto0 = alto
        while True:
            alto = alto0
            if alto_min is not None and restantes:
                if pag.y + (len(restantes) + 1) * alto + 0.03 > limite:
                    alto = max(alto_min, (limite - pag.y - 0.03) / (len(restantes) + 1))
            alturas = _alturas_de_filas(restantes, anchos, W_IN, size, alto)
            h, n = alto + 0.03, 0
            # Con filas apretadas la última queda EXACTA en el límite: sin el
            # margen de redondeo se cae a una página de continuación por 1e-15.
            while n < len(restantes) and pag.y + h + alturas[n] <= limite + _EPS:
                h += alturas[n]
                n += 1
            if n == 0:
                # Ni una fila cabe donde está el cursor: página nueva (en una
                # página vacía siempre cabe al menos una).
                self.cerrar(pag)
                pag = self.nueva(titulo)
                pag.seccion(titulo if primera else titulo + " — continuación",
                            color=AZUL if primera else NARANJO)
                limite, primera = _LIMITE, False
                continue
            _tabla(pag, MARGEN_IN, pag.y, W_IN, columnas, restantes[:n], anchos, size=size, alto=alto)
            pag.y += h
            restantes = restantes[n:]
            if not restantes:
                return pag
            self.cerrar(pag)
            pag = self.nueva(titulo)
            pag.seccion(titulo + " — continuación", color=NARANJO)
            limite, primera = _LIMITE, False

    # ── Página 1: identificación + imágenes ────────────────────────────────

    def _titulo_si_cabe(self, pag: _Pagina, titulo: str,
                        filas: Sequence[Sequence[Any]], anchos: Sequence[float],
                        size: float = 6.8, alto: float = 0.18) -> None:
        """
        El título de la tabla que sigue (`filas`, con su primera fila a su alto
        real: puede ocupar más de un renglón), sólo si debajo cabe al menos esa:
        la tabla que no cabe arranca en otra hoja con su propia banda, y un
        título sin nada debajo no se dibuja.
        """
        if not filas:
            return
        primera = _alturas_de_filas(filas[:1], anchos, W_IN, size, alto)[0]
        if pag.y + 0.25 + alto + 0.03 + primera <= _LIMITE + _EPS:
            pag.y = _subtitulo(pag, pag.y, titulo)

    def identificar(self, pag: _Pagina) -> _Pagina:
        """Devuelve la página en la que quedó el cursor (la ficha puede seguir en otra)."""
        caso = self.caso
        pag.seccion("1 · Identificación")
        izq, der = _pares_identidad(caso)
        n = max(len(izq), len(der))
        filas = [[a, v, b, v2] for (a, v), (b, v2) in zip(
            izq + [("", "")] * (n - len(izq)), der + [("", "")] * (n - len(der)))]
        pag.y += _tabla(pag, MARGEN_IN, pag.y, W_IN,
                        ["Análisis", "Valor", "Reconstrucción y sujeto", "Valor"], filas,
                        [1.45, 2.5, 1.7, 1.95], size=7.6, alto=0.21) + 0.04
        pag.y += pag.parrafo(MARGEN_IN, pag.y, W_IN, "TEs de la serie:  " + _tes_texto(caso.te_us),
                             size=7.8, color=TEXTO) + 0.16

        pag.seccion("2 · Imágenes", color=TEAL)
        base, vista = caso.base8, caso.vista
        filas_rois = _filas_rois(caso)
        x_der = MARGEN_IN + _ANCHO_COL + _HUECO_COL

        # ── Qué lleva cada columna y lo que ocupa: se decide antes de dibujar ──
        # Izquierda: la anatomía, limpia, y debajo las ROIs en tabla. Derecha: la
        # vista previa de las ROIs, la imagen con la que el extractor las muestra.
        # Sólo si el extractor no la guardó se dibujan aquí sobre el primer eco,
        # con su mismo trazo y colores.
        te = _us(caso.te_primer_eco)
        if base is not None:
            alto_px, ancho_px = base.shape[:2]
            pie_anatomia = (f"Campo completo ({ancho_px} × {alto_px} px). Módulo del primer eco (TE {te}) en el gris "
                            "del extractor, sin nada dibujado encima.")
        else:
            # Sin imagen no hace falta pie: la explicación va dentro del marco.
            pie_anatomia = ""
        bajo_pie_izq = (0.05 + _alto_parrafo(pie_anatomia, 6.7, _ANCHO_COL)) if pie_anatomia else 0.0
        alto_rois = (0.12 + 0.25 + _alto_de_tabla(filas_rois, _ANCHOS_ROIS, 6.8, 0.18, _ANCHO_COL)
                     if filas_rois else 0.0)
        dibujadas = [r for r in caso.rois if r["contorno"] is not None]
        if vista is not None:
            titulo_der = "Vista previa de las ROIs — primer eco"
            te_vista = caso.te_primer_eco
            if te_vista is None:
                te_vista = (tes_del_documento(caso.doc) or [None])[0]
            origen = ("" if caso.vista_de == caso.id else
                      f"La guarda el análisis de origen ({caso.vista_de}): un recálculo no guarda vista previa propia. ")
            pie_der = (f"La imagen con la que el extractor muestra dónde quedaron las regiones, sobre el primer eco "
                       f"(TE {_us(te_vista)}): tejido en rojo, ruido en azul y médula en amarillo. {origen}"
                       "Trae tres paneles (los tres primeros ecos): va el primero.")
        elif base is not None and dibujadas:
            titulo_der = "ROIs sobre el primer eco"
            discontinua = any(r["contorno"]["ls"] != "-" for r in dibujadas)
            pie_der = (f"ROIs dibujadas sobre el primer eco (TE {te}): tejido en rojo, ruido en azul y médula en "
                       "amarillo. "
                       + ("El trazo discontinuo es el círculo que contiene los píxeles seleccionados: la selección no "
                          "se guardó. " if discontinua else "")
                       + "El extractor no guardó vista previa de este análisis.")
        else:
            titulo_der = pie_der = ""
        fijo_izq = 0.25 + bajo_pie_izq + alto_rois

        # ── Cuánto alto pueden tener las imágenes: se decide antes de dibujar ──
        # Lo que sobra en la hoja después de reservarle su sitio a la ficha, que
        # va debajo: si no, una ficha larga —o sus notas— se iba sola a otra hoja.
        # Se mide con los mismos textos con los que después se dibuja.
        principales, resto, textos = _filas_ficha(caso)
        ficha = principales + resto
        sin_ficha = ("Sin ficha registrada en Paciente para este id de sujeto: el análisis no está "
                     "cruzado con el registro.")
        bajo = 0.12  # el hueco entre la fila de imágenes y lo que sigue
        if ficha:
            bajo += 0.25 + _alto_de_tabla(_en_dos_columnas(ficha), _ANCHOS_FICHA2, 6.8, 0.18)
        elif not caso.ficha:
            bajo += _alto_parrafo(sin_ficha, 6.7) + 0.10
        if textos:
            bajo += 0.25 + _alto_de_tabla(textos, [1.5, 5.1], 6.8, 0.18)
        # Lo que puede medir la fila de imágenes, y lo que la anatomía no baja de
        # (debajo de lo que lleva fijo su columna: título, pie y tabla de las ROIs).
        fila = _LIMITE - pag.y - bajo - 0.12
        min_izq = _LADO_MIN if base is not None else _ALTO_MARCO_MIN
        lado_vista = 0.0
        if titulo_der:
            alto_pie_der = _alto_parrafo(pie_der, 6.7, _ANCHO_COL)
            # La vista previa, todo el ancho de su columna mientras quepa; si no,
            # más chica hasta `_LADO_VISTA_MIN`. La anatomía no baja de `min_izq`
            # aunque la hoja no dé: en ese caso la fila mide eso de todos modos, y
            # la vista previa puede ocupar la misma altura sin costar nada.
            lado_vista = min(_LADO_VISTA, max(_LADO_VISTA_MIN, max(fila, fijo_izq + min_izq) - 0.30 - alto_pie_der))
            alto_der = 0.25 + lado_vista + 0.05 + alto_pie_der
            # La anatomía llena lo que le sobra a la columna derecha —las dos acaban
            # a la misma altura— sin pasar del hueco.
            tope_izq = min(fila, alto_der - fijo_izq)
        else:
            alto_der = 0.0
            tope_izq = fila
        if base is not None:
            lado_izq = min(_ANCHO_COL, max(_LADO_MIN, tope_izq))
        else:
            lado_izq = min(_ALTO_MARCO, max(_ALTO_MARCO_MIN, tope_izq))

        y = pag.y
        pag.texto(MARGEN_IN, y, "Anatomía — primer eco", size=8.8, color=NAVY, bold=True)
        if base is not None:
            _imagen(pag, MARGEN_IN, y + 0.25, lado_izq, base)
        else:
            _marco_sin_imagen(pag, MARGEN_IN, y + 0.25, _ANCHO_COL, lado_izq,
                              "Sin imagen: las de esta reconstrucción ya no están en disco (o el documento no trae una "
                              "ruta válida): no se puede dibujar la anatomía.")
        if pie_anatomia:
            pag.parrafo(MARGEN_IN, y + 0.25 + lado_izq + 0.05, _ANCHO_COL, pie_anatomia, size=6.7)
        yy = y + 0.25 + lado_izq + bajo_pie_izq + 0.12
        if filas_rois:
            pag.texto(MARGEN_IN, yy, "ROIs del análisis", size=8.8, color=NAVY, bold=True)
            _tabla(pag, MARGEN_IN, yy + 0.25, _ANCHO_COL, ["ROI", "Forma · centro", "Px"], filas_rois,
                   _ANCHOS_ROIS, size=6.8, alto=0.18)
        if titulo_der:
            pag.texto(x_der, y, titulo_der, size=8.8, color=NAVY, bold=True)
            if vista is not None:
                _imagen(pag, x_der, y + 0.25, lado_vista, vista)
            else:
                _imagen(pag, x_der, y + 0.25, lado_vista, base, rois=dibujadas, alpha=0.35, lw=2.0)
            pag.parrafo(x_der, y + 0.25 + lado_vista + 0.05, _ANCHO_COL, pie_der, size=6.7)
        pag.y = y + max(fijo_izq + lado_izq, alto_der) + 0.12

        # ── La ficha, a todo el ancho ──
        # Las variables cortas, en dos pares de columnas; las que no caben en una
        # línea de esa tabla (los textos largos), enteras debajo. Si aún así no
        # cabe entera sigue en otra hoja: nada se recorta.
        if ficha:
            self._titulo_si_cabe(pag, "Sujeto — ficha", _en_dos_columnas(ficha), _ANCHOS_FICHA2)
            pag = self.tabla(pag, "2 · Imágenes — ficha", ["Campo", "Dato", "Campo", "Dato"],
                             _en_dos_columnas(ficha), _ANCHOS_FICHA2, size=6.8, alto=0.18)
        elif not caso.ficha:
            pag.y += pag.parrafo(MARGEN_IN, pag.y, W_IN, sin_ficha, size=6.7) + 0.10
        if textos:
            self._titulo_si_cabe(pag, "Ficha — otros datos", textos, [1.5, 5.1])
            pag = self.tabla(pag, "2 · Imágenes — ficha", ["Campo", "Dato"], textos, [1.5, 5.1],
                             size=6.8, alto=0.18)
        pag.y = min(pag.y + 0.10, _LIMITE)
        return pag

    # ── La serie de ecos, en su propia hoja ────────────────────────────────

    def serie_de_ecos(self) -> None:
        """
        El collage de la serie en su propia hoja, solo y a todo el ancho del
        papel: en una celda de la hoja 1 quedaba pequeño y no se leía. Va
        detrás de la hoja de identificación —si la ficha siguió en otra hoja,
        ésa queda después de ésta—. Lo genera el módulo de reconstrucción; si
        no está en disco, no hay hoja.
        """
        collage = self.caso.collage
        if collage is None:
            return
        pag = self.nueva("Serie de ecos — collage")
        pag.seccion("2 · Imágenes — serie de ecos", color=TEAL)
        pag.texto(MARGEN_IN, pag.y, "Serie de ecos — collage", size=8.8, color=TEAL, bold=True)
        te = self.caso.te_us
        te_min, te_max = (min(te), max(te)) if te else (None, None)
        algoritmo = str(self.caso.doc.get("algoritmo") or "").upper() or "—"
        pie = (f"Ecos de la serie, de {_us(te_min)} a {_us(te_max)}, con una misma ventana de gris: así se compara "
               f"el decaimiento eco a eco. Generado por el módulo de reconstrucción ({algoritmo}).")
        alto_pie = _alto_parrafo(pie, 6.7)
        ancho, alto = _encajar(collage.shape[1], collage.shape[0], W_IN,
                               _LIMITE - pag.y - 0.25 - 0.05 - alto_pie)
        ax = pag.ejes(MARGEN_IN + (W_IN - ancho) / 2, pag.y + 0.25, ancho, alto)
        ax.imshow(collage, interpolation="none")
        _borde(ax)
        pag.y += 0.25 + alto + 0.05
        pag.y += pag.parrafo(MARGEN_IN, pag.y, W_IN, pie, size=6.7)
        self.paginas.insert(1, pag)

    # ── Página 2: el ajuste ─────────────────────────────────────────────────

    def ajustar(self, pag: _Pagina, apriete: float = 0.0, compacto: bool = False) -> _Pagina:
        # Arranca en hoja nueva, o donde la dejó la sección anterior (`armar_seccion`):
        # cada bloque de alto fijo salta entero a la hoja siguiente si no cabe.
        caso = self.caso
        titulo = "3 · Ajuste T2*"
        # En «compacto» (`armar_seccion` la vuelve a armar porque se derramó) los
        # gráficos son algo más bajos: así la sección cabe entera en una hoja.
        alto_1, alto_2 = (1.95, 1.3) if compacto else (2.25, 1.5)
        pag.seccion(f"{titulo} — {caso.tejido_txt}")
        for titulo_aviso, texto, color in _notas_ajuste(caso):
            pag = self.cabe(pag, titulo, _alto_aviso(texto))
            pag.y += _aviso(pag, titulo_aviso, texto, color) + _holgura(apriete, 0.08)
        supuestos = _texto_supuestos(caso)
        pag = self.cabe(pag, titulo, _alto_aviso(supuestos))
        pag.y += _aviso(pag, "Con qué se ajustó", supuestos, AZUL if not caso.fiable else TEAL) + _holgura(apriete, 0.12)

        pag = self.cabe(pag, titulo, 0.22 + alto_1 + _ALTO_EJES_X)
        pag.y = _chart_decaimiento(pag, caso, alto=alto_1) + _holgura(apriete, 0.08)
        pag = self.cabe(pag, titulo, 0.22 + alto_2 + _ALTO_EJES_X)
        y = pag.y
        w = W_IN / 2 - 0.2
        y2 = _chart_medula(pag, MARGEN_IN, y, w, caso, alto=alto_2)
        y3 = _chart_residuos(pag, MARGEN_IN + w + 0.4, y, w, caso, alto=alto_2)
        pag.y = max(y2, y3) + _holgura(apriete, 0.10)

        filas, marcas = _filas_metricas(caso)
        notas = _notas_del_ajuste(caso, marcas)
        if filas:
            # La tabla no se separa de su leyenda: si en esta hoja no alcanza para
            # la leyenda, la cabecera y una fila (con el sitio de las notas), las dos siguen juntas.
            leyenda = _leyenda_metricas(caso)
            reserva = _alto_de_notas(notas) + _holgura(apriete, 0.16)
            pag = self.cabe(pag, titulo, _alto_parrafo(leyenda, 7.2)
                            + _holgura(apriete, 0.07) + 0.24 + 0.21 + reserva)
            pag.y += pag.parrafo(MARGEN_IN, pag.y, W_IN, leyenda, size=7.2, color=TEXTO) + _holgura(apriete, 0.07)
            pag = self.tabla(pag, titulo, _COLS_METRICAS, filas, _ANCHOS_METRICAS, size=7.6,
                             alto=0.21 - apriete, reserva=reserva)
            pag.y += _holgura(apriete, 0.16)
        return self.notas(pag, titulo, notas)

    # ── Página 3: la señal que entró al ajuste, eco a eco, y los índices ─────

    def senal_por_eco(self, pag: _Pagina, apriete: float = 0.0, compacto: bool = False) -> _Pagina:
        caso = self.caso
        filas = caso.filas_eco
        titulo = "4 · Señal por eco e índices derivados"
        pag.seccion(titulo)
        filas_idx, notas_idx = _filas_indices(caso)
        ruido = _filas_ruido(caso)
        # En el orden en que aparecen: índices y luego la tabla por eco.
        notas = notas_idx + _notas_de_ecos(caso)
        if not filas:
            pag.y += pag.parrafo(MARGEN_IN, pag.y, W_IN,
                                 "Este análisis no guardó la serie de señal por eco: no se puede graficar ni tabular.",
                                 size=7.6) + _holgura(apriete, 0.08)
        w = W_IN / 2 - 0.2
        # En «compacto» (ver `ajustar`) los gráficos son algo más bajos.
        alto = 2.0 if compacto else 2.2
        if filas:
            pag = self.cabe(pag, titulo, 0.22 + alto + _ALTO_EJES_X_ECOS)
            y = pag.y
            pag.y = max(_chart_ecos(pag, MARGEN_IN, y, w, filas, alto=alto),
                        _chart_snr(pag, MARGEN_IN + w + 0.4, y, w, filas, alto=alto)) + _holgura(apriete, 0.08)

            # Cada magnitud con su escala: la intensidad es arbitraria y en absoluto
            # un 0,000078 no se lee.
            columnas: List[str] = ["TE (µs)"]
            claves: List[str] = ["te"]
            fmts: List[Any] = [_num]
            for clave, nombre in (("senal", "Señal tejido"), ("desv", "± σ ROI"), ("sigma", "STD ROI ruido"),
                                  ("ruido", "Media ROI ruido"), ("medula", "Médula")):
                valores = [f[clave] for f in filas]
                if clave == "desv" and not any((v or 0) > 0 for v in valores):
                    continue
                if clave == "medula":
                    # Una columna entera de ceros no es información: es lo que
                    # guardaron los análisis anteriores a la ROI de médula.
                    if not any(_es_senal(v) for v in valores):
                        continue
                elif clave in ("sigma", "ruido") and all(v is None for v in valores):
                    continue
                exp = _exponente_escala(valores)
                if clave == "sigma" and caso.sigma is not None:
                    # La misma potencia que la tabla «Ruido del ajuste»: la σ de cada
                    # eco se compara directo con la que usó el ajuste (si con esa
                    # potencia algún eco quedara en 0,00, se vuelve a la automática).
                    exp_sigma = _exponente_escala([caso.sigma])
                    chicos = [abs(v) for v in valores if v is not None and math.isfinite(v)]
                    if chicos and min(chicos) / (10.0 ** exp_sigma) >= 0.1:
                        exp = exp_sigma
                columnas.append(nombre + _sufijo_escala(exp))
                claves.append(clave)
                fmts.append(lambda v, e=exp: _num(v / (10.0 ** e), 2) if v is not None else "—")
            columnas.append("SNR (dB)")
            claves.append("snr")
            fmts.append(lambda v: _num(v, 1))
            filas_tabla = [[fmt(f[clave]) for clave, fmt in zip(claves, fmts)] for f in filas]
            anchos = [0.9] + [1.15] * (len(columnas) - 2) + [0.9]
        # Los cuadros pequeños van antes que la tabla: la tabla es la que puede
        # partirse, y así queda al final, con todo el alto que sobre en la página.
        if filas_idx:
            pag = self.cabe(pag, titulo, _holgura(apriete, 0.10) + 0.25
                            + _alto_de_tabla(filas_idx, [1.5, 1.0, 5.1], 7.6, 0.21 - apriete) + _holgura(apriete, 0.16))
            pag.y = _subtitulo(pag, pag.y + _holgura(apriete, 0.10), "Índices derivados de la señal")
            pag.y += _tabla(pag, MARGEN_IN, pag.y, W_IN, ["Índice", "Valor", "Cómo se obtiene"], filas_idx,
                            [1.5, 1.0, 5.1], size=7.6, alto=0.21 - apriete) + _holgura(apriete, 0.16)
        if ruido:
            pag = self.cabe(pag, titulo, 0.25 + _alto_de_tabla(ruido, [3.2, 4.4], 7.6, 0.21 - apriete)
                            + _holgura(apriete, 0.16))
            pag.y = _subtitulo(pag, pag.y, "Ruido del ajuste")
            pag.y += _tabla(pag, MARGEN_IN, pag.y, W_IN, ["Magnitud", "Valor"], ruido, [3.2, 4.4], size=7.6,
                            alto=0.21 - apriete) + _holgura(apriete, 0.16)
        if filas:
            # Debajo sólo van las notas (se reservan). Si la tabla no cabe entera,
            # sus filas se aprietan un poco antes de partirse en dos páginas.
            pag = self.tabla(pag, "4 · Señal por eco", columnas, filas_tabla, anchos, size=7.4, alto=0.21 - apriete,
                             reserva=_alto_de_notas(notas), alto_min=0.15 - apriete)
        return self.notas(pag, titulo, notas)

    # ── Página 4: modelos, supuestos y notas ────────────────────────────────

    def modelos_y_supuestos(self, pag: _Pagina, apriete: float = 0.0) -> _Pagina:
        caso = self.caso
        doc = caso.doc
        # La numeración corre sólo cuando la sección se dibuja: sin comparación
        # (un solo modelo) o sin supuestos no queda un número salteado.
        n_seccion = 5
        filas_cmp, veredicto = _filas_comparacion(caso)
        if filas_cmp:
            titulo = f"{n_seccion} · Comparación de modelos"
            # El título sólo invoca el criterio si el análisis guardó su diferencia.
            # La sección no se queda con la banda sola al pie: banda, veredicto,
            # cabecera y una fila van juntos, o todo a una hoja nueva.
            pag = self.cabe(pag, titulo, 0.42 + _alto_parrafo(veredicto, 7.8)
                            + _holgura(apriete, 0.12) + 0.24 + 0.21)
            pag.seccion(titulo + (" — criterio de información (AICc)" if _finito(doc.get("delta_aicc")) is not None else ""))
            pag.y += pag.parrafo(MARGEN_IN, pag.y, W_IN, veredicto, size=7.8, color=TEXTO) + _holgura(apriete, 0.12)
            pag = self.tabla(pag, titulo, _COLS_COMPARACION, filas_cmp, _ANCHOS_COMPARACION, size=7.6, alto=0.21 - apriete)
            leyenda = _leyenda_comparacion(caso)
            pag = self.cabe(pag, titulo, _holgura(apriete, 0.10) + _alto_parrafo(leyenda, 7.2) + _holgura(apriete, 0.24))
            pag.y += pag.parrafo(MARGEN_IN, pag.y + _holgura(apriete, 0.10), W_IN, leyenda, size=7.2) + _holgura(apriete, 0.24)
            n_seccion += 1

        ancla = _filas_ancla(caso) if (caso.hay_tricomp or doc.get("modelo_prior_medula")) else []
        priors, fuera = _filas_priors(caso)
        if ancla or priors or fuera:
            titulo = f"{n_seccion} · Supuestos del ajuste"
            # Igual que arriba: la banda con su tabla entera, o con la cabecera y una fila del priors.
            alto = 0.0
            if ancla:
                alto += 0.25 + _alto_de_tabla(ancla, [2.7, 4.9], 7.6, 0.21 - apriete) + _holgura(apriete, 0.16)
            if priors:
                alto += 0.25 + 0.24 + 0.21
            pag = self.cabe(pag, titulo, 0.42 + alto)
            pag.seccion(f"{titulo} — médula y priors")
            if ancla:
                pag.y = _subtitulo(pag, pag.y, "T2* de médula: de dónde salió")
                pag.y += _tabla(pag, MARGEN_IN, pag.y, W_IN, ["Supuesto", "Valor"], ancla, [2.7, 4.9], size=7.6,
                                alto=0.21 - apriete) + _holgura(apriete, 0.16)
            if priors:
                pag.y = _subtitulo(pag, pag.y, "Priors que actuaron en este ajuste")
                pag = self.tabla(pag, titulo, ["Prior", "Valor", "Qué hace en el ajuste"],
                                 priors, [1.9, 1.25, 4.45], size=7.4, alto=0.21 - apriete,
                                 reserva=_alto_de_notas(_notas_priors_fuera(fuera)) if fuera else 0.0)
                pag.y += _holgura(apriete, 0.14)
            if fuera:
                pag = self.notas(pag, titulo, _notas_priors_fuera(fuera))
                pag.y += _holgura(apriete, 0.24)
            n_seccion += 1

        titulo = f"{n_seccion} · Notas"
        finales = _notas_finales(caso)
        # La banda de las notas no se queda sola al pie: va con su primera viñeta.
        pag = self.cabe(pag, titulo, 0.42 + (_alto_de_notas(finales[:1]) if finales else 0.0))
        pag.seccion(titulo, color=NARANJO)
        return self.notas(pag, titulo, finales, color=TEXTO)

    # ── Ensamblar ──────────────────────────────────────────────────────────

    def pdf(self) -> bytes:
        for i, p in enumerate(self.paginas, 1):
            p.cierre(i, len(self.paginas))
        buf = io.BytesIO()
        caso = self.caso
        with PdfPages(
            buf,
            metadata={
                "Title": f"Informe T2* {caso.id} — sujeto {caso.id_sujeto}",
                "Author": "MRI-US · análisis-t2",
                "Subject": "Análisis T2* tricomponente: identificación, ajuste, señal por eco, modelos y supuestos",
                "Keywords": "T2*, hueso cortical, tricomponente, AICc, Rician",
                "Creator": "core/api_modelo_tricomponente — reporte_service",
            },
        ) as pdf:
            for p in self.paginas:
                pdf.savefig(p.fig)
        return buf.getvalue()


def _filas_ruido(caso: _Caso) -> List[List[str]]:
    """El ruido que usó el ajuste: sin él los RMSE y el piso del gráfico no se entienden."""
    filas: List[List[str]] = []
    if caso.sigma is not None:
        filas.append(["σ del ruido — la que usa el ajuste", _cien(caso.sigma) + "  (unidades de señal)"])
    if caso.n_coils is not None:
        filas.append(["Receptores efectivos (N) de la estimación",
                      f"{_num(caso.n_coils, 1)}" + (" — Rician" if caso.n_coils < 1.5 else " — χ no central")])
    if caso.piso is not None:
        filas.append(["Piso de ruido — magnitud media sin señal", _cien(caso.piso) + "  (unidades de señal)"])
    snrs = [f["snr"] for f in caso.filas_eco if f["snr"] is not None]
    if snrs:
        filas.append(["SNR de la ROI de tejido — mínimo · mediana",
                      f"{_num(min(snrs), 1)} dB  ·  {_num(float(np.median(snrs)), 1)} dB"])
        filas.append(["Ecos por debajo de 15 dB", str(sum(1 for s in snrs if s < 15))])
    mle = caso.doc.get("usar_mle_rician")
    if mle is not None:
        if mle and not caso.hay_mle:
            # Se pidió y no dejó resultados: decir «sí» atribuiría al ajuste una
            # corrección que no llegó a publicar ningún valor.
            valor: Any = {"t": "pedida; el ajuste no dejó resultados y publican los mínimos cuadrados", "c": NARANJO}
        else:
            valor = _si_no(mle)
        filas.append(["Corrección por ruido en el ajuste (verosimilitud Rician)", valor])
    return filas


#: Un informe a la vez: el medidor de texto de `_ancho_em` es un único `Figure`
#: compartido (se le añade y quita texto al medir), así que no es seguro entre hilos.
_UNO_A_LA_VEZ = threading.Lock()


def reporte_de_analisis(
    analysis_id: str, diagnostico: Optional[Dict[str, Any]] = None,
) -> Tuple[bytes, str]:
    """
    PDF (tamaño oficio) del análisis `analysis_id`: identificación e imágenes ·
    serie de ecos (el collage, solo) · ajuste T2* · señal por eco · comparación
    de modelos, supuestos y notas — cinco páginas, cuatro si la reconstrucción
    no dejó collage; más si una tabla o las notas no caben. Devuelve (bytes del
    PDF, nombre de archivo `<id_análisis>_<id_sujeto>.pdf`).

    `diagnostico`, si se pasa, recibe el cursor final de cada página (para
    comprobar que nada invade el pie), las secciones de cada hoja en el orden
    final del PDF, si el informe llevó vista previa de las ROIs y hoja de la
    serie, y el id del sujeto.

    Levanta AnalisisNoEncontrado si el id no existe en AnalisisT2Star.
    """
    with _UNO_A_LA_VEZ:
        return _generar_informe(analysis_id, diagnostico)


def _generar_informe(
    analysis_id: str, diagnostico: Optional[Dict[str, Any]] = None,
) -> Tuple[bytes, str]:
    doc = parse_service.get_analysis_by_analysis_id(analysis_id)
    if not doc:
        raise AnalisisNoEncontrado(f"Análisis '{analysis_id}' no encontrado.")
    caso = _Caso(analysis_id, doc)
    informe = _Informe(caso)

    informe.actual = informe.identificar(informe.nueva("Identificación e imágenes"))
    if not informe.paginas:
        # La ficha cupo entera en la hoja 1 y ésta se cierra aquí. Si siguió en
        # otra, ésa queda abierta (`actual`) para la sección siguiente —y va
        # detrás de la hoja de la serie, que se inserta en segundo lugar.
        informe.cerrar(informe.actual)
        informe.actual = None
    informe.serie_de_ecos()
    # Cada sección arranca donde decida `_Informe.armar_seccion`: en la hoja que
    # dejó abierta la anterior si cabe (o si ésta quedó casi vacía), y si no en
    # hoja nueva —sin dejar nunca una hoja de continuación casi sola.
    # `minimo`: por menos espacio que eso no se prueba si cabe entera.
    informe.armar_seccion("Ajuste T2*", informe.ajustar, minimo=9.0, apriete=_APRIETE)
    informe.armar_seccion("Señal por eco", informe.senal_por_eco, minimo=4.0, apriete=_APRIETE)
    informe.armar_seccion("Comparación de modelos y supuestos", informe.modelos_y_supuestos, apriete=_APRIETE)
    informe.cerrar(informe.actual)
    informe.actual = None

    if diagnostico is not None:
        # Posición final del cursor de cada página (pulgadas desde arriba): si
        # pasa de ALTO_IN − 0,5 el contenido invade el pie.
        diagnostico["y_final"] = {i: p.y for i, p in enumerate(informe.paginas, 1)}
        # Las secciones de cada hoja, en el orden final del PDF (la de la serie
        # se inserta en segundo lugar, después de armada).
        diagnostico["hojas"] = {i: list(p.secciones) for i, p in enumerate(informe.paginas, 1)}
        diagnostico["vista_previa"] = caso.vista is not None
        diagnostico["hoja_serie"] = caso.collage is not None
        diagnostico["id_sujeto"] = caso.id_sujeto
    return informe.pdf(), _nombre_archivo(analysis_id, caso.id_sujeto, "pdf")
