from base import *
sys.path.insert(0,str(REPO))
from tools.visual_inspection import VisualSamplingPolicy
policy=VisualSamplingPolicy()
config=read(DATA/'节点与风险.json')
nodes=config['左侧']+config['右侧']
limit=config['阈值']
info=read(DATA/'视觉检测.json')
events=[json.loads(s) for s in (MISSION/'mission_events.jsonl').read_text('utf8').splitlines()]
origin=next(e['t'] for e in events if e['event']=='TAKEOFF_START')
fit=read(MISSION/'start_alignment_result.json')['best_fit']
def transform(x,y):
 a=fit['dyaw']
 return (fit['dx']+x*math.cos(a)-y*math.sin(a),fit['dy']+x*math.sin(a)+y*math.cos(a))
def flight():
 import re
 lines=(MISSION/'auto_calibrated_targets.yaml').read_text('utf8').split('corridor_waypoints:')[1].split('targets:')[0]
 wp=np.array([float(s) for s in re.findall(r'[-+]?\d+\.\d+',lines)]).reshape(-1,4)
 steps=[e for e in events if e['event']=='NEXT_STEP']
 path=[[0,*transform(0,0),0],[steps[0]['t']-origin,*transform(0,0),1.15]]
 for n,e in enumerate(steps):
  tag=e['detail'];end=steps[n+1]['t']-origin if n+1<len(steps) else next(q['t'] for q in events if q['event']=='BEGIN_AUTO_LAND')-origin
  if tag.startswith('inspect'):
   ev=next(q for q in events if q['event']=='TRIGGER_SEGMENT' and q['step']==e['step'])
   x,y,z,_=ev['detail']['pose']
   path.append([ev['t']-origin-2,*transform(x,y),z])
  else:
   idx=0 if tag=='home_hover' else int(tag.split('_')[-1])
   x,y,z,_=wp[idx]
  path.append([end,*transform(x,y),z])
 path.append([next(e['t'] for e in events if e['event']=='MISSION_COMPLETE')-origin,*transform(0,0),0])
 return np.array(path)
air=flight()
def loadground(path):
 g=np.loadtxt(path,delimiter=',',skiprows=1,encoding='utf-8-sig',ndmin=2)
 if len(g)<2 or g.shape[1]!=4 or not np.isfinite(g).all() or np.any(np.diff(g[:,0])<=0):raise ValueError('轨迹应为四列，时间须严格递增')
 g[:,0]=(g[:,0]-g[0,0])/(g[-1,0]-g[0,0])
 g[:,3]=np.unwrap(np.radians(g[:,3]))
 return g
ground=loadground(Path(os.getenv('GROUND_CSV',str(DATA/'无人车轨迹.csv'))))
def track(t,kind):
 if kind=='空':
  a=air;u=np.interp(t,[39,44,50,56.5,64,77,80,84,91,97,100,104],[0,13.64,31.14,52.42,53.25,60,71.50,85,85.78,110,121,air[-1,0]])
 else:
  a=ground;first,last=info['无人车停靠区间比例'];u=np.interp(t,[39,43,50,64,67,71,76,91,97,100,104],[0,first*.16,first*.53,first*.91,first,first*.4+last*.6,last,last+.17*(1-last),last+.68*(1-last),1,1])
 p=[np.interp(u,a[:,0],a[:,i]) for i in range(1,4)]
 return [*a[a[:,0]<u,1:3],p[:2]],p
summary=read(MISSION/'mission_summary.json')
captures={r['result']['capture']['nodeId']:r['result']['capture'] for r in summary['results']}
def metrics(i):
 s=info[str(i)]
 if s['来源']=='任务记录':
  c=captures[s['原任务节点']];assert c['id']==s['图像编号']
  return c['crack_ratio'],c['peeling_ratio'],c['confidence']
 return s['裂缝占比'],s['剥落占比'],s['置信参数']
def scores(i):
 r=next(v[4] for v in nodes if v[0]==i)
 c,p,k=metrics(i)
 post=policy.evaluate(defect_detected=max(c,p)>=.002,crack_ratio=c,peeling_ratio=p,confidence=k,prior_risk=r)
 return [round(policy.optimal_period_s(r)*1000),post['optimal_period_ms']]
order=[7,4,9]
def coordinates(i):
 s=info[str(i)]
 if s['来源']=='任务记录':
  p=captures[s['原任务节点']]['position']
  return [p[key] for key in ('x','y','z')]
 t=sum(info['无人车停靠区间比例'])/2
 return [float(np.interp(t,ground[:,0],ground[:,k])) for k in (1,2)]
def validate():
 with (REPO/'NODE_MAP.csv').open(encoding='utf-8-sig') as fp:
  groups={row['sensor_group'] for row in csv.DictReader(fp) if '+' in row['sensor_group']}
 cfg=config['节点配置']
 assert len(cfg)==5 and {item['组合'] for item in cfg}==groups
 assert all(len(item['编号'])==2 for item in cfg)
 assert sorted(n for item in cfg for n in item['编号'])==[v[0] for v in nodes]==list(range(1,11))
 assert all(s['原任务节点']==captures[s['原任务节点']]['nodeId'] for s in (info['7'],info['9']))
 for i in order:metrics(i)
if __name__=='__main__':
 validate()
 dump(QA/'坐标与数据源.json',{i:{'位置':coordinates(i),'来源':info[str(i)]['来源']} for i in order})
 assert summary['state']=='COMPLETE' and summary['self_check']['ok'] and len(captures)==2
 assert len(nodes)==10 and len(config['左侧'])==5 and {i for i,x,y,r,s,d in nodes if s>=limit}==set(order)
 print(air.round(2))
 np.savetxt(QA/'重建航迹.csv',air,delimiter=',',fmt='%.5f',header='时间秒,横坐标米,纵坐标米,飞行高度米',comments='',encoding='utf-8-sig')
 dump(QA/'采样策略验算.json',{i:scores(i) for i in order})
 print([scores(i) for i in order])
