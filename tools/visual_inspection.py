"""Visual evidence → bounded likelihood sensitivity → discrete lease optimization.

The continuous optimum is a reference only. Firmware uses one integer demand
for several devices with different polling limits. Scores are not calibrated
failure probabilities. See reports/tunnel_methods/paper.md.
"""
from __future__ import annotations

import ipaddress
import json
import math
import pathlib
import threading
import time
from urllib.parse import urlparse
from urllib.request import urlopen

INSPECTION_SENSOR_BITS = 0x07
INSPECTION_MODE_RELAX = 0x80


def private_http_url(value):
    value = str(value).strip().rstrip('/')
    u = urlparse(value)
    if u.scheme != 'http' or u.username or u.password or u.path or u.query or u.fragment or not u.hostname:
        raise ValueError('无人机地址须为 http://主机:端口')
    try:
        if u.hostname != 'localhost':
            ip = ipaddress.ip_address(u.hostname)
            if not (ip.is_private or ip.is_loopback or ip in ipaddress.ip_network('100.64.0.0/10')):
                raise ValueError()
        _ = u.port
    except ValueError:
        raise ValueError('无人机地址须为本机、局域网或 CGNAT IP') from None
    return value


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


# AppConfig.h and NODE_MAP.csv. Fixed T/H and leak sensors are not adjustable.
POLL_LIMITS_MS = {"vibration": (250, 1000), "distance": (100, 3000), "inclination": (50, 3000)}


def adjustable_channels(node_id, mask):
    installed = 7 if node_id is None else (3 if node_id <= 3 or node_id >= 13 else 5 if node_id <= 6 else 1)
    return [name for bit, name in enumerate(POLL_LIMITS_MS) if installed & mask & (1 << bit)]


def poll_bounds_ms(demand, channels):
    return {name: lo + (hi - lo) * (100 - demand)**2 // 10000
            for name in channels for lo, hi in [POLL_LIMITS_MS[name]]}


class VisualSamplingPolicy:
    """Quantizes UAV/UGV visual segmentation output into optimal fixed-node sampling policy."""

    def __init__(
        self,
        *,
        lambda_crack: float = 35.0,
        lambda_peeling: float = 50.0,
        tpr: float = 0.92,
        fpr: float = 0.05,
        eta_boost: float = 0.95,
        eta_relax: float = 0.70,
        energy_per_sample_j: float = 0.06,
        risk_cost_rate: float = 1.60,
        t_min_s: float = 0.25,
        t_max_s: float = 3.00,
        min_defect_ratio: float = 0.002,
    ) -> None:
        self.lambda_crack = lambda_crack
        self.lambda_peeling = lambda_peeling
        if not 0 < fpr < tpr < 1:
            raise ValueError("Expected 0 < FPR < TPR < 1")
        self.tpr = tpr
        self.fpr = fpr
        self.eta_boost = eta_boost
        self.eta_relax = eta_relax
        self.energy_per_sample_j = energy_per_sample_j
        self.risk_cost_rate = risk_cost_rate
        self.t_min_s = t_min_s
        self.t_max_s = t_max_s
        self.min_defect_ratio = min_defect_ratio

    def severity_index(self, crack_ratio: float, peeling_ratio: float, confidence: float) -> float:
        rc = max(0.0, float(crack_ratio))
        rp = max(0.0, float(peeling_ratio))
        conf = _clamp(float(confidence), 0.0, 1.0)
        weighted = self.lambda_crack * rc + self.lambda_peeling * rp
        return conf * (1.0 - math.exp(-weighted))

    def optimal_period_s(self, posterior_risk: float) -> float:
        r_eff = max(0.005, float(posterior_risk))
        t_star = math.sqrt((2.0 * self.energy_per_sample_j) / (self.risk_cost_rate * r_eff))
        return _clamp(t_star, self.t_min_s, self.t_max_s)

    def period_to_demand(self, period_s: float) -> float:
        ratio = _clamp((period_s - self.t_min_s) / max(1e-6, self.t_max_s - self.t_min_s), 0.0, 1.0)
        return _clamp(1.0 - math.sqrt(ratio), 0.0, 1.0)

    def evaluate(
        self,
        *,
        defect_detected: bool,
        crack_ratio: float,
        peeling_ratio: float,
        confidence: float,
        prior_risk: float = 0.50,
        node_id: int | None = None,
        confidence_source: str = "reported",
    ) -> dict[str, object]:
        if node_id is not None and (type(node_id) is not int or not 1 <= node_id <= 15):
            raise ValueError('Unknown node')
        if not all(finite(x) and 0 <= x <= 1 for x in (confidence, crack_ratio, peeling_ratio, prior_risk)):
            raise ValueError("Expected finite fractions")
        if not isinstance(defect_detected, bool) or defect_detected != (max(crack_ratio, peeling_ratio) >= self.min_defect_ratio):
            raise ValueError("Defect flag contradicts segmentation")
        p0 = _clamp(prior_risk, 0.05, 0.95)
        # The hover uploader derives its score from mask area. Avoid counting it twice.
        quality = 1.0 if confidence_source == "area_proxy" else confidence
        vdsi = self.severity_index(crack_ratio, peeling_ratio, quality) if defect_detected else 0.0
        weight = self.eta_boost * (0.35 * quality + 0.65 * vdsi) if defect_detected else self.eta_relax * confidence

        def posterior(tpr, fpr):
            lr = tpr / fpr if defect_detected else (1 - tpr) / (1 - fpr)
            delta = weight * math.log(lr)
            return max(0.04, 1 / (1 + math.exp(-math.log(p0 / (1 - p0)) - delta))), delta

        p_post, delta_l = posterior(self.tpr, self.fpr)
        # Stress bounds, not statistical confidence intervals.
        spread = min(0.05, self.tpr / 2, (1 - self.tpr) / 2, (self.tpr-self.fpr)/3)
        endpoints = [posterior(self.tpr + sign * spread, self.fpr * (1 - sign * 0.5))[0]
                     for sign in (-1, 1)]
        upper = max(endpoints)
        t_opt = self.optimal_period_s(upper)
        if defect_detected:
            mode = "boost"
            sensor_mask = 7 if crack_ratio >= self.min_defect_ratio else 3
            hold_s = round(45 + 75 * (0.45 * p_post + 0.55 * vdsi))
            allowed = range(55, 101)
        else:
            mode = "relax"
            sensor_mask = INSPECTION_MODE_RELAX | INSPECTION_SENSOR_BITS
            hold_s = round(45 + 30 * (1 - p_post))
            allowed = range(20, 61)
        channels = adjustable_channels(node_id, sensor_mask)

        def cost(percent):
            # Worst-case objective increases in p, hence its maximum is at upper.
            periods = poll_bounds_ms(percent, channels)
            return sum(self.energy_per_sample_j * 1000 / ms +
                       0.5 * self.risk_cost_rate * upper * ms / 1000 for ms in periods.values())

        demand_pct = min(allowed, key=lambda d: (cost(d), -d))
        report_ms = 3000 if not defect_detected else (500 if demand_pct >= 70 else 1000)
        return {
            "risk_bounds": [round(min(endpoints), 5), round(upper, 5)],
            "confidence_source": confidence_source,
            "poll_bounds_ms": poll_bounds_ms(demand_pct, channels),
            "worst_cost": round(cost(demand_pct), 6),
            'mode': mode,
            'visual_severity': round(vdsi, 4),
            'prior_risk': round(p0, 4),
            'posterior_risk': round(p_post, 4),
            'log_odds_delta': round(delta_l, 4),
            'optimal_period_ms': int(round(t_opt * 1000.0)),
            'demand_percent': int(_clamp(demand_pct, 1, 100)),
            'hold_seconds': hold_s,
            'sensor_mask': sensor_mask,
            'target_report_interval_ms': report_ms,
        }


class InspectionCoordinator:
    def __init__(
        self,
        sender,
        connected,
        *,
        uav_url='http://100.78.101.166:8090',
        enabled=True,
        node_map=None,
        clock=time.monotonic,
        wall_clock=time.time,
        fetch=None,
        risk_provider=None,
        adaptive_policy=None,
        policy=None,
    ):
        self.lock = threading.RLock()
        self.sender = sender
        self.connected = connected
        self.clock = clock
        self.wall_clock = wall_clock
        self.fetch = fetch or self._fetch
        self.uav_url = private_http_url(uav_url)
        self.enabled = enabled
        path = node_map or pathlib.Path(__file__).with_name('inspection_nodes.json')
        self.map_path = pathlib.Path(path)
        self.nodes = self._load_nodes()
        self.risk_provider = risk_provider
        # Keep legacy fixed (mask=7, demand=100, hold=60) behavior when neither
        # risk_provider nor adaptive_policy=True is specified (preserves existing tests).
        self.adaptive_policy = bool(adaptive_policy) if adaptive_policy is not None else (risk_provider is not None)
        self.policy = policy or VisualSamplingPolicy()
        self.nodes_state = {}
        self.candidate = None
        self.count = 0
        self.last_evidence = None
        self._streaks = {}
        self.last_push = float('-inf')
        self.last_good = 0.0
        self.message = '等待无人机/无人车有效视觉核验帧' if enabled else '联动已停用'
        self.sequence = int(time.time_ns()) & 65535
        self.stop_event = threading.Event()
        self.thread = None
        self.hold_seconds = 60
        self.renew_seconds = 30
        self.min_confidence = 0.7
        self.required_frames = 3
        self.max_clear_distance_m = 3.5

    def _load_nodes(self):
        nodes = json.loads(self.map_path.read_text(encoding='utf-8-sig'))['nodes']
        valid = [
            n for n in nodes
            if isinstance(n.get('id'), int) and 1 <= n['id'] <= 15
            and n.get('enabled', True) and all(finite(n.get(k)) for k in ('x', 'y'))
        ]
        if not valid or len({n['id'] for n in valid}) != len(valid):
            raise ValueError('固定节点坐标表无效')
        return valid

    @staticmethod
    def _fetch(url):
        with urlopen(url + '/api/uav/telemetry', timeout=1.0) as response:
            return json.loads(response.read(2_000_000))

    def _prior_risk(self, node_id: int) -> float | None:
        if callable(self.risk_provider):
            try:
                val = float(self.risk_provider(node_id))
                if math.isfinite(val):
                    return _clamp(val, 0.05, 0.95)
            except Exception:
                pass
        return None

    def configure(self, *, uav_url=None, enabled=None):
        if enabled is not None and not isinstance(enabled, bool):
            raise ValueError('enabled 必须为布尔值')
        url = private_http_url(uav_url) if uav_url is not None else None
        with self.lock:
            if url is not None:
                self.uav_url = url
            self.nodes = self._load_nodes()
            self.candidate = None
            self.count = 0
            self.last_evidence = None
            self._streaks.clear()
            if enabled is not None:
                self.enabled = enabled
            if not self.enabled:
                for node, state in list(self.nodes_state.items()):
                    if state.get('lease_until', 0) > self.clock() or state['status'] == 'waiting_ack':
                        self._request(
                            node,
                            '停用联动，释放临时请求',
                            0,
                            sensor_mask=state.get('sensor_mask', 7),
                            demand_percent=state.get('demand_percent', 100),
                            action_mode='release',
                            policy_detail=state.get('policy'),
                            source_vehicle=state.get('source_vehicle', 'UAV-01'),
                        )
            self.message = '等待无人机/无人车有效视觉核验帧' if self.enabled else '联动已停用；已请求释放现有临时档位'
        return self.snapshot()

    def _request(
        self,
        node,
        reason,
        seconds,
        *,
        sensor_mask=7,
        demand_percent=100,
        action_mode='boost',
        policy_detail=None,
        source_vehicle='UAV-01',
    ):
        self.sequence = (self.sequence + 1) & 65535
        now = self.clock()
        state = {
            'node_id': node,
            'request_id': self.sequence,
            'status': 'waiting_ack',
            'reason': reason,
            'action_mode': action_mode,
            'source_vehicle': source_vehicle,
            'hold_seconds': int(seconds),
            'sensor_mask': int(sensor_mask),
            'demand_percent': int(demand_percent),
            'policy': policy_detail,
            'attempts': 1,
            'sent_at': now,
            'last_send': now,
            'lease_until': 0.0,
            'confirmed_at': None,
            'remaining_seconds': 0,
        }
        self.nodes_state[node] = state
        self.sender(node, self.sequence, int(sensor_mask), int(demand_percent), int(seconds), now + 6.0)

    def _select_node(self, pose: dict, explicit_node_id=None):
        if isinstance(explicit_node_id, int) and not isinstance(explicit_node_id, bool):
            for n in self.nodes:
                if n['id'] == explicit_node_id:
                    dist = math.hypot(n['x'] - pose['x'], n['y'] - pose['y'])
                    return n['id'], dist
        best = min(self.nodes, key=lambda n: (n['x'] - pose['x']) ** 2 + (n['y'] - pose['y']) ** 2)
        dist = math.hypot(best['x'] - pose['x'], best['y'] - pose['y'])
        return best['id'], dist

    def consume(self, data, *, vehicle_id=None):
        with self.lock:
            if not self.enabled:
                return
            now = self.clock()
            wall = self.wall_clock()
            if not isinstance(data, dict):
                self.candidate = None
                self.count = 0
                self.message = '遥测格式无效'
                return
            pose = data.get('pose') or {}
            seg = data.get('segmentation') or {}
            if not isinstance(pose, dict) or not isinstance(seg, dict):
                self.candidate = None
                self.count = 0
                self.message = '位姿或分割结果格式无效'
                return
            vid = str(vehicle_id or data.get('vehicle_id') or data.get('uav_id') or 'UAV-01')
            stamp = seg.get('timestamp')
            frame = seg.get('frame', seg.get('seq'))
            base_valid = (
                data.get('connected') is True
                and not data.get('simulated', False)
                and pose.get('valid') is True
                and not pose.get('stale', False)
                and all(finite(pose.get(k)) for k in ('x', 'y'))
                and finite(pose.get('age_sec'))
                and 0 <= pose['age_sec'] <= 5
                and seg.get('online') is True
                and not seg.get('simulated', False)
                and finite(stamp)
                and -0.5 <= wall - stamp <= 5
                and isinstance(frame, int)
                and not isinstance(frame, bool)
                and frame >= 0
            )
            if not base_valid:
                self.candidate = None
                self.count = 0
                self._streaks.pop(vid, None)
                self.message = '未满足触发条件：检查位姿、帧时效、病害占比和置信度'
                return

            crack_ratio = seg.get('crack_ratio')
            peeling_ratio = seg.get('peeling_ratio')
            ratios_finite = finite(crack_ratio) and finite(peeling_ratio) and 0 <= crack_ratio <= 1 and 0 <= peeling_ratio <= 1
            defect_flag = seg.get('defect_detected')
            has_defect_ratio = ratios_finite and (max(crack_ratio, peeling_ratio) >= self.policy.min_defect_ratio)
            conf = seg.get('confidence')

            is_positive = (
                defect_flag is True
                and has_defect_ratio
                and finite(conf)
                and self.min_confidence <= conf <= 1.0
            )
            is_clear = (
                self.adaptive_policy
                and defect_flag is False
                and ratios_finite
                and not has_defect_ratio
                and finite(conf) and self.min_confidence <= conf <= 1.0
            )

            if not (is_positive or is_clear):
                self.candidate = None
                self.count = 0
                self._streaks.pop(vid, None)
                self.message = '未满足触发条件：检查位姿、帧时效、病害占比和置信度'
                return

            streak = self._streaks.setdefault(vid, {'last_evidence': None, 'candidate': None, 'kind': None, 'count': 0, 'last_good': 0.0})
            identity = (frame, stamp)
            prev_ev = streak['last_evidence']
            if prev_ev is not None and (frame == prev_ev[0] or stamp == prev_ev[1]):
                return
            if prev_ev is not None and stamp < prev_ev[1]:
                streak['count'] = 0
                streak['candidate'] = None
                self.count = 0
                self.candidate = None
                self.message = '拒绝乱序病害帧'
                return
            streak['last_evidence'] = identity
            self.last_evidence = identity

            explicit_nid = data.get('target_node_id', seg.get('target_node_id'))
            if seg.get('target_node_id', explicit_nid) != explicit_nid:
                self._streaks.pop(vid, None)
                self.message = '位姿目标与分割目标不一致'
                return
            node, dist_m = self._select_node(pose, explicit_node_id=explicit_nid)
            if explicit_nid is not None and (type(explicit_nid) is not int or explicit_nid != node):
                self._streaks.pop(vid, None)
                self.message = '核验目标不在有效节点表'
                return
            if self.adaptive_policy and dist_m > self.max_clear_distance_m:
                self._streaks.pop(vid, None)
                self.message = f'{vid} 距目标 N{node} 过远 ({dist_m:.1f}m)，保留本地策略'
                return

            kind = 'boost' if is_positive else 'relax'
            hover_confirmed = data.get('hover_confirmed') is True or seg.get('hover_confirmed') is True
            if hover_confirmed:
                streak['count'] = self.required_frames
            elif node == streak['candidate'] and kind == streak['kind'] and now - streak['last_good'] <= 2.0:
                streak['count'] += 1
            else:
                streak['count'] = 1
            streak['candidate'] = node
            streak['kind'] = kind
            streak['last_good'] = now
            self.candidate = node
            self.count = streak['count']
            self.last_good = now

            kind_cn = '病害帧' if is_positive else '无病害核验帧'
            self.message = f'{vid} 最近节点 N{node}，连续有效{kind_cn} {self.count}/{self.required_frames}'
            if self.count < self.required_frames:
                return
            if not self.connected():
                self.message = f'{kind_cn}已确认，等待真实网关串口连接'
                return

            prior_risk = self._prior_risk(node)
            old = self.nodes_state.get(node)
            active_boost = (old and old['action_mode'] == 'boost' and
                            now < max(old['lease_until'], old['sent_at'] + old['hold_seconds']))
            if is_clear and (prior_risk is None or prior_risk >= 0.85 or active_boost):
                self.message = f'N{node} 先验缺失、风险过高或加密尚未结束，拒绝降频'
                return
            decision = self.policy.evaluate(
                defect_detected=is_positive,
                crack_ratio=float(crack_ratio),
                peeling_ratio=float(peeling_ratio),
                confidence=float(conf),
                node_id=node,
                confidence_source='area_proxy' if seg.get('confidence_source') == 'area_proxy' else 'reported',
                prior_risk=prior_risk if prior_risk is not None else 0.50,
            )

            decision['prior_source'] = 'gateway' if prior_risk is not None else 'fallback'
            same_mode = old is not None and old.get('action_mode') == kind
            if old and old['hold_seconds'] and same_mode and now - old['sent_at'] < self.renew_seconds:
                return

            if self.adaptive_policy:
                mask = int(decision['sensor_mask'])
                demand = int(decision['demand_percent'])
                hold = int(decision['hold_seconds'])
                if is_positive:
                    base_reason = str(seg.get('defect_cn') or '视觉病害')[:48]
                    reason = f"{vid} {base_reason} (VDSI={decision['visual_severity']:.2f}, P={decision['posterior_risk']:.2f}, T*={decision['optimal_period_ms']}ms)"
                else:
                    reason = f"{vid} 无裂缝/剥落核验降频 (P={decision['posterior_risk']:.2f}, T*={decision['optimal_period_ms']}ms)"
            else:
                mask = 7
                demand = 100
                hold = self.hold_seconds
                reason = str(seg.get('defect_cn') or '视觉病害')[:80]

            self._request(
                node,
                reason,
                hold,
                sensor_mask=mask,
                demand_percent=demand,
                action_mode=kind,
                policy_detail=decision,
                source_vehicle=vid,
            )
            action_cn = '加强监测(Boost)' if kind == 'boost' else '适度降频(Relax)'
            self.message = f'已向 N{node} 请求{action_cn}，需求 {demand}% / {hold}s，等待节点确认'

    def ingest(self, data):
        # Supports Jetson UAV / UGV -> cave server -> dashboard telemetry push.
        with self.lock:
            self.last_push = self.clock()
            self.consume(data)
        return self.snapshot()

    def acknowledge(self, record):
        with self.lock:
            state = self.nodes_state.get(record['node_id'])
            if not state or record['request_id'] != state['request_id']:
                return
            if record['kind'] == 'ack' and record['status'] != 0:
                if record['status'] != 2:
                    state['status'] = 'rejected'
                return
            # Confirmation must match the requested policy, not merely the ID.
            if record['sensor_mask'] != state['sensor_mask'] or record['demand_percent'] != state['demand_percent']:
                return
            remaining = record['remaining_seconds']
            if remaining > state['hold_seconds']:
                return
            state.update(
                status='applied' if remaining else 'expired',
                confirmed_at=self.clock(),
                lease_until=self.clock() + remaining,
                remaining_seconds=remaining,
            )

    def maintain(self):
        with self.lock:
            now = self.clock()
            for node, state in self.nodes_state.items():
                if state['status'] == 'waiting_ack' and now - state['last_send'] >= 2:
                    if state['attempts'] >= 3 or now - state['sent_at'] >= 6:
                        state['status'] = 'timeout'
                    elif self.connected():
                        self.sender(
                            node,
                            state['request_id'],
                            state['sensor_mask'],
                            state['demand_percent'],
                            state['hold_seconds'],
                            state['sent_at'] + 6.0,
                        )
                        state['attempts'] += 1
                        state['last_send'] = now
                if state['status'] in ('applied', 'unconfirmed'):
                    if now >= state['lease_until']:
                        state['status'] = 'expired'
                    elif now - state['confirmed_at'] > 12:
                        state['status'] = 'unconfirmed'

    def snapshot(self):
        with self.lock:
            now = self.clock()
            nodes = []
            for state in self.nodes_state.values():
                item = {k: v for k, v in state.items() if k not in ('sent_at', 'last_send', 'lease_until', 'confirmed_at')}
                item['remaining_seconds'] = max(0, math.ceil(state['lease_until'] - now))
                item['last_confirmation_age_s'] = None if state['confirmed_at'] is None else round(now - state['confirmed_at'], 1)
                nodes.append(item)
            return {
                'enabled': self.enabled,
                'adaptive_policy': self.adaptive_policy,
                'policy_model': 'Bounded visual likelihood + discrete multi-device risk/energy optimization' if self.adaptive_policy else 'Fixed boost',
                'uav_url': self.uav_url,
                'message': self.message,
                'candidate_node': self.candidate,
                'confirmation_frames': self.count,
                'required_frames': self.required_frames,
                'hold_seconds': self.hold_seconds,
                'min_confidence': self.min_confidence,
                'map_file': str(self.map_path),
                'nodes': nodes,
            }

    def _run(self):
        while not self.stop_event.is_set():
            with self.lock:
                enabled = self.enabled
                url = self.uav_url
            if enabled and self.clock() - self.last_push >= 5:
                try:
                    data = self.fetch(url)
                    with self.lock:
                        if self.enabled and self.uav_url == url and self.clock() - self.last_push >= 5:
                            self.consume(data)
                except Exception as exc:
                    with self.lock:
                        if self.clock() - self.last_push >= 5:
                            self.count = 0
                            self.candidate = None
                            self.message = f'无人机未连接：{exc}'
            self.maintain()
            self.stop_event.wait(0.5)

    def start(self):
        self.thread = threading.Thread(target=self._run, name='visual-inspection', daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=3)
