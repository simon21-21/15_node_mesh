import {inside,floorAt} from './navigation.js';

export const HEX_RADIUS=.205;
export const HEX_NEIGHBORS=[[1,0],[1,-1],[0,-1],[-1,0],[-1,1],[0,1]];
export const SENSOR_TYPES={
 distance:{label:'振动 / 位移',color:'#56b4e9'},
 inclination:{label:'振动 / 倾角',color:'#e69f00'},
 environment:{label:'振动 / 环境',color:'#009e73'},
 temperature:{label:'振动 / 温湿度',color:'#cc79a7'},
 water:{label:'振动 / 水浸',color:'#f0e442'}
};

// Region 1 is the enclosed middle of the U, not part of the monitoring corridor.
export function monitoringPosition(nav,x,y){
 const ix=Math.floor((x-nav.origin[0])/nav.resolution),iy=Math.floor((y-nav.origin[1])/nav.resolution);
 if(ix<0||iy<0||ix>=nav.width||iy>=nav.height)return false;
 const i=iy*nav.width+ix;
 if(!nav.air[i]||nav.regions?.[i]===1)return false;
 if(nav.site){
  const p=[x,y];
  if(!inside(p,nav.site.outer_boundary)||inside(p,nav.site.partition_wall))return false;
  if((nav.site.obstacles||[]).some(poly=>inside(p,poly)))return false;
 }
 return true;
}

export function snapMonitoringNode(nav,node){
 if(monitoringPosition(nav,node.x,node.y))return {...node,z:floorAt(nav,node.x,node.y)};
 let best=null,distance=Infinity;
 for(let i=0;i<nav.air.length;i++){
  if(!nav.air[i]||nav.regions?.[i]===1)continue;
  const x=nav.origin[0]+(i%nav.width+.5)*nav.resolution,y=nav.origin[1]+(Math.floor(i/nav.width)+.5)*nav.resolution;
  if(!monitoringPosition(nav,x,y))continue;
  const d=Math.hypot(x-node.x,y-node.y);
  if(d<distance){distance=d;best={...node,x,y,z:floorAt(nav,x,y)};}
 }
 if(!best)throw Error('隧道内没有可用的节点位置');
 return best;
}

export function segmentInMonitoringArea(nav,a,b){
 const count=Math.max(1,Math.ceil(Math.hypot(a.x-b.x,a.y-b.y)/(nav.resolution/3)));
 for(let j=0;j<=count;j++)if(!monitoringPosition(nav,a.x+(b.x-a.x)*j/count,a.y+(b.y-a.y)*j/count))return false;
 return true;
}

class Queue{
 constructor(){this.items=[];}
 push(value){let i=this.items.length;this.items.push(value);while(i){const p=(i-1)>>1;if(this.items[p].score<=value.score)break;this.items[i]=this.items[p];i=p;}this.items[i]=value;}
 pop(){const result=this.items[0],last=this.items.pop();if(this.items.length){let i=0;while(i*2+1<this.items.length){let j=i*2+1;if(j+1<this.items.length&&this.items[j+1].score<this.items[j].score)j++;if(this.items[j].score>=last.score)break;this.items[i]=this.items[j];i=j;}this.items[i]=last;}return result;}
 get length(){return this.items.length;}
}

// Seeded geodesic growth: every owned hex has an owned path to its sensor.
// Cells are never stolen by a second owner, so overlap cannot create islands.
export function buildMonitoringCoverage(nav,nodes,{radius=HEX_RADIUS}={}){
 const lattice=new Map(),result=new Map(nodes.map(n=>[n.id,[]])),owners=new Map(),queue=new Queue();
 const [ox,oy]=nav.origin,xmax=ox+nav.width*nav.resolution,ymax=oy+nav.height*nav.resolution;
 const key=(k,q)=>k+':'+q;
 for(let k=Math.floor(ox/(1.5*radius));k<=Math.ceil(xmax/(1.5*radius));k++){
  for(let q=Math.floor(oy/(Math.sqrt(3)*radius)-k/2);q<=Math.ceil(ymax/(Math.sqrt(3)*radius)-k/2);q++){
   const x=1.5*radius*k,y=Math.sqrt(3)*radius*(q+k/2);
   if(!monitoringPosition(nav,x,y))continue;
   // Protect the entire footprint, not just the centre of a boundary hex.
   if(Array.from({length:6},(_,i)=>i*Math.PI/3).some(a=>!monitoringPosition(nav,x+radius*Math.cos(a),y+radius*Math.sin(a))))continue;
   lattice.set(key(k,q),{k,q,key:key(k,q),x,y,z:floorAt(nav,x,y)+.018});
  }
 }
 const active=nodes.filter(n=>n.enabled).sort((a,b)=>a.id-b.id),seeds=new Map();
 for(const n of active){
  let seed=null,distance=Infinity;
  for(const c of lattice.values()){
   const d=Math.hypot(c.x-n.x,c.y-n.y);
   if(d<=n.radius&&d<distance&&!seeds.has(c.key)&&segmentInMonitoringArea(nav,n,c)){seed=c;distance=d;}
  }
  if(seed){seeds.set(seed.key,n.id);queue.push({cell:seed,id:n.id,radius:n.radius,distance,score:distance/n.radius,parent:null});}
 }
 while(queue.length){
  const entry=queue.pop(),c=entry.cell;
  if(owners.has(c.key)||(seeds.has(c.key)&&seeds.get(c.key)!==entry.id))continue;
  const value={...c,id:entry.id,parent:entry.parent,distance:entry.distance,w:Math.max(0,1-entry.score)**1.35};
  owners.set(c.key,value);result.get(entry.id).push(value);
  const distance=entry.distance+Math.sqrt(3)*radius;
  if(distance>entry.radius+1e-9)continue;
  for(const [dk,dq]of HEX_NEIGHBORS){
   const next=lattice.get(key(c.k+dk,c.q+dq));
   if(next&&!owners.has(next.key)&&segmentInMonitoringArea(nav,c,next))queue.push({cell:next,id:entry.id,radius:entry.radius,distance,score:distance/entry.radius,parent:c.key});
  }
 }
 return result;
}

export const sensorVisible=(node,enabled,type)=>!enabled||type==='all'||node.type===type;
export function sensorRisk(node,{live=false,connected=true}={}){
 if(!node.enabled||node.isInspectionTarget||(live&&(!connected||!node.known)))return null;
 if(node.validation_only&&!node.dataset)return null;
 if(node.dataset&&!node.dataset.known)return null;
 return Number.isFinite(node.risk)?Math.max(0,Math.min(1,node.risk)):null;
}
