"""Ejecutar sólo en contenedor temporal con un .dat de prueba en /input."""
from pathlib import Path
import os
import time
import numpy as np
from fastapi.testclient import TestClient
from app.main import create_app

assert os.environ["EXTRACTED_DIR"]=="/tmp/ra"
assert len(list(Path("/input").glob("*.dat")))==1
with TestClient(create_app()) as client:
    res=client.post("/api/v1/extract",json={"input_path":"/input","job_name":"control"})
    assert res.status_code==202
    for _ in range(900):
        job=client.get("/api/v1/jobs/"+res.json()["job_id"]).json()
        if job["status"] in {"done","error"}:
            break
        time.sleep(.25)
    assert job["status"]=="done" and job["n_extracted"]==1
    folder=Path(job["output_path"])
    result=client.get(f"/api/v1/results/{folder.parent.name}/{folder.name}").json()
    assert result["backend"]==os.environ["RAWDATA_BACKEND"]
    info=result["files"][0]
    data=np.load(folder/info["output_file"],mmap_mode="r")
    assert list(data.shape)==info["shape"] and data.dtype==np.complex64
    assert len(info["channel_ids"])==len(set(info["channel_ids"]))==data.shape[1]
    assert np.isfinite(data).all()
    print("OK HTTP real",data.shape,result["backend"])
