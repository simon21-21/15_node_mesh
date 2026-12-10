from pathlib import Path
import csv,json,os
import numpy as np
from plot_audit import plt,FIG
import experiment_1124 as e
ROOT=e.ROOT;OUT=e.OUT
NAMES={'fixed_direct':'直接固定阈值','baseline_same_controller':'正常偏离＋相同控制器','persistence':'持值预测＋相同控制器','shallow':'去掉时域卷积块','no_attention':'去掉注意力','deep_frozen':'深网冻结','deep_online':'深网＋受保护在线更新'}
KINDS={'tilt':'倾角','vibration6':'振动六维幅值','distance':'距离'}
COLORS={'baseline_same_controller':'#6a7b8c','persistence':'#d5a34c','deep_online':'#c96b54','deep_frozen':'#427ca8','shallow':'#319d8e','no_attention':'#9485b8'}
def jsonload(p):return json.loads(Path(p).read_text(encoding='utf-8'))
def csvload(p):
    with Path(p).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def trace(kind,name,method):return csvload(OUT/f'trace_{kind}_{name}_{method}.csv')
def save(fig,name):
    for ext in ['png','svg']:fig.savefig(FIG/f'{name}.{ext}',dpi=170,bbox_inches='tight',facecolor='white')
    plt.close(fig)
def phase(ax,t,start,end,color,label):
    if start>=len(t):return
    ax.axvspan(t[start],t[min(end-1,len(t)-1)],color=color,alpha=.2,label=label)
def main_figures():
    recordings=e.load();splits=jsonload(OUT/'actual_splits.json');primary=next(s for s in splits if s['kind']=='tilt')
    rec,_=e.clean(recordings[primary['recording']],'tilt');vib,_=e.clean(recordings[primary['recording']],'vibration6')
    t=np.array([r['t']-rec[0]['t'] for r in rec]);x=np.stack([r['x'] for r in rec]);vx=np.stack([r['x'] for r in vib])
    fig,axs=plt.subplots(3,1,figsize=(16,9),sharex=True)
    for ax in axs:
        for a,b,c,l in [(0,64,'#b4a0d0','64条有效记录：建基准'),(64,192,'#78b18b','训练目标'),(192,256,'#bcc4ce','验证历史预热'),(256,384,'#f0bc75','正常验证目标'),(384,392,'#bcc4ce','测试预热'),(392,len(t),'#8dbbdf','连续后续测试')]:phase(ax,t,a,b,c,l)
        ax.grid(alpha=.17)
    axs[0].plot(t,x[:,0],lw=1,color='#41699d');axs[0].axhline(primary['calibration']['reference'][0],color='#444',ls='--',lw=.8);axs[0].set_ylabel('Roll (°)')
    axs[1].plot(t,x[:,1],lw=1,color='#b47b48');axs[1].set_ylabel('Pitch (°)')
    axs[2].plot(t,np.max(vx[:,:3],axis=1),color='#459a8f',lw=.9);axs[2].set(ylabel='三轴最大振速\n（原CSV单位）',xlabel='该启动段相对时间 (s)')
    handles,labels=axs[0].get_legend_handles_labels();fig.legend(handles,labels,ncol=3,loc='lower center',fontsize=9)
    fig.suptitle('真实录制 · 11/24 15:46 文件的节点4第二启动段：先校准，再按时间分块\n所有索引以去重后的有效记录为准；测试历史与训练/验证历史不交叉',fontsize=14)
    fig.tight_layout(rect=[0,.08,1,.92]);save(fig,'01_real_data_split')
    prediction=csvload(OUT/'normal_prediction_summary.csv')
    fig,axs=plt.subplots(1,3,figsize=(16,5.2))
    for kind,ax in zip(KINDS,axs):
        rows={r['architecture']:r for r in prediction if r['kind']==kind}
        vals=[float(rows['deep']['persistence_mae'])]+[float(rows[m]['normal_validation_mae']) for m in ['shallow','no_attention','deep']]
        ax.bar(range(4),vals,color=['#d5a34c','#319d8e','#9485b8','#427ca8'])
        for j,v in enumerate(vals):ax.text(j,v+max(vals)*.035,f'{v:.6g}',ha='center',fontsize=9)
        ax.set(title=KINDS[kind],xticks=range(4),xticklabels=['持值','去时域卷积','去注意力','深层网络'],ylabel='正常候选验证集标准化 MAE',ylim=(0,max(vals)*1.25));ax.grid(axis='y',alpha=.15);ax.set_axisbelow(True)
    fig.suptitle('真实记录训练结果 · 3个初始化种子均值：更低表示正常预测更准',fontsize=14)
    fig.text(.5,.015,'振动验证目标全为零，因此持值预测误差为0；这里不是故障检出率或传感器测量准确度。',ha='center',fontsize=10,color='#855d2d')
    fig.tight_layout(rect=[0,.05,1,.93]);save(fig,'02_normal_prediction')
    for kind in ['tilt','vibration6','distance']:
        s=next(s for s in splits if s['kind']==kind);name=s['recording']
        traces={m:trace(kind,name,m) for m in ['baseline_same_controller','persistence','deep_online']}
        rows=traces['deep_online'];times=np.array([float(r['relative_s']) for r in rows]);dim=e.SPECS[kind]['dimensions']
        values=np.array([[float(r[f'value{i}']) for i in range(dim)] for r in rows])
        fig,axs=plt.subplots(4,1,figsize=(16,10),sharex=True)
        if kind=='tilt':
            axs[0].plot(times,values[:,0],label='Roll',color='#41699d');axs[0].plot(times,values[:,1],label='Pitch',color='#b47b48');axs[0].legend(ncol=2);axs[0].set_ylabel('倾角 (°)')
        elif kind=='vibration6':
            axs[0].plot(times,np.max(values[:,:3],axis=1),color='#459a8f',label='最大振速（原CSV单位）');axs[0].legend();axs[0].set_ylabel('振动幅值')
        else:
            axs[0].plot(times,values[:,0],color='#41699d');axs[0].axhline(s['calibration']['reference'][0],ls='--',color='#777',lw=.8);axs[0].set_ylabel('距离 (mm)')
        for i,m in enumerate(traces):
            rs=traces[m];tx=np.array([float(r['relative_s']) for r in rs]);risk=np.array([float(r['risk']) for r in rs]);alarms=np.array([r['alarm_shared']=='True' for r in rs],int)
            axs[1].plot(tx,risk,color=COLORS[m],lw=1,label=NAMES[m]);axs[2].step(tx,alarms+i*1.25,where='post',lw=1,color=COLORS[m],label=NAMES[m])
        axs[1].axhline(.03,color='#555',ls='--',lw=.9);axs[1].set_ylabel('新颖度风险');axs[1].legend(ncol=3,fontsize=9)
        axs[2].set(ylabel='报警轨迹（错开）',yticks=[])
        axs[3].plot(times,[float(r['baseline_z']) for r in rows],label='正常基准偏离',color='#6a7b8c')
        axs[3].plot(times,[float(r['prediction_z']) for r in rows],label='深网预测误差',color='#c96b54')
        axs[3].set(yscale='symlog',ylabel='证据（对称对数轴）',xlabel='本启动段相对时间 (s)');axs[3].legend(ncol=2,fontsize=9)
        for ax in axs:ax.grid(alpha=.16)
        fig.suptitle(f'真实录制回放 · {KINDS[kind]} · 相同观测时刻、相同风险映射及0.03阈值\n记录 {name}；异常操作精确时刻未标注，不能由报警占比推算精准率',fontsize=13)
        fig.tight_layout(rect=[0,0,1,.93]);save(fig,{'tilt':'03_tilt_replay','vibration6':'04_vibration_replay','distance':'05_distance_replay'}[kind])
    fig,axs=plt.subplots(1,3,figsize=(16,5))
    for ax,kind in zip(axs,KINDS):
        for seed,color in [(17,'#41699d'),(29,'#459a8f'),(43,'#c99054')]:
            model=jsonload(e.MODELS/f'{kind}_deep_seed{seed}.json');history=model['history']
            ax.plot([r['epoch'] for r in history],[r['validation_mae'] for r in history],label=f'seed {seed}',color=color)
            best=min(history,key=lambda r:r['validation_mae']);ax.scatter(best['epoch'],best['validation_mae'],s=30,color=color)
        baseline=float(next(r['persistence_mae'] for r in prediction if r['kind']==kind and r['architecture']=='deep'))
        ax.axhline(baseline,ls='--',color='#666',label='持值预测');ax.set(title=KINDS[kind],xlabel='训练轮次',ylabel='正常验证 MAE');ax.grid(alpha=.15);ax.legend(fontsize=9)
    fig.suptitle('真实数据全网络训练 · 40轮；圆点为按正常验证误差选择的权重',fontsize=14)
    fig.tight_layout(rect=[0,0,1,.92]);save(fig,'06_training_curves')

def report():
    sessions=jsonload(OUT/'audit.json')['sessions'];splits=jsonload(OUT/'actual_splits.json');richness=jsonload(OUT/'training_signal_richness.json')
    pred=csvload(OUT/'normal_prediction_summary.csv');metrics=csvload(OUT/'metrics_runs.csv');candidates=csvload(OUT/'annotations_to_review.csv')
    lines=['# data/1124 真实录制：审计、划分、训练与回放','',
    '> 本次没有混入合成数据。用户已确认：11 月 24 日先保持正常、后施加异常，具体操作时间记不清。报告保留这一确认，也保留时间标签和历史配置缺失的限制。','',
    '**已完成实际训练：** 3 类输入 × 3 个网络/消融结构 × 3 个初始化种子，共 27 个模型，均训练 40 轮并保存 JSON 权重与含优化器的 PyTorch checkpoint；完成 525 行策略/分区/阈值协议回放结果。当前正常预测未显示深层网络优于持值预测，数据主要是静止后发生明显偏移/冲击。','',
    '## 1. 目录里实际是什么数据','',
    '目录有 4 份 CSV、共 5,574 行，日期包括 11/13、11/23、11/24。按节点和 MCU `sample_uptime_ms` 回退拆分为 12 个启动段；序列号、时间戳等边界见 `results/audit.json`。不是一个连续实验，也不能把不同安装姿态和节点直接拼成一个序列。','',
    '| 文件 | 节点 / 启动段 | 原始行数 | 重复时间戳 | 用途或限制 |','|---|---|---:|---:|---|']
    for s in sessions:
        use='历史审计；距离含大量无效哨兵值' if s['node']==2 else '温湿度节点；不把复用字段误当倾角' if s['node']==11 else '较短片段，不用于主训练' if s['node']==4 and s['file'].startswith('sensor_mesh_20261123') else '距离探索性训练/测试' if s['node']==13 and s['boot']==1 else '前缀混有较大脉冲/距离变化，不用于主训练' if s['node']==13 else '倾角/振动主训练与后续测试' if s['file']=='sensor_mesh_20261124_154616.csv' and s['boot']==1 else '跨启动假设回放；不混入网络训练'
        lines.append(f"| {s['file']} | {s['node']} / {s['boot']} | {s['rows']} | {s['duplicate_timestamps']} | {use} |")
    lines+=['',
    '清洗遵守 valid_mask，剔除非有限值、非递增/重复 sample_uptime 和距离 `2147483648` 等无效值；不插值补造未采到的数据。节点11的 valid_mask=25 是振动＋温湿度组合，旧复用字段不能用作倾角样本。11/24 15:46 文件第一启动段有 86 行 valid_mask=0，按文件前64行建正常基准会直接选到无效零值。','',
    '## 2. 能否确认“最初64帧建立正常基准”','',
    '可以确认部分启动段符合“开始较平稳、后面有明显变化”，用户也确认了11/24的实验顺序。但主CSV没有固件版本、学习计数、SR/MODE/DRM实际读回或 sampling sidecar，**无法证明这里某64行就是固件当时用于校准的64次物理读取**。网关通常每1s汇总，节点可能在这期间读取多次，部分字段还可能保持旧值。','',
    '因此本次采用可复现的离线假设：每个独立启动/安装试验取前64条有效、去重后的观测作唯一正常基准，此后直到该试验结束都不更新它。主试验的基准只来自训练之前的校准前缀，验证和测试不参与计算。跨启动的不同姿态只作单独假设回放，不等于正式固件切档或重启后会自动重新选择正常基准。','',
    '| 片段 | 传感器 | 64帧基准 | 噪声尺度 | 前后半窗漂移/噪声 | 发现 |','|---|---|---|---|---:|---|']
    for r in jsonload(OUT/'prefix64_audit.json'):
        if not r['file'].startswith('sensor_mesh_20261124'):continue
        lines.append(f"| {r['file']} 启动{r['boot']} | {r['sensor']} | {', '.join(f'{x:.5g}' for x in r['reference'])} | {', '.join(f'{x:.4g}' for x in r['scale'])} | {r['half_drift_z']:.2f} | 大于6尺度的点 {r['spikes_gt6']} 个 |")
    lines+=['',
    '基准使用中位数，尺度 `max(MAD/0.6745, 物理下限)`。半窗漂移超过3.5提示启动趋势；即使半窗中位数很稳，零振动段也可能夹有少量冲击，不能据此声称每个点都正常。16:06 文件第一启动段倾角的半窗漂移约3.97，首64记录并不完全稳定，只作为敏感性回放，不作正常训练。','',
    '## 3. 划分方式与真正参与训练的数据','',
    '主数据是 `sensor_mesh_20261124_154616.csv` 的节点4启动段1：716行原始记录，去掉19个重复时间戳后697条有效记录。倾角用 Roll/Pitch；振动只用三轴振速与三轴位移共6维。**频率未用于本轮振动模型**：静止时出现非零甚至数千Hz输出，且缺少SR/有效频带证据，不能把这些值当成可信正常频率，更不能把缺失频率伪装成0Hz正常值。','',
    '![时间分块与真实信号](figures/01_real_data_split.png)','',
    '| 集合 | 有效记录索引（从0开始，含端点） | 作用 |','|---|---|---|',
    '| 校准 | 0–63 | 冻结唯一基准及尺度；也是训练的历史输入，不作为训练目标 |',
    '| 训练目标 | 64–191 | 128个下一帧预测目标；全部历史位于原始块0–191 |',
    '| 验证历史预热 | 192–255 | 独立建立验证上下文，不参与训练损失 |',
    '| 正常验证目标 | 256–383 | 128个目标，用于选择权重、校准误差和报警阈值 |',
    '| 测试历史预热 | 384–391 | 8条独立测试观测；没有复用验证历史 |',
    '| 测试计分 | 392–696 | 305个后续真实观测，包含冲击与倾角变化 |','',
    '**没有随机打散相邻帧，也没有让64长度滑窗跨越集合边界。** 训练/验证/测试分别重建时序窗口；测试满足实际模型最少8帧历史即工作，避免无必要地丢掉最早的振动冲击。划分依据包含对整段原始曲线的事后审阅，因此属于探索性回放，不称作独立盲测。','',
    '| 输入 | 训练目标时间 | 正常验证目标时间 | 校准基准 |','|---|---|---|']
    for s in splits:lines.append(f"| {KINDS[s['kind']]} | {s['train_pc'][0]} ～ {s['train_pc'][1]} | {s['validation_pc'][0]} ～ {s['validation_pc'][1]} | {s['calibration']['reference']} |")
    lines+=['',
    '距离单独使用11/23节点13的第二启动段。最初稳定距离约216mm，随后有暂时抬升到260mm和持久改变到230mm的记录；用户只确认了11/24的顺序，11/23距离工况仍属信号推断。校准0–63，训练原始块64–95、验证块96–127，各预热8帧后只有24个训练/验证目标，测试128–562共435条。因此距离是明确标注的少样本探索，不把它包装成充分训练或独立多批次验证。','',
    '另对11/24其他启动段做留出回放，网络权重不变；每段独立假设自己的起始正常姿态，原来的绝对安装基准不跨姿态移植。首64是否足够正常仍看审计标志，尤其179°姿态本身是否应视为正常需要实验记录确认。','',
    '## 4. 网络训练设置与可学习信息量','',
    '使用当前 V7 深层因果TCN：4个残差块、17个卷积层、时间注意力、残差预测头；同时训练去时域卷积块、去注意力两个消融。每种输入、每种结构使用种子17/29/43，各40轮，学习率0.001、AdamW、Huber损失，随机8–64帧历史掩码增强。没有加入上一轮合成数据，没有凭空制造新数值。','',
    '每轮保存 `.checkpoint.pt`：网络参数、AdamW状态、最佳权重和轮次；最终JSON保存验证MAE最小的一轮。`models/` 中有27份JSON和27份checkpoint。可查看 [倾角权重示例](models/tilt_deep_seed17.json)；已在临时目录把这一真实数据checkpoint从第40轮恢复并训练到第41轮，确认优化器步数连续增长，发布的40轮权重未被改动。','',
    '| 输入 | 训练目标数 | 下一帧完全不变的比例 | 解释 |','|---|---:|---|']
    for r in richness:
        explanation='正常段主要是量化抖动，缺少复杂时序变化' if r['kind']=='tilt' else '大部分为0，位移训练值只有一个取值' if r['kind']=='vibration6' else '只有216/217一类微小变化，且训练目标极少'
        lines.append(f"| {KINDS[r['kind']]} | {r['train_targets']} | {100*r['zero_delta_fraction']:.2f}% | {explanation} |")
    lines+=['',
    '因此“完整训练流程已执行”和“深层编码器学到了有效动态规律”必须区分。参数变化还可能包含AdamW权重衰减，不能只用参数被修改来证明神经网络有效。','',
    '## 5. 正常验证结果：当前没有显示预测收益','',
    '![真实正常验证预测误差](figures/02_normal_prediction.png)','',
    '| 输入 | 持值预测 MAE | 去时域卷积 MAE | 去注意力 MAE | 深层网络 MAE |','|---|---:|---:|---:|---:|']
    for kind in KINDS:
        rr={r['architecture']:r for r in pred if r['kind']==kind}
        lines.append(f"| {KINDS[kind]} | {float(rr['deep']['persistence_mae']):.8g} | {float(rr['shallow']['normal_validation_mae']):.8g} | {float(rr['no_attention']['normal_validation_mae']):.8g} | {float(rr['deep']['normal_validation_mae']):.8g} |")
    lines+=['',
    '表中为3个初始化种子的算术均值，单位是标准化尺度，不是传感器测量误差或故障检出率。振动正常验证目标全为零，直接预测“下一帧与上一帧相同”恰好零误差；倾角与距离也接近持值预测。**这批数据尚未提供深层网络优于简单方法的证据，不能通过增加训练轮次或换网络名称把这一点改写。**','',
    '![40轮真实数据训练曲线](figures/06_training_curves.png)','',
    '## 6. 用真实后续记录做风险回放','',
    '对手包括直接正常偏离阈值、正常偏离＋相同控制器、持值预测、两个消融、冻结深网和受保护在线深网。全部读取相同已录制观测，不插值出更快读取，不声称回放等价于当场主动调整SR。','',
    '同控制器协议统一 `B=max|z|`、`E=校准预测误差`、`N=max(B,E)`、3.5死区/6软映射、1s风险平滑和0.03报警阈值。纯基准方案设 E=0，因此深网风险理论上不能低于该基准风险；所有导出轨迹已验证该包含关系。另保存只用正常验证集99%分位校准阈值的协议。直接阈值方案是 B>3.5，因没有平滑要单独解释。','',
    '![倾角同工况回放](figures/03_tilt_replay.png)','','![振动同工况回放](figures/04_vibration_replay.png)','','![距离同工况回放](figures/05_distance_replay.png)','',
    '| 输入 / 主测试段 | 方法 | 观测数 | 报警观测数 | 报警占比 | 报警启动次数 |','|---|---|---:|---:|---:|---:|']
    for kind in KINDS:
        recording=next(s['recording'] for s in splits if s['kind']==kind)
        for m in ['fixed_direct','baseline_same_controller','persistence','deep_frozen','deep_online']:
            r=next(r for r in metrics if r['kind']==kind and r['recording']==recording and r['method']==m and r['seed']=='17' and r['protocol']=='shared' and r['partition']=='test_recorded_no_fault_labels')
            count=round(float(r['alarm_fraction'])*int(r['observations']))
            lines.append(f"| {KINDS[kind]} | {NAMES[m]} | {r['observations']} | {count} | {100*float(r['alarm_fraction']):.2f}% | {r['alarm_starts']} |")
    lines+=['',
    '**报警占比不是检出率，报警更多也不是精准率更高。** 缺少精确操作时间和正常/异常逐帧标签，因此不计算正式P/R/F1、准确率或误报率。完整模型与持值预测的报警轨迹非常接近；在显著偏移/冲击工况中，唯一基准旁路本来就能触发，暂未见深层预测带来明确独立贡献。','',
    '深网红线更高的一部分来自误差尺度校准和 max 融合，而不是故障概率更高。例如正常验证很静止时残差尺度落在0.25下限，相同标准化误差会被放大4倍；持值预测也有相同处理。红线与持值曲线几乎重合，说明不能把这种风险升高归功于深层结构。','',
    '## 7. 候选操作时间，供回忆核对','',
    '以下从原始曲线查看，未使用模型输出反推标签。它们是候选范围，不是精确故障真值；某些方法可能在候选范围前就已报警，不能把“窗口内存在报警”直接算作正确检出。可编辑 `results/annotations_to_review.csv` 填实际操作起止时间和类型，再进行独立标签计分。','',
    '| 记录 / 输入 | 候选范围的PC时间 | 原始信号现象 |','|---|---|---|']
    for r in candidates:lines.append(f"| {r['recording']} / {r['sensor']} | {r['first_pc_time']} ～ {r['last_pc_time']} | {r['candidate_change']} |")
    lines+=['',
    '## 8. 数据与部署边界','',
    '- 原始CSV均保持原样，SHA256记录在 `results/artifact_provenance.json`；无效数据是分析时排除，没有修改原文件。','- 缺少历史SR/MODE/DRM读回、采样状态和固件版本，不能恢复当时的真实有效带宽、测量稳定等待和物理每次读取时间。频率模型未训练，6维振动模型不等同于正式固件的7维频率模型。','- 原角度接近±180°的跨界还需要圆周角误差处理。本次保持原CSV数值，不偷偷解包改变输入；179°到约−100°本身也有明显姿态变化，但不能把线性差280°当成精确物理转角。','- 研究适配器直接调用现有训练核心，没有伪造sampling sidecar，也没有把 configuration_stable 或 verified 字段硬改成真。JSON使用 `recorded1124_research_v1`，明确 `synthetic=false`、`deployment_approved=false`；正式导出器拒绝这一研究schema，防止缺失元数据或6维输入悄悄成为生产权重。','- 正式 `include/TrainedMonitor.h`、节点固件和原NVS均未修改。本轮保存真实训练权重，但未烧录，未测能耗，也没有将不同启动姿态混入一个不断重置的正常基准。','- 正常训练目标只有128/128/24个，不能用3个随机初始化或525行回放结果冒充多批次独立实机实验；525包含多个策略、协议和种子的重复评估。','',
    '## 9. 文件与复现','',
    '| 文件 | 内容 |','|---|---|','| `results/audit.json` / `prefix64_audit.json` | 所有节点/启动段、有效帧、首64稳定性 |','| `results/split_plan.json` / `actual_splits.json` | 预先规定的分块、实际PC时间与有效样本数 |','| `models/*.json` / `*.checkpoint.pt` | 真实数据训练参数、最优权重和可续训优化器状态 |','| `results/normal_prediction_metrics.csv` | 27个网络的正常预测结果 |','| `results/metrics_runs.csv` | 525行策略回放汇总；没有伪造分类真值指标 |','| `results/trace_*.csv` | 原CSV行号、PC时间、输入、风险与报警逐点结果 |','| `results/annotations_to_review.csv` | 待核对的真实操作时间范围 |','| `validation.json` | 源数据完整性、无泄漏、权重落盘恢复和因果性验证 |','',
    '在项目根目录使用已安装训练依赖的Python运行：','',
    '```powershell',r'python docs\recorded_1124_comparison\audit_recordings.py',r'python docs\recorded_1124_comparison\plot_audit.py',r'python docs\recorded_1124_comparison\experiment_1124.py',r'python docs\recorded_1124_comparison\analyze_results.py',r'python docs\recorded_1124_comparison\verify_1124.py',r'python docs\recorded_1124_comparison\render_recorded_report.py','```','',
    '模型结构与通用训练依赖见 [V7网络说明](../deep_model_comparison/README.md)。脚本默认以所在项目 `data/1124` 为数据源，也可设置 `MONITOR_PROJECT` 指向另一份项目。重跑会覆盖此实验目录内结果；不会改原始录制CSV或正式模型头。','']
    (ROOT/'README.md').write_text('\n'.join(lines),encoding='utf-8')
if __name__=='__main__':
    main_figures();report();print('Rendered 6 recorded-data figures and report')
