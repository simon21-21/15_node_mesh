"""Extract registered LiDAR data. Navigation is a conservative 2.5D estimate."""
from pathlib import Path
import csv,io,json,sys,argparse
packages=Path('C:/Users/13308/AppData/Local/Temp/cave-monitor-packages')
if packages.exists(): sys.path.insert(0,str(packages))
import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree,ConvexHull,Delaunay
from rosbags.highlevel import AnyReader
from PIL import Image,ImageDraw

def extract(source,output):
 output.mkdir(parents=True,exist_ok=True)
 trajectory=np.array([[float(r[k]) for k in ('x','y','z')] for r in csv.DictReader((source/'trajectory.csv').open())])
 samples=[];scans=[];frames=[]
 with AnyReader(sorted(source.glob('*.bag'))) as reader:
  cs=[c for c in reader.connections if c.topic=='/riskmap_lio/cloud_registered']
  count=0
  for index,(c,stamp,raw) in enumerate(reader.messages(connections=cs)):
   count+=1
   if index%4: continue
   msg=reader.deserialize(raw,c.msgtype)
   dtype=np.dtype({'names':['x','y','z'],'formats':['<f4']*3,'offsets':[0,4,8],'itemsize':msg.point_step})
   data=np.ndarray((msg.width*msg.height,),dtype=dtype,buffer=msg.data)
   xyz=np.column_stack([data[k] for k in ('x','y','z')]);xyz=xyz[np.isfinite(xyz).all(1)]
   samples.append(xyz)
   if index%12==0: scans.append((trajectory[min(index,len(trajectory)-1)],xyz[::12]))
  cams=[c for c in reader.connections if c.topic=='/camera/color/image_raw/compressed']
  for index,(c,stamp,raw) in enumerate(reader.messages(connections=cams)):
   if index in (700,1900,3050):
    msg=reader.deserialize(raw,c.msgtype);frames.append((index,stamp,bytes(msg.data)))
 all_points=np.concatenate(samples)
 lo,hi=np.quantile(all_points,[.002,.998],axis=0)
 all_points=all_points[((all_points>=lo)&(all_points<=hi)).all(1)]
 _,ix=np.unique(np.floor(all_points/.09).astype(np.int32),axis=0,return_index=True)
 dense=all_points[ix];tree=cKDTree(dense)
 dense=dense[tree.query(dense,k=5,workers=-1)[0][:,-1]<.36]
 _,ix=np.unique(np.floor(dense/.145).astype(np.int32),axis=0,return_index=True)
 display=dense[ix].astype('<f4');display.tofile(output/'cave-points.bin')
 res=.22;origin=np.floor(dense[:,:2].min(0)/res)*res-2*res
 width,height=(np.ceil((dense[:,:2].max(0)-origin)/res).astype(int)+3).tolist()
 def cell(xy): return np.floor((xy-origin)/res).astype(int)
 hit_g=np.zeros((height,width),dtype=np.uint32);hit_a=hit_g.copy();seen=hit_g.astype(bool)
 floors=np.full((height,width),np.nan);buckets={}
 for p in dense:
  x,y=cell(p[:2]);buckets.setdefault((y,x),[]).append(float(p[2]))
 global_floor=float(np.quantile(dense[:,2],.04))
 for (y,x),z in buckets.items():
  low=float(np.quantile(z,.12))
  if low<global_floor+1.4: floors[y,x]=low
 missing=~np.isfinite(floors)
 nearest=ndimage.distance_transform_edt(missing,return_distances=False,return_indices=True)
 floors=ndimage.median_filter(floors[tuple(nearest)],size=7)
 # Floor profile estimated from the lowest longitudinal returns, not wall cells.
 profile=np.full(width,np.nan)
 for x in range(width):
  band=dense[np.abs(dense[:,0]-(origin[0]+(x+.5)*res))<.55,2]
  if len(band): profile[x]=np.quantile(band,.035)
 good=np.isfinite(profile);profile=np.interp(np.arange(width),np.where(good)[0],profile[good])
 profile=ndimage.median_filter(profile,size=9)
 floors=np.tile(profile,(height,1))
 for p in dense:
  x,y=cell(p[:2]);above=p[2]-floors[y,x]
  if .26<above<1.25: hit_g[y,x]+=1
  if 1.65<above<2.35: hit_a[y,x]+=1
 for pose,cloud in scans:
  for p in cloud:
   delta=p[:2]-pose[:2];distance=np.linalg.norm(delta)
   if distance<.2: continue
   length=min(distance,8)
   pts=pose[:2]+np.linspace(0,max(0,length-.20),max(2,int(length/(res*.7))))[:,None]*delta/distance
   xy=cell(pts);xy=xy[(xy[:,0]>=0)&(xy[:,0]<width)&(xy[:,1]>=0)&(xy[:,1]<height)]
   seen[xy[:,1],xy[:,0]]=True
 seen=ndimage.binary_closing(seen,iterations=1)
 hull=ConvexHull(dense[:,:2]);shape=Delaunay(dense[hull.vertices,:2])
 gx,gy=np.meshgrid(np.arange(width),np.arange(height))
 centres=origin+(np.column_stack([gx.ravel(),gy.ravel()])+.5)*res
 seen &= (shape.find_simplex(centres)>=0).reshape(height,width)
 free_g=seen & ~ndimage.binary_dilation(hit_g>=3,iterations=1)
 free_a=seen & ~ndimage.binary_dilation(hit_a>=3,iterations=1)
 slope=np.hypot(*np.gradient(floors,res));free_g &= slope<.65
 def component(mask):
  labels,n=ndimage.label(mask);sizes=np.bincount(labels.ravel());sizes[0]=0
  return labels==sizes.argmax() if n else mask
 free_g=component(free_g);free_a=component(free_a)
 common=free_a.copy()
 yy,xx=np.where(common);candidates=np.column_stack([xx,yy])
 first=int(np.argmin(np.linalg.norm(candidates-cell(trajectory[0,:2]),axis=1)))
 selected=[first];distances=np.full(len(candidates),np.inf)
 for _ in range(14):
  distances=np.minimum(distances,np.linalg.norm(candidates-candidates[selected[-1]],axis=1))
  selected.append(int(np.argmax(distances)))
 positions=candidates[selected];positions=positions[np.argsort(positions[:,0])]
 kinds=['distance']*3+['inclination']*3+['environment']*3+['temperature']*3+['water']*3
 nodes=[]
 for i,((x,y),kind) in enumerate(zip(positions,kinds),1):
  xy=origin+(np.array([x,y])+.5)*res
  nodes.append(dict(id=i,name=f'S{i:02d}',type=kind,x=round(float(xy[0]),3),y=round(float(xy[1]),3),z=round(float(floors[y,x]),3),risk=round(.05+(i%4)*.015,3),radius=1.0,enabled=True))
 bounds=[dense.min(0).round(3).tolist(),dense.max(0).round(3).tolist()]
 trajectory[::6].astype('<f4').tofile(output/'survey-trajectory.bin')
 nav=dict(width=width,height=height,resolution=res,origin=origin.tolist(),ground=free_g.astype('uint8').ravel().tolist(),air=free_a.astype('uint8').ravel().tolist(),floor=np.round(floors,3).ravel().tolist(),default_clearance_m=.22,max_ground_slope=.65,note='Observed XY free space; inflated obstacles and inferred floor. 2.5D geometric planning only.')
 (output/'navigation.json').write_text(json.dumps(nav,separators=(',',':')),encoding='utf8')
 meta=dict(source=source.name,topic='/riskmap_lio/cloud_registered',frame='camera_init',unit='m',registered_scans=count,sampled_scans=len(samples),raw_sampled_points=len(all_points),display_points=len(display),voxel_m=.145,bounds=bounds,nodes=nodes,navigation=dict(ground_cells=int(free_g.sum()),air_cells=int(free_a.sum()),common_cells=int(common.sum())),notice='Local LIO reconstruction, not surveyed ground truth. Risk fields are spatial estimates.')
 (output/'map-meta.json').write_text(json.dumps(meta,indent=2),encoding='utf8')
 manifest=[]
 for i,(frame,stamp,data) in enumerate(frames):
  im=Image.open(io.BytesIO(data)).convert('RGB');im.thumbnail((960,540));im.save(output/f'inspection-{i+1}.jpg',quality=88)
  manifest.append(dict(id=f'demo-{i+1}',url=f'assets/inspection-{i+1}.jpg',frame=frame,stamp_ns=stamp,simulated=True,caption='Captured scene / illustrative verification',defect=None,confidence=None))
 (output/'evidence.json').write_text(json.dumps(manifest,indent=2),encoding='utf8')
 pic=Image.new('RGB',(width*8,height*8),'#090d0f');draw=ImageDraw.Draw(pic)
 for y in range(height):
  for x in range(width):
   if free_a[y,x]: draw.rectangle((x*8,y*8,x*8+7,y*8+7),fill='#344748')
   if free_g[y,x]: draw.rectangle((x*8+1,y*8+1,x*8+6,y*8+6),fill='#699486')
 for n in nodes:
  x,y=cell(np.array([n['x'],n['y']]));draw.ellipse((x*8-3,y*8-3,x*8+3,y*8+3),fill='white');draw.text((x*8+3,y*8),n['name'],fill='white')
 pic.save(output.parent.parent/'navigation-qa.png');print(json.dumps(meta),flush=True)

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--source',type=Path,required=True);p.add_argument('--output',type=Path,default=Path(__file__).resolve().parents[1]/'dist/assets');a=p.parse_args();extract(a.source,a.output)

