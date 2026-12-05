"""Colour overlay of candidate structural layers on one sheet."""
import sys, pymupdf, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
from plot_layers import segs_by_layer
fn,out=sys.argv[1],sys.argv[2]
crop=[float(v) for v in sys.argv[3].split(",")] if len(sys.argv)>3 else None
pg=pymupdf.open(fn)[0]; S=segs_by_layer(pg)
cols={"TEXT":"black","WALL":"red","AR-BRICK WALL-1-0.30":"orange","A-HATCH":"magenta","hatch":"purple",
      "Glass":"cyan","DOORS":"green","STAIRS":"blue","A-STAIR":"navy","ceiling":"brown","dim.":"olive",
      "cill":"lime","AR-HIDDEN LINE-0.09":"grey","<none>":"gold","0":"pink","DIM":"teal","A-Dim":"silver"}
fig,ax=plt.subplots(figsize=(22,13))
for k,c in cols.items():
    if k in S: ax.add_collection(LineCollection(S[k],lw=0.5,color=c,label=k))
ax.autoscale(); ax.set_aspect("equal"); ax.invert_yaxis()
if crop: ax.set_xlim(crop[0],crop[2]); ax.set_ylim(crop[3],crop[1])
ax.legend(loc="upper left",fontsize=8); plt.tight_layout(); plt.savefig(out,dpi=100)
