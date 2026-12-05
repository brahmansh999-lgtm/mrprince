import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from shapely.plotting import plot_polygon
from extract import extract
from regions import envelope
fig,axs=plt.subplots(1,3,figsize=(30,9))
for ax,F in zip(axs,["GF","FF","SF"]):
    r=extract(F); foot,ext,chains=envelope(r)
    for c in chains: ax.plot(*c.xy,color="0.6",lw=0.5)
    for g in getattr(foot,"geoms",[foot]): plot_polygon(g,ax=ax,add_points=False,facecolor=(0,0.5,1,0.3),edgecolor="b")
    for g in getattr(ext,"geoms",[ext]):
        if not g.is_empty: plot_polygon(g,ax=ax,add_points=False,facecolor=(1,0.5,0,0.35),edgecolor="orange")
    for g in getattr(r["W"],"geoms",[r["W"]]): plot_polygon(g,ax=ax,add_points=False,facecolor="k")
    ax.set_title(f"{F} footprint {foot.area/131.2:.0f} sf + ext {ext.area/131.2:.0f} sf"); ax.set_aspect("equal"); ax.invert_yaxis(); ax.set_xlim(100,1630); ax.set_ylim(900,40)
plt.tight_layout(); plt.savefig("../checks/survey/outlines.png",dpi=70)
