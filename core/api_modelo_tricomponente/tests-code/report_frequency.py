from pathlib import Path
import json,sys
import pandas as pd,numpy as np
def read(f):
 for line in open(Path(sys.argv[1])/(f+".jsonl")):
  d=json.loads(line);r=d.pop("result");s=r["sectors"][0];pw=s["pw"];i=pw["interval"];e=r["engine"]
  pc=all(side and all(pt["ok"] and pt["delta"]>=-.001 for pt in side) and side[-1]["delta"]>=3.84146 for side in s["profiles"]["pw"])
  def ms(a):return a/1000 if a is not None else None
  yield dict(**d,n=len(d["te"]),last=max(d["te"]),hz=r["hz"],starts=e["starts"],spectrum=e["spectrum"],pw=ms(pw["us"]),bw=ms(s["bw"]["us"]),fat=ms(r["fat"]["us"]),sd=i["sd"],low=ms(i["lower"]),high=ms(i["upper"]),closed=i["closed"],profile=pc,stable=s["stable"],ok=r["converged"],cfield=s["hz"],mfield=r["marrow_hz"],loss=r["trial_losses"][0],**r.get("diag",{}))
df=pd.DataFrame(read("freq"))
assert len(df)==384 and df.groupby(["case","repeat","full"]).digest.nunique().max()==1
main=df.query("repeat==0 and case!='M2'").copy()
idx=['case','full']
def pair(a,hz,starts=4):
 return a.query("hz==@hz and starts==@starts and spectrum=='single'").set_index(idx).sort_index()
x,y=pair(main,82),pair(main,90)
dd=pd.DataFrame(read("diag"))
keys=["case","repeat","full","hz"]
check=df.query("starts==24").merge(dd,on=keys,validate="one_to_one")
assert len(check)==96 and (check.digest_x==check.digest_y).all() and np.allclose(check.pw_x,check.pw_y)
z=dd.query("repeat==0 and hz==90").copy()
assert np.allclose(z.fixed_us/1000,dd.query("repeat==0 and hz==82").pw)

export=Path(__file__).resolve().parents[3]/'docs/qa'
df.merge(dd[keys+["amplitudes","fixed_us","fixed_delta","fixed_ok","fixed_amplitudes","starts"]],on=keys+['starts'],how='left',validate='many_to_one').to_csv(export/'frecuencia-t2.csv',index=False)
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import FixedLocator,ScalarFormatter
fig,axes=plt.subplots(1,2,figsize=(12,9.6))
fig.subplots_adjust(top=.855,bottom=.14,wspace=.31,left=.105,right=.965)
fig.text(.035,.953,'Sensibilidad del T2* del agua de poro',fontsize=21,fontweight='bold',color='#182b41')
fig.text(.035,.913,'Comparación por sujeto con los mismos ecos y píxeles en ambos ajustes',fontsize=12,color='#36566a')
colors=['#006B74','#B64221']
for full,ax in enumerate(axes):
 sub=df.query('repeat==0 and spectrum=="single" and starts==4 and hz in [82,90] and full==@full')
 names=sorted(set(sub.case)-{'M2'})+['M2']
 ax.set_xscale("log")
 ax.set_xlim(.85,250)
 ax.set_ylim(len(names)-.5,-.5)
 ax.set_yticks(range(len(names)),[s if s!='M2' else 'M2 · 073259' for s in names],fontsize=9)
 ax.set_xticks([1,2,5,10,20,40,80,120,200])
 ax.xaxis.set_major_formatter(ScalarFormatter())
 ax.minorticks_off()
 ax.tick_params(axis='both',length=0,pad=6)
 ax.grid(axis='x',color='#e0e8ed')
 ax.set_axisbelow(True)
 for edge in ax.spines.values():edge.set_visible(False)
 ax.set_title(['ROI circular','Máscara completa'][full],loc='left',fontsize=15,fontweight='bold',pad=10)
 ax.set_xlabel('T2* (ms) · escala logarítmica',labelpad=9)
 for j,name in enumerate(names):
  a=sub.loc[sub.case==name].sort_values('hz')
  if j%2==0:ax.axhspan(j-.5,j+.5,color='#f2f6fa',zorder=-2)
  if name=='M2':ax.axhline(j-.5,color='#90a1b0',lw=1)
  ax.plot(a.pw,[j-.14,j+.14],color='#97aab5',lw=1.3)
  for k,r in enumerate(a.itertuples()):
   ax.scatter(r.pw,j-.14+k*.28,s=35,edgecolor=colors[k],facecolor=colors[k] if r.closed else 'white',lw=1.6,zorder=4)
fig.legend(handles=[Line2D([],[],marker='o',color=c,ls='',label=l) for c,l in zip(colors,['82 Hz','90 Hz'])]+[Line2D([],[],marker='o',mfc='white',color='#465666',ls='',label='Intervalo local abierto')],ncol=3,loc='lower center',bbox_to_anchor=(.5,.046),frameon=False)
fig.text(.5,.022,'200 ms es el techo del ajuste. Los círculos llenos tampoco garantizan un perfil de verosimilitud cerrado.',ha='center',fontsize=10,color='#36566a')
fig.savefig(export/'frecuencia-t2.png',dpi=160)

print(df.pw.min(),df.pw.max())
exchange=pd.read_json(Path(sys.argv[1])/'exchange.jsonl',lines=True)
assert len(exchange)==16 and exchange.ok.all()
for v in [False,True]:
 a=x.xs(v,level=1);b=y.xs(v,level=1)
 print(v,(a.pw/b.pw).idxmin(),a.pw.min(),b.pw.min(),(abs(b.pw/a.pw-1)*100).median(),(b.loss-a.loss).median())
 print('largest', (b.pw-a.pw).abs().nlargest(5))
print(df.query("case in ['141826','152615'] and spectrum=='single' and starts==4 and not full and hz in [82,90]")[["case","hz","low","high","profile","stable"]])
exchange.to_csv(export/'frecuencia-fase.csv',index=False)
