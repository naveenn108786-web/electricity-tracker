// Small helpers shared by the scene builders (low-poly, flat shaded).
import * as THREE from "three";

export const mat = (color, extra = {}) =>
  new THREE.MeshStandardMaterial({ color, flatShading: true, roughness: 0.85, ...extra });

export const glowMat = (color = 0x222222) => mat(color, { emissive: 0x000000, emissiveIntensity: 1 });

export function setGlow(mesh, on, color) {
  mesh.material.emissive.setHex(on ? color : 0x000000);
}

export function box(parent, w, h, d, color, x, y, z) {
  const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), typeof color === "number" ? mat(color) : color);
  m.position.set(x, y, z);
  m.castShadow = true;
  m.receiveShadow = true;
  parent.add(m);
  return m;
}

export function cyl(parent, rTop, rBottom, h, color, x, y, z, segments = 10) {
  const m = new THREE.Mesh(new THREE.CylinderGeometry(rTop, rBottom, h, segments),
    typeof color === "number" ? mat(color) : color);
  m.position.set(x, y, z);
  m.castShadow = true;
  m.receiveShadow = true;
  parent.add(m);
  return m;
}

export function ground(parent, radius, color = 0x2f5d3a) {
  const g = new THREE.Mesh(new THREE.CircleGeometry(radius, 24), mat(color));
  g.rotation.x = -Math.PI / 2;
  g.position.y = -0.01;
  g.receiveShadow = true;
  parent.add(g);
}

// Walls along x (fixed z) or along z (fixed x).
export function walls(parent, color, thickness = 0.15) {
  return {
    x: (x1, x2, z, h) => box(parent, x2 - x1, h, thickness, color, (x1 + x2) / 2, h / 2, z),
    z: (z1, z2, x, h) => box(parent, thickness, h, z2 - z1, color, x, h / 2, (z1 + z2) / 2),
  };
}

// A lamp: bulb that glows + point light. Returns {group, set(on)}.
export function lamp(parent, x, y, z, color, { radius = 0.22, range = 9, intensity = 6, cord = 0.5 } = {}) {
  const g = new THREE.Group();
  if (cord) box(g, 0.06, cord, 0.06, 0x444444, 0, cord / 2, 0);
  const bulb = new THREE.Mesh(new THREE.SphereGeometry(radius, 8, 6), glowMat(0xdddddd));
  bulb.position.y = -0.05;
  g.add(bulb);
  const light = new THREE.PointLight(color, 0, range, 1.5);
  light.position.y = -0.25;
  g.add(light);
  g.position.set(x, y, z);
  parent.add(g);
  return {
    group: g,
    set(on) { setGlow(bulb, on, color); light.intensity = on ? intensity : 0; },
  };
}

// Spinning blades (ceiling fan / exhaust fan). axis: "y" (ceiling) or "z" (wall).
export function blades(parent, count, length, width, color, axis = "y") {
  const rotor = new THREE.Group();
  for (let i = 0; i < count; i++) {
    const holder = new THREE.Group();
    holder.rotation.y = (i * Math.PI * 2) / count;
    box(holder, length, 0.03, width, color, length / 2 + 0.1, 0, 0);
    rotor.add(holder);
  }
  const wrap = new THREE.Group();
  wrap.add(rotor);
  if (axis === "z") wrap.rotation.x = Math.PI / 2;
  parent.add(wrap);
  let speed = 0;
  return {
    group: wrap,
    animate(dt, on, max = 9) {
      speed += ((on ? max : 0) - speed) * Math.min(1, dt * 1.5);
      rotor.rotation.y += speed * dt;
    },
  };
}

// Wall-mounted AC unit with an airflow sheet. Returns {group, set, animate}.
export function acUnit(parent, x, y, z, rotY = 0, width = 1.4) {
  const g = new THREE.Group();
  box(g, width, 0.45, 0.35, 0xf5f5f5, 0, 0, 0);
  const strip = box(g, width - 0.2, 0.06, 0.02, glowMat(), 0, -0.12, 0.18);
  const flow = new THREE.Mesh(new THREE.PlaneGeometry(width - 0.2, 1.2),
    new THREE.MeshBasicMaterial({ color: 0x9be7ff, transparent: true, opacity: 0, side: THREE.DoubleSide, depthWrite: false }));
  flow.position.set(0, -0.7, 0.6);
  flow.rotation.x = -Math.PI / 3;
  g.add(flow);
  g.position.set(x, y, z);
  g.rotation.y = rotY;
  parent.add(g);
  return {
    group: g,
    set(on) { setGlow(strip, on, 0x38bdf8); },
    animate(t, on) { flow.material.opacity = on ? 0.15 + 0.1 * Math.sin(t * 4) : 0; },
  };
}

// Register an appliance model: every mesh in `group` becomes clickable.
export function model(models, clickable, key, group, { set = () => {}, animate = () => {} } = {}) {
  group.traverse((o) => { if (o.isMesh) { o.userData.applianceKey = key; clickable.push(o); } });
  models[key] = { set, animate };
}
