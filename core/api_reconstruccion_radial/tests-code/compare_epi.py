"""Run after test_epi_phantom.jl, passing its output directory."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sys
import h5py
import numpy as np
from src.libre.fingerprint import analizar
from src.libre.asistente import PropuestaRecon
from app.services import reconstruccion_libre as libre


def compare(root, target):
    libre.UPLOADS_DIR = str(target / "uploads")
    libre.RESULTS_DIR = str(target / "results")
    with h5py.File(root / "truth.h5") as h:
        truth = h["density"][:]
    for pf, algo in [(8,"epi_full"),(6,"epi_pocs")]:
        path = root / f"epi{pf}" / "epi_signal.h5"
        data = libre.guardar_upload(path.name, path.read_bytes())
        params = analizar(str(path))["epi"]
        assert params["AcquiredLines"] == truth.shape[0]*pf//8
        cfg = PropuestaRecon(dims={},trayectoria={"tipo":"cartesiana"},
                             motor={"algoritmo":algo,"max_iter":24}).model_dump()
        result = libre.run_reconstruccion_libre(algo,algo,data["upload_id"],path.name,cfg)
        assert result["success"], result
        folder = Path(result["output_path"])
        meta = json.loads((folder/"metadata.json").read_text())
        assert meta["algorithms_completed"] == [algo]
        assert meta["serie"]["engine"] == "Julia/FFTW"
        image = np.load(next((folder/algo/"numpy/magnitude").glob("*.npy")))
        assert image.shape == truth.shape and np.isfinite(image).all()
        assert next((folder/algo/"dcm/magnitude").glob("*.dcm")).stat().st_size > 0
        r = np.corrcoef(image.ravel(), truth.ravel())[0,1]
        print(algo, params["TeEffective_ms"], r)
        assert r > 0.98


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        compare(Path(sys.argv[1]),Path(folder))
