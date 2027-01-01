import * as THREE from 'three';
import { OrbitControls } from './vendor/OrbitControls.js';
import { GLTFLoader } from './vendor/GLTFLoader.js';
import { initLive } from './live.js';

const $ = id => document.getElementById(id);
const canvas = $('view');
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.shadowMap.enabled = true;
const scene = new THREE.Scene();
scene.background = new THREE.Color(0x14161b);
const camera = new THREE.PerspectiveCamera(35, 1, 5, 20000);
camera.position.set(720, 500, 780);
const controls = new OrbitControls(camera, canvas);
controls.target.set(0, 170, 0);
controls.enableDamping = true;

const hemi = new THREE.HemisphereLight(0xffffff, 0x303238, 1.5);
scene.add(hemi);
const sun = new THREE.DirectionalLight(0xffffff, 1.6);
sun.position.set(300, 700, 400);
sun.castShadow = true;
sun.shadow.mapSize.set(2048, 2048);
Object.assign(sun.shadow.camera, { left: -600, right: 600, top: 600, bottom: -600, near: 100, far: 1600 });
sun.shadow.bias = -0.0005;
scene.add(sun);
const floor = new THREE.Mesh(new THREE.CircleGeometry(1100, 64), new THREE.MeshStandardMaterial({ color: 0x2a2d35, roughness: 0.95 }));
floor.rotation.x = -Math.PI / 2;
floor.position.y = -1;
floor.receiveShadow = true;
scene.add(floor);
const grid = new THREE.GridHelper(2000, 40, 0x3b3f49, 0x31353e);
scene.add(grid);

// play mode: ball, beam and the light the ring casts
const ball = new THREE.Mesh(new THREE.SphereGeometry(22, 24, 16), new THREE.MeshStandardMaterial({ color: 0xff7a1a, emissive: 0x7a2e00 }));
const beamLine = new THREE.Line(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color: 0xffd27a, transparent: true, opacity: 0.5 }));
const spot = new THREE.SpotLight(0xffd27a, 2.2, 0, 0.45, 0.6, 0);
scene.add(ball, beamLine, spot, spot.target);
ball.visible = beamLine.visible = spot.visible = false;
const headCam = new THREE.PerspectiveCamera(60, 4 / 3, 30, 4000);

// ---------------------------------------------------------------- parts
const data = await (await fetch('/build/parts.json')).json();
const gltf = await new GLTFLoader().loadAsync('/build/lamp_parts.glb');
const parts = new Map();
for (const p of data.parts) {
  const group = new THREE.Group();
  group.matrixAutoUpdate = false;
  scene.add(group);
  parts.set(p.id, { ...p, group, offset: new THREE.Vector3(), goal: new THREE.Vector3(), loose: null, materials: [], meshes: [] });
}
for (const mesh of [...gltf.scene.children]) {
  mesh.traverse(m => {
    if (!m.isMesh) return;
    const part = parts.get(mesh.name.split('__')[0]);
    m.material = m.material.clone();
    m.material.side = THREE.DoubleSide;
    m.material.flatShading = true;
    m.castShadow = m.receiveShadow = true;
    m.userData.part = part;
    part.materials.push(m.material);
    part.meshes.push(m);
    part.group.add(m);
  });
}
const linkMatrix = {};

// ---------------------------------------------------------------- state
let tab = 'explore', explode = 0, explodeTarget = null, selected = null, solo = null, step = 0, auto = 0, autoAt = 0;
let sim = null, lastGoalSent = 0, shownSpread = 0;
const LIFT = 230;
const home = new THREE.Vector3();

const post = body => fetch('/cmd', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
const live = initLive({ scene, renderer, camera, canvas, parts, post });
const simulated = () => tab === 'play' || tab === 'live' || tab === 'studio';
const vec = a => new THREE.Vector3(...a);

// ---------------------------------------------------------------- list and info
function renderList() {
  const q = $('search').value.toLowerCase();
  $('list').replaceChildren(...data.parts.filter(p => p.name.toLowerCase().includes(q)).map(p => {
    const li = document.createElement('li');
    li.textContent = p.name;
    if (p.modelled) { const s = document.createElement('small'); s.textContent = 'placeholder'; li.append(s); }
    if (selected && selected.id === p.id) li.className = 'sel';
    li.onclick = () => select(parts.get(p.id));
    return li;
  }));
}
function select(part) {
  selected = part;
  if (!part) solo = null;
  $('info').hidden = !part;
  if (part) {
    $('pName').textContent = part.name;
    $('pTag').textContent = `${part.category} · ${part.modelled ? 'placeholder modelled here (not in the official CAD)' : 'official CAD geometry'}`;
    $('pDesc').textContent = part.desc;
    $('pSize').textContent = part.size.map(v => Math.round(v)).join(' × ') + ' mm';
    $('pMass').textContent = part.mass + ' g';
    $('pStep').textContent = `${part.step + 1}. ${data.steps[part.step].title}`;
    $('focus').textContent = solo === part ? 'Show everything' : 'Show only this';
  }
  renderList();
}
$('search').oninput = renderList;
$('focus').onclick = () => { solo = solo === selected ? null : selected; select(selected); };
$('pull').onclick = () => {
  if (!selected) return;
  if (selected.loose) selected.loose = null;
  else selected.loose = vec(selected.explode).multiplyScalar(0.7).add(new THREE.Vector3(0, 30, 0));
};

// ---------------------------------------------------------------- explode / scatter
$('explode').oninput = e => { explode = +e.target.value; explodeTarget = null; };
$('explodeGo').onclick = () => { explodeTarget = 1; refit(); };
$('implodeGo').onclick = () => { explodeTarget = 0; refit(); };
const refit = () => { for (const p of parts.values()) p.loose = null; scattered = false; };
let scattered = false;
$('refit').onclick = () => { refit(); explodeTarget = 0; };
$('scatter').onclick = () => {
  explode = 0; explodeTarget = null; $('explode').value = 0; scattered = true;
  const all = [...parts.values()].filter(p => p.id !== 'base_shell');
  all.sort(() => Math.random() - 0.5);
  all.forEach((p, i) => {
    const a = i / all.length * Math.PI * 2, r = i % 2 ? 330 : 440;
    const c = vec(p.center);
    p.loose = new THREE.Vector3(Math.cos(a) * r - c.x, p.size[1] / 2 + 4 - c.y, Math.sin(a) * r - c.z);
  });
  camera.position.set(500, 1000, 900);
  controls.target.set(0, 60, 0);
};

// ---------------------------------------------------------------- assembly steps
function setStep(n) {
  step = Math.max(-1, Math.min(data.steps.length - 1, n));
  $('stepNo').textContent = step < 0 ? 'Nothing assembled' : `Step ${step + 1} of ${data.steps.length}`;
  $('stepTitle').textContent = step < 0 ? '' : data.steps[step].title;
  $('stepText').textContent = step < 0 ? 'Press Next to start.' : data.steps[step].text;
  [...$('steps').children].forEach((li, i) => li.className = i === step ? 'on' : '');
}
data.steps.forEach((s, i) => {
  const li = document.createElement('li');
  li.textContent = s.title;
  li.onclick = () => { auto = 0; setStep(i); };
  $('steps').append(li);
});
$('prev').onclick = () => { auto = 0; setStep(step - 1); };
$('next').onclick = () => { auto = 0; setStep(step + 1); };
$('playBuild').onclick = () => { setStep(-1); auto = 1; autoAt = performance.now() + 500; };
$('playTear').onclick = () => { setStep(data.steps.length - 1); auto = -1; autoAt = performance.now() + 500; };

// ---------------------------------------------------------------- wiring
const WIRES = [
  ['12 V power', 'DC jack → amplifier (12 V, about 1.5 A peak)', 'dc_jack', 'amp', 0xff4444],
  ['12 V power', 'DC jack → buck converter', 'dc_jack', 'buck', 0xff4444],
  ['5 V power', 'Buck → Orange Pi (USB-C, about 2 A)', 'buck', 'sbc', 0xff9933],
  ['5 V power', 'Buck → LED ring (common ground at the buck)', 'buck', 'led_ring', 0xff9933],
  ['5 V power', 'Buck → fan', 'buck', 'fan', 0xff9933],
  ['LED data', 'Header pin 19 (SPI3 MOSI) → ring DIN', 'sbc', 'led_ring', 0x33dd66],
  ['USB', 'Orange Pi → servo adapter (/dev/ttyACM0)', 'sbc', 'servo_board', 0x4aa3ff],
  ['USB', 'Orange Pi → camera', 'sbc', 'camera', 0x4aa3ff],
  ['USB', 'Orange Pi → voice microphone', 'sbc', 'mic_voice', 0x4aa3ff],
  ['USB', 'Orange Pi → USB audio adapter', 'sbc', 'usb_audio', 0x4aa3ff],
  ['USB', 'USB-C panel socket', 'usb_c', 'sbc', 0x4aa3ff],
  ['Ethernet', 'RJ45 extender → Orange Pi', 'rj45', 'sbc', 0x8888ff],
  ['Audio', '3.5 mm line out → amplifier input', 'usb_audio', 'amp', 0xdd66ff],
  ['Speaker', 'Amplifier L+/L− → left speaker', 'amp', 'speaker_l', 0xdd66ff],
  ['Speaker', 'Amplifier R+/R− → right speaker', 'amp', 'speaker_r', 0xdd66ff],
  ['Servo bus', 'Adapter → servo 1', 'servo_board', 'servo1', 0xffee55],
  ['Servo bus', 'Servo 1 → servo 2', 'servo1', 'servo2', 0xffee55],
  ['Servo bus', 'Servo 2 → servo 3', 'servo2', 'servo3', 0xffee55],
  ['Servo bus', 'Servo 3 → servo 4', 'servo3', 'servo4', 0xffee55],
  ['Servo bus', 'Servo 4 → servo 5', 'servo4', 'servo5', 0xffee55],
  ['Button', 'Header pin 35 → user button → GND', 'sbc', 'button_user', 0xcccccc],
  ['Button', 'Header pin 37 → reset button → GND', 'sbc', 'button_reset', 0xcccccc],
  ['Switch', 'Header pin 11 → privacy switch → GND', 'sbc', 'mute_switch', 0xcccccc],
  ['I²C', 'Pins 1, 3, 5, 6 → MPR121 (3.3 V only)', 'sbc', 'touch_ctrl', 0x66ffee],
  ['Touch', 'Header pins 27/29 → head pads (3.3 V, two of four wired)', 'sbc', 'touch1', 0x66ffee],
  ['Touch', 'Header pins 31/33 → head pads (spare positions)', 'sbc', 'touch3', 0x66ffee],
];
let wireSel = -1;
const wireObjs = WIRES.map(([, , , , color]) => {
  const line = new THREE.Line(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color, depthTest: false, transparent: true }));
  line.renderOrder = 10;
  line.visible = false;
  line.frustumCulled = false;
  scene.add(line);
  return line;
});
WIRES.forEach(([kind, text], i) => {
  const li = document.createElement('li');
  const b = document.createElement('b'), s = document.createElement('span');
  b.textContent = kind; s.textContent = text;
  li.append(b, s);
  li.onclick = () => {
    wireSel = wireSel === i ? -1 : i;
    [...$('wires').children].forEach((c, k) => c.className = k === wireSel ? 'sel' : '');
  };
  $('wires').append(li);
});

// ---------------------------------------------------------------- tabs
function setTab(name) {
  tab = name;
  auto = 0; solo = null; wireSel = -1;
  document.querySelectorAll('nav button').forEach(b => b.classList.toggle('on', b.dataset.tab === name));
  document.querySelectorAll('[data-panel]').forEach(s => s.hidden = s.dataset.panel !== name);
  [...$('wires').children].forEach(c => c.className = '');
  refit();
  explodeTarget = name === 'wiring' ? 0.75 : 0;
  if (name === 'assemble') setStep(-1);
  const play = name === 'play', on = simulated();
  ball.visible = play;
  beamLine.visible = play;
  spot.visible = on;
  grid.visible = name !== 'live' && name !== 'studio';
  hemi.intensity = play ? 0.8 : on ? 1.2 : 1.5;
  sun.intensity = on ? 0.8 : 1.6;
  $('camLabel').hidden = !on;
  live.tab(name);
  if (play) post({ mode: 'ai' });
  if (name === 'live' || name === 'studio') post({ mode: 'life' });
  if (play) { camera.position.set(850, 620, 900); controls.target.set(80, 150, 0); }
  else if (on) { camera.position.set(620, 800, 1650); controls.target.set(300, 170, 0); }
  else { camera.position.set(720, 500, 780); controls.target.set(0, name === 'assemble' ? 190 : 170, 0); }
  shownSpread = 0;
  select(null);
}
document.querySelectorAll('nav button').forEach(b => b.onclick = () => setTab(b.dataset.tab));

// ---------------------------------------------------------------- play controls
$('look').onclick = () => post({ task: 'look' });
$('reach').onclick = () => post({ task: 'reach' });
$('ai').onclick = () => post({ mode: 'ai' });
$('manual').onclick = () => post({ mode: 'manual' });
$('rand').onclick = () => post({ random: true });
$('orbit').onclick = () => post({ orbit: !(sim && sim.orbit) });
$('push').onclick = () => post({ push: true });
$('home').onclick = () => post({ home: true, mode: 'manual' });
const JOINT_NAMES = ['1 Base yaw', '2 Shoulder', '3 Elbow', '4 Wrist pitch', '5 Head roll'];
const sliders = JOINT_NAMES.map(name => {
  const label = document.createElement('label'), input = document.createElement('input'), out = document.createElement('output');
  label.append(name, input, out);
  input.type = 'range';
  input.step = 1;
  input.oninput = () => {
    lastGoalSent = performance.now();
    post({ goal: sliders.map(s => +s.input.value) });
  };
  $('joints').append(label);
  return { input, out };
});

async function poll() {
  if (simulated()) {
    try {
      sim = await (await fetch('/state')).json();
      for (const [name, m] of Object.entries(sim.links)) linkMatrix[name] = new THREE.Matrix4().fromArray(m);
      live.update(sim);
      // the page was opened, or the server restarted, while on a companion tab
      if (tab !== 'play' && !sim.life) post({ mode: 'life' });
      for (const [id, on] of [['look', sim.task === 'look'], ['reach', sim.task === 'reach'], ['ai', sim.mode === 'ai'], ['manual', sim.mode === 'manual'], ['orbit', sim.orbit]])
        $(id).classList.toggle('on', on);
      const trained = sim.policies.includes(sim.task);
      $('ai').textContent = trained ? 'AI policy' : 'AI (not trained)';
      $('metricName').textContent = sim.task === 'look' ? 'Aim error' : 'Distance to ball';
      $('metric').textContent = sim.task === 'look' ? sim.aim_deg.toFixed(1) + '°' : sim.dist_mm.toFixed(0) + ' mm';
      const dragging = performance.now() - lastGoalSent < 600;
      sliders.forEach((s, i) => {
        s.input.min = -sim.limits[i];
        s.input.max = sim.limits[i];
        if (!dragging) s.input.value = sim.joints[i];
        s.out.textContent = sim.joints[i].toFixed(0) + '°';
      });
    } catch { $('metric').textContent = 'server stopped'; }
  }
  setTimeout(poll, 40);
}

// ---------------------------------------------------------------- pointer: pick, pull off, move the ball
const ray = new THREE.Raycaster(), mouse = new THREE.Vector2(), plane = new THREE.Plane(), hit = new THREE.Vector3();
let drag = null, down = null;
const aim = e => { mouse.set(e.clientX / innerWidth * 2 - 1, -(e.clientY / innerHeight) * 2 + 1); ray.setFromCamera(mouse, camera); };
const pick = () => {
  const meshes = [...parts.values()].filter(p => p.group.visible).flatMap(p => p.meshes);
  const hits = ray.intersectObjects(meshes, false);
  if (!hits.length) return null;
  // in see-through mode prefer what is inside the shells
  if ($('xray').checked) return (hits.find(h => h.object.userData.part.category !== 'printed') || hits[0]).object.userData.part;
  return hits[0].object.userData.part;
};
let lastBallSent = 0;
// capture phase, so grabbing a part or the ball wins over the orbit control
canvas.addEventListener('pointerdown', e => {
  down = [e.clientX, e.clientY];
  aim(e);
  if (tab === 'play') {
    if (ray.intersectObject(ball).length) drag = { ball: true, y: e.clientY, start: ball.position.clone() };
  } else if (tab === 'explore') {
    const part = pick();
    if (part) {
      const at = vec(part.center).add(part.offset);
      plane.setFromNormalAndCoplanarPoint(camera.getWorldDirection(new THREE.Vector3()), at);
      ray.ray.intersectPlane(plane, hit);
      drag = { part, grab: hit.clone(), from: part.offset.clone(), moved: false };
    }
  }
  if (drag) controls.enabled = false;
}, { capture: true });
addEventListener('pointermove', e => {
  if (!drag) return;
  aim(e);
  if (drag.ball) {
    let p;
    if (e.shiftKey) p = ball.position.clone().setY(Math.max(20, ball.position.y + (drag.y - e.clientY) * 1.6));
    else {
      plane.set(new THREE.Vector3(0, 1, 0), -ball.position.y);
      if (!ray.ray.intersectPlane(plane, hit)) return;
      p = hit.clone();
    }
    drag.y = e.clientY;
    ball.position.copy(p);
    if (performance.now() - lastBallSent > 40) {
      lastBallSent = performance.now();
      post({ target: [p.x / 1000, -p.z / 1000, p.y / 1000] });
    }
  } else if (Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 4 && ray.ray.intersectPlane(plane, hit)) {
    drag.moved = true;
    drag.part.loose = drag.from.clone().add(hit).sub(drag.grab).sub(vec(drag.part.explode).multiplyScalar(explode));
    drag.part.loose.y -= explode * LIFT;
  }
});
addEventListener('pointerup', e => {
  if (drag && drag.ball) post({ target: [ball.position.x / 1000, -ball.position.z / 1000, ball.position.y / 1000] });
  if (drag && drag.part && drag.moved) {
    // snap back when dropped near home on screen
    const part = drag.part;
    home.copy(vec(part.center)).add(vec(part.explode).multiplyScalar(explode));
    home.y += explode * LIFT;
    const a = home.clone().project(camera);
    const b = vec(part.center).add(part.offset).project(camera);
    if (Math.hypot((a.x - b.x) * innerWidth / 2, (a.y - b.y) * innerHeight / 2) < 45) part.loose = null;
  }
  if (down && Math.hypot(e.clientX - down[0], e.clientY - down[1]) <= 4 && e.target === canvas && !simulated()) {
    aim(e);
    select(pick());
  }
  drag = null; down = null;
  controls.enabled = true;
});

// ---------------------------------------------------------------- frame loop
const labels = new Map();
function frame(now) {
  if (explodeTarget !== null) {
    explode += (explodeTarget - explode) * 0.07;
    if (Math.abs(explodeTarget - explode) < 0.002) { explode = explodeTarget; explodeTarget = null; }
    $('explode').value = explode;
  }
  if (auto && now > autoAt) {
    setStep(step + auto);
    autoAt = now + 1300;
    if (step <= -1 || step >= data.steps.length - 1) auto = 0;
  }
  // as the lamp comes apart, lift it off the bench and back the camera away so everything stays in view
  const spread = tab === 'explore' || tab === 'wiring' ? explode : 0;
  if (spread !== shownSpread) {
    const arm = camera.position.clone().sub(controls.target).multiplyScalar((1 + spread) / (1 + shownSpread));
    controls.target.y += (spread - shownSpread) * LIFT;
    camera.position.copy(controls.target).add(arm);
    shownSpread = spread;
  }
  const xray = $('xray').checked || tab === 'wiring';
  for (const part of parts.values()) {
    let visible = !solo || solo === part;
    const goal = part.goal.copy(vec(part.explode)).multiplyScalar(explode);
    if (part.loose && tab === 'explore') goal.add(part.loose);
    goal.y += spread * LIFT;
    if (tab === 'assemble') {
      const waiting = part.step > step;
      goal.copy(vec(part.explode)).multiplyScalar(waiting ? 0.9 : 0);
      if (waiting) visible = false;
    }
    if (!visible && tab === 'assemble') part.offset.copy(vec(part.explode)).multiplyScalar(0.9);
    else if (drag && drag.part === part && drag.moved) part.offset.copy(goal);
    else part.offset.lerp(goal, tab === 'assemble' ? 0.07 : 0.18);
    part.group.visible = visible;
    part.group.matrix.makeTranslation(part.offset.x, part.offset.y, part.offset.z);
    if (simulated() && linkMatrix[part.link]) part.group.matrix.copy(linkMatrix[part.link]);
    part.group.matrixWorldNeedsUpdate = true;

    const wire = tab === 'wiring' && wireSel >= 0 && (WIRES[wireSel][2] === part.id || WIRES[wireSel][3] === part.id);
    const glow = part === selected || wire ? 0x8a4200 : (tab === 'assemble' && part.step === step ? 0x5a2c00 : 0);
    const ghost = xray && part.category === 'printed' && part !== selected;
    for (const m of part.materials) {
      m.emissive.setHex(part.id === 'led_ring' && tab === 'play' ? new THREE.Color($('ring').value).getHex() : glow);
      if (m.transparent !== ghost) { m.transparent = ghost; m.needsUpdate = true; }
      m.opacity = ghost ? 0.14 : 1;
      m.depthWrite = !ghost;
    }
  }

  wireObjs.forEach((line, i) => {
    line.visible = tab === 'wiring' && (wireSel < 0 || wireSel === i);
    if (!line.visible) return;
    const [, , a, b] = WIRES[i];
    const pa = vec(parts.get(a).center).add(parts.get(a).offset), pb = vec(parts.get(b).center).add(parts.get(b).offset);
    const mid = pa.clone().lerp(pb, 0.5).add(new THREE.Vector3(0, 25 + (i % 5) * 9, 0));
    line.geometry.setFromPoints(new THREE.QuadraticBezierCurve3(pa, mid, pb).getPoints(30));
    line.material.opacity = wireSel < 0 ? 0.7 : 1;
  });

  live.frame(now);
  if (simulated() && sim) {
    const lamp = tab === 'play' ? null : live.light();
    if (!(drag && drag.ball)) ball.position.fromArray(sim.target);
    const from = vec(sim.beam), dir = vec(sim.axis).normalize();
    const len = Math.min(900, from.distanceTo(ball.position));
    beamLine.geometry.setFromPoints([from, from.clone().addScaledVector(dir, len)]);
    spot.color.set(lamp ? lamp.rgb[0] : $('ring').value);
    spot.intensity = lamp ? 2.6 * lamp.level : 2.2;
    if (lamp) spot.color.set(lamp.rgb[Math.floor(now / 250) % 32]);
    spot.position.copy(from).addScaledVector(dir, 20);
    spot.target.position.copy(from).addScaledVector(dir, 300);
    headCam.position.copy(from).addScaledVector(dir, 40);
    headCam.lookAt(from.clone().addScaledVector(dir, 300));
  }

  // labels
  const wanted = new Set();
  if ($('names').checked && (tab === 'explore') && explode > 0.5) for (const p of parts.values()) if (p.group.visible) wanted.add(p);
  if (selected && selected.group.visible && !simulated()) wanted.add(selected);
  if (tab === 'wiring' && wireSel >= 0) { wanted.add(parts.get(WIRES[wireSel][2])); wanted.add(parts.get(WIRES[wireSel][3])); }
  for (const [p, el] of labels) if (!wanted.has(p)) { el.remove(); labels.delete(p); }
  const placed = [];
  const at = p => vec(p.center).add(p.offset).project(camera);
  for (const p of [...wanted].sort((a, b) => at(b).y - at(a).y)) {
    if (!labels.has(p)) { const el = document.createElement('span'); el.textContent = p.name; $('labels').append(el); labels.set(p, el); }
    const v = at(p), el = labels.get(p);
    el.style.display = v.z < 1 ? '' : 'none';
    const x = (v.x + 1) / 2 * innerWidth, w = el.offsetWidth;
    let y = (1 - v.y) / 2 * innerHeight;
    // nudge a label down until it no longer covers one already placed
    for (let k = 0; k < 40 && placed.some(q => Math.abs(q.x - x) < (q.w + w) / 2 + 2 && Math.abs(q.y - y) < 18); k++) y += 9;
    placed.push({ x, y, w });
    el.style.left = x + 'px';
    el.style.top = y + 'px';
  }
  const off = [...parts.values()].filter(p => p.loose).length;
  $('progress').textContent = scattered ? (off ? `${off} parts still to fit` : 'All parts fitted. Nice work.') : (off ? `${off} part(s) pulled off` : '');

  controls.update();
  renderer.setViewport(0, 0, innerWidth, innerHeight);
  renderer.setScissorTest(false);
  renderer.render(scene, camera);
  if (simulated() && sim) {
    const w = 260, h = 195, x = innerWidth - w - ($("right").offsetWidth || $("chat").offsetWidth ? 296 : 16), y = 12;
    if (x > 0) {
      renderer.setViewport(x, y, w, h);
      renderer.setScissor(x, y, w, h);
      renderer.setScissorTest(true);
      beamLine.visible = false;
      renderer.render(scene, headCam);
      beamLine.visible = true;
    }
  }
  requestAnimationFrame(frame);
}

function resize() {
  renderer.setSize(innerWidth, innerHeight, false);
  camera.aspect = innerWidth / innerHeight;
  camera.updateProjectionMatrix();
}
addEventListener('resize', resize);
resize();
renderList();
setStep(-1);
if (location.hash) setTab(location.hash.slice(1));
poll();
requestAnimationFrame(frame);
window.lamplab = { parts, setTab, setStep, post, get sim() { return sim; }, set explode(v) { explode = v; explodeTarget = null; }, camera, controls };
