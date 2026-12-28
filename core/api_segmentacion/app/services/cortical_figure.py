"""Linked image, intensity profile and cortical thickness. No subject metadata."""
from io import BytesIO
from threading import Lock
import numpy as np
from matplotlib.figure import Figure
from matplotlib import patheffects as pe
from matplotlib.ticker import MaxNLocator

_DRAW = Lock()


def render(img, res, params, spacing, index=None, lang="en", fmt="png"):
    from app.services.perpendicular_service import _axis_mm, PerpendicularGeometryError
    def t(es, en):
        return es if lang == "es" else en
    i = res.representative_index if index is None else index
    if not 0 <= i < len(res.profiles):
        raise PerpendicularGeometryError(t("Perfil no disponible.", "Profile unavailable."))
    p = res.profiles[i]
    if p.intensity is None or not p.entry or not p.exit or p.status != "valid":
        raise PerpendicularGeometryError(t("Elige un perfil válido.", "Choose a valid profile."))
    sy,sx = spacing
    blue,orange,purple = "#0072bd","#d95319","#581c87"
    x = res.profile_x_mm
    lo,hi = [_axis_mm(pt,p.start,sy,sx,x[0]) for pt in (p.entry,p.exit)]
    with _DRAW:
        fig = Figure(figsize=(9,3.2),facecolor="white")
        a,b,c = [fig.add_axes([l,.19,w,.65]) for l,w in ((.015,.232),(.331,.273),(.708,.275))]
        titles = (t("Imagen original","Original image"),t("Perfil perpendicular","Perpendicular profile"),
                  t("Grosor cortical","Cortical thickness"))
        for ax,tag,title in zip((a,b,c),"abc",titles):
            ax.set_title(title,fontsize=9,pad=9)
            ax.text(0,1.064,f"({tag})",transform=ax.transAxes,weight="bold",fontsize=9)
            ax.spines[["top","right"]].set_visible(False)
            ax.tick_params(labelsize=8)
            ax.xaxis.set_major_locator(MaxNLocator(5))
            ax.yaxis.set_major_locator(MaxNLocator(5))
        # Square field in physical coordinates, preserving anisotropic pixels.
        points = np.asarray([*res.edge,p.start,p.end])*[sx,sy]
        mid = (points.min(0)+points.max(0))/2
        rad = max(np.ptp(points,axis=0).max()*.85,12*max(sx,sy))
        h,w = img.shape
        a.imshow(img,cmap="gray",interpolation="nearest",extent=(-sx/2,(w-.5)*sx,(h-.5)*sy,-sy/2),
                 vmin=np.percentile(img,.5),vmax=np.percentile(img,99.8))
        a.set(xlim=(mid[0]-rad,mid[0]+rad),ylim=(mid[1]+rad,mid[1]-rad))
        a.axis("off")
        def xy(points):
            return (np.array(points)*[sx,sy]).T
        outline = [pe.Stroke(linewidth=2.4,foreground="#142439"),pe.Normal()]
        a.plot(*xy(res.edge),"o",ms=2.5,mew=.55,mec="white",mfc="none")
        a.plot(*xy(res.fit_line),color="#36c6f4",lw=1,path_effects=outline)
        a.plot(*xy([p.start,p.end]),color="#ff922e",lw=1.5,path_effects=outline)
        a.plot(*xy([p.entry,p.exit]),"o",ms=4,mfc=orange,mec="white",mew=.8)
        b.axvspan(lo,hi,color=orange,alpha=.08,lw=0)
        b.axhline(params.thr,color="#555",ls="--",lw=.85)
        b.plot(x,p.intensity,".-",markevery=max(1,len(x)//36),color=blue,ms=3,lw=1)
        b.plot([lo,hi],[params.thr]*2,"o-",color=orange,ms=4,mec="white",mew=.6)
        b.set_xlabel(t("Distancia en el perfil (mm)","Distance along profile (mm)"),fontsize=8.5)
        b.set_ylabel(t("Señal (u.a.)","Signal (a.u.)"),fontsize=8.5)
        b.margins(y=.19)
        b.text(.03,.96,f"{p.thickness_mm:.2f} mm",transform=b.transAxes,va="top",color=orange,fontsize=8,
               bbox=dict(facecolor="white",alpha=.9,edgecolor="none",pad=1))
        valid = [q for q in res.profiles if q.status=="valid"]
        selected = [q for q in valid if q.in_statistic]
        val,sd = res.headline.value_mm,res.headline.std_mm
        if val is not None:
            c.axhline(val,color=purple,lw=1)
            if sd is not None:
                for sign in (-1,1):
                    c.axhline(val+sign*sd,ls="--",color=purple,lw=.8,alpha=.7)
            label = f"{val:.2f}" + (f" ± {sd:.2f}" if sd is not None else "") + " mm"
            c.text(.03,.96,label,transform=c.transAxes,va="top",fontsize=8.5,
                   bbox=dict(boxstyle="round,pad=.2",fc="white",ec=".8",lw=.55))
        c.plot([q.dist_mm for q in res.profiles],
               [q.thickness_mm if q.status=="valid" else np.nan for q in res.profiles],color=blue,lw=1)
        for subset,fill in [(valid,"white"),(selected,blue)]:
            c.plot([q.dist_mm for q in subset],[q.thickness_mm for q in subset],"o",ms=3.7,mfc=fill,mec=blue)
        c.plot(p.dist_mm,p.thickness_mm,"o",ms=7.2,mfc="none",mec=orange,mew=1.3)
        c.margins(y=.23)
        c.set_xlabel(t("Posición en la cortical (mm)","Position along cortex (mm)"),fontsize=8.5)
        c.set_ylabel("Ct.Th (mm)",fontsize=8.5)
        buf = BytesIO()
        fig.savefig(buf,format="png" if fmt=="preview" else fmt,dpi=150 if fmt=="preview" else 350)
        return buf.getvalue()
