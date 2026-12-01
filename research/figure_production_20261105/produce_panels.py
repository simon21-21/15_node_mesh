"""Read-only figure production from frozen CAVE source data and experiment outputs.

Run with research/.venv/Scripts/python.exe. No fitting or original-file writes.
The separate assembly script preserves vector panels and editable Chinese text.
"""
from pathlib import Path
import sys, json, csv, math, hashlib, warnings
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap, BoundaryNorm
from matplotlib.patches import Polygon, Patch
from matplotlib.collections import PolyCollection
from matplotlib.lines import Line2D
from matplotlib.ticker import AutoLocator,MaxNLocator,ScalarFormatter,FixedLocator,FixedFormatter,NullFormatter
from scipy.stats import t as student, spearmanr
from sklearn.metrics import precision_recall_curve
from threadpoolctl import threadpool_limits

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'reports/figure_production_20261105'
OLD=ROOT/'reports/data_report_v2'
STUDY=ROOT/'reports/final_study_20261030'
RES=STUDY/'results'
SKILL=Path(__file__).resolve().parent/'vendor'
if not (SKILL/'nature_style.py').exists():SKILL=Path(r'C:\Users\13308\.agents\skills\nature-figure-production\assets')
sys.path.insert(0,str(SKILL))
from nature_style import panel, apply_style, landed_report
sys.stdout.reconfigure(encoding='utf-8')
for folder in ['panels/pdf','panels/svg','panels/png','legends/pdf','legends/svg','legends/png','source_data','audit','figures','documents']:
 (OUT/folder).mkdir(parents=True,exist_ok=True)

def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def write(p,v):
 def convert(x):
  if isinstance(x,np.ndarray):return x.tolist()
  if isinstance(x,np.generic):return x.item()
  return str(x)
 Path(p).write_text(json.dumps(v,ensure_ascii=False,indent=2,default=convert),encoding='utf-8')

REC={r['id']:r for r in read(ROOT/'reports/chart_review_20261104/chart_recommendations.json')['figures']}
INDEX=[];AUDIT=[];SOURCES={}
# Fixed semantics throughout the figure set; line styles supplement colours.
C={'full':'#007F73','baseline':'#3D566E','random':'#C1872D','fault':'#B34D58','local':'#7D6B97','global':'#4477AA','unknown':'#D9DFE3'}
PAL=[C['baseline'],C['full'],C['random'],C['fault'],C['local'],'#55A7B8']
MODLABEL=['振动速度','相对距离','倾角','温度','湿度']
UNITS=['毫米/秒','毫米','度','℃','%RH']
DOMAIN={'nominal':'同分布','noise':'噪声增强','missing':'高缺失','configuration':'节点失效','cross_region':'跨区域激励'}
MM=1/25.4
REPORT_MM=155.;SHRINK=REPORT_MM/180

def source(*paths):
 out=[]
 for p in paths:
  p=Path(p);p=p if p.is_absolute() else ROOT/p
  key=str(p.relative_to(ROOT)).replace('\\','/')
  if key not in SOURCES:SOURCES[key]=hashlib.sha256(p.read_bytes()).hexdigest()
  out.append(key)
 return out

def new(w=88,h=62,left=.22,bottom=.25,right=.92,top=.97):
 spec=panel(placed_mm=w*SHRINK,height_mm=h*SHRINK,draw_scale=1/SHRINK,body_pt=9.5)
 apply_style(spec)
 plt.rcParams.update({'font.family':['Arial','Microsoft YaHei','DejaVu Sans'],'font.sans-serif':['Arial','Microsoft YaHei','DejaVu Sans'],
  'font.size':11.03,'axes.labelsize':10.45,'xtick.labelsize':10.45,'ytick.labelsize':10.45,
  'legend.fontsize':10.45,'pdf.fonttype':42,'svg.fonttype':'none','axes.unicode_minus':False,
  'axes.spines.top':False,'axes.spines.right':False,'axes.linewidth':.7,'lines.linewidth':1.35,
  'savefig.bbox':None,'figure.constrained_layout.use':False,'legend.frameon':False})
 f,a=plt.subplots(figsize=(w*MM,h*MM));f.subplots_adjust(left=left,right=right,bottom=bottom,top=top)
 a.tick_params(length=3,width=.6,pad=3)
 a.grid(axis='y',color='#E5E8EB',linewidth=.5,zorder=0)
 return f,a,spec

def markdata(f):
 axes=[]
 for a in f.axes:
  axes.append({'xlabel':a.get_xlabel(),'ylabel':a.get_ylabel(),
   'lines':[{'label':x.get_label(),'x':np.asarray(x.get_xdata()),'y':np.asarray(x.get_ydata())} for x in a.lines],
   'images':[np.asarray(x.get_array()) for x in a.images],
   'collections':[{'label':x.get_label(),'offsets':np.asarray(x.get_offsets())} for x in a.collections if hasattr(x,'get_offsets')],
   'patches':[{'x':x.get_x(),'y':x.get_y(),'w':x.get_width(),'h':x.get_height()} for x in a.patches if hasattr(x,'get_width')]})
 return axes

def finish(fid,parts,sources,note='',cols=2):
 """Each part is (figure, axis, geometry, assembly_heading); headings stay off data layer."""
 item={'file':fid,'title':REC[fid]['title'].split('。')[0], 'note':note,'sources':sources,'cols':cols,'panels':[]}
 for i,(f,a,s,title) in enumerate(parts):
  name=f'{fid}_{chr(97+i)}'
  for ax in f.axes:
   for axis in [ax.xaxis,ax.yaxis]:
    if isinstance(axis.get_major_locator(),AutoLocator):
     axis.set_major_locator(MaxNLocator(nbins=3 if s.drawn_mm<100 else 5,min_n_ticks=3))
     fmt=ScalarFormatter(useOffset=False,useMathText=False);fmt.set_powerlimits((-3,3));axis.set_major_formatter(fmt)
   label=ax.get_xlabel()
   if s.drawn_mm<100 and len(label)>15 and '／' in label:ax.set_xlabel(label.replace('／','\n',1))
  f.canvas.draw()
  rows,bad=landed_report(f,s,verbose=False)
  AUDIT.append({'file':name,'drawn_mm':s.drawn_mm,'report_placed_mm':s.placed_mm,'report_body_pt':s.body,
   'text_sizes':[{'report_pt':r[0],'drawn_pt':r[1],'count':r[2],'example':r[3]} for r in rows],'violations':bad})
  write(OUT/'source_data'/f'{name}.json',{'sources':sources,'axes':markdata(f)})
  for ext in ['pdf','svg','png']:
   f.savefig(OUT/'panels'/ext/(name+'.'+ext),dpi=360,facecolor='white',bbox_inches=None,pad_inches=0)
  # Extract a standalone editable legend in addition to its placed version.
  handles,labels=a.get_legend_handles_labels()
  if labels:
   lf,la,ls=new(180,14,left=.01,bottom=.01,right=.99,top=.99);la.axis('off')
   la.legend(handles,labels,loc='center',ncol=min(3,len(labels)),fontsize=10.45,handlelength=1.5,columnspacing=1.1)
   for ext in ['pdf','svg','png']:lf.savefig(OUT/'legends'/ext/(name+'.'+ext),dpi=360,bbox_inches=None)
   plt.close(lf)
  item['panels'].append({'file':name,'width_mm':s.drawn_mm,'height_mm':s.drawn_h_mm,'heading':title})
  plt.close(f)
 INDEX[:]=[r for r in INDEX if r['file']!=fid];INDEX.append(item)
 write(OUT/'production_manifest.json',INDEX);write(OUT/'audit/panel_fonts.json',AUDIT);write(OUT/'audit/source_hashes.json',SOURCES)
 print('PANELS',fid,len(parts),flush=True)

def part(title,w=88,h=62,**kw):
 f,a,s=new(w,h,**kw);return (f,a,s,title)
def ecdf(a,v,**kw):
 v=np.sort(np.asarray(v)[np.isfinite(v)]);a.plot(v,np.arange(1,len(v)+1)/len(v),**kw)
def avg(rows,key):
 ids=sorted(set(r['scene_id'] for r in rows));return np.array([np.mean([r[key] for r in rows if r['scene_id']==i]) for i in ids])
def mean_ci(v):
 v=np.asarray(v,dtype=float);m=v.mean();e=student.ppf(.975,len(v)-1)*v.std(ddof=1)/np.sqrt(len(v)) if len(v)>1 else 0
 return m,e
def forest(a,values,labels,xlabel,zero=True,colors=None):
 for i,v in enumerate(values):
  v=np.asarray(v);col=(colors or [C['full']]*len(values))[i]
  a.scatter(v,i+np.linspace(-.15,.15,len(v)),s=13,color=col,alpha=.42,zorder=3)
  m,e=mean_ci(v);a.errorbar(m,i,xerr=e,fmt='D',ms=4,color=col,capsize=2,zorder=5)
 a.set(yticks=range(len(labels)),yticklabels=labels,xlabel=xlabel);a.invert_yaxis()
 if zero:a.axvline(0,color='#222222',lw=.8,ls='--')
def heat(f,a,data,extent=None,vmin=None,vmax=None,cmap='viridis',label=None,discrete=None):
 im=a.imshow(data,aspect='auto',interpolation='nearest',extent=extent,cmap=cmap,vmin=vmin,vmax=vmax)
 a.grid(False)
 if label:
  colourbar(f,a,im,label)
 return im

def colourbar(f,a,im,label,ticks=None):
 # Reserve a physical text margin; colourbar labels must stay inside each panel.
 f.subplots_adjust(right=.77 if f.get_size_inches()[0]/MM<100 else .88)
 cb=f.colorbar(im,ax=a,fraction=.035,pad=.025,ticks=ticks);cb.set_label(label)
 if ticks is None:cb.locator=MaxNLocator(nbins=3);cb.update_ticks()
 return cb

SCHEMA=read(STUDY/'data/schema.json');FIXED=read(STUDY/'data/generation_config.json')['fixed_ids']
MAN=read(STUDY/'data/manifest.json');REGION=np.array([SCHEMA['nodes'][n-1]['region'] for n in FIXED])
P=read(OLD/'study_protocol.json');CH=P['channels'];IDS=P['nodes'];S=np.load(OLD/'study_data.npz');X=S['observed'];DAYS=np.arange(5760)/1440
R=np.load(ROOT/'reports/data_report_20261027/real_clean_view.npz');A=read(ROOT/'reports/data_report_20261027/audit_summary.json')
F=np.load(ROOT/'reports/data_report_20261027/dataset0_view.npz')['features']
ROWS=read(RES/'confirmatory_results.json')['results']
TRACE=np.load(RES/'confirmatory_trace_36_11_6_Full_none.npz')
K=read(RES/'confirmatory_knowledge_results.json')
GR=[json.loads(x) for x in (RES/'hierarchical_grains.jsonl').read_text(encoding='utf-8').splitlines()]

def runrows(policy='Full',ab='none',k=6,seed=None,domain=None):
 return [r for r in ROWS if r['policy']==policy and r['ablation']==ab and r['k']==k and (seed is None or r['seed']==seed) and (domain is None or r['domain']==domain)]

def old_data():
 fid='legacy_F03_sensor_capability';q=part('设备能力与节点角色',180,82,left=.21,bottom=.20)
 f,a,_,_=q;cap=np.zeros((7,15))
 cap[0]=1
 for n in range(1,16):
  cap[1,n-1]=n in [1,2,3,13,14,15];cap[2,n-1]=n in [4,5,6]
  cap[3,n-1]=cap[4,n-1]=n in [7,8,9,10,11,12];cap[5,n-1]=n in [7,8,9,13,14,15];cap[6,n-1]=n in [6,9,15]
 heat(f,a,cap,vmin=0,vmax=1,cmap=ListedColormap(['#F4F6F7',C['baseline']]))
 a.set(xticks=range(15),xticklabels=range(1,16),yticks=range(7),yticklabels=['速度／WTVB02','距离／SGF','倾角／HWT901B-485','温度／FST100','湿度／FST100','水浸／FST100','隐藏参考点'],xlabel='模拟布设节点编号')
 finish(fid,[q],source(OLD/'build_visuals.py',STUDY/'data/schema.json'),'深色表示配置；底行表示隐藏参考角色。新算法只接入12个固定节点的五模态29通道，水浸保留于原演示。',1)
 parts=[];fields=list(A['historical']['valid_channel_stats'])
 for field,title,unit in [('vel_x_mm_s','振动速度字段','毫米/秒'),('disp_x_um','振动位移字段','微米'),('roll_deg','滚转角原始字段','度'),('distance_mm','距离原始字段','字段原单位'),('ambient_temp_c','环境温度','℃'),('relative_humidity_pct','相对湿度','%RH')]:
  q=part(title,h=56);f,a,_,_=q;j=fields.index(field);v=R['values'][:,j][R['mask'][:,j]];ecdf(a,v,color=C['baseline']);a.set(xlabel=unit,ylabel='累积比例',ylim=(0,1.02))
  if field in ['vel_x_mm_s','disp_x_um','distance_mm']:
   a.set_xscale('symlog',linthresh=1)
   if v.min()>=0:
    ticks=[z for z in [0,1,10,100,1000,10000] if z<=v.max()]
    if len(ticks)>4:ticks=[0,10,1000,10000]
    a.set_xlim(0,v.max()*1.04)
   else:ticks=[-1000,0,1000,10000];a.set_xlim(v.min()*1.04,v.max()*1.04)
   a.set_xticks(ticks,[str(z) for z in ticks])
  zero=np.mean(v==0);a.text(.05,.92,f'n={len(v):,}\n零值 {zero:.1%}',transform=a.transAxes,va='top',fontsize=10.45)
  if field in ['vel_x_mm_s','disp_x_um']:
   ins=a.inset_axes([.53,.22,.43,.30]);ecdf(ins,v,color=C['baseline']);ins.set_xlim(np.percentile(v,95),v.max());ins.set_ylim(.95,1);ins.set_yticks([.95,1]);ins.tick_params(labelsize=10.45,pad=1,length=2)
  parts.append(q)
 finish('legacy_F06_real_distributions',parts,source(ROOT/'reports/data_report_20261027/real_clean_view.npz',ROOT/'reports/data_report_20261027/audit_summary.json'),'全量有效字段ECDF；零值和极值均保留。速度、位移、距离横轴为对称对数。内窗显示最高5%尾部；角度语义与物理标定待工程核实。')
 q=part('能力条件下的有效字段比例',180,65,left=.12,bottom=.19,right=.96);f,a,_,_=q
 rat=np.divide(R['valid_counts'],R['expected_counts'],out=np.full((15,20),np.nan),where=R['expected_counts']>0)
 cm=plt.get_cmap('Blues').copy();cm.set_bad(C['unknown']);heat(f,a,rat[:,[0,3,6,9,13,14,17,18,19]].T,vmin=0,vmax=1,cmap=cm,label='有效比例')
 a.set(xticks=range(15),xticklabels=range(1,16),yticks=range(9),yticklabels=['加速度','速度','位移','频率','距离','倾角','温度','湿度','水浸'],xlabel='节点编号');parts=[q]
 from datetime import datetime
 for si,ses in enumerate([s for s in A['historical']['sessions'] if s['protocol']!='unknown']):
  st=datetime.fromisoformat(ses['start']).timestamp();en=datetime.fromisoformat(ses['end']).timestamp();width=(en-st)/60
  matrix=np.zeros((15,100));rows=(R['time']>=st)&(R['time']<=en);tt=R['time'][rows];nn=R['nodes'][rows].astype(int);vv=R['mask'][rows].any(1)
  for n in range(1,16):
   for b in range(100):
    ix=(nn==n)&(tt>=st+(en-st)*b/100)&(tt<=st+(en-st)*(b+1)/100)
    if ix.any():matrix[n-1,b]=2 if vv[ix].any() else 1
  q=part(f'V4会话{si+1}：实际时间覆盖',h=66,left=.17);f,a,_,_=q
  im=heat(f,a,matrix,extent=[0,width,15.5,.5],cmap=ListedColormap(['#F4F6F7','#D5A868',C['baseline']]),vmin=0,vmax=2)
  a.set(xlabel='会话开始后／分钟',ylabel='节点编号',yticks=[1,5,10,15])
  a.legend(handles=[Patch(color='#F4F6F7',label='无记录'),Patch(color='#D5A868',label='仅无效记录'),Patch(color=C['baseline'],label='有有效记录')],loc='upper center',bbox_to_anchor=(.5,-.35),ncol=1)
  # remove oversized in-panel legend; shared semantics are carried by caption and standalone file
  a.get_legend().remove();parts.append(q)
 finish('legacy_F09_quality',parts,source(ROOT/'reports/data_report_20261027/real_clean_view.npz',ROOT/'reports/data_report_20261027/audit_summary.json'),'上：灰色为无应有字段。下：横轴为两个V4会话的真实经过时间，100等时长格；浅灰无记录、土黄仅无效记录、蓝灰有有效记录。该覆盖率不代表通信丢包率。',2)
 parts=[]
 for mi,mod in enumerate(['velocity','distance','inclination','temperature','humidity']):
  cs=[c for c in CH if c['modality']==mod];ix=[c['index'] for c in cs]
  q=part(MODLABEL[mi]+'：节点×时间',h=33,left=.15,bottom=.30);f,a,_,_=q
  heat(f,a,X[:,ix].T,extent=[0,4,len(ix)-.5,-.5],cmap='cividis',label=UNITS[mi]);a.set(xlabel='时间／天',yticks=[0,len(ix)-1],yticklabels=[cs[0]['node_id'],cs[-1]['node_id']]);parts.append(q)
  q=part(f"同一节点 S{cs[0]['node_id']:02} 的观测",h=33,left=.22,bottom=.30);f,a,_,_=q
  a.plot(DAYS,X[:,ix[0]],color=PAL[mi],lw=.8);a.set(xlabel='时间／天',ylabel=UNITS[mi],xlim=(0,4));parts.append(q)
 finish('legacy_F11_multimodal_history',parts,source(OLD/'study_data.npz',OLD/'study_protocol.json'),'左侧为各模态节点热图，右侧为对应模态第一固定节点的原单位波形。均为60秒统计量；不是高频振动波形。五行共用0—4天时间范围。')
 parts=[]
 for mi,mod in enumerate(['velocity','inclination','distance']):
  cs=[c['index'] for c in CH if c['modality']==mod];q=part({'velocity':'速度','inclination':'倾角','distance':'距离'}[mod]+'逐日分布',h=61);f,a,_,_=q
  med=[]
  for day in range(4):
   v=X[1440*day:1440*(day+1),cs].ravel();ecdf(a,v,color=PAL[day],ls=['-','--','-.',':'][day],label=f'第{day+1}天');med.append(np.median(v))
  a.set(xlabel={'velocity':'毫米/秒','inclination':'度','distance':'毫米'}[mod],ylabel='累积比例',ylim=(0,1.02));a.legend(fontsize=10.45,loc='lower right')
  a.text(.03,.95,f'中位数：{med[0]:.3g} → {med[3]:.3g}',transform=a.transAxes,va='top',fontsize=10.45);parts.append(q)
 finish('legacy_F12_distribution_shift',parts,source(OLD/'study_data.npz',OLD/'study_protocol.json'),'每个节点·分钟等权；不同模态分别统计。日间线型有序，但各模态量纲不同。',2)
 parts=[]
 for title,hi,lo,thr,unit in [('速度',1.05,.18,.85,'毫米/秒'),('校正倾角绝对值',1.35,.15,1.1,'度'),('校正距离变化绝对值',17,2,14,'毫米')]:
  q=part(title,h=60);f,a,_,_=q;xx=np.unique(np.r_[np.linspace(0,hi,200),lo,thr]);a.plot(xx,np.clip((xx-lo)/(thr-lo),0,1),color=C['full']);a.axvline(lo,color='#888',ls=':');a.axvline(thr,color='#888',ls=':');a.set(xlabel=unit,ylabel='归一化风险分数',ylim=(-.02,1.03),xticks=[0,lo,thr]);parts.append(q)
 finish('legacy_F13_risk_functions',parts,source(OLD/'build_visuals.py'),'分段线性映射保留原阈值；风险分数不是失效概率。节点风险还取有效辅助量与水浸状态的最大值。',2)

NODES=read(ROOT/'cave_monitor/data/Dataset0/nodes.json')
SP=read(ROOT/'cave_monitor/dist/assets/Dataset0/spatial.json');SITE=read(ROOT/'cave_monitor/dist/assets/site-constraints.json')
FRAMES=sum([read(ROOT/f'cave_monitor/dist/assets/Dataset0/day-{i}.json') for i in range(1,5)],[])
def mapbase(a):
 a.grid(False);a.add_patch(Polygon(SITE['outer_boundary'],facecolor=C['unknown'],edgecolor='#666',lw=.5,zorder=0))
 a.add_patch(Polygon(SITE['partition_wall'],facecolor='white',edgecolor='#777',lw=.5,zorder=4))
 for p in SITE['obstacles']:a.add_patch(Polygon(p,facecolor='#CDD3D8',edgecolor='#777',lw=.4,zorder=4))
 for n in NODES:
  ref=n['id'] in [6,9,15];a.scatter(n['x'],n['y'],s=14,marker='^' if ref else 'o',facecolor='white' if ref else '#222',edgecolor='#222',lw=.6,zorder=5)
 a.set(xlim=(-4,16),ylim=(-4.1,4.7),aspect='equal',xlabel='模拟横坐标／米',ylabel='纵坐标／米',xticks=[0,7,14],yticks=[-3,0,3])

def spatial():
 parts=[];cells=SP['cells'];xy=np.array([[c['x'],c['y']] for c in cells]);weights=np.array([c['weights'] for c in cells]);support=np.array([c['supported'] for c in cells]);sd=np.array([c['sd'] for c in cells]);polys=[[(x+.205*math.cos(j*math.pi/3),y+.205*math.sin(j*math.pi/3)) for j in range(6)] for x,y in xy]
 for h in [12,60,84,None]:
  q=part(f'{h}小时：速度均值映射风险' if h else '共享的速度估计标准差',h=59,left=.15,bottom=.25,right=.96);f,a,_,_=q;mapbase(a)
  if h:
   ob={n['node_id']:n for n in FRAMES[h*12]['nodes']};v=np.array([ob[i]['velocity'] for i in IDS]);data=np.clip((.08+weights@(v-.08)-.18)/.67,0,1)
  else:data=sd
  pc=PolyCollection(polys,cmap='YlOrRd' if h else 'Blues',linewidths=0,zorder=1);pc.set_array(np.ma.masked_where(~support,data));pc.set_clim(0,1 if h else .18);a.add_collection(pc);colourbar(f,a,pc,'风险分数' if h else '毫米/秒');parts.append(q)
 finish('legacy_F15_spatial_risk_uncertainty',parts,source(ROOT/'cave_monitor/dist/assets/Dataset0/spatial.json',*[ROOT/f'cave_monitor/dist/assets/Dataset0/day-{i}.json' for i in range(1,5)]),'灰色为无固定节点支持的区域，不能解释为低风险；空心三角为隐藏参考点。标准差由同一静态几何模型产生，只画一幅；单位为速度，不是风险分数。')
 gp=read(OLD/'local_gp_example.json');parts=[]
 for key,title,unit in [('weight','带符号的GP权重','权重'),('contribution','预测均值的逐点贡献','毫米/秒')]:
  q=part(title,h=82,left=.23,bottom=.18);f,a,_,_=q;vals=[r[key] for r in gp['inputs']];a.barh(range(12),vals,color=[C['baseline'] if v>=0 else C['fault'] for v in vals],height=.58);a.axvline(0,color='#333',lw=.8);a.set(yticks=range(12),yticklabels=[f"S{r['node_id']:02}" for r in gp['inputs']],xlabel=unit);a.invert_yaxis();parts.append(q)
 finish('legacy_F16_local_gp',parts,source(OLD/'local_gp_example.json'),f"同一查询位置 q=({gp['q'][0]:.2f}, {gp['q'][1]:.2f}) 米；均值=0.08+各点贡献之和={gp['mean']:.5f}毫米/秒。负权重保留。")
 parts=[];xy=np.array([[next(n for n in NODES if n['id']==i)[z] for z in ['x','y']] for i in IDS]);kernel=np.exp(-np.linalg.norm(xy[:,None]-xy[None,:],axis=-1)**2/(2*2.6**2));emp=spearmanr(np.diff(X[:2875,:12],axis=0),axis=0).statistic
 for data,title in [(kernel,'假设的空间核相关'),(emp,'训练期一阶差分相关')]:
  q=part(title,h=63,left=.16,bottom=.20);f,a,_,_=q;heat(f,a,data,cmap='RdBu_r',vmin=-1,vmax=1,label='相关系数');a.set(xticks=[0,5,11],xticklabels=[IDS[i] for i in [0,5,11]],yticks=[0,5,11],yticklabels=[IDS[i] for i in [0,5,11]],xlabel='节点',ylabel='节点');parts.append(q)
 with (ROOT/'reports/data_report_20261027/spatial_holdout.csv').open(encoding='utf-8-sig') as fp:hold=list(csv.DictReader(fp))
 density=[]
 for node in [6,9,15]:
  rr=[r for r in hold if int(r['node_id'])==node];v=np.array([float(r['observed']) for r in rr]);p=np.array([float(r['pred']) for r in rr]);q=part(f'隐藏位置 S{node:02} 的时间样本',h=62);f,a,_,_=q
  hb=a.hexbin(v,p,gridsize=24,mincnt=1,cmap='Blues',linewidths=0);density.append(hb);colourbar(f,a,hb,'格内样本数');mx=max(v.max(),p.max())*1.04;a.plot([0,mx],[0,mx],color=C['fault'],ls='--');a.set(xlabel='隐藏观测／毫米/秒',ylabel='GP均值／毫米/秒',xlim=(0,mx),ylim=(0,mx));a.text(.03,.95,f'n={len(rr)}\n区间宽度={2*1.96*np.mean([float(r["sd"]) for r in rr]):.3f}',transform=a.transAxes,va='top',fontsize=10.45);parts.append(q)
 for hb in density:hb.set_clim(1,max(x.get_array().max() for x in density))
 finish('legacy_F17_spatial_validation',parts,source(ROOT/'reports/data_report_20261027/spatial_holdout.csv',OLD/'study_data.npz',ROOT/'cave_monitor/dist/assets/Dataset0/spatial.json'),'3378对记录来自3个隐藏位置的时间样本，不是3378个独立空间位置。红虚线为一致线；标注95%模型区间平均宽度（毫米/秒），覆盖100%需结合宽度解释。')
 fb=read(ROOT/'cave_monitor/data/Dataset0/feedback.json');parts=[]
 for node,unit in [(4,'度'),(13,'毫米')]:
  j=IDS.index(node);ci=next(c['index'] for c in CH if c['node_id']==node and c['modality'] in ['distance','inclination']);truth=S['latent'][:,ci]
  q=part(f'S{node:02}：同量纲漂移校验',h=61);f,a,_,_=q
  for v,label,col,ls in [(F[:,j,2],'原观测',C['random'],'-'),(F[:,j,3],'反馈校正',C['baseline'],'-'),(truth,'模拟参考',C['full'],'--')]:a.plot(DAYS,v,color=col,ls=ls,label=label,lw=1)
  a.set(xlabel='时间／天',ylabel=unit,xlim=(0,4));a.legend(loc='upper left',fontsize=10.45);parts.append(q)
  q=part(f'S{node:02}：校正残差与巡检反馈',h=61);f,a,_,_=q
  a.plot(DAYS,F[:,j,2]-truth,label='原观测残差',color=C['random'],lw=.8);a.plot(DAYS,F[:,j,3]-truth,label='校正残差',color=C['baseline'],lw=.9);a.axhline(0,color='#888',lw=.7)
  for accepted,color,marker in [(False,C['fault'],'x'),(True,C['full'],'|')]:
   ff=[x for x in fb if x['nodeId']==node and x['accepted']==accepted];a.scatter([x['time_s']/86400 for x in ff],[.06 if accepted else .13]*len(ff),transform=a.get_xaxis_transform(),color=color,marker=marker,s=25)
  a.set(xlabel='时间／天',ylabel='残差／'+unit,xlim=(0,4));parts.append(q)
 finish('legacy_F18_feedback_drift',parts,source(ROOT/'cave_monitor/data/Dataset0/feedback.json',OLD/'study_data.npz',ROOT/'reports/data_report_20261027/dataset0_view.npz'),'残差相对模拟物理参考计算。残差图底部绿色竖线为接受反馈，红叉为拒绝反馈；全体71次中接受33次，此处只显示S04和S13记录。')
 parts=[];q=part('固定节点的秒级变周期',180,75,left=.10,bottom=.18);f,a,_,_=q
 it=np.array([[next(n['interval'] for n in fr['nodes'] if n['node_id']==i) for fr in FRAMES] for i in IDS]);cat=np.full_like(it,np.nan);cat[it==3]=0;cat[it==1]=1;cat[it==.5]=2
 im=heat(f,a,cat,extent=[0,4,11.5,-.5],cmap=ListedColormap(['#E6EEF3','#86B4C6','#155A80']),vmin=-.5,vmax=2.5);cb=colourbar(f,a,im,'采样周期／秒',ticks=[0,1,2]);cb.ax.set_yticklabels(['3','1','0.5']);a.set(xlabel='时间／天',yticks=range(12),yticklabels=IDS);parts.append(q)
 q=part('每分钟实际记录数量',180,48,left=.10,bottom=.28);f,a,_,_=q;a.plot(DAYS,np.nanmean(S['counts'],axis=1),color=C['baseline'],lw=.9);a.set(xlabel='时间／天',ylabel='条/节点·分钟',xlim=(0,4));parts.append(q)
 finish('legacy_F19_adaptive_schedule',parts,source(OLD/'study_data.npz',*[ROOT/f'cave_monitor/dist/assets/Dataset0/day-{i}.json' for i in range(1,5)]),'周期为0.5、1、3秒的离散有序等级。该原演示机制与扩充实验中的分钟级节点准入分别统计。',1)

def box(a,x,y,w,h,text,color=C['baseline']):
 from matplotlib.patches import Rectangle
 a.add_patch(Rectangle((x,y),w,h,facecolor='#F4F7F8',edgecolor=color,lw=.85))
 a.text(x+w/2,y+h/2,text,ha='center',va='center',fontsize=10.45,linespacing=1.4,color='#202A31')
def arrow(a,p,q,color='#667781',style='-'):
 a.annotate('',xy=q,xytext=p,arrowprops={'arrowstyle':'-|>','color':color,'lw':1,'linestyle':style})

def methods():
 q=part('离线学习、因果回放与独立评价',180,137,left=.01,right=.99,bottom=.01,top=.99);f,a,_,_=q;a.axis('off');a.set(xlim=(0,1),ylim=(0,1))
 # Conceptual schematic: specification layer only. No quantitative claim encoded by box area.
 for y,label in [(.91,'离线学习'),(.61,'因果在线回放'),(.16,'独立评价')]:a.text(.01,y,label,va='center',fontsize=11.03,fontweight='bold')
 for x,text in [(.18,'20条训练轨迹\n状态模型与响应读出'),(.47,'6条验证轨迹\n固定权重、阈值与规则'),(.76,'冻结模型与参数\n进入10条最终留出')]:box(a,x,.80,.22,.14,text)
 arrow(a,(.40,.87),(.47,.87));arrow(a,(.69,.87),(.76,.87))
 for x,y,text in [(.18,.50,'历史状态与不确定性\n节点预算与预测变化量'),(.47,.50,'先选择节点\n再揭示当前观测'),(.76,.50,'时间质量与残差检验\n软可靠性权重'),(.76,.29,'全局量化解码\n与局部保真互补'),(.47,.29,'区域均值与多尺度历史\n增量预测器更新'),(.18,.29,'局部及区域信息粒\n原型分配与增生')]:box(a,x,y,.22,.15,text,C['full'])
 arrow(a,(.40,.57),(.47,.57));arrow(a,(.69,.57),(.76,.57));arrow(a,(.87,.50),(.87,.44));arrow(a,(.76,.365),(.69,.365));arrow(a,(.47,.365),(.40,.365))
 arrow(a,(.58,.44),(.29,.50),C['full']);a.text(.47,.465,'预测变化量反馈',ha='center',fontsize=10.45,color=C['full'])
 for x,text in [(.18,'36维响应估计\n采样量、故障处理与成本'),(.47,'10分钟区域预测\n粒化稳定性与误差界'),(.76,'验证筛选的关联\n留出检验与负增益保留')]:box(a,x,.025,.22,.14,text,C['baseline'])
 arrow(a,(.29,.29),(.29,.165),style='--');arrow(a,(.58,.29),(.58,.165),style='--');arrow(a,(.87,.29),(.87,.165),style='--')
 finish('01_framework',[q],source(ROOT/'research/data0_extension/replay.py',ROOT/'research/data0_extension/knowledge_study.py'),'方法示意。绿色回路表示实际实现的离线序贯反馈；原型增生和筛选规则用于表征及评价，不直接控制动作。',1)
 parts=[]
 q=part('感知决策的因果顺序',88,126,left=.02,right=.98,bottom=.01,top=.99);f,a,_,_=q;a.axis('off');a.set(xlim=(0,1),ylim=(0,1))
 for y,text in [(.83,'上一分钟的估计、协方差\n风险历史、节点年龄'),(.62,'任务方差与预测变化量\n单位预算的贪心选择'),(.41,'固定K个节点动作\n动作此时已经确定'),(.20,'揭示当前所选有效观测\n未选当前值保持不可见'),(.01,'更新状态与增量预测器\n用于下一分钟决策')]:box(a,.06,y,.88,.15,text,C['full'])
 for y in [.83,.62,.41,.20]:arrow(a,(.5,y),(.5,y-.06))
 parts.append(q)
 q=part('质量处理的数据去向',88,126,left=.02,right=.98,bottom=.01,top=.99);f,a,_,_=q;a.axis('off');a.set(xlim=(0,1),ylim=(0,1))
 box(a,.08,.83,.84,.15,'时间有效性与跨通道残差\n评分、卡死判定与可靠性');box(a,.08,.58,.84,.15,'原始记录始终保留\n评分与标志分别保存')
 arrow(a,(.5,.83),(.5,.73));box(a,.04,.30,.43,.19,'在线融合\n连续权重降权\n及异常年龄失效',C['full']);box(a,.54,.30,.43,.19,'分析隔离视图\n按异常标志\n排除可疑单元',C['fault']);arrow(a,(.28,.58),(.25,.49));arrow(a,(.73,.58),(.75,.49));box(a,.08,.02,.84,.18,'8维全局状态量化解码\n与未压缩的局部响应互补');arrow(a,(.25,.30),(.45,.20))
 parts.append(q)
 finish('02_active_quality',parts,source(ROOT/'research/data0_extension/replay.py',ROOT/'research/data0_extension/decode_codec.py'),'方法示意。连续评分的PR评价与包含卡死规则的最终异常标志分别计算；在线软降权与分析隔离视图也分别定义。')
 parts=[];lo,hi=1624,1924;p=TRACE['prediction'];region=np.stack([p[:,np.array([3*i+1 for i in range(12) if REGION[i]==r])].mean(1) for r in range(3)],axis=1)
 q=part('节点S01：局部信息粒',h=68);f,a,_,_=q;a.plot(np.arange(lo,hi)/60,p[lo-24:hi-24,1],color=C['baseline'],label='融合距离')
 grains=[g for g in GR if g['level']=='local' and g['object_id']==1 and g['start_minute']>=lo and g['end_minute']<=hi]
 for i,g in enumerate(grains):
  tt=np.arange(g['start_minute'],g['end_minute']);yy=(tt-g['start_minute'])*g['slope'][1]+g['intercept'][1];a.plot(tt/60,yy,color=C['full'],ls='--',label='粒内线性近似' if i==0 else None);a.axvline(tt[0]/60,color='#C8D1D6',lw=.5)
 a.set(xlabel='时间／小时',ylabel='距离／毫米');a.legend(fontsize=10.45);parts.append(q)
 q=part('节点到区域：均值与发布粒',h=68);f,a,_,_=q
 for i in np.where(REGION==0)[0]:a.plot(np.arange(lo,hi)/60,p[lo-24:hi-24,3*i+1],color='#BFCAD1',lw=.7)
 a.plot(np.arange(lo,hi)/60,region[lo-24:hi-24,0],color=C['full'],label='在线区域均值')
 rg=[g for g in GR if g['level']=='regional' and g['object_id']==0 and g['end_minute']>lo and g['start_minute']<hi]
 for i,g in enumerate(rg):
  tt=np.arange(max(lo,g['start_minute']),min(hi,g['end_minute']));yy=(tt-g['start_minute'])*g['slope'][1]+g['intercept'][1];a.plot(tt/60,yy,color=C['local'],ls='--',lw=1,label='质量加权区域粒' if i==0 else None)
 a.set(xlabel='时间／小时',ylabel='距离／毫米');a.legend(fontsize=10.45);parts.append(q)
 q=part('区域历史：多时间尺度',h=68);f,a,_,_=q
 series=region[:,0];time=np.arange(lo,hi)-24
 for lag,col,ls in [(0,C['baseline'],'-'),(5,C['full'],'--'),(30,C['random'],'-.')]:a.plot((time+24)/60,series[np.maximum(0,time-lag)],color=col,ls=ls,label=f'滞后{lag}分钟')
 a.set(xlabel='时间／小时',ylabel='距离／毫米');a.legend(fontsize=10.45);parts.append(q)
 q=part('已发布粒的可解释属性',h=68,left=.01,right=.99,bottom=.01,top=.99);f,a,_,_=q;a.axis('off');g=grains[0]
 attrs=[['节点',str(g['object_id'])],['时间范围／分钟',f"{g['start_minute']}—{g['end_minute']}"],['支持时间点数',str(g['support'])],['平均可靠性',f"{g['quality']:.3f}"],['最大误差/容差',f"{g['max_bound_ratio']:.3f}"],['发布时间／分钟',str(g['published_at_minute'])]]
 tb=a.table(cellText=attrs,colWidths=[.65,.35],cellLoc='left',loc='center');tb.auto_set_font_size(False);tb.set_fontsize(10.45);tb.scale(1,1.65)
 for cell in tb.get_celld().values():cell.set_edgecolor('#D7DFE3');cell.set_linewidth(.5)
 parts.append(q)
 finish('03_granulation_scheme',parts,source(RES/'hierarchical_grains.jsonl',RES/'confirmatory_trace_36_11_6_Full_none.npz'),'实际轨迹36片段。局部线性粒相对融合响应受误差界约束；表中方差未用作后验置信区间。在线反馈采用区域均值，发布的区域粒另作质量加权汇总。')

def dataset_topology():
 parts=[];q=part('独立轨迹的数据划分',180,39,left=.12,right=.98,bottom=.30);f,a,_,_=q
 splits=[('train','训练',20),('validation','验证',6),('test','开发测试',10),('confirmatory_test','最终留出',10)];start=0
 for i,(split,label,n) in enumerate(splits):
  a.barh(0,n,left=start,height=.5,color=PAL[i]);a.text(start+n/2,0,f'{label}\n{n}条',ha='center',va='center',color='white',fontsize=10.45);start+=n
 a.set(yticks=[],xlabel='独立生成轨迹累计数量',xlim=(0,46),xticks=[0,20,26,36,46]);parts.append(q)
 q=part('四集合的轨迹等权速度ECDF',h=69);f,a,_,_=q;grid=np.linspace(0,1.2,700)
 for i,(split,label,n) in enumerate(splits):
  vals=[]
  for row in MAN['scenes']:
   if row['split']!=split:continue
   with np.load(STUDY/'data'/row['file']) as d:v=np.sort(d['latent'][:,np.array(FIXED)-1,0].ravel());vals.append(np.searchsorted(v,grid,side='right')/len(v))
  a.plot(grid,np.mean(vals,axis=0),color=PAL[i],ls=['-','--','-.',':'][i],label=f'{label}（{n}）')
 a.set(xlabel='模拟速度／毫米/秒',ylabel='累积比例',ylim=(0,1.02));a.legend(loc='lower right',fontsize=10.45);parts.append(q)
 q=part('最终留出工况的独立轨迹数',h=69,left=.36);f,a,_,_=q;domains=list(DOMAIN);counts=[sum(r['domain']==x and r['split']=='confirmatory_test' for r in MAN['scenes']) for x in domains];a.scatter(counts,range(5),color=C['full'],s=34);a.hlines(range(5),0,counts,color='#B9C7CE');a.set(yticks=range(5),yticklabels=list(DOMAIN.values()),xticks=[0,1,2,3],xlabel='独立轨迹数',xlim=(-.1,3.3));a.invert_yaxis();parts.append(q)
 finish('04_dataset',parts,source(STUDY/'data/manifest.json',STUDY/'data/schema.json'),'扩充前的原始Dataset0为单条96小时模拟；扩充后46条独立96小时轨迹，总计9,080,533个有效标量。曲线对轨迹等权，不能解释为真实隧道总体分布。')
 with np.load(STUDY/'data/confirmatory/scene_36.npz') as d:latent=d['latent'].copy()
 q=part('U型模拟布设与区域',180,66,left=.08,bottom=.22);f,a,_,_=q;line=np.array(SCHEMA['path_polyline']);a.plot(line[:,0],line[:,1],color='#D4DCE1',lw=17,solid_capstyle='round',zorder=1)
 for n in SCHEMA['nodes']:
  a.scatter(n['x'],n['y'],color=PAL[n['region']],s=26,marker='o' if n['id'] in FIXED else '^',zorder=3);a.annotate(str(n['id']),(n['x'],n['y']),xytext=(2,4),textcoords='offset points',fontsize=10.45)
 a.set(xlabel='模拟横坐标／米',ylabel='模拟纵坐标／米',aspect='equal');parts=[q];order=np.argsort([SCHEMA['nodes'][n-1]['path_coordinate_m'] for n in FIXED]);ix=np.array(FIXED)[order]-1
 for data,title in [(latent[:,ix,1],'距离响应原值的相关'),(np.diff(latent[:,ix,1],axis=0),'距离响应一阶差分的相关')]:
  q=part(title,h=72,left=.16,bottom=.2);f,a,_,_=q;heat(f,a,np.corrcoef(data.T),cmap='RdBu_r',vmin=-1,vmax=1,label='Pearson相关');a.set(xticks=[0,5,11],xticklabels=np.array(FIXED)[order][[0,5,11]],yticks=[0,5,11],yticklabels=np.array(FIXED)[order][[0,5,11]],xlabel='按路径排序的节点',ylabel='节点');parts.append(q)
 finish('05_topology',parts,source(STUDY/'data/schema.json',STUDY/'data/confirmatory/scene_36.npz'),'坐标为模拟设定；圆点为12个固定节点，三角为3个隐藏参考点。相关矩阵包含12个位置的模拟距离响应，其中仅5个固定位置实际配置距离通道。')

def active_fusion():
 parts=[];q=part('共同种子11：预算—误差',h=72);f,a,_,_=q
 for j,pol in enumerate(['RoundRobin','Random','Full']):
  means=[];es=[]
  for k in [3,6,9]:m,e=mean_ci(avg(runrows(pol,k=k,seed=11),'normalized_mae'));means.append(m);es.append(e)
  a.errorbar([.25,.5,.75],means,yerr=es,color=[C['baseline'],C['random'],C['full']][j],marker=['o','s','^'][j],ls=['--',':','-'][j],capsize=2,label=['轮询','随机','主动协同'][j])
 a.set(xlabel='每分钟节点激活比例',ylabel='归一化MAE',xticks=[.25,.5,.75]);a.legend();parts.append(q)
 q=part('6/12预算：逐轨迹配对差值',h=72,left=.29);f,a,_,_=q;baseline=avg(runrows('RoundRobin'),'normalized_mae');vals=[avg(runrows(p),'normalized_mae')-baseline for p in ['Random','Information','Full']];forest(a,vals,['随机−轮询','信息值−轮询','主动协同−轮询'],'归一化MAE差值');parts.append(q)
 q=part('6/12预算：实际接收量与误差',180,65,left=.10,bottom=.22);f,a,_,_=q
 for j,p in enumerate(['RoundRobin','Random','Full']):
  a.scatter(avg(runrows(p),'received_scalar_values')/1000,avg(runrows(p),'normalized_mae'),color=[C['baseline'],C['random'],C['full']][j],marker=['o','s','^'][j],s=25,label=['轮询','随机','主动协同'][j])
 a.set(xlabel='每条轨迹实际接收标量／千个',ylabel='归一化MAE');a.legend(ncol=3);parts.append(q)
 finish('06_active_budget',parts,source(RES/'confirmatory_results.json'),'预算曲线统一种子11；6/12配对图先在每条轨迹内平均3个模型种子，再以10条独立轨迹计算均值及95% t区间。差值大于0表示误差更高。相同节点预算不等于相同接收字节或能量。')
 parts=[];sel=TRACE['selected'];order=np.argsort([SCHEMA['nodes'][n-1]['path_coordinate_m'] for n in FIXED]);q=part('全程：5分钟激活频率',180,53,left=.10,bottom=.25);f,a,_,_=q
 trim=len(sel)//5*5;matrix=sel[:trim].reshape(-1,5,12).mean(1).T[order];heat(f,a,matrix,extent=[24/60,(trim+24)/60,11.5,-.5],vmin=0,vmax=1,cmap='Blues',label='激活频率');a.set(yticks=range(12),yticklabels=np.array(FIXED)[order],xlabel='回放时间／小时');parts.append(q)
 lo,hi=1600,2200;minutes=np.arange(lo+24,hi+24)
 q=part('固定局部窗：逐分钟动作',180,53,left=.10,bottom=.25);f,a,_,_=q;heat(f,a,sel[lo:hi,order].T,extent=[minutes[0]/60,(minutes[-1]+1)/60,11.5,-.5],cmap=ListedColormap(['#F5F7F8',C['baseline']]),vmin=0,vmax=1);a.set(yticks=range(12),yticklabels=np.array(FIXED)[order],xlabel='回放时间／小时');parts.append(q)
 q=part('同一节点S01：响应与估计',h=61);f,a,_,_=q;a.plot(minutes/60,TRACE['reference'][lo:hi,0],color=C['baseline'],label='模拟参考');a.plot(minutes/60,TRACE['prediction'][lo:hi,0],color=C['full'],ls='--',label='融合估计');a.set(xlabel='回放时间／小时',ylabel='速度／毫米/秒');a.legend();parts.append(q)
 q=part('S01：决策所用上一时刻变化量',h=61);f,a,_,_=q;a.plot(minutes/60,TRACE['novelty'][lo-1:hi-1,0],color=C['local'],label='上一时刻变化量');a.scatter(minutes[sel[lo:hi,0].astype(bool)]/60,np.zeros(int(sel[lo:hi,0].sum())),color=C['full'],s=5,label='本分钟激活');a.set(xlabel='回放时间／小时',ylabel='归一化变化量');a.legend();parts.append(q)
 finish('07_sampling_timeline',parts,source(RES/'confirmatory_trace_36_11_6_Full_none.npz'),'轨迹36、种子11，局部窗固定为第1624—2224分钟。变化量按ν(t−1)对齐动作a(t)；每次动作先于当前观测揭示。激活不等于成功接收，更不等于损伤检出。')
 old=read(RES/'confirmatory_fusion_results.json')['results'];newrows=read(RES/'confirmatory_refined_fusion_results.json')['results'];modes=['速度','距离','倾角','速度+距离','速度+倾角','距离+倾角','三模态','五模态'];ml=['速度','距离','倾角','速＋距','速＋角','距＋角','三源','五源'];parts=[]
 q=part('模态组合：离散成员关系',180,48,left=.1,bottom=.25);f,a,_,_=q;matrix=np.array([[1,0,0,0,0],[0,1,0,0,0],[0,0,1,0,0],[1,1,0,0,0],[1,0,1,0,0],[0,1,1,0,0],[1,1,1,0,0],[1,1,1,1,1]]).T;heat(f,a,matrix,cmap=ListedColormap(['#F3F5F6',C['baseline']]),vmin=0,vmax=1);a.set(xticks=range(8),xticklabels=ml,yticks=range(5),yticklabels=['速度','距离','倾角','温度','湿度']);parts.append(q)
 q=part('互补融合相对简单拼接',180,77,left=.12,bottom=.17);f,a,_,_=q;values=[]
 for m in modes:
  values.append(avg([r for r in newrows if r['method']=='互补融合' and r['modalities']==m],'normalized_mae')-avg([r for r in old if r['method']=='简单拼接岭回归' and r['modalities']==m],'normalized_mae'))
 forest(a,values,ml,'配对归一化MAE差值：互补融合−简单拼接');parts.append(q)
 q=part('五源相对三源：新增环境量的效果',180,35,left=.18,bottom=.37);f,a,_,_=q
 delta=avg([r for r in newrows if r['method']=='互补融合' and r['modalities']=='五模态'],'normalized_mae')-avg([r for r in newrows if r['method']=='互补融合' and r['modalities']=='三模态'],'normalized_mae');forest(a,[delta],['五源−三源'],'配对归一化MAE差值');parts.append(q)
 finish('08_multimodal',parts,source(RES/'confirmatory_fusion_results.json',RES/'confirmatory_refined_fusion_results.json'),'模态组合为类别，不连接成连续趋势。每行10条相同留出轨迹，菱形为均值，横线为95% t区间。负值表示互补融合误差较低。五源优于三源的假设未获支持，保留该正误差差值。',1)

def quality_codec():
 parts=[];q=part('共同评价端点：连续评分PR',h=73);f,a,_,_=q
 endpoints=[np.load(RES/f'quality_endpoints_{i}.npz') for i in range(36,46)]
 labels=np.concatenate([x['labels'][x['mask'].astype(bool)] for x in endpoints]);prevalence=labels.mean()
 for name,col in [('Hampel',C['random']),('Consistency',C['full']),('PCA',C['baseline'])]:
  scores=np.concatenate([x[name][x['mask'].astype(bool)] for x in endpoints]);pr,rc,_=precision_recall_curve(labels,scores);ix=np.unique(np.r_[0,np.linspace(0,len(pr)-1,min(1800,len(pr))).astype(int),len(pr)-1]);a.plot(rc[ix],pr[ix],color=col,label={'Hampel':'Hampel','Consistency':'条件一致性','PCA':'PCA'}[name],lw=1)
 ac=np.load(RES/'advanced_confirmatory/quality_11.npz');valid=ac['mask'].astype(bool);pr,rc,_=precision_recall_curve(ac['labels'][valid],ac['score'][valid]);ix=np.linspace(0,len(pr)-1,min(1800,len(pr))).astype(int);a.plot(rc[ix],pr[ix],color=C['fault'],ls='--',label='CATCH（种子11）');a.axhline(prevalence,color='#999',ls=':',label='异常基率');a.set(xlabel='召回率',ylabel='精确率',xlim=(0,1),ylim=(0,1.02));a.legend(loc='upper right',fontsize=10.45);parts.append(q)
 rows=read(RES/'confirmatory_common_quality_results.json')['results'];methods=['PCA','IsolationForest','Hampel','Consistency','CATCH任务适配'];names=['PCA','孤立森林','Hampel','条件一致性','CATCH']
 q=part('最终标志：逐轨迹点级F1',h=73,left=.31);f,a,_,_=q;forest(a,[avg([r for r in rows if r['method']==m],'f1') for m in methods],names,'点级F1',zero=False,colors=[C['baseline'],C['local'],C['random'],C['full'],C['fault']]);a.set_xlim(0,1);parts.append(q)
 q=part('共同端点：逐轨迹平均精确率',h=73,left=.31);f,a,_,_=q;forest(a,[avg([r for r in rows if r['method']==m],'average_precision') for m in methods],names,'平均精确率（AP）',zero=False,colors=[C['baseline'],C['local'],C['random'],C['full'],C['fault']]);a.set_xlim(0,1);parts.append(q)
 q=part('全分钟流：故障类别×方法',h=73,left=.25);f,a,_,_=q;dense=read(RES/'confirmatory_quality_results.json')['results'];types=['spike','stuck','drift','shift','clock'];mn=['Hampel','条件一致性'];matrix=[]
 for j,m in enumerate(mn):
  for i,ty in enumerate(types):
   vv=[r[ty+'_recall'] for r in dense if r['method']==m and r[ty+'_recall'] is not None];value=np.mean(vv);matrix.append([m,ty,value]);a.scatter(i,j,s=260,c=[value],vmin=0,vmax=1,cmap='Blues',edgecolor='#CCC',lw=.4);a.text(i,j,f'{value:.2f}',ha='center',va='center',fontsize=10.45,color='white' if value>.6 else '#222')
 a.set(xticks=range(5),xticklabels=['尖峰','卡死','漂移','错时','时钟'],yticks=[0,1],yticklabels=mn,xlim=(-.6,4.6),ylim=(-.7,1.7));a.grid(False);parts.append(q)
 finish('09_faults',parts,source(RES/'confirmatory_common_quality_results.json',RES/'confirmatory_quality_results.json',RES/'advanced_confirmatory/quality_11.npz',*[RES/f'quality_endpoints_{i}.npz' for i in range(36,46)]),'PR为10条最终留出轨迹共同端点的有效单元汇总，CATCH仅种子11；F1与AP先在轨迹内平均模型种子。点与95% t区间以10轨迹为单位。故障类型点阵单独使用全分钟协议，不与端点PR混用；不做点调整。')
 rows=read(RES/'codec_results.json')['results'];ds=sorted(set(r['delta'] for r in rows));parts=[]
 q=part('完整29通道观测：误差界与总字节',h=78);f,a,_,_=q
 for key,label,col,ls in [('raw_zlib_bytes','原视图zlib',C['baseline'],'--'),('complete_codec_bytes','完整观测编码',C['full'],'-')]:
  xx=np.array(ds);bound=.001*np.sqrt(xx/.005);vals=[np.array([r[key]+(r['decoder_bytes'] if key=='complete_codec_bytes' else 0) for r in rows if r['delta']==d])/1024 for d in ds];me=[mean_ci(v) for v in vals];a.errorbar(bound,[v[0] for v in me],yerr=[v[1] for v in me],color=col,ls=ls,marker='o',capsize=2,label=label)
 a.set(xlabel='速度残差允许误差／毫米/秒',ylabel='完整视图传输量／KiB',xscale='log');a.set_xticks([.0005,.001,.003],['0.0005','0.001','0.003']);a.xaxis.set_minor_formatter(NullFormatter());a.legend();parts.append(q)
 q=part('状态摘要：量化误差与自身总字节',h=78);f,a,_,_=q
 for d in ds:
  rr=[r for r in rows if r['delta']==d];a.scatter([r['latent_nmae'] for r in rr],[(r['state_codec_bytes']+r['state_response_decoder_bytes'])/1024 for r in rr],s=18,label=f'δ={d:g}')
 a.set(xlabel='潜在状态归一化MAE',ylabel='状态摘要传输量／KiB',xscale='log');a.legend(fontsize=10.45);parts.append(q)
 q=part('完整字节压缩比：包含解码表',180,48,left=.12,bottom=.28);f,a,_,_=q;vals=[np.array([r['complete_ratio'] for r in rows if r['delta']==d]) for d in ds];a.errorbar(ds,[v.mean() for v in vals],yerr=[v.std(ddof=1) for v in vals],color=C['full'],marker='o',capsize=2);a.axhline(1,color='#888',ls='--');a.set(xlabel='潜在状态量化步长δ',ylabel='原视图字节/完整编码字节',xscale='log');parts.append(q)
 finish('10_codec',parts,source(RES/'codec_results.json',ROOT/'research/data0_extension/module_studies.py'),'开发测试10轨迹。完整观测包括2316字节解码表及残差；速度允许误差为ε/2，其余模态按各自物理单位设界。状态摘要另含物理解码表，重建对象不同。上左误差棒为轨迹95% t区间，下图为轨迹间标准差；72.4%维数减少不等于字节压缩比。')

def grain_knowledge():
 parts=[];rows=K['forecast'];modes=['single_node','single_scale','no_graph','multiscale'];names=['代表节点多尺度','区域单尺度','区域独立多尺度','区域协同多尺度'];base=avg([r for r in rows if r['method']=='multiscale'],'rmse')
 q=part('预测价值：相同轨迹的配对误差',180,61,left=.20,bottom=.22);f,a,_,_=q
 forest(a,[avg([r for r in rows if r['method']==m],'rmse')-base for m in modes[:-1]],names[:-1],'未来10分钟归一化RMSE差值：删减−协同多尺度');parts.append(q)
 gr=K['granularity'];ks=[6,12,24]
 for metric,label,title in [('quantization_mse','量化均方误差','粒度与量化保真'),('coverage','测试覆盖度','粒度与模式覆盖'),('seed_pair_ari','调整兰德指数','跨种子划分稳定性')]:
  q=part(title,h=56);f,a,_,_=q
  if metric=='seed_pair_ari':
   vv=[next(r[metric] for r in gr if r['k']==k) for k in ks];a.plot(ks,vv,color=C['local'],marker='s',ls='--')
  else:
   for seed in [11,23,37]:a.plot(ks,[next(r[metric] for r in gr if r['k']==k and r['seed']==seed) for k in ks],marker='o',alpha=.65,color=PAL[[11,23,37].index(seed)],label=f'种子{seed}')
  a.set(xlabel='训练原型数量K',ylabel=label,xticks=ks);parts.append(q)
  if metric=='quantization_mse':a.legend(loc='upper right',fontsize=10.45)
 finish('11_grain_forecast',parts,source(RES/'confirmatory_knowledge_results.json'),'预测差值在10条最终留出轨迹内配对，菱形与95% t区间以轨迹为单位。代表节点特征来自共享全局状态重建，不代表仅安装一个传感器。粒度图保留3个模型种子；ARI每个K只有一个跨种子汇总量，不据重复行计算区间。')
 accepted=[r for r in K['relations'] if r['accepted']];labels=[f"区域{r['source_region']+1}→{r['target_region']+1}，{r['lag_minutes']}分" for r in accepted];q=part('验证筛选的六条预测关联：独立留出增益',180,105,left=.25,bottom=.14,right=.81);f,a,_,_=q;vals=[[v['gain'] for v in r['test']] for r in accepted];forest(a,vals,labels,'留出MSE降低量（正值表示预测改善）',colors=[C['full'] if np.mean(v)>0 else C['fault'] for v in vals])
 for i,r in enumerate(accepted):a.text(1.04,i,f"q={r['q']:.3f}",transform=a.get_yaxis_transform(),ha='left',va='center',fontsize=10.45)
 finish('12_relations',[q],source(RES/'confirmatory_knowledge_results.json'),'18条候选在6条验证轨迹上筛选，399次区域内循环移位负对照并作BH校正；6条通过验证筛选，4条留出均值为正。散点为10条最终留出轨迹，横线为95% t区间；验证q值旁列。验证重建目标与留出物理参考不同，不连接其增益。关联不作因果解释。',1)
 parts=[];p=TRACE['prediction'];lo,hi=1624,1924;time=np.arange(lo,hi);q=part('S01距离：融合响应与已发布局部粒',180,46,left=.10,bottom=.28);f,a,_,_=q;a.plot(time/60,p[lo-24:hi-24,1],color=C['baseline'],label='融合响应');error_time=[];error_value=[]
 gg=[g for g in GR if g['level']=='local' and g['object_id']==1 and g['end_minute']>lo and g['start_minute']<hi]
 for i,g in enumerate(gg):
  tt=np.arange(max(lo,g['start_minute']),min(hi,g['end_minute']));ix=tt-24;vv=(tt-g['start_minute'])*g['slope'][1]+g['intercept'][1];a.plot(tt/60,vv,color=C['full'],ls='--',label='局部粒' if i==0 else None);a.axvline(g['start_minute']/60,color='#D5DDE1',lw=.5);error_time.extend(tt);error_value.extend(abs(vv-p[ix,1])/.1)
 a.set(xlabel='时间／小时',ylabel='距离／毫米',xlim=(lo/60,hi/60));a.legend(ncol=2);parts.append(q)
 q=part('局部线性近似：误差与容差',180,36,left=.10,bottom=.34);f,a,_,_=q;a.plot(np.array(error_time)/60,error_value,color=C['full'],lw=.9);a.axhline(1,color=C['fault'],ls='--');a.set(xlabel='时间／小时',ylabel='绝对误差/容差',ylim=(0,1.08),xlim=(lo/60,hi/60));parts.append(q)
 tokens=TRACE['tokens'].astype(int);levels=np.arange(tokens.max()+1);mat=(levels[:,None]==tokens).astype(int);q=part('模式分配：名义类别栅格',180,61,left=.10,bottom=.22);f,a,_,_=q;heat(f,a,mat,extent=[24/1440,4,len(levels)-.5,-.5],cmap=ListedColormap(['#F3F5F6',C['baseline']]),vmin=0,vmax=1);a.set(xlabel='回放时间／天',ylabel='模式编号',yticks=[0,4,8,12]);parts.append(q)
 q=part('原型总数：数据驱动的增量出生',180,31,left=.10,bottom=.40);f,a,_,_=q;count=np.maximum.accumulate(np.maximum(tokens+1,12));a.step((np.arange(len(tokens))+24)/1440,count,where='post',color=C['full']);a.set(xlabel='回放时间／天',ylabel='原型总数',yticks=[12,13],ylim=(11.8,13.2));parts.append(q)
 finish('13_grain_evolution',parts,source(RES/'hierarchical_grains.jsonl',RES/'confirmatory_trace_36_11_6_Full_none.npz'),'局部距离近似容差0.1毫米，相对融合响应计算，不能解释为相对物理真值的误差。模式编号只表示类别；轨迹36新增1个模式，总数12→13。10条留出中平均新增0.1个，新增模式不自动代表损伤。',1)

def ablations_robustness_cost():
 cases=[('no_quality','去除质量约束'),('no_fusion','仅节点局部'),('no_codec','去除状态量化'),('single_scale','单时间尺度'),('no_graph','无跨区域预测输入'),('frozen_knowledge','冻结更新及反馈')];base=avg(runrows(),'normalized_mae');parts=[]
 q=part('最终留出：配对模块消融',180,80,left=.24,bottom=.16);f,a,_,_=q;forest(a,[avg(runrows(ab=ab),'normalized_mae')-base for ab,name in cases],[name for ab,name in cases],'归一化MAE差值：消融−完整');parts.append(q)
 q=part('零附近局部窗：其余五项消融',180,65,left=.24,bottom=.22);f,a,_,_=q;small=[x for x in cases if x[0]!='no_fusion'];forest(a,[avg(runrows(ab=ab),'normalized_mae')-base for ab,name in small],[name for ab,name in small],'归一化MAE差值：消融−完整');parts.append(q)
 # Exact 2×2 interaction using all four configurations on the SAME trajectories.
 interaction=avg(runrows(ab='no_fusion'),'normalized_mae')+avg(runrows('RoundRobin'),'normalized_mae')-avg(runrows(),'normalized_mae')-avg(runrows('RoundRobin','no_active_no_fusion'),'normalized_mae')
 q=part('主动决策×互补融合：二因素交互',180,41,left=.24,bottom=.32);f,a,_,_=q;forest(a,[interaction],['主动×融合交互'],'误差差分之差');parts.append(q)
 finish('14_ablation',parts,source(RES/'confirmatory_results.json'),'同一最终留出10轨迹；模型种子在轨迹内平均。正值表示消融后误差升高。区间为轨迹95% t区间。冻结消融同时停止增量预测、原型出生与变化量反馈；去图仅去除跨区域预测输入。交互跨越零，不据此声称存在稳定协同增益。',1)
 rows=read(RES/'robustness_results.json')['results'];parts=[]
 for mult in [1.,2.,4.]:
  q=part(f'受控开发测试：噪声系数{int(mult)}',h=54);f,a,_,_=q
  for method,col,ls in [('global',C['global'],'--'),('local',C['local'],':'),('hybrid',C['full'],'-')]:
   vals=[avg([r for r in rows if r['method']==method and r['noise_multiplier']==mult and r['extra_missing']==drop],'normalized_mae') for drop in [0.,.15,.35,.55]];me=[mean_ci(v) for v in vals];a.errorbar([0,.15,.35,.55],[x[0] for x in me],yerr=[x[1] for x in me],color=col,ls=ls,marker='o',ms=3,capsize=2,label={'global':'全局低秩','local':'节点局部','hybrid':'互补融合'}[method])
  a.set(xlabel='额外缺失比例',ylabel='归一化MAE',xticks=[0,.35,.55]);a.legend(fontsize=10.45);parts.append(q)
 q=part('最终留出：工况内配对差值',180,78,left=.23,bottom=.18);f,a,_,_=q
 for i,domain in enumerate(DOMAIN):
  b=avg(runrows('RoundRobin',domain=domain),'normalized_mae');v=avg(runrows(domain=domain),'normalized_mae')-b
  a.scatter(v,i+np.linspace(-.12,.12,len(v)),s=24,color=C['full']);a.plot([v.min(),v.max()],[i,i],color=C['full'],lw=.8)
 a.axvline(0,color='#888',ls='--');a.set(yticks=range(5),yticklabels=[f'{DOMAIN[d]}（n={sum(r["domain"]==d and r["split"]=="confirmatory_test" for r in MAN["scenes"])}）' for d in DOMAIN],xlabel='归一化MAE差值：主动协同−轮询');a.invert_yaxis();parts.append(q)
 finish('15_robustness',parts,source(RES/'robustness_results.json',RES/'confirmatory_results.json'),'噪声与缺失曲线采用10条开发轨迹，2个扰动种子先在轨迹内平均，误差棒为轨迹95% t区间。工况为名义类别；下图保留全部最终留出轨迹点，样本数3/2/2/1/2，不对单轨迹工况估计区间。')
 rows=read(RES/'advanced_confirmatory/results.json')['forecast'];methods=['持续值','局部趋势','子空间一步预测','差分岭回归','TimeFilter任务适配'];base=avg([r for r in rows if r['method']=='差分岭回归'],'nmae');parts=[]
 q=part('完整历史输入：29通道下一分钟预测',180,70,left=.22,bottom=.2);f,a,_,_=q;names=[m for m in methods if m!='差分岭回归'];forest(a,[avg([r for r in rows if r['method']==m],'nmae')-base for m in names],['持续值','局部趋势','子空间预测','TimeFilter适配'],'预测归一化MAE差值：方法−差分岭回归');parts.append(q)
 q=part('部分观测主动估计：CPU平均计算代价',180,66,left=.13,bottom=.23);f,a,_,_=q
 for j,pol in enumerate(['RoundRobin','Random','Full']):
  vals=[avg(runrows(pol,k=k,seed=11),'ms_per_step') for k in [3,6,9]];me=[mean_ci(v) for v in vals];a.errorbar([3,6,9],[m[0] for m in me],yerr=[m[1] for m in me],marker=['o','s','^'][j],ls=['--',':','-'][j],color=[C['baseline'],C['random'],C['full']][j],capsize=2,label=['轮询','随机','主动协同'][j])
 a.set(xlabel='每分钟激活节点数',ylabel='轨迹平均CPU耗时／毫秒',xticks=[3,6,9]);a.legend(ncol=3);parts.append(q)
 finish('16_advanced_cost',parts,source(RES/'advanced_confirmatory/results.json',RES/'confirmatory_results.json'),'上：故障前完整到达历史的29通道一步预测，10轨迹配对，TimeFilter种子先在轨迹内平均。下：36响应量部分观测当前估计的实际桌面CPU计时，共同种子11，点为轨迹均值的再平均，95% t区间表示轨迹间变化，不是逐步时延分位数。两任务不作精度—效率连线。',1)

def legacy_experiments():
 """Older single-trajectory protocols remain a separately labelled appendix."""
 E=OLD/'experiments';parts=[];rows=read(OLD/'forecast_table.json');models=['Persistence','LocalTrend','RidgeResidual','TimeFilter','校准融合'];names=['持续值','局部趋势','残差岭回归','TimeFilter','校准融合']
 for key,title,unit in [('normalized_mae','全模态归一化误差','归一化MAE'),('velocity_mae','速度预测','毫米/秒'),('inclination_mae','倾角预测','度'),('distance_mae','距离预测','毫米'),('temperature_mae','温度预测','℃'),('humidity_mae','湿度预测','%RH')]:
  q=part(title,h=56,left=.34,bottom=.25);f,a,_,_=q
  for i,m in enumerate(models):
   v=[r[key] for r in rows if r['model']==m];a.scatter(v,i+np.linspace(-.10,.10,len(v)),s=20,color=PAL[i]);a.plot([min(v),max(v)],[i,i],lw=.8,color=PAL[i])
  a.set(yticks=range(5),yticklabels=names,xlabel=unit);a.invert_yaxis();parts.append(q)
 finish('legacy_E01_forecast',parts,source(OLD/'forecast_table.json'),'原Dataset0第四天单条轨迹，1416个预测时刻。点为模型种子，横线仅为种子最小—最大范围；确定性基线单点。该范围不是跨结构置信区间。')
 parts=[];rows=read(E/'fault_metrics.json')['results'];models=['Hampel','CATCH','NaiveProduct','QualityFusion'];names=['Hampel','CATCH','简单乘积','质量融合']
 q=part('旧协议：连续评分PR',h=75);f,a,_,_=q
 for i,m in enumerate(['Hampel','CATCH','QualityFusion']):
  d=np.load(E/f'fault_{m}.npz');y=d['labels'][4344:].ravel();score=d['score'][4344:].ravel();pr,rc,_=precision_recall_curve(y,score);ix=np.linspace(0,len(pr)-1,min(1500,len(pr))).astype(int);a.plot(rc[ix],pr[ix],color=PAL[i],ls=['--',':','-'][i],label={'QualityFusion':'质量融合'}.get(m,m))
 a.set(xlabel='召回率',ylabel='精确率',xlim=(0,1),ylim=(0,1.02));a.legend();parts.append(q)
 q=part('旧协议：故障识别与物理变化保留',h=75);f,a,_,_=q
 for i,m in enumerate(models):
  rr=[r for r in rows if r['model']==m];a.scatter([r['true_physical_retention'] for r in rr],[r['f1'] for r in rr],color=PAL[i],marker=['o','s','^','D'][i],s=28,label=names[i])
 a.set(xlabel='真实物理变化窗口保留率',ylabel='故障单元F1',xlim=(0,1.02),ylim=(0,1.02));a.legend();parts.append(q)
 finish('legacy_E02_fault_quality',parts,source(E/'fault_metrics.json',*[E/f'fault_{m}.npz' for m in ['Hampel','CATCH','QualityFusion']]),'旧单轨迹测试副本：0.7%尖峰及16段卡死，3种子。PR仅评价连续分数，最终剔除含验证阈值与卡死规则；不作点调整。')
 rows=read(E/'active_metrics.json')['results'];policies=['RoundRobin','Random','Variance','CooperativeUCB','KnowledgeUCB'];names=['轮询','随机','方差','协同','粒化反馈'];parts=[]
 q=part('旧单轨迹：共同种子11的预算曲线',h=76);f,a,_,_=q
 for i,m in enumerate(policies):
  rr=sorted([r for r in rows if r['policy']==m and r['seed']==11],key=lambda r:r['query_fraction']);a.plot([r['query_fraction'] for r in rr],[r['normalized_mae'] for r in rr],color=PAL[i],ls=['--',':','-.','-','-'][i],marker=['o','s','^','D','v'][i],label=names[i])
 a.set(xlabel='节点查询比例',ylabel='归一化MAE');a.legend(fontsize=10.45);parts.append(q)
 q=part('6/12预算：与轮询的同种子差值',h=76,left=.29);f,a,_,_=q;base={r['seed']:r['normalized_mae'] for r in rows if r['policy']=='RoundRobin' and r['budget_nodes']==6}
 for i,m in enumerate(policies[1:]):
  rr=[r for r in rows if r['policy']==m and r['budget_nodes']==6];v=[r['normalized_mae']-base[r['seed']] for r in rr];a.scatter(v,i+np.linspace(-.1,.1,len(v)),color=PAL[i+1],s=25);a.plot([min(v),max(v)],[i,i],color=PAL[i+1],lw=.8)
 a.axvline(0,color='#888',ls='--');a.set(yticks=range(4),yticklabels=names[1:],xlabel='归一化MAE差值：策略−轮询');a.invert_yaxis();parts.append(q)
 finish('legacy_E03_active_budget',parts,source(E/'active_metrics.json'),'该实验只使用原Dataset0第四天，与10条最终留出协议分开。6/12预算比较3种子，3/12及9/12预算仅种子11；差值图不计算跨轨迹置信区间。')
 parts=[];cm=read(E/'compression_metrics.json');rows=cm['results'];q=part('旧融合编码：重建误差',h=65,left=.32);f,a,_,_=q
 for i,m in enumerate(['PCA8','PCA8-VQ32','MultimodalVQ']):
  v=[r['test_nrmse'] for r in rows if r['model']==m];a.scatter(v,[i]*len(v),s=24,color=PAL[i])
 a.set(yticks=range(3),yticklabels=['PCA8','PCA8＋量化','多模态VQ'],xlabel='归一化RMSE');a.invert_yaxis();parts.append(q)
 q=part('模型字节摊销：有效压缩阈值',h=65);f,a,_,_=q;n=np.arange(1,251);a.plot(n,n*2784/(277995+n*328),color=C['baseline']);a.axhline(1,color=C['fault'],ls='--');a.scatter([59],[cm['coding']['end_to_end_ratio']],color=C['full'],s=30);a.set(xlabel='24分钟数据块数',ylabel='原始字节/总传输字节');parts.append(q)
 q=part('每块精确载荷字节构成',180,47,left=.18,bottom=.27);f,a,_,_=q;values=[1,232,87,8];a.barh(range(4),values,color=PAL[:4],height=.55)
 for i,v in enumerate(values):a.text(v+3,i,str(v),va='center',fontsize=10.45)
 a.set(yticks=range(4),yticklabels=['码字','均值＋标准差','有效性位图','时间戳'],xlabel='字节',xlim=(0,265));a.invert_yaxis();parts.append(q)
 finish('legacy_E04_compression',parts,source(E/'compression_metrics.json'),'旧神经VQ：单块原视图2784字节，载荷328字节，模型277995字节。59个测试块中，仅载荷压缩8.49倍，含模型总计约0.552倍；压缩比1为盈亏参考线。')
 kn=read(E/'knowledge_metrics.json');ke=np.load(E/'knowledge_evolution.npz');parts=[]
 q=part('旧协议：原型总数的实际增量',180,43,left=.11,bottom=.29);f,a,_,_=q;birth=np.array([r['time_s']/86400 for r in kn['births']]);a.step([0]+birth.tolist()+[4],[8]+list(range(9,18))+[17],where='post',color=C['full']);a.set(xlabel='时间／天',ylabel='原型总数',xlim=(0,4));parts.append(q)
 q=part('旧协议：最近原型距离与出生阈值',180,47,left=.11,bottom=.28);f,a,_,_=q;dist=ke['prototype_distance'];a.plot(np.arange(len(dist))/1440,dist,color=C['baseline'],lw=.8);a.axhline(kn['novelty_radius'],color=C['fault'],ls='--');a.scatter(birth,[kn['novelty_radius']]*len(birth),marker='|',color=C['full'],s=38);a.set(xlabel='时间／天',ylabel='模态均衡距离',xlim=(0,4));parts.append(q)
 q=part('旧协议：风险的局部时空分布',180,61,left=.11,bottom=.22);f,a,_,_=q;risk=np.array([[next(n['risk'] for n in fr['nodes'] if n['node_id']==i) for fr in FRAMES] for i in IDS]);heat(f,a,risk,extent=[0,4,11.5,-.5],vmin=0,vmax=1,cmap='Greys',label='风险分数');a.set(yticks=range(12),yticklabels=IDS,xlabel='时间／天');parts.append(q)
 finish('legacy_E05_knowledge_evolution',parts,source(E/'knowledge_metrics.json',E/'knowledge_evolution.npz'),'原型总数8→17为计数，可用阶梯图。绿色标记为实际出生时刻；连续3个五分钟摘要越过训练阈值才增生。旧协议跨状态重复规则数为0。',1)
 ka=np.load(E/'active_KnowledgeUCB.npz');selection=ka['selected'];novel=ka['novelty'];parts=[];length=len(selection);elapsed=(np.arange(length)+4344)/1440
 q=part('旧协议：逐分钟实际动作',180,65,left=.11,bottom=.22);f,a,_,_=q;heat(f,a,selection.T,extent=[elapsed[0],4,11.5,-.5],vmin=0,vmax=1,cmap=ListedColormap(['#F4F6F7',C['baseline']]));a.set(yticks=range(12),yticklabels=IDS,xlabel='时间／天');parts.append(q)
 q=part('对齐当前动作的上一时刻新颖性',180,65,left=.11,bottom=.22);f,a,_,_=q;lag=np.full_like(novel,np.nan);lag[1:]=novel[:-1];heat(f,a,lag.T,extent=[elapsed[0],4,11.5,-.5],cmap='magma',label='新颖性贡献');a.set(yticks=range(12),yticklabels=IDS,xlabel='时间／天');parts.append(q)
 q=part('局部S01：反馈滞后一拍',180,40,left=.11,bottom=.34);f,a,_,_=q;lo,hi=0,min(150,length);a.plot((np.arange(lo,hi)+4344)/60,lag[lo:hi,0],color=C['local'],label='上一分钟新颖性');a.scatter((np.arange(lo,hi)[selection[lo:hi,0].astype(bool)]+4344)/60,np.zeros(int(selection[lo:hi,0].sum())),color=C['full'],s=8,label='本分钟动作');a.set(xlabel='时间／小时',ylabel='新颖性贡献');a.legend(ncol=2);parts.append(q)
 finish('legacy_E06_knowledge_feedback',parts,source(E/'active_KnowledgeUCB.npz'),'原保存数组为当前观测更新后的新颖性，本图向后平移一拍，对齐下一分钟动作。首行缺少保存前的反馈值，保持空白。此旧新颖性机制与扩充版本的预测变化量ν分别定义。',1)
 # Reconstruct the missing two old block-level views using the frozen VQ decoder.
 # These are deterministic saved-model inferences, not retraining or new experiments.
 import ast,torch
 from torch import nn
 tree=ast.parse((OLD/'run_granules.py').read_text(encoding='utf-8-sig'));cls=next(x for x in tree.body if isinstance(x,ast.ClassDef) and x.name=='VQ');scope={'nn':nn,'torch':torch,'D':696}
 exec(compile(ast.Module(body=[cls],type_ignores=[]),str(OLD/'run_granules.py'),'exec'),scope)
 model=scope['VQ']();model.load_state_dict(torch.load(E/'vq_11.pt',weights_only=True));model.eval();torch.set_num_threads(1)
 fault=np.load(E/'fault_QualityFusion.npz');ends=np.arange(4344,5760,24);reference=np.stack([S['z'][t-24:t] for t in ends]);preds=[]
 for series in [S['z'],fault['corrupted'],fault['cleaned']]:
  raw=np.stack([series[t-24:t] for t in ends]).astype(np.float32);mu=raw.mean(1,keepdims=True);sd=np.maximum(raw.std(1,keepdims=True),.02);norm=((raw-mu)/sd).reshape(-1,696)
  with torch.no_grad():recon,_,codes,_=model(torch.tensor(norm))
  preds.append(recon.numpy().reshape(-1,24,29)*sd+mu)
 expected=read(E/'fusion_pipeline_metrics.json')['results'];computed=[float(np.sqrt(((v-reference)**2).mean())) for v in preds]
 assert np.allclose(computed,[r['normalized_rmse'] for r in expected],rtol=2e-6), (computed,expected)
 np.savez_compressed(OUT/'source_data/legacy_E07_block_predictions.npz',predictions=np.array(preds),reference=reference,ends=ends)
 parts=[]
 for mod,title,unit in [('velocity','速度','毫米/秒'),('distance','距离','毫米'),('inclination','倾角','度')]:
  q=part('同一24分钟数据块：'+title,h=70,left=.21,bottom=.29);f,a,_,_=q;ix=[c['index'] for c in CH if c['modality']==mod];values=np.array([(abs(pred-reference)[:,:,ix]*S['scale'][ix]).mean((1,2)) for pred in preds])
  for b in range(len(ends)):a.plot(range(3),values[:,b],color='#BAC6CD',lw=.5,alpha=.5)
  for i,col in enumerate([C['baseline'],C['fault'],C['full']]):a.scatter(np.full(len(ends),i)+np.linspace(-.08,.08,len(ends)),values[i],color=col,s=7,alpha=.65)
  a.set(xticks=range(3),xticklabels=['无故障\n参照','故障直接\n编码','质量处理\n后编码'],ylabel='块内MAE／'+unit,xlim=(-.4,2.4));parts.append(q)
 finish('legacy_E07_joint_pipeline',parts,source(E/'fusion_pipeline_metrics.json',E/'vq_11.pt',E/'fault_QualityFusion.npz',OLD/'study_data.npz'),'每条细线连接相同24分钟块的3个配置，共59个第四天不重叠块。补充冻结模型推理与已保存汇总误差一致；不将59个相关时间块视为59个独立场景，不绘制跨场景置信区间。')

def main():
 global INDEX,AUDIT,SOURCES
 if (OUT/'production_manifest.json').exists():INDEX=read(OUT/'production_manifest.json')
 if (OUT/'audit/panel_fonts.json').exists():AUDIT=read(OUT/'audit/panel_fonts.json')
 if (OUT/'audit/source_hashes.json').exists():SOURCES=read(OUT/'audit/source_hashes.json')
 groups={'old':old_data,'spatial':spatial,'methods':methods,'data':dataset_topology,'active':active_fusion,'quality':quality_codec,'knowledge':grain_knowledge,'ablation':ablations_robustness_cost,'legacy':legacy_experiments}
 with threadpool_limits(1):
  for group in (sys.argv[1:] or list(groups)):groups[group]()
 # Latest audit record wins on re-render; preserve only delivered panels.
 names={p['file'] for r in INDEX for p in r['panels']};latest={a['file']:a for a in AUDIT if a['file'] in names};AUDIT=list(latest.values())
 write(OUT/'audit/panel_fonts.json',AUDIT)
 INDEX.sort(key=lambda r:list(REC).index(r['file']));write(OUT/'production_manifest.json',INDEX)
 assert not sum(x['violations'] for x in AUDIT), 'Font audit failure'
 print('READY',len(INDEX),'figures',len(AUDIT),'panels',flush=True)

if __name__=='__main__':main()



