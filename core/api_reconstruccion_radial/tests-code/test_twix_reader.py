"""Synthetic VD/VE regression. No scanner export or CUDA device required."""
from pathlib import Path
from struct import pack, pack_into
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "radial-reconstruction"))
from src.reconstruccion import extract_twix
from src.cartesiana.lector_twix import extraer_adquisiciones


def fixture(path, swapped=False):
    ids = [0, 2, 19]
    expected = np.empty((4, 3, 4), dtype=np.complex64)
    buf = bytearray(10240)
    header = b"Pulseq = 1\n"
    buf += pack("<I", len(header) + 4) + header
    entries = []
    for j in range(4):
        # Keep all line counters identical to reveal accidental averaging/sorting.
        mdh = bytearray(192)
        pack_into("<I", mdh, 0, 192 + 64 * len(ids))
        pack_into("<HH", mdh, 48, 4, len(ids))
        entries.append(SimpleNamespace(
            mdh=SimpleNamespace(SamplesInScan=4), is_image_scan=lambda: True,
            version_is_ve=True, mem_pos=len(buf), fid=SimpleNamespace(name=str(path)),
            cSlc=0, cPar=0, cLin=0))
        buf += mdh
        for k, channel in enumerate(ids[::-1] if swapped and j == 2 else ids):
            expected[:, k, j] = np.arange(4) + 10*j + 1j*channel
            buf += pack("<I20xH6x", (64 << 8) | 2, channel)
            buf += expected[:, k, j].tobytes()
    buf += pack("<I36xQ144x", 192, 1)
    pack_into("<II8xQQ", buf, 0, 0, 1, 10240, len(buf) - 10240)
    path.write_bytes(buf)
    return expected, entries


def test_signal_reader():
    with TemporaryDirectory() as folder:
        path = Path(folder) / "synthetic.dat"
        expected, entries = fixture(path)
        assert extract_twix([path], folder) == [0, 2, 19]
        np.testing.assert_array_equal(
            np.load(Path(folder) / "synthetic_kspace_data_Python.npy"), expected)
        scan = {"mdb": entries}
        rows = extraer_adquisiciones(scan)
        assert scan["signal_reader"] == "MRITwixTools.jl"
        np.testing.assert_array_equal(np.stack([a.data.T for a in rows], -1), expected)
        for swapped in (False, True):
            _, invalid = fixture(path, swapped=swapped)
            if not swapped:
                invalid.reverse()
            try:
                extraer_adquisiciones({"mdb": invalid})
            except RuntimeError:
                continue
            raise AssertionError("Unexpected MDH or channel order accepted")


if __name__ == "__main__":
    test_signal_reader()
    print("VD/VE OK")
