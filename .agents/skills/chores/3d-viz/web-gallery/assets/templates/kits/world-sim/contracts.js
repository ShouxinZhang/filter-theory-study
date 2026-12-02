/**
 * @viz3d/kit-world-sim — L0 Pure Subsystem Contracts & Runtime Validator.
 *
 * Strictly zero business logic and zero L1/L2/L3 imports.
 * Defines the canonical subsystem slots, layer DAG order, 7-element atmosphere
 * read-only blackboard schema, and lightweight contract validation.
 */

export const SUBSYSTEM_LAYERS = Object.freeze({
  L0: 0,
  L1: 1,
  L2: 2,
  CUSTOM: 3,
});

export const SUBSYSTEM_SLOTS = Object.freeze({
  TERRAIN: 'terrain',
  ATMOSPHERE: 'atmosphere',
  PHYSICS: 'physics',
  BIOME: 'biome',
  SPAWNER: 'spawner',
  STREAMING: 'streaming',
});

export const CORE_SUBSYSTEM_SLOT_LIST = Object.freeze(Object.values(SUBSYSTEM_SLOTS));

export const DEFAULT_SLOT_LAYERS = Object.freeze({
  [SUBSYSTEM_SLOTS.TERRAIN]: SUBSYSTEM_LAYERS.L1,
  [SUBSYSTEM_SLOTS.ATMOSPHERE]: SUBSYSTEM_LAYERS.L1,
  [SUBSYSTEM_SLOTS.PHYSICS]: SUBSYSTEM_LAYERS.L1,
  [SUBSYSTEM_SLOTS.BIOME]: SUBSYSTEM_LAYERS.L2,
  [SUBSYSTEM_SLOTS.SPAWNER]: SUBSYSTEM_LAYERS.L2,
  [SUBSYSTEM_SLOTS.STREAMING]: SUBSYSTEM_LAYERS.L2,
});

/**
 * 7-element atmosphere read-only blackboard keys
 * (wind, rain, snow, thunder, cloud, fog, haze/glow + solar/lunar/surface accumulation).
 */
export const ATMOSPHERE_BLACKBOARD_KEYS = Object.freeze([
  'hour',
  'sunDir',
  'moonDir',
  'windVec3',
  'gust',
  'rain',
  'snow',
  'thunder',
  'cloudCover',
  'fogDensity',
  'hazeGlow',
  'wetness',
  'snowAccum',
]);

/**
 * Create a clean read-only default atmosphere blackboard snapshot.
 * @param {Partial<Record<string, any>>} [overrides]
 */
export function createDefaultAtmosphereState(overrides = null) {
  const state = {
    hour: 10.5,
    sunDir: Object.freeze([0.45, 0.78, 0.43]),
    moonDir: Object.freeze([-0.45, -0.78, -0.43]),
    windVec3: Object.freeze([1.8, 0, 0.6]),
    gust: 0.15,
    rain: 0,
    snow: 0,
    thunder: 0,
    cloudCover: 0.25,
    fogDensity: 0.0004,
    hazeGlow: 0.18,
    wetness: 0,
    snowAccum: 0,
  };
  if (overrides && typeof overrides === 'object') {
    for (const key of ATMOSPHERE_BLACKBOARD_KEYS) {
      if (overrides[key] !== undefined) {
        state[key] = overrides[key];
      }
    }
  }
  return Object.freeze(state);
}

/**
 * Minimal runtime contracts for the 6 core world-sim subsystems.
 * Note: `physics` aligns with `@viz3d/kit-physics` (Rapier 0.21.0 `createWorldPhysics`)
 * plus unified `raycast(origin, dir, maxDist)` for Mode B placement/picking.
 */
export const SUBSYSTEM_CONTRACTS = Object.freeze({
  [SUBSYSTEM_SLOTS.TERRAIN]: Object.freeze({
    slot: SUBSYSTEM_SLOTS.TERRAIN,
    layer: SUBSYSTEM_LAYERS.L1,
    requiredMethods: Object.freeze(['sampleHeight', 'sampleNormal', 'sampleSurface']),
    optionalMethods: Object.freeze(['init', 'update', 'fixedUpdate', 'dispose']),
    signatures: Object.freeze({
      sampleHeight: 'sampleHeight(x, z, refY?) => number',
      sampleNormal: 'sampleNormal(x, z, out?) => { x, y, z }',
      sampleSurface: 'sampleSurface(x, z) => { materialId, roughness?, slope?, wetness? }',
    }),
  }),
  [SUBSYSTEM_SLOTS.ATMOSPHERE]: Object.freeze({
    slot: SUBSYSTEM_SLOTS.ATMOSPHERE,
    layer: SUBSYSTEM_LAYERS.L1,
    requiredMethods: Object.freeze([
      'setTimeOfDay',
      'setPreset',
      'setWeather',
      'getState',
      'sampleWind',
      'getEnvTexture',
    ]),
    optionalMethods: Object.freeze(['init', 'update', 'fixedUpdate', 'dispose']),
    stateFields: ATMOSPHERE_BLACKBOARD_KEYS,
    signatures: Object.freeze({
      setTimeOfDay: 'setTimeOfDay(hour) => void',
      setPreset: 'setPreset(id) => void',
      setWeather: 'setWeather(spec) => void',
      getState: 'getState() => Readonly<AtmosphereBlackboard>',
      sampleWind: 'sampleWind(x, y, z, t) => { x, y, z }',
      getEnvTexture: 'getEnvTexture() => THREE.Texture | null',
    }),
  }),
  [SUBSYSTEM_SLOTS.PHYSICS]: Object.freeze({
    slot: SUBSYSTEM_SLOTS.PHYSICS,
    layer: SUBSYSTEM_LAYERS.L1,
    requiredMethods: Object.freeze([
      'step',
      'raycast',
      'addBox',
      'addTrimesh',
      'addHeightfield',
      'removeOwner',
      'dispose',
    ]),
    optionalMethods: Object.freeze(['init', 'update', 'fixedUpdate', 'groundAt', 'moveCharacter', 'stats']),
    signatures: Object.freeze({
      step: 'step(dt) => void',
      raycast: 'raycast(origin, dir, maxDist) => Hit | null',
      addBox: 'addBox(center, halfExtents, options?) => Collider',
      addTrimesh: 'addTrimesh(vertices, indices, options?) => Collider',
      addHeightfield: 'addHeightfield(rows, cols, heights, scale, options?) => Collider',
      removeOwner: 'removeOwner(owner) => void',
      dispose: 'dispose() => void',
    }),
  }),
  [SUBSYSTEM_SLOTS.BIOME]: Object.freeze({
    slot: SUBSYSTEM_SLOTS.BIOME,
    layer: SUBSYSTEM_LAYERS.L2,
    requiredMethods: Object.freeze(['updateWind', 'setLodCamera', 'dispose']),
    optionalMethods: Object.freeze(['init', 'update', 'fixedUpdate']),
    signatures: Object.freeze({
      updateWind: 'updateWind(windVec, dt) => void',
      setLodCamera: 'setLodCamera(camera) => void',
      dispose: 'dispose() => void',
    }),
  }),
  [SUBSYSTEM_SLOTS.SPAWNER]: Object.freeze({
    slot: SUBSYSTEM_SLOTS.SPAWNER,
    layer: SUBSYSTEM_LAYERS.L2,
    requiredMethods: Object.freeze([
      'spawn',
      'remove',
      'listEntities',
      'possess',
      'serializeScene',
      'loadScene',
      'dispose',
    ]),
    optionalMethods: Object.freeze(['init', 'update', 'fixedUpdate']),
    signatures: Object.freeze({
      spawn: 'spawn(assetId, transform, opts?) => EntityRecord',
      remove: 'remove(entityId) => boolean',
      listEntities: 'listEntities() => Array<EntityRecord>',
      possess: 'possess(entityId) => boolean',
      serializeScene: 'serializeScene() => Object',
      loadScene: 'loadScene(data) => Promise<void> | void',
      dispose: 'dispose() => void',
    }),
  }),
  [SUBSYSTEM_SLOTS.STREAMING]: Object.freeze({
    slot: SUBSYSTEM_SLOTS.STREAMING,
    layer: SUBSYSTEM_LAYERS.L2,
    requiredMethods: Object.freeze(['getCache', 'setCache', 'dispose']),
    optionalMethods: Object.freeze(['init', 'update', 'fixedUpdate', 'deleteCache', 'clearCache']),
    signatures: Object.freeze({
      getCache: 'getCache(key) => any',
      setCache: 'setCache(key, val) => void',
      dispose: 'dispose() => void',
    }),
  }),
});

const SLOT_NAME_RE = /^[a-z][a-z0-9_-]{0,47}$/i;

export function isCoreSubsystemSlot(slot) {
  return typeof slot === 'string' && Object.prototype.hasOwnProperty.call(SUBSYSTEM_CONTRACTS, slot);
}

/**
 * Validate a subsystem implementation against its L0 contract.
 * Supports all 6 core slots plus arbitrary custom extension slots (e.g. `audio`, `traffic`, `scenario`).
 *
 * @param {string} slot
 * @param {any} impl
 * @param {{ strict?: boolean, validateState?: boolean }} [options]
 * @returns {{ ok: boolean, slot: string, isCustom: boolean, missing: string[], errors: string[] }}
 */
export function validateSubsystemContract(slot, impl, options = {}) {
  const errors = [];
  const missing = [];
  const isCustom = !isCoreSubsystemSlot(slot);

  if (typeof slot !== 'string' || !SLOT_NAME_RE.test(slot)) {
    errors.push(`Invalid subsystem slot name: ${String(slot)}`);
  }

  if (!impl || (typeof impl !== 'object' && typeof impl !== 'function')) {
    errors.push(`Subsystem '${String(slot)}' implementation must be a non-null object`);
  } else if (!isCustom) {
    const contract = SUBSYSTEM_CONTRACTS[slot];
    for (const method of contract.requiredMethods) {
      if (typeof impl[method] !== 'function') {
        missing.push(method);
      }
    }
    if (missing.length > 0) {
      errors.push(`Subsystem '${slot}' missing required method(s): ${missing.join(', ')}`);
    }

    if (slot === SUBSYSTEM_SLOTS.ATMOSPHERE && options.validateState && typeof impl.getState === 'function') {
      const st = impl.getState();
      if (!st || typeof st !== 'object') {
        errors.push(`Subsystem 'atmosphere' getState() must return an object`);
      } else {
        const missingFields = ATMOSPHERE_BLACKBOARD_KEYS.filter((k) => !(k in st));
        if (missingFields.length > 0) {
          errors.push(`Subsystem 'atmosphere' getState() missing blackboard field(s): ${missingFields.join(', ')}`);
        }
      }
    }
  }

  const result = {
    ok: errors.length === 0,
    slot: String(slot),
    isCustom,
    missing,
    errors,
  };

  if (!result.ok && options.strict) {
    throw new TypeError(`[kit-world-sim] Contract violation for '${slot}': ${errors.join('; ')}`);
  }

  return result;
}
