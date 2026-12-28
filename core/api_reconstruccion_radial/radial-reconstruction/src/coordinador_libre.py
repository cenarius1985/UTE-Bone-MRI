"""
Coordinador de la reconstrucción LIBRE: k-space inyectado + config → imágenes.

Dispatch (PRD 09 §5):
  cartesiano  → matriz [ky, C, kx, slice·kz, frame] → fft (IFFT ortho+SoS,
      módulo cartesiano) o sense (Walsh+filtro adaptado, módulo cartesiano).
  no-cartesiano → [bobina, muestra, frame] + trayectoria [-π,π] → NÚCLEO
      RADIAL intacto: densidad Pipe, sensibilidades Walsh desde k-space
      apodizado con Hann, y rss (adjoint+SoS) / cs (TV+ADMM) / sense (CG).

Multi-frame (cine/MOLLI): el eje declarado "frame" itera la reconstrucción;
la salida enumera slice×frame como "slices" del volumen (i{NNN}) con el
mapa guardado en metadata. Motor registrado en metadata (mismos principios
de trazabilidad que fft/sense/mrireco).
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
)
from .cartesiana.reconstruccion import combinar_sense, ifftnd, rms_comb
from .libre.cargar_kspace import canonizar, cargar_array, matriz_cartesiana, por_bobina
from .libre import trayectorias as tj

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[int, str], None]

#: Roles de dims que acepta la config (espejo del asistente).
ROLES_DIMS = ("kx", "ky", "kz", "bobina", "slice", "frame")


def _guardar(magnitud: np.ndarray, output_dir: str, algoritmo: str, base: str,
             meta_serie: Dict, params_guardado: Dict) -> Dict[str, int]:
    """magnitud [y, x, n] → png/dcm/npy. n enumera slice×frame."""
    alg_dir = os.path.join(output_dir, algoritmo)
    volumen = np.transpose(magnitud, (2, 0, 1))
    maximo = float(volumen.max())
    meta_serie["magnitude_gain"] = {algoritmo: 65535 / maximo if maximo else 0}
    pngs = guardar_png_slices(
        volumen, os.path.join(alg_dir, "png", "magnitude"), base, algoritmo)
    npys = guardar_numpy_slices(
        volumen, os.path.join(alg_dir, "numpy", "magnitude"), base, algoritmo)
    dcms = guardar_dicom_slices(
        volumen, os.path.join(alg_dir, "dcm", "magnitude"), base, meta_serie,
        slice_keys=None, algoritmo=algoritmo,
        campo_t=float(params_guardado.get("field_t", 0.55)))
    return {"png": len(pngs), "numpy": len(npys), "dcm": len(dcms)}


def procesar_libre(
    ruta_kspace: str,
    config: Dict,
    output_dir: str,
    ruta_trayectoria: Optional[str] = None,
    on_progress: Optional[ProgressCallback] = None,
    prompt: Optional[str] = None,
) -> Dict[str, object]:
    """Reconstrucción libre completa.

    config (PropuestaRecon validada o manual):
      dims, orden, dtype_interpretacion, trayectoria{tipo,params},
      motor{algoritmo, im_size, density, max_iter}, field_t?
    """
    def _p(pct: int, msg: str) -> None:
        logger.info("[%d%%] %s", pct, msg)
        if on_progress:
            on_progress(pct, msg)

    try:
        _p(10, f"Cargando k-space: {os.path.basename(ruta_kspace)}")
        info_twix = None
        epi = None
        motor = config.get("motor") or {}
        algoritmo = motor.get("algoritmo", "fft")
        is_epi = algoritmo in ("epi_full", "epi_pocs")
        if ruta_kspace.lower().endswith(".dat"):
            # O9: .dat Siemens → lector iterativo del módulo cartesiano.
            # Dims AUTOMÁTICAS (el twix las declara) salvo override del user.
            from .libre.desde_dat import DIMS_AUTOMATICAS, extraer_de_dat
            _p(15, "Extrayendo k-space del .dat (lector twix iterativo)...")
            arr, info_twix = extraer_de_dat(ruta_kspace)
            if not config.get("dims"):
                config = {**config, "dims": dict(DIMS_AUTOMATICAS)}
        else:
            arr, _meta = cargar_array(ruta_kspace)
            epi = _meta.get("epi")
            if epi:
                if not is_epi:
                    raise ValueError("epi_algorithm_required")
                config = {**config, "dims": {"frame":0,"slice":1,"ky":2,"kx":3},
                          "orden":"C", "dtype_interpretacion":"complex"}
        if is_epi and (info_twix is not None or ruta_trayectoria or
                       config.get("trayectoria", {}).get("tipo","cartesiana") != "cartesiana"):
            raise ValueError("epi_raw_cartesian_required")
        canon = canonizar(arr, config.get("dims") or {},
                          config.get("orden", "C"),
                          config.get("dtype_interpretacion", "complex"))
        sizes = canon["sizes"]

        _p(20, "Resolviendo trayectoria...")
        traj, traj_info = tj.desde_config(
            config.get("trayectoria") or {"tipo": "cartesiana"},
            ruta_trayectoria)

        im_size = int(motor.get("im_size", 256))
        base = os.path.splitext(os.path.basename(ruta_kspace))[0]
        meta_serie = {
            "protocol_name": (
                (info_twix or {}).get("protocolo")
                or f"libre:{traj_info.get('tipo', 'cartesiana')}"),
            "tr_ms": (info_twix or {}).get("tr_ms") or 0.0,
            "te_ms": (info_twix or {}).get("te_ms") or 0.0,
            "pixel_spacing": [1.0, 1.0],  # FOV desconocido: dato inyectado
            "slice_thickness": 1.0,
            "fov": [float(im_size), float(im_size)],
            "slice_normal": [0.0, 0.0, 1.0],
            "is_3d": bool((info_twix or {}).get("is_3d", False)),
            "n_reconstructed_slices": 0,
            "sizes": sizes, "trayectoria": traj_info,
            "twix": info_twix,
        }

        archivos: Dict[str, Dict[str, int]] = {}

        if is_epi:
            from .reconstruccion import operator
            m = matriz_cartesiana(canon)
            ky, c, kx, ns, nf = m.shape
            nx = int(epi["Nx"] if epi else motor.get("epi_nx",128))
            ny = int(epi["Ny"] if epi else motor.get("epi_ny",392))
            steps = int(motor.get("max_iter",24))
            if not np.iscomplexobj(arr) or not 1 <= steps <= 300 or nx*ny*ns*nf > 32_000_000:
                raise ValueError("epi_dimensions")
            _p(40, f"EPI Julia · {ky}/{ny} ky · {kx} ADC")
            mag = operator(algoritmo, m.reshape(ky,c,kx,ns*nf), steps=steps, nx=nx, ny=ny)
            effective = {"algoritmo": algoritmo, "engine": "Julia/FFTW",
                         "epi_nx": nx, "epi_ny": ny, "acquired_lines": ky,
                         "adc_samples": kx, "max_iter": steps if algoritmo == "epi_pocs" else 0}
            meta_serie.update(engine="Julia/FFTW", n_reconstructed_slices=ns*nf,
                              epi=epi, parametros_usados=effective,
                              frames=[{"slice":s,"frame":f} for s in range(ns) for f in range(nf)])
            if epi:
                fov = float(epi["fov_mm"])
                meta_serie.update(protocol_name="EPI Blipped", fov=[fov,fov],
                                  pixel_spacing=[fov/ny,fov/nx],slice_thickness=epi["SliceThickness_mm"],
                                  te_ms=epi["TeEffective_ms"],tr_ms=epi["TrEffective_ms"])
            archivos[algoritmo] = _guardar(mag, output_dir, algoritmo, base, meta_serie, config)
        elif traj is None:
            # ── Camino CARTESIANO (fft | sense) ────────────────────────────
            _p(30, "Camino cartesiano: matriz [ky, C, kx, slice, frame]...")
            m = matriz_cartesiana(canon)   # [ky, C, kx, S, F]
            ky, c, kx, ns, nf = m.shape
            m = m.reshape(ky, c, kx, ns * nf)  # frames plegados al enum. de slices
            nsf = ns * nf
            _p(40, f"IFFT por bobina (matriz {ky}×{kx}, {nsf} slice·frame)...")
            coil = ifftnd(m, [0, 2])       # [ky, C, kx, S·F]
            if algoritmo == "fft":
                mag = rms_comb(coil, axis=1)  # [ky, kx, S·F]
                _p(70, f"fft: SoS → {mag.shape}")
            elif algoritmo == "sense":
                _p(50, "sense: Walsh por slice·frame + filtro adaptado...")
                mag, _cpx = combinar_sense(m, coil)
                _p(70, f"sense: {mag.shape}")
            else:
                raise ValueError(
                    f"algoritmo '{algoritmo}' no aplica a cartesiano "
                    "(use fft o sense, o declare trayectoria no-cartesiana)")
            del coil
            meta_serie["n_reconstructed_slices"] = nsf
            _p(85, "Guardando (png/dcm/npy)...")
            archivos[algoritmo] = _guardar(
                mag, output_dir, algoritmo, base, meta_serie, config)
        else:
            # ── Camino NO-CARTESIANO (rss | cs | sense) ────────────────────
            from .reconstruccion import reconstruct
            from .parametros import parametros_efectivos
            _p(30, "Camino no-cartesiano: [bobina, muestra, frame]...")
            kb = por_bobina(canon)         # [C, muestras, F]
            n_c, n_m, n_f = kb.shape
            if n_m != traj.shape[0]:
                raise ValueError(
                    f"trayectoria con {traj.shape[0]} muestras ≠ "
                    f"{n_m} del k-space (revise dims/trayectoria)")
            if algoritmo not in ("rss", "cs", "sense"):
                raise ValueError(
                    f"algoritmo '{algoritmo}' no aplica a no-cartesiano "
                    "(use rss, cs o sense)")

            cfg = parametros_efectivos({**(motor.get("params") or {}), "engine": motor.get("engine", "cuda")})
            if traj_info.get("tipo") == "espiral" and "rss_pipe_iterations" not in (motor.get("params") or {}):
                cfg["rss_pipe_iterations"] = 50
            cfg["im_size"] = im_size
            if not 16 <= im_size <= 1024 or im_size % 2:
                raise ValueError("Matriz no cartesiana inválida")
            if "max_iter" in motor:
                limit = int(motor["max_iter"])
                if not 1 <= limit <= 150:
                    raise ValueError("max_iter fuera de rango")
                cfg["cs_max_iter"] = cfg["sense_max_iter"] = limit
            density = motor.get("density", "pipe")
            if density not in ("pipe", "none"):
                raise ValueError("Densidad inválida")
            meta_serie["parametros_usados"] = {**cfg, "density": density}
            mags = []
            meta_serie["engine"] = "MRIReco.jl/CUDA.jl" if cfg["engine"]=="mrireco" else "Julia/CUDA.jl"
            meta_serie["frames"] = []
            for f in range(n_f):
                images, info = reconstruct(kb[:, :, f], traj / (2 * np.pi), cfg, [algoritmo], density)
                meta_serie["frames"].append(info)
                img = np.abs(images[algoritmo])
                mags.append(img)
                _p(50 + int(35 * (f + 1) / max(n_f, 1)),
                   f"frame {f + 1}/{n_f} ({algoritmo})")
            mag = np.stack(mags, axis=-1)  # [y, x, frames]
            meta_serie["n_reconstructed_slices"] = n_f
            _p(88, "Guardando (png/dcm/npy)...")
            archivos[algoritmo] = _guardar(
                mag, output_dir, algoritmo, base, meta_serie, config)

        # ── Resumen ─────────────────────────────────────────────────────────
        resumen = {
            "engine": "Julia/CUDA.jl", **meta_serie,
            "algoritmo": algoritmo,
            "trayectoria": traj_info,
            "sizes": sizes,
            "prompt": prompt,
            "config": config,
        }
        with open(os.path.join(output_dir, "serie.json"), "w",
                  encoding="utf-8") as f:
            json.dump(resumen, f, ensure_ascii=False, indent=2, default=str)

        n = meta_serie["n_reconstructed_slices"]
        _p(100, f"Libre completa: {n} slice·frame con {algoritmo}")
        return {"success": True, "n_slices": int(n), "serie": resumen,
                "algoritmo": algoritmo, "trayectoria": traj_info,
                "archivos": archivos, "error_msg": None}

    except Exception as exc:
        import traceback
        msg = f"Error en reconstrucción libre: {exc}\n{traceback.format_exc()}"
        logger.error(msg)
        return {"success": False, "error_msg": msg}
