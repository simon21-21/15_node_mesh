import unittest

import numpy as np
import torch

from research.common import FIELDS, ART, read_json
from research.dataset import semantic_check, source_identity, split_labels, Windows
from research.model import ActiveGraph, observed_state
from research.processing import encode_granules, decode_granules
from research.replay import RevealingReplay, select_nodes


class DataContracts(unittest.TestCase):
    def row(self, node=8, kind=4, bits=57):
        d = {f: '0' for f in FIELDS}
        d.update(node_id=str(node), node_kind=str(kind), valid_mask=str(bits), leak_raw='1')
        return d

    def test_unsupported_modalities_not_zero_observations(self):
        value, mask, reasons = semantic_check(self.row())
        self.assertFalse(mask[13:17].any())
        self.assertTrue(mask[19])

    def test_bad_water_isolated_without_removing_other_modalities(self):
        r = self.row(); r['leak_raw'] = '36279'
        value, mask, reasons = semantic_check(r)
        self.assertFalse(mask[19]); self.assertTrue(mask[0]); self.assertTrue(mask[17])
        self.assertIn('leak_raw:range', reasons)

    def test_node_identity_and_mask_conflicts_rejected(self):
        self.assertIsNone(semantic_check(self.row(143))[0])
        self.assertIsNone(semantic_check(self.row(8, 2))[0])
        self.assertIsNone(semantic_check(self.row(bits=63))[0])

    def test_epoch_wrap_reboot_and_reorder_are_distinct(self):
        self.assertEqual(source_identity((0, 0xFFFFFF00, 100), 500, 101), (1, 'uptime_wrap'))
        self.assertEqual(source_identity((0, 80000, 100), 2000, 1), (1, 'reboot'))
        self.assertEqual(source_identity((0, 80000, 100), 79000, 99), (0, 'out_of_order'))

    def test_purged_windows_do_not_cross_partitions(self):
        labels, boundaries = split_labels(1000, 32, 3)
        for part, (a, b) in enumerate(zip(boundaries[:-1], boundaries[1:])):
            ends = np.flatnonzero(labels == part)
            self.assertGreaterEqual(int(ends.min()) - 31, a)
            self.assertLess(int(ends.max()) + 3, b)

    def test_frozen_dataset_source_and_split_support(self):
        ds = Windows(3)
        for t in ds.ends:
            window = ds.a['session'][t - ds.history + 1:t + ds.horizon + 1]
            self.assertEqual(len(np.unique(window)), 1)
            source = ds.meta['sessions'][int(window[0])]
            bounds = source['partition_boundaries']
            self.assertGreaterEqual(t - ds.history + 1, bounds[3])
            self.assertLess(t + ds.horizon, bounds[4])

    def test_original_rules_are_offline_and_use_virtual_clock(self):
        from research.rule_baseline import OriginalRules
        session = read_json(ART / 'dataset' / 'manifest.json')['sessions'][1]['session']
        rules = OriginalRules(session)
        rules.reveal(4, 2, 1.)
        self.assertFalse(rules.analyzer._thread.is_alive())
        self.assertIsNone(rules.analyzer.gear_sender)
        self.assertTrue(all(r.last_change_monotonic <= 1. for r in rules.analyzer.nodes.values()))


class CausalityAndCodec(unittest.TestCase):
    def test_packet_cost_includes_multiple_reports_of_one_sample(self):
        x = np.zeros((2, 15, 20), np.float32); m = np.ones_like(x, bool)
        packets = np.zeros((2, 15), np.int32); packets[0, 0] = 3
        env = RevealingReplay(x, m, packets)
        env.advance([0])
        self.assertEqual(env.received, 3)
        self.assertEqual(int(env.m[0].any(-1).sum()), 1)

    def test_hidden_values_cannot_change_model_output(self):
        torch.manual_seed(1); model = ActiveGraph(width=32).eval()
        x = torch.randn(2, 32, 15, 20); m = (torch.rand_like(x) > .5).float()
        perturbed = x + (1 - m) * 100000
        with torch.no_grad():
            a = model(x, m)['mean']; b = model(perturbed, m)['mean']
        self.assertTrue(torch.allclose(a, b, atol=1e-6))

    def test_age_depends_on_revealed_samples_only(self):
        x = torch.ones(1, 5, 15, 20); m = torch.zeros_like(x); m[:, 1] = 1
        last, age = observed_state(x, m)
        self.assertAlmostEqual(age[0, -1, 0, 0].item(), 3 / 60, places=6)
        self.assertEqual(last[0, 0, 0].item(), 1)

    def test_policy_does_not_read_future_hidden_truth(self):
        x = np.zeros((4, 15, 20), np.float32); m = np.ones_like(x, bool)
        env = RevealingReplay(x, m, np.ones((4, 15), int))
        x2 = x.copy(); x2[1:] = 100000
        other = RevealingReplay(x2, m, np.ones((4, 15), int))
        prior = (np.eye(15), np.ones(15), np.ones(15, bool))
        env.advance([0, 1]); other.advance([0, 1])
        selected = []
        for e in [env, other]:
            hx, hm = e.visible_history()
            selected.append(select_nodes('information_gain', 1, hx, hm, .5, prior, np.random.default_rng(1)))
        np.testing.assert_array_equal(*selected)
        self.assertEqual(env.cursor, 0)

    def test_codec_preserves_missingness_and_raw_events(self):
        rng = np.random.default_rng(4)
        x = np.cumsum(rng.normal(0, .002, (40, 15, 20)), 0).astype(np.float32)
        m = rng.uniform(size=x.shape) > .1
        events = np.zeros((40, 15), bool); events[17] = True
        x[17] += 5
        packed, data = encode_granules(x, m, .05, events)
        restored, rm = decode_granules(packed)
        np.testing.assert_array_equal(m, rm)
        self.assertLessEqual(np.abs(x - restored)[m].max(), .05001)
        np.testing.assert_array_equal(x[17][m[17]], restored[17][m[17]])


if __name__ == '__main__':
    unittest.main()
