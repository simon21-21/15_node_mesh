import * as T from 'three';
import {DEMOS} from './scenarios.js';
import {floorAt, clearance, snapStart} from './navigation.js';
import {coveragePoints, coverageGoals} from './coverage-demo.js';
import {buildMonitoringCoverage} from './monitoring-field.js';

const stage = document.getElementById('stage');
const canvas = document.getElementById('scene');
const overlay = document.getElementById('overlay');
const ctx = overlay.getContext('2d');

// Fixed showcase parameters (~56s complete full-U cooperative patrol)
const DEPART_T = 9.0;
const HOLD_S = 4.5;

// Real handheld & flight TPSegFormer defect images (top debug bar already cleanly cropped)
// Fixed non-overlapping top-row x centers (in 1920x700 coordinate space), ordered left-to-right
// to eliminate any leader-line crossing or card overlap.
const REAL_CARDS = {
  6: {
    url: 'assets/showcase_real/s06_peeling.jpg',
    tag: 'S06 · 剥落 Peeling',
    sub: '实测分割 · CONF 93%',
    slotX: 620,
    slotY: 16
  },
  103: {
    url: 'assets/showcase_real/p03_flight_crack.jpg',
    tag: 'P03 · 裂缝 Crack',
    sub: '实飞分割 · CONF 94%',
    slotX: 910,
    slotY: 16
  },
  10: {
    url: 'assets/showcase_real/s10_peeling_survey.jpg',
    tag: 'S10 · 剥落 Peeling',
    sub: '实测分割 · CONF 91%',
    slotX: 1200,
    slotY: 16
  },
  9: {
    url: 'assets/showcase_real/s09_crack.jpg',
    tag: 'S09 · 裂缝 Crack',
    sub: '实测分割 · CONF 95%',
    slotX: 1490,
    slotY: 16
  },
  104: {
    url: 'assets/showcase_real/p04_crack_peeling.jpg',
    tag: 'P04 · 裂缝 + 剥落',
    sub: '实测分割 · CONF 92%',
    slotX: 1780,
    slotY: 16
  }
};

// Risk rise schedule (smooth growth 3.0s .. 9.0s)
const TARGET_SCHEDULE = [
  {id: 6,   peak: 0.88, onset: 3.0, rise: 4.5, exponent: 1.4},
  {id: 103, peak: 0.84, onset: 3.4, rise: 4.4, exponent: 1.0},
  {id: 104, peak: 0.90, onset: 4.0, rise: 4.2, exponent: 1.2},
  {id: 9,   peak: 0.94, onset: 4.2, rise: 4.0, exponent: 0.85},
  {id: 10,  peak: 0.87, onset: 4.6, rise: 3.8, exponent: 1.5}
];

const scene = new T.Scene();
const renderer = new T.WebGLRenderer({
  canvas,
  antialias: true,
  alpha: true,
  preserveDrawingBuffer: true,
  powerPreference: 'high-performance'
});
renderer.setClearColor(0x080c0d, 0);
renderer.outputColorSpace = T.SRGBColorSpace;

// Fixed side-oblique panoramic camera matching reference image, with clean headroom for real cards
const qs = new URLSearchParams(location.search);
const camPos = [
  +(qs.get('cx') ?? 6.10),
  +(qs.get('cy') ?? 6.65),
  +(qs.get('cz') ?? 19.2)
];
const camTarget = [
  +(qs.get('tx') ?? 6.15),
  +(qs.get('ty') ?? 2.48),
  +(qs.get('tz') ?? -0.35)
];
const camFov = +(qs.get('fov') ?? 23.2);

const camera = new T.PerspectiveCamera(camFov, 1, 0.05, 140);
camera.position.set(...camPos);
camera.lookAt(...camTarget);

scene.add(new T.AmbientLight(0xffffff, 1.65));
const keyLight = new T.DirectionalLight(0xffffff, 3.0);
keyLight.position.set(-8, 20, 12);
scene.add(keyLight);
const fillLight = new T.DirectionalLight(0x9fb8a9, 0.85);
fillLight.position.set(15, 5, -12);
scene.add(fillLight);

const fieldGroup = new T.Group();
const nodeGroup = new T.Group();
const routeGroup = new T.Group();
const robotGroup = new T.Group();
scene.add(fieldGroup, nodeGroup, routeGroup, robotGroup);

const dummy = new T.Object3D();
const temp = new T.Vector3();
const v3 = (n, h = 0) => new T.Vector3(n.x, n.z + h, -n.y);

let meta, nav, nodes = [], inspectionTargets = [], fields = [], robots = {};
let routeVisible = false;
const cardImages = {};
const activeCards = new Map();

function cell(x, y) {
  const a = Math.floor((x - nav.origin[0]) / nav.resolution);
  const b = Math.floor((y - nav.origin[1]) / nav.resolution);
  return a >= 0 && b >= 0 && a < nav.width && b < nav.height ? b * nav.width + a : -1;
}
function floor(x, y, z = 0) { return cell(x, y) >= 0 ? floorAt(nav, x, y) : z; }

function resize() {
  const w = stage.clientWidth || 1920;
  const h = stage.clientHeight || 700;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  renderer.setPixelRatio(dpr);
  renderer.setSize(w, h, false);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
  overlay.width = Math.round(w * dpr);
  overlay.height = Math.round(h * dpr);
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
}

function buildCloud(data) {
  const low = [], lowColors = [];
  for (let i = 0; i < data.length; i += 3) {
    const x = data[i], y = data[i + 1], z = data[i + 2];
    const h = z - floor(x, y);
    const c = h < 0.3 ? 0.20 : h > 3.4 ? 0.32 : 0.68;
    if (h < 3.35) {
      low.push(x, z, -y);
      lowColors.push(c * 0.94, c, c * 0.97);
    }
  }
  const g = new T.BufferGeometry();
  g.setAttribute('position', new T.Float32BufferAttribute(low, 3));
  g.setAttribute('color', new T.Float32BufferAttribute(lowColors, 3));
  const cloud = new T.Points(g, new T.PointsMaterial({
    size: 0.034, vertexColors: true, transparent: true, opacity: 0.92, depthWrite: false
  }));
  scene.add(cloud);

  const pts = [];
  for (let x = -6; x < 18; x += 0.55) {
    for (let y = -6; y < 7; y += 0.55) pts.push(x, -0.34, -y);
  }
  const gg = new T.BufferGeometry();
  gg.setAttribute('position', new T.Float32BufferAttribute(pts, 3));
  scene.add(new T.Points(gg, new T.PointsMaterial({
    color: 0x294534, size: 0.017, transparent: true, opacity: 0.45
  })));
}

function renderNodes() { return [...nodes, ...inspectionTargets]; }

function riskAtTime(node, t) {
  const baseline = Math.min(0.18, (node.initialRisk ?? node.risk ?? 0.06) * 0.8 + 0.008 * ((node.id + 37) % 3));
  const target = TARGET_SCHEDULE.find(x => x.id === node.id);
  if (!target) return baseline;
  const u = Math.max(0, Math.min(1, (t - target.onset) / target.rise));
  const ease = u * u * (3 - 2 * u);
  return baseline + (target.peak - baseline) * Math.pow(ease, target.exponent);
}

function buildFields() {
  const render = renderNodes();
  const step = 0.205;
  const nodeCells = buildMonitoringCoverage(nav, render);
  for (const n of render) {
    const cells = nodeCells.get(n.id);
    const geo = new T.CylinderGeometry(step, step, 1, 6);
    geo.rotateY(Math.PI / 6);
    const mesh = new T.InstancedMesh(
      geo,
      new T.MeshStandardMaterial({color: 0xe7ece9, roughness: 0.80, transparent: true, opacity: 0.96}),
      cells.length
    );
    mesh.instanceMatrix.setUsage(T.DynamicDrawUsage);
    mesh.frustumCulled = false;
    fieldGroup.add(mesh);

    const marker = new T.Group();
    marker.position.copy(v3(n));
    const ring = new T.Mesh(
      new T.RingGeometry(0.18, 0.21, 40),
      new T.MeshBasicMaterial({color: 0x9ab9a6, side: T.DoubleSide})
    );
    ring.rotation.x = -Math.PI / 2;
    ring.position.y = 0.04;
    marker.add(ring);

    const pin = new T.Mesh(
      new T.OctahedronGeometry(0.12),
      new T.MeshStandardMaterial({color: 0xdcebe2, roughness: 0.35})
    );
    pin.position.y = 0.5;
    marker.add(pin);

    const stem = new T.Line(
      new T.BufferGeometry().setFromPoints([new T.Vector3(0, 0.05, 0), new T.Vector3(0, 0.5, 0)]),
      new T.LineBasicMaterial({color: 0x829d8b})
    );
    marker.add(stem);
    nodeGroup.add(marker);

    fields.push({node: n, cells, mesh, marker, ring, pin, stem, value: n.risk});
  }
}

function updateFields(t) {
  const baseColor = new T.Color('#e7ece9');
  for (const f of fields) {
    const n = f.node;
    n.risk = riskAtTime(n, t);
    f.value = n.risk;
    f.cells.forEach((c, i) => {
      const h = 0.035 + f.value * (0.35 + 2.4 * c.w);
      f.mesh.setColorAt(i, baseColor.clone().multiplyScalar(0.65 + 0.35 * c.w));
      dummy.position.set(c.x, c.z + h / 2, -c.y);
      dummy.scale.set(1, h, 1);
      dummy.updateMatrix();
      f.mesh.setMatrixAt(i, dummy.matrix);
    });
    f.mesh.instanceMatrix.needsUpdate = true;
    if (f.mesh.instanceColor) f.mesh.instanceColor.needsUpdate = true;
    f.pin.position.y = 0.6 + f.value * 2.5;
    const risky = n.risk >= 0.45;
    f.pin.material.color.setHex(risky ? 0xff6558 : 0xe3ece6);
    f.ring.material.color.setHex(risky ? 0xf97567 : 0x719380);
  }
}

function buildRobots(starts) {
  for (const name of ['uav', 'ugv']) {
    const object = new T.Group();
    const color = name === 'uav' ? 0xf95f53 : 0xe1eee5;
    object.add(new T.Mesh(
      new T.BoxGeometry(name === 'uav' ? 0.22 : 0.38, 0.13, 0.28),
      new T.MeshStandardMaterial({color, emissive: color, emissiveIntensity: 0.18})
    ));
    for (const x of [-1, 1]) {
      for (const z of [-1, 1]) {
        if (name === 'uav') {
          const rotor = new T.Mesh(new T.TorusGeometry(0.14, 0.016, 6, 24), new T.MeshBasicMaterial({color}));
          rotor.rotation.x = Math.PI / 2;
          rotor.position.set(x * 0.25, 0.05, z * 0.22);
          object.add(rotor);
          object.add(new T.Line(
            new T.BufferGeometry().setFromPoints([new T.Vector3(), rotor.position]),
            new T.LineBasicMaterial({color})
          ));
        } else {
          const wheel = new T.Mesh(
            new T.CylinderGeometry(0.09, 0.09, 0.065, 12),
            new T.MeshStandardMaterial({color: 0x546b5b})
          );
          wheel.rotation.z = Math.PI / 2;
          wheel.position.set(x * 0.21, -0.055, z * 0.12);
          object.add(wheel);
        }
      }
    }
    object.position.copy(v3(starts[name], clearance(nav, name)));
    robotGroup.add(object);
    robots[name] = {object, name, path: [], cumulative: [], distance: 0, visits: [], traveled: 0};
  }
}

function showRoutes(result) {
  for (const r of result.robots) {
    const robot = robots[r.name];
    robot.path = r.path;
    robot.visits = (r.visits || []).map(v => ({
      ...v,
      holdSeconds: v.inspection === false ? 0 : HOLD_S
    }));
    robot.cumulative = [0];
    for (let i = 1; i < r.path.length; i++) {
      robot.cumulative.push(robot.cumulative.at(-1) + v3(r.path[i]).distanceTo(v3(r.path[i - 1])));
    }
    robot.distance = robot.cumulative.at(-1) || 0;
    if (r.path.length > 1) {
      const pts = r.path.map(n => v3(n, 0.025));
      const g = new T.BufferGeometry().setFromPoints(pts);
      const m = r.name === 'uav'
        ? new T.LineBasicMaterial({color: 0xff4941})
        : new T.LineDashedMaterial({color: 0xf0f8f2, dashSize: 0.24, gapSize: 0.14});
      const line = new T.Line(g, m);
      line.computeLineDistances();
      routeGroup.add(line);
      if (r.name === 'uav') {
        for (let i = 1; i < pts.length; i++) {
          const a = pts[i - 1], b = pts[i], d = a.distanceTo(b);
          if (d < 0.001) continue;
          const bar = new T.Mesh(
            new T.CylinderGeometry(0.022, 0.022, d, 6),
            new T.MeshBasicMaterial({color: 0xff5548})
          );
          bar.position.copy(a).add(b).multiplyScalar(0.5);
          bar.quaternion.setFromUnitVectors(new T.Vector3(0, 1, 0), b.clone().sub(a).normalize());
          routeGroup.add(bar);
        }
      }
      for (const p of [pts[0], pts.at(-1)]) {
        const pt = new T.Mesh(
          new T.SphereGeometry(0.06, 10, 8),
          new T.MeshBasicMaterial({color: r.name === 'uav' ? 0xff6657 : 0xf0fff4})
        );
        pt.position.copy(p);
        routeGroup.add(pt);
      }
    }
  }
  routeGroup.visible = false;
}

function scheduleRobotCustom(robot, start) {
  const speed = robot.name === 'uav' ? 1.0 : 0.72;
  let dwell = 0;
  return (robot.visits || []).map(v => {
    const arrival = start + v.distance / speed + dwell;
    const hold = v.inspection === false ? 0 : (v.holdSeconds ?? HOLD_S);
    dwell += hold;
    return {...v, arrival_s: arrival, complete_s: arrival + hold, hold_s: hold};
  });
}

function traveledAtCustom(robot, elapsed) {
  const speed = robot.name === 'uav' ? 1.0 : 0.72;
  let dwell = 0;
  for (const v of robot.visits || []) {
    const hold = v.inspection === false ? 0 : (v.holdSeconds ?? HOLD_S);
    const arrival = v.distance / speed + dwell;
    if (elapsed < arrival) return Math.min(robot.distance, Math.max(0, (elapsed - dwell) * speed));
    if (elapsed < arrival + hold) return v.distance;
    dwell += hold;
  }
  return Math.min(robot.distance, Math.max(0, (elapsed - dwell) * speed));
}

function updateRobotsAndCards(t) {
  routeVisible = t >= DEPART_T;
  routeGroup.visible = routeVisible;
  const elapsed = Math.max(0, t - DEPART_T);

  for (const [name, r] of Object.entries(robots)) {
    if (r.path.length < 2) continue;
    const d = routeVisible ? traveledAtCustom(r, elapsed) : 0;
    r.traveled = d;
    let j = 1;
    while (j < r.cumulative.length - 1 && r.cumulative[j] < d) j++;
    const segLen = r.cumulative[j] - r.cumulative[j - 1] || 1;
    const frac = T.MathUtils.clamp((d - r.cumulative[j - 1]) / segLen, 0, 1);
    const a = v3(r.path[j - 1]), b = v3(r.path[j]);
    r.object.position.lerpVectors(a, b, frac);
    r.object.position.y = floor(r.object.position.x, -r.object.position.z) + clearance(nav, name);
    r.object.rotation.y = Math.atan2(b.x - a.x, b.z - a.z);

    for (const visit of scheduleRobotCustom(r, DEPART_T)) {
      if (visit.inspection === false) continue;
      const triggerT = visit.arrival_s + Math.min(2.2, visit.hold_s * 0.5);
      if (t >= triggerT && REAL_CARDS[visit.id]) {
        if (!activeCards.has(visit.id)) {
          activeCards.set(visit.id, {id: visit.id, appearTime: triggerT});
        }
      } else {
        activeCards.delete(visit.id);
      }
    }
  }
}

function project(p) {
  temp.copy(p).project(camera);
  const w = stage.clientWidth || 1920;
  const h = stage.clientHeight || 700;
  return {
    x: (temp.x * 0.5 + 0.5) * w,
    y: (-0.5 * temp.y + 0.5) * h,
    visible: Math.abs(temp.z) < 1
  };
}

function roundRect(c, x, y, w, h, r) {
  c.beginPath();
  c.moveTo(x + r, y);
  c.lineTo(x + w - r, y);
  c.quadraticCurveTo(x + w, y, x + w, y + r);
  c.lineTo(x + w, y + h - r);
  c.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
  c.lineTo(x + r, y + h);
  c.quadraticCurveTo(x, y + h, x, y + h - r);
  c.lineTo(x, y + r);
  c.quadraticCurveTo(x, y, x + r, y);
  c.closePath();
}

function drawOverlay(t) {
  const w = stage.clientWidth || 1920;
  const h = stage.clientHeight || 700;
  const sx = w / 1920;
  const sy = h / 700;
  ctx.clearRect(0, 0, w, h);

  // 1. Node labels with subtle dark halo for crisp readability
  ctx.textAlign = 'center';
  ctx.textBaseline = 'bottom';
  for (const f of fields) {
    const p = project(v3(f.node, 0.96 + f.value * 2.45));
    if (!p.visible) continue;
    const risky = f.node.risk >= 0.45;
    ctx.save();
    ctx.font = risky ? '700 12px Consolas, "Courier New", monospace' : '500 11px Consolas, "Courier New", monospace';
    ctx.shadowColor = 'rgba(5, 9, 10, 0.92)';
    ctx.shadowBlur = 4;
    ctx.fillStyle = risky ? '#ff9689' : 'rgba(220,238,224,0.88)';
    ctx.fillText(f.node.name, p.x, p.y - 2);
    ctx.shadowColor = 'transparent';
    if (risky) {
      ctx.fillStyle = '#ff6558';
      ctx.fillRect(p.x - 10, p.y - 17, 20, 1.6);
    }
    ctx.restore();
  }

  // 2. Robot labels with dark translucent pill (always readable over white risk columns)
  for (const [name, r] of Object.entries(robots)) {
    const p = project(r.object.position.clone().add(new T.Vector3(0, name === 'ugv' ? 0.62 : 0.34, 0)));
    if (!p.visible) continue;
    const text = name.toUpperCase() + '–01';
    ctx.save();
    ctx.font = '700 11px Consolas, "Courier New", monospace';
    const tw = ctx.measureText(text).width;
    const pw = tw + 12, ph = 18;
    roundRect(ctx, p.x - pw / 2, p.y - ph - 1, pw, ph, 4);
    ctx.fillStyle = 'rgba(8, 14, 14, 0.78)';
    ctx.fill();
    ctx.lineWidth = 1;
    ctx.strokeStyle = name === 'uav' ? 'rgba(255, 107, 94, 0.75)' : 'rgba(180, 224, 198, 0.65)';
    ctx.stroke();
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillStyle = name === 'uav' ? '#ff9d91' : '#e0f5e7';
    ctx.fillText(text, p.x, p.y - ph / 2 - 1);
    ctx.restore();
  }

  // 3. Floating real defect keyframe cards (clean top row, zero overlap, zero crossed stems)
  const cardW = Math.round(234 * sx);
  const imgH = Math.round(124 * sy);
  const footerH = Math.round(38 * sy);
  const cardH = imgH + footerH + 8;

  for (const [nodeId, info] of activeCards.entries()) {
    const spec = REAL_CARDS[nodeId];
    const img = cardImages[nodeId];
    const field = fields.find(f => f.node.id === nodeId);
    if (!spec || !img || !field) continue;

    const age = Math.max(0, t - info.appearTime);
    const pop = Math.min(1, age / 0.45);
    const ease = 1 - Math.pow(1 - pop, 3);

    const anchor = project(v3(field.node, 0.96 + field.value * 2.45));
    if (!anchor.visible) continue;

    const cx = spec.slotX * sx;
    const x = Math.max(12, Math.min(w - cardW - 12, cx - cardW / 2));
    const y = spec.slotY * sy - (1 - ease) * 14;
    const stemX = x + cardW / 2;
    const stemY = y + cardH;
    const pinTopY = anchor.y - 21;

    ctx.save();
    ctx.globalAlpha = ease;

    // Clean sleek 2-segment leader stem (vertical drop -> diagonal to red pin top)
    ctx.strokeStyle = 'rgba(72, 235, 178, 0.68)';
    ctx.lineWidth = 1.4;
    ctx.beginPath();
    ctx.moveTo(stemX, stemY);
    ctx.lineTo(stemX, stemY + 12);
    ctx.lineTo(anchor.x, pinTopY);
    ctx.stroke();

    // Glowing anchor dot right above the node label bar
    ctx.fillStyle = '#52f7be';
    ctx.beginPath();
    ctx.arc(anchor.x, pinTopY, 3.0, 0, Math.PI * 2);
    ctx.fill();

    // Card shadow + dark glass frame + emerald border
    ctx.shadowColor = 'rgba(0, 0, 0, 0.72)';
    ctx.shadowBlur = 18;
    ctx.shadowOffsetY = 6;
    roundRect(ctx, x, y, cardW, cardH, 6);
    ctx.fillStyle = '#091914';
    ctx.fill();
    ctx.shadowColor = 'transparent';
    ctx.lineWidth = 1.6;
    ctx.strokeStyle = '#3ef2b0';
    ctx.stroke();

    // Clipped real defect segmentation image (cover fit)
    const ix = x + 4, iy = y + 4, iw = cardW - 8, ih = imgH;
    ctx.save();
    roundRect(ctx, ix, iy, iw, ih, 3);
    ctx.clip();
    const imgRatio = img.naturalWidth / img.naturalHeight;
    const boxRatio = iw / ih;
    let sw = img.naturalWidth, sh = img.naturalHeight, ox = 0, oy = 0;
    if (imgRatio > boxRatio) {
      sw = img.naturalHeight * boxRatio;
      ox = (img.naturalWidth - sw) / 2;
    } else {
      sh = img.naturalWidth / boxRatio;
      oy = (img.naturalHeight - sh) / 2;
    }
    ctx.drawImage(img, ox, oy, sw, sh, ix, iy, iw, ih);
    ctx.restore();

    // Small LIVE SEG pill in top-left of image
    ctx.fillStyle = 'rgba(8, 22, 18, 0.84)';
    roundRect(ctx, ix + 5, iy + 5, 58, 16, 3);
    ctx.fill();
    ctx.fillStyle = '#4ef7bc';
    ctx.font = '700 9.5px Consolas, monospace';
    ctx.textAlign = 'left';
    ctx.textBaseline = 'middle';
    ctx.fillText('LIVE SEG', ix + 10, iy + 13);

    // Card footer text
    ctx.textAlign = 'left';
    ctx.textBaseline = 'top';
    ctx.fillStyle = '#bdffe3';
    ctx.font = '600 12px "Segoe UI", "Microsoft YaHei", sans-serif';
    ctx.fillText(spec.tag, ix + 4, iy + ih + 5);
    ctx.fillStyle = '#85c7ae';
    ctx.font = '500 10px Consolas, "Microsoft YaHei", monospace';
    ctx.fillText(spec.sub, ix + 4, iy + ih + 22);

    ctx.restore();
  }
}

function renderAt(t) {
  updateFields(t);
  updateRobotsAndCards(t);
  renderer.render(scene, camera);
  drawOverlay(t);
}

async function loadImage(url) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error('Failed to load ' + url));
    img.src = url;
  });
}

async function init() {
  [meta, nav] = await Promise.all([
    fetch('assets/map-meta.json').then(r => r.json()),
    fetch('assets/navigation.json').then(r => r.json())
  ]);
  const cloudBuf = await fetch('assets/cave-points.bin').then(r => r.arrayBuffer());

  for (const [id, spec] of Object.entries(REAL_CARDS)) {
    cardImages[+id] = await loadImage(spec.url);
  }

  nodes = meta.nodes.map(n => ({...n, initialRisk: n.risk}));
  inspectionTargets = coveragePoints(nav);
  const demo = DEMOS[0];
  const starts = Object.fromEntries(
    Object.entries(demo.starts).map(([name, p]) => [name, snapStart(nav, p, name)])
  );

  buildCloud(new Float32Array(cloudBuf));
  buildFields();
  buildRobots(starts);
  resize();
  window.addEventListener('resize', () => { resize(); renderAt(currentT); });

  const worker = new Worker(new URL('./planner-worker.js', import.meta.url), {type: 'module'});
  const planned = await new Promise((resolve, reject) => {
    worker.onmessage = e => e.data.error ? reject(new Error(e.data.error)) : resolve(e.data);
    worker.onerror = e => reject(new Error(e.message));
    const riskLookup = id => TARGET_SCHEDULE.find(x => x.id === id)?.peak ?? 0.08;
    worker.postMessage({
      id: 1,
      algorithm: 'theta',
      navigation: nav,
      nodes: coverageGoals(nodes, inspectionTargets, riskLookup),
      coverage: true,
      starts,
      seed: demo.seed
    });
  });
  worker.terminate();
  showRoutes(planned);

  const finishes = Object.values(robots).map(r => {
    const speed = r.name === 'uav' ? 1.0 : 0.72;
    const totalHold = (r.visits || []).reduce((acc, v) => acc + (v.inspection === false ? 0 : HOLD_S), 0);
    return DEPART_T + r.distance / speed + totalHold;
  });
  const naturalEnd = Math.max(...finishes);
  const duration = Math.ceil(naturalEnd + 4.5);

  let currentT = +(qs.get('t') ?? 0);
  renderAt(currentT);

  const compCanvas = document.createElement('canvas');
  const compCtx = compCanvas.getContext('2d');

  window.Showcase = {
    ready: true,
    duration,
    naturalEnd,
    finishes,
    step: t => {
      currentT = t;
      renderAt(t);
      return {t, cards: activeCards.size};
    },
    grabJpeg: (t, quality = 0.93) => {
      currentT = t;
      renderAt(t);
      const w = stage.clientWidth || 1920;
      const h = stage.clientHeight || 720;
      if (compCanvas.width !== w || compCanvas.height !== h) {
        compCanvas.width = w;
        compCanvas.height = h;
      }
      const grad = compCtx.createRadialGradient(w * 0.5, h * 0.56, 0, w * 0.5, h * 0.56, Math.max(w, h) * 0.6);
      grad.addColorStop(0, '#0d1615');
      grad.addColorStop(0.72, '#080c0d');
      grad.addColorStop(1, '#050809');
      compCtx.fillStyle = grad;
      compCtx.fillRect(0, 0, w, h);
      compCtx.drawImage(canvas, 0, 0, w, h);
      compCtx.drawImage(overlay, 0, 0, w, h);
      return compCanvas.toDataURL('image/jpeg', quality).slice(23);
    },
    getMetrics: () => ({
      width: stage.clientWidth,
      height: stage.clientHeight,
      duration,
      naturalEnd
    })
  };
}

init().catch(err => {
  console.error(err);
  window.Showcase = {ready: false, error: String(err)};
});
