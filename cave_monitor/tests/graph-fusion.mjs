import assert from 'node:assert/strict';
import {buildGeodesicContext,evaluateGeodesicGpField,computeNetworkSynergy,fuseModalitiesDST} from '../dist/spatial-synergy.js';
import {buildMonitoringCoverage} from '../dist/monitoring-field.js';
const width=60,height=30;
const nav={origin:[0,0],resolution:.1,width,height,air:Array.from({length:width*height},(_,i)=>Math.abs(i%width-30)>2),floor:Array(width*height).fill(0)};
const nodes=[1,2].map(id=>({id,x:id===1?2.2:3.8,y:1.5,type:'distance',risk:.1,radius:4,enabled:true}));
const ctx=buildGeodesicContext(nav,nodes),cells=buildMonitoringCoverage(nav,nodes);
assert.equal(ctx.pairDist.get('1:2'),Infinity);
assert.equal(ctx.gram.get(1).get(2),0);
const field=(risk,uncertainty=0)=>evaluateGeodesicGpField(ctx,nodes.map(n=>({...n,effectiveRisk:n.id===1?risk:.1,dstUncertainty:uncertainty})),cells);
const a=field(.2),b=field(.9),c=field(.9,1);
const key=ctx.nodeSeed.get(1).key;
assert(b.cellResults.get(key).mean>a.cellResults.get(key).mean);
assert(c.cellResults.get(key).rhoInfo<b.cellResults.get(key).rhoInfo);
for(const [k,v] of b.cellResults){
 assert(v.rhoInfo>=0&&v.rhoInfo<=1);
 if(v.x>3)assert.equal(v.mean,a.cellResults.get(k).mean);
}
const dup=[{modality:'vision',risk:.8},{modality:'vision',risk:.8}];
assert.deepEqual(fuseModalitiesDST(dup),fuseModalitiesDST(dup.slice(0,1)));
const missing=computeNetworkSynergy(ctx,nodes.map(n=>({...n,liveModalities:{fault:.85}})),()=>.85);
assert.equal(missing.synergyLinks.length,0);
assert(Number.isNaN(missing.nodeFusion.get(1).fieldRisk));
assert.equal(missing.nodeFusion.get(1).effectiveRisk,.85);
const same=nodes.map(n=>({...n,x:2.2}));
const colocated=buildGeodesicContext(nav,same);
assert([...evaluateGeodesicGpField(colocated,same,cells).cellResults.values()].every(v=>Number.isFinite(v.std)));
console.log('PASS: barrier, current readings, variance, co-location, missing and duplicate signals');
