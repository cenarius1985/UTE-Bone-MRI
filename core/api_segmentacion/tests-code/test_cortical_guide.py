"""Synthetic data only. Run inside the segmentation service image."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
from app.services import cortical_guide as g, cortical_figure as f
from app.schemas.thickness import PerpendicularParams

def test_guide():
    y,x=np.indices((128,128))
    radius=np.hypot(x-64,y-64)
    mask=(radius<=41)&(radius>=27)
    img=np.where(mask,22,245).astype(np.float32)
    params=PerpendicularParams(thr=156,statistic='n_smallest',normals='global')
    spacing=(.3125,.3125)
    from app.services.confirmed_slice import same_slice
    a=dict(file_id="example",es_3d=True,eje="z",indice=1,paciente_id=1)
    assert same_slice(a,a)
    for key in a:
        assert not same_slice(a,{**a,key:None})
    for x,y in [(6,64),(122,64),(64,6),(64,122)]:
        line=(g.Center(x=x,y=y),g.Center(x=64,y=64))
        manual=g.suggest(img,mask,params,spacing,line)
        assert manual.detail_index==64-manual.limit_a
        assert np.hypot(manual.seed.x-x,manual.seed.y-y)<21
    for end in [(8,64),(7,100)]:
        try:
            g.suggest(img,mask,params,spacing,(g.Center(x=6,y=64),g.Center(x=end[0],y=end[1])))
        except g.ps.PerpendicularGeometryError:
            continue
        raise AssertionError("missed cortex")
    guide=g.suggest(img,mask,params,spacing)
    res=g.ps.measure_core(img,tuple(guide.roi.model_dump().values()),
        (guide.seed.x,guide.seed.y),guide.limit_a,guide.limit_b,params,spacing,intensities="all")
    assert res.headline.n==10 and 3.5 < res.headline.value_mm < 5
    assert np.array_equal(mask,(radius<=41)&(radius>=27))
    for lang in ('en','es'):
        assert f.render(img,res,params,spacing,lang=lang,fmt='pdf').startswith(b'%PDF')
        assert f.render(img,res,params,spacing,lang=lang,fmt='preview').startswith(b'\x89PNG')
    for invalid in [mask[:10],np.zeros_like(mask)]:
        try:
            g.suggest(img,invalid,params,spacing)
        except g.ps.PerpendicularGeometryError:
            continue
        raise AssertionError("invalid mask")
    print('OK',guide,res.headline)
if __name__=='__main__':
    test_guide()
