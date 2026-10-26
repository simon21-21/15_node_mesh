import unittest
import numpy as np

from research.optimize import acceptance
from research.optimize_codec import encode,decode
from research.optimize_forecast import expert_features
from research.processing import inject_fault


class OptimizationContracts(unittest.TestCase):
    def test_relative_improvement_not_percentage_points(self):
        row=acceptance('example.precision',.9,.928,higher=True)
        self.assertAlmostEqual(row['relative_improvement'],.928/.9-1)
        self.assertEqual(row['required_relative_improvement'],.03)
        self.assertTrue(row['win'])
        self.assertFalse(acceptance('example.precision',.9,.925,higher=True)['win'])

    def test_zero_error_baseline_never_claims_win(self):
        self.assertFalse(acceptance('reconstruction',0.,0.)['win'])
        self.assertIsNone(acceptance('reconstruction',0.,0.)['relative_improvement'])

    def test_codec_roundtrip_preserves_every_bit_and_metadata(self):
        rng=np.random.default_rng(19)
        a=rng.normal(size=(19,5,3)).astype(np.float32)
        a.view(np.uint32).reshape(-1)[:4]=[0,2147483648,2139095040,2143289345]
        arrays=dict(values=a,mask=rng.integers(0,2,a.shape,dtype=np.uint8),
            time=np.arange(19,dtype=np.float64)*.25,line=np.arange(95,dtype=np.int32).reshape(19,5),
            epoch=np.full((19,5),-1,np.int32),schema=np.array('unknown'),
            empty=np.zeros((0,3),np.int32),scalar=np.array(7,np.int16))
        restored=decode(encode(arrays))
        for key,value in arrays.items():
            self.assertEqual(value.dtype,restored[key].dtype)
            self.assertEqual(value.shape,restored[key].shape)
            self.assertEqual(value.tobytes(),restored[key].tobytes())

    def test_codec_rejects_wrong_or_trailing_header(self):
        with self.assertRaises(ValueError):decode(b'bad!0000')
        with self.assertRaises(ValueError):decode(encode(dict(x=np.arange(8)))+b'junk')

    def test_experts_ignore_unobserved_values(self):
        rng=np.random.default_rng(28); x=rng.normal(size=(2,32,15,20)).astype(np.float32)
        m=(rng.uniform(size=x.shape)>.3).astype(np.float32); x*=m
        first=expert_features(x,m)
        hidden=x.copy(); hidden[m==0]=100000.
        second=expert_features(hidden,m)
        self.assertTrue(np.array_equal(first[0],second[0]))
        self.assertTrue(np.array_equal(first[2],second[2]))

    def test_identical_shift_injections_not_removed_from_denominator(self):
        x=np.zeros((1,32,15,20),np.float32);m=np.ones_like(x)
        xx,mm,y=inject_fault(x,m,'time_shift',np.random.default_rng(5))
        self.assertTrue(np.array_equal(x,xx))
        self.assertTrue(y[:,-1].any())


if __name__=='__main__':unittest.main()
