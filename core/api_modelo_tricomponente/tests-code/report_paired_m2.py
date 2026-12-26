"""Paired cohort statistics and integrity checks. Run at repository root after the three workers."""
from pathlib import Path
import sqlite3,json
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt

dest=Path("docs/qa")
root=Path("resultados/reconstruccion_radial/resultados")
with sqlite3.connect("file:resultados/tricomponent_analysis/paired_m2.sqlite3?mode=ro",uri=True) as db:
    assert db.execute("PRAGMA integrity_check").fetchone()==("ok",)
    rows=[item for s, in db.execute("SELECT summary FROM comparisons WHERE study='paired_m2_v1'") for item in json.loads(s)]
data=pd.DataFrame(rows).sort_values(["subject","roi","sector","method"])
methods=["CS","M2_OFF","M2_ON"]
keys=["subject","roi","sector"]
assert len(data)==660 and data.subject.nunique()==22
assert data.fiable.notna().all() and not (data.fiable & ~data.stable).any()
assert not data.duplicated(keys+["method"]).any()
assert (data.groupby(keys).method.nunique()==3).all()
assert (data.groupby(keys)[["roi_hash","te_us","mid","seg","acquisition"]].nunique()==1).all().all()
assert data.groupby(["subject","method"]).size().eq(10).all()
data["mixed_trajectory"]=data.subject.isin(list(filter(None, __import__("os").getenv("MRI_MIXED_SUBJECTS", "").split(","))))
data.to_csv(dest/"m2-historial.csv",index=False,encoding="utf-8-sig")

def audit():
    for subject,group in data.groupby("subject"):
        out={}
        for method in methods[1:]:
            row=group[group.method==method].iloc[0]
            folder=root/row.date/row.folder
            meta=json.loads((folder/"metadata.json").read_text())
            assert meta["job_id"]==row.job and meta["parametros_usados"]["joint_phase"]==int(method=="M2_ON")
            assert meta["parametros_usados"]["joint_ecc"]==1
            es=meta["reconstruction"]["echoes"]
            assert len(es)==row.echoes
            files=[folder/"m2/numpy/complex_fase_alineadas"/(e["filename"]+"_m2_complex.npy") for e in es]
            for subdir,ext in [("numpy/complex","npy"),("png/magnitude_alineadas","png"),("dcm/magnitude","dcm")]:
                assert len(list((folder/"m2"/subdir).glob("*."+ext)))==row.echoes,folder
            out[method]=(es,files,meta)
        a,x,ma=out["M2_OFF"]
        b,y,mb=out["M2_ON"]
        assert ma["channel_ids"]==mb["channel_ids"]
        assert [e["filename"] for e in a]==[e["filename"] for e in b]
        assert all(e["phase_rad"]==0 for e in a)
        assert np.allclose([e["ecc_shift_px"] for e in a],[e["ecc_shift_px"] for e in b])
        for f,g,e in zip(x,y,b):
            off,on=np.load(f),np.load(g)
            assert np.isfinite(off).all() and np.isfinite(on).all()
            norm=np.linalg.norm(off)
            yield dict(subject=subject,te_ms=e["te_ms"],phase_rad=e["phase_rad"],
                magnitude_error=np.linalg.norm(abs(off)-abs(on))/norm,
                phase_restored_error=np.linalg.norm(off-on*np.exp(1j*e["phase_rad"]))/norm,
                channels=len(ma["channel_ids"]),gpu=e["device"])


def summary():
    for (roi,method),g in data.groupby(["roi","method"]):
        yield dict(roi=roi,method=method,total=len(g),median_ms=g.pw_ms.median(),
            median_sd=g.sd_log.median(),missing=g.sd_log.isna().sum(),
            closed=g.closed.sum(),width_closed_ms=g.width_ms.median(),pw_profile=g.profile_pw.sum(),
            sensitivity=g.sensitivity.sum(),stable=g.stable.sum(),magnitude_ok=g.magnitude_ok.sum(),
            reliable=g.fiable.sum(),ceiling=(g.pw_ms>=199.99).sum())


def paired():
    rng=np.random.default_rng(393)
    for roi,g in data.groupby("roi"):
        tab=g.pivot(index=["subject","sector"],columns="method",values="sd_log")
        for ref,alt in [("CS","M2_OFF"),("CS","M2_ON"),("M2_OFF","M2_ON")]:
            pair=tab[[ref,alt]].dropna()
            change=100*(pair[alt]/pair[ref]-1)
            per_subject=change.groupby(level="subject").median()
            boot=np.median(rng.choice(per_subject.to_numpy(),size=(10000,len(per_subject))),axis=1)
            yield dict(roi=roi,ref=ref,method=alt,pairs=len(pair),improved=(change<0).sum(),
                subjects=len(per_subject),improved_subjects=(per_subject<0).sum(),
                median_pct=per_subject.median(),low_pct=np.quantile(boot,.025),high_pct=np.quantile(boot,.975))


def plot():
    palette=["#37455d","#be562d","#00796c"]
    fig,axs=plt.subplots(1,3,figsize=(13,8),sharey=True)
    for ax,roi,title in zip(axs,["circle","full","clock"],["ROI circular","Máscara completa","Mediana de ocho sectores"]):
        g=data[data.roi==roi].groupby(["subject","method"]).sd_log.median().unstack()[methods]
        y=np.arange(len(g))
        ax.set_xscale("log")
        ax.hlines(y,g.min(axis=1),g.max(axis=1),color="#c5cfd3")
        for i,m in enumerate(methods):
            ax.scatter(g[m],y+.17*(i-1),s=25,c=palette[i],label=["CS","M2 sin corrección","M2 con corrección"][i],zorder=3)
        ax.set_yticks(y,labels=g.index)
        ax.set_title(title,loc="left",fontsize=13,fontweight="bold")
        ax.grid(axis="x",alpha=.2)
        ax.tick_params(length=0)
        for s in ax.spines.values():s.set_visible(False)
        ax.set_xlabel("DE logarítmica de T2* de poro")
    axs[0].invert_yaxis()
    fig.subplots_adjust(left=.09,right=.97,top=.84,bottom=.11,wspace=.12)
    fig.text(.05,.935,"Incertidumbre del agua de poro por sujeto",fontsize=20,fontweight="bold",color="#203047")
    fig.legend(*axs[0].get_legend_handles_labels(),loc="upper left",bbox_to_anchor=(.04,.927),ncol=3,frameon=False)
    fig.text(.09,.023,"Más a la izquierda indica menor incertidumbre estimada. Los tres métodos usan los mismos ecos y máscaras.",fontsize=10)
    fig.savefig(dest/"m2-incertidumbre.png",dpi=160)


if __name__=="__main__":
    for name,fn in [("resumen",summary),("pares",paired),("integridad",audit)]:
        table=pd.DataFrame(fn())
        table.to_csv(dest/f"m2-{name}.csv",index=False)
        print(table.round(3).to_string(index=False) if name!="integridad" else table.describe())
    plot()
    data=data[~data.mixed_trajectory]
    assert len(data)==600
    pd.DataFrame(summary()).to_csv(dest/"m2-resumen20.csv",index=False)
    pd.DataFrame(paired()).to_csv(dest/"m2-pares20.csv",index=False)
