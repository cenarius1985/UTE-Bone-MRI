"""
Servicio de la segmentación metaheurística.

La búsqueda y la clasificación de niveles se ejecutan en Julia.
La API conserva la selección de la ROI y las rutas de los archivos.
"""

import os
import json
import time
from pathlib import Path

import cv2
import numpy as np

from app.core.config import TIMEZONE
from app.core.seg_job_manager import seg_job_manager
from app.core.storage import build_job_path, public_file_url
from app.schemas.segmentation import (
    SegmentationDefaults,
    SegmentationOptions,
    SegRunRequest,
    ValidateRequest,
    ValidateResponse,
)
from app.services.input_resolver import InputResolveError, resolve_input
from src.configuracion import Config
from src.segmentacion import segment_roi
from src.utils import calculate_psnr, calculate_ssim


OBJECTIVES = ["Kapur", "Otsu", "Tsallis"]

# Dimensiones expuestas: nº de umbrales (clases = dimension + 1). Rango más amplio
# que `Config.DIMENSIONS_LIST` (que es sólo para corridas batch del script).
DIMENSIONS = [2, 3, 4, 5, 6, 7, 8, 9]

# Combinación por defecto que se sugiere al abrir la etapa. GWO + Otsu con 2
# umbrales es la que se pidió como punto de partida habitual; el usuario puede
# cambiar las tres en la UI. GWO está en `Config.ALGORITHMS`, Otsu en
# `OBJECTIVES` y 2 en `DIMENSIONS` — si alguna dejara de estarlo, el desplegable
# la mostraría seleccionada pero sin opción, así que se validan aquí.
DEFAULTS = SegmentationDefaults(
    metaheuristic="GWO", objective="Otsu", dimension=2, pop_size=30, epochs=50,
)
assert DEFAULTS.metaheuristic in Config.ALGORITHMS, "default fuera de ALGORITHMS"
assert DEFAULTS.objective in OBJECTIVES, "default fuera de OBJECTIVES"
assert DEFAULTS.dimension in DIMENSIONS, "default fuera de DIMENSIONS"


def get_options() -> SegmentationOptions:
    """Opciones configurables — metaheurísticas desde Config.ALGORITHMS."""
    return SegmentationOptions(
        metaheuristics=list(Config.ALGORITHMS),
        objectives=OBJECTIVES,
        dimensions=DIMENSIONS,
        defaults=DEFAULTS,
    )


def validate_config(req: ValidateRequest) -> ValidateResponse:
    """Valida la combinación antes de lanzar el job (Etapa 5)."""
    errores: list[str] = []
    advertencias: list[str] = []

    if req.metaheuristic not in Config.ALGORITHMS:
        errores.append(
            f"Metaheurística '{req.metaheuristic}' no soportada. "
            f"Opciones: {', '.join(Config.ALGORITHMS)}."
        )
    if req.objective not in OBJECTIVES:
        errores.append(
            f"Función objetivo '{req.objective}' no soportada. "
            f"Opciones: {', '.join(OBJECTIVES)}."
        )
    if not (2 <= req.dimension <= 9):
        errores.append(f"La dimensión debe estar entre 2 y 9 (recibido {req.dimension}).")
    if req.pop_size < 5:
        errores.append(f"pop_size debe ser ≥ 5 (recibido {req.pop_size}).")
    if req.epochs < 5:
        errores.append(f"epochs debe ser ≥ 5 (recibido {req.epochs}).")

    # Advertencias de costo (no bloquean la ejecución)
    if not errores:
        carga = req.dimension * req.pop_size * req.epochs
        if req.dimension >= 8:
            advertencias.append(
                "Dimensión alta (≥8): el espacio de búsqueda crece y el ajuste puede "
                "tardar y ser menos estable. Considera subir pop_size/epochs."
            )
        if carga >= 8 * 50 * 100:  # ~ dim8 * pop50 * epoch100
            advertencias.append(
                "Configuración pesada (dimension × pop_size × epochs alto): el job "
                "puede tardar varios minutos."
            )

    return ValidateResponse(valid=not errores, errores=errores, advertencias=advertencias)


# ── Etapa 5 — Ejecución del job metaheurístico ──────────────────────────────


def _build_levels_preview(out_path: Path, base8, labels, level_masks) -> None:
    """
    Genera un collage etiquetado de los `dim+1` niveles para que el usuario elija
    el nivel del hueso en la Etapa 6. Sólo visual (matplotlib Agg).
    """
    import matplotlib.pyplot as plt

    n = len(level_masks)
    cols = n + 2  # original + labels + cada nivel
    fig, axes = plt.subplots(1, cols, figsize=(2.6 * cols, 3.0))
    axes[0].imshow(base8, cmap="gray")
    axes[0].set_title("Original (8-bit)", fontsize=9)
    axes[1].imshow(labels, cmap="nipy_spectral")
    axes[1].set_title("Niveles (labels)", fontsize=9)
    for k, m in enumerate(level_masks):
        ax = axes[k + 2]
        ax.imshow(m, cmap="gray")
        ax.set_title(f"Nivel {k}", fontsize=9)
    for ax in axes:
        ax.axis("off")
    fig.tight_layout()
    fig.savefig(out_path, dpi=110, bbox_inches="tight")
    plt.close(fig)


def run_segmentation(job_id: str, req: SegRunRequest) -> None:
    """
    Pipeline pesado (corre en background): carga la imagen, normaliza a 8-bit
    (las funciones objetivo asumen 256 bins / rango 0-255), ejecuta la
    metaheurística (`run_algorithm`), genera los `dim+1` niveles con
    `segment_image` y persiste artefactos + metadata.json.

    NO modifica la imagen original en disco — la normalización a 8-bit es interna
    y la geometría se mantiene 1:1 (sin resize) para que las máscaras/grosor de
    etapas posteriores queden en coordenadas de píxel original.
    """
    seg_job_manager.mark_running(job_id)
    t0 = time.perf_counter()
    try:
        # 1. Resolver la imagen según la fuente (reconstrucción UTE o DICOM src_) —
        #    punto de convergencia único (input_resolver). Preserva profundidad original.
        try:
            resolved = resolve_input(
                req.source_type,
                src_id=req.src_id,
                date=req.date,
                folder=req.folder,
                algorithm=req.algorithm,
                image_type=req.image_type,
                filename=req.filename,
            )
        except InputResolveError as exc:
            seg_job_manager.mark_failed(job_id, f"Imagen no disponible: {exc}")
            return

        original = cv2.imread(str(resolved.image_path), cv2.IMREAD_ANYDEPTH | cv2.IMREAD_GRAYSCALE)
        if original is None:
            seg_job_manager.mark_failed(job_id, f"No se pudo leer la imagen: {resolved.image_path.name}")
            return

        # 2. Región de interés (polígono) o imagen completa. El algoritmo segmenta
        #    SÓLO dentro del ROI → reduce el ruido/artefactos de la imagen radial.
        H, W = original.shape
        if req.roi_polygon and len(req.roi_polygon) >= 3:
            roi_mask = np.zeros((H, W), np.uint8)
            pts = np.array([[int(x), int(y)] for x, y in req.roi_polygon], dtype=np.int32)
            cv2.fillPoly(roi_mask, [pts], 1)
            roi_mask = roi_mask.astype(bool)
        else:
            roi_mask = np.ones((H, W), dtype=bool)
        if int(roi_mask.sum()) < 16:
            seg_job_manager.mark_failed(job_id, "El ROI es demasiado pequeño o vacío.")
            return

        # 3. Límites ROBUSTOS auto-ajustados al rango real (16-bit) de la imagen en el
        #    ROI. Se usan percentiles para EXCLUIR píxeles aislados (spikes/artefactos
        #    radiales) que no representan el máximo real — el espacio de búsqueda del
        #    algoritmo bio-inspirado se acota a [rmin, rmax] de intensidades reales.
        p_low = float(req.robust_percentile)
        (rmin, rmax, best_fitness, best_thresholds, convergence,
         base8, level_masks, labels) = segment_roi(original, roi_mask, req)

        thresholds_16bit = [round(rmin + (t / 255.0) * (rmax - rmin), 2) for t in best_thresholds]
        bounds = {
            "lb_8bit": 0.0, "ub_8bit": 255.0,
            "search_min_16bit": round(rmin, 2), "search_max_16bit": round(rmax, 2),
            "raw_min_16bit": round(float(original.min()), 2),
            "raw_max_16bit": round(float(original.max()), 2),
            "robust_percentile": p_low,
        }
        roi_area_px = int(roi_mask.sum())

        # Métricas sobre el ROI (ambas en [0,255], fuera del ROI = 0)
        base8_roi = (base8 * roi_mask).astype(np.uint8)
        psnr = float(calculate_psnr(base8_roi, labels))
        ssim_val = float(calculate_ssim(base8_roi, labels))

        # 8. Persistir artefactos en {SEGMENTACION_DIR}/{date}/{folder}/{seg_id}/
        #    (para DICOM, job_parent = ("dicom", src_id))
        job_dir = build_job_path(job_id, *resolved.job_parent)
        (job_dir / "levels").mkdir(parents=True, exist_ok=True)

        np.save(job_dir / "thresholds.npy", np.asarray(best_thresholds, dtype=np.float32))
        np.save(job_dir / "labels.npy", labels)
        np.save(job_dir / "convergence.npy", np.asarray(convergence, dtype=np.float32))
        np.save(job_dir / "roi_mask.npy", roi_mask.astype(np.uint8))

        # Un PNG por nivel (overlay del nivel sobre la anatomía) para que el
        # frontend muestre imágenes clickeables en vez de un collage + selector.
        from app.services.overlay_service import overlay_mask_on_image
        level_urls = []
        level_preview_urls = []
        for k, m in enumerate(level_masks):
            np.save(job_dir / "levels" / f"level_{k:02d}.npy", m)
            level_urls.append(public_file_url(job_dir, f"levels/level_{k:02d}.npy"))
            overlay_mask_on_image(original, m, job_dir / "levels" / f"level_{k:02d}.png",
                                  color="orange", alpha=0.55)
            level_preview_urls.append(public_file_url(job_dir, f"levels/level_{k:02d}.png"))

        _build_levels_preview(job_dir / "levels_preview.png", base8, labels, level_masks)

        elapsed = round(time.perf_counter() - t0, 2)
        metrics = {
            "best_fitness": round(float(best_fitness), 4),
            "psnr": round(psnr, 3),
            "ssim": round(ssim_val, 4),
        }

        # metrics.json + metadata.json (fuente de verdad sin Parse — Etapa 15)
        (job_dir / "metrics.json").write_text(
            json.dumps(metrics, indent=2), encoding="utf-8"
        )
        from datetime import datetime
        metadata = {
            "motor_segmentacion": "Julia",
            "backend_julia": os.getenv("JULIA_BACKEND", "cpu"),
            "job_id": job_id,
            "tipo": "segmentacion_metaheuristica",
            "created_at": datetime.now(tz=TIMEZONE).isoformat(),
            "completed_at": datetime.now(tz=TIMEZONE).isoformat(),
            "elapsed_s": elapsed,
            "input": resolved.input_meta,
            "params": {
                "metaheuristic": req.metaheuristic,
                "seed": req.seed,
                "effective_epochs": len(convergence),
                "effective_pop_size": 10 if req.mode == "TEST" else req.pop_size,
                "objective": req.objective,
                "dimension": req.dimension,
                "pop_size": req.pop_size,
                "epochs": req.epochs,
                "mode": req.mode,
                "roi_polygon": req.roi_polygon,
                "robust_percentile": p_low,
            },
            "refs": {"seg_ref": None, "mask_ref": None},
            "stats": metrics,
            "bounds": bounds,
            "thresholds_16bit": thresholds_16bit,
            "roi_area_px": roi_area_px,
            "n_levels": len(level_masks),
            "sujeto_id": resolved.sujeto_id,
            "analysis_id": req.analysis_id,
            "pixel_spacing_mm": resolved.pixel_spacing_mm,
            "pixel_spacing_source": resolved.pixel_spacing_source,
            "parse_object_id": None,
        }
        (job_dir / "metadata.json").write_text(
            json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8"
        )

        # 9. Completar el job
        seg_job_manager.mark_completed(
            job_id,
            thresholds=[float(t) for t in best_thresholds],
            thresholds_16bit=thresholds_16bit,
            bounds=bounds,
            roi_area_px=roi_area_px,
            n_levels=len(level_masks),
            levels_preview_url=public_file_url(job_dir, "levels_preview.png"),
            level_urls=level_urls,
            level_preview_urls=level_preview_urls,
            labels_url=public_file_url(job_dir, "labels.npy"),
            convergence_url=public_file_url(job_dir, "convergence.npy"),
            metrics=metrics,
            elapsed_s=elapsed,
        )
        # El historial (/analysis) lee del disco con caché: este job termina en
        # BACKGROUND (sin request asociado → el middleware de main.py no lo ve),
        # así que la caché se invalida aquí para que el job aparezca al instante.
        from app.services.analysis_service import invalidate_jobs_cache
        invalidate_jobs_cache()
    except Exception as exc:  # noqa: BLE001 — el job manager registra el error
        seg_job_manager.mark_failed(job_id, f"{type(exc).__name__}: {exc}")
