// Offline application smoke test. Real Three.js geometry; renderer and DOM are
// minimal test doubles. This verifies handlers/state, not browser rendering.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import * as Three from '../dist/vendor/three.module.js';

const ids=new Map(),elements=[];
class Element{
 constructor(tag='div'){
  this.tag=tag;this.children=[];this.dataset={};this.attributes={};this.style={setProperty(k,v){this[k]=v;}};
  this.className='';this.checked=false;this.hidden=false;this.value='';this.clientWidth=1200;this.clientHeight=900;
  this.width=520;this.height=130;
  this.classList={contains:c=>this.className.split(/\s+/).includes(c),toggle:(c,force)=>{const set=new Set(this.className.split(/\s+/).filter(Boolean)),on=force??!set.has(c);if(on)set.add(c);else set.delete(c);this.className=[...set].join(' ');return on;},add:(...names)=>names.forEach(c=>this.classList.toggle(c,true)),remove:(...names)=>names.forEach(c=>this.classList.toggle(c,false))};
  elements.push(this);
 }
 set id(v){this._id=v;ids.set(v,this);}get id(){return this._id;}
 appendChild(e){this.children.push(e);e.parent=this;return e;}
 remove(){if(this.parent)this.parent.children=this.parent.children.filter(c=>c!==this);this.parent=null;}
 set innerHTML(value){for(const c of this.children)c.parent=null;this.children=[];parse(value,this);}get innerHTML(){return '';}
 querySelectorAll(s){return query(this,s);}querySelector(s){return query(this,s)[0]||null;}
 setAttribute(k,v){this.attributes[k]=v;}
 addEventListener(){}scrollIntoView(){}close(){}showModal(){}
 getContext(){return new Proxy({}, {get:(o,k)=>o[k]??(()=>{}),set:(o,k,v)=>(o[k]=v,true)});}
}
function matches(e,selector){
 const tag=selector.match(/^[a-z]+/i)?.[0];if(tag&&e.tag!==tag)return false;
 const id=selector.match(/#([\w-]+)/)?.[1];if(id&&e.id!==id)return false;
 for(const [,c]of selector.matchAll(/\.([\w-]+)/g))if(!e.classList.contains(c))return false;
 for(const [,key]of selector.matchAll(/\[([\w-]+)\]/g))if(key.startsWith('data-')?!(key.slice(5) in e.dataset):!(key in e.attributes))return false;
 return true;
}
function descendants(root){return root.children.flatMap(c=>[c,...descendants(c)]);}
function query(root,selectors){return selectors.split(',').flatMap(selector=>{const parts=selector.trim().split(/\s+/);let current=[root];for(const part of parts)current=current.flatMap(e=>descendants(e).filter(c=>matches(c,part)));return current;});}
function parse(html,root){
 const stack=[root],voids=new Set(['area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr']);
 for(const token of html.matchAll(/<\/?([a-z][\w-]*)([^>]*)>/gi)){
  const tag=token[1].toLowerCase();if(token[0].startsWith('</')){while(stack.length>1){if(stack.pop().tag===tag)break;}continue;}
  const e=new Element(tag),attrs=token[2];
  for(const a of attrs.matchAll(/([\w-]+)(?:="([^"]*)"|='([^']*)')?/g)){
   const key=a[1],value=a[2]??a[3]??'';e.attributes[key]=value;
   if(key==='id')e.id=value;else if(key==='class')e.className=value;else if(key.startsWith('data-'))e.dataset[key.slice(5)]=value;else if(key==='checked'||key==='hidden')e[key]=true;else if(key==='value')e.value=value;
  }
  stack.at(-1).appendChild(e);if(!voids.has(tag))stack.push(e);
 }
}
const root=new Element('document');parse(fs.readFileSync(new URL('../dist/index.html',import.meta.url),'utf8'),root);
const document={body:query(root,'body')[0],getElementById:id=>ids.get(id),createElement:tag=>new Element(tag),querySelectorAll:s=>query(root,s),querySelector:s=>query(root,s)[0]||null,addEventListener(){}};
const storage=new Map(),localStorage={getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,v)};
const old=JSON.parse(fs.readFileSync(new URL('../dist/assets/map-meta.json',import.meta.url)));
old.nodes.find(n=>n.id===13).x=8;old.nodes.find(n=>n.id===13).y=.5;
localStorage.setItem('cave-config-v2',JSON.stringify({layoutVersion:4,nodes:old.nodes}));
const errors=[],window={},base=new URL('../dist/',import.meta.url),context=vm.createContext({window,document,localStorage,URL,URLSearchParams,Blob,performance,location:{search:''},devicePixelRatio:1,console:{...console,error:(...args)=>errors.push(args.map(String).join(' '))},setTimeout:()=>0,clearTimeout(){},requestAnimationFrame(){},ResizeObserver:class{observe(){}},Worker:class{postMessage(){}},Image:class{},fetch:async name=>{
 const path=new URL(name,base),bytes=fs.readFileSync(path);return {ok:true,json:async()=>JSON.parse(bytes),arrayBuffer:async()=>bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength)};
}});
const modules=new Map();
class Renderer{setPixelRatio(){}setClearColor(){}setSize(){}render(){}}
const rendererModule=new vm.SyntheticModule(Object.keys(Three),function(){for(const name of Object.keys(Three))this.setExport(name,name==='WebGLRenderer'?Renderer:Three[name]);},{context});
const controlsModule=new vm.SyntheticModule(['OrbitControls'],function(){this.setExport('OrbitControls',class{constructor(){this.target=new Three.Vector3();}update(){}});},{context});
async function load(url){
 const key=url.href;if(modules.has(key))return modules.get(key);
 let source=fs.readFileSync(url,'utf8');if(url.pathname.endsWith('/app.js'))source=source.replace(/\ninit\(\);\s*$/,'\nwindow.ready=init();');
 const module=new vm.SourceTextModule(source,{context,identifier:key,initializeImportMeta:meta=>{meta.url=key;}});modules.set(key,module);
 await module.link((name,parent)=>name==='three'?rendererModule:name.startsWith('three/')?controlsModule:load(new URL(name,parent.identifier)));
 return module;
}
const app=await load(new URL('../dist/app.js',import.meta.url));await app.evaluate();await window.ready;
assert.deepEqual(errors,[],'application must initialize without errors');
const api=window.CaveMonitor;assert(api);assert.equal(api.getState().mode,'dataset');
assert.equal(api.getState().nodes.length,15);assert(api.getState().nodes.find(n=>n.id===13).y<-2);
assert(api.getState().nodes.find(n=>n.id===13).sourcePosition.y>0);
api.setDatasetTime(172800);
const toggle=ids.get('toggle-sensor-risk');toggle.checked=true;toggle.onchange({target:toggle});
assert.equal(ids.get('sensor-risk-controls').hidden,false);
assert.equal(query(root,'.sensor-legend-row').length,5);
assert.equal(query(root,'.node-label.sensor-colored').length,15);
const focus=ids.get('dataset-local-focus');focus.checked=false;focus.onchange({target:focus});
api.setSensorView(true,'water');let fields=api.getFieldState().filter(f=>f.visible);assert.equal(fields.length,3);assert(fields.every(f=>f.type==='water'));
ids.get('sensor-legend-water').onclick();assert.equal(ids.get('sensor-risk-type').value,'all');
assert.equal(api.getFieldState().filter(f=>f.visible).length,15);
const values=api.getState().nodes.map(n=>n.risk).join(',');api.setSensorView(false);assert.equal(api.getState().nodes.map(n=>n.risk).join(','),values);
const saved=JSON.parse(storage.get('cave-config-v2'));assert(saved.nodes.some(n=>n.risk>0),'view settings must not overwrite saved initial risks');
assert.equal(ids.get('sensor-risk-controls').hidden,true);
const source=ids.get('source-mode');source.value='demo';source.onchange({target:source});api.setSensorView(true,'inclination');
assert.equal(api.getState().mode,'demo');assert.equal(api.getFieldState().filter(f=>f.visible).length,3);
source.value='manual';source.onchange({target:source});api.updateNode(13,{x:8,y:.5});const moved=api.getState().nodes.find(n=>n.id===13);assert(moved.x!==8||moved.y!==.5);
source.value='dataset';source.onchange({target:source});
for(let i=0;i<10&&api.getState().mode!=='dataset';i++)await new Promise(setImmediate);
ids.get('dataset-view-inspection').onclick();assert(document.body.classList.contains('inspection-active'));
api.setSensorView(true,'all');assert.equal(api.getFieldState().filter(f=>f.visible).length,21,'the full-view preference survives mode switching');
focus.checked=true;focus.onchange({target:focus});api.setSensorView(true,'all');
assert.equal(api.getFieldState().filter(f=>f.visible).length,5,'inspection local focus keeps only the five assigned risk references');
assert.deepEqual(errors,[]);
console.log('PASS: offline app initialization, stale-layout migration, historical coordinates, type-color toggle, all five legends, type filtering, replay/inspection switching, constrained edits and saved-risk preservation (browser rendering not tested)');
