import {floorAt,clearance,inside} from './navigation.js';
// Geometric planners on observed, obstacle-inflated navigation layers.
// Theta*: Daniel et al. AAAI 2007. Informed RRT*: Gammell et al. IROS 2014.
// BIT*: Gammell et al. ICRA 2015. Finite budgets, deterministic seeds.
let nav,seed=37;
const rand=()=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed/4294967296};
const dist=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
const key=p=>Math.floor(p[1])*nav.width+Math.floor(p[0]);
const free=(p,mask)=>p[0]>=0&&p[1]>=0&&p[0]<nav.width&&p[1]<nav.height&&!!mask[key(p)];
function los(a,b,mask){
 if(!free(a,mask)||!free(b,mask))return false;
 let x=Math.floor(a[0]),y=Math.floor(a[1]),ex=Math.floor(b[0]),ey=Math.floor(b[1]);
 const dx=b[0]-a[0],dy=b[1]-a[1],sx=Math.sign(dx),sy=Math.sign(dy),tx=dx?Math.abs(1/dx):Infinity,ty=dy?Math.abs(1/dy):Infinity;
 let mx=dx?(dx>0?x+1-a[0]:a[0]-x)/Math.abs(dx):Infinity,my=dy?(dy>0?y+1-a[1]:a[1]-y)/Math.abs(dy):Infinity;
 const ok=(xx,yy)=>xx>=0&&yy>=0&&xx<nav.width&&yy<nav.height&&!!mask[yy*nav.width+xx];
 for(let i=0;i<nav.width+nav.height+4;i++){
  if(!ok(x,y))return false;if(x===ex&&y===ey)return true;
  if(Math.abs(mx-my)<1e-10){if(!ok(x+sx,y)||!ok(x,y+sy))return false;x+=sx;y+=sy;mx+=tx;my+=ty}
  else if(mx<my){x+=sx;mx+=tx}else{y+=sy;my+=ty}
 }
 return false;
}
class Heap{
 constructor(){this.a=[]} push(v){let a=this.a,i=a.length;a.push(v);while(i){let p=(i-1)>>1;if(a[p][0]<=v[0])break;a[i]=a[p];i=p}a[i]=v}
 pop(){let a=this.a;if(!a.length)return null;let r=a[0],v=a.pop();if(a.length){let i=0;while(2*i+1<a.length){let c=2*i+1;if(c+1<a.length&&a[c+1][0]<a[c][0])c++;if(a[c][0]>=v[0])break;a[i]=a[c];i=c}a[i]=v}return r}
 get size(){return this.a.length}
}
function snap(world,mask){
 let p=[(world.x-nav.origin[0])/nav.resolution,(world.y-nav.origin[1])/nav.resolution],best=null,d=Infinity;
 const zone=nav.site?+inside([world.x,world.y],nav.site.partition_wall):null;
 for(let y=0;y<nav.height;y++)for(let x=0;x<nav.width;x++){if(!mask[y*nav.width+x]||(zone!==null&&nav.regions[y*nav.width+x]!==zone))continue;let q=[x+.5,y+.5],v=dist(p,q);if(v<d){d=v;best=q}}
 return {point:best,distance:d*nav.resolution};
}
function theta(start,goal,mask){
 const n=nav.width*nav.height,g=new Float64Array(n).fill(Infinity),parents=new Int32Array(n).fill(-1),closed=new Uint8Array(n),open=new Heap();
 const id=key(start),end=key(goal);g[id]=0;parents[id]=id;open.push([dist(start,goal),id]);let expanded=0;
 const point=i=>[i%nav.width+.5,Math.floor(i/nav.width)+.5];
 while(open.size){
  const [,u]=open.pop();if(closed[u])continue;closed[u]=1;expanded++;
  if(u===end){let path=[],v=u;for(let j=0;j<n;j++){path.push(point(v));if(parents[v]===v)break;v=parents[v]}return {path:path.reverse(),expanded}}
  let a=point(u);
  for(let dy=-1;dy<=1;dy++)for(let dx=-1;dx<=1;dx++){
   if(!dx&&!dy)continue;let b=[a[0]+dx,a[1]+dy];if(!free(b,mask)||!los(a,b,mask))continue;
   const v=key(b),pu=parents[u],p=point(pu);let parent=u,cost=g[u]+dist(a,b);
   if(los(p,b,mask)){parent=pu;cost=g[pu]+dist(p,b)}
   if(cost<g[v]){g[v]=cost;parents[v]=parent;closed[v]=0;open.push([cost+dist(b,goal),v])}
  }
 }
 return {path:[],expanded};
}
function rrt(start,goal,mask){
 const points=[start],parent=[-1],cost=[0],children=[new Set()];let best=Infinity,goalParent=-1,expanded=0;
 const cells=[];for(let i=0;i<mask.length;i++)if(mask[i])cells.push([i%nav.width+.5,Math.floor(i/nav.width)+.5]);
 const direct=dist(start,goal),mid=[(start[0]+goal[0])/2,(start[1]+goal[1])/2],angle=Math.atan2(goal[1]-start[1],goal[0]-start[0]);
 const propagate=(id,delta)=>{cost[id]+=delta;for(const c of children[id])propagate(c,delta)};
 for(let it=0;it<2400;it++){
  let sample;
  if(rand()<.1)sample=goal;
  else if(Number.isFinite(best)){
   let r=Math.sqrt(rand()),a=2*Math.PI*rand(),x=r*Math.cos(a)*best/2,y=r*Math.sin(a)*Math.sqrt(Math.max(0,best*best-direct*direct))/2;
   sample=[mid[0]+x*Math.cos(angle)-y*Math.sin(angle),mid[1]+x*Math.sin(angle)+y*Math.cos(angle)];
   if(!free(sample,mask))continue;
  }else sample=cells[Math.floor(rand()*cells.length)];
  let nearest=0,nd=Infinity;for(let i=0;i<points.length;i++){const d=dist(points[i],sample);if(d<nd){nd=d;nearest=i}}
  if(nd<.08)continue;const step=Math.min(3.3,nd),p=[points[nearest][0]+(sample[0]-points[nearest][0])*step/nd,points[nearest][1]+(sample[1]-points[nearest][1])*step/nd];
  if(!los(points[nearest],p,mask))continue;
  let near=[],pr=nearest,c=cost[nearest]+dist(points[nearest],p),radius=Math.max(2.4,Math.min(9,25*Math.sqrt(Math.log(points.length+2)/(points.length+1))));
  for(let i=0;i<points.length;i++)if(dist(points[i],p)<radius){near.push(i);let nc=cost[i]+dist(points[i],p);if(nc<c&&los(points[i],p,mask)){pr=i;c=nc}}
  const index=points.length;points.push(p);parent.push(pr);cost.push(c);children.push(new Set());children[pr].add(index);expanded++;
  for(const i of near)if(i!==pr&&cost[i]>c+dist(p,points[i])+.001&&los(p,points[i],mask)){
   children[parent[i]]?.delete(i);parent[i]=index;children[index].add(i);propagate(i,c+dist(p,points[i])-cost[i]);
  }
  if(los(p,goal,mask)&&c+dist(p,goal)<best){best=c+dist(p,goal);goalParent=index}
 }
 if(goalParent<0)return {path:[],expanded};
 let path=[goal],i=goalParent;while(i>=0){path.push(points[i]);i=parent[i]}return {path:path.reverse(),expanded};
}
function bit(start,goal,mask){
 // Batch vertex/edge queues over an implicit random geometric graph.
 const points=[start,goal],cost=[0,Infinity],parent=[-1,-1],tree=new Set([0]),children=[new Set(),new Set()];let expanded=0,best=Infinity;
 const cells=[];for(let i=0;i<mask.length;i++)if(mask[i])cells.push([i%nav.width+.5,Math.floor(i/nav.width)+.5]);
 const edge=dist(start,goal),used=new Set([key(start),key(goal)]);
 const propagate=(id,delta)=>{cost[id]+=delta;for(const c of children[id])propagate(c,delta)};
 for(let batch=0;batch<6;batch++){
  for(let j=0;j<150;j++){
   let p=cells[Math.floor(rand()*cells.length)];
   if(used.has(key(p))||dist(start,p)+dist(p,goal)>=best)continue;
   used.add(key(p));points.push(p);cost.push(Infinity);parent.push(-1);children.push(new Set());
  }
  const qv=new Heap(),qe=new Heap(),expandedV=new Set();
  for(const v of tree)qv.push([cost[v]+dist(points[v],goal),v]);
  const radius=Math.max(4,Math.min(15,45*Math.sqrt(Math.log(points.length+1)/points.length)));
  let budget=0;
  while((qv.size||qe.size)&&budget++<22000){
   while(qv.size&&(!qe.size||qv.a[0][0]<=qe.a[0][0])){
    const [,v]=qv.pop();if(expandedV.has(v))continue;expandedV.add(v);
    for(let x=1;x<points.length;x++){
     if(x===v||x===parent[v])continue;const d=dist(points[v],points[x]);
     if(d<=radius&&cost[v]+d<cost[x]&&cost[v]+d+dist(points[x],goal)<best)qe.push([cost[v]+d+dist(points[x],goal),v,x]);
    }
   }
   if(!qe.size)continue;
   const [bound,v,x]=qe.pop();if(bound>=best)break;
   const c=cost[v]+dist(points[v],points[x]);
   if(c>=cost[x]||!los(points[v],points[x],mask))continue;
   expanded++;
   if(parent[x]>=0)children[parent[x]].delete(x);
   const delta=c-cost[x];parent[x]=v;children[v].add(x);
   if(Number.isFinite(cost[x]))propagate(x,delta);else cost[x]=c;
   if(!tree.has(x)){tree.add(x);qv.push([c+dist(points[x],goal),x])}
   else if(expandedV.has(x)){expandedV.delete(x);qv.push([c+dist(points[x],goal),x])}
   best=cost[1];
  }
 }
 if(!Number.isFinite(cost[1]))return {path:[],expanded};
 let path=[],i=1;for(let limit=0;i>=0&&limit<points.length;limit++){path.push(points[i]);i=parent[i]}
 return {path:path.reverse(),expanded};
}
const solve=(algorithm,a,b,mask)=>algorithm==='rrt'?rrt(a,b,mask):algorithm==='bit'?bit(a,b,mask):theta(a,b,mask);
function world(p,robot){const x=nav.origin[0]+p[0]*nav.resolution,y=nav.origin[1]+p[1]*nav.resolution;return {x,y,z:floorAt(nav,x,y)+clearance(nav,robot)}}
function terrainPath(path,robot){
 const out=[];
 for(let i=0;i<path.length;i++){
  if(!i){out.push(world(path[i],robot));continue}
  const a=path[i-1],b=path[i],steps=Math.max(1,Math.ceil(dist(a,b)/.35));
  for(let j=1;j<=steps;j++)out.push(world([a[0]+(b[0]-a[0])*j/steps,a[1]+(b[1]-a[1])*j/steps],robot));
 }
 return out;
}
function plan(message){
 const begin=performance.now();seed=message.seed||37;nav=message.navigation;
 const goals=message.nodes.filter(n=>n.enabled&&(n.risk>=.45||n.required)).sort((a,b)=>message.coverage?(a.visitOrder??0)-(b.visitOrder??0):b.risk-a.risk);
 const starts=message.starts;
 const robots=['uav','ugv'].map(name=>({name,mask:name==='uav'?nav.air:nav.ground,start:snap(starts[name],name==='uav'?nav.air:nav.ground),goals:[],path:[],length:0,expanded:0,fallbacks:0,unreachable:[],visits:[]}));
 // Assign using actual detour distances, not straight lines across the partition.
 for(const g of goals){
  const choices=robots.map(r=>{
   if(g.robot&&g.robot!==r.name)return {r,score:Infinity};
   const goal=snap(g,r.mask),last=r.goals.at(-1)?.goal.point||r.start.point;
   if(!last||!goal.point||goal.distance>1.4)return {r,goal,score:Infinity};
   const route=theta(last,goal.point,r.mask);let length=0;
   for(let i=1;i<route.path.length;i++)length+=dist(route.path[i-1],route.path[i])*nav.resolution;
   return {r,goal,length,score:route.path.length?(r.length+length)/(r.name==='uav'?1.0:.7):Infinity};
  }).sort((a,b)=>a.score-b.score);
  if(!Number.isFinite(choices[0].score)){robots[0].unreachable.push(g.id);continue}
  const c=choices[0];c.r.goals.push({id:g.id,goal:c.goal,inspection:g.risk>=.45,holdSeconds:g.risk>=.45?20:0});c.r.length+=c.length;
 }
 for(const r of robots){
  let from=r.start.point;r.length=0;
  for(const task of r.goals){
   let result=solve(message.algorithm,from,task.goal.point,r.mask);
   if(!result.path.length&&message.algorithm!=='theta'){result=theta(from,task.goal.point,r.mask);r.fallbacks++}
   r.expanded+=result.expanded;
   if(!result.path.length){r.unreachable.push(task.id);continue}
   // Every emitted segment is collision checked; no smoothing through walls.
   if(!result.path.every((p,i)=>!i||los(result.path[i-1],p,r.mask)))throw Error('Collision validation failed');
   const segment=terrainPath(result.path,r.name);
   for(let i=1;i<segment.length;i++)r.length+=Math.hypot(segment[i].x-segment[i-1].x,segment[i].y-segment[i-1].y,segment[i].z-segment[i-1].z);
   r.path.push(...segment.slice(r.path.length?1:0));r.visits.push({id:task.id,distance:r.length,point:segment.at(-1),inspection:task.inspection,holdSeconds:task.holdSeconds});from=task.goal.point;
  }
  r.targets=r.goals.filter(g=>!r.unreachable.includes(g.id)).map(g=>g.id);
  delete r.mask;delete r.start;delete r.goals;
 }
 return {id:message.id,algorithm:message.algorithm,ms:performance.now()-begin,robots,goals:goals.map(g=>g.id),assumptions:'Configured full-height cave partitions; west-mouth detours only; terrain-following UAV at 1.10 m AGL, maximum 1.50 m. Geometric demonstration without vehicle dynamics or synchronized collision avoidance.'};
}
if(typeof self!=='undefined')self.onmessage=event=>{try{self.postMessage(plan(event.data))}catch(error){self.postMessage({id:event.data.id,error:error.message})}};
export {theta,rrt,bit,los,plan};

