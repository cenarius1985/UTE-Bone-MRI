"""Recreate aligned complex data only in a disposable directory."""
import os
import tempfile
from pathlib import Path
with tempfile.TemporaryDirectory() as tmp:
    os.environ["RESULTS_DIR"]=tmp
    from fastapi.testclient import TestClient
    from app.main import create_app
    from benchmark_phase import run
    with TestClient(create_app()) as client:
        for case,code in [(6,"212528"),(8,"222825")]:
            series, = Path("/results").glob("*/"+code+"_TIBIA*/cs")
            params=dict(date="2026-12-25",folder="01000"+str(case)+"_Paciente-001",
                        algorithm="cs",image_type="magnitude")
            dest=Path(tmp)/params["date"]/params["folder"]/"cs"
            for relative in ("png/magnitude","numpy/complex","numpy/magnitude"):
                (dest/relative).parent.mkdir(parents=True,exist_ok=True)
                (dest/relative).symlink_to(series/relative,target_is_directory=True)
            response=client.post("/api/v1/align",json=params)
            assert response.status_code==202,response.text[:120]
            job=client.get(response.json()["poll_url"]).json()
            assert job["status"]=="COMPLETED",job.get("error")
            run(dest, Path("seg")/code,case)
