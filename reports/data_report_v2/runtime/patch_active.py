from pathlib import Path
p=Path('reports/data_report_v2/run_active_fusion.py')
s=p.read_text(encoding='utf-8-sig')
s=s.replace('def active_study():','def active_study(policy_names=None):')
s=s.replace("for policy in ['RoundRobin','Random','Variance','CooperativeUCB']:","for policy in (policy_names or ['RoundRobin','Random','Variance','CooperativeUCB']):")
s=s.replace("history=Z[evalstart-H:evalstart].copy();last=history[-1].copy();age=", """knowledge=np.load(E/'knowledge_evolution.npz')
   prototypes=list(knowledge['prototypes'][:8].copy())
   radius=json.loads((E/'knowledge_metrics.json').read_text(encoding='utf-8'))['novelty_radius']
   ranges=np.array([dict(velocity=.67,distance=12,inclination=.95,temperature=10,humidity=30)[c['modality']] for c in channels])
   mass=np.array([1/math.sqrt(sum(x['modality']==c['modality'] for x in channels)) for c in channels])
   trainmean=knowledge['physical_features'][:1440].mean(0)
   correction=knowledge['physical_features']-X
   ownfeatures=[];novelty=np.zeros(12);novelrun=0;birthlog=[];novellog=[]
   history=Z[evalstart-H:evalstart].copy();last=history[-1].copy();age=""")
s=s.replace("if policy=='CooperativeUCB':value*=1+2*risk+W@risk;value+=.025*age","""if policy in ['CooperativeUCB','KnowledgeUCB']:value*=1+2*risk+W@risk;value+=.025*age
      if policy=='KnowledgeUCB':value*=1+novelty""")
s=s.replace("history=np.vstack([history[1:],now]).astype(np.float32);sel=", """if policy=='KnowledgeUCB':
      # Only own estimated/queried history and previously available feedback correction.
      kphysical=physical+correction[t-1]
      ownfeatures.append((kphysical-trainmean)/ranges*mass)
      summary=np.mean(ownfeatures[-5:],axis=0)
      ds=np.linalg.norm(np.array(prototypes)-summary,axis=1);nearest=int(ds.argmin())
      residual=(summary-prototypes[nearest])**2
      novelty=np.array([np.sqrt(residual[owner==j].sum())/radius for j in range(12)])
      novelrun=novelrun+1 if ds[nearest]>radius else 0
      if novelrun>=3:
       prototypes.append(summary.copy());birthlog.append(dict(minute=t+1,token=len(prototypes)-1));novelrun=0
      novellog.append(novelty.copy())
     history=np.vstack([history[1:],now]).astype(np.float32);sel=""")
s=s.replace("results.append(metric);print('ACTIVE'", """if policy=='KnowledgeUCB':metric.update(online_new_prototypes=len(birthlog),feedback='previously available causal auxiliary offset; own partial history only')
   results.append(metric);print('ACTIVE'""")
s=s.replace("if seed==11 and k==6:np.savez_compressed(E/f'active_{policy}.npz',selected=sel,estimate=pred,risk=np.array(rlog))","""if seed==11 and k==6:
    np.savez_compressed(E/f'active_{policy}.npz',selected=sel,estimate=pred,risk=np.array(rlog),novelty=np.array(novellog))
    if policy=='KnowledgeUCB':dump('knowledge_feedback_births.json',birthlog)""")
s=s.replace("dump('active_metrics.json',dict(results=results,", """if policy_names:
  prior=json.loads((E/'active_metrics.json').read_text(encoding='utf-8'))['results']
  results=[r for r in prior if r['policy'] not in policy_names]+results
 dump('active_metrics.json',dict(results=results,""")
p.write_text(s,encoding='utf-8')

