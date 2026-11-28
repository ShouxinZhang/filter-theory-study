/**
 * @module @viz3d/kit-registry
 * Registry loader, dynamic ES Module actor loader with safe fallbacks, and Three.js disposal utilities.
 * Zero coupling to any gallery/playtest host or concrete asset path.
 */

/**
 * @typedef {Object} AssetEntries
 * @property {string|null} [showcase] Relative path to single-asset showcase ES module
 * @property {string|null} [playtest] Relative path to single-asset playtest ES module
 * @property {string|null} [composition] Relative path to composition DAG JSON
 */

/**
 * @typedef {Object} RegistryAsset
 * @property {string} id
 * @property {string} name
 * @property {string} category
 * @property {string} [subcategory]
 * @property {string} glb
 * @property {string} [url]
 * @property {string} [path]
 * @property {Object} [render]
 * @property {Object} [presentation]
 * @property {AssetEntries} [entries]
 * @property {Object|null} [capabilities]
 * @property {Object} [stats]
 */

/**
 * @typedef {Object} NormalizedRegistry
 * @property {string} schema
 * @property {string|null} generatedAt
 * @property {number} totalAssets
 * @property {Array<Object>} categories
 * @property {Object|null} importmap
 * @property {Array<RegistryAsset>} assets
 * @property {Map<string, RegistryAsset>} byId
 * @property {Object<string, RegistryAsset>} assetsMap
 * @property {(id: string) => RegistryAsset|null} getAsset
 */

/**
 * @typedef {Object} NormalizedWorldsRegistry
 * @property {string} schema
 * @property {string|null} generatedAt
 * @property {number} totalWorlds
 * @property {Array<Object>} worlds
 * @property {Map<string, Object>} byId
 * @property {(id: string) => Object|null} getWorld
 */

const _moduleCache = new Map();

/**
 * Resolve a relative resource URL against an explicit base or document.baseURI.
 * @param {string} relativePath
 * @param {string} [baseUrl]
 * @returns {string}
 */
export function resolveAssetUrl(relativePath, baseUrl) {
  if (!relativePath) return '';
  if (/^(?:https?:|data:|blob:|\/)/i.test(relativePath)) {
    return relativePath;
  }
  const base = baseUrl
    || (typeof document !== 'undefined' && document.baseURI)
    || (typeof location !== 'undefined' && location.href)
    || 'http://localhost/';
  try {
    return new URL(relativePath, base).href;
  } catch {
    return relativePath;
  }
}

/**
 * Normalize either v3.0.0 registry.json (assets array) or legacy v2.0.0 manifest.json (assets dict).
 * @param {Object} raw
 * @returns {NormalizedRegistry}
 */
export function normalizeRegistry(raw) {
  const src = raw && typeof raw === 'object' ? raw : {};
  const list = Array.isArray(src.assets)
    ? src.assets
    : (src.assets && typeof src.assets === 'object' ? Object.values(src.assets) : []);

  const byId = new Map();
  const assetsMap = {};
  const assets = [];

  for (let i = 0; i < list.length; i++) {
    const item = list[i];
    if (!item || !item.id) continue;
    const normalized = {
      ...item,
      glb: item.glb || item.url || (item.path ? `./assets/${item.path}` : ''),
      url: item.url || item.glb || (item.path ? `./assets/${item.path}` : ''),
      render: item.render || item.presentation || null,
      presentation: item.presentation || item.render || null,
      entries: {
        showcase: item.entries?.showcase ?? null,
        playtest: item.entries?.playtest ?? null,
        composition: item.entries?.composition ?? item.composition ?? null,
      },
      stats: item.stats || {
        bytes: item.bytes ?? 0,
        meshes: item.meshes ?? 0,
        triangles: item.triangles ?? 0,
        bboxMeters: item.bboxMeters ?? null,
      },
    };
    assets.push(normalized);
    byId.set(normalized.id, normalized);
    assetsMap[normalized.id] = normalized;
  }

  return {
    schema: src.schema || src.schemaVersion || '3.0.0',
    generatedAt: src.generatedAt || null,
    totalAssets: assets.length,
    categories: Array.isArray(src.categories) ? src.categories : [],
    importmap: src.importmap || null,
    assets,
    byId,
    assetsMap,
    getAsset(id) {
      return byId.get(id) || null;
    },
  };
}

/**
 * Fetch and normalize the read-only asset registry (default `./assets/registry.json`),
 * with optional fallback to legacy `./assets/manifest.json`.
 * @param {string} [url='./assets/registry.json']
 * @param {{ signal?: AbortSignal, fallbackManifestUrl?: string|null, baseUrl?: string }} [options]
 * @returns {Promise<NormalizedRegistry>}
 */
export async function fetchRegistry(
  url = './assets/registry.json',
  { signal, fallbackManifestUrl = './assets/manifest.json', baseUrl } = {}
) {
  const primaryHref = resolveAssetUrl(url, baseUrl);
  try {
    const res = await fetch(primaryHref, { signal, cache: 'no-cache' });
    if (res.ok) {
      const json = await res.json();
      return normalizeRegistry(json);
    }
    if (!fallbackManifestUrl) {
      throw new Error(`Registry HTTP ${res.status} (${primaryHref})`);
    }
  } catch (err) {
    if (signal?.aborted || !fallbackManifestUrl) throw err;
  }

  const fbHref = resolveAssetUrl(fallbackManifestUrl, baseUrl);
  const fbRes = await fetch(fbHref, { signal, cache: 'no-cache' });
  if (!fbRes.ok) {
    throw new Error(`Registry fallback HTTP ${fbRes.status} (${fbHref})`);
  }
  const fbJson = await fbRes.json();
  return normalizeRegistry(fbJson);
}

/**
 * Fetch and normalize the independent worlds registry (default `./worlds/registry.json`).
 * @param {string} [url='./worlds/registry.json']
 * @param {{ signal?: AbortSignal, baseUrl?: string, allowMissing?: boolean }} [options]
 * @returns {Promise<NormalizedWorldsRegistry>}
 */
export async function fetchWorldsRegistry(
  url = './worlds/registry.json',
  { signal, baseUrl, allowMissing = false } = {}
) {
  const href = resolveAssetUrl(url, baseUrl);
  try {
    const res = await fetch(href, { signal, cache: 'no-cache' });
    if (!res.ok) {
      if (allowMissing && res.status === 404) {
        return {
          schema: '1.0.0',
          generatedAt: null,
          totalWorlds: 0,
          worlds: [],
          byId: new Map(),
          getWorld: () => null,
        };
      }
      throw new Error(`Worlds registry HTTP ${res.status} (${href})`);
    }
    const raw = await res.json();
    const list = Array.isArray(raw?.worlds)
      ? raw.worlds
      : (raw?.worlds && typeof raw.worlds === 'object' ? Object.values(raw.worlds) : []);
    const byId = new Map();
    for (let i = 0; i < list.length; i++) {
      const w = list[i];
      if (w && w.id) byId.set(w.id, w);
    }
    return {
      schema: raw?.schema || '1.0.0',
      generatedAt: raw?.generatedAt || null,
      totalWorlds: list.length,
      worlds: list,
      byId,
      getWorld(id) {
        return byId.get(id) || null;
      },
    };
  } catch (err) {
    if (allowMissing && !signal?.aborted) {
      return {
        schema: '1.0.0',
        generatedAt: null,
        totalWorlds: 0,
        worlds: [],
        byId: new Map(),
        getWorld: () => null,
      };
    }
    throw err;
  }
}

/**
 * Create a minimal default IShowcaseActor for static assets without a custom `showcase.js`.
 * @param {RegistryAsset|null} [asset=null]
 */
export function createDefaultShowcaseActor(asset = null) {
  return {
    id: asset?.id || 'default.showcase',
    isDefaultFallback: true,
    async mount() {},
    update() {},
    getActions() {
      return [];
    },
    dispose() {},
  };
}

/**
 * Create a minimal default IPlaytestActor for static assets without a custom `playtest.js`.
 * @param {RegistryAsset|null} [asset=null]
 */
export function createDefaultPlaytestActor(asset = null) {
  let _root = null;
  let _spawnPos = { x: 0, y: 0, z: 0, yaw: 0 };

  return {
    id: asset?.id || 'default.playtest',
    isDefaultFallback: true,
    recommendedWorlds: ['firing-range'],
    async mount(ctx = {}) {
      _root = ctx.root || null;
      if (ctx.spawn) {
        this.placeAtSpawn(ctx.spawn);
      }
    },
    placeAtSpawn(spawn = { x: 0, y: 0, z: 0, yaw: 0 }) {
      _spawnPos = {
        x: Number.isFinite(spawn?.x) ? spawn.x : 0,
        y: Number.isFinite(spawn?.y) ? spawn.y : 0,
        z: Number.isFinite(spawn?.z) ? spawn.z : 0,
        yaw: Number.isFinite(spawn?.yaw) ? spawn.yaw : 0,
      };
      if (_root) {
        _root.position.set(_spawnPos.x, _spawnPos.y, _spawnPos.z);
        _root.rotation.set(0, _spawnPos.yaw, 0);
      }
    },
    resetPosition() {
      this.placeAtSpawn(_spawnPos);
    },
    update() {},
    getPosition(out) {
      if (out && _root) return out.copy(_root.position);
      return _root ? _root.position.clone() : null;
    },
    getHeadingYaw() {
      return _root ? _root.rotation.y : _spawnPos.yaw;
    },
    getSpeed() {
      return 0;
    },
    getStatusText() {
      return '静态检视';
    },
    getStatusMode() {
      return 'ready';
    },
    getActions() {
      return [];
    },
    dispose() {
      _root = null;
    },
  };
}

/**
 * Dynamically `import()` an actor/world ES Module entry with caching and graceful fallback.
 * If the module exports a factory function (`createActor` / default function), returns it as-is
 * or invokes it when `instantiate` is true.
 *
 * @param {string|null|undefined} entryUrl Relative or absolute module URL
 * @param {{
 *   baseUrl?: string,
 *   fallback?: Object|(() => Object)|null,
 *   cache?: boolean,
 *   instantiateArgs?: Array<any>|null,
 *   onError?: (err: Error, href: string) => void
 * }} [options]
 * @returns {Promise<Object>}
 */
export async function loadActorModule(
  entryUrl,
  { baseUrl, fallback = null, cache = true, instantiateArgs = null, onError } = {}
) {
  const resolveFallback = () => {
    if (typeof fallback === 'function') return fallback();
    if (fallback && typeof fallback === 'object') return fallback;
    return createDefaultShowcaseActor();
  };

  if (!entryUrl || typeof entryUrl !== 'string') {
    return resolveFallback();
  }

  const href = resolveAssetUrl(entryUrl, baseUrl);
  try {
    let mod;
    if (cache && _moduleCache.has(href)) {
      mod = _moduleCache.get(href);
    } else {
      mod = await import(href);
      if (cache) _moduleCache.set(href, mod);
    }

    const exported = mod?.default ?? mod?.actor ?? mod;
    if (typeof exported === 'function' && Array.isArray(instantiateArgs)) {
      return exported(...instantiateArgs);
    }
    return exported || resolveFallback();
  } catch (err) {
    if (typeof onError === 'function') {
      onError(err, href);
    } else {
      console.warn(`[kit-registry] Failed to load actor module "${href}", using fallback:`, err);
    }
    return resolveFallback();
  }
}

/**
 * Clear cached actor ES module references (useful for hot-reload debugging).
 */
export function clearActorModuleCache() {
  _moduleCache.clear();
}

/**
 * Recursively dispose geometries, materials, and textures on a Three.js Object3D subtree.
 * @param {import('three').Object3D|null|undefined} root
 */
export function disposeObject3D(root) {
  if (!root || typeof root.traverse !== 'function') return;
  const geometries = new Set();
  const materials = new Set();
  const textures = new Set();

  root.traverse((obj) => {
    if (obj.geometry) geometries.add(obj.geometry);
    if (obj.material) {
      const list = Array.isArray(obj.material) ? obj.material : [obj.material];
      for (let i = 0; i < list.length; i++) {
        const mat = list[i];
        if (!mat) continue;
        materials.add(mat);
        for (const key in mat) {
          const val = mat[key];
          if (val && typeof val === 'object' && val.isTexture) {
            textures.add(val);
          }
        }
      }
    }
  });

  for (const tex of textures) tex.dispose?.();
  for (const mat of materials) mat.dispose?.();
  for (const geo of geometries) geo.dispose?.();
}
