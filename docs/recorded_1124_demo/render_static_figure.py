"""Single academic-style recorded-data figure; no animated primary presentation."""
from pathlib import Path
import csv,json,os
import numpy as np
ROOT=Path(__file__).resolve().parent;OUT=ROOT/'results_static';FIG=ROOT/'figures_static'
os.environ.setdefault('MPLCONFIGDIR',str(ROOT/'.mplcache'))
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import Patch
for font in ['C:/Windows/Fonts/simsun.ttc','C:/Windows/Fonts/times.ttf']:font_manager.fontManager.addfont(font)
plt.rcParams.update({'font.family':['Times New Roman','SimSun'],'font.size':10,'axes.unicode_minus':False,
    'axes.linewidth':.7,'xtick.direction':'in','ytick.direction':'in','xtick.major.width':.7,'ytick.major.width':.7,
    'pdf.fonttype':42,'ps.fonttype':42,'svg.fonttype':'path'})
def read(p):
    with p.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def main():
    FIG.mkdir(exist_ok=True);runs=read(OUT/'metrics_runs.csv');summary=read(OUT/'summary.csv')
    kinds={'tilt':'倾角','vibration6':'振动V/D','distance':'距离'}
    variants=['fixed_z3p5','fixed_z6','deep_online'];names=['固定阈值 (H=3.5)','固定阈值 (H=6.0)','深度学习']
    colors=['#e0e0e0','#9b9b9b','#6b8ba4'];hatches=['','///','']
    fig,axes=plt.subplots(2,3,figsize=(10.5,6.2))
    max_loss=max(100*(1-float(r['high_unique_coverage'])) for r in runs if r['plant']=='zoh' and r['service_ms']=='0' and float(r['high_cut'])==.2)
    for col,(kind,title) in enumerate(kinds.items()):
        for line in [0,1]:
            ax=axes[line,col];values=[];mins=[];maxs=[]
            for variant in variants:
                group=[r for r in runs if (r['kind'],r['variant'],r['plant'],r['service_ms'],float(r['high_cut']))==(kind,variant,'zoh','0',.2)]
                x=np.array([float(r['reads']) if line==0 else 100*(1-float(r['high_unique_coverage'])) for r in group]);values.append(x.mean());mins.append(x.min());maxs.append(x.max())
            error=[np.array(values)-mins,np.array(maxs)-values]
            bars=ax.bar(range(3),values,width=.58,color=colors,edgecolor='#333333',linewidth=.6,yerr=error,capsize=3,error_kw={'elinewidth':.8,'capthick':.8,'ecolor':'#333333'},zorder=3)
            for i,bar in enumerate(bars):bar.set_hatch(hatches[i])
            top=max(maxs)*1.23 if line==0 else max_loss*1.25
            for i,value in enumerate(values):ax.text(i,maxs[i]+top*.035,f'{value:.1f}' if line==0 else f'{value:.2f}',ha='center',va='bottom',fontsize=9)
            ax.set(xticks=range(3),xticklabels=['H=3.5','H=6.0','深度学习'],ylim=(0,top),title=f"({chr(97+line*3+col)}) {title}")
            if col==0:ax.set_ylabel('读取次数' if line==0 else '高分源记录未覆盖比例 (%)')
            ax.grid(axis='y',color='#dedede',linewidth=.45,zorder=0);ax.set_axisbelow(True)
    fig.legend(handles=[Patch(facecolor=c,edgecolor='#333333',hatch=h,label=n,linewidth=.6) for c,h,n in zip(colors,hatches,names)],loc='upper center',bbox_to_anchor=(.5,1),ncol=3,frameon=False,handlelength=1.7,columnspacing=2.5)
    fig.text(.5,.015,'data/1124  ·  帧间保持  ·  服务时间 0 ms  ·  四相位均值，误差线表示最小–最大值',ha='center',fontsize=9)
    fig.subplots_adjust(left=.09,right=.985,bottom=.105,top=.88,wspace=.3,hspace=.38)
    for ext in ['png','svg','pdf']:fig.savefig(FIG/f'academic_comparison.{ext}',dpi=600,bbox_inches='tight',facecolor='white')
    plt.close(fig)
    # Export exactly what is shown, so the single figure remains auditable.
    plotted=[r for r in summary if r['plant']=='zoh' and r['service_ms']=='0']
    with (OUT/'figure_values.csv').open('w',encoding='utf-8-sig',newline='') as f:
        fields=['kind','variant','reads','high_unique_coverage','uncovered_high_source_pct'];w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
        for r in plotted:w.writerow({**{k:r[k] for k in fields[:-1]},'uncovered_high_source_pct':100*(1-float(r['high_unique_coverage']))})
    lines=['# data/1124：静态学术风格演示图','',
        '当前演示采用一张静态图，固定阈值新增 **H=6.0、低阈值3.6**；保留原H=3.5/2.1作为参照。深度学习的权重、唯一正常基准和在线更新规则保持不变。','',
        '![实际录制的采集成本与覆盖对比](figures_static/academic_comparison.png)','',
        '[PDF矢量版](figures_static/academic_comparison.pdf) · [SVG矢量版](figures_static/academic_comparison.svg) · [600dpi PNG](figures_static/academic_comparison.png)','',
        '**图注：** data/1124真实录制的C++控制器回灌。上排为读取次数，下排为高分源记录未覆盖比例，两者越低越好，但需要联合评估；原固定阈值、演示固定阈值、深度学习分别以浅灰、斜线灰和蓝灰表示。柱为0/250/500/750ms四种起始相位均值，误差线为最小–最大值，不是置信区间。采用帧间保持与0ms服务时间；高分始终按共同冻结基准g(B)≥0.2定义。','',
        '未覆盖比例＝100×(1−高分源行覆盖率)，同一源记录重复读取只算一次；它不是故障漏检率。读取次数中包含重复访问，不能直接当作新增测量量或实测能耗。','',
        '## 结果数值','',
        '| 输入 | 方法 | 读取次数 | 高分源行覆盖 % | 高分源行未覆盖 % |','|---|---|---:|---:|---:|']
    for kind in kinds:
        for variant,name in zip(variants,names):
            r=next(r for r in plotted if r['kind']==kind and r['variant']==variant);cov=float(r['high_unique_coverage'])*100
            lines.append(f"| {kinds[kind]} | {name} | {float(r['reads']):.2f} | {cov:.2f} | {100-cov:.2f} |")
    lines+=['',
        '提高固定阈值后，距离高分源行覆盖由99.18%降到98.63%；深度学习为99.32%，同时读取更少。倾角两组固定阈值结果仍基本一致，深网读取更少但未覆盖比例更高；振动的深网覆盖更高，但读取次数更多。当前数据展示的是这些取舍，不能据此声称所有传感器上神经网络都更优。','',
        '## 实验与参数说明','',
        'H=6.0是事后设定的演示参数，不是重新用独立验证集选出的最优工程阈值；原H=3.5主实验及历史结果保留。没有为了得到胜负修改录制值或异常标签。当前图只比较采集预算和参考高分覆盖，不计算缺少故障真值的准确率/F1。','',
        '本次实际执行144次C++回灌：3路输入×2种回灌方式×2种服务时间×4相位×3组方法；输出432行多高分阈值指标、36行均值。主图取帧间保持、0ms、参考阈值0.2子集。原3.5及深网共96条轨迹与此前结果匹配，除主机计时外输出保持一致。','',
        '数据仍采用原留出划分：11月24日15:46节点4的倾角和振动V/D、11月23日节点13的距离。三路测量输入不代表三类独立故障，仍遵守每真实文件一种实际异常的设定；没有将未出现的节点补成正常样本。温湿度、水浸未擅自套入当前深网。','',
        '## 复现与文件','',
        '沿用原训练依赖及SIL_CXX主机编译器。绘图使用宋体和Times New Roman。','',
        '```powershell',r'python docs\recorded_1124_demo\run_static_demo.py',r'python docs\recorded_1124_demo\validate_static_demo.py',r'python docs\recorded_1124_demo\render_static_figure.py','```','',
        '`results_static/metrics_runs.csv`保存全部结果，`figure_values.csv`保存主图数值，`static_validation.json`保存验证记录。PDF/SVG适合论文或PPT排版；PNG可直接插入汇报材料。','',
        '[历史真实回灌完整协议](recorded_sil_interactive_report.md) · [真实录制逐文件核查](../teaching_model_demo/recording_review.md)','']
    (ROOT/'README.md').write_text('\n'.join(lines),encoding='utf-8');print('Rendered ONE academic figure in PNG/PDF/SVG and static report')
if __name__=='__main__':main()
