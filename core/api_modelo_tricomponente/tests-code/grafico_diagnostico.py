"""Regenera la figura desde los dos CSV de validación."""
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
import numpy as np
import pandas as pd

root = Path(__file__).resolve().parents[1]
real = pd.read_csv(root/"diagnostico-m2.csv")
sim = pd.read_csv(root/"diagnostico-simulador.csv")
navy, teal, orange = "#112F45", "#007971", "#B84A17"
plt.rcParams.update({"text.color":navy, "axes.labelcolor":navy,
                     "xtick.color":navy, "ytick.color":navy, "font.size":11})
fig = plt.figure(figsize=(13,8), facecolor="white")
fig.text(.075,.94,"T2* medular y conservación de la curva de M2",fontsize=22,weight="bold")
fig.text(.075,.89,"Simulador S1   /   70 semillas adicionales   /   T2* medular de referencia de 60 ms",fontsize=13)
ax = fig.add_axes([.08,.55,.86,.29])
sub = sim[(sim.caso=="S1") & (sim.semilla>=30)]
ax.axhline(60,color=navy,lw=1,ls="--")
for mode,label,color in [("sin_prior","MLE sin regularización",orange),("ventana","MAP con σ del 10 %",teal)]:
    s = sub[sub.modo==mode].sort_values("semilla")
    ax.plot(s.semilla,s.bm/1000,"o-",ms=4,lw=.8,label=label,color=color)
ax.set(xlim=(29,100),ylabel="T2* (ms)",xlabel="Semilla")
ax.grid(axis="y",alpha=.18)
ax.spines[["top","right","bottom","left"]].set_visible(False)
ax.legend(frameon=False,ncol=2,loc="upper right",bbox_to_anchor=(1,1.2))
fig.text(.075,.405,"Datos reales   /   Error de la curva cortical frente a M2 por rango",fontsize=14,weight="bold")
fig.text(.075,.365,"RMSE × 100 tras dividir cada curva por su primer eco. Un valor menor indica mayor similitud con M2.")
ax = fig.add_axes([.13,.158,.81,.165])
grid = np.zeros((3,12))
valid = np.zeros_like(grid, dtype=bool)
for i,name in enumerate(["uniform","weighted","fisher"]):
    d = real[(real.modo=="fijo") & real.caso.str.endswith(name)].sort_values("caso")
    grid[i] = d.rmse_curva_m2*100
    valid[i] = d.fiable
ax.imshow(grid,aspect="auto",cmap=LinearSegmentedColormap.from_list("grad",["#E1F5F2","#186771",navy]))
ax.set_xticks(range(12),range(1,13))
ax.set_yticks(range(3),["Uniforme","Ponderada","Fisher"])
ax.tick_params(length=0,pad=7)
ax.spines[:].set_visible(False)
for i,j in np.ndindex(grid.shape):
    v=grid[i,j]
    label = ("<0,01" if v<.01 else f"{v:.2f}".replace(".",",")) + (" *" if valid[i,j] else "")
    ax.text(j,i,label,ha="center",va="center",color="white" if v>5.8 else navy,fontsize=10)
fig.text(.075,.065,"* Ajuste tricomponente fiable con ancla fija. M2 no superó los controles. Una adquisición, 12 ecos.",fontsize=11)
fig.savefig(root/"diagnostico-t2.png",dpi=145)
