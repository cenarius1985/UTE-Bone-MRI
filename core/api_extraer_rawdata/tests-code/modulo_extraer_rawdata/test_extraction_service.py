"""
Tests del wrapper run_extraction() (Etapa 2).

Se procesa una adquisición VD/VE sintética.
"""

import json
import os

import numpy as np
import pytest


def _read_metadata(output_path: str) -> dict:
    with open(os.path.join(output_path, "metadata.json"), encoding="utf-8") as f:
        return json.load(f)


def test_extraccion_exitosa(sample_data_dir, extracted_dir):
    from app.services.extraction import run_extraction

    progress = []
    result = run_extraction(
        job_id="job-001",
        job_name="pac_test",
        input_path=sample_data_dir,
        on_progress=lambda p, m: progress.append((p, m)),
    )

    assert result["success"] is True
    assert result["n_extracted"] == 1
    assert result["n_failed"] == 0

    # El .npy fue generado
    out = result["output_path"]
    npy_files = [f for f in os.listdir(out) if f.endswith(".npy")]
    assert len(npy_files) == 1
    assert npy_files[0].endswith("_kspace_data_Python.npy")

    # Forma: stack de 10 mdb (16,8) → (10,16,8) → transpose (2,1,0) → (8,16,10)
    arr = np.load(os.path.join(out, npy_files[0]))
    assert arr.shape == (8, 16, 10)
    assert arr[3, 7, 2] == complex(207,3)

    # metadata.json coherente
    meta = _read_metadata(out)
    assert meta["status"] == "done"
    assert meta["progress"] == 100
    assert meta["n_extracted"] == 1
    assert meta["files"][0]["shape"] == [8, 16, 10]
    assert meta["finished_at"] is not None

    # Progreso reportado hasta 100
    assert progress[-1][0] == 100


def test_carpeta_inexistente(extracted_dir):
    from app.services.extraction import run_extraction

    result = run_extraction(
        job_id="job-002",
        job_name="no_existe",
        input_path="/ruta/que/no/existe",
    )
    assert result["success"] is False
    assert "no existe" in result["error_msg"].lower()
    meta = _read_metadata(result["output_path"])
    assert meta["status"] == "error"


def test_carpeta_sin_dat(tmp_path, extracted_dir):
    from app.services.extraction import run_extraction

    empty = tmp_path / "vacia"
    empty.mkdir()

    result = run_extraction(
        job_id="job-003",
        job_name="vacia",
        input_path=str(empty),
    )
    assert result["success"] is False
    assert ".dat" in result["error_msg"]
    meta = _read_metadata(result["output_path"])
    assert meta["status"] == "error"


def test_build_output_path_formato(extracted_dir):
    from app.services import extraction

    path = extraction.build_output_path("mi_job")
    # /extracted/YYYY-MM-DD/HHMMSS_mi_job
    parts = path.replace("\\", "/").split("/")
    assert parts[-1].endswith("_mi_job")
    assert len(parts[-2]) == 10  # YYYY-MM-DD


def test_resolve_input_relativa_y_absoluta():
    from app.services import extraction
    from app.core.config import DATA_DIR

    # Ruta absoluta del SO actual → se devuelve sin cambios (cross-platform).
    abs_path = os.path.join(DATA_DIR, "pac")  # DATA_DIR es absoluto
    assert os.path.isabs(abs_path)
    assert extraction.resolve_input(abs_path) == abs_path

    # Ruta relativa → se resuelve bajo DATA_DIR.
    rel_in = extraction.resolve_input("pac")
    assert rel_in == os.path.join(DATA_DIR, "pac")

def test_truncated_no_publication(sample_data_dir, extracted_dir):
    from pathlib import Path
    from app.services.extraction import run_extraction
    src=next(Path(sample_data_dir).glob("*.dat"))
    src.write_bytes(src.read_bytes()[:-192])
    result=run_extraction("bad","truncado",sample_data_dir)
    assert not result["success"] and result["n_failed"]==1
    assert not list(Path(extracted_dir).rglob("*.npy"))

def test_reject_channel_reordering(sample_data_dir,extracted_dir):
    from pathlib import Path
    from app.services.extraction import run_extraction
    src=next(Path(sample_data_dir).glob("*.dat"))
    data=bytearray(src.read_bytes())
    # ID del primer canal en la segunda adquisición.
    pos=10240+32+(192+16*(32+8*8))+192+24
    data[pos]=17
    src.write_bytes(data)
    result=run_extraction("invalid","canales",sample_data_dir)
    assert not result["success"]
    assert not list(Path(extracted_dir).rglob("*.npy"))
