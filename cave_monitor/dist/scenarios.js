import {snapStart} from './navigation.js';
export const DEMOS=[
 {id:'west',name:'01 / 洞口协同',duration:64,seed:37,baselineScale:.8,starts:{uav:{x:-.6,y:1.5},ugv:{x:-1.8,y:-.4}},targets:[
  {id:3,peak:.83,onset:6.4,rise:6,exponent:1.5},{id:6,peak:.95,onset:7.8,rise:4.4,exponent:.7},{id:11,peak:.87,onset:8.1,rise:4.2,exponent:1.7},{id:14,peak:.76,onset:6.9,rise:6.2,exponent:.9}]},
 {id:'opposite',name:'02 / 两端出发',duration:64,seed:83,baselineScale:1.2,starts:{uav:{x:12,y:2.9},ugv:{x:10.8,y:-2.75}},targets:[
  {id:2,peak:.92,onset:6.8,rise:5.4,exponent:1.6},{id:5,peak:.78,onset:8.3,rise:3.6,exponent:.8},{id:10,peak:.88,onset:7.2,rise:5.2,exponent:1.25},{id:13,peak:.96,onset:8.4,rise:4.2,exponent:1.6},{id:15,peak:.72,onset:7.8,rise:4.8,exponent:.75}]},
 {id:'inside',name:'03 / 内外核验',duration:64,seed:139,baselineScale:1.05,starts:{uav:{x:11.4,y:.35},ugv:{x:-1.5,y:2.1}},targets:[
  {id:1,peak:.74,onset:7,rise:6,exponent:1.5},{id:7,peak:.94,onset:8.4,rise:3.5,exponent:.75},{id:9,peak:.85,onset:6.5,rise:5.8,exponent:1.3},{id:12,peak:.9,onset:8.2,rise:4,exponent:1.4}]}
];
export function riskAt(demo,node,time){
 const baseline=Math.min(.2,(node.initialRisk??node.risk??.06)*demo.baselineScale+.008*((node.id+demo.seed)%3));
 const target=demo.targets.find(t=>t.id===node.id);if(!target)return baseline;
 const u=Math.max(0,Math.min(1,(time-target.onset)/target.rise)),ease=u*u*(3-2*u);
 return baseline+(target.peak-baseline)*ease**target.exponent;
}
export const startsFor=(nav,demo)=>Object.fromEntries(Object.entries(demo.starts).map(([name,p])=>[name,snapStart(nav,p,name)]));
