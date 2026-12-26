"""Cliente local del motor T2*. Un proceso persistente por proceso FastAPI."""
import atexit
import json
import os
from pathlib import Path
import subprocess
import threading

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
                ["julia", "--startup-file=no", f"--project={PROJECT}", str(PROJECT/"statistics.jl")],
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


def evaluate(op, **fields):
    try:
        return _request(dict(op=op, **fields))
    except (OSError, ValueError, TypeError) as exc:
        raise T2EngineError(f"Operación Julia T2* {op}: {exc}") from exc
