from pathlib import Path
import os,json,sys
import numpy as np
os.environ.setdefault('MPLCONFIGDIR',str(Path(__file__).resolve().parent/'.mplcache'))
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
import audit_recordings as a
font_manager.fontManager.addfont('C:/Windows/Fonts/msyh.ttc')
plt.rcParams.update({'font.family':font_manager.FontProperties(fname='C:/Windows/Fonts/msyh.ttc').get_name(),'axes.unicode_minus':False,'svg.fonttype':'path','font.size':10})
FIG=a.ROOT/'figures';FIG.mkdir(exist_ok=True)
def main():
    prefix=[]
    for path,node,boot,rows in a.groups():
        t=np.array([a.number(r,'sample_uptime_ms')/1000 for r in rows]);t-=t[0]
        masks=np.array([int(r['valid_mask']) for r in rows]);n=len(rows)
        x=np.array([[a.number(r,f) for f in a.FIELDS] for r in rows])
        fig,axes=plt.subplots(5,1,figsize=(15,10),sharex=True)
        for ax in axes:
            ax.grid(alpha=.17)
            if n>=64:ax.axvspan(0,t[63],color='#9bc8ab',alpha=.22)
        for j,col in enumerate(['#516cb2','#c88d43','#279c96']):
            axes[0].plot(t,x[:,j],lw=.8,color=col,label='xyz'[j]);axes[1].plot(t,x[:,3+j],lw=.8,color=col)
            axes[2].plot(t,x[:,6+j],lw=.8,color=col)
        distance=x[:,9].copy();distance[(distance>=1e8)|(masks&2==0)]=np.nan
        axes[3].plot(t,distance,lw=.8,color='#516cb2',label='有效距离')
        for j,f in [(10,'Roll'),(11,'Pitch')]:axes[4].plot(t,np.where(masks&4!=0,x[:,j],np.nan),lw=.8,label=f)
        for ax,label in zip(axes,['振速（原CSV单位）','位移（原CSV单位）','频率（原CSV Hz）','距离（原CSV mm）','角度（°）']):ax.set_ylabel(label)
        axes[0].legend(ncol=3,loc='upper right');axes[4].legend(ncol=2,loc='upper right');axes[-1].set_xlabel('本段相对时间 (s)')
        fig.suptitle(f'真实录制审计 · {path.stem} · node {node} · 重启段 {boot}\n绿色仅标前64行，尚不代表64个有效正常观测',fontsize=13)
        fig.tight_layout(rect=[0,0,1,.94]);fig.savefig(FIG/f'audit_{path.stem}_n{node}_b{boot}.png',dpi=150,bbox_inches='tight');plt.close(fig)
        for sensor,mask,indices,floors in [('vibration',1,list(range(6)),[.02]*3+[1]*3),('distance',2,[9],[1]),('tilt',4,[10,11],[.02,.02])]:
            eligible=np.where((masks&mask)!=0)[0]
            eligible=[i for i in eligible if np.all(np.isfinite(x[i,indices])) and (sensor!='distance' or 0<x[i,9]<1e8)]
            unique=[];last=-float('inf')
            for i in eligible:
                if t[i]>last:unique.append(i);last=t[i]
            eligible=unique
            if len(eligible)<64:continue
            chosen=eligible[:64];values=x[chosen][:,indices];reference=np.median(values,axis=0)
            scale=np.maximum(floors,np.median(np.abs(values-reference),axis=0)/.6745)
            delta=np.diff(values,axis=0);delta_median=np.median(delta,axis=0)
            noise=np.maximum(floors,np.median(np.abs(delta-delta_median),axis=0)/(.6745*2**.5))
            first=np.median(values[:32],axis=0);last=np.median(values[32:],axis=0)
            stat=dict(file=path.name,node=node,boot=boot,sensor=sensor,valid=len(eligible),first64_end_s=float(t[chosen[-1]]),
                first64_start_pc=rows[chosen[0]]['pc_time_iso'],first64_end_pc=rows[chosen[-1]]['pc_time_iso'],
                reference=reference.tolist(),scale=scale.tolist(),half_drift_z=float(np.max(np.abs(last-first)/noise)),
                z_max=float(np.max(np.abs(values-reference)/scale)),spikes_gt6=int(np.sum(np.max(np.abs(values-reference)/scale,axis=1)>6)))
            prefix.append(stat)
    (a.OUT/'prefix64_audit.json').write_text(json.dumps(prefix,ensure_ascii=False,indent=2),encoding='utf-8')
    for r in prefix:print(r['file'],r['node'],r['boot'],r['sensor'],'n',r['valid'],'end',round(r['first64_end_s'],1),'drift',round(r['half_drift_z'],2),'maxZ',round(r['z_max'],2),'spikes',r['spikes_gt6'],'ref',r['reference'])
if __name__=='__main__':main()
