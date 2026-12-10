"""Inspect received sensors by node kind and valid mask, without assigning fault truth."""
from pathlib import Path
from datetime import datetime
import csv,json,os,math
import numpy as np
ROOT=Path(__file__).resolve().parent;PROJECT=Path(os.environ.get('MONITOR_PROJECT',str(ROOT.parents[1])))
os.environ.setdefault('MPLCONFIGDIR',str(ROOT/'.mplcache'))
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
font_manager.fontManager.addfont('C:/Windows/Fonts/msyh.ttc')
plt.rcParams.update({'font.family':font_manager.FontProperties(fname='C:/Windows/Fonts/msyh.ttc').get_name(),'svg.fonttype':'path','axes.unicode_minus':False})
def number(r,k):
    try:return float(r[k])
    except (ValueError,KeyError,TypeError):return math.nan
def line(ax,t,y,records,**kwargs):
    uptime=np.array([number(r,'sample_uptime_ms') for r in records])
    breaks=np.where((np.diff(t)>10)|(np.diff(uptime)<0))[0]+1
    label=kwargs.pop('label',None)
    color=kwargs.pop('color',None)
    for i,indices in enumerate(np.split(np.arange(len(t)),breaks)):
        drawn=ax.plot(t[indices],np.asarray(y)[indices],label=label if i==0 else None,color=color,**kwargs)
        if color is None:color=drawn[0].get_color()
def main():
    out=ROOT/'recording_figures';out.mkdir(exist_ok=True)
    for path in sorted((PROJECT/'data/1124').glob('*.csv')):
        with path.open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
        origin=datetime.fromisoformat(rows[0]['pc_time_iso']).timestamp();plots=[]
        for node in sorted({int(r['node_id']) for r in rows}):
            part=[r for r in rows if int(r['node_id'])==node]
            for bit,kind in [(1,'vibration'),(2,'distance'),(4,'inclination'),(8,'temperature'),(16,'humidity'),(32,'leak')]:
                valid=[r for r in part if int(r['valid_mask'])&bit and not(kind=='inclination' and int(r['node_kind'])!=2)]
                if valid:plots.append((node,kind,valid))
        fig,axs=plt.subplots(len(plots),1,figsize=(16,max(6,2.2*len(plots))),sharex=True,squeeze=False)
        for ax,(node,kind,valid) in zip(axs[:,0],plots):
            t=np.array([datetime.fromisoformat(r['pc_time_iso']).timestamp()-origin for r in valid])
            if kind=='vibration':
                y=np.array([[number(r,f'vel_{a}_mm_s') for a in 'xyz'] for r in valid]);line(ax,t,np.max(np.abs(y),axis=1),valid,lw=.8,label='三轴最大振速');ax.set_ylabel('mm/s')
            elif kind=='distance':
                y=np.array([number(r,'distance_mm') for r in valid]);ok=(y>0)&(y<1e8)&np.isfinite(y);line(ax,t,np.where(ok,y,np.nan),valid,lw=.7,marker='.',ms=2);ax.scatter(t[~ok],np.zeros(np.sum(~ok)),color='#bc8b78',marker='x',s=6,label='无效距离值');ax.set_ylabel('mm')
            elif kind=='inclination':
                for key in ['roll_deg','pitch_deg']:line(ax,t,[number(r,key) for r in valid],valid,lw=.8,label=key)
                ax.set_ylabel('度')
            elif kind in ['temperature','humidity']:
                key,legacy,unit=('ambient_temp_c','roll_deg','°C') if kind=='temperature' else ('relative_humidity_pct','pitch_deg','%RH')
                line(ax,t,[number(r,key) if r.get(key) not in ['',None] else number(r,legacy) for r in valid],valid,lw=.8);ax.set_ylabel(unit)
            else:
                y=[number(r,'leak_raw') if r.get('leak_raw') not in ['',None] else number(r,'yaw_deg') for r in valid];line(ax,t,y,valid,drawstyle='steps-post');ax.set(yticks=[0,1],ylim=(-.1,1.1),ylabel='原始状态')
            title={'vibration':'振动','distance':'距离','inclination':'倾角','temperature':'温度','humidity':'湿度','leak':'水浸状态'}[kind]
            ax.set_title(f'节点{node} · {title} · {len(valid)}条有效位记录',loc='left',fontsize=10);ax.grid(alpha=.18)
            if ax.get_legend_handles_labels()[0]:ax.legend(loc='upper left',fontsize=8)
        axs[-1,0].set_xlabel('相对文件首条PC时间 s')
        fig.suptitle(path.name+'｜真实录制，只画收到的有效传感器字段',fontsize=14)
        fig.tight_layout(rect=[0,0,1,.96])
        for ext in ['png','svg']:fig.savefig(out/(path.stem+'.'+ext),dpi=145,bbox_inches='tight')
        plt.close(fig)
        print('Rendered',path.name)
if __name__=='__main__':main()
