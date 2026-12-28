"""
Servicio de reconstrucción radial.

Envuelve process_batch() de radial-reconstruction/src/coordinador.py
sin modificar el código científico existente.

Responsabilidades:
  - Resolver rutas de entrada dentro de /data
  - Crear carpeta de salida con timestamp Chile (YYYY-MM-DD/HHMMSS_nombre)
  - Generar metadata.json por reconstrucción
  - Actualizar progress en metadata durante la ejecución
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from typing import Callable, List, Optional

from app.core.config import JOINT_ALGORITHMS, DATA_DIR, EXTRACTED_DIR, RESULTS_DIR, TIMEZONE
from app.services.conversion import ensure_npz

# ── Configurar sys.path para importar el módulo científico ────────────────────
# radial-reconstruction/src/ usa importaciones relativas, por lo que hay que
# agregar radial-reconstruction/ al path y luego importar desde src.*
# __file__ = /workspace/app/services/reconstruction.py → subir 2 niveles = /workspace
_RECON_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "../../radial-reconstruction")
)
if _RECON_DIR not in sys.path:
    sys.path.insert(0, _RECON_DIR)

# La importación pesada (Julia) se difiere a tiempo de ejecución del job
# para no bloquear el arranque de la API.


# ── Tipos auxiliares ──────────────────────────────────────────────────────────

ProgressCallback = Callable[[int, str], None]  # (porcentaje, mensaje)


# ── Helpers de rutas ──────────────────────────────────────────────────────────

def resolve_input(input_path: str) -> str:
    """
    Devuelve ruta absoluta dentro del contenedor.
    - Absoluta → tal cual.
    - Relativa → se resuelve bajo DATA_DIR (/data).
    """
    if os.path.isabs(input_path):
        return input_path
    return os.path.join(DATA_DIR, input_path)


def build_output_path(job_name: str) -> str:
    """
    Construye la ruta de salida con timestamp de Chile:
      /results/YYYY-MM-DD/HHMMSS_job_name/

    Garantiza unicidad aunque se lancen varias reconstrucciones el mismo segundo.
    """
    now = datetime.now(tz=TIMEZONE)
    date_str = now.strftime("%Y-%m-%d")       # ej: 2026-03-22
    time_str = now.strftime("%H%M%S")          # ej: 143025
    folder_name = f"{time_str}_{job_name}"     # ej: 143025_paciente_01
    return os.path.join(RESULTS_DIR, date_str, folder_name)


# ── Metadata ──────────────────────────────────────────────────────────────────

def _write_metadata(output_path: str, data: dict) -> None:
    """Persiste metadata.json en el directorio de salida."""
    os.makedirs(output_path, exist_ok=True)
    meta_file = os.path.join(output_path, "metadata.json")
    with open(meta_file + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(meta_file + ".tmp", meta_file)


def _now_iso() -> str:
    return datetime.now(tz=TIMEZONE).isoformat()


# ── Servicio principal ────────────────────────────────────────────────────────

def run_reconstruction(
    job_id: str,
    job_name: str,
    input_path: str,
    algorithms: List[str],
    on_progress: Optional[ProgressCallback] = None,
    params: Optional[dict] = None,
) -> dict:
    """
    Ejecuta la reconstrucción radial completa.

    Este método es BLOQUEANTE y debe llamarse siempre en un thread separado
    (ThreadPoolExecutor), nunca directamente desde un endpoint async.

    Args:
        job_id:      UUID del job (para metadata).
        job_name:    Nombre descriptivo (usado en la carpeta de salida).
        input_path:  Ruta de entrada (relativa a /data o absoluta).
        algorithms:  Lista de algoritmos solicitados.
        on_progress: Callback opcional (progress: int 0-100, message: str).
        params:      Overrides de parámetros YA VALIDADOS por el endpoint
                     (parametros_efectivos). Se re-validan aquí como defensa
                     (un llamado directo sin pasar por el endpoint no puede
                     colar un valor fuera de rango) y el dict EFECTIVO queda
                     registrado en metadata.json como `parametros_usados`:
                     dos reconstrucciones del mismo input con parámetros
                     distintos no son comparables sin ese registro.

    Returns:
        dict con claves: success, output_path, error_msg
    """
    from src.parametros import parametros_efectivos
    parametros_usados = parametros_efectivos(params)

    def _progress(pct: int, msg: str) -> None:
        if on_progress:
            on_progress(pct, msg)

    # ── 1. Resolver rutas ─────────────────────────────────────────────────────
    abs_input = resolve_input(input_path)
    output_path = build_output_path(job_name)

    if os.path.exists(output_path):
        output_path += "_" + job_id[:8]
    metadata: dict = {
        "job_id": job_id,
        "job_name": job_name,
        "input_path": abs_input,
        "output_path": output_path,
        "algorithms_requested": algorithms,
        "algorithms_completed": [],
        # El registro que hace auditable la reconstrucción: qué parámetros
        # la produjeron. Sin esto, dos salidas del mismo input serían
        # indistinguibles aunque se ajustaron distinto.
        "parametros_usados": parametros_usados,
        "status": "running",
        "progress": 0,
        "created_at": _now_iso(),
        "started_at": _now_iso(),
        "finished_at": None,
        "error_msg": None,
    }
    _write_metadata(output_path, metadata)
    _progress(5, "Verificando carpeta de entrada...")

    # ── 2. Validar carpeta de entrada ─────────────────────────────────────────
    if not os.path.isdir(abs_input):
        msg = f"La carpeta de entrada no existe: {abs_input}"
        metadata.update(status="error", error_msg=msg, finished_at=_now_iso(), progress=0)
        _write_metadata(output_path, metadata)
        return {"success": False, "output_path": output_path, "error_msg": msg}

    # ── 3. Verificar / convertir trayectorias (.mat → .npz) ───────────────────
    _progress(10, "Verificando archivo de trayectorias ktraj_data...")
    ok, ktraj_path, conv_msg = ensure_npz(abs_input)
    if not ok:
        metadata.update(status="error", error_msg=conv_msg, finished_at=_now_iso(), progress=10)
        _write_metadata(output_path, metadata)
        return {"success": False, "output_path": output_path, "error_msg": conv_msg}

    _progress(15, f"Trayectorias listas: {conv_msg}")
    metadata["ktraj_path"] = ktraj_path
    _write_metadata(output_path, metadata)

    # ── 4. Importar módulos científicos (Julia carga aquí) ──────────────
    _progress(20, "Inicializando Julia y módulos científicos...")
    try:
        from src.reconstruccion import extract_twix
        from src.coordinador import process_batch          # noqa: PLC0415
        from src.extraer_rawdata import extract_rawdata_batch  # noqa: PLC0415
    except ImportError as exc:
        msg = f"No se pudo importar el módulo de reconstrucción: {exc}"
        metadata.update(status="error", error_msg=msg, finished_at=_now_iso(), progress=20)
        _write_metadata(output_path, metadata)
        return {"success": False, "output_path": output_path, "error_msg": msg}

    # ── 5. PASO 1 del script original: extraer rawdata .dat → .npy ───────────
    # /data está montado read-only → no se puede escribir dentro de abs_input.
    # Usamos /tmp/staging_{job_id}/extracted_rawdata/ como destino de extracción.
    # find_data_files(staging_dir) detecta la subcarpeta 'extracted_rawdata' y
    # prioriza los .npy sobre los .dat originales, exactamente como en el script.
    import glob
    import shutil
    staging_dir = os.path.join("/tmp", f"staging_{job_id}")
    extracted_dir = os.path.join(staging_dir, "extracted_rawdata")
    os.makedirs(extracted_dir, exist_ok=True)

    # ── 5a. Centralización: reutilizar .npy ya extraídos por rawdata-api ──────
    # Si existe una extracción previa COMPLETA para esta misma carpeta de entrada
    # en /extracted (montado read-only), se copian esos .npy al staging y se omite
    # la extracción con twixtools (paso costoso). Fallback seguro: si no hay un
    # match exacto, se extrae como siempre.
    sources = sorted(glob.glob(os.path.join(abs_input, "*.dat")))
    n_dat = len(sources)
    joint = bool(set(algorithms).intersection(JOINT_ALGORITHMS))
    # Para datos Twix conjuntos se necesitan IDs físicos, ausentes en la caché NPY.
    reused = _try_reuse_extracted(abs_input, extracted_dir, n_dat) if not joint else None

    if reused is not None:
        _progress(28, f"Raw data reutilizado desde /extracted: {reused} archivo(s) .npy (sin re-extraer).")
        metadata.update(progress=28, extracted_files=reused, rawdata_source="reused")
        _write_metadata(output_path, metadata)
    else:
        _progress(22, "Extrayendo rawdata de archivos .dat con Julia...")
        metadata.update(progress=22, rawdata_source="extracted")
        _write_metadata(output_path, metadata)

        try:
            try:
                metadata["channel_ids"] = extract_twix(sources, extracted_dir, _progress, joint=joint)
                metadata["rawdata_source"] = ("Julia VD/VE" if os.getenv("DIIA_TWIX_READER") == "native"
                                              else "MRITwixTools.jl")
                n_extracted = n_dat
            except RuntimeError as exc:
                if joint:
                    raise ValueError("No se pudo verificar la identidad de bobinas para la serie conjunta") from exc
                # Otros formatos Siemens conservan el lector anterior para todo el lote.
                metadata["reader_fallback"] = str(exc)
                metadata["rawdata_source"] = "twixtools"
                extracted_files = extract_rawdata_batch(abs_input, output_folder=extracted_dir)
                n_extracted = len(extracted_files)
            if not n_extracted or n_extracted != n_dat:
                raise ValueError(f"Extracción incompleta: {n_extracted}/{n_dat}")
            _progress(28, f"Extracción completada: {n_extracted} archivo(s) .npy generados en /tmp/staging.")
            metadata.update(progress=28, extracted_files=n_extracted)
            _write_metadata(output_path, metadata)
        except Exception as exc:
            import traceback
            shutil.rmtree(staging_dir, ignore_errors=True)
            msg = f"Error durante la extracción de rawdata: {exc}\n{traceback.format_exc()}"
            metadata.update(status="error", error_msg=str(exc), finished_at=_now_iso(), progress=22)
            _write_metadata(output_path, metadata)
            return {"success": False, "output_path": output_path, "error_msg": str(exc)}

    # ── 6. PASO 2 del script original: reconstrucción con process_batch ───────
    # data_dir=staging_dir → find_data_files() encuentra extracted_rawdata/*.npy.
    # ktraj_path se pasa explícitamente (viene de abs_input, /data read-only está bien).
    # output_dir=output_path → resultados en /results (read-write).
    _progress(30, f"Reconstrucción CUDA ({algorithms}, "
                  f"TV scale={parametros_usados['tv_scale']:g})...")
    metadata.update(progress=30)
    _write_metadata(output_path, metadata)

    try:
        metadata["reconstruction"] = process_batch(
            methods=algorithms,
            on_progress=_progress,
            data_dir=staging_dir,
            ktraj_path=ktraj_path,
            output_dir=output_path,
            parametros=parametros_usados,
        )
    except Exception as exc:
        import traceback
        msg = f"Error durante la reconstrucción: {exc}\n{traceback.format_exc()}"
        metadata.update(status="error", error_msg=str(exc), finished_at=_now_iso(), progress=30)
        _write_metadata(output_path, metadata)
        return {"success": False, "output_path": output_path, "error_msg": str(exc)}
    finally:
        # Limpiar staging area independientemente del resultado
        shutil.rmtree(staging_dir, ignore_errors=True)

    # ── 6. Detectar qué algoritmos se completaron ────────────────────────────
    completed = _detect_completed_algorithms(output_path)
    from app.services.post_alignment import queue_alignment
    metadata["alignment"]=queue_alignment(output_path,completed)
    _progress(100, f"Reconstrucción completada. Algoritmos: {completed}")

    metadata.update(
        status="done",
        progress=100,
        algorithms_completed=completed,
        finished_at=_now_iso(),
    )
    _write_metadata(output_path, metadata)

    return {"success": True, "output_path": output_path, "error_msg": None}


# ── Helper: reutilizar raw data extraído por rawdata-api ──────────────────────

def _try_reuse_extracted(abs_input: str, dest_dir: str, n_dat: int) -> Optional[int]:
    """
    Busca en EXTRACTED_DIR (/extracted) una extracción previa COMPLETA para la
    carpeta de entrada `abs_input` y, si la encuentra, copia sus .npy a `dest_dir`.

    Criterios estrictos (para garantizar reuso seguro; cualquier fallo → None):
      - metadata.json con status == "done"
      - input_path idéntico a abs_input
      - cantidad de .npy (*kspace_data_Python.npy) == n_dat (extracción completa)

    Si hay varias extracciones válidas, usa la más reciente (created_at).

    Returns:
        int con la cantidad de .npy copiados, o None si no hay match → re-extraer.
    """
    if n_dat <= 0 or not os.path.isdir(EXTRACTED_DIR):
        return None

    import glob
    import json
    import shutil

    target = os.path.normpath(abs_input)
    candidates = []  # (created_at, npy_paths)

    for root, _dirs, files in os.walk(EXTRACTED_DIR):
        if "metadata.json" not in files:
            continue
        try:
            with open(os.path.join(root, "metadata.json"), encoding="utf-8") as f:
                meta = json.load(f)
        except Exception:
            continue

        if meta.get("status") != "done":
            continue
        if os.path.normpath(meta.get("input_path", "")) != target:
            continue

        npys = glob.glob(os.path.join(root, "*kspace_data_Python.npy"))
        expected = {os.path.splitext(os.path.basename(path))[0] + "_kspace_data_Python.npy"
                    for path in glob.glob(os.path.join(abs_input, "*.dat"))}
        if len(npys) != n_dat or {os.path.basename(path) for path in npys} != expected:
            continue

        candidates.append((meta.get("created_at", ""), npys))

    if not candidates:
        return None

    candidates.sort(key=lambda c: c[0], reverse=True)
    _, npys = candidates[0]

    try:
        for src in npys:
            shutil.copy2(src, os.path.join(dest_dir, os.path.basename(src)))
    except Exception:
        # Si la copia falla, abortar el reuso y dejar que se extraiga normalmente.
        return None

    return len(npys)


# ── Helper: detectar algoritmos completados ───────────────────────────────────

def _detect_completed_algorithms(output_path: str) -> List[str]:
    """
    Inspecciona el directorio de salida para determinar qué algoritmos
    generaron resultados (al menos un PNG en su carpeta de magnitud).
    """
    completed = []
    from app.core.config import RESULT_ALGORITHMS as AVAILABLE_ALGORITHMS
    for algo in AVAILABLE_ALGORITHMS:
        png_mag_dir = os.path.join(output_path, algo, "png", "magnitude")
        if os.path.isdir(png_mag_dir) and any(
            f.endswith(".png") for f in os.listdir(png_mag_dir)
        ):
            completed.append(algo)
    return completed
