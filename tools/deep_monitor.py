"""Project-specific causal TCN. Torch training and independent NumPy deployment mirror."""
from __future__ import annotations
import math
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

SCHEMA='causal_ds_tcn_attention_v2'
WINDOW=64;CHANNELS=16;INPUTS=15;WIDTH=17;MIN_HISTORY=8

class ResidualBlock(nn.Module):
    def __init__(self,dilation):
        super().__init__();self.dilation=dilation
        self.depth1=nn.Conv1d(16,16,3,groups=16,dilation=dilation)
        self.point1=nn.Conv1d(16,16,1)
        self.depth2=nn.Conv1d(16,16,3,groups=16,dilation=dilation)
        self.point2=nn.Conv1d(16,16,1)
    def forward(self,x):
        y=F.relu(self.point1(self.depth1(F.pad(x,(2*self.dilation,0)))))
        y=self.point2(self.depth2(F.pad(y,(2*self.dilation,0))))
        return F.relu(x+.5*y)

class DeepMonitor(nn.Module):
    def __init__(self,seed=17,attention=True,blocks=4):
        super().__init__();torch.manual_seed(seed)
        self.use_attention=attention
        self.stem=nn.Conv1d(15,16,1)
        self.blocks=nn.ModuleList([ResidualBlock(1<<i) for i in range(blocks)])
        self.attention=nn.Parameter(torch.zeros(16))
        self.embedding=nn.Linear(32,16)
        self.output=nn.Linear(16,7)
        nn.init.zeros_(self.output.weight);nn.init.zeros_(self.output.bias)
    def encode(self,window,lengths):
        x=F.relu(self.stem(window.transpose(1,2)))
        for block in self.blocks:x=block(x)
        scores=torch.clamp(torch.einsum('bct,c->bt',x,self.attention)*.25,-20,20)
        if not self.use_attention:scores=scores*0
        mask=torch.arange(WINDOW,device=x.device)[None,:]>=WINDOW-lengths[:,None]
        weights=torch.softmax(scores.masked_fill(~mask,-1e9),dim=1)
        pool=torch.einsum('bct,bt->bc',x,weights)
        h=torch.tanh(self.embedding(torch.cat((pool,x[:,:,-1]),dim=1)))
        return h,weights
    def forward(self,window,lengths):
        h,_=self.encode(window,lengths);return self.output(h)

class History:
    def __init__(self):self.reset()
    def reset(self):self.window=np.zeros((64,15),np.float32);self.count=0
    def push(self,prior,trend,dt):
        if dt>10:self.reset()
        self.window[:-1]=self.window[1:];row=self.window[-1];row[:]=0;d=len(prior)
        row[:d]=np.clip(prior,-8,8)/8
        row[7:7+d]=np.clip(np.asarray(trend)*dt,-8,8)/8
        row[14]=min(2,max(.01,dt)/5);self.count=min(64,self.count+1)
        return self.window,self.count

def examples(points,reference,scale,guarded=False):
    hist=History();previous=None;trend=None;last=0
    for t,values in points:
        z=(np.asarray(values,np.float32)-reference)/scale
        if previous is None:
            previous=z;trend=np.zeros_like(z);last=t;hist.push(z,trend,1);continue
        dt=float(t-last)
        if not .01<=dt<=10:
            hist.reset();previous=z;trend=np.zeros_like(z);last=t;hist.push(z,trend,min(30,max(.01,dt)));continue
        window,length=hist.push(previous,trend,dt)
        if length>=MIN_HISTORY and (not guarded or (np.max(np.abs(z))<=6 and np.max(np.abs(previous))<=6)):
            yield window.copy(),length,(z-previous).copy(),previous.copy()
        trend=np.clip((z-previous)/dt,-8,8);previous=z;last=t

def pack(points_lists,reference,scale,guarded=False,cadences=(1,)):
    records=[e for points in points_lists for cadence in cadences for e in examples(points[::cadence],reference,scale,guarded)]
    if not records:raise ValueError('No valid windows; need >=8 successive valid observations with gaps <=10s')
    return (np.stack([r[0] for r in records]),np.array([r[1] for r in records],np.int64),
        np.stack([r[2] for r in records]),np.stack([r[3] for r in records]))

def parameters(model):
    def value(t):return t.detach().cpu().numpy().astype(np.float32).tolist()
    blocks=[]
    for b in model.blocks:
        blocks.append(dict(depth1=value(b.depth1.weight[:,0,:]),depth1Bias=value(b.depth1.bias),
            point1=value(b.point1.weight[:,:,0]),point1Bias=value(b.point1.bias),
            depth2=value(b.depth2.weight[:,0,:]),depth2Bias=value(b.depth2.bias),
            point2=value(b.point2.weight[:,:,0]),point2Bias=value(b.point2.bias)))
    return dict(stem=value(model.stem.weight[:,:,0]),stemBias=value(model.stem.bias),blocks=blocks,
        attention=value(model.attention) if model.use_attention else [0.]*16,
        embedding=value(model.embedding.weight),embeddingBias=value(model.embedding.bias),
        output=np.concatenate((model.output.bias.detach().cpu().numpy()[:,None],model.output.weight.detach().cpu().numpy()),axis=1).tolist())

def load_parameters(model,p):
    state=model.state_dict()
    state['stem.weight']=torch.tensor(p['stem'],dtype=torch.float32)[:,:,None]
    state['stem.bias']=torch.tensor(p['stemBias'],dtype=torch.float32)
    state['attention']=torch.tensor(p['attention'],dtype=torch.float32)
    state['embedding.weight']=torch.tensor(p['embedding'],dtype=torch.float32)
    state['embedding.bias']=torch.tensor(p['embeddingBias'],dtype=torch.float32)
    state['output.bias']=torch.tensor(p['output'],dtype=torch.float32)[:,0]
    state['output.weight']=torch.tensor(p['output'],dtype=torch.float32)[:,1:]
    for i,b in enumerate(p['blocks']):
        for name in ['depth1','depth2','point1','point2']:
            w=torch.tensor(b[name],dtype=torch.float32)
            state[f'blocks.{i}.{name}.weight']=w[:,None,:] if name.startswith('depth') else w[:,:,None]
            state[f'blocks.{i}.{name}.bias']=torch.tensor(b[name+'Bias'],dtype=torch.float32)
    model.load_state_dict(state,strict=True)

def numpy_encode(p,window,count):
    """Full-window float32 independent forward, same padding/tap order as C++."""
    x=np.maximum(window@p['stem'].T+p['stemBias'],0)
    def depth(x,w,bias,d):
        out=np.broadcast_to(bias,x.shape).copy()
        for k in range(3):
            shift=(2-k)*d
            if shift:out[shift:]+=x[:-shift]*w[:,k]
            else:out+=x*w[:,k]
        return out
    for index,b in enumerate(p['blocks']):
        y=np.maximum(depth(x,b['depth1'],b['depth1Bias'],1<<index)@b['point1'].T+b['point1Bias'],0)
        y=depth(y,b['depth2'],b['depth2Bias'],1<<index)@b['point2'].T+b['point2Bias']
        x=np.maximum(x+.5*y,0)
    logits=np.clip(x[-count:]@p['attention']*.25,-20,20)
    weights=np.exp(logits-np.max(logits));weights/=np.sum(weights)
    pool=weights@x[-count:]
    h=np.tanh(p['embedding']@np.concatenate((pool,x[-1]))+p['embeddingBias'])
    return np.concatenate(([1.],h)).astype(np.float32)

def as_numpy(p):
    return {k:[{a:np.asarray(v,np.float32) for a,v in b.items()} for b in value] if k=='blocks' else np.asarray(value,np.float32) for k,value in p.items()}

class Runtime:
    """Deployment mirror including guarded output RLS; model bundle remains immutable."""
    def __init__(self,bundle):
        self.parameters=as_numpy(bundle['parameters']);self.history=History()
        self.weights=self.parameters['output'].copy();self.anchor=self.weights.copy()
        self.P=np.eye(17,dtype=np.float32)*10;self.updates=0
    def project(self,prior,trend,dt):
        window,count=self.history.push(prior,trend,dt)
        return numpy_encode(self.parameters,window,count)
    def predict(self,h,d):return np.clip(self.weights[:d]@h,-8,8)
    def update(self,h,target,dt):
        dt=min(30,max(.01,dt));lam=.5**(dt/21600);ph=self.P@h;den=lam+h@ph
        err=np.clip(target-self.predict(h,len(target)),-8,8)
        self.weights[:len(target)]=np.clip(self.weights[:len(target)]+np.outer(err,ph/den)+(1-math.exp(-dt/86400))*(self.anchor[:len(target)]-self.weights[:len(target)]),-8,8)
        self.P=(self.P-np.outer(ph,ph)/den)/lam
        np.fill_diagonal(self.P,np.maximum(np.diag(self.P),1e-6))
        maximum=np.max(np.diag(self.P))
        if maximum>1000:self.P*=1000/maximum
        self.updates+=1

def complexity():
    model=DeepMonitor()
    # Excludes bias/ReLU/softmax/tanh, memory traffic and online RLS.
    macs=64*15*16+8*64*(16*3+16*16)+64*16*2+32*16+16*7
    return dict(parameters=sum(p.numel() for p in model.parameters()),convolution_layers=17,
        receptive_field_samples=61,window_samples=64,encoder_head_macs=macs,
        weights_bytes=sum(p.numel()*4 for p in model.parameters()),shared_scratch_bytes=3*64*16*4)
