"""Read-only chart selection audit. Profiles immutable report inputs; does not redraw figures."""
from pathlib import Path
import json,sys,hashlib,csv,importlib.util
import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).resolve().parent;V=OUT/'views';P=OUT/'profiles';V.mkdir(exist_ok=True);P.mkdir(exist_ok=True)
B=ROOT/'reports/final_study_20261030';R=B/'results';DATA=B/'data'
read=lambda p:json.loads(Path(p).read_text(encoding='utf-8-sig'))
def write(p,d):p.write_text(json.dumps(d,ensure_ascii=False,indent=2,default=lambda x:x.item() if hasattr(x,'item') else str(x)),encoding='utf-8')
spec=importlib.util.spec_from_file_location('chart_profile_skill',Path('C:/Users/13308/.agents/skills/chart-type-chooser/assets/profile_data.py'));skill=importlib.util.module_from_spec(spec);spec.loader.exec_module(skill)
profiles={}
def profile(name,df):
 df.to_csv(V/(name+'.csv'),index=False,encoding='utf-8-sig');p=skill.profile(df,name);p['decision_points']=skill.decision_points(p);write(P/(name+'.json'),p);(P/(name+'.md')).write_text(skill.render(p),encoding='utf-8');profiles[name]=dict(rows=len(df),columns=len(df.columns));return df
def scene_average(df,keys,metrics):return df.groupby(keys,as_index=False)[metrics].mean()

def main():
 sys.stdout.reconfigure(encoding='utf-8')
 merged=read(B/'documents/merged_content.json');used=[x['name'] for s in merged['sections'] for x in s['blocks'] if x['type']=='figure'];old=read(ROOT/'reports/data_report_v2/figure_index.json');new=read(B/'figures/figure_index.json')
 inventory=[dict(**x,id='legacy_'+x['file'],in_current=('legacy_'+x['file']) in used) for x in old]+[dict(**x,id=x['file'],in_current=x['file'] in used) for x in new];write(OUT/'figure_inventory.json',inventory)
 protected=[B/'documents/merged_content.json',B/'documents/report_content.json',B/'documents/CAVE_结题报告_合并稿.pdf',B/'documents/CAVE_结题报告_理论与实验修订稿.docx']+[B/'figures'/(name+'.png') for name in used]
 write(OUT/'source_hashes_before.json',{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in protected})
 raw=[]
 for file in sorted((ROOT/'data').glob('*.csv')):
  if file.stem.endswith('_labeled'):continue
  with file.open(encoding='utf-8-sig',newline='') as f:rr=csv.reader(f);head=next(rr);n=sum(1 for _ in rr)
  raw.append(dict(file=file.name,rows=n,columns=len(head),header=head))
 write(OUT/'raw_csv_inventory.json',raw)
 audit=read(ROOT/'reports/data_report_20261027/audit_summary.json');fields=list(audit['historical']['valid_channel_stats'])
 with np.load(ROOT/'reports/data_report_20261027/real_clean_view.npz') as a:
  keep=['vel_x_mm_s','disp_x_um','roll_deg','distance_mm','ambient_temp_c','relative_humidity_pct'];df=pd.DataFrame({key:np.where(a['mask'][:,fields.index(key)],a['values'][:,fields.index(key)],np.nan) for key in keep});df.insert(0,'node_id',a['nodes']);df.insert(1,'elapsed_seconds',a['time']-a['time'].min());profile('real_valid_observations',df)
  realstats={}
  for key in keep:
   v=df[key].dropna().to_numpy();realstats[key]=dict(valid_count=len(v),exact_zero_fraction=float(np.mean(v==0)),min=float(v.min()),median=float(np.median(v)),q95=float(np.quantile(v,.95)),q99=float(np.quantile(v,.99)),max=float(v.max()))
 manifest=read(DATA/'manifest.json');schema=read(DATA/'schema.json');fixed=read(DATA/'generation_config.json')['fixed_ids'];node=np.array([c['node_id']-1 for c in schema['channels']]);mod=np.array([['velocity','distance','inclination','temperature','humidity'].index(c['modality']) for c in schema['channels']]);region=np.array([schema['nodes'][n-1]['region'] for n in fixed])
 dataset=pd.DataFrame([{k:r[k] for k in ['scene_id','split','domain','seed','minutes','valid_values','fault_values']} for r in manifest['scenes']]);profile('trajectory_manifest',dataset)
 full=read(R/'confirmatory_results.json')['results'];metriccols=['normalized_mae','velocity_mae','distance_mae','inclination_mae','received_scalar_values','ms_per_step','physical_retention','fault_f1','new_prototypes','knowledge_forecast_rmse'];df=pd.DataFrame([{k:r[k] for k in ['scene_id','seed','k','policy','ablation','domain']+metriccols} for r in full]);profile('all_holdout_runs',df)
 main=df[(df.k==6)&(df.ablation=='none')];av=scene_average(main,['scene_id','policy','domain'],metriccols);profile('holdout_scene_policy_means',av)
 wide=av.pivot(index='scene_id',columns='policy',values='normalized_mae').reset_index();wide['full_minus_roundrobin']=wide.Full-wide.RoundRobin;wide['relative_difference_pct']=100*(wide.Full/wide.RoundRobin-1);profile('paired_active_nmae',wide)
 fusion=pd.DataFrame(read(R/'confirmatory_fusion_results.json')['results']+read(R/'confirmatory_refined_fusion_results.json')['results']);profile('modality_method_results',fusion[['scene_id','method','modalities','channels','normalized_mae','velocity_mae','distance_mae','inclination_mae']])
 quality=pd.DataFrame(read(R/'confirmatory_common_quality_results.json')['results']);profile('fault_endpoint_metrics',quality[['scene_id','seed','method','precision','recall','f1','average_precision']])
 codec=pd.DataFrame(read(R/'codec_results.json')['results']);profile('codec_results',codec)
 knowledge=read(R/'confirmatory_knowledge_results.json');relations=[]
 for rule in knowledge['relations']:
  for row in rule['test']:relations.append(dict(source_region=rule['source_region'],target_region=rule['target_region'],lag_minutes=rule['lag_minutes'],accepted=rule['accepted'],validation_gain=rule['validation_gain'],validation_q=rule['q'],**row))
 profile('conditional_relations',pd.DataFrame(relations));profile('grain_forecasts',pd.DataFrame(knowledge['forecast']))
 with np.load(DATA/'confirmatory/scene_36.npz') as a:
  ob=a['observed'][:,np.array(fixed)-1];df=pd.DataFrame({'minute':np.repeat(np.arange(5760),12),'node_id':np.tile(fixed,5760),'region':np.tile(region,5760),**{key:ob[:,:,i].ravel() for i,key in enumerate(['velocity','distance','inclination','temperature','humidity'])}});profile('scene36_fixed_node_minutes',df)
  latent=a['latent'][:,np.array(fixed)-1,:];corr={}
  for step in [1,5]:
   z=latent[:(5760//step)*step].reshape(5760//step,step,12,5).mean(1)
   c0=np.corrcoef(z[:,:,1].T);c1=np.corrcoef(np.diff(z[:,:,1],axis=0).T);upper=np.triu_indices(12,1);corr[str(step)]=dict(reference_distance_level_median_correlation=float(np.median(c0[upper])),reference_distance_difference_median_correlation=float(np.median(c1[upper])),node_pairs=66)
  mins={}
  for step in [1,5]:
   x=latent[:(5760//step)*step].reshape(5760//step,step,12,5).mean(1)[:,:,0]
   mins[str(step)]=dict(q50=float(np.median(x)),q95=float(np.quantile(x,.95)),q99=float(np.quantile(x,.99)),max=float(x.max()))
 with np.load(ROOT/'reports/data_report_v2/study_data.npz') as a:
  protocol=read(ROOT/'reports/data_report_v2/study_protocol.json');ix=[i for i,c in enumerate(protocol['channels']) if c['modality']=='velocity'];x=a['observed'][:,ix];daily={}
  for step in [1,5]:
   z=x.reshape(4,1440//step,step,len(ix)).mean(2);daily[str(step)]=[dict(day=i+1,median=float(np.nanmedian(v)),q95=float(np.nanquantile(v,.95))) for i,v in enumerate(z)]
 with np.load(R/'confirmatory_trace_36_11_6_Full_none.npz') as a:
  tokens=a['tokens'];trace=dict(minutes=len(tokens),unique_tokens=np.unique(tokens).tolist(),max_token=int(tokens.max()),tokens_ge_initial_12=int(np.sum(tokens>=12)),transition_count=int(np.sum(tokens[1:]!=tokens[:-1])),selected_node_minutes=int(a['selected'].sum()))
 rates=[]
 for row in manifest['scenes']:
  if row['split']!='confirmatory_test':continue
  with np.load(DATA/row['file']) as a:
   valid=a['mask'][:,node,mod];labels=a['fault_kind'][:,node,mod]>0;ends=np.arange(24,5759,24);rates.append(dict(scene_id=row['scene_id'],dense_prevalence=float(labels[valid].mean()),endpoint_prevalence=float(labels[ends][valid[ends]].mean())))
 pol={p:dict(nmae=float(g.normalized_mae.mean()),received_scalar_values=float(g.received_scalar_values.mean()),ms_per_step=float(g.ms_per_step.mean())) for p,g in av.groupby('policy')}
 fsummary={}
 for (mode,method),group in fusion.groupby(['modalities','method']):fsummary[mode+'|'+method]=float(group.normalized_mae.mean())
 lam=np.array(read(R/'fusion_weight_11.json')['weight']).reshape(12,3);weights=dict(velocity_global_weight_median=float(np.median(lam[:,0])),distance_global_weight_median=float(np.median(lam[:,1])),inclination_global_weight_median=float(np.median(lam[:,2])))
 accepted=[r for r in knowledge['relations'] if r['accepted']];claims=dict(current_report_figures=len(used),legacy_unmerged=sum(not x['in_current'] for x in inventory),raw_csv_rows=sum(r['rows'] for r in raw),raw_csv_files=len(raw),real_unique_rows=34410,expanded_trajectories=len(dataset),split_counts=dataset.split.value_counts().to_dict(),effective_scalars=int(dataset.valid_values.sum()),holdout_runs=len(full),main_independent_scenes=int(av.scene_id.nunique()),model_seeds=sorted(main.seed.unique().tolist()),domain_counts=dataset[dataset.split=='confirmatory_test'].domain.value_counts().to_dict(),active=pol,full_worse_than_roundrobin_scenes=int((wide.full_minus_roundrobin>0).sum()),mean_active_difference=float(wide.full_minus_roundrobin.mean()),ratio_of_means_pct=100*(pol['Full']['nmae']/pol['RoundRobin']['nmae']-1),mean_paired_relative_pct=float(wide.relative_difference_pct.mean()),fusion=fsummary,global_mixture_weights=weights,relations=dict(candidates=len(knowledge['relations']),accepted=len(accepted),final_positive=sum(np.mean([v['gain'] for v in r['test']])>0 for r in accepted)),trace36=trace,prototype_births_by_scene=main[main.policy=='Full'].groupby('scene_id').new_prototypes.mean().to_dict(),fault_prevalence=rates,reference_correlation_at_resolutions=corr,velocity_at_resolutions=mins,original_dataset0_day_distributions=daily,codec_mean_ratios={str(k):float(g.complete_ratio.mean()) for k,g in codec.groupby('delta')},codec_decoder_bytes=sorted(codec.decoder_bytes.unique().tolist()))
 claims['historical_distributions']=realstats
 write(OUT/'computed_findings.json',claims);write(OUT/'profile_summary.json',profiles)
 # Existing figures are inspected as contact sheets; no original image is modified.
 from PIL import Image,ImageDraw,ImageFont
 font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',20)
 for start in range(0,len(used),9):
  canvas=Image.new('RGB',(2700,1980),'#e8ecef')
  for i,name in enumerate(used[start:start+9]):
   im=Image.open(B/'figures'/(name+'.png')).convert('RGB');im.thumbnail((880,610));x=(i%3)*900;y=(i//3)*660;canvas.paste(im,(x+(900-im.width)//2,y+35));ImageDraw.Draw(canvas).text((x+10,y+5),name,font=font,fill='black')
  canvas.save(OUT/f'inspection_{start//9+1}.png')
 print(json.dumps(claims,ensure_ascii=False,indent=2,default=lambda x:x.item() if hasattr(x,'item') else str(x)))

if __name__=='__main__':main()
