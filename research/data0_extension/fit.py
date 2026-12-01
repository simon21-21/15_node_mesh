
"""Fit observation subspaces, state dynamics and lagged relation models on train scenes only."""
from common import *
from sklearn.decomposition import PCA
from sklearn.linear_model import Ridge
from sklearn.cluster import MiniBatchKMeans
from threadpoolctl import threadpool_limits
import sys,time
sys.stdout.reconfigure(encoding='utf-8')
def fit(seed=11,rank=8):
 rng=np.random.default_rng(seed);xs=[];ys=[];parts=[]
 for row in scenes('train'):
  a=load_scene(row);x=flatten(a['uncorrupted']);y=target(a['latent']);xs.append(x);ys.append(y);parts.append((x,y))
 X=np.concatenate(xs);Y=np.concatenate(ys);center=np.median(X,0);scale=np.maximum(np.percentile(X,75,axis=0)-np.percentile(X,25,axis=0),np.array([.02,.1,.02,.1,.5])[MOD])
 z=(X-center)/scale
 # Subsample independently by model seed; no validation/test data enters the fit.
 choose=rng.choice(len(z),min(45000,len(z)),replace=False)
 pca=PCA(n_components=rank,svd_solver='randomized',random_state=seed).fit(z[choose]);H=pca.components_.T.astype(np.float64)
 f=z@H;B=np.linalg.solve(f.T@f+np.eye(rank)*3,f.T@Y);bias=Y.mean(0)-(f.mean(0)@B)
 pre=[];nxt=[]
 for x,y in parts:
  sf=((x-center)/scale)@H;pre.append(sf[:-1]);nxt.append(sf[1:])
 pre=np.concatenate(pre);nxt=np.concatenate(nxt)
 A=np.linalg.solve(pre.T@pre+np.eye(rank)*10,pre.T@nxt).T
 radius=max(abs(np.linalg.eigvals(A)))
 if radius>.9995:A*=.9995/radius
 residual=nxt-pre@A.T;Q=np.cov(residual.T)+np.eye(rank)*.0003
 R=np.maximum(np.var(z-f@H.T,axis=0),np.array([.0006,.002,.003,.001,.001])[MOD])
 localA=np.clip(np.sum(z[1:]*z[:-1],axis=0)/np.maximum(np.sum(z[:-1]**2,axis=0),1),.8,.9995)
 localQ=np.maximum(np.var(z[1:]-z[:-1]*localA,axis=0),.0003)
 Bloc=np.zeros((C,36));locbias=np.zeros(36)
 for n in range(12):
  ix=np.flatnonzero(OWNER==n);lx=z[:,ix];ly=Y[:,3*n:3*n+3];reg=Ridge(alpha=3).fit(lx,ly);Bloc[ix,3*n:3*n+3]=reg.coef_.T;locbias[3*n:3*n+3]=reg.intercept_
 # Knowledge uses response reconstructions from measured train channels, never state classes.
 Gparts=[region_values(((x-center)/scale)@H@B+bias)/np.tile([.10,3.,.05],3) for x,y in parts]
 features=[];targets=[];descriptors=[]
 for g in Gparts:
  for t in range(30,len(g)-10,5):
   features.append(lag_features(g,t));targets.append(g[t+10]);descriptors.append(np.r_[g[t],g[t]-g[t-5],g[t]-g[t-30]])
 KF=Ridge(alpha=30).fit(np.array(features)[:,1:],targets)
 knowledgeB=np.vstack([KF.intercept_,KF.coef_.T])
 desc=np.array(descriptors);dc=np.median(desc,0);ds=np.maximum(np.percentile(desc,75,axis=0)-np.percentile(desc,25,axis=0),.08)
 km=MiniBatchKMeans(n_clusters=12,n_init=5,random_state=seed,batch_size=256).fit((desc-dc)/ds)
 dist=np.min(np.linalg.norm(((desc-dc)/ds)[:,None]-km.cluster_centers_[None],axis=-1),axis=1)
 novelty=max(2,float(np.quantile(dist,.99))*1.5)
 F=np.array(features);KT=np.array(targets)
 no_graph=np.zeros((37,9));single_scale=np.zeros((37,9))
 for rr in range(3):
  cols=np.array([lag*9+rr*3+m for lag in range(4) for m in range(3)])
  reg=Ridge(alpha=30).fit(F[:,1:][:,cols],KT[:,rr*3:rr*3+3])
  no_graph[0,rr*3:rr*3+3]=reg.intercept_;no_graph[1+cols,rr*3:rr*3+3]=reg.coef_.T
 reg=Ridge(alpha=30).fit(F[:,1:19],KT);single_scale[0]=reg.intercept_;single_scale[1:19]=reg.coef_.T
 out=dict(center=center,scale=scale,H=H,A=A,Q=Q,R=R,B=B,bias=bias,Bloc=Bloc,locbias=locbias,localA=localA,localQ=localQ,knowledgeB=knowledgeB,knowledge_no_graph=no_graph,knowledge_single_scale=single_scale,prototype_center=dc,prototype_scale=ds,prototypes=km.cluster_centers_,novelty_radius=novelty)
 np.savez_compressed(RESULTS/f'model_{seed}.npz',**out)
 write(RESULTS/f'model_{seed}.json',dict(seed=seed,rank=rank,train_scenes=[r['scene_id'] for r in scenes('train')],normalization='train medians and IQR',fit_samples=len(choose),knowledge='ridge forecast of reconstructed regional response at +10min; no class labels',prototype_count=12,novelty_radius=novelty,measurements='uncorrupted synthetic train observations, not latent sensor-noise removal at test',target='simulation reference responses used in supervised readout; not in online actions'))
 return out
if __name__=='__main__':
 start=time.perf_counter()
 with threadpool_limits(2):
  for seed in [11,23,37]:
   fit(seed);print('FIT',seed,round(time.perf_counter()-start,1),flush=True)
