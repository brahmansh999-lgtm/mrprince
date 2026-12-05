import sys
from extract import *
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from shapely.plotting import plot_polygon
fl,out=sys.argv[1],sys.argv[2]
crop=[float(v) for v in sys.argv[3].split(",")] if len(sys.argv)>3 else [100,40,1630,900]
r=extract(fl)
print("walls",len(r["walls"]),"glass",len(r["glass"]),"doors",len(r["doors"]),"gaps",len(r["gaps"]))
fig,ax=plt.subplots(figsize=(24,14))
for e in edge_lines(r["sheet"]):
    if not is_stray(e): ax.plot(*e.xy,lw=0.2,color="0.75")
for g in r["walls"]: plot_polygon(g,ax=ax,add_points=False,facecolor="0.25",edgecolor="k",lw=0.3)
for g in r["glass"]:
    for p in polys_of(g["poly_trim"]): plot_polygon(p,ax=ax,add_points=False,facecolor="deepskyblue",alpha=0.5,edgecolor="b",lw=0.3)
for d in r["doors"]:
    ax.plot(*d["geom"].xy if d["geom"].geom_type=="LineString" else ([],[]),color="g",lw=0.8)
    ax.plot(*d["hinge"],"g.",ms=6)
for o in r["door_ops"]: plot_polygon(o["poly"],ax=ax,add_points=False,facecolor="lime",alpha=0.7,edgecolor="g",lw=0.3)
for gp in r["gaps"]:
    c="orange" if gp["glass_frac"]<0.5 else "violet"
    plot_polygon(gp["poly"],ax=ax,add_points=False,facecolor=c,alpha=0.6,edgecolor=c,lw=0.3)
    cc=gp["poly"].centroid; ax.text(cc.x,cc.y,f'{gp["width"]/11.52:.1f}',fontsize=6,color="r")
ax.set_aspect("equal"); ax.invert_yaxis(); ax.set_xlim(crop[0],crop[2]); ax.set_ylim(crop[3],crop[1])
plt.tight_layout(); plt.savefig(out,dpi=90)
