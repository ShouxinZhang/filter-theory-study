import assert from 'node:assert/strict';
import test from 'node:test';
import { register } from 'node:module';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const KIT_DIR = path.resolve(__dirname, '../assets/templates/kits/atmosphere');
const WORLD_SIM_PATH = path.resolve(__dirname, '../assets/templates/kits/world-sim/index.js');

const THREE_MOCK_SOURCE = `
export const BackSide = 1;
export const AdditiveBlending = 2;

export class Vector2 {
  constructor(x = 0, y = 0) { this.x = x; this.y = y; this.width = x; this.height = y; }
  set(x, y) { this.x = x; this.y = y; this.width = x; this.height = y; return this; }
}

export class Vector3 {
  constructor(x = 0, y = 0, z = 0) { this.x = x; this.y = y; this.z = z; }
  set(x, y, z) { this.x = x; this.y = y; this.z = z; return this; }
  copy(v) { this.x = v.x; this.y = v.y; this.z = v.z; return this; }
  normalize() {
    const l = Math.hypot(this.x, this.y, this.z) || 1;
    this.x /= l; this.y /= l; this.z /= l;
    return this;
  }
}

export class Euler {
  constructor(x = 0, y = 0, z = 0) { this.x = x; this.y = y; this.z = z; }
  set(x, y, z) { this.x = x; this.y = y; this.z = z; return this; }
}

export class Quaternion {
  constructor() { this.x = 0; this.y = 0; this.z = 0; this.w = 1; }
  setFromUnitVectors() { return this; }
  setFromEuler() { return this; }
}

export class Matrix4 {
  constructor() { this.elements = new Float32Array(16); }
  compose(pos, _q, scale) {
    this.elements[0] = scale.x; this.elements[5] = scale.y; this.elements[10] = scale.z;
    this.elements[12] = pos.x; this.elements[13] = pos.y; this.elements[14] = pos.z;
    return this;
  }
}

export class Color {
  constructor(v = 0xffffff) {
    this.r = ((v >> 16) & 255) / 255;
    this.g = ((v >> 8) & 255) / 255;
    this.b = (v & 255) / 255;
  }
  setRGB(r, g, b) { this.r = r; this.g = g; this.b = b; return this; }
  copy(c) { this.r = c.r; this.g = c.g; this.b = c.b; return this; }
  lerp(c, a) {
    this.r += (c.r - this.r) * a;
    this.g += (c.g - this.g) * a;
    this.b += (c.b - this.b) * a;
    return this;
  }
}

export class Object3D {
  constructor() {
    this.isObject3D = true;
    this.name = '';
    this.parent = null;
    this.children = [];
    this.position = new Vector3();
    this.visible = true;
    this.frustumCulled = true;
    this.renderOrder = 0;
  }
  add(child) {
    if (!child) return this;
    child.parent = this;
    this.children.push(child);
    return this;
  }
  remove(child) {
    const idx = this.children.indexOf(child);
    if (idx !== -1) { this.children.splice(idx, 1); child.parent = null; }
    return this;
  }
}

export class Group extends Object3D {}
export class Scene extends Object3D {
  constructor() { super(); this.fog = null; this.environment = null; }
}

export class BufferAttribute {
  constructor(array, itemSize) { this.array = array; this.itemSize = itemSize; this.needsUpdate = false; }
}

export class BufferGeometry {
  constructor() { this.attributes = {}; this.drawRange = { start: 0, count: 0 }; this.disposed = false; }
  setAttribute(name, attr) { this.attributes[name] = attr; return this; }
  setDrawRange(start, count) { this.drawRange = { start, count }; }
  dispose() { this.disposed = true; }
}

export class SphereGeometry extends BufferGeometry {}
export class BoxGeometry extends BufferGeometry {}
export class OctahedronGeometry extends BufferGeometry {}

export class Material {
  constructor(params = {}) { Object.assign(this, params); this.color = new Color(); this.disposed = false; }
  dispose() { this.disposed = true; }
}
export class ShaderMaterial extends Material {}
export class MeshBasicMaterial extends Material {}
export class LineBasicMaterial extends Material {}

export class Mesh extends Object3D {
  constructor(geometry, material) { super(); this.geometry = geometry; this.material = material; }
}

export class InstancedMesh extends Mesh {
  constructor(geometry, material, count) {
    super(geometry, material);
    this.count = count;
    this.capacity = count;
    this.instanceMatrix = { needsUpdate: false, array: new Float32Array(count * 16) };
    this.disposed = false;
  }
  setMatrixAt(i, mat) { this.instanceMatrix.array.set(mat.elements, i * 16); }
  dispose() { this.disposed = true; }
}

export class LineSegments extends Object3D {
  constructor(geometry, material) { super(); this.geometry = geometry; this.material = material; }
}

export class DirectionalLight extends Object3D {
  constructor() {
    super();
    this.color = new Color();
    this.intensity = 1;
    this.castShadow = false;
    this.target = new Object3D();
    this.shadow = {
      mapSize: new Vector2(512, 512),
      map: { disposed: false, dispose() { this.disposed = true; } },
      bias: 0,
      normalBias: 0,
      camera: { left: -5, right: 5, top: 5, bottom: -5, near: 0.5, far: 500, updateProjectionMatrix() {} },
    };
  }
}

export class HemisphereLight extends Object3D {
  constructor() { super(); this.color = new Color(); this.groundColor = new Color(); this.intensity = 1; }
}

export class FogExp2 {
  constructor(color = 0xffffff, density = 0.00025) { this.color = new Color(color); this.density = density; }
}

export class PMREMGenerator {
  constructor() { this.disposed = false; this.bakes = 0; }
  compileEquirectangularShader() {}
  fromScene() {
    this.bakes += 1;
    const id = this.bakes;
    return {
      texture: { isTexture: true, id, disposed: false },
      disposed: false,
      dispose() { this.disposed = true; this.texture.disposed = true; },
    };
  }
  dispose() { this.disposed = true; }
}
`;

const loaderSrc = `
export async function resolve(specifier, context, nextResolve) {
  if (specifier === 'three') return { url: 'mock:///three.mjs', shortCircuit: true };
  return nextResolve(specifier, context);
}
export async function load(url, context, nextLoad) {
  if (url === 'mock:///three.mjs') {
    return { format: 'module', source: ${JSON.stringify(THREE_MOCK_SOURCE)}, shortCircuit: true };
  }
  return nextLoad(url, context);
}
`;
register(`data:text/javascript;base64,${Buffer.from(loaderSrc).toString('base64')}`);

const THREE = await import('three');
const worldSim = await import(WORLD_SIM_PATH);
const atmoKit = await import(path.join(KIT_DIR, 'index.js'));

const { ATMOSPHERE_BLACKBOARD_KEYS, SUBSYSTEM_LAYERS, SUBSYSTEM_SLOTS, EventBus, WorldHost, validateSubsystemContract } = worldSim;
const { ATMOSPHERE_PRESETS, QUALITY_TIERS, createAtmosphereService } = atmoKit;

function makeMockRenderer() {
  return {
    shadowMap: { enabled: true, autoUpdate: true, needsUpdate: false },
    render() {},
  };
}

test('all 8 atmosphere modules exist, pass node --check, are <= 350 lines, and enforce unidirectional star topology', () => {
  const expectedFiles = [
    'state.js',
    'wind_field.js',
    'ephemeris_sky.js',
    'clouds_layer.js',
    'fog_haze.js',
    'precipitation.js',
    'lightning_storm.js',
    'index.js',
  ];
  const hexLiteralRe = /["'`]#[0-9a-fA-F]{3,8}["'`]/;
  const siblingImportRe = /from\s+['"]\.\//;

  for (const name of expectedFiles) {
    const filePath = path.join(KIT_DIR, name);
    assert.ok(fs.existsSync(filePath), `Missing atmosphere submodule: ${name}`);
    execFileSync(process.execPath, ['--check', filePath], { stdio: 'pipe' });

    const src = fs.readFileSync(filePath, 'utf8');
    const lines = src.split(/\r?\n/).length;
    assert.ok(lines <= 350, `Expected ${name} <= 350 lines, got ${lines}`);
    assert.equal(hexLiteralRe.test(src), false, `Forbidden bare hex color string in ${name}`);
    if (name !== 'index.js') {
      assert.equal(siblingImportRe.test(src), false, `Submodule ${name} must not import sibling modules`);
    }
  }
});

test('createAtmosphereService passes AtmosphereContract, integrates with WorldHost, and exposes frozen blackboard', async () => {
  const scene = new THREE.Scene();
  const renderer = makeMockRenderer();
  const camera = { position: new THREE.Vector3(0, 2, 0) };
  const host = new WorldHost({ worldId: 'atmo-test', scene, renderer, camera });

  const service = createAtmosphereService({ quality: 'balanced', preset: 'noon_sun' });
  const contract = validateSubsystemContract(SUBSYSTEM_SLOTS.ATMOSPHERE, service, { validateState: true, strict: true });
  assert.equal(contract.ok, true);

  host.registerSubsystem(SUBSYSTEM_SLOTS.ATMOSPHERE, service, { layer: SUBSYSTEM_LAYERS.L1, validateState: true });
  await host.init();
  host.update(0.016, 0.016);

  const st = service.getState();
  for (const key of [...ATMOSPHERE_BLACKBOARD_KEYS, 'nightFactor', 'presetId', 'quality']) {
    assert.ok(key in st, `Missing blackboard key: ${key}`);
  }
  assert.equal(Object.isFrozen(st), true);
  assert.throws(() => { st.rain = 0.9; }, TypeError);
  assert.throws(() => { st.windVec3[0] = 99; }, TypeError);
  assert.ok(service.getEnvTexture()?.isTexture);

  const errs = host.dispose();
  assert.deepEqual(errs, []);
});

test('all 6 presets switch cleanly with 1.5s smooth transition and physically update ephemeris/fog/sky', () => {
  const scene = new THREE.Scene();
  const renderer = makeMockRenderer();
  const service = createAtmosphereService({ scene, renderer, preset: 'noon_sun', quality: 'balanced' });

  const expectedIds = ['clear_dawn', 'noon_sun', 'golden_sunset', 'starry_night', 'monsoon_storm', 'winter_snow'];
  assert.deepEqual(Object.keys(ATMOSPHERE_PRESETS), expectedIds);

  // Smooth transition check from noon_sun -> monsoon_storm over 1.5s
  service.setPreset('monsoon_storm');
  assert.equal(service.getState().presetId, 'monsoon_storm');
  service.update(0.5, 0.5, { x: 0, y: 2, z: 0 });
  const midRain = service.getState().rain;
  assert.ok(midRain > 0.05 && midRain < 0.9, `Expected mid-transition rain, got ${midRain}`);
  for (let i = 0; i < 6; i++) service.update(0.25, 0.75 + i * 0.25, { x: 0, y: 2, z: 0 });
  assert.ok(Math.abs(service.getState().rain - 0.95) < 1e-3);
  assert.ok(Math.abs(service.getState().thunder - 0.9) < 1e-3);

  // Exercise every preset immediately
  for (const id of expectedIds) {
    service.setPreset(id, { immediate: true });
    service.update(0.016, 2.0, { x: 0, y: 2, z: 0 });
    const st = service.getState();
    assert.equal(st.presetId, id);
    assert.ok(Number.isFinite(st.sunDir[1]) && Number.isFinite(st.moonDir[1]));
  }

  service.setPreset('starry_night', { immediate: true });
  service.update(0.016, 3.0, { x: 0, y: 2, z: 0 });
  assert.ok(service.getState().nightFactor > 0.85, 'Expected high nightFactor at starry_night');
  assert.ok(service.getState().sunDir[1] < 0, 'Sun should be below horizon at 23:00');

  service.setPreset('golden_sunset', { immediate: true });
  service.update(0.016, 4.0, { x: 0, y: 2, z: 0 });
  assert.ok(service.getState().hazeGlow > 0.9, 'Expected strong sunset hazeGlow');

  service.dispose();
});

test('sampleWind guarantees zero NaN, supports zero-GC outVec3 reuse, and increases with altitude shear', () => {
  const service = createAtmosphereService({ preset: 'monsoon_storm' });
  const out = { x: 0, y: 0, z: 0 };

  const low = service.sampleWind(0, 0, 0, 5.0, out);
  assert.equal(low, out);
  const lowMag = Math.hypot(low.x, low.y, low.z);
  assert.ok(Number.isFinite(lowMag) && lowMag > 1);

  const high = service.sampleWind(0, 65, 0, 5.0);
  const highMag = Math.hypot(high.x, high.y, high.z);
  assert.ok(Number.isFinite(highMag) && highMag > lowMag * 1.35, `Expected altitude shear: high=${highMag} > low=${lowMag}`);

  // Non-finite inputs must never produce NaN
  const safe = service.sampleWind(Number.NaN, Infinity, undefined, Number.NaN);
  assert.ok(Number.isFinite(safe.x) && Number.isFinite(safe.y) && Number.isFinite(safe.z));
  service.dispose();
});

test('monsoon_storm dispatches atmosphere:thunderStrike with exact soundDelaySec = distance / 343', () => {
  const scene = new THREE.Scene();
  const events = new EventBus();
  const strikes = [];
  events.on('atmosphere:thunderStrike', (ev) => strikes.push(ev));

  const service = createAtmosphereService({
    scene,
    events,
    preset: 'monsoon_storm',
    lightningSeed: 424242,
  });

  let sawFlash = false;
  for (let i = 0; i < 120; i++) {
    service.update(0.1, i * 0.1, { x: 10, y: 2, z: -5 });
    if (service.getState().lightningFlash > 0.1) sawFlash = true;
  }

  assert.ok(strikes.length >= 2, `Expected >= 2 thunder strikes in 12 s storm, got ${strikes.length}`);
  assert.equal(sawFlash, true, 'Expected visible lightningFlash pulse');
  for (const s of strikes) {
    assert.ok(Number.isFinite(s.pos.x) && Number.isFinite(s.pos.y) && Number.isFinite(s.pos.z));
    assert.ok(s.distance > 0);
    assert.ok(Math.abs(s.soundDelaySec - (s.distance / 343.0)) < 1e-9);
  }
  service.dispose();
});

test('wetness accumulates in rain and evaporates in sun; snowAccum builds in snow and melts when dry', () => {
  const scene = new THREE.Scene();
  const service = createAtmosphereService({ scene, preset: 'noon_sun' });
  service.setWeather({ rain: 0.9, wetness: 0.0, snow: 0.0, snowAccum: 0.0 }, { immediate: true });

  for (let i = 0; i < 20; i++) service.update(0.25, i * 0.25);
  const wetPeak = service.getState().wetness;
  assert.ok(wetPeak > 0.5, `Expected wetness accumulation > 0.5, got ${wetPeak}`);

  service.setPreset('noon_sun', { immediate: true });
  for (let i = 0; i < 25; i++) service.update(0.25, 5 + i * 0.25);
  assert.ok(service.getState().wetness < wetPeak - 0.15, 'Expected wetness evaporation in sun');

  service.setPreset('winter_snow', { immediate: true });
  for (let i = 0; i < 24; i++) service.update(0.25, 12 + i * 0.25);
  const snowPeak = service.getState().snowAccum;
  assert.ok(snowPeak > 0.5, `Expected snowAccum > 0.5, got ${snowPeak}`);

  service.setPreset('noon_sun', { immediate: true });
  for (let i = 0; i < 20; i++) service.update(0.25, 18 + i * 0.25);
  assert.ok(service.getState().snowAccum < snowPeak - 0.1, 'Expected snow ablation in sun');
  service.dispose();
});

test('ultra_fps tier enforces 1024 shadow, 110m frustum, 2-frame/0.25m shadow throttling, 600/500 particles, and PMREM throttling', () => {
  const scene = new THREE.Scene();
  const renderer = makeMockRenderer();
  const service = createAtmosphereService({ scene, renderer, quality: 'ultra_fps', preset: 'noon_sun' });

  const d0 = service.getDiagnostics();
  assert.equal(d0.quality, 'ultra_fps');
  assert.equal(d0.shadow.sunShadowSize, 1024);
  assert.equal(d0.shadow.shadowExtent, 110);
  assert.equal(d0.shadow.autoUpdate, false);
  assert.equal(d0.shadow.moonShadowCast, false);
  assert.equal(d0.precipitation.rainCapacity, 600);
  assert.equal(d0.precipitation.snowCapacity, 500);
  assert.equal(d0.precipitation.rainVisible, false);
  assert.equal(d0.precipitation.snowVisible, false);
  assert.equal(d0.precipitation.drawCalls, 0);

  // Stationary camera: ultra_fps updates shadow map only every 2nd frame, PMREM stays throttled
  const bakesBefore = d0.shadow.pmremBakeCount;
  const shadowBefore = d0.shadow.shadowUpdateCount;
  const cam = { x: 0, y: 2, z: 0 };
  for (let f = 0; f < 10; f++) {
    renderer.shadowMap.needsUpdate = false;
    service.update(0.016, f * 0.016, cam);
  }
  const d1 = service.getDiagnostics();
  assert.equal(d1.shadow.pmremBakeCount, bakesBefore, 'PMREM must not re-bake on stationary small dt frames');
  assert.equal(d1.shadow.shadowUpdateCount - shadowBefore, 5, 'Expected every-2-frame shadow cadence');

  // Moving camera > 0.25 m triggers immediate shadow update
  const countBeforeMove = d1.shadow.shadowUpdateCount;
  service.update(0.016, 0.2, { x: 0.6, y: 2, z: 0 });
  assert.equal(service.getDiagnostics().shadow.shadowUpdateCount, countBeforeMove + 1);

  // Night activates moon shadow even in ultra_fps
  service.setTimeOfDay(23.5);
  service.update(0.016, 0.3, { x: 0.6, y: 2, z: 0 });
  assert.equal(service.getDiagnostics().shadow.moonShadowCast, true);
  assert.ok(service.getDiagnostics().shadow.pmremBakeCount > bakesBefore, 'PMREM re-bakes after large hour jump');

  // Quality scaling to cinema increases shadow to 4096 and particles to 1800/1600
  service.setQuality('cinema');
  assert.equal(QUALITY_TIERS.cinema.sunShadowSize, 4096);
  const dCinema = service.getDiagnostics();
  assert.equal(dCinema.shadow.sunShadowSize, 4096);
  assert.equal(dCinema.shadow.moonShadowSize, 2048);
  assert.equal(dCinema.precipitation.rainCapacity, 1800);
  assert.equal(dCinema.precipitation.snowCapacity, 1600);

  // Activating rain makes rain InstancedMesh visible (1 DC); snow stays hidden (0 DC)
  service.setPreset('monsoon_storm', { immediate: true });
  service.update(0.016, 0.5, cam);
  const dStorm = service.getDiagnostics();
  assert.equal(dStorm.precipitation.rainVisible, true);
  assert.equal(dStorm.precipitation.snowVisible, false);
  assert.equal(dStorm.precipitation.drawCalls, 1);

  service.dispose();
});

test('dispose() is idempotent and cleanly restores scene.fog, scene.environment, and shadowMap.autoUpdate', () => {
  const scene = new THREE.Scene();
  const originalFog = new THREE.FogExp2(0x112233, 0.001);
  const originalEnv = { isTexture: true, tag: 'orig-env' };
  scene.fog = originalFog;
  scene.environment = originalEnv;
  const renderer = makeMockRenderer();
  renderer.shadowMap.autoUpdate = true;

  const service = createAtmosphereService({ scene, renderer, quality: 'ultra_fps', preset: 'clear_dawn' });
  assert.notEqual(scene.fog, originalFog);
  assert.equal(renderer.shadowMap.autoUpdate, false);
  assert.ok(scene.children.length > 0);

  service.dispose();
  assert.equal(scene.fog, originalFog);
  assert.equal(scene.environment, originalEnv);
  assert.equal(renderer.shadowMap.autoUpdate, true);
  assert.equal(scene.children.length, 0);
  assert.equal(service.getEnvTexture(), null);

  // Second dispose and post-dispose update must be no-op and never throw
  assert.doesNotThrow(() => service.dispose());
  assert.doesNotThrow(() => service.update(0.016, 1.0, { x: 0, y: 0, z: 0 }));
});
