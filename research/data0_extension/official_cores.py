"""Official vendor cores and exact task configurations, without loading old study data."""
from common import ROOT,C
import sys,torch
from types import SimpleNamespace
sys.path[:0]=[str(ROOT/'reports/data_report_v2/vendor/timefilter'),str(ROOT/'reports/data_report_v2/vendor/catch')]
from models.TimeFilter import Model as TimeFilter
from ts_benchmark.baselines.catch.models.CATCH_model import CATCHModel
H=24
torch.set_num_threads(2)

def tfconfig():return SimpleNamespace(task_name='long_term_forecast',seq_len=H,pred_len=1,c_out=C,enc_in=C,d_model=32,d_ff=64,patch_len=8,alpha=.1,top_p=.5,pos=True,n_heads=4,e_layers=1,dropout=.05)
def catchconfig():return SimpleNamespace(c_in=C,affine=False,subtract_last=False,patch_size=8,patch_stride=8,seq_len=H,cf_dim=16,e_layers=1,n_heads=2,d_ff=32,head_dim=8,dropout=.05,d_model=16,regular_lambda=.5,temperature=.07,individual=False,head_dropout=.05)
def masks():
 patches=H//8;length=C*patches;out=[]
 for k in range(length):
  i=torch.arange(length);spatial=((i%patches==k%patches)&(i!=k)).float();temporal=((i>=k//patches*patches)&(i<k//patches*patches+patches)).float();out.append(torch.stack([spatial,temporal,1-spatial-temporal]))
 return torch.stack(out)
MASK=masks()
