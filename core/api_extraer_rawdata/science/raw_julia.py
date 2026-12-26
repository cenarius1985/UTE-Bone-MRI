"""Extracción VD/VE con publicación atómica por archivo."""
import atexit
import base64
from datetime import datetime
import os
from pathlib import Path
import subprocess
import tempfile
import threading

PROJECT = Path(__file__).resolve().parents[1] / "numerics"
_lock = threading.Lock()
_proc = None


def close():
    global _proc
    if _proc is not None:
        _proc.kill()
        _proc.wait()
        _proc.stdin.close()
        _proc.stdout.close()
        _proc = None


atexit.register(close)


def backend():
    value = os.getenv("RAWDATA_BACKEND", "cpu").lower()
    if value not in ("cpu", "cuda", "twixtools"):
        raise ValueError("RAWDATA_BACKEND inválido")
    return value


def read_file(src, dst):
    global _proc
    with _lock, tempfile.TemporaryDirectory(dir=dst.parent) as folder:
        tmp = Path(folder) / "array.npy"
        if _proc is None or _proc.poll() is not None:
            close()
            _proc = subprocess.Popen(
                ["julia", "--startup-file=no", f"--project={PROJECT}", str(PROJECT/"raw.jl")],
                env=dict(os.environ, RAWDATA_BACKEND=backend()),
                stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        timer = threading.Timer(float(os.getenv("JULIA_JOB_TIMEOUT", "600")), _proc.kill)
        timer.start()
        try:
            _proc.stdin.write(b" ".join(base64.b64encode(os.fsencode(p.resolve())) for p in (src,tmp))+b"\n")
            _proc.stdin.flush()
            status = _proc.stdout.readline().decode().strip()
            if not status.startswith("OK "):
                raise RuntimeError(status or "Julia interrumpida")
            _, dims, channels = status.split()
            shape = tuple(map(int, dims.split(",")))
            ids = list(map(int, channels.split(",")))
            os.replace(tmp, dst)
            return shape, ids
        except (BrokenPipeError, UnicodeError):
            close()
            raise
        finally:
            timer.cancel()


def extract_rawdata_batch(folder_path, output_folder=None, *, log=None):
    if backend()=="twixtools":
        from extraer_rawdata import extract_rawdata_batch as legacy
        return legacy(folder_path, output_folder)
    folder = Path(folder_path)
    output = Path(output_folder) if output_folder else folder/"extracted_rawdata"
    output.mkdir(exist_ok=True,parents=True)
    files = []
    for src in sorted(folder.glob("*.dat")):
        dst = output/(src.stem+"_kspace_data_Python.npy")
        try:
            shape, ids = read_file(src,dst)
        except (OSError, RuntimeError) as exc:
            print(f"{src.name}: {exc}", file=log)
            continue
        files.append(dict(original_file=src.name, output_file=str(dst), shape=shape,
                          channel_ids=ids, timestamp=datetime.now().isoformat()))
    return files
