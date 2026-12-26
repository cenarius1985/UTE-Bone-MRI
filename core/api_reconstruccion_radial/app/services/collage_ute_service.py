"""
Collage UTE para la plataforma (puerto del skill collage-ute, formato canónico).

FUENTE DE VERDAD (reglas congeladas del skill, skill collage-ute/SKILL.md):
  - Se parte SIEMPRE de los .npy COMPLEJOS de <algo>/numpy/complex/: módulo
    completo np.abs() ANTES de cualquier astype (después se pierde la parte
    imaginaria y sale negro).
  - Ventana GLOBAL: percentil 99.5 del PRIMER eco, la misma para los 12 →
    el decaimiento físico y el batido agua-grasa se ven como son. NUNCA
    partir de los PNG (pueden venir re-escalados por eco).

Formato canónico (inmutable, aprobado 2026-09-04):
  3×4, SIN título, fondo TRANSPARENTE (RGBA), separación 1 px, TE dentro de
  cada panel (franja negra al pie + texto blanco centrado en ms), paneles
  256→512 (×2 LANCZOS). Resultado 2051×1538.

GRILLA AUTO-ADAPTATIVA (orden del autor 2026-09-17): el número de ecos NO
  se exige = 12. Con 12 ecos la grilla es exactamente la canónica 3×4;
  con cualquier otro N: cols = ceil(sqrt(N)), filas = ceil(N/cols) y las
  celdas sobrantes quedan transparentes AL FINAL (sin huecos internos).
  Otros protocolos traen 11, 16 o 22 ecos — el collage los acompaña.

PRIMER CORTE (orden del autor 2026-09-16, revisada misma fecha):
  el primer eco POR SEPARADO en hoja propia (×4, 1024 px + franja TE al
  pie, sin distorsión). El collage canónico va en su propia hoja — el
  usuario pidió AMBOS EN HOJAS SEPARADAS (no combinados).

CARPETA PROPIA: TODO vive en <algo>/png/collage/ — NUNCA en
png/magnitude/, que es la carpeta que lista el análisis T2* (/admin/
analisis-t2): un collage ahí aparece como si fuera un eco más y contamina
el análisis.
"""

import logging
import os
import re
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger(__name__)

GAP = 1                 # separación de UN pixel (canónico)
ESCALA_PANEL = 2        # 256 → 512 px (canónico)
ESCALA_HERO = 4         # 256 → 1024 px (hoja: primer eco grande)
ALTO_FRANJA = 48        # franja TE dentro de cada panel (canónico)
ALTO_FRANJA_HERO = 96   # franja TE del hero (hoja, proporcional ×2)
FUENTE_SZ = 34
FUENTE_SZ_HERO = 68

#: Fonts: Arial de Windows no existe en el contenedor → DejaVu Bold que
#: embarca matplotlib (presente en la imagen); fallback bitmap de PIL.
def _fuente(tam: int) -> ImageFont.ImageFont:
    import matplotlib
    candidatas = [
        os.path.join(os.path.dirname(matplotlib.__file__),
                     "mpl-data", "fonts", "ttf", "DejaVuSans-Bold.ttf"),
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    ]
    for ruta in candidatas:
        if os.path.exists(ruta):
            try:
                return ImageFont.truetype(ruta, tam)
            except OSError:
                continue
    return ImageFont.load_default()


def _cargar_magnitudes(carpeta_algoritmo: str) -> Tuple[List[int], List[np.ndarray]]:
    """(tes_us, magnitudes) desde numpy/complex — abs ANTES de astype."""
    carpeta = os.path.join(carpeta_algoritmo, "numpy", "complex")
    patron = re.compile(r"TE(\d+)us", re.IGNORECASE)
    archivos = []
    for f in os.listdir(carpeta):
        m = patron.search(f)
        if m and f.endswith(".npy"):
            archivos.append((int(m.group(1)), os.path.join(carpeta, f)))
    archivos.sort()
    tes = [te for te, _ in archivos]
    mags = [np.abs(np.load(p)).astype(np.float64) for _, p in archivos]
    return tes, mags


def _etiqueta_te(te_us: int) -> str:
    return "TE = %g ms" % (te_us / 1000.0)


def _grilla(n: int) -> Tuple[int, int]:
    """(cols, filas) auto-adaptativa; n=12 → (4,3), la canónica congelada."""
    cols = int(np.ceil(np.sqrt(n)))
    return cols, int(np.ceil(n / cols))


def _panel(mag: np.ndarray, ventana: float, te_us: int,
           escala: int, alto_franja: int, fuente_sz: int) -> Image.Image:
    """Un panel: magnitud ventaneada ×escala (LANCZOS) + franja TE al pie."""
    a8 = (np.clip(mag / ventana, 0, 1) * 255.0).astype(np.uint8)
    im = Image.fromarray(a8, mode="L")
    im = im.resize((im.width * escala, im.height * escala),
                   Image.LANCZOS).convert("RGB")
    d = ImageDraw.Draw(im)
    d.rectangle([0, im.height - alto_franja, im.width, im.height], fill=(0, 0, 0))
    et = _etiqueta_te(te_us)
    f = _fuente(fuente_sz)
    eb = d.textbbox((0, 0), et, font=f)
    d.text(((im.width - (eb[2] - eb[0])) / 2,
            im.height - alto_franja / 2 - (eb[3] - eb[1]) / 2 - eb[1]),
           et, fill=(255, 255, 255), font=f)
    return im


def generar_collages(carpeta_algoritmo: str) -> Dict[str, str]:
    """Genera canónico + primer corte en <algo>/png/collage/ (carpeta propia).

    Returns:
        {"canonico": ruta, "primer_corte": ruta, "ventana": float}
    """
    tes, mags = _cargar_magnitudes(carpeta_algoritmo)
    if not mags:
        raise ValueError("no hay .npy complejos en %s/numpy/complex"
                         % carpeta_algoritmo)
    ventana = max(float(np.percentile(mags[0], 99.5)), 1e-12)

    # ── collage N ecos (12 → idéntico al canónico 3×4 del skill) ─────────
    paneles = [_panel(m, ventana, te, ESCALA_PANEL, ALTO_FRANJA, FUENTE_SZ)
               for m, te in zip(mags, tes)]
    cols, rows = _grilla(len(paneles))
    w, h = paneles[0].size
    canonico = Image.new("RGBA",
                         (cols * w + (cols - 1) * GAP, rows * h + (rows - 1) * GAP),
                         (0, 0, 0, 0))
    for i, im in enumerate(paneles):
        fila, col = divmod(i, cols)
        canonico.paste(im.convert("RGBA"), (col * (w + GAP), fila * (h + GAP)))

    # ── primer corte: primer eco ×4 en hoja PROPIA (orden del autor:
    # ambos en hojas separadas, no combinados)
    primer = _panel(mags[0], ventana, tes[0], ESCALA_HERO,
                    ALTO_FRANJA_HERO, FUENTE_SZ_HERO)

    # Carpeta PROPIA: png/collage/ — png/magnitude/ lo lista el análisis
    # T2* y un collage ahí contamina la serie de ecos.
    destino = os.path.join(carpeta_algoritmo, "png", "collage")
    os.makedirs(destino, exist_ok=True)
    r_can = os.path.join(destino, "collage_ute.png")
    r_pri = os.path.join(destino, "primer_corte.png")
    canonico.save(r_can, format="PNG")
    primer.save(r_pri, format="PNG")
    logger.info("collages UTE: canonico %s | primer corte %s | ventana %.6f",
                canonico.size, primer.size, ventana)
    return {"canonico": r_can, "primer_corte": r_pri, "ventana": ventana}


def verificar_canonico(ruta: str) -> Dict[str, object]:
    """Puerto del --check del skill, generalizado a N ecos.

    Deriva cols/filas del tamaño, cuenta paneles con contenido (N) y exige
    que las celdas vacías —si las hay— estén TODAS al final (sin huecos).
    """
    im = Image.open(ruta)
    a = np.array(im)
    checks = []
    paso = 512 + GAP
    if (im.width + GAP) % paso or (im.height + GAP) % paso:
        return {"ok": False,
                "checks": [{"check": "grilla de paneles 512px", "ok": False}]}
    cols, rows = (im.width + GAP) // paso, (im.height + GAP) // paso

    def chk(nombre, cond):
        checks.append({"check": nombre, "ok": bool(cond)})

    n = 0          # paneles con contenido (las vacías van solo al final)
    sin_huecos = True
    for i in range(cols * rows):
        r, c = divmod(i, cols)
        celda = a[r * paso:r * paso + 512, c * paso:c * paso + 512, 3]
        if (celda > 0).any():
            if n != i:
                sin_huecos = False
            n = i + 1

    chk("modo RGBA (fondo transparente)", im.mode == "RGBA")
    chk("grilla %d×%d de paneles 512 (+1 px separación)" % (rows, cols),
        im.size == (cols * paso - GAP, rows * paso - GAP))
    chk("hay transparencia (separaciones / celdas vacías)", (a[:, :, 3] == 0).any())
    chk("paneles con contenido: %d de %d celdas, sin huecos internos" % (n, rows * cols),
        sin_huecos and n >= 1)
    pie = a[512 - ALTO_FRANJA:512, 0:512, :3]
    chk("franja oscura al pie DEL panel 1 (TE dentro)", pie.mean() < 40)
    if n >= 2:
        fila_u, col_u = divmod(n - 1, cols)
        b1 = a[0:512 - ALTO_FRANJA, 0:512, :3].mean()
        bN = a[fila_u * paso:fila_u * paso + 512 - ALTO_FRANJA,
               col_u * paso:col_u * paso + 512, :3].mean()
        chk("decaimiento visible (panel 1 %.0f > panel %d %.0f)" % (b1, n, bN),
            b1 > bN)
    ok = all(c["ok"] for c in checks)
    return {"ok": ok, "n_ecos": n, "grilla": [rows, cols], "checks": checks}


def buscar_recon(carpeta: str, algoritmo: str,
                 fecha: Optional[str] = None) -> Optional[str]:
    """Encuentra <algo>/ de la recon más reciente llamada <carpeta>."""
    from app.core.config import RESULTS_DIR
    fechas = [fecha] if fecha else sorted(
        (d for d in os.listdir(RESULTS_DIR)
         if os.path.isdir(os.path.join(RESULTS_DIR, d))), reverse=True)
    for f in fechas:
        ruta = os.path.join(RESULTS_DIR, f, carpeta, algoritmo)
        if os.path.isdir(os.path.join(ruta, "numpy", "complex")):
            return ruta
        # también la variante alineadas (magnitude_alineadas) comparte complex
    return None
