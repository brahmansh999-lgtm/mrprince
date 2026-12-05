import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from shapely.plotting import plot_polygon
from extract import extract
from regions import envelope, voids_flood
fig,axs=plt.subplots(1,2,figsize=(22,9))
for ax,F in zip(axs,["FF","SF"]):
    r=extract(F); foot,ext,ch=envelope(r); V,log=voids_flood(r,foot); print(F,log)
    plot_polygon(foot,ax=ax,add_points=False,facecolor=(0,0.5,1,0.2),edgecolor="b")
    for g in getattr(V,"geoms",[V]):
        if not g.is_empty: plot_polygon(g,ax=ax,add_points=False,facecolor=(1,0,0,0.4),edgecolor="r")
    for t in r["sheet"].texts():
        if "CUTOUT" in t["text"] or "OPEN" in t["text"]: ax.text(t["cx"],t["cy"],t["text"],fontsize=7)
    ax.set_title(f"{F} voids {V.area/131.2:.0f} sf"); ax.set_aspect("equal"); ax.invert_yaxis(); ax.set_xlim(100,1630); ax.set_ylim(900,40)
plt.tight_layout(); plt.savefig("../checks/survey/voids.png",dpi=70)
