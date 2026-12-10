// Run with: node tests/test_single_baseline_frontend.js
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const source = fs.readFileSync(path.join(__dirname, '../tools/gateway_dashboard/app.js'), 'utf8');
new Function(source);
const start = source.indexOf('function samplingView(');
const end = source.indexOf('\nfunction nodeCard', start);
assert(start >= 0 && end > start);
const render = new Function('number', 'return ' + source.slice(start, end))(n => String(n));
const now = Date.now();
const base = { sensor_id: 0, flags: 15, applied_hz: 512, applied_setting: 6,
  learned_samples: 100, risk_percent: 90, poll_ms: 250, requested_millihz: 512000,
  pc_time_iso: new Date(now).toISOString() };
const cases = [
  ['vibration ready', {}, '使用启动唯一正常基准', '0 / 64'],
  ['vibration settling', { flags: 79 }, '暂停评分', '异常分数'],
  ['tilt ready', { sensor_id: 2, flags: 139, applied_setting: 2 }, '使用启动唯一正常基准', '0 / 64'],
  ['tilt settling', { sensor_id: 2, flags: 203, applied_setting: 2 }, '暂停评分', '异常分数'],
  ['config lost', { flags: 7 }, '配置未确认', '异常分数'],
  ['startup', { flags: 77, learned_samples: 0 }, '启动频带探测', '异常分数'],
  ['calibration', { flags: 13, learned_samples: 20 }, '20 / 64', '异常分数'],
  ['fixed', { sensor_id: 3, flags: 1, applied_setting: 254 }, '固定读取', '0 / 64'],
];
for (const [name, patch, expected, forbidden] of cases) {
  const html = render([{ ...base, ...patch }], now);
  assert(html.includes(expected), name);
  assert(!html.includes(forbidden), name);
}
console.log('8 single-baseline renderer tests passed');
