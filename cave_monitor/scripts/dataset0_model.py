"""Dataset0 causal estimators. No simulator truth is accepted by these functions."""
import math
from collections import deque

def clip(x,a=0.,b=1.): return max(a,min(b,x))
def score(x,lo,hi): return clip((x-lo)/(hi-lo))

class Monitor:
    def __init__(self):
        self.mean=.08; self.var=.0001; self.last=0.; self.cusum=0.
        self.bias=0.; self.bias_var=.09; self.bias_time=0.; self.interval=3.
        self.hold_until=0.; self.neighbor_until=0.; self.last_change=0.
        self.latest=None; self.n=0; self.innovations=deque(maxlen=32)
    def update(self,t,velocity,aux,kind,valid=True):
        dt=max(.5,t-self.last); pred=self.var+2e-7*dt
        innovation=velocity-self.mean; noise=.012**2
        nis=innovation*innovation/(pred+noise)
        self.innovations.append(innovation/math.sqrt(pred+noise))
        history=list(self.innovations);glr=max((sum(history[-k:])**2/(2*k) for k in (4,8,16,32) if len(history)>=k),default=0.)
        gain=pred/(pred+noise); self.mean+=gain*innovation; self.var=(1-gain)*pred
        self.cusum=max(0.,min(40.,self.cusum+min(4.,abs(innovation)/math.sqrt(pred+noise))-.9))
        corrected=aux-self.bias
        vscore=score(velocity,.18,.85)
        ascore=score(abs(corrected),.15,1.1) if kind=='inclination' else score(abs(corrected),2.,14.) if kind in ('distance','water') else 0.
        risk=max(vscore,ascore)
        # Recovery-aware sequential alert; missing packets never mean environment danger.
        alert=valid and (risk>=.45 or glr>12 or self.cusum>8 or nis>16)
        if alert:self.hold_until=t+45
        fast=alert or t<self.hold_until or t<self.neighbor_until
        reason='innovation/GLR/CUSUM' if alert else 'recovery hold' if t<self.hold_until else 'neighbor wake' if t<self.neighbor_until else 'predictive variance'
        requested=.5 if fast else 1. if self.var+2e-7*3>.00011 else 3.
        if requested<self.interval or t-self.last_change>=30:
            if requested!=self.interval:self.last_change=t
            self.interval=requested
        self.last=t; self.n+=1
        self.latest=dict(velocity=round(velocity,4),aux=round(aux,4),corrected=round(corrected,4),risk=round(risk,4),raw_risk=round(max(vscore,score(abs(aux),.15,1.1) if kind=='inclination' else score(abs(aux),2,14) if kind in ('distance','water') else 0),4),variance=round(self.var,8),nis=round(nis,3),glr=round(glr,3),cusum=round(self.cusum,3),interval=self.interval,reason=reason,known=valid,bias=round(self.bias,4),bias_sd=round(math.sqrt(self.bias_var),4),sample_t=t)
        return self.latest
    def calibrate(self,t,observed,reference,reference_var,kind,confidence,age,co_located):
        if kind not in ('inclination','distance','water') or confidence<.9 or age>3 or not co_located or reference_var<=0:
            return dict(accepted=False,reason='reference quality / physical modality gate')
        prior=self.bias_var+(t-self.bias_time)*2e-7
        residual=observed-reference; r=reference_var+(.015**2 if kind=='inclination' else .1**2)
        innovation=residual-self.bias; nis=innovation**2/(prior+r)
        if nis>25:return dict(accepted=False,reason='normalized innovation gate',nis=nis)
        gain=prior/(prior+r); before=self.bias
        self.bias+=gain*innovation; self.bias_var=max(1e-7,(1-gain)*prior);self.bias_time=t
        self.hold_until=max(self.hold_until,t+30)
        return dict(accepted=True,before=round(before,5),after=round(self.bias,5),residual=round(residual,5),posterior_sd=round(math.sqrt(self.bias_var),5),nis=round(nis,3),reason='co-located independent same-unit reference; scalar Kalman bias update')

def inverse(a):
    n=len(a); b=[list(row)+[float(i==j) for j in range(n)] for i,row in enumerate(a)]
    for i in range(n):
        p=max(range(i,n),key=lambda j:abs(b[j][i]));b[i],b[p]=b[p],b[i]
        v=b[i][i]
        if abs(v)<1e-12:raise ValueError('Singular covariance')
        b[i]=[x/v for x in b[i]]
        for j in range(n):
            if j!=i:
                v=b[j][i];b[j]=[x-v*y for x,y in zip(b[j],b[i])]
    return [row[n:] for row in b]

def kernel(a,b,length):
    # Euclidean material-response model; not the robot traversability graph.
    return math.exp(-((a['x']-b['x'])**2+(a['y']-b['y'])**2)/(2*length*length))

def gp_weights(nodes,queries,length=1.8,nugget=.04):
    k=[[kernel(a,b,length)+(nugget if i==j else 0) for j,b in enumerate(nodes)] for i,a in enumerate(nodes)]
    inv=inverse(k); result=[]
    for q in queries:
        c=[kernel(q,n,length) for n in nodes]
        w=[sum(c[k]*inv[k][j] for k in range(len(nodes))) for j in range(len(nodes))]
        sd=.22*math.sqrt(max(.0025,1-sum(a*b for a,b in zip(w,c))))
        result.append(dict(x=q['x'],y=q['y'],weights=[round(v,6) for v in w],sd=round(sd,5),supported=min(math.hypot(q['x']-n['x'],q['y']-n['y']) for n in nodes)<=2.8))
    return result
