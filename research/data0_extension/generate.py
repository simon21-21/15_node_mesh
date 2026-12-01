
"""Independent trajectory extension of Dataset0. Original data is never modified."""
from pathlib import Path
import json,hashlib,sys,time,argparse
import numpy as np
from scipy.signal import lfilter
ROOT=Path(__file__).resolve().parents[2];O=ROOT/'reports/final_study_20261030'
parser=argparse.ArgumentParser();parser.add_argument('--confirmatory',action='store_true');parser.add_argument('--output-root',type=Path,default=O);args=parser.parse_args()
D=args.output_root/'data';D=D/'confirmatory' if args.confirmatory else D;D.mkdir(exist_ok=True,parents=True)
sys.stdout.reconfigure(encoding='utf-8')
SEEDS=[314159+i*7919 for i in range(36)];T=5760;N=15;M=5
if args.confirmatory:SEEDS=[900001+i*7919 for i in range(10)]
FIXED=[1,2,3,4,5,7,8,10,11,12,13,14];MODS=['velocity','distance','inclination','temperature','humidity'];UNITS=['mm/s','mm','deg','degC','%RH']
config=dict(version='Data0-Extension-v1',created='2026-10-30',minutes=T,trajectories=36,split_counts=dict(train=20,validation=6,test=10),seeds=SEEDS,modalities=MODS,units=UNITS,fixed_ids=FIXED,hidden_reference_ids=[6,9,15],time_step_seconds=60,source='synthetic structural-response proxy; CAVE synthetic geometry; original Dataset0 preserved',fault_fraction=[.002,.008,.02],fault_amplitude='2–6 observation-noise standard deviations; separate from physical response amplitude',noise_reference=[.003,.08,.012,.08,.2],sensor_model='all vibration sensors WTVB02',raw_sampling='minute statistics proxy, not high-frequency waveforms',purge='entire trajectories/events partitioned; no episode appears in multiple splits')
config['fault_amplitude']='2 to 6 observation-noise standard deviations; separate from physical response amplitude'
if args.confirmatory:config.update(version='Data0-Confirmatory-v1',trajectories=10,seeds=SEEDS,split_counts=dict(confirmatory_test=10))
(D/'generation_config.json').write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8')
nodes=json.loads((ROOT/'cave_monitor/data/Dataset0/nodes.json').read_text(encoding='utf-8'));xy=np.array([[n['x'],n['y']] for n in nodes])
line=np.array([[-3,3.1],[12.7,3.1],[14.5,1.5],[14,-2.8],[-3,-2.8]])
lengths=np.linalg.norm(np.diff(line,axis=0),axis=1);cs=np.r_[0,np.cumsum(lengths)]
def project(p):
 best=(1e9,0)
 for k,(a,b) in enumerate(zip(line[:-1],line[1:])):
  u=np.clip((p-a)@(b-a)/np.sum((b-a)**2),0,1);q=a+u*(b-a);d=np.linalg.norm(p-q)
  if d<best[0]:best=(d,cs[k]+u*lengths[k])
 return best[1]
s=np.array([project(p) for p in xy]);L=cs[-1];region=np.minimum(2,(s/L*3).astype(int))
# Mechanical graph follows the path, avoiding automatic cross-wall neighbours.
W=np.exp(-abs(s[:,None]-s[None,:])/5.);np.fill_diagonal(W,0);W*=abs(s[:,None]-s[None,:])<12;W/=np.maximum(W.sum(1,keepdims=True),1e-9)
cap=np.zeros((15,5),bool);cap[:,0]=1
cap[np.array([1,2,3,13,14,15])-1,1]=1;cap[np.array([4,5,6])-1,2]=1
cap[np.array([7,8,9,10,11,12])-1,3:]=1
channels=[dict(index=j,node_id=n,modality=mod,unit=UNITS[k],sensor_model='WTVB02' if k==0 else 'SGF' if k==1 else 'HWT901B-485' if k==2 else 'FST100-2001') for j,(n,k,mod) in enumerate((n,k,mod) for n in FIXED for k,mod in enumerate(MODS) if cap[n-1,k])]
schema=dict(nodes=[dict(n,legacy_model=n.get('model'),model='WTVB02',corrected_model='WTVB02',simulated_position=True,path_coordinate_m=float(s[i]),region=int(region[i])) for i,n in enumerate(nodes)],channels=channels,capability=cap.astype(int).tolist(),graph=W.tolist(),path_polyline=line.tolist(),path_length_m=float(L),coordinate_notice='CAVE simulation geometry; no historical field coordinates inferred',target='latent current velocity, distance and rotation at all 12 fixed sites; observed auxiliary sensors remain sparse')
(D/'schema.json').write_text(json.dumps(schema,ensure_ascii=False,indent=2),encoding='utf-8')
tt=np.arange(T);day=tt/1440;manifest=[];all_events=[];start=time.perf_counter()
for ordinal,seed in enumerate(SEEDS):
 scene=ordinal+36 if args.confirmatory else ordinal
 rng=np.random.default_rng(seed);split='confirmatory_test' if args.confirmatory else 'train' if scene<20 else 'validation' if scene<26 else 'test'
 domain='nominal'
 if split in ['test','confirmatory_test']:domain=['nominal','nominal','nominal','noise','noise','missing','missing','configuration','cross_region','cross_region'][ordinal if args.confirmatory else scene-26]
 noise_multiplier=2.2 if domain=='noise' else 1.;drop=.18 if domain=='missing' else .025
 params=dict(stiffness_proxy=float(rng.uniform(.75,1.25)),damping_proxy=float(rng.uniform(.03,.08)),diffusion=float(rng.uniform(.014,.03)),temperature_mean=float(rng.uniform(17,23)),temperature_amplitude=float(rng.uniform(1.2,3.2)),thermal_coefficient_mm_C=float(rng.uniform(.025,.07)),source_region=2 if domain=='cross_region' else int(rng.integers(0,3)))
 phase=rng.uniform(0,2*np.pi);temp=params['temperature_mean']+params['temperature_amplitude']*np.sin(2*np.pi*day+phase)
 weather=lfilter([.035],[1,-.992],rng.normal(size=T));humidity=64+4.5*np.sin(2*np.pi*day+phase+.7)+weather*2
 drive=np.zeros((T,3));physical=np.zeros((T,15),bool);scene_events=[]
 # Recurrent loading/recovery motifs with independent centres, duration and amplitude.
 for e in range(26):
  onset=int(rng.integers(90,T-250));duration=int(rng.integers(12,150));r=params['source_region'] if rng.random()<.65 else int(rng.integers(0,3))
  amp=float(rng.uniform(.12,.9));kind=['localized','load_recovery','propagating','transient'][e%4]
  pulse=np.zeros(T);k=np.arange(duration)
  if kind=='transient':duration=min(duration,12);k=np.arange(duration);shape=np.sin(np.pi*(k+.5)/duration)**2
  else:shape=np.minimum(1,(k+1)/max(3,duration*.2))*np.minimum(1,(duration-k)/max(3,duration*.25))
  pulse[onset:onset+duration]=amp*shape;drive[:,r]+=pulse
  scene_events.append(dict(event_id=f'S{scene:02}-E{e:02}',scene_id=scene,onset_minute=onset,end_minute=onset+duration,region=r,kind=kind,amplitude=amp,source='synthetic forcing, not a damage class'))
 # Smooth permanent component and partial recovery at independently drawn times.
 onset=int(rng.integers(1400,2600));end=int(rng.integers(3500,4400));recovery=int(rng.integers(4500,5400))
 progress=np.clip((tt-onset)/(end-onset),0,1);progress=progress**2*(3-2*progress)
 progress*=1-.65*np.clip((tt-recovery)/max(100,T-recovery),0,1)
 drive[:,params['source_region']]+=.35*progress
 z=np.zeros((T,3));A=np.eye(3)*(1-params['damping_proxy']-1.5*params['diffusion'])
 for r in range(2):A[r+1,r]=params['diffusion']
 for t in range(1,T):z[t]=A@z[t-1]+.075*drive[t]+rng.normal(0,.0018,3)
 centres=np.array([L/6,L/2,L*5/6]);spread=rng.uniform(5.,8.)
 G=np.exp(-(s[:,None]-centres[None,:])**2/(2*spread**2));G/=np.maximum(G.sum(1,keepdims=True),1e-9)
 local=z@G.T
 u=6.5*local/params['stiffness_proxy']+params['thermal_coefficient_mm_C']*(temp[:,None]-params['temperature_mean'])*(1+.3*s[None]/L)
 u+=.15*np.sin(2*np.pi*day[:,None]+s[None]/L)
 # Rotation follows the primary structural/thermal field; distance also includes
 # the sinusoidal reference-point perturbation, whose derivative is excluded.
 dG=-(s[:,None]-centres[None,:])/spread**2*G
 # Derivative of normalized radial basis weights.
 rawG=np.exp(-(s[:,None]-centres[None,:])**2/(2*spread**2));drawG=-(s[:,None]-centres[None,:])/spread**2*rawG
 dG=(drawG*rawG.sum(1,keepdims=True)-rawG*drawG.sum(1,keepdims=True))/rawG.sum(1,keepdims=True)**2
 grad=6.5*z@dG.T/params['stiffness_proxy']+params['thermal_coefficient_mm_C']*(temp[:,None]-params['temperature_mean'])*.3/L
 theta=np.arctan(grad*1e-3)*180/np.pi
 excitation=np.maximum(0,drive@G.T);v=.08+.14*local+.10*excitation+np.abs(np.diff(local,axis=0,prepend=local[:1]))*.8
 v+=.004*np.sin(tt[:,None]/53+s[None]);v=np.maximum(.02,v)
 latent=np.stack([v,u,theta,temp[:,None]+.015*xy[None,:,0]+np.zeros((T,N)),humidity[:,None]+np.zeros((T,N))],axis=-1).astype(np.float32)
 physical=(local>.08)|(abs(np.diff(u,axis=0,prepend=u[:1]))>.025)
 severity=np.maximum(local/.6,np.abs(theta)/.08);state=np.where(severity>.65,2,np.where(severity>.2,1,0)).astype(np.uint8)
 sig=np.array(config['noise_reference'])*noise_multiplier
 sensor_scale=rng.uniform(.8,1.3,(N,M));hetero=1+.08*np.abs(temp-20)
 # Delayed arrivals refer only to present/past source samples.
 delay=rng.choice([0,1,2],size=(T,N),p=[.93,.06,.01]);idx=np.maximum(0,tt[:,None]-delay);source=latent[idx,np.arange(N)[None,:]]
 observed=source+rng.normal(size=(T,N,M))*sig*sensor_scale*hetero[:,None,None]
 # Quantization of minute statistics is finer than the raw device register step.
 for m,places in enumerate([4,3,5,3,3]):observed[:,:,m]=np.round(observed[:,:,m],places)
 mask=np.broadcast_to(cap,(T,N,M)).copy()&(rng.random((T,N,1))>drop)
 for _ in range(9):
  n=int(rng.integers(N));a=int(rng.integers(30,T-100));b=a+int(rng.integers(10,95));mask[a:b,n]=False
 if domain=='configuration':
  missing_nodes=rng.choice(np.array(FIXED)-1,3,replace=False);mask[T//2:,missing_nodes]=False
 faults=np.zeros((T,N,M),np.uint8);corrupt=observed.copy();fidx=scene%3;fraction=config['fault_fraction'][fidx]
 # Subtle spikes measured in observation-noise units, not train IQR.
 injected=(rng.random((T,N,M))<fraction)&cap[None]
 amps=rng.choice([-1,1],(T,N,M))*rng.uniform(2,6,(T,N,M))*sig[None,None]
 corrupt[injected]+=amps[injected];faults[injected]=1
 for k in range(16):
  n=int(rng.integers(N));mods=np.flatnonzero(cap[n]);m=int(rng.choice(mods));a=int(rng.integers(50,T-150));length=int(rng.integers(12,90));b=a+length;kind=2+k%3
  if kind==2:corrupt[a:b,n,m]=corrupt[a-1,n,m]
  elif kind==3:corrupt[a:b,n,m]+=np.linspace(0,rng.uniform(1,6)*sig[m],length)
  else:
   shift=int(rng.integers(2,20));corrupt[a:b,n,m]=observed[a-shift:b-shift,n,m]
  faults[a:b,n,m]=kind
 # A small explicit future-timestamp fault is separately identifiable.
 reported_age=delay.astype(np.float32)+rng.normal(0,.08,(T,N));clock=rng.random((T,N))<.0008
 reported_age[clock]=-rng.uniform(2,6,clock.sum());faults[np.broadcast_to(clock[:,:,None],faults.shape)&cap[None]]=5
 corrupt[~mask]=np.nan;observed[~np.broadcast_to(cap,(T,N,M))]=np.nan
 interval=np.where(local>.3,.5,np.where(local>.10,1.,3.)).astype(np.float32)
 node_counts=np.rint(60/interval).astype(np.int16)
 # Latent target includes all response quantities, whether that node carries a matching device.
 filename=f'scene_{scene:02}.npz'
 np.savez_compressed(D/filename,observed=corrupt.astype(np.float32),uncorrupted=observed.astype(np.float32),latent=latent,mask=mask,age=reported_age.astype(np.float32),fault_kind=faults,physical_event=physical,state=state,region_state=z.astype(np.float32),interval_s=interval,records_per_minute=node_counts)
 item=dict(scene_id=scene,seed=seed,split=split,domain=domain,file=filename,source_type='synthetic_proxy',minutes=T,fault_strength=fidx,parameters=params,events=len(scene_events),valid_values=int(mask.sum()),fault_values=int(((faults>0)&mask).sum()),file_sha256=hashlib.sha256((D/filename).read_bytes()).hexdigest())
 manifest.append(item);all_events.extend(scene_events)
 print('SCENE',scene,split,domain,round(time.perf_counter()-start,1),'s',flush=True)
out=dict(name=config['version'],original_dataset0_rows=3274643,additional_scenes=len(manifest),total_scene_minutes=T*len(manifest),potential_node_minutes=T*len(manifest)*N,additional_valid_scalar_values=sum(x['valid_values'] for x in manifest),real_new_rows=0,scenes=manifest,independence='entire scene/event IDs separated; seed sets disjoint; model normalization train only',known_truth='simulator latent response and fault intervention logs for evaluation; not policy inputs',mechanics='stable three-region relaxation and directed coupling; Gaussian path shape functions; rotation=atan(0.001*du/ds)*180/pi',configuration_sha256=hashlib.sha256((D/'generation_config.json').read_bytes()).hexdigest())
out['mechanics']='stable three-region relaxation; normalized path shape functions; rotation from primary structural and thermal distance field, excluding reference-point perturbation'
(D/'manifest.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8');(D/'events.json').write_text(json.dumps(all_events,ensure_ascii=False,indent=2),encoding='utf-8')
print('GENERATED',len(manifest),'trajectories',out['additional_valid_scalar_values'],'valid scalar observations',flush=True)
