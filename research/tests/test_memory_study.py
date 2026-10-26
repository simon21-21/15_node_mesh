import unittest
import numpy as np

from research.memory_study import MemoryWindows
from research.memory_forecast import masked_quantile


class CausalMemoryContracts(unittest.TestCase):
    def fixture(self):
        d=MemoryWindows.__new__(MemoryWindows)
        d.history=10;d.horizon=3;d.split=1;d.ends=np.array([25])
        d.meta={'sessions':[{'partition_boundaries':[0,20,40,50,60]}]}
        d.x=np.zeros((60,15,20),np.float32);d.m=np.zeros_like(d.x,dtype=bool)
        d.age=np.zeros_like(d.x)
        d.a=dict(session=np.zeros(60,int),epoch=np.full((60,15),-1,int))
        return d

    def test_partition_history_never_crosses_reset_boundary(self):
        d=self.fixture();d.x[18,0,0]=999;d.m[18,0,0]=True;d.a['epoch'][18,0]=0
        d.x[22,0,0]=7;d.m[22,0,0]=True;d.a['epoch'][22,0]=0
        x,m,*_=d[0]
        self.assertFalse(m[:4].any())
        self.assertEqual(float(x[m>0][0]),7.)
        self.assertEqual(int(m.sum()),1)

    def test_new_epoch_invalidates_old_modalities_even_if_latest_packet_missing_it(self):
        d=self.fixture();d.x[21,0,13]=7;d.m[21,0,13]=True;d.a['epoch'][21,0]=0
        d.x[24,0,0]=3;d.m[24,0,0]=True;d.a['epoch'][24,0]=1
        x,m,*_=d[0]
        self.assertFalse(m[:,0,13].any())
        self.assertEqual(float(x[m>0][0]),3.)

    def test_future_packets_cannot_reset_or_change_visible_memory(self):
        d=self.fixture();d.x[21,0,13]=7;d.m[21,0,13]=True;d.a['epoch'][21,0]=0
        before=d[0]
        d.x[26:]=1e8;d.m[26:]=True;d.a['epoch'][26:]=99
        after=d[0]
        self.assertTrue(np.array_equal(before[0],after[0]))
        self.assertTrue(np.array_equal(before[1],after[1]))

    def test_vectorized_quantile_ignores_padding_and_empty_channels(self):
        a=np.array([[999.,1.,2.,3.],[999.,999.,999.,999.]],np.float32)
        m=np.array([[False,True,True,True],[False]*4])
        self.assertTrue(np.array_equal(masked_quantile(a,m,.5),[2.,0.]))
        self.assertTrue(np.array_equal(masked_quantile(a,m,.25),[1.5,0.]))

    def test_foundation_adapter_preserves_missingness_and_empty_context(self):
        from research.foundation_forecast import inputs
        x=np.zeros((300,15,20),np.float32);m=np.zeros_like(x);scale=np.ones((15,20),np.float32)
        tensor,locations=inputs(x,m,scale)
        self.assertEqual(tuple(tensor.shape),(0,300));self.assertEqual(locations,[])
        m[200:,1,13]=1;x[200:,1,13]=7
        before,locations=inputs(x,m,scale)
        x[m==0]=1e8
        after,new_locations=inputs(x,m,scale)
        self.assertEqual(locations,new_locations)
        self.assertTrue(np.array_equal(before.numpy(),after.numpy(),equal_nan=True))

    def test_actual_extended_windows_keep_original_endpoints_and_targets(self):
        from research.dataset import Windows
        a,b=Windows(3),MemoryWindows(3)
        self.assertTrue(np.array_equal(a.ends,b.ends))
        for i in [0,100,len(a)-1]:
            old,new=a[i],b[i]
            self.assertTrue(np.array_equal(old[3],new[3]))
            self.assertTrue(np.array_equal(old[4],new[4]))
            self.assertEqual(old[5],new[5])

    def test_inner_validation_feature_reference_is_past_only(self):
        from research.memory_local_ar import sequence_pairs
        rng=np.random.default_rng(81)
        x=rng.normal(size=(1,300,15,20)).astype(np.float32);m=np.zeros_like(x)
        m[:,:,0,13]=1;x*=m;scale=np.ones((15,20),np.float32)
        first=sequence_pairs(x,m,scale)[0]
        x[:,265:,0,13]+=10000
        second=sequence_pairs(x,m,scale)[0]
        self.assertTrue(np.array_equal(first[0,0,13,:5],second[0,0,13,:5]))

    def test_hidden_measurements_and_reboots_do_not_change_replay_input(self):
        from research.memory_active import replay_windows
        d=self.fixture();d.history=300;d.split=0;d.ends=np.array([35])
        d.meta={'sessions':[{'partition_boundaries':[0,50,55,58,60]}]}
        d.x[:,0,0]=1;d.x[:,1,0]=2;d.m[:,0,0]=True;d.m[:,1,0]=True
        supported=np.zeros(15,bool);supported[:2]=True
        prior=np.eye(15),np.ones(15),supported
        counts=np.ones((60,15),np.int32)
        uptime=np.broadcast_to(np.arange(60)[:,None]*1000,(60,15)).copy()
        seq=np.broadcast_to(np.arange(60)[:,None],(60,15)).copy()
        regret=np.zeros((3,15,3));regret[1:,0]=1
        value={'gaps':[0,1,8],'regret':regret.tolist()}
        setting={'weights':[1,1,1],'coverage':0.}
        first=replay_windows(d,'counterfactual_value',.5,prior,(counts,uptime,seq),value,setting)
        d.x[32:,1,0]=99999;uptime[32:,1]=0;seq[32:,1]=1;d.a['epoch'][32:,1]=99
        second=replay_windows(d,'counterfactual_value',.5,prior,(counts,uptime,seq),value,setting)
        self.assertTrue(np.array_equal(first[0],second[0]))
        self.assertTrue(np.array_equal(first[1],second[1]))
        self.assertEqual(first[-1],second[-1])


if __name__=='__main__':unittest.main()
