"""Render the CURRENT oselm_v4 node logic as exportable PNG and SVG."""
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
from matplotlib.font_manager import FontProperties

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'docs/adaptive_sampling'
OUT.mkdir(parents=True,exist_ok=True)
FONT=FontProperties(fname='C:/Windows/Fonts/msyh.ttc')
plt.rcParams.update({'svg.fonttype':'path','axes.unicode_minus':False})
INK='#182d45'; BLUE='#2463a7'; GREEN='#12816f'; AMBER='#b4740c'; RED='#b64145'

def canvas(title,subtitle):
    fig,ax=plt.subplots(figsize=(20,11.25),dpi=180)
    fig.subplots_adjust(0,0,1,1)
    ax.set(xlim=(0,20),ylim=(0,11.25));ax.axis('off')
    fig.patch.set_facecolor('#f5f8fc')
    ax.text(.48,10.65,title,fontproperties=FONT,fontsize=25,color=INK,weight='bold')
    ax.text(.5,10.14,subtitle,fontproperties=FONT,fontsize=12.5,color='#566b80')
    return fig,ax

def box(ax,x,y,w,h,title,body='',color=BLUE,fs=14,fill='white'):
    p=FancyBboxPatch((x,y),w,h,boxstyle='round,pad=0.025,rounding_size=0.14',
                    facecolor=fill,edgecolor=color,linewidth=1.3,zorder=3)
    ax.add_patch(p)
    if body:
        ax.text(x+w/2,y+h-.24,title,ha='center',va='top',fontproperties=FONT,
                fontsize=fs+1,color=color,weight='bold',zorder=4)
        ax.text(x+w/2,y+.17,body,ha='center',va='bottom',fontproperties=FONT,
                fontsize=fs,color=INK,linespacing=1.6,zorder=4)
    else:
        ax.text(x+w/2,y+h/2,title,ha='center',va='center',fontproperties=FONT,
                fontsize=fs,color=INK,linespacing=1.6,zorder=4)

def arrow(ax,a,b,color=BLUE,dashed=False,style='arc3,rad=0'):
    ax.add_patch(FancyArrowPatch(a,b,arrowstyle='-|>',mutation_scale=17,color=color,
                linewidth=1.5,connectionstyle=style,linestyle='--' if dashed else '-',zorder=2))

def label(ax,x,y,text,color=BLUE,size=11):
    ax.text(x,y,text,ha='center',va='center',fontproperties=FONT,fontsize=size,color=color,
            bbox=dict(facecolor='#f5f8fc',edgecolor='none',pad=2),zorder=5)

def panel(ax,x,title,color):
    p=FancyBboxPatch((x,2.7),6.1,7.05,boxstyle='round,pad=0.02,rounding_size=0.2',
                     facecolor='#eaf0f7',edgecolor='none',zorder=0)
    ax.add_patch(p)
    ax.text(x+.23,9.36,title,fontproperties=FONT,fontsize=17,color=color,weight='bold')

def save(fig,name):
    for ext in ('png','svg'): fig.savefig(OUT/f'{name}.{ext}',dpi=180,facecolor=fig.get_facecolor())
    plt.close(fig)

fig,ax=canvas('节点端自适应采样框图｜当前代码 oselm_v4',
    '节点 1–15 共用  ·  不同物理设备独立模型与期限  ·  采样、无线调度、墨水屏分别运行')
panel(ax,.45,'① 采集与有效性',BLUE)
panel(ax,6.95,'② 学习（振动 / 距离 / 倾角）',GREEN)
panel(ax,13.45,'③ 硬件执行与确认',AMBER)
box(ax,.8,7.7,5.4,1.28,'独立到期调度 → 读取一个设备',
    '共享 RS485 串行访问；单次请求仍同步等待\nLoRa 任务独立运行',fs=12.7)
box(ax,.8,6.28,5.4,.84,'校验：通信成功且数据有效？',fs=15)
box(ax,.8,4.53,5.4,1.2,'失败：本设备故障保护',
    '不训练；更新无效位与故障状态\n学习设备加快读取；温湿度/水浸保持固定',color=RED,fs=12.2)
box(ax,.8,3.05,5.4,.93,'保存每设备最新值、有效位和数据年龄',fs=13.5)
arrow(ax,(3.5,7.7),(3.5,7.15));arrow(ax,(3.5,6.28),(3.5,5.76),RED)
label(ax,3.77,6,'失败',RED)
arrow(ax,(6.2,6.7),(6.75,6.7),GREEN)
arrow(ax,(6.75,6.7),(6.75,8.3),GREEN)
arrow(ax,(6.75,8.3),(7.3,8.3),GREEN)
label(ax,6.56,7.15,'有效',GREEN)
box(ax,7.3,7.65,5.4,1.32,'5 秒预热 + 64 条稳定有效样本',
    '先回指定参考档（默认 1000 Hz）；基准冻结\n按 SR 保存独立基准和 OS-ELM 状态',color=GREEN,fs=12.0)
box(ax,7.3,5.58,5.4,1.72,'OS-ELM 非线性预测 + 递推更新',
    '12 个固定 tanh 单元 + RLS 更新输出权重\n基准偏离 / 预测残差 → 异常分数与需求 d\n未知 SR 未评分；候选基准须参考档复核',color=GREEN,fs=12.2)
box(ax,7.3,3.04,5.4,1.66,'独立调整 ESP32 读取间隔',
    '振动 250–1000 ms；距离 100–3000 ms\n倾角 50–3000 ms；故障仅影响本设备\n更新各自下次读取期限',color=GREEN,fs=12.7)
arrow(ax,(10,7.65),(10,7.33),GREEN);arrow(ax,(10,5.58),(10,4.73),GREEN)
box(ax,13.8,7.3,5.4,1.67,'WTVB02：内部 SR，10 档',
    '基率 = max（64，8f）；目标 = 基率 × (1+d)\n频率 20 s 过期；无证据时回退 1000 Hz\n频带 / 探测 / 缓降 → 写 SR 并读回',color=AMBER,fs=12.1)
box(ax,13.8,5.02,5.4,1.56,'SGF：测量工作模式',
    '独立需求 → 高精度 / 标准 / 高速\n写模式并读回；不虚构逐档内部 Hz\n升模式保持 30 s，降模式 60 s',color=AMBER,fs=12.6)
box(ax,13.8,3.04,5.4,1.36,'倾角 / 温湿度 / 水浸',
    '倾角：自适应轮询，未控制内部采样钟\n温湿度、水浸：固定 1000 ms 读取',color=AMBER,fs=12.4)
arrow(ax,(12.7,6.65),(13.8,8.1),AMBER);arrow(ax,(12.7,6.15),(13.8,5.8),AMBER)
arrow(ax,(12.7,3.8),(13.8,3.8),AMBER)
arrow(ax,(5.75,8.98),(5.75,9.13),BLUE)
arrow(ax,(5.75,9.13),(16.5,9.13),BLUE,True)
arrow(ax,(16.5,9.13),(16.5,8.98),BLUE)
label(ax,10.4,9.13,'有效频率 → 连续确认 / 20 s 有效期 → 带宽需求',BLUE,10.8)
box(ax,.5,.62,19,1.45,'④ 独立上报与显示',
    '按网页设置的 0.5 / 1 / 3 s 固定周期调度上报最新汇集值 → 网关 / 网页展示、保存日志\n采集状态约 15 s 一次；墨水屏约 30 s 一次。中间样本不会全部进入无线队列。',fs=13.4)
arrow(ax,(3.5,3.05),(3.5,2.1))
arrow(ax,(.8,6.7),(.65,6.7),BLUE,True)
arrow(ax,(.65,6.7),(.65,3.5),BLUE,True)
arrow(ax,(.65,3.5),(.8,3.5),BLUE,True)
ax.text(.52,.25,'依据：AdaptiveAcquisition.cpp / VibrationControl.cpp / OnlineELM.h；节点内学习与执行，实验参数仍需实机验证。',
        fontproperties=FONT,fontsize=10.4,color='#657b90')
save(fig,'node_adaptive_sampling_flow')

fig,ax=canvas('WTVB02 内部采样率控制｜当前实际决策流程',
    '需求 Hz ≠ 实测振动 Hz ≠ 已执行采样 Hz  ·  频率选择、保持与寄存器读回共同决定实际配置')
box(ax,.55,8.05,8.25,1.65,'A｜幅值学习需求',
    '按 SR 匹配的基准 + OS-ELM 预测 → 需求 d\n异常控制读取密度和有限裕量：1 ≤ (1+d) ≤ 2',color=GREEN,fs=13.5)
box(ax,11.2,8.05,8.25,1.65,'B｜独立可信频率跟踪',
    '带内 / 幅值门槛 / 连续 3 次相近 → 确认 f\n仅确认才能续期；20 s 过期；窄带探测不否定带外高频',fs=12.9)
box(ax,6.15,6.28,7.7,1.1,'f_base = max（64，8f）；f_req = f_base × (1+d)',
    '无有效 f：1000 Hz 回退；动态频带：0.5f–1.5f',color=GREEN,fs=12.8)
arrow(ax,(5.8,8.05),(8.0,7.41),GREEN);arrow(ax,(14.2,8.05),(12,7.41))
box(ax,6.15,4.54,7.7,1.12,'SR 候选档位筛选',
    '覆盖目标频带，兼顾 8f 下限和模型需求\n硬件不能满足时显示频带限制',color=AMBER,fs=13.4)
arrow(ax,(10,6.28),(10,5.69),GREEN)
box(ax,.55,4.22,4.8,2.75,'周期探测（自动频带模式）',
    '8000 Hz 高频探测 / 参考档独立约 30 s\n频率过期 → 1000 Hz 复查\n3 s + 3 次稳定读数（8 s 超时）\n新档候选满 64 样本 → 参考档复核\n切档后 ≥1 s 且剔除 2 次过渡观测',fs=11.2)
arrow(ax,(5.35,5.12),(6.12,5.12),BLUE,True);label(ax,5.75,5.42,'探测优先',BLUE,10)
box(ax,.55,2.05,4.8,1.5,'保持实际配置',
    '无可行候选 / 候选等于实际\n或配置尚未验证、尚未到重试时间',color=BLUE,fs=12.1)
box(ax,6.15,2.05,7.7,1.5,'普通升降档（探测切换除外）',
    '升档：尽快；普通降档间隔 ≥30 s\n探测往返不重置普通档位保持计时\n每次降低一个可覆盖频带的档位',color=AMBER,fs=12.8)
box(ax,14.65,2.05,4.8,1.5,'执行并读回 SR',
    '成功：稳定 ≥1 s，跳过 2 次训练\n失败：未确认，约 5 s 后重试\n下一轮读取 → 继续反馈',color=GREEN,fs=11.9)
arrow(ax,(7.1,4.54),(4.5,3.58));arrow(ax,(10,4.54),(10,3.58),AMBER)
arrow(ax,(13.85,2.8),(14.62,2.8),GREEN)
box(ax,.55,.42,18.9,1.03,'分档基准保护',
    '未知档位不跨档评分；仅在参考档连续 3 次正常且频率场景一致时启用新基准。20 s、30 s、8f 和 2 倍裕量均需实测校核。',color=GREEN,fs=12.1,fill='#effaf5')
save(fig,'wtvb02_rate_control_flow')

fig,ax=canvas('OS-ELM 节点在线预测器｜12 个非线性单元 + RLS 输出层更新',
    '振动、SGF、倾角各自独立学习；振动每个已验证 SR 档位另存基准与预测器权重 / 协方差')
box(ax,.65,7.55,5.4,1.9,'输入：历史特征与实际时间间隔',
    'D=6：三轴速度 + 三轴位移\nD=1：SGF距离；D=2：Roll / Pitch\n安装基准归一化；前值 / 趋势 / Δt',fs=13)
box(ax,7.3,7.55,5.4,1.9,'固定随机非线性映射',
    '输入维数 2D+1\n12 个 tanh 隐藏单元 + 1 个常数项\n投影参数固定；各节点可复现',color=GREEN,fs=13)
box(ax,13.95,7.55,5.4,1.9,'递推最小二乘输出层',
    '预测下一次归一化特征的变化量\n持久项 + 非线性残差 → 预测值\n输出维数 D；协方差矩阵 13×13',color=AMBER,fs=13)
arrow(ax,(6.05,8.5),(7.27,8.5));arrow(ax,(12.7,8.5),(13.92,8.5),GREEN)
box(ax,13.95,4.55,5.4,1.9,'新观测到达：先预测，再比较',
    '相对冻结基准的偏离\n预测误差与单步变化\n生成异常分数及需求 d',color=AMBER,fs=13)
arrow(ax,(16.65,7.55),(16.65,6.48),AMBER)
box(ax,7.3,4.55,5.4,1.9,'可信正常样本才更新输出权重',
    '全部特征基准偏离 / 预测误差 ≤6尺度\n递推更新输出权重和协方差\n遗忘因子 0.995^Δt；协方差有界',color=GREEN,fs=12.6)
arrow(ax,(13.95,5.5),(12.73,5.5),GREEN)
ax.plot([12.7,13.2,13.2,14.7],[6.0,6.0,7.0,7.0],color=GREEN,linewidth=1.5,zorder=2)
arrow(ax,(14.7,7.0),(14.7,7.52),GREEN)
label(ax,13.9,7.08,'更新输出权重',GREEN,10)
box(ax,.65,4.55,5.4,1.9,'保护与状态隔离',
    '大异常不更新预测器；基准不随异常迁移\n未知 SR 先收集候选，再参考档复核\n切档恢复对应状态，清除跨档时间上下文',color=RED,fs=12.1)
arrow(ax,(6.05,5.5),(7.27,5.5),RED,True)
box(ax,.65,2.2,18.7,1.3,'采集控制使用学习结果，但保留独立的物理约束',
    'd 决定读取间隔及 1–2 倍采样裕量；可信频率决定 8f 基础需求；SR 频带、故障保护及写后读回继续约束实际执行。',fs=13.3)
arrow(ax,(16.65,4.55),(16.65,3.53),AMBER)
ax.text(.68,.9,'这是无标签的非线性时序新颖性学习，不是已验证的危险等级分类器；合成学习测试不代表现场识别精度。',
    fontproperties=FONT,fontsize=13,color='#657b90')
save(fig,'oselm_prediction_flow')
print('Saved PNG + SVG diagrams to',OUT)
