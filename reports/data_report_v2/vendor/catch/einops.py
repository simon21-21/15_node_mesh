import torch

def rearrange(x,pattern,**sizes):
    pattern=pattern.strip()
    if pattern=='b c d -> (b c d) 1': return x.reshape(-1,1)
    if pattern=='(b c d) -> b c d': return x.reshape(sizes['b'],sizes['c'],sizes['d'])
    if pattern=='b n (h d) -> b h n d': return x.reshape(x.shape[0],x.shape[1],sizes['h'],-1).permute(0,2,1,3)
    if pattern=='b h n d -> b n (h d)': return x.permute(0,2,1,3).reshape(x.shape[0],x.shape[2],-1)
    raise NotImplementedError(pattern)
