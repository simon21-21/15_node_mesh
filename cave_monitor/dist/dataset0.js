import {focusIds,inspectionClips} from './presentation.js';
const $=id=>document.getElementById(id);
const clock=t=>`${String(Math.floor(t/60)).padStart(2,'0')}:${String(Math.floor(t%60)).padStart(2,'0')}`;
export class DatasetReplay {
 constructor(callbacks){Object.assign(this,callbacks);Object.assign(this,{time:0,playing:false,speed:1800,index:-1,routeId:null,evidenceCount:0,ready:false,loading:null,view:'monitor',localFocus:true,monitorTime:0,clip:null});}
 async load(){
  if(this.ready)return;if(this.loading)return this.loading;
  this.loading=(async()=>{const get=async path=>{const r=await fetch('assets/Dataset0/'+path);if(!r.ok)throw Error('Dataset0 未生成：'+path);return r.json()};
   [this.manifest,this.registry,this.spatial,this.missions,this.feedback,...this.days]=await Promise.all(['manifest.json','nodes.json','spatial.json','missions.json','feedback.json','day-1.json','day-2.json','day-3.json','day-4.json'].map(get));
   // Correct deployed hardware identity without rewriting the historical Dataset0 assets.
   this.registry=this.registry.map(n=>({...n,legacy_model:n.model,model:'WTVB02',model_source:'user-confirmed-2026-10-27'}));
   this.frames=this.days.flat();const response=await fetch('assets/coverage-inspections.json');if(!response.ok)throw Error('覆盖巡检场景未生成');const presentation=await response.json();this.clips=inspectionClips(presentation.clips);this.clip=this.clips[0]||this.missions[0];this.ready=true;this.renderManifest();
  })();return this.loading;
 }
 renderManifest(){const m=this.manifest;
  $('dataset-summary').textContent=`4 天 · ${m.rows.toLocaleString()} 条 · 12 固定 + 3 验证`;
  $('dataset-method').textContent='预测方差 + 创新/GLR/CUSUM + 哨兵邻域唤醒；0.5 / 1 / 3 s。仅合成回放，不下发硬件。';
  $('dataset-quality').textContent=`有效率 ${((1-m.invalid_rows/m.rows)*100).toFixed(2)}% · ${m.missions} 次原记录任务 / ${this.clips.length}个覆盖演示 · ${m.accepted_calibrations} 次参考校验`;
  $('dataset-benchmark').textContent='原始Dataset0保持不变；巡检采用独立覆盖场景，P点为演示巡检参考点。';
  $('inspection-selector').innerHTML=this.clips.map(m=>`<option value="${m.id}">${m.label||('M'+String(m.id).padStart(2,'0'))} · ${m.route.robots.filter(r=>r.targets.length).map(r=>r.name.toUpperCase()).join(' + ')} · ${clock(m.end_s-m.start_s+5)}</option>`).join('');
 }
 get start(){return this.view==='inspection'?this.clip.start_s:0;}
 get end(){return this.view==='inspection'?this.clip.end_s+5:this.manifest.duration_s-300;}
 enter(){this.view='monitor';this.monitorTime=0;this.resetAt(0);}
 resetAt(time){this.time=time;this.index=-1;this.routeId=null;this.evidenceCount=0;this.playing=false;this.onReset(this.registry);this.update(true);}
 setView(view){
  if(!['monitor','inspection'].includes(view))throw Error('Unknown presentation');
  if(this.view==='monitor')this.monitorTime=this.time;
  this.view=view;this.resetAt(view==='inspection'?this.clip.start_s:this.monitorTime);
 }
 selectClip(id){const clip=this.clips.find(m=>m.id===Number(id));if(!clip)throw Error('Unknown inspection clip');this.clip=clip;this.setView('inspection');}
 seek(time){this.resetAt(Math.max(this.start,Math.min(this.end,time)));}
 seekDisplay(time){this.seek(this.view==='inspection'?this.start+time:time);}
 tick(dt){
  if(!this.ready)return;
  if(this.playing){this.time=Math.min(this.end,this.time+Math.max(0,dt)*(this.view==='inspection'?1:this.speed));if(this.time>=this.end)this.playing=false;}
  this.update();
 }
 update(force=false){
  const inspection=this.view==='inspection',idx=Math.min(this.frames.length-1,Math.floor(this.time/300));if(idx<0)return;
  const stored=this.frames[idx],frame=inspection?{...stored,time_s:this.clip.start_s,nodes:this.clip.observed_nodes||stored.nodes}:stored;
  if(force||idx!==this.index){this.index=idx;this.onFrame(frame,this.spatial);this.onStatus(frame);}
  const mission=inspection?this.clip:this.missions.filter(m=>m.start_s<=this.time).at(-1);
  if(mission&&mission.id!==this.routeId){this.routeId=mission.id;this.onRoute(mission);}
  const history=inspection?(this.clip.feedback||[]):this.feedback;const relevant=e=>!inspection||e.mission_id===this.clip.id;
  while(this.evidenceCount<history.length&&history[this.evidenceCount].time_s<=this.time){const e=history[this.evidenceCount++];if(relevant(e))this.onEvidence(e);}
  const latest=history.filter(e=>e.time_s<=this.time&&relevant(e)).slice(-4).reverse();
  $('dataset-feedback').textContent=latest.map(e=>`D${Math.floor(e.time_s/86400)+1} ${e.robot.toUpperCase()} / S${String(e.nodeId).padStart(2,'0')} · ${e.accepted?'参考校验 '+e.before.toFixed(3)+' → '+e.after.toFixed(3)+' '+e.reference_unit:'仅视觉线索，未校准'}`).join('\n')||'等待平台沿规划路线到达核验点';
  const elapsed=this.time-this.start,stages=['健康基线','局部扰动与漂移','持续状态变化','多点不稳定'];
  $('dataset-stage').textContent=inspection?`巡检 M${this.clip.id} / 1× 正常速度`:`D${stored.stage+1} / ${stages[stored.stage]}`;
  if(inspection){const travel=this.clip.end_s-this.clip.start_s-20;const phase=elapsed<1?0:elapsed<travel?1:this.time<this.clip.end_s?2:3;$('film-title').textContent=['01 / Local anomaly snapshot','02 / West-mouth U-corridor inspection at 1x','03 / On-site observation','04 / Reference-gated calibration'][phase];$('film-detail').textContent='Dataset0 / Mission '+this.clip.id+' / UAV 1.0 m/s / UGV 0.7 m/s / U corridor coverage '+(this.clip.coverage.fraction*100).toFixed(1)+'% / illustrative risk references';}else{$('film-title').textContent='Dataset0 / Day '+(stored.stage+1);$('film-detail').textContent='Long-term monitoring / local display / original dataset preserved';}
  $('dataset-time').textContent=inspection?`${clock(elapsed)} / ${clock(this.end-this.start)} · 1×`:`D${Math.floor(this.time/86400)+1} ${new Date(this.time*1000).toISOString().slice(11,19)} / 4 DAYS`;
  $('dataset-seek').max=inspection?this.end-this.start:this.end;$('dataset-seek').step=inspection ? 0.1 : 300;$('dataset-seek').value=inspection?elapsed:this.time;
  $('dataset-monitor-controls').hidden=inspection;$('dataset-inspection-controls').hidden=!inspection;
  $('dataset-view-monitor').classList.toggle('active',!inspection);$('dataset-view-inspection').classList.toggle('active',inspection);
  $('inspection-selector').value=this.clip.id;
  $('timeline-progress').style.width=(inspection?elapsed/(this.end-this.start):this.time/this.manifest.duration_s)*100+'%';
  $('demo-title').textContent=inspection?'独立空地巡检 · 正常速度':'Dataset0 · '+stages[stored.stage];
  $('demo-subtitle').textContent=inspection?'UAV 1.0 m/s · UGV 0.7 m/s · ARRIVE → OBSERVE → VERIFY':'LONG-TERM MONITORING · LOCAL DISPLAY / ORIGINAL DATA';
  $('demo-time').textContent=inspection?clock(elapsed)+' / '+clock(this.end-this.start):(this.time/86400).toFixed(2)+' / 4 DAYS';
  $('dataset-focus-note').textContent=this.localFocus?`展示筛选：${focusIds(this).map(id=>id>=101?'P'+String(id-100).padStart(2,'0'):'S'+String(id).padStart(2,'0')).join(' / ')} 的通道内连续覆盖；其余节点可在完整视图查看。`:'完整节点视图：显示全部节点的连续覆盖与风险值；历史空间估计保留在原始数据中。';
  $('dataset-local-focus').checked=this.localFocus;
  document.querySelectorAll('[data-stage]').forEach(e=>e.classList.toggle('active',inspection?+e.dataset.stage<=(elapsed<1?0:elapsed<this.clip.end_s-this.start-20?1:elapsed<this.clip.end_s-this.start?2:3):+e.dataset.stage<=stored.stage));
  $('demo-play').textContent=this.playing?'❚❚':'▶';
  this.drawTrend(idx);
 }
 drawTrend(idx){
  const canvas=$('dataset-trend'),ctx=canvas.getContext('2d');ctx.clearRect(0,0,canvas.width,canvas.height);ctx.strokeStyle='#294c38';ctx.beginPath();ctx.moveTo(0,canvas.height*.55);ctx.lineTo(canvas.width,canvas.height*.55);ctx.stroke();
  const selected=Number(document.querySelector('#node-grid button.active')?.dataset.id||4),values=this.frames.slice(Math.max(0,idx-60),idx+1).map(f=>f.nodes.find(n=>n.node_id===selected));
  for(const [key,color]of [['raw_risk','#d7a473'],['risk','#9de5bb']]){ctx.strokeStyle=color;ctx.lineWidth=2;ctx.beginPath();values.forEach((v,i)=>{const x=i/Math.max(1,values.length-1)*canvas.width,y=(1-(v?.[key]||0))*(canvas.height-8)+4;ctx[i?'lineTo':'moveTo'](x,y)});ctx.stroke();}
 }
 selected(id){
  const values=this.view==='inspection'?this.clip.observed_nodes:this.frames[this.index]?.nodes,n=values?.find(n=>n.node_id===id);
  const target=this.view==='inspection'?this.clip.targets?.find(n=>n.id===id):null;if(id>=101&&target)return `${target.name} · 演示巡检参考点（非固定传感器）\n场景分数 ${target.risk.toFixed(2)} · ${target.robot.toUpperCase()}\n左洞口进入 / 沿下臂与回转段访问`;
  if(!n)return target?`演示参考分数 ${target.risk.toFixed(2)}；此点在原数据中只作独立验证。`:this.manifest?.validation_ids.includes(id)?'独立验证节点 · 不输入空间模型与风险规划':'尚无观测';
  return `v ${n.velocity.toFixed(2)} mm/s · 原始记录分数 ${n.risk.toFixed(2)}\n采样 ${n.interval.toFixed(1)} s · ${n.reason}\n偏移估计 ${n.bias.toFixed(3)} ± ${n.bias_sd.toFixed(3)}\n创新 NIS ${n.nis.toFixed(2)} · GLR ${(n.glr||0).toFixed(2)} · CUSUM ${n.cusum.toFixed(2)}\n${n.known?'有效观测':'未知 / 缺测'} · 分数不等于失效概率${target?'\n巡检场景参考分数 '+target.risk.toFixed(2)+'（演示设定）':''}`;
 }
}
