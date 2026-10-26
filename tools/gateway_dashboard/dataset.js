(() => {
  'use strict';
  const el = id => document.getElementById(id);
  const colors = { normal: '#b8f34b', warning: '#ffb85c', high: '#ff6b63' };
  const names = { normal: '正常', warning: '关注', high: '高风险' };
  const typeNames = { vibration_velocity: '振动速度偏高', vibration_acceleration: '振动加速度偏高', vibration_displacement: '振动位移偏高', distance: '距离异常', inclination: '倾角异常', temperature: '温度异常', humidity: '湿度异常', water_leak: '水浸异常', sensor_fault: '传感器读取不完整' };
  const fmt = value => Number(value || 0).toLocaleString('zh-CN');
  const short = value => Number(value).toLocaleString('zh-CN', { maximumFractionDigits: Math.abs(value) < 1 ? 3 : 2 });
  const html = value => String(value).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  let snapshot = null;
  let geometry = null;
  let requestVersion = 0;
  let pollTimer;

  function switchPage() {
    const dataset = location.hash === '#dataset';
    el('datasetPage').hidden = !dataset;
    el('monitorPage').hidden = dataset;
    for (const [id, active] of [['monitorTab', !dataset], ['datasetTab', dataset]]) {
      if (active) el(id).setAttribute('aria-current', 'page');
      else el(id).removeAttribute('aria-current');
    }
    if (dataset) refresh();
    else { clearTimeout(pollTimer); requestVersion++; }
  }
  el('monitorTab').addEventListener('click', () => { location.hash = 'monitor'; });
  el('datasetTab').addEventListener('click', () => { location.hash = 'dataset'; });
  window.addEventListener('hashchange', switchPage);

  function thresholdsEqual(items) {
    if (!items.length) return false;
    const comparable = item => JSON.stringify(Object.fromEntries(Object.entries(item).filter(([k]) => k !== 'node')));
    return items.every(item => comparable(item) === comparable(items[0]));
  }

  function levelAt(value, threshold) {
    if (threshold.mode === 'score') return value >= threshold.high_score ? 'high' : value >= threshold.warning_score ? 'warning' : 'normal';
    if (threshold.mode === 'upper') return value >= threshold.high ? 'high' : value >= threshold.warning ? 'warning' : 'normal';
    if (threshold.mode === 'range') return value <= threshold.high_low || value >= threshold.high_high ? 'high' : value <= threshold.warning_low || value >= threshold.warning_high ? 'warning' : 'normal';
    if (threshold.mode === 'state') {
      if (threshold.alarm_value != null) return Math.round(value) === threshold.alarm_value ? 'high' : 'normal';
      if (threshold.track_change === false) return 'normal';
      if (threshold.baseline != null) return Math.round(value) !== threshold.baseline ? 'high' : 'normal';
    }
    return null;
  }

  function thresholdText(item, unit) {
    if (item.mode === 'score') return `分数区间：正常 [0, ${short(item.warning_score)}) · 关注 [${short(item.warning_score)}, ${short(item.high_score)}) · 高风险 [${short(item.high_score)}, 100]`;
    if (item.mode === 'upper') return `正常区上界 ${short(item.normal)} ${unit}；关注区起点 ${short(item.warning)}；高风险区起点 ${short(item.high)}`;
    if (item.mode === 'range') return `正常基准 ${short(item.normal_low)}～${short(item.normal_high)} ${unit}；关注区外边界 ${short(item.warning_low)} / ${short(item.warning_high)}；高风险区外边界 ${short(item.high_low)} / ${short(item.high_high)}`;
    return item.alarm_value != null ? `水浸报警状态：${item.alarm_value}` : item.track_change === false ? '未配置水浸报警状态，且已关闭启动基准变化判定' : `水浸基准：${item.baseline ?? '尚未建立'}；偏离启动基准时记为高风险`;
  }

  function render(data) {
    snapshot = data;
    const summary = data.summary;
    const elapsed = Math.max(0, Math.floor(data.server_time - data.started_at));
    el('datasetDuration').textContent = [Math.floor(elapsed / 3600), Math.floor(elapsed / 60) % 60, elapsed % 60].map(n => String(n).padStart(2, '0')).join(':');
    el('dsRecords').textContent = fmt(summary.records);
    el('dsUnique').textContent = fmt(summary.unique_samples);
    el('dsEligible').textContent = fmt(summary.eligible);
    el('dsQuality').textContent = fmt(summary.invalid + summary.warming_up + (summary.unsupported || 0));
    el('dsQualityDetail').textContent = `无效 ${fmt(summary.invalid)} · 建立基线 ${fmt(summary.warming_up)}${summary.unsupported ? ` · 未知类型 ${fmt(summary.unsupported)}` : ''}`;
    const pending = Math.max(0, data.captured_records - (data.processed_records || 0));
    el('datasetLive').textContent = `${data.demo ? '演示数据 · ' : ''}${data.nodes.filter(n => n.online).length} 个在线节点 · ${pending ? `${pending} 条待标注` : '统计已同步'}`;
    el('datasetError').hidden = !data.error;
    el('datasetError').textContent = data.error || '';
    const selector = el('datasetNode');
    const nodeSignature = data.nodes.map(n => n.node).join(',');
    if (selector.dataset.signature !== nodeSignature) {
      const selected = selector.value;
      selector.innerHTML = '<option value="0">全部已采集节点</option>' + data.nodes.map(n => `<option value="${n.node}">N${n.node}</option>`).join('');
      if (data.nodes.some(n => String(n.node) === selected)) selector.value = selected;
      selector.dataset.signature = nodeSignature;
    }
    const metricSelector = el('datasetMetric');
    if (!metricSelector.dataset.loaded) {
      const selected = metricSelector.value;
      metricSelector.innerHTML = data.metrics.map(m => `<option value="${html(m.key)}">${html(m.label)} · ${html(m.unit)}</option>`).join('');
      metricSelector.value = selected;
      metricSelector.dataset.loaded = '1';
    }
    el('datasetBands').innerHTML = Object.keys(names).map(key => `<span style="--band-color:${colors[key]}">${names[key]} · ${fmt(data.bands[key])}</span>`).join('');
    const total = Object.values(data.levels).reduce((a, b) => a + b, 0);
    el('datasetLevels').innerHTML = Object.keys(names).map(key => {
      const n = data.levels[key] || 0, percent = total ? n / total * 100 : 0;
      return `<div class="dataset-level" style="--band-color:${colors[key]}"><div><span>${names[key]}</span><small>${fmt(n)} · ${percent.toFixed(1)}%</small></div><div class="dataset-level-track"><i style="width:${percent}%"></i></div></div>`;
    }).join('');
    el('datasetTypes').innerHTML = Object.entries(data.types).map(([type, count]) => `<span>${html(typeNames[type] || type)} <b>${fmt(count)}</b></span>`).join('') || '<p>当前范围尚无风险原因标签</p>';
    el('datasetNodes').innerHTML = data.nodes.length ? data.nodes.map(n => `<tr><td><span class="node-pill">N${n.node}</span></td><td><span class="dataset-node-state ${n.online ? '' : 'offline'}">${n.online ? '在线' : '离线'}</span></td><td>${fmt(n.records)}</td><td>${fmt(n.unique_samples)}</td><td>${fmt(n.eligible)} <small> / ${n.unique_samples ? (n.eligible / n.unique_samples * 100).toFixed(1) : '0.0'}%</small></td></tr>`).join('') : '<tr class="empty-row"><td colspan="5">等待节点加入…</td></tr>';
    const histogram = data.histogram;
    const same = thresholdsEqual(data.thresholds);
    const thresholdInfo = same ? thresholdText(data.thresholds[0], histogram.unit) : data.thresholds.length ? '各节点阈值或基准不同；选择单个节点查看对应区间。' : '';
    el('datasetChartNote').textContent = `${fmt(histogram.count)} 份具有该指标的样本。${thresholdInfo}。${histogram.metric === 'risk_score' ? '背景与柱色均按即时分数区间；左下统计为实际风险等级。' : '背景为当前指标的分数区间，柱色为该样本的综合分数区间；其他指标也可能触发风险。'}`;
    el('datasetBins').innerHTML = histogram.bins.map((b, i) => `<tr><td>[${short(b.low)}, ${short(b.high)}${i === histogram.bins.length - 1 ? ']' : ')'}</td><td>${fmt(b.count)}</td><td>${histogram.count ? (b.count / histogram.count * 100).toFixed(2) : '0.00'}%</td></tr>`).join('') || '<tr class="empty-row"><td colspan="3">暂无数据</td></tr>';
    el('datasetFilePath').textContent = data.files.labeled || '等待首条数据';
    el('datasetSaveNote').textContent = `本次共接收 ${fmt(data.captured_records)} 条，已标注 ${fmt(data.processed_records)} 条；解析异常 ${fmt(data.malformed_records)} 条。${data.demo ? '当前为演示会话，请与实测数据分开使用。' : '每条标签关联对应的原始记录。'}`;
    for (const [id, kind] of [['downloadLabeled', 'labeled'], ['downloadRaw', 'raw'], ['downloadMetadata', 'metadata']]) {
      el(id).setAttribute('aria-disabled', String(!data.files[kind]));
      el(id).tabIndex = data.files[kind] ? 0 : -1;
    }
    draw();
  }

  function draw() {
    if (!snapshot || el('datasetPage').hidden) return;
    const canvas = el('datasetChart');
    const rect = canvas.getBoundingClientRect();
    const width = rect.width, height = rect.height;
    const ratio = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * ratio); canvas.height = Math.round(height * ratio);
    const ctx = canvas.getContext('2d');
    ctx.scale(ratio, ratio);
    const left = width < 500 ? 46 : 62, top = 28, right = width - 18, bottom = height - 46;
    const plotWidth = right - left, plotHeight = bottom - top;
    const h = snapshot.histogram;
    ctx.font = '11px "Segoe UI", "Microsoft YaHei", sans-serif';
    ctx.fillStyle = '#83a198'; ctx.textAlign = 'left';
    ctx.fillText(el('datasetScale').value === 'percent' ? '样本占比 (%)' : '样本数量', left, 13);
    geometry = null;
    if (!h.bins.length) {
      ctx.textAlign = 'center'; ctx.fillText('等待所选指标的数据…', width / 2, height / 2);
      canvas.setAttribute('aria-label', '暂无所选指标的数据');
      return;
    }
    const min = h.bins[0].low, max = h.bins[h.bins.length - 1].high;
    const x = v => left + (v - min) / (max - min) * plotWidth;
    const percent = el('datasetScale').value === 'percent';
    const value = b => percent ? b.count / h.count * 100 : b.count;
    const rawMax = Math.max(1, ...h.bins.map(value));
    const yMax = percent ? Math.min(100, Math.max(5, Math.ceil(rawMax / 5) * 5)) : Math.max(5, Math.ceil(rawMax / 5) * 5);
    const threshold = thresholdsEqual(snapshot.thresholds) ? snapshot.thresholds[0] : null;
    if (threshold) {
      // Slice the background at exact threshold boundaries, independent of bin width.
      const boundaries = [min, max, ...['warning_score', 'high_score'].filter(() => threshold.mode === 'score').map(k => threshold[k]),
        ...['warning', 'high', 'warning_low', 'warning_high', 'high_low', 'high_high'].map(k => threshold[k])]
        .filter(v => Number.isFinite(v) && v >= min && v <= max);
      if (threshold.mode === 'state') boundaries.push(0.5);
      const sorted = [...new Set(boundaries)].sort((a, b) => a - b);
      for (let i = 0; i < sorted.length - 1; i++) {
        const level = levelAt((sorted[i] + sorted[i + 1]) / 2, threshold);
        if (level) { ctx.fillStyle = colors[level] + '12'; ctx.fillRect(x(sorted[i]), top, x(sorted[i + 1]) - x(sorted[i]), plotHeight); }
      }
      ctx.save(); ctx.setLineDash([4, 5]);
      for (const v of sorted.slice(1, -1)) {
        ctx.strokeStyle = '#9dbcb04d'; ctx.beginPath(); ctx.moveTo(x(v), top); ctx.lineTo(x(v), bottom); ctx.stroke();
      }
      ctx.restore();
    }
    ctx.textAlign = 'right';
    for (let i = 0; i <= 5; i++) {
      const y = bottom - plotHeight * i / 5;
      ctx.strokeStyle = '#aeccbf10';
      ctx.beginPath(); ctx.moveTo(left, y); ctx.lineTo(right, y); ctx.stroke();
      ctx.fillStyle = '#83a198'; ctx.fillText(short(yMax * i / 5), left - 9, y + 4);
    }
    for (const bin of h.bins) {
      let y = bottom;
      const gap = Math.min(5, (x(bin.high) - x(bin.low)) * .15);
      for (const band of Object.keys(names)) {
        const count = bin.bands[band] || 0;
        const barHeight = (percent ? count / h.count * 100 : count) / yMax * plotHeight;
        ctx.fillStyle = colors[band]; ctx.globalAlpha = .86;
        ctx.fillRect(x(bin.low) + gap / 2, y - barHeight, Math.max(1, x(bin.high) - x(bin.low) - gap), barHeight);
        y -= barHeight;
      }
    }
    ctx.globalAlpha = 1; ctx.fillStyle = '#83a198'; ctx.textAlign = 'center';
    for (let i = 0; i <= 5; i++) {
      const v = min + (max - min) * i / 5;
      ctx.fillText(short(v), x(v), bottom + 20);
    }
    ctx.textAlign = 'right'; ctx.fillText(h.unit, right, height - 3);
    canvas.setAttribute('aria-label', `${METRIC_LABEL(h.metric)}分布，共 ${h.count} 份样本。具体数值可展开下方直方图数值表。`);
    geometry = { left, right, top, bottom, min, max, width, bins: h.bins };
    el('datasetTooltip').hidden = true;
  }
  const METRIC_LABEL = key => snapshot?.metrics.find(m => m.key === key)?.label || key;

  el('datasetChart').addEventListener('mousemove', event => {
    if (!geometry) return;
    const rect = event.currentTarget.getBoundingClientRect();
    const px = event.clientX - rect.left, py = event.clientY - rect.top;
    const g = geometry, tooltip = el('datasetTooltip');
    if (px < g.left || px > g.right || py < g.top || py > g.bottom) { tooltip.hidden = true; return; }
    const v = g.min + (px - g.left) / (g.right - g.left) * (g.max - g.min);
    const i = g.bins.findIndex((b, n) => v >= b.low && (v < b.high || n === g.bins.length - 1 && v <= b.high));
    if (i < 0) return;
    const b = g.bins[i];
    tooltip.textContent = `[${short(b.low)}, ${short(b.high)}${i === g.bins.length - 1 ? ']' : ')'} ${snapshot.histogram.unit}\n${fmt(b.count)} 份 · ${(b.count / snapshot.histogram.count * 100).toFixed(2)}%\n${Object.keys(names).map(k => `${names[k]} ${fmt(b.bands[k])}`).join(' · ')}`;
    tooltip.hidden = false;
    tooltip.style.left = `${Math.max(0, Math.min(px + 12, g.width - tooltip.offsetWidth))}px`;
    tooltip.style.top = `${Math.max(0, py - tooltip.offsetHeight - 10)}px`;
  });
  el('datasetChart').addEventListener('mouseleave', () => { el('datasetTooltip').hidden = true; });
  new ResizeObserver(draw).observe(el('datasetChart').parentElement);
  el('datasetScale').addEventListener('change', draw);
  for (const id of ['datasetNode', 'datasetWindow', 'datasetMetric', 'datasetPopulation']) el(id).addEventListener('change', refresh);

  async function refresh() {
    clearTimeout(pollTimer);
    if (el('datasetPage').hidden) return;
    const version = ++requestVersion;
    const params = new URLSearchParams({ node: el('datasetNode').value, window: el('datasetWindow').value, metric: el('datasetMetric').value, population: el('datasetPopulation').value });
    try {
      const response = await fetch(`/api/dataset?${params}`, { cache: 'no-store' });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
      if (version === requestVersion) render(data);
    } catch (error) {
      if (version === requestVersion) { el('datasetError').hidden = false; el('datasetError').textContent = `数据集统计暂时不可用：${error.message}`; el('datasetLive').textContent = '连接中断 · 保留上次统计'; }
    } finally {
      if (version === requestVersion && !el('datasetPage').hidden) pollTimer = setTimeout(refresh, 1000);
    }
  }
  switchPage();
})();
