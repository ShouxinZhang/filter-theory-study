/**
 * @viz3d/kit-world-sim — Ultra-Thin L0 World Simulation Microkernel (<= 320 lines).
 * Zero L1/L2/L3 imports, zero Three.js dependency, zero mesh logic.
 */
import { SUBSYSTEM_LAYERS, SUBSYSTEM_SLOTS, DEFAULT_SLOT_LAYERS, validateSubsystemContract } from './contracts.js';
export * from './contracts.js';

function disposeObjectTreeSafe(root) {
  if (!root || typeof root !== 'object') return;
  root.parent?.remove?.(root);
  const geos = new Set(), mats = new Set(), texs = new Set();
  const visit = (node) => {
    if (!node || typeof node !== 'object') return;
    if (typeof node.geometry?.dispose === 'function') geos.add(node.geometry);
    const list = Array.isArray(node.material) ? node.material : (node.material ? [node.material] : []);
    for (const mat of list) {
      if (!mat || mat.userData?.viz3dSharedMaterial || mats.has(mat)) continue;
      mats.add(mat);
      for (const val of Object.values(mat)) {
        if (val?.isTexture && !val.userData?.viz3dSharedTexture && typeof val.dispose === 'function') texs.add(val);
      }
    }
    if (Array.isArray(node.children)) node.children.forEach(visit);
  };
  visit(root);
  texs.forEach((t) => t.dispose());
  mats.forEach((m) => m.dispose?.());
  geos.forEach((g) => g.dispose());
}

/** Deterministic LIFO resource bag (Three.js/DOM/Worker/callbacks). Idempotent & exception-isolated. */
export class DisposalBag {
  constructor() { this._entries = []; }
  get size() { return this._entries.length; }

  track(resource) {
    if (resource == null) return resource;
    if (typeof resource === 'function') this._entries.push({ token: resource, release: resource });
    else if (typeof resource.terminate === 'function') this._entries.push({ token: resource, release: () => resource.terminate() });
    else if (resource.isObject3D || (Array.isArray(resource.children) && typeof resource.dispose !== 'function')) {
      this._entries.push({ token: resource, release: () => disposeObjectTreeSafe(resource) });
    } else if (typeof resource.dispose === 'function') this._entries.push({ token: resource, release: () => resource.dispose() });
    else throw new TypeError('[DisposalBag] Resource must be a function, Worker, Object3D, or have dispose()');
    return resource;
  }

  add(resource) { return this.track(resource); }
  trackObject3D(obj) { if (obj) this._entries.push({ token: obj, release: () => disposeObjectTreeSafe(obj) }); return obj; }
  trackWorker(worker) { if (worker?.terminate) this._entries.push({ token: worker, release: () => worker.terminate() }); return worker; }

  trackListener(target, type, handler, options) {
    if (!target || typeof target.addEventListener !== 'function') return null;
    target.addEventListener(type, handler, options);
    const release = () => target.removeEventListener(type, handler, options);
    this._entries.push({ token: release, release });
    return release;
  }

  untrack(token) {
    const idx = this._entries.findIndex((e) => e.token === token);
    if (idx === -1) return false;
    this._entries.splice(idx, 1);
    return true;
  }

  flush() {
    const items = this._entries.splice(0, this._entries.length);
    const errors = [];
    for (let i = items.length - 1; i >= 0; i--) {
      try { items[i].release(); } catch (err) { errors.push(err); }
    }
    return errors;
  }

  dispose() { return this.flush(); }
}

/** Minimal synchronous pub/sub bus for decoupled cross-subsystem signals. */
export class EventBus {
  constructor() { this._listeners = new Map(); }

  on(event, handler) {
    if (typeof handler !== 'function') throw new TypeError('[EventBus] Handler must be a function');
    let set = this._listeners.get(event);
    if (!set) { set = new Set(); this._listeners.set(event, set); }
    set.add(handler);
    return () => this.off(event, handler);
  }

  once(event, handler) {
    if (typeof handler !== 'function') throw new TypeError('[EventBus] Handler must be a function');
    const wrapper = (payload) => { this.off(event, wrapper); handler(payload); };
    wrapper._origin = handler;
    return this.on(event, wrapper);
  }

  off(event, handler) {
    const set = this._listeners.get(event);
    if (!set) return;
    if (!set.delete(handler)) {
      for (const fn of set) { if (fn._origin === handler) { set.delete(fn); break; } }
    }
    if (set.size === 0) this._listeners.delete(event);
  }

  emit(event, payload) {
    const set = this._listeners.get(event);
    if (!set || set.size === 0) return 0;
    const snapshot = Array.from(set);
    for (let i = 0; i < snapshot.length; i++) snapshot[i](payload);
    return snapshot.length;
  }

  listenerCount(event) {
    if (event !== undefined) return this._listeners.get(event)?.size || 0;
    let total = 0;
    for (const set of this._listeners.values()) total += set.size;
    return total;
  }

  clear(event) {
    if (event === undefined) this._listeners.clear();
    else this._listeners.delete(event);
  }
}

/** Read-only service locator blackboard injected into subsystems. */
export class WorldContext {
  constructor({ worldId = 'world', meta = {}, scene = null, camera = null, renderer = null, events, disposables, lookup }) {
    this.worldId = String(worldId);
    this.meta = Object.freeze({ ...(meta || {}) });
    this.scene = scene;
    this.camera = camera;
    this.renderer = renderer;
    this.events = events;
    this.disposables = disposables;
    this._lookup = lookup;
    Object.freeze(this);
  }
  get(slot) { return this._lookup.get(slot) || null; }
  has(slot) { return this._lookup.has(slot); }
  slots() { return Object.freeze(Array.from(this._lookup.keys())); }
}

/** Topological world lifecycle host (L1 -> L2 -> custom init/update; LIFO reverse dispose). */
export class WorldHost {
  constructor({ worldId = 'world', meta = {}, scene = null, camera = null, renderer = null, strictContracts = true } = {}) {
    this.worldId = String(worldId);
    this.events = new EventBus();
    this.disposables = new DisposalBag();
    this._strictContracts = Boolean(strictContracts);
    this._seq = 0;
    this._initialized = false;
    this._disposed = false;
    this._records = new Map();
    this._plugins = new Map();
    this._sorted = [];
    this.context = new WorldContext({
      worldId: this.worldId, meta, scene, camera, renderer,
      events: this.events, disposables: this.disposables, lookup: this._plugins,
    });
  }

  get isInitialized() { return this._initialized; }
  get isDisposed() { return this._disposed; }

  _rebuildSchedule() {
    this._sorted = Array.from(this._records.values()).sort(
      (a, b) => (a.layer - b.layer) || (a.order - b.order) || (a.seq - b.seq)
    );
  }

  registerSubsystem(slot, plugin, opts = {}) {
    if (this._disposed) throw new Error('[WorldHost] Cannot register subsystem on a disposed WorldHost');
    if (!opts.skipValidation) {
      validateSubsystemContract(slot, plugin, { strict: this._strictContracts, validateState: Boolean(opts.validateState) });
    }
    const prev = this._records.get(slot);
    if (prev && this._initialized) prev.plugin?.dispose?.(this.context);
    const defLayer = Object.prototype.hasOwnProperty.call(DEFAULT_SLOT_LAYERS, slot)
      ? DEFAULT_SLOT_LAYERS[slot] : SUBSYSTEM_LAYERS.CUSTOM;
    const layer = Number.isFinite(opts.layer) ? opts.layer : defLayer;
    const order = Number.isFinite(opts.order) ? opts.order : 0;
    this._records.set(slot, { slot, plugin, layer, order, seq: this._seq++ });
    this._plugins.set(slot, plugin);
    this._rebuildSchedule();
    return this;
  }

  unregisterSubsystem(slot) {
    const rec = this._records.get(slot);
    if (!rec) return false;
    this._records.delete(slot);
    this._plugins.delete(slot);
    this._rebuildSchedule();
    if (this._initialized) rec.plugin?.dispose?.(this.context);
    return true;
  }

  get(slot) { return this._plugins.get(slot) || null; }
  has(slot) { return this._plugins.has(slot); }
  listSubsystems() { return this._sorted.map(({ slot, layer, order }) => ({ slot, layer, order })); }

  async init() {
    if (this._disposed) throw new Error('[WorldHost] Cannot init a disposed WorldHost');
    if (this._initialized) return this.context;
    for (const rec of this._sorted) {
      if (typeof rec.plugin?.init === 'function') await rec.plugin.init(this.context);
    }
    this._initialized = true;
    this.events.emit('world:init', { worldId: this.worldId, slots: this.context.slots() });
    return this.context;
  }

  update(dt, elapsed = 0) {
    if (!this._initialized || this._disposed) return;
    for (let i = 0; i < this._sorted.length; i++) this._sorted[i].plugin?.update?.(dt, elapsed, this.context);
  }

  fixedUpdate(fixedDt) {
    if (!this._initialized || this._disposed) return;
    for (let i = 0; i < this._sorted.length; i++) this._sorted[i].plugin?.fixedUpdate?.(fixedDt, this.context);
  }

  dispose() {
    if (this._disposed) return [];
    this._disposed = true;
    this._initialized = false;
    this.events.emit('world:beforeDispose', { worldId: this.worldId });
    const errors = [];
    for (let i = this._sorted.length - 1; i >= 0; i--) {
      try { this._sorted[i].plugin?.dispose?.(this.context); } catch (err) { errors.push(err); }
    }
    this._records.clear();
    this._plugins.clear();
    this._sorted = [];
    errors.push(...this.disposables.flush());
    this.events.clear();
    return errors;
  }
}

/** Zero-invasion adapter wrapping any legacy `IWorldMount` into a `WorldHost`. */
export class LegacyWorldAdapter {
  constructor(legacyMount, opts = {}) {
    if (!legacyMount || typeof legacyMount !== 'object') {
      throw new TypeError('[LegacyWorldAdapter] legacyMount must be an object');
    }
    this.legacyMount = legacyMount;
    this.id = opts.id || legacyMount.id || 'legacy-world';
    this.tier = opts.tier || 'legacy';
    this.loadResult = null;
    this.host = new WorldHost({
      worldId: this.id,
      meta: { ...(opts.meta || {}), tier: this.tier, legacy: true },
      scene: opts.scene || null, camera: opts.camera || null, renderer: opts.renderer || null,
    });
    const tq = opts.terrainQuery || null;
    const sampleH = (x, z, refY = 0) => (
      typeof tq?.sampleHeight === 'function' ? tq.sampleHeight(x, z, refY)
        : typeof legacyMount.queryGround === 'function' ? legacyMount.queryGround(x, z, refY)
          : typeof legacyMount.queryGroundY === 'function' ? legacyMount.queryGroundY(x, z, refY) : 0
    );
    this.host.registerSubsystem(SUBSYSTEM_SLOTS.TERRAIN, {
      sampleHeight: sampleH,
      sampleNormal(x, z, out = { x: 0, y: 1, z: 0 }) {
        if (typeof tq?.sampleNormal === 'function') return tq.sampleNormal(x, z, out);
        if (typeof legacyMount.queryGroundNormal === 'function') return legacyMount.queryGroundNormal(x, z, 0, out);
        const e = 0.45;
        const dx = (sampleH(x + e, z) - sampleH(x - e, z)) / (2 * e);
        const dz = (sampleH(x, z + e) - sampleH(x, z - e)) / (2 * e);
        const len = Math.hypot(-dx, 1, -dz) || 1;
        out.x = -dx / len; out.y = 1 / len; out.z = -dz / len;
        return out;
      },
      sampleSurface(x, z) {
        return typeof tq?.sampleSurface === 'function' ? tq.sampleSurface(x, z) : { materialId: 'legacy_default', roughness: 0.85 };
      },
    });
    const self = this;
    this.host.registerSubsystem('legacy-mount', {
      async init(ctx) {
        if (typeof legacyMount.load === 'function') {
          self.loadResult = await legacyMount.load({ scene: ctx.scene, camera: ctx.camera, renderer: ctx.renderer, context: ctx });
        }
      },
      update(dt, elapsed, ctx) { legacyMount.update?.(dt, { elapsed, context: ctx }); },
      dispose() { legacyMount.dispose?.(); },
    });
  }
  init() { return this.host.init(); }
  update(dt, elapsed = 0) { this.host.update(dt, elapsed); }
  fixedUpdate(fixedDt) { this.host.fixedUpdate(fixedDt); }
  dispose() { return this.host.dispose(); }
}

export function adaptLegacyWorld(legacyMount, opts = {}) {
  return new LegacyWorldAdapter(legacyMount, opts);
}
