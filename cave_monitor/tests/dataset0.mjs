import assert from 'node:assert/strict';
import fs from 'node:fs';
import {floorAt,inside} from '../dist/navigation.js';
import {DatasetReplay} from '../dist/dataset0.js';
const read=name=>JSON.parse(fs.readFileSync(new URL('../dist/assets/'+name,import.meta.url)));
const nav=read('navigation.json'),missions=read('Dataset0/missions.json'),feedback=read('Dataset0/feedback.json');
let segments=0;
for(const mission of missions){
 const targets=mission.route.robots.flatMap(r=>r.targets);assert.equal(new Set(targets).size,targets.length);assert(targets.every(id=>![6,9,15].includes(id)));
 for(const robot of mission.route.robots){
  assert(!robot.unreachable.length);const mask=robot.name==='uav'?nav.air:nav.ground;
  for(let j=1;j<robot.path.length;j++){
   const a=robot.path[j-1],b=robot.path[j],steps=Math.max(1,Math.ceil(Math.hypot(b.x-a.x,b.y-a.y)/nav.resolution*8));
   for(let k=0;k<=steps;k++){const t=k/steps,x=a.x+(b.x-a.x)*t,y=a.y+(b.y-a.y)*t,z=a.z+(b.z-a.z)*t,ix=Math.floor((x-nav.origin[0])/nav.resolution),iy=Math.floor((y-nav.origin[1])/nav.resolution);assert(mask[iy*nav.width+ix],'route footprint');if(robot.name==='uav')assert(z-floorAt(nav,x,y)<=1.5+1e-8,'continuous 1.5 m ceiling');}
   segments++;
  }
 }
}
for(const e of feedback){const m=missions.find(m=>m.id===e.mission_id),r=m.route.robots.find(r=>r.name===e.robot),v=r.visits.find(v=>v.id===e.nodeId);assert(v);assert(Math.abs(e.time_s-(m.start_s+v.distance/(e.robot==='uav'?1:.7)+20))<.011,'causal travel then dwell');if(e.accepted){assert(e.reference_available&&e.confidence>=.9&&e.nis<=25);assert(['deg','mm'].includes(e.reference_unit));}}
// Exercise actual replay controller with a minimal DOM; no browser rendering claimed.
const elements=new Map();function element(id){if(!elements.has(id))elements.set(id,{textContent:'',value:0,style:{},checked:false,classList:{toggle(){}},getContext:()=>({clearRect(){},beginPath(){},moveTo(){},lineTo(){},stroke(){}}),width:520,height:130});return elements.get(id);}
globalThis.document={getElementById:element,querySelectorAll:()=>[],querySelector:()=>({dataset:{id:'4'}})};
globalThis.fetch=async path=>({ok:true,json:async()=>JSON.parse(fs.readFileSync(new URL('../dist/'+path,import.meta.url)))});
let seen=[],routes=[],frame;
const replay=new DatasetReplay({onFrame:f=>frame=f,onReset:()=>{seen=[];routes=[]},onEvidence:e=>seen.push(e),onRoute:m=>routes.push(m),onStatus(){}});
await replay.load();replay.enter();assert.equal(seen.length,0);assert.equal(routes.length,0);assert.equal(frame.time_s,0);
replay.seek(172800);assert.equal(frame.stage,2);assert(seen.every(e=>e.time_s<=172800));assert(routes.every(m=>m.start_s<=172800));
replay.seek(0);assert.equal(seen.length,0);assert.equal(routes.length,0);
replay.seek(345300);assert.equal(frame.stage,3);assert.equal(seen.length,feedback.filter(e=>e.time_s<=345300).length);
const html=fs.readFileSync(new URL('../dist/index.html',import.meta.url),'utf8'),app=fs.readFileSync(new URL('../dist/app.js',import.meta.url),'utf8');assert(html.includes('value="dataset"'));assert(app.includes("s.mode==='dataset'"));assert(!app.includes('ground_truth.csv'));
const report={missions:missions.length,segments_checked:segments,feedback_events:feedback.length,replay:'past/future/rewind checked',constraints:'same blocked footprint for both platforms; terrain following <=1.5 m'};
fs.writeFileSync(new URL('../data/Dataset0/routes-validation.json',import.meta.url),JSON.stringify(report,null,2));console.log(report);console.log('PASS: all recorded missions, causal references, hidden validation points, replay seek and DOM source wiring');
