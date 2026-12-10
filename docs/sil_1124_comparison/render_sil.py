from pathlib import Path
import csv,json,os
import numpy as np
os.environ.setdefault('MPLCONFIGDIR',str(Path(__file__).resolve().parent/'.mplcache'))
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
font_manager.fontManager.addfont('C:/Windows/Fonts/msyh.ttc')
plt.rcParams.update({'font.family':font_manager.FontProperties(fname='C:/Windows/Fonts/msyh.ttc').get_name(),'svg.fonttype':'path','axes.unicode_minus':False,'font.size':10})
ROOT=Path(__file__).resolve().parent;OUT=ROOT/'results';FIG=ROOT/'figures';FIG.mkdir(exist_ok=True)
METHODS=['fixed_slow','fixed_fast','fixed_threshold','baseline_adaptive','persistence_adaptive','deep_online']
LABEL=['固定慢','固定快','固定阈值','仅基准自适应','持值自适应','深网自适应'];KINDS={'tilt':'倾角','vibration6':'振动六维','distance':'距离'}
def read(path):
 with Path(path).open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def pick(rows,kind,plant,method,service=0):return next(r for r in rows if (r['kind'],r['plant'],r['method'],int(r['service_ms']))==(kind,plant,method,service))
def save(fig,name):
 for ext in ['png','svg']:fig.savefig(FIG/f'{name}.{ext}',dpi=170,bbox_inches='tight',facecolor='white')
 plt.close(fig)
def main():
 rows=read(OUT/'summary.csv');energy=read(OUT/'energy_break_even.csv')
 fig,axs=plt.subplots(2,3,figsize=(18,10))
 for col,kind in enumerate(KINDS):
  for line,plant in enumerate(['record_ceiling','zoh']):
   ax=axs[line,col];rs=[pick(rows,kind,plant,m) for m in METHODS];counts=np.array([float(r['reads']) for r in rs]);unique=np.array([float(r['unique_source_rows']) for r in rs])
   ax.bar(range(6),unique,color='#548db7',label='不同原始记录');ax.bar(range(6),counts-unique,bottom=unique,color='#e3b270',label='重复读取上一条记录')
   for i,n in enumerate(counts):ax.text(i,n+max(counts)*.02,f'{n:.0f}',ha='center',fontsize=9)
   ax.set(xticks=range(6),xticklabels=LABEL,title=KINDS[kind]+' · '+('原记录限制' if line==0 else '虚拟传感器保持上一值'),ylabel='测试窗口内读取次数',ylim=(0,max(counts)*1.2));ax.tick_params(axis='x',rotation=25);ax.grid(axis='y',alpha=.15);ax.set_axisbelow(True)
 fig.suptitle('C++ SIL：实际调度不同读取时刻，区分访问次数与新增源记录（4相位平均，服务时间0ms）',fontsize=15)
 fig.legend(*axs[0,0].get_legend_handles_labels(),loc='lower center',ncol=2);fig.tight_layout(rect=[0,.05,1,.94]);save(fig,'01_read_budget')
 fig,axs=plt.subplots(2,3,figsize=(18,9))
 for col,kind in enumerate(KINDS):
  rs=[pick(rows,kind,'zoh',m) for m in METHODS]
  for line,key in enumerate(['high_read_share','high_unique_coverage']):
   vals=[100*float(r[key]) for r in rs];ax=axs[line,col];ax.bar(range(6),vals,color=['#a4adb5','#b3bfc7','#a89862','#6eb3a6','#9a92bc','#578bb5'])
   if line==0:ax.axhline(float(rs[0]['high_time_share'])*100,ls='--',color='#a5543e',label='高分时间占比')
   ax.set(xticks=range(6),xticklabels=LABEL,title=KINDS[kind],ylabel='高分区间读取占比 %' if line==0 else '高分原始记录覆盖 %',ylim=(0,110));ax.tick_params(axis='x',rotation=25)
   for i,v in enumerate(vals):ax.text(i,v+1,f'{v:.1f}',ha='center',fontsize=9)
   if line==0:ax.legend(fontsize=9)
 fig.suptitle('C++ SIL：高分由所有策略共同的正常基准定义，g(B)≥0.2；不是故障标签',fontsize=15)
 fig.tight_layout(rect=[0,0,1,.94]);save(fig,'02_focus_coverage')
 fig,axs=plt.subplots(1,3,figsize=(17,5.6))
 for ax,kind in zip(axs,KINDS):
  r=pick(rows,kind,'zoh','deep_online');fast=pick(rows,kind,'zoh','fixed_fast');x=np.linspace(0,2.2,100)
  ax.plot(x,(float(r['reads'])+float(r['inferences'])*x)/float(fast['reads']),color='#427cab',label='深网：读取＋推理',lw=2)
  for m,c in [('fixed_fast','#8d979f'),('fixed_threshold','#ac985d'),('baseline_adaptive','#4b9d8b')]:
   ax.axhline(float(pick(rows,kind,'zoh',m)['reads'])/float(fast['reads']),ls='--',color=c,label=LABEL[METHODS.index(m)])
  ax.set(title=KINDS[kind],xlabel='单次推理能量 / 单次结果读取能量',ylabel='相对固定快策略的边际能量',ylim=(0,3));ax.grid(alpha=.15);ax.legend(fontsize=8)
 fig.suptitle('参数敏感性估算，不是实测功耗：忽略RLS/控制计算和持续供电、LoRa等共同开销',fontsize=14)
 fig.tight_layout(rect=[0,0,1,.9]);save(fig,'03_energy_sensitivity')
 fig,axs=plt.subplots(3,1,figsize=(17,9),sharex=True)
 traces={m:read(OUT/f'trace_vibration6_zoh_s0_p0_{m}.csv') for m in METHODS}
 origin=min(int(r['t_ms']) for tr in traces.values() for r in tr)/1000
 for i,m in enumerate(METHODS):
  tr=traces[m];tx=np.array([int(r['t_ms']) for r in tr])/1000-origin
  axs[1].scatter(tx,np.full(len(tx),i),s=3,label=LABEL[i])
  if m=='fixed_fast':
   axs[0].step(tx,[float(r['baseline_z']) for r in tr],where='post',color='#5d87ab');axs[0].set(yscale='symlog',ylabel='独立基准偏离 B')
  if m in ['fixed_threshold','baseline_adaptive','deep_online']:axs[2].step(tx,[int(r['interval_ms']) for r in tr],where='post',label=LABEL[i])
 axs[1].set(yticks=range(6),yticklabels=LABEL,ylabel='实际虚拟读取时刻');axs[2].set(ylabel='下次读取间隔 ms',xlabel='共同计分时间轴 s（以最早计分读取为零点）');axs[2].legend(ncol=3)
 for ax in axs:ax.grid(alpha=.15)
 fig.suptitle('振动结果读取调度：帧间保持上一值，0ms服务，0ms初始相位；重复读不产生新波形信息',fontsize=14)
 fig.tight_layout(rect=[0,0,1,.94]);save(fig,'04_read_timeline')
 lines=['# data/1124：采集控制器级 C++ SIL 回灌与资源效率','',
 '> 本实验讨论读取预算、资源集中程度和参数化能耗，不讨论精准率/F1。输入是同一批真实录制；虚拟传感器帧间保持属于仿真假设，不是新增实测数据。','',
 '已实际运行 C++：深网策略直接调用项目 `SamplingModel::observe()`、`intervalMs()` 与 `LongTermPredictor`，使用上轮真实记录训练的 seed17 权重。共288次虚拟采集运行，3个高分阈值形成864行指标。正式模型头、原始CSV和固件均未改动。','',
 '## 1. 回灌方式与边界','',
 '```mermaid','flowchart LR','  A[真实CSV及冻结64帧基准] --> B[虚拟传感器：原记录限制 / ZOH保持]','  B --> C[调度器到期才允许读取]','  C --> D[固定策略 / 无神经自适应 / 实际C++深网]','  D -->|下一次读取间隔| C','  C --> E[读取数、独立源记录、重复访问、高分集中度]','  E --> F[实测参数待填的能量公式]','```','',
 '| 项目 | 设定 |','|---|---|','| 输入 | 前一报告相同的三个留出段：倾角、振动六维V/D、距离 |','| 读取周期范围 | 倾角50–3000ms；振动250–1000ms；距离100–3000ms |','| 原记录限制 | 到期后只能取下一条真实观测，不能早于记录时间、不能重复同一条 |','| ZOH虚拟传感器 | 到期即读当时最新记录，直到下一条真实记录出现前保持不变；每次访问都计数 |','| 起始相位 | 0/250/500/750ms，每个策略相同；报告为四相位平均，非统计置信区间 |','| 读取服务时间敏感性 | 每次完成后再加0ms或50ms，后者仅为假设；不是已测Modbus时延 |','| 推理虚拟耗时 | 默认0ms，属乐观调度；主机真实执行不等于ESP32实时可达 |','| 资源范围 | 单传感器结果轮询，不含共享RS485仲裁、高频探测、切SR/带宽等待、Flash保存 |','',
 '**这里变化的是结果轮询周期，不能等同于振动传感器内部ADC的SR。** 原CSV缺少原始波形和配置回读，不能模拟SR变化后带宽、混叠、频率精度或传感器本体功耗。已有约1Hz记录无法证明帧间发生了什么；ZOH下每秒读20次，多数只是读到相同旧值。','',
 '训练主要使用约1Hz正常记录，虚拟快速读取会改变时间间隔与重复值分布。因此SIL能核对控制行为，不能证明这种快速输入分布下的实机检测质量。原数据由旧策略采集，缺失的反事实观测无法回灌还原。','',
 '## 2. 比较方案','',
 '- 固定慢、固定快：全程使用各自Tmax/Tmin。','- 固定阈值：B≥3.5转最快，B<2.1退回最慢；固定参数，无测试集调优。','- 仅基准自适应：保持相同g映射、d快升慢降与二次周期公式，移除预测误差。','- 持值自适应：用上一帧持值预测，使用正常验证集残差尺度校准。','- 深网自适应：实际C++深层网络＋受保护RLS，保留唯一基准。','',
 '固定基准来自各试验最初64条有效记录；启动段不重新学习，测试期间也不因切换读取周期修改基准。C++结束时逐维断言基准未变。测试计时区间沿用上一轮，启动历史仅预热，训练/模型加载耗能未计入。','',
 '## 3. 怎样衡量“检测点集中在高分部分”','',
 '所有策略共同使用冻结正常基准得到 `B=max|x−reference|/scale`，参考分数 `g(B)=max(0,B−3.5)/(max(0,B−3.5)+6)`。主表把 g(B)≥0.2（即B≥5）定义为高分区间，另输出0.1/0.5敏感性结果。它不是故障真值，也没有用各模型自己的风险曲线给自己划高分区。','',
 '| 指标 | 定义及意义 |','|---|---|','| 高分读取占比 | 高分区间内虚拟访问数/全部访问数；包括重复访问，表示预算分配方向 |','| 高分时间占比 | 按原始时间戳区间积分；提供固定均匀读取应有的参照 |','| 集中倍数 | 高分读取占比/高分时间占比；不能单独代表信息收益 |','| 高分独立源记录覆盖 | 被访问过的高分原始行/全部高分原始行，重复读取只算一次 |','| 重复比例 | 1−访问过的不同源行数/访问次数；不等于物理传感器真实冗余率 |','| 高分片段访问与延迟 | 相对于参考分数跨阈值的时间，不是故障检出率或真实异常延迟 |','',
 '![读取预算与重复访问](figures/01_read_budget.png)','','![集中程度与独立信息覆盖](figures/02_focus_coverage.png)','',
 '## 4. 主要结果：ZOH、0ms服务时间','',
 '以下均为4个初始相位均值，计分时间窗所有策略相同；小数次数来自平均。原记录限制、50ms服务、三个分数阈值的完整结果保存在CSV中。','',
 '| 传感器 | 方案 | 读取次数 | 高分读取占比 % | 集中倍数 | 高分源行覆盖 % | 重复比例 % |','|---|---|---:|---:|---:|---:|---:|']
 for kind in KINDS:
  for m in METHODS:
   r=pick(rows,kind,'zoh',m)
   lines.append(f"| {KINDS[kind]} | {LABEL[METHODS.index(m)]} | {float(r['reads']):.1f} | {float(r['high_read_share'])*100:.1f} | {float(r['concentration']):.2f} | {float(r['high_unique_coverage'])*100:.1f} | {float(r['duplicate_fraction'])*100:.1f} |")
 lines+=['','相对固定快策略，深网读取次数减少：'+ '；'.join(KINDS[k]+f" {(1-float(pick(rows,k,'zoh','deep_online')['reads'])/float(pick(rows,k,'zoh','fixed_fast')['reads']))*100:.1f}%" for k in KINDS)+'。**这是虚拟结果访问次数下降，不是整机节能百分比。**','',
 '振动高分时间只占约6.75%，深网将约14.50%的访问放到这些时间段，集中约2.15倍；但固定阈值约20.04%、2.97倍，读取更少，高分源行覆盖则略低。深网与持值策略非常接近，不能将整个调度收益归功于神经网络。倾角和距离本来就有很长时间偏离基准，因此其集中倍数上限也有限。','',
 '原记录限制下，最快策略也不能突破已有记录的时间分辨率；读数下降和覆盖变化见图中上排，不可拿ZOH中重复读取的节省外推为真实新增数据量收益。三个主片段的参考高分片段在这些相位下连固定慢策略也能访问到，所以片段访问率缺少区分度，不能据此宣称深网提高检出。','',
 '![真实虚拟调度轨迹](figures/04_read_timeline.png)','',
 '## 5. 能耗可以算到哪一步','',
 '定义 Er 为每次结果访问及公共处理的增量能量，Ei为一次网络推理的额外能量，Eu为一次RLS更新能量。测试窗口内近似：','',
 '`E = Nr×Er + Ni×Ei + Nu×Eu + T×Pbase + Ntx×Etx`','',
 '持续工作的传感器、ESP32公共任务、LoRa等开销可能占大头。默认假设LoRa仍每1s上报一次，各方案相同，因此少读RS485不自动减少CSV行数、无线包数或ADC采样数。没有提供实测电流，所以没有输出伪造的J或mW。','',
 '只比较边际读取＋推理，先忽略RLS、Flash与标量控制成本，可得到深网节能的乐观条件：','',
 '`Ei/Er < (Nr_对手 − Nr_深网) / Ni_深网`','',
 '| 传感器 | 对手 | 少读取次数 | 单次推理/单次读取能量上界 |','|---|---|---:|---:|']
 for r in energy:
  if r['plant']=='zoh' and int(r['service_ms'])==0:
   v=float(r['max_inference_energy_over_read_energy_optimistic']);lines.append(f"| {KINDS[r['kind']]} | {LABEL[METHODS.index(r['reference'])]} | {float(r['saved_reads']):.1f} | {v:.3f}"+('（负数：即使推理免费也不省）' if v<=0 else '')+' |')
 lines+=['','![能量参数敏感性](figures/03_energy_sensitivity.png)','',
 '例如相对固定快，倾角要求一次推理额外耗能低于约0.256次结果读取耗能，才有边际节能空间；计入RLS后条件更严格。**相对仅基准自适应，当前三个深网方案的访问次数均更多，且额外做网络计算；本实验没有给出其节能优势。** 相对固定阈值，振动深网也更多读，不能报告节能。','',
 '`results/energy_parameters.template.json` 中参数均为 null，表示未知而不是0。填入同一硬件实测的 Er/Ei/Eu、基础功率、单次发包能量后运行 `estimate_energy.py` 可输出参数化估算；它仍不是新的实机测量。主机C++耗时仅保存在轨迹作调试，未换算为ESP32耗时或能量。','',
 '## 6. 复现与验证','',
 '本次是控制器级SIL，C++真实执行的是深网编码、RLS、风险和周期计算；虚拟时钟/传感器与其他基线由专用驱动实现。不是完整ESP32/FreeRTOS/RS485/LoRa系统仿真。复制的源头文件在隔离build/include，生成的模型头只供此测试，不能复制到生产include。振动使用历史六维适配模型，未包含可靠频率或内部SR反馈。','',
 '验证包含288次成功执行、全部读取的因果性、原记录限制下无重复/无未来数据、C++固定基准断言。输出的864行包含多个分数阈值重复计分，不是864份独立物理实验。种子17权重不再训练，原始CSV、生产模型头均保持不变。','',
 '依赖：Python 3.10+、项目训练所用的NumPy/PyTorch（见上一份报告）、画图用Matplotlib，以及能编译C++17的主机编译器。当前渲染脚本使用Windows微软雅黑字体。独立统计验证和能量计算仅用Python标准库；完整验证要先运行回灌生成隔离build。','',
 '安装项目训练依赖后，在Windows主机设置g++/clang++路径或Zig0.13路径：','',
 '```powershell',r'$env:SIL_CXX="C:\path\to\clang++.exe"',r'python docs\sil_1124_comparison\run_sil.py',r'python docs\sil_1124_comparison\render_sil.py',
 r'python docs\sil_1124_comparison\validate_sil.py',
 '# 根据实测填写参数；null会被拒绝，不会自动按零估算',r'python docs\sil_1124_comparison\estimate_energy.py --parameters your_measured_parameters.json','```','',
 '| 文件 | 内容 |','|---|---|','| `driver.cpp` / `run_sil.py` | 虚拟时钟、传感器、策略调度与实际C++模型调用 |','| `results/metrics_runs.csv` | 864行：每相位、模式、服务延迟、策略和高分阈值 |','| `results/summary.csv` | 主阈值0.2，按4相位平均的72行结果 |','| `results/trace_*.csv` | 每次虚拟读取、源行、风险、下次周期、RLS与推理次数 |','| `results/energy_break_even.csv` | 对固定快、固定阈值和简单自适应的能量盈亏界限 |','| `validation.json` | C++执行与因果性验证、仿真范围 |','',
 '原录制数据审计、划分及训练权重见 [真实训练报告](../recorded_1124_comparison/README.md)。','']
 (ROOT/'README.md').write_text('\n'.join(lines),encoding='utf-8');print('Rendered 4 figures and SIL report')
if __name__=='__main__':main()
