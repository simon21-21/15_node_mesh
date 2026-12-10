"""Audited normal-session recording loader shared by deep-network tools.

Standard library only. Existing data/ values are never selected automatically.
"""
from __future__ import annotations
import argparse,copy,csv,hashlib,json,math,os,pathlib,random,statistics,sys

FLOORS={0:[.02]*3+[1]*4,1:[1],2:[.02,.02]}
FIELDS={0:['vel_x_mm_s','vel_y_mm_s','vel_z_mm_s','disp_x_um','disp_y_um','disp_z_um'],
        1:['distance_mm'],2:['roll_deg','pitch_deg']}
MASKS={0:1,1:2,2:4}
HZ=[32000,16000,8000,4000,2000,1000,512,256,128,64]
LOW=[128,64,32,16,8,4,2,1,1,.1];HIGH=[16000,8000,4000,2000,1000,512,256,128,64,32]

def atomic_json(path,value):
    path=pathlib.Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix(path.suffix+'.tmp')
    with temp.open('w',encoding='utf-8') as stream:
        json.dump(value,stream,ensure_ascii=False,indent=2,allow_nan=False)
        stream.flush();os.fsync(stream.fileno())
    temp.replace(path)

def rows(path):
    with pathlib.Path(path).open(encoding='utf-8-sig',newline='') as stream:
        yield from csv.DictReader(stream)

def load_sessions(manifest,allow_synthetic=False):
    manifest=pathlib.Path(manifest);spec=json.loads(manifest.read_text(encoding='utf-8-sig'))
    if spec.get('verified') is not True or not spec.get('provenance'):
        raise ValueError('Training requires verified=true and a human-reviewed provenance; existing demo values are not training data')
    if spec.get('synthetic') and not allow_synthetic: raise ValueError('Synthetic data require --allow-synthetic and cannot be deployed')
    sensor=int(spec['sensor']);node=int(spec['node']);spec['sensor']=sensor;spec['node']=node
    if sensor not in FLOORS or not 1<=node<=15: raise ValueError('Invalid sensor/node')
    if (sensor==1 and node not in (1,2,3,13,14,15)) or (sensor==2 and node not in (4,5,6)):
        raise ValueError('Sensor is not installed on this node type')
    sessions=[];hashes=set();names=set();audit=[]
    for session in spec['sessions']:
        if session.get('normal') is not True: raise ValueError('Only reviewed normal sessions may fit the normal model')
        if session.get('configuration_stable') is not True:
            raise ValueError('Recorded measurement configuration must be reviewed as stable; 15-second status snapshots alone cannot prove per-reading SR')
        if session['id'] in names: raise ValueError('Session IDs must be unique')
        names.add(session['id'])
        if session['split'] not in ('train','validation','test'): raise ValueError('Invalid split')
        path=(manifest.parent/session['csv']).resolve();digest=hashlib.sha256(path.read_bytes()).hexdigest()
        if digest in hashes: raise ValueError('Same CSV cannot occur across splits or sessions')
        hashes.add(digest)
        sidecar=(manifest.parent/session['sampling_csv']).resolve()
        statuses=[r for r in rows(sidecar) if int(r['node_id'])==node and int(r['sensor_id'])==sensor]
        settings={int(r['applied_setting']) for r in statuses if int(r['flags'])&8 and not int(r['flags'])&(16|64)}
        if len(settings)!=1: raise ValueError('Split sessions at SR/mode/bandwidth changes before training')
        # A source file is one boot session. An observed reboot requires a new
        # recording/manifest session, so status selection cannot cross a reboot.
        if any(int(b['node_uptime_ms'])<int(a['node_uptime_ms']) for a,b in zip(statuses,statuses[1:])):
            raise ValueError('Split recordings at node reboots')
        status_index=0;last_stamp=None;candidate=0.;count=0;confirmed=0.;confirmed_at=-1e30
        accepted=[];rejected=0;last_candidate_time=-1e30
        for r in rows(path):
            if int(r['node_id'])!=node: continue
            stamp=int(r['sample_uptime_ms']);t=stamp/1000
            if last_stamp is not None and stamp<last_stamp: raise ValueError('Split recordings at node reboots')
            if stamp==last_stamp: continue
            last_stamp=stamp
            while status_index+1<len(statuses) and int(statuses[status_index+1]['node_uptime_ms'])<=stamp:
                status_index+=1
            status=statuses[status_index] if statuses else None
            if not status or not 0<=stamp-int(status['node_uptime_ms'])<=45000:
                rejected+=1;continue
            flags=int(status['flags'])
            if not flags&8 or flags&(16|64) or int(r['valid_mask'])&MASKS[sensor]!=MASKS[sensor]:
                rejected+=1;continue
            try:
                values=[float(r[f]) for f in FIELDS[sensor]]
                if not all(math.isfinite(x) for x in values): raise ValueError()
                if sensor==0:
                    code=int(status['applied_setting'])
                    if not 0<=code<=9: raise ValueError()
                    eligible=[float(r['freq_'+axis+'_hz']) for i,axis in enumerate('xyz')
                        if LOW[code]<=float(r['freq_'+axis+'_hz'])<=HIGH[code] and
                        (values[i]>=.04 or values[i+3]>=2)]
                    f=max(eligible,default=0)
                    if f:
                        if not count or abs(f-candidate)>.2*candidate or t-last_candidate_time>3:
                            candidate=f;count=1
                        else: candidate=.5*(candidate+f);count+=1
                        last_candidate_time=t
                        if count>=3 and not (t-confirmed_at<20 and candidate<confirmed and not LOW[code]<=confirmed<=HIGH[code]):
                            confirmed=candidate;confirmed_at=t
                    else: count=0
                    if t-confirmed_at>=20: rejected+=1;continue
                    values.append(confirmed)
            except (ValueError,KeyError,OverflowError): rejected+=1;continue
            accepted.append((t,values))
        # Stable hardware segments between scans can be shorter than 64 frames.
        # Model training separately requires >=32 valid windows across each split.
        if len(accepted)<16: raise ValueError(f"{session['id']}: only {len(accepted)} valid observations; need >=16")
        sessions.append((session['id'],session['split'],accepted))
        audit.append({'id':session['id'],'split':session['split'],'sha256':digest,
            'sampling_sha256':hashlib.sha256(sidecar.read_bytes()).hexdigest(),
            'accepted':len(accepted),'rejected':rejected,'duration_s':accepted[-1][0]-accepted[0][0]})
    if set(s[1] for s in sessions)!={'train','validation','test'}:
        raise ValueError('Require disjoint train/validation/test recording sessions')
    return spec,sessions,audit
