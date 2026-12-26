import numpy as np
import pytest
from types import SimpleNamespace
from app.schemas.engine import Engine
from app.services.regional import RegionalRequest
from app.services.unified import fit_analysis
from app.api.routes.priors import profile


def test_engine_profile():
    assert "engine" not in profile({})
    assert profile(dict(engine=dict(starts=6)))["engine"]["starts"] == 6
    for options in (dict(draws=1),dict(starts=-1),dict(spectrum="unknown"),dict(pixel_sd_hz=0)):
        with pytest.raises(ValueError):
            Engine(**options)


def test_regional_profiles_and_field():
    req=RegionalRequest(synthetic=True, sigma=2., sim_gradient_hz=18.,
                        engine=Engine(use_fieldmap=True, spectrum="single",draws=3))
    result=req.fit()["unified"]
    assert result["converged"] and len(result["sectors"])==8
    assert result["draws"]==3
    assert len(result["starts"])==4 and result["fat"]["local_sd"]>0
    for s in result["sectors"]:
        assert s["bw"]["us"] < s["pw"]["us"]
        assert s["pw"]["interval"]["sd"]>=s["pw"]["local_sd"]
        assert s["pw"]["map_sd"]>0
        for sides in s["profiles"].values():
            assert len(sides)==2
            assert all(point["delta"]>=-.01 for side in sides for point in side)


def test_analysis_complex_roi(tmp_path):
    folder=tmp_path/"complex"
    folder.mkdir()
    roi=np.array([[True,True],[False,False]])
    ext=SimpleNamespace(analysis_masks=(roi,~roi),imagenes_info=[])
    req=SimpleNamespace(engine=Engine(spectrum="single"),tipo_tejido="cortical",
        modo_bandas_t2="libre",delta_f_hz=82.,t2_libre_suelo_us=0.,t2_libre_techo_us=200000.)
    for i,t in enumerate([30,60,100,200,500,600,800,1000,2500,4000,8000,10000,12200,16000,20000,25000]):
        fat=np.exp(-t/60000-2j*np.pi*82*t/1e6)
        z=np.where(roi,100*np.exp(-t/400)+60*np.exp(-t/6000)+40*fat,
                   40*np.exp(-t/20000)+240*fat)
        name=f"echo{i}.npy"
        np.save(folder/name,z*np.exp(2j*np.pi*7*t/1e6)+.1*np.sin(i))
        ext.imagenes_info.append(dict(te=t,nombre=name))
    out=fit_analysis(req,folder,ext)
    assert len(out["sectors"])==1
    s=out["sectors"][0]
    assert s["bw"]["us"]==pytest.approx(400,rel=.06)
    assert s["pw"]["us"]==pytest.approx(6000,rel=.06)
    assert s["hz"]==pytest.approx(7,abs=.1)
    req.engine.repeats=3
    repeat=fit_analysis(req,folder,ext)["sectors"][0]
    assert repeat["pw"] == s["pw"]
    assert [v["seed"] for v in repeat["samples"]]==[42,43,44]
    assert all("reliable" in v and "sd" in v for v in repeat["samples"])
    assert len(repeat["runs"]["pw"]["values"])==3
    req.engine.use_fieldmap=True
    with pytest.raises(ValueError,match="B₀"):
        fit_analysis(req,folder,ext)
    req.engine.use_fieldmap=False
    np.save(folder/name,z.real)
    with pytest.raises(ValueError,match="Fase"):
        fit_analysis(req,folder,ext)

def test_frequency_controls():
    for invalid in [dict(frequency_sd_hz=-1),dict(frequency_step_hz=0),dict(frequency_limit_pct=0)]:
        with pytest.raises(ValueError):
            Engine(**invalid)
    def simulate(sd):
        return RegionalRequest(synthetic=True, sigma=2., sim_six=True,
            engine=Engine(frequency_sd_hz=sd,frequency_limit_pct=.00001)).fit()["unified"]
    fixed, free = simulate(0.), simulate(4.)
    assert fixed["frequency_sd_fitted_hz"] is None
    assert 0 < free["frequency_sd_fitted_hz"] <= 4.00001
    assert len(free["sectors"]) == 8
    for a,b in zip(fixed["sectors"],free["sectors"]):
        assert b["pw"]["us"] == pytest.approx(a["pw"]["us"])
        assert b["pw"]["local_sd"] >= a["pw"]["local_sd"]-1.e-9
        assert [p["shift"] for p in b["sensitivity"]] == [-8.,8.]
        assert not b["frequency_ok"] and not b["stable"]


def test_complex_reliability_independent_and_echo_influence(tmp_path,monkeypatch):
    import sqlite3,json
    from app.api.routes import paired_history as history
    with pytest.raises(ValueError):
        Engine(echo_limit_pct=0)
    def run(limit):
        q=RegionalRequest(synthetic=True,sim_six=True,sigma=2.,seed=100,
                          engine=Engine(echo_limit_pct=limit))
        return q.fit()["unified"]["sectors"]
    normal,tight=run(20.),run(.000001)
    assert any(s["reliability"]["reliable"] for s in normal)
    for s,t in zip(normal,tight):
        r=s["reliability"]
        assert r["reliable"]==(s["stable"] and r["echo_ok"])== (not r["reasons"])
        assert not t["reliability"]["reliable"]
        assert s["pw"]["us"]==pytest.approx(t["pw"]["us"])
        assert r["successful"]==len(r["changes_pct"])==len(r["omitted_te_us"])==16
        assert max(map(abs,r["changes_pct"]))==pytest.approx(r["maximum_pct"])
    check=next(s["reliability"] for s in normal if s["reliability"]["reliable"])
    monkeypatch.setattr(history,"ANALYSIS_DIR",str(tmp_path))
    entry=dict(subject="01",method="CS",roi="circle",sector="",roi_hash="mask",fiable=False)
    with sqlite3.connect(tmp_path/"paired_m2.sqlite3") as db:
        db.execute("CREATE TABLE comparisons(study,subject,method,summary,details)")
        db.execute("INSERT INTO comparisons VALUES(?,?,?,?,?)",(history.STUDY,"01","CS",json.dumps([entry]),"{}"))
        db.execute("CREATE TABLE complex_checks(study,subject,method,roi,sector,roi_hash,version,payload)")
        db.execute("INSERT INTO complex_checks VALUES(?,?,?,?,?,?,?,?)",
            (history.STUDY,"01","CS","circle","","mask","complex-v1",json.dumps(check)))
    assert history.paired_fits(complex_reliable=True,fiable=False)["total"]==1
    assert history.paired_fits(complex_reliable=False)["total"]==0


def test_component_profiles_and_legacy_history():
    from app.schemas.history import complex_verdict
    result=RegionalRequest(synthetic=True,seed=100,sigma=2.,sim_six=True,
                           engine=Engine(tesla=.55,repeats=2)).fit()["unified"]
    assert len(result["fat_profile"])==2
    for s in result["sectors"]:
        assert s["reliability"]["version"]=="complex-v1"
        assert set(s["components"])=={"bw","pw","fat"}
        for key,diagnosis in s["components"].items():
            assert diagnosis["reliable"]== (not diagnosis["reasons"])
            assert len(diagnosis["changes_pct"])==16
            assert len(diagnosis["frequency_pct"])==2
            assert s["samples"][0]["reliable_"+key]==diagnosis["reliable"]
        assert s["components"]["pw"]["changes_pct"]==s["reliability"]["changes_pct"]
        assert s["components"]["pw"]["frequency_ok"]==s["frequency_ok"]
    old={"unified":{"sectors":[{"reliability":{"reliable":False}}]}}
    assert complex_verdict(old) is False and complex_verdict(old,"pw") is None
    old["unified"]["sectors"][0]["components"]={"pw":{"reliable":True}}
    assert complex_verdict(old,"pw") and not complex_verdict(old)
    no_profile=RegionalRequest(synthetic=True,selected=[2],sigma=2.,sim_six=True,
                               engine=Engine(profile_steps=0)).fit()["unified"]["sectors"][0]
    assert all(not c["reliable"] and not c["profile_ok"] for c in no_profile["components"].values())

def test_spectra_paired_prediction():
    def fit(primary, compare=True, generated=True):
        req=RegionalRequest(synthetic=True,sim_six=generated,seed=101,selected=[0],
            engine=Engine(spectrum=primary,compare_spectra=compare,tesla=.55),sigma=2)
        return req.fit()["unified"]
    paired=fit("six")
    reverse=fit("single")
    plain=fit("six",False)
    assert plain["validation"] is None and "contrast" not in plain
    assert paired["sectors"]==plain["sectors"]
    for full,other in ((paired,reverse),(reverse,paired)):
        assert full["validation"]==other["contrast"]["validation"]
        check=full["validation"]
        assert check["valid"]==check["total"]==16
        assert check["balanced"]==pytest.approx(np.sqrt(np.mean(check["errors"])))
        for k in ("bw","pw"):
            assert full["sectors"][0][k]==other["contrast"]["sectors"][0][k]
    assert paired["validation"]["balanced"] < reverse["validation"]["balanced"]
    single=fit("single",generated=False)
    assert single["validation"]["balanced"] < single["contrast"]["validation"]["balanced"]



def test_personal_spectrum():
    w=[.13,.60,.16,.01,.04,.06]
    def fit(selected):
        return RegionalRequest(synthetic=True,sim_six=True,selected=selected,sigma=2,
            sim_weights=w,engine=Engine(spectrum="marrow",compare_spectra=True)).fit()["unified"]
    a,b=fit([0]),fit([3,4])
    assert a["contrast"]["model"]=="six"
    assert a["validation"]["valid"]==16
    cal=a["calibration"]
    assert cal["ok"] and cal["weights"]==b["calibration"]["weights"]
    assert sum(cal["weights"])==pytest.approx(1.)
    assert max(abs(np.array(cal["weights"])-w))<.025
    for k in ["bw","pw"]:
        t=a["sectors"][0][k]
        assert t["interval"]["sd"] >= t["fixed_weights_sd"]-1e-10
    with pytest.raises(ValueError):
        Engine(weight_log_sd=0)
    with pytest.raises(ValueError):
        RegionalRequest(synthetic=True,sim_six=True,sigma=2,sim_weights=[1.]*6,engine=Engine())


def test_fat_can_decay_faster_than_marrow_water():
    from t2_julia import evaluate
    t=np.array([30,60,100,200,500,1000,2500,4000,8000,12200,20000,25000],float)
    y=(.3*np.exp(-t/55000)+.7*np.exp(-t/16000-2j*np.pi*82*t/1e6))*np.exp(.45j+2j*np.pi*9*t/1e6)
    def label(a,u,b,v):
        return evaluate("marrow_label",te=t,re=y.real,im=y.imag,phase_sign=-1,
            engine=Engine(spectrum="single").model_dump(),hz=82,b0_span_hz=120,
            aw=a,tw=u,af=b,tf=v)
    direct=label(.3,55000,.7,16000)
    reverse=label(.7,16000,.3,55000)
    assert direct["identified"] and not direct["swap"]
    assert reverse["identified"] and reverse["swap"]
    assert not label(.5,16000,.5,16000)["identified"]


def test_profile_weights_and_hmrgc_reference():
    def run(refit):
        return RegionalRequest(synthetic=True,sim_six=True,sigma=2.,seed=101,
            selected=[1],sim_gradient_hz=14.,sim_weights=[.13,.60,.16,.01,.04,.06],
            engine=Engine(spectrum="marrow",refit_weights=refit,use_fieldmap=True)).fit()["unified"]
    fixed,variable=run(False),run(True)
    assert fixed["profile_reference"] is None
    ref=variable["profile_reference"]
    assert ref["converged"] and sum(ref["weights"])==pytest.approx(1.)
    # The tapered medullary mask has a median x of -4, not the origin.
    assert variable["calibration"]["reference_hz"]==pytest.approx(12.-14*4/22)
    assert variable["calibration"]["anchor_sd"]==8
    s=variable["sectors"][0]
    assert s["conditional_profiles"]==fixed["sectors"][0]["profiles"]
    assert s["bw"]==fixed["sectors"][0]["bw"]
    assert s["pw"]==fixed["sectors"][0]["pw"]
    for profile in [s["profiles"]["bw"],s["profiles"]["pw"],variable["fat_profile"]]:
        points=[p for side in profile for p in side]
        assert all(sum(p["weights"])==pytest.approx(1.) and min(p["weights"])>0 for p in points)
        assert any(np.linalg.norm(np.subtract(p["weights"],ref["weights"]))>1e-8 for p in points)
    with pytest.raises(ValueError):
        Engine(map_anchor_sd_hz=-1)


def test_roi_field_cache_by_batch_signal_and_space(tmp_path,monkeypatch):
    import httpx
    from app.services import unified
    from app.core import config
    monkeypatch.setattr(config,"ANALYSIS_DIR",str(tmp_path))
    monkeypatch.setattr(unified,"sources",lambda:[])
    calls=[]
    def post(url,json,timeout):
        calls.append(json)
        return SimpleNamespace(raise_for_status=lambda:None,json=lambda:dict(hz=[1.,2.,3.]))
    monkeypatch.setattr(httpx,"post",post)
    engine=Engine(use_fieldmap=True)
    a,b,m=np.eye(4,dtype=bool)[:3].reshape(3,2,2)
    ext=SimpleNamespace(analysis_masks=(a,m),field_support=a|b)
    z=np.ones((8,2,2),complex)
    folder=tmp_path/"complex_alineadas"
    echoes=[(k,tmp_path/f"{k}.npy") for k in range(1,9)]
    def resolve():
        return unified.resolve_field(folder,echoes,ext,engine,z)
    tag,df=resolve()
    assert calls[0]["indices"]==[0,1,2] and np.isnan(df[1,1])
    ext.analysis_masks=(b,m)
    assert resolve()[0]==tag and len(calls)==1
    z[0,0,0]=1j
    assert resolve()[0]!=tag and len(calls)==2
    engine.tesla=1.5
    resolve()
    assert len(calls)==3
    with pytest.raises(ValueError,match="alineados"):
        unified.resolve_field(tmp_path/"complex",echoes,ext,engine,z)
