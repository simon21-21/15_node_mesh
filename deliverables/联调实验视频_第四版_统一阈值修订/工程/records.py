from base import *
sys.path.insert(0,str(REPO))
from tools.visual_inspection import VisualSamplingPolicy
policy=VisualSamplingPolicy()
config=read(DATA/'节点与风险.json')
nodes=config['左侧']+config['右侧']
limit=config['阈值']
def threshold(i):return limit
curves={int(k):v for k,v in read(DATA/'三组实测曲线.json').items()}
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
import re
car_result=read(DATA/'result.json')
car_fit=read(DATA/'车端底图配准.json')
log=(DATA/'inspection.log').read_text('utf8').splitlines()
def event_time(marker):
 return float(next(line for line in log if marker in line).split()[1])
launched=event_time('前往第 1/2 点')
arrived=event_time('第 1 点触发')-launched
leaving=event_time('前往第 2/2 点')-launched
returned=event_time('第 2 点到达成功')-launched
def loadground(path):
 data=np.genfromtxt(path,delimiter=',',names=True,encoding='utf-8-sig')
 t=data['patrol_elapsed_approx_s'];x=data['x_map_approx_m'];y=data['y_map_approx_m']
 assert len(t)>1 and (np.diff(t)>0).all() and np.isfinite([t,x,y]).all()
 theta=math.radians(car_fit['旋转度']);dx,dy=car_fit['平移米']
 c=math.cos(theta);s=math.sin(theta)
 xx=c*x-s*y+dx;yy=s*x+c*y+dy
 # 归档未给航向，以一段轨迹的切向标志前进与返程方向。
 def diff(a):return np.interp(t+1.3,t,a)-np.interp(t-1.3,t,a)
 yaw=np.arctan2(diff(yy),diff(xx))
 yaw[t<74]=theta;yaw[(t>133)&(t<143)]=car_result['waypoint'][2]+theta
 yaw[t>returned]=math.pi+theta
 return np.column_stack((t,xx,yy,np.unwrap(yaw)))
ground=loadground(Path(os.getenv('GROUND_CSV',str(DATA/'trajectory.csv'))))
# 所有位姿用于插值。折线在亚像素尺度抽稀，停靠和返程端点不合并。
def vertices():
 keep=[0]
 for k in range(1,len(ground)):
  if np.linalg.norm(ground[k,1:3]-ground[keep[-1],1:3])>=.035:keep.append(k)
 return ground[np.unique(keep+[len(ground)-1,*np.searchsorted(ground[:,0],[arrived,leaving,returned])])]
carline=vertices()
def ground_time(t):
 return np.interp(t,[39,43,44,50,57,64,67,71,76,77,84,91,97,100,104],[0,70,74,88,103,126,arrived,arrived+.7,leaving,143,152,165,185,returned,ground[-1,0]])
def valid_pixels():
 raw=np.array(Image.open(BASE/'车端图像'/'image.jpg').convert('RGB'))
 seg=np.array(Image.open(BASE/'车端图像'/'overlay_postprocess.png').convert('RGB'))
 mask=np.array(Image.open(BASE/'车端图像'/'mask.png'))
 valid=np.any(raw!=seg,axis=2)
 assert np.all(mask[valid]==1) and (mask==1).sum()==car_result['class_pixels']['Crack']
 assert valid.sum()==valid[318:524,732:905].sum()>0
 return int(valid.sum())
kept=valid_pixels()
def track(t,kind):
 if kind=='空':
  a=air;u=np.interp(t,[39,44,50,56.5,64,77,80,84,91,97,100,104],[0,13.64,31.14,52.42,53.25,60,71.50,85,85.78,110,121,air[-1,0]])
 else:
  u=ground_time(t)
  p=[np.interp(u,ground[:,0],ground[:,j]) for j in range(1,4)]
  return [*carline[carline[:,0]<u,1:3],p[:2]],p
 p=[np.interp(u,a[:,0],a[:,i]) for i in range(1,4)]
 return [*a[a[:,0]<u,1:3],p[:2]],p
summary=read(MISSION/'mission_summary.json')
captures={r['result']['capture']['nodeId']:r['result']['capture'] for r in summary['results']}
def metrics(i):
 s=info[str(i)]
 if s['来源']=='任务记录':
  c=captures[s['原任务节点']];assert c['id']==s['图像编号']
  return c['crack_ratio'],c['peeling_ratio'],c['confidence']
 return kept/math.prod(car_result['image_shape']),0.0,s['缺省置信参数']
from tools.visual_inspection import poll_bounds_ms, POLL_LIMITS_MS
from functools import lru_cache
def firmware_defaults():
 # 核验固件与视觉策略中的通道顺序和取值范围。仅离线读取。
 h=(REPO/'include/AppConfig.h').read_text('utf8')
 v=(REPO/'include/LearnedSampling.h').read_text('utf8')
 base=float(re.search(r'demand_\s*=\s*(0\.\d+)f;',v)[1])
 assert base==.5
 fixed=int(re.search(r'TEMP_HUM_READ_INTERVAL_MS\s*=\s*(\d+)',h)[1])
 def limits(what):
  m=re.search('ACQUISITION_POLL_'+what+r'_MS\[5\]\s*=\s*\{([^}]+)',h)[1]
  return [int(x) for x in m.split(',')[:3]]
 bounds=dict(zip(['vibration','distance','inclination'],zip(limits('MIN'),limits('MAX'))))
 assert bounds==POLL_LIMITS_MS and fixed==1000
 return round(100*base),fixed
start_pct,fixed_ms=firmware_defaults()
@lru_cache(None)
def feedback_data(i):
 r=nodes[i-1][4];c,p,k=metrics(i)
 # 映射采用画面中各点对应的传感器组合。源数据编号和任务编号独立保存。
 group=next(g['组合'] for g in config['节点配置'] if i in g['编号'])
 with (REPO/'NODE_MAP.csv').open(encoding='utf-8-sig') as fp:
  ids=[int(row['node_id']) for row in csv.DictReader(fp) if row['sensor_group']==group]
 src_id=curves[i]['源节点']
 model_id=src_id if src_id in ids else ids[0]
 inputs=dict(node_id=model_id,defect_detected=max(c,p)>=policy.min_defect_ratio,
             crack_ratio=c,peeling_ratio=p,confidence=k,prior_risk=r,
             confidence_source='reported' if i==4 else 'area_proxy')
 post=policy.evaluate(**inputs)
 assert post['mode']=='boost' and 0<post['hold_seconds']<=120
 channels=list(post['poll_bounds_ms'])
 before=poll_bounds_ms(start_pct,channels)
 demand=max(start_pct,post['demand_percent'])
 after=poll_bounds_ms(demand,channels)
 assert post['poll_bounds_ms']==after
 for name in channels:
  lo,hi=POLL_LIMITS_MS[name]
  for pct,ms in [(start_pct,before[name]),(demand,after[name])]:
   q=np.float32(1)-np.float32(pct)/np.float32(100)
   assert int(np.float32(lo)+np.float32(hi-lo)*q*q)==ms
 if 'temp_humidity' in group:before['温湿度']=after['温湿度']=fixed_ms
 if 'leak' in group:before['水浸']=after['水浸']=fixed_ms
 def hz(values):return {key:round(1000/ms,3) for key,ms in values.items()}
 return dict(展示点位=i,原始采集编号=src_id,模拟硬件编号=model_id,传感器组合=group,
             初始需求百分比=start_pct,策略输入=inputs,策略输出=post,
             核验前毫秒=before,核验后毫秒=after,核验前赫兹=hz(before),核验后赫兹=hz(after))
def scores(i):
 sim=feedback_data(i)
 return [sim[key]['vibration'] for key in ('核验前毫秒','核验后毫秒')]
order=[7,4,9]
def coordinates(i):
 s=info[str(i)]
 if s['来源']=='任务记录':
  p=captures[s['原任务节点']]['position']
  return [p[key] for key in ('x','y','z')]
 return car_result['waypoint'][:2]
def validate():
 with (REPO/'NODE_MAP.csv').open(encoding='utf-8-sig') as fp:
  groups={row['sensor_group'] for row in csv.DictReader(fp) if '+' in row['sensor_group']}
 cfg=config['节点配置']
 assert len(cfg)==5 and {item['组合'] for item in cfg}==groups
 assert all(len(item['编号'])==2 for item in cfg)
 assert sorted(n for item in cfg for n in item['编号'])==[v[0] for v in nodes]==list(range(1,11))
 assert all(s['原任务节点']==captures[s['原任务节点']]['nodeId'] for s in (info['7'],info['9']))
 assert car_result['request_id']==info['4']['请求编号'] and car_result['status']=='succeeded'
 assert any(car_result['request_id'] in z and '第 1 点触发' in z for z in log)
 assert len(ground)==1936 and car_result['class_pixels']['Peeling']==0
 assert np.linalg.norm(ground[np.searchsorted(ground[:,0],arrived),1:3]-np.asarray(nodes[3][1:3]))<.9
 for i in order:metrics(i)
if __name__=='__main__':
 validate()
 dump(QA/'坐标与数据源.json',{i:{'位置':coordinates(i),'来源':info[str(i)]['来源']} for i in order})
 assert summary['state']=='COMPLETE' and summary['self_check']['ok'] and len(captures)==2
 assert len(nodes)==10 and len(config['左侧'])==5 and {i for i,x,y,r,s,d in nodes if s>=threshold(i)}==set(order)
 np.savetxt(QA/'车端轨迹_前端坐标.csv',ground[:,:3],delimiter=',',fmt='%.6f',header='近似时间秒,前端横坐标米,前端纵坐标米',comments='',encoding='utf-8-sig')
 dump(QA/'车端核对.json',{'轨迹点数':len(ground),'触发秒':arrived,'离站秒':leaving,'返回秒':returned,'图像请求':car_result['request_id'],'原始裂缝像素':car_result['class_pixels']['Crack'],'后处理保留像素':kept,'配准':car_fit})
 np.savetxt(QA/'重建航迹.csv',air,delimiter=',',fmt='%.5f',header='时间秒,横坐标米,纵坐标米,飞行高度米',comments='',encoding='utf-8-sig')
 dump(QA/'采样策略验算.json',{i:feedback_data(i) for i in order})
 print([scores(i) for i in order])
