"""IPC local por lotes. Los arrays se transfieren en orden C, sin archivos."""
import atexit
import os
from pathlib import Path
import subprocess
import threading
from queue import LifoQueue

import numpy as np

_PROJECT = Path(__file__).resolve().parents[2] / "julia"
# Un canal exclusivo por solicitud, reutilizando primero procesos calientes.
_capacity = int(os.getenv("JULIA_WORKERS", "1"))
if not 1 <= _capacity <= 8:
    raise ValueError("JULIA_WORKERS debe estar entre 1 y 8")
_available = LifoQueue(_capacity)
_workers = [None] * _capacity
for _index in range(_capacity):
    _available.put(_index)


def _stop(index):
    proc = _workers[index]
    if proc is not None:
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        proc.stdin.close()
        proc.stdout.close()
        _workers[index] = None


@atexit.register
def close():
    for index in range(_capacity):
        _stop(index)


def execute(operation, data, size):
    values = np.ascontiguousarray(data, dtype=np.float64).ravel()
    timeout = float(os.getenv("JULIA_JOB_TIMEOUT", "600"))
    index = _available.get()
    try:
        proc = _workers[index]
        if proc is None or proc.poll() is not None:
            _stop(index)
            proc = _workers[index] = subprocess.Popen(
                ["julia", "--startup-file=no", f"--project={_PROJECT}", str(_PROJECT/"worker.jl")],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        timer = threading.Timer(timeout, proc.kill)
        timer.start()
        try:
            proc.stdin.write(f"{operation} {values.size}\n".encode("ascii"))
            proc.stdin.write(memoryview(values).cast("B"))
            proc.stdin.flush()
            status = proc.stdout.readline()
            if status != f"OK {size}\n".encode():
                raise RuntimeError("Julia: " + (status.decode(errors="replace").strip() or "proceso interrumpido"))
            raw = proc.stdout.read(8 * size)
            if len(raw) != 8 * size:
                raise RuntimeError("Respuesta Julia incompleta")
            return np.frombuffer(raw, dtype=np.float64)
        except BaseException:
            _stop(index)
            raise
        finally:
            timer.cancel()
    finally:
        _available.put(index)
