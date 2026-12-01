"""Publication figures for the revised CAVE report. Original sources are read only."""
from pathlib import Path
import sys,json,csv,math,collections
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.patches import Polygon
from matplotlib.collections import PatchCollection
from scipy.stats import spearmanr
from sklearn.metrics import precision_recall_curve
ROOT=Path(__file__).resolve().parents[2];O=Path(__file__).resolve().parent;E=O/'experiments';G=O/'figures';G.mkdir(exist_ok=True)
sys.stdout.reconfigure(encoding='utf-8')
def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
A=read(ROOT/'reports/data_report_20261027/audit_summary.json');P=read(O/'study_protocol.json');S=np.load(O/'study_data.npz');X=S['observed'];Z=S['z'];chs=P['channels'];ids=P['nodes'];t=np.arange(5760)/1440
R=np.load(ROOT/'reports/data_report_20261027/real_clean_view.npz');old=np.load(ROOT/'reports/data_report_20261027/dataset0_view.npz');F=old['features']
nodes=read(ROOT/'cave_monitor/data/Dataset0/nodes.json');byid={n['id']:n for n in nodes}
sp=read(ROOT/'cave_monitor/dist/assets/Dataset0/spatial.json');site=read(ROOT/'cave_monitor/dist/assets/site-constraints.json')
font=FontProperties(fname='C:/Windows/Fonts/msyh.ttc')
plt.rcParams.update({'font.family':[font.get_name(),'DejaVu Sans'],'font.size':8.2,'axes.spines.top':False,'axes.spines.right':False,'axes.linewidth':.6,'axes.labelcolor':'#253E50','axes.edgecolor':'#9EADB6','xtick.color':'#526775','ytick.color':'#526775','grid.color':'#E5EBEF','grid.linewidth':.5,'pdf.fonttype':42,'svg.fonttype':'none','axes.unicode_minus':False,'legend.frameon':False})
B='#176A9A';T='#008B82';OCH='#D98128';RED='#C55353';PUR='#7962A8';GREY='#667781';COL=[B,T,OCH,RED,PUR]
index=[]
def save(fig,name,caption,source):
 fig.savefig(G/(name+'.pdf'),bbox_inches='tight',pad_inches=.13)
 fig.savefig(G/(name+'.svg'),bbox_inches='tight',pad_inches=.13)
 fig.savefig(G/(name+'.png'),dpi=300,bbox_inches='tight',pad_inches=.13)
 index.append(dict(file=name,title=caption,source=source))
 plt.close(fig);print('FIGURE',name,flush=True)
def make(rows=1,cols=1,h=3,w=7.1):
 return plt.subplots(rows,cols,figsize=(w,h),layout='constrained',squeeze=False)
def lab(ax,title,x='',y=''):
 ax.set_title(title,loc='left',fontsize=9.4,fontweight='bold',pad=9);ax.set_xlabel(x);ax.set_ylabel(y);ax.grid(alpha=.6,axis='y')
def panelmap(ax):
 ax.add_patch(Polygon(site['outer_boundary'],facecolor='#F3F6F8',edgecolor='#71838E',lw=.7,zorder=0))
 ax.add_patch(Polygon(site['partition_wall'],facecolor='white',edgecolor='#71838E',lw=.7,zorder=4))
 for p in site['obstacles']:ax.add_patch(Polygon(p,facecolor='#CBD4DA',edgecolor='#71838E',lw=.5,zorder=4))
 ax.set(xlim=(-4,16),ylim=(-4.1,4.7));ax.set_aspect('equal');ax.tick_params(labelsize=6.5);ax.set_xlabel('X / m');ax.set_ylabel('Y / m')
 for n in nodes:
  ref=n['id'] in [6,9,15]
  ax.scatter(n['x'],n['y'],s=12,marker='^' if ref else 'o',facecolor='white' if ref else '#253E50',edgecolor='#253E50',lw=.5,zorder=5)
# capability matrix
fig,axs=make(h=3.5);ax=axs[0,0]
cap=np.zeros((15,6))
for j in range(15):
 cap[j,0]=1
 cap[j,1]=j+1 in [1,2,3,13,14,15];cap[j,2]=j+1 in [4,5,6]
 cap[j,3]=cap[j,4]=j+1 in [7,8,9,10,11,12];cap[j,5]=j+1 in [7,8,9,13,14,15]
ax.imshow(cap.T,cmap='Blues',vmin=0,vmax=1,aspect='auto')
ax.set_xticks(range(15),[f'S{i:02}' for i in range(1,16)])
ax.set_yticks(range(6),['振动 / WTVB02','距离 / SGF','倾角 / HWT901B','温度 / FST100','湿度 / FST100','水浸 / FST100'])
for y,x in np.argwhere(cap.T):ax.text(x,y,'●',ha='center',va='center',color='white',fontsize=8)
lab(ax,'15 个节点的设备能力矩阵','节点编号')
save(fig,'F03_sensor_capability','图3 传感器能力与节点分组。深色表示配置该模态；全部振动设备为WTVB02。','NODE_MAP.csv；用户型号确认')
# real distributions: violin and inner box, symlog keeps long tails
fields=list(A['historical']['valid_channel_stats'])
fig,axs=make(2,3,h=5.3)
for ax,(field,title,unit) in zip(axs.ravel(),[
 ('vel_x_mm_s','(a) 振动速度','mm/s'),('disp_x_um','(b) 振动位移','μm'),('roll_deg','(c) 相对倾角','deg'),
 ('distance_mm','(d) 相对距离字段','字段原单位'),('ambient_temp_c','(e) 环境温度','°C'),('relative_humidity_pct','(f) 相对湿度','%RH')]):
 j=fields.index(field);v=R['values'][:,j][R['mask'][:,j].astype(bool)];rng=np.random.default_rng(12);vplot=rng.choice(v,min(5000,len(v)),replace=False)
 parts=ax.violinplot(vplot,positions=[1],showextrema=False,widths=.72)
 for body in parts['bodies']:body.set_facecolor(B);body.set_alpha(.3)
 ax.boxplot(v,positions=[1],widths=.18,showfliers=False,whis=(1,99),patch_artist=True,boxprops={'facecolor':'white','edgecolor':B},medianprops={'color':RED})
 if field in ['vel_x_mm_s','disp_x_um','distance_mm']:ax.set_yscale('symlog',linthresh=1)
 ax.set_xticks([1],[f'n={len(v):,}']);lab(ax,title,'V4 唯一有效观测',unit)
save(fig,'F06_real_distributions','图6 历史V4观测的分布。箱体为四分位区间，须为p01—p99，小提琴最多抽样5000点；全尾部保留。','real_clean_view.npz；相对量按原视图基准')
# quality: ratios + temporal matrix
fig,axs=make(1,2,h=3.5,w=7.2)
rat=np.divide(R['valid_counts'],R['expected_counts'],out=np.full((15,20),np.nan),where=R['expected_counts']>0)
ax=axs[0,0];im=ax.imshow(np.ma.masked_invalid(rat[:,[0,3,6,9,13,14,17,18,19]].T),vmin=0,vmax=1,cmap='Greys',aspect='auto')
ax.set_xticks(range(15),range(1,16));ax.set_yticks(range(9),['加速度','速度','振动位移','频率','距离','倾角','温度','湿度','水浸']);lab(ax,'(a) 有效值 / 应有字段','节点')
im.cmap.set_bad('#DCE4E9');fig.colorbar(im,ax=ax,fraction=.04,label='有效比例')
ax=axs[0,1];nb=120;mat=np.zeros((15,nb));ct=np.zeros_like(mat)
# Bins follow record order; absent node records remain unobserved.
for i,nn in enumerate(R['nodes']):
 b=min(nb-1,i*nb//len(R['nodes']));j=int(nn)-1
 mat[j,b]+=bool(R['mask'][i].any());ct[j,b]+=1
v=np.divide(mat,ct,out=np.full_like(mat,np.nan),where=ct>0)
ax.imshow(np.ma.masked_invalid(v),vmin=0,vmax=1,aspect='auto',cmap='Greys');ax.set_yticks(range(15),range(1,16));ax.set_xticks([0,59,119],['起始','中段','结束']);lab(ax,'(b) 原始记录顺序中的覆盖','等条数分箱（120箱）','节点')
im.cmap.set_bad('#DCE4E9')
save(fig,'F09_quality','图9 字段质量与记录覆盖。白色至黑色表示有效比例0至1；灰色背景/空白掩膜表示没有应有字段或该箱无记录。','34,410条V4唯一记录；不将节点未上报解释为零值')
# multimodal overview
fig,axs=make(5,1,h=6.2)
for ax,mod,unit in zip(axs.ravel(),['velocity','distance','inclination','temperature','humidity'],['mm/s','mm','deg','°C','%RH']):
 cs=[c for c in chs if c['modality']==mod]
 for c in cs:ax.plot(t,X[:,c['index']],lw=.7,alpha=.7,label=f"S{c['node_id']:02}")
 ax.axvline(2,color=GREY,ls='--',lw=.8);ax.axvline(3,color=GREY,ls='--',lw=.8)
 lab(ax,dict(velocity='(a) 振动速度',distance='(b) 距离变化',inclination='(c) 倾角',temperature='(d) 环境温度',humidity='(e) 相对湿度')[mod],'',unit)
 ax.set_xlim(0,4);ax.legend(ncol=6,fontsize=6.3,loc='upper left')
axs[-1,0].set_xlabel('合成时间 / day')
save(fig,'F11_multimodal_history','图11 Dataset0的五模态时间轨迹。D1—D2用于训练，D3用于验证，D4用于测试；辅助量含原有模拟漂移。','原始观测的Δt加权60s均值；无全时段插值')
# D0 per-day ECDF and counts
fig,axs=make(1,3,h=3.2,w=7.2)
for ax,mod,unit in zip(axs.ravel(),['velocity','inclination','distance'],['mm/s','deg','mm']):
 cs=[c['index'] for c in chs if c['modality']==mod]
 for day in range(4):
  v=np.sort(X[day*1440:(day+1)*1440,cs].ravel());ax.plot(v,np.arange(1,len(v)+1)/len(v),color=COL[day],lw=1,label=f'D{day+1}')
 lab(ax,{'velocity':'(a) 速度分布','inclination':'(b) 倾角分布','distance':'(c) 距离分布'}[mod],unit,'ECDF');ax.legend(fontsize=7)
save(fig,'F12_distribution_shift','图12 固定时长窗口上的逐日经验分布。每个节点·分钟等权，避免变采样导致的记录数偏重。','Dataset0 60s聚合；12/2/5通道分别统计')
# risk transfer functions
fig,axs=make(1,3,h=2.8,w=7.2)
for ax,upper,lo,hi,unit,title in zip(axs.ravel(),[1.05,1.35,17],[.18,.15,2],[.85,1.1,14],['mm/s','deg','mm'],['(a) 振动速度','(b) 已校正倾角绝对值','(c) 已校正距离变化绝对值']):
 xx=np.linspace(0,upper,200);ax.plot(xx,np.clip((xx-lo)/(hi-lo),0,1),color=B,lw=2);ax.axvspan(0,lo,color=T,alpha=.07);ax.axvline(lo,color=GREY,ls=':',lw=.8);ax.axvline(hi,color=GREY,ls=':',lw=.8)
 lab(ax,title,unit,'归一化分数');ax.set_ylim(-.03,1.03)
save(fig,'F13_risk_functions','图13 单模态风险映射。节点分数取有效速度、校正辅助量和水浸状态的最大值；这些阈值是Dataset0实验设定。','dataset0_model.py；不将分数称为失效概率')
# GP maps with risk and uncertainty
cells=sp['cells'];cx=np.array([c['x'] for c in cells]);cy=np.array([c['y'] for c in cells]);ws=np.array([c['weights'] for c in cells]);sd=np.array([c['sd'] for c in cells]);support=np.array([c['supported'] for c in cells])
frames=sum([read(ROOT/f'cave_monitor/dist/assets/Dataset0/day-{i}.json') for i in range(1,5)],[])
polys=[Polygon([(x+.205*math.cos(j*math.pi/3),y+.205*math.sin(j*math.pi/3)) for j in range(6)]) for x,y in zip(cx,cy)]
fig,axs=make(3,2,h=6.0)
for row,hour in enumerate([12,60,84]):
 fr=frames[int(hour*12)];ob={n['node_id']:n for n in fr['nodes']};v=np.array([ob[i]['velocity'] for i in ids]);risk=np.clip((.08+ws@(v-.08)-.18)/.67,0,1)
 for col,data in enumerate([risk,sd]):
  ax=axs[row,col];panelmap(ax)
  pc=PatchCollection([Polygon(p.get_xy()) for p in polys],cmap='YlOrRd' if col==0 else 'Blues',linewidths=0,zorder=1)
  pc.set_array(np.ma.masked_where(~support,data));pc.set_clim(0,1 if col==0 else .12);ax.add_collection(pc)
  ax.set_title(f'{hour} h · '+('振动风险' if col==0 else '估计标准差'),loc='left',fontsize=9)
  fig.colorbar(pc,ax=ax,fraction=.035,pad=.015,label='score' if col==0 else 'mm/s')
save(fig,'F15_spatial_risk_uncertainty','图15 同期空间均值风险与标准差。固定点为黑圆，S06/S09/S15为空心三角；采用原始全场数据。','RBF ℓ=2.6m；支持最近固定点≤2.8m；六边形半径0.205m')
# GP local example
q=int(np.argmin((cx-8.47)**2+(cy-3.63)**2));fr=next(f for f in reversed(frames) if all(n['known'] for n in f['nodes']));ob={n['node_id']:n for n in fr['nodes']};vel=np.array([ob[i]['velocity'] for i in ids]);contrib=ws[q]*(vel-.08);mu=.08+contrib.sum()
fig,axs=make(1,2,h=3.2)
ax=axs[0,0];ax.barh([f'S{i:02}' for i in ids],ws[q],color=[B if w>=0 else OCH for w in ws[q]]);ax.axvline(0,color=GREY,lw=.7);lab(ax,'(a) 查询位置的GP权重','w(q)')
ax=axs[0,1];ax.barh([f'S{i:02}' for i in ids],contrib,color=T);ax.axvline(0,color=GREY,lw=.7);lab(ax,'(b) 对预测均值的贡献','w·(v−0.08) / mm/s')
save(fig,'F16_local_gp','图16 测点附近的可复算贡献。负权重反映GP相关结构，不是正权距离涂色。','同一帧12个固定点；q与结果见数值表')
(O/'local_gp_example.json').write_text(json.dumps(dict(q=[float(cx[q]),float(cy[q])],time_s=fr['time_s'],mean=mu,sd=float(sd[q]),score=float(np.clip((mu-.18)/.67,0,1)),inputs=[dict(node_id=n,weight=float(w),velocity=float(v),contribution=float(z)) for n,w,v,z in zip(ids,ws[q],vel,contrib)]),ensure_ascii=False,indent=2),encoding='utf-8')
# correlation and holdout
fig,axs=make(1,3,h=3.0,w=7.7)
xy=np.array([[byid[i]['x'],byid[i]['y']] for i in ids]);K=np.exp(-np.linalg.norm(xy[:,None]-xy[None,:],axis=-1)**2/(2*2.6**2))
emp=spearmanr(np.diff(X[:2875,:12],axis=0),axis=0).statistic
for ax,data,title in [(axs[0,0],K,'(a) 假设核相关'),(axs[0,1],emp,'(b) 训练期一阶差分Spearman')]:
 im=ax.imshow(data,cmap='RdBu_r',vmin=-1,vmax=1);ax.set_xticks([0,5,11],[ids[i] for i in [0,5,11]]);ax.set_yticks([0,5,11],[ids[i] for i in [0,5,11]]);lab(ax,title,'节点','节点');fig.colorbar(im,ax=ax,fraction=.04)
with (ROOT/'reports/data_report_20261027/spatial_holdout.csv').open(encoding='utf-8-sig') as fp:h=list(csv.DictReader(fp))
actual=np.array([float(r['observed']) for r in h]);pred=np.array([float(r['pred']) for r in h]);ax=axs[0,2]
ax.hexbin(actual,pred,gridsize=28,cmap='Blues',mincnt=1,linewidths=0);ax.plot([0,.9],[0,.9],ls='--',color=OCH,lw=.8);lab(ax,'(c) 留位置预测 / 3378对','隐藏观测 / mm/s','GP均值 / mm/s')
save(fig,'F17_spatial_validation','图17 模型核、经验相关与空间外推分开评价。一阶差分降低共同长期趋势对相关系数的支配。','独立预试验选ℓ；原有隐藏点预测RMSE=0.05256mm/s，95%区间覆盖100%')
# drift
fig,axs=make(2,1,h=4.1)
for ax,n,unit in zip(axs.ravel(),[4,13],['deg','mm']):
 j=ids.index(n);c=next(c['index'] for c in chs if c['node_id']==n and c['modality'] in ['distance','inclination'])
 ax.plot(t,F[:,j,2],color=OCH,lw=.8,label='原观测');ax.plot(t,F[:,j,3],color=B,lw=1,label='反馈校正');ax.plot(t,S['latent'][:,c],color=T,ls='--',lw=1,label='合成物理真值')
 ax.legend(ncol=3,fontsize=7);lab(ax,f'S{n:02} · 同量纲反馈校验','合成时间 / day',unit);ax.set_xlim(0,4)
save(fig,'F18_feedback_drift','图18 原观测、校正响应与物理真值对齐。S04偏移校正后维持零响应，S13的物理位移增长被保留。','原有71次反馈，33次接受；误差按全分辨率流统计，见正文')
# adaptive period heatmap
fig,axs=make(2,1,h=4.1)
interval=np.array([[next(n['interval'] for n in fr['nodes'] if n['node_id']==i) for fr in frames] for i in ids])
ax=axs[0,0];im=ax.imshow(interval,aspect='auto',cmap='viridis',vmin=.5,vmax=3,extent=[0,4,12,0]);ax.set_yticks(np.arange(12)+.5,[f'S{i:02}' for i in ids]);lab(ax,'(a) 原有固定节点采样周期','合成时间 / day');fig.colorbar(im,ax=ax,fraction=.02,label='s')
ax=axs[1,0];ax.plot(t,np.nanmean(S['counts'],axis=1),color=B,lw=.8);lab(ax,'(b) 每分钟平均上报观测数','合成时间 / day','条 / 节点·分钟');ax.set_xlim(0,4)
save(fig,'F19_adaptive_schedule','图19 Dataset0原有秒级变周期轨迹。S01/S07/S13为哨兵；新算法实验另在分钟级实施节点准入。','间隔0.5/1/3s；参考点30s；未改动原始数据')

# Experiments: strong baselines plus official core adaptations
fm=read(E/'forecast_metrics.json');print('forecast keys',list(fm),flush=True)
records=fm['results']
cal=read(E/'forecast_calibration.json')
records+=cal.get('metrics',[])
# Rebuild from saved predictions to keep one metric denominator.
base=np.load(E/'baselines.npz');target=base['target'];ends=base['test_ends'];sc=S['scale']
fore=[]
for name in ['Persistence','LocalTrend']:
 fore.append(dict(model=name,seed=0,values=base[name]))
fore.append(dict(model='RidgeResidual',seed=0,values=np.load(E/'ridge_residual.npz')['test']))
for seed in [11,23,37]:
 fore.append(dict(model='TimeFilter',seed=seed,values=np.load(E/f'timefilter_{seed}/predictions.npz')['test']))
 fore.append(dict(model='校准融合',seed=seed,values=np.load(E/f'fusion_{seed}.npz')['test']))
mods=['velocity','inclination','distance','temperature','humidity'];names=['Persistence','LocalTrend','RidgeResidual','TimeFilter','校准融合']
forecast_rows=[]
for r in fore:
 err=abs(r['values']-target);row=dict(model=r['model'],seed=r['seed'],normalized_mae=float(err.mean()))
 for m in mods:
  ix=[c['index'] for c in chs if c['modality']==m];row[m+'_mae']=float((err[:,ix]*sc[ix]).mean())
 forecast_rows.append(row)
(O/'forecast_table.json').write_text(json.dumps(forecast_rows,ensure_ascii=False,indent=2),encoding='utf-8')
fig,axs=make(2,3,h=5.1,w=7.6)
for ax,key,title,unit in zip(axs.ravel(),['normalized_mae']+[m+'_mae' for m in mods],['(a) 全模态归一化MAE','(b) 速度MAE','(c) 倾角MAE','(d) 距离MAE','(e) 温度MAE','(f) 湿度MAE'],['IQR标准化','mm/s','deg','mm','°C','%RH']):
 for j,name in enumerate(names):
  v=[r[key] for r in forecast_rows if r['model']==name]
  ax.scatter(v,np.full(len(v),j)+np.linspace(-.06,.06,len(v)),color=COL[j],s=18)
  ax.plot([min(v),max(v)],[j,j],color=COL[j],lw=1)
 ax.set_yticks(range(5),names,fontsize=6.7);lab(ax,title,unit);ax.invert_yaxis()
save(fig,'E01_forecast','图2-1 结构响应预测的逐模态误差。点为随机种子，横线为种子范围；确定性基线仅一个点。','D4测试1416个预测时刻；TimeFilter三种子；越小越好')
fault=read(E/'fault_metrics.json')['results']
fig,axs=make(1,3,h=3.2,w=7.6)
models=['Hampel','CATCH','NaiveProduct','QualityFusion']
for ax,key,title in zip(axs[0,:2],['f1','true_physical_retention'],['(a) 注入故障单元F1','(b) 物理变化窗口保留率']):
 for j,name in enumerate(models):
  v=[r[key] for r in fault if r['model']==name];ax.scatter(np.full(len(v),j)+[-.07,0,.07],v,color=COL[j],s=23)
 ax.set_xticks(range(4),['Hampel','CATCH','简单乘积','质量融合'],rotation=22,fontsize=7);lab(ax,title,'','比例');ax.set_ylim(0,1.03)
ax=axs[0,2]
for name,col in [('Hampel',B),('CATCH',T),('QualityFusion',RED)]:
 d=np.load(E/f'fault_{name}.npz');y=d['labels'][4344:].ravel();score=d['score'][4344:].ravel();pr,rc,_=precision_recall_curve(y,score);ax.plot(rc[::max(1,len(rc)//600)],pr[::max(1,len(pr)//600)],color=col,label=name,lw=1)
lab(ax,'(c) 排序分数PR / seed11','召回率','精确率');ax.legend(fontsize=6.5)
save(fig,'E02_fault_quality','图2-2 坏数剔除与真实变化保留的权衡。PR仅评价连续评分；最终剔除还含卡死规则及验证集阈值。','测试副本0.7%尖峰+16段卡死；三种子；不做point adjustment')
act=read(E/'active_metrics.json')['results'];pol=['RoundRobin','Random','Variance','CooperativeUCB','KnowledgeUCB']
fig,axs=make(1,3,h=3.4,w=7.8)
for j,p in enumerate(pol):
 ax=axs[0,0];rows=[r for r in act if r['policy']==p and r['seed']==11];rows.sort(key=lambda r:r['query_fraction']);ax.plot([r['query_fraction'] for r in rows],[r['normalized_mae'] for r in rows],marker='o',ms=3,lw=1,color=COL[j],label=p)
 for ax,key in [(axs[0,1],'normalized_mae'),(axs[0,2],'state_window_observation_ratio')]:
  v=[r[key] for r in act if r['policy']==p and r['budget_nodes']==6]
  ax.scatter(np.full(len(v),j)+[-.07,0,.07],v,color=COL[j],s=20)
lab(axs[0,0],'(a) 预算—重建误差 / seed11','查询节点比例','归一化MAE');axs[0,0].legend(fontsize=5.8,loc='upper right')
for ax,title in [(axs[0,1],'(b) 50%预算下误差'),(axs[0,2],'(c) 状态变化窗口观测比')]:
 ax.set_xticks(range(5),['轮询','随机','方差','协同','粒化反馈'],rotation=25,fontsize=6.8);lab(ax,title,'','归一化MAE' if ax==axs[0,1] else '比例')
save(fig,'E03_active_budget','图2-3 等预算主动准入。主预算每分钟查询6/12节点，含三种子；3/12及9/12为seed11敏感性实验。','各策略相同估计器、各自部分历史；不读取当前未查询值；预热24min不计预算')
cm=read(E/'compression_metrics.json');cr=cm['results']
fig,axs=make(1,3,h=3.2,w=7.6)
for j,name in enumerate(['PCA8','PCA8-VQ32','MultimodalVQ']):
 v=[r['test_nrmse'] for r in cr if r['model']==name];axs[0,0].scatter([j]*len(v),v,color=COL[j],s=25)
axs[0,0].set_xticks(range(3),['PCA8','PCA8+量化','多模态VQ'],rotation=20);lab(axs[0,0],'(a) 重建误差','','归一化RMSE')
ax=axs[0,1];n=np.linspace(1,250,250);ratio=n*2784/(277995+n*328);ax.plot(n,ratio,color=B,lw=1.5);ax.axhline(1,ls='--',lw=.7,color=GREY);ax.scatter([59],[cm['coding']['end_to_end_ratio']],color=RED,s=28);lab(ax,'(b) 模型开销的摊销','24min数据块数','原始 / 总传输字节')
ax=axs[0,2];components=[1,232,87,8];ax.barh(['码字','均值+标准差','有效性位图','时间戳'],components,color=[B,T,OCH,PUR]);lab(ax,'(c) 每块载荷构成','bytes')
save(fig,'E04_compression','图2-4 五模态融合精简的精度与实际字节成本。神经VQ载荷8.49倍压缩；单日计入278kB模型后仅0.552倍。','696 float32值/块；328bytes/块；59个D4不重叠块')
kn=read(E/'knowledge_metrics.json');ke=np.load(E/'knowledge_evolution.npz')
fig,axs=make(3,1,h=5.1)
ax=axs[0,0];birth=np.array([x['time_s']/86400 for x in kn['births']]);ax.step([0]+birth.tolist()+[4],[8]+list(range(9,18))+[17],where='post',color=B);lab(ax,'(a) 原型数随时间增长','合成时间 / day','原型数')
ax=axs[1,0];ax.plot(t,ke['prototype_distance'],color=T,lw=.7);ax.axhline(kn['novelty_radius'],ls='--',color=RED,lw=.9);lab(ax,'(b) 最近原型距离与新颖性阈值','合成时间 / day','模态均衡距离')
ax=axs[2,0];riskgray=np.array([[next(n['risk'] for n in fr['nodes'] if n['node_id']==i) for fr in frames] for i in ids]);im=ax.imshow(riskgray,cmap='Greys',vmin=0,vmax=1,aspect='auto',extent=[0,4,12,0]);ax.set_yticks(np.arange(12)+.5,[f'S{i:02}' for i in ids]);lab(ax,'(c) 节点风险灰度图','合成时间 / day');fig.colorbar(im,ax=ax,fraction=.02,label='risk score')
save(fig,'E05_knowledge_evolution','图2-5 信息颗粒度的在线变化。8个初始原型增至17个；状态风险灰度图展示变化的空间集中性。','五分钟因果摘要；连续3点越过训练阈值才增生；跨状态重复规则为0')
ka=np.load(E/'active_KnowledgeUCB.npz')
fig,axs=make(2,1,h=4.2)
for ax,data,title,cmap in zip(axs.ravel(),[ka['selected'].T,ka['novelty'].T],['(a) 粒化反馈后的实际查询节点','(b) 查询决策所用新颖性贡献（更新后记录）'],['Greys','magma']):
 im=ax.imshow(data,aspect='auto',extent=[4344/1440,4,12,0],cmap=cmap);ax.set_yticks(np.arange(12)+.5,[f'S{i:02}' for i in ids]);lab(ax,title,'合成时间 / day');fig.colorbar(im,ax=ax,fraction=.02)
save(fig,'E06_knowledge_feedback','图2-6 粒化知识返回主动准入策略的在线过程。新颖性由自身部分历史和先前可用校正上下文计算。','seed11；6/12预算；本分钟更新后的新颖性用于下一分钟决策')
pipeline=read(E/'fusion_pipeline_metrics.json')
fig,axs=make(1,2,h=3.0,w=7.2)
labels=['无故障参照','故障直接编码','质量门控后编码']
rows=pipeline['results'];ax=axs[0,0];ax.bar(labels,[r['normalized_rmse'] for r in rows],color=[B,OCH,T],width=.55)
lab(ax,'(a) 质量剔除与融合编码串联','','归一化RMSE')
ax=axs[0,1]
for j,mod in enumerate(['velocity','inclination','distance']):
 vals=[r[mod+'_mae']/rows[0][mod+'_mae'] for r in rows];ax.plot(range(3),vals,marker='o',color=COL[j],label=mod)
ax.set_yscale('log');ax.set_xticks(range(3),labels);lab(ax,'(b) 结构响应重建误差','','MAE / 无故障编码参照');ax.legend(fontsize=7)
save(fig,'E07_joint_pipeline','图2-7 质量处理到五模态编码的串联实验。门控后归一化RMSE为0.39446，无故障编码参照为0.37723。','seed11；59块；恢复值有效性位为0；19,352bytes载荷独立解码通过')
for r in index:
 mapping={'E01':1,'E03':2,'E02':3,'E04':4,'E07':5,'E05':6,'E06':7}
 if r['file'][:3] in mapping:
  import re
  r['title']=re.sub(r'^图2-\d+',f"图2-{mapping[r['file'][:3]]}",r['title'])
(O/'figure_index.json').write_text(json.dumps(index,ensure_ascii=False,indent=2),encoding='utf-8')
print('READY',len(index),flush=True)
