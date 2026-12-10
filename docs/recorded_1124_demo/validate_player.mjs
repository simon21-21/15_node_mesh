import fs from 'node:fs/promises';
import vm from 'node:vm';
import crypto from 'node:crypto';
const location=name=>new URL(name,import.meta.url);
const html=await fs.readFile(location('demo.html'),'utf8');
const payload=JSON.parse(html.match(/<script id="payload" type="application\/json">([\s\S]*?)<\/script>/)[1]);
const app=html.match(/<script id="app">([\s\S]*?)<\/script>/)[1];
const elements={},ctx=new Proxy({},{get:(o,k)=>o[k]??(()=>{}),set:(o,k,v)=>(o[k]=v,true)});
for(const id of ['payload','kind','mode','service','phase','speed','slider','threshold','sourceInfo','play','reset','time','fixedMetrics','fixedState','deepMetrics','deepState','values','referenceChart','intervalChart','readChart'])
  elements[id]={value:({kind:'tilt',mode:'zoh',service:'0',phase:'0',speed:'20',slider:'0',threshold:'4.5'})[id]??'',textContent:id==='payload'?JSON.stringify(payload):'',getBoundingClientRect:()=>({width:1100,height:185}),getContext:()=>ctx};
const environment={document:{getElementById:id=>elements[id]},window:{devicePixelRatio:1,addEventListener:()=>{}},requestAnimationFrame:()=>{}};
vm.runInNewContext(app,environment);
const control=environment.window.__RECORDED_DEMO__;
const text=await fs.readFile(location('results_threshold/metrics_runs.csv'),'utf8');
const lines=text.trim().replace(/^\ufeff/,'').split(/\r?\n/),header=lines.shift().split(',');
const rows=lines.map(line=>Object.fromEntries(line.split(',').map((v,i)=>[header[i],v])));
let tested=0;
for(const high of [3.5,4,4.5])for(const kind of Object.keys(payload.cases))for(const mode of ['zoh','record_ceiling'])for(const service of [0,50])for(const phase of [0,250,500,750]){
  control.setCase(kind,mode,service,phase);control.setThreshold(high);control.setTime(1e9);
  const snapshot=control.snapshot();
  for(let i=0;i<2;i++){
    const variant=i===1?'deep_online':'fixed_z'+String(high).replace('.','p');
    const row=rows.find(r=>r.kind===kind&&r.plant===mode&&Number(r.service_ms)===service&&Number(r.phase_ms)===phase&&r.variant===variant&&Number(r.high_cut)===.2);
    const state=snapshot.stats[i];
    for(const [a,b] of [['reads','reads'],['unique','unique_source_rows'],['highShare','high_read_share'],['coverage','high_unique_coverage'],['duplicates','duplicate_fraction'],['inferences','inferences'],['updates','rls_updates']])
      if(Math.abs(state[a]-Number(row[b]))>1e-9)throw Error([high,kind,mode,service,phase,a,state[a],row[b]].join(' '));
    tested++;
  }
}
export const result={status:'passed',runtime:'Node vm executing actual app with DOM/canvas shims',verified_player_policy_tracks:tested,default_high_z:4.5,
  app_sha256:crypto.createHash('sha256').update(app.replace(/\r\n/g,'\n')).digest('hex'),app_hash_normalization:'CRLF to LF',
  html_sha256:crypto.createHash('sha256').update(html).digest('hex'),
  checks:['all three thresholds match C++ reads, coverage, duplicates, inference and RLS counts for every mode/service/phase','deep controller stays unchanged across threshold choices']};
await fs.writeFile(location('player_validation.json'),JSON.stringify(result,null,2)+'\n','utf8');
await fs.mkdir(location('build/'),{recursive:true});
await fs.writeFile(location('build/preview_end.html'),html.replace('</body>','<script>window.__RECORDED_DEMO__.setTime(9999999);</script></body>'),'utf8');
