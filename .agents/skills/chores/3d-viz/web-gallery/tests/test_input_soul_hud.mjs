import assert from 'node:assert/strict';
import test from 'node:test';
import { register } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const TPL_ROOT = path.resolve(__dirname, '../assets/templates');
const INPUT_MAP_PATH = path.join(TPL_ROOT, 'kits/input-map/index.js');
const SOUL_PATH = path.join(TPL_ROOT, 'gallery-x-dark/src/playtest/soul_explorer.js');
const ENV_HUD_PATH = path.join(TPL_ROOT, 'gallery-x-dark/src/playtest/world_env_hud.js');

const THREE_MOCK_SOURCE = `
export const DoubleSide = 2;
export const MathUtils = {
  clamp(v, lo, hi) { return v < lo ? lo : (v > hi ? hi : v); },
};
export class Vector3 {
  constructor(x = 0, y = 0, z = 0) { this.x = x; this.y = y; this.z = z; }
  set(x, y, z) { this.x = x; this.y = y; this.z = z; return this; }
  add(v) { this.x += v.x; this.y += v.y; this.z += v.z; return this; }
  sub(v) { this.x -= v.x; this.y -= v.y; this.z -= v.z; return this; }
  multiplyScalar(s) { this.x *= s; this.y *= s; this.z *= s; return this; }
  lengthSq() { return this.x * this.x + this.y * this.y + this.z * this.z; }
  normalize() {
    const l = Math.hypot(this.x, this.y, this.z) || 1;
    this.x /= l; this.y /= l; this.z /= l;
    return this;
  }
  applyQuaternion(q) {
    // Simple Y-yaw / X-pitch rotation for unit test assertions
    const cosY = Math.cos(q._yaw || 0);
    const sinY = Math.sin(q._yaw || 0);
    const nx = this.x * cosY + this.z * sinY;
    const nz = -this.x * sinY + this.z * cosY;
    this.x = nx; this.z = nz;
    return this;
  }
}
export class Euler {
  constructor(x = 0, y = 0, z = 0, order = 'XYZ') { this.x = x; this.y = y; this.z = z; this.order = order; }
  set(x, y, z, order) { this.x = x; this.y = y; this.z = z; if (order) this.order = order; return this; }
  setFromQuaternion(q) { this.x = q._pitch || 0; this.y = q._yaw || 0; this.z = 0; return this; }
}
export class Quaternion {
  constructor() { this._pitch = 0; this._yaw = 0; }
  setFromEuler(e) { this._pitch = e.x; this._yaw = e.y; return this; }
}
export class RingGeometry {
  constructor() { this.disposed = false; }
  rotateX() {}
  dispose() { this.disposed = true; }
}
export class MeshBasicMaterial {
  constructor(opts = {}) { Object.assign(this, opts); this.disposed = false; }
  dispose() { this.disposed = true; }
}
export class Mesh {
  constructor(geometry, material) {
    this.geometry = geometry;
    this.material = material;
    this.position = new Vector3();
    this.scale = new Vector3(1, 1, 1);
    this.visible = true;
    this.castShadow = true;
    this.receiveShadow = true;
    this.parent = null;
  }
}
`;

const loaderCode = `
export async function resolve(specifier, context, nextResolve) {
  if (specifier === 'three') return { url: 'mock:three', shortCircuit: true };
  return nextResolve(specifier, context);
}
export async function load(url, context, nextLoad) {
  if (url === 'mock:three') {
    return { format: 'module', source: ${JSON.stringify(THREE_MOCK_SOURCE)}, shortCircuit: true };
  }
  return nextLoad(url, context);
}
`;

register(`data:text/javascript;base64,${Buffer.from(loaderCode).toString('base64')}`);

const { UNIFIED_KEYMAP, RESERVED_KEYS, getKeymapForRole, createKeybindHelpModal } = await import(INPUT_MAP_PATH);
const { createSoulExplorer } = await import(SOUL_PATH);
const { createWorldEnvHud } = await import(ENV_HUD_PATH);
const THREE = await import('three');

test('line-count gates: input-map <= 220, world_env_hud <= 300, soul_explorer <= 240', () => {
  const countLines = (p) => fs.readFileSync(p, 'utf8').split('\n').length;
  assert.ok(countLines(INPUT_MAP_PATH) <= 220, `input-map exceeded 220 lines: ${countLines(INPUT_MAP_PATH)}`);
  assert.ok(countLines(ENV_HUD_PATH) <= 300, `world_env_hud exceeded 300 lines: ${countLines(ENV_HUD_PATH)}`);
  assert.ok(countLines(SOUL_PATH) <= 240, `soul_explorer exceeded 240 lines: ${countLines(SOUL_PATH)}`);
});

test('@viz3d/kit-input-map defines all 5 role groups and strictly reserves KeyC', () => {
  assert.ok(RESERVED_KEYS.includes('KeyC'));
  for (const role of ['host', 'biped', 'ground', 'air', 'soul']) {
    const grp = UNIFIED_KEYMAP[role];
    assert.ok(grp && Array.isArray(grp.bindings) && grp.bindings.length >= 6, `missing role ${role}`);
    for (const b of grp.bindings) {
      assert.notEqual(b.code, 'KeyC', `KeyC must never be bound in ${role}`);
      assert.ok(!/\bKeyC\b/.test(b.code), `KeyC leaked in ${role}: ${b.code}`);
      assert.notEqual(b.keys.trim().toUpperCase(), 'C', `C key must remain reserved in ${role}`);
    }
  }
  assert.equal(getKeymapForRole('tank').role, 'ground');
  assert.equal(getKeymapForRole('helicopter').role, 'air');
  assert.equal(getKeymapForRole('robot').role, 'biped');
  assert.equal(getKeymapForRole('soul').role, 'soul');
  assert.ok(getKeymapForRole('ground').bindings.length > UNIFIED_KEYMAP.ground.bindings.length);

  // Headless modal lifecycle safety
  const modal = createKeybindHelpModal({ getActiveRole: () => 'air' });
  assert.equal(modal.isOpen(), false);
  modal.toggle();
  assert.equal(modal.isOpen(), true);
  modal.close();
  assert.equal(modal.isOpen(), false);
  modal.dispose();
});

test('soul_explorer: free-fly, speed clamp [5,240], KeyC ignored, F summons actor to ground', () => {
  const children = [];
  const scene = {
    add(obj) { obj.parent = scene; children.push(obj); },
    remove(obj) { const i = children.indexOf(obj); if (i >= 0) children.splice(i, 1); obj.parent = null; },
  };
  const camera = { position: new THREE.Vector3(0, 5, 0), quaternion: new THREE.Quaternion() };
  const actorRoot = { position: new THREE.Vector3(0, 0, 0) };
  const toasts = [];
  const modes = [];
  let summonedPose = null;

  const soul = createSoulExplorer({
    scene,
    camera,
    getActorRoot: () => actorRoot,
    getWorldBridge: () => ({ queryGround: (x, z) => (x > 10 ? 12.5 : 2.0) }),
    onToast: (m) => toasts.push(m),
    onModeChange: (v) => modes.push(v),
    onSummon: (p) => { summonedPose = p; },
  });

  assert.equal(soul.isActive(), false);
  assert.equal(soul.toggle(), true);
  assert.equal(soul.isActive(), true);
  assert.deepEqual(modes, [true]);
  assert.equal(children.length, 1, 'exactly 1 body anchor ring mesh (1 Draw Call)');
  assert.equal(children[0].castShadow, false);
  assert.equal(children[0].receiveShadow, false);
  assert.equal(children[0].visible, true);

  // KeyC must never be consumed
  assert.equal(soul.handleKeyDown('KeyC'), false);

  // Speed wheel clamp [5, 240]
  assert.equal(soul.setSpeed(1), 5);
  assert.equal(soul.setSpeed(999), 240);
  soul.setSpeed(40);
  soul.handleWheel(-100);
  assert.ok(soul.getSpeed() > 40 && soul.getSpeed() <= 240);

  // Move right (+X) and up (+Y) with Shift sprint
  soul.setSpeed(20);
  assert.equal(soul.handleKeyDown('KeyD'), true);
  assert.equal(soul.handleKeyDown('Space'), true);
  assert.equal(soul.handleKeyDown('ShiftLeft'), true);
  for (let i = 0; i < 10; i++) soul.update(0.05, i * 0.05);
  assert.ok(camera.position.x > 15, `expected +X travel, got ${camera.position.x}`);
  assert.ok(camera.position.y > 20, `expected +Y travel, got ${camera.position.y}`);

  // Summon actor here (F) snaps to groundY + 0.05 and exits soul mode
  assert.equal(soul.summonActorHere(), true);
  assert.equal(soul.isActive(), false);
  assert.equal(children[0].visible, false);
  assert.ok(Math.abs(actorRoot.position.y - 12.55) < 1e-4, `expected ground snap 12.55, got ${actorRoot.position.y}`);
  assert.ok(summonedPose && Math.abs(summonedPose.x - camera.position.x) < 1e-4);
  assert.ok(toasts.some((t) => t.includes('已将肉身召回至当前位置')));

  soul.dispose();
  assert.equal(children.length, 0);
});

test('world_env_hud: FPS/DC pill, Path A native estate, Path B lazy kit-atmosphere + dispose, skip list', async () => {
  const perfBtn = { textContent: '', classList: { toggle() {} }, addEventListener() {}, removeEventListener() {} };
  const perfDetail = { textContent: '', classList: { toggle() {} } };
  const renderer = { info: { render: { calls: 84, triangles: 24500 }, memory: { geometries: 42, textures: 15 } }, toneMappingExposure: 1.0 };
  const scene = { background: null, fog: null, environmentIntensity: 0.9 };
  const camera = { position: new THREE.Vector3(0, 3, 0) };

  let atmoCreated = 0;
  let atmoDisposed = 0;
  let atmoUpdates = 0;
  let lastPreset = null;
  let lastQuality = null;

  const mockAtmoLoader = async () => ({
    createAtmosphereService(opts) {
      atmoCreated += 1;
      lastPreset = opts.preset;
      lastQuality = opts.quality;
      return {
        setPreset(id) { lastPreset = id; },
        setTimeOfDay() {},
        setWeather() {},
        setQuality(q) { lastQuality = q; },
        getState() { return { hour: 16.4, rain: 0.95, snow: 0, thunder: 0.9, cloudCover: 0.94 }; },
        update() { atmoUpdates += 1; },
        dispose() { atmoDisposed += 1; },
      };
    },
  });

  let currentRaw = null;
  const hud = createWorldEnvHud({
    renderer, scene, camera,
    getRawWorld: () => currentRaw,
    dom: { perfBtn, perfDetail },
    atmosphereLoader: mockAtmoLoader,
  });

  // 1. FPS / ms / DC rolling refresh every 0.25s + detail toggle
  hud.toggleDetailedPerf(true);
  for (let i = 0; i < 20; i++) hud.update(0.016, i * 0.016);
  assert.match(perfBtn.textContent, /FPS.*ms.*84 DC/);
  assert.match(perfDetail.textContent, /Tris 24\.5k · Geos 42 · Tex 15/);

  // 2. Path A: Native weather world (e.g., lord-m-estate via estateDirector)
  const nativeCalls = [];
  currentRaw = {
    id: 'lord-m-estate',
    estateDirector: {
      getTimeOfDay: () => 14.0,
      getQuality: () => 'balanced',
      setTimeOfDay: (h) => nativeCalls.push(['time', h]),
      setTimePreset: (p) => nativeCalls.push(['preset', p]),
      setWeather: (w) => nativeCalls.push(['weather', w]),
      setSeason: (s) => nativeCalls.push(['season', s]),
      setQuality: (q) => nativeCalls.push(['quality', q]),
    },
  };
  hud.onWorldChanged(currentRaw, { id: 'lord-m-estate' });
  assert.equal(hud.getMode(), 'native');
  await hud.applyAction('weather', 'rain');
  await hud.applyAction('season', 'winter');
  await hud.applyAction('quality', 'ultra_fps');
  assert.equal(atmoCreated, 0, 'native world must never mount kit-atmosphere');
  assert.deepEqual(nativeCalls, [['weather', 'rain'], ['season', 'winter'], ['quality', 'performance']]);

  // 3. Path B: World without native weather (e.g., utsz-campus) lazily mounts kit-atmosphere
  currentRaw = { id: 'utsz-campus' };
  hud.onWorldChanged(currentRaw, { id: 'utsz-campus' });
  assert.equal(hud.getMode(), 'atmosphere');
  assert.equal(hud.hasAtmosphereMounted(), false, 'must remain lazy until user interacts');
  await hud.applyAction('preset', 'monsoon_storm');
  assert.equal(atmoCreated, 1);
  assert.equal(hud.hasAtmosphereMounted(), true);
  assert.equal(lastPreset, 'monsoon_storm');
  hud.update(0.016, 1.0);
  assert.equal(atmoUpdates, 1);
  await hud.applyAction('quality', 'cinema');
  assert.equal(lastQuality, 'cinema');

  // 4. Switching to skipped world disposes previous atmosphere cleanly
  currentRaw = { id: 'empty-lab-stage' };
  hud.onWorldChanged(currentRaw, { id: 'empty-lab-stage' });
  assert.equal(atmoDisposed, 1, 'previous atmosphere must dispose on world switch');
  assert.equal(hud.getMode(), 'disabled');
  await hud.applyAction('preset', 'noon_sun');
  assert.equal(atmoCreated, 1, 'skipped empty-lab-stage must not mount atmosphere');

  currentRaw = { id: 'desert-assault' };
  hud.onWorldChanged(currentRaw, { id: 'desert-assault' });
  assert.equal(hud.getMode(), 'disabled');
  await hud.applyAction('preset', 'winter_snow');
  assert.equal(atmoCreated, 1, 'skipped desert-assault must not mount atmosphere');

  hud.dispose();
});
