"""Exploratory follow-up: validation budget control, new untouched test seeds."""
import compare_monitor as b
import csv,itertools,json

def main():
    chosen=json.loads((b.OUT/'selected_validation_configs.json').read_text(encoding='utf-8'))
    all_rows=[];selection={}
    for sensor in b.SENSORS:
        bundle=json.loads((b.OUT/f'synthetic_model_sensor{sensor}.json').read_text(encoding='utf-8'))
        validation={seed:b.signal(sensor,seed) for seed in (31,32)}
        cap=b.aggregate([b.metrics(data,*b.replay(sensor,data,bundle,'dual_timescale',chosen[f'{sensor}:dual_timescale'])) for data in validation.values()])['reads']*1.05
        best=-1;selected=None
        for gear,high,confirm,hold in itertools.product([2.5,3.5,4.5,5.5,7,9,12,1000],[2.5,3.5,4.5,5.5],[1,2],[0,5]):
            config=dict(gear_high=gear,high=high,confirm=confirm,hold=hold)
            m=b.aggregate([b.metrics(data,*b.replay(sensor,data,bundle,'fixed_hysteresis',config)) for data in validation.values()])
            if m['reads']<=cap and m['f1']>best:best=m['f1'];selected=config
        assert selected is not None
        selection[str(sensor)]=dict(config=selected,validation_max_reads=cap,validation_f1=best)
        for seed in (201,202,203,204,205):
            data=b.signal(sensor,seed)
            for name,config in [('fixed_hysteresis',selected),('dual_timescale',chosen[f'{sensor}:dual_timescale']),('adaptive_no_predictor',chosen[f'{sensor}:adaptive_no_predictor'])]:
                trace,predictor=b.replay(sensor,data,bundle,name,config);metrics=b.metrics(data,trace,predictor)
                all_rows.append(dict(sensor=sensor,seed=seed,method=name,**{k:v for k,v in metrics.items() if k!='event_details'}))
        print('budget evaluation complete',sensor,flush=True)
    summary=[]
    for sensor in b.SENSORS:
        for name in ['fixed_hysteresis','dual_timescale','adaptive_no_predictor']:
            summary.append(dict(sensor=sensor,method=name,**b.aggregate([r for r in all_rows if r['sensor']==sensor and r['method']==name])))
    b.write_json(b.OUT/'matched_budget_selection.json',selection)
    b.write_json(b.OUT/'matched_budget_summary.json',dict(status='exploratory follow-up, not a preregistered primary analysis',new_test_seeds=[201,202,203,204,205],validation_budget_slack=1.05,results=summary))
    with (b.OUT/'matched_budget_runs.csv').open('w',newline='',encoding='utf-8-sig') as f:
        writer=csv.DictWriter(f,fieldnames=all_rows[0].keys());writer.writeheader();writer.writerows(all_rows)
    print(json.dumps(summary,ensure_ascii=False))

if __name__=='__main__':main()
