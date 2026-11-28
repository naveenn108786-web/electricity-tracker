// 3D simulator engine: scene switching, appliance state, time of day with
// automatic schedules, live meter, and posting readings to /api/readings.
import * as THREE from "three";
import { OrbitControls } from "three/addons/OrbitControls.js";
import * as house from "./scenes/house.js";
import * as office from "./scenes/office.js";
import * as factory from "./scenes/factory.js";

const BUILDERS = { house, office, factory };
const POST_EVERY_MS = 5000;
const CSRF = document.querySelector('meta[name="csrf-token"]').content;
const $ = (id) => document.getElementById(id);

// ---------- Schedules and load profiles (rules described in app/scenes.py) ----------
const isDark = (h) => h >= 18 || h < 6.5;
const inOffice = (h) => h >= 9 && h < 18;
const inShift = (h) => h >= 6 && h < 22;
const SCHEDULES = {
  manual: null,
  always: () => true,
  dark: isDark,
  office: inOffice,
  shift: inShift,
  shift_lights: (h) => inShift(h) || isDark(h),
  night: (h) => !inShift(h),
};
const heat = (h) => Math.max(0, Math.cos(((h - 14) / 24) * Math.PI * 2)); // peaks 2 PM
const PROFILES = {
  ac: (h) => 0.6 + 0.6 * heat(h),
  fridge: (h) => 0.8 + 0.3 * heat(h),
  // Duty cycle: busy ~60% of the time, idling at 10% otherwise (changes every 3 sim minutes).
  duty: (h, simMin, seed) => ((Math.floor(simMin / 3) * 7919 + seed * 104729) % 10 < 6 ? 1 : 0.1),
};
function periodLabel(scene, h) {
  if (scene === "office") return inOffice(h) ? "Office hours (9–6)" : "After hours";
  if (scene === "factory") return h >= 6 && h < 14 ? "Shift A (6–2)" : h >= 14 && h < 22 ? "Shift B (2–10)" : "Off shift (charging)";
  return isDark(h) ? "Night" : h < 12 ? "Morning" : "Afternoon";
}

// ---------- State ----------
const state = {
  scenes: {},        // key -> {meta, built, appliances[]}
  active: null,
  hour: 18, simMinutes: 0,
  playing: true, speed: 60, auto: true,
  sessionKwh: 0,
  monthKwhAtStart: null, slabs: [],
  todayKwh: null, dailyLimit: null,
  lastSync: null, sending: false,
};
const activeScene = () => state.scenes[state.active];

// ---------- Renderer ----------
const stage = $("sim-stage");
const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
stage.prepend(renderer.domElement);

const world = new THREE.Scene();
world.fog = new THREE.Fog(0x0b1426, 60, 120);
const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 300);
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.maxPolarAngle = Math.PI / 2.15;
const ambient = new THREE.HemisphereLight(0xbfd4ff, 0x1d2a1a, 0.6);
world.add(ambient);
const sun = new THREE.DirectionalLight(0xffffff, 1.5);
sun.castShadow = true;
sun.shadow.mapSize.set(2048, 2048);
world.add(sun, sun.target);

// ---------- Appliances ----------
const drawFactor = (a) => (PROFILES[a.profile] ? PROFILES[a.profile](state.hour, state.simMinutes, a.seed) : 1);
const drawWatts = (a) => (a.on ? a.watts * drawFactor(a) : 0);

function setOn(a, on) {
  a.on = on;
  if (a.input) { a.input.checked = on; a.li.classList.toggle("on", on); }
  a.model.set(on);
}

function applySchedules(force = false) {
  if (!state.auto) return;
  for (const a of activeScene().appliances) {
    const rule = SCHEDULES[a.schedule];
    if (!rule) continue;
    const want = rule(state.hour);
    if (force || want !== a.lastAuto) setOn(a, want);  // only on changes, so manual flips stick
    a.lastAuto = want;
  }
}

function renderPanel() {
  const list = $("appliance-list");
  list.replaceChildren();
  for (const a of activeScene().appliances) {
    const li = document.createElement("li");
    li.className = "sim-item";
    li.innerHTML = `
      <div>
        <div class="name"></div>
        <div class="meta"><span class="room"></span> · <span class="rated"></span> · <span class="draw">0 W</span></div>
      </div>
      <label class="switch"><input type="checkbox"><span></span></label>`;
    li.querySelector(".name").textContent = a.name;
    if (a.schedule !== "manual") {
      const tag = document.createElement("span");
      tag.className = "auto-tag";
      tag.textContent = { always: "24/7", dark: "dusk", office: "9–6", shift: "shifts", shift_lights: "shifts + dark", night: "night" }[a.schedule];
      tag.title = "Switched automatically when Auto is on";
      li.querySelector(".name").appendChild(tag);
    }
    li.querySelector(".room").textContent = a.room;
    li.querySelector(".rated").textContent = a.watts >= 1000 ? `${a.watts / 1000} kW rated` : `${a.watts} W rated`;
    const input = li.querySelector("input");
    input.setAttribute("aria-label", `Turn ${a.name} on or off`);
    input.checked = a.on;
    li.classList.toggle("on", a.on);
    input.addEventListener("change", () => setOn(a, input.checked));
    Object.assign(a, { li, input, drawEl: li.querySelector(".draw") });
    list.appendChild(li);
  }
}

// ---------- Scenes ----------
async function api(path, options = {}) {
  const res = await fetch(path, {
    credentials: "same-origin",
    ...options,
    headers: { "Content-Type": "application/json", "X-CSRF-Token": CSRF, ...(options.headers || {}) },
  });
  let body = {};
  try { body = await res.json(); } catch { /* empty */ }
  return { ok: res.ok, status: res.status, body };
}

async function loadScene(key) {
  if (state.scenes[key]?.built) return state.scenes[key];
  // Creates (or reuses) this scene's appliances in the app's appliances table.
  const { ok, status, body } = await api(`/api/scenes/${key}/start`, { method: "POST" });
  if (!ok) throw new Error(status === 401 ? "Logged out. Log in again." : body.error || "Couldn't start scene.");
  const built = BUILDERS[key].build();
  built.root.visible = false;
  world.add(built.root);
  const appliances = body.appliances.map((a, i) => ({
    ...a, seed: i + 1, on: false, lastAuto: undefined, pendingKwh: 0, source: body.source,
    model: built.models[a.key] || { set() {}, animate() {} },
  }));
  appliances.forEach((a) => a.model.set(false));
  state.scenes[key] = { key, name: body.name, source: body.source, built, appliances, created: body.created };
  if (body.created) toast(`${body.created} ${body.name.toLowerCase()} appliance${body.created === 1 ? "" : "s"} added to your Appliances page.`, "success");
  return state.scenes[key];
}

async function switchScene(key) {
  if (key === state.active) return;
  document.querySelectorAll(".scene-tabs button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.scene === key)));
  setSync(`Loading ${key}…`);
  let scene;
  try { scene = await loadScene(key); } catch (e) { setSync(e.message, true); return; }
  if (state.active) state.scenes[state.active].built.root.visible = false;
  state.active = key;
  scene.built.root.visible = true;
  const v = scene.built.view;
  const scale = window.innerWidth < 720 ? 1.6 : 1;
  camera.position.set(...v.position.map((n) => n * scale));
  controls.target.set(...v.target);
  controls.minDistance = v.size * 0.6;
  controls.maxDistance = v.size * 4;
  Object.assign(sun.shadow.camera, { left: -v.size, right: v.size, top: v.size, bottom: -v.size, near: 1, far: v.size * 6 });
  sun.shadow.camera.updateProjectionMatrix();
  $("scene-source").textContent = scene.source;
  renderPanel();
  scene.appliances.forEach((a) => { a.lastAuto = undefined; });
  applySchedules(true);
  const url = new URL(location.href);
  url.searchParams.set("scene", key);
  history.replaceState(null, "", url);
  setSync(`${scene.name} ready. Readings are tagged “${scene.source}”.`);
}

// ---------- Picking ----------
const raycaster = new THREE.Raycaster();
const pointer = new THREE.Vector2();
const tooltip = $("tooltip");
let downAt = null;
function pick(ev) {
  const scene = activeScene();
  if (!scene) return null;
  const r = renderer.domElement.getBoundingClientRect();
  pointer.set(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1);
  raycaster.setFromCamera(pointer, camera);
  const hit = raycaster.intersectObjects(scene.built.clickable, false)[0];
  return hit ? scene.appliances.find((a) => a.key === hit.object.userData.applianceKey) : null;
}
const fmtW = (w) => (w >= 1000 ? `${(w / 1000).toFixed(2)} kW` : `${Math.round(w)} W`);
renderer.domElement.addEventListener("pointermove", (ev) => {
  const a = pick(ev);
  renderer.domElement.style.cursor = a ? "pointer" : "grab";
  if (!a) { tooltip.hidden = true; return; }
  const r = stage.getBoundingClientRect();
  tooltip.hidden = false;
  tooltip.textContent = `${a.name} · ${fmtW(a.on ? drawWatts(a) : a.watts)} · ${a.on ? "ON" : "off"} (click to switch)`;
  const x = Math.min(ev.clientX - r.left + 14, r.width - tooltip.offsetWidth - 8);
  tooltip.style.left = `${Math.max(8, x)}px`;
  tooltip.style.top = `${ev.clientY - r.top + 14}px`;
});
renderer.domElement.addEventListener("pointerleave", () => { tooltip.hidden = true; });
renderer.domElement.addEventListener("pointerdown", (ev) => { downAt = [ev.clientX, ev.clientY]; });
renderer.domElement.addEventListener("pointerup", (ev) => {
  if (!downAt || Math.hypot(ev.clientX - downAt[0], ev.clientY - downAt[1]) > 5) return;
  const a = pick(ev);
  if (a) setOn(a, !a.on);
});

// ---------- Controls ----------
const slider = $("t-slider"), playBtn = $("t-play");
slider.addEventListener("input", () => { state.hour = parseFloat(slider.value); });
playBtn.addEventListener("click", () => {
  state.playing = !state.playing;
  playBtn.textContent = state.playing ? "Pause" : "Play";
  playBtn.setAttribute("aria-label", state.playing ? "Pause time" : "Play time");
});
$("t-speed").addEventListener("change", (e) => { state.speed = parseFloat(e.target.value); });
document.querySelectorAll(".sim-presets button").forEach((b) => b.addEventListener("click", () => {
  state.hour = parseFloat(b.dataset.hour);
  slider.value = state.hour;
}));
$("auto").addEventListener("change", (e) => {
  state.auto = e.target.checked;
  if (state.auto) applySchedules(true);
});
$("all-off").addEventListener("click", () => {
  state.auto = false;
  $("auto").checked = false;
  activeScene()?.appliances.forEach((a) => setOn(a, false));
});
document.querySelectorAll(".scene-tabs button").forEach((b) => b.addEventListener("click", () => switchScene(b.dataset.scene)));

// ---------- Sky ----------
const NIGHT = new THREE.Color(0x0b1426), DAY = new THREE.Color(0x8ec5ff), DUSK = new THREE.Color(0xf08a5d);
function applySky(h) {
  const angle = ((h - 6) / 12) * Math.PI;   // sunrise 6 AM, sunset 6 PM
  const elevation = Math.sin(angle);
  const size = activeScene()?.built.view.size || 12;
  sun.position.set(Math.cos(angle) * size * 2, Math.max(elevation, 0.05) * size * 2, size * 0.7);
  const day = THREE.MathUtils.clamp(elevation * 1.6, 0, 1);
  const dusk = THREE.MathUtils.clamp(1 - Math.abs(elevation) * 4, 0, 1) * (elevation > -0.25 ? 1 : 0);
  const sky = NIGHT.clone().lerp(DAY, day).lerp(DUSK, dusk * 0.5);
  world.background = sky;
  world.fog.color.copy(sky);
  sun.intensity = 0.03 + 1.6 * day;
  sun.color.set(dusk > 0.3 ? 0xffb37a : 0xffffff);
  ambient.intensity = 0.12 + 0.6 * day;
}

// ---------- Meter ----------
function billFor(units) {
  let total = 0;
  for (const s of state.slabs) {
    if (units <= s.from_unit) break;
    total += ((s.to_unit === null ? units : Math.min(units, s.to_unit)) - s.from_unit) * s.rate;
  }
  return total;
}
function fmtClock(h) {
  const mins = Math.floor((h % 24) * 60);
  return `${String(Math.floor(mins / 60)).padStart(2, "0")}:${String(mins % 60).padStart(2, "0")}`;
}
function updateMeter() {
  const scene = activeScene();
  if (!scene) return;
  const watts = scene.appliances.reduce((sum, a) => sum + drawWatts(a), 0);
  $("m-kw").textContent = (watts / 1000).toFixed(watts >= 10000 ? 1 : 2);
  $("m-clock").textContent = fmtClock(state.hour);
  $("m-period").textContent = periodLabel(state.active, state.hour);
  $("m-kwh").textContent = state.sessionKwh.toFixed(3);
  if (state.monthKwhAtStart !== null) {
    $("m-cost").textContent = (billFor(state.monthKwhAtStart + state.sessionKwh) - billFor(state.monthKwhAtStart))
      .toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }
  for (const a of scene.appliances) if (a.drawEl) a.drawEl.textContent = fmtW(drawWatts(a));
}
function updateToday() {
  const el = $("m-today");
  if (state.todayKwh === null) return;
  el.textContent = state.dailyLimit ? `${state.todayKwh.toFixed(2)} / ${+state.dailyLimit.toFixed(2)} kWh` : `${state.todayKwh.toFixed(2)} kWh`;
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
  setTimeout(() => div.remove(), kind === "error" ? 20000 : 8000);
}

// ---------- Posting readings ----------
function applySummary(s) { state.todayKwh = s.today_kwh; state.dailyLimit = s.daily_limit_kwh; updateToday(); }
async function loadSummary() {
  const { ok, body } = await api("/api/summary");
  if (!ok) return;
  state.slabs = body.slabs;
  state.monthKwhAtStart = body.month_kwh;
  applySummary(body);
}
const allAppliances = () => Object.values(state.scenes).flatMap((s) => s.appliances);
function takeReadings() {
  const out = [];
  for (const a of allAppliances()) {
    const kwh = Math.floor(a.pendingKwh * 1000) / 1000;   // whole 0.001 kWh steps
    if (kwh >= 0.001) {
      a.pendingKwh -= kwh;
      out.push({ reading: { appliance: a.name, room: a.room, kwh: Number(kwh.toFixed(3)), source: a.source }, a });
    }
  }
  return out;
}
async function flush(keepalive = false) {
  if (state.sending) return;
  const taken = takeReadings();
  if (!taken.length) {
    if (state.lastSync) setSync(`Synced ${Math.round((Date.now() - state.lastSync) / 1000)} s ago`);
    return;
  }
  state.sending = true;
  const putBack = () => taken.forEach(({ reading, a }) => { a.pendingKwh += reading.kwh; });
  try {
    for (let i = 0; i < taken.length; i += 50) {   // API takes up to 50 per request
      const chunk = taken.slice(i, i + 50);
      const { ok, status, body } = await api("/api/readings", {
        method: "POST", keepalive, body: JSON.stringify({ readings: chunk.map((c) => c.reading) }),
      });
      if (ok) {
        state.lastSync = Date.now();
        setSync(`Sent ${body.saved} reading${body.saved === 1 ? "" : "s"} (${body.total_kwh.toFixed(3)} kWh)`);
        applySummary(body);
        (body.alerts || []).forEach((m) => toast(m));
      } else if (status === 401) {
        taken.slice(i).forEach(({ reading, a }) => { a.pendingKwh += reading.kwh; });
        setSync("Logged out. Log in again to save readings.", true);
        return;
      } else {
        setSync(`Server refused readings: ${(body.details || [body.error]).join(" ")}`, true);
      }
    }
  } catch {
    putBack();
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
  if (!w || !h) return;
  renderer.setSize(w, h, false);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
}
new ResizeObserver(resize).observe(stage);
resize();

const clock = new THREE.Clock();
let meterTimer = 0;
function frame() {
  const dt = Math.min(clock.getDelta(), 0.25);
  const t = clock.elapsedTime;
  const scene = activeScene();
  if (scene && state.playing) {
    const simHours = (dt * state.speed) / 3600;
    for (const a of scene.appliances) {
      const kwh = (drawWatts(a) / 1000) * simHours;
      a.pendingKwh += kwh;
      state.sessionKwh += kwh;
    }
    state.simMinutes += simHours * 60;
    state.hour = (state.hour + simHours) % 24;
    slider.value = state.hour;
  }
  if (scene) {
    applySchedules();
    for (const a of scene.appliances) a.model.animate(t, a.on, dt, drawFactor(a));
  }
  applySky(state.hour);
  controls.update();
  renderer.render(world, camera);
  meterTimer += dt;
  if (meterTimer > 0.2) { updateMeter(); meterTimer = 0; }
  requestAnimationFrame(frame);
}

loadSummary();
const wanted = new URLSearchParams(location.search).get("scene");
switchScene(BUILDERS[wanted] ? wanted : "house");
frame();
