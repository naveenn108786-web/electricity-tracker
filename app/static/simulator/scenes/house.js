// House: 12 x 9 cutaway with bedroom, living room, kitchen, bathroom, utility.
import * as THREE from "three";
import { acUnit, blades, box, cyl, glowMat, ground, lamp, mat, model, setGlow, walls } from "../kit.js";

export function build() {
  const root = new THREE.Group();
  const models = {}, clickable = [];
  ground(root, 40);

  const floors = [
    [-6, 1, 0, 4.5, 0xb08968], [-6, 1, -4.5, 0, 0x9c6644], [1, 6, -4.5, 0.5, 0xd6d3c4],
    [1, 3.5, 0.5, 4.5, 0x9fc5d1], [3.5, 6, 0.5, 4.5, 0xbdb7a8],
  ];
  for (const [x1, x2, z1, z2, c] of floors) box(root, x2 - x1, 0.1, z2 - z1, c, (x1 + x2) / 2, 0.05, (z1 + z2) / 2);

  const W = walls(root, 0xe8e2d6), TALL = 2.4, LOW = 1.0;
  W.x(-6, 6, -4.5, TALL); W.z(-4.5, 4.5, -6, TALL);
  W.x(-6, -1.5, 4.5, LOW); W.x(0.5, 6, 4.5, LOW); W.z(-4.5, 4.5, 6, LOW);
  W.z(-4.5, -2.6, 1, LOW); W.z(-1.4, 2.2, 1, LOW); W.z(3.2, 4.5, 1, LOW);
  W.x(-6, -3.5, 0, LOW); W.x(-2.3, 1, 0, LOW);
  W.x(1, 2.2, 0.5, LOW); W.x(3.0, 6, 0.5, LOW);
  W.z(0.5, 2.6, 3.5, LOW); W.z(3.6, 4.5, 3.5, LOW);

  // furniture
  box(root, 2.0, 0.5, 2.6, 0x5e7ba8, -4.6, 0.3, -2.6);
  box(root, 2.0, 0.25, 0.6, 0xf1f1f1, -4.6, 0.65, -3.6);
  box(root, 2.6, 0.6, 0.9, 0x6b705c, -3.2, 0.35, 3.6);
  box(root, 2.6, 0.5, 0.25, 0x6b705c, -3.2, 0.8, 4.05);
  box(root, 1.2, 0.4, 0.7, 0x8d6748, -3.2, 0.25, 2.2);
  box(root, 4.2, 0.9, 0.7, 0x7f7f7f, 3.6, 0.5, -4.1);
  box(root, 1.0, 0.5, 1.6, 0xffffff, 2.2, 0.3, 3.4);
  box(root, 1.2, 1.4, 0.4, 0x5c4033, -5.6, 0.75, 1.6);

  const ac = acUnit(root, -3.2, 2.0, -4.25);
  model(models, clickable, "ac", ac.group, ac);

  const bed = lamp(root, -3.5, 2.1, -2.0, 0xffd27a);
  model(models, clickable, "bedlight", bed.group, bed);
  const liv = lamp(root, -4.0, 2.1, 2.4, 0xfff1c1);
  model(models, clickable, "lights", liv.group, liv);

  {
    const g = new THREE.Group();
    box(g, 0.12, 0.9, 1.6, 0x111111, 0, 0, 0);
    const screen = box(g, 0.02, 0.78, 1.45, glowMat(0x050505), 0.07, 0, 0);
    g.position.set(-5.3, 1.25, 1.6);
    root.add(g);
    model(models, clickable, "tv", g, {
      animate(t, on) {
        if (!on) return setGlow(screen, false);
        screen.material.emissive.setHSL((t * 0.05) % 1, 0.6, 0.45);
      },
    });
  }
  {
    const g = new THREE.Group();
    box(g, 0.06, 0.4, 0.06, 0x444444, 0, 0.2, 0);
    cyl(g, 0.15, 0.15, 0.12, 0x8b8b8b, 0, 0, 0, 8);
    const fan = blades(g, 3, 1.0, 0.22, 0x6d4c41);
    g.position.set(-1.4, 2.2, 3.0);
    root.add(g);
    model(models, clickable, "fan", g, { animate: (t, on, dt) => fan.animate(dt, on) });
  }
  {
    const g = new THREE.Group();
    box(g, 0.9, 1.9, 0.75, 0xd9dde3, 0, 0.95, 0);
    box(g, 0.04, 0.5, 0.05, 0x777777, 0.3, 1.3, 0.4);
    const led = box(g, 0.1, 0.06, 0.02, glowMat(), -0.25, 1.75, 0.38);
    g.position.set(5.4, 0.1, -3.9);
    root.add(g);
    model(models, clickable, "fridge", g, { set: (on) => setGlow(led, on, 0x22c55e) });
  }
  {
    const g = new THREE.Group();
    box(g, 0.8, 0.45, 0.5, 0x2b2b2b, 0, 0, 0);
    const win = box(g, 0.5, 0.3, 0.02, glowMat(0x111111), -0.08, 0, 0.26);
    g.position.set(2.4, 1.18, -4.05);
    root.add(g);
    model(models, clickable, "microwave", g, {
      animate(t, on) {
        if (!on) return setGlow(win, false);
        win.material.emissive.setRGB(1, 0.55 + 0.1 * Math.sin(t * 6), 0.15);
      },
    });
  }
  {
    const g = new THREE.Group();
    cyl(g, 0.35, 0.35, 1.0, 0xf0f0f0, 0, 0, 0);
    const led = box(g, 0.08, 0.08, 0.04, glowMat(), 0, 0.2, 0.35);
    g.position.set(2.3, 1.7, 4.0);
    root.add(g);
    model(models, clickable, "geyser", g, { set: (on) => setGlow(led, on, 0xef4444) });
  }
  {
    const g = new THREE.Group();
    box(g, 0.85, 0.95, 0.75, 0xf2f2f2, 0, 0.475, 0);
    const drum = cyl(g, 0.28, 0.28, 0.04, mat(0x5aa9e6), 0, 0.5, 0.39);
    drum.rotation.x = Math.PI / 2;
    box(drum, 0.45, 0.05, 0.05, 0x2e5e86, 0, 0.03, 0);
    g.position.set(4.8, 0.1, 3.9);
    g.rotation.y = Math.PI;
    root.add(g);
    model(models, clickable, "washer", g, { animate: (t, on, dt) => { if (on) drum.rotation.y += dt * 8; } });
  }

  return { root, models, clickable, view: { position: [11, 14, 15], target: [0, 0.5, 0], size: 12 } };
}
