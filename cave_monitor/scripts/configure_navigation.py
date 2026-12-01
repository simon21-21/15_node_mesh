"""Apply explicit cave topology; only the west mouth joins the two areas.
The retained point cloud supplies visual context, not an automatic safety survey.
"""
from pathlib import Path
import json,math
ROOT=Path(__file__).resolve().parents[1]
ASSETS=ROOT/'dist/assets'

def inside(p,poly):
    result=False
    for a,b in zip(poly,poly[1:]+poly[:1]):
        if (a[1]>p[1])!=(b[1]>p[1]) and p[0]<(b[0]-a[0])*(p[1]-a[1])/(b[1]-a[1])+a[0]:result=not result
    return result

def segment_distance(p,a,b):
    dx=b[0]-a[0];dy=b[1]-a[1]
    t=max(0,min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/(dx*dx+dy*dy)))
    return math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dy)

def main():
    original=ROOT/'data/navigation-reconstruction.json'
    if not original.exists():original.write_bytes((ASSETS/'navigation.json').read_bytes())
    nav=json.loads(original.read_text());site=json.loads((ASSETS/'site-constraints.json').read_text())
    boundary=site['outer_boundary'];wall=site['partition_wall'];obstacles=site['obstacles']
    segments=list(zip(boundary,boundary[1:]+boundary[:1]))+list(zip(wall,wall[1:]))
    for obstacle in obstacles:segments+=list(zip(obstacle,obstacle[1:]+obstacle[:1]))
    w=nav['width'];h=nav['height'];r=nav['resolution'];origin=nav['origin']
    air=[];ground=[];region=[]
    for i in range(w*h):
        x=i%w;y=i//w;p=[origin[0]+(x+.5)*r,origin[1]+(y+.5)*r]
        valid=inside(p,boundary) and not any(inside(p,o) for o in obstacles) and min(segment_distance(p,a,b) for a,b in segments)>site['clearance_m']
        slope=abs(nav['floor'][y*w+min(w-1,x+1)]-nav['floor'][y*w+max(0,x-1)])/(2*r)
        air.append(int(valid));ground.append(int(valid and slope<nav['max_ground_slope']));region.append(int(inside(p,wall)))
    nav.update(air=air,ground=ground,regions=region,site=site,note='Configured 2.5D cave footprint with full-height partition walls and a west-mouth opening. No overflight. Geometric demonstration, not a surveyed traversability map.')
    (ASSETS/'navigation.json').write_text(json.dumps(nav,separators=(',',':')),encoding='utf8')
    meta=json.loads((ASSETS/'map-meta.json').read_text())
    # Fixed monitoring nodes belong to the U corridor and west-mouth space.
    # The enclosed middle of the U is excluded even when its cells are traversable.
    layout_targets={11:(12.65,-2.8),12:(10.23,-2.75),13:(7.15,-2.55),14:(2.97,-1.1),15:(5.39,-2.53)}
    for node in meta['nodes']:
        if meta.get('default_layout_version',0)<5 and node['id'] in layout_targets:
            node['x'],node['y']=layout_targets[node['id']]
        choices=[i for i,v in enumerate(air) if v and region[i]==0]
        i=min(choices,key=lambda i:math.hypot(origin[0]+(i%w+.5)*r-node['x'],origin[1]+(i//w+.5)*r-node['y']))
        node.update(x=round(origin[0]+(i%w+.5)*r,3),y=round(origin[1]+(i//w+.5)*r,3),z=nav['floor'][i])
    meta['default_layout_version']=max(5,meta.get('default_layout_version',0))
    meta['navigation'].update(ground_cells=sum(ground),air_cells=sum(air),common_cells=sum(air),topology_version=site['version'])
    meta['node_placements']=[dict(id=n['id'],position=[n['x'],n['y']],placement='west-mouth/open-entrance' if n['x']<3 else 'U-corridor-interior') for n in meta['nodes']]
    (ASSETS/'map-meta.json').write_text(json.dumps(meta,indent=2),encoding='utf8')
    print(json.dumps(meta['navigation']))
if __name__=='__main__':main()
