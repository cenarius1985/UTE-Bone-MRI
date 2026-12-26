"""Cliente local del motor T2*. Un proceso persistente por proceso FastAPI."""
import atexit
import json
import os
from pathlib import Path
import subprocess
import threading
from types import SimpleNamespace

import numpy as np

PROJECT = Path(__file__).resolve().parents[1] / "julia"
_lock = threading.Lock()
_process = None


class T2EngineError(RuntimeError):
    """Nunca convertir un fallo de infraestructura en ausencia de un componente."""


@atexit.register
def close():
    with _lock:
        if _process is not None and _process.poll() is None:
            _process.stdin.close()
            try:
                _process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                _process.kill()
                _process.wait()


def _request(payload):
    global _process
    line = json.dumps(payload, allow_nan=False, default=lambda x: x.tolist())
    with _lock:
        if _process is None or _process.poll() is not None:
            _process = subprocess.Popen(
                ["julia", "--startup-file=no", f"--project={PROJECT}", str(PROJECT/"worker.jl")],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf8", bufsize=1)
        proc = _process
        timer = threading.Timer(float(os.getenv("T2_TIMEOUT_SECONDS", "180")), proc.kill)
        timer.start()
        try:
            print(line, file=proc.stdin, flush=True)
            for response in proc.stdout:
                if response.startswith("T2 "):
                    data = json.loads(response[3:])
                    if "error" in data:
                        raise T2EngineError(data["error"])
                    return data
            raise T2EngineError("Julia terminó sin respuesta durante el ajuste T2*")
        finally:
            timer.cancel()


def fit(model, te, y, bounds, *, sigma=1., coils=1., hz=0., scale=1.,
        starts=(), full=None, slots=None, mle=False, unbounded=False, anchor=0., width=0., roi_mean=False):
    if slots is None:
        slots = list(range(len(bounds)))
    if full is None:
        full = [0.] * len(bounds)
    try:
        data = _request(dict(model=model, te=te, y=y, bounds=bounds, sigma=sigma,
                             coils=coils, hz=hz, scale=scale, starts=starts,
                             roi_mean=roi_mean,
                             full=full, slots=slots, anchor=anchor, width=width, mle=mle, unbounded=unbounded))
    except (OSError, ValueError, TypeError) as exc:
        raise T2EngineError(f"Motor Julia T2*: {exc}") from exc
    data["x"] = np.asarray(data["x"], dtype=float)
    for key in ("params","prediction_mle"):
        if key in data["result"]:
            data["result"][key] = np.asarray(data["result"][key], dtype=float)
    return SimpleNamespace(**data)


def evaluate(op, **fields):
    try:
        return _request(dict(op=op, **fields))
    except (OSError, ValueError, TypeError) as exc:
        raise T2EngineError(f"Operación Julia T2* {op}: {exc}") from exc


def warmup():
    """Preparar los tipos de los ajustes antes de servir el primer análisis."""
    te = [30,60,100,200,500,1000,2500,4000,8000,12200,20000,25000]
    y = [1.,.97,.93,.87,.79,.7,.6,.51,.4,.34,.26,.19]
    bounds = [(0.,1.),(20.,1500.),(0.,1.),(1500.,30000.),(0.,3.)]
    fit("mono", te, y, [(0.,3.),(20.,100000.),(.005,.02)], starts=[[1.,6000.,.01]])
    fit("tri", te, y, bounds, full=[0.,0.,0.,0.,0.,50000.], sigma=.01, hz=82.)
    from simulador_t2 import generar_serie
    generar_serie("S1_tricomponente_sano", con_medula=True)
