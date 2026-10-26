import fs from 'node:fs';
import assert from 'node:assert/strict';
globalThis.self={};
const {plan}=await import('../dist/planner-worker.js');
const nav=JSON.parse(fs.readFileSync(new URL('../dist/assets/navigation.json',import.meta.url)));
const meta=JSON.parse(fs.readFileSync(new URL('../dist/assets/map-meta.json',import.meta.url)));
const nodes=meta.nodes.map(n=>({...n,risk:[3,6,10,14].includes(n.id)?.88:.06}));
const reports=[];
for(const algorithm of ['theta','rrt','bit']){
 const r=plan({id:1,algorithm,navigation:nav,nodes,starts:{uav:nodes[3],ugv:nodes[3]},seed:37});
 const visited=r.robots.flatMap(x=>x.targets);
 assert.equal(new Set(visited).size,visited.length);
 assert.equal(visited.length,4,'all demo targets must be reachable');
 for(const robot of r.robots){
  const mask=robot.name==='uav'?nav.air:nav.ground;
  for(let i=1;i<robot.path.length;i++){
   let a=robot.path[i-1],b=robot.path[i],steps=Math.ceil(Math.hypot(b.x-a.x,b.y-a.y)/nav.resolution*5);
   for(let j=0;j<=steps;j++){
    let t=steps?j/steps:0,x=Math.floor((a.x+(b.x-a.x)*t-nav.origin[0])/nav.resolution),y=Math.floor((a.y+(b.y-a.y)*t-nav.origin[1])/nav.resolution);
    assert(mask[y*nav.width+x],'every emitted path segment must be free');
   }
  }
  assert(robot.length>=0);
 }
 reports.push({algorithm,ms:r.ms,robots:r.robots.map(r=>({name:r.name,targets:r.targets,length:r.length,fallbacks:r.fallbacks,expanded:r.expanded}))});
}
const empty=plan({id:2,algorithm:'theta',navigation:nav,nodes:nodes.map(n=>({...n,risk:0})),starts:{uav:nodes[3],ugv:nodes[3]}});
assert(empty.robots.every(r=>!r.path.length));
fs.writeFileSync(new URL('../planner-validation.json',import.meta.url),JSON.stringify(reports,null,2));
console.log(JSON.stringify(reports,null,2));console.log('PASS: target coverage, unique assignment, collision checking, empty baseline');
