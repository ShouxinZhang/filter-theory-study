/**
 * @viz3d/kit-terrain-biomes — Singleton 1024px HD Terrain DataArrayTexture Pool
 *
 * Loads 8 seamless 1024x1024 natural PBR sets (24 WebP images total) from
 * `assets/materials/registry.json` (`terrainHdArrays`) or `./assets/materials/terrain_hd/`
 * and packs them into 3 WebGL2 THREE.DataArrayTextures (`albedoArr`, `normalArr`, `rhArr`),
 * consuming only 3 WebGL2 texture units (~134 MB GPU memory at 1024px with mipmaps).
 *
 * Key engineering invariants:
 * - WebGL2 texStorage3D immutability safety: starts with 1x1x8 placeholder fallback textures
 *   for zero first-frame warnings; once async decoding completes, creates brand-new
 *   THREE.DataArrayTexture instances and swaps references cleanly (never resizes an existing
 *   immutable DataArrayTexture in place).
 * - Reference counting + 15 s delayed auto-dispose: when active owner count drops to 0,
 *   starts a 15000 ms timer to `.dispose()` all GPU textures and free ~134 MB VRAM;
 *   re-acquiring during the grace window cancels disposal with 0 reload overhead.
 * - Strictly 2.5D manifold / biome terrain scope: zero 3D volumetric dependencies.
 */

import * as THREE from 'three';

export const DEFAULT_HD_RESOLUTION = 1024;
export const DEFAULT_DISPOSE_DELAY_MS = 15000;
export const DEFAULT_REGISTRY_URL = './assets/materials/registry.json';
export const DEFAULT_TERRAIN_HD_BASE_URL = './assets/materials/terrain_hd';

/**
 * Canonical 8-layer mapping matching `assets/materials/registry.json -> terrainHdArrays`.
 * Note: `matId = 7` is intentionally reserved externally; layer 7 maps `sand` (`matId = 8`).
 */
export const TERRAIN_HD_LAYERS = Object.freeze([
  Object.freeze({
    layer: 0,
    matId: 0,
    key: 'grass',
    dir: 'grass_meadow_hd',
    maps: Object.freeze({
      basecolor: 'terrain_hd/grass_meadow_hd/basecolor.webp',
      normal: 'terrain_hd/grass_meadow_hd/normal.webp',
      rh: 'terrain_hd/grass_meadow_hd/rh.webp',
    }),
  }),
  Object.freeze({
    layer: 1,
    matId: 1,
    key: 'soil',
    dir: 'soil_lingnan_humus_hd',
    maps: Object.freeze({
      basecolor: 'terrain_hd/soil_lingnan_humus_hd/basecolor.webp',
      normal: 'terrain_hd/soil_lingnan_humus_hd/normal.webp',
      rh: 'terrain_hd/soil_lingnan_humus_hd/rh.webp',
    }),
  }),
  Object.freeze({
    layer: 2,
    matId: 2,
    key: 'sandstone',
    dir: 'sandstone_folded_hd',
    maps: Object.freeze({
      basecolor: 'terrain_hd/sandstone_folded_hd/basecolor.webp',
      normal: 'terrain_hd/sandstone_folded_hd/normal.webp',
      rh: 'terrain_hd/sandstone_folded_hd/rh.webp',
    }),
  }),
  Object.freeze({
    layer: 3,
    matId: 3,
    key: 'limestone',
    dir: 'limestone_shale_hd',
    maps: Object.freeze({
      basecolor: 'terrain_hd/limestone_shale_hd/basecolor.webp',
      normal: 'terrain_hd/limestone_shale_hd/normal.webp',
      rh: 'terrain_hd/limestone_shale_hd/rh.webp',
    }),
  }),
  Object.freeze({
    layer: 4,
    matId: 4,
    key: 'granite',
    dir: 'granite_fractured_hd',
    maps: Object.freeze({
      basecolor: 'terrain_hd/granite_fractured_hd/basecolor.webp',
      normal: 'terrain_hd/granite_fractured_hd/normal.webp',
      rh: 'terrain_hd/granite_fractured_hd/rh.webp',
    }),
  }),
  Object.freeze({
    layer: 5,
    matId: 5,
    key: 'ore',
    dir: 'ore_copper_iron_hd',
    maps: Object.freeze({
      basecolor: 'terrain_hd/ore_copper_iron_hd/basecolor.webp',
      normal: 'terrain_hd/ore_copper_iron_hd/normal.webp',
      rh: 'terrain_hd/ore_copper_iron_hd/rh.webp',
    }),
  }),
  Object.freeze({
    layer: 6,
    matId: 6,
    key: 'coal',
    dir: 'coal_anthracite_hd',
    maps: Object.freeze({
      basecolor: 'terrain_hd/coal_anthracite_hd/basecolor.webp',
      normal: 'terrain_hd/coal_anthracite_hd/normal.webp',
      rh: 'terrain_hd/coal_anthracite_hd/rh.webp',
    }),
  }),
  Object.freeze({
    layer: 7,
    matId: 8,
    key: 'sand',
    dir: 'sand_sahara_dry_hd',
    maps: Object.freeze({
      basecolor: 'terrain_hd/sand_sahara_dry_hd/basecolor.webp',
      normal: 'terrain_hd/sand_sahara_dry_hd/normal.webp',
      rh: 'terrain_hd/sand_sahara_dry_hd/rh.webp',
    }),
  }),
]);

/**
 * Semantic lookup map for the 8 terrain HD layers (key -> layer index, plus reverse helpers).
 * `rh.webp` channel contract: R = Roughness, G = Height, B = AO (never bind as standard ORM!).
 */
export const TERRAIN_HD_LAYER_MAP = Object.freeze({
  grass: 0,
  soil: 1,
  sandstone: 2,
  limestone: 3,
  granite: 4,
  ore: 5,
  coal: 6,
  sand: 7,
  layerCount: 8,
  rhChannels: Object.freeze(['roughness', 'height', 'ao']),
  matIdToLayer: Object.freeze({
    0: 0,
    1: 1,
    2: 2,
    3: 3,
    4: 4,
    5: 5,
    6: 6,
    8: 7,
  }),
  layers: TERRAIN_HD_LAYERS,
});

function trimTrailingSlash(url) {
  return String(url || '').replace(/\/+$/, '');
}

function createPlaceholderArrayTexture(r, g, b, a = 255, layers = TERRAIN_HD_LAYERS.length) {
  const data = new Uint8Array(4 * layers);
  for (let i = 0; i < layers; i++) {
    const o = i * 4;
    data[o] = r;
    data[o + 1] = g;
    data[o + 2] = b;
    data[o + 3] = a;
  }
  const tex = new THREE.DataArrayTexture(data, 1, 1, layers);
  tex.format = THREE.RGBAFormat;
  tex.type = THREE.UnsignedByteType;
  // sRGB decoding is performed explicitly in GLSL (`tb_srgbToLinear`) for cross-GPU parity.
  tex.colorSpace = THREE.NoColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.minFilter = THREE.LinearFilter;
  tex.magFilter = THREE.LinearFilter;
  tex.generateMipmaps = false;
  tex.unpackAlignment = 4;
  tex.needsUpdate = true;
  return tex;
}

function createHdArrayTexture(rgbaBytes, size, layers, anisotropy = 8) {
  const tex = new THREE.DataArrayTexture(rgbaBytes, size, size, layers);
  tex.format = THREE.RGBAFormat;
  tex.type = THREE.UnsignedByteType;
  tex.colorSpace = THREE.NoColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.minFilter = THREE.LinearMipmapLinearFilter;
  tex.magFilter = THREE.LinearFilter;
  tex.generateMipmaps = true;
  tex.anisotropy = Math.max(1, anisotropy | 0);
  tex.unpackAlignment = 4;
  tex.needsUpdate = true;
  return tex;
}

function createFallbackSet(layers = TERRAIN_HD_LAYERS.length) {
  return {
    // Neutral mid-grey albedo, flat tangent normal (0, 0, +1), high roughness + mid height + full AO
    albedoArr: createPlaceholderArrayTexture(136, 136, 136, 255, layers),
    normalArr: createPlaceholderArrayTexture(128, 128, 255, 255, layers),
    rhArr: createPlaceholderArrayTexture(224, 128, 255, 255, layers),
  };
}

function disposeTextureSet(set) {
  if (!set) return;
  if (set.albedoArr && typeof set.albedoArr.dispose === 'function') set.albedoArr.dispose();
  if (set.normalArr && typeof set.normalArr.dispose === 'function') set.normalArr.dispose();
  if (set.rhArr && typeof set.rhArr.dispose === 'function') set.rhArr.dispose();
}

function estimateGpuMemoryBytes(size, layers, mipmaps = true) {
  // 3 RGBA8 arrays * size * size * layers * (4/3 for full mipmap chain)
  const baseBytes = 3 * size * size * 4 * layers;
  return mipmaps ? Math.round(baseBytes * (4 / 3)) : baseBytes;
}

async function defaultFetchDecodedImage(url) {
  const resp = await fetch(url);
  if (!resp.ok) {
    throw new Error(`[kit-terrain-biomes] Failed to fetch HD terrain map (${resp.status}): ${url}`);
  }
  const blob = await resp.blob();
  if (typeof createImageBitmap === 'function') {
    return createImageBitmap(blob);
  }
  if (typeof Image !== 'undefined' && typeof URL !== 'undefined' && typeof URL.createObjectURL === 'function') {
    return new Promise((resolve, reject) => {
      const img = new Image();
      const objUrl = URL.createObjectURL(blob);
      img.onload = () => {
        URL.revokeObjectURL(objUrl);
        resolve(img);
      };
      img.onerror = (err) => {
        URL.revokeObjectURL(objUrl);
        reject(err);
      };
      img.src = objUrl;
    });
  }
  throw new Error('[kit-terrain-biomes] No image decoder (createImageBitmap / Image) available.');
}

function createScratchCanvas2D(size) {
  if (typeof OffscreenCanvas !== 'undefined') {
    const oc = new OffscreenCanvas(size, size);
    const ctx = oc.getContext('2d', { willReadFrequently: true });
    if (ctx) return { canvas: oc, ctx };
  }
  if (typeof document !== 'undefined' && typeof document.createElement === 'function') {
    const c = document.createElement('canvas');
    c.width = size;
    c.height = size;
    const ctx = c.getContext('2d', { willReadFrequently: true });
    if (ctx) return { canvas: c, ctx };
  }
  throw new Error('[kit-terrain-biomes] No 2D canvas context available to unpack 1024px WebP layers.');
}

function resolveLayerUrl(materialsRoot, baseUrl, layerSpec, mapKey, fallbackFilename) {
  const rel = layerSpec?.maps?.[mapKey];
  if (typeof rel === 'string' && rel.length > 0) {
    if (/^(https?:)?\/\/|^\.?\//.test(rel)) {
      return rel;
    }
    if (materialsRoot) {
      return `${trimTrailingSlash(materialsRoot)}/${rel.replace(/^\/+/, '')}`;
    }
  }
  const dir = layerSpec?.dir || '';
  return `${trimTrailingSlash(baseUrl)}/${dir}/${fallbackFilename}`;
}

function normalizeLayersFromConfig(terrainHdArrays) {
  if (!terrainHdArrays || !Array.isArray(terrainHdArrays.layers) || terrainHdArrays.layers.length === 0) {
    return TERRAIN_HD_LAYERS;
  }
  const sorted = terrainHdArrays.layers
    .filter((entry) => entry && typeof entry === 'object' && entry.dir)
    .slice()
    .sort((a, b) => (Number(a.layer) || 0) - (Number(b.layer) || 0));
  return sorted.length > 0 ? sorted : TERRAIN_HD_LAYERS;
}

function deriveMaterialsRootFromRegistryUrl(registryUrl) {
  const clean = String(registryUrl || '').split(/[?#]/)[0];
  const idx = clean.lastIndexOf('/');
  return idx >= 0 ? clean.slice(0, idx) : '.';
}

/**
 * Reference-counted singleton texture pool for the 8-layer 1024px HD natural PBR arrays.
 * Guarantees WebGL2 immutable texture storage safety (new DataArrayTexture instances on swap)
 * and automatic VRAM reclamation after `disposeDelayMs` (default 15 s) at zero references.
 */
export class TerrainHdTexturePool {
  constructor(options = {}) {
    this.disposeDelayMs = Number.isFinite(options.disposeDelayMs)
      ? Math.max(0, options.disposeDelayMs)
      : DEFAULT_DISPOSE_DELAY_MS;
    this.defaultResolution = Number.isFinite(options.resolution)
      ? Math.max(64, options.resolution | 0)
      : DEFAULT_HD_RESOLUTION;
    this.anisotropy = Number.isFinite(options.anisotropy) ? Math.max(1, options.anisotropy | 0) : 8;
    this.defaultBaseUrl = options.baseUrl || DEFAULT_TERRAIN_HD_BASE_URL;
    this.defaultRegistryUrl = options.registryUrl || DEFAULT_REGISTRY_URL;

    // Optional hooks for custom loaders / unit tests
    this._decodeImage = typeof options.decodeImage === 'function' ? options.decodeImage : defaultFetchDecodedImage;
    this._fetchJson = typeof options.fetchJson === 'function' ? options.fetchJson : null;
    this._packLayers = typeof options.packLayers === 'function' ? options.packLayers : null;

    this._owners = new Map();
    this._refCount = 0;
    this._anonSeq = 0;

    this._fallbackSet = null;
    this._hdSet = null;
    this._ready = false;
    this._loadingPromise = null;
    this._disposeTimer = null;
    this._generation = 0;
    this._disposeCount = 0;

    this._resolution = this.defaultResolution;
    this._layers = TERRAIN_HD_LAYERS;
    this._revision = null;

    this._listeners = new Set();
    this._boundUniformSets = new Set();
  }

  get ready() {
    return this._ready;
  }

  get refCount() {
    return this._refCount;
  }

  get resolution() {
    return this._resolution;
  }

  get revision() {
    return this._revision;
  }

  get layers() {
    return this._layers;
  }

  _ensureFallback() {
    if (!this._fallbackSet) {
      this._fallbackSet = createFallbackSet(this._layers.length);
    }
    return this._fallbackSet;
  }

  getCurrentTextures() {
    if (this._ready && this._hdSet) {
      return this._hdSet;
    }
    return this._ensureFallback();
  }

  _cancelPendingDispose() {
    if (this._disposeTimer !== null) {
      clearTimeout(this._disposeTimer);
      this._disposeTimer = null;
    }
  }

  _syncUniformTarget(uniforms) {
    if (!uniforms || typeof uniforms !== 'object') return;
    const cur = this.getCurrentTextures();
    if (uniforms.uAlbedoArr) uniforms.uAlbedoArr.value = cur.albedoArr;
    if (uniforms.uNormalArr) uniforms.uNormalArr.value = cur.normalArr;
    if (uniforms.uRhArr) uniforms.uRhArr.value = cur.rhArr;
    if (uniforms.uTexReady) uniforms.uTexReady.value = this._ready ? 1.0 : 0.0;
  }

  _notifyReady(payload) {
    for (const uniforms of this._boundUniformSets) {
      this._syncUniformTarget(uniforms);
    }
    for (const cb of this._listeners) {
      try {
        cb(payload);
      } catch (err) {
        console.error('[kit-terrain-biomes] Texture pool listener error:', err);
      }
    }
  }

  async _resolveManifest(opts = {}) {
    if (opts.terrainHdArrays && typeof opts.terrainHdArrays === 'object') {
      const cfg = opts.terrainHdArrays;
      const layers = normalizeLayersFromConfig(cfg);
      const materialsRoot = opts.materialsRoot || deriveMaterialsRootFromRegistryUrl(opts.registryUrl || this.defaultRegistryUrl);
      const baseUrl = opts.baseUrl || `${trimTrailingSlash(materialsRoot)}/${cfg.basePath || 'terrain_hd'}`;
      return {
        layers,
        baseUrl,
        materialsRoot,
        resolution: Number.isFinite(opts.resolution)
          ? opts.resolution | 0
          : (Number.isFinite(cfg.resolution) ? cfg.resolution | 0 : this.defaultResolution),
        revision: cfg.revision || null,
      };
    }

    if (opts.registry && typeof opts.registry === 'object' && opts.registry.terrainHdArrays) {
      return this._resolveManifest({ ...opts, terrainHdArrays: opts.registry.terrainHdArrays });
    }

    const useRegistry = opts.useRegistry !== false && !opts.baseUrl;
    if (useRegistry) {
      const regUrl = opts.registryUrl || this.defaultRegistryUrl;
      try {
        let regJson = null;
        if (this._fetchJson) {
          regJson = await this._fetchJson(regUrl);
        } else if (typeof fetch === 'function') {
          const resp = await fetch(regUrl);
          if (resp.ok) {
            regJson = await resp.json();
          }
        }
        if (regJson && regJson.terrainHdArrays) {
          return this._resolveManifest({
            ...opts,
            terrainHdArrays: regJson.terrainHdArrays,
            materialsRoot: opts.materialsRoot || deriveMaterialsRootFromRegistryUrl(regUrl),
          });
        }
      } catch (_err) {
        // Gracefully fall back to direct ./assets/materials/terrain_hd/ loading
      }
    }

    return {
      layers: TERRAIN_HD_LAYERS,
      baseUrl: opts.baseUrl || this.defaultBaseUrl,
      materialsRoot: opts.materialsRoot || null,
      resolution: Number.isFinite(opts.resolution) ? opts.resolution | 0 : this.defaultResolution,
      revision: opts.revision || null,
    };
  }

  async _loadHdArrays(opts, gen) {
    const t0 = typeof performance !== 'undefined' ? performance.now() : Date.now();
    const cfg = await this._resolveManifest(opts);
    const layers = cfg.layers;
    const layerCount = layers.length;
    const size = Math.max(64, cfg.resolution | 0);

    let packed;
    if (this._packLayers) {
      packed = await this._packLayers({ ...cfg, size, layerCount });
    } else {
      const jobs = [];
      for (let i = 0; i < layerCount; i++) {
        const spec = layers[i];
        jobs.push(this._decodeImage(resolveLayerUrl(cfg.materialsRoot, cfg.baseUrl, spec, 'basecolor', 'basecolor.webp')));
        jobs.push(this._decodeImage(resolveLayerUrl(cfg.materialsRoot, cfg.baseUrl, spec, 'normal', 'normal.webp')));
        jobs.push(this._decodeImage(resolveLayerUrl(cfg.materialsRoot, cfg.baseUrl, spec, 'rh', 'rh.webp')));
      }

      const bitmaps = await Promise.all(jobs);
      const layerByteLen = size * size * 4;
      const albedoBytes = new Uint8Array(layerByteLen * layerCount);
      const normalBytes = new Uint8Array(layerByteLen * layerCount);
      const rhBytes = new Uint8Array(layerByteLen * layerCount);
      const { ctx } = createScratchCanvas2D(size);

      try {
        for (let i = 0; i < layerCount; i++) {
          const offset = i * layerByteLen;
          const bmpAlbedo = bitmaps[i * 3];
          const bmpNormal = bitmaps[i * 3 + 1];
          const bmpRh = bitmaps[i * 3 + 2];

          ctx.clearRect(0, 0, size, size);
          ctx.drawImage(bmpAlbedo, 0, 0, size, size);
          albedoBytes.set(ctx.getImageData(0, 0, size, size).data, offset);

          ctx.clearRect(0, 0, size, size);
          ctx.drawImage(bmpNormal, 0, 0, size, size);
          normalBytes.set(ctx.getImageData(0, 0, size, size).data, offset);

          ctx.clearRect(0, 0, size, size);
          ctx.drawImage(bmpRh, 0, 0, size, size);
          rhBytes.set(ctx.getImageData(0, 0, size, size).data, offset);
        }
      } finally {
        for (let j = 0; j < bitmaps.length; j++) {
          const bmp = bitmaps[j];
          if (bmp && typeof bmp.close === 'function') {
            bmp.close();
          }
        }
      }
      packed = { albedoBytes, normalBytes, rhBytes };
    }

    // Create brand-new THREE.DataArrayTexture instances (WebGL2 texStorage3D immutable safety:
    // NEVER mutate width/height/depth on an already-uploaded DataArrayTexture!).
    const nextSet = {
      albedoArr: createHdArrayTexture(packed.albedoBytes, size, layerCount, this.anisotropy),
      normalArr: createHdArrayTexture(packed.normalBytes, size, layerCount, this.anisotropy),
      rhArr: createHdArrayTexture(packed.rhBytes, size, layerCount, this.anisotropy),
    };

    // If the pool was disposed while this load was in flight, immediately free VRAM and abort swap.
    if (gen !== this._generation) {
      disposeTextureSet(nextSet);
      return {
        ...this.getCurrentTextures(),
        albedoTex: this.getCurrentTextures().albedoArr,
        normalTex: this.getCurrentTextures().normalArr,
        rhTex: this.getCurrentTextures().rhArr,
        ready: false,
        cancelled: true,
        elapsedMs: (typeof performance !== 'undefined' ? performance.now() : Date.now()) - t0,
        size,
        layerCount,
        revision: cfg.revision,
      };
    }

    const oldFallback = this._fallbackSet;
    const oldHd = this._hdSet;

    this._hdSet = nextSet;
    this._fallbackSet = null;
    this._ready = true;
    this._resolution = size;
    this._layers = layers;
    this._revision = cfg.revision;

    const elapsedMs = (typeof performance !== 'undefined' ? performance.now() : Date.now()) - t0;
    const payload = {
      albedoArr: nextSet.albedoArr,
      normalArr: nextSet.normalArr,
      rhArr: nextSet.rhArr,
      albedoTex: nextSet.albedoArr,
      normalTex: nextSet.normalArr,
      rhTex: nextSet.rhArr,
      ready: true,
      elapsedMs,
      size,
      layerCount,
      revision: cfg.revision,
    };

    this._notifyReady(payload);

    // Safe to dispose superseded textures after uniform targets have switched to new instances.
    disposeTextureSet(oldFallback);
    disposeTextureSet(oldHd);

    return payload;
  }

  /**
   * Acquire a reference-counted handle to the shared 1024px DataArrayTextures.
   * Immediately returns placeholder 1x1x8 fallback textures while async decoding proceeds,
   * and cancels any pending 15 s VRAM disposal timer.
   *
   * @param {string|object} [ownerIdOrOptions] Unique owner identifier or options object
   * @param {object} [maybeOptions] Optional config (`baseUrl`, `registryUrl`, `registry`, `resolution`, `onReady`, `uniforms`)
   */
  acquire(ownerIdOrOptions, maybeOptions = {}) {
    let ownerId;
    let opts;
    if (ownerIdOrOptions && typeof ownerIdOrOptions === 'object') {
      opts = ownerIdOrOptions;
      ownerId = opts.ownerId || `owner_${++this._anonSeq}`;
    } else {
      ownerId = ownerIdOrOptions ? String(ownerIdOrOptions) : `owner_${++this._anonSeq}`;
      opts = maybeOptions || {};
    }

    this._cancelPendingDispose();

    const prevCount = this._owners.get(ownerId) || 0;
    this._owners.set(ownerId, prevCount + 1);
    this._refCount += 1;

    this._ensureFallback();

    if (!this._ready && !this._loadingPromise) {
      const gen = this._generation;
      this._loadingPromise = this._loadHdArrays(opts, gen).catch((err) => {
        if (gen === this._generation) {
          this._loadingPromise = null;
        }
        throw err;
      });
    }

    const pool = this;
    let released = false;
    const localListeners = [];
    const localUniforms = [];

    const handle = {
      ownerId,
      get albedoArr() { return pool.getCurrentTextures().albedoArr; },
      get normalArr() { return pool.getCurrentTextures().normalArr; },
      get rhArr() { return pool.getCurrentTextures().rhArr; },
      get albedoTex() { return pool.getCurrentTextures().albedoArr; },
      get normalTex() { return pool.getCurrentTextures().normalArr; },
      get rhTex() { return pool.getCurrentTextures().rhArr; },
      get ready() { return pool._ready; },
      get resolution() { return pool._resolution; },
      get revision() { return pool._revision; },
      get layerCount() { return pool._layers.length; },
      get layers() { return pool._layers; },
      get isReleased() { return released; },
      promise: this._ready
        ? Promise.resolve({
            albedoArr: this._hdSet.albedoArr,
            normalArr: this._hdSet.normalArr,
            rhArr: this._hdSet.rhArr,
            albedoTex: this._hdSet.albedoArr,
            normalTex: this._hdSet.normalArr,
            rhTex: this._hdSet.rhArr,
            ready: true,
            elapsedMs: 0,
            size: this._resolution,
            layerCount: this._layers.length,
            revision: this._revision,
          })
        : this._loadingPromise,
      bindUniforms(uniforms) {
        if (!uniforms || typeof uniforms !== 'object') return handle;
        pool._boundUniformSets.add(uniforms);
        localUniforms.push(uniforms);
        pool._syncUniformTarget(uniforms);
        return handle;
      },
      onReady(cb) {
        if (typeof cb !== 'function') return handle;
        if (pool._ready && pool._hdSet) {
          cb({
            albedoArr: pool._hdSet.albedoArr,
            normalArr: pool._hdSet.normalArr,
            rhArr: pool._hdSet.rhArr,
            albedoTex: pool._hdSet.albedoArr,
            normalTex: pool._hdSet.normalArr,
            rhTex: pool._hdSet.rhArr,
            ready: true,
            elapsedMs: 0,
            size: pool._resolution,
            layerCount: pool._layers.length,
            revision: pool._revision,
          });
        } else {
          pool._listeners.add(cb);
          localListeners.push(cb);
        }
        return handle;
      },
      release() {
        if (released) return;
        released = true;
        for (const cb of localListeners) pool._listeners.delete(cb);
        for (const u of localUniforms) pool._boundUniformSets.delete(u);
        localListeners.length = 0;
        localUniforms.length = 0;
        pool.release(ownerId);
      },
    };

    if (opts.uniforms) handle.bindUniforms(opts.uniforms);
    if (typeof opts.onReady === 'function') handle.onReady(opts.onReady);

    return handle;
  }

  /**
   * Release one reference held by `ownerId`.
   * When total active references drop to 0, schedules `.dispose()` after `disposeDelayMs` (15 s).
   */
  release(ownerId) {
    if (ownerId !== undefined && ownerId !== null) {
      const key = String(ownerId);
      const cur = this._owners.get(key) || 0;
      if (cur <= 0) {
        return this._refCount;
      }
      if (cur === 1) {
        this._owners.delete(key);
      } else {
        this._owners.set(key, cur - 1);
      }
      this._refCount = Math.max(0, this._refCount - 1);
    } else if (this._refCount > 0) {
      // Anonymous release fallback when caller omits ownerId
      const firstKey = this._owners.keys().next().value;
      if (firstKey !== undefined) {
        return this.release(firstKey);
      }
      this._refCount = Math.max(0, this._refCount - 1);
    }

    if (this._refCount === 0) {
      this._scheduleDispose();
    }
    return this._refCount;
  }

  _scheduleDispose() {
    this._cancelPendingDispose();
    if (this.disposeDelayMs === 0) {
      this.disposeNow();
      return;
    }
    this._disposeTimer = setTimeout(() => {
      this._disposeTimer = null;
      if (this._refCount === 0) {
        this.disposeNow();
      }
    }, this.disposeDelayMs);
  }

  /**
   * Immediately disposes all GPU DataArrayTextures, clears cached load Promises,
   * and increments generation so any in-flight decode will auto-dispose without leaking.
   */
  disposeNow() {
    this._cancelPendingDispose();
    this._generation += 1;

    const hadTextures = Boolean(this._hdSet || this._fallbackSet);
    disposeTextureSet(this._hdSet);
    disposeTextureSet(this._fallbackSet);

    this._hdSet = null;
    this._fallbackSet = null;
    this._ready = false;
    this._loadingPromise = null;
    this._listeners.clear();
    this._boundUniformSets.clear();

    if (hadTextures) {
      this._disposeCount += 1;
    }
  }

  getStats() {
    const isHd = Boolean(this._ready && this._hdSet);
    const layerCount = this._layers.length;
    return {
      refCount: this._refCount,
      owners: Array.from(this._owners.entries()),
      ready: this._ready,
      loading: Boolean(this._loadingPromise && !this._ready),
      hasPendingDispose: this._disposeTimer !== null,
      disposeDelayMs: this.disposeDelayMs,
      resolution: isHd ? this._resolution : (this._fallbackSet ? 1 : 0),
      layerCount,
      revision: this._revision,
      estimatedGpuBytes: isHd
        ? estimateGpuMemoryBytes(this._resolution, layerCount, true)
        : (this._fallbackSet ? estimateGpuMemoryBytes(1, layerCount, false) : 0),
      disposeCount: this._disposeCount,
      generation: this._generation,
    };
  }
}

let _defaultPool = null;

export function getTerrainHdTexturePool() {
  if (!_defaultPool) {
    _defaultPool = new TerrainHdTexturePool();
  }
  return _defaultPool;
}

/**
 * Acquire the shared singleton 1024px HD terrain DataArrayTextures.
 *
 * @param {string|object} [ownerIdOrOptions] Owner identifier (e.g. 'lord-m-estate') or options object
 * @param {object} [options] Optional overrides (`baseUrl`, `registryUrl`, `resolution`, `uniforms`, `onReady`)
 */
export function acquireTerrainHdTextures(ownerIdOrOptions, options) {
  return getTerrainHdTexturePool().acquire(ownerIdOrOptions, options);
}

/**
 * Release a previously acquired owner reference on the singleton HD terrain texture pool.
 * Automatically disposes ~134 MB VRAM 15 s after the last owner releases.
 *
 * @param {string} [ownerId]
 */
export function releaseTerrainHdTextures(ownerId) {
  return getTerrainHdTexturePool().release(ownerId);
}

// Blueprint-compatible aliases
export const acquireTerrainHdTextureArrays = acquireTerrainHdTextures;
export const releaseTerrainHdTextureArrays = releaseTerrainHdTextures;

/**
 * Convenience async loader that acquires from the singleton pool and resolves when HD arrays are ready.
 * Caller should pair with `releaseTerrainHdTextures(ownerId)` on unmount.
 */
export async function loadTerrainHdTextureArrays(baseUrlOrOptions = DEFAULT_TERRAIN_HD_BASE_URL, ownerId = 'default_loader') {
  const opts = typeof baseUrlOrOptions === 'string'
    ? { baseUrl: baseUrlOrOptions }
    : (baseUrlOrOptions || {});
  const handle = acquireTerrainHdTextures(ownerId, opts);
  const loaded = await handle.promise;
  return {
    ...loaded,
    handle,
    release: () => handle.release(),
  };
}
