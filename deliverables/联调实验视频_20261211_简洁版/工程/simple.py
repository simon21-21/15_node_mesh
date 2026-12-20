from drawing import *
import ast,re,typing,io
from PIL import ImageOps
from math import pi
BG='#000000';MUT='#b9c4cc';WHITE='#ffffff';DARK='#31373e';GREEN='#6adbb4'
master=BASE/'隧道空地协同巡检_简洁版.mp4'
QA.mkdir(exist_ok=True)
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
def xy(x,y,z=0):
 return 249-y*53,440-(x-6)*40-z*11
def backdrop():
 arr=np.fromfile(FRONT/'cave-points.bin',dtype='float32').reshape(-1,3)
 x,y,z=arr.T
 nav=read(FRONT/'navigation.json')
 ix=np.clip(((x-nav['origin'][0])/nav['resolution']).astype(int),0,nav['width']-1)
 iy=np.clip(((y-nav['origin'][1])/nav['resolution']).astype(int),0,nav['height']-1)
 h=z-np.asarray(nav['floor'])[iy*nav['width']+ix]
 keep=(h>-.6)&(h<3.35)
 im=Image.new('RGB',(500,864),BG);d=ImageDraw.Draw(im)
 site=read(FRONT/'site-constraints.json')
 for name in ['outer_boundary','partition_wall']:
  pts=[xy(*p) for p in site[name]]
  d.polygon(pts,fill='#0b1923' if name=='outer_boundary' else '#020405',outline='#455661',width=2)
 v=np.array(im)
 px,py=xy(x[keep],y[keep],z[keep])
 val=np.minimum(1,.34+.30*np.maximum(0,h[keep]))
 for u,w,g in [(1,1,.48),(1,0,.7),(0,1,.7),(0,0,1)]:
  v[(py.astype(int)+w).clip(0,863),(px.astype(int)+u).clip(0,499)]=np.outer(val*g,[155,189,207])
 return Image.fromarray(v)
cloud=backdrop()
def interpolate(a,u):
 return [*a[a[:,0]<u,1:3],[np.interp(u,a[:,0],a[:,j]) for j in (1,2)]]
def trails(t):
 first,last=info['无人车停靠区间比例']
 ua=np.interp(t,[13,18,23,29,35,39,49,54,59,63,69,74,77,80],[0,13,16,31,52,53.25,56,71.5,84.8,85.8,92,114,124,131.02])
 ug=np.interp(t,[13,18,23,35,39,43,46,49,63,69,74,77],[0,.05,.19,first*.77,first*.9,first,first+.4*(last-first),last,last+.05*(1-last),last+.66*(1-last),.91,1])
 return [(interpolate(ground,ug),GOLD),(interpolate(air,ua),CYAN)]
def extra(t):
 # 历次测试的路线按候选点和画面事件示意。使用相同的通道参考轴。
 isone=t<100
 s=6+8*(t-86) if isone else 2+8*(t-100)
 first=[*air[:11,1:3]]
 second=[*air[12:20,1:3]]
 third=[transform(13.459,-4.486),transform(13.451,-4.59)]
 route=np.array(first+([] if isone else second+third))
 arc=np.cumsum([0]+list(np.linalg.norm(np.diff(route,axis=0),axis=1)))
 p=arc[len(first)-1]
 if isone:
  f=np.interp(s,[6,16,30,57,68,98,116],[0,.18*p,.93*p,p,.96*p,0,0])
 else:
  q=arc[len(first)+len(second)-1];r=arc[-1]
  f=np.interp(s,[2,13,29,51,74,89,102,112,124,146,170,178],[0,.7,p,p,q,q,r,r,9,3,0,0])
 peak=p if isone else r
 back=s>(57 if isone else 112)
 if back:
  pts=[*route,*route[::-1][arc[::-1]>f]]
 else:pts=list(route[arc<f])
 pts.append([np.interp(f,arc,route[:,k]) for k in (0,1)])
 return [(pts,CYAN)]
def roadmap(t):
 im=cloud.copy();d=ImageDraw.Draw(im)
 active=([14,8,12] if t>=9 else []) if t<86 else cases['单点' if t<100 else '三点']['程序选点']
 for i,x,y,*_ in nodes:
  if t>=86 and i not in (14,12,11):continue
  p=xy(x,y)
  if i in active:
   dot(d,*p,18,None,RED,3);dot(d,*p,11,RED,'#fff4ee',2)
  else:dot(d,*p,8,GREEN if t<86 else '#7d8990',BG,2)
 for pts,col in (trails(t) if t<86 else extra(t)):
  path=[xy(*p) for p in pts]
  if len(path)>1:
   d.line(path,'#000000',11,joint='curve');d.line(path,col,6,joint='curve')
  dot(d,*path[0],7,BG,col,3)
  dot(d,*path[-1],11,col,WHITE,3)
 return im
def plate(i):
 p=MISSION/'captures'/(info[str(i)]['图像编号']+'.jpg')
 return Image.open(p).convert('RGB').crop((0,36,1280,720))
@lru_cache(16)
def scaleproof(i,w,h):
 return ImageOps.fit(plate(i),(w,h),Image.Resampling.LANCZOS)
def put(im,img,box,center=(.5,.5)):
 x,y,w,h=box
 im.paste(ImageOps.fit(img,(w,h),Image.Resampling.BILINEAR,centering=center),(x,y))
def title(im,s,x=44):label(im,x,57,s,42,WHITE,630)
def sub(im,s,x=44):label(im,x,995,s,35,WHITE,510)
def legend(im,t):
 im.paste(roadmap(t),(1386,99))
 if t<86:
  label(im,1635,56,'隧道监测与巡检轨迹',32,WHITE,550,'c')
  if t<13:
   label(im,1635,990,'布点与风险示意',27,MUT,460,'c')
  else:
   label(im,1635,985,'飞行轨迹重建',27,CYAN,540,'c')
   label(im,1635,1029,'行驶轨迹'+info['无人车轨迹来源'],27,GOLD,540,'c')
 else:
  label(im,1635,56,'风险选点示例',32,WHITE,550,'c')
  label(im,1635,989,'红色为选中位置',27,RED,540,'c')
  label(im,1635,1031,'航迹示意',25,MUT,480,'c')
def textrows(im,t):
 if t<9:
  words=[('10 个','固定监测节点'),('每侧 5 个','沿两侧直道部署'),('45%','风险阈值示例')]
 else:
  words=[('3 处异常','其余 7 处正常'),('左侧 1 处','风险值 78%'),('右侧 2 处','风险值 86%、82%')]
 for j,(s,r) in enumerate(words):
  y=223+236*j
  label(im,640,y,s,54,WHITE if t<9 or j==0 else [WHITE,GOLD,CYAN][j],650)
  label(im,640,y+80,r,33,MUT,450)
def feedback(im):
 title(im,'视觉结果回传与采样调整')
 label(im,51,211,'检测结果',31,MUT)
 label(im,630,211,'核验前',31,MUT)
 label(im,995,211,'核验后',31,MUT)
 for j,i in enumerate((14,8,12)):
  y=365+195*j;bef,aft=scores(i)
  label(im,51,y,('地面    裂缝（示意）' if i==8 else '空中    '+info[str(i)]['类别']),38,GOLD if i==8 else CYAN,560)
  label(im,630,y,f'{bef} 毫秒',42,WHITE,550)
  label(im,994,y,f'{aft} 毫秒',42,WHITE,600)
  ImageDraw.Draw(im).line((51,y+95,1300,y+95),DARK,2)
 sub(im,'检出病害后缩短采样周期，提高监测频率。以上为策略计算示例。')
def compose(t,k,img):
 im=Image.new('RGB',(1920,1080),BG)
 if k is not None:
  a,b,s,point,speed,tag=CUTS[k]
 if t<4:
  put(im,img,(0,112,1920,905),(.5,.52))
  title(im,'空地协同隧道风险监测与自主巡检联调实验')
  label(im,44,1045,'2026 年 12 月 11 日',26,MUT)
 else:
  legend(im,t)
  if 4<=t<13:
   put(im,img,(44,112,468,832));textrows(im,t)
   title(im,'固定节点振动异常模拟' if t<9 else '三处风险超过阈值')
   sub(im,'在固定节点附近施加振动，模拟局部异常。' if t<9 else '无线调度示意    通过低功耗远距离无线链路传送异常位置。')
  elif 80<=t<86:feedback(im)
  elif 35<=t<39 or 59<=t<63:
   i=14 if t<39 else 12
   title(im,'第一处视觉分割结果' if i==14 else '第二处视觉分割结果')
   im.paste(scaleproof(i,1300,694),(44,178))
   c,p,_=metrics(i)
   sub(im,f'实测图像面积占比    裂缝 {c:.2%}    剥落 {p:.2%}')
  elif 54<=t<59:
   title(im,'第二处悬停检测')
   put(im,img,(44,112,468,832))
   im.paste(scaleproof(12,796,426),(548,303))
   label(im,548,787,'机载图像分割结果',29,MUT)
   sub(im,'在第二块试板前悬停，采集裂缝与剥落图像。')
  else:
   put(im,img,(44,117,1300,810),(.5,.5) if k not in [4,8] else (0,.5))
   if t>=86:
    one=t<100;case=cases['单点' if one else '三点']
    title(im,'补充试验    单点巡检' if one else '补充试验    三点巡检')
    vals='、'.join(f'{v:g}%' for v in [round(j*100,1) for j in case['示例风险'].values()])
    label(im,44,978,f'近、中、远三点风险示例    {vals}      阈值 45%      选中 {len(case["程序选点"])} 处',33,WHITE,540)
    label(im,44,1033,'候选位置预先标定，系统只在风险达到阈值的位置悬停检测。',28,MUT,440)
   else:
    head,desc=next((h,s) for end,h,s in [(18,'空地平台出发','确认任务后，两个平台分别前往两侧通道。'),(23,'驶入左侧通道','沿左侧通道驶向异常点。'),(29,'进入右侧通道','空中巡检依次核验两处异常点。'),(35,'第一处悬停检测','抵近第一块试板，悬停采集图像。'),(43,'接近地面检测点','沿左侧通道接近裂缝试板。'),(49,'驻停检测','地面核验结果示意    裂缝'),(54,'前往第二处检测点','完成第一处核验后，沿通道继续飞行。'),(69,'驶回入口','完成地面核验，沿原路返回。'),(74,'返航','两处悬停检测完成，返回起飞点。'),(77,'空地平台会合','无人车返回起点。'),(80,'返回起飞点','无人机着陆，完成本次空地巡检。')] if t<end)
    title(im,head);sub(im,desc)
 if img is not None:
  label(im,1877 if t<4 else 1344,56,f'{speed:g} 倍速',31,MUT,520,'r')
 return im

