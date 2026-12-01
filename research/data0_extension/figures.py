"""Chinese publication figures from saved numerical outputs; PDF/SVG/PNG."""
from common import *
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch,FancyArrowPatch
from matplotlib.colors import ListedColormap
from pathlib import Path
from threadpoolctl import threadpool_limits
import sys,csv

F=OUT/'figures';F.mkdir(exist_ok=True);INDEX=[]
def finalfile(name):return RESULTS/('confirmatory_'+name)
plt.rcParams.update({'font.family':'sans-serif','font.sans-serif':['Microsoft YaHei','SimHei','DejaVu Sans'],'font.size':9,'axes.titlesize':10,'axes.labelsize':9,'xtick.labelsize':8,'ytick.labelsize':8,'legend.fontsize':7.7,'axes.spines.top':False,'axes.spines.right':False,'axes.unicode_minus':False,'axes.linewidth':.7,'lines.linewidth':1.4,'savefig.dpi':320,'pdf.fonttype':42,'svg.fonttype':'none','figure.constrained_layout.use':True})
COL=['#4477AA','#EE6677','#228833','#CCBB44','#66CCEE','#AA3377','#777777'];POL={'RoundRobin':'轮询','Random':'随机','Variance':'方差与时效','CooperativeV2':'原协同策略','Information':'条件信息价值','Full':'完整反馈'}
MODES=['速度','距离','倾角','速度+距离','速度+倾角','距离+倾角','三模态','五模态']
DOM={'nominal':'同分布','noise':'噪声增强','missing':'高缺失','configuration':'节点失效','cross_region':'激励区域分布变化'}
def save(fig,name,title,sources,note='',data=None):
 plotted=[]
 for ax in fig.axes:
  plotted.append(dict(title=ax.get_title(loc='left'),xlabel=ax.get_xlabel(),ylabel=ax.get_ylabel(),lines=[dict(label=line.get_label(),x=np.asarray(line.get_xdata()).tolist(),y=np.asarray(line.get_ydata()).tolist()) for line in ax.lines],images=[np.asarray(im.get_array()).tolist() for im in ax.images],bars=[dict(x=p.get_x(),y=p.get_y(),width=p.get_width(),height=p.get_height()) for p in ax.patches if hasattr(p,'get_height')]))
 write(F/f'{name}_plot_data.json',dict(sources=sources,axes=plotted))
 for ext in ['svg','pdf','png']:fig.savefig(F/f'{name}.{ext}',bbox_inches='tight',facecolor='white')
 plt.close(fig);INDEX.append(dict(file=name,title=title,sources=sources,note=note))
 if data is not None:write(F/f'{name}_data.json',data)
 print('FIGURE',name,flush=True)
def panel(ax,text):ax.set_title(text,loc='left',pad=9)
def box(ax,x,y,w,h,text,color=COL[0]):
 ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle='round,pad=0.015',facecolor='white',edgecolor=color,linewidth=1.2));ax.text(x+w/2,y+h/2,text,ha='center',va='center',fontsize=9,color='#222222')
def arrow(ax,start,end,label='',color='#555555',curve=0):
 ax.add_patch(FancyArrowPatch(start,end,arrowstyle='-|>',mutation_scale=11,color=color,linewidth=1.1,connectionstyle=f'arc3,rad={curve}'))
 if label:ax.text((start[0]+end[0])/2,(start[1]+end[1])/2+.025,label,ha='center',fontsize=8,color=color)
def scheme():
 fig,ax=plt.subplots(figsize=(7.2,3.7));ax.set(xlim=(0,1),ylim=(0,1));ax.axis('off')
 box(ax,.02,.65,.22,.22,'多源潜在到达流\n速度、距离、倾角\n温度、湿度')
 box(ax,.38,.65,.24,.22,'主动感知\n先验不确定性与任务价值\n固定节点预算')
 box(ax,.75,.65,.23,.22,'选中观测揭示\n时间戳与质量评估\n异常标记、可靠性降权')
 box(ax,.75,.18,.23,.25,'局部与全局互补融合\n验证集固定读出权重\n量化解码与残差精简')
 box(ax,.38,.18,.24,.25,'局部粒—区域粒—多尺度粒\n增量预测更新与模式出生\n有界线性粒发布')
 box(ax,.02,.18,.23,.25,'演化证据\n跨区域条件预测关联\n置换负对照与验证筛选')
 arrow(ax,(.24,.76),(.38,.76));arrow(ax,(.62,.76),(.75,.76));arrow(ax,(.86,.65),(.86,.43));arrow(ax,(.75,.30),(.62,.30));arrow(ax,(.38,.30),(.25,.30))
 arrow(ax,(.49,.43),(.49,.65),'预测变化反馈',COL[2]);ax.text(.5,.03,'实线：已实现的离线因果回放数据流；区域关联规则由验证集筛选，未写入硬件控制。',ha='center',fontsize=8)
 save(fig,'01_framework','图1 多源协同感知与知识演化的统一框架',['replay.py','knowledge_study.py'],'理论示意；不代表真实硬件闭环')
 fig,axs=plt.subplots(1,2,figsize=(7.2,3.3))
 for ax in axs:ax.axis('off');ax.set(xlim=(0,1),ylim=(0,1))
 ax=axs[0];panel(ax,'（a）主动决策的因果顺序')
 for y,text in [(.77,'上一时刻状态、协方差、时效'),(.54,'任务方差缩减＋变化反馈＋探索'),(.31,'条件贪心分配 K 个节点'),(.08,'揭示当前选中观测，更新下一步状态')]:box(ax,.08,y,.84,.13,text)
 for y in [.77,.54,.31]:arrow(ax,(.50,y),(.50,y-.10))
 ax=axs[1];panel(ax,'（b）质量约束与可恢复精简')
 for y,text in [(.77,'时间戳检查＋跨通道条件残差'),(.54,'可靠性加权全局状态／局部保真专家'),(.31,'8 维状态量化＋29 通道观测残差'),(.08,'独立字节解码，核查误差与模型开销')]:box(ax,.08,y,.84,.13,text,COL[2])
 for y in [.77,.54,.31]:arrow(ax,(.50,y),(.50,y-.10))
 save(fig,'02_active_quality','图2 主动决策与质量约束精简机制',['replay.py','decode_codec.py'],'理论示意；节点成本为归一化假设')
 fig,ax=plt.subplots(figsize=(7.2,3.3));ax.axis('off');ax.set(xlim=(0,1),ylim=(0,1))
 for x,t in [(.02,'节点局部粒\n均值、变化、质量\n有界线性描述'),(.37,'区域协同粒\n质量加权空间聚合\n当前／1／5／30 分钟'),(.72,'演化知识候选\n未来 10 分钟预测\n新模式与条件关联')]:box(ax,x,.48,.26,.32,t)
 arrow(ax,(.28,.64),(.37,.64));arrow(ax,(.63,.64),(.72,.64));box(ax,.15,.07,.70,.23,'训练集形成表征 → 验证集筛选关联 → 测试集核查预测价值\n类别标签仅用于评价；粒内方差与后验不确定性分别定义',COL[5]);arrow(ax,(.85,.48),(.75,.30));arrow(ax,(.5,.30),(.5,.48))
 save(fig,'03_granulation_scheme','图3 协同粒化与知识形成的层次关系',['knowledge_study.py','fit.py'],'理论示意；自涌现指增量表征与数据筛选关联，非预设损伤类别')

def datasets():
 a=load_scene(MANIFEST['scenes'][36]);fig,axs=plt.subplots(2,2,figsize=(7.2,5.1));t=np.arange(5760)/1440
 for r in range(3):axs[0,0].plot(t,a['region_state'][:,r],label=f'区域{r+1}',color=COL[r],linestyle=['-','--','-.'][r])
 axs[0,0].set(xlabel='时间／天',ylabel='区域响应代理量');axs[0,0].legend();panel(axs[0,0],'（a）四天局部响应与恢复')
 values=[]
 for split in ['train','validation','confirmatory_test']:
  values.append(np.concatenate([load_scene(row)['latent'][::10,:,0].ravel() for row in scenes(split)]))
 v=axs[0,1].violinplot(values,showmedians=True,showextrema=False)
 for b,c in zip(v['bodies'],COL):b.set_facecolor(c);b.set_alpha(.5)
 axs[0,1].set(xticks=[1,2,3],xticklabels=['训练20轨迹','验证6轨迹','测试10轨迹'],ylabel='振动速度／（毫米/秒）');panel(axs[0,1],'（b）按独立轨迹划分的信号分布')
 im=axs[1,0].imshow(CAP[np.array(FIXED)-1].T,cmap=ListedColormap(['#F2F2F2',COL[0]]),aspect='auto',vmin=0,vmax=1)
 axs[1,0].set(yticks=range(5),yticklabels=['速度','距离','倾角','温度','湿度'],xticks=range(12),xticklabels=[str(x) for x in FIXED],xlabel='固定节点编号');panel(axs[1,0],'（c）物理模态的传感能力矩阵')
 counts=[sum(r['domain']==d for r in scenes('confirmatory_test')) for d in DOM];axs[1,1].barh(list(DOM.values()),counts,color=COL[:5]);axs[1,1].set(xlabel='独立测试轨迹数',xticks=[0,1,2,3]);panel(axs[1,1],'（d）最终留出场景组成')
 save(fig,'04_dataset','图4 扩充数据的信号、模态与场景分布',['data/manifest.json','data/confirmatory/scene_36.npz','data/schema.json'],'新增观测全部为物理约束代理模拟；46条轨迹各96小时')
 fig,axs=plt.subplots(1,2,figsize=(7.2,3.1));line=np.array(SCHEMA['path_polyline']);axs[0].plot(line[:,0],line[:,1],color='#aaaaaa',linewidth=15,zorder=1,solid_capstyle='round')
 for n in SCHEMA['nodes']:
  c=COL[n['region']];axs[0].scatter(n['x'],n['y'],color=c,marker='o' if n['id'] in FIXED else '^',s=24,zorder=3);axs[0].annotate(str(n['id']),(n['x'],n['y']),xytext=(3,4),textcoords='offset points',fontsize=7)
 axs[0].set(xlabel='模拟横坐标／米',ylabel='模拟纵坐标／米',aspect='equal');panel(axs[0],'（a）沿隧道路径划分模拟区域')
 order=np.argsort([SCHEMA['nodes'][n-1]['path_coordinate_m'] for n in FIXED]);c=np.corrcoef(a['latent'][:,np.array(FIXED)-1,1].T)[np.ix_(order,order)];im=axs[1].imshow(c,cmap='RdBu_r',vmin=-1,vmax=1);axs[1].set(xticks=range(12),yticks=range(12),xticklabels=np.array(FIXED)[order],yticklabels=np.array(FIXED)[order],xlabel='按路径排序的节点',ylabel='按路径排序的节点');fig.colorbar(im,ax=axs[1],label='距离响应的相关系数',shrink=.75);panel(axs[1],'（b）响应相关性与空间次序')
 save(fig,'05_topology','图5 模拟隧道拓扑与响应空间关联',['data/schema.json','data/confirmatory/scene_36.npz'],'圆点为固定节点，三角形为隐藏参考；均非现场测绘坐标')

def avg(rows,metric):
 by={}
 for r in rows:by.setdefault(r['scene_id'],[]).append(r[metric])
 return np.array([np.mean(by[x]) for x in sorted(by)])
def active():
 v1=read(RESULTS/'replay_results.json')['results'];v2=read(RESULTS/'confirmatory_results.json')['results'];fig,axs=plt.subplots(1,2,figsize=(7.2,3.1))
 for version,rows,ax in [('原始低秩读出开发测试',v1,axs[0]),('互补读出最终留出',v2,axs[1])]:
  for j,pol in enumerate(['RoundRobin','Random','Full']):
   means=[];errs=[]
   for k in [3,6,9]:
    x=avg([r for r in rows if r['k']==k and r['policy']==pol and r['ablation']=='none'],'normalized_mae');means.append(x.mean());errs.append(x.std(ddof=1)/np.sqrt(len(x))*1.96)
   ax.errorbar([.25,.5,.75],means,yerr=errs,label=POL[pol],color=COL[j],marker=['o','s','^'][j],linestyle=['-','--','-.'][j],capsize=2)
  ax.set(xlabel='节点激活预算比例',ylabel='归一化平均绝对误差',xticks=[.25,.5,.75]);ax.legend();panel(ax,('（a）' if ax is axs[0] else '（b）')+version)
 save(fig,'06_active_budget','图6 等节点预算下的主动感知比较',['results/replay_results.json','results/confirmatory_results.json'],'误差棒为轨迹均值的近似95%区间；3与9节点仅种子11，6节点含3种子；互补读出为冻结后的最终留出')
 with np.load(RESULTS/'confirmatory_trace_36_11_6_Full_none.npz') as a:d={k:a[k] for k in a.files}
 fig,axs=plt.subplots(2,1,figsize=(7.2,4.4),height_ratios=[1,1.1]);lo,hi=1600,2200;order=np.argsort([SCHEMA['nodes'][n-1]['path_coordinate_m'] for n in FIXED]);sel=d['selected'][lo:hi,order].T
 axs[0].imshow(sel,aspect='auto',extent=[(lo+24)/60,(hi+24)/60,11.5,-.5],cmap=ListedColormap(['#f3f3f3',COL[0]]),interpolation='nearest');axs[0].set(yticks=range(12),yticklabels=np.array(FIXED)[order],ylabel='节点编号');panel(axs[0],'（a）决策仅使用已揭示的历史信息')
 t=np.arange(lo+24,hi+24)/60;ref=d['reference'][lo:hi,::3].max(1);est=d['prediction'][lo:hi,::3].max(1);axs[1].plot(t,ref,color='#222222',label='模拟参考最大速度');axs[1].plot(t,est,color=COL[1],linestyle='--',label='融合估计最大速度');axs[1].set(xlabel='回放时间／小时',ylabel='速度／（毫米/秒）');axs[1].legend();panel(axs[1],'（b）同一时段的结构响应')
 save(fig,'07_sampling_timeline','图7 主动节点选择与结构响应的同步变化',['results/confirmatory_trace_36_11_6_Full_none.npz'],'轨迹36，种子11；示例窗口固定为第1624—2224分钟，未按收益挑选')

def fusion_quality():
 old=read(finalfile('fusion_results.json'))['results'];new=read(finalfile('refined_fusion_results.json'))['results'];fig,axs=plt.subplots(1,2,figsize=(7.2,3.4))
 for method,rows,c,style in [('简单拼接岭回归',old,COL[0],'-o'),('质量约束条件融合',old,COL[1],'--s'),('互补融合',new,COL[2],'-.^')]:
  x=[avg([r for r in rows if r['method']==method and r['modalities']==mod],'normalized_mae').mean() for mod in MODES];axs[0].plot(range(8),x,style,color=c,label=method)
 axs[0].set(xticks=range(8),xticklabels=[x.replace('+','\n＋\n') for x in MODES],ylabel='归一化平均绝对误差');axs[0].tick_params(axis='x',labelsize=7);axs[0].legend();panel(axs[0],'（a）共同36维物理目标的模态组合')
 for method,c in [('互补融合',COL[2]),('节点局部估计',COL[6])]:
  x=[avg([r for r in new if r['method']==method and r['modalities']==mod],'normalized_mae').mean() for mod in MODES];axs[1].plot(range(8),x,marker='o',color=c,label=method)
 axs[1].set(xticks=range(8),xticklabels=['速','距','角','速距','速角','距角','三源','五源'],ylabel='归一化平均绝对误差');axs[1].legend();panel(axs[1],'（b）局部保真与跨源推断的互补')
 save(fig,'08_multimodal','图8 不同模态组合的融合效果',['results/confirmatory_fusion_results.json','results/confirmatory_refined_fusion_results.json'],'每个组合使用相同观测与目标；组合间通道成本不同；互补权重由验证集拟合')
 q=read(finalfile('common_quality_results.json'))['results'];dense=read(finalfile('quality_results.json'))['results'];fig,axs=plt.subplots(1,3,figsize=(7.2,3.1));methods=['PCA','IsolationForest','Hampel','Consistency','CATCH任务适配'];names=['PCA','孤立森林','Hampel','条件一致性','CATCH']
 for ax,metric,label in [(axs[0],'f1','点级F1'),(axs[1],'average_precision','精确率—召回率曲线下面积')]:
  vals=[avg([r for r in q if r['method']==m],metric) for m in methods];ax.barh(names,[v.mean() for v in vals],xerr=[v.std(ddof=1)/np.sqrt(10)*1.96 for v in vals],color=[COL[6],COL[3],COL[0],COL[2],COL[1]],capsize=2);ax.set(xlabel=label)
 panel(axs[0],'（a）相同评价端点的异常识别');panel(axs[1],'（b）阈值无关比较')
 types=['spike','stuck','drift','shift','clock'];names2=['尖峰','卡死','漂移','错时','时钟'];x=np.arange(5)
 for j,(method,c) in enumerate([('Hampel',COL[0]),('条件一致性',COL[2])]):
  rr=[r for r in dense if r['method']==method];y=[np.mean([r[t+'_recall'] for r in rr if r[t+'_recall'] is not None]) for t in types];axs[2].plot(x,y,marker=['o','^'][j],linestyle=['-','--'][j],color=c,label=method)
 axs[2].set(xticks=x,xticklabels=names2,ylabel='故障观测召回率',ylim=(0,1.05));axs[2].legend();panel(axs[2],'（c）全分钟流的故障类型差异')
 save(fig,'09_faults','图9 异常观测识别的总体表现与类型差异',['results/confirmatory_common_quality_results.json','results/confirmatory_quality_results.json'],'左两图端点完全一致；右图为全分钟评价，独立标明协议；不使用点调整')

def compression():
 rows=read(RESULTS/'codec_results.json')['results'];deltas=sorted(set(r['delta'] for r in rows));fig,axs=plt.subplots(1,2,figsize=(7.2,3.0))
 for metric,label,c in [('complete_ratio','完整观测编码，含解码表',COL[0]),('payload_complete_ratio','完整观测编码，仅载荷',COL[1])]:
  vals=[np.array([r[metric] for r in rows if r['delta']==d]) for d in deltas];axs[0].errorbar(deltas,[x.mean() for x in vals],yerr=[x.std(ddof=1) for x in vals],marker='o',label=label,color=c,capsize=2)
 axs[0].set(xscale='log',xlabel='潜在状态量化步长',ylabel='字节压缩比');axs[0].legend();panel(axs[0],'（a）相同zlib设置下的完整字节成本')
 for label,key,c in [('原始29通道视图','raw_zlib_bytes',COL[6]),('完整观测编码','complete_codec_bytes',COL[0]),('状态流，须另计物理解码表','state_codec_bytes',COL[2])]:
  y=[np.mean([r[key]+(r['decoder_bytes'] if key=='complete_codec_bytes' else r['state_response_decoder_bytes'] if key=='state_codec_bytes' else 0) for r in rows if r['delta']==d])/1024 for d in deltas];axs[1].plot(deltas,y,marker='s',linestyle='--',color=c,label=label)
 axs[1].set(xscale='log',xlabel='潜在状态量化步长',ylabel='每条测试轨迹传输量／千字节');axs[1].legend();panel(axs[1],'（b）完整观测与状态摘要分别统计')
 save(fig,'10_codec','图10 具有明确误差界的融合精简成本',['results/codec_results.json','results/codec_example.npz'],'保留接收时间、有效位和29通道；源年龄等元数据不在两侧比较视图中；72.4%维数减少不等于字节压缩比')

def knowledge():
 k=read(RESULTS/'confirmatory_knowledge_results.json');fig,axs=plt.subplots(1,2,figsize=(7.2,3.2));modes=['single_node','single_scale','no_graph','multiscale'];names=['代表节点多尺度','区域单尺度','区域独立多尺度','区域协同多尺度']
 vals=[avg([r for r in k['forecast'] if r['method']==m],'rmse') for m in modes];axs[0].barh(names,[x.mean() for x in vals],xerr=[x.std(ddof=1)/np.sqrt(10)*1.96 for x in vals],color=COL[:4],capsize=2);axs[0].set(xlabel='未来10分钟区域响应归一化均方根误差');panel(axs[0],'（a）信息粒协同与时间尺度')
 rows=k['granularity'];ks=[6,12,24]
 for met,label,c in [('coverage','测试粒覆盖度',COL[0]),('seed_pair_ari','跨种子粒划分稳定性',COL[2])]:axs[1].plot(ks,[np.mean([r[met] for r in rows if r['k']==n]) for n in ks],marker='o',color=c,label=label)
 axs[1].set(xlabel='训练原型数量',ylabel='覆盖度／调整兰德指数',xticks=ks);axs[1].legend();panel(axs[1],'（b）粒度敏感性与稳定性')
 save(fig,'11_grain_forecast','图11 协同粒化的预测价值与粒度敏感性',['results/confirmatory_knowledge_results.json'],'状态标签只用于独立NMI评价；单节点行使用每区域一个固定拓扑代表节点')
 fig,axs=plt.subplots(1,2,figsize=(7.2,3.4));ax=axs[0];ax.set(xlim=(0,1),ylim=(0,1));ax.axis('off');pos=[(.2,.75),(.8,.75),(.5,.18)]
 for i,p in enumerate(pos):ax.scatter(*p,s=1000,color=COL[i],alpha=.25);ax.text(*p,f'区域{i+1}',ha='center',va='center')
 edges={}
 for r in k['relations']:
  if r['accepted']:edges.setdefault((r['source_region'],r['target_region']),[]).append(r['lag_minutes'])
 for (s,t),lags in edges.items():
  p=np.array(pos[s]);q=np.array(pos[t]);u=(q-p)/np.linalg.norm(q-p);arrow(ax,p+u*.09,q-u*.09,'',COL[s],curve=.16)
  labelpos=(p+q)/2-.12*np.array([-u[1],u[0]]);ax.text(*labelpos,','.join(map(str,lags))+'分',ha='center',color=COL[s],fontsize=8)
 panel(ax,'（a）验证集筛选的条件预测关联')
 accepted=[r for r in k['relations'] if r['accepted']];x=np.arange(len(accepted));vg=[r['validation_gain'] for r in accepted];tg=[np.mean([v['gain'] for v in r['test']]) for r in accepted]
 axs[1].bar(x-.17,vg,width=.34,color=COL[0],label='验证集，重构响应');axs[1].bar(x+.17,tg,width=.34,color=COL[1],label='测试集，模拟参考');axs[1].axhline(0,color='black',linewidth=.7);axs[1].set(xticks=x,xticklabels=[f"{r['source_region']+1}→{r['target_region']+1}\n{r['lag_minutes']}分" for r in accepted],ylabel='条件预测均方误差降低量');axs[1].legend();panel(axs[1],'（b）跨集合的关联预测价值')
 save(fig,'12_relations','图12 数据形成的区域关联及其预测价值',['results/confirmatory_knowledge_results.json'],'18个候选，399次区域内循环移位负对照，验证集BH校正；反向关联可能来自共同激励，不能解释为因果传播')
 fig,axs=plt.subplots(2,1,figsize=(7.2,4.1));path=RESULTS/'confirmatory_trace_36_11_6_Full_none.npz'
 with np.load(path) as a:p=a['prediction'];tokens=a['tokens']
 lo,hi=1600,1900;node=0;t=np.arange(lo+24,hi+24)/60;axs[0].plot(t,p[lo:hi,3*node+1],color=COL[0],label=f'节点{FIXED[node]}估计距离')
 grains=[json.loads(line) for line in (RESULTS/'hierarchical_grains.jsonl').read_text(encoding='utf-8').splitlines()]
 for g in grains:
  if g['level']=='local' and g['object_id']==FIXED[node] and g['start_minute']>=lo+24 and g['end_minute']<=hi+24:
   tt=np.arange(g['start_minute'],g['end_minute']);yy=(tt-g['start_minute'])*g['slope'][1]+g['intercept'][1];axs[0].plot(tt/60,yy,color=COL[1],linestyle='--');axs[0].axvline(g['start_minute']/60,color='#dddddd',linewidth=.5)
 axs[0].set(ylabel='距离／毫米');axs[0].legend();panel(axs[0],'（a）误差有界的因果局部粒发布')
 axs[1].step(np.arange(len(tokens))/1440,tokens,where='post',color=COL[2]);axs[1].set(xlabel='回放时间／天',ylabel='已形成的模式编号');panel(axs[1],'（b）数据驱动的模式分配与增量出生')
 save(fig,'13_grain_evolution','图13 局部粒边界与模式增量演化',['results/hierarchical_grains.jsonl',path.name],'粒内方差是经验变异；模式编号无健康等级含义，新增模式不自动代表损伤')

def ablation_robustness():
 stats=read(RESULTS/'statistics.json')['tables'];fig,axs=plt.subplots(1,2,figsize=(7.2,3.4))
 cases=[('none','完整'),('no_quality','无质量约束'),('no_fusion','仅节点局部'),('no_codec','无状态量化'),('single_scale','单时间尺度'),('no_graph','无跨区域预测'),('frozen_knowledge','冻结更新与反馈')]
 for ax,version in zip(axs,['v1','holdout']):
  use=[(ab,name) for ab,name in cases if '6|Full|'+ab in stats[version]];vals=[stats[version]['6|Full|'+ab]['normalized_mae'] for ab,name in use]
  for i,(d,(_,name)) in enumerate(zip(vals,use)):
   ax.errorbar(d['mean'],i,xerr=[[max(0,d['mean']-d['ci95'][0])],[max(0,d['ci95'][1]-d['mean'])]],fmt='o',color=COL[0] if i else COL[2],capsize=2)
  ax.set(yticks=range(len(use)),yticklabels=[name for ab,name in use],xlabel='归一化平均绝对误差');ax.invert_yaxis();panel(ax,('（a）原始协议开发测试' if version=='v1' else '（b）互补读出最终留出'))
 save(fig,'14_ablation','图14 模块消融与保留的负面结果',['results/statistics.json'],'区间在独立轨迹层面计算；冻结消融同时停止增量更新与预测反馈，不能拆分为纯知识更新效应')
 rows=read(RESULTS/'robustness_results.json')['results'];fig=plt.figure(figsize=(7.2,5.1));grid=fig.add_gridspec(2,3);axs=[fig.add_subplot(grid[0,i]) for i in range(3)]
 for ax,mult in zip(axs,[1.,2.,4.]):
  for method,c in [('global',COL[1]),('local',COL[6]),('hybrid',COL[2])]:
   xs=[0.,.15,.35,.55];ys=[]
   for drop in xs:ys.append(avg([r for r in rows if r['method']==method and r['extra_missing']==drop and r['noise_multiplier']==mult],'normalized_mae').mean())
   ax.plot(xs,ys,marker='o',linestyle={'global':'--','local':':','hybrid':'-'}[method],color=c,label={'global':'全局低秩','local':'节点局部','hybrid':'互补融合'}[method])
  ax.set(xlabel='额外观测缺失比例',ylabel='归一化平均绝对误差',xticks=[0,.35,.55]);panel(ax,f'参考噪声系数 {int(mult)}');ax.legend()
 ax=fig.add_subplot(grid[1,:]);rr=read(RESULTS/'confirmatory_results.json')['results'];domains=list(DOM)
 for pol,ab,label,color,style in [('RoundRobin','none','轮询互补融合',COL[0],'-o'),('Full','none','主动互补融合',COL[2],'--^'),('Full','no_fusion','主动节点局部',COL[6],':s')]:
  vals=[avg([r for r in rr if r['k']==6 and r['policy']==pol and r['ablation']==ab and r['domain']==domain],'normalized_mae').mean() for domain in domains];ax.plot(range(5),vals,style,color=color,label=label)
 labels=[DOM[d]+'\n'+str(sum(r['domain']==d for r in scenes('confirmatory_test')))+'条轨迹' for d in domains];ax.set(xticks=range(5),xticklabels=labels,ylabel='归一化平均绝对误差');ax.margins(y=.30);ax.legend(ncols=3,loc='upper center');panel(ax,'（d）最终留出集的工况分层比较')
 save(fig,'15_robustness','图15 受控扰动与最终留出工况的鲁棒性',['results/robustness_results.json','results/confirmatory_results.json'],'上排为10开发轨迹×2扰动种子，噪声按参考方差增量注入；下排为冻结后的10条独立留出，分层样本数分别标明')

def advanced_efficiency():
 r=read(RESULTS/'advanced_confirmatory/results.json')['forecast'];fig,axs=plt.subplots(1,2,figsize=(7.2,3.1));methods=['持续值','局部趋势','子空间一步预测','差分岭回归','TimeFilter任务适配']
 vals=[avg([x for x in r if x['method']==m],'nmae') for m in methods];axs[0].barh([m.replace('任务适配','\n任务适配') for m in methods],[x.mean() for x in vals],xerr=[x.std(ddof=1)/np.sqrt(10)*1.96 for x in vals],color=COL[:5],capsize=2);axs[0].set(xlabel='29通道下一分钟观测归一化绝对误差');panel(axs[0],'（a）TimeFilter与可靠预测基线')
 rows=read(RESULTS/'confirmatory_results.json')['results']
 for j,pol in enumerate(['RoundRobin','Random','Full']):
  xx=[3,6,9];yy=[np.mean([x['ms_per_step'] for x in rows if x['k']==k and x['policy']==pol and x['ablation']=='none']) for k in xx];axs[1].plot(xx,yy,color=COL[j],marker='o',linestyle=['-','--','-.'][j],label=POL[pol])
 axs[1].set(xlabel='每分钟激活节点数',ylabel='桌面CPU平均耗时／毫秒',xticks=[3,6,9]);axs[1].legend();panel(axs[1],'（b）实际回放计算代价')
 save(fig,'16_advanced_cost','图16 新近方法补充比较与计算代价',['results/advanced_confirmatory/results.json','results/confirmatory_results.json','runtime/environment.json'],'预测输入是故障前的历史潜在到达流，与主动估计任务分开；并发桌面回放计时不等于MCU功耗或实时认证')

def main():
 scheme();datasets();active();fusion_quality();compression();knowledge();ablation_robustness();advanced_efficiency();write(F/'figure_index.json',INDEX)

if __name__=='__main__':
 sys.stdout.reconfigure(encoding='utf-8')
 with threadpool_limits(1):main()
