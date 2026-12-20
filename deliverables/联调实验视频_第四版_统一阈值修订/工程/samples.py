from base import *
sys.path.insert(0,str(REPO))
from tools.risk_analyzer import RiskAnalyzer, EXPECTED_VALID_MASK
def scan(p):
 a=RiskAnalyzer(DATA/'离线评分配置.json',lambda *args:None)
 with p.open(encoding='utf-8-sig') as f:
  for row,z in enumerate(csv.DictReader(f),2):
   d={k:(v if k=='pc_time_iso' else None if not v else float(v) if '.' in v else int(v)) for k,v in z.items()}
   i=d['node_id']
   if d['valid_mask']!=EXPECTED_VALID_MASK.get(d['node_kind']):continue
   r=a.nodes[i]
   if r.samples and d['sequence']<=r.samples[-1]['sequence']:
    r=type(r)(samples=type(r.samples)(maxlen=r.samples.maxlen));a.nodes[i]=r
   a._process_record(d)
   yield dict(d,row=row,score=r.score,**r.modality_scores,why='/'.join(r.reasons))
from datetime import datetime
def rebuild():
 files=sorted((REPO/'data').glob('sensor_mesh_2026121[17]*csv'))
 assert len(files)==2
 cfg=read(DATA/'节点与风险.json')
 scoring=read(REPO/'tools/risk_config.json')
 scoring['environment']['humidity_normal_max_pct']=cfg['湿度正常上限']
 assert scoring['environment']['humidity_danger_max_pct']==95 and scoring['risk_levels']['warning_score']==cfg['阈值']==.45
 dump(DATA/'离线评分配置.json',scoring)
 sources=[{z['row']:z for z in scan(p)} for p in files]
 specs=[(4,0,4,2946,2956,'vibration','vel_x_mm_s',20.9),
        (7,1,5,708,724,'inclination','roll_deg',22.9),
        (9,1,10,1198,1227,'environment','relative_humidity_pct',22.9)]
 series={}; rows=[]
 for i,day,source_id,lo,hi,key,param,end in specs:
  rr=[sources[day][j] for j in range(lo,hi+1)]
  assert all(r['node_id']==source_id for r in rr)
  assert all(b['sequence']==a['sequence']+1 for a,b in zip(rr,rr[1:]))
  epoch=[datetime.fromisoformat(r['pc_time_iso']).timestamp() for r in rr]
  ts=np.interp(epoch,[epoch[0],epoch[-1]],[14,end]).round(5).tolist()
  values=[r[key] for r in rr]
  raw=[r[param] for r in rr]
  for t,r,val in zip(ts,rr,values):
   rows.append([i,files[day].name,r['row'],r['node_id'],r['sequence'],r['pc_time_iso'],r['valid_mask'],param,r[param],key,val,r['score'],t])
  series[str(i)]=dict(成片秒=ts,风险=values,原始值=raw,字段=param,原始秒=round(epoch[-1]-epoch[0],2),首行=lo,末行=hi,文件=files[day].name,源节点=source_id)
  v=(cfg['左侧']+cfg['右侧'])[i-1]
  v[3:]=[values[0],values[-1],next(s for s,r in zip(ts,values) if r>values[0])]
  print(i,v,raw[0],raw[-1])
 dump(DATA/'节点与风险.json',cfg)
 dump(DATA/'三组实测曲线.json',series)
 with (DATA/'风险计算明细.csv').open('w',encoding='utf-8-sig',newline='') as fp:
  w=csv.writer(fp);w.writerow(['展示编号','源文件','行号含表头','采集编号','序列号','原始时间','有效掩码','读数字段','实测读数','风险通道','通道风险','综合分数','成片秒']);w.writerows(rows)
 dump(QA/'数据校验码.json',{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in files+[DATA/'离线评分配置.json',REPO/'tools/risk_config.json',REPO/'tools/risk_analyzer.py']})
if __name__=='__main__':rebuild()
