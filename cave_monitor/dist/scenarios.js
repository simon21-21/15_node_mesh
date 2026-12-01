import {snapStart} from './navigation.js';
export const DEMOS=[
 {id:'west',name:'01 / 洞口进入 · U型全段',duration:110,seed:37,baselineScale:.8,starts:{uav:{x:-2.8,y:-.6},ugv:{x:-2.8,y:2.5}},targets:[
  {id:6,peak:.88,onset:6.4,rise:6,exponent:1.5},{id:9,peak:.95,onset:7.8,rise:4.4,exponent:.7},{id:10,peak:.87,onset:8.1,rise:4.2,exponent:1.7},{id:103,peak:.82,onset:6.9,rise:6.2,exponent:.9},{id:104,peak:.90,onset:7.6,rise:4.8,exponent:1.2}]},
 {id:'opposite',name:'02 / 洞口进入 · 上下臂联动',duration:110,seed:83,baselineScale:1.2,starts:{uav:{x:-3,y:-.5},ugv:{x:-2.6,y:2.5}},targets:[
  {id:6,peak:.92,onset:6.8,rise:5.4,exponent:1.6},{id:9,peak:.78,onset:8.3,rise:3.6,exponent:.8},{id:10,peak:.88,onset:7.2,rise:5.2,exponent:1.25},{id:103,peak:.96,onset:8.4,rise:4.2,exponent:1.6},{id:104,peak:.82,onset:7.8,rise:4.8,exponent:.75}]},
 {id:'inside',name:'03 / 洞口进入 · 回转段核验',duration:110,seed:139,baselineScale:1.05,starts:{uav:{x:-2.6,y:-.7},ugv:{x:-3,y:2.3}},targets:[
  {id:6,peak:.84,onset:7,rise:6,exponent:1.5},{id:9,peak:.94,onset:8.4,rise:3.5,exponent:.75},{id:10,peak:.85,onset:6.5,rise:5.8,exponent:1.3},{id:103,peak:.90,onset:8.2,rise:4,exponent:1.4},{id:104,peak:.88,onset:7.1,rise:5.5,exponent:1.1}]}
];
export function riskAt(demo,node,time){
 const baseline=Math.min(.2,(node.initialRisk??node.risk??.06)*demo.baselineScale+.008*((node.id+demo.seed)%3));
 const target=demo.targets.find(t=>t.id===node.id);if(!target)return baseline;
 const u=Math.max(0,Math.min(1,(time-target.onset)/target.rise)),ease=u*u*(3-2*u);
 return baseline+(target.peak-baseline)*ease**target.exponent;
}
export const startsFor=(nav,demo)=>Object.fromEntries(Object.entries(demo.starts).map(([name,p])=>[name,snapStart(nav,p,name)]));
