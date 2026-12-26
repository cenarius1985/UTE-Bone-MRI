from types import SimpleNamespace

import numpy as np
import pytest

from app.core.julia_worker import execute
from src.configuracion import Config
from src.funcion_objetivo_otsu import otsu_objective_function
from src.funcion_objetivo_kapur import kapur_objective_function
from src.funcion_objetivo_Tsallis import tsallis_objective_function
from src.segmentacion import segment_roi, OBJECTIVES, run_algorithm_test
from src.utils import generate_single_channel_image, segment_image

REFERENCE = dict(Otsu=otsu_objective_function, Kapur=kapur_objective_function,
                 Tsallis=tsallis_objective_function)


@pytest.mark.parametrize("objective", REFERENCE)
def test_score(objective):
    image = np.array([0, 1, 1, 15, 70, 191, 255, 255], dtype=np.uint8)
    for cuts in ([15.5,31.4,50,200.7],[0,0,12,255],[1.1,1.9]):
        payload = np.r_[OBJECTIVES[objective], len(cuts), cuts, image]
        value = execute("evaluate", payload, 1)[0]
        assert value == pytest.approx(REFERENCE[objective](cuts,image),abs=1e-11)


@pytest.mark.parametrize("algo",Config.ALGORITHMS)
@pytest.mark.parametrize("objective",REFERENCE)
def test_segment_roi(algo,objective):
    original = np.random.default_rng(31).integers(0,65536,(61,47),dtype=np.uint16)
    roi = np.zeros_like(original,dtype=bool)
    roi[8:49,3:28] = True
    cfg = SimpleNamespace(metaheuristic=algo,objective=objective,seed=122,mode="TEST",
                          robust_percentile=1.5,dimension=4,DIM=4,LB=0,UB=255)
    lo,hi,score,cuts,history,base,masks,labels = segment_roi(original,roi,cfg)
    np.testing.assert_allclose([lo,hi],np.percentile(original[roi],[1.5,98.5]))
    np.testing.assert_array_equal(base,(np.clip((original-lo)/(hi-lo),0,1)*255).astype(np.uint8))
    np.testing.assert_array_equal(sum(masks),roi)
    levels=segment_image(base,cuts)
    np.testing.assert_array_equal(labels,generate_single_channel_image(levels)*roi)
    assert len(history)==5 and min(np.diff(history))>=0
    assert history[-1]==score==pytest.approx(REFERENCE[objective](cuts,base[roi]),abs=1e-9)
    assert run_algorithm_test(algo,base[roi],REFERENCE[objective],cfg)==(score,cuts,history)


def test_holes():
    m = np.zeros((11,16))
    m[1:-1,2:-2] = 1
    m[3:7,4:8] = 0
    m[8,12] = 0
    for keep in [0,1]:
        filled, marrow = execute("fill", np.r_[16,11,keep,m.ravel()], 2*m.size).reshape(2,11,16)
        assert marrow.sum() == 16*keep
        assert not np.any(marrow*filled)
        assert filled[8,12] == 1 and not filled[0].any()
        assert (filled+marrow).sum() == 9*12
