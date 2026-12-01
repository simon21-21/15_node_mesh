"""Independent complete-observation decoder: only serialized tables and stream are used."""
import numpy as np,struct,zlib
from pathlib import Path

def decode(tables,stream):
 magic,c,r,delta=struct.unpack_from('<8sHHf',tables,0);assert magic==b'D0CODEC1'
 eps=np.frombuffer(tables,dtype='<f4',count=c,offset=16).astype(float);offset=16+4*c
 values=np.frombuffer(tables,dtype='<f4',offset=offset).astype(float)
 h=values[:c*r].reshape(c,r);center=values[c*r:c*r+c];scale=values[c*r+c:c*r+2*c];book=values[c*r+2*c:].reshape(32,r)
 buf=zlib.decompress(stream);nmask=(c+7)//8;per=4+nmask+1+2*r+2*c;assert len(buf)%per==0
 restored=[];masks=[];times=[]
 for off in range(0,len(buf),per):
  times.append(struct.unpack_from('<I',buf,off)[0]);masks.append(np.unpackbits(np.frombuffer(buf,dtype='u1',count=nmask,offset=off+4),bitorder='little')[:c])
  code=buf[off+4+nmask];start=off+5+nmask;q=np.frombuffer(buf,dtype='<i2',count=r,offset=start);e=np.frombuffer(buf,dtype='<i2',count=c,offset=start+2*r)
  state=book[code]+q*delta;restored.append((state@h.T)*scale+center+e*eps)
 return np.array(restored),np.array(masks,bool),np.array(times)

if __name__=='__main__':
 import argparse
 p=argparse.ArgumentParser();p.add_argument('tables');p.add_argument('stream');p.add_argument('output');a=p.parse_args();x,mask,t=decode(Path(a.tables).read_bytes(),Path(a.stream).read_bytes());np.savez_compressed(a.output,observed=x,mask=mask,timestamp_seconds=t)
