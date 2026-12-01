import fs from 'node:fs';
import assert from 'node:assert/strict';
import {floorAt} from '../dist/navigation.js';
import {traveledAt,scheduleRobot,routeCoverage,COVERAGE_LAYOUT} from '../dist/coverage-demo.js';
const read=p=>JSON.parse(fs.readFileSync(new URL('../dist/assets/'+p,import.meta.url)));
const nav=read('navigation.json'),profile=read('coverage-inspections.json');let checked=0;
for(const clip of profile.clips){
 assert(clip.coverage_demo&&clip.targets.filter(t=>t.risk>=.45).length===5);
 const ids=clip.route.robots.flatMap(r=>r.targets);assert.equal(ids.length,12);assert.equal(new Set(ids).size,12);
 for(const robot of clip.route.robots){
  assert(robot.path.length>1&&robot.targets.length===6&&!robot.unreachable.length);assert.deepEqual(robot.targets,COVERAGE_LAYOUT.assignments[robot.name]);assert(robot.name==='uav'?robot.path[0].y<0:robot.path[0].y>2,'UAV uses lower entrance; UGV uses upper entrance');
  assert(robot.path[0].x<-2.4,'all platform starts at left cave mouth');
  assert(Math.hypot(robot.path[0].x-clip.starts[robot.name].x,robot.path[0].y-clip.starts[robot.name].y)<.01);
  const mask=robot.name==='uav'?nav.air:nav.ground;
  for(let i=1;i<robot.path.length;i++){
   const a=robot.path[i-1],b=robot.path[i],steps=Math.max(1,Math.ceil(Math.hypot(a.x-b.x,a.y-b.y)/nav.resolution*8));
   for(let j=0;j<=steps;j++){
    const t=j/steps,x=a.x+(b.x-a.x)*t,y=a.y+(b.y-a.y)*t,z=a.z+(b.z-a.z)*t,ix=Math.floor((x-nav.origin[0])/nav.resolution),iy=Math.floor((y-nav.origin[1])/nav.resolution),cell=iy*nav.width+ix;
    assert(mask[cell]&&nav.regions[cell]===0,'continuous route must stay in U corridor and outside partition');if(robot.name==='uav')assert(z-floorAt(nav,x,y)<=1.5+1e-8);
   }checked++;
  }
  for(const v of scheduleRobot(robot,clip.start_s))if(v.hold_s){const elapsed=v.arrival_s-clip.start_s;assert(Math.abs(traveledAt(robot,elapsed+10)-v.distance)<1e-6,'robot holds at reference point while observing');const event=clip.feedback.find(e=>e.nodeId===v.id);assert(event&&Math.abs(event.time_s-v.complete_s)<1e-6);}
 }
 assert(routeCoverage(nav,clip.route).fraction>=.9);
 assert(clip.feedback.every(e=>e.simulated&&!e.accepted&&!e.reference_available),'visual-only coverage evidence must not calibrate real fixed sensors');
}
console.log({clips:profile.clips.length,segments_checked:checked,default_coverage:profile.clips[0].coverage.fraction});
console.log('PASS: left-mouth entry, upper/lower arms and bend, unique task assignment, 1x travel/stop schedule, collision/AGL constraints, arrival evidence and metrology gate');
