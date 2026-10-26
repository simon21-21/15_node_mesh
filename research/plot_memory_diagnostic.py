"""Plot the observed failure mechanism; not input to any model or selector."""
from __future__ import annotations

import os
from .common import ART,write_json
os.environ.setdefault('MPLCONFIGDIR',str(ART/'mpl-cache'))
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

from .dataset import Windows
from .memory_study import MEM,MemoryWindows
from .evaluate import last_observed


def run():
    ds=Windows(3);long=MemoryWindows(3)
    end=16430;at=int(np.flatnonzero(ds.ends==end)[0]);target=end+3;n=14;c=13
    short_row=ds[at];long_row=long[at]
    short_pred=last_observed(short_row[0],short_row[1])[n,c]*ds.scale[n,c]+ds.center[n,c]
    long_pred=last_observed(long_row[0],long_row[1])[n,c]*ds.scale[n,c]+ds.center[n,c]
    begin=end-100;finish=target+10
    time=np.arange(begin,finish+1)
    mask=ds.m[begin:finish+1,n,c]
    values=ds.a['values'][begin:finish+1,n,c]
    actual=float(ds.a['values'][target,n,c])
    fig,ax=plt.subplots(figsize=(10,4.2))
    ax.axvspan(-31,0,color='#dce6ef',alpha=.8,label='32-second input window')
    past=mask&(time<=end);future=mask&(time>end)
    ax.scatter(time[past]-end,values[past],s=22,color='#226f9e',label='Observed past distance')
    ax.scatter(time[future]-end,values[future],s=20,color='#777777',alpha=.6,label='Future: scorer only')
    ax.scatter([3],[actual],s=65,marker='*',color='#172b4d',label='Target at +3 seconds')
    ax.scatter([3],[short_pred],s=60,marker='x',color='#c74242',label='32-second persistence')
    ax.scatter([3],[long_pred],s=70,facecolors='none',edgecolors='#218653',label='300-second persistence')
    ax.axvline(0,color='#222222',ls='--',lw=1)
    ax.set(xlabel='Seconds relative to the prediction boundary',
        ylabel='CSV distance relative to initial node/epoch value (mm)',
        title='N15: discarded history creates an avoidable cold-start error')
    ax.grid(alpha=.2);ax.legend(fontsize=8,loc='center left',ncol=1)
    fig.tight_layout();dest=MEM/'figures';dest.mkdir(exist_ok=True)
    fig.savefig(dest/'distance_memory.png',dpi=180)
    fig.savefig(dest/'distance_memory.svg');plt.close(fig)
    evidence=dict(end_frame=end,target_frame=target,node=15,field='distance_mm',
        source_line=int(ds.a['line'][target,n]),session=int(ds.a['session'][target]),
        short_prediction=float(short_pred),long_prediction=float(long_pred),target=actual,
        target_observed=bool(ds.m[target,n,c]),short_history_observations=int(short_row[1][:,n,c].sum()),
        long_history_observations=int(long_row[1][:,n,c].sum()),
        diagnostic_only=True,physical_reference_independently_verified=False)
    write_json(dest/'distance_memory.json',evidence)
    return str(dest/'distance_memory.png')


if __name__=='__main__':print(run())
