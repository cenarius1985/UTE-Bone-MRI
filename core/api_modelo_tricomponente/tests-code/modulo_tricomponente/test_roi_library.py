import pytest
from fastapi.testclient import TestClient
from fastapi import FastAPI
from app.api.routes import roi_library as lib
from app.services.regional import RegionalRequest


def test_saved_roi_scopes(tmp_path,monkeypatch):
    monkeypatch.setattr(lib,"ANALYSIS_DIR",tmp_path)
    api=FastAPI()
    api.include_router(lib.router)
    client=TestClient(api)
    space=dict(date="2026-01-01",folder="subject",width=32,height=32,aligned=True)
    entry=dict(space=space,label="Anterior",roi=dict(nombre="TEJIDO",tipo="circulo",cx=9,cy=9,r=3))
    rows=[entry,dict(entry,algorithm="cs")]
    def post(key,data):
        return client.post("/roi-library/"+key,json=data)
    ids=post("save",rows).json()
    assert ids==post("save",rows).json()
    assert len(post("list?algorithm=cs",space).json())==2
    assert len(post("list?algorithm=m2",space).json())==1
    for change in [dict(width=33),dict(tissue="medula"),dict(aligned=False),dict(folder="other")]:
        assert post("list?algorithm=cs",dict(space,**change)).json()==[]
    edited=dict(entry,algorithm="cs",label="Actualizada",roi=dict(entry["roi"],cx=10))
    assert post(f"{ids[1]}/update?revision=1",edited).json()==ids[1:]
    assert post(f"{ids[1]}/update?revision=1",edited).status_code==409
    current=post("list?algorithm=cs",space).json()[1]
    assert current["id"]==ids[1] and current["roi"]["cx"]==10 and current["revision"]==2
    assert post(f"{ids[1]}/delete?algorithm=m2",space).status_code==404
    assert post(f"{ids[1]}/delete?algorithm=cs",space).status_code==200
    assert post("save",rows).json()[1]>ids[1]
    assert post("save",[dict(entry,roi=dict(entry["roi"],r=99))]).status_code==422
    patient=dict(space,folder="101010_Paciente-123")
    post("save",[dict(entry,space=patient),dict(entry,space=patient,algorithm="cs")])
    other=dict(patient,folder="131313_Paciente-123",date="2026-01-02")
    assert len(post("list?algorithm=m2",other).json())==1
    assert post("list?algorithm=m2",dict(other,folder="131313_Paciente-124")).json()==[]


def test_sector_selection_runs():
    for ids in [[-1],[1,1],[8],[]]:
        with pytest.raises(ValueError):
            RegionalRequest(synthetic=True,sigma=2,engine={},selected=ids)
    req=RegionalRequest(synthetic=True,sigma=2,sim_six=True,selected=[7,0,4],
                        engine=dict(repeats=10,starts=2,profile_steps=0))
    output=req.fit()["unified"]
    assert output==req.fit()["unified"]
    assert [s["name"] for s in output["sectors"]]==["S0","S4","S7"]
    assert len(output["trial_losses"])==10
    assert all(len(s["runs"]["pw"]["values"])==10 for s in output["sectors"])


def test_union_of_reference_pixels(tmp_path):
    from app.schemas.roi import ROICircle
    from extraerRoi import ExtractorROI,ConfiguracionROI
    import numpy as np
    cfg=ConfiguracionROI(posicion_tejido=(50,50),radio_tejido=3,posicion_medula=(30,30),
                         radio_medula=3,posicion_ruido=(6,6),radio_ruido=3)
    ex=ExtractorROI(str(tmp_path),cfg)
    ex.reference_rois=[ROICircle(nombre=name,cx=x+dx,cy=x,r=3)
                       for name,x in [("MEDULA",30),("RUIDO",6)] for dx in [0,3]]
    image=np.arange(64*64,dtype=float).reshape(64,64)**2
    result=ex.procesar_imagen(dict(imagen=image,nombre="eco",te=30))
    for x,key in [(30,"Promedio Medula"),(6,"Promedio Ruido")]:
        mask=ex.crear_mascara_circular(image.shape,(x,x),3)|ex.crear_mascara_circular(image.shape,(x+3,x),3)
        assert result[key]==pytest.approx(image[mask].mean())


@pytest.mark.parametrize("purpose,points,inner",[
    ("ANILLO",[[2,2],[28,2],[28,28],[2,28]],[[5,5],[12,5],[12,12]]),
    ("BUSQUEDA",[[1,2],[28,2],[20,19]],[]),
    ("RECTANGULO",[[3,4],[12,15]],[]),
    ("CRUZ",[[6.5,8]],[]),
    ("TRAMO",[[8,14],[27,29]],[]),
])
def test_geometry_roundtrip(tmp_path, monkeypatch, purpose, points, inner):
    monkeypatch.setattr(lib, "ANALYSIS_DIR", tmp_path)
    api = FastAPI()
    api.include_router(lib.router)
    client = TestClient(api)
    space = dict(date="dicom", folder="file-1/axial/3", width=32, height=32, aligned=False, purpose=purpose)
    roi = dict(tipo="geometria", nombre=purpose, points=points, inner=inner, angle=14)
    entry = dict(space=space, label="QA", roi=roi)
    [number] = client.post("/roi-library/save", json=[entry]).json()
    def read(**kw):
        return client.post("/roi-library/list?algorithm=dicom", json=dict(space, **kw)).json()
    assert read()[0]["roi"] == roi
    assert not read(folder="file-1/axial/4")
    assert not read(purpose="manual")
    assert not read(aligned=True)
    for invalid in [dict(roi, points=[[33,1]]), dict(roi, points=[])]:
        assert client.post("/roi-library/save", json=[dict(entry, roi=invalid)]).status_code == 422
    assert client.post(f"/roi-library/{number}/update?revision=1", json=dict(entry,label="Otra")).is_success
    assert read()[0]["revision"] == 2
    assert client.post(f"/roi-library/{number}/delete?revision=2&algorithm=", json=space).is_success
    assert not read()
