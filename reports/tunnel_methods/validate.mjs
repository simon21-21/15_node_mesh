import {readFileSync,writeFileSync} from 'node:fs';
import {buildGeodesicContext,evaluateGeodesicGpField,computeNetworkSynergy} from '../../cave_monitor/dist/spatial-synergy.js';
import {buildMonitoringCoverage} from '../../cave_monitor/dist/monitoring-field.js';
const read=p=>JSON.parse(readFileSync(new URL('../../cave_monitor/dist/assets/'+p,import.meta.url)));
const nav=read('navigation.json'), fixed=read('Dataset0/manifest.json').fixed_ids;
const nodes=read('map-meta.json').nodes.filter(n=>fixed.includes(n.id));
const frames=[1,2,3,4].flatMap(d=>read('Dataset0/day-'+d+'.json'));
const contexts=[.5,.75,1,1.25,1.5,2].map(scale=>buildGeodesicContext(nav,nodes,{scale}));
const ctx=contexts[2],coverage=buildMonitoringCoverage(nav,nodes.map(n=>({...n,radius:4})));
function observations(frame){
 const raw=nodes.map(n=>({...n,dataset:frame.nodes.find(r=>r.node_id===n.id)}))
  .filter(n=>n.dataset?.known).map(n=>({...n,risk:n.dataset.risk}));
 const {nodeFusion}=computeNetworkSynergy(ctx,raw,n=>n.risk);
 return raw.map(n=>{
  const f=nodeFusion.get(n.id);
  return {...n,effectiveRisk:f.effectiveRisk,dstUncertainty:f.dstUncertainty};
 });
}
const scores={},cases=frames.map(observations);
for(const [day,rows] of [['D1-2',cases.slice(0,576)],['D3-4',cases.slice(576)]]){
 const totals={};
 function record(key,truth,pred){
  const t=totals[key]??={n:0,abs:0,sq:0,high:0,highAbs:0};
  t.n++;t.abs+=Math.abs(pred-truth);t.sq+=(pred-truth)**2;
  if(truth>=.35){t.high++;t.highAbs+=Math.abs(pred-truth);}
 }
 for(const obs of rows)for(const target of obs){
  const rest=obs.filter(v=>v.id!==target.id);
  if(!rest.length)continue;
  const dist=v=>ctx.pairDist.get(target.id+':'+v.id);
  rest.sort((a,b)=>dist(a)-dist(b));
  const truth=target.effectiveRisk;
  record('prior',truth,.06);
  record('nearest',truth,rest[0].effectiveRisk);
  for(const g of contexts){
   const seed=g.nodeSeed.get(target.id);
   // Only geometry of the held-out site is retained. No score or uncertainty is passed.
   const queries=new Map([[rest[0].id,[{key:seed.key,distance:0}]]]);
   const prediction=evaluateGeodesicGpField(g,rest,queries).cellResults.get(seed.key);
   record('scale'+g.scale,truth,prediction.mean);
  }
 }
 scores[day]=Object.fromEntries(Object.entries(totals).map(([k,v])=>[k,{n:v.n,mae:v.abs/v.n,rmse:Math.sqrt(v.sq/v.n),high:v.high,highMae:v.highAbs/v.high}]));
 console.table(scores[day]);
}
const ix=frames.findIndex(f=>f.time_s===174600);
const selected=contexts.reduce((a,b)=>scores['D1-2']['scale'+b.scale].rmse<scores['D1-2']['scale'+a.scale].rmse?b:a);
const result=evaluateGeodesicGpField(selected,cases[ix],coverage);
const cells=[...coverage].flatMap(([id,owned])=>owned.map(c=>({id,...result.cellResults.get(c.key)}))).filter(c=>c.key);
const counts=[.1,.2,.3].map(t=>cells.filter(c=>c.rhoInfo>=t).length);
const data={scale:selected.scale,time:frames[ix].time_s,sites:cases[ix].map(n=>[n.id,n.x,n.y,n.effectiveRisk]),counts,cells,scores,stats:Object.fromEntries(result.nodeStats)};
console.log(cells.length,counts,data.stats[7]);
writeFileSync(new URL('spatial.json',import.meta.url),JSON.stringify(data,null,1)+'\n');
writeFileSync(new URL('../../cave_monitor/dist/assets/dataset-scale.json',import.meta.url),JSON.stringify({scale:selected.scale,selection:'Dataset0 D1-2 leave-one-site-out RMSE'})+'\n');
