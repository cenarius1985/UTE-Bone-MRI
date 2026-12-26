"""
Servicio de la reconstrucción LIBRE (tipo `libre`, PRD 09).

Espejo de reconstruccion_cartesiana.py: mismas reglas de salida y
metadata.json, pero la entrada es un k-space SUBIDO (+ trayectoria
opcional) y una config completa (dims/orden/dtype/trayectoria/motor).
Incluye el almacén de RECETAS persistente (/results, volumen rw) y el
listado de jobs libres (escaneo de metadata.json).
"""

from __future__ import annotations

import json
import os
import sys
import uuid
from datetime import datetime
from typing import Callable, Dict, List, Optional

from app.core.config import RESULTS_DIR, TIMEZONE, UPLOADS_DIR

_RECON_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "../../radial-reconstruction")
)
if _RECON_DIR not in sys.path:
    sys.path.insert(0, _RECON_DIR)

ProgressCallback = Callable[[int, str], None]

#: Almacén de recetas (volumen rw → sobrevive rebuilds; patrón del perfil).
RECETAS_FILE = os.path.join(RESULTS_DIR, "recetas_libre.json")

#: Recetas semilla (PRD §8: cine/MOLLI difieren en semántica del eje).
RECETAS_SEMILLA = [
    {
        "id": "semilla-cartesiana-2d",
        "nombre": "Cartesiana 2D multi-slice (con PF)",
        "fuente": "semilla",
        "config": {
            "dims": {"kx": 0, "ky": 1, "bobina": 2, "slice": 3},
            "orden": "C", "dtype_interpretacion": "complex",
            "trayectoria": {"tipo": "cartesiana", "params": {}},
            "motor": {"algoritmo": "fft", "im_size": 256,
                      "density": "pipe", "max_iter": 50},
        },
    },
    {
        "id": "semilla-cine-radial",
        "nombre": "Cine radial golden-angle (multi-frame)",
        "fuente": "semilla",
        "config": {
            "dims": {"bobina": 0, "frame": 2},
            "orden": "C", "dtype_interpretacion": "complex",
            "trayectoria": {"tipo": "radial",
                            "params": {"spokes": 64, "puntos": 256,
                                       "golden": True}},
            "motor": {"algoritmo": "cs", "im_size": 256,
                      "density": "pipe", "max_iter": 30},
        },
    },
    {
        "id": "semilla-molli-cartesiano",
        "nombre": "MOLLI cartesiano (frames = TI)",
        "fuente": "semilla",
        "config": {
            "dims": {"kx": 0, "ky": 1, "bobina": 2, "frame": 3},
            "orden": "C", "dtype_interpretacion": "complex",
            "trayectoria": {"tipo": "cartesiana", "params": {}},
            "motor": {"algoritmo": "sense", "im_size": 256,
                      "density": "pipe", "max_iter": 20},
        },
    },
    {
        "id": "semilla-espiral",
        "nombre": "Espiral arquímedes single-shot",
        "fuente": "semilla",
        "config": {
            "dims": {"bobina": 0},
            "orden": "C", "dtype_interpretacion": "complex",
            "trayectoria": {"tipo": "espiral",
                            "params": {"vueltas": 8, "puntos": 1024,
                                       "interleaves": 1}},
            "motor": {"algoritmo": "rss", "im_size": 256,
                      "density": "pipe", "max_iter": 50},
        },
    },
]


# ── Recetas ──────────────────────────────────────────────────────────────────

def _leer_recetas() -> List[dict]:
    if not os.path.isfile(RECETAS_FILE):
        return list(RECETAS_SEMILLA)
    try:
        with open(RECETAS_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else list(RECETAS_SEMILLA)
    except Exception:
        return list(RECETAS_SEMILLA)


def listar_recetas() -> List[dict]:
    return _leer_recetas()


def guardar_receta(nombre: str, config: dict, fuente: str = "manual",
                   veredicto: Optional[str] = None) -> dict:
    """Crea/actualiza una receta por nombre; persiste en /results."""
    recetas = _leer_recetas()
    existente = next((r for r in recetas
                      if r.get("nombre") == nombre and r.get("fuente") == fuente), None)
    if existente:
        existente["config"] = config
        existente["veredicto"] = veredicto or existente.get("veredicto")
        existente["usos"] = int(existente.get("usos", 0))
        receta = existente
    else:
        receta = {
            "id": f"receta_{uuid.uuid4().hex[:8]}",
            "nombre": nombre, "fuente": fuente, "veredicto": veredicto,
            "config": config, "usos": 0,
            "creado": datetime.now(tz=TIMEZONE).isoformat(),
        }
        recetas.append(receta)
    os.makedirs(RESULTS_DIR, exist_ok=True)
    with open(RECETAS_FILE, "w", encoding="utf-8") as f:
        json.dump(recetas, f, ensure_ascii=False, indent=2)
    return receta


def marcar_uso(receta_id: str) -> None:
    recetas = _leer_recetas()
    for r in recetas:
        if r.get("id") == receta_id:
            r["usos"] = int(r.get("usos", 0)) + 1
    with open(RECETAS_FILE, "w", encoding="utf-8") as f:
        json.dump(recetas, f, ensure_ascii=False, indent=2)


def borrar_receta(receta_id: str) -> bool:
    recetas = _leer_recetas()
    restantes = [r for r in recetas if r.get("id") != receta_id]
    if len(restantes) == len(recetas):
        return False
    with open(RECETAS_FILE, "w", encoding="utf-8") as f:
        json.dump(restantes, f, ensure_ascii=False, indent=2)
    return True


# ── Uploads ──────────────────────────────────────────────────────────────────

def guardar_upload(nombre: str, contenido: bytes) -> dict:
    """Guarda un archivo subido en /uploads_libre/<id>/<nombre>."""
    upload_id = datetime.now(tz=TIMEZONE).strftime("%Y%m%d%H%M%S") + \
        uuid.uuid4().hex[:6]
    carpeta = os.path.join(UPLOADS_DIR, upload_id)
    os.makedirs(carpeta, exist_ok=True)
    seguro = os.path.basename(nombre)
    ruta = os.path.join(carpeta, seguro)
    with open(ruta, "wb") as f:
        f.write(contenido)
    return {"upload_id": upload_id, "name": seguro,
            "size_mb": round(len(contenido) / 1024 / 1024, 2),
            "ruta": ruta}


def ruta_upload(upload_id: str, nombre: str) -> str:
    """Ruta absoluta de un subido (defensa anti path-traversal)."""
    ruta = os.path.join(UPLOADS_DIR, os.path.basename(upload_id),
                        os.path.basename(nombre))
    if not os.path.isfile(ruta):
        raise ValueError(f"upload no encontrado: {upload_id}/{nombre}")
    return ruta


# ── Historial ────────────────────────────────────────────────────────────────

def listar_jobs_libres() -> List[dict]:
    """Escanea /results buscando metadata.json con reconstruction_type=libre."""
    jobs = []
    for root, _dirs, files in os.walk(RESULTS_DIR):
        if "metadata.json" not in files:
            continue
        try:
            with open(os.path.join(root, "metadata.json"), encoding="utf-8") as f:
                meta = json.load(f)
            if meta.get("reconstruction_type") == "libre":
                jobs.append({
                    "job_id": meta.get("job_id"),
                    "job_name": meta.get("job_name"),
                    "status": meta.get("status"),
                    "created_at": meta.get("created_at"),
                    "algorithms_completed": meta.get("algorithms_completed", []),
                    "n_slices": meta.get("n_slices"),
                    "receta": (meta.get("receta") or {}).get("nombre"),
                    "output_path": root,
                    "reconstruction_id": os.path.basename(root),
                    "date": os.path.basename(os.path.dirname(root)),
                })
        except Exception:
            continue
    jobs.sort(key=lambda j: j.get("created_at") or "", reverse=True)
    return jobs[:100]


# ── Job de reconstrucción ────────────────────────────────────────────────────

def run_reconstruccion_libre(
    job_id: str,
    job_name: str,
    upload_id: str,
    kspace_filename: str,
    config: dict,
    trayectoria_filename: Optional[str] = None,
    receta_id: Optional[str] = None,
    on_progress: Optional[ProgressCallback] = None,
    prompt: Optional[str] = None,
) -> dict:
    """BLOQUEANTE (thread del job_manager). Espejo del cartesiano."""
    def _now():
        return datetime.now(tz=TIMEZONE).isoformat()

    def _progress(pct, msg):
        if on_progress:
            on_progress(pct, msg)

    try:
        ruta_ks = ruta_upload(upload_id, kspace_filename)
        ruta_traj = (ruta_upload(upload_id, trayectoria_filename)
                     if trayectoria_filename else None)
    except ValueError as exc:
        return {"success": False, "output_path": None, "error_msg": str(exc)}

    now = datetime.now(tz=TIMEZONE)
    output_path = os.path.join(
        RESULTS_DIR, now.strftime("%Y-%m-%d"),
        f"{now.strftime('%H%M%S')}_{job_name}")

    metadata: Dict[str, object] = {
        "job_id": job_id, "job_name": job_name,
        "reconstruction_type": "libre",
        "input_kspace": os.path.basename(ruta_ks),
        "upload_id": upload_id,
        "trayectoria_archivo": trayectoria_filename,
        "config": config, "prompt": prompt,
        "algorithms_requested": [config.get("motor", {}).get("algoritmo", "fft")],
        "algorithms_completed": [],
        "receta": next(({"id": r.get("id"), "nombre": r.get("nombre")}
                        for r in _leer_recetas() if r.get("id") == receta_id), None),
        "status": "running", "progress": 0,
        "created_at": _now(), "started_at": _now(),
        "finished_at": None, "error_msg": None,
    }
    os.makedirs(output_path, exist_ok=True)

    def _volcar(extra=None):
        if extra:
            metadata.update(extra)
        with open(os.path.join(output_path, "metadata.json"), "w",
                  encoding="utf-8") as f:
            json.dump(metadata, f, ensure_ascii=False, indent=2, default=str)

    _volcar()
    _progress(5, "Preparado el staging del k-space...")

    from src.coordinador_libre import procesar_libre
    try:
        resultado = procesar_libre(
            ruta_ks, config, output_dir=output_path,
            ruta_trayectoria=ruta_traj, on_progress=on_progress,
            prompt=prompt)
    except Exception as exc:  # cinturón: el núcleo ya captura
        import traceback
        resultado = {"success": False,
                     "error_msg": f"{exc}\n{traceback.format_exc()}"}

    if not resultado.get("success"):
        _volcar({"status": "error", "error_msg": resultado.get("error_msg"),
                 "finished_at": _now()})
        return {"success": False, "output_path": output_path,
                "error_msg": resultado.get("error_msg")}

    algo = resultado.get("algoritmo", "fft")
    from app.services.post_alignment import queue_alignment
    png_dir = os.path.join(output_path, algo, "png", "magnitude")
    ok = os.path.isdir(png_dir) and any(f.endswith(".png")
                                        for f in os.listdir(png_dir))
    if receta_id:
        marcar_uso(receta_id)
    _volcar({
        "status": "done" if ok else "error",
        "progress": 100 if ok else 97,
        "algorithms_completed": [algo] if ok else [],
        "alignment": queue_alignment(output_path,[algo]) if ok else {},
        "n_slices": resultado.get("n_slices"),
        "trayectoria": resultado.get("trayectoria"),
        "archivos_generados": resultado.get("archivos"),
        "serie": resultado["serie"],
        "parametros_usados": resultado["serie"].get("parametros_usados", config.get("motor", {})),
        "finished_at": _now(),
        "error_msg": None if ok else "sin PNG de magnitud",
    })
    _progress(100, "Reconstrucción libre completada")
    return {"success": ok, "output_path": output_path, "error_msg": None}
