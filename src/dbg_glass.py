import sys
from pdfgeom import Sheet
from walls import *
from glass import *
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from shapely.plotting import plot_polygon
fn,out=sys.argv[1],sys.argv[2]
crop=[float(v) for v in sys.argv[3].split(",")] if len(sys.argv)>3 else [100,40,1630,900]
s=Sheet(fn); faces,cand,strokes,caps=detect_walls(s); W=wall_union(cand)
G=merge_arcs(glass_bands(s))
for g in G: print(g["kind"], round(g["length"]/11.52,2),"ft  thick",round(g["thick"],2),"pt  lines",g["n_lines"], [round(v) for v in g["poly"].bounds], "r=%.1f"%(g.get("r1",0)/11.52) if g["kind"]=="arc" else "")
fig,ax=plt.subplots(figsize=(24,14))
for p in s.layer("Glass"): ax.plot(*zip(*p["pts"]),lw=0.3,color="c")
for p in s.layer("DOORS"): ax.plot(*zip(*p["pts"]),lw=0.4,color="g")
for g in getattr(W,"geoms",[W]): plot_polygon(g,ax=ax,add_points=False,facecolor="0.3",edgecolor="k",lw=0.3)
col={"straight":"deepskyblue","arc":"blue","complex":"red"}
for g in G: plot_polygon(g["poly"],ax=ax,add_points=False,facecolor=col[g["kind"]],alpha=0.4,edgecolor=col[g["kind"]],lw=0.3)
ax.set_aspect("equal"); ax.invert_yaxis(); ax.set_xlim(crop[0],crop[2]); ax.set_ylim(crop[3],crop[1])
plt.tight_layout(); plt.savefig(out,dpi=90)
