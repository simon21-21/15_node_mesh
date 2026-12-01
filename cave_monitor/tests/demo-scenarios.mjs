import fs from 'node:fs';
import assert from 'node:assert/strict';
import {DEMOS,riskAt,startsFor} from '../dist/scenarios.js';
import {floorAt,inside} from '../dist/navigation.js';
import {coveragePoints,coverageGoals,routeCoverage,COVERAGE_LAYOUT} from '../dist/coverage-demo.js';
import {plan} from '../dist/planner-worker.js';
const nav=JSON.parse(fs.readFileSync(new URL('../dist/assets/navigation.json',import.meta.url))),meta=JSON.parse(fs.readFileSync(new URL('../dist/assets/map-meta.json',import.meta.url)));
const cross=(a,b,c,d)=>{const v=(p,q,r)=>(q.x-p.x)*(r[1]-p.y)-(q.y-p.y)*(r[0]-p.x),u=(p,q,r)=>(q[0]-p[0])*(r.y-p[1])-(q[1]-p[1])*(r.x-p[0]);return v(a,b,c)*v(a,b,d)<-1e-10&&u(c,d,a)*u(c,d,b)<-1e-10};
const report=[];
for(const demo of DEMOS){
 const nodes=[...meta.nodes,...coveragePoints(nav)].map(n=>({...n,initialRisk:n.initialRisk??n.risk})),crossings=[];
 assert(nodes.every(n=>riskAt(demo,n,0)<.45));
 for(const target of demo.targets){
  const node=nodes.find(n=>n.id===target.id);let crossing;
  for(let t=0;t<14;t+=.01)if(riskAt(demo,node,t)>=.45){crossing=t;break}
  assert(Number.isFinite(crossing));crossings.push(crossing);
 }
 assert(Math.max(...crossings)-Math.min(...crossings)<2,'risk thresholds must be reached within two seconds');
 const starts=startsFor(nav,demo);assert(Object.values(starts).every(p=>p.x<-2.4),'both robots start at the left cave mouth');
 for(const algorithm of ['theta','rrt','bit']){
  const result=plan({id:1,algorithm,navigation:nav,nodes:coverageGoals(meta.nodes,coveragePoints(nav),id=>riskAt(demo,nodes.find(n=>n.id===id),14)),coverage:true,starts,seed:demo.seed});
  const targets=result.robots.flatMap(r=>r.targets);
  assert.equal(new Set(targets).size,Object.values(COVERAGE_LAYOUT.assignments).flat().length,'each target visited exactly once');
  assert.equal(targets.length,Object.values(COVERAGE_LAYOUT.assignments).flat().length);assert(result.robots.every(r=>!r.unreachable.length));
  for(const robot of result.robots){
   assert(robot.targets.length>0,'both platforms must take part');assert.equal(robot.visits.length,robot.targets.length);
   assert(robot.path.length>0);assert(Math.hypot(robot.path[0].x-starts[robot.name].x,robot.path[0].y-starts[robot.name].y)<.01,'route begins at its independent start');
   const mask=robot.name==='uav'?nav.air:nav.ground;
   for(let i=0;i<robot.path.length;i++){
    const p=robot.path[i],agl=p.z-floorAt(nav,p.x,p.y);assert(agl>=0);
    if(robot.name==='uav')assert(agl<=1.5+1e-8,'UAV altitude must never exceed 1.5 m AGL');
    if(!i)continue;const a=robot.path[i-1],b=p;
    for(let j=1;j<nav.site.partition_wall.length;j++)assert(!cross(a,b,nav.site.partition_wall[j-1],nav.site.partition_wall[j]),'cannot cross partition at any altitude');
    const steps=Math.max(1,Math.ceil(Math.hypot(b.x-a.x,b.y-a.y)/nav.resolution*8));
    for(let k=0;k<=steps;k++){
     const t=k/steps,x=a.x+(b.x-a.x)*t,y=a.y+(b.y-a.y)*t,z=a.z+(b.z-a.z)*t,ix=Math.floor((x-nav.origin[0])/nav.resolution),iy=Math.floor((y-nav.origin[1])/nav.resolution);
     assert(mask[iy*nav.width+ix],'entire route must remain in the permitted footprint');assert.equal(nav.regions[iy*nav.width+ix],0,'demo must cover U corridor, not the central area');
     if(robot.name==='uav')assert(z-floorAt(nav,x,y)<=1.5+1e-8);
    }
   }
   if(demo.id==='opposite'&&robot.name==='uav')assert(robot.path.some(p=>p.x<3.1),'outer-to-inner route must detour to west mouth');
  }
  const coverage=routeCoverage(nav,result);assert(coverage.fraction>=.9,'union of paths must cover >=90% of U corridor within the declared 1.5 m distance');report.push({demo:demo.id,coverage,algorithm,ms:+result.ms.toFixed(1),crossings:crossings.map(t=>+t.toFixed(2)),robots:result.robots.map(r=>({name:r.name,length:+r.length.toFixed(2),targets:r.targets,fallbacks:r.fallbacks}))});
 }
}
const evidence=JSON.parse(fs.readFileSync(new URL('../dist/assets/evidence.json',import.meta.url)));
assert(evidence.every(e=>e.simulated&&e.defect&&e.confidence>0&&e.confidence<1&&e.annotation.box.length===4));
const app=fs.readFileSync(new URL('../dist/app.js',import.meta.url),'utf8');assert(!app.includes('PlaneGeometry'),'no ground image planes');
fs.writeFileSync(new URL('../demo-validation.json',import.meta.url),JSON.stringify(report,null,2));
console.log(JSON.stringify(report,null,2));console.log('PASS: 3 demos x 3 planners, near-simultaneous risk onset, independent starts, full-height walls, continuous AGL ceiling, task arrivals, illustrative metadata');
