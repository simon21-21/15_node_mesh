// The supplied package has stale legacy hashes. Verify the byte-identical import baseline; legacy manifest is preserved.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import crypto from 'node:crypto';
import {DatasetReplay} from '../dist/dataset0.js';
import {LOCAL_VIEW,includesCell,inspectionClips} from '../dist/presentation.js';
const read=p=>JSON.parse(fs.readFileSync(new URL(p,import.meta.url)));
const immutable=read('./dataset0-import-hashes.json');
for(const [path,expected]of Object.entries(immutable)){const data=fs.readFileSync(new URL('../../'+path,import.meta.url));assert.equal(crypto.createHash('sha256').update(data).digest('hex'),expected,'Dataset0 file must stay byte-identical: '+path);}
const elementMap=new Map();function element(id){if(!elementMap.has(id))elementMap.set(id,{textContent:'',innerHTML:'',value:0,style:{},checked:false,hidden:false,classList:{toggle(){}},width:520,height:130,getContext:()=>({clearRect(){},beginPath(){},moveTo(){},lineTo(){},stroke(){}})});return elementMap.get(id);}
globalThis.document={getElementById:element,querySelectorAll:()=>[],querySelector:()=>({dataset:{id:'4'}})};
globalThis.fetch=async p=>({ok:true,json:async()=>JSON.parse(fs.readFileSync(new URL('../dist/'+p,import.meta.url)))});
let references=[],latestFrame,route;
const replay=new DatasetReplay({onFrame:f=>latestFrame=f,onStatus(){},onReset(){references=[];route=null;},onEvidence:e=>references.push(e),onRoute:m=>route=m});
await replay.load();replay.enter();replay.seek(149900);replay.playing=true;replay.tick(1);assert.equal(replay.time,151700,'long-term replay must not slow around a mission');
replay.seek(172800);replay.setView('inspection');const clip=replay.clip;assert(clip.route.robots.every(r=>r.targets.length===6),'default clip includes both platforms');assert.equal(replay.time,clip.start_s);
replay.playing=true;replay.tick(5);assert.equal(replay.time,clip.start_s+5,'inspection uses 1x independent of 1800x monitor setting');
assert.equal(references.length,0,'no historical or future evidence at launch');assert.equal(latestFrame.time_s,clip.start_s,'monitoring snapshot remains frozen');
replay.playing=false;replay.tick(10);assert.equal(replay.time,clip.start_s+5,'pause freezes inspection');replay.seekDisplay(7);assert.equal(replay.time,clip.start_s+7);
replay.playing=true;replay.tick(1000);assert.equal(replay.time,clip.end_s+5);assert(!replay.playing);assert(references.length>0);assert(references.every(e=>e.mission_id===clip.id&&e.time_s<=replay.time),'only this task feedback is displayed');
replay.seek(replay.start);assert.equal(references.length,0,'restart clears arrival evidence');
replay.setView('monitor');assert.equal(replay.time,172800,'restore long-term cursor');
const cells=replay.spatial.cells,fixed=replay.spatial.fixed_ids,nodes=replay.registry;
let full=0,local=0;const frame=replay.frames.findLast(f=>f.nodes.every(n=>n.known));const obs=new Map(frame.nodes.map(n=>[n.node_id,n]));
for(const c of cells){if(!c.supported)continue;const mean=.08+c.weights.reduce((v,w,i)=>v+w*(obs.get(fixed[i]).velocity-.08),0);if(mean>.18){full++;if(includesCell(c,nodes,LOCAL_VIEW.nodeIds))local++;}}
assert(local>0&&local<full*.4,'local presentation must substantially reduce visible raised area');
const count=replay.clips.length;assert(count>=2);
console.log(JSON.stringify({immutable_files:Object.keys(immutable).length,full_raised_cells:full,local_raised_cells:local,reduction_percent:+((1-local/full)*100).toFixed(1),inspection_clip_ids:replay.clips.map(m=>m.id),default_clip_duration_s:clip.end_s-clip.start_s+5},null,2));
console.log('PASS: byte-identical Dataset0, localized ROI, independent 1x clock, pause/seek/restart, arrival-gated evidence, monitor restoration');
