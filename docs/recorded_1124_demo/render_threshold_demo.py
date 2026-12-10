from pathlib import Path
import csv,os
import numpy as np
ROOT=Path(__file__).resolve().parent;OUT=ROOT/'results_threshold';FIG=ROOT/'figures_threshold'
os.environ.setdefault('MPLCONFIGDIR',str(ROOT/'.mplcache'))
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
font_manager.fontManager.addfont('C:/Windows/Fonts/msyh.ttc')
plt.rcParams.update({'font.family':font_manager.FontProperties(fname='C:/Windows/Fonts/msyh.ttc').get_name(),'axes.unicode_minus':False,'svg.fonttype':'path','font.size':10})
def main():
    FIG.mkdir(exist_ok=True)
    with (OUT/'summary.csv').open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
    kinds={'tilt':'倾角','vibration6':'振动V/D','distance':'距离'};variants=['fixed_z3p5','fixed_z4','fixed_z4p5','deep_online'];labels=['固定3.5','固定4.0','固定4.5','深度学习']
    def pick(k,v):return next(r for r in rows if r['kind']==k and r['variant']==v and r['plant']=='zoh' and r['service_ms']=='0')
    fig,axs=plt.subplots(2,3,figsize=(15,8.8))
    for col,kind in enumerate(kinds):
        for line,key in enumerate(['reads','high_unique_coverage']):
            values=[float(pick(kind,v)[key])*(100 if line else 1) for v in variants];ax=axs[line,col]
            ax.bar(range(4),values,color=['#d5c69a','#c1b17e','#ad9c65','#5689b3'],width=.6)
            for i,value in enumerate(values):ax.text(i,value+(2 if line else max(values)*.025),f'{value:.2f}',ha='center',fontsize=9)
            ax.set(xticks=range(4),xticklabels=labels,title=kinds[kind],ylabel='读取次数' if line==0 else '高分源记录覆盖 %',ylim=(0,112) if line else (0,max(values)*1.2));ax.grid(axis='y',alpha=.12);ax.set_axisbelow(True)
    fig.suptitle('真实录制：固定阈值参数对比｜帧间保持、0ms服务、4相位平均',fontsize=15);fig.tight_layout(rect=[0,0,1,.95])
    for ext in ['png','svg']:fig.savefig(FIG/('01_threshold_comparison.'+ext),dpi=165,bbox_inches='tight')
    plt.close(fig)
    fig,axs=plt.subplots(1,3,figsize=(15,4.6))
    for ax,kind in zip(axs,kinds):
        ref=float(pick(kind,'fixed_z3p5')['high_unique_coverage']);delta=[(float(pick(kind,v)['high_unique_coverage'])-ref)*100 for v in variants[1:]]
        ax.bar(range(3),delta,color=['#c1b17e','#ad9c65','#5689b3'],width=.55);ax.axhline(0,color='#82909e',lw=1)
        for i,d in enumerate(delta):ax.text(i,d+(.04 if d>=0 else -.04),f'{d:+.3f}',ha='center',va='bottom' if d>=0 else 'top')
        ax.set(xticks=range(3),xticklabels=labels[1:],ylabel='相对固定3.5的覆盖变化 / 百分点',title=kinds[kind],ylim=(-1.5,1.8));ax.grid(axis='y',alpha=.12);ax.set_axisbelow(True)
    fig.suptitle('覆盖差异：明确以百分点表示，不是准确率变化',fontsize=14);fig.tight_layout(rect=[0,0,1,.92])
    for ext in ['png','svg']:fig.savefig(FIG/('02_coverage_delta.'+ext),dpi=165,bbox_inches='tight')
    plt.close(fig)
    lines=['# 固定阈值参数演示：3.5 / 4.0 / 4.5','',
        '使用与原演示相同的data/1124真实输入、唯一基准、真实训练权重、允许读取范围、服务时间与起始相位。只改变固定阈值高值H，低值保持0.6H；深度学习不变。播放器当前默认H=4.5，可切换回3.5或4.0。','',
        '| 高阈值 | 低阈值 |','|---:|---:|','| 3.5 | 2.1 |','| 4.0 | 2.4 |','| 4.5 | 2.7 |','',
        '新增参数是在看过原结果后做的敏感性演示，不是独立验证重新选出的最优参数。原3.5主对照保留。高分区域始终使用同一g(B)≥0.2定义，未随固定阈值改变，也未改写异常标签。','',
        '实际执行192次C++运行，576行多分数阈值指标、48行四相位均值。其中原3.5和深网的96条轨迹与原实验逐项匹配（不比较主机计时噪声）。','',
        '![读取与覆盖](figures_threshold/01_threshold_comparison.png)','',
        '| 输入 | 方法 / 高阈值 | 读取次数 | 高分读取占比 % | 高分源行覆盖 % |','|---|---|---:|---:|---:|']
    for kind in kinds:
        for variant,label in zip(variants,labels):
            r=pick(kind,variant);lines.append(f"| {kinds[kind]} | {label} | {float(r['reads']):.2f} | {float(r['high_read_share'])*100:.2f} | {float(r['high_unique_coverage'])*100:.2f} |")
    lines+=['',
        '主表为帧间保持、0ms服务、4相位平均。倾角三组固定阈值完全相同；振动H=4/4.5稍少读取，覆盖不变；距离H=4.5的高分源行覆盖由99.18%降至98.91%。因此，这批数据的小幅阈值调整没有造成全面、明显的性能下降。读取减少与覆盖降低是取舍，不能统一归为性能变差。','',
        '![覆盖变化](figures_threshold/02_coverage_delta.png)','',
        '图中差值单位为百分点；它不是故障精准率、召回率或准确率。原记录约1Hz，帧间保持中的重复读取仍不代表新增实测信息。所有回灌方式、50ms服务与0.1/0.5参考分数结果见results_threshold/metrics_runs.csv。','',
        '复现：先准备与原C++演示相同的Python依赖和SIL_CXX编译器，再运行：','',
        '```powershell',r'python docs\recorded_1124_demo\run_threshold_demo.py',r'python docs\recorded_1124_demo\validate_threshold_demo.py',r'python docs\recorded_1124_demo\render_threshold_demo.py',r'python docs\recorded_1124_demo\render_demo.py',r'python docs\recorded_1124_demo\build_player.py','```','',
        '[打开播放器](demo.html) · [返回主实验](README.md)','']
    (ROOT/'threshold_demo.md').write_text('\n'.join(lines),encoding='utf-8');print('Rendered threshold comparison and delta figures')
if __name__=='__main__':main()
