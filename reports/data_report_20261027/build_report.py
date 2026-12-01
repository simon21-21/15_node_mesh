"""Build a publication-style bilingual, fully local data audit report.
Inputs are read only. Requires the project's research Python environment.
"""
from pathlib import Path
import sys,json,csv,gzip,math,hashlib,datetime,html,zipfile,unicodedata,textwrap,collections
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.font_manager import FontProperties
from matplotlib.patches import Polygon,Rectangle,FancyBboxPatch,RegularPolygon
from matplotlib.collections import PatchCollection
from matplotlib.colors import LogNorm,Normalize
from matplotlib.transforms import Bbox
from scipy.stats import norm
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).resolve().parent
FIG=OUT/'figures';FIG.mkdir(exist_ok=True)
PAPER=OUT/'paper_figures';PAPER.mkdir(exist_ok=True)
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'cave_monitor/scripts'))
from dataset0_model import gp_weights
sys.stdout.reconfigure(encoding='utf-8')
def read(p):return json.loads((ROOT/p).read_text(encoding='utf-8-sig'))
A=json.loads((OUT/'audit_summary.json').read_text(encoding='utf-8'));R=A['historical'];D=A['dataset0'];M=D['manifest']
real=np.load(OUT/'real_clean_view.npz');syn=np.load(OUT/'dataset0_view.npz');F=syn['features']
nodes=read('cave_monitor/data/Dataset0/nodes.json');sp=read('cave_monitor/dist/assets/Dataset0/spatial.json')
site=read('cave_monitor/dist/assets/site-constraints.json');clips=read('cave_monitor/dist/assets/coverage-inspections.json')['clips']
frames=sum([read(f'cave_monitor/dist/assets/Dataset0/day-{i}.json') for i in range(1,5)],[])
pilot=read('cave_monitor/data/Dataset0/pilot.json');fixed=M['fixed_ids'];refs=M['validation_ids']
font=FontProperties(fname='C:/Windows/Fonts/msyh.ttc')
plt.rcParams.update({'font.family':[font.get_name(),'DejaVu Sans'],'font.size':9,'axes.spines.top':False,'axes.spines.right':False,'axes.linewidth':.65,'axes.labelcolor':'#354451','axes.edgecolor':'#9BA8AF','xtick.color':'#596870','ytick.color':'#596870','grid.color':'#E6EBEE','grid.linewidth':.55,'pdf.fonttype':42,'ps.fonttype':42,'svg.fonttype':'none','axes.unicode_minus':False,'mathtext.fontset':'dejavusans'})
BLUE='#176A9A';TEAL='#008B82';ORANGE='#D98128';RED='#C55353';PURPLE='#7B61A8';INK='#172E40';GRAY='#667781';LIGHT='#F1F5F7'
colors=[TEAL,ORANGE,RED];pages=[];layout_issues=[]
def wrap(s,n):
 out=[]
 for para in str(s).split('\n'):
  buf='';count=0
  for c in para:
   w=1 if unicodedata.east_asian_width(c) in 'WF' else .53
   if count+w>n and buf:out.append(buf);buf='';count=0
   buf+=c;count+=w
  out.append(buf)
 return '\n'.join(out)
def text(fig,x,y,s,width=.88,size=9.3,color=INK,weight=None):
 n=width*595/max(size,1);s=wrap(s,n)
 fig.text(x,y,s,va='top',ha='left',fontsize=size,color=color,fontweight=weight,linespacing=1.7)
 return y-(s.count('\n')+1)*size*1.7/842-.012
def title(f,x,y,s,size=12):return text(f,x,y,s,size=size,color=INK,weight='bold')
def page(name,sub=''):
 f=plt.figure(figsize=(8.27,11.69),facecolor='white')
 f.text(.065,.974,'CAVE  /  DATA EVIDENCE REPORT',fontsize=8,color=BLUE,fontweight='bold')
 f.text(.935,.974,'27 OCT 2026',fontsize=8,color=GRAY,ha='right')
 f.add_artist(plt.Line2D([.065,.935],[.958,.958],transform=f.transFigure,color=BLUE,lw=1.1))
 f.text(.065,.929,name,fontsize=20,color=INK,weight='bold',va='top')
 if sub:text(f,.065,.886,sub,width=.87,size=9,color=GRAY)
 return f
def axes(f,rect,title_=None):
 ax=f.add_axes(rect)
 if title_:ax.set_title(title_,loc='left',fontsize=10,pad=10,color=INK,fontweight='bold')
 return ax
def table(f,x,y,w,headers,rows,widths=None,size=8.2):
 widths=np.asarray(widths if widths is not None else np.ones(len(headers)),float);widths/=sum(widths)
 for ri,row in enumerate([headers]+list(rows)):
  ss=[wrap(v,max(3,w*widths[i]*595/size-1.5)) for i,v in enumerate(row)]
  h=max(s.count('\n')+1 for s in ss)*size*1.5/842+.014
  f.add_artist(Rectangle((x,y-h),w,h,transform=f.transFigure,facecolor=BLUE if ri==0 else (LIGHT if ri%2 else 'white'),edgecolor='none'))
  xx=x
  for i,s in enumerate(ss):
   f.text(xx+.006,y-.008,s,va='top',fontsize=size,color='white' if ri==0 else INK,linespacing=1.5,fontweight='bold' if ri==0 else None)
   xx+=w*widths[i]
  y-=h
  f.add_artist(plt.Line2D([x,x+w],[y,y],transform=f.transFigure,color='#DCE4E8',lw=.5))
 if y<.065:layout_issues.append(('table_underflow',len(pages)+1,y))
 return y-.02
pdf=PdfPages(OUT/'CAVE_Data_Report_CN.pdf',metadata={'Title':'CAVE多模态监测数据与风险场审计报告','Author':'CAVE project data audit','Subject':'Historical acquisition logs and synthetic Dataset0; provenance, distributions and methods'})
def finish(f,slug,caption,source):
 num=len(pages)+1
 text(f,.065,.104,caption,width=.87,size=8.1,color=GRAY)
 f.add_artist(plt.Line2D([.065,.935],[.047,.047],transform=f.transFigure,color='#DCE4E8',lw=.6))
 f.text(.065,.031,source,fontsize=6.3,color=GRAY)
 f.text(.935,.031,f'{num:02d}',fontsize=8,color=BLUE,ha='right',weight='bold')
 # All visible text boxes are validated after draw.
 f.canvas.draw()
 renderer=f.canvas.get_renderer()
 for t in f.texts:
  bb=t.get_window_extent(renderer).transformed(f.transFigure.inverted())
  if bb.x0<.025 or bb.x1>1.005 or bb.y0<.005 or bb.y1>1.001:layout_issues.append(('text_bounds',num,t.get_text()[:35],list(bb.bounds)))
 pdf.savefig(f)
 f.savefig(FIG/f'{num:02d}_{slug}.svg')
 f.savefig(FIG/f'{num:02d}_{slug}.png',dpi=140)
 if num in [3,7,9,12,13,16,18,19,21]:
  boxes=[ax.get_tightbbox(renderer) for ax in f.axes if ax.get_visible()]
  bbox=Bbox.union(boxes).transformed(f.dpi_scale_trans.inverted()).expanded(1.04,1.06)
  for ext in ['pdf','svg','png']:f.savefig(PAPER/f'Fig_{num:02d}_{slug}.{ext}',bbox_inches=bbox,dpi=300)
 pages.append(dict(page=num,slug=slug,title=f.texts[2].get_text(),caption=caption,source=source))
 plt.close(f)
 print('Rendered',num,slug,flush=True)
def compact(n):return f'{n:,}'
def pct(a,b):return f'{100*a/max(b,1):.2f}%'
def mapbase(ax):
 ax.add_patch(Polygon(site['outer_boundary'],facecolor='#F5F7F8',edgecolor='#7C8D95',lw=.7,zorder=0))
 ax.add_patch(Polygon(site['partition_wall'],facecolor='white',edgecolor='#7C8D95',lw=.6,zorder=2))
 for p in site['obstacles']:ax.add_patch(Polygon(p,facecolor='#CBD4DA',edgecolor='#7C8D95',lw=.5,zorder=4))
 ax.set(xlim=(-4,16.1),ylim=(-4.2,4.8),xlabel='X / m',ylabel='Y / m');ax.set_aspect('equal');ax.grid(False)
def sensors(ax,labels=False):
 for n in nodes:
  isref=n['id'] in refs
  ax.scatter(n['x'],n['y'],s=18,marker='^' if isref else 'o',facecolor='white' if isref else INK,edgecolor=INK,lw=.7,zorder=5)
  if labels:ax.annotate(f"{n['id']:02d}",(n['x'],n['y']),xytext=(2,4),textcoords='offset points',fontsize=6.2,zorder=7)
# Full held-out spatial check, recomputed without modifying Dataset0 validation files.
refvals={}
with gzip.open(ROOT/'cave_monitor/data/Dataset0/observations.csv.gz','rt',encoding='utf-8',newline='') as fp:
 rd=csv.reader(fp);next(rd)
 for r in rd:
  if int(r[2]) in refs and r[7]=='1' and float(r[1])%300==0:refvals[(float(r[1]),int(r[2]))]=float(r[8])
byid={n['id']:n for n in nodes}
ws=gp_weights([byid[i] for i in fixed],[byid[i] for i in refs],sp['length_m'])
hold=[]
for fr in frames:
 ob={n['node_id']:n for n in fr['nodes']}
 if not all(ob[i]['known'] for i in fixed):continue
 for n,w in zip(refs,ws):
  target=refvals.get((fr['time_s'],n))
  if target is None:continue
  mu=.08+sum(a*(ob[i]['velocity']-.08) for a,i in zip(w['weights'],fixed))
  hold.append(dict(time_s=fr['time_s'],node_id=n,pred=mu,observed=target,sd=w['sd'],error=mu-target))
he=np.array([h['error'] for h in hold]);hs=np.array([h['sd'] for h in hold])
holdmetrics=dict(n=len(he),mae=float(abs(he).mean()),rmse=float(np.sqrt((he**2).mean())),coverage95=float((abs(he)<=1.96*hs).mean()))
assert len(he)==M['spatial_validation']['n']
assert abs(holdmetrics['rmse']-M['spatial_validation']['rmse_mm_s'])<1e-10
with (OUT/'spatial_holdout.csv').open('w',encoding='utf-8-sig',newline='') as fp:
 w=csv.DictWriter(fp,fieldnames=list(hold[0]));w.writeheader();w.writerows(hold)


# 01 — Opening / data scope
f=page('多模态监测数据与风险场','历史采集记录 × 四天合成 Dataset0  |  可复核的数据可视化与方法报告')
text(f,.065,.817,'数据可视化审计报告',size=26,color=BLUE,weight='bold')
text(f,.065,.752,'以原始记录为统计单位；以采样事件为训练单位；\n以有明确物理含义的观测构建空间估计。',size=14,width=.85)
cards=[('68,891','历史原始记录','14 个采集会话'),('34,410','V4 重审唯一记录','50,077 条 V4 原始行'),('3,274,643','Dataset0 合成观测','96 小时 / 15 个位置')]
for i,(value,label,detail) in enumerate(cards):
 x=.065+i*.3
 f.add_artist(Rectangle((x,.50),.27,.145,transform=f.transFigure,facecolor=LIGHT,edgecolor='none'))
 text(f,x+.015,.625,value,width=.25,size=21,color=BLUE,weight='bold')
 text(f,x+.015,.570,label,width=.25,size=10,weight='bold')
 text(f,x+.015,.537,detail,width=.25,size=8,color=GRAY)
y=title(f,.065,.447,'主要发现')
for t in [
 '两份 V4 会话具有明确协议/单位元数据；12 份历史会话共 18,814 行仍需核查单位与场景，全部纳入盘点，不混入主分析。',
 '实测主分析仅使用协议、身份、通道与时钟校验后的唯一观测；Dataset0 独立统计，保留其合成来源与真实状态标签。',
 '风险值是实验异常评分。测点综合分数、振动空间分数、数据质量和演示覆盖率采用不同定义，不能互相替代。',
 '尚缺逐文件室内/隧道映射、设备校准证书、安装坐标与温控日志；距离单位和含重力加速度的解释须优先复核。']:
 y=text(f,.075,y,'• '+t,width=.85,size=9.6)
finish(f,'overview','图表采用统一配色、带单位坐标、明确分母和来源；证据截止 2026-10-27。Data0 在本报告中统一指项目中的 Dataset0。','[L1] data/*.csv; [L2] session JSON; [L3] Dataset0 manifest; [L4] read-only re-audit')
# 02
f=page('01  数据来源与分析边界','原始文件、派生标注、训练视图和演示资产分层管理')
rows=[
 ['历史采集全量','14 CSV / 68,891 行','2026-08-27—10-15（离散会话）','只读盘点；旧单位未确认'],
 ['V4 主分析','2 CSV / 50,077 原始行','10-15 09:54—10:33、10:47—14:58','协议 4；demo=false；场景仍待映射'],
 ['V4 去重视图',compact(R['unique_rows'])+' 行','累计会话跨度 4.83 h（非连续）','身份、时钟与通道掩码重新检查'],
 ['既有 labeled CSV','50,076 行','与两份 V4 会话对应','规则派生标签；不是独立损伤真值'],
 ['Dataset0 原始观测',compact(M['rows'])+' 行','96 h，合成时标 2026-10-01 UTC 起','12 固定测点 + 3 隐藏参考点'],
 ['Dataset0 窗口','69,120 节点·分钟','非重叠 60 s','实验状态目标；保留单位与可用性'],
 ['演示派生路线','3 个覆盖巡检 clip','独立 1×，约 95 s/次','不新增实测；P01—P06 不是传感器']]
y=table(f,.065,.818,.87,['层级','规模','时间/形式','解释'],rows,[1.15,1.4,1.85,2],8.2)
y=title(f,.065,y-.01,'证据链与版本')
y=text(f,.065,y,'raw CSV → session metadata → re-audit → masked unique view → figures / tables\nDataset0 observations ↔ sample_id ↔ ground truth / causal estimates → 60 s features\n演示的局部风险遮罩、虚拟巡检点和路线仅作为前端表现层。',size=10)
text(f,.065,y-.015,f"本次对 {A['integrity']['source_files']} 个输入文件计算 SHA-256；统计过程结束时均未改变。快照文件与当前 V4 原始 CSV 哈希一致，才复用原有重审函数。",size=9.5)
finish(f,'provenance','会话起止之间可能存在停机或缺口；时间跨度不是传感器累计有效工作时长。未把 SQLite、labeled 或 snapshot 的同源副本再次计数。','[L1–L4] audit_summary.json / historical_sessions.csv')
#03
f=page('02  历史采集规模与节点分布','全部 14 份原始文件均纳入；主分析资格由元数据决定')
ax=axes(f,[.11,.48,.81,.32],'(a) 会话 × 节点接收行数（对数色阶）')
mat=np.array([[r['node_counts'].get(str(i),0) for i in range(1,16)] for r in R['sessions']])
im=ax.imshow(np.ma.masked_where(mat==0,mat),aspect='auto',cmap='Blues',norm=LogNorm(vmin=1,vmax=mat.max()))
ax.set_xticks(range(15),[f'{i:02}' for i in range(1,16)],fontsize=7)
names=[r['filename'].replace('sensor_mesh_','').replace('.csv','') for r in R['sessions']]
ax.set_yticks(range(len(names)),[n[4:8]+' '+n[9:15]+('  V4' if r['eligible'] else '') for n,r in zip(names,R['sessions'])],fontsize=6.8)
ax.set_xlabel('Node ID');f.colorbar(im,ax=ax,fraction=.022,pad=.02,label='records')
ax=axes(f,[.11,.22,.81,.18],'(b) V4 原始接收行与重审后的唯一采样')
ids=np.arange(1,16);nr=np.array([r['raw_rows'] for r in R['nodes']]);nu=np.array([r['unique_rows'] for r in R['nodes']])
ax.bar(ids-.18,nr,.36,color='#B7CAD6',label='raw received')
ax.bar(ids+.18,nu,.36,color=BLUE,label='audited unique')
ax.set_xticks(ids,[f'{i:02}' for i in ids]);ax.set_ylabel('records');ax.set_xlabel('Node ID');ax.legend(frameon=False,fontsize=8,ncols=2)
text(f,.065,.158,'两份 V4 会话的合法节点并集仅覆盖 10 个 ID；S03 仅有末段 6 条原始记录。\n非法 ID 143 出现 1 次，已隔离。短时出现全部 15 节点不等于长期均匀覆盖。',size=9.3)
finish(f,'historical_coverage','颜色空白表示该会话没有此节点记录；不等于设备故障。节点 ID 不是物理坐标，历史采集未据此映射到 U 型隧道。','[L1] historical_sessions.csv; [L4] recomputed V4 unique view')
#04
f=page('03  数据类型与传感器能力','结构性不适用与数据缺失分别表示；实测 20 个候选通道')
from research.common import FIELDS,CAPABILITY
ax=axes(f,[.13,.52,.78,.27],'(a) 固件定义的节点—模态能力')
cap=np.array([[1,int(i in list(range(1,4))+list(range(13,16))),int(i in (4,5,6)),int(i in range(7,13)),int(i in (7,8,9,13,14,15))] for i in range(1,16)])
ax.imshow(cap,aspect='auto',cmap=matplotlib.colors.ListedColormap(['#EDF1F4',BLUE]),vmin=0,vmax=1)
ax.set_xticks(range(5),['振动 + 片温','测距','倾角','环境温湿度','水浸状态'])
ax.set_yticks(range(15),[f'S{i:02}' for i in range(1,16)],fontsize=7)
y=table(f,.065,.45,.87,['类型','字段与单位','数据含义 / 适用范围'],[
 ['连续幅值','acc xyz / g；vel xyz / mm·s⁻¹\n disp xyz / μm；freq xyz / Hz','寄存器输出的三轴统计量或幅值；不是高频波形'],
 ['连续辅助量','distance_mm；roll/pitch/yaw_deg','绝对测距或姿态；研究视图使用初始参考差值'],
 ['环境量','sensor_temp_c；ambient_temp_c\nrelative_humidity_pct','芯片温度、环境温度、相对湿度，分别保存'],
 ['离散量','leak_raw ∈ {0,1}；valid_mask','水浸极性待安装验证；有效性不是物理风险'],
 ['通信与时序','PC time；uptime；sequence；RSSI/SNR\nhops；via_node；report_interval_ms','接收时刻、源时钟和无线质量；不是几何坐标']], [1,2.65,3.5],8.2)
finish(f,'modalities','实测硬件分组：S01–12 WTVB01，S13–15 WTVB02；倾角 HWT901B-485；测距 SGF；温湿度 FST100-2001；水浸 FST100-2113A。','[L5] NODE_MAP.csv; [L6] Protocol.h; [L7] SensorDrivers.cpp')
#05
f=page('04  采集参数与运行条件','“当前代码默认值”“会话记录值”“未记录”三种证据不互相代替')
param_rows=[
 ['周期档位','采样 / 上报 0.5、1、3 s；默认 1 s','当前 AppConfig.h；历史实际见第 8 节'],
 ['实测远程切档','normal=3 s；warning=1 s；high=0.5 s','会话 risk_config；命令 ACK/遥测确认'],
 ['本地自适应','稳定 3 样本后减频；显著变化加频','当前固件；采样/上报可有不同控制源'],
 ['传感器链路','RS485 / Modbus，9600 baud；超时 500 ms','当前默认值，不等于每份旧固件实参'],
 ['总线间隔','常规 40 ms；环境组 220 ms；环境重试 2 次','单次采集存在串行读数与重试时延'],
 ['无线链路','923 MHz；BW 500 kHz；SF7；CR 4/5；13 dBm','当前默认；历史射频档案未逐会话冻结'],
 ['Mesh','最多 4 跳；beacon 60 s；route timeout 180 s','路径质量与物理空间相关性需分开'],
 ['记录结构','PC ISO 时间 + 源 uptime + sequence','PC 接收时间非硬件同步采样时间'],
 ['Dataset0 周期','12 固定点 0.5/1/3 s；3 参考点 30 s','S01/S07/S13 哨兵至少 1 Hz'],
 ['Dataset0 环境','温度 19 + 1.8 sin(2πt/86400) + 0.025x °C','另加 σ=0.08 °C 高斯观测噪声'],
 ['实测温控 / 校准','温箱设定、安装材料、预热时间、参考器具未记录','只报告已观测温湿度，不宣称恒温试验']]
y=table(f,.065,.818,.87,['参数','当前实现 / 生成设定','证据与限制'],param_rows,[1.1,2.75,2.5],8.15)
text(f,.065,y,'前端刷新 10 Hz、Dataset0 检查点 300 s、视频 30 fps 和机器人 1× 演示属于显示尺度，均不是传感器采样率。',size=9.6)
finish(f,'acquisition_parameters','完整变量表、各会话周期计数及原始统计 CSV 随报告提供。当前默认配置仅用于复核实现，不能追认历史采集时的全部设置。','[L2] session risk_config; [L6–L8] AppConfig.h / main.cpp; [L9] generate_dataset0.py')
#06
f=page('05  分辨率、精度与不确定度','分辨率说明编码步长；精度需要参考器具、工况和校准记录')
precision_rows=[
 ['加速度','1/2048 g ≈ 0.000488 g','WTVB 原始 16g 换算；无本批次校准误差预算'],
 ['振动速度','0.01 mm/s','V4 无符号定点；不据此宣称 ±0.01 mm/s 精度'],
 ['振动位移','WTVB01：1 μm；WTVB02：1 或 0.01 μm','WTVB02 DRM 档位决定；需逐设备模式日志'],
 ['振动频率','0.1 Hz','寄存器幅值/频率特征；不能推断采样波形带宽'],
 ['片内温度','0.01 °C','传感器芯片温度，不等于空气温度精度'],
 ['倾角','180/32768° ≈ 0.00549°','编码分辨率；安装/磁干扰/动态误差未实测'],
 ['环境温湿度','0.1 °C；0.1 %RH','FST100-2001 寄存器步长；本批精度证据缺失'],
 ['距离','导出字段整数编码；物理标尺待核实','驱动注释称 μm，却未缩放写入 distanceMm'],
 ['水浸','二值原始状态','干/湿极性与响应延迟未独立验证'],
 ['时间','uptime 毫秒；PC 时间毫秒级记录','时间戳粒度不等于同步误差或采集抖动'],
 ['Dataset0','v 量化 0.01 mm/s；噪声 σ=0.006 mm/s','时间不确定度字段固定 20 ms，仅模拟元数据']]
y=table(f,.065,.818,.87,['量','编码 / 模拟设定','精度与条件'],precision_rows,[1.1,2.25,3],8.0)
y=title(f,.065,y-.005,'优先计量复核：SGF 距离通道',size=11)
text(f,.065,y,'现有 V4 元数据声明物理单位，但 SGF 驱动保留了未缩放的 32 位寄存器值。报告仅沿用字段名统计参考差值；在完成已知距离多点对照前，不把该轴解释为已溯源毫米，也不与 Dataset0 的毫米误差直接比较。',size=9.3)
finish(f,'metrology','建议补录每台设备序列号、量程、校准日期、参考器具不确定度、温度/湿度、安装方向及漂移；Type A/B 分量与合成噪声分别列明。','[L6–L7] Protocol.h / SensorDrivers.cpp; [L10] VIBRATION_UNITS_V4_CN.md; [R4] NIST TN 1297')
#07
f=page('06  实测数据的边际分布','仅使用重审后的唯一 V4 采样；有效通道分别计算 ECDF')
fields=['vel_x_mm_s','acc_z_g','sensor_temp_c','ambient_temp_c','relative_humidity_pct','distance_mm']
labels=['Velocity X / mm s⁻¹','Acceleration Z / g','Sensor temperature / °C','Ambient temperature / °C','Relative humidity / %RH','Distance change / export unit']
for k,(field,label) in enumerate(zip(fields,labels)):
 row=k//2;col=k%2;ax=axes(f,[.105+col*.465,.62-row*.217,.355,.155],f'({chr(97+k)}) {field}')
 c=FIELDS.index(field);v=np.sort(real['values'][:,c][real['mask'][:,c]]);idx=np.unique(np.linspace(0,len(v)-1,min(1500,len(v))).astype(int))
 ax.plot(v[idx],(idx+1)/len(v),color=BLUE,lw=1.1);ax.set_xlabel(label,fontsize=8);ax.set_ylabel('ECDF',fontsize=8)
 q=np.percentile(v,[1,99]);pad=max((q[1]-q[0])*.07,.05);ax.set_xlim(q[0]-pad,q[1]+pad);ax.set_ylim(0,1.02);ax.grid(alpha=.6)
 ax.text(.03,.80,f'n={len(v):,}\np01–p99 shown',transform=ax.transAxes,fontsize=6.9,color=GRAY)
text(f,.065,.155,'图内横轴聚焦 1%—99% 分位区间，尾部未从统计中删除；完整最小/最大值见 CSV。\n距离已按节点/启动 epoch 减去初始值；倾角采用环绕差分。不同传感器量的分布不直接混算。',size=9)
finish(f,'real_distributions','这是观测分布，不是“健康数据分布”。通过量程校验只代表语义可解析，仍可能含尖峰、干扰、温漂或真实物理事件。','[L4] semantic_check / load_session; channel_statistics.csv')
#08
f=page('07  温度、湿度与实验条件','可观测环境范围不等于受控温箱条件或传感器工作温度额定值')
ax=axes(f,[.11,.54,.78,.23],'(a) V4 环境温度 / 湿度：每分钟有效观测的中位数')
ax2=ax.twinx();ax2.spines['right'].set_visible(True);ax2.set_ylabel('Humidity / %RH',color=TEAL);ax2.tick_params(axis='y',colors=TEAL)
for c,col in [(17,BLUE),(18,TEAL)]:
 for si,inf in enumerate([i for i in R['sessions'] if i['eligible']]):
  start=datetime.datetime.fromisoformat(inf['start']).timestamp();end=datetime.datetime.fromisoformat(inf['end']).timestamp()
  t=real['time'];m=real['mask'][:,c]&(t>=start)&(t<=end);b=np.floor((t[m]-start)/60).astype(int);v=real['values'][m,c]
  keys=np.unique(b);med=np.array([np.median(v[b==k]) for k in keys])
  # Missing minutes stay missing; do not draw an invented interpolation across outages.
  full=np.arange(keys.min(),keys.max()+1);series=np.full(len(full),np.nan);series[keys-full[0]]=med
  xx=(start-real['time'].min())/3600+full/60
  (ax if c==17 else ax2).plot(xx,series,color=col,lw=1,label=('temperature / °C' if c==17 else 'humidity / %RH') if si==0 else None)
ax.set(xlabel='Elapsed time from first session / h',ylabel='Temperature / °C');hh1,ll1=ax.get_legend_handles_labels();hh2,ll2=ax2.get_legend_handles_labels();ax.legend(hh1+hh2,ll1+ll2,frameon=False,ncols=2,fontsize=7);ax.grid(alpha=.5)
rows=[]
for field in ['ambient_temp_c','relative_humidity_pct','sensor_temp_c']:
 v=R['valid_channel_stats'][field]
 rows.append([field,f"{v['n']:,}",f"{v['min']:.2f} / {v['max']:.2f}",f"{v['p01']:.2f}–{v['p99']:.2f}",f"{v['median']:.2f}"])
for field in ['ambient_temp_c','humidity_pct']:
 v=D['stats'][field];rows.append(['D0 '+field,f"{v['n']:,}",f"{v['min']:.3f} / {v['max']:.3f}",f"{v['p01']:.3f}–{v['p99']:.3f}",f"{v['median']:.3f}"])
y=table(f,.065,.47,.87,['通道','有效 n','min / max','p01–p99','median'],rows,[2.1,1,1.4,1.4,.8],8.1)
text(f,.065,y-.005,'V4 环境温度出现 1.5–89.3 °C 的极端值；仅从量程校验无法判定它们是物理事件还是坏数，应与同位置参考温度、通信日志及人工事件记录复核。不能把这些极值表述为本次试验的温控设定。',size=9.5)
finish(f,'environment','蓝线用左轴 °C，绿线用右轴 %RH；中位数轨迹仅显示各自变化。原始极值保留在统计中，不进行无依据的截尾或温度补偿。','[L1–L4] audited unique observations; [L9] Dataset0 generator')


#09
f=page('08  实际周期与自适应采样','源 uptime 相邻差分与接收间隔单独分析；不以 UI 刷新率替代采样率')
ax=axes(f,[.11,.585,.81,.20],'(a) V4 唯一观测的相邻时间间隔')
for k,c,label in [('sample_periods',BLUE,'source uptime Δt'),('receive_periods',ORANGE,'PC receive Δt')]:
 v=np.sort(real[k]);v=v[v>0];idx=np.linspace(0,len(v)-1,min(2000,len(v))).astype(int)
 ax.plot(v[idx],(idx+1)/len(v),color=c,lw=1.2,label=label)
ax.set_xscale('log');ax.set(xlabel='Δt / s (log scale)',ylabel='ECDF',ylim=(0,1.01));ax.legend(frameon=False,fontsize=8);ax.grid(alpha=.6)
ax=axes(f,[.11,.31,.81,.18],'(b) Dataset0 各档位：记录比例 vs 近似时间暴露比例')
g=np.array([M['interval_counts'][str(v)] for v in [.5,1.,3.,30.]])
expo=g*np.array([.5,1,3,30])
xx=np.arange(4)
ax.bar(xx-.18,g/g.sum()*100,.36,color=BLUE,label='record share')
ax.bar(xx+.18,expo/expo.sum()*100,.36,color=TEAL,label='interval-weighted exposure')
ax.set_xticks(xx,['0.5 s','1 s','3 s','30 s\nreference only']);ax.set_ylabel('%');ax.legend(frameon=False,fontsize=7,ncols=2)
y=text(f,.065,.247,f"V4 源采样间隔中位数 {R['period_stats']['median']:.3f} s，p95={R['period_stats']['p95']:.3f} s，最大 {R['period_stats']['max']:.3f} s。长间隔可来自掉线、重启或未上报，不能仅据此计算真实丢包率。",size=9.5)
text(f,.065,y,'Dataset0：KF 预测方差 + GLR / CUSUM / NIS + 哨兵邻域唤醒。高频时段会占用更多记录；研究暴露时长与异常持续时间时须用时间权重，不能只按行求占比。',size=9.5)
finish(f,'sampling','Dataset0 暴露比例按 ΣΔt 近似，非精确边界积分；30 s 档仅属于三个验证参考点。未开展固定周期对照实验，不能从本图宣称节能或检测率提升。','[L4] source_identity; [L9/L11] Dataset0 generator / Monitor; [R1–R2]')
#10
f=page('09  数据质量：保留异常，隔离坏数','按模态保留有效数据；同源重发记录不计作新增独立采样')
pc=R['processing'];dup=sum(r['counts'].get('duplicates',0) for r in pc);clock=sum(r['counts'].get('clock_quarantine',0) for r in pc);bad=R['eligible_rows']-dup-clock-R['unique_rows']
ax=axes(f,[.13,.58,.77,.20],'(a) 两份 V4 会话的互斥行级去向')
vals=[R['unique_rows'],dup,clock,bad]
labels=['retained unique','duplicate reception','source-clock quarantine','identity / bits / parse']
ax.barh(range(4),vals,color=[BLUE,'#BBCBD6',ORANGE,RED]);ax.invert_yaxis();ax.set_yticks(range(4),labels,fontsize=8);ax.set_xlabel('rows')
for i,v in enumerate(vals):ax.text(v+300,i,f'{v:,}',va='center',fontsize=8)
ax.set_xlim(0,max(vals)*1.22)
ax=axes(f,[.14,.30,.73,.20],'(b) 唯一观测：按模态的有效比例（有能力节点为分母）')
vc=real['valid_counts'];ec=real['expected_counts'];ch=[0,13,14,17,19]
ratio=np.full((15,5),np.nan)
for n in range(15):
 for j,c in enumerate(ch):
  if ec[n,c]:ratio[n,j]=vc[n,c]/ec[n,c]
cmap=plt.get_cmap('YlGnBu').copy();cmap.set_bad('#E8EDF0')
im=ax.imshow(ratio.T,aspect='auto',vmin=0,vmax=1,cmap=cmap)
ax.set_xticks(range(15),[f'{i:02}' for i in range(1,16)],fontsize=7);ax.set_yticks(range(5),['vibration block','distance','inclination','environment','water'],fontsize=8)
f.colorbar(im,ax=ax,fraction=.025,pad=.02,label='valid fraction')
y=text(f,.065,.232,f"保留 {R['unique_rows']:,} 行，33,891 行至少一个有效模态；其余 519 行全掩码。另有 {sum(i['counts'].get('partial_quality',0) for i in pc):,} 行记录了部分通道质量问题；可独立使用的其他模态继续保留。上图的原因条数不重复相加为缺陷样本数。",size=9.3)
text(f,.065,y,'灰格表示无能力、无记录或无分母；不是 0% 可靠性。无效读数不按物理风险升高处理；可能真实的异常幅值不因“离群”自动删除。',size=9.3)
finish(f,'data_quality','行级去向是本次重审结果；旧 labeled 中的 is_unique_sample / training_eligible 是原导出规则产物，两者可能不同，不能直接沿用为最终质量结论。','[L4] research/dataset.py semantic_check / load_session; audit_summary.json')
#11
f=page('10  预处理与异常处理协议','实现事实与后续建议分别说明；原始记录和派生估计保持可追溯')
steps=[
 ['01  身份与版本','核查 protocol、node_id / kind、valid bits；V4 以外历史文件保留，暂不混入单位主分析。'],
 ['02  模态语义','有限数 + 合理编码范围；振动 13 通道、倾角 3 通道、环境 2 通道按传感器块保持完整。范围校验不是故障检测。'],
 ['03  事件去重','key=(node, inferred epoch, sample_uptime_ms)。识别 uptime 回绕、重启、乱序；异常源时钟跳变隔离，保留原行及原因。'],
 ['04  因果参考','距离取每节点/epoch 首个有效值之差；倾角差使用 wrap 到 [−180°,180°)。参考值不是独立健康真值。'],
 ['05  带掩码重采样','现有研究视图以 PC 接收时间 1 s 桶对齐，保留 mask、age、源行号、包数与 epoch；缺失值不伪造为 0。'],
 ['06  训练变换','训练部分拟合 median / IQR；每通道设置尺度下限。模型输入缺失位置的 0 是占位值，必须与 mask / age 一起使用。'],
 ['07  质量与物理异常','坏数隔离、结构性不适用留空、尖峰/漂移待核验、真实持续变化保留。未在本报告中对原数据做插补、滤波或重标注。']]
y=.815
for head,body in steps:
 y=title(f,.065,y,head,11)
 y=text(f,.085,y,body,width=.83,size=9.2)
y=title(f,.065,y-.006,'不规则采样的 60 s 窗口（Dataset0）',11)
y=text(f,.065,y,'权重 wᵢ = Δtᵢ；均值 μ = Σ(wᵢxᵢ)/Σwᵢ；方差 σ² = Σ(wᵢxᵢ²)/Σwᵢ − μ²。\nvalid_fraction = Σ有效 Δt / Σ全部 Δt。当前代码是右端点近似，边界积分误差最长约 3 s。',size=9.5)
finish(f,'preprocessing','建议新增试验使用硬件 boot_id、统一时钟及校准注册表。插补、温补、异常裁剪均应作为可配置派生版本保存，禁止覆盖 raw。','[L4] research/dataset.py/common.py; [L12] prepare_dataset0.py')
#12
f=page('11  Dataset0：由健康到不稳定','原始四天序列全范围分析；不采用前端局部聚焦遮罩')
xt=np.arange(5760)/1440
for k,(channel,label,cmap,vmin,vmax) in enumerate([(0,'(a) 60 s 时间加权振动均值 / mm s⁻¹','magma',0,.9),(4,'(b) 60 s 窗口内平均采样周期 / s','viridis',.5,3),(6,'(c) 窗口最大潜在实验状态（非观测分数）','YlOrRd',0,2)]):
 ax=axes(f,[.12,.64-k*.225,.76,.155],label)
 im=ax.imshow(F[:,:,channel].T,aspect='auto',extent=(0,4,11.5,-.5),cmap=cmap,vmin=vmin,vmax=vmax,interpolation='nearest')
 ax.set_yticks(range(12),[f'S{i:02}' for i in fixed],fontsize=6.6);ax.set_xticks([0,1,2,3,4]);ax.set_xlabel('Elapsed time / day',fontsize=8)
 for b in [1,2,3]:ax.axvline(b,color='white',lw=.4,alpha=.7)
 cb=f.colorbar(im,ax=ax,fraction=.02,pad=.02)
 if channel==6:cb.set_ticks([0,1,2])
text(f,.065,.155,'D1 为健康背景；D2 局部扰动与仪器偏移开始；D3 持续变化；D4 多点不稳定。\n24 次短时受控激励分散在四天内；图示均为模拟寄存器特征，不代表现场损伤扩展。',size=9.2)
finish(f,'dataset0_evolution','颜色来自 69,120 个非重叠窗口，不是 300 s 前端帧的插值。D0 的三轴速度按固定比例构造，不能据此进行真实三轴频谱或模态识别。','[L9] truth()/episodes(); [L12] features_60s.csv.gz')
#13
f=page('12  分布转移、类别与统计分母','潜在真值、观测评分和时间暴露采用不同定义')
ax=axes(f,[.13,.565,.76,.22],'(a) Dataset0 各数据划分的潜在窗口类别分布')
spl=['train','validation','test'];counts=np.array([[int(D['split_states'][s].get(str(i),0)) for i in range(3)] for s in spl]);bottom=np.zeros(3)
for j in range(3):
 v=counts[:,j]/counts.sum(axis=1)*100;ax.bar(spl,v,bottom=bottom,color=colors[j],label=['state 0','state 1','state 2'][j])
 for i in range(3):
  if v[i]>4:ax.text(i,bottom[i]+v[i]/2,f'{v[i]:.1f}%',ha='center',va='center',fontsize=8,color='white')
 bottom+=v
ax.set_ylabel('% of node-minute windows');ax.legend(frameon=False,ncols=3,fontsize=7,loc='upper left',bbox_to_anchor=(0,1.16))
ax=axes(f,[.13,.285,.76,.18],'(b) 固定节点观测：高分记录比例与时间加权比例')
rr=np.array(D['risk_record']);rt=np.array(D['risk_time']);xx=np.arange(4)
ax.bar(xx-.18,rr[:,2]/rr.sum(axis=1)*100,.36,color=BLUE,label='records: score ≥ 0.8')
ax.bar(xx+.18,rt[:,2]/rt.sum(axis=1)*100,.36,color=TEAL,label='Δt-weighted: score ≥ 0.8')
ax.set_xticks(xx,['D1','D2','D3','D4']);ax.set_ylabel('%');ax.legend(frameon=False,fontsize=7,ncols=2)
text(f,.065,.225,'潜在实验状态：潜在物理量的合成总分以 0.2 / 0.6 划分为 0 / 1 / 2。\n观测风险分档：估计总分以 0.45 / 0.80 划分；校验偏移、观测噪声和水浸会影响它。\n二者阈值不相同，不能当成同一个分类目标计算“准确率”。',size=9.5)
finish(f,'distribution_shift','训练集以健康窗口为主、测试集高状态显著增多，这是未来不稳定的压力测试，不是 IID 类别均衡基准；多节点窗口和相邻时刻也不独立。','[L9] ground-truth true_state; [L11] observed score; split_states / risk_time')
#14
f=page('13  风险值：量纲归一与聚合','风险值定义为实验异常程度；本报告不把它解释为坍塌概率')
ax=axes(f,[.11,.56,.81,.225],'(a) Dataset0 单模态分数函数')
v=np.linspace(0,1.1,300);ax.plot(v,np.clip((v-.18)/(.85-.18),0,1),color=BLUE,label='v: 0.18 → 0.85 mm/s')
ax.axhline(.45,color=ORANGE,ls='--',lw=.8,label='warning=0.45');ax.axhline(.8,color=RED,ls=':',lw=1,label='high=0.80')
ax.set(xlabel='Vibration amplitude / mm s⁻¹',ylabel='experimental score',ylim=(-.03,1.04));ax.legend(frameon=False,fontsize=8);ax.grid(alpha=.6)
y=title(f,.065,.492,'当前 Dataset0 节点计算')
y=text(f,.065,y,'g(x; a,b) = clip[(x−a)/(b−a), 0, 1]\nsᵥ = g(vₓ; 0.18, 0.85)\nsθ = g(|θobs − b̂θ|; 0.15°, 1.10°)\nsd = g(|Δdobs − b̂d|; 2 mm, 14 mm)\nRnode = max(有效振动分数, 有效辅助量分数, wet)\n判定：R < 0.45 为 normal；0.45 ≤ R < 0.80 为 warning；R ≥ 0.80 为 high。',size=10)
text(f,.065,y-.01,'这里的模态阈值是合成任务定义，未由实测健康分位数或结构安全规范标定。不同节点的有效模态数不同，max 聚合的误报机会也不同；后续需分模态和节点类型校准。',size=9.5)
finish(f,'risk_definition','Dataset0 estimates.raw_score 在 Monitor 内计算，未并入后续生成器追加的 wet；risk_score 才包含湿接点覆盖。两列不总是同口径，不能直接将差值全解释为漂移校正。','[L9] generator lines 99–109; [L11] Monitor.update')
#15
f=page('14  实测风险规则与解释偏差','两份 V4 会话使用的冻结配置；不得直接套用 Dataset0 阈值')
rule_rows=[
 ['振动速度 max|xyz|','正常 ≤20.8；满分 ≥70.1 mm/s','线性上升'],
 ['振动加速度 max|xyz|','正常 ≤0.3；满分 ≥2 g','未去重力；静止 1 g 可产生非零分数'],
 ['振动位移 max|xyz|','正常 ≤500；满分 ≥2000 μm','寄存器幅值'],
 ['距离','正常 1500–1600；偏离 100 导出单位满分','SGF 单位待核验；安装基线非普适'],
 ['倾角偏离','前 5 个有效样本中位数；0.5° → 2.0°','实现为直接角差；可能受 ±180° 边界影响'],
 ['倾角短时变化','最近 5 样本；至少 3 个有效；0.3° → 1°','极差评分'],
 ['环境温度','正常 5–35 °C；−10 / 55 °C 满分','双侧线性范围分数'],
 ['环境湿度','正常 20–80 %RH；5 / 95 %RH 满分','双侧线性范围分数'],
 ['水浸','相对启动原始状态发生变化 →1','未固定干湿极性；基线需人工确认'],
 ['读数不完整','valid bits 不全 →0.85','质量项混入物理风险，应分层解释'],
 ['等级滞回','warning 最近 3 次中 ≥2 次；high 立即','降级需稳定 5 次且等级保持 ≥10 s']]
y=table(f,.065,.818,.87,['分量 / 状态','会话配置','当前实现的解释'],rule_rows,[1.4,2.7,2.45],8.05)
text(f,.065,y,'旧标注 risk_score 的单位为 0–100；先除以 100 才能与 [0,1] 分数的数值格式对齐，但阈值、模态和标签语义仍然不同。score_band 为瞬时分档，risk_level 为有状态的滞回等级。',size=9.5)
finish(f,'real_risk_rules','本报告保留旧规则输出，不据此重标注“真实安全/不安全”。发布前建议分别输出 quality_score、modality_score 与经独立证据定义的 event_label。','[L2] *_session.json risk_config; [L13] tools/risk_analyzer.py')
#16
f=page('15  六边形区域的空间风险估计','同一物理量的 GP 估计；全场原始视图，不叠加巡检演示参考风险')
cells=sp['cells'];cx=np.array([c['x'] for c in cells]);cy=np.array([c['y'] for c in cells]);weights=np.array([c['weights'] for c in cells]);support=np.array([c['supported'] for c in cells])
for k,h in enumerate([12,36,60,84]):
 ax=axes(f,[.075,.635-k*.156,.80,.122],f'({chr(97+k)}) D{k+1} / {h} h')
 fr=frames[int(h*3600/300)];ob={n['node_id']:n for n in fr['nodes']};vel=np.array([ob[i]['velocity'] for i in fixed])
 risk=np.clip((.08+weights@(vel-.08)-.18)/(.85-.18),0,1)
 polygons=[Polygon([(x+.205*math.cos(j*math.pi/3),y+.205*math.sin(j*math.pi/3)) for j in range(6)]) for x,y in zip(cx,cy)]
 pc=PatchCollection(polygons,cmap='magma',norm=Normalize(0,1),linewidths=0,edgecolors='none');pc.set_array(np.ma.masked_where(~(support&all(ob[i]['known'] for i in fixed)),risk));ax.add_collection(pc)
 ax.set(xlim=(-4,16),ylim=(-4.1,4.6));ax.set_aspect('equal');ax.set_xticks([0,5,10,15]);ax.set_yticks([-3,0,3]);ax.tick_params(labelsize=6)
 sensors(ax,False)
 ax.set_xlabel('X / m',fontsize=7);ax.set_ylabel('Y / m',fontsize=7)
cax=f.add_axes([.905,.18,.015,.565]);f.colorbar(pc,cax=cax,label='vibration score')
text(f,.065,.147,'黑圆为固定点，空心三角为隐藏参考点。柱/色值 Rhex = g(μv; 0.18,0.85)，\n它只表示振动幅值空间估计；倾角、距离和水浸异常不自动传播为同一张区域风险图。',size=9.1)
finish(f,'spatial_maps','图中使用原有场地配置，未把历史实测节点位置强行配准；GP 跨墙相关是合成材料响应假设，不是机器人可通行性。','[L9/L11] spatial.json weights; original 300 s Dataset0 frames')


#17
f=page('16  测点附近如何计算：明确可复算公式','GP 不等同于距离衰减涂色；单元中心求值是显示近似')
y=title(f,.065,.816,'固定观测 → 高斯过程 → 六边形格心分数')
y=text(f,.065,y,'输入只使用 12 个固定点的同单位振动幅值 y；S06/S09/S15 不参与拟合。\n距离 dᵢⱼ 使用 XY 欧氏距离；kᵢⱼ = exp[−dᵢⱼ²/(2ℓ²)]。\nℓ=2.6 m，由独立 32 场合成预试验的留位置 RMSE 选择；nugget=0.04。',size=10)
f.text(.09,y-.003,r'$\mu(q)=0.08+\mathbf{k}_q^\top(K+0.04I)^{-1}(\mathbf{y}-0.08)$',fontsize=13,color=BLUE)
f.text(.09,y-.059,r'$\sigma(q)=0.22\sqrt{\max(0.0025,\ 1-\mathbf{w}_q^\top\mathbf{k}_q)}$',fontsize=12,color=BLUE)
y-=.121
y=text(f,.065,y,'wq = (K+0.04I)⁻¹kq；实现预存权重，允许负权重，不是只能取正的 IDW。\nRhex(q)=clip[(μ(q)−0.18)/0.67,0,1]；标准差在 mm/s 域解释，不能当作风险概率。\n支持范围：到最近固定点 ≤2.8 m；当前前端还要求全部固定输入 known。支持不足显示未知，不补零风险。',size=9.6)
cellidx=int(np.argmin((cx-8.47)**2+(cy-3.63)**2));c=cells[cellidx];fr=next(fr for fr in reversed(frames) if all(n['known'] for n in fr['nodes']))
ob={n['node_id']:n for n in fr['nodes']};vel=np.array([ob[i]['velocity'] for i in fixed]);ww=weights[cellidx];contrib=ww*(vel-.08);sel=np.argsort(abs(ww))[::-1][:5];mu=.08+contrib.sum();score=np.clip((mu-.18)/.67,0,1)
y=title(f,.065,y-.005,f"数值示例：q=({c['x']:.3f}, {c['y']:.3f}) m；t={fr['time_s']/3600:.2f} h",11)
rows=[[f'S{fixed[j]:02}',f'{ww[j]:+.5f}',f'{vel[j]:.4f}',f'{contrib[j]:+.5f}'] for j in sel]
rows.append(['其余固定点','—','—',f'{contrib.sum()-contrib[sel].sum():+.5f}'])
y=table(f,.065,y,.87,['输入','权重 w','v / mm·s⁻¹','w(v−0.08)'],rows,[1,1.4,1.6,1.8],8.4)
text(f,.065,y,f"加上先验均值 0.08 后，μ={mu:.5f} mm/s；σ={c['sd']:.5f} mm/s；Rhex={score:.4f}。\n六边形半径 0.205 m、面积约 {3*math.sqrt(3)/2*.205**2:.4f} m²；密网格不等于同等实际空间分辨率。",size=9.5)
finish(f,'spatial_formula','近场计算、未知区域与不确定度采用原始 Dataset0 参数；局部显示半径 0.85 m 仅为演示遮罩，不改变 ℓ、原始观测或风险计算。','[L11] kernel / gp_weights; [L14] app.js updateFields; [R3/R5] GP regression / placement')
#18
f=page('17  空间相关性与隐藏位置验证','独立位置评估，不把同一场的重复时刻视为独立试验')
ax=axes(f,[.12,.59,.35,.19],'(a) 独立预试验选参')
ls=[r['length_m'] for r in pilot['selection']];rms=[r['rmse'] for r in pilot['selection']]
ax.plot(ls,rms,'o-',color=BLUE);ax.scatter([2.6],[rms[-1]],s=55,facecolors='none',edgecolors=RED,lw=1.4)
ax.set(xlabel='RBF length scale / m',ylabel='LOO RMSE / mm s⁻¹');ax.grid(alpha=.5)
ax=axes(f,[.58,.59,.32,.19],'(b) 隐藏点预测')
ax.scatter([r['observed'] for r in hold],[r['pred'] for r in hold],s=2.5,alpha=.20,color=BLUE,rasterized=True)
ax.plot([0,.9],[0,.9],color=ORANGE,ls='--',lw=.8);ax.set(xlabel='withheld observation / mm s⁻¹',ylabel='GP mean / mm s⁻¹',xlim=(0,.9),ylim=(0,.9));ax.set_aspect('equal')
ax=axes(f,[.12,.285,.35,.19],'(c) 池化区间覆盖率诊断')
nominal=np.array([.5,.8,.9,.95,.99]);actual=np.array([(abs(he)<=norm.ppf((1+p)/2)*hs).mean() for p in nominal])
ax.plot(nominal,actual,'o-',color=TEAL,label='empirical');ax.plot([.5,1],[.5,1],ls='--',color=GRAY,lw=.8)
ax.set(xlabel='nominal central interval',ylabel='empirical coverage',ylim=(.45,1.02));ax.grid(alpha=.5)
ax=axes(f,[.58,.285,.32,.19],'(d) 固定点模型相关矩阵')
xy=np.array([[byid[i]['x'],byid[i]['y']] for i in fixed]);dist=np.linalg.norm(xy[:,None]-xy[None,:],axis=-1);K=np.exp(-dist**2/(2*2.6**2))
im=ax.imshow(K,cmap='Blues',vmin=0,vmax=1);ax.set_xticks([0,3,6,9],[f'{fixed[i]:02}' for i in [0,3,6,9]],fontsize=7);ax.set_yticks([0,3,6,9],[f'{fixed[i]:02}' for i in [0,3,6,9]],fontsize=7);f.colorbar(im,ax=ax,fraction=.04,pad=.02)
text(f,.065,.218,f"重新计算隐藏点 S06/S09/S15：n={len(he):,}，MAE={holdmetrics['mae']:.5f} mm/s，RMSE={holdmetrics['rmse']:.5f} mm/s；名义 95% 区间实际覆盖 {holdmetrics['coverage95']:.1%}。区间偏保守，不是已校准的工程置信度。",size=9.5)
text(f,.065,.153,'矩阵来自假设核函数而非历史实测相关系数。当前位置沿用场地配置，未运行互信息最优布点；Krause 等的近似最优保证不能转用于这套既定位置。',size=9)
finish(f,'spatial_validation','源观测每 300 s 与隐藏参考同刻配对；仅全部固定输入 known 时评估。空间留点与时间外推应分别验证，真实墙体/材料传播模型仍需现场试验。','[L9/L11] pilot + withheld stream; spatial_holdout.csv; [R3/R5]')
#19
f=page('18  反馈校验：估计偏移，保留状态变化','独立同模态计量参考可更新偏移；图像核验仅提供证据')
for k,(n,unit) in enumerate([(4,'deg'),(13,'mm')]):
 j=fixed.index(n);ax=axes(f,[.12,.565-k*.25,.78,.18],f'({chr(97+k)}) S{n:02} 辅助量 / {unit}')
 t=np.arange(5760)*60;day=t/86400
 true=np.zeros_like(day) if n==4 else 10*np.clip((day-2.5)/(3.8-2.5),0,1)**2*(3-2*np.clip((day-2.5)/(3.8-2.5),0,1))
 ax.plot(day,F[:,j,2],color=ORANGE,lw=.9,label='observed')
 ax.plot(day,F[:,j,3],color=BLUE,lw=1,label='bias-corrected')
 ax.plot(day,true,color=TEAL,lw=.9,ls='--',label='latent physical state (synthetic)')
 feedback=read('cave_monitor/data/Dataset0/feedback.json')
 for ev in feedback:
  if ev['nodeId']==n and ev['accepted']:ax.axvline(ev['time_s']/86400,color=GRAY,alpha=.15,lw=.6)
 ax.set(xlabel='Elapsed time / day',ylabel=unit,xlim=(0,4));ax.grid(alpha=.5);ax.legend(frameon=False,fontsize=7,ncols=3,loc='upper left')
rows=[]
for n in [4,13]:
 d=D['drift_recomputed'][str(n)]
 rows.append([f'S{n:02}',M['unit_specific_drift'][str(n)]['unit'],f"{d['n']:,}",f"{d['raw_mae']:.5f}",f"{d['corrected_mae']:.5f}",f"{(1-d['corrected_mae']/d['raw_mae'])*100:.1f}%"])
table(f,.065,.275,.87,['节点','单位','有效 n','校验前 MAE','校验后 MAE','降低'],rows,[.7,.7,1.2,1.5,1.5,1],8.3)
text(f,.065,.167,'原始 71 次反馈中 33 次接受计量偏移更新。只有同位置、同物理量、同单位参考，\n且 confidence≥0.9、age≤3 s、NIS≤25 时更新；拒绝事件也保留。',size=9.2)
finish(f,'feedback_drift','误差是同一合成时序的观测与潜在物理量之差，非跨现场泛化结果；未做随机对照，MAE 降低不能单独证明反馈策略的因果收益。','[L11] Monitor.calibrate; feedback.json; full-stream drift recomputation')
#20
f=page('19  自适应与反馈的闭环参数','控制策略、观测风险和计量偏移分开记录；模型不读取模拟真值')
loop_rows=[
 ['随机游走 KF','P⁻=P+QΔt，Q=2×10⁻⁷/s；R=0.012²','创新 ν=v−m；NIS=ν²/(P⁻+R)'],
 ['KF 更新','K=P⁻/(P⁻+R)；m←m+Kν；P←(1−K)P⁻','仅对有效新观测更新'],
 ['GLR','z=ν/√(P⁻+R)；maxₖ (Σz)²/(2k)','k∈{4,8,16,32}；阈值 12'],
 ['CUSUM','C←clip[C+min(4,|z|)−0.9,0,40]','阈值 8；NIS 阈值 16'],
 ['加频触发','有效且 Rnode≥0.45 或 GLR/CUSUM/NIS 超阈值','0.5 s；保持 45 s；降档间隔 ≥30 s'],
 ['健康选档','若 P+Q×3>0.00011 则 1 s，否则 3 s','S01/S07/S13 周期上限 1 s'],
 ['邻域传播','报警点周围欧氏距离 <2 m 的固定点唤醒','保持 15 s；不是通信路由邻居'],
 ['水浸覆盖','生成器确认 wet=1 后令周期为 0.5 s','独立于 Monitor 内的辅助量评分'],
 ['偏移更新','d=zobs−zref；Pᵦ⁻=Pᵦ+QᵦΔt；Qᵦ=2×10⁻⁷/s','b̂←b̂+Kᵦ(d−b̂)，保留真实参考量'],
 ['偏移观测方差','角度：σref²+0.015²；距离：σref²+0.1²','σref=0.02° 或 0.12 mm（合成）'],
 ['质量门控','同模态/共点；confidence≥0.9；age≤3 s','NIS≤25；接受后至少保持 30 s']]
y=table(f,.065,.818,.87,['过程','当前参数 / 公式','解释'],loop_rows,[1.15,3.1,2.5],8.0)
text(f,.065,y,'Lu 等 2026 文献提供 KF 稀疏监测、哨兵 GLR、局部唤醒框架；本实现采用离散档位、标量 KF 并补充 CUSUM 和偏移校验，不是逐项复现，也未做 SOTA 排名比较。',size=9.4)
finish(f,'adaptive_feedback_parameters','采样原因、next_interval、bias、NIS 和反馈拒绝原因均可追踪；当前 KF 是振动状态，偏移状态针对角度/距离，不跨单位混合更新。','[L9/L11] Monitor / generator; [R1] Lu et al. 2026; [R2] Leong et al. 2016')
#21
f=page('20  巡检演示与原始数据的边界','无人机下臂、无人车上臂；两者从左洞口进入')
ax=axes(f,[.08,.49,.84,.30],'(a) 最新派生覆盖巡检路线（clip 201）')
mapbase(ax)
clip=clips[0]
for r in clip['route']['robots']:
 p=r['path'];xx=[q['x'] for q in p];yy=[q['y'] for q in p];col=RED if r['name']=='uav' else BLUE
 ax.plot(xx,yy,color=col,lw=1.8,ls='-' if r['name']=='uav' else '--',label='UAV lower arm' if r['name']=='uav' else 'UGV upper arm',zorder=6)
 ax.scatter(xx[0],yy[0],s=50,marker='>',color=col,zorder=7)
sensors(ax,True);ax.legend(frameon=False,ncols=2,fontsize=8,loc='lower left')
rows=[
 ['原始 Dataset0','64 任务 / 71 反馈','原记录与模拟校验因果历史保留'],
 ['独立覆盖演示','3 个派生 clip；约 95 s / 次','冻结当时观测背景，额外参考风险仅作演示'],
 ['UAV','1.0 m/s；约 20.65 m','下臂；AGL 1.10 m，最大 1.50 m'],
 ['UGV','0.7 m/s；约 20.74 m','上臂；高风险参考点观察 20 s'],
 ['合并覆盖','94.8%（1,399/1,476 个 U 廊道格心）','格心距任一路径 ≤1.5 m；非相机视场标定'],
 ['P01—P06','必经巡检参考点','不是新测点；不能生成固定传感器校准真值']]
y=table(f,.065,.43,.87,['层级 / 平台','参数','解释'],rows,[1.25,2.3,3.2],8.3)
finish(f,'routes','导航几何是扫描参考与人工通行约束；不能据演示覆盖率宣称真实检测覆盖率或安全通行保证。派生图像反馈无计量参考，accepted=false。','[L15] coverage-inspections.json / coverage-demo.js; source Dataset0 immutable')
#22
f=page('21  训练、分析与数据结构','先分组划分，再拟合归一化；事件与真实标签禁止泄漏到输入')
manifest=read('research/artifacts/dataset/manifest.json')
rows=[
 ['历史 V4 现有视图','1 s 桶 × 15 节点 × 20 通道','values / mask / age / epoch / line / packets'],
 ['历史窗口','history=32 s；horizon=3 s；stride=3 s','2731 窗口；同会话按时间 60/15/10/15%'],
 ['历史分区','train 1108；val 286；cal 514；test 823','完整输入与未来目标不跨分区；重启上下文隔离'],
 ['Dataset0 观测','sample_id + hardware_id + boot_id + placement_id','time_s / interval / valid / modality values'],
 ['Dataset0 估计','sample_id → risk / bias / variance / NIS / interval','因果派生值，独立版本与计算参数'],
 ['Dataset0 特征','60 s 非重叠；69,120 个节点窗口','保留 aux_unit；有效率为时间加权比'],
 ['Dataset0 划分','train 34,500；val 17,220；test 17,280','另隔离 120 窗口；边界隔离 300 s'],
 ['Dataset0 标签','target_max_state / target_source','仅监督目标；真值、未来反馈不作为在线输入'],
 ['数据命名建议','source / site / session / node / hardware / placement / boot','真实场景与合成域分别报告，保留域标签']]
y=table(f,.065,.818,.87,['组成','当前结构 / 数量','训练与解释要求'],rows,[1.35,2.75,2.6],8.1)
y=title(f,.065,y-.01,'建模和分析时的限制',11)
for s in [
 '已有历史划分是单场景映射缺失时的时间回退方案；不能据此报告跨隧道、跨安装位置泛化。',
 '同一时刻所有节点及同一事件家族应归入同一划分。未来外部校验信息只能在到达后使用。',
 'Dataset0 当前 60 s 特征未包括环境温湿度和水浸状态，尽管窗口目标可能受 wet 影响；多模态任务应从 raw 生成带版本的新特征，不能悄悄混入目标列。',
 '报告以分布与数据审计为主，没有新增训练结果、分类准确率或跨现场性能结论。']:
 y=text(f,.075,y,'• '+s,width=.85,size=9.3)
finish(f,'training_protocol','历史训练 scaler 的 IQR 下限用于数值稳定，不是传感器精度。raw、truth、estimates、features 与可视化派生物应分别保存并通过键关联。','[L4] dataset/manifest.json + observations.npz; [L12] features_schema / splits.json')
#23
f=page('22  发表前需补齐的证据','图表可以直接用于数据说明；工程风险与现场泛化结论需要进一步验证')
gaps=[
 ['场景','逐会话 site_id、室内/台架/隧道标签、起止事件','当前 domain/site_id 仍为 unknown'],
 ['位置','测量坐标、坐标系、安装面/方向、位置不确定度','历史实测与 CAVE 15 点位置尚未配准'],
 ['计量','型号/序列号、量程、校准与温漂曲线、参考器具','分辨率不能替代精度；SGF 单位优先核对'],
 ['工况','温控设定、稳定时间、载荷类型/幅值、人工操作日志','实测极值和合成参数分开呈现'],
 ['事件真值','人工复核损伤/扰动、强度、起止、置信度','规则 risk_types 不是独立标签'],
 ['时间与通信','boot_id、同步误差、尝试/送达计数、命令 ACK','仅有接收 CSV 不能严格估计丢包率'],
 ['统计重复','独立日期/工况/位置；对照组与随机或交叉试验','百万行有时间相关，不等于百万独立试验'],
 ['方法验证','固定采样 / 方差触发 / 完整闭环的同预算对照','报告检测延迟、异常覆盖、成本和误报/小时'],
 ['空间验证','现场留位置、核函数对照、区间覆盖及传播试验','相关长度由现场预试验估计；不宣称最优布点']]
y=table(f,.065,.818,.87,['证据维度','应补录内容','当前状态'],gaps,[1.05,3.1,2.6],8.2)
y=title(f,.065,y-.015,'推荐的论文表述',11)
text(f,.065,y,'“我们对 14 份历史采集日志进行只读审计，并对两份具 V4 元数据的会话重新核验。另构建四天合成 Dataset0，以检验变采样、同模态偏移校验与振动空间估计的完整软件链路。实测与合成数据分别统计；目前结果描述数据性质与模拟行为，未证明结构失效预测或现场最优布点。”',size=10)
finish(f,'evidence_gaps','后续显著性评估宜按事件/会话进行 block bootstrap 或分层重复试验；不应对高度自相关的逐行误差直接套用独立样本置信区间。','[L1–L15] provenance audit; source metadata gaps explicitly retained')
#24
f=page('23  参考文献与可复现附件','算法文献支撑方法框架；本工程参数与验证结果以实际实现和文件为准')
sources=[
 ('R1','Lu, G., Sun, Y., Jiang, Y., Butler, B. (2026). Adaptive Sampling for Spatiotemporal Anomaly Monitoring in Wireless Sensor Networks. arXiv:2607.15235；arXiv 当前备注 accepted IEEE ISSC 2026。','https://arxiv.org/abs/2607.15235'),
 ('R2','Leong, A. S., Dey, S., Quevedo, D. E. (2016 revised). Sensor Scheduling in Variance Based Event Triggered Estimation with Packet Drops. arXiv:1511.04792v4。','https://arxiv.org/abs/1511.04792'),
 ('R3','Rasmussen, C. E., Williams, C. K. I. (2006). Gaussian Processes for Machine Learning. Chapter 2: Regression. MIT Press。','https://gaussianprocess.org/gpml/chapters/RW2.pdf'),
 ('R4','Taylor, B. N., Kuyatt, C. E. (1994). Guidelines for Evaluating and Expressing the Uncertainty of NIST Measurement Results. NIST TN 1297。','https://www.nist.gov/pml/nist-technical-note-1297'),
 ('R5','Krause, A., Singh, A., Guestrin, C. (2008). Near-Optimal Sensor Placements in Gaussian Processes: Theory, Efficient Algorithms and Empirical Studies. JMLR 9:235–284。','https://www.jmlr.org/papers/v9/krause08a.html')]
y=.818
for sid,body,url in sources:
 y=text(f,.065,y,f'[{sid}] '+body,size=9,width=.86)
 y=text(f,.085,y+.004,url,size=7.3,width=.82,color=BLUE)
y=title(f,.065,y-.008,'可复现附件',11)
y=text(f,.065,y,'audit_summary.json：全量统计、筛选口径与输入哈希。\nhistorical_sessions.csv：全部历史会话与资格。\nchannel_statistics.csv / sampling_period_statistics.csv：分位数与周期。\ndataset0_day_distribution.csv：逐日、逐节点、逐档位计数。\nspatial_holdout.csv：3,378 个隐藏位置-时刻配对与误差。\nfigures/：24 页报告图组的 SVG 与高分辨率 PNG。\nanalyze.py / build_report.py：仅写入报告目录的可复现脚本。',size=9.5)
text(f,.065,y,'附件中的派生视图使用来源版本标记；原始 CSV、Dataset0、固件、前端和已有风险配置均保持不变。',size=9.2)
finish(f,'references','文献核查日期 2026-10-27。文献的最优性、节能量或检测指标未作为本工程实测结论引用。所有图均由实际文件计算或由明确标注的当前实现公式生成。','References verified from primary sources; report build manifest and input SHA-256 attached')
pdf.close()
# machine-readable reproducibility / layout record
(OUT/'report_manifest.json').write_text(json.dumps(dict(title='CAVE多模态监测数据与风险场审计报告',pages=pages,spatial_holdout_recomputed=holdmetrics,layout_issues=layout_issues,source_hashes=A['integrity']['hashes'],environment=dict(python=sys.version,numpy=np.__version__,matplotlib=matplotlib.__version__),sources=[dict(id=x[0],reference=x[1],url=x[2]) for x in sources]),ensure_ascii=False,indent=2),encoding='utf-8')
# Self-contained report: SVG pages embedded; no CDN, fetch or live server.
nav=''.join(f'<a href="#page{p["page"]}">{p["page"]:02} {html.escape(p["title"])}</a>' for p in pages)
body=[]
for p in pages:
 svg=(FIG/f'{p["page"]:02}_{p["slug"]}.svg').read_text(encoding='utf-8')
 svg=svg[svg.index('<svg'):]
 body.append(f'<section id="page{p["page"]}" aria-label="{html.escape(p["title"])}">{svg}<p class="caption">{html.escape(p["caption"])}</p></section>')
doc='''<!doctype html><html lang="zh-CN"><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>CAVE 数据可视化报告</title><style>
:root{color-scheme:light}*{box-sizing:border-box}body{margin:0;background:#edf1f4;color:#172e40;font-family:"Microsoft YaHei",sans-serif}aside{position:fixed;width:260px;top:0;bottom:0;overflow:auto;padding:28px 18px;background:#fff;border-right:1px solid #d9e2e7}aside b{display:block;color:#176a9a;margin:0 10px 18px}aside a{display:block;font-size:12px;line-height:1.8;padding:6px 10px;text-decoration:none;color:#445863;border-radius:5px}aside a:hover,aside a.active{background:#edf4f8;color:#176a9a}main{margin-left:260px;padding:30px 4vw}.toolbar{max-width:880px;margin:0 auto 20px;display:flex;align-items:center;justify-content:space-between;gap:12px;font-size:12px;color:#667781}.toolbar button{background:#176a9a;color:white;border:0;padding:9px 16px;border-radius:5px;cursor:pointer}section{background:#fff;box-shadow:0 3px 20px #172e4010;max-width:880px;margin:0 auto 28px;scroll-margin-top:20px}section svg{display:block;width:100%;height:auto}.caption{font-size:12px;line-height:1.8;margin:0;padding:12px 32px 20px;border-top:1px solid #eef2f4;color:#667781}svg text{font-family:"Microsoft YaHei","SimHei",sans-serif}a:focus,button:focus{outline:2px solid #d98128}@media(max-width:900px){aside{position:relative;width:auto;max-height:230px}main{margin:0;padding:16px}.caption{padding:10px 18px}}@media print{aside,.toolbar,.caption{display:none}body{background:white}main{margin:0;padding:0}section{box-shadow:none;margin:0;page-break-after:always;max-width:none}@page{size:A4;margin:0}}
</style><aside><b>CAVE · DATA REPORT</b>'''+nav+'</aside><main><div class="toolbar"><span>24 页 · 历史采集 × Dataset0 · 可离线阅读</span><button onclick="window.print()">打印 / 保存 PDF</button></div>'+''.join(body)+'''</main><script>
const sections=[...document.querySelectorAll('section')];const nav=[...document.querySelectorAll('aside a')];

const obs=new IntersectionObserver(entries=>{for(const e of entries)if(e.isIntersecting)nav.forEach(a=>a.classList.toggle('active',a.hash==='#'+e.target.id));},{threshold:.2});sections.forEach(s=>obs.observe(s));
</script></html>'''
(OUT/'CAVE_Data_Report_CN.html').write_text(doc,encoding='utf-8')
print('PDF and self-contained HTML complete; layout issues',len(layout_issues),flush=True)

