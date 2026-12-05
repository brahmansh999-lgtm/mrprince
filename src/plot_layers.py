"""Render each OCG layer of a sheet separately for visual inspection."""
import sys, math, pymupdf, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection

def bez(p0,p1,p2,p3,n=8):
    pts=[]
    for i in range(n+1):
        t=i/n; u=1-t
        pts.append((u**3*p0.x+3*u*u*t*p1.x+3*u*t*t*p2.x+t**3*p3.x,
                    u**3*p0.y+3*u*u*t*p1.y+3*u*t*t*p2.y+t**3*p3.y))
    return pts

def segs_by_layer(pg):
    out={}
    for d in pg.get_drawings():
        lay=d.get("layer") or "<none>"
        L=out.setdefault(lay,[])
        for it in d["items"]:
            if it[0]=="l": L.append([(it[1].x,it[1].y),(it[2].x,it[2].y)])
            elif it[0]=="c": L.append(bez(*it[1:5]))
            elif it[0]=="qu":
                q=it[1]; L.append([(q.ul.x,q.ul.y),(q.ur.x,q.ur.y),(q.lr.x,q.lr.y),(q.ll.x,q.ll.y),(q.ul.x,q.ul.y)])
            elif it[0]=="re":
                r=it[1]; L.append([(r.x0,r.y0),(r.x1,r.y0),(r.x1,r.y1),(r.x0,r.y1),(r.x0,r.y0)])
    return out

if __name__=="__main__":
    fn, out = sys.argv[1], sys.argv[2]
    layers = sys.argv[3].split(",") if len(sys.argv)>3 else None
    pg=pymupdf.open(fn)[0]
    S=segs_by_layer(pg)
    keys=[k for k in sorted(S) if (layers is None or k in layers) and k!="LANDSCAPE"]
    n=len(keys); cols=min(n,6); rows=math.ceil(n/cols)
    fig,axs=plt.subplots(rows,cols,figsize=(cols*4,rows*5.5))
    axs=[axs] if n==1 else axs.flatten()
    for ax,k in zip(axs,keys):
        ax.add_collection(LineCollection(S[k],lw=0.3,color="k"))
        ax.set_xlim(0,pg.rect.width if False else 1700); ax.set_ylim(1700,0)
        ax.autoscale(); ax.invert_yaxis() if not ax.yaxis_inverted() else None
        ax.set_aspect("equal"); ax.set_title(f"{k} ({len(S[k])})",fontsize=9); ax.tick_params(labelsize=5)
    for ax in axs[n:]: ax.axis("off")
    plt.tight_layout(); plt.savefig(out,dpi=110)
