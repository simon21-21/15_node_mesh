"""UAV visual evidence -> nearest fixed node -> bounded inspection leases.

Runs in the dashboard backend, independently of open browser windows. Rules
here qualify external evidence; they never synthesize node anomaly scores.
"""
from __future__ import annotations
import ipaddress
import json
import math
import pathlib
import threading
import time
from urllib.parse import urlparse
from urllib.request import urlopen


def private_http_url(value):
    value=str(value).strip().rstrip('/')
    u=urlparse(value)
    if u.scheme!='http' or u.username or u.password or u.path or u.query or u.fragment or not u.hostname:
        raise ValueError('无人机地址须为 http://主机:端口')
    try:
        if u.hostname!='localhost':
            ip=ipaddress.ip_address(u.hostname)
            if not (ip.is_private or ip.is_loopback or ip in ipaddress.ip_network('100.64.0.0/10')):raise ValueError()
        _=u.port
    except ValueError:raise ValueError('无人机地址须为本机、局域网或 CGNAT IP') from None
    return value


def finite(value):
    return isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value)


class InspectionCoordinator:
    def __init__(self,sender,connected,*,uav_url='http://100.78.101.166:8090',enabled=True,
                 node_map=None,clock=time.monotonic,wall_clock=time.time,fetch=None):
        self.lock=threading.RLock();self.sender=sender;self.connected=connected
        self.clock=clock;self.wall_clock=wall_clock
        self.fetch=fetch or self._fetch
        self.uav_url=private_http_url(uav_url);self.enabled=enabled
        path=node_map or pathlib.Path(__file__).with_name('inspection_nodes.json')
        self.map_path=pathlib.Path(path)
        self.nodes=self._load_nodes()
        self.nodes_state={};self.candidate=None;self.count=0;self.last_evidence=None
        self.last_push=float('-inf')
        self.last_good=0.;self.message='等待无人机有效病害帧' if enabled else '联动已停用'
        self.sequence=int(time.time_ns()) & 65535
        self.stop_event=threading.Event();self.thread=None
        self.hold_seconds=60;self.renew_seconds=30;self.min_confidence=.7;self.required_frames=3

    def _load_nodes(self):
        nodes=json.loads(self.map_path.read_text(encoding='utf-8-sig'))['nodes']
        valid=[n for n in nodes if isinstance(n.get('id'),int) and 1<=n['id']<=15
               and n.get('enabled',True) and all(finite(n.get(k)) for k in ('x','y'))]
        if not valid or len({n['id'] for n in valid})!=len(valid):raise ValueError('固定节点坐标表无效')
        return valid

    @staticmethod
    def _fetch(url):
        with urlopen(url+'/api/uav/telemetry',timeout=1.) as response:
            return json.loads(response.read(2_000_000))

    def configure(self,*,uav_url=None,enabled=None):
        if enabled is not None and not isinstance(enabled,bool):raise ValueError('enabled 必须为布尔值')
        url=private_http_url(uav_url) if uav_url is not None else None
        with self.lock:
            if url is not None:self.uav_url=url
            self.nodes=self._load_nodes();self.candidate=None;self.count=0;self.last_evidence=None
            if enabled is not None:self.enabled=enabled
            if not self.enabled:
                for node,state in list(self.nodes_state.items()):
                    if state.get('lease_until',0)>self.clock() or state['status']=='waiting_ack':
                        self._request(node,'停用联动，释放临时请求',0)
            self.message='等待无人机有效病害帧' if self.enabled else '联动已停用；已请求释放现有临时档位'
        return self.snapshot()

    def _request(self,node,reason,seconds):
        self.sequence=(self.sequence+1)&65535;now=self.clock()
        state={'node_id':node,'request_id':self.sequence,'status':'waiting_ack','reason':reason,
               'hold_seconds':seconds,'sensor_mask':7,'demand_percent':100,'attempts':1,
               'sent_at':now,'last_send':now,'lease_until':0.,'confirmed_at':None,'remaining_seconds':0}
        self.nodes_state[node]=state
        self.sender(node,self.sequence,7,100,seconds,now+6.)

    def consume(self,data):
        with self.lock:
            if not self.enabled:return
            now=self.clock();wall=self.wall_clock()
            if not isinstance(data,dict):
                self.candidate=None;self.count=0;self.message='遥测格式无效';return
            pose=data.get('pose') or {};seg=data.get('segmentation') or {}
            if not isinstance(pose,dict) or not isinstance(seg,dict):
                self.candidate=None;self.count=0;self.message='位姿或分割结果格式无效';return
            stamp=seg.get('timestamp');frame=seg.get('frame',seg.get('seq'))
            valid=(data.get('connected') is True and not data.get('simulated',False)
                   and pose.get('valid') is True and not pose.get('stale',False)
                   and all(finite(pose.get(k)) for k in ('x','y'))
                   and finite(pose.get('age_sec')) and 0<=pose['age_sec']<=5
                   and seg.get('online') is True and not seg.get('simulated',False)
                   and finite(stamp) and -.5<=wall-stamp<=5
                   and isinstance(frame,int) and not isinstance(frame,bool) and frame>=0 and seg.get('defect_detected') is True
                   and finite(seg.get('confidence')) and self.min_confidence<=seg['confidence']<=1
                   and any(finite(seg.get(k)) and .002<=seg[k]<=1 for k in ('crack_ratio','peeling_ratio')))
            if not valid:
                self.candidate=None;self.count=0;self.message='未满足触发条件：检查位姿、帧时效、病害占比和置信度';return
            identity=(frame,stamp)
            if self.last_evidence is not None and (frame==self.last_evidence[0] or stamp==self.last_evidence[1]):return
            if self.last_evidence is not None and stamp<self.last_evidence[1]:
                self.count=0;self.candidate=None;self.message='拒绝乱序病害帧';return
            self.last_evidence=identity
            node=min(self.nodes,key=lambda n:(n['x']-pose['x'])**2+(n['y']-pose['y'])**2)['id']
            self.count=self.count+1 if node==self.candidate and now-self.last_good<=2 else 1
            self.candidate=node;self.last_good=now
            self.message=f'最近节点 N{node}，连续有效病害帧 {self.count}/{self.required_frames}'
            if self.count<self.required_frames:return
            if not self.connected():self.message='病害已确认，等待真实网关串口连接';return
            old=self.nodes_state.get(node)
            if old and old['hold_seconds'] and now-old['sent_at']<self.renew_seconds:return
            self._request(node,str(seg.get('defect_cn') or '视觉病害')[:80],self.hold_seconds)
            self.message=f'已向 N{node} 请求加强监测，等待节点确认'

    def ingest(self,data):
        # Also support Jetson -> cave server -> dashboard telemetry push.
        with self.lock:
            self.last_push=self.clock()
            self.consume(data)
        return self.snapshot()

    def acknowledge(self,record):
        with self.lock:
            state=self.nodes_state.get(record['node_id'])
            if not state or record['request_id']!=state['request_id']:return
            if record['kind']=='ack' and record['status']!=0:
                if record['status']!=2:state['status']='rejected'
                return
            # Confirmation must match the requested policy, not merely the ID.
            if record['sensor_mask']!=state['sensor_mask'] or record['demand_percent']!=state['demand_percent']:return
            remaining=record['remaining_seconds']
            if remaining>state['hold_seconds']:return
            state.update(status='applied' if remaining else 'expired',confirmed_at=self.clock(),
                         lease_until=self.clock()+remaining,remaining_seconds=remaining)

    def maintain(self):
        with self.lock:
            now=self.clock()
            for node,state in self.nodes_state.items():
                if state['status']=='waiting_ack' and now-state['last_send']>=2:
                    if state['attempts']>=3 or now-state['sent_at']>=6:
                        state['status']='timeout'
                    elif self.connected():
                        self.sender(node,state['request_id'],7,100,state['hold_seconds'],state['sent_at']+6.)
                        state['attempts']+=1;state['last_send']=now
                if state['status'] in ('applied','unconfirmed'):
                    if now>=state['lease_until']:state['status']='expired'
                    elif now-state['confirmed_at']>12:state['status']='unconfirmed'

    def snapshot(self):
        with self.lock:
            now=self.clock();nodes=[]
            for state in self.nodes_state.values():
                item={k:v for k,v in state.items() if k not in ('sent_at','last_send','lease_until','confirmed_at')}
                item['remaining_seconds']=max(0,math.ceil(state['lease_until']-now))
                item['last_confirmation_age_s']=None if state['confirmed_at'] is None else round(now-state['confirmed_at'],1)
                nodes.append(item)
            return {'enabled':self.enabled,'uav_url':self.uav_url,'message':self.message,'candidate_node':self.candidate,
                    'confirmation_frames':self.count,'required_frames':self.required_frames,'hold_seconds':self.hold_seconds,
                    'min_confidence':self.min_confidence,'map_file':str(self.map_path),'nodes':nodes}

    def _run(self):
        while not self.stop_event.is_set():
            with self.lock:enabled=self.enabled;url=self.uav_url
            if enabled and self.clock()-self.last_push>=5:
                try:
                    data=self.fetch(url)
                    with self.lock:
                        if self.enabled and self.uav_url==url and self.clock()-self.last_push>=5:self.consume(data)
                except Exception as exc:
                    with self.lock:
                        if self.clock()-self.last_push>=5:
                            self.count=0;self.candidate=None;self.message=f'无人机未连接：{exc}'
            self.maintain();self.stop_event.wait(.5)

    def start(self):
        self.thread=threading.Thread(target=self._run,name='visual-inspection',daemon=True);self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread:self.thread.join(timeout=3)
