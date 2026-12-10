"""Publication-style vector architecture: tensors, convolution blocks and attention."""
from pathlib import Path
import json,os
import numpy as np
os.environ.setdefault('MPLCONFIGDIR',str(Path(__file__).resolve().parent/'.mplcache'))
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import Rectangle,Polygon,FancyArrowPatch,Arc,Circle,FancyBboxPatch

ROOT=Path(__file__).resolve().parent;FIG=ROOT/'figures'
FONT=Path('C:/Windows/Fonts/msyh.ttc')
if FONT.exists():
    font_manager.fontManager.addfont(str(FONT));plt.rcParams['font.family']=font_manager.FontProperties(fname=str(FONT)).get_name()
plt.rcParams.update({'axes.unicode_minus':False,'svg.fonttype':'path','font.size':10})
BLUE='#68b9e5';ORANGE='#f3bb7b';PURPLE='#a89bce';GREEN='#9bcea8';INK='#263648'

def draw():
    FIG.mkdir(parents=True,exist_ok=True)
    fig,ax=plt.subplots(figsize=(25,11));fig.patch.set_facecolor('white')
    ax.set(xlim=(0,32),ylim=(0,14));ax.axis('off')
    ax.text(.45,13.45,'时距感知深度时序网络',fontsize=23,weight='bold',color=INK)
    ax.text(.45,12.85,'Causal separable TCN  ·  4 residual blocks  ·  Temporal attention  ·  Protected online head',fontsize=13,color='#526172')
    ax.text(31.4,13.45,'17 Conv layers / 3,607 parameters',fontsize=13,ha='right',color=INK)
    ax.text(31.4,12.85,'64-step window · 15 inputs · 16 hidden channels',fontsize=11,ha='right',color='#526172')
    def text(x,y,value,size=10,**kw):ax.text(x,y,value,ha='center',va='center',fontsize=size,color=INK,**kw)
    def arrow(x1,y1,x2,y2,color=INK,style='-|>',lw=1.5):ax.add_patch(FancyArrowPatch((x1,y1),(x2,y2),arrowstyle=style,mutation_scale=15,color=color,lw=lw))
    def cuboid(x,y,w,h,color,label=None,size=10):
        depth=.19
        ax.add_patch(Polygon([(x,y+h),(x+depth,y+h+depth),(x+w+depth,y+h+depth),(x+w,y+h)],fc=color,ec=INK,lw=.8,alpha=.65))
        ax.add_patch(Polygon([(x+w,y),(x+w+depth,y+depth),(x+w+depth,y+h+depth),(x+w,y+h)],fc=color,ec=INK,lw=.8,alpha=.8))
        ax.add_patch(Rectangle((x,y),w,h,fc=color,ec=INK,lw=1))
        if label:text(x+w/2,y+h/2,label,size)
    # Actual input type: result histories, not raw ADC or EEG scalp maps.
    rng=np.random.default_rng(33);t=np.linspace(0,7,64)
    for j in range(7):
        values=.11*np.sin(t*(1+j*.04)+j*.5)+rng.normal(0,.02,64)
        ax.plot(.6+np.arange(64)/63*2.7,10.1+j*.24+values,color=plt.cm.viridis(.15+j*.1),lw=1.1)
    text(1.95,11.95,'传感器结果序列',12,weight='bold')
    text(1.95,9.5,'Vxyz / Dxyz / 可信频率\n距离或倾角单独建模',10)
    text(1.95,8.65,'真实 Δt + 上一帧创新量\n唯一正常基准 → 标准化',10)
    arrow(3.45,10.5,4.05,10.5)
    # Stacked input feature maps, shown schematically like a network paper.
    matrix=np.sin(np.arange(64)[None,:]*.2+np.arange(15)[:,None]*.3)
    for j in reversed(range(4)):
        x=4.2+j*.12;y=9.25+j*.13
        ax.imshow(matrix,extent=(x,x+1.25,y,y+2.3),cmap='GnBu',vmin=-1,vmax=1,aspect='auto',zorder=5-j)
        ax.add_patch(Rectangle((x,y),1.25,2.3,fill=False,ec=INK,lw=.8,zorder=6-j))
    text(4.95,8.7,'64 × 15',11,weight='bold');text(4.95,8.2,'z(7) + 创新(7) + Δt(1)',8)
    arrow(5.9,10.5,6.35,10.5)
    cuboid(6.45,9.35,.85,2.25,BLUE)
    text(6.88,10.48,'1×1\nConv\nReLU',10)
    text(6.9,8.75,'15 → 16',9)
    arrow(7.55,10.5,8,10.5)
    for block,x in enumerate([8.1,11.1,14.1,17.1]):
        # Each residual block visibly contains two separable conv modules.
        ax.add_patch(FancyBboxPatch((x,8.95),2.25,2.95,boxstyle='round,pad=.1',fc='#f6f8fc',ec='#9aa8b8',lw=1))
        text(x+1.12,11.65,f'Residual Block {block+1}',10,weight='bold')
        cuboid(x+.22,10.65,1.72,.48,BLUE,'DW Conv1D',9)
        cuboid(x+.22,10.02,1.72,.40,ORANGE,'PW Conv + ReLU',8)
        cuboid(x+.22,9.46,1.72,.40,BLUE,'DW + PW Conv',8)
        ax.add_patch(Circle((x+2.1,9.3),.14,fc='white',ec=INK,lw=1));text(x+2.1,9.3,'+',10)
        ax.plot([x+.05,x-.17,x-.17,x+2.1],[11.22,11.22,9.1,9.1],color='#748396',lw=1)
        arrow(x+2.1,9.1,x+2.1,9.2,lw=1)
        text(x+1.1,8.48,f'k = 3, dilation = {1<<block}',10)
        text(x+1.1,8.02,'16 × 64',9)
        if block<3:arrow(x+2.46,10.5,x+2.9,10.5)
    arrow(19.55,10.5,20.05,10.5)
    for j in reversed(range(4)):
        x=20.15+j*.08;y=9.35+j*.09
        ax.imshow(matrix[:12],extent=(x,x+.7,y,y+2.1),cmap='OrRd',aspect='auto',vmin=-1,vmax=1,zorder=5-j)
        ax.add_patch(Rectangle((x,y),.7,2.1,fill=False,ec=INK,lw=.7,zorder=6-j))
    text(20.7,8.65,'深层特征图\n16 × 64',9)
    arrow(21.35,10.5,21.85,10.5)
    cuboid(21.95,9.25,1.15,2.45,PURPLE)
    text(22.52,10.48,'Temporal\nAttention\n+ Mask',10)
    text(22.55,8.65,'α = softmax(q·H / 4)\n补零位置不参与池化',8)
    arrow(23.35,10.5,23.8,10.5)
    cuboid(23.9,9.35,.78,2.25,GREEN)
    text(24.29,10.48,'Pool\n+\nLast',9)
    text(24.35,8.75,'32 维',9)
    arrow(24.93,10.5,25.4,10.5)
    cuboid(25.5,9.35,.78,2.25,ORANGE)
    text(25.89,10.48,'FC\nTanh\n16',10)
    arrow(26.53,10.5,27,10.5)
    cuboid(27.1,9.35,.78,2.25,'#e3b2bb')
    text(27.49,10.48,'Linear\nHead\n16 → d',9)
    arrow(28.15,10.5,28.62,10.5)
    for j in range(7):ax.add_patch(Rectangle((28.72,9.1+j*.38),.28,.32,fc=plt.cm.Reds(.25+j*.1),ec='#7c4650',lw=.6))
    text(30.1,10.5,'预测残差 δ\n+ 上一帧\n→ 当前预测值',10)
    text(30.1,8.72,'d = 7 / 1 / 2',10,weight='bold')
    ax.plot([31.55,31.55,30.8],[10.45,6.95,6.95],color=INK,lw=1.3)
    arrow(30.8,6.95,30.8,6.65,lw=1.3)
    # Separate safety baseline branch, outside the neural encoder.
    ax.plot([3.4,3.65,29.7],[8.55,7.35,7.35],color='#c48a30',lw=1.6)
    text(16.3,7.60,'固定正常基准旁路：正常偏离始终参与异常判断；切档不重选基准',11)
    arrow(29.7,7.35,29.7,6.75,color='#c48a30')
    ax.add_patch(FancyBboxPatch((27.5,5.45),4,1.12,boxstyle='round,pad=.12',fc='#fff3dc',ec='#c48a30',lw=1))
    text(29.5,6.03,'max(正常偏离, 校准预测误差)\n风险 / 需求 d → 读取周期与测量档位',10)
    # Zoom: not just abstract boxes; show the actual residual computation.
    ax.add_patch(Rectangle((.5,3.35),15.7,2.85,fc='#fafcff',ec='#b7c3d1',lw=1))
    text(2.1,5.83,'残差块展开',12,weight='bold')
    xs=[1.25,3.65,6.05,8.45,10.85]
    labels=['输入 X','DW Conv\nk=3, dilation=r','PW Conv\n1×1 + ReLU','DW Conv + PW\n相同 dilation=r','ReLU\nX + 0.5 F(X)']
    cs=['#e9eef4',BLUE,ORANGE,BLUE,GREEN]
    for x,label,color in zip(xs,labels,cs):cuboid(x,4.0,1.85,1.12,color,label,9)
    for a,b in zip(xs,xs[1:]):arrow(a+2.08,4.55,b-.06,4.55,lw=1)
    ax.plot([2.1,2.1,11.78],[4,3.72,3.72],color='#748396',lw=1)
    arrow(11.78,3.72,11.78,4,lw=1)
    text(14.45,4.65,'4 个块：r = 1, 2, 4, 8\n时域感受野：61 个观测\n全部卷积权重参与离线训练',9)
    # Zoom: actual attention curve from a trained synthetic bundle if present.
    ax.add_patch(Rectangle((16.6,3.35),10.3,2.85,fc='#fdfbff',ec='#b7c3d1',lw=1))
    text(21.75,5.83,'时间注意力：在历史中选择有用信息',12,weight='bold')
    positions=np.arange(64);weights=np.exp(np.sin(positions*.21)+positions*.015);weights/=weights.sum()
    for j,v in enumerate(weights):ax.add_patch(Rectangle((17.15+j*.135,4.05),.09,v*22,fc=PURPLE,ec='none'))
    text(21.8,3.65,'64 个历史位置 → 加权池化 + 最后时刻 → 32 维（权重图为示意）',9)
    # Training / long-term operation beneath the network, keyed to actual code.
    captions=[(.55,9.8,BLUE,'电脑：端到端训练','正常录制数据 / Huber + AdamW\n按录制会话划分训练、验证、测试'),
        (11.2,9.8,GREEN,'ESP32：受保护在线更新','只更新输出头 RLS；异常期间冻结更新\n6 h 遗忘半衰期 / 24 h 权重回拉'),
        (21.85,9.65,ORANGE,'断电：保留权重与唯一基准','离线编码器在 Flash；在线头与协方差存 NVS\nA/B 双槽 + CRC；重启重新积累时序上下文')]
    for x,w,color,title,body in captions:
        ax.add_patch(Rectangle((x,.75),w,1.8,fc='white',ec='#bcc6d2',lw=.8))
        ax.add_patch(Rectangle((x,.75),.11,1.8,fc=color,ec='none'))
        text(x+w/2,2.15,title,11,weight='bold');text(x+w/2,1.38,body,9)
    ax.text(.55,.18,'网络层与维度对应实际代码；输入与特征图为示意。当前比较权重仅由合成数据训练，未部署为真实预训练权重。',fontsize=10,color='#7e5a30')
    for suffix in ['png','svg','pdf']:fig.savefig(FIG/f'01_deep_network.{suffix}',dpi=220,bbox_inches='tight',facecolor='white')
    plt.close(fig)
if __name__=='__main__':draw()
