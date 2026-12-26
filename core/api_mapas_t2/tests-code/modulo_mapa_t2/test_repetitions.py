import numpy as np
from app.services.t2_pixel_service import fit_pixels, repeated_maps


def test_repeated_maps(tmp_path):
    te=np.array([30.,100.,200.,500.,800.,1200.,2500.,5000.,8000.,12000.])
    signal=np.tile(1000*np.exp(-te/2500),(4,4,1))
    mask=np.eye(4,dtype=bool)
    fit=fit_pixels(signal,te,mask,2.)
    before=fit["T2_map"].copy()
    args=(tmp_path,fit,signal,te,mask,2.,"mono",1)
    assert repeated_maps(*args,1,42) is None
    a=repeated_maps(*args,10,42)
    assert a==repeated_maps(*args,10,42)
    assert len({r["start_factor"] for r in a["runs"]})==10
    assert np.load(tmp_path/"T2_runs.npz")["t2_us"].shape==(10,4)
    np.testing.assert_equal(before,fit["T2_map"])
    assert np.isnan(np.load(tmp_path/"T2_runs_median.npy")[~mask]).all()
