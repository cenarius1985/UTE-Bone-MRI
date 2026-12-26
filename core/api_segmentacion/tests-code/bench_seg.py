"""Prueba aislada sobre la magnitud de una reconstrucción M2 con Parse desconectado."""
from pathlib import Path
import json
import sys
import numpy as np
from fastapi.testclient import TestClient
from app.main import create_app
from app.core.config import SEGMENTACION_DIR, RESULTS_DIR, PARSE_APP_ID

if PARSE_APP_ID or not Path(SEGMENTACION_DIR).resolve().is_relative_to(Path("/tmp")):
    raise RuntimeError("Usar un contenedor aislado sin Parse y SEGMENTACION_DIR=/tmp/results")
date, folder = sys.argv[1:]
base = Path(RESULTS_DIR)/date/folder/"m2/png/magnitude"
image=sorted(base.glob("*.png"))[0]
with TestClient(create_app()) as client:
    for algo in ("GWO","TSO","HBA","BES","HHO","CSA","WOA","SCSO"):
        params=dict(date=date,folder=folder,algorithm="m2",
                    image_type="magnitude",filename=image.name,metaheuristic=algo,
                    objective="Otsu",dimension=2,mode="PROD",pop_size=30,epochs=50)
        res=client.post("/api/v1/segmentation/run",json=params)
        assert res.status_code==202,res.text[:180]
        seg=res.json()["seg_id"]
        r=client.get("/api/v1/segmentation/"+seg).json()
        assert r["status"]=="COMPLETED",r.get("error")
        job=next(Path(SEGMENTACION_DIR).rglob(seg))
        meta=json.loads((job/"metadata.json").read_text())
        masks=[np.load(job/"levels"/f"level_{k:02d}.npy") for k in range(3)]
        np.testing.assert_array_equal(sum(masks),np.load(job/"roi_mask.npy"))
        assert all((job/f).is_file() for f in ["thresholds.npy","convergence.npy","labels.npy","metrics.json","levels_preview.png"])
        print(algo,meta["stats"]["best_fitness"],meta["elapsed_s"],[int(m.sum()) for m in masks],flush=True)
        if algo=="GWO":
            r=client.post("/api/v1/mask/select",json=dict(seg_id=seg,level_index=1))
            assert r.status_code==200,r.text[:140]
            mask=r.json()["mask_id"]
            r=client.post(f"/api/v1/mask/{mask}/fill",json=dict(close_kernel=3,keep_marrow=True))
            assert r.status_code==200,r.text[:140]
            assert (next(Path(SEGMENTACION_DIR).rglob(mask))/"mask_filled.npy").is_file()
