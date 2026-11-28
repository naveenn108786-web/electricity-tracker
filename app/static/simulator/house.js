// 3D house simulator: low-poly house, clickable appliances, time-of-day,
// live meter, and readings posted to /api/readings every few seconds.
import * as THREE from "three";
import { OrbitControls } from "three/addons/OrbitControls.js";

const POST_EVERY_MS = 5000;
const CSRF = document.querySelector('meta[name="csrf-token"]').content;

// ---------- Appliances ----------
// heat(h) is 0..1, peaking at 2 PM: the AC and fridge work harder when it's hot.
const heat = (h) => Math.max(0, Math.cos(((h - 14) / 24) * Math.PI * 2));
const APPLIANCES = [
  { id: "ac", name: "Air conditioner", room: "Bedroom", watts: 1500, profile: (h) => 0.6 + 0.6 * heat(h) },
  { id: "bedlight", name: "Bedroom light", room: "Bedroom", watts: 40 },
  { id: "tv", name: "TV", room: "Living room", watts: 100 },
  { id: "fan", name: "Fan", room: "Living room", watts: 75 },
  { id: "lights", name: "Lights", room: "Living room", watts: 60 },
  { id: "fridge", name: "Refrigerator", room: "Kitchen", watts: 150, on: true, profile: (h) => 0.8 + 0.3 * heat(h) },
  { id: "microwave", name: "Microwave", room: "Kitchen", watts: 1200 },
  { id: "geyser", name: "Geyser", room: "Bathroom", watts: 2000 },
  { id: "washer", name: "Washing machine", room: "Utility", watts: 500 },
];
const byId = Object.fromEntries(APPLIANCES.map((a) => [a.id, a]));
for (const a of APPLIANCES) {
  a.on = !!a.on;
  a.pendingKwh = 0; // energy not yet sent to the server
  a.profile = a.profile || (() => 1);
}
const drawWatts = (a, hour) => (a.on ? a.watts * a.profile(hour) : 0);

// ---------- State ----------
const state = {
  hour: 18,
  playing: true,
  speed: 60,
  sessionKwh: 0,
  monthKwhAtStart: null,
  slabs: [],
  todayKwh: null,
  dailyLimit: null,
  lastSync: null,
  sending: false,
};

// ---------- Renderer / scene ----------
const stage = document.getElementById("sim-stage");
const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
stage.prepend(renderer.domElement);

const scene = new THREE.Scene();
scene.fog = new THREE.Fog(0x0b1426, 40, 80);
const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 200);
camera.position.set(11, 14, 15);
const controls = new OrbitControls(camera, renderer.domElement);
controls.target.set(0, 0.5, 0);
controls.enableDamping = true;
controls.maxPolarAngle = Math.PI / 2.15;
controls.minDistance = 8;
controls.maxDistance = 40;

const ambient = new THREE.HemisphereLight(0xbfd4ff, 0x1d2a1a, 0.6);
scene.add(ambient);
const sun = new THREE.DirectionalLight(0xffffff, 1.5);
sun.castShadow = true;
sun.shadow.mapSize.set(1024, 1024);
Object.assign(sun.shadow.camera, { left: -12, right: 12, top: 12, bottom: -12, near: 1, far: 60 });
scene.add(sun);
scene.add(sun.target);

const mat = (color, extra = {}) => new THREE.MeshStandardMaterial({ color, flatShading: true, roughness: 0.85, ...extra });
function box(w, h, d, color, x, y, z, parent = scene) {
  const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), typeof color === "number" ? mat(color) : color);
  m.position.set(x, y, z);
  m.castShadow = true;
  m.receiveShadow = true;
  parent.add(m);
  return m;
}

// Ground
const ground = new THREE.Mesh(new THREE.CircleGeometry(40, 24), mat(0x2f5d3a));
ground.rotation.x = -Math.PI / 2;
ground.position.y = -0.01;
ground.receiveShadow = true;
scene.add(ground);

// ---------- House (12 x 9, x: -6..6, z: -4.5..4.5) ----------
const WALL = 0xe8e2d6;
const TALL = 2.4, LOW = 1.0, T = 0.15;
const floors = [
  // [x1, x2, z1, z2, color]  rooms
  [-6, 1, 0, 4.5, 0xb08968],      // living room
  [-6, 1, -4.5, 0, 0x9c6644],     // bedroom
  [1, 6, -4.5, 0.5, 0xd6d3c4],    // kitchen
  [1, 3.5, 0.5, 4.5, 0x9fc5d1],   // bathroom
  [3.5, 6, 0.5, 4.5, 0xbdb7a8],   // utility
];
for (const [x1, x2, z1, z2, c] of floors) box(x2 - x1, 0.1, z2 - z1, c, (x1 + x2) / 2, 0.05, (z1 + z2) / 2);

function wallX(x1, x2, z, h) { box(x2 - x1, h, T, WALL, (x1 + x2) / 2, h / 2, z); }
function wallZ(z1, z2, x, h) { box(T, h, z2 - z1, WALL, x, h / 2, (z1 + z2) / 2); }
// outer walls: back (north) and left (west) tall, front and right low so you can see in
wallX(-6, 6, -4.5, TALL);
wallZ(-4.5, 4.5, -6, TALL);
wallX(-6, -1.5, 4.5, LOW); wallX(0.5, 6, 4.5, LOW);         // front, with a door gap
wallZ(-4.5, 4.5, 6, LOW);
// inner walls (low), with door gaps
wallZ(-4.5, -2.6, 1, LOW); wallZ(-1.4, 2.2, 1, LOW); wallZ(3.2, 4.5, 1, LOW);
wallX(-6, -3.5, 0, LOW); wallX(-2.3, 1, 0, LOW);
wallX(1, 2.2, 0.5, LOW); wallX(3.0, 6, 0.5, LOW);
wallZ(0.5, 2.6, 3.5, LOW); wallZ(3.6, 4.5, 3.5, LOW);

// furniture (not clickable)
box(2.0, 0.5, 2.6, 0x5e7ba8, -4.6, 0.3, -2.6);           // bed
box(2.0, 0.25, 0.6, 0xf1f1f1, -4.6, 0.65, -3.6);         // pillow
box(2.6, 0.6, 0.9, 0x6b705c, -3.2, 0.35, 3.6);           // sofa
box(2.6, 0.5, 0.25, 0x6b705c, -3.2, 0.8, 4.05);          // sofa back
box(1.2, 0.4, 0.7, 0x8d6748, -3.2, 0.25, 2.2);           // coffee table
box(4.2, 0.9, 0.7, 0x7f7f7f, 3.6, 0.5, -4.1);            // kitchen counter
box(1.0, 0.5, 1.6, 0xffffff, 2.2, 0.3, 3.4);             // bathtub
box(1.2, 1.4, 0.4, 0x5c4033, -5.6, 0.75, 1.6);           // TV cabinet back

// ---------- Appliance models ----------
const clickable = [];
function register(a, group, onState, animate) {
  group.traverse((o) => { if (o.isMesh) { o.userData.applianceId = a.id; clickable.push(o); } });
  a.group = group;
  a.onState = onState;
  a.animate = animate || (() => {});
  scene.add(group);
}
function glowMat(color) { return mat(color, { emissive: 0x000000, emissiveIntensity: 1 }); }
function setGlow(m, on, color) { m.material.emissive.setHex(on ? color : 0x000000); }

// Air conditioner: wall unit + airflow vanes
{
  const a = byId.ac, g = new THREE.Group();
  const body = box(1.4, 0.45, 0.35, 0xf5f5f5, 0, 0, 0, g);
  const strip = box(1.2, 0.06, 0.02, glowMat(0x333333), 0, -0.12, 0.18, g);
  const flow = new THREE.Mesh(new THREE.PlaneGeometry(1.2, 1.2),
    new THREE.MeshBasicMaterial({ color: 0x9be7ff, transparent: true, opacity: 0, side: THREE.DoubleSide }));
  flow.position.set(0, -0.7, 0.6); flow.rotation.x = -Math.PI / 3; g.add(flow);
  g.position.set(-3.2, 2.0, -4.25);
  register(a, g, (on) => { setGlow(strip, on, 0x38bdf8); }, (t, on) => {
    flow.material.opacity = on ? 0.15 + 0.1 * Math.sin(t * 4) : 0;
  });
  void body;
}
// Lamps (bedroom light, living room lights): bulb + point light
function lamp(a, x, z, color) {
  const g = new THREE.Group();
  box(0.08, 0.5, 0.08, 0x444444, 0, 0.25, 0, g);
  const bulb = new THREE.Mesh(new THREE.SphereGeometry(0.22, 8, 6), glowMat(0xdddddd));
  bulb.position.y = -0.05; g.add(bulb);
  const light = new THREE.PointLight(color, 0, 9, 1.5);
  light.position.y = -0.2; g.add(light);
  g.position.set(x, 2.1, z);
  register(a, g, (on) => { setGlow(bulb, on, color); light.intensity = on ? 6 : 0; });
}
lamp(byId.bedlight, -3.5, -2.0, 0xffd27a);
lamp(byId.lights, -4.0, 2.4, 0xfff1c1);
// TV
{
  const a = byId.tv, g = new THREE.Group();
  box(0.12, 0.9, 1.6, 0x111111, 0, 0, 0, g);
  const screen = box(0.02, 0.78, 1.45, glowMat(0x050505), 0.07, 0, 0, g);
  g.position.set(-5.3, 1.25, 1.6);
  register(a, g, () => {}, (t, on) => {
    if (!on) { setGlow(screen, false); return; }
    const hue = (t * 0.05) % 1;
    screen.material.emissive.setHSL(hue, 0.6, 0.45);
  });
}
// Ceiling fan
{
  const a = byId.fan, g = new THREE.Group();
  box(0.06, 0.4, 0.06, 0x444444, 0, 0.2, 0, g);
  const hub = new THREE.Mesh(new THREE.CylinderGeometry(0.15, 0.15, 0.12, 8), mat(0x8b8b8b)); g.add(hub);
  const blades = new THREE.Group();
  for (let i = 0; i < 3; i++) {
    const b = box(1.1, 0.03, 0.22, 0x6d4c41, 0.6, 0, 0, blades);
    void b;
    const holder = new THREE.Group(); holder.rotation.y = (i * Math.PI * 2) / 3; holder.add(blades.children[blades.children.length - 1]);
    blades.add(holder);
  }
  g.add(blades);
  g.position.set(-1.4, 2.2, 3.0);
  let speed = 0;
  register(a, g, () => {}, (t, on, dt) => {
    speed += ((on ? 9 : 0) - speed) * Math.min(1, dt * 1.5);
    blades.rotation.y += speed * dt;
  });
}
// Refrigerator
{
  const a = byId.fridge, g = new THREE.Group();
  box(0.9, 1.9, 0.75, 0xd9dde3, 0, 0.95, 0, g);
  box(0.04, 0.5, 0.05, 0x777777, 0.3, 1.3, 0.4, g);
  const led = box(0.1, 0.06, 0.02, glowMat(0x222222), -0.25, 1.75, 0.38, g);
  g.position.set(5.4, 0.1, -3.9);
  register(a, g, (on) => setGlow(led, on, 0x22c55e));
}
// Microwave
{
  const a = byId.microwave, g = new THREE.Group();
  box(0.8, 0.45, 0.5, 0x2b2b2b, 0, 0, 0, g);
  const win = box(0.5, 0.3, 0.02, glowMat(0x111111), -0.08, 0, 0.26, g);
  g.position.set(2.4, 1.18, -4.05);
  register(a, g, () => {}, (t, on) => {
    if (!on) { setGlow(win, false); return; }
    win.material.emissive.setRGB(1, 0.55 + 0.1 * Math.sin(t * 6), 0.15);
  });
}
// Geyser
{
  const a = byId.geyser, g = new THREE.Group();
  const tank = new THREE.Mesh(new THREE.CylinderGeometry(0.35, 0.35, 1.0, 10), mat(0xf0f0f0));
  tank.castShadow = true; g.add(tank);
  const led = box(0.08, 0.08, 0.04, glowMat(0x222222), 0, 0.2, 0.35, g);
  g.position.set(2.3, 1.7, 4.0);
  register(a, g, (on) => setGlow(led, on, 0xef4444));
}
// Washing machine with spinning drum
{
  const a = byId.washer, g = new THREE.Group();
  box(0.85, 0.95, 0.75, 0xf2f2f2, 0, 0.475, 0, g);
  const drum = new THREE.Mesh(new THREE.CylinderGeometry(0.28, 0.28, 0.04, 10), mat(0x5aa9e6, { transparent: true, opacity: 0.85 }));
  drum.rotation.x = Math.PI / 2; drum.position.set(0, 0.5, 0.39);
  const spoke = box(0.5, 0.06, 0.02, 0x2e5e86, 0, 0, 0, drum);
  spoke.rotation.z = 0; spoke.position.set(0, 0.03, 0); spoke.rotation.x = Math.PI / 2;
  g.add(drum);
  g.position.set(4.8, 0.1, 3.9);
  g.rotation.y = Math.PI;
  register(a, g, () => {}, (t, on, dt) => { if (on) drum.rotation.y += dt * 8; });
}

// ---------- Side panel ----------
const list = document.getElementById("appliance-list");
for (const a of APPLIANCES) {
  const li = document.createElement("li");
  li.className = "sim-item";
  li.innerHTML = `
    <div>
      <div class="name"></div>
      <div class="meta"><span class="room"></span> · ${a.watts} W rated · <span class="draw">0 W</span></div>
    </div>
    <label class="switch"><input type="checkbox" aria-label="Turn ${a.name} on or off"><span></span></label>`;
  li.querySelector(".name").textContent = a.name;
  li.querySelector(".room").textContent = a.room;
  const input = li.querySelector("input");
  input.addEventListener("change", () => setOn(a, input.checked));
  a.li = li; a.input = input; a.drawEl = li.querySelector(".draw");
  list.appendChild(li);
}
function setOn(a, on) {
  a.on = on;
  a.input.checked = on;
  a.li.classList.toggle("on", on);
  a.onState(on);
}
APPLIANCES.forEach((a) => setOn(a, a.on));
document.getElementById("all-off").addEventListener("click", () => APPLIANCES.forEach((a) => setOn(a, false)));

// ---------- Picking: hover tooltip + click to toggle ----------
const raycaster = new THREE.Raycaster();
const pointer = new THREE.Vector2();
const tooltip = document.getElementById("tooltip");
let downAt = null;
function pick(ev) {
  const r = renderer.domElement.getBoundingClientRect();
  pointer.set(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1);
  raycaster.setFromCamera(pointer, camera);
  const hit = raycaster.intersectObjects(clickable, false)[0];
  return hit ? byId[hit.object.userData.applianceId] : null;
}
renderer.domElement.addEventListener("pointermove", (ev) => {
  const a = pick(ev);
  renderer.domElement.style.cursor = a ? "pointer" : "grab";
  if (!a) { tooltip.hidden = true; return; }
  const r = stage.getBoundingClientRect();
  tooltip.hidden = false;
  tooltip.textContent = `${a.name} · ${Math.round(drawWatts(a, state.hour)) || a.watts} W · ${a.on ? "ON" : "off"} (click to switch)`;
  const x = Math.min(ev.clientX - r.left + 14, r.width - tooltip.offsetWidth - 8);
  tooltip.style.left = `${Math.max(8, x)}px`;
  tooltip.style.top = `${ev.clientY - r.top + 14}px`;
});
renderer.domElement.addEventListener("pointerleave", () => { tooltip.hidden = true; });
renderer.domElement.addEventListener("pointerdown", (ev) => { downAt = [ev.clientX, ev.clientY]; });
renderer.domElement.addEventListener("pointerup", (ev) => {
  if (!downAt || Math.hypot(ev.clientX - downAt[0], ev.clientY - downAt[1]) > 5) return; // it was a drag
  const a = pick(ev);
  if (a) setOn(a, !a.on);
});

// ---------- Time of day ----------
const slider = document.getElementById("t-slider");
const playBtn = document.getElementById("t-play");
const speedSel = document.getElementById("t-speed");
slider.addEventListener("input", () => { state.hour = parseFloat(slider.value); });
playBtn.addEventListener("click", () => {
  state.playing = !state.playing;
  playBtn.textContent = state.playing ? "Pause" : "Play";
  playBtn.setAttribute("aria-label", state.playing ? "Pause time" : "Play time");
});
speedSel.addEventListener("change", () => { state.speed = parseFloat(speedSel.value); });

const NIGHT = new THREE.Color(0x0b1426), DAY = new THREE.Color(0x8ec5ff), DUSK = new THREE.Color(0xf08a5d);
function applyTimeOfDay(h) {
  const angle = ((h - 6) / 12) * Math.PI;             // 6 AM sunrise, 6 PM sunset
  const elevation = Math.sin(angle);                    // >0 in daytime
  sun.position.set(Math.cos(angle) * 20, Math.max(elevation, 0.05) * 20, 8);
  const day = THREE.MathUtils.clamp(elevation * 1.6, 0, 1);
  const dusk = THREE.MathUtils.clamp(1 - Math.abs(elevation) * 4, 0, 1) * (elevation > -0.25 ? 1 : 0);
  const sky = NIGHT.clone().lerp(DAY, day).lerp(DUSK, dusk * 0.5);
  scene.background = sky;
  scene.fog.color.copy(sky);
  sun.intensity = 0.03 + 1.6 * day;
  sun.color.set(dusk > 0.3 ? 0xffb37a : 0xffffff);
  ambient.intensity = 0.12 + 0.6 * day;
}

// ---------- Meter ----------
const $ = (id) => document.getElementById(id);
function billFor(units) {
  let total = 0;
  for (const s of state.slabs) {
    if (units <= s.from_unit) break;
    const top = s.to_unit === null ? units : Math.min(units, s.to_unit);
    total += (top - s.from_unit) * s.rate;
  }
  return total;
}
function fmtClock(h) {
  const mins = Math.floor((h % 24) * 60);
  return `${String(Math.floor(mins / 60)).padStart(2, "0")}:${String(mins % 60).padStart(2, "0")}`;
}
function updateMeter() {
  const watts = APPLIANCES.reduce((sum, a) => sum + drawWatts(a, state.hour), 0);
  $("m-watts").textContent = Math.round(watts).toLocaleString("en-IN");
  $("m-clock").textContent = fmtClock(state.hour);
  $("m-kwh").textContent = state.sessionKwh.toFixed(3);
  if (state.monthKwhAtStart !== null) {
    const cost = billFor(state.monthKwhAtStart + state.sessionKwh) - billFor(state.monthKwhAtStart);
    $("m-cost").textContent = cost.toFixed(2);
  }
  for (const a of APPLIANCES) a.drawEl.textContent = `${Math.round(drawWatts(a, state.hour))} W`;
}
function updateToday() {
  const el = $("m-today");
  if (state.todayKwh === null) return;
  el.textContent = state.dailyLimit
    ? `${state.todayKwh.toFixed(2)} / ${+state.dailyLimit.toFixed(2)} kWh`
    : `${state.todayKwh.toFixed(2)} kWh`;
  el.classList.remove("amber", "red");
  if (state.dailyLimit) {
    if (state.todayKwh > state.dailyLimit) el.classList.add("red");
    else if (state.todayKwh >= state.dailyLimit * 0.8) el.classList.add("amber");
  }
}
function setSync(text, error = false) {
  const el = $("m-sync");
  el.textContent = text;
  el.classList.toggle("error", error);
}
function toast(message, kind = "error") {
  const div = document.createElement("div");
  div.className = `flash flash-${kind}`;
  div.textContent = message;
  div.title = "Click to close";
  div.style.cursor = "pointer";
  div.addEventListener("click", () => div.remove());
  $("toasts").appendChild(div);
  setTimeout(() => div.remove(), 20000);
}

// ---------- Server ----------
async function api(path, options = {}) {
  const res = await fetch(path, {
    credentials: "same-origin",
    ...options,
    headers: { "Content-Type": "application/json", "X-CSRF-Token": CSRF, ...(options.headers || {}) },
  });
  let body = {};
  try { body = await res.json(); } catch { /* empty body */ }
  return { ok: res.ok, status: res.status, body };
}
function applySummary(s) {
  state.todayKwh = s.today_kwh;
  state.dailyLimit = s.daily_limit_kwh;
  updateToday();
}
async function loadSummary() {
  const { ok, status, body } = await api("/api/summary");
  if (!ok) { setSync(status === 401 ? "Logged out. Log in again to save readings." : "Couldn't load tariff.", true); return; }
  state.slabs = body.slabs;
  state.monthKwhAtStart = body.month_kwh;
  applySummary(body);
  setSync("Ready. Turn something on.");
}

// Take whole 0.001 kWh steps out of each appliance's pending energy.
function takeReadings() {
  const readings = [];
  for (const a of APPLIANCES) {
    const kwh = Math.floor(a.pendingKwh * 1000) / 1000;
    if (kwh >= 0.001) {
      a.pendingKwh -= kwh;
      readings.push({ appliance: a.name, room: a.room, kwh: Number(kwh.toFixed(3)), source: "3d" });
    }
  }
  return readings;
}
function putBack(readings) {
  for (const r of readings) APPLIANCES.find((a) => a.name === r.appliance).pendingKwh += r.kwh;
}
async function flush(keepalive = false) {
  if (state.sending) return;
  const readings = takeReadings();
  if (!readings.length) {
    if (state.lastSync) setSync(`Synced ${Math.round((Date.now() - state.lastSync) / 1000)} s ago`);
    return;
  }
  state.sending = true;
  try {
    const { ok, status, body } = await api("/api/readings", {
      method: "POST", body: JSON.stringify({ readings }), keepalive,
    });
    if (ok) {
      state.lastSync = Date.now();
      setSync(`Sent ${body.saved} reading${body.saved === 1 ? "" : "s"} (${body.total_kwh.toFixed(3)} kWh)`);
      applySummary(body);
      (body.alerts || []).forEach((m) => toast(m));
    } else if (status === 401) {
      putBack(readings);
      setSync("Logged out. Log in again to save readings.", true);
    } else {
      // 4xx validation problems won't fix themselves: drop them, show why.
      setSync(`Server refused readings: ${(body.details || [body.error]).join(" ")}`, true);
    }
  } catch {
    putBack(readings);
    setSync("Offline. Will retry…", true);
  } finally {
    state.sending = false;
  }
}
setInterval(flush, POST_EVERY_MS);
window.addEventListener("pagehide", () => flush(true));

// ---------- Loop ----------
function resize() {
  const w = stage.clientWidth, h = stage.clientHeight;
  renderer.setSize(w, h, false);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
}
new ResizeObserver(resize).observe(stage);
resize();
if (window.innerWidth < 720) camera.position.multiplyScalar(1.6); // phones: start further out

const clock = new THREE.Clock();
let meterTimer = 0;
function frame() {
  const dt = Math.min(clock.getDelta(), 0.25);
  const t = clock.elapsedTime;
  if (state.playing) {
    const simHours = (dt * state.speed) / 3600;
    for (const a of APPLIANCES) {
      const kwh = (drawWatts(a, state.hour) / 1000) * simHours;
      a.pendingKwh += kwh;
      state.sessionKwh += kwh;
    }
    state.hour = (state.hour + simHours) % 24;
    slider.value = state.hour;
  }
  applyTimeOfDay(state.hour);
  for (const a of APPLIANCES) a.animate(t, a.on, dt);
  controls.update();
  renderer.render(scene, camera);
  meterTimer += dt;
  if (meterTimer > 0.2) { updateMeter(); meterTimer = 0; }
  requestAnimationFrame(frame);
}
loadSummary();
updateMeter();
frame();
