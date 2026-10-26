"""Independent TimeXer architecture adaptation for masked fixed-network inputs.

Reference: Wang et al., NeurIPS 2024, https://github.com/thuml/TimeXer
Uses endogenous patches/global tokens and variate-level exogenous attention.
This is a task adaptation, not reproduction of the paper's published scores.
"""
from __future__ import annotations

import argparse
import math
import time
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F
from torch.utils.data import DataLoader

from .common import ART,TARGETS,read_json,write_json,sha256
from .memory_study import MEM,MemoryWindows
from .model import observed_state
from .evaluate import metrics
from .train import seed_all


class TokenLayer(nn.Module):
    def __init__(self,width=64):
        super().__init__()
        self.temporal=nn.MultiheadAttention(width,4,dropout=.1,batch_first=True)
        self.exogenous=nn.MultiheadAttention(width,4,dropout=.1,batch_first=True)
        self.norms=nn.ModuleList([nn.LayerNorm(width) for _ in range(3)])
        self.ff=nn.Sequential(nn.Linear(width,4*width),nn.GELU(),nn.Dropout(.1),nn.Linear(4*width,width))
        self.drop=nn.Dropout(.1)

    def forward(self,tokens,context,padding):
        groups,fields=context.shape[0],20
        z=self.norms[0](tokens+self.drop(self.temporal(tokens,tokens,tokens,need_weights=False)[0]))
        global_tokens=z[:,-1].reshape(groups,fields,-1)
        message=self.exogenous(global_tokens,context,context,key_padding_mask=padding,need_weights=False)[0]
        updated=self.norms[1](global_tokens+self.drop(message)).reshape(groups*fields,1,-1)
        z=torch.cat([z[:,:-1],updated],1)
        return self.norms[2](z+self.drop(self.ff(z)))

    def ragged(self,tokens,context,padding,owner):
        z=self.norms[0](tokens+self.drop(self.temporal(tokens,tokens,tokens,need_weights=False)[0]))
        g=z[:,-1];attn=self.exogenous;d=g.shape[-1];h=attn.num_heads
        wq,wk,wv=attn.in_proj_weight.chunk(3);bq,bk,bv=attn.in_proj_bias.chunk(3)
        q=F.linear(g,wq,bq).view(-1,h,1,d//h)
        k=F.linear(context,wk,bk).view(len(context),-1,h,d//h).transpose(1,2)[owner]
        v=F.linear(context,wv,bv).view(len(context),-1,h,d//h).transpose(1,2)[owner]
        mask=torch.zeros((len(owner),1,1,context.shape[1]),dtype=q.dtype)
        mask.masked_fill_(padding[owner,None,None,:],float('-inf'))
        message=F.scaled_dot_product_attention(q,k,v,attn_mask=mask,
            dropout_p=attn.dropout if self.training else 0.).reshape(-1,d)
        message=attn.out_proj(message)
        g=self.norms[1](g+self.drop(message))
        z=torch.cat([z[:,:-1],g[:,None]],1)
        return self.norms[2](z+self.drop(self.ff(z)))


class TimeXerAdapted(nn.Module):
    def __init__(self,width=64,patch=20):
        super().__init__();self.patch=patch;self.width=width
        self.endogenous=nn.Linear(patch,width,bias=False)
        self.global_tokens=nn.Parameter(torch.randn(1,20,1,width)*.02)
        self.exogenous=nn.Linear(300,width)
        self.layers=nn.ModuleList([TokenLayer(width) for _ in range(2)])
        self.norm=nn.LayerNorm(width);self.head=nn.Linear((300//patch+1)*width,3)
        pos=torch.arange(300//patch)[:,None]
        rate=torch.exp(torch.arange(0,width,2)*(-math.log(10000.)/width))
        pe=torch.zeros(300//patch,width);pe[:,0::2]=torch.sin(pos*rate);pe[:,1::2]=torch.cos(pos*rate)
        self.register_buffer('position',pe)

    def forward_dense(self,x,m):
        # Causal carry is an input adapter, never a replacement for target masks.
        b,length,n,c=x.shape;clock=torch.arange(length).view(1,length,1,1)
        idx=torch.where(m>0,clock,-1).cummax(1).values
        filled=x.gather(1,idx.clamp_min(0));filled=torch.where(idx>=0,filled,0.)
        mean=(x*m).sum(1)/m.sum(1).clamp_min(1)
        std=(((x-mean[:,None])**2*m).sum(1)/m.sum(1).clamp_min(1)+1e-5).sqrt()
        z=((filled-mean[:,None])/std[:,None]).clamp(-100,100)
        z=z.permute(0,2,3,1).reshape(b*n,c,length)
        patches=z.unfold(-1,self.patch,self.patch)
        tokens=self.endogenous(patches)+self.position
        tokens=torch.cat([tokens,self.global_tokens.expand(b*n,-1,-1,-1)],2)
        tokens=tokens.reshape(b*n*c,-1,self.width)
        # Every input variable, its missingness pattern, and the measured
        # environmental context are past-only. There is no future covariate.
        obs=m.permute(0,2,3,1).reshape(b*n,c,length)
        env=(filled[...,17:19]*m[...,17:19]).sum(2)/m[...,17:19].sum(2).clamp_min(1)
        env=env.permute(0,2,1)[:,None].expand(-1,n,-1,-1).reshape(b*n,2,length)
        context=self.exogenous(torch.cat([z,obs,env],1))
        padding=torch.cat([~obs.any(-1),torch.zeros((b*n,22),dtype=torch.bool)],1)
        for layer in self.layers:tokens=layer(tokens,context,padding)
        p=self.head(self.norm(tokens).reshape(b*n,c,-1))[...,-1].reshape(b,n,c)
        p=p*std+mean
        return torch.where(m.any(1),p,0.)

    def forward(self,x,m):
        # Unobserved target histories are forced to zero in the dense model.
        # Skip their attention/FF work while retaining every real observation.
        b,length,n,c=x.shape;clock=torch.arange(length).view(1,length,1,1)
        idx=torch.where(m>0,clock,-1).cummax(1).values
        filled=torch.where(idx>=0,x.gather(1,idx.clamp_min(0)),0.)
        mean=(x*m).sum(1)/m.sum(1).clamp_min(1)
        std=(((x-mean[:,None])**2*m).sum(1)/m.sum(1).clamp_min(1)+1e-5).sqrt()
        z=((filled-mean[:,None])/std[:,None]).clamp(-100,100)
        z=z.permute(0,2,3,1).reshape(b*n,c,length)
        active=m.any(1).reshape(b*n,c);owner,channel=torch.where(active)
        if not len(owner):return torch.zeros_like(mean)+self.global_tokens.sum()*0.
        patches=z[owner,channel].unfold(-1,self.patch,self.patch)
        tokens=self.endogenous(patches)+self.position
        tokens=torch.cat([tokens,self.global_tokens[0,channel]],1)
        obs=m.permute(0,2,3,1).reshape(b*n,c,length)
        env=(filled[...,17:19]*m[...,17:19]).sum(2)/m[...,17:19].sum(2).clamp_min(1)
        env=env.permute(0,2,1)[:,None].expand(-1,n,-1,-1).reshape(b*n,2,length)
        groups,remap=torch.unique(owner,return_inverse=True)
        context=self.exogenous(torch.cat([z[groups],obs[groups],env[groups]],1))
        padding=torch.cat([~obs[groups].any(-1),torch.zeros((len(groups),22),dtype=torch.bool)],1)
        for layer in self.layers:tokens=layer.ragged(tokens,context,padding,remap)
        p=self.head(self.norm(tokens).flatten(1))[...,-1]
        result=torch.zeros((b*n,c),dtype=x.dtype)
        result[owner,channel]=p*std.reshape(b*n,c)[owner,channel]+mean.reshape(b*n,c)[owner,channel]
        return result.reshape(b,n,c)


def train(seed=11,epochs=35):
    seed_all(seed);tr,va=MemoryWindows(0),MemoryWindows(1)
    model=TimeXerAdapted();optim=torch.optim.AdamW(model.parameters(),lr=4e-4,weight_decay=.001)
    loader=DataLoader(tr,batch_size=12,shuffle=True,generator=torch.Generator().manual_seed(seed))
    # Equal task weights, with train-only persistence MSE normalization.
    sums=np.zeros(3);counts=np.zeros(3)
    for x,m,age,y,ym,end in tr:
        from .evaluate import last_observed
        e=last_observed(x,m)-y
        for j,cs in enumerate(TARGETS.values()):
            valid=ym[...,cs]>0;sums[j]+=(e[...,cs][valid]**2).sum();counts[j]+=valid.sum()
    norms=np.maximum(sums/counts,.0001)
    dest=MEM/'training/models'/f'timexer_seed{seed}';dest.mkdir(parents=True,exist_ok=True)
    best=float('inf');best_epoch=0;history=[];started=time.perf_counter()
    for epoch in range(epochs):
        model.train();losses=[]
        for x,m,age,y,ym,ends in loader:
            p=model(x,m);loss=0.
            for j,cs in enumerate(TARGETS.values()):
                err=p[...,cs]-y[...,cs];valid=ym[...,cs]
                loss+=((err**2)*valid).sum()/valid.sum().clamp_min(1)/norms[j]
            optim.zero_grad();loss.backward();nn.utils.clip_grad_norm_(model.parameters(),2.);optim.step()
            losses.append(float(loss.detach()))
        model.eval();pred=[];ys=[];ms=[]
        with torch.no_grad():
            for x,m,age,y,ym,ends in DataLoader(va,batch_size=24):
                pred.append(model(x,m).numpy());ys.append(y.numpy());ms.append(ym.numpy())
        report=metrics(np.concatenate(pred),np.concatenate(ys),np.concatenate(ms),va.scale)
        score=report['macro_normalized_mae']
        row=dict(epoch=epoch+1,loss=float(np.mean(losses)),validation_mae=score,seconds=time.perf_counter()-started)
        history.append(row)
        if score<best:
            best=score;best_epoch=epoch+1
            torch.save(dict(state=model.state_dict(),seed=seed,epoch=best_epoch,
                dataset_sha256=sha256(ART/'dataset/observations.npz')),dest/'best.pt')
        write_json(dest/'history.json',history);print(row,flush=True)
        if epoch+1-best_epoch>=10 and epoch>=15:break
    write_json(dest/'run.json',dict(seed=seed,epochs=len(history),selected_epoch=best_epoch,
        validation_mae=best,parameters=sum(p.numel() for p in model.parameters()),
        source='https://github.com/thuml/TimeXer',adaptation='independent architecture, masked causal carry, input masks, past environmental context',
        history=300,horizon=3,device='cpu',seconds=time.perf_counter()-started))
    return str(dest)


def evaluate(seed=11):
    seed_all(seed);ds=MemoryWindows(3);path=MEM/'training/models'/f'timexer_seed{seed}'/'best.pt'
    ckpt=torch.load(path,map_location='cpu',weights_only=True)
    assert ckpt['dataset_sha256']==sha256(ART/'dataset/observations.npz')
    model=TimeXerAdapted();model.load_state_dict(ckpt['state']);model.eval()
    pred=[];ys=[];masks=[]
    with torch.no_grad():
        for x,m,age,y,ym,ends in DataLoader(ds,batch_size=24):
            pred.append(model(x,m).numpy());ys.append(y.numpy());masks.append(ym.numpy())
    p,y,m=map(np.concatenate,[pred,ys,masks]);report=metrics(p,y,m,ds.scale)
    name=path.parent.name
    np.savez_compressed(MEM/f'{name}_predictions.npz',mean=p,target=y,mask=m,ends=ds.ends)
    result=read_json(MEM/'evaluation.json');result['results'][name]=report;result['checkpoints'][name]=sha256(path)
    write_json(MEM/'evaluation.json',result)
    return report['modalities']


if __name__=='__main__':
    p=argparse.ArgumentParser(__doc__);p.add_argument('task',choices=['train','evaluate'])
    p.add_argument('--seed',type=int,default=11);p.add_argument('--epochs',type=int,default=35);a=p.parse_args()
    print(train(a.seed,a.epochs) if a.task=='train' else evaluate(a.seed),flush=True)
