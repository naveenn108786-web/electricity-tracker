// Factory: 24 x 14 shop floor with lathe, CNC, conveyor line, compressor,
// high-bay lights, wall exhaust fans and a forklift charging bay.
import * as THREE from "three";
import { blades, box, cyl, glowMat, ground, lamp, mat, model, setGlow, walls } from "../kit.js";

export function build() {
  const root = new THREE.Group();
  const models = {}, clickable = [];
  ground(root, 60, 0x4b5a3c);

  box(root, 24, 0.1, 14, 0x8a8d91, 0, 0.05, 0);                           // concrete
  box(root, 24, 0.12, 0.12, 0xf2c94c, 0, 0.11, 1.5);                      // yellow lane lines
  box(root, 24, 0.12, 0.12, 0xf2c94c, 0, 0.11, -1.2);
  const W = walls(root, 0xb7c0c7, 0.25), TALL = 4.8, LOW = 1.2;
  W.x(-12, 12, -7, TALL); W.z(-7, 7, -12, TALL);
  W.x(-12, -3, 7, LOW); W.x(1, 12, 7, LOW); W.z(-7, 7, 12, LOW);

  // Lathe: bed, headstock, spinning chuck.
  {
    const g = new THREE.Group();
    box(g, 3.2, 0.9, 0.9, 0x3f6e8c, 0, 0.45, 0);
    box(g, 0.9, 0.8, 0.9, 0x2f566e, -1.2, 1.3, 0);
    const chuck = cyl(g, 0.3, 0.3, 0.3, 0x9ca3af, -0.6, 1.3, 0, 8);
    chuck.rotation.z = Math.PI / 2;
    box(g, 2.0, 0.1, 0.12, 0xb0b7bf, 0.4, 1.3, 0);
    const led = box(g, 0.1, 0.1, 0.03, glowMat(), -1.2, 1.5, 0.47);
    g.position.set(-8, 0.1, -4.2);
    root.add(g);
    model(models, clickable, "lathe", g, {
      set: (on) => setGlow(led, on, 0x22c55e),
      animate: (t, on, dt) => { if (on) chuck.rotation.x += dt * 20; },
    });
  }
  // CNC: enclosure with glowing window and moving spindle.
  {
    const g = new THREE.Group();
    box(g, 2.6, 2.3, 2.0, 0xd9dde3, 0, 1.15, 0);
    const win = box(g, 1.4, 0.9, 0.03, glowMat(0x111111), -0.3, 1.4, 1.01);
    box(g, 0.5, 1.2, 0.2, 0x1f2937, 1.0, 1.4, 1.05);
    const screen = box(g, 0.36, 0.3, 0.02, glowMat(), 1.0, 1.7, 1.16);
    const spindle = box(g, 0.15, 0.5, 0.15, 0x6b7280, -0.3, 1.5, 0.6);
    g.position.set(-3, 0.1, -4.6);
    root.add(g);
    model(models, clickable, "cnc", g, {
      set: (on) => setGlow(screen, on, 0x38bdf8),
      animate(t, on) {
        if (!on) return setGlow(win, false);
        win.material.emissive.setRGB(0.25, 0.5 + 0.2 * Math.sin(t * 9), 0.9);
        spindle.position.x = -0.3 + Math.sin(t * 1.5) * 0.4;
      },
    });
  }
  // Conveyor: belt with rollers and boxes travelling along it.
  {
    const g = new THREE.Group();
    box(g, 12, 0.15, 1.2, 0x1f2937, 0, 0.85, 0);
    for (let x = -5.5; x <= 5.5; x += 2.75) {
      box(g, 0.15, 0.8, 1.2, 0x6b7280, x, 0.4, 0);
    }
    const parcels = [];
    for (let i = 0; i < 6; i++) parcels.push(box(g, 0.6, 0.45, 0.6, 0xc08552, -6 + i * 2, 1.15, 0));
    g.position.set(1, 0.1, 0.2);
    root.add(g);
    model(models, clickable, "conveyor", g, {
      animate(t, on, dt) {
        if (!on) return;
        for (const p of parcels) { p.position.x += dt * 1.2; if (p.position.x > 5.8) p.position.x -= 12; }
      },
    });
  }
  // Air compressor: horizontal tank + motor, shakes when running.
  {
    const g = new THREE.Group();
    const tank = cyl(g, 0.6, 0.6, 2.4, 0x2563eb, 0, 0.75, 0, 12);
    tank.rotation.z = Math.PI / 2;
    box(g, 0.8, 0.7, 0.7, 0x374151, 0.6, 1.6, 0);
    const gauge = cyl(g, 0.15, 0.15, 0.04, glowMat(0xeeeeee), -0.7, 1.45, 0, 10);
    gauge.rotation.x = Math.PI / 2;
    g.position.set(9.5, 0.1, -5.2);
    root.add(g);
    model(models, clickable, "compressor", g, {
      set: (on) => setGlow(gauge, on, 0xf59e0b),
      animate(t, on, dt, draw) {
        const run = on && draw > 0.5;
        g.position.x = 9.5 + (run ? Math.sin(t * 60) * 0.015 : 0);
      },
    });
  }
  // High-bay lights: 6 shades + 3 strong point lights.
  {
    const g = new THREE.Group();
    const shades = [];
    for (const x of [-7, 0, 7]) for (const z of [-3.5, 3]) {
      box(g, 0.05, 0.9, 0.05, 0x444444, x, 4.75, z);
      const shade = cyl(g, 0.25, 0.7, 0.5, 0x6b7280, x, 4.1, z, 8);
      void shade;
      shades.push(cyl(g, 0.6, 0.6, 0.03, glowMat(0xbbbbbb), x, 3.84, z, 8));
    }
    const ls = [-7, 0, 7].map((x) => lamp(g, x, 3.7, 0, 0xfff7e6, { cord: 0, radius: 0.01, range: 18, intensity: 25 }));
    root.add(g);
    model(models, clickable, "highbay", g, {
      set(on) { shades.forEach((s) => setGlow(s, on, 0xfff7e6)); ls.forEach((l) => l.set(on)); },
    });
  }
  // Exhaust fans on the back wall.
  {
    const g = new THREE.Group();
    const fans = [];
    for (const x of [-6, 4]) {
      const ring = new THREE.Mesh(new THREE.TorusGeometry(1.0, 0.12, 6, 16), mat(0x4b5563));
      ring.position.set(x, 3.2, -6.8);
      g.add(ring);
      const holder = new THREE.Group();
      holder.position.set(x, 3.2, -6.75);
      g.add(holder);
      fans.push(blades(holder, 4, 0.85, 0.3, 0x9ca3af, "z"));
    }
    root.add(g);
    model(models, clickable, "exhaust", g, { animate: (t, on, dt) => fans.forEach((f) => f.animate(dt, on, 14)) });
  }
  // Forklift charging bay: wall charger + parked forklift.
  {
    const g = new THREE.Group();
    box(g, 0.8, 1.2, 0.35, 0x374151, 0, 1.3, -0.9);
    const led = box(g, 0.5, 0.1, 0.03, glowMat(), 0, 1.6, -0.71);
    box(g, 1.2, 0.8, 1.8, 0xf59e0b, 0, 0.6, 0.6);                // body
    box(g, 1.1, 0.1, 1.0, 0x111827, 0, 1.6, 0.4);                // roof
    for (const x of [-0.5, 0.5]) box(g, 0.08, 1.1, 0.08, 0x111827, x, 1.05, 0.0);
    for (const x of [-0.35, 0.35]) box(g, 0.12, 0.06, 1.0, 0x6b7280, x, 0.2, 1.9); // forks
    g.position.set(-9.5, 0.1, 4.8);
    root.add(g);
    model(models, clickable, "charger", g, {
      animate(t, on) {
        if (!on) return setGlow(led, false);
        led.material.emissive.setRGB(0.1, 0.5 + 0.4 * Math.sin(t * 3), 0.2);
      },
    });
  }
  // Pallets and racks for context.
  for (const [x, z] of [[6, 4.5], [7.5, 4.5], [9, 4.5]]) box(root, 1.2, 0.15, 1.2, 0x9c6b3c, x, 0.17, z);
  box(root, 0.8, 0.8, 0.8, 0xc08552, 6, 0.65, 4.5);

  return { root, models, clickable, view: { position: [20, 22, 24], target: [0, 1, 0], size: 22 } };
}
