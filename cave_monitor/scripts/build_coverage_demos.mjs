// Derive presentation-only coverage missions without touching any Dataset0 file.
import fs from 'node:fs';
import {plan} from '../dist/planner-worker.js';
import {entranceStarts,coveragePoints,coverageGoals,scheduleRobot,routeCoverage,COVERAGE_LAYOUT} from '../dist/coverage-demo.js';
const read=p=>JSON.parse(fs.readFileSync(new URL('../dist/assets/'+p,import.meta.url)));
const nav=read('navigation.json'),meta=read('map-meta.json'),points=coveragePoints(nav),starts=entranceStarts(nav);
const times=[172800,259200,334800],clips=[];
for(let index=0;index<times.length;index++){
 const start_s=times[index],day=Math.floor(start_s/86400)+1,frame=read('Dataset0/day-'+day+'.json').find(f=>f.time_s===start_s);
 const targets=coverageGoals(meta.nodes,points,id=>.78+.04*((id+index)%4));
 const route=plan({id:201+index,algorithm:'theta',navigation:nav,nodes:targets,starts,coverage:true,seed:37+index});
 const feedback=[];let end_s=start_s;
 for(const robot of route.robots)for(const visit of scheduleRobot(robot,start_s)){
  end_s=Math.max(end_s,visit.complete_s);
  if(!visit.inspection)continue;
  feedback.push({id:`coverage-${index+1}-${visit.id}`,time_s:visit.complete_s,nodeId:visit.id,robot:robot.name,mission_id:route.id,simulated:true,accepted:false,reference_available:false,reason:'Coverage-demo visual evidence only; no independent co-located metrology reference',confidence:.88,defect:'局部异常 · 演示核验',defect_en:'Illustrative local anomaly',url:'assets/inspection-2.jpg',annotation:{box:[.13,.25,.26,.32]},caption:'演示巡检参考点；非新增固定传感器，不更新原始Dataset0偏移状态。'});
 }
 feedback.sort((a,b)=>a.time_s-b.time_s);
 clips.push({id:route.id,label:`覆盖巡检 ${index+1} · 双平台由左洞口进入`,coverage_demo:true,start_s,end_s,route,starts,targets,high_risk_ids:COVERAGE_LAYOUT.highRiskIds,reference_points:points,observed_nodes:frame.nodes,source_frame_s:frame.time_s,feedback,coverage:routeCoverage(nav,route)});
}
const result={schema_version:1,simulated:true,source_dataset:'Dataset0',notice:'Presentation-only replanning and illustrative risk-reference placement. Raw Dataset0, original sensor coordinates and original missions remain unchanged. P01..P06 are inspection reference waypoints, not sensors.',clips};
fs.writeFileSync(new URL('../dist/assets/coverage-inspections.json',import.meta.url),JSON.stringify(result));
console.log(JSON.stringify(clips.map(c=>({id:c.id,duration_s:c.end_s-c.start_s+5,coverage:c.coverage,robots:c.route.robots.map(r=>({name:r.name,length:r.length,targets:r.targets}))})),null,2));
