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

function nodeCard(def, data, config, risk, now, packetAirtime) {
  const online = isOnline(data, now);
  const metrics = metricsFor(def, data);
  const draft = configDrafts.get(def.id) || config || { mode: 'risk', interval_ms: 1000 };
  const activeInterval = Number(config?.active_interval_ms || draft.interval_ms || 1000);
  const occupancy = packetAirtime / activeInterval * 100;
  const riskLevel = risk?.level || 'normal';
  const riskNames = { normal: '正常', warning: '关注', high: '高风险' };
  const riskReasons = risk?.reasons?.length ? risk.reasons.join('、') : '暂无异常';
  const commandNames = {
    waiting_data: '等待数据', pending: '档位下发中', retrying: '正在重试',
    applied: '档位已确认', timeout: '档位确认超时', rejected: '节点拒绝',
    disabled: '固定模式', idle: '档位已同步'
  };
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
      <div class="risk-strip ${riskLevel}">
        <strong>${riskNames[riskLevel] || riskLevel} · ${number(risk?.score || 0, 0)}%</strong>
        <span title="${escapeHtml(riskReasons)}">${escapeHtml(riskReasons)}</span>
        <small>目标 ${integer(risk?.desired_interval_ms)} ms · 实际 ${integer(risk?.applied_interval_ms)} ms · ${commandNames[risk?.command_status] || '等待判定'}</small>
      </div>
      <div class="report-control" data-node-id="${def.id}">
        <label>控制模式
          <select class="report-mode">
            <option value="risk" ${draft.mode === 'risk' ? 'selected' : ''}>风险自适应</option>
            <option value="fixed" ${draft.mode === 'fixed' ? 'selected' : ''}>固定上报</option>
          </select>
        </label>
        <label>采样模式
          <span class="control-value">自适应</span>
        </label>
        <label>固定上报周期
          <select class="report-period" ${draft.mode === 'risk' ? 'disabled' : ''}>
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
  const { status, nodes, readings, ports, configs = [], risks = [], channel = {}, server_time: serverTime } = snapshot;
  const now = new Date(serverTime).getTime();
  const latest = new Map(nodes.map((item) => [item.node_id, item]));
  const configMap = new Map(configs.map((item) => [item.node_id, item]));
  const riskMap = new Map(risks.map((item) => [item.node_id, item]));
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
    activeElement.matches('.report-period, .report-mode');
  // Replacing innerHTML destroys an open native <select>. Keep the node cards
  // mounted while a period selector has focus; the rest of the dashboard still
  // refreshes, and cards catch up as soon as the user leaves the selector.
  if (!periodSelectorOpen) {
    nodeGrid.innerHTML = NODE_DEFS.map((def) =>
      nodeCard(def, latest.get(def.id), configMap.get(def.id), riskMap.get(def.id), now, Number(channel.packet_airtime_ms || 25.664))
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
  const mode = control.querySelector('.report-mode').value;
  control.querySelector('.report-period').disabled = mode === 'risk';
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
    mode: control.querySelector('.report-mode').value,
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
  nodes: [], readings: [], configs: [], risks: [], channel: {}, ports: [], server_time: new Date().toISOString()
});
refresh();
setInterval(refresh, 1000);
