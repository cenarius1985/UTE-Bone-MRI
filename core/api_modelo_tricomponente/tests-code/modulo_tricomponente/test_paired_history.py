import json
import sqlite3
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api.routes import paired_history as api
from app.services.parse_service import _phase_m2
from app.core import config


def test_phase_flag(monkeypatch,tmp_path):
    monkeypatch.setattr(config,"RESULTS_DIR",str(tmp_path))
    path=tmp_path/"date"/"folder"/"metadata.json"
    path.parent.mkdir(parents=True)
    assert _phase_m2("date","folder","m2") is None
    for value in (0,1):
        path.write_text(json.dumps({"parametros_usados":{"joint_phase":value}}))
        assert _phase_m2("date","folder","m2") is bool(value)
        assert _phase_m2("date","folder","cs") is None


def test_paired_filter_and_csv(monkeypatch,tmp_path):
    monkeypatch.setattr(api,"ANALYSIS_DIR",str(tmp_path))
    app=FastAPI()
    app.include_router(api.router)
    client=TestClient(app)
    base="/history/paired-m2"
    assert client.get(base+"/fits").json()["total"]==0
    with sqlite3.connect(tmp_path/"paired_m2.sqlite3") as db:
        db.execute("CREATE TABLE comparisons(study,subject,method,summary,details)")
        for mode,phase in [("CS","NA"),("M2_ON","ON"),("M2_OFF","OFF")]:
            row=dict(algorithm="cs" if mode=="CS" else "m2",method=mode,phase=phase,roi="clock",
                     sector="S2",stable=True,fiable=phase=="OFF")
            db.execute("INSERT INTO comparisons VALUES(?,?,?,?,?)",
                (api.STUDY,"012345",mode,json.dumps([row]),"{}"))
    url=base+"/fits?roi=clock&sector=S2&subject=012345&algorithm=m2"
    assert client.get(url).json()["total"]==2
    assert client.get(url+"&phase=ON&fiable=true").json()["total"]==0
    csv=client.get(url+"&fiable=true&format=csv").text
    assert "M2_OFF" in csv and "M2_ON" not in csv
    assert client.get(base+"/detail?subject=012345&method=M2_OFF").json()["summary"][0]["fiable"]
