"""Read-only smoke test. Pipe to python - SERVICE DATE PREFIX inside each consumer."""
import os
import json
import sys
from pathlib import Path
from urllib.request import urlopen
import numpy as np

service, day, prefix = sys.argv[1:]
root = Path("/results")/day
folders = sorted(root.glob(prefix+"*"))
assert len(folders)==13, len(folders)
count=0
for path in folders:
    folder=path.name
    meta=json.loads((path/"metadata.json").read_text())
    methods=meta["algorithms_completed"]
    times=np.array([e["te_ms"] for e in meta["reconstruction"]["echoes"]])*1000
    if service=="reconstruction-api":
        import pydicom
        api="http://localhost:8000/api/v1/results/"+day+"/"+folder
        detail=json.load(urlopen(api))
        assert set(detail["files"])==set(methods)
        assert detail["reconstruction"]==meta["reconstruction"]
    else:
        from app.services import patient_service as patients
        from app.core.config import VALID_ALGORITHMS
        assert set(methods)<=VALID_ALGORITHMS
        assert {a.name for a in patients._scan_algorithms(path,day,folder)}==set(methods)
    for m in methods:
        args=day,folder,m,"magnitude"
        if service=="reconstruction-api":
            files=detail["files"][m]
            assert sum(len(names or []) for t in files.values() for names in t.values())==132
            gain=detail["reconstruction"]["magnitude_gain"][m]
            for echo in detail["reconstruction"]["echoes"]:
                base=echo["filename"]+"_"+m
                mag=np.load(path/m/"numpy/magnitude"/(base+"_magnitude.npy"))
                c=np.load(path/m/"numpy/complex"/(base+"_complex.npy"))
                ds=pydicom.dcmread(path/m/"dcm/magnitude"/(base+"_magnitude.dcm"))
                np.testing.assert_array_equal(ds.pixel_array,mag)
                np.testing.assert_allclose(abs(c)*gain,mag,atol=1.02)
                assert float(ds.EchoTime)==echo["te_ms"]
        elif service=="segmentacion-api":
            imgs=patients.list_images(*args)
            assert len(imgs)==12 and all(list(im.pixel_spacing_mm)==[1,1] for im in imgs)
            np.testing.assert_allclose([im.te_us for im in imgs],times)
        else:
            from app.services.alignment_service import check_existing_alignment
            assert check_existing_alignment(*args)[0]
            if service=="mapas-t2-api":
                from app.services.t2_pixel_service import resolver_serie,_load_npy_series
                from app.services.wf_separation_service import _load_signal_stack
                series=resolver_serie(*args,exigir_alineadas=True)
                data,te=_load_npy_series(series)
                z,t,_,_=_load_signal_stack(*args)
                np.testing.assert_allclose(te,times)
                np.testing.assert_allclose(t*1e6,times)
                np.testing.assert_allclose(np.moveaxis(abs(z),0,-1),data,rtol=1e-6)
            else:
                from app.services.extraction_service import resolve_image_folder
                series=resolve_image_folder(*args,usar_alineadas=True)
            assert series.name=="complex_alineadas" and len(list(series.glob("*.npy")))==12
        count+=1
assert count==37
print("PASS",service,count,"series",count*12,"echoes")
