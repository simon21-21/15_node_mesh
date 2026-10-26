"""Evaluate the original rule code as pure offline computation, with no worker/IO.

run_path executes class definitions without writing bytecode into tools/. The
worker is never started and no gear sender is provided. Its clock is replaced
inside its function globals, not in Python's global time module.
"""
from __future__ import annotations

import csv
import runpy
import types

from .common import ART, ROOT, read_json, write_json


class OriginalRules:
    def __init__(self, session):
        namespace = runpy.run_path(str(ROOT.parent / 'tools' / 'risk_analyzer.py'))
        cls = namespace['RiskAnalyzer']
        metadata = read_json(ART / 'snapshot' / (session + '_session.json'))
        config_path = ART / 'evaluation' / (session + '_original_rules.json')
        write_json(config_path, metadata['risk_config'])
        self.now = 0.
        # Each run_path has independent globals; do not monkeypatch time globally.
        cls.__init__.__globals__['time'] = types.SimpleNamespace(
            monotonic=lambda: self.now, time=lambda: self.now, time_ns=lambda: 0)
        self.analyzer = cls(config_path, lambda *_: None, gear_sender=None)
        for runtime in self.analyzer.nodes.values():
            runtime.last_change_monotonic = 0.
        with (ART / 'snapshot' / (session + '.csv')).open(encoding='utf-8-sig', newline='') as f:
            self.rows = list(csv.DictReader(f))
        self.next_due = {n: 0. for n in range(15)}

    def actions(self, now, candidates):
        return [n for n in candidates if now >= self.next_due[n]]

    def reveal(self, node_index, line, now):
        self.now = float(now)
        if line < 2:
            self.next_due[node_index] = now + 1
            return
        raw = self.rows[line - 2]; record = {}
        integer_fields = {'node_id', 'node_kind', 'valid_mask', 'sequence', 'report_interval_ms',
                          'sample_uptime_ms', 'hops', 'via_node', 'mcu_rx_ms'}
        for k, v in raw.items():
            if k == 'pc_time_iso':
                record[k] = v
            else:
                try: record[k] = int(v) if k in integer_fields else float(v)
                except (ValueError, TypeError): record[k] = None
        self.analyzer._process_record(record)
        interval = self.analyzer.nodes[node_index + 1].desired_interval_ms
        self.next_due[node_index] = now + max(1., interval / 1000.)
