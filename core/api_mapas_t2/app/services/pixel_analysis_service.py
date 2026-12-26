"""
Servicio de análisis T2* pixel-wise sobre una máscara ARBITRARIA (Etapa 3 de la
feature "selección por decaimiento rápido").

Reutiliza el núcleo `fit_pixels()` y los helpers de carga/SNR de
`t2_pixel_service.py`. La diferencia con Etapa 5 es la FUENTE de la máscara: aquí
llega en el request (`PixelMask`, producida por el módulo de segmentación) en vez
de un `segmentation_id` de mapas-t2.

Salida persistida en `{MAPAS_T2_DIR}/{date}/{folder}/{px_id}/`:
  - pixel_table.npy   → (N, 5) float32: columnas [x, y, T2_us, T2_std_us, R2]
                        (una fila por píxel convergido)
  - anatomy.npy       → (Ny, Nx) uint16: primer eco, para el overlay de /select (Etapa 4)
  - metadata.json     → input, params, stats

La selección por percentil (Etapa 4) opera sobre `pixel_table.npy` (barato,
sin re-ajustar).
"""

import json
import logging
import math
import re
import shutil
import time
from datetime import datetime
from pathlib import Path
from typing import Tuple

import cv2
import numpy as np

from app.core.config import MAPAS_T2_DIR, TIMEZONE
from app.services.fuente_datos import describir_fuente
from app.core.pixel_analysis_job_manager import (
    PixelAnalysisJobManager,
    pixel_analysis_job_manager,
)
from app.core.storage import build_job_path, public_file_url, resolve_job_path
from app.schemas.pixel_analysis import PixelAnalysisRequest, PixelMask
from app.services.overlay_service import generate_overlay

# Reutilización del núcleo de Etapa 5 (extraído en Etapa 2).
from app.services.t2_pixel_service import (
    T2PixelAlignedNotFoundError,
    _compute_valid_mask,
    _escalar_a_cuentas,
    _load_aligned_series,
    resolver_serie,
    _validate_path_components,
    fit_pixels,
)

from app.core.config import RESULTS_DIR


logger = logging.getLogger(__name__)


class PixelAnalysisError(Exception):
    pass


class PixelAnalysisNotFoundError(PixelAnalysisError):
    pass


# ── Resolución del espacio de la serie (crudas vs alineadas) ──────────────────
#
# Misma regla que la ROI clásica (`api_modelo_tricomponente/resolve_image_folder`):
# se usa la serie ALINEADA sólo si se pidió Y existe en disco; en cualquier otro
# caso se cae a las CRUDAS. La alineación NUNCA es obligatoria — si el paciente no
# se movió, evitarla no manipula la imagen (menos sesgo en el ajuste de relajación).


def _read_align_info(aligned_dir: Path) -> dict:
    """Detalle técnico de la alineación (método/desplazamiento/N/fecha) para la UI."""
    info: dict = {"espacio": "alineadas", "metodo": "ECC"}
    metrics_path = aligned_dir / "metrics.json"
    if metrics_path.exists():
        try:
            data = json.loads(metrics_path.read_text(encoding="utf-8"))
            dp = data.get("desplazamiento_promedio")
            dm = data.get("desplazamiento_max")
            ni = data.get("n_imagenes")
            info["desplazamiento_promedio_px"] = float(dp) if dp is not None else None
            info["desplazamiento_max_px"] = float(dm) if dm is not None else None
            info["n_imagenes"] = int(ni) if ni is not None else None
        except Exception:
            logger.warning("metrics.json ilegible en %s", metrics_path)
        try:
            info["fecha"] = datetime.fromtimestamp(
                metrics_path.stat().st_mtime, tz=TIMEZONE
            ).isoformat()
        except Exception:
            pass
    return info


def _resolve_series_dir(request: PixelAnalysisRequest) -> Tuple[Path, dict]:
    """
    Devuelve (carpeta_de_la_serie, align_info).

    Delega en `resolver_serie` (Etapa 2), que prioriza NPY crudo sobre PNG.
    Antes miraba SÓLO carpetas PNG, así que este análisis leía el decaimiento
    aplanado por el `echo_scale_factor` mientras el tricomponente —que ajusta
    estos mismos píxeles— leía el crudo. Las coordenadas casaban y nada fallaba;
    simplemente selección y ajuste salían de datos distintos.

    `usar_alineadas` sigue siendo decisión del usuario: si lo pone en False no se
    buscan carpetas alineadas, y si las pide pero no existen se cae a las crudas
    igual que antes. Alinear manipula la imagen y puede sesgar el ajuste, así que
    no se fuerza.
    """
    series_dir = resolver_serie(
        request.date, request.folder, request.algorithm, request.image_type,
        preferir_alineadas=request.usar_alineadas,
    )

    if not series_dir.exists() or not (
        any(series_dir.glob("*.npy")) or any(series_dir.glob("*.png"))
    ):
        raise T2PixelAlignedNotFoundError(
            f"No se encontró ninguna serie para "
            f"{request.algorithm}/{request.image_type}. Se buscó, por orden: "
            f"numpy/complex_alineadas, numpy/complex, png/{{tipo}}_alineadas y "
            f"png/{{tipo}}. Verifique que la reconstrucción tenga imágenes."
        )

    # `align_info` describe el espacio para la advertencia de la UI. Se mantiene
    # el contrato existente (`espacio`: alineadas | crudas) y se le añade de qué
    # formato salió, que es lo que decide si el T2 está inflado.
    alineadas = series_dir.name.endswith("_alineadas")
    info = _read_align_info(series_dir) if alineadas else {"espacio": "crudas"}
    info.update(describir_fuente(series_dir))
    return series_dir, info


_PX_ID_RE = re.compile(r"^px_\d{8}_\d{6}_[0-9a-f]{6}$")


# ── Resolución de la máscara de entrada ───────────────────────────────────────


def build_mask(mask: PixelMask, shape: Tuple[int, int]) -> np.ndarray:
    """
    Convierte una `PixelMask` (coords / polygons / rle) en un array booleano
    `(Ny, Nx)` en el espacio de la imagen alineada.
    """
    Ny, Nx = shape
    m = np.zeros((Ny, Nx), dtype=bool)

    if mask.format == "coords":
        for xy in mask.coords or []:
            x, y = int(xy[0]), int(xy[1])
            if 0 <= x < Nx and 0 <= y < Ny:
                m[y, x] = True

    elif mask.format == "polygons":
        ext = np.array(mask.polygon_external, dtype=np.int32)
        me = np.zeros((Ny, Nx), dtype=np.uint8)
        cv2.fillPoly(me, [ext], 1)
        if mask.polygon_internal:
            inn = np.array(mask.polygon_internal, dtype=np.int32)
            mi = np.zeros((Ny, Nx), dtype=np.uint8)
            cv2.fillPoly(mi, [inn], 1)
            m = (me > 0) & (mi == 0)          # anillo cortical
        else:
            m = me > 0

    elif mask.format == "rle":
        h, w = int(mask.shape[0]), int(mask.shape[1])
        if (h, w) != (Ny, Nx):
            raise PixelAnalysisError(
                f"RLE shape {(h, w)} != imagen alineada {(Ny, Nx)}. "
                "La máscara es incompatible con esta reconstrucción."
            )
        flat = np.zeros(h * w, dtype=bool)
        idx = 0
        val = False
        for c in mask.counts or []:
            c = int(c)
            flat[idx:idx + c] = val
            idx += c
            val = not val
        m = flat.reshape((h, w))

    else:  # defensivo — el schema ya restringe format
        raise PixelAnalysisError(f"Formato de máscara no soportado: {mask.format}")

    return m


# ── Pipeline principal ────────────────────────────────────────────────────────


def run_pixel_analysis(
    job_id: str,
    request: PixelAnalysisRequest,
    manager: PixelAnalysisJobManager = pixel_analysis_job_manager,
) -> None:
    """Tarea de fondo: ajuste T2* pixel-wise sobre la máscara del request."""
    manager.mark_running(job_id)
    t_start = time.time()

    try:
        _validate_path_components(
            request.date, request.folder, request.algorithm, request.image_type
        )

        # 1. Resolver el espacio de la serie: alineadas (si se pidieron y existen)
        #    o crudas. La alineación NO es obligatoria (ver _resolve_series_dir).
        series_dir, align_info = _resolve_series_dir(request)

        # 2. Cargar la serie + TEs + anatomía (primer eco). `_load_aligned_series`
        #    lee cualquier carpeta de PNGs 16-bit (crudas o alineadas).
        signal, te_us, anatomy = _load_aligned_series(series_dir)
        # Los umbrales de este modulo estan en cuentas; el NPY viene en unidades
        # fisicas. Ver _escalar_a_cuentas: un unico factor, las razones intactas.
        signal, _factor_escala = _escalar_a_cuentas(signal)
        Ny, Nx, Ne = signal.shape

        # 3. Construir la máscara de entrada en espacio alineado
        input_mask = build_mask(request.mask, (Ny, Nx))
        n_pixels_mask = int(input_mask.sum())
        if n_pixels_mask == 0:
            raise PixelAnalysisError(
                "La máscara no contiene ningún píxel dentro de la imagen alineada."
            )

        # 4. Máscara válida = máscara ∩ SNR (mismo criterio que Etapa 5)
        valid_mask, noise_std = _compute_valid_mask(
            signal, input_mask, request.threshold_snr
        )

        # 5. Ajuste pixel-wise (núcleo compartido)
        fit_res = fit_pixels(
            signal, te_us, valid_mask, noise_std, modelo=request.modelo
        )
        T2_map = fit_res["T2_map"]
        T2_std_map = fit_res["T2_std_map"]
        R2_map = fit_res["R2_map"]
        converged_map = fit_res["converged_map"]

        # 6. Tabla de píxeles convergidos: [x, y, T2_us, T2_std_us, R2]
        ys, xs = np.where(converged_map)
        pixel_table = np.column_stack([
            xs.astype(np.float32),
            ys.astype(np.float32),
            T2_map[ys, xs],
            T2_std_map[ys, xs],
            R2_map[ys, xs],
        ]).astype(np.float32)
        n_total = int(pixel_table.shape[0])

        t2_vals = pixel_table[:, 2] if n_total > 0 else np.array([], dtype=np.float32)
        t2_min = float(np.min(t2_vals)) if n_total > 0 else None
        t2_median = float(np.median(t2_vals)) if n_total > 0 else None
        t2_max = float(np.max(t2_vals)) if n_total > 0 else None

        # 7. Persistir a disco — layout JERÁRQUICO {date}/{folder}/{px_id}/
        out_dir = build_job_path(job_id, request.date, request.folder)
        out_dir.mkdir(parents=True, exist_ok=True)
        np.save(out_dir / "pixel_table.npy", pixel_table)
        np.save(out_dir / "fiable_map.npy", fit_res["fiable_map"])
        np.save(out_dir / "anatomy.npy", anatomy.astype(np.uint16))

        elapsed = time.time() - t_start
        meta = {
            "motor_ajuste": "Julia",
            "control_calidad": fit_res["control_calidad"],
            "job_id": job_id,
            "tipo": "pixel_analysis",
            "created_at": datetime.now(tz=TIMEZONE).isoformat(),
            "elapsed_s": round(elapsed, 2),
            "input": {
                "date": request.date,
                "folder": request.folder,
                "algoritmo": request.algorithm.lower(),
                "image_type": request.image_type.lower(),
                "te_us_list": te_us.tolist(),
            },
            "params": {
                "modelo": request.modelo,
                "threshold_snr": request.threshold_snr,
                "noise_std": noise_std,
                "mask_format": request.mask.format,
                "usar_alineadas_solicitado": request.usar_alineadas,
            },
            "align_info": align_info,
            "refs": {
                "segmentation_ref": None,   # la máscara llega inline, no por seg_id
                "wf_ref": None,
            },
            "files": {
                "pixel_table": "pixel_table.npy",
                "fiable": "fiable_map.npy",
                "anatomy": "anatomy.npy",
            },
            "stats": {
                "n_pixels_mask": n_pixels_mask,
                "n_pixels_valid": int(valid_mask.sum()),
                "n_pixels_fitted": n_total,
                "n_pixels_failed": fit_res["n_failed"],
                "t2_min_us": t2_min,
                "t2_median_us": t2_median,
                "t2_max_us": t2_max,
            },
        }
        (out_dir / "metadata.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        manager.mark_completed(
            job_id,
            n_pixels_mask=n_pixels_mask,
            n_pixels_total=n_total,
            t2_min_us=t2_min,
            t2_median_us=t2_median,
            t2_max_us=t2_max,
            pixel_table_url=public_file_url(out_dir, "pixel_table.npy"),
            elapsed_s=round(elapsed, 2),
            usar_alineadas_efectivo=(align_info.get("espacio") == "alineadas"),
            align_info=align_info,
        )

    except Exception as exc:
        logger.exception("Job pixel-analysis %s falló: %s", job_id, exc)
        manager.mark_failed(job_id, error=str(exc))


# ── Selección por percentil (Etapa 4) ─────────────────────────────────────────


def select_pixels(px_id: str, percentile: float, order: str = "asc") -> dict:
    """
    Ordena la tabla cacheada por T2 y devuelve el `percentile`% de píxeles con
    T2 más corto (los que decaen más rápido). `percentile=100` → todos.

    Genera además un overlay que pinta los píxeles seleccionados sobre la
    anatomía (viridis, coloreados por T2 sobre la escala de TODA la tabla para
    que al subir P los nuevos píxeles aparezcan en tonos de T2 más largo).

    Operación barata: NO re-ajusta; sólo lee `pixel_table.npy` + `anatomy.npy`.
    """
    if not _PX_ID_RE.match(px_id):
        raise PixelAnalysisError(f"pixel_analysis_id inválido: '{px_id}'")

    out_dir = resolve_job_path(px_id)
    if out_dir is None or not (out_dir / "pixel_table.npy").exists():
        raise PixelAnalysisNotFoundError(
            f"Análisis pixel-wise '{px_id}' no encontrado o sin tabla."
        )

    table = np.load(out_dir / "pixel_table.npy")   # (N, 5): x, y, T2_us, T2_std, R2
    n_total = int(table.shape[0])

    if n_total == 0:
        return {
            "pixel_analysis_id": px_id,
            "percentile": percentile,
            "order": order,
            "threshold_t2_us": None,
            "n_selected": 0,
            "n_total": 0,
            "pixels": [],
            "overlay_url": None,
        }

    # Orden por T2 (columna 2). asc = más rápidos primero (T2 corto).
    t2 = table[:, 2]
    idx = np.argsort(t2, kind="stable")
    if order == "desc":
        idx = idx[::-1]
    sorted_table = table[idx]

    n_select = min(max(1, math.ceil(n_total * percentile / 100.0)), n_total)
    sel = sorted_table[:n_select]
    threshold_t2 = float(sel[-1, 2])

    # Overlay de los píxeles seleccionados sobre la anatomía
    overlay_url = None
    anatomy_path = out_dir / "anatomy.npy"
    if anatomy_path.exists():
        anatomy = np.load(anatomy_path)
        Ny, Nx = anatomy.shape[:2]
        t2_map = np.full((Ny, Nx), np.nan, dtype=np.float32)
        sel_mask = np.zeros((Ny, Nx), dtype=bool)
        xs = np.clip(sel[:, 0].astype(int), 0, Nx - 1)
        ys = np.clip(sel[:, 1].astype(int), 0, Ny - 1)
        t2_map[ys, xs] = sel[:, 2]
        sel_mask[ys, xs] = True

        # Escala de color estable = percentil 5-95 de TODA la tabla
        vmin = float(np.percentile(t2, 5))
        vmax = float(np.percentile(t2, 95))
        if vmax <= vmin:
            vmax = vmin + 1.0

        overlay_name = f"select_p{int(round(percentile))}_overlay.png"
        generate_overlay(
            t2_map, anatomy.astype(np.uint16), sel_mask,
            out_dir / overlay_name, vmin_us=vmin, vmax_us=vmax,
        )
        overlay_url = public_file_url(out_dir, overlay_name)

    pixels = [
        {"x": int(r[0]), "y": int(r[1]), "t2_us": float(r[2]), "r2": float(r[4])}
        for r in sel
    ]

    return {
        "pixel_analysis_id": px_id,
        "percentile": percentile,
        "order": order,
        "threshold_t2_us": threshold_t2,
        "n_selected": n_select,
        "n_total": n_total,
        "pixels": pixels,
        "overlay_url": overlay_url,
    }


# ── Borrado (Etapa 10) ────────────────────────────────────────────────────────


def delete_pixel_analysis(px_id: str) -> dict:
    """
    Borra la carpeta del job `px_` (tabla + anatomy + overlays) y limpia la
    entrada en memoria del job manager. Los mapas T2 y análisis que ya
    consumieron esos píxeles NO dependen de la carpeta (los píxeles viajan
    inline), así que el borrado es seguro.
    """
    if not _PX_ID_RE.match(px_id):
        raise PixelAnalysisError(f"pixel_analysis_id inválido: '{px_id}'")

    out_dir = resolve_job_path(px_id)
    disk_deleted = False
    disk_error = None
    if out_dir is not None and out_dir.exists():
        try:
            shutil.rmtree(out_dir)
            disk_deleted = True
        except Exception as exc:
            disk_error = str(exc)
            logger.warning("No se pudo borrar %s: %s", out_dir, exc)

    job_removed = pixel_analysis_job_manager._store.pop(px_id, None) is not None

    if not (disk_deleted or job_removed):
        raise PixelAnalysisNotFoundError(
            f"Análisis pixel-wise '{px_id}' no encontrado en disco ni en memoria."
        )

    return {
        "pixel_analysis_id": px_id,
        "disk_deleted": disk_deleted,
        "disk_error": disk_error,
        "job_removed": job_removed,
        "path": str(out_dir) if out_dir else None,
    }
