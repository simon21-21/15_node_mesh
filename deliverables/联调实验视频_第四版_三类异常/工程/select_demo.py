from base import *
import re,typing,ast
# 只提取任务脚本中的纯选点函数。运行时不连接飞机或网关。
def examples():
 path=REPO/'uav_flight_stack/src/riskmap_uav_experiment/scripts/lidar_inspection_mission.py'
 method=next(x for x in ast.parse(path.read_text('utf-8-sig')).body if isinstance(x,ast.FunctionDef) and x.name=='resolve_targets')
 scope=vars(typing).copy();exec(compile(ast.Module(body=[method],type_ignores=[]),str(path),'exec'),scope)
 text=(MISSION/'auto_calibrated_targets.yaml').read_text('utf8')
 tm={}
 for item in re.split(r'(?m)^  \d+:\s*$',text.split('\ntargets:')[1].split('\nexecution:')[0])[1:]:
  p={key:int(re.search(r'(?m)^    '+key+r': (\d+)',item)[1]) for key in ['node_id','id','corridor_index']}
  tm[p['id']]=p
 assert [v['node_id'] for v in tm.values()]==[14,12,11]
 cfg={'target_source':'lora_risk','lora_risk_threshold':float(re.search(r'lora_risk_threshold: ([0-9.]+)',text)[1]),'targets':tm,'lora_max_targets':3}
 ret={}
 for k,v in read(DATA/'选点示例.json').items():
  inputs=dict(zip([14,12,11],v))
  ids=[p['node_id'] for p in scope['resolve_targets'](cfg,cli_targets=None,lora_risks=inputs)]
  ret[k]={'示例风险':inputs,'程序选点':ids}
 assert ret['单点']['程序选点']==[14] and ret['三点']['程序选点']==[14,12,11] and ret['只选远端测试']['程序选点']==[11]
 return ret
cases=examples()
if __name__=='__main__':dump(QA/'选点回放.json',cases)
