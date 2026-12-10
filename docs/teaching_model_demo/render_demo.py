"""Two-method teaching presentation; synthetic and recorded evidence kept explicit."""
from pathlib import Path
import csv,json,os
import numpy as np
ROOT=Path(__file__).resolve().parent;OUT=ROOT/'results_v2';FIG=ROOT/'figures_v2'
os.environ.setdefault('MPLCONFIGDIR',str(ROOT/'.mplcache'))
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
font_manager.fontManager.addfont('C:/Windows/Fonts/msyh.ttc')
plt.rcParams.update({'font.family':font_manager.FontProperties(fname='C:/Windows/Fonts/msyh.ttc').get_name(),'axes.unicode_minus':False,'svg.fonttype':'path','font.size':10})
def read(p):
    with p.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def save(fig,name):
    for ext in ['png','svg']:fig.savefig(FIG/f'{name}.{ext}',dpi=165,bbox_inches='tight',facecolor='white')
    plt.close(fig)
def main():
    FIG.mkdir(exist_ok=True);rows=read(OUT/'summary.csv');protocol=json.loads((OUT/'protocol.json').read_text(encoding='utf-8'))
    fig,axs=plt.subplots(2,2,figsize=(13,9))
    for line,schedule in enumerate(['common','adaptive']):
        for col,suite in enumerate(['level','temporal']):
            rs=[next(r for r in rows if (r['scenario'],r['schedule'],r['method'])==(suite,schedule,m)) for m in ['fixed_threshold','deep']]
            v=np.array([float(r['f1'])*100 for r in rs]);lo=v-np.array([float(r['f1_min'])*100 for r in rs]);hi=np.array([float(r['f1_max'])*100 for r in rs])-v
            high=protocol['configs'][schedule]['fixed_threshold']['high']
            ax=axs[line,col];ax.bar([0,1],v,color=['#b1a16c','#5689b4'],yerr=[lo,hi],capsize=4,width=.55)
            for i,n in enumerate(v):ax.text(i,float(rs[i]['f1_max'])*100+2,f'{n:.1f}',ha='center')
            ax.set(xticks=[0,1],xticklabels=[f'固定阈值（Z={high:g}）','深度学习'],ylabel='F1 %',ylim=(0,108),title=('相同1秒观测' if line==0 else '自主调节读取周期')+' · '+('幅值偏离' if col==0 else '时序变化'));ax.grid(axis='y',alpha=.15);ax.set_axisbelow(True)
    fig.suptitle('固定阈值与深度学习｜合成距离工况，5个测试种子',fontsize=15)
    fig.text(.5,.005,'柱为均值，误差线为最小—最大值；参数来自独立验证，标签来自预设注入区间。',ha='center',fontsize=10,color='#666666')
    fig.tight_layout(rect=[0,.03,1,.95]);save(fig,'01_comparison')
    data=read(OUT/'condition_temporal_s201.csv');t=np.array([float(r['t_s']) for r in data]);x=np.array([float(r['distance_mm']) for r in data]);z=(x-protocol['immutable_reference'][0])/protocol['immutable_scale'][0]
    events=[e for e in json.loads((OUT/'injected_events.json').read_text(encoding='utf-8')) if e['scenario']=='temporal' and e['seed']==201]
    fig,axs=plt.subplots(3,1,figsize=(16,8.5),sharex=True,gridspec_kw={'height_ratios':[1.2,.6,1]})
    axs[0].plot(t,z,color='#5988a8',lw=.7)
    high=protocol['configs']['common']['fixed_threshold']['high']
    for sign in [-1,1]:axs[0].axhline(sign*high,color='#b1a16c',ls='--',label=f'固定幅值阈值 ±{high:g}' if sign==1 else None)
    for e in events:
        for ax in axs:ax.axvspan(e['start'],e['end'],color='#e4b590',alpha=.23)
    axs[0].set(ylabel='相对正常基准的标准化值');axs[0].legend(fontsize=9)
    for i,m in enumerate(['fixed_threshold','deep']):
        trace=read(OUT/f'trace_temporal_common_s201_{m}.csv');tt=np.array([float(r['t']) for r in trace])
        spans=[(tt[j],tt[j+1]-tt[j] if j+1<len(tt) else 1) for j,r in enumerate(trace) if r['alarm']=='True']
        axs[1].broken_barh(spans,(i-.25,.5),facecolors=['#b1a16c','#5689b4'][i])
        if m=='deep':axs[2].step(tt,[float(r['risk']) for r in trace],where='post',color='#5689b4',label='深度学习风险分数')
    axs[1].set(yticks=[0,1],yticklabels=['固定阈值','深度学习'],ylabel='报警区间',ylim=(-.6,1.6))
    axs[2].axhline(protocol['configs']['common']['deep']['threshold'],color='#a85d51',ls='--',label='报警阈值');axs[2].legend(fontsize=9)
    axs[2].set(ylabel='风险分数',xlabel='模拟时间 s')
    for ax in axs:ax.grid(alpha=.13)
    fig.suptitle('时序变化的识别过程｜合成工况，种子201；阴影为注入区间',fontsize=14)
    fig.tight_layout(rect=[0,0,1,.95]);save(fig,'02_temporal_timeline')
    lines=['# 固定阈值与深度学习：教学图表与真实录制核查','',
        '主图只保留两种方法：**固定阈值、深度学习**。固定参数直接写在图中；没有持值预测等额外曲线。','',
        '你补充的“每个文件只有一种异常”针对 `data/1124` 真实录制。已按节点类型和有效位重新排查，见 **[逐文件核查及候选异常类型](recording_review.md)**。其中的原始曲线与下方合成教学结果分别展示。','',
        '## 1. 固定阈值参数','',
        '参数沿用既有独立合成验证集（种子31、32）按两个情景平均F1选出的配置，没有根据本次201–205测试结果重选。此前的阈值8不再参与本页比较。','',
        '| 调度 | 固定高阈值 | 低阈值 | 连续确认 | 保持时间 | 深网报警阈值 |','|---|---:|---:|---:|---:|---:|']
    for schedule in ['common','adaptive']:
        c=protocol['configs'][schedule];f=c['fixed_threshold']
        lines.append(f"| {'共同1秒观测' if schedule=='common' else '自主调度'} | {f['high']:g} | {f['high']*.6:g} | {f['confirm']}帧 | {f['hold']}秒 | {c['deep']['threshold']:g} |")
    lines+=['',
        '阈值作用于 `Z=|测量值−正常基准|/尺度`，不是直接把2当成2mm；距离的冻结训练基准约999.995mm、尺度约1.007mm。每个测试的两种方法共享同一基准和尺度。深网仍使用4个因果残差块、膨胀率1/2/4/8及时间注意力，预测下一帧残差；本次复用合成权重、不重训、不更新生产固件。','',
        '## 2. 双方法对比','',
        '**以下为合成距离情景，不是data/1124的识别率。** 标签来自生成器预设注入区间，先落盘冻结，再进行两种方法预测。保留两个情景及所有5个种子，共40次仿真。真实录制每文件一个实际异常的约束，不用于把合成情景冒充成真实标注。','',
        '![双方法对比](figures_v2/01_comparison.png)','',
        '| 调度 | 工况 | 方法 | P % | R % | F1 % | 读取次数 |','|---|---|---|---:|---:|---:|---:|']
    for r in rows:
        lines.append('| '+' | '.join(['共同1秒' if r['schedule']=='common' else '自主调度','幅值偏离' if r['scenario']=='level' else '时序变化','固定阈值' if r['method']=='fixed_threshold' else '深度学习',*[f'{float(r[k])*100:.1f}' for k in ['precision','recall','f1']],f"{float(r['reads']):.1f}"])+' |')
    lines+=['',
        '共同1秒观测的时序情景：固定阈值F1约27.5%，深度学习约58.3%；自主调度时分别约33.8%、37.3%。幅值已经明显超限时，固定阈值更好，这部分结果同样保留。图中柱为5次均值，误差线为最小—最大值，不是置信区间。','',
        '读取次数只表示这组虚拟结果轮询调度，不代表整机耗电、LoRa流量或传感器内部ADC采样量。','',
        '## 3. 如何讲清楚时序模型的作用','',
        '![时序识别过程](figures_v2/02_temporal_timeline.png)','',
        '> 固定阈值看当前测量值偏离正常值有多大。深度学习还根据历史预测下一帧：即使数值幅度相近，节奏突然加快也可能出现较大的预测误差。这组预设情景用来演示这个差别；它不能证明模型在所有真实工况中都更好。','',
        '## 4. 真实数据的使用范围','',
        '原始CSV未改动。已为每个真实文件建立最多一个候选异常类型的登记表：能从曲线推断的写候选，不能可靠区分的留空；尚未确认的类型和起止时间不当作故障真值计算F1。传感器的其他同步变化可作为操作的伴随响应，不自动增加异常类别。','',
        '已接收节点列表、有效字段、距离无效哨兵、温湿度复用字段、时钟回退和数据空档处理，详见[真实录制核查](recording_review.md)。','',
        '## 5. 复现与结果位置','',
        '安装项目 `requirements-training.txt` 后，从项目根目录运行（绘图使用Windows微软雅黑）：','',
        '```powershell',r'python docs\teaching_model_demo\run_demo.py',r'python docs\teaching_model_demo\render_demo.py',r'python docs\teaching_model_demo\inspect_recordings.py',r'python docs\teaching_model_demo\plot_recordings.py',r'python docs\teaching_model_demo\summarize_recordings.py',r'python docs\teaching_model_demo\validate_demo.py','```','',
        '- `results_v2/protocol.json`：参数、独立验证来源、数据标签规则及哈希。','- `results_v2/metrics_runs.csv` / `summary.csv`：40次运行与8组平均结果。','- `results_v2/condition_*.csv`：合成输入及预设标签，每行带合成来源字段。','- `file_anomaly_manifest.json`：真实文件的候选单一类型与待确认状态。','- `recording_inventory.json`：只按实际收到的节点与有效传感器统计。','- `validation_v2.json`：标签独立性、指标重算及真实文件保护检查。','',
        '本页使用v2目录，旧结果文件保留，避免覆盖历史实验。原始录制的训练见[真实训练报告](../recorded_1124_comparison/README.md)，控制器回灌见[C++ SIL报告](../sil_1124_comparison/README.md)。','']
    (ROOT/'README.md').write_text('\n'.join(lines),encoding='utf-8');print('Rendered two-method v2 report and figures')
if __name__=='__main__':main()
