import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pdfgeom import Sheet
fig,axs=plt.subplots(1,3,figsize=(30,9))
cols={"STAIRS":"b","A-STAIR":"navy","AR-HIDDEN LINE-0.09":"m","TEXT":"0.7","WALL":"0.7"}
for ax,(F,fn) in zip(axs,[("GF","Ground Floor.pdf"),("FF","First Floor.pdf"),("SF","Second Floor.pdf")]):
    s=Sheet("../"+fn)
    for p in s.paths:
        if p["layer"] in cols and len(p["pts"])>1:
            xs,ys=zip(*p["pts"])
            if p["layer"] in ("TEXT","WALL") and not (800<min(xs)<1150 and 450<min(ys)<800): continue
            ax.plot(xs,ys,color=cols[p["layer"]],lw=0.6)
    ax.set_title(F); ax.set_aspect("equal"); ax.invert_yaxis(); ax.set_xlim(780,1600); ax.set_ylim(800,350)
plt.tight_layout(); plt.savefig("../checks/survey/stairs.png",dpi=70)
