// Office: open-plan floor (16 x 10) with two desk rows, ceiling lights,
// two AC units, a print corner, server room, pantry and a glass lift.
import * as THREE from "three";
import { acUnit, box, cyl, glowMat, ground, lamp, mat, model, setGlow, walls } from "../kit.js";

export function build() {
  const root = new THREE.Group();
  const models = {}, clickable = [];
  ground(root, 50, 0x3b4a3f);

  box(root, 16, 0.1, 10, 0x5b6470, 0, 0.05, 0);                 // carpet
  box(root, 3, 0.11, 3.5, 0x9aa3ad, 6.5, 0.06, 3.25);           // server room floor
  box(root, 3, 0.11, 3, 0xc9b79c, 6.5, 0.06, -3.5);             // pantry floor
  const W = walls(root, 0xdfe4ea), TALL = 2.8, LOW = 0.9;
  W.x(-8, 8, -5, TALL); W.z(-5, 5, -8, TALL);
  W.x(-8, 8, 5, LOW); W.z(-5, -1.5, 8, LOW); W.z(0.5, 5, 8, LOW);
  W.z(1.5, 5, 5, LOW); W.x(5, 6, 1.5, LOW); W.x(7, 8, 1.5, LOW);   // server room
  W.z(-5, -2, 5, LOW);                                             // pantry

  // Desk rows: 4 desks each, monitor + tower per desk.
  function deskRow(key, z) {
    const g = new THREE.Group();
    const screens = [];
    for (let i = 0; i < 4; i++) {
      const x = -6 + i * 2.6;
      box(g, 2.2, 0.08, 1.0, 0xc8a27a, x, 0.76, z);
      box(g, 0.08, 0.72, 0.9, 0x555555, x - 1.0, 0.38, z);
      box(g, 0.08, 0.72, 0.9, 0x555555, x + 1.0, 0.38, z);
      box(g, 0.7, 0.45, 0.05, 0x1a1a1a, x, 1.12, z - 0.3);
      screens.push(box(g, 0.62, 0.37, 0.02, glowMat(0x050505), x, 1.12, z - 0.27));
      box(g, 0.08, 0.2, 0.08, 0x333333, x, 0.88, z - 0.3);
      box(g, 0.22, 0.45, 0.45, 0x2a2a2a, x + 0.75, 1.03, z - 0.1);
      box(g, 0.5, 0.08, 0.5, 0x2f3b4c, x, 0.5, z + 0.75);          // chair seat
      box(g, 0.5, 0.55, 0.08, 0x2f3b4c, x, 0.8, z + 1.0);          // chair back
    }
    root.add(g);
    model(models, clickable, key, g, {
      animate(t, on) {
        screens.forEach((s, i) => {
          if (!on) return setGlow(s, false);
          s.material.emissive.setHSL(0.55 + 0.05 * Math.sin(t * 0.7 + i), 0.5, 0.5);
        });
      },
    });
  }
  deskRow("pcs_a", -2.0);
  deskRow("pcs_b", 1.6);

  // Ceiling light panels + two lamps for actual light.
  {
    const g = new THREE.Group();
    const panels = [];
    for (const x of [-5.5, -1.5, 2.5]) for (const z of [-2.2, 1.6]) {
      panels.push(box(g, 1.6, 0.06, 0.6, glowMat(0xbbbbbb), x, 2.75, z));
    }
    const a = lamp(g, -4, 2.6, 0, 0xf4f8ff, { cord: 0, radius: 0.01, range: 14, intensity: 10 });
    const b = lamp(g, 1.5, 2.6, 0, 0xf4f8ff, { cord: 0, radius: 0.01, range: 14, intensity: 10 });
    root.add(g);
    model(models, clickable, "ceiling", g, {
      set(on) { panels.forEach((p) => setGlow(p, on, 0xf4f8ff)); a.set(on); b.set(on); },
    });
  }

  const ac1 = acUnit(root, -4.5, 2.3, -4.75, 0, 1.8);
  model(models, clickable, "ac1", ac1.group, ac1);
  const ac2 = acUnit(root, 1.5, 2.3, -4.75, 0, 1.8);
  model(models, clickable, "ac2", ac2.group, ac2);

  // Printer with a sheet sliding out while it prints.
  {
    const g = new THREE.Group();
    box(g, 0.9, 0.7, 0.7, 0x6b6f76, 0, 0.35, 0);
    box(g, 1.0, 0.25, 0.75, 0xe5e7eb, 0, 0.82, 0);
    const led = box(g, 0.08, 0.05, 0.02, glowMat(), 0.35, 0.82, 0.38);
    const sheet = box(g, 0.42, 0.01, 0.55, 0xffffff, 0, 0.7, 0.2);
    g.position.set(3.2, 0.1, -4.2);
    root.add(g);
    model(models, clickable, "printer", g, {
      set: (on) => setGlow(led, on, 0x22c55e),
      animate(t, on, dt, draw) { sheet.position.z = on && draw > 0.5 ? 0.2 + ((t * 0.6) % 0.5) : 0.2; },
    });
  }

  // Server rack with blinking LEDs.
  {
    const g = new THREE.Group();
    box(g, 0.9, 2.2, 0.9, 0x111827, 0, 1.1, 0);
    const leds = [];
    for (let row = 0; row < 8; row++) for (let col = 0; col < 3; col++) {
      leds.push(box(g, 0.08, 0.04, 0.02, glowMat(), -0.25 + col * 0.25, 0.4 + row * 0.22, 0.46));
    }
    g.position.set(6.5, 0.1, 3.8);
    g.rotation.y = Math.PI;
    root.add(g);
    model(models, clickable, "server", g, {
      animate(t, on) {
        leds.forEach((l, i) => setGlow(l, on && Math.sin(t * (3 + (i % 5)) + i * 1.7) > 0, i % 4 ? 0x22c55e : 0x38bdf8));
      },
    });
  }

  // Pantry counter + coffee machine with steam.
  box(root, 2.6, 0.9, 0.6, 0x8b8f95, 6.5, 0.5, -4.6);
  {
    const g = new THREE.Group();
    box(g, 0.45, 0.6, 0.4, 0x1f2937, 0, 0.3, 0);
    const led = box(g, 0.06, 0.06, 0.02, glowMat(), 0.12, 0.45, 0.21);
    const cup = cyl(g, 0.07, 0.06, 0.12, 0xffffff, 0, 0.08, 0.12, 8);
    void cup;
    const steam = new THREE.Mesh(new THREE.SphereGeometry(0.08, 6, 4),
      new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0, depthWrite: false }));
    g.add(steam);
    g.position.set(6.0, 0.95, -4.6);
    root.add(g);
    model(models, clickable, "coffee", g, {
      set: (on) => setGlow(led, on, 0xf59e0b),
      animate(t, on) {
        const k = (t * 0.8) % 1;
        steam.position.set(0, 0.25 + k * 0.6, 0.12);
        steam.material.opacity = on ? 0.5 * (1 - k) : 0;
      },
    });
  }

  // Glass lift shaft with a moving cab.
  {
    const g = new THREE.Group();
    const glass = new THREE.MeshStandardMaterial({ color: 0x9ec9ff, transparent: true, opacity: 0.25, roughness: 0.1 });
    box(g, 1.6, 5, 1.6, glass, 0, 2.5, 0);
    box(g, 1.7, 0.1, 1.7, 0x6b7280, 0, 5.05, 0);
    const cab = box(g, 1.3, 1.9, 1.3, 0xd1d5db, 0, 1.05, 0);
    const lampCab = box(cab, 0.6, 0.04, 0.6, glowMat(), 0, 0.93, 0);
    g.position.set(-7.0, 0, 3.8);
    root.add(g);
    let phase = 0;
    model(models, clickable, "lift", g, {
      set: (on) => setGlow(lampCab, on, 0xfff1c1),
      animate(t, on, dt) {
        if (on) phase += dt * 0.6;
        cab.position.y = 1.05 + (Math.sin(phase) * 0.5 + 0.5) * 2.9;
      },
    });
  }
  // Lobby sofa
  box(root, 1.8, 0.5, 0.8, 0x334155, -4.5, 0.3, 4.2);

  return { root, models, clickable, view: { position: [14, 17, 18], target: [0, 0.8, 0], size: 16 } };
}
