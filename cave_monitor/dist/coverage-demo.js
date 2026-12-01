import {snapStart} from './navigation.js';
// Demo-only reference points. IDs 101..106 are not physical sensor IDs.
export const COVERAGE_LAYOUT={
 starts:{uav:{x:-2.8,y:-.6},ugv:{x:-2.8,y:2.5}},
 assignments:{uav:[101,102,103,104,105,106],ugv:[3,5,6,8,9,10]},
 highRiskIds:[6,9,10,103,104],
 points:[{id:101,x:2,y:-.6},{id:102,x:5.8,y:-2.5},{id:103,x:9,y:-2.7},{id:104,x:13,y:-2.7},{id:105,x:14.6,y:-1.4},{id:106,x:14.6,y:.5}],
 coverageRadiusM:1.5
};
export function entranceStarts(nav){return Object.fromEntries(Object.entries(COVERAGE_LAYOUT.starts).map(([name,p])=>[name,snapStart(nav,p,name)]));}
export function coveragePoints(nav){return COVERAGE_LAYOUT.points.map((p,i)=>({...p,...snapStart(nav,p,'uav'),name:'P'+String(i+1).padStart(2,'0'),type:'inspection',isInspectionTarget:true,radius:.65,risk:0,initialRisk:.04,enabled:true}));}
export function coverageGoals(nodes,points,riskValue){
 const lookup=new Map([...nodes,...points].map(n=>[n.id,n]));const result=[];
 for(const [robot,ids]of Object.entries(COVERAGE_LAYOUT.assignments))ids.forEach((id,visitOrder)=>{const n=lookup.get(id);if(!n)throw Error('Missing coverage target '+id);result.push({...n,enabled:true,required:true,robot,visitOrder,risk:COVERAGE_LAYOUT.highRiskIds.includes(id)?riskValue(id):.08});});
 return result;
}
export function scheduleRobot(robot,start){const speed=robot.name==='uav'?1:.7;let dwell=0;return robot.visits.map(v=>{const arrival=start+v.distance/speed+dwell;const hold=v.inspection===false?0:(v.holdSeconds??20);dwell+=hold;return {...v,arrival_s:arrival,complete_s:arrival+hold,hold_s:hold};});}
export function traveledAt(robot,elapsed){
 const speed=robot.name==='uav'?1:.7;let dwell=0;
 for(const v of robot.visits||[]){const hold=v.inspection===false?0:(v.holdSeconds??20),arrival=v.distance/speed+dwell;if(elapsed<arrival)return Math.min(robot.length,Math.max(0,(elapsed-dwell)*speed));if(elapsed<arrival+hold)return v.distance;dwell+=hold;}
 return Math.min(robot.length,Math.max(0,(elapsed-dwell)*speed));
}
export function segmentDistance(p,a,b){const dx=b.x-a.x,dy=b.y-a.y,t=Math.max(0,Math.min(1,((p.x-a.x)*dx+(p.y-a.y)*dy)/(dx*dx+dy*dy||1)));return Math.hypot(p.x-a.x-t*dx,p.y-a.y-t*dy);}
export function routeCoverage(nav,route){
 const segments=route.robots.flatMap(r=>r.path.slice(1).map((b,i)=>[r.path[i],b]));let count=0,covered=0;
 for(let i=0;i<nav.air.length;i++){if(!nav.air[i]||nav.regions[i]!==0)continue;count++;const p={x:nav.origin[0]+(i%nav.width+.5)*nav.resolution,y:nav.origin[1]+(Math.floor(i/nav.width)+.5)*nav.resolution};if(segments.some(([a,b])=>segmentDistance(p,a,b)<=COVERAGE_LAYOUT.coverageRadiusM))covered++;}
 return {domain:'U corridor / region 0; central region excluded',radius_m:COVERAGE_LAYOUT.coverageRadiusM,free_cells:count,covered_cells:covered,fraction:covered/count,notice:'Geometric distance-to-route coverage, not a validated camera field of view.'};
}
