/**
 * @module @viz3d/kit-anim-library
 * Standalone ES Module runtime for decoupled skeleton-only `.anim.glb` animation libraries:
 * - Cached `animations/registry.json` fetching with graceful null fallback
 * - Skeleton bone name indexing (exact, Three.js sanitized, separator-normalized, dedup-suffix tolerant)
 * - Zero-mutation `AnimationClip` retargeting with safe unknown-track pruning and Root X/Z lock
 * - Concurrent per-rig `.anim.glb` loading with single-file cache and per-clip fault isolation
 * - Seamless hot-override / append merging with embedded GLB animation clips
 *
 * Zero coupling to any gallery/playtest host or concrete asset path — depends ONLY on `'three'`.
 */
import * as THREE from 'three';

/**
 * @typedef {Object} AnimClipMeta
 * @property {string} [id]
 * @property {string} name
 * @property {string} [label]
 * @property {string} [file]
 * @property {string} [rev]
 * @property {number} [bytes]
 * @property {number} [duration]
 * @property {number} [fps]
 * @property {boolean} [loop]
 * @property {number} [layer]
 * @property {number|null} [refSpeed]
 * @property {boolean} [overrideEmbedded]
 * @property {'external'|'embedded'|string} [source]
 * @property {string[]} [tags]
 * @property {string} [rigId]
 * @property {boolean} [overriddenEmbedded]
 */

/**
 * @typedef {Object} RigEntry
 * @property {string} id
 * @property {string} [name]
 * @property {number} [boneCount]
 * @property {string} [spec]
 * @property {Array<AnimClipMeta>} clips
 */

/**
 * @typedef {Object} AnimRegistry
 * @property {string} schema
 * @property {Record<string, RigEntry>} rigs
 * @property {string} [registryUrl]
 */

/**
 * @typedef {Object} BoneNameIndex
 * @property {Map<string, string>} exact
 * @property {Map<string, string>} sanitized
 * @property {Map<string, string>} normalized
 * @property {Map<string, THREE.Object3D>} nodes
 * @property {number} boneCount
 * @property {number} nodeCount
 * @property {(rawNodeName: string) => string|null} resolve
 */

/** @type {Map<string, Promise<AnimRegistry|null>>} */
const _registryCache = new Map();

/** @type {Map<string, Promise<THREE.AnimationClip|null>>} */
const _clipCache = new Map();

const TRACK_PROP_RE = /^(.+?)\.(position|quaternion|scale|morphTargetInfluences(?:\[[^\]]*\])?)$/;
const DEDUP_SUFFIX_RE = /[._-]\d+$/;
const SIDE_WORD_SUFFIX_RE = /^(.+?)[._-]?(left|right)$/i;

/**
 * Resolve a relative resource URL safely in both browser and Node runtimes.
 * @param {string} relativePath
 * @param {string} [baseUrl]
 * @returns {string}
 */
export function resolveAnimUrl(relativePath, baseUrl) {
  if (!relativePath || typeof relativePath !== 'string') return '';
  if (/^(?:https?:|data:|blob:|file:)/i.test(relativePath)) {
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
 * Normalize a bone/node name to a lowercase separator-free key for fuzzy matching.
 * @param {string} name
 * @returns {string}
 */
function normalizeBoneKey(name) {
  return String(name || '').replace(/[._\-\s]/g, '').toLowerCase();
}

/**
 * Read a metadata entry from either a Map or a plain Record object.
 * @param {Map<string, AnimClipMeta>|Record<string, AnimClipMeta>|null|undefined} metaByName
 * @param {string} name
 * @returns {AnimClipMeta|null}
 */
function readMeta(metaByName, name) {
  if (!metaByName || !name) return null;
  if (metaByName instanceof Map) return metaByName.get(name) || null;
  if (typeof metaByName === 'object') return metaByName[name] || null;
  return null;
}

/**
 * Parse a Three.js KeyframeTrack name into `{ nodeName, propertyName }`.
 * Handles dot-containing bone names (`UpperArm.L.quaternion`) and hierarchy paths (`Armature/UpperArm.L.position`).
 * @param {string} trackName
 * @returns {{ nodeName: string, propertyName: string }|null}
 */
function parseTrackParts(trackName) {
  if (!trackName || typeof trackName !== 'string') return null;
  const m = TRACK_PROP_RE.exec(trackName);
  if (m) {
    return { nodeName: m[1], propertyName: m[2] };
  }
  try {
    const parsed = THREE.PropertyBinding.parseTrackName(trackName);
    if (parsed && parsed.nodeName && parsed.propertyName) {
      const prop = parsed.propertyIndex !== undefined
        ? `${parsed.propertyName}[${parsed.propertyIndex}]`
        : parsed.propertyName;
      return { nodeName: parsed.nodeName, propertyName: prop };
    }
  } catch {
    // Ignore malformed track names
  }
  const lastDot = trackName.lastIndexOf('.');
  if (lastDot > 0 && lastDot < trackName.length - 1) {
    return {
      nodeName: trackName.slice(0, lastDot),
      propertyName: trackName.slice(lastDot + 1),
    };
  }
  return null;
}

/**
 * Normalize a raw `animations/registry.json` payload into a consistent `AnimRegistry` structure.
 * @param {any} raw
 * @param {string} registryUrl
 * @returns {AnimRegistry|null}
 */
function normalizeAnimRegistry(raw, registryUrl) {
  if (!raw || typeof raw !== 'object') return null;
  /** @type {Record<string, RigEntry>} */
  const rigs = {};

  if (Array.isArray(raw.rigs)) {
    for (let i = 0; i < raw.rigs.length; i++) {
      const entry = raw.rigs[i];
      if (entry && entry.id) {
        rigs[entry.id] = {
          ...entry,
          clips: Array.isArray(entry.clips) ? entry.clips : [],
        };
      }
    }
  } else if (raw.rigs && typeof raw.rigs === 'object') {
    for (const [rigKey, entry] of Object.entries(raw.rigs)) {
      if (!entry || typeof entry !== 'object') continue;
      const id = entry.id || rigKey;
      rigs[id] = {
        ...entry,
        id,
        clips: Array.isArray(entry.clips) ? entry.clips : [],
      };
    }
  }

  return {
    ...raw,
    schema: raw.schema || 'viz3d.anim-registry/1.0',
    rigs,
    registryUrl,
  };
}

/**
 * Clear in-memory registry and loaded clip caches (useful for tests or hot-reload).
 */
export function clearAnimLibraryCache() {
  _registryCache.clear();
  _clipCache.clear();
}

/**
 * Fetch and cache the independent animation library registry (`./animations/registry.json`).
 * Gracefully returns `null` on 404, offline/network failure, or malformed JSON without throwing.
 *
 * @param {string} [url='./animations/registry.json']
 * @param {{ baseUrl?: string, signal?: AbortSignal, forceRefresh?: boolean }} [options]
 * @returns {Promise<AnimRegistry|null>}
 */
export async function fetchAnimRegistry(
  url = './animations/registry.json',
  { baseUrl, signal, forceRefresh = false } = {}
) {
  const href = resolveAnimUrl(url, baseUrl);
  if (!href) return null;

  if (!forceRefresh && _registryCache.has(href)) {
    return _registryCache.get(href);
  }

  if (typeof fetch !== 'function') {
    return null;
  }

  const reqPromise = (async () => {
    try {
      const res = await fetch(href, { signal, cache: 'no-cache' });
      if (!res || !res.ok) {
        return null;
      }
      const json = await res.json();
      return normalizeAnimRegistry(json, href);
    } catch {
      if (signal?.aborted) {
        _registryCache.delete(href);
      }
      return null;
    }
  })();

  _registryCache.set(href, reqPromise);
  return reqPromise;
}

/**
 * Scan all `Bone` and `Object3D` nodes inside `root` to build a multi-tier name lookup index:
 * exact name, `THREE.PropertyBinding.sanitizeNodeName`, and separator-insensitive normalized key.
 * `Bone` nodes take strict precedence over non-bone `Object3D` nodes when names collide.
 *
 * @param {THREE.Object3D|null|undefined} root
 * @returns {BoneNameIndex}
 */
export function buildBoneNameIndex(root) {
  /** @type {Map<string, string>} */
  const exact = new Map();
  /** @type {Map<string, string>} */
  const sanitized = new Map();
  /** @type {Map<string, string>} */
  const normalized = new Map();
  /** @type {Map<string, THREE.Object3D>} */
  const nodes = new Map();

  let boneCount = 0;
  let nodeCount = 0;

  if (root && typeof root.traverse === 'function') {
    /** @type {THREE.Object3D[]} */
    const boneNodes = [];
    /** @type {THREE.Object3D[]} */
    const otherNodes = [];

    root.traverse((obj) => {
      if (!obj || !obj.name) return;
      nodeCount += 1;
      if (obj.isBone) {
        boneCount += 1;
        boneNodes.push(obj);
      } else {
        otherNodes.push(obj);
      }
    });

    const register = (obj) => {
      const realName = obj.name;
      if (!exact.has(realName)) {
        exact.set(realName, realName);
        nodes.set(realName, obj);
      }
      const san = THREE.PropertyBinding.sanitizeNodeName(realName);
      if (san && !sanitized.has(san)) {
        sanitized.set(san, realName);
      }
      const norm = normalizeBoneKey(realName);
      if (norm && !normalized.has(norm)) {
        normalized.set(norm, realName);
      }
    };

    // Pass 1: Bones get top priority
    for (let i = 0; i < boneNodes.length; i++) register(boneNodes[i]);
    // Pass 2: Remaining Object3D nodes
    for (let i = 0; i < otherNodes.length; i++) register(otherNodes[i]);
  }

  const matchCandidate = (candidate) => {
    if (!candidate) return null;
    if (exact.has(candidate)) return exact.get(candidate);

    const san = THREE.PropertyBinding.sanitizeNodeName(candidate);
    if (san && sanitized.has(san)) return sanitized.get(san);

    const norm = normalizeBoneKey(candidate);
    if (norm && normalized.has(norm)) return normalized.get(norm);

    const sideMatch = SIDE_WORD_SUFFIX_RE.exec(candidate);
    if (sideMatch) {
      const shortSide = sideMatch[2].toLowerCase() === 'left' ? 'l' : 'r';
      const altNorm = `${normalizeBoneKey(sideMatch[1])}${shortSide}`;
      if (normalized.has(altNorm)) return normalized.get(altNorm);
    }
    return null;
  };

  /**
   * Resolve a raw track node name (potentially dot/underscore/path/suffix variant)
   * to the exact `node.name` existing inside `root`.
   * @param {string} rawNodeName
   * @returns {string|null}
   */
  const resolve = (rawNodeName) => {
    if (!rawNodeName || typeof rawNodeName !== 'string') return null;
    const trimmed = rawNodeName.trim();
    if (!trimmed) return null;

    // 1. Direct full-string match
    const direct = matchCandidate(trimmed);
    if (direct) return direct;

    // 2. Leaf segment after any hierarchy path (`Armature/UpperArm.L` -> `UpperArm.L`)
    const slashIdx = trimmed.lastIndexOf('/');
    const leaf = slashIdx >= 0 ? trimmed.slice(slashIdx + 1) : trimmed;
    if (leaf !== trimmed) {
      const leafHit = matchCandidate(leaf);
      if (leafHit) return leafHit;
    }

    // 3. Deduplication suffix fallback (`UpperArm.L.001` -> `UpperArm.L`, `UpperArmL_1` -> `UpperArmL`)
    if (DEDUP_SUFFIX_RE.test(leaf)) {
      const stripped = leaf.replace(DEDUP_SUFFIX_RE, '');
      const strippedHit = matchCandidate(stripped);
      if (strippedHit) return strippedHit;
    }

    return null;
  };

  return {
    exact,
    sanitized,
    normalized,
    nodes,
    boneCount,
    nodeCount,
    resolve,
  };
}

/**
 * Check whether all numeric entries in a TypedArray / array are finite (no NaN / Infinity).
 * @param {ArrayLike<number>} arr
 * @returns {boolean}
 */
function hasAllFiniteValues(arr) {
  if (!arr || arr.length === 0) return false;
  for (let i = 0; i < arr.length; i++) {
    if (!Number.isFinite(arr[i])) return false;
  }
  return true;
}

/**
 * Clone a `THREE.AnimationClip` and rebind every `KeyframeTrack.name` (`<node>.<prop>`)
 * to the exact bone/node names present in `root`:
 * - Drops tracks targeting nodes absent from `root` (guarantees zero runtime binding errors)
 * - Deduplicates remapped tracks targeting the same `<node>.<prop>`
 * - Locks `Root.position` X/Z to rest pose when `stripRootHorizontalMotion` is true, preserving
 *   vertical Y bobbing and all local `Pelvis` motion so host locomotion never fights root motion
 *
 * @param {THREE.AnimationClip} clip
 * @param {THREE.Object3D|null|undefined} root
 * @param {{
 *   overrideName?: string,
 *   boneIndex?: BoneNameIndex|null,
 *   stripRootHorizontalMotion?: boolean,
 *   rootBoneNames?: string[],
 * }} [options]
 * @returns {THREE.AnimationClip|null}
 */
export function retargetClipToRoot(
  clip,
  root,
  {
    overrideName,
    boneIndex = null,
    stripRootHorizontalMotion = true,
    rootBoneNames = ['Root'],
  } = {}
) {
  if (!clip || !Array.isArray(clip.tracks)) return null;

  const finalName = (typeof overrideName === 'string' && overrideName.trim())
    ? overrideName.trim()
    : clip.name;

  // If no target root or prebuilt index is provided, return a safe deep clone with overridden name
  if (!root && !boneIndex) {
    const clonedTracks = [];
    for (let i = 0; i < clip.tracks.length; i++) {
      const tr = clip.tracks[i];
      if (!tr || !hasAllFiniteValues(tr.times) || !hasAllFiniteValues(tr.values)) continue;
      clonedTracks.push(tr.clone());
    }
    return new THREE.AnimationClip(finalName, clip.duration, clonedTracks, clip.blendMode);
  }

  const index = boneIndex || buildBoneNameIndex(root);
  const rootBoneKeySet = new Set(
    (Array.isArray(rootBoneNames) ? rootBoneNames : ['Root']).map(normalizeBoneKey)
  );

  /** @type {THREE.KeyframeTrack[]} */
  const retargetedTracks = [];
  /** @type {Set<string>} */
  const seenTrackKeys = new Set();

  for (let i = 0; i < clip.tracks.length; i++) {
    const srcTrack = clip.tracks[i];
    if (!srcTrack || !srcTrack.name) continue;
    if (!hasAllFiniteValues(srcTrack.times) || !hasAllFiniteValues(srcTrack.values)) continue;

    const parts = parseTrackParts(srcTrack.name);
    if (!parts) continue;

    const targetNodeName = index.resolve(parts.nodeName);
    if (!targetNodeName) continue;

    const reboundName = `${targetNodeName}.${parts.propertyName}`;
    if (seenTrackKeys.has(reboundName)) continue;
    seenTrackKeys.add(reboundName);

    const cloned = srcTrack.clone();
    cloned.name = reboundName;

    // Preserve Y vertical bobbing & Pelvis local sway while preventing Root X/Z from fighting host translation
    if (
      stripRootHorizontalMotion
      && parts.propertyName === 'position'
      && rootBoneKeySet.has(normalizeBoneKey(targetNodeName))
    ) {
      const targetNode = index.nodes.get(targetNodeName);
      const restX = targetNode && Number.isFinite(targetNode.position?.x) ? targetNode.position.x : 0;
      const restZ = targetNode && Number.isFinite(targetNode.position?.z) ? targetNode.position.z : 0;
      const vals = cloned.values;
      for (let j = 0; j + 2 < vals.length; j += 3) {
        vals[j] = restX;
        // vals[j + 1] (Y) intentionally preserved
        vals[j + 2] = restZ;
      }
    }

    retargetedTracks.push(cloned);
  }

  return new THREE.AnimationClip(finalName, clip.duration, retargetedTracks, clip.blendMode);
}

/**
 * Load a single GLB via either `gltfLoader.loadAsync` or callback-style `gltfLoader.load`.
 * @param {any} gltfLoader
 * @param {string} url
 * @returns {Promise<any>}
 */
function loadGltfWithLoader(gltfLoader, url) {
  if (typeof gltfLoader.loadAsync === 'function') {
    return gltfLoader.loadAsync(url);
  }
  if (typeof gltfLoader.load === 'function') {
    return new Promise((resolve, reject) => {
      gltfLoader.load(url, resolve, undefined, reject);
    });
  }
  return Promise.reject(new Error('[kit-anim-library] Invalid gltfLoader: missing loadAsync/load'));
}

/**
 * Load and cache the raw `THREE.AnimationClip` from a single `.anim.glb` URL.
 * @param {any} gltfLoader
 * @param {string} clipHref
 * @param {string} preferredName
 * @param {boolean} forceRefresh
 * @returns {Promise<THREE.AnimationClip|null>}
 */
function loadCachedRawClip(gltfLoader, clipHref, preferredName, forceRefresh) {
  if (!forceRefresh && _clipCache.has(clipHref)) {
    return _clipCache.get(clipHref);
  }

  const p = (async () => {
    const gltf = await loadGltfWithLoader(gltfLoader, clipHref);
    const anims = Array.isArray(gltf?.animations) ? gltf.animations : [];
    if (anims.length === 0) {
      throw new Error(`No animations found in ${clipHref}`);
    }
    let chosen = anims[0];
    if (preferredName) {
      const exactMatch = anims.find((c) => c && c.name === preferredName);
      if (exactMatch) chosen = exactMatch;
    }
    return chosen;
  })();

  _clipCache.set(clipHref, p);
  p.catch(() => {
    // Do not permanently cache transient failures
    if (_clipCache.get(clipHref) === p) {
      _clipCache.delete(clipHref);
    }
  });
  return p;
}

/**
 * Concurrently load all (or selected) `.anim.glb` clips for a `rigId` from the animation registry.
 * - Reuses existing `gltfLoader` (optionally attaching `meshoptDecoder` if supplied and unset)
 * - Caches per-URL raw clips across actors/reloads
 * - Fault-isolated: a single failing clip warns and degrades cleanly without blocking remaining clips
 * - Automatically retargets every clip to `targetRoot` when provided
 *
 * @param {{
 *   rigId: string,
 *   gltfLoader: any,
 *   registryUrl?: string,
 *   clipNames?: string[]|null,
 *   targetRoot?: THREE.Object3D|null,
 *   baseUrl?: string,
 *   signal?: AbortSignal,
 *   meshoptDecoder?: any,
 *   stripRootHorizontalMotion?: boolean,
 *   forceRefresh?: boolean,
 * }} options
 * @returns {Promise<{
 *   rig: RigEntry|null,
 *   clips: Array<THREE.AnimationClip>,
 *   metaByName: Record<string, AnimClipMeta>,
 *   loadedCount: number,
 *   failedClips: string[],
 * }>}
 */
export async function loadRigAnimations({
  rigId,
  gltfLoader,
  registryUrl = './animations/registry.json',
  clipNames = null,
  targetRoot = null,
  baseUrl,
  signal,
  meshoptDecoder = null,
  stripRootHorizontalMotion = true,
  forceRefresh = false,
} = {}) {
  const empty = {
    rig: null,
    clips: [],
    metaByName: {},
    loadedCount: 0,
    failedClips: [],
  };

  if (!rigId || typeof rigId !== 'string') return empty;

  const registry = await fetchAnimRegistry(registryUrl, { baseUrl, signal, forceRefresh });
  const rig = registry?.rigs?.[rigId] || null;
  if (!rig || !Array.isArray(rig.clips) || rig.clips.length === 0) {
    return { ...empty, rig };
  }

  if (!gltfLoader) {
    console.warn(`[kit-anim-library] gltfLoader not provided for rig "${rigId}", skipping external clips.`);
    return { ...empty, rig };
  }

  // Respect existing MeshoptDecoder on gltfLoader; only attach if explicitly supplied and missing
  if (meshoptDecoder && !gltfLoader.meshoptDecoder && typeof gltfLoader.setMeshoptDecoder === 'function') {
    gltfLoader.setMeshoptDecoder(meshoptDecoder);
  }

  const filterSet = Array.isArray(clipNames) && clipNames.length > 0
    ? new Set(clipNames.map((n) => String(n)))
    : null;

  const selectedEntries = filterSet
    ? rig.clips.filter((c) => c && (filterSet.has(c.name) || filterSet.has(c.id)))
    : rig.clips.filter((c) => c && c.file);

  if (selectedEntries.length === 0) {
    return { ...empty, rig };
  }

  const registryHref = registry.registryUrl || resolveAnimUrl(registryUrl, baseUrl);
  const boneIndex = targetRoot ? buildBoneNameIndex(targetRoot) : null;

  const settled = await Promise.allSettled(
    selectedEntries.map(async (entry) => {
      const clipUrlObj = new URL(entry.file, registryHref);
      if (entry.rev) {
        clipUrlObj.searchParams.set('rev', String(entry.rev));
      }
      const clipHref = clipUrlObj.href;
      const desiredName = entry.name || entry.id || 'Clip';

      const rawClip = await loadCachedRawClip(gltfLoader, clipHref, desiredName, forceRefresh);
      if (!rawClip) {
        throw new Error(`Empty animation clip from ${clipHref}`);
      }

      const finalClip = retargetClipToRoot(rawClip, targetRoot, {
        overrideName: desiredName,
        boneIndex,
        stripRootHorizontalMotion,
      });

      if (!finalClip || (targetRoot && finalClip.tracks.length === 0)) {
        throw new Error(`Retargeted clip "${desiredName}" produced 0 matching bone tracks`);
      }

      const parsedRefSpeed = entry.refSpeed !== null && entry.refSpeed !== undefined && entry.refSpeed !== ''
        ? Number(entry.refSpeed)
        : null;

      /** @type {AnimClipMeta} */
      const meta = {
        ...entry,
        id: entry.id || desiredName.toLowerCase(),
        name: finalClip.name,
        label: entry.label || finalClip.name,
        duration: Number.isFinite(finalClip.duration) && finalClip.duration > 0
          ? finalClip.duration
          : (Number(entry.duration) || 0),
        refSpeed: Number.isFinite(parsedRefSpeed) && parsedRefSpeed > 0 ? parsedRefSpeed : null,
        loop: entry.loop !== false,
        layer: Number.isFinite(Number(entry.layer)) ? Number(entry.layer) : 0,
        overrideEmbedded: entry.overrideEmbedded !== false,
        source: 'external',
        rigId,
      };

      return { clip: finalClip, meta };
    })
  );

  /** @type {THREE.AnimationClip[]} */
  const clips = [];
  /** @type {Record<string, AnimClipMeta>} */
  const metaByName = {};
  /** @type {string[]} */
  const failedClips = [];

  for (let i = 0; i < settled.length; i++) {
    const result = settled[i];
    const entry = selectedEntries[i];
    if (result.status === 'fulfilled' && result.value?.clip) {
      const { clip, meta } = result.value;
      clips.push(clip);
      metaByName[clip.name] = meta;
    } else {
      const failedName = entry?.name || entry?.id || entry?.file || `#${i}`;
      failedClips.push(failedName);
      console.warn(
        `[kit-anim-library] Failed to load clip "${failedName}" for rig "${rigId}":`,
        result.status === 'rejected' ? result.reason : 'Unknown error'
      );
    }
  }

  return {
    rig,
    clips,
    metaByName,
    loadedCount: clips.length,
    failedClips,
  };
}

/**
 * Merge embedded GLB clips with external animation library clips:
 * - Same-name external clips seamlessly hot-override embedded clips when `meta.overrideEmbedded !== false`
 * - New external clip names are appended after embedded clips
 * - Returns unified `{ clips, clipLabels, clipMeta }` ready for `BipedParkourController` / `LayeredBipedAnimFSM`
 *
 * @param {Array<THREE.AnimationClip>} [embeddedClips=[]]
 * @param {Array<THREE.AnimationClip>} [externalClips=[]]
 * @param {Map<string, AnimClipMeta>|Record<string, AnimClipMeta>} [metaByName={}]
 * @returns {{
 *   clips: Array<THREE.AnimationClip>,
 *   clipLabels: Record<string, string>,
 *   clipMeta: Record<string, AnimClipMeta>,
 *   externalCount: number,
 *   embeddedCount: number,
 *   overriddenNames: string[],
 *   appendedNames: string[],
 * }}
 */
export function mergeAnimationClips(embeddedClips = [], externalClips = [], metaByName = {}) {
  const embedded = Array.isArray(embeddedClips) ? embeddedClips : [];
  const external = Array.isArray(externalClips) ? externalClips : [];

  /** @type {Map<string, THREE.AnimationClip>} */
  const externalByName = new Map();
  for (let i = 0; i < external.length; i++) {
    const clip = external[i];
    if (clip && clip.name) {
      externalByName.set(clip.name, clip);
    }
  }

  /** @type {THREE.AnimationClip[]} */
  const clips = [];
  /** @type {Record<string, string>} */
  const clipLabels = {};
  /** @type {Record<string, AnimClipMeta>} */
  const clipMeta = {};
  /** @type {Set<string>} */
  const seenNames = new Set();
  /** @type {string[]} */
  const overriddenNames = [];
  /** @type {string[]} */
  const appendedNames = [];

  let externalCount = 0;
  let embeddedCount = 0;

  // Pass 1: preserve embedded order, hot-overriding matching names when allowed
  for (let i = 0; i < embedded.length; i++) {
    const embClip = embedded[i];
    if (!embClip || !embClip.name || seenNames.has(embClip.name)) continue;
    const name = embClip.name;
    seenNames.add(name);

    const extClip = externalByName.get(name) || null;
    const extMeta = readMeta(metaByName, name);
    const shouldOverride = Boolean(extClip) && extMeta?.overrideEmbedded !== false;

    if (shouldOverride) {
      clips.push(extClip);
      externalCount += 1;
      overriddenNames.push(name);
      const label = extMeta?.label || name;
      clipLabels[name] = label;
      clipMeta[name] = {
        ...(extMeta || {}),
        name,
        label,
        duration: extClip.duration,
        overrideEmbedded: true,
        overriddenEmbedded: true,
        source: 'external',
      };
    } else {
      clips.push(embClip);
      embeddedCount += 1;
      clipMeta[name] = {
        name,
        duration: embClip.duration,
        overrideEmbedded: false,
        overriddenEmbedded: false,
        source: 'embedded',
      };
    }
  }

  // Pass 2: append brand-new external clips
  for (let i = 0; i < external.length; i++) {
    const extClip = external[i];
    if (!extClip || !extClip.name || seenNames.has(extClip.name)) continue;
    const name = extClip.name;
    seenNames.add(name);

    const extMeta = readMeta(metaByName, name);
    clips.push(extClip);
    externalCount += 1;
    appendedNames.push(name);
    const label = extMeta?.label || name;
    clipLabels[name] = label;
    clipMeta[name] = {
      ...(extMeta || {}),
      name,
      label,
      duration: extClip.duration,
      overrideEmbedded: extMeta?.overrideEmbedded !== false,
      overriddenEmbedded: false,
      source: 'external',
    };
  }

  return {
    clips,
    clipLabels,
    clipMeta,
    externalCount,
    embeddedCount,
    overriddenNames,
    appendedNames,
  };
}
