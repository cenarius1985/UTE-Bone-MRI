"""
Guardado de la reconstrucción cartesiana: PNG 16-bit, DICOM MR y NPY.

Adaptado de siemensfile/io/{exporters,dicom_writer}.py con DOS cambios
conscientes sobre el reference (ambos para alinear con las convenciones
del pipeline radial de este proyecto):

1. PNG con cv2.imwrite en 16-bit REAL (el reference usaba plt.imsave,
   8-bit). Misma ventana: percentiles 0.5–99.5 del VOLUMEN completo para
   que el brillo sea comparable entre slices.
2. DICOM ESCRIBIENDO PixelSpacing, SliceThickness y MagneticFieldStrength
   (el reference los calculaba pero no los escribía — gap declarado en su
   README). La posición de cada slice sale de su clave (Sag/Cor/Tra en
   mm); en 3D las posiciones se apilan a lo largo de la NORMAL del slab
   (en el reference todas las particiones compartían la posición del
   slab).

Estructura de salida (idéntica a la del radial):
    <job>/fft/{png,dcm,numpy}/{magnitude,complex}/
    PNG/DCM:  {base}_fft_magnitude_s{NNN}.{png,dcm}  (uno por slice)
    NPY:      {base}_fft_magnitude_s{NNN}.npy (uint16 ventana global,
              consistente con el radial) + {base}_fft_complex.npy
              (volumen complex64 crudo [slice, línea, columna] bajo
              numpy/complex — el dato completo para reprocesar).
"""

import logging
import os
from datetime import datetime
from typing import Dict, List, Optional

import cv2
import numpy as np
import pydicom
from pydicom.dataset import Dataset, FileDataset
from pydicom.uid import generate_uid

from .datos import ClaveSlice

logger = logging.getLogger(__name__)

def _ventana_global(volumen: np.ndarray, percentile=99.5) -> tuple:
    """(vmin, vmax) por percentiles del volumen — brillo comparable entre slices."""
    vmin = float(np.percentile(volumen, 100 - percentile))
    vmax = float(np.percentile(volumen, percentile))
    if vmax <= vmin:
        vmax = float(volumen.max())
    return (vmin, vmax) if vmax > vmin else (0.0, vmax or 1.0)


def guardar_png_slices(
    volumen: np.ndarray,
    carpeta: str,
    base: str,
    algoritmo: str = "fft",
    percentile: float = 99.5,
) -> List[str]:
    """Un PNG 16-bit por slice con ventana global del volumen.

    Args:
        volumen: [slice, línea, columna] magnitud float.
    """
    os.makedirs(carpeta, exist_ok=True)
    vmin, vmax = _ventana_global(volumen, percentile)
    rutas = []
    for i in range(volumen.shape[0]):
        clipped = np.clip(volumen[i], vmin, vmax)
        u16 = ((clipped - vmin) / (vmax - vmin) * 65535).astype(np.uint16)
        # cv2 escribe la fila 0 arriba; el k-space/imagen viven con la
        # línea 0 abajo (origin='lower' del reference) → flip vertical.
        u16 = np.flipud(u16)
        ruta = os.path.join(carpeta, f"{base}_{algoritmo}_magnitude_s{i + 1:03d}.png")
        if not cv2.imwrite(ruta, u16):
            raise IOError(f"cv2.imwrite falló para {ruta}")
        rutas.append(ruta)
    logger.info("%d PNG de magnitud guardados en %s", len(rutas), carpeta)
    return rutas


def guardar_numpy_slices(
    volumen: np.ndarray,
    carpeta: str,
    base: str,
    algoritmo: str = "fft",
) -> List[str]:
    """Un .npy uint16 por slice (escala lineal común sin recorte).

    La convención del radial: magnitud cuantificada a 16-bit con UNA
    referencia global. El volumen crudo (float32/complex64) va aparte en
    guardar_volumen_complex.
    """
    os.makedirs(carpeta, exist_ok=True)
    vmin, vmax = 0.0, float(volumen.max()) or 1.0
    rutas = []
    for i in range(volumen.shape[0]):
        clipped = np.clip(volumen[i], vmin, vmax)
        u16 = ((clipped - vmin) / (vmax - vmin) * 65535).astype(np.uint16)
        ruta = os.path.join(
            carpeta, f"{base}_{algoritmo}_magnitude_s{i + 1:03d}.npy")
        np.save(ruta, u16)
        rutas.append(ruta)
    logger.info("%d NPY de magnitud guardados en %s", len(rutas), carpeta)
    return rutas


def guardar_volumen_complex(
    imagen: np.ndarray,
    carpeta: str,
    base: str,
    algoritmo: str = "fft",
) -> str:
    """Volumen [línea, columna, slice] complex64 → [slice, línea, columna]."""
    os.makedirs(carpeta, exist_ok=True)
    volumen = np.transpose(imagen, (2, 0, 1)).astype(np.complex64)
    ruta = os.path.join(carpeta, f"{base}_{algoritmo}_complex.npy")
    np.save(ruta, volumen)
    logger.info("Volumen complejo guardado %s: %s", volumen.shape, ruta)
    return ruta


def _posicion_slice(
    clave: Optional[ClaveSlice],
    indice: int,
    thickness: float,
    normal: List[float],
    is_3d: bool,
) -> List[str]:
    """ImagePositionPatient del slice como strings DICOM (mm).

    2D: la posición del propio mdb (Sag/Cor/Tra). 3D: todas las
    particiones comparten la del slab → se apilan a lo largo de la normal
    (mejora sobre el reference, que repetía la del slab).
    """
    if clave is not None and any(clave[:3]):
        sag, cor, tra = clave[:3]
        if is_3d:
            # norma de la normal (debería ser 1; defensivo si viene escalada)
            n = float(np.linalg.norm(normal)) or 1.0
            paso = indice * thickness
            sag = sag + normal[0] / n * paso
            cor = cor + normal[1] / n * paso
            tra = tra + normal[2] / n * paso
        return [f"{sag:.4f}", f"{cor:.4f}", f"{tra:.4f}"]
    return ["0", "0", f"{indice * thickness:.4f}"]


def guardar_dicom_slices(
    volumen: np.ndarray,
    carpeta: str,
    base: str,
    meta_serie: Dict[str, object],
    slice_keys: Optional[List[ClaveSlice]] = None,
    algoritmo: str = "fft",
    campo_t: float = 0.55,
) -> List[str]:
    """Un DICOM MRImageStorage por slice.

    Args:
        volumen:    [slice, línea, columna] magnitud float.
        meta_serie: dict de metadata.metadata_serie.
        slice_keys: clave espacial por slice (ImagePositionPatient).
        campo_t:    MagneticFieldStrength (0.55 T en este sistema).
    """
    os.makedirs(carpeta, exist_ok=True)
    volumen = np.abs(np.asarray(volumen))
    n_slice, n_line, n_column = volumen.shape
    vmax = float(volumen.max()) or 1.0
    thickness = float(meta_serie.get("slice_thickness", 1.0) or 1.0)
    pixel_spacing = list(meta_serie.get("pixel_spacing") or [1.0, 1.0])
    te_ms = meta_serie.get("te_ms")
    tr_ms = meta_serie.get("tr_ms")
    protocolo = str(meta_serie.get("protocol_name", "Unknown"))
    normal = list(meta_serie.get("slice_normal") or [0.0, 0.0, 1.0])  # type: ignore[arg-type]
    is_3d = bool(meta_serie.get("is_3d", False))
    ahora = datetime.now()
    fecha = ahora.strftime("%Y%m%d")

    study_uid = generate_uid()
    series_uid = generate_uid()

    rutas = []
    for i in range(n_slice):
        file_meta = Dataset()
        file_meta.MediaStorageSOPClassUID = "1.2.840.10008.5.1.4.1.1.4"  # MR Image Storage
        file_meta.MediaStorageSOPInstanceUID = generate_uid()
        file_meta.ImplementationClassUID = generate_uid()
        file_meta.TransferSyntaxUID = "1.2.840.10008.1.2.1"  # Explicit VR Little Endian

        nombre = os.path.join(
            carpeta, f"{base}_{algoritmo}_magnitude_s{i + 1:03d}.dcm")
        ds = FileDataset(nombre, {}, file_meta=file_meta, preamble=b"\0" * 128)
        # FIX 2026-09-14 (DICOM «dañado»): FileDataset escribe con
        # is_implicit_VR=True por DEFECTO, pero el TransferSyntax declarado
        # es Explicit VR → archivo inconsistente; pydicom lo rescata con
        # warning pero los visores estrictos lo rechazan.
        ds.is_implicit_VR = False
        ds.is_little_endian = True

        ds.PatientName = "Reconstructed^MRI"
        ds.PatientID = "RECON_CART"
        ds.StudyDate = fecha
        ds.SeriesDate = fecha
        ds.StudyInstanceUID = study_uid       # misma serie/study para TODO el volumen
        ds.SeriesInstanceUID = series_uid
        ds.SeriesDescription = f"{protocolo} (recon {algoritmo})"
        ds.Modality = "MR"
        ds.ImageType = ["DERIVED", "SECONDARY", "OTHER"]

        ds.Rows, ds.Columns = n_line, n_column
        ds.SamplesPerPixel = 1
        ds.PhotometricInterpretation = "MONOCHROME2"
        ds.BitsAllocated = 16
        ds.BitsStored = 16
        ds.HighBit = 15
        ds.PixelRepresentation = 0
        ds.InstanceNumber = i + 1

        # Lo que el reference calculaba pero no escribía (gap de su README):
        ds.PixelSpacing = [f"{pixel_spacing[0]:.6f}", f"{pixel_spacing[1]:.6f}"]
        ds.SliceThickness = f"{thickness:.4f}"
        ds.SpacingBetweenSlices = f"{thickness:.4f}"
        ds.MagneticFieldStrength = str(campo_t)
        ds.MRAcquisitionType = "3D" if is_3d else "2D"

        if tr_ms:
            ds.RepetitionTime = f"{float(tr_ms):g}"
        if te_ms:
            ds.EchoTime = f"{float(te_ms):g}"

        clave = slice_keys[i] if slice_keys and i < len(slice_keys) else None
        ds.ImagePositionPatient = _posicion_slice(
            clave, i, thickness, normal, is_3d)

        # Una escala para toda la adquisición, incluyendo cine y MOLLI.
        u16 = np.clip(volumen[i] / vmax * 65535, 0, 65535).astype(np.uint16)
        ds.PixelData = u16.tobytes()

        ds.save_as(nombre)
        rutas.append(nombre)

    logger.info("%d DICOM guardados en %s", len(rutas), carpeta)
    return rutas
