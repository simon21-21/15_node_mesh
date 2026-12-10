"""Render two-policy recorded SIL charts and self-contained replay payload."""
from pathlib import Path
import csv,json,os,math
import numpy as np
ROOT=Path(__file__).resolve().parent;OUT=ROOT/'results';FIG=ROOT/'figures'
os.environ.setdefault('MPLCONFIGDIR',str(ROOT/'.mplcache'))
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
font_manager.fontManager.addfont('C:/Windows/Fonts/msyh.ttc')
plt.rcParams.update({'font.family':font_manager.FontProperties(fname='C:/Windows/Fonts/msyh.ttc').get_name(),'axes.unicode_minus':False,'svg.fonttype':'path','font.size':10})
METHODS=['fixed_threshold','deep_online'];LABELS=['固定阈值','深度学习'];COLORS=['#b2a06b','#5689b3']
KINDS={'tilt':'倾角','vibration6':'振动V/D','distance':'距离'}
FIELDS={'tilt':['Roll °','Pitch °'],'vibration6':['Vx mm/s','Vy mm/s','Vz mm/s','Dx μm','Dy μm','Dz μm'],'distance':['距离 mm']}
LIMITS={'tilt':[50,3000],'vibration6':[250,1000],'distance':[100,3000]}
def read(p):
    with p.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def pick(rows,kind,plant,method,service=0):return next(r for r in rows if (r['kind'],r['plant'],r['method'],int(r['service_ms']))==(kind,plant,method,service))
def save(fig,name):
    for ext in ['png','svg']:fig.savefig(FIG/f'{name}.{ext}',dpi=165,bbox_inches='tight',facecolor='white')
    plt.close(fig)
def main():
    FIG.mkdir(exist_ok=True);rows=read(OUT/'summary.csv');protocol=json.loads((OUT/'protocol.json').read_text(encoding='utf-8'))
    payload={'title':'data/1124 实际录制 C++ SIL 演示','methods':METHODS,'labels':LABELS,'cases':{}}
    for kind in KINDS:
        c=protocol['cases'][kind];d=c['dimensions'];source=[]
        input_path=ROOT/f'build/{kind}.txt'
        if not input_path.exists():input_path=ROOT/f'build_threshold/{kind}.txt'
        for line in input_path.read_text().splitlines():
            a=line.split();values=[float(v) for v in a[2:2+d]];b=max(abs((v-r)/s) for v,r,s in zip(values,c['reference'],c['scale']));g=max(0,b-3.5)/(max(0,b-3.5)+6)
            source.append([int(a[0]),int(a[1]),values,g])
        case=dict(name=KINDS[kind],recording=c['recording'],node=c['node'],fields=FIELDS[kind],reference=c['reference'],scale=c['scale'],limits=LIMITS[kind],duration=(c['end_ms']-c['evaluate_ms'])/1000,
            source=[[(r[0]-c['evaluate_ms'])/1000,r[1],r[2],r[3]] for r in source],runs={})
        for plant in ['record_ceiling','zoh']:
            for service in [0,50]:
                for phase in [0,250,500,750]:
                    case['runs'][f'{plant}:{service}:{phase}']={m:[[(int(r['t_ms'])-c['evaluate_ms'])/1000,int(r['source_index']),float(r['baseline_z']),float(r['risk']),float(r['demand']),int(r['interval_ms']),int(r['updates_this_call']),int(r['encoder_calls'])] for r in read(OUT/f'trace_{kind}_{plant}_s{service}_p{phase}_{m}.csv')] for m in METHODS}
        payload['cases'][kind]=case
    extension=ROOT/'results_threshold/payload_additions.json'
    if extension.exists():
        import hashlib
        extra=json.loads(extension.read_text(encoding='utf-8'))
        assert extra['base_protocol_sha256']==hashlib.sha256((OUT/'protocol.json').read_bytes()).hexdigest(),'Rerun threshold sensitivity for the current base protocol'
        payload['thresholds']=extra['thresholds'];payload['defaultThreshold']=4.5
        for kind,case in payload['cases'].items():case['thresholdRuns']=extra['cases'][kind]
    (OUT/'demo_payload.json').write_text(json.dumps(payload,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
    fig,axs=plt.subplots(2,3,figsize=(15,8.5))
    for col,kind in enumerate(KINDS):
        for line,plant in enumerate(['record_ceiling','zoh']):
            rs=[pick(rows,kind,plant,m) for m in METHODS];total=np.array([float(r['reads']) for r in rs]);unique=np.array([float(r['unique_source_rows']) for r in rs]);ax=axs[line,col]
            ax.bar([0,1],unique,color=COLORS,width=.55)
            ax.bar([0,1],total-unique,bottom=unique,color=COLORS,width=.55,alpha=.4,hatch='///')
            for i,v in enumerate(total):ax.text(i,v+max(total)*.035,f'{v:.1f}',ha='center')
            ax.set(xticks=[0,1],xticklabels=LABELS,ylabel='读取次数',ylim=(0,max(total)*1.2),title=KINDS[kind]+' · '+('原记录限制' if line==0 else '帧间保持'))
            ax.grid(axis='y',alpha=.15);ax.set_axisbelow(True)
    fig.suptitle('data/1124 实际录制回灌｜4个相位平均，服务时间0ms',fontsize=15)
    fig.text(.5,.01,'实色：访问过的不同源记录；斜线：重复访问同一源记录。读取次数不等于新增测量信息。',ha='center',fontsize=10)
    fig.tight_layout(rect=[0,.04,1,.94]);save(fig,'01_read_budget')
    fig,axs=plt.subplots(2,3,figsize=(15,8.5))
    for col,kind in enumerate(KINDS):
        rs=[pick(rows,kind,'zoh',m) for m in METHODS]
        for line,key in enumerate(['high_read_share','high_unique_coverage']):
            ax=axs[line,col];values=[float(r[key])*100 for r in rs];ax.bar([0,1],values,color=COLORS,width=.55)
            for i,v in enumerate(values):ax.text(i,v+1.5,f'{v:.2f}',ha='center')
            if line==0:ax.axhline(float(rs[0]['high_time_share'])*100,color='#a56755',ls='--',label='高分时间占比');ax.legend(fontsize=8)
            ax.set(xticks=[0,1],xticklabels=LABELS,ylim=(0,112),title=KINDS[kind],ylabel='高分区间读取占比 %' if line==0 else '高分源记录覆盖 %')
    fig.suptitle('资源集中程度｜帧间保持，0ms服务；高分统一定义为g(B)≥0.2',fontsize=14)
    fig.text(.5,.01,'高分由共同的冻结正常基准定义，不是故障真值；重复读取只在上排计入。',ha='center')
    fig.tight_layout(rect=[0,.04,1,.94]);save(fig,'02_focus_coverage')
    fig,axs=plt.subplots(3,3,figsize=(17,10),sharex='col')
    for col,kind in enumerate(KINDS):
        case=payload['cases'][kind];source=case['source'];time=np.array([r[0] for r in source]);scores=np.array([r[3] for r in source]);valid=time>=0
        axs[0,col].step(time[valid],scores[valid],where='post',color='#637e95');axs[0,col].axhline(.2,color='#a56755',ls='--',lw=1)
        axs[0,col].set(title=f"{KINDS[kind]} · 节点{case['node']}",ylabel='独立参考分数',ylim=(-.03,1.08))
        for i,m in enumerate(METHODS):
            trace=case['runs']['zoh:0:0'][m];t=[r[0] for r in trace];axs[1,col].step(t,[r[5] for r in trace],where='post',label=LABELS[i],color=COLORS[i],lw=1)
            axs[2,col].scatter(t,np.full(len(t),i),s=2,color=COLORS[i])
        axs[1,col].set(ylabel='下次读取间隔 ms');axs[1,col].legend(fontsize=8)
        axs[2,col].set(yticks=[0,1],yticklabels=LABELS,ylabel='实际读取时刻',xlabel='相对共同计分起点 s',xlim=(0,case['duration']))
    for ax in axs.flat:ax.grid(alpha=.12)
    fig.suptitle('真实数据驱动的控制过程｜帧间保持，0ms服务，初始相位0ms',fontsize=15)
    fig.tight_layout(rect=[0,0,1,.95]);save(fig,'03_control_timeline')
    fig,axs=plt.subplots(1,3,figsize=(15,4.8))
    for ax,kind in zip(axs,KINDS):
        deep=pick(rows,kind,'zoh','deep_online');fixed=pick(rows,kind,'zoh','fixed_threshold');x=np.linspace(0,2,100)
        ax.plot(x,(float(deep['reads'])+float(deep['inferences'])*x)/float(fixed['reads']),color=COLORS[1],label='深度学习：读取＋推理')
        ax.axhline(1,color=COLORS[0],ls='--',label='固定阈值：读取')
        ax.set(title=KINDS[kind],xlabel='单次推理能量 / 单次结果读取能量',ylabel='相对固定阈值的边际能量');ax.legend(fontsize=8);ax.grid(alpha=.15)
    fig.suptitle('能量参数敏感性｜未计RLS及共同开销，尚无实测功耗参数',fontsize=14)
    fig.tight_layout(rect=[0,0,1,.92]);save(fig,'04_energy_sensitivity')
    lines=['# data/1124：真实录制双方法演示实验','',
        '本页使用 **data/1124真实录制及真实数据训练的seed17权重**，实际重新执行C++控制器回灌。实验内容与[之前真实回灌](../sil_1124_comparison/README.md)一致，只将展示方案简化为固定阈值、深度学习。没有使用合成工况替代原始记录。','',
        '**可播放演示：** 打开本目录 [demo.html](demo.html)，选择传感器、回灌方式、服务时间及起始相位，按播放或拖动时间轴。页面为离线单文件，所有数据内嵌；显示的是实际C++运行导出的轨迹。','',
        '**固定阈值参数演示：** 播放器可切换3.5、4.0、4.5，当前默认4.5/2.7；本页原主实验表仍保留3.5/2.1。新增组的完整结果见[阈值参数对比](threshold_demo.md)。','',
        '![播放器画面](figures/05_player_preview.png)','',
        '## 1. 与之前真实回灌保持一致的设置','',
        '| 项目 | 本次设定 |','|---|---|',
        '| 实际执行 | 3路输入×2种回灌方式×2种服务时间×4相位×2方法＝96次C++运行 |',
        '| 计分 | 每次分别按0.1/0.2/0.5高分阈值计分，共288行；主表0.2，4相位平均，共24组汇总 |',
        '| 模型 | 既有真实录制训练的seed17研究权重，不重训；实际SamplingModel、LongTermPredictor及受保护RLS |',
        '| 固定阈值 | B≥3.5用最短读取周期，B<2.1退回最长周期；沿用真实SIL参数 |',
        '| 深度学习 | max(基准偏离、校准预测误差)形成需求d，T=Tmin+(Tmax−Tmin)(1−d)²；d快升慢降 |',
        '| 读取周期 | 倾角50–3000ms；振动250–1000ms；距离100–3000ms |',
        '| 回灌方式 | 原记录限制：到期后读取下一条真实记录；帧间保持：读取此刻最新记录，重复访问计数 |',
        '| 服务时间/相位 | 每次读取加0或50ms；起始相位0/250/500/750ms |',
        '| 正常基准 | 使用各输入最初64条有效观测得到的唯一基准与尺度，回灌中不重选 |',
        '| 匹配检查 | 所有确定性指标逐行匹配原真实SIL同方法结果；不比较主机执行时间噪声 |','',
        '推理的虚拟耗时仍设为0ms。这里只模拟单传感器结果轮询；没有共享总线仲裁、内部ADC的SR变化、高频探测、配置稳定等待或LoRa业务量变化。50ms是假设服务时间，不是实测总线时延。','',
        '## 2. 实际用了哪些数据','',
        '| 测量输入 | 文件 / 节点 / 时钟段 | 本次留出计分范围 |','|---|---|---|']
    for kind,c in protocol['cases'].items():
        s=c['split'];lines.append(f"| {KINDS[kind]} | {s['recording']} | 清洗后索引{s['test_score_start']}–{s['test_score_end']}；{s['test_score_end']-s['test_score_start']+1}条源观测 |")
    lines+=['',
        '保持前次划分：倾角和振动训练原始块0–191、验证块192–383，测试历史从384开始、392后计分；距离训练64–95、验证96–127、测试128起。训练/验证/测试没有为演示改分段。0..63是各自正常基准参考。详细有效目标窗口见原真实训练报告。','',
        '**三路输入不是三类实际异常标签。** 11月24日15:46文件的倾角与振动来自同一节点，同一次实际操作可以引起两路响应；这里分别比较两套采集控制器。11月23日距离片段也不被擅自确认成距离故障。遵守每文件一种实际异常的设定，候选登记仍见[逐文件核查](../teaching_model_demo/recording_review.md)。','',
        'data/1124的其他两个文件继续保留在审计中，本次不改变原协议将它们强行拼进测试。实际接收节点只有2、4、11、13的部分记录，未假设15节点都在线。温湿度与水浸没有被套入当前深网；温湿度复用字段也未当作倾角。距离无效哨兵、无效位、重复/非递增时间戳按原清洗规则排除。','',
        '## 3. 读取量与资源集中程度','',
        '共同参考：`B=max|x−reference|/scale`；`g(B)=max(0,B−3.5)/(max(0,B−3.5)+6)`。主表以g(B)≥0.2（B≥5）划高分区间。它来自同一源信号和唯一基准，不由某个模型自己的输出决定。','',
        '![读取预算](figures/01_read_budget.png)','',
        '![高分集中与源行覆盖](figures/02_focus_coverage.png)','',
        '主结果为帧间保持、0ms服务、4相位平均。百分数均先按每次运行计算再取平均；原记录限制、50ms服务与其他分数阈值结果一并保留。','',
        '| 输入 | 方法 | 读取次数 | 高分读取占比 % | 集中倍数 | 高分源行覆盖 % | 重复比例 % |','|---|---|---:|---:|---:|---:|---:|']
    for kind in KINDS:
        for m,label in zip(METHODS,LABELS):
            r=pick(rows,kind,'zoh',m)
            lines.append(f"| {KINDS[kind]} | {label} | {float(r['reads']):.2f} | {float(r['high_read_share'])*100:.2f} | {float(r['concentration']):.2f} | {float(r['high_unique_coverage'])*100:.2f} | {float(r['duplicate_fraction'])*100:.2f} |")
    lines+=['',
        '与固定阈值相比，深度学习读取次数：'+ '；'.join(KINDS[k]+f" {'减少' if float(pick(rows,k,'zoh','deep_online')['reads'])<float(pick(rows,k,'zoh','fixed_threshold')['reads']) else '增加'}{abs(1-float(pick(rows,k,'zoh','deep_online')['reads'])/float(pick(rows,k,'zoh','fixed_threshold')['reads']))*100:.1f}%" for k in KINDS)+'。','',
        '振动的高分源行覆盖约97.37%→98.68%，但读取约366.75→527.75次，且高分读取占比约20.04%→14.50%；额外覆盖伴随额外开销。倾角、距离读取下降，也要同时看独立源行覆盖和重复访问，不能仅凭读取更少就认定检测更好。','',
        '高分读取占比包括重复访问；高分源行覆盖对同一原始行只算一次；集中倍数＝高分读取占比/高分时间占比。以上都是采集预算与访问效率，**不是故障精准率或召回率**。原始记录约1Hz，帧间更快读取无法补回未记录的物理变化。','',
        '## 4. 从实测值到切换读取周期','',
        '![控制过程](figures/03_control_timeline.png)','',
        '图和播放器共同显示：冻结基准得到参考偏离；当前读取触发控制器计算；固定阈值按滞回规则选快/慢，深网按需求d连续改变间隔；调度器等到下次到期才读取。这是结果读取周期的变化，不是重新选正常值，也不是改变传感器内部采样频率。','',
        '播放器的计数对应所选单个相位；报告主表对应4相位平均，因此不能直接将某一相位整数次数与主表小数次数当成不一致。播放从留出计分窗口开始，之前的启动基准和上下文预热不重复计入本页次数。','',
        '## 5. 能耗估算','',
        '`E = Nr×Er + Ni×Ei + Nu×Eu + T×Pbase + Ntx×Etx`','',
        '读取、推理、RLS次数来自实际回灌。Er/Ei/Eu、持续功率和发包能量仍需硬件实测；模板中的null表示未知。LoRa仍按相同1秒上报假设，所以少读取不直接等于少发包。未输出实测J或mW。','',
        '若只看读取＋推理，忽略RLS和共同开销，深网相对固定阈值的边际节能条件是 `Ei/Er < (Nr固定−Nr深网)/Ni深网`：','',
        '| 输入 | 单次推理/单次读取能量上界 | 解释 |','|---|---:|---|']
    for kind in KINDS:
        e=next(r for r in read(OUT/'energy_break_even.csv') if r['kind']==kind and r['plant']=='zoh' and int(float(r['service_ms']))==0)
        bound=float(e['max_inference_energy_over_read_energy_optimistic']);lines.append(f"| {KINDS[kind]} | {bound:.3f} | {'还需扣除RLS等成本' if bound>0 else '读取已经更多，不能据此主张节能'} |")
    lines+=['',
        '![能耗敏感性](figures/04_energy_sensitivity.png)','',
        '## 6. 复现与验证','',
        '依赖同原真实回灌：Python训练依赖（NumPy/PyTorch）、Matplotlib、主机C++17编译器。Windows图表使用微软雅黑。先设置编译器：','',
        '```powershell',r'$env:SIL_CXX="C:\path\to\clang++.exe"',r'python docs\recorded_1124_demo\run_sil.py',r'python docs\recorded_1124_demo\validate_sil.py',r'python docs\recorded_1124_demo\render_demo.py',r'python docs\recorded_1124_demo\build_player.py',
        '# 按同一硬件实测填写参数后再估算',r'python docs\recorded_1124_demo\estimate_energy.py --parameters your_measured_parameters.json','```','',
        '脚本只在本目录build生成测试参数头和主机程序，不会写生产include/TrainedMonitor.h。记录、训练权重、原实验结果均保留。验证覆盖96次执行、读取因果性、调度间隔、唯一基准断言、指标重算、与原SIL逐行匹配及未知能耗参数拒绝。','',
        '实际输出：`results/trace_*.csv`（96份）、`metrics_runs.csv`（288行）、`summary.csv`（24行）、能耗模板和盈亏条件、`validation.json`、四组PNG/SVG及离线播放器。','']
    (ROOT/'README.md').write_text('\n'.join(lines),encoding='utf-8');print('Rendered recorded-data report, 4 figure groups, and player payload')
if __name__=='__main__':main()
