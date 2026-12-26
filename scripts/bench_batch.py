from app.main import app
from app.core.config import API_PREFIX
from fastapi.testclient import TestClient
client=TestClient(app)
def evaluate(op,**kw):
 r=client.post(API_PREFIX+"/test/tri-lote",json=kw)
 assert r.status_code==200, (r.status_code,r.text[:250])
 return r.json()
import time, numpy as np
p=dict(te=[30,60,100,200,500,1000,2500,4000,8000,12200,20000,25000],hz=82.,truth=[.4,400.,.65,6000.,1.,50000.],bounds=[[0.,1.],[20.,1500.],[0.,1.],[1500.,30000.],[.1,3.],[30000.,100000.]],samples=8,seed=42,candidates=4096,starts=3,sigma=.01,channels=3,mle=False,observed=[],mode="monte_carlo")
for mode in ["monte_carlo","bootstrap","monte_carlo","roi"]:
 p.update(mode=mode,residual=[.01,-.01]*6)
 if mode=="roi":
  p.update(observed=[[1.,.97,.93,.87,.79,.7,.6,.51,.4,.34,.26,.19],[1.,.94,.93,.85,.78,.7,.61,.52,.44,.32,.2,.14]],mle=True)
 for b in ["cpu","cuda"]:
  start=time.perf_counter()
  o=evaluate("batch_tri",backend=b,**p)
  print(mode,b,time.perf_counter()-start,o["converged"],flush=True)
  x=np.array([f["params"] for f in o["fits"]])
  if b=="cpu": ref=x
  else:
   print("delta",np.max(abs(x-ref)),flush=True)
   np.testing.assert_allclose(x,ref,atol=1.e-6,rtol=1.e-5)
