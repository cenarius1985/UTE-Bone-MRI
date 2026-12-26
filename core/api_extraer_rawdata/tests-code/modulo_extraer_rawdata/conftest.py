"""Fichero RAID VD/VE mínimo con diez adquisiciones y canales identificables."""
import struct
import os
import sys
import tempfile

from pathlib import Path

import numpy as np
import pytest

# ── Asegurar que el core es importable (pytest desde la raíz del repo o del core)
_CORE = Path(__file__).resolve().parents[2]
if str(_CORE) not in sys.path:
    sys.path.insert(0, str(_CORE))

# ── Env vars a nivel de módulo (antes de importar app.core.config) ─────────────
_DATA_TMP = tempfile.mkdtemp(prefix="rawdata_data_test_")
_EXTRACTED_TMP = tempfile.mkdtemp(prefix="rawdata_extracted_test_")
os.environ["DATA_DIR"] = _DATA_TMP
os.environ["EXTRACTED_DIR"] = _EXTRACTED_TMP


def make_dat(path):
    ns,nc=8,16
    blocks=bytearray(32)
    struct.pack_into("<I",blocks,0,len(blocks))
    for j in range(10):
        mdh=bytearray(192)
        struct.pack_into("<I",mdh,0,192+nc*(32+8*ns))
        struct.pack_into("<HH",mdh,48,ns,nc)
        blocks+=mdh
        for c in range(nc):
            ch=bytearray(32)
            struct.pack_into("<H",ch,24,c)
            blocks+=ch
            blocks+=np.asarray([complex(j*100+c,k) for k in range(ns)],dtype="<c8").tobytes()
    end=bytearray(192)
    struct.pack_into("<Q",end,40,1)
    header=bytearray(10240)
    struct.pack_into("<II",header,0,0,1)
    struct.pack_into("<QQ",header,16,len(header),len(blocks)+len(end))
    path.write_bytes(header+blocks+end)


# ── Fixtures ───────────────────────────────────────────────────────────────────

@pytest.fixture
def sample_data_dir(tmp_path) -> str:
    """Carpeta temporal con un .dat de muestra (estructura VD/VE)."""
    folder = tmp_path / "paciente_test"
    folder.mkdir()
    make_dat(folder / "meas_MID00021_FID00938_UTE2DCS_TE20us.dat")
    return str(folder)


@pytest.fixture
def extracted_dir(tmp_path, monkeypatch) -> str:
    """Redirige EXTRACTED_DIR del servicio a un tmp aislado por test."""
    out = tmp_path / "extracted"
    out.mkdir()
    from app.services import extraction
    monkeypatch.setattr(extraction, "EXTRACTED_DIR", str(out))
    return str(out)


@pytest.fixture
def client():
    """TestClient de FastAPI."""
    from fastapi.testclient import TestClient
    from app.main import create_app
    return TestClient(create_app())
