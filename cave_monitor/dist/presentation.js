// Presentation-only region of interest; never an estimated physical influence radius.
export const LOCAL_VIEW={nodeIds:[7,12],radiusM:.85};
export function focusIds(replay){return replay.view==='inspection'?(replay.clip?.high_risk_ids||replay.clip?.route.goals||[]):LOCAL_VIEW.nodeIds;}
export function includesCell(cell,nodes,ids,radius=LOCAL_VIEW.radiusM){return nodes.some(n=>ids.includes(n.id)&&Math.hypot(cell.x-n.x,cell.y-n.y)<=radius);}
export function presentationRisk(node,replay){const value=replay?.view==='inspection'&&replay.clip?.coverage_demo?(node.demoRisk??0):node.risk;return replay?.localFocus&&!focusIds(replay).includes(node.id)?0:value;}
export function inspectionClips(missions){
 const coverage=missions.filter(m=>m.coverage_demo);if(coverage.length)return coverage;
 const both=missions.filter(m=>m.route.robots.every(r=>r.path.length>1&&r.visits.length===1));
 const drift=missions.find(m=>m.route.goals.includes(4));
 const choices=[both[0],both[Math.floor(both.length/2)],both.at(-1),drift].filter(Boolean);
 return choices.filter((m,i)=>choices.findIndex(x=>x.id===m.id)===i);
}
