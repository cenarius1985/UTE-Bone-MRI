"""POST de verificación aislada sin escribir en las reconstrucciones."""
import os
import json
from pathlib import Path
import numpy as np
from fastapi.testclient import TestClient
from app.main import create_app

root=Path(os.environ["RESULTS_DIR"])
assert root==Path("/tmp/ra")
root.mkdir(exist_ok=False)
series=next(p.parents[1] for p in sorted(Path("/radial/resultados").glob("*/*_TIBIA-*/cs/numpy/complex"))
            if len(list(p.glob("*.npy")))==12 and len(list(p.parents[1].glob("png/magnitude/*.png")))==12)
params=dict(date="2026-12-25",folder="010000_Paciente-001",algorithm="cs",image_type="magnitude")
dest=root/params["date"]/params["folder"]/"cs"
for relative in ("png/magnitude","numpy/complex","numpy/magnitude"):
    if (series/relative).is_dir():
        (dest/relative).parent.mkdir(parents=True,exist_ok=True)
        (dest/relative).symlink_to(series/relative,target_is_directory=True)
with TestClient(create_app()) as client:
    r=client.post("/api/v1/align",json=params)
    assert r.status_code==202,r.text[:120]
    job=client.get(r.json()["poll_url"]).json()
    assert job["status"]=="COMPLETED",job.get("error")
    info=json.loads((dest/"png/magnitude_alineadas/registro.json").read_text())
    assert info["backend"]==os.environ["ALIGN_BACKEND"]
    assert info["complejos"]==len(info["matrices"])==12
    for p in (series/"numpy/complex").glob("*.npy"):
        mag=np.load(dest/"numpy/complex_alineadas"/p.name)
        z=np.load(dest/"numpy/complex_fase_alineadas"/p.name)
        assert np.isfinite(mag).all() and np.isfinite(z).all()
        assert np.iscomplexobj(z) and not np.iscomplexobj(mag)
    cached=client.post("/api/v1/align",json=params)
    assert cached.status_code==202 and "previa" in cached.json()["message"]
    assert client.get(cached.json()["poll_url"]).json()["metrics"]==job["metrics"]
    print("OK POST /align, polling, archivos, reutilización",info["backend"])
