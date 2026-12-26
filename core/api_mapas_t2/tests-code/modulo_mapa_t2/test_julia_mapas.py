import numpy as np
import pytest

from app.services.t2_pixel_service import fit_pixels
from app.services.wf_separation_service import (
    _generate_water_fat_series, _FAT_REL_AMPS, _FAT_FREQS_PPM,
)
from saturacion_tr import factor_saturacion
from relajacionTransversalMono import RelajacionTransversalMono as Reference


@pytest.mark.parametrize("model",["mono","mono-fat"])
def test_pixel_order_and_noise(model):
    te = np.array([30.,60,100,200,500,1000,2500,4000,8000,12200,20000,25000])
    f = .14 if model=="mono-fat" else 0.
    y = Reference.modelo_mono_grasa(te, 800., 4000., f, 5.)
    signal = np.tile(y*factor_saturacion(te),(7,11,1))
    mask = np.zeros((7,11),dtype=bool)
    mask[2:6,3:9] = True
    signal[2,3,2]=np.nan
    result = fit_pixels(signal,te,mask,5.,model,downsampling=2)
    expected = mask.copy()
    expected[2,3]=False
    expected[:,4::2]=False
    np.testing.assert_array_equal(result["converged_map"],expected)
    assert result["n_failed"]==1
    assert np.isnan(result["T2_map"][~expected]).all()
    np.testing.assert_allclose(result["T2_map"][expected],4000.,rtol=.001)
    if f:
        np.testing.assert_allclose(result["fat_fraction_map"][expected],f,rtol=.001)


def test_water_fat_complex_orientation():
    te = np.array([.00003,.0005,.0122])
    w = np.arange(21).reshape(3,7)+2j
    f = w.conj()*.45
    df, rate = w.real-7, w.real+55
    water,fat = _generate_water_fat_series(w,f,df,rate,te,.55)
    e = np.exp((2j*np.pi*df-rate)*te[:,None,None])
    freq = _FAT_FREQS_PPM*42.577*.55
    spec = np.exp(2j*np.pi*te[:,None]*freq) @ _FAT_REL_AMPS
    np.testing.assert_allclose(water,e*w,rtol=1e-6)
    np.testing.assert_allclose(fat,e*f*spec[:,None,None],rtol=1e-6)
