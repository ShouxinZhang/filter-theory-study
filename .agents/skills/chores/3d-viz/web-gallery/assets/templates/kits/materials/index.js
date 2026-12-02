/**
 * @module @viz3d/kit-materials
 * Standalone ES Module runtime for Viz3D Public Shared PBR Material Library & Live Skinning:
 * - Cached `assets/materials/registry.json` fetching & multi-tier legacy material name indexing
 * - Global singleton shared `THREE.Texture` & `THREE.MeshStandardMaterial` pools (zero duplicate decoding)
 * - Lossless `WeakMap` original-material snapshot per `Object3D` root (single & multi-material meshes)
 * - Slot inspection, per-slot hot material override, one-click idempotent theme presets,
 *   100% lossless reset, and JSON override recipe export/import
 * - Safe preservation of `WindowGlow_*` night-lighting contracts, `shadowSide`, `castShadow`, `receiveShadow`
 *
 * Depends ONLY on `'three'`. Zero coupling to any gallery/playtest host or concrete asset path.
 * Compatible with both browser ESM and Node 22 ESM test sandboxes.
 */
import * as THREE from 'three';

/**
 * @typedef {Object} MaterialPbrParams
 * @property {string} [color]
 * @property {string} [previewColor]
 * @property {number} [roughness]
 * @property {number} [metalness]
 * @property {number} [meanRoughness]
 * @property {number} [meanMetalness]
 * @property {number} [opacity]
 * @property {boolean} [transparent]
 * @property {string} [emissive]
 * @property {number} [emissiveIntensity]
 * @property {number} [envMapIntensity]
 * @property {number} [normalScale]
 * @property {number} [ior]
 * @property {number} [clearcoat]
 * @property {number} [clearcoatRoughness]
 * @property {number} [iridescence]
 * @property {number} [iridescenceIOR]
 * @property {[number, number]} [iridescenceThicknessRange]
 */

/**
 * @typedef {Object} MaterialEntry
 * @property {string} id
 * @property {string} label
 * @property {string} [description]
 * @property {string} category
 * @property {string[]} [legacyNames]
 * @property {MaterialPbrParams} pbr
 * @property {{ basecolor?: string, normal?: string, orm?: string }} maps
 * @property {string} [swatch]
 * @property {[number, number]} [repeat]
 * @property {boolean} [isGlass]
 * @property {boolean} [isEmissive]
 */

/**
 * @typedef {Object} ThemePreset
 * @property {string} id
 * @property {string} label
 * @property {string} [subtitle]
 * @property {string} [accentColor]
 * @property {boolean} [isReset]
 * @property {boolean} [skipEmissive]
 * @property {Record<string, string>} [categoryMap]
 * @property {Record<string, string>} [materialMap]
 * @property {Array<{ pattern: string, target: string }>} [keywordRules]
 */

/**
 * @typedef {Object} MaterialRegistry
 * @property {number} version
 * @property {string} schema
 * @property {string} revision
 * @property {string} baseUrl
 * @property {string} registryUrl
 * @property {Array<{ id: string, label: string, order?: number }>} categories
 * @property {Record<string, MaterialEntry>} materials
 * @property {Record<string, ThemePreset>} presets
 * @property {any} [terrainHdArrays]
 * @property {Map<string, MaterialEntry>} _byId
 * @property {Map<string, string>} _byLegacyLower
 * @property {Map<string, ThemePreset>} _presetsById
 */

/**
 * @typedef {Object} MaterialSlotInfo
 * @property {string} slotKey
 * @property {string} materialName
 * @property {string|null} matchedMaterialId
 * @property {string|null} activeMaterialId
 * @property {string} category
 * @property {number} meshCount
 * @property {boolean} isEmissive
 * @property {boolean} isGlass
 * @property {string} previewColor
 */

const DEFAULT_BASE_URL = './assets/materials/';
const FALLBACK_PREVIEW_RGB = 0x9aa3b2;
const DEFAULT_WHITE_RGB = 0xffffff;
const UV_VARIANT_RE = /_uv[\d.]+$/i;
const BLENDER_DEDUP_RE = /\.\d{3,}$/;
const GLASS_NAME_RE = /glass|windowglass|glaz|crystal_clear|translucent|balustrade/i;
const EMISSIVE_NAME_RE = /windowglow|nightglow|sanctumglow|lantern|beacon|runwaylight|streetlight|lampglow|navlight|led_|oled_|sacred_flame|solar_flame|emissive/i;
const SPECIAL_PROTECTED_RE = /water|pond|poolwater|lotus|koi|coral|leaf|grass|lawn|carpet|rug|leather|velvet|linen|fabric|cushion|screen|editor|画面|display|signage|scoreboard|cloud|flame|skin|face|flesh|eyeball|bark|foliage|canopy|petal|optics_coating/i;

/** @type {Map<string, Promise<MaterialRegistry|null>>} */
const _registryPromiseCache = new Map();

/** @type {MaterialRegistry|null} */
let _activeRegistry = null;

/** @type {Map<string, THREE.Texture>} */
const _textureCache = new Map();

/** @type {Map<string, THREE.MeshStandardMaterial>} */
const _sharedMaterialCache = new Map();

/** @type {THREE.TextureLoader|null} */
let _textureLoader = null;

/**
 * Per-Object3D-root lossless snapshot & override state.
 * @type {WeakMap<THREE.Object3D, {
 *   meshOriginals: Map<THREE.Mesh, THREE.Material | THREE.Material[]>,
 *   slots: Map<string, {
 *     slotKey: string,
 *     materialName: string,
 *     originalMaterial: THREE.Material,
 *     matchedMaterialId: string|null,
 *     category: string,
 *     isEmissive: boolean,
 *     isGlass: boolean,
 *     previewColor: string,
 *     bindings: Array<{ mesh: THREE.Mesh, index: number, castShadow: boolean, receiveShadow: boolean }>,
 *   }>,
 *   overrides: Map<string, string>,
 *   activePresetId: string|null,
 * }>}
 */
const _rootStates = new WeakMap();

/* ========================================================================== *
 * Internal Helpers
 * ========================================================================== */

function isBrowserImageEnv() {
  return typeof document !== 'undefined' || typeof createImageBitmap === 'function';
}

function ensureTrailingSlash(url) {
  if (!url) return DEFAULT_BASE_URL;
  return url.endsWith('/') ? url : `${url}/`;
}

/**
 * Resolve a relative URL cleanly in both browser and Node ESM runtimes.
 * @param {string} relativePath
 * @param {string} [baseUrl]
 * @returns {string}
 */
export function resolveMaterialAssetUrl(relativePath, baseUrl) {
  if (!relativePath || typeof relativePath !== 'string') return '';
  if (/^(?:https?:|data:|blob:|file:)/i.test(relativePath)) {
    return relativePath;
  }
  const effectiveBase = baseUrl
    || _activeRegistry?.baseUrl
    || (typeof document !== 'undefined' && document.baseURI)
    || (typeof location !== 'undefined' && location.href)
    || 'http://localhost/';
  try {
    return new URL(relativePath, effectiveBase).href;
  } catch {
    if (effectiveBase.endsWith('/')) return `${effectiveBase}${relativePath}`;
    return `${effectiveBase}/${relativePath}`;
  }
}

function normalizeRegistryEndpoints(baseUrlOrRegistryUrl) {
  const raw = (baseUrlOrRegistryUrl && typeof baseUrlOrRegistryUrl === 'string')
    ? baseUrlOrRegistryUrl.trim()
    : DEFAULT_BASE_URL;

  const docBase = (typeof document !== 'undefined' && document.baseURI)
    || (typeof location !== 'undefined' && location.href)
    || 'http://localhost/';

  let resolved;
  try {
    resolved = new URL(raw, docBase).href;
  } catch {
    resolved = raw;
  }

  if (/registry\.json(?:[?#].*)?$/i.test(resolved)) {
    const baseUrl = resolved.replace(/registry\.json(?:[?#].*)?$/i, '');
    return { registryUrl: resolved, baseUrl: ensureTrailingSlash(baseUrl) };
  }
  const baseUrl = ensureTrailingSlash(resolved);
  return { registryUrl: `${baseUrl}registry.json`, baseUrl };
}

function stripMaterialSuffixes(name) {
  let clean = String(name || '').trim();
  // Strip repeated Blender dedup suffixes (.001) and estate_lib UV suffixes (_uv0.55)
  let prev = '';
  while (clean !== prev) {
    prev = clean;
    clean = clean.replace(BLENDER_DEDUP_RE, '').replace(UV_VARIANT_RE, '');
  }
  return clean;
}

function colorToHex(colorLike) {
  if (colorLike && typeof colorLike.getHexString === 'function') {
    return `#${colorLike.getHexString()}`;
  }
  if (typeof colorLike === 'string' && /^#[0-9a-f]{6}$/i.test(colorLike)) {
    return colorLike.toLowerCase();
  }
  return `#${FALLBACK_PREVIEW_RGB.toString(16).padStart(6, '0')}`;
}

function isZeroEmissiveHex(val) {
  return !val || (typeof val === 'string' && /^#?0{6}$/i.test(val.trim()));
}

function detectIsEmissive(mat, matchedEntry) {
  if (matchedEntry?.isEmissive) return true;
  const name = String(mat?.name || '');
  if (EMISSIVE_NAME_RE.test(name)) return true;
  if (mat && mat.emissive && typeof mat.emissive.r === 'number') {
    const lum = mat.emissive.r * 0.299 + mat.emissive.g * 0.587 + mat.emissive.b * 0.114;
    const intensity = Number.isFinite(mat.emissiveIntensity) ? mat.emissiveIntensity : 1.0;
    if (lum * intensity > 0.22) return true;
  }
  return false;
}

function detectIsGlass(mat, matchedEntry) {
  if (matchedEntry?.isGlass) return true;
  const name = String(mat?.name || '');
  if (GLASS_NAME_RE.test(name)) return true;
  if (mat && mat.transparent && Number.isFinite(mat.opacity) && mat.opacity < 0.92) {
    return true;
  }
  if (mat && Number.isFinite(mat.transmission) && mat.transmission > 0.15) {
    return true;
  }
  return false;
}

function inferCategoryFromName(name, isGlass, isEmissive) {
  if (isEmissive) return 'emissive';
  if (isGlass) return 'glass';
  const low = String(name || '').toLowerCase();
  if (/roof|tile|ridge|wadang|wallcap|shingle|slate|membrane|epoxy/.test(low)) return 'roof';
  if (/olive|tactical|naval|hull|ordnance|brass|casing|jacket|tire|tread|rubber|epdm|caterpillar|hazard/.test(low)) {
    return 'military_industrial';
  }
  if (/metal|steel|alum|gold|chrome|copper|bronze|iron|brass|mullion|titanium|pewter/.test(low)) {
    return 'metal_tech';
  }
  if (/wood|teak|oak|walnut|cedar|ebony|timber|plank|rock|basalt|ground|dirt|mud|gravel|grass|sand/.test(low)) {
    return 'wood_stone';
  }
  if (/stone|marble|travertine|concrete|brick|lacquer|jade|granite|paver|asphalt|runway|plaster|wall|facade|plinth/.test(low)) {
    return 'facade';
  }
  return 'other';
}

/**
 * Normalize raw `registry.json` into an indexed `MaterialRegistry`.
 * Accepts both dictionary and array forms for `materials` and `presets`.
 * @param {any} raw
 * @param {string} baseUrl
 * @param {string} registryUrl
 * @returns {MaterialRegistry|null}
 */
function normalizeMaterialRegistry(raw, baseUrl, registryUrl) {
  if (!raw || typeof raw !== 'object') return null;

  /** @type {Record<string, MaterialEntry>} */
  const materials = {};
  /** @type {Map<string, MaterialEntry>} */
  const byId = new Map();
  /** @type {Map<string, string>} */
  const byLegacyLower = new Map();

  const rawMats = Array.isArray(raw.materials)
    ? raw.materials
    : (raw.materials && typeof raw.materials === 'object' ? Object.values(raw.materials) : []);

  for (let i = 0; i < rawMats.length; i++) {
    const item = rawMats[i];
    if (!item || typeof item !== 'object' || !item.id) continue;
    const entry = {
      ...item,
      id: String(item.id),
      label: item.label || String(item.id),
      category: item.category || 'facade',
      legacyNames: Array.isArray(item.legacyNames) ? item.legacyNames.slice() : [],
      pbr: { ...(item.pbr || {}) },
      maps: { ...(item.maps || {}) },
      repeat: Array.isArray(item.repeat) && item.repeat.length >= 2
        ? [Number(item.repeat[0]) || 1, Number(item.repeat[1]) || 1]
        : [1, 1],
      isGlass: Boolean(item.isGlass),
      isEmissive: Boolean(item.isEmissive),
    };
    materials[entry.id] = entry;
    byId.set(entry.id, entry);
    byLegacyLower.set(entry.id.toLowerCase(), entry.id);
    for (let j = 0; j < entry.legacyNames.length; j++) {
      const alias = String(entry.legacyNames[j] || '').trim();
      if (alias) {
        byLegacyLower.set(alias.toLowerCase(), entry.id);
      }
    }
  }

  /** @type {Record<string, ThemePreset>} */
  const presets = {};
  /** @type {Map<string, ThemePreset>} */
  const presetsById = new Map();

  const rawPresets = Array.isArray(raw.presets)
    ? raw.presets
    : (raw.presets && typeof raw.presets === 'object' ? Object.values(raw.presets) : []);

  for (let i = 0; i < rawPresets.length; i++) {
    const p = rawPresets[i];
    if (!p || typeof p !== 'object' || !p.id) continue;
    const preset = {
      ...p,
      id: String(p.id),
      label: p.label || String(p.id),
      isReset: Boolean(p.isReset),
      skipEmissive: p.skipEmissive !== false,
      categoryMap: { ...(p.categoryMap || {}) },
      materialMap: { ...(p.materialMap || {}) },
      keywordRules: Array.isArray(p.keywordRules) ? p.keywordRules.slice() : [],
    };
    presets[preset.id] = preset;
    presetsById.set(preset.id, preset);
  }

  const normalizedBase = ensureTrailingSlash(baseUrl || DEFAULT_BASE_URL);
  return {
    version: Number(raw.version) || 1,
    schema: raw.schema || 'viz3d.material-registry/1.0',
    revision: String(raw.revision || 'dev'),
    generatedAt: raw.generatedAt || null,
    textureResolution: Number(raw.textureResolution) || 512,
    swatchResolution: Number(raw.swatchResolution) || 160,
    materialCount: byId.size,
    categories: Array.isArray(raw.categories) ? raw.categories.slice() : [],
    materials,
    presets,
    terrainHdArrays: raw.terrainHdArrays && typeof raw.terrainHdArrays === 'object'
      ? {
          ...raw.terrainHdArrays,
          rhChannels: Array.isArray(raw.terrainHdArrays.rhChannels)
            ? raw.terrainHdArrays.rhChannels.slice()
            : ['roughness', 'height', 'ao'],
          reservedMatIds: raw.terrainHdArrays.reservedMatIds && typeof raw.terrainHdArrays.reservedMatIds === 'object'
            ? { ...raw.terrainHdArrays.reservedMatIds }
            : {},
          layers: Array.isArray(raw.terrainHdArrays.layers)
            ? raw.terrainHdArrays.layers.map((l) => (l && typeof l === 'object' ? { ...l } : l))
            : [],
        }
      : null,
    baseUrl: normalizedBase,
    registryUrl: registryUrl || `${normalizedBase}registry.json`,
    _byId: byId,
    _byLegacyLower: byLegacyLower,
    _presetsById: presetsById,
  };
}

function getTextureLoader() {
  if (!_textureLoader) {
    _textureLoader = new THREE.TextureLoader();
  }
  return _textureLoader;
}

/**
 * Load or retrieve a singleton shared `THREE.Texture` from the global cache.
 * Never decodes or allocates a duplicate texture for the same URL + colorSpace + repeat.
 * @param {string} relativeMapPath
 * @param {{ baseUrl: string, colorSpace: string, repeat: [number, number], anisotropy: number }} cfg
 * @returns {THREE.Texture|null}
 */
function getOrLoadSharedTexture(relativeMapPath, cfg) {
  if (!relativeMapPath) return null;
  const url = resolveMaterialAssetUrl(relativeMapPath, cfg.baseUrl);
  if (!url) return null;

  const repU = cfg.repeat?.[0] ?? 1;
  const repV = cfg.repeat?.[1] ?? 1;
  const cacheKey = `${url}|${cfg.colorSpace}|${repU}x${repV}`;
  const cached = _textureCache.get(cacheKey);
  if (cached) return cached;

  /** @type {THREE.Texture} */
  let tex;
  if (isBrowserImageEnv()) {
    tex = getTextureLoader().load(url);
  } else {
    // Headless Node ESM sandbox fallback: lightweight Texture preserving full metadata
    tex = new THREE.Texture();
  }

  tex.colorSpace = cfg.colorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(repU, repV);
  tex.flipY = false;
  tex.anisotropy = Math.max(1, Number(cfg.anisotropy) || 4);
  tex.userData = {
    ...(tex.userData || {}),
    viz3dSharedTexture: true,
    sourceUrl: url,
    relativePath: relativeMapPath,
  };
  tex.needsUpdate = true;

  _textureCache.set(cacheKey, tex);
  return tex;
}

/* ========================================================================== *
 * Public Registry API
 * ========================================================================== */

/**
 * Register a pre-loaded registry JSON object directly (useful for SSR/Node tests).
 * @param {any} rawRegistry
 * @param {string} [baseUrl='./assets/materials/']
 * @returns {MaterialRegistry|null}
 */
export function setMaterialRegistry(rawRegistry, baseUrl = DEFAULT_BASE_URL) {
  const { baseUrl: normBase, registryUrl } = normalizeRegistryEndpoints(baseUrl);
  const reg = normalizeMaterialRegistry(rawRegistry, normBase, registryUrl);
  if (reg) {
    _activeRegistry = reg;
    _registryPromiseCache.set(registryUrl, Promise.resolve(reg));
  }
  return reg;
}

/**
 * Return the most recently loaded/registered `MaterialRegistry` synchronously (or `null`).
 * @returns {MaterialRegistry|null}
 */
export function getCachedMaterialRegistry() {
  return _activeRegistry;
}

/**
 * Fetch and cache `assets/materials/registry.json`.
 * Accepts either a directory URL (`./assets/materials/`) or a direct `registry.json` URL.
 * Gracefully returns `null` on offline/404/parse error without throwing.
 *
 * @param {string} [baseUrl='./assets/materials/']
 * @param {{ signal?: AbortSignal, forceRefresh?: boolean, fetcher?: typeof fetch }} [opts]
 * @returns {Promise<MaterialRegistry|null>}
 */
export async function loadMaterialRegistry(baseUrl = DEFAULT_BASE_URL, opts = {}) {
  const { signal, forceRefresh = false, fetcher } = opts || {};
  const { registryUrl, baseUrl: normBase } = normalizeRegistryEndpoints(baseUrl);

  if (!forceRefresh && _registryPromiseCache.has(registryUrl)) {
    const cached = await _registryPromiseCache.get(registryUrl);
    if (cached) _activeRegistry = cached;
    return cached;
  }

  const doFetch = typeof fetcher === 'function' ? fetcher : (typeof fetch === 'function' ? fetch : null);
  if (!doFetch) {
    return _activeRegistry;
  }

  const promise = (async () => {
    try {
      const res = await doFetch(registryUrl, { signal, cache: 'no-cache' });
      if (!res || !res.ok) return null;
      const json = await res.json();
      const reg = normalizeMaterialRegistry(json, normBase, registryUrl);
      if (reg) _activeRegistry = reg;
      return reg;
    } catch {
      if (signal?.aborted) {
        _registryPromiseCache.delete(registryUrl);
      }
      return null;
    }
  })();

  _registryPromiseCache.set(registryUrl, promise);
  return promise;
}

/**
 * Clear in-memory registry, texture, and shared material caches.
 * @param {{ dispose?: boolean }} [opts]
 */
export function clearMaterialLibraryCache({ dispose = false } = {}) {
  if (dispose) {
    for (const mat of _sharedMaterialCache.values()) {
      mat.dispose?.();
    }
    for (const tex of _textureCache.values()) {
      tex.dispose?.();
    }
  }
  _registryPromiseCache.clear();
  _sharedMaterialCache.clear();
  _textureCache.clear();
  _activeRegistry = null;
}

/**
 * Inspect cache stats for diagnostics/telemetry.
 * @returns {{ sharedMaterials: number, sharedTextures: number, activeRevision: string|null }}
 */
export function getMaterialLibraryStats() {
  return {
    sharedMaterials: _sharedMaterialCache.size,
    sharedTextures: _textureCache.size,
    activeRevision: _activeRegistry?.revision || null,
  };
}

/* ========================================================================== *
 * Material Name Matching & Global Shared Material Pool
 * ========================================================================== */

/**
 * Match a raw GLB/Three.js material (or material name) to a registered shared `materialId`.
 * @param {string | THREE.Material | null | undefined} nameOrMaterial
 * @param {MaterialRegistry|null} [registry]
 * @returns {string|null}
 */
export function resolveMaterialIdFromName(nameOrMaterial, registry = _activeRegistry) {
  const reg = registry || _activeRegistry;
  if (!reg) return null;

  // 1. Explicit semantic binding via extras / userData (`viz3dMaterialId`)
  if (nameOrMaterial && typeof nameOrMaterial === 'object') {
    const explicit = nameOrMaterial.userData?.viz3dMaterialId
      || nameOrMaterial.userData?.extras?.viz3dMaterialId;
    if (explicit && reg._byId.has(explicit)) {
      return explicit;
    }
  }

  const rawName = typeof nameOrMaterial === 'string'
    ? nameOrMaterial
    : String(nameOrMaterial?.name || '');
  if (!rawName) return null;

  const exactLow = rawName.trim().toLowerCase();
  if (reg._byLegacyLower.has(exactLow)) {
    return reg._byLegacyLower.get(exactLow) || null;
  }

  // 2. Strip `_uv0.55` and Blender `.001` suffixes
  const stripped = stripMaterialSuffixes(rawName);
  const strippedLow = stripped.toLowerCase();
  if (reg._byLegacyLower.has(strippedLow)) {
    return reg._byLegacyLower.get(strippedLow) || null;
  }

  // 3. Substring check for standard estate_lib prefixes (e.g. `Mat_stone_travertine_white`)
  for (const id of reg._byId.keys()) {
    if (strippedLow.includes(id.toLowerCase())) {
      return id;
    }
  }

  return null;
}

/**
 * Return a globally shared singleton `THREE.MeshStandardMaterial` instance for `matId`.
 * Automatically wires `SRGBColorSpace` `basecolor.webp`, `NoColorSpace` `normal.webp` & `orm.webp`
 * (sharing the exact same `orm.webp` `THREE.Texture` across `aoMap`, `roughnessMap`, `metalnessMap`).
 *
 * @param {string} matId
 * @param {{
 *   registry?: MaterialRegistry|null,
 *   baseUrl?: string,
 *   anisotropy?: number,
 *   repeat?: [number, number],
 *   side?: THREE.Side,
 *   clone?: boolean,
 * }} [opts]
 * @returns {THREE.MeshStandardMaterial}
 */
export function getSharedMaterial(matId, opts = {}) {
  const reg = opts?.registry || _activeRegistry;
  if (!reg) {
    throw new Error(`[@viz3d/kit-materials] Registry not loaded. Call loadMaterialRegistry() before getSharedMaterial('${matId}').`);
  }
  const entry = reg._byId.get(matId);
  if (!entry) {
    throw new Error(`[@viz3d/kit-materials] Unknown material id '${matId}'.`);
  }

  const baseUrl = ensureTrailingSlash(opts?.baseUrl || reg.baseUrl || DEFAULT_BASE_URL);
  const repeat = Array.isArray(opts?.repeat) && opts.repeat.length >= 2
    ? [Number(opts.repeat[0]) || 1, Number(opts.repeat[1]) || 1]
    : entry.repeat;
  const side = opts?.side !== undefined
    ? opts.side
    : (entry.isGlass ? THREE.DoubleSide : THREE.FrontSide);
  const anisotropy = Number(opts?.anisotropy) || 4;

  const defaultRep = repeat[0] === entry.repeat[0] && repeat[1] === entry.repeat[1];
  const defaultSide = side === (entry.isGlass ? THREE.DoubleSide : THREE.FrontSide);
  const cacheKey = (defaultRep && defaultSide && baseUrl === reg.baseUrl)
    ? `${reg.revision}::${matId}`
    : `${reg.revision}::${matId}|${baseUrl}|${repeat[0]}x${repeat[1]}|s${side}`;

  let mat = _sharedMaterialCache.get(cacheKey);
  if (!mat) {
    const pbr = entry.pbr || {};
    const baseTex = getOrLoadSharedTexture(entry.maps?.basecolor, {
      baseUrl,
      colorSpace: THREE.SRGBColorSpace,
      repeat,
      anisotropy,
    });
    const normTex = getOrLoadSharedTexture(entry.maps?.normal, {
      baseUrl,
      colorSpace: THREE.NoColorSpace,
      repeat,
      anisotropy,
    });
    const ormTex = getOrLoadSharedTexture(entry.maps?.orm, {
      baseUrl,
      colorSpace: THREE.NoColorSpace,
      repeat,
      anisotropy,
    });

    const ns = Number.isFinite(pbr.normalScale) ? pbr.normalScale : 1.0;
    const isTransparent = Boolean(pbr.transparent || entry.isGlass || (Number.isFinite(pbr.opacity) && pbr.opacity < 0.999));

    const matParams = {
      name: entry.id,
      color: new THREE.Color(pbr.color || DEFAULT_WHITE_RGB),
      roughness: Number.isFinite(pbr.roughness) ? pbr.roughness : 1.0,
      metalness: Number.isFinite(pbr.metalness) ? pbr.metalness : 1.0,
      opacity: Number.isFinite(pbr.opacity) ? pbr.opacity : 1.0,
      transparent: isTransparent,
      depthWrite: !entry.isGlass,
      side,
      map: baseTex,
      normalMap: normTex,
      normalScale: new THREE.Vector2(ns, ns),
      aoMap: ormTex,
      aoMapIntensity: 0.65,
      roughnessMap: ormTex,
      metalnessMap: ormTex,
      envMapIntensity: Number.isFinite(pbr.envMapIntensity) ? pbr.envMapIntensity : 1.0,
    };

    const needsPhysical = (Number.isFinite(pbr.clearcoat) && pbr.clearcoat > 0)
      || (Number.isFinite(pbr.iridescence) && pbr.iridescence > 0);

    if (needsPhysical && typeof THREE.MeshPhysicalMaterial === 'function') {
      if (Number.isFinite(pbr.clearcoat)) {
        matParams.clearcoat = pbr.clearcoat;
      }
      if (Number.isFinite(pbr.clearcoatRoughness)) {
        matParams.clearcoatRoughness = pbr.clearcoatRoughness;
      }
      if (Number.isFinite(pbr.iridescence)) {
        matParams.iridescence = pbr.iridescence;
      }
      if (Number.isFinite(pbr.iridescenceIOR)) {
        matParams.iridescenceIOR = pbr.iridescenceIOR;
      }
      if (Number.isFinite(pbr.ior)) {
        matParams.ior = pbr.ior;
      }
      mat = new THREE.MeshPhysicalMaterial(matParams);
      if (Array.isArray(pbr.iridescenceThicknessRange) && pbr.iridescenceThicknessRange.length >= 2) {
        const rMin = Number(pbr.iridescenceThicknessRange[0]);
        const rMax = Number(pbr.iridescenceThicknessRange[1]);
        if ('iridescenceThicknessMinimum' in mat && 'iridescenceThicknessMaximum' in mat) {
          mat.iridescenceThicknessMinimum = rMin;
          mat.iridescenceThicknessMaximum = rMax;
        } else {
          mat.iridescenceThicknessRange = [rMin, rMax];
        }
      }
    } else {
      mat = new THREE.MeshStandardMaterial(matParams);
    }

    if (entry.isEmissive) {
      mat.emissive = new THREE.Color(pbr.emissive || DEFAULT_WHITE_RGB);
      mat.emissiveMap = baseTex;
      mat.emissiveIntensity = Number.isFinite(pbr.emissiveIntensity) ? pbr.emissiveIntensity : 1.8;
    } else if (!isZeroEmissiveHex(pbr.emissive) && pbr.emissiveIntensity > 0) {
      mat.emissive = new THREE.Color(pbr.emissive);
      mat.emissiveIntensity = pbr.emissiveIntensity;
    }

    // Prevent self-shadow acne on opaque architectural shells (matches zones_buildings.js)
    if (!isTransparent) {
      mat.shadowSide = THREE.FrontSide;
    }

    mat.userData = {
      viz3dMaterialId: entry.id,
      viz3dSharedMaterial: true,
      viz3dCategory: entry.category,
      viz3dLabel: entry.label,
      isGlass: Boolean(entry.isGlass),
      isEmissive: Boolean(entry.isEmissive),
      registryRevision: reg.revision,
    };

    _sharedMaterialCache.set(cacheKey, mat);
  }

  return opts?.clone ? mat.clone() : mat;
}

/* ========================================================================== *
 * Model Slot Inspection & Lossless Snapshot Management
 * ========================================================================== */

function ensureRootState(root, registry = _activeRegistry) {
  if (!root || typeof root.traverse !== 'function') {
    throw new Error('[@viz3d/kit-materials] Expected a Three.js Object3D root.');
  }
  const existing = _rootStates.get(root);
  if (existing) {
    // Re-match unresolved slots if registry became available after initial scan
    if (registry) {
      for (const slot of existing.slots.values()) {
        if (!slot.matchedMaterialId) {
          const mid = resolveMaterialIdFromName(slot.originalMaterial, registry);
          if (mid) {
            slot.matchedMaterialId = mid;
            const entry = registry._byId.get(mid);
            if (entry) {
              slot.category = entry.category;
              slot.isGlass = detectIsGlass(slot.originalMaterial, entry);
              slot.isEmissive = detectIsEmissive(slot.originalMaterial, entry);
            }
          }
        }
      }
    }
    return existing;
  }

  const meshOriginals = new Map();
  const slots = new Map();
  const unnamedIdMap = new Map();
  let unnamedSeq = 0;

  root.traverse((node) => {
    if (!node || !node.isMesh || !node.material) return;
    const origMat = node.material;
    const isArr = Array.isArray(origMat);
    meshOriginals.set(node, isArr ? origMat.slice() : origMat);

    const mats = isArr ? origMat : [origMat];
    for (let idx = 0; idx < mats.length; idx++) {
      const m = mats[idx];
      if (!m) continue;

      const rawName = String(m.name || '').trim();
      let slotKey;
      let displayName;
      if (rawName) {
        slotKey = rawName;
        displayName = rawName;
      } else {
        if (!unnamedIdMap.has(m)) {
          unnamedSeq += 1;
          unnamedIdMap.set(m, `__unnamed_mat_${unnamedSeq}`);
        }
        slotKey = unnamedIdMap.get(m);
        displayName = `Material #${unnamedSeq}`;
      }

      let slot = slots.get(slotKey);
      if (!slot) {
        const matchedId = resolveMaterialIdFromName(m, registry);
        const matchedEntry = (registry && matchedId) ? registry._byId.get(matchedId) : null;
        const isGlass = detectIsGlass(m, matchedEntry);
        const isEmissive = detectIsEmissive(m, matchedEntry);
        const category = matchedEntry?.category || inferCategoryFromName(displayName, isGlass, isEmissive);
        const previewColor = matchedEntry?.pbr?.previewColor || colorToHex(m.color);

        slot = {
          slotKey,
          materialName: displayName,
          originalMaterial: m,
          matchedMaterialId: matchedId,
          category,
          isEmissive,
          isGlass,
          previewColor,
          bindings: [],
        };
        slots.set(slotKey, slot);
      }

      slot.bindings.push({
        mesh: node,
        index: isArr ? idx : -1,
        castShadow: Boolean(node.castShadow),
        receiveShadow: Boolean(node.receiveShadow),
      });
    }
  });

  const state = {
    meshOriginals,
    slots,
    overrides: new Map(),
    activePresetId: null,
  };
  _rootStates.set(root, state);
  return state;
}

export function refreshModelMaterialSlots(root) {
  // A wardrobe swap changes the mesh topology of a still-live actor.
  resetMaterialOverrides(root);
  _rootStates.delete(root);
}

/**
 * Inspect all unique material slots under `root`, capturing a lossless snapshot on first visit.
 * @param {THREE.Object3D} root
 * @param {{ registry?: MaterialRegistry|null }} [opts]
 * @returns {MaterialSlotInfo[]}
 */
export function inspectModelMaterialSlots(root, opts = {}) {
  const reg = opts?.registry || _activeRegistry;
  const state = ensureRootState(root, reg);
  /** @type {MaterialSlotInfo[]} */
  const out = [];
  for (const slot of state.slots.values()) {
    out.push({
      slotKey: slot.slotKey,
      materialName: slot.materialName,
      matchedMaterialId: slot.matchedMaterialId,
      activeMaterialId: state.overrides.get(slot.slotKey) || null,
      category: slot.category,
      meshCount: slot.bindings.length,
      isEmissive: slot.isEmissive,
      isGlass: slot.isGlass,
      previewColor: slot.previewColor,
    });
  }
  return out;
}

/* ========================================================================== *
 * Live Material Override, One-Click Theme Presets & Lossless Reset
 * ========================================================================== */

function assignSlotMaterial(slot, nextMaterial) {
  let changed = 0;
  for (let i = 0; i < slot.bindings.length; i++) {
    const b = slot.bindings[i];
    const mesh = b.mesh;
    if (!mesh) continue;
    if (b.index >= 0 && Array.isArray(mesh.material)) {
      if (mesh.material[b.index] !== nextMaterial) {
        mesh.material[b.index] = nextMaterial;
        changed += 1;
      }
    } else if (mesh.material !== nextMaterial) {
      mesh.material = nextMaterial;
      changed += 1;
    }
    // Preserve mesh shadow flags untouched
    mesh.castShadow = b.castShadow;
    mesh.receiveShadow = b.receiveShadow;
  }
  return changed;
}

/**
 * Hot-override a material slot on `root` with a shared PBR material from the public library.
 * Pass `targetMatId = null` (or `'__original__'`) to restore just that single slot.
 *
 * @param {THREE.Object3D} root
 * @param {string} slotKey
 * @param {string|null} targetMatId
 * @param {{ registry?: MaterialRegistry|null, baseUrl?: string, anisotropy?: number }} [opts]
 * @returns {{ slotKey: string, targetMatId: string|null, changedMeshes: number, material: THREE.Material|null }}
 */
export function applyMaterialOverride(root, slotKey, targetMatId, opts = {}) {
  const reg = opts?.registry || _activeRegistry;
  const state = ensureRootState(root, reg);
  const slot = state.slots.get(slotKey);
  if (!slot) {
    return { slotKey, targetMatId: null, changedMeshes: 0, material: null };
  }

  // Restore single slot to original material
  if (!targetMatId || targetMatId === '__original__') {
    const changedMeshes = assignSlotMaterial(slot, slot.originalMaterial);
    state.overrides.delete(slotKey);
    return {
      slotKey,
      targetMatId: null,
      changedMeshes,
      material: slot.originalMaterial,
    };
  }

  const sharedMat = getSharedMaterial(targetMatId, {
    registry: reg,
    baseUrl: opts?.baseUrl,
    anisotropy: opts?.anisotropy,
  });

  const changedMeshes = assignSlotMaterial(slot, sharedMat);
  state.overrides.set(slotKey, targetMatId);
  return {
    slotKey,
    targetMatId,
    changedMeshes,
    material: sharedMat,
  };
}

function resolvePresetTargetForSlot(slot, preset, registry) {
  const matMap = preset.materialMap || {};
  const catMap = preset.categoryMap || {};
  const rules = preset.keywordRules || [];

  // 1. Emissive / WindowGlow protection unless explicitly remapped in materialMap
  if (slot.isEmissive && preset.skipEmissive) {
    const explicitEmissive = (slot.matchedMaterialId && matMap[slot.matchedMaterialId])
      || matMap[slot.materialName];
    if (explicitEmissive && registry._byId.has(explicitEmissive)) {
      return explicitEmissive;
    }
    return null;
  }

  // 2. Exact materialId or legacy materialName mapping
  if (slot.matchedMaterialId && matMap[slot.matchedMaterialId] && registry._byId.has(matMap[slot.matchedMaterialId])) {
    return matMap[slot.matchedMaterialId];
  }
  if (matMap[slot.materialName] && registry._byId.has(matMap[slot.materialName])) {
    return matMap[slot.materialName];
  }

  // Protect organic/bespoke textures (water, foliage, signage, fabrics) from keyword/category sweep
  if (!slot.matchedMaterialId && SPECIAL_PROTECTED_RE.test(slot.materialName)) {
    return null;
  }

  // 3. Keyword regex rules over original slot material name
  for (let i = 0; i < rules.length; i++) {
    const rule = rules[i];
    if (!rule || !rule.pattern || !rule.target) continue;
    if (!registry._byId.has(rule.target)) continue;
    try {
      const re = new RegExp(rule.pattern, 'i');
      if (re.test(slot.materialName)) {
        return rule.target;
      }
    } catch {
      // Ignore invalid regex rule
    }
  }

  // 4. Category fallback map
  if (slot.category && catMap[slot.category] && registry._byId.has(catMap[slot.category])) {
    return catMap[slot.category];
  }

  return null;
}

/**
 * Apply a one-click theme skinning preset across all matching slots of `root`.
 * Idempotent: always resolves from the lossless original snapshot, never chaining previous themes.
 *
 * @param {THREE.Object3D} root
 * @param {string} presetId
 * @param {{ registry?: MaterialRegistry|null, baseUrl?: string, anisotropy?: number }} [opts]
 * @returns {{
 *   presetId: string,
 *   isReset: boolean,
 *   changedSlots: number,
 *   changedMeshes: number,
 *   appliedMap: Record<string, string>,
 * }}
 */
export function applyThemePreset(root, presetId, opts = {}) {
  const reg = opts?.registry || _activeRegistry;
  if (!reg) {
    throw new Error(`[@viz3d/kit-materials] Registry not loaded. Call loadMaterialRegistry() before applyThemePreset('${presetId}').`);
  }
  const preset = reg._presetsById.get(presetId);
  if (!preset) {
    throw new Error(`[@viz3d/kit-materials] Unknown theme preset '${presetId}'.`);
  }

  if (preset.isReset || presetId === 'default_classic') {
    const res = resetMaterialOverrides(root);
    return {
      presetId: preset.id,
      isReset: true,
      changedSlots: res.restoredSlots,
      changedMeshes: res.restoredMeshes,
      appliedMap: {},
    };
  }

  const state = ensureRootState(root, reg);
  let changedSlots = 0;
  let changedMeshes = 0;
  /** @type {Record<string, string>} */
  const appliedMap = {};

  for (const slot of state.slots.values()) {
    const targetMatId = resolvePresetTargetForSlot(slot, preset, reg);
    if (targetMatId) {
      const sharedMat = getSharedMaterial(targetMatId, {
        registry: reg,
        baseUrl: opts?.baseUrl,
        anisotropy: opts?.anisotropy,
      });
      const n = assignSlotMaterial(slot, sharedMat);
      state.overrides.set(slot.slotKey, targetMatId);
      appliedMap[slot.slotKey] = targetMatId;
      if (n > 0) {
        changedSlots += 1;
        changedMeshes += n;
      }
    } else if (state.overrides.has(slot.slotKey)) {
      // Restore previously overridden slot that this preset intentionally leaves untouched
      const n = assignSlotMaterial(slot, slot.originalMaterial);
      state.overrides.delete(slot.slotKey);
      if (n > 0) {
        changedSlots += 1;
        changedMeshes += n;
      }
    }
  }

  state.activePresetId = preset.id;
  return {
    presetId: preset.id,
    isReset: false,
    changedSlots,
    changedMeshes,
    appliedMap,
  };
}

/**
 * Losslessly restore `root` back to its exact original materials captured on first inspection.
 * @param {THREE.Object3D} root
 * @returns {{ restoredSlots: number, restoredMeshes: number }}
 */
export function resetMaterialOverrides(root) {
  const state = _rootStates.get(root);
  if (!state) {
    return { restoredSlots: 0, restoredMeshes: 0 };
  }

  let restoredSlots = 0;
  let restoredMeshes = 0;

  for (const slot of state.slots.values()) {
    const hadOverride = state.overrides.has(slot.slotKey);
    const n = assignSlotMaterial(slot, slot.originalMaterial);
    if (hadOverride || n > 0) {
      restoredSlots += 1;
      restoredMeshes += n;
    }
  }

  // Exact array/single reference restoration guarantee
  for (const [mesh, origMat] of state.meshOriginals.entries()) {
    if (Array.isArray(origMat)) {
      mesh.material = origMat.slice();
    } else {
      mesh.material = origMat;
    }
  }

  state.overrides.clear();
  state.activePresetId = null;
  return { restoredSlots, restoredMeshes };
}

/**
 * Export the current material overrides on `root` as a portable JSON recipe.
 * @param {THREE.Object3D} root
 * @returns {{
 *   schema: string,
 *   registryRevision: string|null,
 *   presetId: string|null,
 *   overrides: Record<string, string>,
 * }}
 */
export function exportMaterialOverrides(root) {
  const state = _rootStates.get(root);
  /** @type {Record<string, string>} */
  const overrides = {};
  if (state) {
    for (const [slotKey, matId] of state.overrides.entries()) {
      overrides[slotKey] = matId;
    }
  }
  return {
    schema: 'viz3d.material-overrides/1.0',
    registryRevision: _activeRegistry?.revision || null,
    presetId: state?.activePresetId || null,
    overrides,
  };
}

/**
 * Re-apply a previously exported material override JSON recipe onto `root`.
 * @param {THREE.Object3D} root
 * @param {{ presetId?: string|null, overrides?: Record<string, string> }} recipe
 * @param {{ registry?: MaterialRegistry|null, baseUrl?: string, anisotropy?: number }} [opts]
 * @returns {{ appliedSlots: number, changedMeshes: number }}
 */
export function importMaterialOverrides(root, recipe, opts = {}) {
  if (!recipe || typeof recipe !== 'object') {
    return { appliedSlots: 0, changedMeshes: 0 };
  }
  resetMaterialOverrides(root);
  let appliedSlots = 0;
  let changedMeshes = 0;
  const overrides = recipe.overrides && typeof recipe.overrides === 'object' ? recipe.overrides : {};
  for (const [slotKey, matId] of Object.entries(overrides)) {
    if (!matId) continue;
    const res = applyMaterialOverride(root, slotKey, matId, opts);
    if (res.material) {
      appliedSlots += 1;
      changedMeshes += res.changedMeshes;
    }
  }
  const state = _rootStates.get(root);
  if (state && recipe.presetId) {
    state.activePresetId = recipe.presetId;
  }
  return { appliedSlots, changedMeshes };
}
