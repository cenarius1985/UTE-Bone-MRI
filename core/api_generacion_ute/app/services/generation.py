"""
Servicio de generación de secuencias UTE-2D.

Orquesta el pipeline científico (módulos en src/) usando los parámetros
recibidos por la API.

Estructura de directorios:
  core/api_generacion_ute/
  ├── main.py              ← script científico standalone (no usado por la API)
  ├── src/                 ← módulos científicos (importados por este servicio)
  │   ├── configurarSistema.py
  │   ├── guardarSecuencia.py
  │   └── ...
  └── app/
      └── services/
          └── generation.py  ← este archivo

Notas de diseño:
  - matplotlib.use('Agg') se fija en app/main.py antes de cualquier import.
    Esto convierte plt.show() en un no-op, necesario para entorno headless.
  - plotKSpaceTrajectory guarda 'ktraj_data.npz' en el CWD (hardcoded).
  - guardarSecuencia guarda el .seq en CWD/Secuencias/ (hardcoded).
  - Para controlar la ruta de salida se cambia el CWD a un directorio temporal,
    protegido por un threading.Lock para evitar interferencia entre jobs concurrentes.
  - Los archivos generados se mueven del dir temporal al output_dir definitivo.
"""

import contextlib
import io
import json
import math
import os
import shutil
import sys
import tempfile
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

import numpy as np
import pypulseq as pp
import pytz

from app.core.config import TIMEZONE
from app.schemas.sequence import SequenceRequest

# ── Localización del código científico ─────────────────────────────────────────
# Local (uvicorn desde core/api_generacion_ute/):
#   __file__ = .../app/services/generation.py
#   parent           = .../app/services/
#   parent.parent    = .../app/
#   parent.parent.parent = .../api_generacion_ute/
#   → src/ está en .../api_generacion_ute/src/
#
# Docker (Etapa 4, WORKDIR=/app, modules en /app/src/):
#   Establecer SCIENCE_DIR=/app/src en el entorno Docker
_SCIENCE_DIR = os.environ.get(
    "SCIENCE_DIR",
    str(Path(__file__).resolve().parent.parent.parent / "src"),
)
if _SCIENCE_DIR not in sys.path:
    sys.path.insert(0, _SCIENCE_DIR)

# Importaciones del código científico (NO se modifican estos módulos)
from ajustarParametros import ajustarParametros
from ajustarTiemposARasterTime import ajustarTiemposARasterTime
from calcularRasterTimeGlobal import calcularRasterTimeGlobal
from calcularYVerificarKMax import calcularYVerificarKMax
from calculateSamplingTimes import calculateSamplingTimes
from configurarADC import configurarADC
from configurarSistema import configurarSistema
from crearGradienteLectura import crearGradienteLectura
from crearGradientesSpoiler import crearGradientesSpoiler
from crearPulsoSeleccionCorte import crearPulsoSeleccionCorte
from ejecutarSecuenciaRadial import ejecutarSecuenciaRadial
from guardarSecuencia import guardarSecuencia
from parametros import parametros_efectivos
from plotKSpaceTrajectory import plotKSpaceTrajectory

# ── Lock para serializar el cambio de CWD ──────────────────────────────────────
# guardarSecuencia y plotKSpaceTrajectory usan el CWD como ruta de salida.
# El lock garantiza que solo un job modifique el CWD a la vez.
_generation_lock = threading.Lock()

# ── Compensación de raster del TE (runbook actualizacion-tiempos-eco-por-raster)
# El TE es, por protocolo (half pulse), el tiempo entre el FIN del RF y el
# INICIO del ADC. `configurarADC` calcula adc_delay = ceil((t_rf_end + TE)/mcm)*mcm.
# Tras `ajustarTiemposARasterTime` el fin del RF arrastra un residuo de coma
# flotante (p.ej. 980.0000000000002 µs en vez de 980): ese pelo hace que el ceil
# salte un tick ENTERO y el TE efectivo salga 10 µs por encima del pedido
# (30 → 40). Se compensa apuntando al tick correcto y entregando a configurarADC
# un valor un pelín por debajo, para que su propio ceil caiga EN ese tick.
_MARGEN_TICK: float = 1e-6   # fracción de raster; 1e-6 * 10 µs = 10 fs


def _ceil_raster(t: float, raster: float, tol_ticks: float = 1e-9) -> float:
    """ceil al raster ignorando residuos de coma flotante (tolerancia en ticks)."""
    return math.ceil(round(t / raster, 9) - tol_ticks) * raster if t > 0 else 0.0


# ──────────────────────────────────────────────────────────────────────────────
def run_sequence(params: SequenceRequest, output_dir: str,
                 extra_params: dict | None = None) -> Dict[str, Any]:
    """
    Ejecuta el pipeline completo de generación para una secuencia UTE-2D.

    Args:
        params:       parámetros de protocolo validados por el schema.
        extra_params: overrides de los parámetros avanzados (S1: rf/ro
                      duration, spoiling, modelo del escáner…). None = todos
                      los defectos (históricos exactos). Se validan aquí y el
                      dict EFECTIVO queda registrado en metadata.json.

    Motor (PRD 16): `params.motor == "komamri"` despacha al core Julia de
    koma-api (ramp sampling real); el core PyPulseq queda INTACTO como
    default y referencia.

    Retorna un diccionario con:
      seq_path    → ruta absoluta al archivo .seq generado
      npz_path    → ruta absoluta al archivo ktraj_data.npz generado
      metadata    → dict con parámetros efectivos usados
    """
    os.makedirs(output_dir, exist_ok=True)

    # Motor Julia/KomaMRI: pipeline completo en koma-api + staging compartido.
    if getattr(params, "motor", "pypulseq") == "komamri":
        from app.services.koma_client import run_sequence_julia
        result = run_sequence_julia(params, output_dir, extra_params=extra_params)
        validation = result.get("validation")
        if validation is not None and result.get("console_log"):
            validation["console_log"] = result["console_log"]
        return result

    tmp_dir = tempfile.mkdtemp(prefix="ute_seq_")
    original_cwd = os.getcwd()

    console_buffer = io.StringIO()
    with _generation_lock:
        try:
            os.chdir(tmp_dir)
            with contextlib.redirect_stdout(console_buffer):
                result = _run_pipeline(params, output_dir, tmp_dir, extra_params)
        finally:
            os.chdir(original_cwd)
            shutil.rmtree(tmp_dir, ignore_errors=True)

    console_log = console_buffer.getvalue()
    result["console_log"] = console_log

    # Persistir validación + log de consola también en metadata.json.
    # El pipeline escribe metadata.json con stdout aún redirigido, así que el
    # log completo sólo existe aquí: se re-escribe el archivo ya completo.
    validation = result.get("validation")
    if validation is not None:
        validation["console_log"] = console_log
    metadata = result.get("metadata")
    meta_path = result.get("metadata_path")
    if metadata is not None and meta_path:
        metadata["validation"] = validation
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(metadata, f, indent=2, ensure_ascii=False)

    return result


# ──────────────────────────────────────────────────────────────────────────────
def _run_pipeline(
    params: SequenceRequest, output_dir: str, tmp_dir: str,
    extra_params: dict | None = None,
) -> Dict[str, Any]:
    """
    Pipeline interno (se ejecuta con CWD = tmp_dir).
    Replica la lógica de main.py usando los parámetros del request.
    """
    # ── 0. Parámetros avanzados (S1): fuente única en src/parametros.py ──────
    p = parametros_efectivos(extra_params)

    # ── 1. Sistema y raster time ───────────────────────────────────────────────
    sys_obj = configurarSistema(
        max_grad=p["max_grad"], max_slew=p["max_slew"],
        rf_ringdown_time=p["rf_ringdown_time"],
        rf_dead_time=p["rf_dead_time"],
        adc_dead_time=p["adc_dead_time"],
    )
    mcm_raster_time = calcularRasterTimeGlobal(sys_obj)

    # ── 2. Parámetros del request ──────────────────────────────────────────────
    fov = params.fov
    # Nx0 interno = Nx0_usuario (ya NO se pierde un punto en la unión rampa/meseta:
    # calculateSamplingTimes genera exactamente Nx muestras tras el fix del +1).
    Nx0_internal = params.Nx0
    oversamplingRadial = params.oversamplingRadial
    cs_undersampling_factor = params.cs_undersampling_factor
    alpha = params.alpha
    sliceThickness = params.sliceThickness
    TR = params.TR
    minRF_to_ADC_time = params.minRF_to_ADC_time_us * 1e-6   # µs → s

    # ── 3. Crear objeto de secuencia PyPulseq ─────────────────────────────────
    seq = pp.Sequence(sys_obj)

    # ── 4. Ajuste de parámetros ────────────────────────────────────────────────
    Nx, Nr, delta_theta = ajustarParametros(
        fov, Nx0_internal, oversamplingRadial, cs_undersampling_factor
    )

    # ── 5. Pulso de selección de corte ────────────────────────────────────────
    rf, gz = crearPulsoSeleccionCorte(
        alpha, p["rf_duration"], sliceThickness, sys_obj,
        apodization=p["apodization"], time_bw_product=int(p["time_bw_product"]),
    )

    # ── 6. Gradiente de lectura ────────────────────────────────────────────────
    gx = crearGradienteLectura(fov, Nx, p["ro_duration"], int(p["ro_spoil"]), sys_obj)
    adc_dur = gx.rise_time + gx.flat_time

    # ── 7. Gradientes de spoiler ───────────────────────────────────────────────
    spoiler_x, spoiler_y, spoil_duration_real = crearGradientesSpoiler(
        gz, gx, rf, minRF_to_ADC_time, TR, sys_obj, sliceThickness,
        spoil_amplitude_fraction=p["spoil_amplitude_fraction"],
        spoil_duration_cap=p["spoil_duration_cap"],
        spoil_time_fraction=p["spoil_time_fraction"],
    )

    # ── 8. kmax y ajuste de tiempos al raster ─────────────────────────────────
    gx, kxmax = calcularYVerificarKMax(gx, fov, Nx)
    rf, gz, gx = ajustarTiemposARasterTime(rf, gz, gx, mcm_raster_time)

    # ── 9. Delay ADC (con compensación de raster: TE pedido == TE entregado) ──
    t_rf_end = rf.delay + rf.shape_dur
    adc_delay = _ceil_raster(t_rf_end + minRF_to_ADC_time, mcm_raster_time)
    # `configurarADC` (científico, no se toca) vuelve a aplicar su propio ceil
    # sobre (t_rf_end + minRF): se le pasa el TE compensado para que aterrice en
    # ESTE tick y no en el siguiente.
    minRF_efectivo = adc_delay - t_rf_end - mcm_raster_time * _MARGEN_TICK
    # Diagnóstico útil: TE que habría entregado el cálculo SIN compensar (el
    # residuo de coma flotante hacía saltar un tick entero → +10 µs).
    te_sin_compensar = (
        math.ceil((t_rf_end + minRF_to_ADC_time) / mcm_raster_time) * mcm_raster_time
        - t_rf_end
    )
    te_compensacion = te_sin_compensar - minRF_to_ADC_time
    gx.delay = adc_delay

    # ── 10. Tiempos de muestreo ────────────────────────────────────────────────
    samplingTimes, rampSamples, flatSamples, dwell, Ncap, T_adc = calculateSamplingTimes(
        gx, sys_obj, Nx, fov, adc_dur
    )

    # ── 11. Configurar ADC (con el TE compensado) ─────────────────────────────
    adc, adc_delay, T_adc, Ncap, dwell = configurarADC(
        rf, gx, samplingTimes, minRF_efectivo, mcm_raster_time, sys_obj
    )
    # TE REAL entregado por la secuencia: fin del RF → inicio del ADC.
    te_efectivo = adc_delay - t_rf_end

    # ── 12. TE y delay TR ─────────────────────────────────────────────────────
    from pypulseq.calc_duration import calc_duration

    # TE = el REALMENTE entregado (fin RF → inicio ADC), no el nominal pedido:
    # con la compensación coinciden, y si algún día no coincidieran el metadata
    # y el nombre del .seq dirían la verdad (el TE sólo vive en el nombre).
    TE = te_efectivo + adc.dwell * int(p["ro_discard"])

    # ── 13. Compressed Sensing / muestreo ─────────────────────────────────────
    random_sampling = cs_undersampling_factor != 1.0

    # ── 14. Ejecutar la secuencia radial ──────────────────────────────────────
    ejecutarSecuenciaRadial(
        seq, rf, gz, gx, adc,
        spoiler_x, spoiler_y, spoil_duration_real,
        Nr, int(p["Ndummy"]), TR, delta_theta, p["rfSpoilingInc"],
        minRF_to_ADC_time, mcm_raster_time,
        random_sampling, int(p["random_seed"]), cs_undersampling_factor,
    )

    # ── 15. Nx final (puede diferir de Nx inicial tras calculateSamplingTimes) ─
    Nx_final = len(samplingTimes)

    # ── 16. Validar secuencia (timing + límites hardware) ─────────────────────
    validation = _validate_sequence(seq, sys_obj)

    # ── 17. Guardar .seq en CWD/Secuencias/ ──────────────────────────────────
    guardarSecuencia(
        seq, fov, Nx_final, alpha, TR,
        minRF_to_ADC_time, p["ro_duration"], sys_obj,
        sliceThickness, cs_undersampling_factor,
    )

    # ── 18. Guardar ktraj_data.npz en CWD ────────────────────────────────────
    # plotKSpaceTrajectory llama plt.show() → no-op con backend Agg
    # y guarda 'ktraj_data.npz' en el CWD actual (tmp_dir)
    plotKSpaceTrajectory(seq)

    # ── 19. Mover archivos al output_dir ──────────────────────────────────────
    seq_path = _move_seq_file(tmp_dir, output_dir)
    npz_path = _move_npz_file(tmp_dir, output_dir)

    # ── 20. Guardar metadata.json ─────────────────────────────────────────────
    metadata = _build_metadata(
        params, Nx_final, Nr, delta_theta, TE,
        T_adc, dwell, seq_path, npz_path,
        te_compensacion=te_compensacion, te_efectivo=te_efectivo,
        avanzados=p,
    )
    meta_path = os.path.join(output_dir, "metadata.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2, ensure_ascii=False)

    return {
        "seq_path": seq_path,
        "npz_path": npz_path,
        "metadata_path": meta_path,
        "metadata": metadata,
        "validation": validation,
    }


# ── Helpers ───────────────────────────────────────────────────────────────────

def _move_seq_file(tmp_dir: str, output_dir: str) -> str:
    """Localiza el .seq en tmp_dir/Secuencias/ y lo mueve a output_dir."""
    secuencias_dir = os.path.join(tmp_dir, "Secuencias")
    seq_files = list(Path(secuencias_dir).glob("*.seq"))
    if not seq_files:
        raise RuntimeError(
            f"guardarSecuencia no generó ningún .seq en {secuencias_dir}"
        )
    src = str(seq_files[0])
    dst = os.path.join(output_dir, os.path.basename(src))
    shutil.move(src, dst)
    return dst


def _move_npz_file(tmp_dir: str, output_dir: str) -> str:
    """Localiza ktraj_data.npz en tmp_dir y lo mueve a output_dir."""
    src = os.path.join(tmp_dir, "ktraj_data.npz")
    if not os.path.isfile(src):
        raise RuntimeError(
            f"plotKSpaceTrajectory no generó ktraj_data.npz en {tmp_dir}"
        )
    # Renombrar usando el mismo nombre base del .seq ya movido
    seq_files = list(Path(output_dir).glob("*.seq"))
    if seq_files:
        base = seq_files[0].stem
        dst_name = f"{base}_ktraj.npz"
    else:
        dst_name = "ktraj_data.npz"

    dst = os.path.join(output_dir, dst_name)
    shutil.move(src, dst)
    return dst


def _validate_sequence(seq, sys_obj) -> Dict[str, Any]:
    """
    Valida la secuencia PyPulseq usando métodos nativos y límites de hardware.
    Retorna un dict compatible con ValidationResult schema.
    """
    from pypulseq.convert import convert

    # 1. Check timing nativo de PyPulseq
    try:
        ok, error_report = seq.check_timing()
        if isinstance(error_report, list):
            errors = [str(e) for e in error_report if e]
        elif error_report:
            errors = [str(error_report)]
        else:
            errors = []
    except Exception as exc:
        ok = False
        errors = [f"check_timing() falló: {exc}"]

    # 2. Test report detallado
    try:
        sequence_report = seq.test_report()
    except Exception as exc:
        sequence_report = f"test_report() no disponible: {exc}"

    # 3. Límites de hardware configurados
    grad_mT_per_m = convert(from_value=sys_obj.max_grad, from_unit='Hz/m', to_unit='mT/m')
    slew_T_per_m_s = convert(from_value=sys_obj.max_slew, from_unit='Hz/m/s', to_unit='T/m/s')

    hardware_limits = {
        "max_grad_mT_m":  round(grad_mT_per_m, 2),
        "max_slew_T_m_s": round(slew_T_per_m_s, 2),
    }

    # 4. Warnings por proximidad a límites (basado en test_report)
    warnings: list = []
    if grad_mT_per_m > 35.0:
        warnings.append(
            f"Gradiente máximo {grad_mT_per_m:.1f} mT/m — cercano al límite clínico (35 mT/m)"
        )
    if slew_T_per_m_s > 180.0:
        warnings.append(
            f"Slew rate {slew_T_per_m_s:.1f} T/m/s — cercano al límite de seguridad (180 T/m/s)"
        )

    return {
        "timing_ok": ok,
        "errors": errors,
        "warnings": warnings,
        "hardware_limits": hardware_limits,
        "sequence_report": sequence_report,
        # console_log se añade en run_sequence tras capturar stdout
    }


def _build_metadata(
    params: SequenceRequest,
    Nx_final: int,
    Nr: int,
    delta_theta: float,
    TE: float,
    T_adc: float,
    dwell: float,
    seq_path: str,
    npz_path: str,
    te_compensacion: float = 0.0,
    te_efectivo: float = 0.0,
    avanzados: dict | None = None,
) -> Dict[str, Any]:
    now = datetime.now(tz=TIMEZONE).isoformat()
    cs_pct = int(round(params.cs_undersampling_factor * 100))
    # Parámetros avanzados efectivos (S1): sin registro, dos .seq del mismo
    # protocolo con rf/ro duration o spoiling distintos serían
    # indistinguibles — la misma lección que priors_usados y parametros_usados.
    avanzados = avanzados or {}
    return {
        "generated_at": now,
        "sequence_type": "UTE-2D rampSampled RadialOut",
        "params": {
            "fov_m": params.fov,
            "fov_mm": round(params.fov * 1e3, 1),
            "Nx0_user": params.Nx0,
            "Nx0_internal": params.Nx0,
            "Nx_final": Nx_final,
            "Nr_spokes": Nr,
            "oversamplingRadial": params.oversamplingRadial,
            "cs_undersampling_factor": params.cs_undersampling_factor,
            "cs_acceleration": round(1 / params.cs_undersampling_factor, 2),
            "cs_percent": cs_pct,
            "alpha_deg": params.alpha,
            "sliceThickness_m": params.sliceThickness,
            "sliceThickness_mm": round(params.sliceThickness * 1e3, 1),
            "TR_s": params.TR,
            "TR_ms": round(params.TR * 1e3, 3),
            "minRF_to_ADC_time_us": params.minRF_to_ADC_time_us,
            "TE_us": round(TE * 1e6, 3),
            # TE realmente entregado (fin del RF → inicio del ADC) y compensación
            # de raster aplicada internamente (runbook tiempos-eco-por-raster).
            "TE_efectivo_us": round(te_efectivo * 1e6, 3),
            # Salto de raster EVITADO por la compensación (0 = no hacía falta).
            "te_compensacion_us": round(te_compensacion * 1e6, 4),
            "delta_theta_rad": round(delta_theta, 6),
            # ── S1: los ex-hardcodeados, efectivos y validados ──
            **avanzados,
        },
        "adc": {
            "T_adc_ms": round(T_adc * 1e3, 4),
            "dwell_us": round(dwell * 1e6, 4),
        },
        "files": {
            "seq": os.path.basename(seq_path),
            "npz": os.path.basename(npz_path),
        },
    }
