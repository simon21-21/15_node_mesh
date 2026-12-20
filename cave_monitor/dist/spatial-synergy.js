// Graph process convolution, evidence fusion and exact attribution.
import {HEX_NEIGHBORS,HEX_RADIUS,monitoringPosition,segmentInMonitoringArea} from './monitoring-field.js';
import {floorAt} from './navigation.js';

export const SENSOR_KERNEL_PARAMS={
 distance:{ell:1.90,noiseStd:0.08,priorMean:0.06,mechanism:'弹性波与衬砌收敛场',modalities:['vibration','distance']},
 inclination:{ell:1.75,noiseStd:0.08,priorMean:0.06,mechanism:'支护节段倾覆应力场',modalities:['vibration','inclination']},
 environment:{ell:2.40,noiseStd:0.11,priorMean:0.05,mechanism:'洞室微气候扩散场',modalities:['vibration','environment','water']},
 temperature:{ell:2.60,noiseStd:0.12,priorMean:0.05,mechanism:'热湿对流扩散场',modalities:['vibration','environment']},
 water:{ell:1.35,noiseStd:0.07,priorMean:0.06,mechanism:'局域裂隙渗漏场',modalities:['vibration','distance','water']},
 inspection:{ell:1.40,noiseStd:0.10,priorMean:0.06,mechanism:'视觉核验参考区',modalities:['vision']}
};

export const MODALITY_LABELS={
 vibration:'振动 WTVB02',
 distance:'位移 SGF',
 inclination:'倾角 HWT901B',
 water:'水浸 FST-2113A',
 environment:'温湿度 FST-2001',
 vision:'空地视觉 TPSegFormer',
 fault:'链路/缺测'
};

const MODALITY_RELIABILITY={vibration:0.82,distance:0.88,inclination:0.88,water:0.85,environment:0.68,vision:0.92,fault:0.86};
const MODALITY_BETA_NEG={vibration:0.45,distance:0.48,inclination:0.48,water:0.35,environment:0.30,vision:0.65,fault:0.25};
const PHYSICAL_COUPLING={
 'vibration:distance':0.90,'vibration:inclination':0.85,'distance:inclination':0.92,
 'water:distance':0.82,'water:inclination':0.82,'water:vibration':0.72,
 'vision:vibration':0.95,'vision:distance':0.95,'vision:inclination':0.95,
 'vision:water':0.78,'vision:environment':0.55,'environment:water':0.74,
 'environment:vibration':0.38,'environment:distance':0.40,'environment:inclination':0.40
};
const COUPLING_NAMES={
 'distance:water':'渗漏软化 ↔ 围岩位移',
 'inclination:water':'渗漏软化 ↔ 支护倾角',
 'distance:inclination':'收敛位移 ↔ 节段倾覆',
 'distance:vibration':'振动激励 ↔ 裂隙位移',
 'inclination:vibration':'振动激励 ↔ 支护倾角',
 'vibration:water':'水力扰动 ↔ 局部微震',
 'environment:water':'高湿凝结 ↔ 局部渗水',
 'distance:vision':'视觉裂缝 ↔ 位移互证',
 'inclination:vision':'视觉裂缝 ↔ 倾角互证',
 'vibration:vision':'视觉剥落 ↔ 振动互证'
};

const SQRT3=Math.sqrt(3);
const clamp=(v,lo,hi)=>Math.max(lo,Math.min(hi,v));

export function couplingWeight(a,b){
 if(a===b)return 0.85;
 return PHYSICAL_COUPLING[a+':'+b]??PHYSICAL_COUPLING[b+':'+a]??0.50;
}

export function couplingDescription(a,b){
 const k1=a<b?(a+':'+b):(b+':'+a);
 return COUPLING_NAMES[k1]||'跨模态结构耦合';
}

export function matern32(dist,ell){
 if(!Number.isFinite(dist)||dist<0)return 0;
 const s=(SQRT3*dist)/Math.max(0.2,ell);
 return (1+s)*Math.exp(-s);
}

class MinHeap{
 constructor(){this.a=[];}
 push(item){let i=this.a.length;this.a.push(item);while(i){const p=(i-1)>>1;if(this.a[p].d<=item.d)break;this.a[i]=this.a[p];i=p;}this.a[i]=item;}
 pop(){const top=this.a[0],last=this.a.pop();if(this.a.length){let i=0;while(i*2+1<this.a.length){let j=i*2+1;if(j+1<this.a.length&&this.a[j+1].d<this.a[j].d)j++;if(this.a[j].d>=last.d)break;this.a[i]=this.a[j];i=j;}this.a[i]=last;}return top;}
 get length(){return this.a.length;}
}

/** Solve symmetric positive-definite linear system A x = b via Cholesky decomposition. */
function solveSPD(A,b){
 const n=A.length;
 const L=Array.from({length:n},()=>new Float64Array(n));
 for(let i=0;i<n;i++){
  for(let j=0;j<=i;j++){
   let sum=A[i][j];
   for(let k=0;k<j;k++)sum-=L[i][k]*L[j][k];
   if(i===j){if(!(sum>0))throw Error("Non-positive GP pivot");L[i][j]=Math.sqrt(sum);}
   else L[i][j]=sum/L[j][j];
  }
 }
 const y=new Float64Array(n);
 for(let i=0;i<n;i++){
  let sum=b[i];
  for(let k=0;k<i;k++)sum-=L[i][k]*y[k];
  y[i]=sum/L[i][i];
 }
 const x=new Float64Array(n);
 for(let i=n-1;i>=0;i--){
  let sum=y[i];
  for(let k=i+1;k<n;k++)sum-=L[k][i]*x[k];
  x[i]=sum/L[i][i];
 }
 return {x,L};
}

function forwardSub(L,v){
 const n=L.length,y=new Float64Array(n);
 for(let i=0;i<n;i++){
  let sum=v[i];
  for(let k=0;k<i;k++)sum-=L[i][k]*y[k];
  y[i]=sum/L[i][i];
 }
 return y;
}

/**
 * Precompute geodesic shortest-path distances along the U-tunnel hex manifold
 * (strictly respecting central partition wall & obstacles) for all enabled nodes.
 */
export function buildGeodesicContext(nav,nodes,{radius=HEX_RADIUS,maxDist=9.5,scale=1}={}){
 const lattice=new Map();
 const [ox,oy]=nav.origin,xmax=ox+nav.width*nav.resolution,ymax=oy+nav.height*nav.resolution;
 const key=(k,q)=>k+':'+q;
 const stepLen=SQRT3*radius;
 for(let k=Math.floor(ox/(1.5*radius));k<=Math.ceil(xmax/(1.5*radius));k++){
  for(let q=Math.floor(oy/(SQRT3*radius)-k/2);q<=Math.ceil(ymax/(SQRT3*radius)-k/2);q++){
   const x=1.5*radius*k,y=SQRT3*radius*(q+k/2);
   if(!monitoringPosition(nav,x,y))continue;
   if(Array.from({length:6},(_,i)=>i*Math.PI/3).some(a=>!monitoringPosition(nav,x+radius*Math.cos(a),y+radius*Math.sin(a))))continue;
   lattice.set(key(k,q),{k,q,key:key(k,q),x,y,z:floorAt(nav,x,y)+0.018,neighbors:[]});
  }
 }
 for(const c of lattice.values()){
  for(const [dk,dq]of HEX_NEIGHBORS){
   const nb=lattice.get(key(c.k+dk,c.q+dq));
   if(nb&&segmentInMonitoringArea(nav,c,nb))c.neighbors.push(nb);
  }
 }
 const active=nodes.filter(n=>n.enabled&&!n.isInspectionTarget).sort((a,b)=>a.id-b.id);
 const nodeCellDist=new Map();
 const nodeSeed=new Map();
 for(const n of active){
  let seed=null,bestD=Infinity;
  for(const c of lattice.values()){
   const d=Math.hypot(c.x-n.x,c.y-n.y);
   if(d<bestD&&segmentInMonitoringArea(nav,n,c)){bestD=d;seed=c;}
  }
  const dists=new Map();
  if(seed){
   nodeSeed.set(n.id,seed);
   const pq=new MinHeap();
   dists.set(seed.key,bestD);
   pq.push({c:seed,d:bestD});
   while(pq.length){
    const {c,d}=pq.pop();
    if(d>(dists.get(c.key)??Infinity)+1e-9)continue;
    if(d>maxDist)continue;
    for(const nb of c.neighbors){
     const nd=d+stepLen;
     if(nd<=(maxDist+1e-9)&&nd<(dists.get(nb.key)??Infinity)){
      dists.set(nb.key,nd);
      pq.push({c:nb,d:nd});
     }
    }
   }
  }
  nodeCellDist.set(n.id,dists);
 }
 // Pairwise node-to-node geodesic distances along tunnel manifold
 const pairDist=new Map();
 for(let i=0;i<active.length;i++){
  const ni=active[i],di=nodeCellDist.get(ni.id);
  for(let j=i+1;j<active.length;j++){
   const nj=active[j],sj=nodeSeed.get(nj.id);
   const d=sj&&di?.has(sj.key)?di.get(sj.key)+nodeCellDist.get(nj.id).get(sj.key):Infinity;
   pairDist.set(ni.id+':'+nj.id,d);
   pairDist.set(nj.id+':'+ni.id,d);
  }
 }
 const rows=new Map(),gram=new Map();
 for(const n of active)if(nodeSeed.has(n.id))rows.set(n.id,footprint(nodeSeed.get(n.id),scale*params(n).ell,stepLen));
 for(const [id,row] of rows)gram.set(id,new Map([...rows].map(([j,r])=>[j,overlap(row,r)])));
 return {lattice,active,nodeCellDist,pairDist,stepLen,rows,gram,nodeSeed,scale,cache:new Map()};
}

// Graph process convolution: each row is a normalized footprint on the same
// white-noise lattice. All node/cell covariance blocks are Gram matrices.
function footprint(seed,ell,step){
 const distance=new Map([[seed,0]]),queue=[seed],row=new Map();
 let norm=0;
 for(let i=0;i<queue.length;i++){
  const cell=queue[i],d=distance.get(cell);
  const value=Math.exp(-1.6*(d/ell)**2);
  row.set(cell,value);norm+=value*value;
  if(d+step<=3*ell)for(const nb of cell.neighbors){
   if(!distance.has(nb)){distance.set(nb,d+step);queue.push(nb);}
  }
 }
 for(const [cell,v] of row)row.set(cell,v/Math.sqrt(norm));
 return row;
}

function overlap(a,b){
 if(a.size>b.size)return overlap(b,a);
 let sum=0;
 for(const [cell,value] of a)sum+=value*(b.get(cell)||0);
 return sum;
}

const params=n=>SENSOR_KERNEL_PARAMS[n.type]||SENSOR_KERNEL_PARAMS.distance;
function cellCovariance(ctx,key){
 if(!ctx.cache.has(key)){
  let sum=0,mass=0;
  for(const n of ctx.active){
   const d=ctx.nodeCellDist.get(n.id).get(key)??Infinity;
   const w=matern32(d,ctx.scale*params(n).ell);
   mass+=w;sum+=w*params(n).ell;
  }
  const row=footprint(ctx.lattice.get(key),mass?ctx.scale*sum/mass:1.9,ctx.stepLen);
  ctx.cache.set(key,new Map([...ctx.rows].map(([id,r])=>[id,overlap(row,r)])));
 }
 return ctx.cache.get(key);
}

export function evaluateGeodesicGpField(ctx,nodes,nodeCellsMap,{priorMean=0.06,tauCov=0.2}={}){
 const valid=nodes.filter(n=>n.enabled&&ctx.rows.has(n.id)&&Number.isFinite(n.effectiveRisk??n.risk));
 const cellResults=new Map(),nodeStats=new Map();
 if(!valid.length)return {cellResults,nodeStats};
 const K=valid.map((n,i)=>valid.map((m,j)=>i===j
  ?1+params(n).noiseStd**2*(1+0.6*(n.dstUncertainty??1))
  :ctx.gram.get(n.id).get(m.id)));
 const {x:alpha,L}=solveSPD(K,valid.map(n=>(n.effectiveRisk??n.risk)-priorMean));
 for(const n of valid){
  const covered=[];
  for(const c of nodeCellsMap.get(n.id)||[]){
   if(!ctx.lattice.has(c.key))continue;
   const cov=cellCovariance(ctx,c.key),k=valid.map(v=>cov.get(v.id));
   const v=forwardSub(L,k);
   const reduction=v.reduce((sum,x)=>sum+x*x,0);
   if(reduction>1+1e-7)throw Error('Invalid posterior variance');
   const rhoInfo=Math.min(1,reduction);
   const rawMean=k.reduce((sum,x,i)=>sum+x*alpha[i],priorMean);
   const value={mean:clamp(rawMean,0,1),rawMean,std:Math.sqrt(1-rhoInfo),rhoInfo,
    covered:rhoInfo>=tauCov,distance:c.distance,key:c.key,x:c.x,y:c.y};
   cellResults.set(c.key,value);
   if(value.covered)covered.push(value);
  }
  const avg=k=>covered.length?covered.reduce((s,c)=>s+c[k],0)/covered.length:null;
  // Show the most different adjacent pair within one ownership region.
  let pair=null;
  const owned=new Set(covered.map(c=>c.key));
  for(const c of covered)for(const nb of ctx.lattice.get(c.key).neighbors){
   if(!owned.has(nb.key))continue;
   const other=cellResults.get(nb.key),delta=Math.abs(other.mean-c.mean);
   if(!pair||delta>pair.delta)pair={a:c,b:other,delta};
  }
  nodeStats.set(n.id,{...params(n),ell:params(n).ell*ctx.scale,cellCount:covered.length,adjacent:pair,
   effectiveRadius:Math.max(0,...covered.map(c=>c.distance)),
   meanRisk:avg('mean'),meanStd:avg('std'),meanInfoCoverage:avg('rhoInfo'),
   peakRisk:Math.max(0,...covered.map(c=>c.mean))});
 }
 return {cellResults,nodeStats};
}

// ============================================================================
// Part 2: Deng-Modified Dempster-Shafer Multi-Sensor Synergy Engine
// ============================================================================

function buildBpa(modality,risk,spatialWeight=1.0){
 const r=clamp(Number(risk)||0,0,1);
 const alpha=clamp((MODALITY_RELIABILITY[modality]??0.78)*clamp(spatialWeight,0,1),0,0.96);
 const beta=MODALITY_BETA_NEG[modality]??0.45;
 const mA=alpha*r,mN=alpha*beta*(1-r),mT=Math.max(0,1-mA-mN);
 return [mA,mN,mT];
}

function jousselmeDist(b1,b2){
 const da=b1[0]-b2[0],dn=b1[1]-b2[1],dt=b1[2]-b2[2];
 return Math.sqrt(Math.max(0,0.5*(da*da+dn*dn+dt*dt+da*dt+dn*dt)));
}

function dempsterPair(b1,b2){
 const k=b1[0]*b2[1]+b1[1]*b2[0];
 const den=Math.max(1e-6,1-k);
 let mA=(b1[0]*b2[0]+b1[0]*b2[2]+b1[2]*b2[0])/den;
 let mN=(b1[1]*b2[1]+b1[1]*b2[2]+b1[2]*b2[1])/den;
 let mT=(b1[2]*b2[2])/den;
 const s=mA+mN+mT||1;
 return {bpa:[mA/s,mN/s,mT/s],conflict:k};
}

function combine(entries,{alertThreshold=0.35}={}){
 // entries: [{modality, risk, spatialWeight, sourceNodeId}]
 const items=entries.filter(e=>Number.isFinite(e.risk)).map(e=>({
  ...e,
  risk:clamp(e.risk,0,1),
  bpa:buildBpa(e.modality,e.risk,e.spatialWeight??1.0)
 }));
 if(!items.length){
  return {dstBelief:0,dstPlausibility:1,dstUncertainty:1,dstConflict:0,maxBaseline:0,synergyGain:0,synergyState:'baseline',activeModalities:[],weights:{}};
 }
 const maxBaseline=Math.max(...items.map(x=>x.risk*(x.spatialWeight??1)));
 const activeModalities=[...new Set(items.filter(x=>x.risk*(x.spatialWeight??1)>=alertThreshold).map(x=>x.modality))];
 if(items.length===1){
  const b=items[0].bpa;
  const st=activeModalities.length?'single_modal':'baseline';
  return {dstBelief:+b[0].toFixed(4),dstPlausibility:+(1-b[1]).toFixed(4),dstUncertainty:+b[2].toFixed(4),dstConflict:0,maxBaseline:+maxBaseline.toFixed(4),synergyGain:+(b[0]-maxBaseline).toFixed(4),synergyState:st,activeModalities,weights:{[items[0].modality]:1}};
 }
 let activeConflict=0;
 const n=items.length,supports=new Array(n).fill(0),conflicts=[];
 for(let i=0;i<n;i++){
  for(let j=0;j<n;j++){
   if(i===j)continue;
   const d=jousselmeDist(items[i].bpa,items[j].bpa);
   const c=couplingWeight(items[i].modality,items[j].modality);
   supports[i]+=c*(1-d);
   if(j>i){
    const k=dempsterPair(items[i].bpa,items[j].bpa).conflict;
    conflicts.push(k);
    if(activeModalities.includes(items[i].modality)&&activeModalities.includes(items[j].modality))activeConflict=Math.max(activeConflict,k);
   }
  }
 }
 const tot=supports.reduce((a,v)=>a+v+0.05,0);
 const creds=supports.map(v=>(v+0.05)/tot);
 const maxCred=Math.max(...creds,1e-6);
 const discounted=items.map((it,idx)=>{
  const f=0.65+0.35*(creds[idx]/maxCred);
  const mA=it.bpa[0]*f,mN=it.bpa[1]*f;
  return [mA,mN,Math.max(0,1-mA-mN)];
 });
 let fused=discounted[0];
 for(let i=1;i<discounted.length;i++)fused=dempsterPair(fused,discounted[i]).bpa;
 const dstBelief=clamp(fused[0],0,1);
 const dstPlausibility=clamp(1-fused[1],dstBelief,1);
 const dstUncertainty=clamp(fused[2],0,1);
 const dstConflict=conflicts.length?Math.max(...conflicts):0;
 const synergyGain=dstBelief-maxBaseline;
 let synergyState='baseline';
 if(activeModalities.length>=2&&activeConflict>=.25)synergyState='discordant';
 else if(activeModalities.length>=2&&synergyGain<=0)synergyState='parallel';
 else if(activeModalities.includes('vision')&&activeModalities.length>=2)synergyState='visual_confirmed';
 else if(activeModalities.length>=2)synergyState='corroborated';
 else if(activeModalities.length===1)synergyState='single_modal';
 const weights={};
 items.forEach((it,idx)=>{weights[it.modality]=(weights[it.modality]||0)+creds[idx];});
 return {
  dstBelief:+dstBelief.toFixed(4),
  dstPlausibility:+dstPlausibility.toFixed(4),
  dstUncertainty:+dstUncertainty.toFixed(4),
  dstConflict:+dstConflict.toFixed(4),
  activeConflict:+activeConflict.toFixed(4),
  maxBaseline:+maxBaseline.toFixed(4),
  synergyGain:+synergyGain.toFixed(4),
  synergyState,
  activeModalities,
  weights
 };
}

// One observation per modality. A second copy is not independent evidence.
export function fuseModalitiesDST(entries,options={}){
 const unique=new Map();
 for(const e of entries){
  if(!Number.isFinite(e.risk)||!Object.hasOwn(MODALITY_RELIABILITY,e.modality)||e.modality==='fault')continue;
  const weight=clamp(e.spatialWeight??1,0,1)*clamp(e.quality??1,0,1);
  if(!(weight>0))continue;
  if(!unique.has(e.modality)||weight>unique.get(e.modality).spatialWeight)
   unique.set(e.modality,{...e,spatialWeight:weight});
 }
 const items=[...unique.values()],n=items.length;
 const result=combine(items,options),values=[0],shapley={};
 for(let mask=1;mask<(1<<n)-1;mask++){
  values[mask]=combine(items.filter((_,i)=>mask&(1<<i)),options).dstBelief;
 }
 values[(1<<n)-1]=result.dstBelief;
 const factorial=[1,1,2,6,24,120,720];
 items.forEach((e,i)=>{
  let total=0;
  for(let mask=0;mask<values.length;mask++){
   if(mask&(1<<i))continue;
   const count=mask.toString(2).replaceAll('0','').length;
   total+=(values[mask|(1<<i)]-values[mask])*factorial[count]*factorial[n-count-1]/factorial[n];
  }
  shapley[e.modality]=+total.toFixed(6);
 });
 return {...result,shapley};
}

export function extractNodeModalities(node,baseRisk){
 let scores=node.liveModalities;
 if(node.dataset){
  const {velocity,corrected,wet}=node.dataset;
  scores={};
  if(Number.isFinite(velocity))scores.vibration=(velocity-.18)/.67;
  if(Number.isFinite(corrected)&&['inclination','distance','water'].includes(node.type)){
   if(node.type==='inclination')scores.inclination=(Math.abs(corrected)-.15)/.95;
   else scores.distance=(Math.abs(corrected)-2)/12;
  }
  if(Number.isFinite(wet)&&['water','environment'].includes(node.type))scores.water=wet;
 }
 if(scores===undefined){
  // Explicit illustrative loading scenario. Never decompose live aggregate scores.
  const mods=params(node).modalities;
  scores=Object.fromEntries(mods.map(m=>[m,m==='vibration'?baseRisk*(['temperature','environment'].includes(node.type)?.32:.84):baseRisk]));
 }
 const out=Object.entries(scores||{}).filter(([m,r])=>Object.hasOwn(MODALITY_RELIABILITY,m)&&m!=='fault'&&Number.isFinite(r))
  .map(([modality,r])=>({modality,risk:clamp(r,0,1),sourceNodeId:node.id}));
 if(node.visualEvidence?.severity>0)out.push({modality:'vision',risk:node.visualEvidence.severity,sourceNodeId:node.id});
 return out;
}

// Neighbor evidence enters the field once through the GP. Arcs explain
// complementary observations, without feeding them back into local Bel.
export function computeNetworkSynergy(ctx,nodes,getRisk,{neighborCutoffM=5.2,synEll=2.6}={}){
 const nodeFusion=new Map(),synergyLinks=[];
 for(const n of nodes){
  if(!n.enabled||n.isInspectionTarget)continue;
  const r=getRisk(n);
  if(!Number.isFinite(r))continue;
  const modalities=extractNodeModalities(n,r),fused=fuseModalitiesDST(modalities);
  const confirmed=['corroborated','visual_confirmed'].includes(fused.synergyState);
  const physicalRisk=Math.max(fused.maxBaseline,confirmed?fused.dstBelief:0);
  const hasFault=Number.isFinite(n.liveModalities?.fault);
  nodeFusion.set(n.id,{...fused,modalities,partners:[],localMax:fused.maxBaseline,hasFault,
   fieldRisk:hasFault?(modalities.length?physicalRisk:NaN):Math.max(r,physicalRisk),
   effectiveRisk:Math.max(r,physicalRisk)});
 }
 for(const a of nodes)for(const b of nodes){
  if(a.id>=b.id)continue;
  const left=nodeFusion.get(a.id),right=nodeFusion.get(b.id);
  const distance=ctx.pairDist.get(a.id+':'+b.id)??Infinity;
  if(!left||!right||distance>neighborCutoffM)continue;
  let best=null;
  for(const x of left.modalities)for(const y of right.modalities){
   if(x.modality===y.modality||Math.min(x.risk,y.risk)<.35)continue;
   const coupling=couplingWeight(x.modality,y.modality);
   const strength=coupling*matern32(distance,synEll)*Math.min(x.risk,y.risk);
   if(strength>=.15&&strength>(best?.strength??0))
    best={strength,coupling,distance:+distance.toFixed(2),label:couplingDescription(x.modality,y.modality)};
  }
  if(!best)continue;
  left.partners.push({...best,id:b.id,name:b.name});
  right.partners.push({...best,id:a.id,name:a.name});
  synergyLinks.push({...best,from:a,to:b});
 }
 return {nodeFusion,synergyLinks};
}
