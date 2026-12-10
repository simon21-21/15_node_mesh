from pathlib import Path
import collections,csv,json,math,os
ROOT=Path(__file__).resolve().parent
PROJECT=Path(os.environ.get('MONITOR_PROJECT',str(ROOT.parents[1])))
SPECS=[(1,'vibration',['vel_x_mm_s','vel_y_mm_s','vel_z_mm_s','disp_x_um','disp_y_um','disp_z_um']),
    (2,'distance',['distance_mm']),(4,'inclination',['roll_deg','pitch_deg']),
    (8,'temperature',['ambient_temp_c']),(16,'humidity',['relative_humidity_pct']),(32,'leak',['leak_raw'])]
def main():
    inventory=[]
    for path in sorted((PROJECT/'data/1124').glob('*.csv')):
        with path.open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
        nodes=sorted({int(r['node_id']) for r in rows})
        print(path.name,'observed nodes',nodes)
        for node in nodes:
            part=[r for r in rows if int(r['node_id'])==node]
            identity=dict(file=path.name,node=node,rows=len(part),node_kinds=dict(collections.Counter(r['node_kind'] for r in part)),valid_masks=dict(collections.Counter(r['valid_mask'] for r in part)),sensors={})
            for bit,name,fields in SPECS:
                # The row's node_kind controls multiplexed payload meaning.
                eligible=[r for r in part if int(r['valid_mask'])&bit and not (name=='inclination' and int(r['node_kind'])!=2)]
                stats={}
                for field in fields:
                    values=[];invalid=0
                    for r in eligible:
                        raw=r.get(field)
                        if raw in ['',None]:
                            # Legacy environment fields are physically multiplexed, never angles.
                            if name=='temperature':raw=r.get('roll_deg')
                            elif name=='humidity':raw=r.get('pitch_deg')
                            elif name=='leak':raw=r.get('yaw_deg')
                        try:v=float(raw)
                        except (ValueError,TypeError):invalid+=1;continue
                        if not math.isfinite(v) or (name=='distance' and not 0<v<1e8) or (name=='leak' and v not in (0,1)):invalid+=1;continue
                        values.append(v)
                    if eligible:stats[field]=dict(valid_values=len(values),invalid_values=invalid,min=min(values) if values else None,max=max(values) if values else None,unique=len(set(values)))
                if eligible:identity['sensors'][name]=dict(mask_rows=len(eligible),fields=stats)
            inventory.append(identity)
            print(' node',node,'kind',identity['node_kinds'],'mask',identity['valid_masks'])
            for sensor,data in identity['sensors'].items():print(' ',sensor,data['fields'])
    (ROOT/'recording_inventory.json').write_text(json.dumps(dict(records=inventory,labels='not assigned; file-level physical operation type requires confirmation',notes=['Observed nodes only; absence of packets does not prove device was powered off.','A single physical operation may affect multiple sensor channels.','Validity mask and node kind must be checked before interpreting values.']),ensure_ascii=False,indent=2),encoding='utf-8')
if __name__=='__main__':main()
