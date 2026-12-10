"""Render standalone scientific figures and a Chinese evidence report."""
from pathlib import Path
import csv,json,os
os.environ.setdefault('MPLCONFIGDIR',str(Path(__file__).resolve().parent/'.mplcache'))
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.patches import FancyBboxPatch,FancyArrowPatch

ROOT=Path(__file__).resolve().parent;OUT=ROOT/'results';FIG=ROOT/'figures'
FONT=Path('C:/Windows/Fonts/msyh.ttc')
if FONT.exists():
    from matplotlib import font_manager
    font_manager.fontManager.addfont(str(FONT))
    plt.rcParams['font.family']=FontProperties(fname=str(FONT)).get_name()
plt.rcParams.update({'axes.unicode_minus':False,'svg.fonttype':'path','font.size':11,
    'axes.spines.top':False,'axes.spines.right':False,'figure.facecolor':'#f8fafc',
    'axes.facecolor':'white','savefig.facecolor':'#f8fafc'})
NAMES={'fixed_hysteresis':'固定阈值＋滞回','fixed_change':'固定阈值＋变化量',
       'adaptive_no_predictor':'自适应策略（无神经预测）','dual_timescale':'双时间尺度模型＋自适应策略'}
SHORT=['固定阈值','阈值＋变化量','无神经预测','双时间尺度模型']
COLORS=['#64748b','#b59655','#16a085','#3269bf'];SENSORS=['振动','距离','倾角']

def save(fig,name):
    fig.savefig(FIG/f'{name}.png',dpi=180,bbox_inches='tight')
    fig.savefig(FIG/f'{name}.svg',bbox_inches='tight');plt.close(fig)

def architecture():
    fig,ax=plt.subplots(figsize=(18,11));ax.set(xlim=(0,18),ylim=(0,11));ax.axis('off')
    def box(x,y,w,h,text,color='#e8f0fb',size=11):
        ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle='round,pad=.10,rounding_size=.12',fc=color,ec='#b4c2d3',lw=1))
        ax.text(x+w/2,y+h/2,text,ha='center',va='center',fontsize=size,linespacing=1.65)
    def arrow(a,b,label=None):
        ax.add_patch(FancyArrowPatch(a,b,arrowstyle='-|>',mutation_scale=14,color='#475569',lw=1.3))
        if label:ax.text((a[0]+b[0])/2,(a[1]+b[1])/2+.10,label,ha='center',fontsize=9,color='#475569')
    ax.text(.2,10.65,'当前实现：双时间尺度门控残差预测＋受保护在线更新',fontsize=21,weight='bold')
    ax.text(.2,10.18,'每台传感器独立建模；不是将 15 个节点、温湿度等全部拼接的跨模态融合网络',fontsize=12,color='#536174')
    box(.2,7.6,3.2,1.8,'测量结果 x(t)\n振动：Vxyz、Dxyz、可信频率\n共 7 维；距离：1 维\n倾角：Roll / Pitch，共 2 维','#eef2f7',10)
    box(4,7.6,3.1,1.8,'唯一正常基准（固定）\nzₜ = (xₜ − median) / scale\nscale = max(MAD / 0.6745, 下限)\n切档不重建；恢复后继续使用',size=10)
    arrow((3.4,8.5),(4,8.5))
    box(7.8,7.8,3.1,1.4,'正常偏离支路\nBₜ = max |zₜ|','#fff0d5')
    arrow((7.1,8.7),(7.8,8.7))
    box(.2,5,3.2,1.7,'历史输入（避免偷看当前值）\n上一帧 zₜ₋₁ ＋ 实际 Δt\n历史 z 限幅 ±8\n分支输入补零到 15 维',size=10)
    arrow((5.55,7.6),(1.8,6.7))
    box(4,5.8,3.1,1.05,'快分支：EMA τ = 1 s\n15 → tanh → 8 维')
    box(4,4.25,3.1,1.05,'慢分支：EMA τ = 60 s\n15 → tanh → 8 维')
    arrow((3.4,6),(4,6.2));arrow((3.4,5.4),(4,4.8))
    box(7.8,4.5,3.1,2.05,'逐通道可学习门控\ng = sigmoid(a⊙f + b⊙s + c)\nu = g⊙f + (1−g)⊙s\nh = [1, u₈, f₈, s₈]：25 维',size=10)
    arrow((7.1,6.3),(7.8,5.9));arrow((7.1,4.8),(7.8,5.0))
    box(11.6,4.5,2.7,2.05,'残差输出头 W\n25 → d 维\nδ = clip(W h, ±8)\n预测值 = 上一帧 + δ\n预测值再限幅到 ±8',size=10)
    arrow((10.9,5.5),(11.6,5.5))
    box(14.8,4.5,2.9,2.05,'预测误差\nEₜ = max |zₜ − ẑₜ|\n新颖度 Nₜ = max(Bₜ, Eₜ)\n正常基准仍参与每次判断','#fff0d5',10)
    arrow((14.3,5.5),(14.8,5.5))
    ax.plot([10.9,11.2,11.2,15.2],[8.5,8.5,7.1,7.1],color='#475569',lw=1.3)
    arrow((15.2,7.1),(15.2,6.55))
    box(11.6,7.6,6.1,1.8,'决策与采集控制（模型之外的工程策略）\ng(Z) = max(0, Z−3.5) / [max(0, Z−3.5) + 6]\n风险：1 s EWMA；需求 d：上升 0.25 s / 下降 10 s\n轮询周期 = Tmin + (Tmax−Tmin)(1−d)²；另行选择 SR / 带宽','#e0f2eb',10)
    arrow((16.2,6.55),(16.2,7.6))
    box(.2,1.1,5.2,2.05,'电脑离线训练\n用录制的正常工况学习分支、门控与输出头\nHuber 损失＋梯度训练；导出 C++ 参数头\n当前正式 TrainedMonitor.h 尚无可信预训练权重','#eef2f7',11)
    box(6.2,1.1,5.2,2.05,'ESP32：受保护在线 RLS，仅更新输出头\n所有基准偏离及预测误差均 ≤ 6 才允许更新\n遗忘半衰期 6 h；向离线权重回拉时间常数 24 h\n切档首帧恢复上下文，不用于在线更新','#eef2f7',10)
    box(12.2,1.1,5.5,2.05,'断电保留\nNVS A/B 双槽＋CRC：正常基准、权重、协方差等\n初次就绪保存；脏状态每 15 min 保存／手动保存\n快慢 EMA 的瞬时状态不作为长期正常基准','#eef2f7',10)
    arrow((5.4,2.2),(6.2,2.2));arrow((11.4,2.2),(12.2,2.2))
    ax.text(.2,.45,'图据代码结构绘制；本次比较中的训练权重仅由合成数据产生，不部署到节点。',fontsize=11,color='#a64b16')
    # Portable text avoids unsupported Unicode subscript glyphs in YaHei.
    for label in ax.texts:
        value=label.get_text()
        for old,new in [('ẑₜ','z_pred(t)'),('zₜ₋₁','z(t-1)'),('xₜ','x(t)'),('zₜ','z(t)'),('Bₜ','B(t)'),('Eₜ','E(t)'),('Nₜ','N(t)'),('u₈','u8'),('f₈','f8'),('s₈','s8')]:value=value.replace(old,new)
        label.set_text(value)
    save(fig,'01_architecture')

def charts(primary,budget):
    methods=list(NAMES)
    fig,axs=plt.subplots(1,3,figsize=(16,5.3),sharey=True)
    for sensor,ax in enumerate(axs):
        for j,method in enumerate(methods):
            row=next(r for r in primary if r['sensor']==sensor and r['method']==method)
            ax.bar(np.arange(3)+(j-1.5)*.19,[100*row[k] for k in ['precision','recall','f1']],width=.18,color=COLORS[j],label=SHORT[j])
        ax.set(title=SENSORS[sensor],xticks=range(3),xticklabels=['精准率 P','时段召回率 R','时段 F1'],ylim=(0,105));ax.grid(axis='y',alpha=.15);ax.set_axisbelow(True)
    axs[0].set_ylabel('百分比（%）');fig.suptitle('合成仿真／非实机结果：同一工况下的异常时段识别',fontsize=17)
    fig.legend(*axs[0].get_legend_handles_labels(),loc='lower center',ncol=4,bbox_to_anchor=(.5,-.01))
    fig.tight_layout(rect=[0,.08,1,.91]);save(fig,'02_detection')
    fig,axs=plt.subplots(1,3,figsize=(16,5.4))
    for sensor,ax in enumerate(axs):
        for j,method in enumerate(methods):
            row=next(r for r in primary if r['sensor']==sensor and r['method']==method)
            ax.scatter(row['reads'],row['f1']*100,s=95,c=COLORS[j],marker=['o','s','^','D'][j],label=SHORT[j])
            ax.annotate(f"{row['reads']:.0f}次",(row['reads'],row['f1']*100),xytext=(4,9 if j in (0,2) else -18),textcoords='offset points',fontsize=9)
        maximum=max(r['reads'] for r in primary if r['sensor']==sensor)
        ax.set(title=SENSORS[sensor],xlabel='600 s 内读取测量结果次数',ylabel='时段 F1（%）',ylim=(65,100),xlim=(0,maximum*1.25));ax.grid(alpha=.2)
    fig.suptitle('合成仿真／非实机结果：读取负担与识别效果的权衡',fontsize=17)
    fig.legend(*axs[0].get_legend_handles_labels(),loc='lower center',ncol=4);fig.tight_layout(rect=[0,.09,1,.91]);save(fig,'03_tradeoff')
    fig,axs=plt.subplots(2,3,figsize=(16,8.4))
    selected=['fixed_hysteresis','adaptive_no_predictor','dual_timescale'];labels=['预算内固定阈值','无神经预测','双时间尺度模型']
    for sensor in range(3):
        rows=[next(r for r in budget if r['sensor']==sensor and r['method']==m) for m in selected]
        for k,key in enumerate(['f1','reads']):
            vals=[r[key]*(100 if k==0 else 1) for r in rows];ax=axs[k,sensor]
            ax.bar(range(3),vals,color=[COLORS[0],COLORS[2],COLORS[3]])
            ax.set(xticks=range(3),xticklabels=labels,title=SENSORS[sensor] if k==0 else '',ylabel='时段 F1（%）' if k==0 else '读取次数 / 600 s',ylim=(0,max(vals)*1.18))
            for i,v in enumerate(vals):ax.text(i,v+max(vals)*.025,f'{v:.1f}',ha='center',fontsize=10)
            ax.grid(axis='y',alpha=.15);ax.set_axisbelow(True)
    fig.suptitle('合成仿真／非实机结果：读取预算约束下的探索性补充（新种子 201–205）',fontsize=16)
    fig.text(.5,.015,'约束是“读取次数 ≤ 验证集模型预算×1.05”，不是次数完全相等；最优基线退化为慢速固定周期。',ha='center',fontsize=10,color='#8a451b')
    fig.tight_layout(rect=[0,.05,1,.94]);save(fig,'04_budget')
    latent=np.genfromtxt(OUT/'condition_sensor0_seed101.csv',delimiter=',',names=True,encoding='utf-8-sig')
    fig,axs=plt.subplots(5,1,figsize=(16,12),sharex=True)
    for ax in axs:
        for a,b in [(60,80),(120,145),(200,245),(300,340),(400,402),(470,500)]:ax.axvspan(a,b,color='#f0ab6f',alpha=.24)
        ax.grid(alpha=.15)
    axs[0].plot(latent['t_s'],latent['x0'],lw=.7,color='#64748b');axs[0].set_ylabel('振速 X\n(mm/s)')
    axs[1].plot(latent['t_s'],latent['x6'],color='#64748b',lw=.8);axs[1].set_ylabel('假定可信频率\n(Hz)')
    for j,m in [(0,'fixed_hysteresis'),(2,'adaptive_no_predictor'),(3,'dual_timescale')]:
        tr=np.genfromtxt(OUT/f'trace_s0_{m}.csv',delimiter=',',names=True,dtype=None,encoding='utf-8-sig')
        alarms=np.array([str(v).lower()=='true' for v in tr['alarm']],int)
        axs[2].step(tr['t'],alarms+j/2,where='post',color=COLORS[j],label=SHORT[j],lw=1)
        axs[3].step(tr['t'],tr['interval_s'],where='post',color=COLORS[j],lw=1,label=SHORT[j])
        axs[4].step(tr['t'],tr['setting_hz'],where='post',color=COLORS[j],lw=1)
    axs[2].set(ylabel='报警轨迹\n（纵向错开）',yticks=[]);axs[2].legend(loc='upper left',ncol=3)
    axs[3].set_ylabel('结果轮询周期\n(s)');axs[4].set(ylabel='名义 SR 指令\n(Hz)',xlabel='时间 (s)',yscale='log',xlim=(0,600))
    fig.suptitle('合成仿真／非实机结果：同一振动输入的完整轨迹（测试种子 101）',fontsize=17)
    fig.text(.5,.015,'橙色：人工注入的异常区间。名义 SR 仅展示设置选择；未模拟原始波形、带宽、稳定等待与高频探测。',ha='center',fontsize=10,color='#8a451b')
    fig.tight_layout(rect=[0,.04,1,.95]);save(fig,'05_timeline')

def report(primary,budget,source):
    lines=['# 模型结构与固定阈值策略对比（15 节点项目）','',
    '> 生成日期：2026-12-01。数据性质：合成测量结果仿真，不是现场数据，也不是实机功耗测试。', '',
    '**目前不能给出“模型在检出率、精准率、能耗上全面优于固定阈值”的结论。** 本次实际运行表明：主对比中模型读取次数较少，但异常时段 F1 更低；移除神经预测后结果接近。读取预算约束的补充实验中，固定阈值仍有更高的时段 F1，模型对部分短事件的事件检出更好。以下保留完整结果，不挑选有利指标。','',
    '## 1. 模型结构框架图','', '![模型结构](figures/01_architecture.png)','',
    '[矢量版结构图](figures/01_architecture.svg) 可用于汇报排版。','',
    '### 1.1 实际输入、时序和融合位置','',
    '每台传感器分别建模：振动输入为三轴振速、三轴位移和最高可信轴频率，共 7 维；距离为 1 维；倾角 Roll/Pitch 为 2 维。温湿度、漏水不属于此预测网络。这里的门控融合是同一传感器快慢时间尺度特征融合，尚不是温度、湿度、距离、振动、倾角之间的跨模态网络。','',
    '正常基准取正常训练段的逐维中位数，噪声尺度取 `max(MAD/0.6745, 物理下限)`，标准化为 `z=(x-reference)/scale`。在线冷启动的正常样本校准与离线导入是两条初始化路径。本次仿真采用离线正常段，直接从已就绪状态开始；不覆盖 64 帧建基准、启动探测和配置稳定全过程。基准独立于测量档位，切档不能把异常重学为正常。','',
    '预测当前帧时，只使用上一帧的标准化结果和真实时间间隔。快慢 EMA 的时间常数分别为 1 s、60 s；每条分支把 7 个平滑量、7 个创新量和 1 个时间间隔量组成 15 维输入，低维传感器补零。经 8 维 tanh 编码，门控得到 8 维融合特征，再与两个分支及常数项拼成 25 维。输出头预测下一帧相对上一帧的残差；加回上一帧得到预测值。','',
    '### 1.2 学习、异常判断与控制是不同部分','',
    '- 电脑离线训练分支、门控和输出头；ESP32 只对输出头做受保护的 RLS 更新。正常偏离及预测误差均不超过 6 个尺度才允许更新；切档后恢复上下文的首帧不更新。遗忘半衰期为 6 h，向离线头回拉时间常数为 24 h。','- 正常偏离 `B=max|z|`，预测误差 `E=max|z−预测|`，新颖度 `N=max(B,E)`。固定基准支路一直存在，预测器不能通过学会异常而取消正常偏离。','- `g(Z)=max(0,Z−3.5)/(max(0,Z−3.5)+6)`。风险用 1 s EWMA；需求 d 由新颖度与帧间变化共同产生，上升时间常数 0.25 s、下降 10 s。','- 轮询周期 `Tmin+(Tmax−Tmin)(1−d)²`；振动 250–1000 ms、距离 100–3000 ms、倾角 50–3000 ms。这是读取测量结果的周期，不是传感器内部 ADC 的 SR。振动内部 SR 与倾角滤波带宽由另一个有冷却时间的控制器选择。','- NVS A/B 双槽与 CRC 保存唯一正常基准、输出权重和 RLS 协方差等，初次就绪及脏状态间隔 15 min 保存；可以手动保存。快慢 EMA 的瞬时上下文不等于正常基准。','',
    '**当前正式 `include/TrainedMonitor.h` 返回 nullptr，未部署可信数据训练的权重。** 本实验用合成正常段训练的 JSON 仅用于测试；全部标记 `synthetic=true`、`deployment_approved=false`，没有覆盖正式参数头或固件。','',
    '## 2. 比较方法与公平性','',
    '| 方法 | 异常证据 | 读取周期控制 | 用途 |','|---|---|---|---|',
    '| 固定阈值＋滞回 | 最大标准化正常偏离 | 慢/中/快三档，阈值触发升档，滞回降档 | 普通工程基线 |',
    '| 固定阈值＋变化量 | 正常偏离与相邻帧变化取较大值 | 同上 | 避免只比较过弱的单阈值 |',
    '| 自适应策略，无神经预测 | 正常偏离与上一帧持值预测误差 | 与模型相同的连续周期控制 | 消融：判断收益来自控制器还是神经模型 |',
    '| 双时间尺度模型＋策略 | 正常偏离与神经残差预测误差 | 当前模型的连续周期控制 | 待评估方案 |','',
    '四种方法共享同一潜在输入和标签、相同训练正常基准/尺度及传感器允许的周期范围，但各自按策略选择观测时刻。不是把不同工况的数据分别分配给模型和基线。固定阈值也获得正常尺度，比较的是模型增益，不把基线故意设成未校准。','',
    '正常信号由相关噪声和低频缓慢波动组成；另有标为正常的孤立传感器毛刺。每段 600 s 注入 6 类事件：阶跃、弱交替偏移、缓升、持续偏移、2 s 短事件，以及振动 20→400 Hz / 其他传感器偏移。标签是人为定义的异常区间，不是经过专家确认的设备故障。缓升起点即标异常也会让检测阈值尚未达到的部分计为漏检。','',
    '| 数据用途 | 种子 / 时长 |','|---|---|',
    '| 合成正常训练 | 11、12；每类传感器 2×600 s，0.5 s 训练采样 |',
    '| 正常训练轮次选择 | 21；最多 12 轮，按正常预测 MAE 选择 |',
    '| 控制器参数选择 | 31、32；仅验证集选参数 |',
    '| 主测试 | 101–105；每类传感器 5×600 s |',
    '| 探索性预算补充测试 | 新种子 201–205；每类 5×600 s |','',
    '固定阈值搜索高阈值 2.5/3.5/4.5/5.5、连续确认 1/2 帧、保持 0/5 s；低阈值为高阈值×0.6。周期三档为 Tmax、(Tmin+Tmax)/2、Tmin。模型及消融搜索风险报警阈值 0.03/0.06/0.10/0.15/0.25。按验证集 F1 选取，主测试不再调参。控制器报警阈值只服务本次比较，不能当作已部署网页报警配置。完整选择见 `results/selected_validation_configs.json`。','',
    '## 3. 主测试数据','',
    '以下均为五个测试种子的算术平均；P/R/F1 基于 0.05 s 时间网格，把每次读取后的报警状态保持到下一次读取。不是按各方法自己的读取点计分，因此不会因读取次数不同直接改变分母。','',
    '| 传感器 | 方法 | 精准率 P % | 时段召回率 R % | 时段 F1 % | 事件检出率 % | 已检出事件延迟中位数 s¹ | 读取次数 / 600 s |','|---|---|---:|---:|---:|---:|---:|---:|']
    for sensor in range(3):
        for method in NAMES:
            r=next(r for r in primary if r['sensor']==sensor and r['method']==method)
            lines.append(f"| {SENSORS[sensor]} | {NAMES[method]} | {r['precision']*100:.1f} | {r['recall']*100:.1f} | {r['f1']*100:.1f} | {r['event_recall']*100:.1f} | {r['median_delay_s']:.2f} | {r['reads']:.1f} |")
    lines+=['','¹ 先逐运行计算已检出事件的延迟中位数，再对五次运行取平均；漏检不纳入延迟，必须结合事件检出率阅读。','',
        '![识别效果](figures/02_detection.png)','','![读取与识别权衡](figures/03_tradeoff.png)','',
        '### 3.1 可以得出的结论','']
    for sensor in range(3):
        a=next(r for r in primary if r['sensor']==sensor and r['method']=='fixed_hysteresis');b=next(r for r in primary if r['sensor']==sensor and r['method']=='dual_timescale')
        lines.append(f"- {SENSORS[sensor]}：相对主测试固定阈值，模型读取次数减少 {(1-b['reads']/a['reads'])*100:.1f}%，同时 F1 降低 {(a['f1']-b['f1'])*100:.1f} 个百分点。")
    lines+=['','“读取少”与“检测准”存在明显权衡。无神经预测的自适应策略与完整模型读取次数几乎相同，而且 F1 接近或更高，因此当前结果不能把读取负担的减少归功于神经分支。主测试振动/距离的事件检出率可达到 100%，但时段召回率只有约七成：碰到一次事件，与持续正确标出整个异常时段，是不同要求。','',
        '### 3.2 为什么当前模型没有显示优势','',
        '这是从公式和轨迹作出的解释，而不是新的实测结果：固定阈值在验证集选择了 2.5 个尺度，而当前模型 g 的死区为 3.5 个尺度；仅靠正常偏离支路，2.8 个尺度的弱事件不会产生风险。模型还经过 1 s 风险平滑，因此进入和退出异常均有滞后。','',
        '即使正常偏离已经达到 6 个尺度，若帧间变化不再更大，稳态需求也只有 g(6)=0.294，振动轮询约 624 ms；4 个尺度时需求约 0.077，周期约 889 ms。普通固定阈值超过高阈值就直接进入 250 ms 档，因此本次模型少读取很大程度上来自控制曲线与阈值选择。不能将这部分差异称为神经预测架构的贡献。','',
        '合成正常序列只是相关噪声与缓慢波动，不代表真实结构的长期动力学；复杂网络未必比正常偏离阈值更适合它。并且 max(B,E) 保留了固定正常基准的贡献，较大的绝对偏离本来就能由基线直接检出。若要证实预测器价值，应在真实数据中检查“正常范围内但时间关系异常”等情形，并做同一控制器下的消融，不宜先假定一定获益。','',
        '## 4. 读取预算约束补充','',
        '看到主结果后追加的探索性分析，不冒充预先约定的主实验。固定阈值允许“报警阈值”和“升档阈值”独立，升档阈值再搜索 2.5/3.5/4.5/5.5/7/9/12/1000；约束验证集读取数不超过模型的 1.05 倍，再最大化验证 F1。模型不重新调参，新测试种子 201–205 未用于选择。','',
        '**这是预算上限约束，不是严格相等的读取次数。** 选中的升档阈值为 1000，实际退化成振动每 1 s、距离/倾角每 3 s 的慢速固定周期，报警仍按 2.5 阈值。它适合作为“少读取是否必须用模型”的诊断，不能称为真正进行了三档切换的对手。','',
        '| 传感器 | 方案 | 时段 F1 % | 事件检出率 % | 读取次数 / 600 s |','|---|---|---:|---:|---:|']
    for sensor in range(3):
        for method in ['fixed_hysteresis','adaptive_no_predictor','dual_timescale']:
            r=next(r for r in budget if r['sensor']==sensor and r['method']==method)
            lines.append(f"| {SENSORS[sensor]} | {NAMES[method]} | {r['f1']*100:.1f} | {r['event_recall']*100:.1f} | {r['reads']:.1f} |")
    lines+=['','![预算约束补充](figures/04_budget.png)','',
        '预算内固定阈值的时段 F1 仍更高，且读取更少；距离和倾角的事件检出率则为 83.3%，低于模型。说明短事件覆盖与长时段分类之间存在差别，也说明不能只挑一个指标宣称整体领先。事件起点是固定时间表，可能与 1 s/3 s 周期对齐，从而产生 0 s 延迟等乐观现象；真实实验必须随机化事件相位。','',
        '## 5. 同一工况轨迹和切档含义','',
        '![完整振动轨迹](figures/05_timeline.png)','',
        '第一行三轴振速中的 X 轴变化；第二行假定已经可靠确认的频率；第三行报警；第四行读取测量结果的周期；第五行名义 SR 指令。输入条件 CSV、各策略读取时间、需求 d、风险、周期与名义设置均已导出，可逐点追溯。','',
        '名义振动 SR 使用覆盖目标频带及约 8f 裕量的选择逻辑，并有升档 1 s / 降档 30 s 的冷却；倾角名义带宽为 5/20/98 Hz，升档 3 s、降档 60 s。**本次没有让 SR/滤波带宽影响测量值**，也没模拟等待稳定、覆盖外频率的发现和高频探测。因此这条曲线只是“可信频率已知时会下发什么设置”的示意，不是对实际 400 Hz 测量准确度的证明。','',
        '`interval_changes` 是结果轮询周期数值的变化次数，不能称作写寄存器的切档次数；`setting_changes` 才是简化控制器的名义设置变化次数，仍不代表实机成功写入。','',
        '## 6. 效率与能耗：已知量和缺失量','',
        '| 指标 | 目前可报告 | 目前不能据此断言 |','|---|---|---|',
        '| 结果读取次数 | 本次仿真的计数 | 传感器 ADC 采样数、焦耳、整机续航 |',
        '| 名义 SR / 带宽切换次数 | 简化控制器计数 | Modbus 写入成功率、切档稳定时间与实测精度 |',
        '| `mac_proxy` | Python 路径中网络与 RLS 的乘加数量代理 | 完整 CPU 指令、ESP32 推理耗时、与阈值方法的总算力倍数 |',
        '| LoRa | 试验假设各方法均固定每 1 s 上报 | 本次不存在已测得的通信节能 |',
        '| 断电保存 | 已有 NVS 机制的代码 | 长期闪存寿命、实机掉电恢复验证 |','',
        '固定阈值的 mac_proxy=0 只是没有神经网络和矩阵 RLS 操作，不是 CPU 零开销。SR 保持连续运行时，少读取 RS485 不一定降低传感器本体功耗；多做推理也可能抵消总线节省。需要电流电压仪器测量才能比较能量。','',
        '实测建议分开测节点供电与传感器供电，导出 `energy_measurement_template.csv` 所示列。对实际不等间隔时间戳用梯形积分 `E=Σ[(VᵢIᵢ+Vᵢ₊₁Iᵢ₊₁)/2]×(tᵢ₊₁−tᵢ)`，单位 J；平均功率 E/T，另报每个正确检出事件的能耗，必须同时列出漏检。模板为空，不含虚构电流。','',
        '## 7. 证据边界与正式实验方案','',
        '本次仅验证方法比较脚本可运行、图表可追溯、训练与测试隔离。测量结果级仿真没有原始波形混叠、频率估计误差、滤波动态、传感器安装误差、串口重试、LoRa 丢包、启动重校准和长时间概念漂移；600 s 试验也不能证明 6 h 遗忘、24 h 回拉或长期监测有效。','',
        '主结果中的种子 bootstrap 区间只反映同一人工生成器下的变化，不是现场统计置信区间。Python 编码器与实际训练器前向的一步隐藏特征误差已检查；没有执行 ESP32/C++ 完整策略逐帧一致性验证。因此本报告不能替代固件回放与实机实验。','',
        '正式实验应按以下顺序补齐：','',
        '1. 用可控激振器/信号参考建立振动的真实频率与幅值标签；距离用固定位置阶跃，倾角用可量测角度台。记录正常安装状态、缓变、短异常、持续异常、频率跨档与干扰，区分设备异常和传感器故障。','2. 长期正常录制按“日期/运行批次/设备”分割训练、验证、测试，不能随机打散相邻帧；训练只使用确认正常段。测试设备、幅值和频率不能只重复训练条件。数据目录里的演示数值不作为真实效果证据。','3. 三种方案至少比较固定阈值＋滞回、无神经预测消融、完整模型；以验证集给各方法同等调参机会，冻结参数后上测试。既做相同允许周期的比较，也做匹配读取/能量预算的 Pareto 比较。','4. 同一台架重复同一工况并随机轮换策略顺序；随机事件起点相对于读取周期的相位。日志回放用于算法对照，硬件台架用于验证主动切档确实改变测量质量，二者分别报告。','5. 保留逐帧真值与状态、设备时钟、SR/MODE/带宽实际读回、有效频带、稳定/探测标记、正常基准、预测误差、风险、d、在线更新次数、NVS 状态和真实电流。','6. 报告 P/R/F1、事件检出率、短事件漏检、误报次数/正常小时、含漏检约束的延迟、读取/寄存器写入/LoRa 次数、ESP32 推理耗时和峰值 RAM、能量及平均功率。按运行批次给区间，保留失败工况。','7. 单独做至少数天/数周的漂移与断电实验，比较冻结模型和受保护在线学习，确认异常不会写进正常基准、误学异常或断电丢失权重。','',
        '## 8. 复现与文件索引','',
        '在项目根目录使用 Python 3.11 或可安装下列依赖的兼容版本。建议独立虚拟环境；本次运行版本 Python 3.11.7、NumPy 2.4.6、Matplotlib 3.11.2。','',
        '```powershell','python -m venv .venv-comparison',r'.\.venv-comparison\Scripts\python.exe -m pip install -r docs\model_comparison\requirements.txt',r'.\.venv-comparison\Scripts\python.exe docs\model_comparison\compare_monitor.py',r'.\.venv-comparison\Scripts\python.exe docs\model_comparison\matched_budget.py',r'.\.venv-comparison\Scripts\python.exe docs\model_comparison\verify_results.py',r'.\.venv-comparison\Scripts\python.exe docs\model_comparison\render_report.py','```','',
        'Windows 默认使用微软雅黑生成中文图，其他系统需安装中文字体或修改绘图脚本字体设置。结果目录会被重新生成。脚本只在本文件夹写入，不改正式模型头文件。','',
        '| 文件 | 内容 |','|---|---|','| `figures/01_architecture.png/.svg` | 当前代码结构 |','| `figures/02_detection.*` | 精准率、召回率、F1 |','| `figures/03_tradeoff.*` | 读取与 F1 权衡 |','| `figures/04_budget.*` | 预算约束探索性补充 |','| `figures/05_timeline.*` | 同工况逐段轨迹 |','| `results/metrics_runs.csv` | 主测试 60 条运行结果与混淆计数 |','| `results/metrics_summary.csv` | 12 组均值及部分指标区间 |','| `results/matched_budget_runs.csv` | 补充测试 45 条运行结果 |','| `results/condition_*.csv`、`trace_*.csv` | 统一输入、标签和策略轨迹 |','| `results/synthetic_model_*.json` | 仅用于仿真的权重与正常尺度 |','| `results/summary.json` | 来源代码 SHA256 与编码器检查 |','| `results/verification.json` | 结果一致性检查 |','| `energy_measurement_template.csv` | 实测能耗空模板 |','',
        '模型来源代码快照哈希（重新运行前可核对）：','', '```json',json.dumps(source['source_sha256'],ensure_ascii=False,indent=2),'```','',
        '给老师讲解可直接表述：“我们已经把双时间尺度预测、受保护在线更新和断电保存串起来，并建立了可复现的阈值基线与消融比较。当前合成结果显示采集策略可以降低读取负担，但没有证明神经模型提高整体识别效果；下一步依据真实台架数据验证和改进模型，不把仿真当成实测成果。”','']
    (ROOT/'README.md').write_text('\n'.join(lines),encoding='utf-8')
    template=ROOT/'energy_measurement_template.csv'
    if not template.exists():template.write_text('run_id,method,rail,t_s,voltage_V,current_A,truth_event,alarm,sr_Hz,bandwidth_Hz\n',encoding='utf-8-sig')

def main():
    FIG.mkdir(exist_ok=True);source=json.loads((OUT/'summary.json').read_text(encoding='utf-8'))
    primary=source['results'];budget=json.loads((OUT/'matched_budget_summary.json').read_text(encoding='utf-8'))['results']
    architecture();charts(primary,budget);report(primary,budget,source)
    print('Rendered 5 PNG + 5 SVG figures and README.md')
if __name__=='__main__':main()
