import * as T from 'three';
import {OrbitControls} from 'three/addons/controls/OrbitControls.js';
import {DEMOS,FIELD_DEMO,riskAt,startsFor} from './scenarios.js';
import {floorAt,clearance} from './navigation.js';
import {DatasetReplay} from './dataset0.js';
import {focusIds,presentationRisk} from './presentation.js';
import {coveragePoints,coverageGoals,traveledAt,scheduleRobot} from './coverage-demo.js';
import {SENSOR_TYPES,snapMonitoringNode,buildMonitoringCoverage,sensorVisible,sensorRisk} from './monitoring-field.js';
import {MODALITY_LABELS,fuseModalitiesDST,buildGeodesicContext,evaluateGeodesicGpField,computeNetworkSynergy} from './spatial-synergy.js';
const $=id=>document.getElementById(id),types={distance:'振动 / 位移',inclination:'振动 / 倾角',environment:'振动 / 环境',temperature:'振动 / 温湿度',water:'振动 / 水浸',inspection:'演示巡检参考点'};
const s={inspectionTargets:[],demoIndex:0,starts:null,nodes:[],selected:4,mode:'demo',algorithm:'theta',time:0,playing:false,stage:0,job:0,routes:null,evidence:[],recording:false,connected:false,colorBySensor:false,sensorFilter:'all',fieldModel:'gp_dst',showSynergy:true};
let datasetReplay,datasetSpatial;
let meta,nav,assets,fields=[],cloud,roof,worker,robots={},routeObjects=[],signature='',lastFrame=0,lastUI=0,lastFPS=0,frames=0,fps=0,lastPoll=0,busy=false,failures=0,toastTimer;
let datasetScale=1;
let geoCtx=null,lastGpResult=null,lastSynergyResult=null,synergyArcObjects=[],lastTheoryEval=0,lastInspectionInfo=null;
const ugvLive={connected:false,pose:null,trajectory:[],trailObjects:[]};
const host=$('viewport'),canvas=$('scene'),scene=new T.Scene();
let renderer;try{renderer=new T.WebGLRenderer({canvas,antialias:true,alpha:true,preserveDrawingBuffer:true,powerPreference:'high-performance'})}catch(e){$('loading').textContent='WebGL 不可用，请开启浏览器硬件加速';throw e}
renderer.setPixelRatio(Math.min(devicePixelRatio,2));renderer.setClearColor(0x080c0d,0);renderer.outputColorSpace=T.SRGBColorSpace;
const camera=new T.PerspectiveCamera(43,1,.05,140);camera.position.set(20,19,24);
const controls=new OrbitControls(camera,canvas);controls.enableDamping=true;controls.minDistance=3;controls.maxDistance=65;controls.maxPolarAngle=Math.PI*.49;controls.target.set(6.1,.45,-.2);
scene.add(new T.AmbientLight(0xffffff,1.6));const light=new T.DirectionalLight(0xffffff,3);light.position.set(-8,20,12);scene.add(light);
const fill=new T.DirectionalLight(0x9fb8a9,.8);fill.position.set(15,5,-12);scene.add(fill);
const fieldGroup=new T.Group(),synergyGroup=new T.Group(),nodeGroup=new T.Group(),routeGroup=new T.Group(),liveTrailGroup=new T.Group(),evidenceGroup=new T.Group(),robotGroup=new T.Group();scene.add(fieldGroup,synergyGroup,nodeGroup,routeGroup,liveTrailGroup,evidenceGroup,robotGroup);
const uavLive={enabled:false,connected:false,busy:false,failures:0,lastPoll:0,pose:null,trajectory:[],segmentation:null,hover:null,loraTx:null,lastCapture:null,streamUrl:'',trailObjects:[],seenCaptures:new Set(),trailLength:0};
const ALL_DEMOS=[FIELD_DEMO,...DEMOS];
const fieldReplay={data:null,trailCount:0,routeDrawn:false,lastCapId:null};
const dummy=new T.Object3D(),temp=new T.Vector3(),ray=new T.Raycaster(),mouse=new T.Vector2();
const v3=(n,h=0)=>new T.Vector3(n.x,n.z+h,-n.y);
function renderNodes(){return [...s.nodes,...((s.mode==='demo'||s.mode==='dataset'&&datasetReplay?.view==='inspection')?s.inspectionTargets:[])];}
function toast(text){$('toast').textContent=text;$('toast').classList.add('show');clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').classList.remove('show'),3500)}
function resize(){let w=host.clientWidth,h=host.clientHeight;renderer.setSize(w,h,false);camera.aspect=w/h;camera.updateProjectionMatrix()}new ResizeObserver(resize).observe(host);
function cell(x,y){const a=Math.floor((x-nav.origin[0])/nav.resolution),b=Math.floor((y-nav.origin[1])/nav.resolution);return a>=0&&b>=0&&a<nav.width&&b<nav.height?b*nav.width+a:-1}
function floor(x,y,z=0){return cell(x,y)>=0?floorAt(nav,x,y):z}
const activeDemo=()=>ALL_DEMOS[s.demoIndex]||ALL_DEMOS[0];
const isFieldReplay=()=>s.mode==='demo'&&Boolean(activeDemo()?.customReplay)&&Boolean(fieldReplay.data);
const clockTime=t=>String(Math.floor(t/60)).padStart(2,'0')+':'+String(Math.floor(t%60)).padStart(2,'0');
function positionRobots(){s.starts=startsFor(nav,activeDemo());for(const [name,r] of Object.entries(robots))r.object.position.copy(v3(s.starts[name],clearance(nav,name)));$('demo-starts').textContent=Object.entries(s.starts).map(([name,p])=>name.toUpperCase()+' ('+p.x.toFixed(1)+', '+p.y.toFixed(1)+')').join(' · ')}
function save(){try{localStorage.setItem('cave-config-v2',JSON.stringify({layoutVersion:meta.default_layout_version,nodes:(s.mode==='dataset'?(s.beforeDataset||s.nodes):s.nodes).map(n=>({...n,risk:n.initialRisk})),algorithm:s.algorithm,colorBySensor:s.colorBySensor,sensorFilter:s.sensorFilter}))}catch{}}
function buildCloud(data){
 const all=[],colors=[],low=[],lowColors=[];
 for(let i=0;i<data.length;i+=3){const x=data[i],y=data[i+1],z=data[i+2],h=z-floor(x,y),c=h<.3?.18:h>3.4?.32:.65;all.push(x,z,-y);colors.push(c*.94,c,c*.97);if(h<3.35){low.push(x,z,-y);lowColors.push(c*.94,c,c*.97)}}
 const make=(p,c)=>{let g=new T.BufferGeometry();g.setAttribute('position',new T.Float32BufferAttribute(p,3));g.setAttribute('color',new T.Float32BufferAttribute(c,3));return new T.Points(g,new T.PointsMaterial({size:.032,vertexColors:true,transparent:true,opacity:.9,depthWrite:false}))};
 cloud=make(low,lowColors);roof=make(all,colors);roof.visible=false;scene.add(cloud,roof);
 const pts=[];for(let x=-6;x<18;x+=.55)for(let y=-6;y<7;y+=.55)pts.push(x,-.34,-y);let g=new T.BufferGeometry();g.setAttribute('position',new T.Float32BufferAttribute(pts,3));scene.add(new T.Points(g,new T.PointsMaterial({color:0x294534,size:.017,transparent:true,opacity:.5})));
}
function dispose(o){o.traverse?.(x=>{x.geometry?.dispose();x.material?.map?.dispose();x.material?.dispose()})}
function clearSynergyArcs(){
 for(const o of synergyArcObjects){synergyGroup.remove(o);dispose(o);}
 synergyArcObjects=[];
}
function rebuildSynergyArcs(links){
 clearSynergyArcs();
 if(s.fieldModel!=='gp_dst'||!s.showSynergy||!links?.length)return;
 for(const lk of links){
  const a=v3(lk.from,.75),b=v3(lk.to,.75);
  const mid=a.clone().add(b).multiplyScalar(.5);
  mid.y+=Math.min(2.1,.55+lk.distance*.18);
  const curve=new T.QuadraticBezierCurve3(a,mid,b);
  const pts=curve.getPoints(22);
  const color=lk.strength>=.55?0xff6d8a:0xc47cff;
  const line=new T.Line(new T.BufferGeometry().setFromPoints(pts),new T.LineBasicMaterial({color,transparent:true,opacity:Math.min(.95,.45+lk.strength*.5)}));
  synergyGroup.add(line);synergyArcObjects.push(line);
  const apex=new T.Mesh(new T.SphereGeometry(.055,10,8),new T.MeshBasicMaterial({color}));
  apex.position.copy(curve.getPoint(.5));
  synergyGroup.add(apex);synergyArcObjects.push(apex);
 }
}
function buildFields(){
 for(const f of fields){fieldGroup.remove(f.mesh);dispose(f.mesh);nodeGroup.remove(f.marker);dispose(f.marker);f.label.remove()}fields=[];
 clearSynergyArcs();
 const render=renderNodes(),step=.205;
 const monitored=render.map(n=>s.mode==='dataset'&&n.validation_only?{...n,enabled:false}:n);
 const coverageInput=monitored.map(n=>s.fieldModel==='gp_dst'&&!n.customRadius&&!n.isInspectionTarget?{...n,radius:4}:n);
 const nodeCells=buildMonitoringCoverage(nav,coverageInput);
 geoCtx=buildGeodesicContext(nav,monitored,{scale:s.mode==='dataset'&&datasetReplay?.view==='monitor'?datasetScale:1});
 lastTheoryEval=0;
 for(const n of render){
  const cells=nodeCells.get(n.id);
  const geo=new T.CylinderGeometry(step,step,1,6);geo.rotateY(Math.PI/6);
  const mesh=new T.InstancedMesh(geo,new T.MeshStandardMaterial({color:0xe7ece9,roughness:.82,transparent:true,opacity:.95}),cells.length);mesh.instanceMatrix.setUsage(T.DynamicDrawUsage);mesh.frustumCulled=false;fieldGroup.add(mesh);
  const marker=new T.Group();marker.position.copy(v3(n));marker.userData.nodeId=n.id;
  const ring=new T.Mesh(new T.RingGeometry(.18,.22,40),new T.MeshBasicMaterial({color:0x9ab9a6,side:T.DoubleSide}));ring.rotation.x=-Math.PI/2;ring.position.y=.04;marker.add(ring);
  const pin=new T.Mesh(new T.OctahedronGeometry(.11),new T.MeshStandardMaterial({color:0xdcebe2}));pin.position.y=.5;marker.add(pin);
  const stem=new T.Line(new T.BufferGeometry().setFromPoints([new T.Vector3(0,.05,0),new T.Vector3(0,.5,0)]),new T.LineBasicMaterial({color:0x829d8b}));marker.add(stem);nodeGroup.add(marker);
  const label=document.createElement('button');label.className='node-label';label.textContent=n.name;label.ariaLabel='选择节点 '+n.name;label.onclick=()=>select(n.id);$('labels').appendChild(label);
  fields.push({node:n,cells,mesh,marker,ring,pin,label,value:n.risk,cellValues:cells.map(()=>n.risk)});
 }updateFields(1,true);
}
function refreshTheoryFields(force=false){
 const now=performance.now();
 if(!force&&now-lastTheoryEval<140)return;
 lastTheoryEval=now;
 if(s.fieldModel!=='gp_dst'||!geoCtx){lastGpResult=null;lastSynergyResult=null;clearSynergyArcs();return;}
 const render=renderNodes();
 const getRisk=n=>{
  const unknown=s.mode==='live'&&(!s.connected||!n.known)||s.mode==='dataset'&&!n.isInspectionTarget&&(!n.dataset?.known||n.validation_only);
  if(unknown)return NaN;
  return s.mode==='dataset'&&datasetReplay?.clip?.coverage_demo&&datasetReplay.view==='inspection'?(n.demoRisk??0):n.risk;
 };
 const observations=render.map(n=>{
  const lease=s.mode==='live'&&lastInspectionInfo?.nodes?.find(x=>x.node_id===n.id);
  const visualEvidence=lease?.action_mode==='boost'&&lease.status==='applied'&&lease.remaining_seconds>0
   ?{severity:lease.policy?.visual_severity}:null;
  return {...n,dataset:s.mode==='dataset'&&!(datasetReplay?.view==='inspection'&&datasetReplay.clip?.coverage_demo)?n.dataset:null,liveModalities:s.mode==='live'?n.liveModalities||{}:undefined,visualEvidence};
 });
 lastSynergyResult=computeNetworkSynergy(geoCtx,observations,getRisk);
 const enriched=render.map(n=>{
  const syn=lastSynergyResult.nodeFusion.get(n.id);
  return syn?{...n,effectiveRisk:syn.fieldRisk,dstUncertainty:syn.dstUncertainty}:{...n,effectiveRisk:getRisk(n)};
 });
 const cellMap=new Map(fields.map(f=>[f.node.id,f.cells]));
 lastGpResult=evaluateGeodesicGpField(geoCtx,enriched,cellMap);
 rebuildSynergyArcs(lastSynergyResult.synergyLinks);
 const corrCnt=[...lastSynergyResult.nodeFusion.values()].filter(x=>x.synergyState==='corroborated'||x.synergyState==='visual_confirmed').length;
 const singleCnt=[...lastSynergyResult.nodeFusion.values()].filter(x=>x.synergyState==='single_modal').length;
 if($('theory-summary-banner')){
  $('theory-summary-banner').textContent=`图卷积 GP · 互证 ${corrCnt} 点 / 单源 ${singleCnt} 点 / 分歧 ${[...lastSynergyResult.nodeFusion.values()].filter(x=>x.synergyState==="discordant").length} 点 / 关联弧 ${lastSynergyResult.synergyLinks.length} 条`;
 }
}
function updateFields(dt,forceTheory=false){
 refreshTheoryFields(forceTheory);
 const useGp=s.fieldModel==='gp_dst'&&Boolean(lastGpResult);
 for(const f of fields){
  const n=f.node,baseRisk=s.mode==='dataset'?presentationRisk(n,datasetReplay):n.risk;
  const syn=useGp?lastSynergyResult?.nodeFusion?.get(n.id):null;
  const displayRisk=syn?syn.effectiveRisk:(!useGp&&s.mode==='live'?(n.liveMax??baseRisk):baseRisk);
  const score=sensorRisk(n,{live:s.mode==='live',connected:s.connected});
  const unknown=s.mode==='live'&&(!s.connected||!n.known)||s.mode==='dataset'&&!n.isInspectionTarget&&(!n.dataset?.known||n.validation_only);
  const visible=n.enabled&&sensorVisible(n,s.colorBySensor,s.sensorFilter);
  const focused=s.mode!=='dataset'||!datasetReplay.localFocus||focusIds(datasetReplay).includes(n.id);
  const synState=syn?.synergyState||'baseline';
  let baseColorHex='#e7ece9';
  if(unknown)baseColorHex='#314238';
  else if(s.colorBySensor)baseColorHex=SENSOR_TYPES[n.type]?.color||'#adb7c4';
  else if(useGp&&synState==='discordant')baseColorHex='#84c8ff';
  else if(useGp&&synState==='visual_confirmed')baseColorHex='#f59bff';
  else if(useGp&&synState==='corroborated')baseColorHex='#ffaba0';
  else if(useGp&&synState==='single_modal')baseColorHex='#f7d58b';
  const color=new T.Color(baseColorHex);
  f.mesh.material.opacity=unknown?.2:.95;
  const synBadge=useGp&&!unknown?(syn?.hasFault?' [缺测]':synState==='parallel'?' [同升]':synState==='discordant'?' [分歧]':synState==='visual_confirmed'?' [视觉互证]':synState==='corroborated'?' [DST协同]':synState==='single_modal'?' [单源]':''):'';
  f.label.textContent=n.name+(s.colorBySensor?' · '+(score===null?'—':Math.round((syn?syn.effectiveRisk:score)*100)):unknown?' · —':'')+synBadge;
  f.value=T.MathUtils.damp(f.value,unknown?0:displayRisk,5,dt);
  f.cells.forEach((c,i)=>{
   let h,shade;
   if(useGp&&!n.isInspectionTarget){
    const gp=lastGpResult.cellResults.get(c.key);
    const targetVal=gp?gp.mean:displayRisk;
    f.cellValues[i]=T.MathUtils.damp(f.cellValues[i]??targetVal,targetVal,5,dt);
    const rho=gp?gp.rhoInfo:c.w;
    h=gp?.covered&&!unknown ? .035+2.8*f.cellValues[i] : 0;
    shade=.58+.42*rho;
   }else{
    h=.035+f.value*(.35+2.4*c.w);
    shade=.65+.35*c.w;
   }
   f.mesh.setColorAt(i,color.clone().multiplyScalar(shade));
   dummy.position.set(c.x,c.z+h/2,-c.y);dummy.scale.set(h?1:0,h,h?1:0);dummy.updateMatrix();f.mesh.setMatrixAt(i,dummy.matrix);
  });
  f.mesh.instanceMatrix.needsUpdate=true;if(f.mesh.instanceColor)f.mesh.instanceColor.needsUpdate=true;
  f.mesh.visible=visible&&focused;f.marker.visible=visible;f.label.style.display=visible?'':'none';
  f.pin.position.y=.6+f.value*2.5;
  const pinColor=s.colorBySensor?color:new T.Color(synState==='visual_confirmed'?0xf06bff:synState==='corroborated'?0xff574a:synState==='single_modal'?0xf7b944:displayRisk>=.45?0xff6558:0xe3ece6);
  f.pin.material.color.copy(pinColor);
  f.ring.material.color.copy(n.id===s.selected?new T.Color(0xe5f5e9):s.colorBySensor?color:pinColor);
  f.label.style.setProperty('--sensor-color',s.colorBySensor?(SENSOR_TYPES[n.type]?.color||'#adb7c4'):'#e9f3ee');
  f.label.classList.toggle('sensor-colored',s.colorBySensor);
  f.label.classList.toggle('corroborated',useGp&&(synState==='corroborated'||synState==='visual_confirmed'));
  f.label.classList.toggle('single-modal',useGp&&synState==='single_modal');
  f.label.classList.toggle('risky',displayRisk>=.45);f.label.classList.toggle('out-of-focus',!focused);f.label.classList.toggle('selected',n.id===s.selected);
 }
}
const statusNames={parallel:'同升无增益',visual_confirmed:'视觉互证',corroborated:'多源互证',discordant:'多源分歧',single_modal:'单源待核验',baseline:'低于阈值'};
const pct=x=>Number.isFinite(x)?(x*100).toFixed(1)+'%':'—';
const signed=x=>(x>=0?'+':'')+(x*100).toFixed(1);
function evidenceRows(syn){
 return (syn?.modalities||[]).map(m=>`<div class="mod-bar-row">
  <span>${MODALITY_LABELS[m.modality]}</span>
  <div class="mod-bar-track"><div class="mod-bar-fill ${m.risk>=.7?'high':m.risk>=.35?'warn':''}" style="width:${pct(m.risk)}"></div></div>
  <span>${pct(m.risk)}</span><b>${signed(syn.shapley[m.modality])}</b></div>`).join('');
}
function renderTheoryDiagnostics(id){
 const box=$('theory-diagnostics');if(!box)return;
 const n=renderNodes().find(x=>x.id===id);
 if(!n||n.isInspectionTarget){box.innerHTML='';return;}
 const gp=lastGpResult?.nodeStats.get(id),syn=lastSynergyResult?.nodeFusion.get(id);
 if(!syn){
  box.textContent=s.fieldModel==='max_legacy'?'对照模式 · 仅显示单源最大值与距离衰减':'当前无有效节点观测';
  return;
 }
 const live=s.mode==='live'?lastInspectionInfo?.nodes?.find(x=>x.node_id===id):null;
 const policy=live?.policy;
 const pair=gp?.adjacent;
 const pairText=pair?[pair.a,pair.b].map(c=>`格 ${c.key} · ${c.distance.toFixed(2)} m · 风险 ${pct(c.mean)} · ρ ${pct(c.rhoInfo)}`).join('<br>'):'覆盖区内没有相邻格';
 const partnerText=syn.partners.slice(0,2).map(p=>`N${p.id} · ${p.label} · ${p.distance} m`).join('<br>')||'无相邻异类信号同步升高';
 const polls=Object.entries(policy?.poll_bounds_ms||{}).map(([k,v])=>`${MODALITY_LABELS[k]} ${Number(v)} ms`).join(' / ');
 const visText=policy?`最近请求 · ${live.action_mode==='boost'?'加密':live.action_mode==='relax'?'降频':'释放'} · ${live.status==='applied'?'已确认':'当前未确认生效'}<br>严重度 ${pct(policy.visual_severity)} · 风险范围 ${(policy.risk_bounds||[]).map(pct).join('–')}<br>需求 ${Number(live.demand_percent)}% · 轮询边界 ${polls}`:'无当前视觉请求。可打开「方法对照」查看归档回放。';
 const source=s.mode==='live'?(s.gatewayDemo?'模拟网关':'网关观测'):s.mode==='dataset'?'合成回放':'模拟分项';
 box.innerHTML=`<div class="theory-card">
  <div class="theory-card-head"><span>${source} · N${id}</span><span class="synergy-pill ${syn.synergyState}">${syn.hasFault?'读取不完整':syn.modalities.length?statusNames[syn.synergyState]:'缺少分项'}</span></div>
  <div class="theory-grid">
   <div class="theory-kv"><span>覆盖格数</span><b>${gp?.cellCount??0}</b></div>
   <div class="theory-kv"><span>最远格</span><b>${gp?.cellCount?gp.effectiveRadius.toFixed(2)+' m':'—'}</b></div>
   <div class="theory-kv"><span>平均风险</span><b>${pct(gp?.meanRisk)}</b></div>
   <div class="theory-kv"><span>方差缩减</span><b>${pct(gp?.meanInfoCoverage)}</b></div>
   <div class="theory-kv"><span>Bel / Max</span><b>${pct(syn.dstBelief)} / ${pct(syn.localMax)}</b></div>
   <div class="theory-kv"><span>冲突 K</span><b>${syn.dstConflict.toFixed(2)}</b></div>
  </div>
  <div class="theory-subnote"><b>相邻格对照</b> · 最大差 ${pair?pct(pair.delta):'—'}<br>${pairText}<br>图卷积尺度 ${gp?.ell??'—'} m · ρ ≥ 20% 才显示</div>
  <div class="theory-subnote"><b>模态分数与贡献</b> · 末列为 Shapley 分值</div>
  <div class="mod-bar-list">${evidenceRows(syn)}</div>
  <div class="theory-subnote">相对 Max ${signed(syn.synergyGain)} 分 · 未知质量 ${pct(syn.dstUncertainty)}<br>${partnerText}</div>
  <div class="theory-subnote"><b>视觉调度</b> · ${visText}</div>
 </div>`;
}
function bindMethodComparison(){
 const dialog=$('method-dialog'),slider=$('lab-vibration');
 const refresh=()=>{
  const modalities=[{modality:'inclination',risk:.8},{modality:'vibration',risk:Number(slider.value)/100}];
  const f=fuseModalitiesDST(modalities);
  $('lab-output').innerHTML=`<div class="theory-card-head"><span>分项风险与 Shapley 贡献（分）</span><span class="synergy-pill ${f.synergyState}">${statusNames[f.synergyState]}</span></div>
   ${evidenceRows({...f,modalities})}
   <div class="lab-values"><span>单源 Max<b>${pct(f.maxBaseline)}</b></span><span>融合 Bel<b>${pct(f.dstBelief)}</b></span><span>未知质量<b>${pct(f.dstUncertainty)}</b></span><span>冲突 K<b>${f.dstConflict.toFixed(3)}</b></span></div>`;
 };
 slider.oninput=refresh;
 $('lab-close').onclick=()=>dialog.close();
 $('open-methods').onclick=async()=>{
  slider.value=75;refresh();dialog.showModal();
  const stats=[...(lastGpResult?.nodeStats||[])].filter(([,v])=>v.adjacent);
  const [id,site]=stats.sort((a,b)=>b[1].adjacent.delta-a[1].adjacent.delta)[0]||[];
  $('lab-space').textContent=site?`N${id} · ${site.cellCount} 格通过 20% 方差缩减门槛。最大相邻差为 ${(100*site.adjacent.delta).toFixed(2)} 分。`+
   [site.adjacent.a,site.adjacent.b].map(c=>`\n格 ${c.key}    路径 ${c.distance.toFixed(2)} m    风险 ${pct(c.mean)}    方差缩减 ${pct(c.rhoInfo)}`).join(''):'切换到图卷积 GP 并等待有效观测后，可对比同一节点的相邻格。';
  try{
   const rows=await fetch('assets/policy-replay.json').then(r=>r.json());
   $('lab-replay').innerHTML=rows.map(r=>`<tr><td>N${Number(r.node_id)}</td><td>${(100*r.crack_ratio).toFixed(3)}%</td><td>${(100*r.peeling_ratio).toFixed(3)}%</td><td>${r.risk_bounds.map(pct).join(' – ')}</td><td>${Number(r.demand_percent)}%</td><td>${Number(r.poll_bounds_ms.vibration)} / ${r.poll_bounds_ms.distance?Number(r.poll_bounds_ms.distance):'—'}</td></tr>`).join('');
  }catch{$('lab-replay').textContent='未加载归档记录';}
 };
}
function setFieldModel(model){
 s.fieldModel=model==='max_legacy'?'max_legacy':'gp_dst';
 if($('model-gp-dst'))$('model-gp-dst').classList.toggle('active',s.fieldModel==='gp_dst');
 if($('model-max-legacy'))$('model-max-legacy').classList.toggle('active',s.fieldModel==='max_legacy');
 if($('theory-summary-banner')&&s.fieldModel==='max_legacy')$('theory-summary-banner').textContent='对照组：节点半径与通行距离衰减 · 关闭融合及空间插值';
 buildFields();select(s.selected);save();
}
function updateSensorLegend(){
 $('sensor-risk-controls').hidden=!s.colorBySensor;
 for(const [type,info]of Object.entries(SENSOR_TYPES)){
  const nodes=s.nodes.filter(n=>n.type===type&&n.enabled),scores=nodes.map(n=>sensorRisk(n,{live:s.mode==='live',connected:s.connected})).filter(v=>v!==null);
  const button=$('sensor-legend-'+type);if(!button)continue;
  button.classList.toggle('active',s.sensorFilter===type);button.setAttribute('aria-pressed',String(s.sensorFilter===type));
  button.querySelector('.sensor-risk-value').textContent=scores.length?'最高 '+Math.round(Math.max(...scores)*100):'暂无数据';
  button.querySelector('.sensor-risk-count').textContent=nodes.length+' 节点';
 }
 document.querySelectorAll('#node-grid button').forEach(b=>b.classList.toggle('out-of-type',!sensorVisible(s.nodes.find(n=>n.id===+b.dataset.id),s.colorBySensor,s.sensorFilter)));
}
function setSensorView(enabled,type='all'){
 s.colorBySensor=Boolean(enabled);s.sensorFilter=type==='all'||SENSOR_TYPES[type]?type:'all';
 $('toggle-sensor-risk').checked=s.colorBySensor;$('sensor-risk-type').value=s.sensorFilter;
 updateSensorLegend();updateFields(1);save();
}
function project(p){temp.copy(p).project(camera);return {x:(temp.x*.5+.5)*host.clientWidth,y:(-.5*temp.y+.5)*host.clientHeight,visible:Math.abs(temp.z)<1}}
function labels(){for(const f of fields){let p=project(v3(f.node,.98+f.value*2.45));Object.assign(f.label.style,{left:p.x+'px',top:p.y+'px',visibility:p.visible?'visible':'hidden'})}for(const e of s.evidence){let p=project(e.position?v3(e.position,.45):v3(e.node,1.35));Object.assign(e.label.style,{left:p.x+'px',top:p.y+'px',display:evidenceGroup.visible&&p.visible?'':'none'})}for(const r of Object.values(robots)){let p=project(r.object.position.clone().add(new T.Vector3(0,.4,0)));Object.assign(r.label.style,{left:p.x+'px',top:p.y+'px',visibility:r.object.visible&&p.visible?'visible':'hidden'})}}
function select(id){
 s.selected=id;const n=renderNodes().find(n=>n.id===id);if(!n){select(4);return;}$('node-editor').innerHTML='<div class="editor-header"><b>'+n.name+' / 固定监测</b><span class="mono" id="selected-score">'+Math.round(n.risk*100)+' / 100</span></div><label>节点类型<select id="edit-type">'+Object.entries(types).map(([k,v])=>'<option value="'+k+'" '+(n.type===k?'selected':'')+'>'+v+'</option>').join('')+'</select></label><div class="xyz">'+['x','y','z'].map(k=>'<label>'+k.toUpperCase()+'<input id="edit-'+k+'" type="number" step=".1" value="'+n[k].toFixed(2)+'" aria-label="节点 '+k+' 坐标"></label>').join('')+'</div><label>绘制上限 / m<input id="edit-radius" type="number" min=".3" max="4" step=".1" value="'+(s.fieldModel==='gp_dst'&&!n.customRadius?4:n.radius)+'"></label><label>初始风险<input id="edit-risk" type="range" min="0" max="100" value="'+Math.round(n.initialRisk*100)+'"></label><label>启用节点<input id="edit-enabled" type="checkbox" '+(n.enabled?'checked':'')+'></label><div id="theory-diagnostics"></div><p class="help">图卷积 GP 模式下，柱高表示风险均值，亮度表示方差缩减。Shift + 拖动节点可定位。</p>';
 renderTheoryDiagnostics(id);
 document.querySelectorAll('#node-grid button').forEach(b=>b.classList.toggle('active',+b.dataset.id===id));
 if(n.isInspectionTarget){$('node-editor').innerHTML='<div class="editor-header"><b>'+n.name+' / 演示巡检参考点</b></div><p class="help">非固定传感器；用于下臂覆盖与局部核验演示。位置 '+n.x.toFixed(2)+', '+n.y.toFixed(2)+' m。</p>';return;}
 if(s.mode==='dataset'){const info=document.createElement('pre');info.id='dataset-node-data';info.className='dataset-node-data';info.textContent=datasetReplay.selected(id);$('node-editor').appendChild(info);$('node-editor').querySelectorAll('input,select').forEach(e=>e.disabled=true);$('node-editor').querySelector('.help').textContent='地图位置按通道布局展示，覆盖格为节点风险示意；原始数据坐标和分数保留。S06/S09/S15 只作独立验证。';return;}
 $('edit-type').onchange=e=>{n.type=e.target.value;n.customRadius=false;buildFields();updateSensorLegend();select(id);save()};
 for(const k of ['x','y','z'])$('edit-'+k).onchange=e=>{if(!Number.isFinite(+e.target.value))return;n[k]=+e.target.value;if(k!=='z')Object.assign(n,snapMonitoringNode(nav,n));buildFields();select(id);plan(true);save()};
 $('edit-radius').onchange=e=>{n.radius=Math.max(.3,Math.min(4,+e.target.value||1));n.customRadius=true;buildFields();renderTheoryDiagnostics(id);save()};
 $('edit-risk').oninput=e=>{n.initialRisk=+e.target.value/100;if(s.mode!=='live'){s.playing=false;n.risk=n.initialRisk;updateFields(1,true);renderTheoryDiagnostics(id);summary();plan();playIcon()}save()};
 $('edit-enabled').onchange=e=>{n.enabled=e.target.checked;buildFields();summary();plan();save()};
}
function buildGrid(){$('node-grid').innerHTML='';for(const n of s.nodes){let b=document.createElement('button');b.textContent=n.name;b.dataset.id=n.id;b.onclick=()=>select(n.id);$('node-grid').appendChild(b)}select(s.selected)}
function summary(){
 updateSensorLegend();
 const active=s.nodes.filter(n=>n.enabled&&!n.validation_only),risks=(s.mode==='dataset'&&datasetReplay?.view==='inspection'?renderNodes():[...active,...(s.mode==='demo'?s.inspectionTargets:[])]).filter(n=>(s.mode==='dataset'?presentationRisk(n,datasetReplay):n.risk)>=.45&&(s.mode!=='live'||n.known&&s.connected));$('active-count').textContent=String(active.length).padStart(2,'0');$('risk-count').textContent=String(risks.length).padStart(2,'0');$('status-text').textContent=s.mode==='live'&&!s.connected?'等待网关数据':s.mode==='live'&&active.filter(n=>n.known).length<active.length?'在线 '+active.filter(n=>n.known).length+' / '+active.length+' · 部分节点无新数据':risks.length?risks.length+' 个节点需移动平台核验':'全部节点处于低风险';
 document.querySelectorAll('#node-grid button').forEach(b=>b.classList.toggle('warn',s.nodes.find(n=>n.id===+b.dataset.id)?.risk>=.45));
 if(s.mode==='dataset'){$('status-text').textContent=(datasetReplay.view==='inspection'?'独立巡检 1×':'长期监测回放')+' · 展示 '+risks.length+' 个异常 / 原记录 '+active.filter(n=>n.risk>=.45).length+' 个';document.querySelectorAll('#node-grid button').forEach(b=>{const n=s.nodes.find(n=>n.id===+b.dataset.id);b.classList.toggle('warn',presentationRisk(n,datasetReplay)>=.45);b.classList.toggle('out-of-focus',datasetReplay.localFocus&&!focusIds(datasetReplay).includes(n.id));});}
 if($('selected-score'))$('selected-score').textContent=Math.round((renderNodes().find(n=>n.id===s.selected)?.risk||0)*100)+' / 100';
}

function buildRobots(){
 for(const name of ['uav','ugv']){
  const object=new T.Group(),color=name==='uav'?0xf95f53:0xe1eee5;
  object.add(new T.Mesh(new T.BoxGeometry(name==='uav'?.18:.34,.12,.25),new T.MeshStandardMaterial({color,emissive:color,emissiveIntensity:.12})));
  for(const x of [-1,1])for(const z of [-1,1]){
   if(name==='uav'){let rotor=new T.Mesh(new T.TorusGeometry(.12,.014,5,22),new T.MeshBasicMaterial({color}));rotor.rotation.x=Math.PI/2;rotor.position.set(x*.22,.04,z*.2);object.add(rotor);object.add(new T.Line(new T.BufferGeometry().setFromPoints([new T.Vector3(),rotor.position]),new T.LineBasicMaterial({color})))}
   else{let wheel=new T.Mesh(new T.CylinderGeometry(.085,.085,.06,12),new T.MeshStandardMaterial({color:0x546b5b}));wheel.rotation.z=Math.PI/2;wheel.position.set(x*.19,-.05,z*.11);object.add(wheel)}
  }
  object.position.copy(v3(s.starts[name],clearance(nav,name)));robotGroup.add(object);
  const label=document.createElement('span');label.className='robot-label '+name;label.textContent=name.toUpperCase()+'–01';$('labels').appendChild(label);robots[name]={object,label,path:[],cumulative:[],distance:0};
 }
}
function clearRoutes(){for(const o of routeObjects){routeGroup.remove(o);dispose(o)}routeObjects=[];for(const r of Object.values(robots)){r.path=[];r.distance=0;r.traveled=0;r.visits=[]}}
function showRoutes(result){
 clearRoutes();s.routes=result;
 for(const r of result.robots){
  const robot=robots[r.name];robot.path=r.path;robot.visits=r.visits||[];robot.traveled=0;robot.cumulative=[0];
  for(let i=1;i<r.path.length;i++)robot.cumulative.push(robot.cumulative.at(-1)+v3(r.path[i]).distanceTo(v3(r.path[i-1])));
  robot.distance=robot.cumulative.at(-1)||0;
  if(r.path.length>1){let pts=r.path.map(n=>v3(n,.025)),g=new T.BufferGeometry().setFromPoints(pts),m=r.name==='uav'?new T.LineBasicMaterial({color:0xff4941}):new T.LineDashedMaterial({color:0xf0f8f2,dashSize:.22,gapSize:.13});let line=new T.Line(g,m);line.computeLineDistances();routeGroup.add(line);routeObjects.push(line);
   if(r.name==='uav')for(let i=1;i<pts.length;i++){let a=pts[i-1],b=pts[i],d=a.distanceTo(b);if(d<.001)continue;let bar=new T.Mesh(new T.CylinderGeometry(.018,.018,d,6),new T.MeshBasicMaterial({color:0xff5548}));bar.position.copy(a).add(b).multiplyScalar(.5);bar.quaternion.setFromUnitVectors(new T.Vector3(0,1,0),b.clone().sub(a).normalize());routeGroup.add(bar);routeObjects.push(bar)}
   for(const p of [pts[0],pts.at(-1)]){let point=new T.Mesh(new T.SphereGeometry(.055,10,8),new T.MeshBasicMaterial({color:r.name==='uav'?0xff6657:0xf0fff4}));point.position.copy(p);routeGroup.add(point);routeObjects.push(point)}
  }
  $(r.name+'-distance').textContent=r.path.length?r.length.toFixed(1)+' m / '+r.targets.length+' pts':'STANDBY';
 }
 if(s.mode==='dataset'&&datasetReplay?.clip?.coverage_demo){$('demo-starts').textContent='UAV / UGV 均由左侧洞口进入';}
 const fallback=result.robots.reduce((v,r)=>v+r.fallbacks,0),failed=result.robots.flatMap(r=>r.unreachable);
 $('planning-state').textContent=failed.length?'部分点位不可达':fallback?'已规划 · 含 Theta* 回退':'已规划 · 几何碰撞检查通过';$('planning-time').textContent=result.ms.toFixed(0)+' ms';
 if(fallback)toast('采样预算内部分路径未收敛，已回退至 Theta*');
}
function plan(force=false){
 if(isFieldReplay()){if(force)drawFieldPlannedRoute();return;}
 if(s.mode==='dataset'){if(datasetReplay.view==='monitor')return;if(force&&datasetReplay?.routeId){const m=datasetReplay.clip;if(m)showRoutes(m.route);}return;}
 if(!worker||!nav)return;let key=activeDemo().id+'|'+JSON.stringify(s.starts)+'|'+s.algorithm+'|'+renderNodes().filter(n=>n.enabled&&n.risk>=.45&&(s.mode!=='live'||n.known&&s.connected)).map(n=>n.id+':'+n.x+':'+n.y).join(',');
 if(!force&&key===signature)return;signature=key;
 if(!renderNodes().some(n=>n.enabled&&n.risk>=.45&&(s.mode!=='live'||n.known&&s.connected))){s.job++;clearRoutes();s.routes=null;$('planning-state').textContent='等待风险触发';$('uav-distance').textContent=$('ugv-distance').textContent='STANDBY';return}
 $('planning-state').textContent='正在搜索可通行路线…';worker.postMessage({id:++s.job,algorithm:s.algorithm,navigation:nav,nodes:s.mode==='demo'?coverageGoals(s.nodes,s.inspectionTargets,id=>renderNodes().find(n=>n.id===id)?.risk||0):s.nodes.map(n=>({...n,enabled:n.enabled&&(s.mode!=='live'||n.known&&s.connected)})),coverage:s.mode==='demo',starts:s.starts,seed:activeDemo().seed});
}
function moveRobots(){
 if(isFieldReplay())return;
 for(const [name,r] of Object.entries(robots)){
  if(name==='uav'&&uavLive.enabled&&uavLive.connected&&uavLive.pose?.valid)continue;
  if(r.path.length<2)continue;
  const elapsed=s.mode==='dataset'?Math.max(0,(datasetReplay?.time||0)-(s.datasetMissionStart||0)):s.mode==='demo'?Math.max(0,s.time-13):(performance.now()-(s.routeStart||performance.now()))/1000;
  // Coverage demos use nominal 1x travel plus per-target observation stops; never vehicle commands.
  const d=(s.mode==='demo'||s.mode==='dataset'&&datasetReplay.clip?.coverage_demo)?traveledAt({...r,name,length:r.distance},elapsed):Math.min(r.distance,elapsed*(s.mode==='dataset'?(name==='uav'?1:.7):(name==='uav'?.82:.45)));r.traveled=d;
  let j=1;while(j<r.cumulative.length-1&&r.cumulative[j]<d)j++;
  const t=T.MathUtils.clamp((d-r.cumulative[j-1])/(r.cumulative[j]-r.cumulative[j-1]||1),0,1),a=v3(r.path[j-1]),b=v3(r.path[j]);
  r.object.position.lerpVectors(a,b,t);r.object.position.y=floor(r.object.position.x,-r.object.position.z)+clearance(nav,name);r.object.rotation.y=Math.atan2(b.x-a.x,b.z-a.z);
 }
}
function clearEvidence(){for(const e of s.evidence)e.label.remove();s.evidence=[]}
function drawDetection(context,x,y,w,h,event){
 const annotation=event.annotation;if(!annotation)return;
 context.save();context.strokeStyle='#55ffbd';context.lineWidth=Math.max(1.5,w/150);
 if(annotation.box){const [bx,by,bw,bh]=annotation.box;context.strokeRect(x+bx*w,y+by*h,bw*w,bh*h)}
 if(annotation.polygon?.length){context.beginPath();annotation.polygon.forEach(([px,py],i)=>context[i?'lineTo':'moveTo'](x+px*w,y+py*h));context.closePath();context.fillStyle='#63efb72e';context.fill();context.setLineDash([w/50,w/80]);context.stroke()}
 context.restore();
}
function addEvidence(event){
 const node=renderNodes().find(n=>n.id===event.nodeId)||s.nodes[0];if(!node&&!event.position)throw Error('Unknown evidence node');
 const item={...event,node},label=document.createElement('button');label.className='evidence-label';
 const img=document.createElement('img');img.alt='巡检风险图像'+(event.simulated?'，标注为示意':'');label.appendChild(img);
 const badge=document.createElement('b');badge.className='evidence-badge'+(event.simulated?'':' live');badge.textContent=event.simulated?'DEMO':'LIVE SEG';label.appendChild(badge);
 const caption=document.createElement('span');const locTag=event.node_name||(event.position&&!event.simulated?('UAV ('+event.position.x.toFixed(1)+','+event.position.y.toFixed(1)+')'):node.name);caption.textContent=locTag+' · '+(event.defect||'现场图像');label.appendChild(caption);
 const score=document.createElement('small');score.textContent=event.confidence!=null?'CONF '+Math.round(event.confidence*100)+'%'+(event.simulated?' · 示意':' · 实测'):event.simulated?'示意图像':'实时分割';label.appendChild(score);
 if(event.annotation){const source=new Image();source.onload=()=>{const annotated=document.createElement('canvas');annotated.width=source.naturalWidth;annotated.height=source.naturalHeight;const ctx=annotated.getContext('2d');ctx.drawImage(source,0,0);drawDetection(ctx,0,0,annotated.width,annotated.height,event);img.src=annotated.toDataURL('image/jpeg',.92)};source.onerror=()=>{img.src=event.url};source.src=event.url;}else{img.src=event.url;}
 label.onclick=()=>{$('evidence-title').textContent=locTag+' / '+(event.defect||'现场图像');$('evidence-image').src=img.src||event.url;$('evidence-detail').textContent=(event.simulated?'示意标注 · 未运行实际检测算法。 ':'无人机实时分割结果 · ')+(event.defect||'')+(event.confidence!=null?' · 置信度 '+Math.round(event.confidence*100)+'%':'')+' · '+(event.caption||'现场回传图像');$('evidence-dialog').showModal()};
 item.label=label;item.image=img;$('labels').appendChild(label);s.evidence.push(item);
}
function demoEvidence(){
 if(s.mode!=='demo'||isFieldReplay()||s.time<23)return;
 for(const [name,robot] of Object.entries(robots))for(const visit of scheduleRobot({...robot,name},13)){
  if(visit.inspection===false||s.time<visit.complete_s)continue;
  const id=activeDemo().id+'-'+visit.id;if(robot.traveled+.02<visit.distance||s.evidence.some(e=>e.id===id))continue;
  const index=activeDemo().targets.findIndex(t=>t.id===visit.id);addEvidence({...assets[(index+s.demoIndex)%assets.length],id,nodeId:visit.id,simulated:true});
 }
}
function playIcon(){$('demo-play').textContent=s.playing?'Ⅱ':'▶';$('demo-play').ariaLabel=s.playing?'暂停演示':'播放演示'}
function sourceLabels(){if(s.mode==='dataset'){$('source-label').textContent='Dataset0 · 合成数据回放';$('mode-note').textContent='SYNTHETIC · 通道内节点风险 / 参考门控漂移校验';return;}$('source-label').textContent={demo:'演示模式',manual:'手动调试',live:s.connected?'网关已连接':'网关未连接'}[s.mode];$('mode-note').textContent={demo:'DEMO · 风险变化为演示数据',manual:'MANUAL · 手动风险调试',live:s.connected?'LIVE · 风险来自固定传感器':'LIVE · 未连接 / 请勿将缓存值视为实时数据'}[s.mode]}
function drawFieldPlannedRoute(){
 if(!fieldReplay.data||fieldReplay.routeDrawn)return;
 clearRoutes();fieldReplay.routeDrawn=true;
 const pts=fieldReplay.data.samples.map(p=>new T.Vector3(p.x,p.z+.02,-p.y));
 if(pts.length>1){
  const line=new T.Line(new T.BufferGeometry().setFromPoints(pts),new T.LineDashedMaterial({color:0xff7b6b,dashSize:.22,gapSize:.18,transparent:true,opacity:.32}));
  line.computeLineDistances();routeGroup.add(line);routeObjects.push(line);
 }
 $('uav-distance').textContent=fieldReplay.data.real_length_m.toFixed(1)+' m / 3 pts';
 $('ugv-distance').textContent='STANDBY';
 $('planning-state').textContent='右侧隧道高风险触发 · 1:1 实测轨迹回放';
 $('planning-time').textContent='REAL';
}
function syncFieldReplay(t,forceTrail=false){
 const data=fieldReplay.data;if(!data?.samples?.length)return;
 const samples=data.samples;
 if(t>=8.2)drawFieldPlannedRoute();
 let cur=samples[0],idx=0;
 if(t>=samples[0].t){
  while(idx<samples.length-1&&samples[idx+1].t<=t)idx++;
  const a=samples[idx],b=samples[Math.min(samples.length-1,idx+1)];
  const span=b.t-a.t,alpha=span>1e-6?T.MathUtils.clamp((t-a.t)/span,0,1):0;
  let dyaw=b.yaw-a.yaw;while(dyaw>Math.PI)dyaw-=Math.PI*2;while(dyaw<-Math.PI)dyaw+=Math.PI*2;
  cur={...a,x:a.x+(b.x-a.x)*alpha,y:a.y+(b.y-a.y)*alpha,z:a.z+(b.z-a.z)*alpha,yaw:a.yaw+dyaw*alpha};
 }
 if(robots.uav){
  robots.uav.object.visible=true;
  robots.uav.object.position.copy(v3({x:cur.x,y:cur.y,z:cur.z}));
  robots.uav.object.rotation.y=Math.PI/2+cur.yaw;
  const modeTag=cur.mode==='LIDAR_FALLBACK'?'LIDAR':cur.mode==='BLENDING_TO_MOCAP'?'BLEND':'MOCAP';
  robots.uav.label.textContent='UAV–01 · '+modeTag;
 }
 if(robots.ugv)robots.ugv.object.visible=false;
 const ptsCount=t>=samples[0].t?idx+1:0;
 const caps=data.captures||[];
 let latestCap=null,sentCount=0;
 for(const cap of caps){
  const active=t>=cap.trigger_t;
  const exists=s.evidence.find(e=>e.id===cap.id);
  if(active){
   latestCap=cap;sentCount++;
   if(!exists)addEvidence({...cap,simulated:false});
  }else if(exists){
   exists.label.remove();s.evidence=s.evidence.filter(e=>e!==exists);
  }
 }
 if(forceTrail||ptsCount!==fieldReplay.trailCount||sentCount!==fieldReplay.pinCount){
  fieldReplay.trailCount=ptsCount;fieldReplay.pinCount=sentCount;
  if(ptsCount>=2){
   const trail=samples.slice(0,ptsCount).map(p=>[p.x,p.y,p.z]);
   trail.push([cur.x,cur.y,cur.z]);
   updateLiveTrail(trail);
   for(const cap of caps){
    if(t>=cap.trigger_t&&cap.position){
     const mp=new T.Vector3(cap.position.x,cap.position.z,-cap.position.y);
     const pin=new T.Mesh(new T.SphereGeometry(.095,12,10),new T.MeshBasicMaterial({color:0xff6b6b}));
     pin.position.copy(mp);liveTrailGroup.add(pin);uavLive.trailObjects.push(pin);
     const stem=new T.Line(new T.BufferGeometry().setFromPoints([mp,mp.clone().add(new T.Vector3(0,.45,0))]),new T.LineBasicMaterial({color:0x3ef2b0}));
     liveTrailGroup.add(stem);uavLive.trailObjects.push(stem);
    }
   }
  }else clearLiveTrailMesh();
 }
 // Update bottom-right UAV hover-observation HUD
 if($('uav-live-hud'))$('uav-live-hud').hidden=false;
 if($('uav-pose-readout'))$('uav-pose-readout').textContent='实测 ('+cur.raw_x.toFixed(2)+','+cur.raw_y.toFixed(2)+','+cur.raw_z.toFixed(2)+')m ['+cur.mode+']';
 if($('uav-traj-count'))$('uav-traj-count').textContent='航点 '+ptsCount+'/'+samples.length;
 const activeHover=caps.find(c=>t>=c.hover_start_t&&t<=c.hover_end_t);
 if($('uav-hud-fps')){
  if(t<data.flight_start)$('uav-hud-fps').textContent='待命 · 监测固定节点风险';
  else if(t>=data.flight_end)$('uav-hud-fps').textContent='闭环返航完成 ('+sentCount+'/3 帧)';
  else if(activeHover&&t<activeHover.trigger_t)$('uav-hud-fps').textContent='悬停观察 '+Math.max(.1,t-activeHover.hover_start_t).toFixed(1)+'s · 传帧中';
  else if(activeHover)$('uav-hud-fps').textContent='单帧已回传 ('+sentCount+'/3 帧)';
  else $('uav-hud-fps').textContent='机载录像中 · 仅悬停传帧';
 }
 if($('uav-hud-dot'))$('uav-hud-dot').className='uav-hud-dot '+(latestCap?'alert':(t>=data.flight_start?'online':''));
 if($('uav-hud-defect')){
  const badge=latestCap?(latestCap.node_name+' · '+latestCap.defect):(activeHover?'悬停观察 '+activeHover.node_name+'，后台单帧回传中…':'等待悬停观察单帧回传（关闭实时视频流）');
  $('uav-hud-defect').textContent=badge;
  $('uav-hud-defect').classList.toggle('defect',Boolean(latestCap));
 }
 const crackVal=latestCap?latestCap.crack_ratio:(cur.crack||0);
 const peelVal=latestCap?latestCap.peeling_ratio:(cur.peeling||0);
 if($('uav-crack-pct'))$('uav-crack-pct').textContent=(crackVal*100).toFixed(2)+'%';
 if($('uav-peeling-pct'))$('uav-peeling-pct').textContent=(peelVal*100).toFixed(2)+'%';
 if($('uav-seg-conf'))$('uav-seg-conf').textContent=latestCap?Math.round(latestCap.confidence*100)+'%':'--';
 const capId=latestCap?latestCap.id:null;
 if(capId!==fieldReplay.lastCapId||forceTrail){
  fieldReplay.lastCapId=capId;
  uavLive.lastCapture=latestCap?{...latestCap,simulated:false}:null;
  const img=$('uav-live-img');
  if(img){img.src=latestCap?latestCap.url:'';img.style.opacity=latestCap?'1':'0.15';}
 }
}
function reset(playing=false){
 s.time=0;s.stage=0;s.playing=playing;s.mode='demo';const field=Boolean(activeDemo()?.customReplay&&fieldReplay.data);
 s.inspectionTargets=field?[]:coveragePoints(nav);robotGroup.visible=true;routeGroup.visible=$('toggle-routes').checked;
 fieldReplay.trailCount=0;fieldReplay.routeDrawn=false;fieldReplay.lastCapId=null;
 if(!uavLive.enabled){clearLiveTrailMesh();if($('uav-live-hud'))$('uav-live-hud').hidden=!field;}
 buildFields();s.connected=false;s.job++;$('source-mode').value='demo';$('live-settings').hidden=true;signature='';clearRoutes();clearEvidence();s.routes=null;
 positionRobots();for(const n of s.nodes)n.risk=n.initialRisk;
 for(const [name,r]of Object.entries(robots)){r.object.visible=!(field&&name==='ugv');r.object.position.copy(v3(s.starts[name],clearance(nav,name)));r.label.textContent=name.toUpperCase()+'–01';}
 if(field){syncFieldReplay(0,true);$('demo-starts').textContent='实测任务 mission_20261205 · 右侧隧道三处实测缺陷 + 邻近节点风险场';}
 $('uav-distance').textContent=$('ugv-distance').textContent='STANDBY';$('planning-state').textContent=field?'等待右侧隧道节点风险触发':'等待风险触发';$('planning-time').textContent='— ms';sourceLabels();playIcon();summary();
}
function demo(dt){
 if(s.mode!=='demo')return;const demo=activeDemo();if(s.playing)s.time=Math.min(demo.duration,s.time+dt);
 const t=s.time;
 if(isFieldReplay()){
  const stage=t<3.2?0:t<9.5?1:t<20.5?2:3;s.stage=stage;
  for(const n of renderNodes())n.risk=riskAt(demo,n,t);
  syncFieldReplay(t,false);
  if(t>=demo.duration&&s.playing){s.playing=false;playIcon();if(s.recording)setTimeout(stopRecording,600)}
  const titles=['01 / Baseline monitoring','02 / Right-tunnel risk emergence','03 / Real trajectory · Vicon+LiDAR','04 / Hover segmentation · 3 real defects'];
  const details=['15 fixed nodes online · LoRa 923 MHz standby','Risk peaks at S14 / S12 / S11 near 3 defects · mild rise on opposite arm (S07/S08)','Real recorded path (mission_20261205) · MOCAP ↔ Faster-LIO soft switch','3 real TPSegFormer hover frames pinned along right-hand tunnel'];
  $('film-title').textContent=titles[stage];$('film-detail').textContent=details[stage];
  $('demo-title').textContent=[demo.name+' · 低风险基线','右侧隧道邻近节点风险升高','实测轨迹起飞 · Vicon+LiDAR 软切换','悬停单帧回传 · 3 处实测缺陷分割'][stage];
  $('timeline-progress').style.width=(t/demo.duration*100)+'%';document.querySelectorAll('[data-stage]').forEach(e=>e.classList.toggle('active',+e.dataset.stage<=stage));$('demo-time').textContent=clockTime(t)+' / '+clockTime(demo.duration);
  return;
 }
 const stage=t<7?0:t<13?1:t<23?2:3;s.stage=stage;
 for(const n of renderNodes())n.risk=riskAt(demo,n,t);
 if(t>=13)plan();
 if(t>=demo.duration&&s.playing){s.playing=false;playIcon();if(s.recording)setTimeout(stopRecording,600)}
 const titles=['01 / Baseline monitoring','02 / Staggered risk emergence','03 / Cave-mouth detour planning','04 / Illustrative visual inspection'];
 const details=[demo.name+' · Both platforms enter from west mouth',demo.targets.length+' nodes rise at different rates; near-simultaneous threshold crossing','Full-height walls / west-mouth access only / UAV 1.10 m AGL','Floating evidence / synthetic boxes, types and confidence'];
 $('film-title').textContent=titles[stage];$('film-detail').textContent=details[stage];
 $('demo-title').textContent=[demo.name+' · 低风险基线','不同速率上升 · '+demo.targets.length+' 个风险点','空地协同 · 经洞口绕行','悬浮图像 · 风险检测示意'][stage];
 $('timeline-progress').style.width=(t/demo.duration*100)+'%';document.querySelectorAll('[data-stage]').forEach(e=>e.classList.toggle('active',+e.dataset.stage<=stage));$('demo-time').textContent=clockTime(t)+' / '+clockTime(demo.duration);
}

async function poll(){
 if(busy||s.mode!=='live')return;busy=true;
 try{
  const r=await fetch('/api/live?gateway='+encodeURIComponent($('gateway-url').value),{signal:AbortSignal.timeout(2200)});if(!r.ok)throw Error(await r.text());
  const p=await r.json();if(!Array.isArray(p.risks))throw Error('快照缺少 risks');if(p.status?.connected===false)throw Error('网关串口未连接');
  if(s.mode!=='live')return void (busy=false);
  lastInspectionInfo=p.inspection||null;
  s.gatewayDemo=p.status?.serial_port==='DEMO';
  for(const n of s.nodes){n.known=false;n.liveModalities={};n.liveMax=null;}
  for(const risk of p.risks){const n=s.nodes.find(n=>n.id===risk.node_id);if(!n)continue;n.known=risk.enabled!==false&&Number.isFinite(risk.score??risk.risk_score)&&typeof risk.updated_at==='number'&&Date.now()/1000-risk.updated_at<15;if(!n.known)continue;const value=typeof risk.score==='number'?risk.score/100:typeof risk.risk_score==='number'?risk.risk_score/100:null;if(value!=null)n.risk=T.MathUtils.clamp(value,0,1);if(risk.modality_scores&&typeof risk.modality_scores==='object')n.liveModalities=risk.modality_scores;n.liveMax=Number.isFinite(risk.max_baseline_score)?risk.max_baseline_score/100:n.risk;n.lastUpdate=Date.now();n.liveLevel=risk.level}
  s.connected=true;failures=0;const ev=await fetch('/api/evidence').then(r=>r.json());for(const item of ev.events||[])if(!s.evidence.some(e=>e.id===item.id))addEvidence(item);$('live-message').textContent='已连接 · 10 Hz 快照 / 节点上报 0.5–3 s';plan();
 }catch(e){s.connected=false;failures++;for(const n of s.nodes)n.known=false;$('live-message').textContent='连接失败：'+e.message}
 busy=false;sourceLabels();
}

function clearLiveTrailMesh(){
 for(const o of uavLive.trailObjects){liveTrailGroup.remove(o);dispose(o)}
 uavLive.trailObjects=[];uavLive.trailLength=0;
}
function updateLiveTrail(points){
 clearLiveTrailMesh();
 if(!Array.isArray(points)||points.length<2)return;
 const pts=points.map(p=>new T.Vector3(p[0],p[2],-p[1]));
 let len=0;for(let i=1;i<pts.length;i++)len+=pts[i].distanceTo(pts[i-1]);
 uavLive.trailLength=len;
 const line=new T.Line(new T.BufferGeometry().setFromPoints(pts),new T.LineBasicMaterial({color:0x38f2b8}));
 liveTrailGroup.add(line);uavLive.trailObjects.push(line);
 const startDot=new T.Mesh(new T.SphereGeometry(.06,10,8),new T.MeshBasicMaterial({color:0x38f2b8}));startDot.position.copy(pts[0]);liveTrailGroup.add(startDot);uavLive.trailObjects.push(startDot);
 const curDot=new T.Mesh(new T.SphereGeometry(.075,12,10),new T.MeshBasicMaterial({color:0x9dffde}));curDot.position.copy(pts.at(-1));liveTrailGroup.add(curDot);uavLive.trailObjects.push(curDot);
}
function syncUavStreamSrc(force=false){
 const img=$('uav-live-img');if(!img)return;
 // Low-bandwidth mode: never pull continuous live MJPEG stream; only display latest hover-captured detection frame.
 const target=uavLive.enabled&&uavLive.lastCapture?.url?uavLive.lastCapture.url:'';
 if(force||uavLive.streamUrl!==target){uavLive.streamUrl=target;img.src=target||'';img.style.opacity=target?'1':'0.15';}
}
function clearUgvTrailMesh(){
 for(const o of ugvLive.trailObjects){liveTrailGroup.remove(o);dispose(o);}
 ugvLive.trailObjects=[];
}
function updateUgvLive(ugv){
 if(!ugv||!ugv.connected)return;
 ugvLive.connected=true;ugvLive.pose=ugv.pose||null;ugvLive.trajectory=Array.isArray(ugv.trajectory)?ugv.trajectory:[];
 if(ugvLive.pose?.valid&&robots.ugv){
  robots.ugv.object.visible=true;
  robots.ugv.object.position.copy(v3({x:ugvLive.pose.x,y:ugvLive.pose.y,z:ugvLive.pose.z??floor(ugvLive.pose.x,ugvLive.pose.y)},.12));
  if(Number.isFinite(ugvLive.pose.yaw))robots.ugv.object.rotation.y=Math.PI/2+ugvLive.pose.yaw;
  robots.ugv.label.textContent='UGV–01 LIVE ('+ugvLive.pose.x.toFixed(1)+', '+ugvLive.pose.y.toFixed(1)+'m)';
 }
 clearUgvTrailMesh();
 if(ugvLive.trajectory.length>=2){
  const pts=ugvLive.trajectory.map(p=>new T.Vector3(p[0],(p[2]??floor(p[0],p[1]))+.08,-p[1]));
  const line=new T.Line(new T.BufferGeometry().setFromPoints(pts),new T.LineBasicMaterial({color:0xffc254}));
  liveTrailGroup.add(line);ugvLive.trailObjects.push(line);
  let len=0;for(let i=1;i<pts.length;i++)len+=pts[i].distanceTo(pts[i-1]);
  if($('ugv-distance'))$('ugv-distance').textContent='LIVE '+len.toFixed(1)+' m';
 }
}
function applyUavTelemetry(data){
 if(data.ugv)updateUgvLive(data.ugv);
 uavLive.connected=true;uavLive.failures=0;
 uavLive.pose=data.pose||null;uavLive.trajectory=Array.isArray(data.trajectory)?data.trajectory:[];uavLive.segmentation=data.segmentation||null;
 uavLive.hover=data.hover||null;uavLive.loraTx=data.lora_tx||null;
 const base=$('uav-url')?.value?.trim()||'http://100.118.209.118:8090';
 if($('uav-conn-badge')){$('uav-conn-badge').textContent='LIVE';$('uav-conn-badge').style.color='#3ef2b0';}
 if($('uav-live-hud'))$('uav-live-hud').hidden=false;
 if(uavLive.pose?.valid&&robots.uav){
  robotGroup.visible=true;
  robots.uav.object.position.copy(v3({x:uavLive.pose.x,y:uavLive.pose.y,z:uavLive.pose.z}));
  if(Number.isFinite(uavLive.pose.yaw))robots.uav.object.rotation.y=Math.PI/2+uavLive.pose.yaw;
  robots.uav.label.textContent='UAV–01 LIVE ('+uavLive.pose.x.toFixed(1)+', '+uavLive.pose.y.toFixed(1)+', '+uavLive.pose.z.toFixed(1)+'m)';
 }
 updateLiveTrail(uavLive.trajectory);
 if($('uav-distance')&&uavLive.pose?.valid)$('uav-distance').textContent='LIVE '+uavLive.trailLength.toFixed(1)+' m';
 if($('uav-pose-readout'))$('uav-pose-readout').textContent=uavLive.pose?.valid?('X '+uavLive.pose.x.toFixed(2)+' · Y '+uavLive.pose.y.toFixed(2)+' · Z '+uavLive.pose.z.toFixed(2)+' m'+(uavLive.pose.fusion_mode?' ['+uavLive.pose.fusion_mode+']':(uavLive.pose.topic?' ('+uavLive.pose.topic+')':''))):'位姿：等待定位话题';
 const recPts=data.mission?.recorded_points;
 if($('uav-traj-count'))$('uav-traj-count').textContent='轨迹 '+(recPts!=null?recPts:uavLive.trajectory.length)+' 点';
 const seg=uavLive.segmentation||{};
 const hov=uavLive.hover||{};
 const ltx=uavLive.loraTx||{};
 if(Array.isArray(data.captures)&&data.captures.length){
  for(const cap of data.captures){
   if(!cap?.id)continue;
   const url=cap.url.startsWith('/api/uav/captures/')?(cap.url+'?uav='+encodeURIComponent(base)):cap.url;
   const resolved={...cap,url,simulated:false};
   uavLive.lastCapture=resolved;
   if(uavLive.seenCaptures.has(cap.id))continue;
   uavLive.seenCaptures.add(cap.id);
   const liveEv=s.evidence.filter(e=>!e.simulated);
   if(liveEv.length>=12){const oldest=liveEv[0];oldest.label.remove();s.evidence=s.evidence.filter(e=>e!==oldest);}
   addEvidence(resolved);
  }
 }
 const lastCap=uavLive.lastCapture;
 const defect=Boolean(lastCap?(lastCap.crack_ratio>0||lastCap.peeling_ratio>0):seg.defect_detected);
 if($('uav-hud-dot')){$('uav-hud-dot').className='uav-hud-dot '+(seg.online?(defect?'alert':'online'):'');}
 if($('uav-hud-fps')){
  if(ltx.image_in_progress)$('uav-hud-fps').textContent='LoRa 传图 '+(ltx.image_sent_chunks||0)+'/'+(ltx.image_total_chunks||0);
  else if(hov.state==='HOVER_OBSERVING')$('uav-hud-fps').textContent='悬停观察 '+(hov.dwell_sec||0).toFixed(1)+'s';
  else if(hov.state==='HOVER_SENT')$('uav-hud-fps').textContent='悬停已回传 ('+(hov.captures_sent||0)+'帧)';
  else $('uav-hud-fps').textContent=seg.online?'机载录像中 · 仅悬停传帧':'待机';
 }
 if($('uav-hud-defect')){
  const badgeText=lastCap?(lastCap.caption||lastCap.defect||'悬停回传帧'):(hov.state==='HOVER_OBSERVING'?'悬停观察中，准备回传单帧…':'等待悬停观察单帧回传（关闭实时视频流）');
  $('uav-hud-defect').textContent=badgeText;
  $('uav-hud-defect').classList.toggle('defect',Boolean(defect));
 }
 const crackVal=lastCap!=null?(lastCap.crack_ratio||0):(seg.crack_ratio||0);
 const peelVal=lastCap!=null?(lastCap.peeling_ratio||0):(seg.peeling_ratio||0);
 const confVal=lastCap!=null?lastCap.confidence:seg.confidence;
 if($('uav-crack-pct'))$('uav-crack-pct').textContent=(crackVal*100).toFixed(2)+'%';
 if($('uav-peeling-pct'))$('uav-peeling-pct').textContent=(peelVal*100).toFixed(2)+'%';
 if($('uav-seg-conf'))$('uav-seg-conf').textContent=confVal!=null?Math.round(confVal*100)+'%':'--';
 syncUavStreamSrc(false);
 const loraTxt=data.lora?.online&&data.lora.target_point_id?(' · LoRa目标 P'+String(data.lora.target_point_id).padStart(2,'0')):'';
 const capCnt=hov.captures_sent!=null?hov.captures_sent:(Array.isArray(data.captures)?data.captures.length:0);
 if($('uav-live-message'))$('uav-live-message').textContent='已连接 · 悬停单帧模式（已回传 '+capCnt+' 帧 · 航点 '+(recPts!=null?recPts:uavLive.trajectory.length)+' 点 · 机载录像中）'+loraTxt;
}
async function pollUav(){
 if(uavLive.busy||!uavLive.enabled)return;uavLive.busy=true;
 try{
  const base=$('uav-url')?.value?.trim()||'http://100.118.209.118:8090';
  const r=await fetch('/api/uav/telemetry?uav='+encodeURIComponent(base),{signal:AbortSignal.timeout(2000)});
  if(!r.ok)throw Error('HTTP '+r.status);
  const data=await r.json();
  if(!data.connected)throw Error(data.error||'未连接');
  applyUavTelemetry(data);
 }catch(e){
  uavLive.connected=false;uavLive.failures++;
  if($('uav-conn-badge')){$('uav-conn-badge').textContent='RETRY';$('uav-conn-badge').style.color='#f39c6b';}
  if($('uav-live-message'))$('uav-live-message').textContent='等待无人机桥接 ('+e.message+')';
 }
 uavLive.busy=false;
}
async function configureVisualInspection(enabled){
 const message=$('uav-inspection-status');
 try{
  const response=await fetch('/api/inspection/source',{method:'POST',headers:{'Content-Type':'application/json'},
   body:JSON.stringify({enabled,uav_url:$('uav-url')?.value?.trim()||'http://100.118.209.118:8090'})});
  const data=await response.json();if(!response.ok)throw Error(data.error||'网关联动服务不可用');
  if(message)message.textContent=enabled?'后台联动已开启；关闭画面后继续监测':'后台联动停用，已请求释放临时档位';
 }catch(error){if(message)message.textContent='病害联动配置失败：'+error.message;}
}
let lastInspectionPoll=0,lastJointPoll=0,lastJointState=null;
function renderJointState(j){
 if(!j||!$('joint-phase-pill'))return;
 lastJointState=j;
 const phase=j.phase||'MONITORING';
 const phaseLabels={MONITORING:'监测中',STANDBY_READY:'空地待命 · 等待解锁',DISPATCHED:'已解锁 · 自动巡检中',COMPLETED:'巡检完成 · 已返航',ABORTED:'已紧急中止'};
 const pill=$('joint-phase-pill');
 pill.textContent=phaseLabels[phase]||phase;
 pill.className='joint-pill '+phase;
 const reqN=j.config?.trigger_min_nodes??3;
 if($('joint-trigger-progress'))$('joint-trigger-progress').textContent=`异常点位 ${j.anomaly_count??0} / ${reqN} 触发待命 · 网关${j.gateway?.connected?'在线':'离线'}`;
 const fmt=arr=>arr?.length?arr.map(id=>'N'+id).join(','):'—';
 const uavTag=(j.uav?.reachable?'在线':'离线')+'['+fmt(j.uav?.assigned_targets)+']';
 const ugvTag=(j.ugv?.reachable?'在线':'离线')+'['+fmt(j.ugv?.assigned_targets)+']';
 if($('joint-targets-summary'))$('joint-targets-summary').textContent=`UAV ${uavTag} · UGV ${ugvTag}`;
 if($('joint-launch'))$('joint-launch').classList.toggle('ready',phase==='STANDBY_READY');
 if($('joint-status-note'))$('joint-status-note').textContent=j.phase_reason||'等待异常触发';
 if(phase==='STANDBY_READY'){
  if(robots.uav&&!uavLive.connected)robots.uav.label.textContent='UAV–01 · 待命';
  if(robots.ugv&&!ugvLive.connected)robots.ugv.label.textContent='UGV–01 · 待命';
 }
}
async function pollJointStatus(){
 if(performance.now()-lastJointPoll<1800)return;lastJointPoll=performance.now();
 try{
  const r=await fetch('/api/joint/status');if(!r.ok)return;
  renderJointState(await r.json());
 }catch{}
}
async function jointAction(endpoint,body={}){
 try{
  const r=await fetch(endpoint,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const data=await r.json();
  if(!r.ok)throw Error(data.error||('HTTP '+r.status));
  renderJointState(data);
  toast(data.phase_reason||'联调指令已执行');
 }catch(e){toast('联调指令失败：'+e.message);}
}
async function pollVisualInspection(){
 if(performance.now()-lastInspectionPoll<2000)return;lastInspectionPoll=performance.now();
 try{
  const response=await fetch('/api/inspection');if(!response.ok)return;
  const info=await response.json();const message=$('uav-inspection-status');
  const labels={waiting_ack:'等待节点确认',applied:'已生效',expired:'已结束',timeout:'确认超时',rejected:'节点拒绝',unconfirmed:'状态未刷新'};
  if(message)message.textContent=(info.enabled?'联动开启 · ':'联动停用 · ')+info.message+
   (info.nodes||[]).map(n=>' · N'+n.node_id+'['+(n.action_mode==='relax'?'降频':'加密')+' '+n.demand_percent+'%] '+(labels[n.status]||n.status)+' '+n.remaining_seconds+'s').join('');
 }catch(error){/* A missing gateway cannot manufacture a successful node confirmation. */}
}
function connectUav(url){
 if(url&&$('uav-url'))$('uav-url').value=url;
 uavLive.enabled=true;uavLive.failures=0;
 configureVisualInspection(true);
 if($('connect-uav')){$('connect-uav').textContent='断开无人机';$('connect-uav').classList.add('active');}
 if($('uav-live-hud'))$('uav-live-hud').hidden=false;
 pollUav();
}
function disconnectUav(){
 uavLive.enabled=false;uavLive.connected=false;uavLive.pose=null;uavLive.segmentation=null;uavLive.hover=null;uavLive.loraTx=null;uavLive.lastCapture=null;
 syncUavStreamSrc(true);
 if($('connect-uav')){$('connect-uav').textContent='连接无人机';$('connect-uav').classList.remove('active');}
 if($('uav-conn-badge')){$('uav-conn-badge').textContent='OFFLINE';$('uav-conn-badge').style.color='';}
 if($('uav-live-hud'))$('uav-live-hud').hidden=true;
 if(robots.uav)robots.uav.label.textContent='UAV–01';
 if($('uav-live-message'))$('uav-live-message').textContent='已断开无人机实时回传';
}
async function clearUavTrail(){
 clearLiveTrailMesh();uavLive.trajectory=[];
 if($('uav-traj-count'))$('uav-traj-count').textContent='轨迹 0 点';
 try{
  const base=$('uav-url')?.value?.trim()||'http://100.118.209.118:8090';
  await fetch('/api/uav/reset_trajectory?uav='+encodeURIComponent(base),{method:'POST'});
  toast('已清除无人机实时轨迹');
 }catch{toast('已清除本地轨迹显示');}
}
async function captureUavFrame(){
 try{
  const base=$('uav-url')?.value?.trim()||'http://100.118.209.118:8090';
  const r=await fetch('/api/uav/capture?uav='+encodeURIComponent(base),{method:'POST'});
  if(!r.ok)throw Error(await r.text());
  const cap=await r.json();
  if(!uavLive.seenCaptures.has(cap.id)){
   uavLive.seenCaptures.add(cap.id);
   const resolved={...cap,url:cap.url+'?uav='+encodeURIComponent(base),simulated:false};
   uavLive.lastCapture=resolved;
   syncUavStreamSrc(true);
   addEvidence(resolved);
  }
  toast('已触发单帧检测回传并标记到三维地图');
 }catch(e){toast('抓拍失败：'+e.message)}
}

let recorder,recordCanvas,recordContext,chunks=[];
function drawRecording(){
 if(!s.recording)return;const c=recordContext,w=1920,h=1080;c.fillStyle='#080c0d';c.fillRect(0,0,w,h);
 const scale=Math.min(w/canvas.width,h/canvas.height),dw=canvas.width*scale,dh=canvas.height*scale,ox=(w-dw)/2,oy=(h-dh)/2;c.drawImage(canvas,ox,oy,dw,dh);
 const pos=p=>({x:ox+p.x/host.clientWidth*dw,y:oy+p.y/host.clientHeight*dh});
 for(const f of fields){if(!f.marker.visible||(s.mode==='dataset'&&datasetReplay.localFocus&&!focusIds(datasetReplay).includes(f.node.id)))continue;let p=project(v3(f.node,.98+f.value*2.45)),q=pos(p);if(!p.visible)continue;c.fillStyle=s.colorBySensor?(SENSOR_TYPES[f.node.type]?.color||'#adb7c4'):f.node.risk>=.45?'#ff9689':'#dceee0';c.font='13px Consolas';c.fillText(f.node.name,q.x-12,q.y)}
 for(const r of Object.values(robots)){if(!r.object.visible)continue;let q=pos(project(r.object.position.clone().add(new T.Vector3(0,.4,0))));c.fillStyle='#bdd8c6';c.font='11px Consolas';c.fillText(r.label.textContent,q.x-25,q.y)}
 for(const e of s.evidence){if(!e.image.complete||!e.image.naturalWidth||!evidenceGroup.visible)continue;const p=project(e.position?v3(e.position,.45):v3(e.node,1.35));if(!p.visible)continue;const q=pos(p);c.fillStyle='#36d19a';c.fillRect(q.x-93,q.y-169,186,164);c.fillStyle='#0c2119';c.fillRect(q.x-91,q.y-167,182,160);c.drawImage(e.image,q.x-88,q.y-164,176,125);c.fillStyle='#a6ffd3';c.font='11px Consolas';c.fillText((e.node_name||e.node.name)+' / '+(e.defect_en||'CAPTURE'),q.x-85,q.y-24);c.font='9px Consolas';c.fillText('CONF '+Math.round((e.confidence||0)*100)+'% / '+(e.simulated?'DEMO':'LIVE SEG'),q.x-85,q.y-10)}
 c.fillStyle='#a3c7b0';c.font='13px Consolas';c.fillText('CAVE / FIELD EXPERIMENT',55,46);c.fillStyle='#688a73';c.font='10px Consolas';c.textAlign='right';c.fillText('ILLUSTRATIVE RISK SEQUENCE / REAL LiDAR GEOMETRY',w-45,46);c.textAlign='left';
 let gradient=c.createLinearGradient(0,h-240,0,h);gradient.addColorStop(0,'#080c0d00');gradient.addColorStop(1,'#080c0df0');c.fillStyle=gradient;c.fillRect(0,h-240,w,240);
 c.fillStyle='#8aae97';c.font='12px Consolas';c.fillText('RISK-AWARE COOPERATIVE INSPECTION',55,h-158);c.fillStyle='#edf6ef';c.font='300 38px Segoe UI';c.fillText($('film-title').textContent,55,h-102);c.fillStyle='#9db9a6';c.font='15px Consolas';c.fillText($('film-detail').textContent,55,h-65);
 c.fillStyle='#273c30';c.fillRect(55,h-31,w-110,1);c.fillStyle='#c4e9ce';const recordedTime=s.mode==='dataset'?datasetReplay.time-datasetReplay.start:s.time,recordedDuration=s.mode==='dataset'?datasetReplay.end-datasetReplay.start:activeDemo().duration;c.fillRect(55,h-31,(w-110)*recordedTime/recordedDuration,2);c.textAlign='right';c.font='14px Consolas';c.fillText(String(Math.floor(recordedTime)).padStart(2,'0')+' / '+Math.ceil(recordedDuration)+' s',w-55,h-65);c.textAlign='left';
}
async function startRecording(){
 if(!window.MediaRecorder||!canvas.captureStream){toast('浏览器不支持 Canvas 录制');return}
 const inspection=s.mode==='dataset'&&datasetReplay.view==='inspection',recordingDemo=inspection?{id:'dataset0-m'+datasetReplay.clip.id}:activeDemo();if(inspection){datasetReplay.seek(datasetReplay.start);datasetReplay.playing=true;}else reset(true);document.body.classList.add('film');resize();controls.enabled=false;s.recording=true;chunks=[];recordCanvas=document.createElement('canvas');recordCanvas.width=1920;recordCanvas.height=1080;recordContext=recordCanvas.getContext('2d');
 try{
  recordingControls(true);
  const mime=['video/webm;codecs=vp9','video/webm;codecs=vp8','video/webm','video/mp4'].find(x=>MediaRecorder.isTypeSupported(x));
  recorder=new MediaRecorder(recordCanvas.captureStream(30),{mimeType:mime,videoBitsPerSecond:9000000});recorder.ondataavailable=e=>{if(e.data.size)chunks.push(e.data)};
  recorder.onstop=async()=>{
   const blob=new Blob(chunks,{type:recorder.mimeType}),name='cave-inspection-demo-'+recordingDemo.id+'.'+(recorder.mimeType.includes('mp4')?'mp4':'webm');
   try{let r=await fetch('/api/recording?name='+name,{method:'POST',headers:{'Content-Type':blob.type},body:blob});if(!r.ok)throw Error('local save unavailable');let p=await r.json();toast('演示已保存：'+p.name)}
   catch{let a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),10000);toast('演示已下载')}
   recordingControls(false);document.body.classList.remove('film');controls.enabled=true;camera.position.set(20,19,24);controls.target.set(6.1,.45,-.2);controls.update();resize();recordCanvas=null;recordContext=null;
  };recorder.start(1000);$('demo-selector').disabled=true;$('record-demo').classList.add('recording');$('record-demo').lastChild.textContent='停止录制';
 }catch(e){recordingControls(false);s.recording=false;document.body.classList.remove('film');controls.enabled=true;$('demo-selector').disabled=false;resize();toast('录制失败：'+e.message)}
}
function recordingControls(disabled){for(const id of ['source-mode','dataset-view-monitor','dataset-view-inspection','inspection-selector','dataset-seek','dataset-speed','dataset-local-focus','dataset-late'])$(id).disabled=disabled;}
function stopRecording(){if(!s.recording)return;recordingControls(false);s.recording=false;recorder.stop();$('demo-selector').disabled=false;recorder.stream.getTracks().forEach(t=>t.stop());$('record-demo').classList.remove('recording');$('record-demo').lastChild.textContent='录制演示'}
function bind(){
 $('sensor-risk-legend').innerHTML=Object.entries(SENSOR_TYPES).map(([type,info])=>'<button type="button" id="sensor-legend-'+type+'" class="sensor-legend-row" aria-pressed="false" style="--sensor-color:'+info.color+'"><i></i><span>'+info.label+'<small class="sensor-risk-count"></small></span><b class="sensor-risk-value"></b></button>').join('');
 $('toggle-sensor-risk').onchange=e=>setSensorView(e.target.checked,s.sensorFilter);
 $('sensor-risk-type').onchange=e=>setSensorView(s.colorBySensor,e.target.value);
 for(const type of Object.keys(SENSOR_TYPES))$('sensor-legend-'+type).onclick=()=>setSensorView(true,s.sensorFilter===type?'all':type);
 setSensorView(s.colorBySensor,s.sensorFilter);
 $('demo-selector').innerHTML=ALL_DEMOS.map((d,i)=>'<option value="'+i+'">'+d.name+'</option>').join('');$('demo-selector').onchange=e=>{s.demoIndex=+e.target.value;reset(false);toast('已切换 '+activeDemo().name)};
 const trackLine=document.querySelector('.timeline-track');if(trackLine){trackLine.style.cursor='pointer';trackLine.onclick=e=>{if(s.mode!=='demo')return;const rect=trackLine.getBoundingClientRect();const ratio=T.MathUtils.clamp((e.clientX-rect.left)/(rect.width||1),0,1);s.time=ratio*activeDemo().duration;if(isFieldReplay())syncFieldReplay(s.time,true);demo(0);};}
 $('demo-starts').textContent=Object.entries(s.starts).map(([name,p])=>name.toUpperCase()+' ('+p.x.toFixed(1)+', '+p.y.toFixed(1)+')').join(' · ');
 for(const [id,g]of [['toggle-field',fieldGroup],['toggle-synergy',synergyGroup],['toggle-routes',routeGroup],['toggle-live-trail',liveTrailGroup],['toggle-evidence',evidenceGroup]])if($(id))$(id).onchange=e=>{g.visible=e.target.checked;if(id==='toggle-synergy'){s.showSynergy=e.target.checked;rebuildSynergyArcs(lastSynergyResult?.synergyLinks||[]);}};
 bindMethodComparison();
 if($('model-gp-dst'))$('model-gp-dst').onclick=()=>setFieldModel('gp_dst');
 if($('model-max-legacy'))$('model-max-legacy').onclick=()=>setFieldModel('max_legacy');
 const cloudToggle=()=>{cloud.visible=$('toggle-cloud').checked&&!$('toggle-roof').checked;roof.visible=$('toggle-cloud').checked&&$('toggle-roof').checked};$('toggle-cloud').onchange=cloudToggle;$('toggle-roof').onchange=cloudToggle;
 document.querySelectorAll('[data-planner]').forEach(b=>b.onclick=()=>{s.algorithm=b.dataset.planner;document.querySelectorAll('[data-planner]').forEach(x=>x.classList.toggle('active',x===b));plan(true);save()});
 $('plan-now').onclick=()=>{if(s.mode==='dataset'){if(datasetReplay.view==='monitor')datasetReplay.setView('inspection');else datasetReplay.seek(datasetReplay.start);datasetReplay.playing=true;}else plan(true);};$('demo-play').onclick=()=>{if(s.mode==='dataset'){if(datasetReplay.time>=datasetReplay.end)datasetReplay.seek(datasetReplay.start);datasetReplay.playing=!datasetReplay.playing;return;}if(s.mode!=='demo'||s.time>=activeDemo().duration)reset(true);else s.playing=!s.playing;playIcon()};$('demo-reset').onclick=()=>s.mode==='dataset'?datasetReplay.seek(datasetReplay.start):reset(false);
 $('source-mode').onchange=e=>{if(e.target.value==='dataset'){enterDataset();return;}if(s.mode==='dataset'){s.nodes=s.beforeDataset.map(n=>({...n}));document.body.classList.remove('dataset-active','inspection-active');robotGroup.visible=true;routeGroup.visible=$('toggle-routes').checked;$('dataset-panel').hidden=true;document.querySelectorAll('[data-planner]').forEach(b=>b.disabled=false);$('record-demo').disabled=false;$('import-config').disabled=false;datasetSpatial=null;s.mode=e.target.value;buildFields();buildGrid();}s.mode=e.target.value;s.playing=false;s.connected=false;s.job++;$('live-settings').hidden=s.mode!=='live';if(!uavLive.enabled){clearLiveTrailMesh();if($('uav-live-hud'))$('uav-live-hud').hidden=true;}for(const r of Object.values(robots))r.object.visible=true;if(s.mode==='demo')reset(false);else{clearEvidence();clearRoutes();s.routes=null;s.nodes.forEach(n=>{n.risk=s.mode==='live'?0:n.initialRisk;n.known=s.mode!=='live'})}sourceLabels();playIcon();summary();if(s.mode==='live')poll();if(s.mode==='manual')plan(true)};
 $('connect-live').onclick=poll;
 if($('connect-uav'))$('connect-uav').onclick=()=>uavLive.enabled?disconnectUav():connectUav();
 if($('disable-uav-inspection'))$('disable-uav-inspection').onclick=()=>configureVisualInspection(false);
 if($('joint-standby'))$('joint-standby').onclick=()=>jointAction('/api/joint/standby');
 if($('joint-launch'))$('joint-launch').onclick=()=>jointAction('/api/joint/launch',{platforms:['uav','ugv'],auto_arm:false,force:lastJointState?.phase!=='STANDBY_READY'});
 if($('joint-abort'))$('joint-abort').onclick=()=>jointAction('/api/joint/abort');
 if($('joint-reset'))$('joint-reset').onclick=()=>jointAction('/api/joint/reset');
 setTimeout(function updateInspection(){pollVisualInspection();pollJointStatus();setTimeout(updateInspection,2000);},1500);
 if($('clear-uav-trail'))$('clear-uav-trail').onclick=clearUavTrail;
 if($('uav-hud-capture'))$('uav-hud-capture').onclick=captureUavFrame;
 if($('uav-hud-toggle'))$('uav-hud-toggle').onclick=()=>{const body=$('uav-hud-body');if(!body)return;body.hidden=!body.hidden;$('uav-hud-toggle').textContent=body.hidden?'+':'−'};
 if($('uav-hud-expand'))$('uav-hud-expand').onclick=()=>{if(!uavLive.lastCapture?.url){toast('尚未收到悬停观察回传帧');return;}$('evidence-title').textContent='UAV 悬停观察回传检测帧';$('evidence-image').src=uavLive.lastCapture.url;$('evidence-detail').textContent=(uavLive.lastCapture.caption||'')+' · '+($('uav-pose-readout')?.textContent||'');$('evidence-dialog').showModal()};
 $('view-top').onclick=()=>{camera.position.set(6.3,29,.001);controls.target.set(6.3,.6,0);controls.update();$('view-top').classList.add('active');$('view-orbit').classList.remove('active')};
 const resetView=()=>{camera.position.set(20,19,24);controls.target.set(6.1,.45,-.2);controls.update();$('view-orbit').classList.add('active');$('view-top').classList.remove('active')};$('view-orbit').onclick=resetView;$('view-reset').onclick=resetView;
 $('presentation').onclick=()=>{document.body.classList.toggle('film');resize();toast('按 Esc 返回操作界面')};$('fullscreen').onclick=()=>document.fullscreenElement?document.exitFullscreen():document.documentElement.requestFullscreen?.();$('record-demo').onclick=()=>s.recording?stopRecording():startRecording();
 $('close-evidence').onclick=()=>$('evidence-dialog').close();document.addEventListener('keydown',e=>{if(e.key==='Escape'){if(s.recording)stopRecording();document.body.classList.remove('film');resize()}});
 for(const [id,target]of [['configure','.node-section'],['overview','.system-summary'],['mission-tab','.planner']])$(id).onclick=()=>{document.querySelector(target).scrollIntoView({behavior:'smooth',block:'start'});document.querySelectorAll('.nav').forEach(b=>b.classList.toggle('active',b.id===id))};
 $('export-config').onclick=()=>{let a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify({version:1,nodes:s.nodes.map(n=>({...n,risk:n.initialRisk})),algorithm:s.algorithm},null,2)],{type:'application/json'}));a.download='cave-node-config.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000)};
 $('import-config').onclick=()=>$('config-file').click();
 $('config-file').onchange=async e=>{try{const config=JSON.parse(await e.target.files[0].text());if(config.nodes?.length!==15||new Set(config.nodes.map(n=>n.id)).size!==15)throw Error('需要 15 个唯一节点');for(const n of config.nodes)if(!meta.nodes.some(x=>x.id===n.id)||!types[n.type]||![n.x,n.y,n.z,n.risk,n.radius].every(Number.isFinite)||n.risk<0||n.risk>1||n.radius<.3||n.radius>4)throw Error('节点参数无效');s.nodes=config.nodes.map(n=>({...snapMonitoringNode(nav,n),initialRisk:n.risk}));reset();buildFields();buildGrid();save();toast('已导入节点配置，位置已限制在隧道与洞口可用空间')}catch(err){toast('导入失败：'+err.message)}};
 let drag=null;const mouseRay=e=>{mouse.set(e.offsetX/host.clientWidth*2-1,-e.offsetY/host.clientHeight*2+1);ray.setFromCamera(mouse,camera)};
 canvas.addEventListener('pointerdown',e=>{if(s.mode==='dataset'||!e.shiftKey)return;mouseRay(e);let hit=ray.intersectObjects(nodeGroup.children,true)[0];if(!hit)return;let o=hit.object;while(o.parent!==nodeGroup)o=o.parent;select(o.userData.nodeId);drag=s.nodes.find(n=>n.id===o.userData.nodeId);controls.enabled=false;canvas.setPointerCapture(e.pointerId)});
 canvas.addEventListener('pointermove',e=>{if(!drag)return;mouseRay(e);let p=new T.Vector3();if(ray.ray.intersectPlane(new T.Plane(new T.Vector3(0,1,0),-drag.z),p)){drag.x=+p.x.toFixed(2);drag.y=+(-p.z).toFixed(2)}});
 canvas.addEventListener('pointerup',()=>{if(!drag)return;Object.assign(drag,snapMonitoringNode(nav,drag));drag=null;controls.enabled=true;buildFields();select(s.selected);plan(true);save()});
 canvas.addEventListener('click',e=>{if(e.shiftKey)return;mouseRay(e);let hit=ray.intersectObjects(nodeGroup.children,true)[0];if(hit){let o=hit.object;while(o.parent!==nodeGroup)o=o.parent;select(o.userData.nodeId)}});
}
function animate(now){
 requestAnimationFrame(animate);let dt=Math.min(.06,(now-lastFrame)/1000||.016);lastFrame=now;frames++;
 if(now-lastFPS>1000){fps=Math.round(frames*1000/(now-lastFPS));$('fps').textContent=fps+' FPS';frames=0;lastFPS=now}
 if(s.mode==='dataset')datasetReplay?.tick(dt);demo(dt);updateFields(dt);moveRobots();demoEvidence();if(!s.recording)controls.update();
 if(s.recording){const target=new T.Vector3(6.1,.45,-.2);camera.position.copy(new T.Vector3(12,16,21).applyAxisAngle(new T.Vector3(0,1,0),-.10+(s.mode==='dataset'?datasetReplay.time-datasetReplay.start:s.time)*.004)).add(target);camera.lookAt(target)}
 renderer.render(scene,camera);labels();drawRecording();if(s.recording&&s.mode==='dataset'&&datasetReplay.time>=datasetReplay.end)stopRecording();
 if(now-lastUI>200){summary();renderTheoryDiagnostics(s.selected);$('clock').textContent=new Date().toLocaleTimeString('en-GB',{hour12:false,timeZone:'Asia/Shanghai'});lastUI=now}
 if(s.mode==='live'&&now-lastPoll>(failures?1500:100)){poll();lastPoll=now}
 if(uavLive.enabled&&now-uavLive.lastPoll>(uavLive.failures?1500:200)){pollUav();uavLive.lastPoll=now}
}

function applyInspectionCalibration(e){
 if(!e.accepted||datasetReplay?.view!=='inspection')return;
 const n=s.nodes.find(n=>n.id===e.nodeId);if(!n?.dataset)return;
 n.dataset={...n.dataset,bias:e.after,corrected:n.dataset.aux-e.after,bias_sd:e.posterior_sd};
 const delta=Math.abs(n.dataset.corrected),aux=n.type==='inclination'?(delta-.15)/.95:(delta-2)/12;
 n.risk=T.MathUtils.clamp(Math.max((n.dataset.velocity-.18)/.67,aux,n.dataset.wet||0),0,1);
}

async function enterDataset(){
 try{
  if(!datasetReplay)datasetReplay=new DatasetReplay({
   onReset:registry=>{const inspection=datasetReplay.view==='inspection';s.inspectionTargets=inspection?(datasetReplay.clip.reference_points||[]).map(n=>({...n,risk:datasetReplay.clip.targets.find(t=>t.id===n.id)?.risk||.08,demoRisk:datasetReplay.clip.targets.find(t=>t.id===n.id)?.risk||.08})):[];document.body.classList.toggle('inspection-active',inspection);robotGroup.visible=inspection;routeGroup.visible=inspection&&$('toggle-routes').checked;$('mode-note').textContent=inspection?'Dataset0 / 覆盖巡检演示 / P01–P06 为参考点':'Dataset0 / 原始观测回放 / 通道内连续风险展示';$('record-demo').disabled=!inspection;$('plan-now').innerHTML=inspection?'重播当前巡检 <span>↗</span>':'演示巡检 1× <span>↗</span>';clearEvidence();clearRoutes();s.routes=null;s.job++;signature='';s.nodes=registry.map(r=>{const base=meta.nodes.find(n=>n.id===r.id);return {...snapMonitoringNode(nav,base),sourcePosition:{x:r.x,y:r.y,z:r.display_floor_z},risk:0,initialRisk:0,enabled:true,known:!r.role.includes('validation'),validation_only:r.role==='validation_only',demoRisk:inspection?(datasetReplay.clip.targets?.find(t=>t.id===r.id)?.risk||.08):undefined};});s.starts=startsFor(nav,activeDemo());positionRobots();for(const m of datasetReplay.missions){if(m.start_s>datasetReplay.time)break;for(const r of m.route.robots)if(r.path.length)robots[r.name].object.position.copy(v3(datasetReplay.time>=m.end_s?r.path.at(-1):r.path[0]));}buildFields();buildGrid();},
   onFrame:(f,spatial)=>{datasetSpatial=spatial;for(const n of s.nodes){n.dataset=f.nodes.find(v=>v.node_id===n.id);n.risk=n.dataset?.risk??0;n.known=n.dataset?.known??false;}s.time=f.time_s;if(datasetReplay.view==='inspection')for(const e of datasetReplay.feedback)if(e.mission_id===datasetReplay.clip.id&&e.time_s<=datasetReplay.time)applyInspectionCalibration(e);summary();},
   onRoute:m=>{if(datasetReplay.view!=='inspection'){clearRoutes();s.routes=null;return;}if(m.observed_nodes)for(const n of s.nodes){const observed=m.observed_nodes.find(v=>v.node_id===n.id);if(observed){n.dataset=observed;n.risk=observed.risk;n.known=observed.known;}}s.datasetMissionStart=m.start_s;showRoutes(m.route);$('planning-state').textContent=m.coverage_demo?'左洞口进入 · 几何覆盖 '+(m.coverage.fraction*100).toFixed(1)+'%':'Dataset0 / 观测触发 Theta* · 碰撞检查通过';},
   onEvidence:e=>{if(datasetReplay.view!=='inspection')return;if(e.accepted){const n=s.nodes.find(n=>n.id===e.nodeId);if(n?.dataset){n.dataset={...n.dataset,bias:e.after,corrected:n.dataset.aux-e.after,bias_sd:e.posterior_sd};const delta=Math.abs(n.dataset.corrected),aux=n.type==='inclination'?(delta-.15)/.95:(delta-2)/12;n.risk=T.MathUtils.clamp(Math.max((n.dataset.velocity-.18)/.67,aux,n.dataset.wet||0),0,1);if($('dataset-node-data')&&s.selected===n.id)$('dataset-node-data').textContent=datasetReplay.selected(n.id)+'\n回传后偏移 '+e.after.toFixed(3)+' '+e.reference_unit;}}if(!s.evidence.some(x=>x.id===e.id)){if(s.evidence.length>=4){const old=s.evidence.shift();old.label.remove();}addEvidence({...e,caption:e.accepted?'合成同位置参考测量通过质量门控；偏移 '+e.before+' → '+e.after+' '+e.reference_unit:'仅有视觉线索，未用于校准固定传感器',simulated:true});}},
   onStatus:f=>{if($('dataset-node-data'))$('dataset-node-data').textContent=datasetReplay.selected(s.selected);$('film-title').textContent='Dataset0 / Day '+(f.stage+1);$('film-detail').textContent='Synthetic observations → sampling → constrained route → reference calibration';}
  });
  await datasetReplay.load();if(s.mode!=='dataset')s.beforeDataset=s.nodes.map(n=>({...n}));s.mode='dataset';s.playing=false;s.connected=false;if(!uavLive.enabled){clearLiveTrailMesh();if($('uav-live-hud'))$('uav-live-hud').hidden=true;}for(const r of Object.values(robots))r.object.visible=true;datasetSpatial=datasetReplay.spatial;datasetReplay.enter();$('source-mode').value='dataset';$('live-settings').hidden=true;$('dataset-panel').hidden=false;document.body.classList.add('dataset-active');document.querySelectorAll('[data-planner]').forEach(b=>{b.disabled=true;b.classList.toggle('active',b.dataset.planner==='theta')});$('record-demo').disabled=true;$('import-config').disabled=true;sourceLabels();
 }catch(e){toast('Dataset0 载入失败：'+e.message);console.error(e);}
}

async function init(){
 try{
  [meta,nav,assets]=await Promise.all(['assets/map-meta.json','assets/navigation.json','assets/evidence.json'].map(url=>fetch(url).then(r=>{if(!r.ok)throw Error(url);return r.json()})));
  try{const data=await fetch('assets/dataset-scale.json').then(r=>r.json());if(data.scale>=.5&&data.scale<=2)datasetScale=data.scale;}catch{}
  try{const fr=await fetch(FIELD_DEMO.replayUrl);if(fr.ok)fieldReplay.data=await fr.json();}catch{}
  s.nodes=meta.nodes.map(n=>({...n,initialRisk:n.risk}));
  try{const saved=JSON.parse(localStorage.getItem('cave-config-v2'));if(saved){s.colorBySensor=Boolean(saved.colorBySensor);s.sensorFilter=SENSOR_TYPES[saved.sensorFilter]?saved.sensorFilter:'all';}if(saved?.nodes?.length===15)s.nodes=meta.nodes.map(base=>{const n=saved.nodes.find(n=>n.id===base.id)||base;return {...snapMonitoringNode(nav,{...base,...n,...(saved.layoutVersion===meta.default_layout_version?{}:{x:base.x,y:base.y,z:base.z})}),initialRisk:n.initialRisk??n.risk}})}catch{}
  save();
  s.starts=startsFor(nav,activeDemo());
  buildCloud(new Float32Array(await fetch('assets/cave-points.bin').then(r=>r.arrayBuffer())));buildFields();buildGrid();buildRobots();bind();reset(false);
  worker=new Worker(new URL('./planner-worker.js',import.meta.url),{type:'module'});worker.onmessage=e=>{if(e.data.id!==s.job)return;if(e.data.error){$('planning-state').textContent='规划失败';toast(e.data.error);return}s.routeStart=performance.now();showRoutes(e.data)};worker.onerror=e=>{toast('规划器加载失败：'+e.message)};
  $('point-count').textContent=meta.display_points.toLocaleString()+' PTS';$('loading').hidden=true;resize();summary();requestAnimationFrame(animate);
  window.CaveMonitor={version:'2.0',setFieldModel,getTheoryState:()=>({fieldModel:s.fieldModel,gpNodes:lastGpResult?Object.fromEntries(lastGpResult.nodeStats):{},synergyNodes:lastSynergyResult?Object.fromEntries(lastSynergyResult.nodeFusion):{},synergyLinks:(lastSynergyResult?.synergyLinks||[]).map(l=>({from:l.from.id,to:l.to.id,strength:l.strength,distance:l.distance,label:l.label}))}),setSensorView,connectUav,disconnectUav,clearUavTrail,getUavState:()=>({enabled:uavLive.enabled,connected:uavLive.connected,pose:uavLive.pose,trajectoryLength:uavLive.trajectory.length,segmentation:uavLive.segmentation,ugv:ugvLive}),getFieldState:()=>fields.map(f=>({id:f.node.id,type:f.node.type,visible:f.mesh.visible,cells:f.cells.map(c=>({key:c.key,parent:c.parent,x:c.x,y:c.y,...lastGpResult?.cellResults.get(c.key)}))})),getState:()=>({colorBySensor:s.colorBySensor,sensorFilter:s.sensorFilter,fieldModel:s.fieldModel,demo:activeDemo().id,starts:s.starts,nodes:s.nodes.map(n=>({...n})),mode:s.mode,routes:s.routes,fps,recording:s.recording,time:s.time}),updateNode:(id,patch)=>{let n=s.nodes.find(n=>n.id===id);if(!n)throw Error('Unknown node');for(const k of ['x','y','z','risk','radius'])if(k in patch&&!Number.isFinite(patch[k]))throw Error('Invalid '+k);Object.assign(n,patch);if('x' in patch||'y' in patch)Object.assign(n,snapMonitoringNode(nav,n));n.risk=T.MathUtils.clamp(n.risk,0,1);buildFields();updateSensorLegend();plan()},addEvidence,setDemo:index=>{if(s.recording)throw Error('Stop recording before switching demo');const byId=typeof index==='string'?ALL_DEMOS.findIndex(d=>d.id===index):-1;s.demoIndex=byId>=0?byId:Math.max(0,Math.min(ALL_DEMOS.length-1,Math.floor(Number(index)||0)));$('demo-selector').value=s.demoIndex;reset(false)},resetDemo:reset,startRecording,stopRecording};
  $('dataset-seek').oninput=e=>datasetReplay?.seekDisplay(+e.target.value);$('dataset-view-monitor').onclick=()=>datasetReplay?.setView('monitor');$('dataset-view-inspection').onclick=()=>datasetReplay?.setView('inspection');$('inspection-selector').onchange=e=>datasetReplay?.selectClip(+e.target.value);$('dataset-local-focus').onchange=e=>{datasetReplay.localFocus=e.target.checked;datasetReplay.update(true);};$('dataset-speed').onchange=e=>{if(datasetReplay)datasetReplay.speed=+e.target.value};$('dataset-late').onclick=()=>datasetReplay?.seek(172800);
   window.CaveMonitor.setDatasetTime=t=>datasetReplay?.seek(t);window.CaveMonitor.getDatasetState=()=>datasetReplay?{time:datasetReplay.time,manifest:datasetReplay.manifest,frame:datasetReplay.frames?.[datasetReplay.index]}:null;
   const qs=new URLSearchParams(location.search);
   if(qs.has('demo')){const dv=qs.get('demo');const bi=ALL_DEMOS.findIndex(d=>d.id===dv);s.demoIndex=bi>=0?bi:Math.max(0,Math.min(ALL_DEMOS.length-1,Number(dv)||0));$('demo-selector').value=s.demoIndex;reset(false);}
   if(qs.get('source')!=='demo')await enterDataset();
   if(qs.get('source')==='inspection')datasetReplay.setView('inspection');
   if(qs.get('uav')==='1')connectUav();
   if(qs.get('autoplay')==='1'){if(s.mode==='dataset')datasetReplay.playing=true;else reset(true);}
 }catch(e){$('loading').textContent='场景加载失败：'+e.message;console.error(e)}
}
init();
