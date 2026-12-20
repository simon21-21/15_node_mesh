"""独立内存仿真，回调只收集参数，无任何网关连接。"""
from records import *
from tools.visual_inspection import InspectionCoordinator
def verify():
 report={}
 for i in order:
  sim=feedback_data(i);args=sim['策略输入'];expected=sim['策略输出']
  commands=[]
  local=InspectionCoordinator(lambda *a:commands.append(a),lambda:True,clock=lambda:1,wall_clock=lambda:100,
                              risk_provider=lambda n:args['prior_risk'],adaptive_policy=True)
  node=args['node_id']
  pose=next(n for n in local.nodes if n['id']==node)
  seg={k:args[k] for k in ['defect_detected','crack_ratio','peeling_ratio','confidence','confidence_source']}
  seg.update(online=True,timestamp=99,frame=1)
  local.consume(dict(connected=True,target_node_id=node,hover_confirmed=True,
                pose=dict(valid=True,x=pose['x'],y=pose['y'],age_sec=.1),segmentation=seg),
                vehicle_id='UGV' if i==4 else 'UAV')
  assert len(commands)==1,local.message
  n,_,mask,pct,seconds,_=commands[0]
  assert (n,mask,pct,seconds)==(node,expected['sensor_mask'],expected['demand_percent'],expected['hold_seconds'])
  report[i]=dict(模拟硬件编号=n,传感器掩码=mask,调节需求百分比=pct,持续秒=seconds,一致=True)
 dump(QA/'离线反馈指令核对.json',report)
 print(report)
if __name__=='__main__':verify()
