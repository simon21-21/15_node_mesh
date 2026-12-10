"""Render all outcomes, including stronger baselines and unsuccessful ablations."""
from pathlib import Path
import json,sys
import numpy as np
from draw_network import plt,draw
from matplotlib import ticker
ROOT=Path(__file__).resolve().parent;OUT=ROOT/'results';FIG=ROOT/'figures'
METHODS=['fixed_hysteresis','fixed_change','adaptive_persistence','shallow','no_attention','deep_frozen','deep_online']
LABELS=['固定阈值＋滞回','固定阈值＋变化量','持值预测＋同一控制器','去掉时域卷积块','去掉时间注意力','深层网络（冻结）','深层网络＋在线更新']
COLORS=['#64748b','#ac8f4f','#9aa7b1','#43a69a','#9d83bf','#5096d0','#d76a52']
SENSORS=['振动','距离','倾角'];SUITES={'level':'幅值/频率偏离','temporal':'范围内时序异常'}

def save(fig,name):
    for suffix in ['png','svg']:fig.savefig(FIG/f'{name}.{suffix}',dpi=180,bbox_inches='tight',facecolor='white')
    plt.close(fig)

def row(rows,sensor,schedule,suite,method):
    return next(r for r in rows if (r['sensor'],r['schedule'],r['suite'],r['method'])==(sensor,schedule,suite,method))

def heatmaps(rows,schedule,name):
    fig,axs=plt.subplots(1,2,figsize=(14,6.2))
    for ax,suite in zip(axs,SUITES):
        matrix=np.array([[row(rows,sensor,schedule,suite,method)['f1']*100 for sensor in range(3)] for method in METHODS])
        im=ax.imshow(matrix,vmin=0,vmax=100,cmap='YlGnBu',aspect='auto')
        ax.set(xticks=range(3),xticklabels=SENSORS,yticks=range(7),yticklabels=LABELS,title=SUITES[suite])
        for i in range(7):
            for j in range(3):ax.text(j,i,f'{matrix[i,j]:.1f}',ha='center',va='center',color='white' if matrix[i,j]>65 else '#16314c',fontsize=11)
    fig.colorbar(im,ax=axs.ravel().tolist(),label='异常时段 F1（%）',fraction=.022,pad=.03)
    caption='各方法自主调整读取周期' if schedule=='adaptive' else '相同读取时刻：振动 0.5 s，距离/倾角 1 s'
    fig.suptitle('合成仿真／非实机结果 · '+caption,fontsize=16,y=1.01)
    fig.subplots_adjust(wspace=.95,right=.9);save(fig,name)

def details(rows):
    # P/R/F1 for the temporal suite with equal input observations.
    fig,axs=plt.subplots(1,3,figsize=(17,5.5),sharey=True)
    shown=['fixed_hysteresis','fixed_change','shallow','deep_online']
    for sensor,ax in enumerate(axs):
        for k,m in enumerate(shown):
            r=row(rows,sensor,'common','temporal',m);j=METHODS.index(m)
            ax.bar(np.arange(3)+(k-1.5)*.19,[r[a]*100 for a in ['precision','recall','f1']],width=.18,color=COLORS[j],label=LABELS[j])
        ax.set(title=SENSORS[sensor],xticks=range(3),xticklabels=['精准率 P','时段召回 R','时段 F1'],ylim=(0,105));ax.grid(axis='y',alpha=.15);ax.set_axisbelow(True)
    axs[0].set_ylabel('百分比（%）');fig.suptitle('合成仿真／非实机结果 · 相同观测时刻的范围内时序异常',fontsize=16)
    fig.legend(*axs[0].get_legend_handles_labels(),loc='lower center',ncol=4);fig.tight_layout(rect=[0,.08,1,.92]);save(fig,'04_precision_recall')
    # Acquisition count is explicitly a bus-read proxy, not energy.
    fig,axs=plt.subplots(2,3,figsize=(16,9))
    for sensor in range(3):
        for k,suite in enumerate(SUITES):
            ax=axs[k,sensor]
            for j,m in enumerate(METHODS):
                r=row(rows,sensor,'adaptive',suite,m)
                ax.scatter(r['reads'],r['f1']*100,color=COLORS[j],marker=['o','s','^','v','P','D','*'][j],s=75,label=LABELS[j])
            ax.set(title=f'{SENSORS[sensor]} · {SUITES[suite]}',xlabel='结果读取次数 / 600 s',ylabel='时段 F1（%）',ylim=(0,105),xscale='log');ax.grid(alpha=.15)
            ax.xaxis.set_major_locator(ticker.LogLocator(base=10,subs=(1,2,5),numticks=5))
            ax.xaxis.set_major_formatter(ticker.FuncFormatter(lambda value,pos:f'{value:g}'))
            ax.xaxis.set_minor_locator(ticker.NullLocator())
    fig.suptitle('合成仿真／非实机结果 · 识别效果与读取负担（非功耗）',fontsize=16)
    fig.legend(*axs[0,0].get_legend_handles_labels(),loc='lower center',ncol=4,fontsize=9);fig.tight_layout(rect=[0,.10,1,.94]);save(fig,'05_reads_tradeoff')
    # Show every deep/ablation validation curve, not a cherry-picked epoch.
    fig,axs=plt.subplots(1,3,figsize=(16,4.8))
    for sensor,ax in enumerate(axs):
        for name,label,color in [('deep','深层网络',COLORS[6]),('no_attention','去掉注意力',COLORS[4]),('shallow','去掉时域卷积',COLORS[3])]:
            bundle=json.loads((OUT/f'synthetic_s{sensor}_{name}.json').read_text(encoding='utf-8'))
            ax.plot([r['epoch'] for r in bundle['history']],[r['validation_mae'] for r in bundle['history']],color=color,label=label,lw=1.8)
        ax.set(title=SENSORS[sensor],xlabel='训练轮次',ylabel='正常验证集标准化预测 MAE');ax.grid(alpha=.15);ax.legend(fontsize=9)
    fig.suptitle('合成正常数据训练 · 选择最小验证 MAE 的模型，未按测试集选轮次',fontsize=15);fig.tight_layout(rect=[0,0,1,.91]);save(fig,'06_training')
    # Distance temporal sequence: a case with both successes and missed segments.
    sensor=1;suite='temporal';condition=np.genfromtxt(OUT/'condition_s1_temporal.csv',delimiter=',',names=True,encoding='utf-8-sig')
    events=next(r['events'] for r in json.loads((OUT/'event_results.json').read_text(encoding='utf-8')) if r['sensor']==1 and r['suite']==suite and r['schedule']=='common' and r['method']=='deep_online' and r['seed']==101)
    fig,axs=plt.subplots(4,1,figsize=(16,10),sharex=True)
    for ax in axs:
        for e in events:ax.axvspan(e['start'],e['end'],alpha=.2,color='#e9a86b')
        ax.grid(alpha=.15)
    axs[0].plot(condition['t_s'],condition['x0'],lw=.8,color=COLORS[0]);axs[0].set_ylabel('距离 (mm)')
    for k,m in enumerate(['fixed_hysteresis','fixed_change','deep_online']):
        data=np.genfromtxt(OUT/f'trace_s1_temporal_common_{m}.csv',delimiter=',',names=True,dtype=None,encoding='utf-8-sig')
        alarm=np.array([str(v).lower()=='true' for v in data['alarm']],int)
        j=METHODS.index(m);axs[1].step(data['t'],alarm+k*1.3,where='post',color=COLORS[j],label=LABELS[j],lw=1.1)
        if m=='deep_online':
            axs[2].step(data['t'],data['drift_z'],where='post',color=COLORS[0],label='唯一正常基准偏离')
            axs[2].step(data['t'],data['prediction_z'],where='post',color=COLORS[6],label='校准后的预测误差')
            axs[3].step(data['t'],data['risk'],where='post',color=COLORS[6],label='深层网络风险')
    axs[1].set(ylabel='报警（错开）',yticks=[]);axs[1].legend(ncol=3,loc='upper left',fontsize=10)
    axs[2].set_ylabel('标准化证据');axs[2].legend(ncol=2,fontsize=10);axs[3].set(ylabel='风险（0–1）',xlabel='时间 (s)',xlim=(0,600));axs[3].legend(fontsize=10)
    fig.suptitle('合成仿真／非实机结果 · 同一距离时序的检测轨迹（相同读取时刻，种子 101）',fontsize=15)
    fig.text(.5,.012,'橙色为人工注入的异常区间；图中保留了漏检和恢复滞后。',ha='center',fontsize=10,color='#8a5b2b')
    fig.tight_layout(rect=[0,.04,1,.95]);save(fig,'07_temporal_trace')

def report(summary):
    rows=summary['results'];c=summary['complexity']
    f=lambda sensor,schedule,suite,method:row(rows,sensor,schedule,suite,method)['f1']*100
    distance_comparison='相同观测下，距离时序族 F1：普通固定阈值 '+f"{f(1,'common','temporal','fixed_hysteresis'):.1f}%"+'，阈值＋变化量 '+f"{f(1,'common','temporal','fixed_change'):.1f}%"+'，去掉时域卷积 '+f"{f(1,'common','temporal','shallow'):.1f}%"+'，完整深层在线模型 '+f"{f(1,'common','temporal','deep_online'):.1f}%"+'。对手与消融均保留在表中；是否获益以对应工况的数据为准。深层时域编码在某些合成动态关系中有效，不能由此宣称深度网络普遍领先。'
    temporal_comparison='时序族自主调度的 F1（完整模型 / 普通固定阈值）：'+ '；'.join(SENSORS[sensor]+f" {f(sensor,'adaptive','temporal','deep_online'):.1f}% / {f(sensor,'adaptive','temporal','fixed_hysteresis'):.1f}%" for sensor in range(3))+'。普通固定阈值在部分时序族中长期保持报警，出现高召回、低精准率，这些收益不能外推为真实设备优势；还必须结合相同读取时刻和强阈值基线阅读。幅值族中完整模型 F1 仍低于固定阈值。'
    lines=['# 深度时序神经网络：代码、网络结构与同工况对比','',
    '> 2026-12-01；对应 `monitor_v7_deep_tcn_attention`。对比数据为合成测量结果，不是现场故障数据或实测能耗。','',
    '已把原先的双时间尺度浅层模型改写为 **4 个残差块、17 个卷积层的因果时序神经网络**，加入掩码时间注意力、时距输入、可校准预测误差及受保护的在线输出头。电脑训练整个网络，ESP32 运行等价 float32 C++ 推理，离线权重保存在固件 Flash，在线权重和唯一正常基准由 NVS 保存。','',
    '**需要区分“实现了深度网络”和“证明它更优”。** 420 组本次仿真显示：部分范围内时序异常有提升；普通幅值异常仍是调优固定阈值更好；加入注意力和在线更新并非在全部工况中有正收益。下列数据包含失败结果，不把增加网络深度本身当作效果证明。','',
    '## 1. 参考你提供的表现形式绘制网络结构','',
    '![深度网络结构](figures/01_deep_network.png)','',
    '[PNG](figures/01_deep_network.png) · [SVG 矢量](figures/01_deep_network.svg) · [PDF 矢量](figures/01_deep_network.pdf)。图中的特征图和注意力柱形为结构示意，网络层及维度来自实际代码；不是把传感器结果伪装成原始 ADC 波形或 EEG 图像。','',
    '| 部分 | 实际结构 | 为什么这样设计 |','|---|---|---|',
    '| 输入 | 64 个历史位置，每位置 15 维：7 个标准化历史值、7 个创新量、1 个真实时间间隔 | 适应自适应读取造成的不等间隔；低维传感器补零 |',
    '| Stem | 1×1 Conv，15→16，ReLU | 把不同物理特征映射到共同通道空间 |',
    '| 深层编码 | 4 个残差块；膨胀率 1/2/4/8；每块两次 DW(k=3)＋PW(k=1) | 保留短变化与更长历史；深度可分离卷积降低参数与乘加 |',
    '| 残差连接 | `ReLU(X + 0.5 F(X))` | 深层训练保留原有特征，限制残差增幅 |',
    '| 时间注意力 | 对 64 个历史特征计算 `softmax(clip(q·H/4,±20))`，掩蔽补零位置 | 在历史中分配权重；这是时间池化，不是 Transformer 自注意力 |',
    '| 融合 | 注意力池化 16 维＋最后时刻 16 维，拼接为 32 维 | 同时保留历史概况和最近状态 |',
    '| 嵌入与输出 | Dense 32→16，tanh；线性头 16→d，加上偏置即 RLS 宽度 17 | 预测相对上一帧的残差，再加回上一帧 |',
    '| 安全旁路 | `max(唯一正常基准偏离, 校准预测误差)` | 模型不能通过学会异常而取消基准偏离 |','',
    '17 个卷积层的计数是 Stem 1 层＋4 块×每块 4 层；其中 8 层是真正跨时间的膨胀 DW 卷积，另外 9 层是通道混合。感受野为 `1 + 2×(3−1)×(1+2+4+8) = 61` 个观测位置；注意力池化覆盖 64 个位置。**61 个位置不等于 61 s**，真实覆盖时长随读取间隔变化；不能声称超过窗口的永久记忆。','',
    '### 1.1 项目针对性的处理','',
    '每台传感器仍分别建模。振动 d=7：Vxyz、Dxyz、最高可信轴频率；距离 d=1；倾角 d=2：Roll/Pitch。温湿度和漏水未被擅自纳入网络，也没有跨 15 个节点做图网络融合。本网络处理传感器已经计算好的测量结果序列，不在节点上对原始高频波形做 CNN/FFT。','',
    '历史值使用 `clip(z,±8)/8`；创新输入复用上一帧速度趋势：`clip(clip(Δz/Δt_prev,±8)×Δt_current,±8)/8`；时间输入为 `min(2,Δt/5)`。因此当前帧真实值不会进入预测当前帧的历史窗口。训练和 C++ 使用相同定义，而不是把每次读取都当成固定 1 s。','',
    '唯一正常基准仍取正常数据中位数，尺度为 `max(MAD/0.6745, 物理下限)`。切档、带宽切换、读失败会清空时序窗口，保留基准、样本计数和权重。重启恢复 NVS 后也重新积累窗口；至少 8 个有效历史位置才开启深层预测，在此之前正常偏离旁路继续生效。超过 10 s 的时间间隔会重新积累时序窗口。','',
    '当前振动高频探测间隔为 30 s；安静时约 1 s 读取一次，因此稳定段经常不足 64 帧。64 是窗口上限，不要求每次攒满才工作。训练在每批样本中随机保留 8–64 帧有效历史，前方补零并掩码，模拟切档后的短上下文。录制数据允许每个稳定片段至少 16 个有效点，多个片段合并后每个集合仍需至少 32 个因果训练窗口；在线冷启动的正常基准仍按原来的 64 样本建立，二者不要混淆。','',
    '预测误差另除以正常验证集残差的 `max(0.25, |error|的99.5%分位/3.5)`。这是固定的预测噪声尺度，**不是另一个正常安装值基准**，也不会随切档或异常自动重学。持值预测消融也使用同样的校准规则，避免把校准收益直接归功于深层网络。','',
    '### 1.2 训练、在线更新与断电保存','',
    '这是用正常数据做下一帧预测的深度异常检测网络，输出为物理特征残差，不是拿故障标签训练的二分类器。风险值仍是新颖度，不能当作故障概率。控制器保留 `g(Z)=max(0,Z−3.5)/(max(0,Z−3.5)+6)`、1 s 风险平滑、需求 d 上升 0.25 s / 下降 10 s，以及 `Tmin+(Tmax−Tmin)(1−d)²`。振动结果轮询 250–1000 ms，距离 100–3000 ms，倾角 50–3000 ms；这些周期与内部 ADC 的 SR 是不同参数。','',
    '- 离线：PyTorch 自动微分、Huber 损失、AdamW，梯度范数裁剪为 1，参数限幅 ±8；网络全部卷积、注意力、嵌入和输出头均参与训练。正式训练默认 20 轮、学习率 0.001；保留验证 MAE 最优的权重。','- 正式训练按录制会话分 train/validation/test；正常基准只用训练集；验证集负责轮次选择和预测误差尺度；测试集不参与调参。支持训练会话 1/2/4 倍抽取增强，使用真实时间戳，不凭空插出未测到的高频数据。','- `.checkpoint.pt` 保存训练中参数、AdamW 优化器状态、最佳权重、轮次和数据身份；`--resume` 可在电脑断点续训。最终 JSON 权重文件和导出的 C++ 参数头均永久落盘。','- ESP32 只更新输出头 RLS，不在节点上反向传播整个深层网络。所有正常偏离≤6、原始预测误差≤6、校准预测误差≤3.5 才允许更新；切档首帧及历史不足阶段禁止更新。遗忘半衰期 6 h，向离线头回拉时间常数 24 h。','- NVS A/B 双槽＋CRC 保存基准、输出权重、协方差与更新计数，初次就绪保存、脏状态每 15 min 保存、支持 `MODEL SAVE`。离线编码器权重在固件 Flash，时序窗口属于重启后重新积累的瞬时状态。','- 新检查点 schema 为 `0x4D543201`，NVS 命名空间为 `monitor_v2`。旧浅层权重无法直接转换，旧 `monitor_v1` 不覆盖也不自动加载；升级后需导入匹配的新模型或在确认正常工况重新校准。','',
    '突然断电可能丢失上次保存后的在线增量（自动保存间隔 15 min）；已保存的权重、协方差和唯一基准会恢复。计划断电前可执行 `MODEL SAVE`。电脑中途退出则从上一个完整训练轮次的 checkpoint 续训。','',
    '**正式 `include/TrainedMonitor.h` 仍不包含真实预训练权重。** 当前没有可信的长期正常录制数据，所以不能把本次合成权重冒充真实训练成果烧入设备；无离线权重时日志明确显示 `untrained_engineering_fallback`，使用确定性的线性工程回退，不称作已训练深度模型。','',
    '## 2. 对比协议与工况','',
    '| 对手 | 目的 |','|---|---|',
    '| 固定阈值＋滞回 | 普通三档切换工程基线 |',
    '| 固定阈值＋变化量 | 更强基线，可利用相邻帧变化 |',
    '| 持值预测＋同一控制器 | 检查神经预测是否优于上一帧持值；也校准残差噪声 |',
    '| 去掉时域卷积块 | 保留 Stem、均值池化、嵌入和输出，检查深度时域编码的贡献 |',
    '| 去掉时间注意力 | 相同 4 个残差块，但均匀历史池化 |',
    '| 深层网络冻结 | 离线训练后不做在线更新 |',
    '| 深层网络＋在线更新 | 完整部署算法 |','',
    '每类传感器、每段工况共享同一潜在输入、标签、训练正常基准、物理尺度和允许周期。独立训练种子 11/12，正常模型选择种子 21，控制器验证种子 31/32，最终测试种子 101–105。每次测试 600 s、潜在时间网格 0.05 s。','',
    '**两个测试工况族：** 幅值/频率偏离包含阶跃、弱交替偏移、缓升、持续偏移、2 s 短事件和振动 20→400 Hz；范围内时序异常包含相位突变、节奏加快、冻结、通道关系改变、短事件和范围内偏移。后者特意检验“数值可能仍正常，但变化关系异常”的能力，是诊断工况，不代表真实故障分布。','',
    '正常输入包含相关噪声与缓慢波动；时序族另有可学习的正常周期。两种正常族共同训练每类传感器一个模型，不给测试族分别准备已知答案。所有事件起点随机扰动 ±3.7 s，防止固定周期与事件整秒对齐；孤立毛刺标为正常。标签是人工注入区间，不是经过专家确认的故障标签。','',
    '两种调度分别计分：①各方案自主选择允许的读取周期，评价完整采集策略；②全部方案用相同观测时刻，振动 0.5 s、距离/倾角 1 s，隔离读取时刻对识别的影响。总计 `3×2×2×7×5=420` 次测试，不把调参运行算入这个数字。','',
    '固定阈值验证搜索 1.5/2/2.5/3.5/4.5/5.5，确认 1/2 帧、保持 0/5 s，低阈值为高阈值×0.6；神经与持值方法搜索报警风险阈值 0.03/0.06/0.1/0.15/0.25。各方法按验证集两个工况族的平均 F1 选择一套参数。网络训练 18 轮、学习率 0.001，统一使用 8–64 帧短历史增强，按正常验证 MAE 选轮次。协议在本次运行计算测试结果前写入 `results/protocol.json`；开发中有内部仿真迭代，本实验不称作预注册验证，也不能替代独立真实测试。','',
    '## 3. 相同读取时刻的结果','',
    'P 为精准率，R 为异常时段召回率，F1 为二者调和平均；逐帧报警状态保持到下一次读取，在统一 0.05 s 网格上计分。以下百分数先按每次运行计算，再取五个测试种子的算术平均。','',
    '![相同观测的完整 F1](figures/03_common_f1.png)','',
    '| 工况 | 传感器 | 固定阈值 F1 % | 阈值＋变化 F1 % | 持值预测 F1 % | 去时域卷积 F1 % | 去注意力 F1 % | 深层冻结 F1 % | 深层在线 F1 % |','|---|---|---:|---:|---:|---:|---:|---:|---:|']
    for suite in SUITES:
        for sensor in range(3):lines.append('| '+SUITES[suite]+' | '+SENSORS[sensor]+' | '+' | '.join(f"{row(rows,sensor,'common',suite,m)['f1']*100:.1f}" for m in METHODS)+' |')
    lines+=['','![P/R/F1](figures/04_precision_recall.png)','',
        distance_comparison,'',
        '## 4. 自主切换读取周期的结果','',
        '![自主调度的完整 F1](figures/02_adaptive_f1.png)','','![读取与识别权衡](figures/05_reads_tradeoff.png)','',
        '| 工况 | 传感器 | 方法 | P % | R % | F1 % | 事件检出 % | 读取次数/600 s | 误报/正常小时 |','|---|---|---|---:|---:|---:|---:|---:|---:|']
    for suite in SUITES:
        for sensor in range(3):
            for m in ['fixed_hysteresis','fixed_change','deep_online']:
                r=row(rows,sensor,'adaptive',suite,m)
                lines.append(f"| {SUITES[suite]} | {SENSORS[sensor]} | {LABELS[METHODS.index(m)]} | {r['precision']*100:.1f} | {r['recall']*100:.1f} | {r['f1']*100:.1f} | {r['event_recall']*100:.1f} | {r['reads']:.1f} | {r['false_alarms_per_hour']:.1f} |")
    lines+=['',
        temporal_comparison,'',
        '自主调度改变了后续观测，不能把全部差异归于神经网络；相同读取时刻的表格更适合评价检测器本身。对比图保留强阈值基线、持值消融、深度与注意力消融，避免只展示有利的一组。','',
        '### 4.1 同一输入轨迹与训练曲线','',
        '![同一输入轨迹](figures/07_temporal_trace.png)','','![完整训练曲线](figures/06_training.png)','',
        '轨迹中橙色为注入区间，可以看到完整模型仍漏掉一些区间。预测 MAE 更低不必然意味着异常 F1 更高；去注意力、冻结及在线更新的结果也说明现阶段并非每一个模块都获得了可证明的增益。','',
        '## 5. 复杂度、节能与验证边界','',
        '| 指标 | 当前值 / 状态 |','|---|---|',
        f"| 学习参数 | {c['parameters']:,} 个 float32；权重 {c['weights_bytes']:,} B，不含正常尺度等元数据 |",
        f"| 单次编码及输出乘加代理 | 约 {c['encoder_head_macs']:,} MAC，不含激活、softmax、存取和在线 RLS |",
        f"| 共享 C++ scratch | {c['shared_scratch_bytes']:,} B；主循环串行调用，不能并发/中断重入 |",
        '| 单传感器推理状态 | Windows x64 `sizeof(LongTermPredictor)=5,488 B`；ESP32 指针宽度不同，以实际构建为准 |',
        '| 在线状态有效载荷 | C++ `sizeof(State)=1,092 B`，另有基准/头部/CRC；A/B 两份 |',
        '| 编码与 RLS 一致性 | 实际运行 C++：90 步含时序清空和 RLS；隐藏特征最大误差 8.94×10⁻⁸，预测最大误差 1.50×10⁻⁷ |',
        '| 正式无预训练权重固件 | 5 类节点、网关、监听节点共 7 个环境编译通过；不等于已烧录 |',
        '| 带两个预训练参数的编译路径 | 测试夹具静态 RAM 61,708 B / 18.8%，Flash 407,001 B / 12.2%；夹具合成权重不部署 |',
        '| 实机推理耗时 / 峰值栈 / 电流 | 尚未测量，不用桌面运行时间冒充 ESP32 性能 |','',
        '参数少不等于浅层；这里用通道数 16 和深度可分离卷积把多层网络压到微控制器可承受的规模。与巨型通用模型相比，它的历史长度与通道数有限，因此仍需要真实数据来验证容量是否够用。','',
        '读取次数只是 RS485 结果访问负担。传感器内部 SR 可能持续运行，LoRa 上报策略也未同步减少；神经计算本身会消耗电能。因此没有把读取次数比例直接换成节能百分比，报告没有虚构焦耳或续航。真实能耗需同步记录节点和传感器的电压电流，以 `∫VI dt` 对照同一台架重复工况。','',
        '本次只做测量结果级仿真，没有模拟原始波形混叠、频率估计、SR/滤波带宽对读数的作用、切档等待/高频探测、总线重试、LoRa 丢包和安装误差。**仿真只比较读取调度，不证明内部 SR 档位选择提高了测量准确度。** 600 s 仿真不能验证 6 h/24 h 在线机制或数周监测；五个种子的 bootstrap 区间也只描述同一生成器，不是现场置信区间。','',
        '混合正常模式也使“冻结/平坦”这类范围内标签存在工况依赖：在周期工况中可疑的平坦值，在另一个正常模式中可能合法。真实评估需要确认操作工况和故障标签，不能只因数值或节奏被人工改变就认为已经验证了故障检出。','',
        '## 6. 用真实录制数据训练和部署','',
        '先检查 `training/manifest.example.json`，按安装节点、传感器、真实录制会话指定 train/validation/test。录制应同时包含主 CSV 与 sampling sidecar，确认正常工况和配置稳定；同一 CSV 不能跨集合，重启与配置变更要切分会话。默认不使用 `data/` 演示数值。','',
        '现有主 CSV 是网关汇总帧，`sample_uptime_ms` 不一定就是每个传感器每次物理读取的时刻，重复/较旧的字段也无法由 15 s 状态快照完整还原。当前导入器按主 CSV 时间戳建序列；它能训练录制序列，但不能声称重建了节点全部高频历史。精确验证时距适应能力时，应提供逐传感器读取日志并核对时间戳，或采用受控固定采集实验；不能从汇总记录插值出“实测”的缺失帧。','',
        '```powershell',
        'python -m venv .venv-training',
        r'.\.venv-training\Scripts\python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cpu',
        r'.\.venv-training\Scripts\python.exe -m pip install -r requirements-training.txt',
        r'.\.venv-training\Scripts\python.exe tools\train_monitor.py train --manifest training\your_manifest.json --output training\node1_vibration.json --epochs 40 --lr 0.001',
        '# 断点续训；优化器和最佳权重一起恢复',
        r'.\.venv-training\Scripts\python.exe tools\train_monitor.py train --manifest training\your_manifest.json --output training\node1_vibration.json --resume training\node1_vibration.json.checkpoint.pt --epochs 20',
        '# 检查正常预测误差和真实带标签测试后，再导出；可多次 --bundle 合并多个节点/传感器',
        r'.\.venv-training\Scripts\python.exe tools\train_monitor.py export --bundle training\node1_vibration.json --output include\TrainedMonitor.h --approve-deployment',
        'pio run -e node_distance_1',
        '```','',
        '`--allow-synthetic` 仅开放合成数据单元试验；导出器会拒绝任何 synthetic=true 的 bundle，并检查 tag、结构和尺度。参数头存在不等于已写到 ESP32，需编译并由你后续烧录。','',
        '正式效果评估应使用台架可重复工况、独立频率/位移/角度参考，随机事件相位，并按日期/设备/运行批次分割数据；同时比较普通阈值、变化量阈值、持值、深度与注意力消融、冻结与在线版本。报 P/R/F1、误报/小时、短事件漏检、延迟、读取/寄存器写入/LoRa 次数、ESP32 时间/RAM及实测能量，至少数天验证漂移、断电及异常冻结更新。','',
        '## 7. 文件与复现','',
        '| 文件 | 内容 |','|---|---|',
        '| `tools/deep_monitor.py` | PyTorch 网络、NumPy 独立前向与在线输出头镜像 |',
        '| `tools/monitor_data.py` | 录制会话质量与数据身份审计 |',
        '| `tools/train_monitor.py` | 全网络训练、断点续训和 C++ 导出 |',
        '| `include/MonitorParameters.h` / `LongTermPredictor.h` | 真正的 ESP32 深层网络计算与参数布局 |',
        '| `include/LearnedSampling.h` / `LearningStateStore.h` | 唯一基准、控制、保护更新与断电状态 |',
        '| `tests/test_longterm_training.py` / `test_deep_runtime.py` | 数据隔离、自动微分、前向、续训和实际 C++ 一致性 |',
        '| `results/metrics_runs.csv` | 420 行测试结果与 TP/FP/FN/TN |',
        '| `results/metrics_summary.csv` | 84 组均值与部分指标种子区间 |',
        '| `results/condition_*.csv` / `trace_*.csv` | 相同输入/标签及逐读取时刻的策略轨迹 |',
        '| `results/synthetic_*.json` | 仅供比较的训练权重、验证误差和每轮曲线 |',
        '| `validation.json` | 编译、Python/C++ 回归与未完成实机项 |','',
        '在项目根目录安装训练依赖后：','',
        '```powershell',
        r'python docs\deep_model_comparison\run_comparison.py',
        r'python docs\deep_model_comparison\verify_results.py',
        r'python docs\deep_model_comparison\render_results.py',
        'python -m unittest discover -s tests -p test_longterm_training.py -v',
        '# C++ 一致性需要主机 g++/clang++，也可用环境变量 CXX 指定命令',
        'python -m unittest discover -s tests -p test_deep_runtime.py -v','```','',
        f"本次执行环境：Python 3.11.7、PyTorch {summary['torch_version']}、NumPy {summary['numpy_version']}，CPU 训练，不依赖 CUDA。结构图由代码生成，SVG/PDF 可直接放入汇报。",'',
        '网络基础参考 [TCN 原论文](https://arxiv.org/abs/1803.01271)，实现使用 [PyTorch Conv1d](https://docs.pytorch.org/docs/stable/generated/torch.nn.Conv1d.html) 与 [AdamW](https://docs.pytorch.org/docs/stable/generated/torch.optim.AdamW.html)。因果膨胀卷积属于已有方法；本项目的组合与工程适配不自动构成已证明的论文创新。','']
    (ROOT/'README.md').write_text('\n'.join(lines),encoding='utf-8')

def main():
    FIG.mkdir(exist_ok=True);summary=json.loads((OUT/'summary.json').read_text(encoding='utf-8'));draw()
    heatmaps(summary['results'],'adaptive','02_adaptive_f1');heatmaps(summary['results'],'common','03_common_f1');details(summary['results']);report(summary)
    print('Rendered network figure, 6 comparison figures, and report')
if __name__=='__main__':main()
