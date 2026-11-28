/**
 * @module @viz3d/kit-composition
 * Sub-assembly DAG graph (`CompositionGraph`) + pluggable preview FX registry
 * (`registerPreviewFx` / `runPreviewFx`) decoupling composition previews from any concrete asset.
 */

/**
 * Directed Acyclic Graph for multi-level sub-assembly composition manifests (`version === 1`).
 * Keeps one entry per prototype; each edge describes a placed instance.
 */
export class CompositionGraph {
  /**
   * @param {{ version: number, root: string, nodes: Array<Object> }} data
   */
  constructor(data) {
    if (!data || data.version !== 1 || !Array.isArray(data.nodes)) {
      throw new Error('不支持的依赖清单格式');
    }
    this.root = data.root;
    this.nodes = new Map();
    this.parents = new Map();
    for (const node of data.nodes) {
      if (this.nodes.has(node.id)) throw new Error(`重复的部件 ID：${node.id}`);
      this.nodes.set(node.id, node);
      this.parents.set(node.id, []);
    }
    if (!this.nodes.has(this.root)) throw new Error('找不到根装配');
    for (const node of data.nodes) {
      for (const edge of node.children || []) {
        const incoming = this.parents.get(edge.ref);
        if (!incoming) throw new Error(`找不到部件 ${edge.ref}`);
        incoming.push({ parent: node.id, edge });
      }
    }
    this.counts = new Map();
    const visiting = new Set();
    const count = (id) => {
      if (this.counts.has(id)) return this.counts.get(id);
      if (visiting.has(id)) throw new Error('部件引用形成循环');
      visiting.add(id);
      const parents = this.parents.get(id);
      let n = id === this.root ? 1n : 0n;
      for (const { parent } of parents) n += count(parent);
      visiting.delete(id);
      this.counts.set(id, n);
      return n;
    };
    for (const id of this.nodes.keys()) {
      if (!count(id)) throw new Error(`部件没有装配路径：${id}`);
    }
  }

  /**
   * Enumerate actual instance paths lazily, including shared subassemblies.
   * @param {string} id
   * @returns {Generator<Array<Object>>}
   */
  *paths(id) {
    if (id === this.root) {
      yield [];
      return;
    }
    const parents = this.parents.get(id) || [];
    for (const { parent, edge } of parents) {
      for (const prefix of this.paths(parent)) yield [...prefix, edge];
    }
  }

  /**
   * Case-insensitive multi-token search across node labels and IDs.
   * @param {string} query
   * @returns {Array<Object>}
   */
  search(query) {
    const words = String(query || '').toLocaleLowerCase().trim().split(/\s+/).filter(Boolean);
    if (words.length === 0) return [...this.nodes.values()];
    return [...this.nodes.values()].filter((node) => {
      const text = `${node.label || ''} ${node.id || ''}`.toLocaleLowerCase();
      return words.every((word) => text.includes(word));
    });
  }
}

// ---------------------------------------------------------------------------
// Pluggable Preview FX Registry (zero hard-coded asset imports!)
// ---------------------------------------------------------------------------

/**
 * @callback PreviewFxHandler
 * @param {Object} viewer Viewer instance exposing `scene`, `_currentModel`, `renderer`, etc.
 * @param {Object} [context] Optional context (`{ entry, part, preview }`)
 * @returns {(() => void)|void} Optional cleanup/stop callback
 */

/** @type {Map<string, PreviewFxHandler>} */
const _previewFxRegistry = new Map();

/**
 * Register a named preview FX handler (e.g. an asset's `showcase.js` registers its own
 * custom shader/orbital preview effect without coupling the host or composition panel).
 * @param {string} type Unique FX identifier (e.g. `'space.jihuan.core-orb'`)
 * @param {PreviewFxHandler} fn
 * @returns {() => void} Unregister function
 */
export function registerPreviewFx(type, fn) {
  if (typeof type !== 'string' || !type.trim()) {
    throw new Error('[kit-composition] registerPreviewFx requires a non-empty type string');
  }
  if (typeof fn !== 'function') {
    throw new Error(`[kit-composition] registerPreviewFx("${type}") requires a function`);
  }
  const key = type.trim();
  _previewFxRegistry.set(key, fn);
  return () => {
    if (_previewFxRegistry.get(key) === fn) {
      _previewFxRegistry.delete(key);
    }
  };
}

/**
 * Unregister a preview FX handler by type.
 * @param {string} type
 * @returns {boolean}
 */
export function unregisterPreviewFx(type) {
  return _previewFxRegistry.delete(type);
}

/**
 * Lookup a registered preview FX handler.
 * @param {string} type
 * @returns {PreviewFxHandler|null}
 */
export function getPreviewFx(type) {
  return _previewFxRegistry.get(type) || null;
}

/**
 * List all currently registered preview FX types.
 * @returns {Array<string>}
 */
export function listPreviewFx() {
  return [..._previewFxRegistry.keys()];
}

/**
 * Run a registered preview FX against a viewer instance.
 * Always returns a safe `stop()` cleanup function even if `type` is unregistered or throws.
 * @param {string|Array<string>|null|undefined} types One or more FX type keys to run
 * @param {Object} viewer
 * @param {Object} [context]
 * @returns {() => void} Cleanup callback
 */
export function runPreviewFx(types, viewer, context = {}) {
  const keys = Array.isArray(types) ? types : (types ? [types] : []);
  const stops = [];

  for (let i = 0; i < keys.length; i++) {
    const key = keys[i];
    const fn = _previewFxRegistry.get(key);
    if (!fn) continue;
    try {
      const stop = fn(viewer, context);
      if (typeof stop === 'function') stops.push(stop);
    } catch (err) {
      console.warn(`[kit-composition] Preview FX "${key}" failed:`, err);
    }
  }

  let stopped = false;
  return () => {
    if (stopped) return;
    stopped = true;
    for (let i = stops.length - 1; i >= 0; i--) {
      try {
        stops[i]();
      } catch (err) {
        console.warn('[kit-composition] Preview FX cleanup failed:', err);
      }
    }
  };
}
