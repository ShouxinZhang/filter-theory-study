import assert from 'node:assert/strict';
import test from 'node:test';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const KERNEL_DIR = path.resolve(__dirname, '../assets/templates/kits/world-sim');
const INDEX_PATH = path.join(KERNEL_DIR, 'index.js');
const CONTRACTS_PATH = path.join(KERNEL_DIR, 'contracts.js');

const kernel = await import('../assets/templates/kits/world-sim/index.js');
const {
  SUBSYSTEM_LAYERS,
  SUBSYSTEM_SLOTS,
  ATMOSPHERE_BLACKBOARD_KEYS,
  createDefaultAtmosphereState,
  validateSubsystemContract,
  DisposalBag,
  EventBus,
  WorldContext,
  WorldHost,
  LegacyWorldAdapter,
  adaptLegacyWorld,
} = kernel;

function makeValidSubsystems(log = []) {
  const terrain = {
    init(ctx) { log.push(`init:terrain:${ctx.worldId}`); },
    update(dt) { log.push(`update:terrain:${dt}`); },
    fixedUpdate(dt) { log.push(`fixed:terrain:${dt}`); },
    dispose() { log.push('dispose:terrain'); },
    sampleHeight(x, z) { return 0.5 * x + 0.25 * z; },
    sampleNormal(_x, _z, out = { x: 0, y: 1, z: 0 }) { out.x = 0; out.y = 1; out.z = 0; return out; },
    sampleSurface() { return { materialId: 'soil_loam', roughness: 0.9 }; },
  };
  let atmosState = createDefaultAtmosphereState({ hour: 14, rain: 0.2 });
  const atmosphere = {
    init() { log.push('init:atmosphere'); },
    update(dt) { log.push(`update:atmosphere:${dt}`); },
    dispose() { log.push('dispose:atmosphere'); },
    setTimeOfDay(hour) { atmosState = createDefaultAtmosphereState({ ...atmosState, hour }); },
    setPreset(id) { log.push(`preset:${id}`); },
    setWeather(spec) { atmosState = createDefaultAtmosphereState({ ...atmosState, ...spec }); },
    getState() { return atmosState; },
    sampleWind() { return { x: 2, y: 0, z: 1 }; },
    getEnvTexture() { return null; },
  };
  const physics = {
    init() { log.push('init:physics'); },
    fixedUpdate(dt) { log.push(`fixed:physics:${dt}`); this.step(dt); },
    step(dt) { log.push(`step:physics:${dt}`); },
    raycast() { return null; },
    addBox() { return {}; },
    addTrimesh() { return {}; },
    addHeightfield() { return {}; },
    removeOwner() {},
    dispose() { log.push('dispose:physics'); },
  };
  const biome = {
    init(ctx) {
      assert.equal(ctx.has('terrain'), true);
      log.push('init:biome');
    },
    update(dt) { log.push(`update:biome:${dt}`); },
    updateWind() {},
    setLodCamera() {},
    dispose() { log.push('dispose:biome'); },
  };
  const entities = new Map();
  const spawner = {
    init() { log.push('init:spawner'); },
    spawn(assetId, transform, opts = {}) {
      const id = opts.id || `ent_${entities.size + 1}`;
      const rec = { id, assetId, transform };
      entities.set(id, rec);
      return rec;
    },
    remove(entityId) { return entities.delete(entityId); },
    listEntities() { return Array.from(entities.values()); },
    possess(entityId) { return entities.has(entityId); },
    serializeScene() { return { entities: Array.from(entities.values()) }; },
    loadScene(data) {
      entities.clear();
      for (const e of data?.entities || []) entities.set(e.id, e);
    },
    dispose() { entities.clear(); log.push('dispose:spawner'); },
  };
  const cache = new Map();
  const streaming = {
    init() { log.push('init:streaming'); },
    getCache(k) { return cache.get(k); },
    setCache(k, v) { cache.set(k, v); },
    dispose() { cache.clear(); log.push('dispose:streaming'); },
  };
  return { terrain, atmosphere, physics, biome, spawner, streaming };
}

test('kit-world-sim passes node --check, stays <= 320 lines, and has zero external imports', () => {
  execFileSync(process.execPath, ['--check', CONTRACTS_PATH], { stdio: 'pipe' });
  execFileSync(process.execPath, ['--check', INDEX_PATH], { stdio: 'pipe' });

  const indexSrc = fs.readFileSync(INDEX_PATH, 'utf8');
  const lineCount = indexSrc.split(/\r?\n/).length;
  assert.ok(lineCount <= 320, `Expected index.js <= 320 lines, got ${lineCount}`);
  assert.doesNotMatch(indexSrc, /from\s+['"]three['"]/);
  assert.doesNotMatch(indexSrc, /from\s+['"]@viz3d\//);

  const contractsSrc = fs.readFileSync(CONTRACTS_PATH, 'utf8');
  assert.doesNotMatch(contractsSrc, /^\s*import\s+/m);
});

test('DisposalBag flushes in strict LIFO order, protects shared kit resources, isolates errors, and is idempotent', () => {
  const bag = new DisposalBag();
  const order = [];

  const sharedTex = { isTexture: true, userData: { viz3dSharedTexture: true }, dispose() { order.push('WRONG:sharedTex'); } };
  const ownedTex = { isTexture: true, userData: {}, dispose() { order.push('ownedTex'); } };
  const sharedMat = { userData: { viz3dSharedMaterial: true }, map: sharedTex, dispose() { order.push('WRONG:sharedMat'); } };
  const ownedMat = { userData: {}, map: ownedTex, dispose() { order.push('ownedMat'); } };
  const geo = { dispose() { order.push('geo'); } };
  let removedFromParent = false;
  const parent = { remove() { removedFromParent = true; } };
  const obj3d = {
    isObject3D: true,
    parent,
    children: [
      { geometry: geo, material: [ownedMat, sharedMat], children: [] },
    ],
  };

  let listenerActive = false;
  const fakeTarget = {
    addEventListener(type, fn) { listenerActive = true; this._fn = fn; this._type = type; },
    removeEventListener(type, fn) {
      if (this._type === type && this._fn === fn) {
        listenerActive = false;
        order.push('listener');
      }
    },
  };
  const fakeWorker = { terminate() { order.push('worker'); } };

  bag.track(() => order.push('cb-1'));
  bag.trackObject3D(obj3d);
  bag.trackListener(fakeTarget, 'resize', () => {});
  assert.equal(listenerActive, true);
  bag.trackWorker(fakeWorker);
  bag.track(() => { order.push('faulty'); throw new Error('boom'); });
  const disposableObj = { dispose() { order.push('disposable-last'); } };
  bag.add(disposableObj);
  assert.equal(bag.size, 6);

  const errors = bag.flush();
  assert.equal(errors.length, 1);
  assert.equal(errors[0].message, 'boom');
  assert.equal(bag.size, 0);
  assert.equal(listenerActive, false);
  assert.equal(removedFromParent, true);

  assert.deepEqual(order, [
    'disposable-last',
    'faulty',
    'worker',
    'listener',
    'ownedTex',
    'ownedMat',
    'geo',
    'cb-1',
  ]);

  // Idempotent second flush does nothing and throws nothing
  assert.deepEqual(bag.flush(), []);
  assert.equal(order.length, 8);
});

test('EventBus supports on, once, off, unsubscribe handle, safe mutation during emit, and clear', () => {
  const bus = new EventBus();
  const seen = [];

  const unsubWeather = bus.on('onWeatherChange', (e) => seen.push(`w:${e.rain}`));
  bus.once('onThunderStrike', (e) => seen.push(`t:${e.power}`));
  const onSpawn = (e) => {
    seen.push(`s:${e.id}`);
    bus.off('onEntitySpawned', onSpawn);
  };
  bus.on('onEntitySpawned', onSpawn);
  bus.on('onEntitySpawned', (e) => seen.push(`s2:${e.id}`));

  assert.equal(bus.emit('onWeatherChange', { rain: 0.7 }), 1);
  assert.equal(bus.emit('onThunderStrike', { power: 9 }), 1);
  assert.equal(bus.emit('onThunderStrike', { power: 10 }), 0);
  assert.equal(bus.emit('onEntitySpawned', { id: 'uav-1' }), 2);
  assert.equal(bus.emit('onEntitySpawned', { id: 'uav-2' }), 1);

  unsubWeather();
  assert.equal(bus.emit('onWeatherChange', { rain: 0.1 }), 0);
  assert.deepEqual(seen, ['w:0.7', 't:9', 's:uav-1', 's2:uav-1', 's2:uav-2']);

  assert.equal(bus.listenerCount(), 1);
  bus.clear();
  assert.equal(bus.listenerCount(), 0);
});

test('validateSubsystemContract enforces all 6 core slots, 13 atmosphere blackboard fields, and allows custom slots', () => {
  const subs = makeValidSubsystems();
  for (const slot of Object.values(SUBSYSTEM_SLOTS)) {
    const res = validateSubsystemContract(slot, subs[slot], { validateState: true });
    assert.equal(res.ok, true, `Expected valid ${slot}: ${res.errors.join('; ')}`);
    assert.equal(res.isCustom, false);
  }
  assert.equal(ATMOSPHERE_BLACKBOARD_KEYS.length, 13);

  // Missing required method fails & throws under strict mode
  const badTerrain = validateSubsystemContract('terrain', { sampleHeight: () => 0 });
  assert.equal(badTerrain.ok, false);
  assert.deepEqual(badTerrain.missing, ['sampleNormal', 'sampleSurface']);
  assert.throws(
    () => validateSubsystemContract('terrain', { sampleHeight: () => 0 }, { strict: true }),
    TypeError
  );

  // Incomplete atmosphere blackboard caught when validateState: true
  const badAtmos = validateSubsystemContract('atmosphere', {
    ...subs.atmosphere,
    getState: () => ({ hour: 12 }),
  }, { validateState: true });
  assert.equal(badAtmos.ok, false);
  assert.match(badAtmos.errors[0], /missing blackboard field/);

  // Custom extension slots (audio, traffic, scenario) are supported seamlessly
  for (const customSlot of ['audio', 'traffic', 'scenario']) {
    const res = validateSubsystemContract(customSlot, { init() {}, update() {}, dispose() {} });
    assert.equal(res.ok, true);
    assert.equal(res.isCustom, true);
  }

  // Invalid slot identifier rejected
  assert.equal(validateSubsystemContract('123 invalid', {}).ok, false);
});

test('WorldHost schedules L1 -> L2 -> custom topologically, supports hot-swap, and disposes in strict reverse order', async () => {
  const log = [];
  const subs = makeValidSubsystems(log);
  const host = new WorldHost({
    worldId: 'alpine-sandbox',
    meta: { biome: 'alpine' },
    scene: { name: 'MockScene' },
  });

  // Deliberately register out-of-order: custom -> L2 -> L1
  const audio = {
    init(ctx) {
      assert.equal(Object.isFrozen(ctx), true);
      assert.ok(ctx instanceof WorldContext);
      assert.equal(ctx.get('terrain'), subs.terrain);
      ctx.disposables.track(() => log.push('bag:audio-node'));
      log.push('init:audio');
    },
    update(dt) { log.push(`update:audio:${dt}`); },
    dispose() { log.push('dispose:audio'); },
  };
  host.registerSubsystem('audio', audio);
  host.registerSubsystem(SUBSYSTEM_SLOTS.BIOME, subs.biome, { order: 2 });
  host.registerSubsystem(SUBSYSTEM_SLOTS.SPAWNER, subs.spawner, { order: 1 });
  host.registerSubsystem(SUBSYSTEM_SLOTS.STREAMING, subs.streaming, { order: 3 });
  host.registerSubsystem(SUBSYSTEM_SLOTS.PHYSICS, subs.physics, { order: 2 });
  host.registerSubsystem(SUBSYSTEM_SLOTS.ATMOSPHERE, subs.atmosphere, { order: 1 });
  host.registerSubsystem(SUBSYSTEM_SLOTS.TERRAIN, subs.terrain, { order: 0 });

  assert.deepEqual(
    host.listSubsystems().map((s) => s.slot),
    ['terrain', 'atmosphere', 'physics', 'spawner', 'biome', 'streaming', 'audio']
  );

  await host.init();
  assert.equal(host.isInitialized, true);
  assert.deepEqual(log.slice(0, 7), [
    'init:terrain:alpine-sandbox',
    'init:atmosphere',
    'init:physics',
    'init:spawner',
    'init:biome',
    'init:streaming',
    'init:audio',
  ]);

  log.length = 0;
  host.update(0.016, 1.0);
  host.fixedUpdate(0.016);
  assert.deepEqual(log, [
    'update:terrain:0.016',
    'update:atmosphere:0.016',
    'update:biome:0.016',
    'update:audio:0.016',
    'fixed:terrain:0.016',
    'fixed:physics:0.016',
    'step:physics:0.016',
  ]);

  // Hot-swap atmosphere subsystem at runtime: old instance disposed automatically
  log.length = 0;
  const atmosV2 = { ...subs.atmosphere, dispose() { log.push('dispose:atmosphere-v2'); } };
  host.registerSubsystem(SUBSYSTEM_SLOTS.ATMOSPHERE, atmosV2, { order: 1 });
  assert.deepEqual(log, ['dispose:atmosphere']);
  assert.equal(host.get('atmosphere'), atmosV2);

  // Dispose tears down in strict reverse topological order, then flushes DisposalBag
  log.length = 0;
  const errs = host.dispose();
  assert.deepEqual(errs, []);
  assert.equal(host.isDisposed, true);
  assert.deepEqual(log, [
    'dispose:audio',
    'dispose:streaming',
    'dispose:biome',
    'dispose:spawner',
    'dispose:physics',
    'dispose:atmosphere-v2',
    'dispose:terrain',
    'bag:audio-node',
  ]);

  // Idempotent second dispose
  log.length = 0;
  assert.deepEqual(host.dispose(), []);
  assert.deepEqual(log, []);
});

test('LegacyWorldAdapter wraps legacy IWorldMount cleanly into WorldHost with terrain contract bridge', async () => {
  const trace = [];
  const legacyMount = {
    id: 'utsz-campus',
    async load({ scene }) {
      trace.push(`load:${scene.name}`);
      return { spawnPoint: { x: 10, y: 2, z: -5, yaw: 0 } };
    },
    queryGround(x, z) {
      return 2 + 0.1 * x - 0.05 * z;
    },
    update(dt) {
      trace.push(`update:${dt}`);
    },
    dispose() {
      trace.push('dispose:legacy');
    },
  };

  const adapter = adaptLegacyWorld(legacyMount, {
    id: 'utsz-campus',
    tier: 'L3-legacy',
    scene: { name: 'CampusScene' },
  });
  assert.ok(adapter instanceof LegacyWorldAdapter);
  assert.equal(adapter.host.has(SUBSYSTEM_SLOTS.TERRAIN), true);

  await adapter.init();
  assert.deepEqual(adapter.loadResult, { spawnPoint: { x: 10, y: 2, z: -5, yaw: 0 } });

  const terrain = adapter.host.get(SUBSYSTEM_SLOTS.TERRAIN);
  assert.equal(terrain.sampleHeight(10, 0), 3);
  const normal = terrain.sampleNormal(0, 0);
  assert.ok(normal.y > 0.98 && Math.abs(Math.hypot(normal.x, normal.y, normal.z) - 1) < 1e-6);
  assert.equal(terrain.sampleSurface(0, 0).materialId, 'legacy_default');

  adapter.update(0.02, 1.0);
  adapter.dispose();
  assert.deepEqual(trace, ['load:CampusScene', 'update:0.02', 'dispose:legacy']);
});
