"""Reproducible display cleanup and wall-biased layout. Python standard library only.
Navigation remains based on the unmodified reconstruction; original points retained.
"""
from pathlib import Path
from collections import defaultdict
from itertools import product
import json, math, struct
ROOT=Path(__file__).resolve().parents[1]
ASSETS=ROOT/'dist/assets'

def read_points(path):
    return list(struct.iter_unpack('<fff',path.read_bytes()))

def index_points(points, size):
    grid=defaultdict(list)
    for p in points: grid[tuple(math.floor(v/size) for v in p)].append(p)
    return grid

def nearby(grid,p,size):
    key=tuple(math.floor(v/size) for v in p)
    for delta in product((-1,0,1),repeat=3):
        yield from grid.get(tuple(a+b for a,b in zip(key,delta)),())

def distance2(a,b): return sum((x-y)**2 for x,y in zip(a,b))

def main():
    backup=ROOT/'data/cave-points-original.bin'
    backup.parent.mkdir(exist_ok=True)
    if not backup.exists(): backup.write_bytes((ASSETS/'cave-points.bin').read_bytes())
    points=read_points(backup)
    poses=read_points(ASSETS/'survey-trajectory.bin')
    path=[]
    for a,b in zip(poses[:-1],poses[1:]):
        count=max(2,math.ceil(math.dist(a,b)/.04))
        path.extend(tuple(x+(y-x)*i/count for x,y in zip(a,b)) for i in range(count+1))
    trajectory=index_points(path,.95)
    local=index_points(points,.35)
    nav=json.loads((ASSETS/'navigation.json').read_text())
    meta=json.loads((ASSETS/'map-meta.json').read_text())
    origin=nav['origin'];res=nav['resolution'];w=nav['width'];h=nav['height']
    def cell(p):
        x=max(0,min(w-1,math.floor((p[0]-origin[0])/res)))
        y=max(0,min(h-1,math.floor((p[1]-origin[1])/res)))
        return y*w+x
    clean=[];swept=isolated=0
    for p in points:
        height=p[2]-nav['floor'][cell(p)]
        near=min((distance2(p,q) for q in nearby(trajectory,p,.95)),default=math.inf)
        if height>.28 and near<.62**2:
            swept+=1;continue
        # Conservative second pass: sparse returns only in the trajectory fringe.
        if height>.28 and near<.95**2:
            support=sum(distance2(p,q)<.35**2 for q in nearby(local,p,.35))
            if support<4: isolated+=1;continue
        clean.append(p)
    (ASSETS/'cave-points.bin').write_bytes(b''.join(struct.pack('<fff',*p) for p in clean))
    candidates=[(origin[0]+(i%w+.5)*res,origin[1]+(i//w+.5)*res,i) for i,v in enumerate(nav['air']) if v]
    boundary=[]
    for x,y,i in candidates:
        ix=i%w;iy=i//w
        if any(not(0<=ix+dx<w and 0<=iy+dy<h) or not nav['air'][(iy+dy)*w+ix+dx] for dx,dy in ((1,0),(-1,0),(0,1),(0,-1))):
            boundary.append((x,y,i))
    anchors=[(-3,2.5),(-3,-.5),(-1,3.6),(0,0),(2.5,3.6),(5.5,3.7),(8.5,3.8),(12,3.7),(15,2.5),(14.8,.2),(12,-3),(9,-3),(5,-1),(3,1.4),(9,.6)]
    used=[];placements=[]
    for j,anchor in enumerate(anchors):
        wall=j<12 and j!=3
        sites=boundary if wall else candidates
        sites=[p for p in sites if all(math.dist(p[:2],q)>=1.2 for q in used) and (j!=3 or nav['ground'][p[2]])]
        p=min(sites,key=lambda p:math.dist(p[:2],anchor))
        used.append(p[:2]);n=meta['nodes'][j]
        n.update(x=round(p[0],3),y=round(p[1],3),z=nav['floor'][p[2]])
        placements.append(dict(id=n['id'],position=[n['x'],n['y']],placement='wall-interior' if wall else 'inner-wall/interior'))
    meta['display_points']=len(clean)
    meta['display_cleanup']=dict(method='3D survey swept-volume exclusion plus sparse trajectory-fringe rejection; floor protected',radius_m=.62,fringe_m=.95,support_radius_m=.35,min_support=4,floor_protection_m=.28,original_points=len(points),removed_points=swept+isolated,swept_points=swept,isolated_points=isolated,navigation_changed=False)
    meta['default_layout_version']=3;meta['node_placements']=placements
    (ASSETS/'map-meta.json').write_text(json.dumps(meta,indent=2),encoding='utf8')
    print(json.dumps(meta['display_cleanup']))
    print('Wall sites:',sum(p['placement']=='wall-interior' for p in placements))
if __name__=='__main__':main()
