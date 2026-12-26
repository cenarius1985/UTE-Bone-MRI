"""Canal privado para el registro y el remuestreo. Una serie por solicitud ECC."""
import atexit
import os
from pathlib import Path
import subprocess
import threading

import numpy as np

_project = Path(__file__).resolve().parents[1] / "numerics"
_lock = threading.Lock()
_proc = None


def backend():
    value = os.getenv("ALIGN_BACKEND", "cpu").lower()
    if value not in ("cpu", "cuda", "opencv"):
        raise ValueError("ALIGN_BACKEND inválido")
    return value


@atexit.register
def close():
    global _proc
    if _proc is not None:
        _proc.kill()
        _proc.wait()
        _proc.stdin.close()
        _proc.stdout.close()
        _proc = None


def _run(op, images, args, count):
    global _proc
    buf = np.ascontiguousarray(images, dtype=np.float32)
    h, w = buf.shape[-2:]
    if buf.ndim != (2 if op=="warp" else 3) or not w or not h:
        raise ValueError("Se requieren imágenes 2D no vacías")
    with _lock:
        if _proc is None or _proc.poll() is not None:
            close()
            _proc = subprocess.Popen(
                ["julia", "--startup-file=no", f"--project={_project}", str(Path(os.getenv("MRI_SHARED_SRC", _project)) / "align.jl")],
                env=dict(os.environ, ALIGN_BACKEND=backend()), stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        timer=threading.Timer(float(os.getenv("JULIA_JOB_TIMEOUT", "600")), _proc.kill)
        timer.start()
        try:
            _proc.stdin.write(f"{op} {w} {h} {buf.size//(w*h)}\n".encode())
            _proc.stdin.write(np.asarray(args,dtype=np.float64).tobytes())
            _proc.stdin.write(memoryview(buf).cast("B"))
            _proc.stdin.flush()
            status=_proc.stdout.readline().decode().strip()
            if status!=f"OK {count}":
                raise RuntimeError(status or "Se interrumpió el registro en Julia")
            result=_proc.stdout.read(4*count)
            if len(result)!=4*count:
                raise RuntimeError("Remuestreo incompleto")
            return np.frombuffer(result,dtype=np.float32)
        except BaseException:
            close()
            raise
        finally:
            timer.cancel()


def estimate(images, config):
    args=(config.imagen_referencia_idx+1, config.numero_iteraciones_ecc, config.criterio_terminacion_ecc)
    return _run("ecc", images, args, 4*len(images)).reshape(-1,4)


def warp(image, matrix):
    x,y = matrix[:2,2]
    if x==y==0:
        return image.copy()
    out=_run("warp", image, (x,y), image.size).reshape(image.shape)
    if np.issubdtype(image.dtype,np.integer):
        info=np.iinfo(image.dtype)
        out=np.clip(np.rint(out),info.min,info.max)
    return out.astype(image.dtype)
