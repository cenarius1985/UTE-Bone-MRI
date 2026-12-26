"""Audita un job terminado contra la API HTTP sin modificar sus archivos."""
import io
import json
import sys
from urllib.request import urlopen
from urllib.parse import quote

import numpy as np
import pydicom


def audit(base, job_id):
    def get(path):
        with urlopen(base.rstrip("/") + "/" + quote(path), timeout=60) as r:
            return r.read()

    job = json.loads(get("jobs/" + job_id))
    assert job["status"] == "done", job["status"]
    key = "/".join(job["output_path"].split("/")[-2:])
    detail = json.loads(get("results/" + key))
    metadata = json.loads(get("files/" + key + "/metadata"))
    reco = metadata["reconstruction"]
    assert detail["reconstruction"] == reco
    assert detail["parametros_usados"] == metadata["parametros_usados"]
    assert set(job["algorithms_completed"]) == set(detail["files"]) == set(metadata["algorithms_requested"])
    assert get("files/" + key + "/metrics").startswith(b"PK")
    echoes = reco["echoes"]
    times = [e["te_ms"] for e in echoes]
    assert times == sorted(times)
    print("TE ms", times, "reader", metadata["rawdata_source"])
    for alg, formats in detail["files"].items():
        count = 0
        worst = 0
        for e in echoes:
            arrays = {}
            for fmt, types in formats.items():
                for kind, names in types.items():
                    if not names:
                        continue
                    assert len(names) == len(times)
                    name, = [f for f in names if f.startswith(e["filename"] + "_")]
                    data = get(f"files/{key}/{alg}/{fmt}/{kind}/{name}")
                    count += 1
                    if fmt == "dcm":
                        ds = pydicom.dcmread(io.BytesIO(data))
                        assert float(ds.EchoTime) == e["te_ms"]
                        assert float(ds.MagneticFieldStrength) == metadata["parametros_usados"]["field_t"]
                        arrays[fmt, kind] = ds.pixel_array
                    elif fmt == "numpy":
                        arrays[fmt, kind] = np.load(io.BytesIO(data))
                    else:
                        assert data.startswith(b"\x89PNG")
            mag = arrays["numpy", "magnitude"]
            assert np.array_equal(mag, arrays["dcm", "magnitude"])
            expected = np.abs(arrays["numpy", "complex"]).astype(float) * reco["magnitude_gain"][alg]
            worst = max(worst, float(np.max(abs(mag - expected))))
            assert worst < 1.02
        assert count == 11 * len(echoes)
        print(alg, count, "files, max error in counts", worst,
              "warm mean seconds", np.mean([e["info"][alg]["seconds"] for e in echoes[1:]]))
    print("PASS HTTP")


if __name__ == "__main__":
    audit(*sys.argv[1:])
