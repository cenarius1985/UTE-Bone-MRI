"""
Servicio de Índice de Porosidad dual-eco por píxel (PRD 12).

    PI(x, y) = 100 · S(TE_largo) / S(TE_corto)

sobre la `valid_mask` del mapa T2* elegido, con señal CRUDA por eco — la MISMA
definición del PI clásico del export de analisis-t2 (M8) y de la literatura
dual-eco (Rajapakse/Jerban). Por qué no se evalúa el ajuste mono:

  1. Con T2* cortical de cientos de µs, 100·exp(-ΔTE/T2) a ΔTE clínicos
     (30 µs → 12 200 µs) colapsa a ~10⁻¹⁵ % en todo el mapa.
  2. Aunque no colapsara, PI_fit es transformación monótona del propio mapa
     T2: sería el mismo mapa recoloreado, cero información nueva.

El PI crudo retiene en el eco largo los componentes lentos (agua de poro,
grasa/médula por volumen parcial) — justo lo que el PI debe medir. La razón
corta cualquier factor de escala GLOBAL de la serie; el piso de ruido Rician
queda como en la definición ROI (sin corrección, por paridad con el Excel).

Espacio de señal = el MISMO que usó el ajuste del mapa:
  - total (t2_*)            → `resolver_serie(..., exigir_alineadas=True)`
  - water/fat (t2w_/t2f_*)  → `metadata.input.series_dir` (only_water/only_fat)

Sólo lee 2 ecos + la máscara guardada ⇒ recalcula cualquier mapa YA calculado
sin re-correr el ajuste pixel-wise.
"""

import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

from app.core.config import MAPAS_T2_DIR, RESULTS_DIR
from app.core.storage import public_file_url, resolve_job_path
from app.services.encuadre import ENCUADRE_COMPLETA, ENCUADRE_MASCARA
from app.services.fuente_datos import describir_fuente
from app.services.t2_pixel_service import _extract_te_us, resolver_serie


# ── Errores ──────────────────────────────────────────────────────────────────


class PiError(Exception):
    """Error de validación (mapea a 400)."""


class PiNotFoundError(Exception):
    """Job/archivo no encontrado (mapea a 404)."""


_T2_ID_RE = re.compile(r"^t2[wf]?_\d{8}_\d{6}_[0-9a-f]{6}$")

# Rango de color por defecto del mapa: el PI es un porcentaje, así que su
# escala natural es 0–100 % y es la misma para todos los mapas —un color es el
# mismo PI en cualquier mapa o sujeto. `auto` (p5–p95 del propio mapa) se pide
# expresamente.
PI_ESCALA_FIJA = "0-100"
PI_ESCALA_AUTO = "auto"
PI_RANGO_FIJO_PCT = (0.0, 100.0)


# ── Localización de la serie fuente ──────────────────────────────────────────


def _series_dir_for_job(job_dir: Path, meta: dict) -> Tuple[Path, str]:
    """
    Carpeta de la serie de la que leer los 2 ecos, según el tipo de mapa.

    Los mapas water/fat guardan `input.series_dir` relativo a MAPAS_T2_DIR
    (only_water/only_fat de la separación hmrGC); el total se resuelve con el
    mismo criterio de preferencia que usó su propio ajuste.
    """
    serie_rel = (meta.get("input") or {}).get("series_dir")
    if serie_rel:
        p = Path(MAPAS_T2_DIR) / serie_rel
        if not p.exists():
            raise PiNotFoundError(f"Serie del mapa no encontrada: {p}")
        return p, describir_fuente(p)

    inp = meta.get("input") or {}
    date, folder = inp.get("date"), inp.get("folder")
    algorithm = inp.get("algoritmo")
    image_type = inp.get("image_type", "magnitude")
    if not (date and folder and algorithm):
        raise PiNotFoundError(
            "metadata.json del mapa no tiene input (date/folder/algoritmo) ni "
            "series_dir: no se puede localizar la serie fuente del PI."
        )
    p = resolver_serie(date, folder, algorithm, image_type, exigir_alineadas=True)
    if not p.exists():
        raise PiNotFoundError(
            f"No se encontró serie alineada: {p}. El PI necesita los ecos de la "
            "misma serie con la que se calculó el mapa."
        )
    return p, describir_fuente(p)


def _nearest_echo(series_dir: Path, target_us: float) -> Tuple[float, Path]:
    """Eco disponible más cercano al TE objetivo dentro de la serie."""
    candidates = []
    for p in sorted(series_dir.glob("*.npy")) + sorted(series_dir.glob("*.png")):
        te = _extract_te_us(p.name)
        if te is not None:
            candidates.append((te, p))
    if not candidates:
        raise PiNotFoundError(
            f"La serie no tiene ecos con TE reconocible: {series_dir}"
        )
    te, p = min(candidates, key=lambda t: abs(t[0] - target_us))
    return te, p


def _load_echo_image(path: Path) -> np.ndarray:
    """Carga un eco como float64 (NPY complejo → módulo; PNG 16-bit → cuentas)."""
    if path.suffix.lower() == ".npy":
        datos = np.load(str(path))
        return np.abs(datos) if np.iscomplexobj(datos) else datos.astype(np.float64)
    img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if img is None:
        raise PiNotFoundError(f"No se pudo leer el eco: {path.name}")
    return img.astype(np.float64)


# ── Rejilla de TEs disponibles del mapa ─────────────────────────────────────

# Las separaciones antiguas grabaron los ecos water/fat con nombres truncados
# (29/59/…/12199 — bug de astype(int) sobre el round-trip a segundos, corregido
# con np.round). El eco ES el del protocolo; si el TE leído de la serie difiere
# de la rejilla canónica del recon en ≤ esta tolerancia, se REPORTA el canónico.
_TOLERANCIA_ETIQUETA_US = 2.0


def _rejilla_canonica(meta: dict) -> list:
    """Rejilla del protocolo según png/magnitude de la reconstrucción del job."""
    inp = meta.get("input") or {}
    date, folder, algorithm = inp.get("date"), inp.get("folder"), inp.get("algoritmo")
    if not (date and folder and algorithm):
        return []
    mag_dir = Path(RESULTS_DIR) / date / folder / str(algorithm).lower() / "png" / "magnitude"
    tes = [_extract_te_us(p.name) for p in sorted(mag_dir.glob("*.png"))]
    return sorted({float(t) for t in tes if t is not None})


def _alinear_etiqueta_canonica(te: float, canonica: list) -> float:
    """TE a REPORTAR: el canónico del recon si está dentro de la tolerancia."""
    if not canonica:
        return te
    mejor = min(canonica, key=lambda t: abs(t - te))
    if abs(mejor - te) <= _TOLERANCIA_ETIQUETA_US:
        return mejor
    return te


def listar_tes(t2_map_id: str) -> list:
    """
    TEs (µs, únicos y ordenados) que alimenta los SELECTS del PI.

    Fuente primaria: la REJILLA CANÓNICA de la reconstrucción
    (`{RESULTS_DIR}/{date}/{folder}/{algo}/png/magnitude`) — la misma lista que
    ve el selector de analisis-t2. Las series derivadas NO sirven como rejilla
    del selector: hmrGC renombraba los ecos desplazados (only_water/only_fat
    29/59/…/12 199 vs protocolo 30/60/…/12 200), y ofrecerlos mezclados
    duplica valores y confunde. El cálculo sigue leyendo su serie real y ancla
    al eco más cercano (los efectivos viajan en la respuesta).

    Fallbacks: `metadata.input.te_us_list` (recons sin png/magnitude) →
    escaneo de la carpeta de la serie.
    """
    if not _T2_ID_RE.match(t2_map_id):
        raise PiError(f"t2_map_id inválido: '{t2_map_id}'")
    job_dir = resolve_job_path(t2_map_id)
    if job_dir is None:
        raise PiNotFoundError(f"Mapa T2 '{t2_map_id}' no encontrado.")

    meta = {}
    meta_path = job_dir / "metadata.json"
    if meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))

    tes = _rejilla_canonica(meta)
    if tes:
        return tes

    tes = (meta.get("input") or {}).get("te_us_list")
    if tes:
        return sorted({float(t) for t in tes})

    series_dir, _ = _series_dir_for_job(job_dir, meta)
    encontrados = []
    for p in sorted(series_dir.glob("*.npy")) + sorted(series_dir.glob("*.png")):
        te = _extract_te_us(p.name)
        if te is not None:
            encontrados.append(float(te))
    if not encontrados:
        raise PiNotFoundError(
            f"No se pudieron extraer TEs de la serie del mapa: {series_dir}"
        )
    return sorted(set(encontrados))


def pi_previo(t2_map_id: str) -> Optional[Dict[str, object]]:
    """
    Último PI generado para el mapa (recálculo PERSISTIDO), si existe.

    Lee `metadata.pi` (grabado por cada pi-overlay) y verifica que los archivos
    sigan en disco. Devuelve un dict con la MISMA forma que la respuesta de
    pi-overlay, para que el frontend muestre el PI ya calculado sin volver a
    pedir nada al abrir un mapa del historial.
    """
    job_dir = resolve_job_path(t2_map_id)
    if job_dir is None:
        return None
    meta_path = job_dir / "metadata.json"
    if not meta_path.exists():
        return None
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    pi = meta.get("pi")
    if not isinstance(pi, dict):
        return None
    if not (job_dir / "PI_overlay.png").exists():
        return None
    # Con qué rango se pintó. Los anteriores al registro de la escala sólo
    # pueden ser la fija si el rango guardado es exactamente 0–100; cualquier
    # otro fue automático (o manual) y se lee como «auto»: lo que importa es
    # que NO es la escala fija.
    escala = pi.get("escala")
    if escala not in (PI_ESCALA_FIJA, PI_ESCALA_AUTO):
        es_fijo = pi.get("vmin") == PI_RANGO_FIJO_PCT[0] and pi.get("vmax") == PI_RANGO_FIJO_PCT[1]
        escala = PI_ESCALA_FIJA if es_fijo else PI_ESCALA_AUTO
    # Con qué encuadre se pintó. Los anteriores al encuadre son la imagen
    # completa, y así se leen: la interfaz los vuelve a pintar en la máscara.
    encuadre = pi.get("encuadre")
    if encuadre not in (ENCUADRE_MASCARA, ENCUADRE_COMPLETA):
        encuadre = ENCUADRE_COMPLETA
    return {
        "t2_map_id": t2_map_id,
        "overlay_url": public_file_url(job_dir, "PI_overlay.png"),
        "colorbar_url": public_file_url(job_dir, "PI_colorbar.png"),
        "pi_map_url": public_file_url(job_dir, "PI_map.npy"),
        # Figura de publicación (generaciones nuevas); None si aún no existe
        "figura_url": (
            public_file_url(job_dir, "PI_figura.png")
            if (job_dir / "PI_figura.png").exists() else None
        ),
        "te_corto_efectivo_us": pi.get("te_corto_efectivo_us"),
        "te_largo_efectivo_us": pi.get("te_largo_efectivo_us"),
        "fuente": pi.get("fuente", {}),
        "stats": pi.get("stats", {}),
        "params": {
            "te_corto_us": pi.get("te_corto_us"),
            "te_largo_us": pi.get("te_largo_us"),
            "vmin_pi": pi.get("vmin"),
            "vmax_pi": pi.get("vmax"),
            "escala": escala,
            "encuadre": encuadre,
            "colormap": pi.get("colormap"),
            "alpha": pi.get("alpha"),
            "base_te_us": pi.get("base_te_us"),
            "generated_at": pi.get("generated_at"),
        },
    }


# ── Cálculo del mapa PI ──────────────────────────────────────────────────────


def compute_pi_map(
    t2_map_id: str,
    te_corto_us: float,
    te_largo_us: float,
) -> Dict[str, object]:
    """
    PI dual-eco crudo por píxel sobre la máscara del job.

    Los TEs se anclan a los ecos disponibles más cercanos (y se devuelven los
    efectivos — mismo contrato que el export M8 de analisis-t2). Requiere que
    queden en ecos DISTINTOS.
    """
    if not _T2_ID_RE.match(t2_map_id):
        raise PiError(f"t2_map_id inválido: '{t2_map_id}'")
    if te_largo_us <= te_corto_us:
        raise PiError(
            f"te_largo_us ({te_largo_us}) debe ser > te_corto_us ({te_corto_us})."
        )

    job_dir = resolve_job_path(t2_map_id)
    if job_dir is None or not (job_dir / "valid_mask.npy").exists():
        raise PiNotFoundError(
            f"Mapa T2 '{t2_map_id}' no encontrado (falta valid_mask.npy)."
        )

    meta = {}
    meta_path = job_dir / "metadata.json"
    if meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))

    series_dir, fuente = _series_dir_for_job(job_dir, meta)
    te_c, path_c = _nearest_echo(series_dir, te_corto_us)
    te_l, path_l = _nearest_echo(series_dir, te_largo_us)
    if te_c == te_l:
        raise PiError(
            f"TE corto ({te_corto_us} µs) y TE largo ({te_largo_us} µs) anclan al "
            f"MISMO eco disponible ({te_c} µs) en {series_dir.name}: eliga TEs "
            "más separados."
        )
    # Etiqueta a REPORTAR: las separaciones viejas grabaron nombres truncados
    # (29/12199 en vez de 30/12200 — bug de astype(int)). El eco es el mismo;
    # si difiere del protocolo en ≤2 µs se reporta el canónico (el ΔTE —y por
    # tanto el PI— queda idéntico). La LECTURA sigue siendo del archivo real.
    canonica = _rejilla_canonica(meta)
    te_c = _alinear_etiqueta_canonica(te_c, canonica)
    te_l = _alinear_etiqueta_canonica(te_l, canonica)

    S_c = _load_echo_image(path_c)
    S_l = _load_echo_image(path_l)
    if S_c.shape != S_l.shape:
        raise PiError(
            f"Los ecos {path_c.name} y {path_l.name} difieren en shape "
            f"({S_c.shape} vs {S_l.shape})."
        )

    valid_mask = np.load(job_dir / "valid_mask.npy").astype(bool)
    if valid_mask.shape != S_c.shape[:2]:
        raise PiError(
            f"valid_mask shape {valid_mask.shape} != serie {S_c.shape[:2]}. "
            "El mapa no corresponde a esta serie."
        )

    from app.core.julia_worker import execute
    pi_map = np.full(valid_mask.shape, np.nan, dtype=np.float32)
    pairs = np.column_stack((S_c[valid_mask], S_l[valid_mask]))
    if len(pairs):
        pi_map[valid_mask] = execute("pi", pairs, len(pairs))

    vals = pi_map[np.isfinite(pi_map)]
    stats = {
        "n_pixels": int(vals.size),
        "pi_mean": float(np.mean(vals)) if vals.size else None,
        "pi_median": float(np.median(vals)) if vals.size else None,
        "pi_p05": float(np.percentile(vals, 5)) if vals.size else None,
        "pi_p95": float(np.percentile(vals, 95)) if vals.size else None,
        # El PI puede pasar de 100 % por el ruido (S_largo > S_corto). En la
        # escala 0–100 esos píxeles se pintan como 100: se cuentan, no se esconden.
        "n_sobre_100": int((vals > 100.0).sum()),
    }

    return {
        "pi_map": pi_map,
        "te_corto_efectivo_us": float(te_c),
        "te_largo_efectivo_us": float(te_l),
        "fuente": fuente,
        "stats": stats,
    }


def record_pi_in_metadata(job_dir: Path, pi_info: dict) -> None:
    """Deja trazabilidad de la última generación del PI (best-effort)."""
    try:
        meta_path = job_dir / "metadata.json"
        meta = (
            json.loads(meta_path.read_text(encoding="utf-8"))
            if meta_path.exists() else {}
        )
        meta["pi"] = pi_info
        meta_path.write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8",
        )
    except Exception:
        pass
