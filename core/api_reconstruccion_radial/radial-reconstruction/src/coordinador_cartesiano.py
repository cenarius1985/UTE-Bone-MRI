"""
Coordinador de la reconstrucción cartesiana: un .dat → hasta tres algoritmos.

Orquesta lector_twix → construir_kspace → motores → guardar, con salidas
por job en la misma estructura por algoritmo que el radial:

  fft/     — baseline IFFT centrada + RMS de bobinas (el algoritmo del
             reference SIEMENSFile, ejecutado por cuFFT).
  sense/   — avanzado Julia: sensibilidades Walsh (CUDA.jl) estimadas por
             slice desde k-space apodizado con Hann + combinación por
             filtro adaptado (Σ S*·x / Σ|S|²) + normalización de perfil.
  mrireco/ — core JULIA (MRIReco.jl, mismo contenedor que KomaMRI): el
             k-space viaja por staging HDF5 en el volumen compartido y
             vuelve como magnitud (puente cartesiana/puente_mrireco.py).
             En 3D la IFFT de MRIReco incluye kz (reconstrucción completa).
             OPCIONAL: no está en el default — coste de un segundo motor.

fft y sense comparten el MISMO k-space e imágenes por bobina (una sola IFFT
grande); mrireco recibe el k-space crudo (sin zerofill — MRIReco deduce el
Partial Fourier de las entradas no cero). El volumen COMPLEJO se guarda
sólo del sense (el RMS del fft es magnitud pura).
"""

import json
import logging
import os
from typing import Callable, Dict, List, Optional

import numpy as np

from .cartesiana.guardar import (
    guardar_dicom_slices,
    guardar_numpy_slices,
    guardar_png_slices,
    guardar_volumen_complex,
)
from .cartesiana.kspace import construir_kspace
from .cartesiana.lector_twix import (
    extraer_adquisiciones,
    leer_twix,
    nombre_base,
    seleccionar_scan,
)
from .cartesiana.metadata import metadata_serie, phoenix_get
from .cartesiana.reconstruccion import (
    combinar_sense,
    corregir_homodyne,
    ifftnd,
    motor,
    rms_comb,
    zerofill_central,
)
from .parametros_cartesiana import parametros_efectivos_cartesiana

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[int, str], None]  # (porcentaje, mensaje)

#: Algoritmos que produce este coordinador (carpetas dentro del job).
ALGORITMOS: List[str] = ["fft", "sense", "mrireco"]
#: Default del job: los dos motores Julia (mrireco se pide explícito).
ALGORITMOS_DEFECTO: List[str] = ["fft", "sense"]


def procesar_dat_cartesiano(
    ruta_dat: str,
    output_dir: str,
    parametros: Optional[Dict] = None,
    on_progress: Optional[ProgressCallback] = None,
    algoritmos: Optional[List[str]] = None,
) -> Dict[str, object]:
    """Reconstruye UN archivo .dat cartesiano completo (fft + sense).

    Args:
        ruta_dat:    ruta absoluta al .dat dentro del contenedor.
        output_dir:  carpeta del JOB (…/HHMMSS_nombre) — se crea fft/ y
                     sense/ dentro.
        parametros:  overrides YA validados; se re-validan como defensa.
        on_progress: callback (0-100, mensaje).
        algoritmos:  subconjunto de ALGORITMOS; defecto: todos.

    Returns:
        dict: {success, n_slices, kspace_shape, imagen_shape, engine,
        meta_serie, archivos, error_msg}
    """
    params = parametros_efectivos_cartesiana(parametros)
    algos = list(algoritmos) if algoritmos else list(ALGORITMOS_DEFECTO)
    invalidos = set(algos) - set(ALGORITMOS)
    if invalidos:
        raise ValueError(f"Algoritmos cartesianos no válidos: {invalidos}")
    usa_cuda = bool({"fft", "sense"} & set(algos))

    def _p(pct: int, msg: str) -> None:
        logger.info("[%d%%] %s", pct, msg)
        if on_progress:
            on_progress(pct, msg)

    base = nombre_base(ruta_dat)
    try:
        # ── 1. Parsear el twix (el paso largo: MPRAGE ~900 MB) ────────────
        _p(10, f"Leyendo twix: {os.path.basename(ruta_dat)}")
        twix, headers = leer_twix(ruta_dat)

        # ── 2. Seleccionar el espacio de imagen y traducir a Adquisicion ──
        _p(45, "Seleccionando espacio de imagen y extrayendo adquisiciones...")
        scan = seleccionar_scan(twix)
        adquisiciones = extraer_adquisiciones(scan)
        _p(55, f"{len(adquisiciones)} líneas de imagen extraídas")

        # ── 3. K-space [línea, canal, columna, slice] ──────────────────────
        _p(62, "Construyendo k-space (Partial Fourier + centrado)...")
        n_line_full = phoenix_get(scan, "sKSpace", "lPhaseEncodingLines")
        kspace_data = construir_kspace(
            adquisiciones, n_line_full=n_line_full)
        _p(68, f"k-space {kspace_data.shape}, {kspace_data.n_slices} slices")

        # ── 4. Metadata de serie desde el protocolo ────────────────────────
        meta_serie = metadata_serie(
            scan, kspace_data.shape, zerofill=int(params["zerofill"]))

        meta_serie["rawdata_source"] = scan["signal_reader"]
        with open(os.path.join(output_dir, "twix_headers.json"), "w",
                  encoding="utf-8") as f:
            json.dump(headers, f, ensure_ascii=False, indent=1, default=str)

        del adquisiciones, twix, scan, headers
        # ── 5. Motor Julia: IFFT compartida + dos combinaciones ───────
        matrix = coil_full = None
        if usa_cuda:
            _p(72, f"IFFT centrada por bobina (motor {motor()})...")
            matrix = zerofill_central(kspace_data.matrix, int(params["zerofill"]))
            # FIX blur 2026-09-14: en 3D (MPRAGE) el eje slice SON las
            # particiones kz — sin la IFFT en kz cada "slice" queda
            # codificado en z (proyección borrosa). Con 3 ejes cada
            # partición se convierte en un corte anatómico real.
            axes = [0, 2, 3] if bool(meta_serie.get("is_3d")) else [0, 2]
            coil_full = ifftnd(matrix, axes)            # [L, C, N, S] complex
        n_slices = kspace_data.n_slices

        # ── 6. Algoritmo FFT (baseline): RMS ───────────────────────────────
        mag_fft = None
        if "fft" in algos:
            # FIX blur: homodyne corrige la fase del Partial Fourier
            # (zero-fill puro difumina; es lo que hace el vendor).
            coil_fft = corregir_homodyne(matrix, coil_full)
            mag_fft = rms_comb(coil_fft, axis=1)    # [L, N, S]
            del coil_fft
            _p(78, f"fft: homodyne + RMS de bobinas → {mag_fft.shape}")

        # ── 7. Algoritmo SENSE (avanzado): Walsh + filtro adaptado ─────────
        mag_sense = cpx_sense = None
        if "sense" in algos:
            _p(80, "sense: sensibilidades Walsh (CUDA.jl) por slice...")

            def _prog_sense(frac: float, msg: str) -> None:
                _p(80 + int(frac * 12), msg)        # tramo 80-92

            mag_sense, cpx_sense = combinar_sense(
                matrix, coil_full, on_progreso=_prog_sense,
                profile_correction=bool(params["profile_correction"]), walsh_steps=params["walsh_steps"])
            _p(92, f"sense: combinación filtro adaptado → {mag_sense.shape}")

        # La forma de la imagen se captura ANTES de liberar las matrices
        if mag_fft is not None:
            imagen_shape = list(mag_fft.shape)
        elif mag_sense is not None:
            imagen_shape = list(mag_sense.shape)
        else:
            imagen_shape = [kspace_data.shape[0], kspace_data.shape[2],
                            n_slices]
        del matrix, coil_full  # liberar antes del guardado (MPRAGE ~1 GB)

        # ── 7b. Algoritmo MRIRECO (core Julia en el contenedor Koma) ───────
        mag_mrireco = None
        if "mrireco" in algos:
            from .cartesiana.puente_mrireco import reconstruir_mrireco
            _p(80, "mrireco: enviando k-space al core Julia (MRIReco.jl)...")

            def _prog_mr(msg: str) -> None:
                _p(82, msg)

            mag_mrireco = reconstruir_mrireco(
                kspace_data.matrix, bool(meta_serie["is_3d"]),
                on_progreso=_prog_mr)
            _p(90, f"mrireco: magnitud → {mag_mrireco.shape}")
            imagen_shape = list(mag_mrireco.shape)

        # ── 8. Guardado por algoritmo (misma estructura que el radial) ─────
        archivos: Dict[str, Dict[str, int]] = {}
        if mag_fft is not None:
            _p(94, "Guardando fft (PNG/NPY/DICOM por slice)...")
            archivos["fft"] = _guardar_algoritmo(
                mag_fft, output_dir, "fft", base, meta_serie,
                kspace_data.slice_keys, params)

        if mag_sense is not None:
            _p(96, "Guardando sense (PNG/NPY/DICOM + volumen complejo)...")
            archivos["sense"] = _guardar_algoritmo(
                mag_sense, output_dir, "sense", base, meta_serie,
                kspace_data.slice_keys, params)
            # El volumen COMPLEJO combinado (fase incluida) sólo lo tiene
            # el sense: el RMS del fft es magnitud pura.
            guardar_volumen_complex(
                cpx_sense,
                os.path.join(output_dir, "sense", "numpy", "complex"),
                base, "sense")

        if mag_mrireco is not None:
            _p(97, "Guardando mrireco (PNG/NPY/DICOM por slice)...")
            archivos["mrireco"] = _guardar_algoritmo(
                mag_mrireco, output_dir, "mrireco", base, meta_serie,
                kspace_data.slice_keys, params)

        # ── 9. Resumen de serie para metadata.json del job ─────────────────
        meta_serie["parametros_usados"] = params
        meta_serie["engine"] = motor() if usa_cuda else "MRIReco.jl"
        meta_serie["algoritmos"] = [a for a in ALGORITMOS if a in algos]
        meta_serie["motores"] = ([motor()] if usa_cuda else []) + (["MRIReco.jl"] if "mrireco" in algos else [])
        with open(os.path.join(output_dir, "serie.json"), "w",
                  encoding="utf-8") as f:
            json.dump(meta_serie, f, ensure_ascii=False, indent=2)

        _p(100, f"Cartesiana completa: {n_slices} slices, "
                f"algoritmos {meta_serie['algoritmos']}")
        return {
            "success": True,
            "n_slices": int(n_slices),
            "kspace_shape": list(kspace_data.shape),
            "imagen_shape": imagen_shape,
            "engine": meta_serie["engine"],
            "meta_serie": meta_serie,
            "archivos": archivos,
            "error_msg": None,
        }

    except Exception as exc:
        import traceback
        msg = f"Error en la reconstrucción cartesiana: {exc}\n{traceback.format_exc()}"
        logger.error(msg)
        return {"success": False, "error_msg": msg}


def _guardar_algoritmo(
    magnitud: np.ndarray,
    output_dir: str,
    algoritmo: str,
    base: str,
    meta_serie: Dict[str, object],
    slice_keys,
    params: Dict,
) -> Dict[str, int]:
    """Guarda un algoritmo (png/dcm/npy magnitude) y cuenta archivos.

    Args:
        magnitud: [línea, columna, slice] float.
    """
    alg_dir = os.path.join(output_dir, algoritmo)
    volumen = np.transpose(magnitud, (2, 0, 1))  # [slice, línea, columna]
    maximo = float(volumen.max())
    meta_serie.setdefault("magnitude_gain", {})[algoritmo] = 65535 / maximo if maximo else 0
    pngs = guardar_png_slices(
        volumen, os.path.join(alg_dir, "png", "magnitude"), base, algoritmo,
        percentile=params["norm_percentile"])
    npys = guardar_numpy_slices(
        volumen, os.path.join(alg_dir, "numpy", "magnitude"), base, algoritmo)
    dcms = guardar_dicom_slices(
        volumen, os.path.join(alg_dir, "dcm", "magnitude"), base, meta_serie,
        slice_keys=slice_keys, algoritmo=algoritmo,
        campo_t=float(params["field_t"]))
    return {"png": len(pngs), "numpy": len(npys), "dcm": len(dcms)}
