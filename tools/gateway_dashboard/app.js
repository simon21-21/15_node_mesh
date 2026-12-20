const NODE_DEFS = [
  { id: 1, kind: 'distance', name: '距离节点', color: '#43d9bd' },
  { id: 2, kind: 'distance', name: '距离节点', color: '#43d9bd' },
  { id: 3, kind: 'distance', name: '距离节点', color: '#43d9bd' },
  { id: 4, kind: 'inclination', name: '倾角节点', color: '#ffb85c' },
  { id: 5, kind: 'inclination', name: '倾角节点', color: '#ffb85c' },
  { id: 6, kind: 'inclination', name: '倾角节点', color: '#ffb85c' },
  { id: 7, kind: 'environment', name: '环境节点', color: '#9b8cff' },
  { id: 8, kind: 'environment', name: '环境节点', color: '#9b8cff' },
  { id: 9, kind: 'environment', name: '环境节点', color: '#9b8cff' },
  { id: 10, kind: 'temphum', name: '温湿度节点', color: '#55a7ff' },
  { id: 11, kind: 'temphum', name: '温湿度节点', color: '#55a7ff' },
  { id: 12, kind: 'temphum', name: '温湿度节点', color: '#55a7ff' },
  { id: 13, kind: 'water', name: '水浸节点', color: '#f06f8d' },
  { id: 14, kind: 'water', name: '水浸节点', color: '#f06f8d' },
  { id: 15, kind: 'water', name: '水浸节点', color: '#f06f8d' },
];

const $ = (id) => document.getElementById(id);
const escapeHtml = (value) => String(value ?? '').replace(/[&<>'"]/g, (char) => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;'
}[char]));
const number = (value, digits = 1) => value == null ? '—' : Number(value).toFixed(digits);
const integer = (value) => value == null ? '—' : String(value);
const timeOnly = (iso) => iso ? new Date(iso).toLocaleTimeString('zh-CN', { hour12: false }) : '—';
const isOnline = (reading, now) => reading && now - new Date(reading.pc_time_iso).getTime() <= 45000;
const configDrafts = new Map();

function metricsFor(def, data) {
  if (!data) return [
    ['主读数', '—', ''], ['速度 X', '—', 'mm/s'], ['速度 Y', '—', 'mm/s'],
    ['速度 Z', '—', 'mm/s'], ['RSSI', '—', 'dBm'], ['SNR', '—', 'dB']
  ];
  const validMask = Number(data.valid_mask || 0);
  const vibrationValid = (validMask & 1) !== 0;
  const common = [
    ['速度 X', number(vibrationValid ? data.vel_x_mm_s : null, 2), 'mm/s'],
    ['速度 Y', number(vibrationValid ? data.vel_y_mm_s : null, 2), 'mm/s'],
    ['速度 Z', number(vibrationValid ? data.vel_z_mm_s : null, 2), 'mm/s'],
  ];
  if (def.kind === 'water') {
    const distance = (validMask & 2) && data.distance_mm != null ? data.distance_mm / 1000 : null;
    return [['距离', number(distance, 3), 'm'], ['水浸 RAW', integer((validMask & 32) ? data.leak_raw : null), ''], ...common];
  }
  if (def.kind === 'distance') {
    const distance = (validMask & 2) && data.distance_mm != null ? data.distance_mm / 1000 : null;
    return [['距离', number(distance, 3), 'm'], ...common, ['温度', number(vibrationValid ? data.sensor_temp_c : null), '°C'], ['RSSI', number(data.rssi_dbm), 'dBm']];
  }
  if (def.kind === 'inclination') {
    const inclinationValid = (validMask & 4) !== 0;
    return [['Roll', number(inclinationValid ? data.roll_deg : null), '°'], ['Pitch', number(inclinationValid ? data.pitch_deg : null), '°'], ['Yaw', number(inclinationValid ? data.yaw_deg : null), '°'], ...common];
  }
  return [
    ['环境温度', number((validMask & 8) ? data.ambient_temp_c : null), '°C'],
    ['相对湿度', number((validMask & 16) ? data.relative_humidity_pct : null), '%'],
    ['浸水 RAW', integer((validMask & 32) ? data.leak_raw : null), ''],
    ...common
  ];
}

function samplingView(rows = [], now) {
  const names = ['振动 WTVB02', '位移 / 距离', '倾角', '温湿度', '渗水'];
  if (!rows.length) return '<div class="sampling-panel">节点端独立学习采集 · 等待采集状态（约15秒一次）</div>';
  return '<div class="sampling-panel">' + rows.map(s => {
    const internal = (s.flags & 4) !== 0;
    const measurementMode = s.sensor_id === 1 && (s.flags & 128) !== 0;
    const filterBandwidth = s.sensor_id === 2 && (s.flags & 128) !== 0;
    const fixedPolling = s.applied_setting === 254;
    const verified = (s.flags & 8) !== 0;
    const fault = (s.flags & 16) !== 0;
    const stale = now - new Date(s.pc_time_iso).getTime() > 45000;
    const trained = (s.flags & 2) !== 0;
    const settling = (s.flags & 64) !== 0;
    const state = stale ? '状态过期' : fault ? '读取异常' : fixedPolling ? '固定读取' :
      !trained ? (settling && s.sensor_id === 0 ? '启动频带探测 / 正常基准尚未建立' : '启动正常基准学习') :
      !verified && (internal || filterBandwidth) ? '唯一正常基准已保留 / 配置未确认，暂停评分' :
      settling ? '唯一正常基准已保留 / 探测或切档稳定中，暂停评分' : '在线学习 / 使用启动唯一正常基准';
    const sgfModes = ['高精度', '标准', '高速'];
    const modeName = verified && sgfModes[s.applied_setting] ? sgfModes[s.applied_setting] : '未确认';
    const bandwidths = [256, 188, 98, 42, 20, 10, 5];
    const bandwidthName = verified && bandwidths[s.applied_setting] ? bandwidths[s.applied_setting] + ' Hz' : '未确认';
    const actual = fixedPolling ? '固定周期' : internal && verified ? number(s.applied_hz, 0) + ' Hz' :
      internal ? '内部频率未确认' : filterBandwidth ? '滤波带宽 ' + bandwidthName : measurementMode ? '测量模式 ' + modeName :
      [2, 3, 4].includes(s.sensor_id) ? '公开协议未提供内部调频' : '内部调频协议待确认';
    const request = internal ? '频率需求 + 有限异常裕量 ' + number(s.requested_millihz / 1000, 1) + ' Hz · ' : '';
    const limited = s.flags & 32 ? ' · 传感器频带限制（限档或保持原率）' : '';
    const modes = ['时域低频', '时域高频', '频域'];
    const algorithm = internal ? ' · 算法 ' + (modes[s.vibration_mode] || '未确认') :
      filterBandwidth ? ' · 带宽控制，非内部采样率' : measurementMode ? ' · 内部 Hz 未标定' : '';
    return '<div class="sampling-row ' + (fault || stale ? 'sampling-fault' : '') + '">' +
      '<strong>' + names[s.sensor_id] + ' · ' + actual + '</strong>' +
      '<span>' + state + (fixedPolling ? ' · 不参与学习与调频' :
        fault || stale ? ' · 未评分' : !trained ? ' · ' + s.learned_samples + ' / 64 有效样本' :
        settling || (!verified && (internal || filterBandwidth)) ? ' · 已学习 ' + s.learned_samples + ' 条' :
        ' · 异常分数 ' + s.risk_percent + '/100 · ' + s.learned_samples + ' 条') + '</span>' +
      '<small>' + request + '读取 ' + s.poll_ms + ' ms' + limited + algorithm + '</small></div>';
  }).join('') + '</div>';
}

function ruleRiskView(risk) {
  if (!risk?.updated_at) return '';
  const names = { normal: '正常', warning: '关注', high: '高风险' };
  const synNames = { parallel:'同升无增益', discordant:'多源分歧', visual_confirmed: '空地视觉互证', corroborated: '多源DST协同互证', single_modal: '单源孤立告警(待核验)', baseline: '基线平稳' };
  const synState = risk.synergy_state || 'baseline';
  const dstLine = risk.dst_belief != null
    ? `<br>DST融合 Bel=${number(risk.dst_belief * 100, 1)}% · Max=${number(risk.max_baseline_score ?? risk.score, 0)}% · 增益 ${(Number(risk.synergy_gain || 0) >= 0 ? '+' : '')}${number(Number(risk.synergy_gain || 0) * 100, 1)}% · 不确定度 m(Θ)=${number(Number(risk.dst_uncertainty || 0) * 100, 0)}% · 冲突 K=${number(risk.dst_conflict || 0, 2)}`
    : '';
  return `<div class="risk-strip ${escapeHtml(risk.level || 'normal')}">
    <strong>地面端DST协同评估 · ${names[risk.level] || '待判定'} · ${number(risk.score || 0, 0)}分 [${escapeHtml(synNames[synState] || synState)}]</strong>
    <span>${escapeHtml((risk.reasons || []).join('、') || '暂无异常')}${dstLine}</span>
    <small>Shapley 贡献（分） ${escapeHtml(Object.entries(risk.shapley || {}).map(([k,v])=>k+" "+number(100*v,1)).join(" · ") || "暂无有效模态")}</small></div>`;
}

function inspectionView(state) {
  if (!state) return '';
  const isRelax = state.action_mode === 'relax' || ((Number(state.sensor_mask || 0) & 0x80) !== 0);
  const modeTag = isRelax ? '无病害降频 (Relax)' : '病害加密 (Boost)';
  const labels={waiting_ack:'等待节点确认',applied:isRelax?'节点已接受适度降频':'节点已接受加强监测',rejected:'节点拒绝',timeout:'确认超时',expired:'临时请求已结束',unconfirmed:'节点状态未刷新'};
  const pol = state.policy ? ` · VDSI=${number(state.policy.visual_severity,2)} · P=${number(state.policy.posterior_risk,2)} · 连续参考 ${integer(state.policy.optimal_period_ms)} ms · 轮询边界 ${escapeHtml(Object.entries(state.policy.poll_bounds_ms || {}).map(([k,v])=>k+" "+v+" ms").join(" / "))}` : '';
  return `<div class="sampling-panel inspection-node"><strong>${escapeHtml(state.source_vehicle || 'UAV')} 视觉闭环 [${modeTag}] · ${escapeHtml(labels[state.status] || state.status)}</strong><br>
    ${escapeHtml(state.reason)} · 需求 ${integer(state.demand_percent)}% · 剩余约 ${integer(state.remaining_seconds)} s${pol}
    <small>区间风险与设备约束优化。实际轮询见下方采集状态</small></div>`;
}

function renderInspection(info) {
  if (!info || !$('inspectionStatus')) return;
  const input=$('inspectionUav');
  if (input && document.activeElement!==input) input.value=info.uav_url;
  $('inspectionStatus').textContent=(info.enabled?'后台联动开启 · ':'后台联动停用 · ')+info.message;
  $('inspectionDisable').disabled=!info.enabled;
}

function nodeCard(def, data, config, sampling, now, packetAirtime, risk, inspection) {
  const online = isOnline(data, now);
  const metrics = metricsFor(def, data);
  const draft = configDrafts.get(def.id) || config || { mode: 'fixed', interval_ms: 1000 };
  const activeInterval = Number(config?.active_interval_ms || draft.interval_ms || 1000);
  const occupancy = packetAirtime / activeInterval * 100;
  const configStatus = config?.status === 'pending' ? '等待节点确认' :
    config?.status === 'applied' ? '已生效' : config?.status === 'rejected' ? '节点拒绝' : '尚未确认';
  return `
    <article class="node-card ${online ? '' : 'offline'}" style="--node-color:${def.color}">
      <div class="node-head">
        <div class="node-id"><strong>N${def.id}</strong><span>${def.name}</span></div>
        <span class="online-badge">${online ? 'ONLINE' : 'OFFLINE'}</span>
      </div>
      <div class="node-meta">
        <span>SEQ ${data ? integer(data.sequence) : '—'}</span>
        <span>VIA N${data ? integer(data.via_node) : '—'}</span>
        <span>HOPS ${data ? integer(data.hops) : '—'}</span>
      </div>
      <div class="metrics">
        ${metrics.map(([label, value, unit], index) => `
          <div class="metric ${index === 0 ? 'accent' : ''}">
            <span>${label}</span><strong>${value}${unit ? ` <small>${unit}</small>` : ''}</strong>
          </div>`).join('')}
      </div>
      <div class="node-footer">
        <span>${data ? `MASK 0x${Number(data.valid_mask).toString(16).padStart(2, '0')}` : 'NO DATA'}</span>
        <span>${data ? timeOnly(data.pc_time_iso) : '等待数据'}</span>
      </div>
      ${inspectionView(inspection)}
      ${ruleRiskView(risk)}
      ${samplingView(sampling, now)}
      <div class="report-control" data-node-id="${def.id}">
        <label>固定上报周期
          <select class="report-period">
            <option value="500" ${Number(draft.interval_ms) === 500 ? 'selected' : ''}>0.5 s</option>
            <option value="1000" ${Number(draft.interval_ms) === 1000 ? 'selected' : ''}>1 s</option>
            <option value="3000" ${Number(draft.interval_ms) === 3000 ? 'selected' : ''}>3 s</option>
          </select>
        </label>
        <button class="apply-report" type="button">应用</button>
        <small class="config-state ${config?.status || ''}">${configStatus} · 当前约 ${occupancy.toFixed(1)}%</small>
      </div>
    </article>`;
}

function keyReading(row) {
  const validMask = Number(row.valid_mask || 0);
  if (row.node_kind === 1) return `${number((validMask & 2) && row.distance_mm != null ? row.distance_mm / 1000 : null, 3)} m`;
  if (row.node_kind === 2) return `R ${number(row.roll_deg)}° · P ${number(row.pitch_deg)}° · Y ${number(row.yaw_deg)}°`;
  if (row.node_kind === 4) return `${number(row.ambient_temp_c)} °C · ${number(row.relative_humidity_pct)}% · Leak ${integer(row.leak_raw)}`;
  return '—';
}

function render(snapshot) {
  const { status, nodes, readings, ports, configs = [], sampling = [], risks = [], inspection = null, channel = {}, server_time: serverTime } = snapshot;
  renderInspection(inspection);
  const inspectionMap=new Map((inspection?.nodes || []).map(item=>[item.node_id,item]));
  const now = new Date(serverTime).getTime();
  const latest = new Map(nodes.map((item) => [item.node_id, item]));
  const configMap = new Map(configs.map((item) => [item.node_id, item]));
  const riskMap = new Map(risks.map((item) => [item.node_id, item]));
  const samplingMap = new Map(NODE_DEFS.map(def => [def.id, sampling.filter(item => item.node_id === def.id)]));
  const onlineNodes = nodes.filter((item) => isOnline(item, now));
  const avgRssi = onlineNodes.length ? onlineNodes.reduce((sum, item) => sum + Number(item.rssi_dbm || 0), 0) / onlineNodes.length : null;

  $('statusDot').classList.toggle('online', status.connected);
  $('connectionState').textContent = status.connection_state;
  $('connectionDetail').textContent = status.last_error || (status.serial_port ? `${status.serial_port} · 115200 baud` : '等待 gateway 串口');
  $('onlineCount').textContent = onlineNodes.length;
  $('packetCount').textContent = status.received.toLocaleString('zh-CN');
  $('malformedCount').textContent = `${status.malformed} 条异常数据`;
  $('averageRssi').textContent = avgRssi == null ? '—' : `${avgRssi.toFixed(1)} dBm`;
  $('channelOccupancy').textContent = channel.estimated_occupancy_pct == null ? '—' : `${channel.estimated_occupancy_pct}%`;
  $('channelNote').textContent = channel.note || 'SF7 / 500 kHz，单跳估算';
  $('saveState').textContent = status.output_file ? '正在保存 CSV' : '等待首条数据';
  $('outputPath').textContent = status.output_file || '收到数据后自动创建 CSV';
  $('outputPath').title = status.output_file || '';
  const nodeGrid = $('nodeGrid');
  const activeElement = document.activeElement;
  const periodSelectorOpen = activeElement && nodeGrid.contains(activeElement) &&
    activeElement.matches('.report-period');
  // Replacing innerHTML destroys an open native <select>. Keep the node cards
  // mounted while a period selector has focus; the rest of the dashboard still
  // refreshes, and cards catch up as soon as the user leaves the selector.
  if (!periodSelectorOpen) {
    nodeGrid.innerHTML = NODE_DEFS.map((def) =>
      nodeCard(def, latest.get(def.id), configMap.get(def.id), samplingMap.get(def.id), now, Number(channel.packet_airtime_ms || 25.664), riskMap.get(def.id), inspectionMap.get(def.id))
    ).join('');
  }
  $('lastRefresh').textContent = `刷新于 ${timeOnly(serverTime)}`;

  const rows = [...readings].reverse().slice(0, 40);
  $('readingsBody').innerHTML = rows.length ? rows.map((row) => `
    <tr>
      <td>${escapeHtml(timeOnly(row.pc_time_iso))}</td>
      <td><span class="node-pill">N${integer(row.node_id)}</span></td>
      <td>${escapeHtml(row.node_kind_name)}</td>
      <td>${integer(row.sequence)}</td>
      <td>${number(row.rssi_dbm)} dBm</td>
      <td>${number(row.snr_db)} dB</td>
      <td>N${integer(row.via_node)} / ${integer(row.hops)} hop</td>
      <td>${escapeHtml(keyReading(row))}</td>
    </tr>`).join('') : '<tr class="empty-row"><td colspan="8">正在等待 gateway 数据…</td></tr>';
  updatePorts(ports, status.serial_port);
}

function updatePorts(ports, activePort) {
  const select = $('portSelect');
  const current = select.value;
  const signature = JSON.stringify(ports);
  if (select.dataset.signature === signature) return;
  select.dataset.signature = signature;
  select.innerHTML = '<option value="">自动发现串口</option>' + ports.map((port) =>
    `<option value="${escapeHtml(port.device)}">${escapeHtml(port.device)} · ${escapeHtml(port.description || '串口设备')}</option>`
  ).join('');
  select.value = ports.some((port) => port.device === current) ? current : (activePort === 'DEMO' ? '' : activePort || '');
}

let toastTimer;
function toast(message) {
  const element = $('toast');
  element.textContent = message;
  element.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => element.classList.remove('show'), 2600);
}

async function refresh() {
  try {
    const response = await fetch('/api/snapshot?limit=80', { cache: 'no-store' });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    render(await response.json());
  } catch (error) {
    $('statusDot').classList.remove('online');
    $('connectionState').textContent = '本地服务已断开';
    $('connectionDetail').textContent = error.message;
  }
}

$('connectButton').addEventListener('click', async () => {
  try {
    const response = await fetch('/api/connect', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ port: $('portSelect').value || null }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || '连接失败');
    toast('正在连接 gateway…');
    refresh();
  } catch (error) {
    toast(error.message);
  }
});

$('nodeGrid').addEventListener('change', (event) => {
  const control = event.target.closest('.report-control');
  if (!control) return;
  const nodeId = Number(control.dataset.nodeId);
  const mode = 'fixed';
  configDrafts.set(nodeId, {
    mode,
    interval_ms: Number(control.querySelector('.report-period').value),
  });
});

$('nodeGrid').addEventListener('click', async (event) => {
  const button = event.target.closest('.apply-report');
  if (!button) return;
  const control = button.closest('.report-control');
  const nodeId = Number(control.dataset.nodeId);
  const body = {
    node_id: nodeId,
    mode: 'fixed',
    interval_ms: Number(control.querySelector('.report-period').value),
  };
  button.disabled = true;
  try {
    const response = await fetch('/api/report-config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || '配置下发失败');
    configDrafts.delete(nodeId);
    toast(`节点 ${nodeId} 配置已发送，等待确认`);
    refresh();
  } catch (error) {
    toast(error.message);
  } finally {
    button.disabled = false;
  }
});

render({
  status: { connected: false, connection_state: '正在启动本地服务', serial_port: null, last_error: null, received: 0, malformed: 0, output_file: null },
  nodes: [], readings: [], configs: [], sampling: [], channel: {}, ports: [], server_time: new Date().toISOString()
});
refresh();
setInterval(refresh, 1000);

async function configureInspection(enabled) {
  try {
    const response=await fetch('/api/inspection/source',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({enabled,uav_url:$('inspectionUav').value.trim()})});
    const result=await response.json();if(!response.ok)throw Error(result.error || '配置失败');
    renderInspection(result);toast(enabled?'后台联动已开启':'已停用联动，并请求释放临时档位');
  } catch(error) { toast(error.message); }
}
$('inspectionEnable')?.addEventListener('click',()=>configureInspection(true));
$('inspectionDisable')?.addEventListener('click',()=>configureInspection(false));
