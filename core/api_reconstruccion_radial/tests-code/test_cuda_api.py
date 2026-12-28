"""Prueba integral aislada. Ejecutar en la imagen con GPU y httpx instalado."""
import io
import json
import os
from pathlib import Path
import tempfile
import time

import numpy as np
import pydicom
from fastapi.testclient import TestClient


def main(root):
    for name in ("DATA_DIR", "RESULTS_DIR", "EXTRACTED_DIR"):
        os.environ[name] = str(root / name)
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from app.main import app
    from src.coordinador import adc_nodes
    client = TestClient(app, base_url="http://testserver/api/v1/")
    folder = root / "DATA_DIR" / "test"
    extracted = root / "EXTRACTED_DIR" / "prepared"
    folder.mkdir(parents=True)
    extracted.mkdir(parents=True)
    (extracted / "metadata.json").write_text(json.dumps(dict(status="done", input_path=str(folder))))
    n, spokes = 128, 80
    a = np.arange(spokes) * np.pi / spokes
    r = np.linspace(-0.5, 0.5, n)[:, None]
    x, y = r * np.cos(a), r * np.sin(a)
    path = folder / "ktraj_data.npz"
    np.savez(path, ktraj_adc_x=x, ktraj_adc_y=y)
    coords = adc_nodes(path, n, spokes)
    np.savez(path, ktraj_adc_x=x.T.ravel(), ktraj_adc_y=y.T.ravel())
    np.testing.assert_array_equal(coords, adc_nodes(path, n, spokes))
    raw = np.exp(-20 * r**2 - 2j * np.pi * (x * 4 + y * 8))
    coils = np.stack([raw, 0.5j * raw], axis=1).astype("complex64")
    for te in (9000, 1000, 5000):
        (folder / f"TE{te}us.dat").touch()
        np.save(extracted / f"TE{te}us_kspace_data_Python.npy", coils * np.exp(-te / 6000))
    catalog = client.get("params/defaults").json()
    assert {c["clave"] for c in catalog["campos"]} == set(catalog["defectos"])
    assert client.put("params/profile", json={"pipe_iterations": 1.5}).status_code == 422
    params = dict(im_size=n, echo_max_amp=8, norm_percentile=95, cs_max_iter=15,
                  walsh_steps=8, pipe_iterations=25, rss_pipe_iterations=12, cs_cg_iterations=16)
    profile = client.put("params/profile", json=params).json()["valores"]
    assert client.get("params/profile").json()["valores"] == profile
    body = dict(input_path="test", job_name="decay", params=profile)
    assert client.post("reconstruct", json=dict(body, algorithms=["fft"])).status_code == 422
    response = client.post("reconstruct", json=body)
    assert response.status_code == 202, response.text
    job = response.json()
    for _ in range(1800):
        job = client.get("jobs/" + job["job_id"]).json()
        if job["status"] in ("done", "error"):
            break
        time.sleep(1)
    assert job["status"] == "done", job
    key = "/".join(Path(job["output_path"]).parts[-2:])
    detail = client.get("results/" + key).json()
    meta = client.get(f"files/{key}/metadata").json()
    assert meta["parametros_usados"] == detail["parametros_usados"] == profile
    info = detail["reconstruction"]
    assert info == meta["reconstruction"]
    assert [e["te_ms"] for e in info["echoes"]] == [1, 5, 9]
    assert set(detail["files"]) == {"cs", "sense", "rss"}
    assert client.get(f"files/{key}/metrics").status_code == 200
    for alg, files in detail["files"].items():
        assert info["echoes"][-1]["png_gain"][alg] > 2
        signals = []
        for kind, typ in (("numpy", "complex"), ("numpy", "magnitude"), ("dcm", "magnitude")):
            series = []
            for filename in sorted(files[kind][typ]):
                response = client.get(f"files/{key}/{alg}/{kind}/{typ}/{filename}")
                assert response.status_code == 200
                data = io.BytesIO(response.content)
                if kind == "dcm":
                    ds = pydicom.dcmread(data)
                    assert float(ds.EchoTime) == [1, 5, 9][len(series)]
                    arr = ds.pixel_array
                else:
                    arr = np.load(data)
                assert arr.shape == (n, n)
                series.append(np.abs(arr).astype(float))
            signals.append(np.stack(series))
        np.testing.assert_array_equal(signals[1], signals[2])
        np.testing.assert_allclose(signals[0] * info["magnitude_gain"][alg], signals[1], atol=1.02)
        for data in signals[:2]:
            roi = data[:, data[0] > 0.1 * data[0].max()].mean(axis=1)
            np.testing.assert_allclose(roi / roi[0], np.exp(-np.arange(3) * 4 / 6), rtol=0.005)
            t2 = -1 / np.polyfit([1, 5, 9], np.log(roi), 1)[0]
            print(alg, "T2*", t2, "ms", info["echoes"][0]["device"])
            assert abs(t2 - 6) < 0.03
    # La plantilla permite ejecutar un solo método, cambiar la tolerancia y quitar el filtro.
    from src.reconstruccion import reconstruct
    images, meta = reconstruct(coils.transpose(1, 2, 0).reshape(2, -1), coords,
                               dict(profile, filter_corners=0, cg_tolerance=1e-4), ["sense"])
    assert list(images) == ["sense"] and np.isfinite(images["sense"]).all()
    assert meta["info"]["sense"]["noise_model"] == "rician"
    accelerated, result = reconstruct(coils.transpose(1, 2, 0).reshape(2, -1), coords,
        dict(profile, engine="mrireco", filter_corners=0, cg_tolerance=1e-4), ["sense"])
    assert "MRIReco.jl" in result["operator"]
    # Comparar en escala de imagen, también para píxeles cercanos al cero.
    diff = accelerated["sense"] - images["sense"]
    assert np.linalg.norm(diff)/np.linalg.norm(images["sense"]) < 1e-5
    assert np.max(abs(diff))/np.max(abs(images["sense"])) < 1e-5
    test_joint(client, body, profile, folder, extracted, coils)
    cart = client.get("params/defaults?tipo=cartesiana").json()
    assert len(cart["campos"]) == 5 and cart["defectos"]["profile_correction"] == 0
    from src.cartesiana.reconstruccion import combinar_sense, ifftnd, _ifftnd_np
    rng = np.random.default_rng(42)
    volume = (rng.normal(size=(32, 2, 48, 3)) + 1j * rng.normal(size=(32, 2, 48, 3))).astype("complex64")
    axes = (0, 2, 3)
    coil = ifftnd(volume, axes)
    np.testing.assert_allclose(coil, _ifftnd_np(volume, axes), atol=1e-5)
    for correction in (False, True):
        mag, cpx = combinar_sense(volume, coil, profile_correction=correction, walsh_steps=5)
        assert mag.shape == (32, 48, 3) and np.isfinite(mag).all()
        np.testing.assert_array_equal(mag, abs(cpx))
    print("PASS CUDA + API + decay")


def write_twix(path, coils, ids):
    """Medición sintética con cabeceras VD y canales intercalados por proyección."""
    import struct
    points, _, spokes = coils.shape
    dma = 192 + len(ids)*(32 + 8*points)
    with path.open("wb") as out:
        # Full RAID table, protocol length, channel DMA headers and ACQEND.
        header = b"Pulseq = 1\n"
        out.write(struct.pack("<II8xQQ", 0, 1, 10240, 4 + len(header) + spokes*dma + 192))
        out.write(bytes(10240 - out.tell()))
        out.write(struct.pack("<I", 4 + len(header)) + header)
        for j in range(spokes):
            out.write(struct.pack("<I44xHH140x", dma, points, len(ids)))
            for channel in ids:
                out.write(struct.pack("<I20xH6x", ((32 + 8*points) << 8) | 2, channel))
                out.write(coils[:, channel, j].astype("<c8").tobytes())
        out.write(struct.pack("<I36xQ144x", 192, 1))


def test_joint(client, body, profile, folder, extracted, coils):
    from app.core.config import JOINT_ALGORITHMS
    for directory, pattern in ((folder, "*.dat"), (extracted, "*.npy")):
        for file in directory.glob(pattern):
            file.unlink()
    tes = [30,60,100,200,500,1000,2500,4000,8000,12200,20000,25000]
    for index, te in enumerate(reversed(tes)):
        write_twix(folder / f"TE{te}us.dat", coils * np.exp(-te / 6000),
                   [0, 1] if index % 2 else [1, 0])
    params = dict(profile, engine="mrireco", subspace_rank=12, joint_phase=0)
    response = client.post("reconstruct", json=dict(body, job_name="joint",
                           params=params, algorithms=JOINT_ALGORITHMS))
    assert response.status_code == 202, response.text
    job = response.json()
    for _ in range(1800):
        job = client.get("jobs/" + job["job_id"]).json()
        if job["status"] in ("done", "error"):
            break
        time.sleep(1)
    assert job["status"] == "done", job
    key = "/".join(Path(job["output_path"]).parts[-2:])
    detail = client.get("results/" + key).json()
    assert set(detail["files"]) == set(JOINT_ALGORITHMS)
    info = detail["reconstruction"]
    assert info == client.get(f"files/{key}/metadata").json()["reconstruction"]
    assert [e["te_ms"] for e in info["echoes"]] == [t/1000 for t in tes]
    stacks = {}
    for alg, files in detail["files"].items():
        series = []
        for echo in info["echoes"]:
            assert "MRIReco" in echo["operator"] and set(echo["info"]) == set(JOINT_ALGORITHMS)
            def fetch(kind, typ):
                name = next(f for f in files[kind][typ] if echo["filename"] in f)
                response = client.get(f"files/{key}/{alg}/{kind}/{typ}/{name}")
                assert response.status_code == 200
                return io.BytesIO(response.content)
            arr = np.load(fetch("numpy","complex"))
            mag = np.load(fetch("numpy","magnitude"))
            ds = pydicom.dcmread(fetch("dcm","magnitude"))
            assert float(ds.EchoTime) == echo["te_ms"]
            np.testing.assert_array_equal(mag, ds.pixel_array)
            np.testing.assert_allclose(abs(arr)*info["magnitude_gain"][alg], mag, atol=1.02)
            series.append(arr)
        row = info["echoes"][0]["info"][alg]
        assert row["reduced_rank"] == (alg in ("m3","m4","w4d"))
        assert row["projection_error"] < (0.3 if row["reduced_rank"] else 1e-6)
        stacks[alg] = np.stack(series)
        curve = np.linalg.norm(stacks[alg], axis=(1,2))
        print(alg, "max decay deviation", max(abs(curve/curve[0]-np.exp(-(np.array(tes)-30)/6000))))
        if alg not in ("m3","m4","w4d"):
            np.testing.assert_allclose(curve/curve[0], np.exp(-(np.array(tes)-30)/6000), atol=0.001)
    for a,b in [("m1","m2"),("w4d","m4"),("uniform","m2"),("weighted","m2"),("fisher","m2")]:
        assert np.linalg.norm(stacks[a]-stacks[b])/np.linalg.norm(stacks[b]) < 0.01


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        main(Path(temp))
