"""
Vista previa de las ROIs: la imagen con la que el extractor muestra dónde
quedaron las regiones (`<ANALYSIS_DIR>/<id>/preview_rois.jpg`).

DOS FORMATOS
------------
- Actual (desde el 2026-12-10): la dibuja `ExtractorROI.mostrar_preview_rois`
  (`src/extraerRoi.py`) con un título corto por panel —«TE: … | ROI: …»— y una
  sola leyenda debajo de los paneles. Se sirve y se imprime tal cual.
- Anterior: el título de cada panel llevaba el nombre del archivo (unos 80
  caracteres), más ancho que el panel: los tres nombres se pisaban de punta a
  punta. Y la línea de abajo decía «ROI: 0±0 (32-bit)» en todas, porque la
  señal —en unidades físicas, ~1e-4— se formateaba sin decimales.

Los archivos anteriores se vuelven a dibujar con la figura actual
(`redibujar_vista_previa`; la corrida de todos los guardados es
`scripts/regenerar_preview_rois.py`) mientras la reconstrucción siga en disco y
la ROI de tejido sea un círculo o un polígono. No cuando el tejido se eligió
por píxeles: la lista de píxeles nunca se guardó (sólo el círculo equivalente)
y esa imagen es el único registro de qué píxeles entraron. Esos se quedan como
están y se arreglan AL SERVIRLOS (`vista_previa_legible`): nada se reescribe.

Dónde empieza y termina cada panel se deduce de la propia imagen, y vale para
los dos formatos: en un panel casi ningún píxel es blanco y en una fila de
título menos de la mitad deja de serlo.
"""

from __future__ import annotations

import contextlib
import io
import logging
import math
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from matplotlib import font_manager
from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger(__name__)

__all__ = [
    "coinciden_rois",
    "configuracion_roi_del_documento",
    "es_formato_anterior",
    "paneles",
    "primer_panel",
    "redibujar_vista_previa",
    "tes_del_documento",
    "vista_previa_legible",
]

#: Debajo de este valor en un canal, el píxel no es papel blanco.
_UMBRAL_BLANCO = 200
#: Fracción de píxeles no blancos que tiene una fila (o columna) de imagen.
_FRACCION = 0.5
#: Un panel más angosto que esto no es un panel.
_ANCHO_MINIMO = 100
#: Cuántos paneles dibuja el extractor (los ecos de menor TE).
_PANELES = 3
_MARGEN = 16
_ALTO_TITULO = 52
_TAMANO_TE = 30
#: A partir de qué valor de (rojo, verde, azul) un píxel cuenta como de cada
#: color con el que el extractor dibuja las ROIs.
_UMBRAL_COLOR = {"rojo": (180, 110, 110), "azul": (110, 110, 180), "amarillo": (180, 180, 110)}
#: Tolerancia (en píxeles del panel más chico) para dar por buena la posición
#: de una ROI al comparar dos vistas previas del mismo análisis.
_TOLERANCIA_PX = 4
#: Por debajo de esto, dos vistas previas no muestran las mismas ROIs.
_PARECIDO_MINIMO = 0.85
#: … ni la misma imagen de fondo.
_SEMEJANZA_MINIMA = 0.97


def _tramos(mask: np.ndarray) -> List[Tuple[int, int]]:
    """Los tramos de True contiguos de un vector booleano, como (inicio, fin)."""
    m = np.concatenate(([False], mask, [False])).astype(np.int8)
    d = np.diff(m)
    return list(zip(np.where(d == 1)[0].tolist(), np.where(d == -1)[0].tolist()))


def _zonas(rgb: np.ndarray) -> Optional[Tuple[Tuple[int, int], List[Tuple[int, int]]]]:
    """
    ((r0, r1), [(c0, c1), …]): las filas que ocupan las imágenes y las columnas
    de cada panel, de izquierda a derecha. None si la imagen no trae paneles.
    """
    no_blanco = rgb.min(axis=2) < _UMBRAL_BLANCO
    filas = _tramos(no_blanco.mean(axis=1) >= _FRACCION)
    if not filas:
        return None
    r0, r1 = max(filas, key=lambda t: t[1] - t[0])
    columnas = [(a, b) for a, b in _tramos(no_blanco[r0:r1].mean(axis=0) >= _FRACCION)
                if b - a >= _ANCHO_MINIMO]
    if not columnas:
        return None
    # Con los paneles localizados, las filas se vuelven a medir sólo sobre
    # ellos: quedan fuera los márgenes blancos que dejaron los títulos.
    r0, r1 = max(_tramos(no_blanco[:, columnas[0][0]:columnas[-1][1]].mean(axis=1) >= _FRACCION),
                 key=lambda t: t[1] - t[0])
    return (r0, r1), columnas


def _leer(ruta: Path) -> Optional[np.ndarray]:
    try:
        with Image.open(ruta) as im:
            return np.asarray(im.convert("RGB"))
    except Exception as exc:  # noqa: BLE001 — sin vista previa el informe sigue
        logger.warning("Vista previa de ROIs: no se pudo leer %s (%s)", ruta, exc)
        return None


def paneles(rgb: np.ndarray) -> List[np.ndarray]:
    """Las imágenes de cada panel (sin títulos ni leyenda), de izquierda a
    derecha. Lista vacía si la imagen no trae paneles."""
    zonas = _zonas(rgb)
    if zonas is None:
        return []
    (r0, r1), columnas = zonas
    return [np.ascontiguousarray(rgb[r0:r1, c0:c1]) for c0, c1 in columnas]


def es_formato_anterior(rgb: np.ndarray) -> Optional[bool]:
    """
    Si la vista previa es de la forma anterior (títulos con los nombres de
    archivo). None si no trae paneles.

    En la de antes, la línea de los nombres arranca en el borde mismo de la
    imagen, a la izquierda del primer panel. En la actual, encima de los
    paneles sólo hay títulos centrados sobre cada uno: a la izquierda del
    primero y a la derecha del último no hay nada.
    """
    zonas = _zonas(rgb)
    if zonas is None:
        return None
    (r0, _), columnas = zonas
    no_blanco = rgb.min(axis=2) < _UMBRAL_BLANCO
    return bool(no_blanco[:r0, :columnas[0][0]].any()
                or no_blanco[:r0, columnas[-1][1]:].any())


def primer_panel(ruta: Path) -> Optional[np.ndarray]:
    """
    El primer panel de la vista previa (el eco de menor TE con las ROIs
    dibujadas), sin títulos ni leyenda. None si no existe o no se reconoce.
    """
    if not ruta.is_file():
        return None
    rgb = _leer(ruta)
    if rgb is None:
        return None
    return (paneles(rgb) or [None])[0]


def tes_del_documento(doc: Optional[Dict[str, Any]]) -> List[float]:
    """Los TE de los paneles: los de menor TE de la serie, en el orden del extractor."""
    lista = (doc or {}).get("datos_te_us")
    tes = []
    for v in lista if isinstance(lista, (list, tuple)) else []:
        if isinstance(v, bool):
            continue
        try:
            tes.append(float(v))
        except (TypeError, ValueError):
            continue
    return sorted(t for t in tes if math.isfinite(t))[:_PANELES]


def _fuente() -> Optional[ImageFont.FreeTypeFont]:
    """La sans-serif de matplotlib (misma en el host y en la imagen del servicio)."""
    try:
        return ImageFont.truetype(font_manager.findfont(font_manager.FontProperties(family="DejaVu Sans")),
                                  _TAMANO_TE)
    except Exception as exc:  # noqa: BLE001 — sin la fuente, sin rótulos
        logger.warning("Vista previa de ROIs: sin fuente DejaVu Sans (%s)", exc)
        return None


def vista_previa_legible(ruta: Path, tes: Sequence[float]) -> bytes:
    """
    La vista previa en JPEG, legible. La actual va tal cual. La anterior sale
    sin la franja de los títulos y con su TE encima de cada panel (los de
    `tes`, uno por panel; sin ellos, sin rótulos). Si la imagen no trae la
    forma esperada, se devuelve el archivo tal cual: nunca un error ni una
    imagen en blanco.
    """
    rgb = _leer(ruta)
    if rgb is None or es_formato_anterior(rgb) is not True:
        return Path(ruta).read_bytes()
    (r0, r1), columnas = _zonas(rgb)
    c0, c1 = columnas[0][0], columnas[-1][1]
    fuente = _fuente() if tes else None
    alto_titulo = _ALTO_TITULO if fuente is not None else 0
    lienzo = Image.new("RGB", (c1 - c0 + 2 * _MARGEN, r1 - r0 + alto_titulo + _MARGEN), "white")
    lienzo.paste(Image.fromarray(np.ascontiguousarray(rgb[r0:r1, c0:c1])), (_MARGEN, alto_titulo))
    if fuente is not None:
        draw = ImageDraw.Draw(lienzo)
        for (a, b), te in zip(columnas, tes):
            texto = f"TE {te:g} µs"
            caja = draw.textbbox((0, 0), texto, font=fuente)
            draw.text((_MARGEN + a - c0 + (b - a - (caja[2] - caja[0])) / 2,
                       (alto_titulo - (caja[3] - caja[1])) / 2 - caja[1]),
                      texto, fill="black", font=fuente)
    buf = io.BytesIO()
    lienzo.save(buf, "JPEG", quality=93, dpi=(150, 150))
    return buf.getvalue()


# ── Volver a dibujar una vista previa guardada ────────────────────────────────

def _puntos(valor: Any) -> List[Tuple[int, int]]:
    """Los vértices de un polígono guardado, como [(x, y), …]; mal formado, []."""
    if not isinstance(valor, (list, tuple)):
        return []
    puntos = []
    for p in valor:
        try:
            x, y = p
            puntos.append((int(x), int(y)))
        except (TypeError, ValueError):
            return []
    return puntos


def configuracion_roi_del_documento(doc: Optional[Dict[str, Any]]) -> Optional[Any]:
    """
    Las ROIs de un análisis guardado en el formato del extractor —las mismas
    que entraron al análisis (`_parse_rois`)— para volver a dibujarlas.
    None si no se pueden reconstruir: sin `roi_tejido`, con el tejido elegido
    por píxeles (la lista no se guardó), o con una geometría mal formada.
    """
    doc = doc or {}
    tejido = doc.get("roi_tejido")
    if not isinstance(tejido, dict) or tejido.get("tipo", "circulo") == "pixeles":
        return None
    from app.schemas.roi import ROICircle, ROIPolygon
    rois = []
    for nombre, clave in (("TEJIDO", "roi_tejido"), ("RUIDO", "roi_ruido"), ("MEDULA", "roi_medula")):
        roi = doc.get(clave)
        if not isinstance(roi, dict):
            continue
        tipo = roi.get("tipo", "circulo")
        if tipo == "libre":
            puntos = _puntos(roi.get("points"))
            if len(puntos) < 3:
                return None
            rois.append(ROIPolygon(nombre=nombre, points=[[x, y] for x, y in puntos]))
        elif tipo == "circulo":
            try:
                rois.append(ROICircle(nombre=nombre, cx=int(roi["cx"]), cy=int(roi["cy"]), r=int(roi["r"])))
            except (KeyError, TypeError, ValueError):
                return None
        else:
            return None
    from app.services.extraction_service import _parse_rois
    from extraerRoi import ConfiguracionROI
    (pos_tejido, radio_tejido, pos_ruido, radio_ruido, pos_medula, radio_medula,
     poligono_tejido, poligono_ruido, poligono_medula, _) = _parse_rois(rois)
    return ConfiguracionROI(
        radio_tejido=radio_tejido, radio_ruido=radio_ruido, radio_medula=radio_medula,
        posicion_tejido=pos_tejido, posicion_ruido=pos_ruido, posicion_medula=pos_medula,
        tipo_tejido=doc.get("tipo_tejido") or "tejido",
        poligono_tejido=poligono_tejido, poligono_ruido=poligono_ruido, poligono_medula=poligono_medula,
    )


@contextlib.contextmanager
def _sin_salida():
    """El extractor informa por pantalla imagen por imagen: en una corrida de
    cientos de análisis eso son miles de líneas. Acá no interesan."""
    with open(os.devnull, "w") as agujero, contextlib.redirect_stdout(agujero):
        yield


def redibujar_vista_previa(doc: Optional[Dict[str, Any]], destino: Path) -> Optional[str]:
    """
    Vuelve a dibujar la vista previa de un análisis guardado con la figura
    actual del extractor y la guarda en `destino`. No repite el análisis: carga
    los tres primeros ecos de su reconstrucción y dibuja las mismas ROIs que
    entraron al análisis.

    Devuelve None si se guardó; si no, el motivo (para el informe de la
    corrida). Cuando devuelve un motivo, `destino` no existe o no se tocó.
    """
    doc = doc or {}
    configuracion = configuracion_roi_del_documento(doc)
    if configuracion is None:
        # El motivo va al informe de la corrida: se dice cuál de los dos fue.
        tejido = doc.get("roi_tejido")
        if isinstance(tejido, dict) and tejido.get("tipo", "circulo") == "pixeles":
            return "el tejido se eligió por píxeles: la lista no se guardó y esta imagen es el único registro"
        return "las ROIs no se pueden reconstruir desde el documento (faltan o vienen mal formadas)"
    from app.services.extraction_service import resolve_image_folder
    from extraerRoi import ExtractorROI
    temporal = destino.with_name(destino.name + ".tmp")
    try:
        with _sin_salida():
            carpeta = resolve_image_folder(
                doc.get("fecha_reconstruccion") or "", doc.get("carpeta_reconstruccion") or "",
                doc.get("algoritmo") or "", "magnitude", bool(doc.get("usar_alineadas")),
            )
            if not carpeta.exists():
                return "la reconstrucción ya no está en disco"
            extractor = ExtractorROI(str(carpeta), configuracion)
            extractor.cargar_imagenes()
            if not extractor.imagenes_info:
                return "la reconstrucción no tiene imágenes legibles"
            extractor.mostrar_preview_rois(
                num_imagenes=min(_PANELES, len(extractor.imagenes_info)),
                guardar_preview=True, ruta_preview=str(temporal),
            )
        if not temporal.is_file():
            return "el extractor no guardó la figura"
        # Sólo reemplaza el destino una figura completa y legible.
        with Image.open(temporal) as im:
            im.load()
        temporal.replace(destino)
    except Exception as exc:  # noqa: BLE001 — el motivo va al informe, la corrida sigue
        temporal.unlink(missing_ok=True)
        return f"error al dibujar ({type(exc).__name__}: {exc})"
    return None


# ── Comprobar que dos vistas previas muestran las mismas ROIs ─────────────────

def _mascaras_de_color(rgb: np.ndarray) -> Dict[str, np.ndarray]:
    """Un booleano por color de ROI: los píxeles del panel de ese color."""
    rojo, verde, azul = (rgb[..., i].astype(np.int16) for i in range(3))
    umb = _UMBRAL_COLOR
    return {
        "rojo": (rojo >= umb["rojo"][0]) & (verde <= umb["rojo"][1]) & (azul <= umb["rojo"][2]),
        "azul": (azul >= umb["azul"][2]) & (rojo <= umb["azul"][0]) & (verde <= umb["azul"][1]),
        "amarillo": ((rojo >= umb["amarillo"][0]) & (verde >= umb["amarillo"][1])
                     & (azul <= umb["amarillo"][2])),
    }


def _al_tamano_del_mas_chico(a: np.ndarray, b: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Las dos imágenes reescaladas al tamaño de la más chica. Las máscaras
    (booleanas) sin suavizar: son etiquetas."""
    alto, ancho = min(a.shape[0], b.shape[0]), min(a.shape[1], b.shape[1])
    modo = Image.NEAREST if a.dtype == bool else Image.BILINEAR
    return (np.asarray(Image.fromarray(a).resize((ancho, alto), modo)),
            np.asarray(Image.fromarray(b).resize((ancho, alto), modo)))


def _dilatar(mask: np.ndarray, radio: int, eje: int) -> np.ndarray:
    """True a lo sumo a `radio` píxeles de un True, a lo largo de un eje."""
    out = mask.copy()
    for d in range(1, radio + 1):
        adelante, atras = np.zeros_like(mask), np.zeros_like(mask)
        if eje == 0:
            adelante[:-d, :], atras[d:, :] = mask[d:, :], mask[:-d, :]
        else:
            adelante[:, :-d], atras[:, d:] = mask[:, d:], mask[:, :-d]
        out |= adelante | atras
    return out


def _vecindad(mask: np.ndarray, radio: int) -> np.ndarray:
    """True a lo sumo a `radio` píxeles (en ambas direcciones) de un True."""
    return _dilatar(_dilatar(mask, radio, 0), radio, 1)


def coinciden_rois(vieja: np.ndarray, nueva: np.ndarray) -> Tuple[bool, float, float]:
    """
    Si dos vistas previas del mismo análisis muestran las mismas ROIs en el
    mismo sitio, y con cuánta holgura: (coinciden, parecido, semejanza).

    Compara el segundo panel de cada una —en la vista anterior el primero
    lleva la leyenda encima, con sus muestras de color— reescalados al mismo
    tamaño. `parecido` es la fracción más chica, entre los colores presentes,
    de píxeles de un color que en la otra imagen están a pocos píxeles de ese
    mismo color (1.0 si en las dos está cada color y coinciden). `semejanza`
    es la correlación de la imagen de fondo.
    """
    p_viejas, p_nuevas = paneles(vieja), paneles(nueva)
    if len(p_viejas) < 2 or len(p_nuevas) < 2:
        return False, 0.0, 0.0
    a, b = _al_tamano_del_mas_chico(p_viejas[1], p_nuevas[1])
    colores_v, colores_n = _mascaras_de_color(a), _mascaras_de_color(b)
    parecidos = []
    for color in _UMBRAL_COLOR:
        hay_v, hay_n = bool(colores_v[color].any()), bool(colores_n[color].any())
        if hay_v != hay_n:
            return False, 0.0, 0.0
        if not hay_v:
            continue
        cubierta_v = int((colores_v[color] & _vecindad(colores_n[color], _TOLERANCIA_PX)).sum())
        cubierta_n = int((colores_n[color] & _vecindad(colores_v[color], _TOLERANCIA_PX)).sum())
        parecidos.append(min(cubierta_v / int(colores_v[color].sum()), cubierta_n / int(colores_n[color].sum())))
    semejanza = _semejanza_del_gris(a, b)
    parecido = min(parecidos) if parecidos else 1.0
    return parecido >= _PARECIDO_MINIMO and semejanza >= _SEMEJANZA_MINIMA, parecido, semejanza


def _semejanza_del_gris(a: np.ndarray, b: np.ndarray) -> float:
    """Correlación del canal verde de dos paneles ya al mismo tamaño."""
    xa, xb = a[..., 1].astype(np.float64).ravel(), b[..., 1].astype(np.float64).ravel()
    if xa.std() == 0 or xb.std() == 0:
        return 0.0
    return float(np.corrcoef(xa, xb)[0, 1])
