import sys
from pdfgeom import Sheet
from walls import *
from openings import *
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from shapely.plotting import plot_polygon
fn,out=sys.argv[1],sys.argv[2]
s=Sheet(fn)
faces,cand,strokes,caps=detect_walls(s)
W=wall_union(cand); polys=list(getattr(W,"geoms",[W]))
ef=end_faces(polys); pr=pair_faces(ef,W)
print("end faces",len(ef),"pairs",len(pr), "unpaired", len(ef)-2*len(pr))
fig,ax=plt.subplots(figsize=(24,14))
for e in edge_lines(s):
    if not is_stray(e): ax.plot(*e.xy,lw=0.25,color="0.65")
for g in polys: plot_polygon(g,ax=ax,add_points=False,facecolor="0.3",edgecolor="k",lw=0.3)
for p in pr:
    plot_polygon(p["poly"],ax=ax,add_points=False,facecolor="orange",edgecolor="orange",alpha=0.6)
    c=p["poly"].centroid; ax.text(c.x,c.y,f'{p["width"]/11.52:.1f}',fontsize=6,color="r")
paired={k for p in pr for k in (p["i"],p["j"])}
for k,f in enumerate(ef):
    if k not in paired: ax.plot(*zip(f["a"],f["b"]),color="blue",lw=2)
ax.set_aspect("equal"); ax.invert_yaxis(); ax.set_xlim(100,1630); ax.set_ylim(900,40)
plt.tight_layout(); plt.savefig(out,dpi=90)
