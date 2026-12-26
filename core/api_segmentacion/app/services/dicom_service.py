"""
Conversor DICOM → imagen preparada (job `src_`) para el protocolo de segmentación.

Etapa 3 de la 3ª actualización — lectura del .dcm + materialización del localizer 2D
(automática). La extracción de cortes de un volumen 3D multiframe vive en la Etapa 4,
que reutiliza `materialize_array()` con el corte ya extraído.
Ver runbook docs/runbooks/contexto-segmentacion-fuente-dicom-t1-localizer.md.

Convergencia: la materialización deja `image.png` (16-bit, coords 1:1) en
`{SEGMENTACION_DIR}/{DICOM_GROUP}/{src_id}/`, que el input_resolver (Etapa 6) entrega
al MISMO punto de carga que hoy usa la reconstrucción UTE (cv2.imread ANYDEPTH). La
imagen original .dcm NUNCA se modifica.
"""

import math
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

import cv2
import numpy as np
import pydicom

from app.core.config import DICOM_GROUP, SEGMENTACION_DIR, TIMEZONE
from app.core.storage import public_file_url
from app.schemas.source import DicomSourceInfo, SliceInfo, SrcJobMetadata


class DicomError(Exception):
    """No se pudo leer o materializar el DICOM."""


# ── Lectura e inspección ─────────────────────────────────────────────────────


def load_dicom(path: Path) -> "pydicom.dataset.FileDataset":
    """Lee el .dcm (sin forzar decode de píxeles todavía)."""
    try:
        return pydicom.dcmread(str(path))
    except Exception as exc:  # noqa: BLE001
        raise DicomError(f"No se pudo leer el DICOM: {exc}") from exc


def n_frames(ds) -> int:
    """Nº de frames (1 si el atributo no existe → imagen 2D)."""
    nf = getattr(ds, "NumberOfFrames", None)
    try:
        return int(nf) if nf is not None else 1
    except (TypeError, ValueError):
        return 1


def is_volume(ds) -> bool:
    """True si es un volumen 3D (multiframe). El localizer 2D → False."""
    return n_frames(ds) > 1


def _f(value) -> Optional[float]:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def read_pixel_spacing(ds) -> Optional[List[float]]:
    """PixelSpacing [row, col] (mm/px) del header, o None si no está.

    Para multiframe, si no está a nivel raíz, se intenta en los Functional Groups
    (Shared/PerFrame) — usado por la Etapa 4.
    """
    ps = getattr(ds, "PixelSpacing", None)
    if ps is None:
        ps = _pixel_spacing_from_functional_groups(ds)
    if not ps:
        return None
    try:
        return [float(ps[0]), float(ps[1])]
    except (TypeError, ValueError, IndexError):
        return None


def _pixel_spacing_from_functional_groups(ds) -> Optional[Sequence]:
    """Busca PixelSpacing en Shared/PerFrame FunctionalGroupsSequence (enhanced MR)."""
    for attr in ("SharedFunctionalGroupsSequence", "PerFrameFunctionalGroupsSequence"):
        seq = getattr(ds, attr, None)
        if not seq:
            continue
        try:
            item = seq[0]
            pms = item.PixelMeasuresSequence[0]
            return pms.PixelSpacing
        except (AttributeError, IndexError):
            continue
    return None


def spacing_between_slices(ds) -> Optional[float]:
    """Separación entre cortes (mm): SpacingBetweenSlices o, en su defecto, SliceThickness."""
    sbs = _f(getattr(ds, "SpacingBetweenSlices", None))
    if sbs is not None:
        return sbs
    return _f(getattr(ds, "SliceThickness", None))


def describe(ds) -> dict:
    """Resumen liviano del .dcm para la UI (sin materializar nada)."""
    return {
        "modality": str(getattr(ds, "Modality", "") or "") or None,
        "n_frames": n_frames(ds),
        "es_3d": is_volume(ds),
        "rows": int(getattr(ds, "Rows", 0) or 0),
        "cols": int(getattr(ds, "Columns", 0) or 0),
        "pixel_spacing": read_pixel_spacing(ds),
        "spacing_between_slices": spacing_between_slices(ds),
    }


def source_from_doc(doc: dict, ds) -> DicomSourceInfo:
    """Construye la procedencia DICOM desde el doc PacienteArchivo + el header."""
    return DicomSourceInfo(
        grupo=doc.get("grupo", "mri"),
        categoria=doc.get("categoria", "imagenes"),
        codigo_estudio=doc.get("codigo_estudio"),
        paciente_id=doc.get("paciente_id"),
        file_id=doc.get("objectId") or doc.get("file_id"),
        nombre_original=doc.get("nombre_original"),
        modality=str(getattr(ds, "Modality", "") or "") or None,
        es_3d=is_volume(ds),
    )


# ── Normalización de píxeles ─────────────────────────────────────────────────


def rescaled_uint16(arr: np.ndarray, ds) -> np.ndarray:
    """Aplica RescaleSlope/Intercept y deja la imagen como uint16 (coords 1:1).

    En MR el rescale suele ser identidad; se clipa a [0, 65535] por seguridad. Las
    intensidades relativas (lo que importa para umbralizar) se preservan.
    """
    slope = _f(getattr(ds, "RescaleSlope", 1)) or 1.0
    intercept = _f(getattr(ds, "RescaleIntercept", 0)) or 0.0
    a = arr
    if slope != 1.0 or intercept != 0.0:
        a = a.astype(np.float64) * slope + intercept
    return np.clip(a, 0, 65535).astype(np.uint16)


def robust_preview8(img16: np.ndarray, p_low: float = 1.0) -> np.ndarray:
    """Normalización robusta 16→8 bit SÓLO para preview/UI (idéntica a run_segmentation).

    Recorta el p_low % inferior/superior (excluye spikes) y mapea a 0-255. No se usa
    para segmentar: la fuente de verdad es image.png (16-bit).
    """
    vals = img16.astype(np.float64)
    rmin = float(np.percentile(vals, p_low))
    rmax = float(np.percentile(vals, 100.0 - p_low))
    if rmax <= rmin:
        rmin, rmax = float(vals.min()), float(vals.max()) + 1.0
    norm = np.clip((vals - rmin) / (rmax - rmin), 0.0, 1.0)
    return (norm * 255.0).astype(np.uint8)


# ── Materialización del job `src_` ───────────────────────────────────────────


def src_job_dir(src_id: str) -> Path:
    """Carpeta del job src_ → {SEGMENTACION_DIR}/{DICOM_GROUP}/{src_id}/.

    Los jobs seg_/mask_/thk_ derivados cuelgan de aquí con
    build_job_path(job_id, DICOM_GROUP, src_id) (Etapa 6).
    """
    return Path(SEGMENTACION_DIR) / DICOM_GROUP / src_id


def materialize_array(
    img16: np.ndarray,
    *,
    src_id: str,
    source: DicomSourceInfo,
    corte: Optional[SliceInfo] = None,
    pixel_spacing: Optional[List[float]] = None,
    p_low: float = 1.0,
) -> dict:
    """Escribe image.png (16-bit) + preview.png (8-bit) + metadata.json del job src_.

    Punto común de 2D (localizer) y 3D (corte extraído en la Etapa 4).
    """
    if img16.ndim != 2:
        raise DicomError(f"Se esperaba un corte 2D para materializar (ndim={img16.ndim}).")

    job_dir = src_job_dir(src_id)
    job_dir.mkdir(parents=True, exist_ok=True)

    # 16-bit: fuente de verdad para la segmentación (cv2.imread ANYDEPTH la relee 1:1).
    if not cv2.imwrite(str(job_dir / "image.png"), img16):
        raise DicomError("No se pudo escribir image.png (16-bit).")
    # 8-bit: sólo para preview en la UI.
    cv2.imwrite(str(job_dir / "preview.png"), robust_preview8(img16, p_low))

    H, W = img16.shape
    meta = SrcJobMetadata(
        job_id=src_id,
        created_at=datetime.now(tz=TIMEZONE).isoformat(),
        source=source,
        corte=corte,
        pixel_spacing_mm=[float(p) for p in pixel_spacing] if pixel_spacing else None,
        pixel_spacing_source="dicom_header" if pixel_spacing else "none",
        image_shape=[int(H), int(W)],
        bit_depth=16,
    )
    (job_dir / "metadata.json").write_text(meta.model_dump_json(indent=2), encoding="utf-8")

    return {
        "src_id": src_id,
        "image_url": public_file_url(job_dir, "image.png"),
        "preview_url": public_file_url(job_dir, "preview.png"),
        "pixel_spacing_mm": meta.pixel_spacing_mm,
        "pixel_spacing_source": meta.pixel_spacing_source,
        "es_3d": source.es_3d,
        "corte": corte.model_dump() if corte else None,
        "image_shape": meta.image_shape,
    }


def materialize_2d(ds, *, src_id: str, source: DicomSourceInfo, p_low: float = 1.0) -> dict:
    """Materializa AUTOMÁTICAMENTE un .dcm 2D (localizer) → job src_.

    No hay selección de corte: el localizer ya es un único corte 2D.
    """
    if is_volume(ds):
        raise DicomError(
            "El .dcm es un volumen 3D (multiframe); usar la selección de corte (Etapa 4)."
        )
    try:
        arr = ds.pixel_array
    except Exception as exc:  # noqa: BLE001 — transfer syntax comprimida sin handler, etc.
        raise DicomError(f"No se pudo decodificar pixel_array: {exc}") from exc
    if arr.ndim != 2:
        raise DicomError(f"Se esperaba imagen 2D (ndim={arr.ndim}).")

    img16 = rescaled_uint16(arr, ds)
    return materialize_array(
        img16,
        src_id=src_id,
        source=source,
        corte=None,
        pixel_spacing=read_pixel_spacing(ds),
        p_low=p_low,
    )


# ── Volumen 3D multiframe (T1) — Etapa 4 ─────────────────────────────────────
# El T1 3D llega como un único .dcm multiframe (~41-48 MB, p.ej. 120×448×448). Se
# decodifica UNA vez y se cachea (LRU) por ruta, para que el slider de cortes y el
# preview no re-decodifiquen el volumen en cada movimiento.

AXES = ("axial", "coronal", "sagital")


def _fg_pixel_measures(ds):
    """PixelMeasuresSequence desde Shared o, si no, del primer frame (PerFrame)."""
    for attr in ("SharedFunctionalGroupsSequence", "PerFrameFunctionalGroupsSequence"):
        seq = getattr(ds, attr, None)
        if not seq:
            continue
        try:
            return seq[0].PixelMeasuresSequence[0]
        except (AttributeError, IndexError):
            continue
    return None


def _z_spacing_from_positions(ds) -> Optional[float]:
    """Separación entre cortes = |Δ ImagePositionPatient| entre los 2 primeros frames."""
    try:
        seq = ds.PerFrameFunctionalGroupsSequence
        p0 = seq[0].PlanePositionSequence[0].ImagePositionPatient
        p1 = seq[1].PlanePositionSequence[0].ImagePositionPatient
        d = math.sqrt(sum((float(a) - float(b)) ** 2 for a, b in zip(p1, p0)))
        return round(d, 4) if d > 0 else None
    except (AttributeError, IndexError, TypeError, ValueError):
        return None


def _volume_spacing(ds) -> dict:
    """{in_plane:[row,col], between: float|None} para un multiframe.

    in_plane: PixelSpacing (root → FunctionalGroups). between: SpacingBetweenSlices o
    SliceThickness (root → FG) o, en su defecto, |ΔImagePositionPatient|.
    """
    in_plane = read_pixel_spacing(ds)
    between = spacing_between_slices(ds)  # root-level
    if between is None:
        pm = _fg_pixel_measures(ds)
        if pm is not None:
            between = _f(getattr(pm, "SpacingBetweenSlices", None)) or _f(
                getattr(pm, "SliceThickness", None)
            )
    if between is None:
        between = _z_spacing_from_positions(ds)
    return {"in_plane": in_plane, "between": between}


def _rescaled_volume(ds) -> np.ndarray:
    """pixel_array (Z,Y,X) con rescale aplicado → uint16."""
    arr = ds.pixel_array
    if arr.ndim != 3:
        raise DicomError(f"Se esperaba un volumen 3D multiframe (ndim={arr.ndim}).")
    return rescaled_uint16(arr, ds)


@lru_cache(maxsize=2)
def _volume_bundle(path: str) -> Tuple[np.ndarray, dict, dict]:
    """Decodifica y cachea (vol, spacing, meta) por ruta. LRU de 2 volúmenes."""
    ds = pydicom.dcmread(path)
    if n_frames(ds) <= 1:
        raise DicomError("El .dcm no es un volumen 3D multiframe.")
    vol = _rescaled_volume(ds)
    sp = _volume_spacing(ds)
    meta = {
        "modality": str(getattr(ds, "Modality", "") or "") or None,
        "n_frames": int(vol.shape[0]),
        "shape": [int(s) for s in vol.shape],
    }
    return vol, sp, meta


def _pair(a, b) -> Optional[List[float]]:
    return [float(a), float(b)] if (a is not None and b is not None) else None


def axes_info(shape: Sequence[int], in_plane, between) -> dict:
    """Por eje: n_cortes + pixel_spacing del plano. shape=(Z,Y,X).

      axial   → corta en Z, plano (Y,X)  → spacing [row, col]
      coronal → corta en Y, plano (Z,X)  → spacing [between, col]
      sagital → corta en X, plano (Z,Y)  → spacing [between, row]
    """
    z, y, x = (int(shape[0]), int(shape[1]), int(shape[2]))
    row, col = (in_plane or [None, None])
    return {
        "axial":   {"n_cortes": z, "pixel_spacing": _pair(row, col)},
        "coronal": {"n_cortes": y, "pixel_spacing": _pair(between, col)},
        "sagital": {"n_cortes": x, "pixel_spacing": _pair(between, row)},
    }


def extract_slice(vol: np.ndarray, eje: str, indice: int) -> np.ndarray:
    """Corte 2D uint16 (coords 1:1) por reslice de indexación (sin interpolación)."""
    z, y, x = vol.shape
    if eje == "axial":
        n, sl = z, vol[indice, :, :] if 0 <= indice < z else None
    elif eje == "coronal":
        n, sl = y, vol[:, indice, :] if 0 <= indice < y else None
    elif eje == "sagital":
        n, sl = x, vol[:, :, indice] if 0 <= indice < x else None
    else:
        raise DicomError(f"Eje inválido: {eje!r} (usar axial|coronal|sagital).")
    if sl is None:
        raise DicomError(f"Índice de corte fuera de rango: {indice} (0..{n - 1}) en eje {eje}.")
    return np.ascontiguousarray(sl)


def volume_info(path: Path) -> dict:
    """Info del volumen para la UI: ejes (n_cortes + spacing), shape, modality."""
    vol, sp, meta = _volume_bundle(str(path))
    return {
        **meta,
        "es_3d": True,
        "pixel_spacing_in_plane": sp["in_plane"],
        "spacing_between_slices": sp["between"],
        "ejes": axes_info(vol.shape, sp["in_plane"], sp["between"]),
    }


def slice_preview8(path: Path, eje: str, indice: int) -> np.ndarray:
    """Preview 8-bit de un corte (slider de la UI). Reusa el volumen cacheado."""
    vol, _sp, _meta = _volume_bundle(str(path))
    return robust_preview8(extract_slice(vol, eje, indice))


def materialize_3d_slice(
    path: Path,
    *,
    src_id: str,
    source: DicomSourceInfo,
    eje: str,
    indice: int,
    p_low: float = 1.0,
) -> dict:
    """Extrae el corte elegido del volumen y lo materializa como job src_."""
    vol, sp, _meta = _volume_bundle(str(path))
    img16 = extract_slice(vol, eje, indice)
    ax = axes_info(vol.shape, sp["in_plane"], sp["between"]).get(eje, {})
    corte = SliceInfo(
        eje=eje,
        indice=int(indice),
        n_cortes=int(ax.get("n_cortes") or 0),
        volumen_shape=[int(s) for s in vol.shape],
    )
    return materialize_array(
        img16,
        src_id=src_id,
        source=source,
        corte=corte,
        pixel_spacing=ax.get("pixel_spacing"),
        p_low=p_low,
    )
