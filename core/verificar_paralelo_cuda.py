"""Dentro de cada imagen con JULIA_WORKERS=2, sin escrituras de estudios."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import sys
import numpy as np
from app.core.julia_worker import execute, close


def request(i):
    if sys.argv[1]=="mapas":
        te=np.array([30.,60,100,200,500,1000,2500,4000,8000,12200,20000,25000])
        signal=1000*np.exp(-te/(2000+100*i))
        return execute("mono",np.r_[12.,1.,te,np.tile(signal,96)],5*96)
    signal=np.random.default_rng(i).normal(size=65536)
    return execute("GWO",np.r_[1,30,50,2,42,1,np.stack([signal,signal>-.9],axis=1).ravel()],55+3*len(signal))


if __name__=="__main__":
    barrier=Barrier(2)
    def task(i):
        barrier.wait(timeout=180)
        return request(i)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            pending=list(pool.map(task,range(6)))
        for i,result in enumerate(pending):
            assert np.isfinite(result[0])
            np.testing.assert_equal(result,request(i))
        assert not np.array_equal(pending[0],pending[1],equal_nan=True)
        print(sys.argv[1],"OK, seis solicitudes reproducibles")
    finally:
        close()
