import threading
import time
import numpy as np
import pytest
from app.services import series_field as sf


def test_prepare_waits_for_alignment_and_coalesces(monkeypatch,tmp_path):
    calls=[]
    ready=threading.Event()
    for i in range(8):
        np.save(tmp_path/f"scan_TE{i+1}_kspace.npy",np.ones((8,8),complex))
    def align(*args):
        calls.append("alignment")
        assert ready.wait(timeout=5)
    def field(pairs,tesla,stack,on_compute):
        calls.append("field")
        assert len(pairs)==8 and tesla==.55
        on_compute()
        return "hmrGC",stack[0].real
    monkeypatch.setattr(sf.align,"ensure_alignment",align)
    monkeypatch.setattr(sf.align,"get_aligned_complex_folder",lambda *args:tmp_path)
    monkeypatch.setattr(sf,"series_map",field)
    args=("2026-12-25","test","m2")
    first=sf.prepare(*args)
    try:
        assert sf.prepare(*args)["job_id"]==first["job_id"]
    finally:
        ready.set()
    for _ in range(100):
        job=sf.status(first["job_id"])
        if job["status"]=="READY":
            break
        time.sleep(.02)
    assert job["status"]=="READY" and not job["reused"]
    assert calls==["alignment","field"]


def test_series_validates_cache_and_regenerates(tmp_path,monkeypatch):
    import httpx
    from types import SimpleNamespace
    from app.core import config
    monkeypatch.setattr(config,"ANALYSIS_DIR",str(tmp_path))
    calls=[]
    def fake(url,json,timeout):
        calls.append(url)
        return SimpleNamespace(raise_for_status=lambda:None,json=lambda:dict(hz=[2.]*len(json["indices"])))
    monkeypatch.setattr(httpx,"post",fake)
    z=np.zeros((8,32,32),complex)
    z[:,6:26,6:26]=1+1j
    pairs=[(i+1,tmp_path/f"echo{i}.npy") for i in range(8)]
    tag,df=sf.series_map(pairs,.55,z)
    assert sf.series_map(pairs,.55,z)[0]==tag and len(calls)==1
    file=next((tmp_path/"b0_series").glob("*.npy"))
    file.unlink()
    assert sf.series_map(pairs,.55,z)[0]==tag and len(calls)==2
    np.save(file,np.zeros(np.isfinite(df).sum()))
    assert sf.series_map(pairs,.55,z)[1][10,10]==2 and len(calls)==3
    z[2,10,10]*=1j
    assert sf.series_map(pairs,.55,z)[0]!=tag and len(calls)==4
    assert sf.series_map(pairs,1.5,z)[0]!=tag and len(calls)==5
    with pytest.raises(ValueError):
        sf.echoes_for(tmp_path)


def test_field_preparation_routes(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    url = "/api/v1/b0/prepare"
    monkeypatch.setattr(sf, "prepare", lambda **kw: {"job_id": "test", **kw})
    monkeypatch.setattr(sf, "status", lambda job_id: {"job_id": job_id} if job_id == "test" else None)
    payload = {"date": "20260101", "folder": "synthetic", "algorithm": "m2"}
    response = client.post(url, json=payload)
    assert response.status_code == 202
    assert response.json() == {"job_id": "test", "tesla": 0.55, **payload}
    assert client.get(url + "/test").json() == {"job_id": "test"}
    assert client.get(url + "/unknown").status_code == 404
    assert client.post(url, json={**payload, "tesla": 0}).status_code == 422
