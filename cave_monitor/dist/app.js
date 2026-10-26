import * as T from 'three';
import {OrbitControls} from 'three/addons/controls/OrbitControls.js';
import {DEMOS,riskAt,startsFor} from './scenarios.js';
import {floorAt,clearance} from './navigation.js';
const $=id=>document.getElementById(id),types={distance:'振动 / 位移',inclination:'振动 / 倾角',environment:'振动 / 环境',temperature:'振动 / 温湿度',water:'振动 / 水浸'};
const s={demoIndex:0,starts:null,nodes:[],selected:4,mode:'demo',algorithm:'theta',time:0,playing:false,stage:0,job:0,routes:null,evidence:[],recording:false,connected:false};
let meta,nav,assets,fields=[],cloud,roof,worker,robots={},routeObjects=[],signature='',lastFrame=0,lastUI=0,lastFPS=0,frames=0,fps=0,lastPoll=0,busy=false,failures=0,toastTimer;
const host=$('viewport'),canvas=$('scene'),scene=new T.Scene();
let renderer;try{renderer=new T.WebGLRenderer({canvas,antialias:true,alpha:true,preserveDrawingBuffer:true,powerPreference:'high-performance'})}catch(e){$('loading').textContent='WebGL 不可用，请开启浏览器硬件加速';throw e}
renderer.setPixelRatio(Math.min(devicePixelRatio,2));renderer.setClearColor(0x080c0d,0);renderer.outputColorSpace=T.SRGBColorSpace;
const camera=new T.PerspectiveCamera(43,1,.05,140);camera.position.set(20,19,24);
const controls=new OrbitControls(camera,canvas);controls.enableDamping=true;controls.minDistance=3;controls.maxDistance=65;controls.maxPolarAngle=Math.PI*.49;controls.target.set(6.1,.45,-.2);
scene.add(new T.AmbientLight(0xffffff,1.6));const light=new T.DirectionalLight(0xffffff,3);light.position.set(-8,20,12);scene.add(light);
const fill=new T.DirectionalLight(0x9fb8a9,.8);fill.position.set(15,5,-12);scene.add(fill);
const fieldGroup=new T.Group(),nodeGroup=new T.Group(),routeGroup=new T.Group(),evidenceGroup=new T.Group(),robotGroup=new T.Group();scene.add(fieldGroup,nodeGroup,routeGroup,evidenceGroup,robotGroup);
const dummy=new T.Object3D(),temp=new T.Vector3(),ray=new T.Raycaster(),mouse=new T.Vector2();
const v3=(n,h=0)=>new T.Vector3(n.x,n.z+h,-n.y);
function toast(text){$('toast').textContent=text;$('toast').classList.add('show');clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').classList.remove('show'),3500)}
function resize(){let w=host.clientWidth,h=host.clientHeight;renderer.setSize(w,h,false);camera.aspect=w/h;camera.updateProjectionMatrix()}new ResizeObserver(resize).observe(host);
function cell(x,y){const a=Math.floor((x-nav.origin[0])/nav.resolution),b=Math.floor((y-nav.origin[1])/nav.resolution);return a>=0&&b>=0&&a<nav.width&&b<nav.height?b*nav.width+a:-1}
function floor(x,y,z=0){return cell(x,y)>=0?floorAt(nav,x,y):z}
const activeDemo=()=>DEMOS[s.demoIndex];
const clockTime=t=>String(Math.floor(t/60)).padStart(2,'0')+':'+String(Math.floor(t%60)).padStart(2,'0');
function positionRobots(){s.starts=startsFor(nav,activeDemo());for(const [name,r] of Object.entries(robots))r.object.position.copy(v3(s.starts[name],clearance(nav,name)));$('demo-starts').textContent=Object.entries(s.starts).map(([name,p])=>name.toUpperCase()+' ('+p.x.toFixed(1)+', '+p.y.toFixed(1)+')').join(' · ')}
function save(){try{localStorage.setItem('cave-config-v2',JSON.stringify({layoutVersion:meta.default_layout_version,nodes:s.nodes.map(n=>({...n,risk:n.initialRisk})),algorithm:s.algorithm}))}catch{}}
function buildCloud(data){
 const all=[],colors=[],low=[],lowColors=[];
 for(let i=0;i<data.length;i+=3){const x=data[i],y=data[i+1],z=data[i+2],h=z-floor(x,y),c=h<.3?.18:h>3.4?.32:.65;all.push(x,z,-y);colors.push(c*.94,c,c*.97);if(h<3.35){low.push(x,z,-y);lowColors.push(c*.94,c,c*.97)}}
 const make=(p,c)=>{let g=new T.BufferGeometry();g.setAttribute('position',new T.Float32BufferAttribute(p,3));g.setAttribute('color',new T.Float32BufferAttribute(c,3));return new T.Points(g,new T.PointsMaterial({size:.032,vertexColors:true,transparent:true,opacity:.9,depthWrite:false}))};
 cloud=make(low,lowColors);roof=make(all,colors);roof.visible=false;scene.add(cloud,roof);
 const pts=[];for(let x=-6;x<18;x+=.55)for(let y=-6;y<7;y+=.55)pts.push(x,-.34,-y);let g=new T.BufferGeometry();g.setAttribute('position',new T.Float32BufferAttribute(pts,3));scene.add(new T.Points(g,new T.PointsMaterial({color:0x294534,size:.017,transparent:true,opacity:.5})));
}
function dispose(o){o.traverse?.(x=>{x.geometry?.dispose();x.material?.map?.dispose();x.material?.dispose()})}
function buildFields(){
 for(const f of fields){fieldGroup.remove(f.mesh);dispose(f.mesh);nodeGroup.remove(f.marker);dispose(f.marker);f.label.remove()}fields=[];
 // Flat-top hexagons share a world lattice and a single owner per cell.
 const step=.205,owners=new Map(),nodeCells=new Map(s.nodes.map(n=>[n.id,[]]));
 for(const n of s.nodes.filter(n=>n.enabled)){
  const r=n.radius,k0=Math.floor((n.x-r)/(1.5*step)),k1=Math.ceil((n.x+r)/(1.5*step));
  for(let k=k0;k<=k1;k++){
   const q0=Math.floor((n.y-r)/(Math.sqrt(3)*step)-k/2),q1=Math.ceil((n.y+r)/(Math.sqrt(3)*step)-k/2);
   for(let q=q0;q<=q1;q++){
    const x=step*1.5*k,y=step*Math.sqrt(3)*(q+k/2),d=Math.hypot(x-n.x,y-n.y),i=cell(x,y),key=k+':'+q;
    if(d>r||i<0||!nav.air[i])continue;
    const score=d/r,previous=owners.get(key);
    if(!previous||score<previous.score)owners.set(key,{id:n.id,score,x,y,z:floor(x,y,n.z)+.018,w:(1-score)**1.35});
   }
  }
 }
 for(const c of owners.values())nodeCells.get(c.id).push(c);
 for(const n of s.nodes){
  const cells=nodeCells.get(n.id);
  const geo=new T.CylinderGeometry(step,step,1,6);geo.rotateY(Math.PI/6);
  const mesh=new T.InstancedMesh(geo,new T.MeshStandardMaterial({color:0xe7ece9,roughness:.82,transparent:true,opacity:.95}),cells.length);mesh.instanceMatrix.setUsage(T.DynamicDrawUsage);mesh.frustumCulled=false;fieldGroup.add(mesh);
  const marker=new T.Group();marker.position.copy(v3(n));marker.userData.nodeId=n.id;
  const ring=new T.Mesh(new T.RingGeometry(.18,.21,40),new T.MeshBasicMaterial({color:0x9ab9a6,side:T.DoubleSide}));ring.rotation.x=-Math.PI/2;ring.position.y=.04;marker.add(ring);
  const pin=new T.Mesh(new T.OctahedronGeometry(.11),new T.MeshStandardMaterial({color:0xdcebe2}));pin.position.y=.5;marker.add(pin);
  const stem=new T.Line(new T.BufferGeometry().setFromPoints([new T.Vector3(0,.05,0),new T.Vector3(0,.5,0)]),new T.LineBasicMaterial({color:0x829d8b}));marker.add(stem);nodeGroup.add(marker);
  const label=document.createElement('button');label.className='node-label';label.textContent=n.name;label.ariaLabel='选择节点 '+n.name;label.onclick=()=>select(n.id);$('labels').appendChild(label);
  fields.push({node:n,cells,mesh,marker,ring,pin,label,value:n.risk});
 }updateFields(1);
}
function updateFields(dt){for(const f of fields){const n=f.node;f.mesh.material.opacity=s.mode==='live'&&(!s.connected||!n.known)?.16:.95;f.label.textContent=n.name+(s.mode==='live'&&(!s.connected||!n.known)?' · —':'');f.value=T.MathUtils.damp(f.value,n.risk,5,dt);f.cells.forEach((c,i)=>{let h=.035+f.value*(.35+2.4*c.w);dummy.position.set(c.x,c.z+h/2,-c.y);dummy.scale.set(1,h,1);dummy.updateMatrix();f.mesh.setMatrixAt(i,dummy.matrix)});f.mesh.instanceMatrix.needsUpdate=true;f.mesh.visible=f.marker.visible=n.enabled;f.label.style.display=n.enabled?'':'none';f.pin.position.y=.6+f.value*2.5;f.pin.material.color.setHex(n.risk>=.45?0xff6558:0xe3ece6);f.ring.material.color.setHex(n.id===s.selected?0xe5f5e9:n.risk>=.45?0xf97567:0x719380);f.label.classList.toggle('risky',n.risk>=.45);f.label.classList.toggle('selected',n.id===s.selected)}}
function project(p){temp.copy(p).project(camera);return {x:(temp.x*.5+.5)*host.clientWidth,y:(-.5*temp.y+.5)*host.clientHeight,visible:Math.abs(temp.z)<1}}
function labels(){for(const f of fields){let p=project(v3(f.node,.98+f.value*2.45));Object.assign(f.label.style,{left:p.x+'px',top:p.y+'px',visibility:p.visible?'visible':'hidden'})}for(const e of s.evidence){let p=project(v3(e.node,1.35));Object.assign(e.label.style,{left:p.x+'px',top:p.y+'px',display:evidenceGroup.visible&&p.visible?'':'none'})}for(const r of Object.values(robots)){let p=project(r.object.position.clone().add(new T.Vector3(0,.4,0)));Object.assign(r.label.style,{left:p.x+'px',top:p.y+'px',visibility:p.visible?'visible':'hidden'})}}
function select(id){
 s.selected=id;const n=s.nodes.find(n=>n.id===id);$('node-editor').innerHTML='<div class="editor-header"><b>'+n.name+' / 固定监测</b><span class="mono" id="selected-score">'+Math.round(n.risk*100)+' / 100</span></div><label>节点类型<select id="edit-type">'+Object.entries(types).map(([k,v])=>'<option value="'+k+'" '+(n.type===k?'selected':'')+'>'+v+'</option>').join('')+'</select></label><div class="xyz">'+['x','y','z'].map(k=>'<label>'+k.toUpperCase()+'<input id="edit-'+k+'" type="number" step=".1" value="'+n[k].toFixed(2)+'" aria-label="节点 '+k+' 坐标"></label>').join('')+'</div><label>覆盖半径 / m<input id="edit-radius" type="number" min=".3" max="4" step=".1" value="'+n.radius+'"></label><label>初始风险<input id="edit-risk" type="range" min="0" max="100" value="'+Math.round(n.initialRisk*100)+'"></label><label>启用节点<input id="edit-enabled" type="checkbox" '+(n.enabled?'checked':'')+'></label><p class="help">柱高表示风险的空间估计。Shift + 拖动节点可定位。实时风险由网关更新。</p>';
 document.querySelectorAll('#node-grid button').forEach(b=>b.classList.toggle('active',+b.dataset.id===id));
 $('edit-type').onchange=e=>{n.type=e.target.value;save()};
 for(const k of ['x','y','z'])$('edit-'+k).onchange=e=>{if(!Number.isFinite(+e.target.value))return;n[k]=+e.target.value;if(k!=='z')n.z=floor(n.x,n.y,n.z);buildFields();select(id);plan(true);save()};
 $('edit-radius').onchange=e=>{n.radius=Math.max(.3,Math.min(4,+e.target.value||1));buildFields();save()};
 $('edit-risk').oninput=e=>{n.initialRisk=+e.target.value/100;if(s.mode!=='live'){s.playing=false;n.risk=n.initialRisk;summary();plan();playIcon()}save()};
 $('edit-enabled').onchange=e=>{n.enabled=e.target.checked;buildFields();summary();plan();save()};
}
function buildGrid(){$('node-grid').innerHTML='';for(const n of s.nodes){let b=document.createElement('button');b.textContent=n.name;b.dataset.id=n.id;b.onclick=()=>select(n.id);$('node-grid').appendChild(b)}select(s.selected)}
function summary(){
 const active=s.nodes.filter(n=>n.enabled),risks=active.filter(n=>n.risk>=.45&&(s.mode!=='live'||n.known&&s.connected));$('active-count').textContent=String(active.length).padStart(2,'0');$('risk-count').textContent=String(risks.length).padStart(2,'0');$('status-text').textContent=s.mode==='live'&&!s.connected?'等待网关数据':s.mode==='live'&&active.filter(n=>n.known).length<active.length?'在线 '+active.filter(n=>n.known).length+' / '+active.length+' · 部分节点无新数据':risks.length?risks.length+' 个节点需移动平台核验':'全部节点处于低风险';
 document.querySelectorAll('#node-grid button').forEach(b=>b.classList.toggle('warn',s.nodes.find(n=>n.id===+b.dataset.id)?.risk>=.45));
 if($('selected-score'))$('selected-score').textContent=Math.round(s.nodes.find(n=>n.id===s.selected).risk*100)+' / 100';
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
 const fallback=result.robots.reduce((v,r)=>v+r.fallbacks,0),failed=result.robots.flatMap(r=>r.unreachable);
 $('planning-state').textContent=failed.length?'部分点位不可达':fallback?'已规划 · 含 Theta* 回退':'已规划 · 几何碰撞检查通过';$('planning-time').textContent=result.ms.toFixed(0)+' ms';
 if(fallback)toast('采样预算内部分路径未收敛，已回退至 Theta*');
}
function plan(force=false){
 if(!worker||!nav)return;let key=activeDemo().id+'|'+JSON.stringify(s.starts)+'|'+s.algorithm+'|'+s.nodes.filter(n=>n.enabled&&n.risk>=.45&&(s.mode!=='live'||n.known&&s.connected)).map(n=>n.id+':'+n.x+':'+n.y).join(',');
 if(!force&&key===signature)return;signature=key;
 if(!s.nodes.some(n=>n.enabled&&n.risk>=.45&&(s.mode!=='live'||n.known&&s.connected))){s.job++;clearRoutes();s.routes=null;$('planning-state').textContent='等待风险触发';$('uav-distance').textContent=$('ugv-distance').textContent='STANDBY';return}
 $('planning-state').textContent='正在搜索可通行路线…';worker.postMessage({id:++s.job,algorithm:s.algorithm,navigation:nav,nodes:s.nodes.map(n=>({...n,enabled:n.enabled&&(s.mode!=='live'||n.known&&s.connected)})),starts:s.starts,seed:activeDemo().seed});
}
function moveRobots(){
 for(const [name,r] of Object.entries(robots)){
  if(r.path.length<2)continue;
  const elapsed=s.mode==='demo'?Math.max(0,s.time-13):(performance.now()-(s.routeStart||performance.now()))/1000;
  // Demo playback finishes each route in 40 s; this is display timing, not a velocity command.
  const d=Math.min(r.distance,s.mode==='demo'?r.distance*elapsed/40:elapsed*(name==='uav'?.82:.45));r.traveled=d;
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
 const node=s.nodes.find(n=>n.id===event.nodeId);if(!node)throw Error('Unknown evidence node');
 const item={...event,node},label=document.createElement('button');label.className='evidence-label';
 const img=document.createElement('img');img.alt='巡检风险图像'+(event.simulated?'，标注为示意':'');label.appendChild(img);
 const badge=document.createElement('b');badge.className='evidence-badge';badge.textContent=event.simulated?'DEMO':'CAPTURE';label.appendChild(badge);
 const caption=document.createElement('span');caption.textContent=node.name+' · '+(event.defect||'现场图像');label.appendChild(caption);
 const score=document.createElement('small');score.textContent=event.confidence!=null?'CONF '+Math.round(event.confidence*100)+'%'+(event.simulated?' · 示意':''):event.simulated?'示意图像':'现场回传';label.appendChild(score);
 const source=new Image();source.onload=()=>{const annotated=document.createElement('canvas');annotated.width=source.naturalWidth;annotated.height=source.naturalHeight;const ctx=annotated.getContext('2d');ctx.drawImage(source,0,0);drawDetection(ctx,0,0,annotated.width,annotated.height,event);img.src=annotated.toDataURL('image/jpeg',.92)};source.onerror=()=>{img.src=event.url};source.src=event.url;
 label.onclick=()=>{$('evidence-title').textContent=node.name+' / '+(event.defect||'现场图像');$('evidence-image').src=img.src||event.url;$('evidence-detail').textContent=(event.simulated?'示意标注 · 未运行实际检测算法。 ':'')+(event.defect||'')+(event.confidence!=null?' · 置信度 '+Math.round(event.confidence*100)+'%':'')+' · '+(event.caption||'现场回传图像');$('evidence-dialog').showModal()};
 item.label=label;item.image=img;$('labels').appendChild(label);s.evidence.push(item);
}
function demoEvidence(){
 if(s.mode!=='demo'||s.time<23)return;
 for(const robot of Object.values(robots))for(const visit of robot.visits||[]){
  const id=activeDemo().id+'-'+visit.id;if(robot.traveled+.02<visit.distance||s.evidence.some(e=>e.id===id))continue;
  const index=activeDemo().targets.findIndex(t=>t.id===visit.id);addEvidence({...assets[(index+s.demoIndex)%assets.length],id,nodeId:visit.id,simulated:true});
 }
}
function playIcon(){$('demo-play').textContent=s.playing?'Ⅱ':'▶';$('demo-play').ariaLabel=s.playing?'暂停演示':'播放演示'}
function sourceLabels(){$('source-label').textContent={demo:'演示模式',manual:'手动调试',live:s.connected?'网关已连接':'网关未连接'}[s.mode];$('mode-note').textContent={demo:'DEMO · 风险变化为演示数据',manual:'MANUAL · 手动风险调试',live:s.connected?'LIVE · 风险来自固定传感器':'LIVE · 未连接 / 请勿将缓存值视为实时数据'}[s.mode]}
function reset(playing=false){
 s.time=0;s.stage=0;s.playing=playing;s.mode='demo';s.connected=false;s.job++;$('source-mode').value='demo';$('live-settings').hidden=true;signature='';clearRoutes();clearEvidence();s.routes=null;
 for(const n of s.nodes)n.risk=n.initialRisk;for(const [name,r]of Object.entries(robots))r.object.position.copy(v3(s.starts[name],clearance(nav,name)));
 $('uav-distance').textContent=$('ugv-distance').textContent='STANDBY';$('planning-state').textContent='等待风险触发';$('planning-time').textContent='— ms';sourceLabels();playIcon();summary();
}
function demo(dt){
 if(s.mode!=='demo')return;const demo=activeDemo();if(s.playing)s.time=Math.min(demo.duration,s.time+dt);
 const t=s.time,stage=t<7?0:t<13?1:t<23?2:3;s.stage=stage;
 for(const n of s.nodes)n.risk=riskAt(demo,n,t);
 if(t>=13)plan();
 if(t>=demo.duration&&s.playing){s.playing=false;playIcon();if(s.recording)setTimeout(stopRecording,600)}
 const titles=['01 / Baseline monitoring','02 / Staggered risk emergence','03 / Cave-mouth detour planning','04 / Illustrative visual inspection'];
 const details=[demo.name+' · 15 fixed nodes / two independent starts',demo.targets.length+' nodes rise at different rates; near-simultaneous threshold crossing','Full-height walls / west-mouth access only / UAV 1.10 m AGL','Floating evidence / synthetic boxes, types and confidence'];
 $('film-title').textContent=titles[stage];$('film-detail').textContent=details[stage];
 $('demo-title').textContent=[demo.name+' · 低风险基线','不同速率上升 · '+demo.targets.length+' 个风险点','空地协同 · 经洞口绕行','悬浮图像 · 风险检测示意'][stage];
 $('timeline-progress').style.width=(t/demo.duration*100)+'%';document.querySelectorAll('[data-stage]').forEach(e=>e.classList.toggle('active',+e.dataset.stage<=stage));$('demo-time').textContent=clockTime(t)+' / '+clockTime(demo.duration);
}

async function poll(){
 if(busy||s.mode!=='live')return;busy=true;
 try{
  const r=await fetch('/api/live?gateway='+encodeURIComponent($('gateway-url').value),{signal:AbortSignal.timeout(2200)});if(!r.ok)throw Error(await r.text());
  const p=await r.json();if(!Array.isArray(p.risks))throw Error('快照缺少 risks');if(p.status?.connected===false)throw Error('网关串口未连接');
  for(const risk of p.risks){const n=s.nodes.find(n=>n.id===risk.node_id);if(!n)continue;n.known=typeof risk.updated_at==='number'&&Date.now()/1000-risk.updated_at<15;if(!n.known)continue;const value=typeof risk.score==='number'?risk.score/100:typeof risk.risk_score==='number'?risk.risk_score/100:null;if(value!=null)n.risk=T.MathUtils.clamp(value,0,1);n.lastUpdate=Date.now();n.liveLevel=risk.level}
  s.connected=true;failures=0;const ev=await fetch('/api/evidence').then(r=>r.json());for(const item of ev.events||[])if(!s.evidence.some(e=>e.id===item.id))addEvidence(item);$('live-message').textContent='已连接 · 10 Hz 快照 / 节点上报 0.5–3 s';plan();
 }catch(e){s.connected=false;failures++;for(const n of s.nodes)n.known=false;$('live-message').textContent='连接失败：'+e.message}
 busy=false;sourceLabels();
}

let recorder,recordCanvas,recordContext,chunks=[];
function drawRecording(){
 if(!s.recording)return;const c=recordContext,w=1920,h=1080;c.fillStyle='#080c0d';c.fillRect(0,0,w,h);
 const scale=Math.min(w/canvas.width,h/canvas.height),dw=canvas.width*scale,dh=canvas.height*scale,ox=(w-dw)/2,oy=(h-dh)/2;c.drawImage(canvas,ox,oy,dw,dh);
 const pos=p=>({x:ox+p.x/host.clientWidth*dw,y:oy+p.y/host.clientHeight*dh});
 for(const f of fields){if(!f.node.enabled)continue;let p=project(v3(f.node,.98+f.value*2.45)),q=pos(p);if(!p.visible)continue;c.fillStyle=f.node.risk>=.45?'#ff9689':'#dceee0';c.font='13px Consolas';c.fillText(f.node.name,q.x-12,q.y)}
 for(const r of Object.values(robots)){let q=pos(project(r.object.position.clone().add(new T.Vector3(0,.4,0))));c.fillStyle='#bdd8c6';c.font='11px Consolas';c.fillText(r.label.textContent,q.x-25,q.y)}
 for(const e of s.evidence){if(!e.image.complete||!e.image.naturalWidth||!evidenceGroup.visible)continue;const p=project(v3(e.node,1.35));if(!p.visible)continue;const q=pos(p);c.fillStyle='#36d19a';c.fillRect(q.x-93,q.y-169,186,164);c.fillStyle='#0c2119';c.fillRect(q.x-91,q.y-167,182,160);c.drawImage(e.image,q.x-88,q.y-164,176,125);c.fillStyle='#a6ffd3';c.font='11px Consolas';c.fillText(e.node.name+' / '+(e.defect_en||'CAPTURE'),q.x-85,q.y-24);c.font='9px Consolas';c.fillText('CONF '+Math.round((e.confidence||0)*100)+'% / '+(e.simulated?'DEMO':'CAPTURE'),q.x-85,q.y-10)}
 c.fillStyle='#a3c7b0';c.font='13px Consolas';c.fillText('CAVE / FIELD EXPERIMENT',55,46);c.fillStyle='#688a73';c.font='10px Consolas';c.textAlign='right';c.fillText('ILLUSTRATIVE RISK SEQUENCE / REAL LiDAR GEOMETRY',w-45,46);c.textAlign='left';
 let gradient=c.createLinearGradient(0,h-240,0,h);gradient.addColorStop(0,'#080c0d00');gradient.addColorStop(1,'#080c0df0');c.fillStyle=gradient;c.fillRect(0,h-240,w,240);
 c.fillStyle='#8aae97';c.font='12px Consolas';c.fillText('RISK-AWARE COOPERATIVE INSPECTION',55,h-158);c.fillStyle='#edf6ef';c.font='300 38px Segoe UI';c.fillText($('film-title').textContent,55,h-102);c.fillStyle='#9db9a6';c.font='15px Consolas';c.fillText($('film-detail').textContent,55,h-65);
 c.fillStyle='#273c30';c.fillRect(55,h-31,w-110,1);c.fillStyle='#c4e9ce';c.fillRect(55,h-31,(w-110)*s.time/activeDemo().duration,2);c.textAlign='right';c.font='14px Consolas';c.fillText(String(Math.floor(s.time)).padStart(2,'0')+' / '+activeDemo().duration+' s',w-55,h-65);c.textAlign='left';
}
async function startRecording(){
 if(!window.MediaRecorder||!canvas.captureStream){toast('浏览器不支持 Canvas 录制');return}
 const recordingDemo=activeDemo();reset(true);document.body.classList.add('film');resize();controls.enabled=false;s.recording=true;chunks=[];recordCanvas=document.createElement('canvas');recordCanvas.width=1920;recordCanvas.height=1080;recordContext=recordCanvas.getContext('2d');
 try{
  const mime=['video/webm;codecs=vp9','video/webm;codecs=vp8','video/webm','video/mp4'].find(x=>MediaRecorder.isTypeSupported(x));
  recorder=new MediaRecorder(recordCanvas.captureStream(30),{mimeType:mime,videoBitsPerSecond:9000000});recorder.ondataavailable=e=>{if(e.data.size)chunks.push(e.data)};
  recorder.onstop=async()=>{
   const blob=new Blob(chunks,{type:recorder.mimeType}),name='cave-inspection-demo-'+recordingDemo.id+'.'+(recorder.mimeType.includes('mp4')?'mp4':'webm');
   try{let r=await fetch('/api/recording?name='+name,{method:'POST',headers:{'Content-Type':blob.type},body:blob});if(!r.ok)throw Error('local save unavailable');let p=await r.json();toast('演示已保存：'+p.name)}
   catch{let a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),10000);toast('演示已下载')}
   document.body.classList.remove('film');controls.enabled=true;camera.position.set(20,19,24);controls.target.set(6.1,.45,-.2);controls.update();resize();recordCanvas=null;recordContext=null;
  };recorder.start(1000);$('demo-selector').disabled=true;$('record-demo').classList.add('recording');$('record-demo').lastChild.textContent='停止录制';
 }catch(e){s.recording=false;document.body.classList.remove('film');controls.enabled=true;$('demo-selector').disabled=false;resize();toast('录制失败：'+e.message)}
}
function stopRecording(){if(!s.recording)return;s.recording=false;recorder.stop();$('demo-selector').disabled=false;recorder.stream.getTracks().forEach(t=>t.stop());$('record-demo').classList.remove('recording');$('record-demo').lastChild.textContent='录制演示'}
function bind(){
 $('demo-selector').innerHTML=DEMOS.map((d,i)=>'<option value="'+i+'">'+d.name+'</option>').join('');$('demo-selector').onchange=e=>{s.demoIndex=+e.target.value;reset(false);toast('已切换 '+activeDemo().name)};
 $('demo-starts').textContent=Object.entries(s.starts).map(([name,p])=>name.toUpperCase()+' ('+p.x.toFixed(1)+', '+p.y.toFixed(1)+')').join(' · ');
 for(const [id,g]of [['toggle-field',fieldGroup],['toggle-routes',routeGroup],['toggle-evidence',evidenceGroup]])$(id).onchange=e=>g.visible=e.target.checked;
 const cloudToggle=()=>{cloud.visible=$('toggle-cloud').checked&&!$('toggle-roof').checked;roof.visible=$('toggle-cloud').checked&&$('toggle-roof').checked};$('toggle-cloud').onchange=cloudToggle;$('toggle-roof').onchange=cloudToggle;
 document.querySelectorAll('[data-planner]').forEach(b=>b.onclick=()=>{s.algorithm=b.dataset.planner;document.querySelectorAll('[data-planner]').forEach(x=>x.classList.toggle('active',x===b));plan(true);save()});
 $('plan-now').onclick=()=>plan(true);$('demo-play').onclick=()=>{if(s.mode!=='demo'||s.time>=activeDemo().duration)reset(true);else s.playing=!s.playing;playIcon()};$('demo-reset').onclick=()=>reset(false);
 $('source-mode').onchange=e=>{s.mode=e.target.value;s.playing=false;s.connected=false;s.job++;$('live-settings').hidden=s.mode!=='live';if(s.mode==='demo')reset(false);else{clearEvidence();clearRoutes();s.routes=null;s.nodes.forEach(n=>{n.risk=s.mode==='live'?0:n.initialRisk;n.known=s.mode!=='live'})}sourceLabels();playIcon();summary();if(s.mode==='live')poll();if(s.mode==='manual')plan(true)};
 $('connect-live').onclick=poll;
 $('view-top').onclick=()=>{camera.position.set(6.3,29,.001);controls.target.set(6.3,.6,0);controls.update();$('view-top').classList.add('active');$('view-orbit').classList.remove('active')};
 const resetView=()=>{camera.position.set(20,19,24);controls.target.set(6.1,.45,-.2);controls.update();$('view-orbit').classList.add('active');$('view-top').classList.remove('active')};$('view-orbit').onclick=resetView;$('view-reset').onclick=resetView;
 $('presentation').onclick=()=>{document.body.classList.toggle('film');resize();toast('按 Esc 返回操作界面')};$('fullscreen').onclick=()=>document.fullscreenElement?document.exitFullscreen():document.documentElement.requestFullscreen?.();$('record-demo').onclick=()=>s.recording?stopRecording():startRecording();
 $('close-evidence').onclick=()=>$('evidence-dialog').close();document.addEventListener('keydown',e=>{if(e.key==='Escape'){if(s.recording)stopRecording();document.body.classList.remove('film');resize()}});
 for(const [id,target]of [['configure','.node-section'],['overview','.system-summary'],['mission-tab','.planner']])$(id).onclick=()=>{document.querySelector(target).scrollIntoView({behavior:'smooth',block:'start'});document.querySelectorAll('.nav').forEach(b=>b.classList.toggle('active',b.id===id))};
 $('export-config').onclick=()=>{let a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify({version:1,nodes:s.nodes.map(n=>({...n,risk:n.initialRisk})),algorithm:s.algorithm},null,2)],{type:'application/json'}));a.download='cave-node-config.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000)};
 $('import-config').onclick=()=>$('config-file').click();
 $('config-file').onchange=async e=>{try{const config=JSON.parse(await e.target.files[0].text());if(config.nodes?.length!==15||new Set(config.nodes.map(n=>n.id)).size!==15)throw Error('需要 15 个唯一节点');for(const n of config.nodes)if(!meta.nodes.some(x=>x.id===n.id)||!types[n.type]||![n.x,n.y,n.z,n.risk,n.radius].every(Number.isFinite)||n.risk<0||n.risk>1||n.radius<.3||n.radius>4)throw Error('节点参数无效');s.nodes=config.nodes.map(n=>({...n,initialRisk:n.risk}));reset();buildFields();buildGrid();save();toast('已导入节点配置')}catch(err){toast('导入失败：'+err.message)}};
 let drag=null;const mouseRay=e=>{mouse.set(e.offsetX/host.clientWidth*2-1,-e.offsetY/host.clientHeight*2+1);ray.setFromCamera(mouse,camera)};
 canvas.addEventListener('pointerdown',e=>{if(!e.shiftKey)return;mouseRay(e);let hit=ray.intersectObjects(nodeGroup.children,true)[0];if(!hit)return;let o=hit.object;while(o.parent!==nodeGroup)o=o.parent;select(o.userData.nodeId);drag=s.nodes.find(n=>n.id===o.userData.nodeId);controls.enabled=false;canvas.setPointerCapture(e.pointerId)});
 canvas.addEventListener('pointermove',e=>{if(!drag)return;mouseRay(e);let p=new T.Vector3();if(ray.ray.intersectPlane(new T.Plane(new T.Vector3(0,1,0),-drag.z),p)){drag.x=+p.x.toFixed(2);drag.y=+(-p.z).toFixed(2)}});
 canvas.addEventListener('pointerup',()=>{if(!drag)return;drag.z=floor(drag.x,drag.y,drag.z);drag=null;controls.enabled=true;buildFields();select(s.selected);plan(true);save()});
 canvas.addEventListener('click',e=>{if(e.shiftKey)return;mouseRay(e);let hit=ray.intersectObjects(nodeGroup.children,true)[0];if(hit){let o=hit.object;while(o.parent!==nodeGroup)o=o.parent;select(o.userData.nodeId)}});
}
function animate(now){
 requestAnimationFrame(animate);let dt=Math.min(.06,(now-lastFrame)/1000||.016);lastFrame=now;frames++;
 if(now-lastFPS>1000){fps=Math.round(frames*1000/(now-lastFPS));$('fps').textContent=fps+' FPS';frames=0;lastFPS=now}
 demo(dt);updateFields(dt);moveRobots();demoEvidence();if(!s.recording)controls.update();
 if(s.recording){const target=new T.Vector3(6.1,.45,-.2);camera.position.copy(new T.Vector3(12,16,21).applyAxisAngle(new T.Vector3(0,1,0),-.10+s.time*.004)).add(target);camera.lookAt(target)}
 renderer.render(scene,camera);labels();drawRecording();
 if(now-lastUI>200){summary();$('clock').textContent=new Date().toLocaleTimeString('en-GB',{hour12:false,timeZone:'Asia/Shanghai'});lastUI=now}
 if(s.mode==='live'&&now-lastPoll>(failures?1500:100)){poll();lastPoll=now}
}
async function init(){
 try{
  [meta,nav,assets]=await Promise.all(['assets/map-meta.json','assets/navigation.json','assets/evidence.json'].map(url=>fetch(url).then(r=>{if(!r.ok)throw Error(url);return r.json()})));
  s.nodes=meta.nodes.map(n=>({...n,initialRisk:n.risk}));
  try{const saved=JSON.parse(localStorage.getItem('cave-config-v2'));if(saved?.nodes?.length===15)s.nodes=meta.nodes.map(base=>{const n=saved.nodes.find(n=>n.id===base.id)||base;return {...n,...(saved.layoutVersion===meta.default_layout_version?{}:{x:base.x,y:base.y,z:base.z}),initialRisk:n.initialRisk??n.risk}})}catch{}
  save();
  s.starts=startsFor(nav,activeDemo());
  buildCloud(new Float32Array(await fetch('assets/cave-points.bin').then(r=>r.arrayBuffer())));buildFields();buildGrid();buildRobots();bind();reset(false);
  worker=new Worker(new URL('./planner-worker.js',import.meta.url),{type:'module'});worker.onmessage=e=>{if(e.data.id!==s.job)return;if(e.data.error){$('planning-state').textContent='规划失败';toast(e.data.error);return}s.routeStart=performance.now();showRoutes(e.data)};worker.onerror=e=>{toast('规划器加载失败：'+e.message)};
  $('point-count').textContent=meta.display_points.toLocaleString()+' PTS';$('loading').hidden=true;resize();summary();requestAnimationFrame(animate);
  window.CaveMonitor={version:'1.1',getState:()=>({demo:activeDemo().id,starts:s.starts,nodes:s.nodes.map(n=>({...n})),mode:s.mode,routes:s.routes,fps,recording:s.recording,time:s.time}),updateNode:(id,patch)=>{let n=s.nodes.find(n=>n.id===id);if(!n)throw Error('Unknown node');for(const k of ['x','y','z','risk','radius'])if(k in patch&&!Number.isFinite(patch[k]))throw Error('Invalid '+k);Object.assign(n,patch);n.risk=T.MathUtils.clamp(n.risk,0,1);buildFields();plan()},addEvidence,setDemo:index=>{if(s.recording)throw Error('Stop recording before switching demo');s.demoIndex=Math.max(0,Math.min(DEMOS.length-1,Math.floor(Number(index)||0)));$('demo-selector').value=s.demoIndex;reset(false)},resetDemo:reset,startRecording,stopRecording};
  if(new URLSearchParams(location.search).get('autoplay')==='1')reset(true);
 }catch(e){$('loading').textContent='场景加载失败：'+e.message;console.error(e)}
}
init();
