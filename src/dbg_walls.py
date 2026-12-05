import sys
from pdfgeom import Sheet
from walls import *
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from shapely.plotting import plot_polygon, plot_line
fn,out=sys.argv[1],sys.argv[2]
crop=[float(v) for v in sys.argv[3].split(",")] if len(sys.argv)>3 else None
s=Sheet(fn)
faces,cand,strokes,caps=detect_walls(s); print("caps",len(caps))
W=wall_union(cand)
C=hatch_closing(strokes)
print("wall faces area",round(W.area,1),"closing area",round(C.area,1),
      "closing-minus-faces",round(C.difference(W).area,1),"faces-minus-closing",round(W.difference(C).area,1))
miss=C.difference(W.buffer(0.3))
miss=[g for g in getattr(miss,"geoms",[miss]) if g.area>2]
print("missing pieces >2pt2:",len(miss))
for g in sorted(miss,key=lambda g:-g.area)[:30]: print("  ",round(g.area,1),[round(v) for v in g.bounds])
fig,ax=plt.subplots(figsize=(24,14))
for e in edge_lines(s): ax.plot(*e.xy,lw=0.25,color="0.6")
for g in getattr(W,"geoms",[W]): plot_polygon(g,ax=ax,add_points=False,facecolor="0.3",edgecolor="k",lw=0.3)
for g in miss: plot_polygon(g,ax=ax,add_points=False,facecolor="red",edgecolor="red",lw=0.5)
ax.set_aspect("equal"); ax.invert_yaxis()
if crop: ax.set_xlim(crop[0],crop[2]); ax.set_ylim(crop[3],crop[1])
plt.tight_layout(); plt.savefig(out,dpi=90)
