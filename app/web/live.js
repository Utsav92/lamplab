// The "Live" and "Studio" tabs: room, person, LED ring, chat, voice, camera, microphone and recording.
import * as THREE from './vendor/three.module.js';

const $ = id => document.getElementById(id);
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
const mm = p => new THREE.Vector3(p[0] * 1000, p[2] * 1000, -p[1] * 1000);   // MuJoCo metres -> scene millimetres

export function initLive({ scene, renderer, camera, canvas, parts, post }) {
  let info = null, state = null, active = false, lastId = 0, first = true;
  const send = post;
  const act = (name, more = {}) => send({ act: { name, ...more } });
  const event = body => fetch('/event', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });

  // ------------------------------------------------------------ the room and the person
  const world = new THREE.Group();
  world.visible = false;
  scene.add(world);
  const mat = (color, extra = {}) => new THREE.MeshStandardMaterial({ color, roughness: 0.85, ...extra });
  const box = (group, w, h, d, color, x, y, z) => {
    const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat(color));
    m.position.set(x, y, z); m.receiveShadow = true; group.add(m); return m;
  };
  const cyl = (group, r, h, color, x, y, z) => {
    const m = new THREE.Mesh(new THREE.CylinderGeometry(r, r, h, 24), mat(color));
    m.position.set(x, y, z); group.add(m); return m;
  };

  const person = new THREE.Group();
  const skin = mat(0xd8a887), shirt = mat(0x3f6fb5);
  const torso = new THREE.Mesh(new THREE.CapsuleGeometry(75, 150, 8, 16), shirt);
  const head = new THREE.Mesh(new THREE.SphereGeometry(62, 32, 24), skin);
  const hair = new THREE.Mesh(new THREE.SphereGeometry(66, 32, 16, 0, Math.PI * 2, 0, Math.PI / 2.1), mat(0x3a2a20));
  const eyeMat = mat(0x222222);
  const eyes = [-22, 22].map(z => { const e = new THREE.Mesh(new THREE.SphereGeometry(7, 12, 8), eyeMat); e.position.set(-57, 8, z); return e; });
  const mouth = new THREE.Mesh(new THREE.TorusGeometry(18, 3, 8, 24, Math.PI), eyeMat);
  mouth.position.set(-59, -20, 0); mouth.rotation.set(Math.PI, -Math.PI / 2, 0, 'YXZ');
  const face = new THREE.Group();
  face.add(head, hair, ...eyes, mouth);
  person.add(torso, face);
  world.add(person);

  const objects = new THREE.Group(), rooms = new THREE.Group();
  world.add(objects, rooms);
  function makeObjects(spots) {
    const at = n => mm(spots[n]);
    let p = at('book'); box(objects, 110, 22, 80, 0x8c3b3b, p.x, 11, p.z); box(objects, 100, 6, 74, 0xf2ead8, p.x, 25, p.z);
    p = at('keyboard'); box(objects, 90, 14, 230, 0x22252b, p.x, 7, p.z);
    p = at('mug'); cyl(objects, 34, 80, 0xe8e4da, p.x, 40, p.z); cyl(objects, 29, 2, 0x3a2012, p.x, 81, p.z);
    p = at('phone'); box(objects, 140, 9, 70, 0x0f1115, p.x, 5, p.z);
    p = at('keys'); const ring = new THREE.Mesh(new THREE.TorusGeometry(18, 4, 8, 24), mat(0xd9b54a, { metalness: .7, roughness: .3 }));
    ring.rotation.x = -Math.PI / 2; ring.position.set(p.x, 5, p.z); objects.add(ring); box(objects, 40, 5, 9, 0xd9b54a, p.x + 30, 4, p.z);
    p = at('page'); box(objects, 120, 2, 90, 0xfafaf5, p.x, 1, p.z);
    p = at('plant'); cyl(objects, 40, 60, 0xb5653a, p.x, 30, p.z);
    for (let i = 0; i < 9; i++) { const leaf = new THREE.Mesh(new THREE.SphereGeometry(28, 12, 8), mat(0x3d8b4a)); leaf.scale.set(.5, 1.5, .5);
      leaf.position.set(p.x + Math.cos(i) * 30, 105 + (i % 3) * 18, p.z + Math.sin(i) * 30); leaf.rotation.z = Math.cos(i) * .6; objects.add(leaf); }
    p = at('door'); box(objects, 190, 420, 22, 0x6b4a30, p.x, 210, p.z - 90); box(objects, 14, 14, 30, 0xd9b54a, p.x + 60, 190, p.z - 75);
  }
  const ROOMS = {
    desk: { wall: 0x2c2f38, build: g => { box(g, 30, 260, 420, 0x1a2638, -520, 430, -200); box(g, 320, 24, 110, 0x5a4634, -350, 430, -640); } },
    frontdesk: { wall: 0x2a2019, build: g => { box(g, 500, 130, 40, 0x6e4a2f, 250, 65, -760); const bell = new THREE.Mesh(new THREE.SphereGeometry(34, 24, 12, 0, 7, 0, 1.6), mat(0xd9b54a, { metalness: .8, roughness: .25 })); bell.position.set(330, 2, -250); g.add(bell); box(g, 420, 160, 14, 0xcaa25a, -100, 470, -770); } },
    meeting: { wall: 0x262d36, build: g => { box(g, 620, 360, 14, 0xe9edf2, -100, 420, -770); box(g, 300, 14, 16, 0x2f7de1, -170, 500, -760); box(g, 420, 14, 16, 0x9aa4b1, -110, 450, -760); box(g, 360, 14, 16, 0x9aa4b1, -140, 400, -760); } },
    stage: { wall: 0x1b1024, build: g => { for (let i = 0; i < 9; i++) box(g, 120, 700, 30, i % 2 ? 0x6d1430 : 0x861a3a, -560 + i * 135, 350, -790); cyl(g, 26, 26, 0xffe28a, -500, 620, -600); cyl(g, 26, 26, 0x8ae3ff, 500, 620, -600); } },
    living: { wall: 0x33291f, build: g => { box(g, 560, 160, 130, 0x8a5a44, -250, 80, -700); box(g, 560, 180, 50, 0x8a5a44, -250, 230, -750); box(g, 200, 260, 14, 0x9fc4e8, 320, 500, -780); } },
  };
  let room = '';
  function setRoom(name) {
    if (name === room || !ROOMS[name]) return;
    room = name;
    rooms.clear();
    box(rooms, 1500, 850, 20, ROOMS[name].wall, 0, 425, -830);
    box(rooms, 20, 850, 1500, ROOMS[name].wall, -830, 425, -90);
    ROOMS[name].build(rooms);
  }

  // ------------------------------------------------------------ the 32 LEDs
  const leds = Array.from({ length: 32 }, () => new THREE.Mesh(new THREE.SphereGeometry(3.6, 10, 8), new THREE.MeshBasicMaterial({ color: 0x000000 })));
  const ledGroup = new THREE.Group();
  ledGroup.add(...leds);
  ledGroup.visible = false;
  scene.add(ledGroup);
  let restAxis = null, restSide = null, restCentre = null, ledRadius = 40;
  function placeLeds(sim) {
    const part = parts.get('led_ring');
    const link = new THREE.Matrix4().fromArray(sim.links[part.link]);
    const rot = new THREE.Matrix4().extractRotation(link);
    if (!restAxis) {
      restAxis = new THREE.Vector3(...sim.axis).normalize().applyMatrix4(rot.clone().invert());
      restSide = new THREE.Vector3(0, 0, 1).projectOnPlane(restAxis).normalize();
      restCentre = new THREE.Vector3(...part.center);
      ledRadius = Math.max(...part.size) * 0.42;
    }
    const axis = restAxis.clone().applyMatrix4(rot), a = restSide.clone().applyMatrix4(rot), b = axis.clone().cross(a);
    const c = restCentre.clone().applyMatrix4(link).addScaledVector(axis, 6);
    leds.forEach((l, i) => {
      const t = i / 32 * Math.PI * 2;
      l.position.copy(c).addScaledVector(a, Math.cos(t) * ledRadius).addScaledVector(b, Math.sin(t) * ledRadius);
    });
  }

  // ------------------------------------------------------------ speech bubble (in the scene, so recordings keep it)
  const bubbleCanvas = document.createElement('canvas');
  bubbleCanvas.width = 1024; bubbleCanvas.height = 300;
  const bubbleTex = new THREE.CanvasTexture(bubbleCanvas);
  bubbleTex.colorSpace = THREE.SRGBColorSpace;
  const bubble = new THREE.Sprite(new THREE.SpriteMaterial({ map: bubbleTex, depthTest: false, transparent: true }));
  bubble.scale.set(560, 164, 1); bubble.position.set(230, 560, 0); bubble.renderOrder = 20; bubble.visible = false;
  scene.add(bubble);
  let bubbleUntil = 0;
  function caption(text, seconds) {
    const g = bubbleCanvas.getContext('2d');
    g.clearRect(0, 0, 1024, 300);
    g.font = '40px -apple-system, system-ui';
    const words = /\s/.test(text) ? text.split(/(\s+)/) : [...text];
    const lines = [''];
    for (const w of words) {
      if (g.measureText(lines.at(-1) + w).width > 940 && lines.at(-1)) lines.push('');
      lines[lines.length - 1] += w;
    }
    const show = lines.slice(0, 4), h = show.length * 54 + 40;
    g.fillStyle = '#fffdf7ee'; g.beginPath(); g.roundRect(12, 300 - h, 1000, h, 28); g.fill();
    g.fillStyle = '#1b1d22'; g.textAlign = 'center';
    show.forEach((l, i) => g.fillText(l.trim(), 512, 300 - h + 62 + i * 54));
    bubbleTex.needsUpdate = true;
    bubble.visible = true;
    bubbleUntil = performance.now() + seconds * 1000 + 1200;
  }

  // ------------------------------------------------------------ sound
  let audio = null, speakerOut = null, recordOut = null, playAt = 0;
  function sound() {
    if (!audio) {
      audio = new AudioContext();
      speakerOut = audio.createGain(); speakerOut.connect(audio.destination);
      recordOut = audio.createMediaStreamDestination(); speakerOut.connect(recordOut);
      const keep = audio.createConstantSource(); keep.offset.value = 0; keep.connect(recordOut); keep.start();   // an idle track stalls the recorder
    }
    if (audio.state === 'suspended') audio.resume().then(showSound);
    audio.onstatechange = showSound;
    showSound();
    return audio;
  }
  function showSound() {                          // browsers keep a page silent until it has been clicked
    const on = audio && audio.state === 'running';
    $('soundBtn').textContent = on ? '🔊 Sound on: play a test line' : '🔇 Sound is off: click to turn on';
    $('soundBtn').classList.toggle('on', !on);
  }
  $('soundBtn').onclick = () => { sound(); send({ act: { name: 'air_report' } }); };
  showSound();
  addEventListener('pointerdown', () => active && sound());
  addEventListener('keydown', () => active && sound());
  const speaking = () => audio && audio.currentTime < playAt + 0.4;
  async function speak(item) {
    if (!audio || item.audio == null) return caption(item.text, item.seconds);
    const res = await fetch('/voice/' + item.audio);
    if (!res.ok) return caption(item.text, item.seconds);
    const buf = await audio.decodeAudioData(await res.arrayBuffer());
    const src = audio.createBufferSource(); src.buffer = buf; src.connect(speakerOut);
    const at = Math.max(audio.currentTime, playAt);
    src.start(at); playAt = at + buf.duration + 0.15;
    setTimeout(() => caption(item.text, buf.duration), (at - audio.currentTime) * 1000);
  }

  // ------------------------------------------------------------ microphone, demo music and doorbell
  let analyser = null, micStream = null, micSource = null, levels = [], floor = -60, tones = [], lastMusic = false, lastBell = 0, lastSudden = 0, ticks = 0;
  function ears() {
    sound();
    if (!analyser) {
      analyser = audio.createAnalyser(); analyser.fftSize = 4096; analyser.smoothingTimeConstant = 0;
      setInterval(listen, 100);
    }
    return analyser;
  }
  function beatOf(samples) {                                  // upstream little-dance: the best repeating rise in loudness
    const dt = 0.1, rises = samples.slice(1).map((v, i) => Math.max(0, v - samples[i]));
    const mean = rises.reduce((a, b) => a + b, 0) / rises.length, r = rises.map(v => v - mean);
    const rep = lag => r.slice(lag).reduce((s, v, i) => s + v * r[i], 0);
    const zero = rep(0);
    let best = 4, score = -Infinity;
    for (let lag = 4; lag <= 10; lag++) if (rep(lag) > score) { score = rep(lag); best = lag; }
    return { beat: best * dt, strength: zero > 0 ? score / zero : 0 };
  }
  function listen() {
    if (!active) return;
    const time = new Float32Array(analyser.fftSize), freq = new Float32Array(analyser.frequencyBinCount);
    analyser.getFloatTimeDomainData(time);
    analyser.getFloatFrequencyData(freq);
    const db = 10 * Math.log10(time.reduce((s, v) => s + v * v, 0) / time.length + 1e-12);
    floor = db < floor ? db : floor + 0.05;
    const own = speaking();
    // sudden means loud after a quiet spell, so the beats of a song do not count
    const usual = levels.slice(-30).sort((a, b) => a - b)[Math.floor(Math.min(levels.length, 30) * 0.7)];
    if (!own && levels.length >= 20 && usual - floor < 15 && db - usual > 25 && db > -35 && performance.now() - lastSudden > 8000) {
      lastSudden = performance.now();
      event({ kind: 'sudden' });
    }
    levels.push(own ? floor : db); if (levels.length > 60) levels.shift();
    // a doorbell is a high clean tone followed by a lower one
    let peak = 0, sum = 0, count = 0;
    const hz = audio.sampleRate / analyser.fftSize;
    for (let i = Math.floor(300 / hz); i < 2000 / hz; i++) { const v = 10 ** (freq[i] / 10); sum += v; count++; if (v > 10 ** (freq[peak] / 10) || !peak) peak = i; }
    const tonal = !own && db > -45 && 10 ** (freq[peak] / 10) / (sum / count) > 60;
    tones.push(tonal ? peak * hz : 0); if (tones.length > 20) tones.shift();
    const steady = tones.filter((f, i) => i && f && Math.abs(f - tones[i - 1]) < 12);
    if (steady.length > 6 && performance.now() - lastBell > 6000) {
      const hi = Math.max(...steady), lo = Math.min(...steady);
      const firstHi = steady.findIndex(f => Math.abs(f - hi) < 15), firstLo = steady.findIndex(f => Math.abs(f - lo) < 15);
      if (hi / lo > 1.15 && hi / lo < 1.45 && firstHi < firstLo && steady.filter(f => Math.abs(f - hi) < 15).length > 2 && steady.filter(f => Math.abs(f - lo) < 15).length > 2) {
        lastBell = performance.now(); tones = []; levels = [];
        event({ kind: 'doorbell' });
      }
    }
    if (++ticks % 10 === 0 && levels.length === 60 && performance.now() - lastBell > 6000) {
      const loud = levels.reduce((a, b) => a + b, 0) / 60 - floor;
      const { beat, strength } = beatOf(levels);
      const on = loud > 12 && strength > 0.2;
      if (on || lastMusic) event({ kind: 'music', on, beat, loud: Math.min(1, Math.max(0.2, (loud - 10) / 30)) });
      lastMusic = on;
    }
  }
  // Camera and microphone pickers. An iPhone (Continuity Camera) is preferred as soon as the Mac sees it.
  const chosen = { videoinput: '', audioinput: '' };
  async function devices(kind) {
    const list = (await navigator.mediaDevices.enumerateDevices()).filter(d => d.kind === kind && d.deviceId);
    const select = $(kind);
    if (select) {
      select.replaceChildren(el('option', { value: '', textContent: 'iPhone if there, else default' }),
        ...list.map((d, i) => el('option', { value: d.deviceId, textContent: d.label || `device ${i + 1}` })));
      select.value = chosen[kind];
    }
    return list;
  }
  async function open(kind, extra) {
    const key = kind === 'videoinput' ? 'video' : 'audio';
    const get = id => navigator.mediaDevices.getUserMedia({ [key]: id ? { ...extra, deviceId: { exact: id } } : extra });
    let stream = await get(chosen[kind]);
    const phone = (await devices(kind)).find(d => /iphone/i.test(d.label));   // names appear once access is allowed
    if (!chosen[kind] && phone && stream.getTracks()[0].getSettings().deviceId !== phone.deviceId) {
      stream.getTracks().forEach(t => t.stop());
      stream = await get(phone.deviceId);
    }
    return stream;
  }
  const why = (e, what) => $('camRead').textContent = e.name === 'NotFoundError' || e.name === 'OverconstrainedError'
    ? `No ${what} found. Bring the iPhone near the Mac, locked, then press the button again.`
    : e.name === 'NotAllowedError' ? `The browser blocked the ${what}: allow it for this page in the address bar.` : `${what}: ${e.message}`;
  navigator.mediaDevices.addEventListener('devicechange', () => { devices('videoinput'); devices('audioinput'); });

  async function mic(on) {
    if (on && !micStream) {
      try { micStream = await open('audioinput', { echoCancellation: true }); } catch (e) { return why(e, 'microphone'); }
      $('camRead').textContent = `Microphone: ${micStream.getTracks()[0].label}`;
      micSource = sound().createMediaStreamSource(micStream);
      micSource.connect(ears());
      floor = -40;
    } else if (!on && micStream) {
      micStream.getTracks().forEach(t => t.stop()); micSource.disconnect(); micStream = null;
    }
    $('mic').classList.toggle('on', !!micStream);
  }
  function tone(freq, at, length, gain, type = 'sine') {
    const o = audio.createOscillator(), g = audio.createGain();
    o.type = type; o.frequency.value = freq;
    g.gain.setValueAtTime(gain, at); g.gain.exponentialRampToValueAtTime(0.001, at + length);
    o.connect(g); g.connect(speakerOut); g.connect(ears());
    o.start(at); o.stop(at + length);
  }
  function demoDoorbell() { sound(); const t = audio.currentTime + 0.05; tone(660, t, 0.9, 0.4); tone(523, t + 0.7, 1.2, 0.4); }
  let musicTimer = null;
  function demoMusic() {
    sound(); ears();
    if (musicTimer) { clearInterval(musicTimer); musicTimer = null; $('demoMusic').classList.remove('on'); event({ kind: 'music', on: false, beat: 0.5 }); return; }
    let n = 0, next = audio.currentTime + 0.1;
    const tune = [261.6, 329.6, 392, 329.6, 293.7, 349.2, 440, 349.2];
    musicTimer = setInterval(() => {
      while (next < audio.currentTime + 0.3) {
        tone(70, next, 0.18, 0.5); tone(tune[n % 8], next, 0.22, 0.12, 'triangle'); tone(tune[(n + 2) % 8] * 2, next + 0.25, 0.1, 0.04, 'square');
        next += 0.5; n++;
      }
    }, 50);
    $('demoMusic').classList.add('on');
  }

  // ------------------------------------------------------------ music player
  let musicOut = null, playingN = 0, synthTimer = null, songSrc = null, songLevels = [], songTimer = null, noise = null;
  const hz = n => 440 * 2 ** ((n - 69) / 12);
  function voice(type, freq, at, len, gain, attack = 0.01) {
    const o = audio.createOscillator(), g = audio.createGain();
    o.type = type; o.frequency.setValueAtTime(freq, at);
    g.gain.setValueAtTime(0.0001, at); g.gain.exponentialRampToValueAtTime(gain, at + attack); g.gain.exponentialRampToValueAtTime(0.0001, at + len);
    o.connect(g); g.connect(musicOut); o.start(at); o.stop(at + len + 0.05);
    return o;
  }
  function kick(at, g = 0.7) { voice('sine', 130, at, 0.22, g, 0.003).frequency.exponentialRampToValueAtTime(45, at + 0.12); }
  function hit(at, len, gain, cut) {                                   // filtered noise: snare or hi-hat
    if (!noise) { noise = audio.createBuffer(1, audio.sampleRate / 2, audio.sampleRate); const d = noise.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1; }
    const s = audio.createBufferSource(), f = audio.createBiquadFilter(), g = audio.createGain();
    s.buffer = noise; f.type = 'highpass'; f.frequency.value = cut;
    g.gain.setValueAtTime(gain, at); g.gain.exponentialRampToValueAtTime(0.0001, at + len);
    s.connect(f); f.connect(g); g.connect(musicOut); s.start(at); s.stop(at + len + 0.02);
  }
  // chords as MIDI notes; one chord per bar
  const STYLES = {
    groove: { bar: 4, chords: [[57, 60, 64, 67], [53, 57, 60, 64], [48, 52, 55, 59], [55, 59, 62, 65]], tune: [0, 2, 1, 3, 2, 1, 3, 0], lead: 'triangle', pad: 'sine' },
    jazz: { bar: 4, chords: [[50, 53, 57, 60], [55, 59, 62, 65], [48, 52, 55, 59], [57, 61, 64, 67]], tune: [3, 2, 0, 1, 3, 1, 2, 0], lead: 'sine', pad: 'triangle', swing: 0.16 },
    waltz: { bar: 3, chords: [[48, 52, 55, 64], [55, 59, 62, 65], [55, 59, 62, 67], [48, 52, 55, 60]], tune: [3, 2, 1, 3, 1, 0], lead: 'triangle', pad: 'sine' },
    bounce: { bar: 4, chords: [[48, 52, 55, 60], [55, 59, 62, 67], [57, 60, 64, 69], [53, 57, 60, 65]], tune: [0, 1, 2, 3, 2, 3, 1, 2], lead: 'square', pad: 'triangle' },
    hype: { bar: 4, chords: [[45, 52, 57, 60], [41, 48, 53, 57], [48, 55, 60, 64], [43, 50, 55, 59]], tune: [3, 3, 2, 3, 1, 2, 3, 0], lead: 'sawtooth', pad: 'square' },
    chill: { bar: 4, chords: [[53, 57, 60, 64], [52, 55, 59, 62], [50, 53, 57, 60], [48, 52, 55, 59]], tune: [2, 3, 1, 0, 3, 2, 0, 1], lead: 'sine', pad: 'sine', soft: true },
  };
  function synth(player) {
    const style = STYLES[player.id], beat = 60 / player.bpm;
    let n = 0, next = audio.currentTime + 0.08;
    synthTimer = setInterval(() => {
      while (next < audio.currentTime + 0.35) {
        const inBar = n % style.bar, barNo = Math.floor(n / style.bar), chord = style.chords[barNo % 4], off = next + beat * (0.5 + (style.swing || 0));
        if (style.bar === 3) { if (inBar === 0) kick(next, 0.5); else hit(next, 0.08, 0.12, 5000); }
        else {
          if (!style.soft || inBar % 2 === 0) kick(next, style.soft ? 0.35 : 0.6);
          if (inBar % 2) hit(next, 0.16, style.soft ? 0.08 : 0.22, 1800);
          hit(off, 0.05, style.soft ? 0.04 : 0.1, 7000);
        }
        if (inBar === 0) chord.forEach(m => voice(style.pad, hz(m), next, beat * style.bar * 0.95, 0.035, 0.08));
        if (inBar === 0 || inBar === 2) voice('triangle', hz(chord[inBar ? 2 : 0] - 12), next, beat * 0.9, 0.2);
        const lead = style.lead === 'square' || style.lead === 'sawtooth' ? 0.035 : 0.08;
        for (const [at, k] of [[next, n * 2], [off, n * 2 + 1]]) {
          if (style.soft && k % 2) continue;
          if ((barNo % 8 < 4 && k % 5 === 3) || (barNo % 8 >= 4 && k % 7 === 2)) continue;   // rests, so it breathes
          voice(style.lead, hz(chord[style.tune[k % style.tune.length]] + 12), at, beat * 0.45, lead);
        }
        next += beat; n++;
      }
    }, 60);
  }
  async function song(player) {
    const res = await fetch('/song/' + encodeURIComponent(player.id));
    if (!res.ok) return;
    const buf = await audio.decodeAudioData(await res.arrayBuffer());
    if (playingN !== player.n) return;                                 // something else was chosen meanwhile
    songSrc = audio.createBufferSource(); songSrc.buffer = buf; songSrc.connect(musicOut);
    const meter = audio.createAnalyser(); meter.fftSize = 2048; songSrc.connect(meter);
    songSrc.onended = () => { if (playingN === player.n) send({ music: { next: true } }); };
    songSrc.start();
    songTimer = setInterval(() => {                                    // find its beat so the lamp dances in time
      const t = new Float32Array(meter.fftSize); meter.getFloatTimeDomainData(t);
      songLevels.push(10 * Math.log10(t.reduce((s, v) => s + v * v, 0) / t.length + 1e-9));
      if (songLevels.length > 80) songLevels.shift();
      if (songLevels.length === 80) { const b = beatOf(songLevels); if (b.strength > 0.15) event({ kind: 'beat', beat: b.beat }); songLevels = songLevels.slice(50); }
    }, 100);
  }
  function halt() {
    clearInterval(synthTimer); clearInterval(songTimer); synthTimer = songTimer = null; songLevels = [];
    if (songSrc) { songSrc.onended = null; songSrc.stop(); songSrc = null; }
    if (musicOut) { musicOut.disconnect(); musicOut = null; }
  }
  function player(s) {
    const p = s.player, running = audio && audio.state === 'running';
    if ((p ? p.n : 0) !== playingN && (running || !p)) {
      halt(); playingN = p ? p.n : 0;
      if (p && p.kind !== 'tap') {
        musicOut = audio.createGain(); musicOut.connect(speakerOut);
        p.kind === 'synth' ? synth(p) : song(p);
      }
    }
    if (musicOut) musicOut.gain.setTargetAtTime(s.volume * (speaking() ? 0.25 : 1), audio.currentTime, 0.1);   // duck while talking
  }
  const upload = async file => {
    const r = await fetch('/song', { method: 'POST', headers: { 'Content-Type': 'application/octet-stream', 'X-Name': encodeURIComponent(file.name) }, body: file });
    r.ok ? send({ music: { play: (await r.json()).name } }) : alert(await r.text());
  };

  // ------------------------------------------------------------ push to talk (needs local Whisper weights)
  let talk = null;
  async function pushToTalk() {
    if (talk) { talk.stop(); return; }
    const stream = micStream || await open('audioinput', {});
    const chunks = [];
    talk = new MediaRecorder(stream);
    talk.ondataavailable = e => chunks.push(e.data);
    talk.onstop = async () => {
      talk = null; $('talk').classList.remove('on');
      if (stream !== micStream) stream.getTracks().forEach(t => t.stop());
      const buf = await sound().decodeAudioData(await new Blob(chunks).arrayBuffer());
      const off = new OfflineAudioContext(1, Math.ceil(buf.duration * 16000), 16000);
      const src = off.createBufferSource(); src.buffer = buf; src.connect(off.destination); src.start();
      const pcm = (await off.startRendering()).getChannelData(0);
      const out = new DataView(new ArrayBuffer(44 + pcm.length * 2));
      const text = (at, s) => [...s].forEach((c, i) => out.setUint8(at + i, c.charCodeAt(0)));
      text(0, 'RIFF'); out.setUint32(4, 36 + pcm.length * 2, true); text(8, 'WAVEfmt '); out.setUint32(16, 16, true);
      out.setUint16(20, 1, true); out.setUint16(22, 1, true); out.setUint32(24, 16000, true); out.setUint32(28, 32000, true);
      out.setUint16(32, 2, true); out.setUint16(34, 16, true); text(36, 'data'); out.setUint32(40, pcm.length * 2, true);
      pcm.forEach((v, i) => out.setInt16(44 + i * 2, Math.max(-1, Math.min(1, v)) * 32767, true));
      fetch('/hear', { method: 'POST', headers: { 'Content-Type': 'audio/wav' }, body: out.buffer });
    };
    talk.start(); $('talk').classList.add('on');
  }

  // ------------------------------------------------------------ webcam
  let cam = null, camTimer = null;
  const video = el('video', { muted: true, playsInline: true, id: 'webcam', hidden: true });
  const grab = (w = 640) => new Promise(done => {
    const c = el('canvas', { width: w, height: Math.round(w * video.videoHeight / video.videoWidth) || w * 3 / 4 });
    c.getContext('2d').drawImage(video, 0, 0, c.width, c.height);
    c.toBlob(done, 'image/jpeg', 0.85);
  });
  async function webcam(on) {
    if (on && !cam) {
      try { cam = await open('videoinput', { width: { ideal: 640 }, height: { ideal: 480 } }); } catch (e) { return why(e, 'camera'); }
      const camName = cam.getTracks()[0].label;
      video.srcObject = cam; video.hidden = false; await video.play();
      send({ camera: true });
      let busy = false;
      camTimer = setInterval(async () => {
        if (busy || !video.videoWidth) return;
        busy = true;
        try {
          const r = await (await fetch('/frame', { method: 'POST', headers: { 'Content-Type': 'image/jpeg' }, body: await grab(320) })).json();
          $('camRead').textContent = r.error ? r.error : `${camName}: ${r.face ? `face seen · ${r.mood}` : 'no face'}`;
        } finally { busy = false; }
      }, 300);
    } else if (!on && cam) {
      clearInterval(camTimer); cam.getTracks().forEach(t => t.stop()); cam = null; video.hidden = true;
      send({ camera: false }); $('camRead').textContent = '';
    }
    $('camBtn').classList.toggle('on', !!cam);
  }
  const lookAt = (blob, mode) => fetch('/look' + (mode === 'tutor' ? '?tutor' : ''), { method: 'POST', headers: { 'Content-Type': 'image/jpeg' }, body: blob });
  async function fromFile(file) {                             // any picture -> JPEG
    const img = await createImageBitmap(file), k = Math.min(1, 1024 / Math.max(img.width, img.height));
    const c = el('canvas', { width: img.width * k, height: img.height * k });
    c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
    return new Promise(done => c.toBlob(done, 'image/jpeg', 0.9));
  }

  // ------------------------------------------------------------ recording
  let recorder = null;
  function record() {
    if (recorder) { recorder.stop(); return; }
    sound();
    const stream = new MediaStream([...canvas.captureStream(30).getVideoTracks(), ...recordOut.stream.getAudioTracks()]);
    const chunks = [];
    recorder = new MediaRecorder(stream, { mimeType: 'video/webm', videoBitsPerSecond: 8e6 });
    recorder.ondataavailable = e => chunks.push(e.data);
    recorder.onstop = () => {
      const url = URL.createObjectURL(new Blob(chunks, { type: 'video/webm' }));
      el('a', { href: url, download: 'lamp-moment.webm' }).click();
      recorder = null; $('record').classList.remove('on'); $('record').textContent = '● Record';
    };
    recorder.start(); $('record').classList.add('on'); $('record').textContent = '■ Stop and save';
  }

  // ------------------------------------------------------------ panels
  const button = (label, fn, id) => el('button', { onclick: fn, textContent: label, ...(id ? { id } : {}) });
  const grid = (...kids) => el('div', { className: 'wrap' }, ...kids);
  const card = (tab, title, ...kids) => { const s = el('section', {}, el('h2', { textContent: title }), ...kids); s.dataset.panel = tab; s.hidden = document.querySelector('nav button.on').dataset.tab !== tab; $('left').append(s); return s; };
  const pick = (label, options, onchange, id) => el('label', { className: 'row' }, label, el('select', { id, onchange: e => onchange(e.target.value) }, ...options.map(([v, t]) => el('option', { value: v, textContent: t }))));
  const pickFile = mode => { const i = el('input', { type: 'file', accept: 'image/*', onchange: async () => i.files[0] && lookAt(await fromFile(i.files[0]), mode) }); i.click(); };

  async function build() {
    info = await (await fetch('/info')).json();
    makeObjects(info.spots);
    const spots = Object.keys(info.spots).filter(s => s !== 'seat');
    card('live', 'You and the lamp',
      grid(button('Camera', () => webcam(!cam), 'camBtn'), button('Microphone', () => mic(!micStream), 'mic'), button('Privacy switch', () => { const on = !state.privacy; if (on) { webcam(false); mic(false); } send({ privacy: on }); }, 'privacy')),
      ...[['videoinput', 'Camera'], ['audioinput', 'Mic']].map(([kind, label]) => pick(label, [['', 'iPhone if there, else default']], async v => {
        chosen[kind] = v;
        const [running, toggle] = kind === 'videoinput' ? [cam, webcam] : [micStream, mic];
        if (running) { await toggle(false); await toggle(true); }     // switch over at once
      }, kind)),
      video, el('p', { className: 'hint', id: 'camRead' }),
      grid(button('I sit down', () => send({ present: true })), button('I leave', () => { webcam(false); send({ present: false }); }), button('Pat its head', () => event({ kind: 'head_pat' })), button('Wave', () => event({ kind: 'wave' }))),
      el('p', { className: 'hint', id: 'presence' }));
    card('live', 'Music',
      grid(...info.tracks.map(t => button(t.title, () => { sound(); send({ music: { play: t.id } }); }))),
      grid(button('⏭ Next', () => { sound(); send({ music: { next: true } }); }), button('⏹ Stop music', () => send({ music: { stop: true } })),
        button('Add my song', () => { const i = el('input', { type: 'file', accept: 'audio/*', onchange: () => { sound(); i.files[0] && upload(i.files[0]); } }); i.click(); })),
      el('div', { className: 'wrap', id: 'songs' }),
      el('label', { className: 'row' }, 'Volume', el('input', { type: 'range', id: 'volume', min: 0, max: 1, step: 0.05, value: 0.7, oninput: e => send({ music: { volume: +e.target.value } }) })),
      el('p', { className: 'hint', id: 'nowPlaying' }));
    const pair = await (await fetch('/pair')).json();
    const qr = el('div', { id: 'qr' });
    qr.innerHTML = pair.svg || '';
    card('live', 'iPhone remote', qr, el('p', { className: 'hint', textContent: pair.url
      ? 'Point the iPhone camera at the code (same Wi-Fi). Anyone with this code can control the lamp.'
      : 'Off. Start with ./run.sh --phone to turn it on.' }));
    card('live', 'Move',
      grid(...['groove', 'bounce', 'jazz', 'waltz', 'hype'].map(s => button('Dance: ' + s, () => act('dance', { style: s })))),
      grid(button('Demo music', demoMusic, 'demoMusic'), button('Stop', () => { if (musicTimer) demoMusic(); act('stop'); })),
      pick('Gesture', [['', 'choose…'], ...info.moves.filter(m => !m.startsWith('dance')).map(m => [m, m.replaceAll('_', ' ')])], v => v && act('move', { move: v })),
      grid(...['tall', 'stand', 'low', 'sleep'].map(p => button(p, () => act('pose', { pose: p }))), button('wake', () => act('wake'))),
      pick('Point light at', [['', 'choose…'], ...spots.map(s => [s, s])], v => v && act('point', { target: v })),
      pick('Find my', [['', 'choose…'], ...['keys', 'mug', 'phone', 'book'].map(s => [s, s])], v => v && act('find', { target: v })),
      grid(button('Watch me', () => act('look_at_person'))));
    card('live', 'Light',
      grid(...info.scenes.map(s => button(s, () => act('light_scene', { scene: s })))),
      grid(...info.shows.map(s => button(s, () => act('light_show', { show: s })))),
      el('label', { className: 'row' }, 'Colour', el('input', { type: 'color', value: '#ffd27a', oninput: e => act('light_color', { color: e.target.value }) })));
    card('live', 'Reminders and wellbeing',
      grid(button('Remind me in 10 s', () => act('remind', { seconds: 10 * state.speed, text: 'drink some water', lang: 'en' })), button('Briefing', () => act('briefing')), button('Who was here?', () => act('who_was_here')), button('Guard mode', () => act('guard', { on: !state.guard }), 'guard')),
      pick('Wellbeing clock', [[1, 'real time'], [60, '1 s = 1 min'], [600, '1 s = 10 min']], v => send({ speed: +v })),
      el('label', { className: 'row' }, 'Time of day', el('input', { type: 'time', onchange: e => send({ clock: e.target.value }) })),
      el('p', { className: 'hint', id: 'wellbeing' }));
    card('live', 'Capture',
      grid(button('Do that again', () => act('repeat', { seconds: 10 })), button('● Record', record, 'record')),
      el('p', { className: 'hint', textContent: 'Recording saves the 3D view and the lamp\'s voice as a .webm file.' }));

    card('studio', 'Character and room', pick('Character', info.characters.map(c => [c.id, c.title]), v => send({ character: v }), 'character'),
      el('p', { className: 'hint', textContent: 'Each has its own persona, voice, room, colour and notes (app/content).' }),
      grid(button('Perform the show', () => act('show')), button('Do that again', () => act('repeat', { seconds: 12 }))),
      el('form', { className: 'row', onsubmit: e => { e.preventDefault(); const [n, t] = e.target.querySelectorAll('input'); if (t.value) send({ who: n.value || 'viewer', text: t.value }); t.value = ''; } },
        el('input', { placeholder: 'viewer', size: 6 }), el('input', { placeholder: 'audience message, or !party !dance' }), el('button', { textContent: '↵' })));
    card('studio', 'Look and tutor',
      grid(button('What do you see?', async () => cam ? lookAt(await grab(), 'describe') : pickFile('describe')), button('Check my work', async () => cam ? lookAt(await grab(), 'tutor') : pickFile('tutor'))),
      el('p', { className: 'hint', textContent: 'Uses the camera if it is on, otherwise asks for a picture. The small local model makes mistakes: check its answers.' }));
    card('studio', 'Home',
      el('div', { id: 'devices' }),
      grid(button('Ring doorbell (sound)', demoDoorbell), ...[['doorbell', 'Doorbell'], ['washer_done', 'Washer done'], ['door_opened', 'Door opens'], ['water_leak', 'Water leak'], ['baby_crying', 'Baby cries']].map(([k, t]) => button(t, () => event({ kind: k })))),
      el('form', { onsubmit: e => { e.preventDefault(); const [a, b] = e.target.querySelectorAll('input'); if (a.value && b.value) { send({ alert: { on: a.value, say: b.value } }); a.value = b.value = ''; } } },
        el('div', { className: 'row' }, el('input', { placeholder: 'event, e.g. parcel' }), el('input', { placeholder: 'what to say' }), el('button', { textContent: 'Add' }))),
      el('div', { className: 'wrap', id: 'custom' }));
    const slider = (key, label, min, max) => el('label', { className: 'row' }, label, el('input', { type: 'range', min, max, id: 'air_' + key, oninput: e => event({ kind: 'air', [key]: +e.target.value }) }), el('output', { id: 'airv_' + key }));
    card('studio', 'Room air (simulated sensor)', slider('co2', 'CO₂', 400, 2500), slider('pm25', 'Dust', 0, 200), slider('temp', '°C', 10, 35), slider('humidity', '%RH', 10, 90),
      grid(button('Smoke!', () => event({ kind: 'smoke' })), button('Air report', () => act('air_report'))),
      el('p', { className: 'hint', textContent: 'Stuffy air is called out after 5 minutes and dust after an hour of wellbeing-clock time.' }));
    card('studio', 'Your agents',
      grid(button('Pretend a job finished', () => event({ kind: 'agent', source: 'Claude Code', title: 'the tests pass', status: 'done' })), button('Pretend it failed', () => event({ kind: 'agent', source: 'Codex', title: 'the build', status: 'failed' }))),
      el('p', { className: 'hint', textContent: 'Real ones: tools/notify.py "tests passed". Tasks you give the lamp wait at /tasks.' }), el('ul', { id: 'tasks' }));
    card('studio', 'Teach a gesture', el('div', { id: 'teach' }, ...['Yaw', 'Shoulder', 'Elbow', 'Wrist', 'Roll'].map((n, i) => el('label', { className: 'row' }, n, el('input', { type: 'range', min: -90, max: 90, value: [0, 45, 42, 0, 0][i], oninput: () => send({ try_pose: [...document.querySelectorAll('#teach input')].map(x => +x.value) }) })))),
      grid(button('Capture pose', () => send({ teach: 'capture' })), button('Play', () => send({ teach: 'play' })), button('Clear', () => send({ teach: 'clear' }))), el('p', { className: 'hint', id: 'taught' }));
    if (info.skills.length) card('studio', 'Added skills', grid(...info.skills.map(s => button(s.name, () => act(s.name)))), el('p', { className: 'hint', textContent: 'Drop a .py file into app/skills.' }));

    const names = new Intl.DisplayNames(['en'], { type: 'language' });
    $('chatLang').append(...info.languages.map(l => el('option', { value: l, textContent: names.of(l) || l })));
    $('chatLang').value = 'en';
    $('chatLang').onchange = e => send({ lang: e.target.value });
    $('voiceOn').onchange = e => send({ voice_on: e.target.checked });
    $('talk').onclick = pushToTalk;
    $('talk').disabled = !info.hearing;
    if (!info.hearing) $('talk').title = 'Voice input needs Whisper weights in models/whisper';
    $('say').onsubmit = e => { e.preventDefault(); sound(); const i = $('sayText'); if (i.value.trim()) send({ text: i.value }); i.value = ''; };
  }
  const ready = build();

  const raycaster = new THREE.Raycaster();
  canvas.addEventListener('click', e => {                      // clicking the lamp's head is a pat
    if (!active) return;
    raycaster.setFromCamera(new THREE.Vector2(e.clientX / innerWidth * 2 - 1, -(e.clientY / innerHeight) * 2 + 1), camera);
    const heads = [...parts.values()].filter(p => p.link === 'head').flatMap(p => p.meshes);
    if (raycaster.intersectObjects(heads, false).length) event({ kind: 'head_pat' });
  });

  const hex = new THREE.Color();
  return {
    tab(name) {
      active = name === 'live' || name === 'studio';
      world.visible = ledGroup.visible = active;
      if (!active) { if (musicOut) halt(); playingN = 0; bubble.visible = false; webcam(false); mic(false); if (musicTimer) demoMusic(); }
      $('chat').hidden = !active;
      $('right').hidden = active;
      first = true;
    },
    update(sim) {
      if (!active || !sim.life) return;
      const s = state = sim.life;
      placeLeds(sim);
      player(s);
      s.rgb.forEach((c, i) => leds[i].material.color.copy(hex.set(c)).multiplyScalar(0.25 + 0.75 * Math.min(1, s.level)));
      setRoom(s.room);
      const at = mm(s.person.point);
      person.visible = s.person.walk > 0.01;
      face.position.copy(at);
      torso.position.set(at.x + 20, at.y - 205, at.z);
      mouth.scale.y = s.person.mood === 'sad' || s.person.mood === 'frustrated' ? -1 : 1;
      mouth.visible = true;
      for (const item of s.feed) {
        if (item.id <= lastId) continue;
        lastId = item.id;
        const line = el('li', { className: item.kind + (item.who === 'you' ? ' me' : '') }, el('b', { textContent: item.who + ' ' }), item.text);
        $('log').append(line);
        if (item.kind === 'speech' && !first) speak(item);
      }
      first = false;
      while ($('log').children.length > 60) $('log').firstChild.remove();
      if ($('log').lastId !== lastId) { $('log').lastId = lastId; $('log').scrollTop = 1e9; }
      $('brain').textContent = s.thinking ? s.brain + '…' : s.brain;
      if (!info) return;
      $('presence').textContent = `${s.person.present ? 'At the desk' : 'Away'} · watching: ${s.watching}${s.playing ? ' · doing: ' + s.playing : ''}`;
      $('wellbeing').textContent = `Clock ${s.clock} · sitting ${s.sit} min` + s.reminders.map(r => ` · "${r.text}" in ${r.in}s`).join('');
      $('guard').classList.toggle('on', s.guard);
      $('nowPlaying').textContent = s.player ? `Now: ${s.player.title}${audio && audio.state === 'running' ? '' : ' (turn sound on to hear it)'}` : 'Nothing playing';
      if ($('songs').dataset.v !== s.songs.join()) {
        $('songs').dataset.v = s.songs.join();
        $('songs').replaceChildren(...s.songs.map(n => button('♪ ' + n.replace(/\.\w+$/, ''), () => { sound(); send({ music: { play: n } }); })));
      }
      $('privacy').classList.toggle('on', s.privacy);
      $('character').value = s.character;
      for (const k of ['co2', 'pm25', 'temp', 'humidity']) {
        if (document.activeElement !== $('air_' + k)) $('air_' + k).value = s.air[k];
        $('airv_' + k).textContent = Math.round(s.air[k]);
      }
      const devices = JSON.stringify(s.devices);
      if ($('devices').dataset.v !== devices) {
        $('devices').dataset.v = devices;
        $('devices').replaceChildren(...Object.entries(s.devices).map(([name, d]) => {
          const key = 'on' in d ? 'on' : 'open' in d ? 'open' : null;
          const text = `${name.replaceAll('_', ' ')}: ${'temp' in d ? d.temp + ' °C' : d[key] ? key : key === 'on' ? 'off' : 'closed'}`;
          return el('button', { textContent: text, className: d[key] ? 'on' : '', disabled: name === 'front_door', onclick: () => act('home', { device: name, ...(key ? { [key]: !d[key] } : { temp: d.temp >= 24 ? 18 : d.temp + 1 }) }) });
        }));
        $('devices').className = 'wrap';
      }
      if ($('custom').dataset.v !== s.alerts.join()) {
        $('custom').dataset.v = s.alerts.join();
        $('custom').replaceChildren(...s.alerts.slice(5).map(k => button(k.replaceAll('_', ' '), () => event({ kind: k }))));
      }
      $('tasks').replaceChildren(...s.tasks.map(t => el('li', { textContent: `#${t.id} ${t.status}: ${t.text}` })));
      $('taught').textContent = `${s.taught} pose(s) captured`;
    },
    frame(now) { if (bubble.visible && now > bubbleUntil) bubble.visible = false; },
    light() { return state ? { rgb: state.rgb, level: state.level } : null; },
    ready,
  };
}
