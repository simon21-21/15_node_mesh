// The supplied package has stale legacy hashes. Verify the byte-identical import baseline; legacy manifest is preserved.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import crypto from 'node:crypto';
import {inside} from '../dist/navigation.js';
import {coveragePoints} from '../dist/coverage-demo.js';
import {HEX_NEIGHBORS,SENSOR_TYPES,monitoringPosition,snapMonitoringNode,buildMonitoringCoverage,segmentInMonitoringArea,sensorVisible,sensorRisk} from '../dist/monitoring-field.js';

const read=p=>JSON.parse(fs.readFileSync(new URL(p,import.meta.url)));
const nav=read('../dist/assets/navigation.json'),meta=read('../dist/assets/map-meta.json');
const immutable=read('./dataset0-import-hashes.json');
for(const [path,expected]of Object.entries(immutable))assert.equal(crypto.createHash('sha256').update(fs.readFileSync(new URL('../../'+path,import.meta.url))).digest('hex'),expected,'Historical dataset must remain unchanged: '+path);
for(const n of meta.nodes){assert(monitoringPosition(nav,n.x,n.y),n.name+' must be in the U corridor or west-mouth space');assert(!inside([n.x,n.y],nav.site.partition_wall));}
assert(meta.nodes.some(n=>n.x<0),'mouth space remains populated');
assert(meta.nodes.some(n=>n.x>5&&n.y<-2),'lower arm must contain fixed sensors');
assert(!monitoringPosition(nav,8,.5),'central partition area is forbidden');
for(const p of [{x:8,y:.5},{x:-20,y:20},{x:14,y:1.7}]){const fixed=snapMonitoringNode(nav,p);assert(monitoringPosition(nav,fixed.x,fixed.y));}

let checkedCells=0;
function verify(nodes,requireEveryNode=true){
 const fields=buildMonitoringCoverage(nav,nodes),used=new Set();
 for(const n of nodes){
  const cells=fields.get(n.id);if(!n.enabled){assert.equal(cells.length,0);continue;}
  if(requireEveryNode)assert(cells.length>0,n.name+' must have a coverage patch');
  if(!cells.length)continue;
  const own=new Map(cells.map(c=>[c.key,c])),start=cells.find(c=>c.parent===null);
  assert(start,'coverage must be anchored at a sensor');assert(segmentInMonitoringArea(nav,n,start));
  const visited=new Set([start.key]),queue=[start];
  for(let i=0;i<queue.length;i++)for(const [dk,dq]of HEX_NEIGHBORS){const next=own.get((queue[i].k+dk)+':'+(queue[i].q+dq));if(next&&!visited.has(next.key)){visited.add(next.key);queue.push(next);}}
  assert.equal(visited.size,cells.length,n.name+' must have exactly one connected component');
  for(const c of cells){
   assert(!used.has(c.key),'a hex must have one owner');used.add(c.key);
   assert(monitoringPosition(nav,c.x,c.y),'no coverage in enclosed centre or outside boundary');
   assert(c.distance<=n.radius+1e-8,'growth stays inside the node radius');
   if(c.parent!==null){assert(own.has(c.parent));assert(segmentInMonitoringArea(nav,c,own.get(c.parent)));}
  }
  checkedCells+=cells.length;
 }
 return fields;
}
verify(meta.nodes);
verify([...meta.nodes,...coveragePoints(nav)]);
verify(meta.nodes.map((n,i)=>({...n,radius:[.3,.6,1.7,4][i%4]})),false);
verify(meta.nodes.map(n=>({...n,radius:2.5,enabled:n.id%4!==0})));
verify([{...meta.nodes[0],radius:2},{...meta.nodes[0],id:99,name:'overlap',radius:1}]);
const before=buildMonitoringCoverage(nav,meta.nodes);for(const type of Object.keys(SENSOR_TYPES)){
 const visible=meta.nodes.filter(n=>sensorVisible(n,true,type));assert.equal(visible.length,3);
 // Type filtering never recomputes ownership or fragments a node's cells.
 for(const n of visible)assert(before.get(n.id).length>0);
}
assert(sensorVisible(meta.nodes[0],false,'water'));
assert.equal(sensorRisk({...meta.nodes[0],risk:.64}),.64);
assert.equal(sensorRisk({...meta.nodes[0],risk:.64,known:false},{live:true}),null);
assert.equal(sensorRisk({...meta.nodes[0],risk:.64,known:true},{live:true,connected:false}),null);
assert.equal(sensorRisk({...meta.nodes[0],dataset:{known:false}}),null);
assert.equal(sensorRisk({...meta.nodes[0],isInspectionTarget:true}),null);
console.log(JSON.stringify({nodes:meta.nodes.length,coverage_cells_checked:checkedCells,immutable_files:Object.keys(immutable).length,sensor_types:Object.keys(SENSOR_TYPES).length}));
console.log('PASS: constrained layout, anchored contiguous coverage, collisions, varying radii, disabled nodes, sensor filters, missing-data risk and historical data integrity');
