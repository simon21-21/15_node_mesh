"""Parameter-driven energy estimate; unknown hardware parameters are never zero."""
from pathlib import Path
import argparse,csv,json,math
ROOT=Path(__file__).resolve().parent
def main():
 p=argparse.ArgumentParser();p.add_argument('--parameters',required=True);p.add_argument('--output',default=str(ROOT/'results/energy_estimates.csv'));a=p.parse_args()
 params=json.loads(Path(a.parameters).read_text(encoding='utf-8'))
 for key in ['read_energy_uJ','inference_energy_uJ','rls_update_energy_uJ','base_power_mW','tx_energy_uJ','report_period_s']:
  if params.get(key) is None or not isinstance(params[key],(int,float)) or not math.isfinite(params[key]) or params[key]<0:raise ValueError('Need measured non-negative parameter: '+key)
 if params['report_period_s']<=0:raise ValueError('report_period_s must be positive')
 with (ROOT/'results/summary.csv').open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
 for r in rows:
  duration=float(r['duration_s']);n=math.ceil(duration/params['report_period_s'])
  r['estimated_energy_uJ']=float(r['reads'])*params['read_energy_uJ']+float(r['inferences'])*params['inference_energy_uJ']+float(r['rls_updates'])*params['rls_update_energy_uJ']+duration*params['base_power_mW']*1000+n*params['tx_energy_uJ']
  r['assumed_transmissions']=n
 with Path(a.output).open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=rows[0].keys());w.writeheader();w.writerows(rows)
 print('Estimated energy from supplied parameters, NOT new hardware measurements:',a.output)
if __name__=='__main__':main()
