"""Rebuild vector panels from the two published source-data files."""
import json, sys
from pathlib import Path
import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import PolyCollection
import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(Path.home()/".agents/skills/nature-figure-production/assets"))
from nature_style import apply_style, landed_report, set_outdir, export_legend
apply_style(body=9.5,tick=9,label=9.5)
mpl.rcParams.update({"font.family":"Arial","pdf.fonttype":42,"svg.fonttype":"none",
                     "svg.hashsalt":"cave","savefig.bbox":None})
out=ROOT/"figures"
set_outdir(out)
src=json.loads((ROOT/"source.json").read_text(encoding="utf8"))
sp=json.loads((ROOT/"spatial.json").read_text(encoding="utf8"))
blue,orange,green,grey="#17609A","#BB511A","#06796B","#536474"
audit=[]
def panel():
    f=plt.figure(figsize=(88/25.4,61/25.4))
    a=f.add_axes([.19,.235,.78,.72])
    a.grid(axis="y",color="#e0e6e7",linewidth=.5)
    a.set_axisbelow(True)
    return f,a

def export(f,a,name,w=88):
    handles,labels=a.get_legend_handles_labels()
    if labels:
        a.legend(frameon=False,loc="best",fontsize=8,handlelength=1.7,borderpad=.15)
        export_legend(handles,name+"_legend",ncol=len(handles),figsize=(5,.36),fontsize=9)
    f.canvas.draw()
    rows,violations=landed_report(f,w,verbose=False)
    assert not violations,rows
    audit.append([name,w,rows])
    for ext in ("svg","pdf","png"):
        path=out/ext/(name+"."+ext)
        path.parent.mkdir(parents=True,exist_ok=True)
        f.savefig(path,dpi=320,bbox_inches=None)
        assert path.stat().st_size<50_000_000
    plt.close(f)

g=src["grid"]
x=[r["area"] for r in g]
f,a=panel()
lo,hi=np.array([r["risk_bounds"] for r in g]).T
a.fill_between(x,lo,hi,color="#B3D9E8",label="Sensitivity range")
a.plot(x,[r["posterior_risk"] for r in g],color=blue,label="Nominal score")
a.set(xlabel="Crack area fraction (%)",ylabel="Updated risk score",ylim=(0,1),xlim=(0,5))
export(f,a,"1a")
f,a=panel()
for key,label,color,ls in [("vibration","Vibration",blue,"-"),("distance","Distance",orange,"--")]:
    a.step(x,[v["poll_bounds_ms"][key] for v in g],where="post",color=color,linestyle=ls,label=label)
a.set(xlabel="Crack area fraction (%)",ylabel="Polling upper bound (ms)",xlim=(0,5),ylim=(250,325))
export(f,a,"1b")
f=plt.figure(figsize=(180/25.4,78/25.4))
a=f.add_axes([.085,.18,.78,.775])
cells=sp["cells"]
t=np.arange(6)*np.pi/3
xy=np.array([[c["x"],c["y"]] for c in cells])
hexes=xy[:,None,:]+.205*np.array([np.cos(t),np.sin(t)]).T
cmap=mpl.colormaps["viridis"].copy()
cmap.set_bad("#dfe3e4")
pc=PolyCollection(hexes,array=np.ma.array([c["mean"] for c in cells],mask=[not c["covered"] for c in cells]),
                  cmap=cmap,clim=(0,1),edgecolor="white",linewidth=.27)
a.add_collection(pc)
for i,x0,y0,r in sp["sites"]:
    a.scatter(x0,y0,s=16,c="white",edgecolors="#151b1e",linewidths=.85)
    a.annotate(str(i),(x0,y0),xytext=(0,6 if y0>0 else -12),textcoords="offset points",
               ha="center",color="#141e25",fontsize=8.5,bbox=dict(facecolor="white",edgecolor="none",pad=.25))
pair=sp["stats"]["7"]["adjacent"]
for c in [pair["a"],pair["b"]]:
    a.scatter(c["x"],c["y"],s=21,marker="s",facecolors="none",edgecolors="#ffbb44",linewidths=1)
a.set(xlabel="Map x (m)",ylabel="Map y (m)",xlim=(-4.2,16.6),ylim=(-4.1,5),aspect="equal")
a.set_xticks(np.arange(-4,17,2))
f.colorbar(pc,cax=f.add_axes([.888,.25,.015,.6]),label="Risk score")
export(f,a,"2",180)
g=src["fusion"]
x=[r["vibration"] for r in g]
f,a=panel()
for key,label,color,ls in [("max_baseline","Max",grey,"--"),("dst_belief","Belief",green,"-"),("dst_uncertainty","Ignorance",orange,":")]:
    a.plot(x,[v[key] for v in g],color=color,ls=ls,label=label)
a.set(xlabel="Vibration score",ylabel="Score or mass",xlim=(0,1),ylim=(0,1))
export(f,a,"3a")
f,a=panel()
a.axhline(0,color=grey,lw=.7)
for k,label,color,ls in [("inclination","Tilt",blue,"-"),("vibration","Vibration",orange,"--")]:
    a.plot(x,[v["shapley"][k] for v in g],color=color,ls=ls,label=label)
a.set(xlabel="Vibration score",ylabel="Shapley contribution",xlim=(0,1),ylim=(-.1,.8))
export(f,a,"3b")
(out/"landed.json").write_text(json.dumps(audit,indent=2))

