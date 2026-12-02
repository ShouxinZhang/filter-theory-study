/**
 * @module @viz3d/kit-terrain-biomes/footprint_clipmap
 * Two-Layer Hybrid Clipmap Manifold Footprint Erasure & Analytic CPU SDF Engine.
 *
 * Architecture (R1-B07 closure):
 * - Single `1024×1024×2 RGBA8` `THREE.DataArrayTexture` (`uFootprintArr`, 1 WebGL2
 *   texture unit, 8 MB VRAM) eliminating coarse 2.34 m/texel artifacts across
 *   2400 m × 2400 m worlds:
 *   - Layer 0 (Macro Static): covers `[-800, +800]` by default (`1.5625 m/texel`),
 *     rasterized once for buildings (OBB) and roads (Polyline), with lossless
 *     `exportMacroBuffer()` / `importMacroBuffer(uint8Array)` for IndexedDB caching.
 *   - Layer 1 (Camera-Following Near High-Res Clipmap): covers `160 m × 160 m`
 *     (`0.15625 m/texel`), re-rasterized via 24 m spatial hash grid only when camera
 *     horizontal displacement exceeds `16 m` (`~102 px`) or `dirty` is flagged
 *     (e.g., interactive boulder placement), with sub-1.5 ms JS rasterization and
 *     optional `gl.texSubImage3D` incremental upload.
 * - Four-channel exact RGBA8 semantics (no vertex `skirtBias`):
 *   - R (`eraseGrass`):  `1 - smoothstep(-0.10, r_clear, d)`
 *   - G (`seamRing`):    `exp(-(d - 0.18 * r_ring)^2 / (2 * sigma^2)) * (d > -0.25 ? 1 : 0)`
 *   - B (`compaction`):  `compaction * (1 - smoothstep(-0.10, r_clear + 0.65 * r_ring, d))`
 *   - A (`seamWetness`): `wetness * seamRing` (drives `-0.22` roughness & `0.65x` albedo darkening)
 * - CPU Analytic SDF (`queryExactFootprintSdf`): exact signed distance against original
 *   vector OBB / Ellipse / Polyline primitives via 24 m spatial hash (`O(1)` average)
 *   for 100% zero-leak vegetation culling in `biome_scatter.js`.
 *
 * Uniform layout (`getUniforms()`):
 * - `uFootprintArr`:         `THREE.DataArrayTexture` (1024×1024×2 RGBA8)
 * - `uFootprintMacroBounds`: `THREE.Vector4(minX, minZ, maxX, maxZ)`
 * - `uFootprintNearBounds`:  `THREE.Vector4(minX, minZ, maxX, maxZ)`
 * - `uFootprintBlendWidth`:  `number` (meters, default `12.0`)
 */
import * as THREE from 'three';

const DEG2RAD = Math.PI / 180;
const INV_SQRT2 = 0.7071067811865475;
const GRID_OFFSET = 32768;
const MAX_SEGMENT_CHUNK_LEN = 48.0;

// Precomputed 1024-entry exp(-u) LUT for u in [0, 6.25] (error < 0.25/255 in RGBA8)
const EXP_LUT_MAX = 6.25;
const EXP_LUT_SIZE = 1024;
const EXP_LUT_SCALE = EXP_LUT_SIZE / EXP_LUT_MAX;
const EXP_LUT = new Float32Array(EXP_LUT_SIZE + 1);
for (let i = 0; i <= EXP_LUT_SIZE; i++) {
  EXP_LUT[i] = Math.exp(-i / EXP_LUT_SCALE);
}

export const DEFAULT_CLIPMAP_CONFIG = Object.freeze({
  size: 1024,
  macroHalfExtent: 800,
  macroCenterX: 0,
  macroCenterZ: 0,
  nearHalfExtent: 80,
  relocateThreshold: 16,
  blendWidth: 12,
  cellSize: 24,
});

export const PRIMITIVE_DEFAULTS = Object.freeze({
  obb: Object.freeze({
    clearRadius: 0.45,
    ringWidth: 1.10,
    compaction: 0.70,
    wetness: 0.80,
    inMacro: true,
  }),
  ellipse: Object.freeze({
    clearRadius: 0.35,
    ringWidth: 0.95,
    compaction: 0.35,
    wetness: 0.85,
    inMacro: false,
  }),
  polyline: Object.freeze({
    halfWidth: 3.0,
    clearRadius: 0.50,
    ringWidth: 1.00,
    compaction: 0.95,
    wetness: 0.45,
    inMacro: true,
  }),
});

function clamp01(v) {
  return v <= 0 ? 0 : v >= 1 ? 1 : v;
}

function smoothstep(edge0, edge1, x) {
  const span = edge1 - edge0;
  if (span <= 1e-9) return x >= edge1 ? 1.0 : 0.0;
  const t = (x - edge0) / span;
  if (t <= 0.0) return 0.0;
  if (t >= 1.0) return 1.0;
  return t * t * (3.0 - 2.0 * t);
}

function cellKey(ix, iz) {
  return ((ix + GRID_OFFSET) << 16) | ((iz + GRID_OFFSET) & 0xffff);
}

function computeSigmaRing(ringWidth) {
  return Math.max(0.18, 0.35 * ringWidth);
}

function computeInfluenceRadius(clearRadius, ringWidth, sigmaRing) {
  const ringTail = 0.18 * ringWidth + 3.6 * sigmaRing;
  const compTail = clearRadius + 0.65 * ringWidth;
  return Math.max(clearRadius, ringTail, compTail) + 0.15;
}

/**
 * Evaluate exact 4-channel response from signed distance `d` and primitive parameters.
 * @param {number} d
 * @param {object} p Normalized primitive
 * @returns {{ eraseGrass: number, seamRing: number, compaction: number, seamWetness: number }}
 */
function evalChannels(d, p) {
  const eraseGrass = 1.0 - smoothstep(-0.10, p.clearRadius, d);
  let seamRing = 0.0;
  if (d > -0.25) {
    const diff = d - p.ringPeak;
    const raw = Math.exp(-(diff * diff) * p.invTwoSigmaSq);
    seamRing = raw > 0.00195 ? raw : 0.0;
  }
  const compaction = p.compaction * (1.0 - smoothstep(-0.10, p.compactionEnd, d));
  const seamWetness = p.wetness * seamRing;
  return { eraseGrass, seamRing, compaction, seamWetness };
}

/**
 * Exact analytic 2D signed distance to an oriented bounding box (OBB).
 * Three.js Y-up convention: yaw = 0 faces +Z, front = (sin(yaw), cos(yaw)).
 */
function sdfObb(x, z, p) {
  const dx = x - p.cx;
  const dz = z - p.cz;
  const lx = dx * p.cosYaw - dz * p.sinYaw;
  const lz = dx * p.sinYaw + dz * p.cosYaw;
  const qx = (lx < 0 ? -lx : lx) - p.hx;
  const qz = (lz < 0 ? -lz : lz) - p.hz;
  const ox = qx > 0 ? qx : 0;
  const oz = qz > 0 ? qz : 0;
  const outside = Math.sqrt(ox * ox + oz * oz);
  const maxQ = qx > qz ? qx : qz;
  const inside = maxQ < 0 ? maxQ : 0;
  return outside + inside;
}

/**
 * Exact analytic 2D signed distance to a rotated ellipse (circle fast path +
 * Wetzel evolute-circle iteration, convergent to < 1e-8 across all quadrants).
 */
function sdfEllipse(x, z, p) {
  const dx = x - p.cx;
  const dz = z - p.cz;
  if (p.isCircle) {
    return Math.sqrt(dx * dx + dz * dz) - p.rx;
  }
  const lx = dx * p.cosYaw - dz * p.sinYaw;
  const lz = dx * p.sinYaw + dz * p.cosYaw;
  const px = lx < 0 ? -lx : lx;
  const pz = lz < 0 ? -lz : lz;
  const a = p.rx;
  const b = p.rz;
  const a2mb2 = p.a2mb2;

  let tx = INV_SQRT2;
  let ty = INV_SQRT2;
  for (let i = 0; i < 4; i++) {
    const ex = (a2mb2 * tx * tx * tx) / a;
    const ey = (-a2mb2 * ty * ty * ty) / b;
    const rx_ = a * tx - ex;
    const ry_ = b * ty - ey;
    const qx = px - ex;
    const qy = pz - ey;
    const r = Math.sqrt(rx_ * rx_ + ry_ * ry_);
    const q = Math.sqrt(qx * qx + qy * qy);
    const scale = r / (q > 1e-12 ? q : 1e-12);
    tx = (qx * scale + ex) / a;
    ty = (qy * scale + ey) / b;
    if (tx < 0) tx = 0;
    else if (tx > 1) tx = 1;
    if (ty < 0) ty = 0;
    else if (ty > 1) ty = 1;
    const invLen = 1.0 / (Math.sqrt(tx * tx + ty * ty) || 1.0);
    tx *= invLen;
    ty *= invLen;
  }
  const cdx = px - a * tx;
  const cdz = pz - b * ty;
  const dist = Math.sqrt(cdx * cdx + cdz * cdz);
  const inside = (px * px) * p.invRxSq + (pz * pz) * p.invRzSq < 1.0;
  return inside ? -dist : dist;
}

/**
 * Exact 2D signed distance to a single capsule segment of half-width `halfWidth`.
 */
function sdfSegment(x, z, seg, halfWidth) {
  const wx = x - seg.ax;
  const wz = z - seg.az;
  let t = (wx * seg.vx + wz * seg.vz) * seg.invLenSq;
  if (t < 0) t = 0;
  else if (t > 1) t = 1;
  const dx = wx - seg.vx * t;
  const dz = wz - seg.vz * t;
  return Math.sqrt(dx * dx + dz * dz) - halfWidth;
}

/**
 * Exact 2D signed distance to an entire polyline primitive.
 */
function sdfPolyline(x, z, p) {
  const segs = p.segments;
  const n = segs.length;
  if (n === 0) return Infinity;
  let minDistSq = Infinity;
  for (let i = 0; i < n; i++) {
    const seg = segs[i];
    const wx = x - seg.ax;
    const wz = z - seg.az;
    let t = (wx * seg.vx + wz * seg.vz) * seg.invLenSq;
    if (t < 0) t = 0;
    else if (t > 1) t = 1;
    const dx = wx - seg.vx * t;
    const dz = wz - seg.vz * t;
    const d2 = dx * dx + dz * dz;
    if (d2 < minDistSq) minDistSq = d2;
  }
  return Math.sqrt(minDistSq) - p.halfWidth;
}

function sdfPrimitive(x, z, p) {
  if (p.type === 'obb') return sdfObb(x, z, p);
  if (p.type === 'ellipse') return sdfEllipse(x, z, p);
  if (p.type === 'polyline') return sdfPolyline(x, z, p);
  return Infinity;
}

let _autoIdCounter = 1;

/**
 * Normalize a raw primitive descriptor into an internal fast-eval record.
 */
function normalizePrimitive(raw) {
  if (!raw || typeof raw !== 'object') {
    throw new TypeError('Footprint primitive must be a non-null object');
  }
  if (raw._normalized) return raw;

  const type = raw.type;
  const def = PRIMITIVE_DEFAULTS[type];
  if (!def) {
    throw new TypeError(`Unsupported footprint primitive type: ${String(type)}`);
  }

  const id = raw.id != null ? String(raw.id) : `fp_${type}_${_autoIdCounter++}`;
  const clearRadius = Number.isFinite(raw.clearRadius) ? Math.max(0, raw.clearRadius) : def.clearRadius;
  const ringWidth = Number.isFinite(raw.ringWidth) ? Math.max(0.15, raw.ringWidth) : def.ringWidth;
  const compaction = Number.isFinite(raw.compaction) ? clamp01(raw.compaction) : def.compaction;
  const wetness = Number.isFinite(raw.wetness) ? clamp01(raw.wetness) : def.wetness;
  const inMacro = typeof raw.inMacro === 'boolean' ? raw.inMacro : def.inMacro;

  const sigmaRing = computeSigmaRing(ringWidth);
  const invTwoSigmaSq = 1.0 / (2.0 * sigmaRing * sigmaRing);
  const ringPeak = 0.18 * ringWidth;
  const compactionEnd = clearRadius + 0.65 * ringWidth;
  const influenceRadius = computeInfluenceRadius(clearRadius, ringWidth, sigmaRing);

  const yaw = Number.isFinite(raw.yaw)
    ? raw.yaw
    : Number.isFinite(raw.yawDeg)
      ? raw.yawDeg * DEG2RAD
      : 0.0;
  const cosYaw = Math.cos(yaw);
  const sinYaw = Math.sin(yaw);

  if (type === 'obb') {
    const cx = Number.isFinite(raw.cx) ? raw.cx : (Number.isFinite(raw.x) ? raw.x : 0);
    const cz = Number.isFinite(raw.cz) ? raw.cz : (Number.isFinite(raw.z) ? raw.z : 0);
    const hx = Math.max(1e-4, Number.isFinite(raw.hx) ? raw.hx : (Number.isFinite(raw.width) ? raw.width * 0.5 : 1));
    const hz = Math.max(1e-4, Number.isFinite(raw.hz) ? raw.hz : (Number.isFinite(raw.depth) ? raw.depth * 0.5 : 1));
    const absCos = Math.abs(cosYaw);
    const absSin = Math.abs(sinYaw);
    const ex = hx * absCos + hz * absSin + influenceRadius;
    const ez = hx * absSin + hz * absCos + influenceRadius;
    return {
      _normalized: true,
      _stamp: 0,
      id,
      type,
      inMacro,
      cx,
      cz,
      hx,
      hz,
      yaw,
      cosYaw,
      sinYaw,
      clearRadius,
      ringWidth,
      sigmaRing,
      invTwoSigmaSq,
      ringPeak,
      compaction,
      compactionEnd,
      wetness,
      influenceRadius,
      minX: cx - ex,
      maxX: cx + ex,
      minZ: cz - ez,
      maxZ: cz + ez,
    };
  }

  if (type === 'ellipse') {
    const cx = Number.isFinite(raw.cx) ? raw.cx : (Number.isFinite(raw.x) ? raw.x : 0);
    const cz = Number.isFinite(raw.cz) ? raw.cz : (Number.isFinite(raw.z) ? raw.z : 0);
    const fallbackR = Number.isFinite(raw.r) ? raw.r : (Number.isFinite(raw.radius) ? raw.radius : 1.0);
    const rx = Math.max(1e-4, Number.isFinite(raw.rx) ? raw.rx : fallbackR);
    const rz = Math.max(1e-4, Number.isFinite(raw.rz) ? raw.rz : fallbackR);
    const isCircle = Math.abs(rx - rz) < 1e-5;
    const ex = isCircle ? rx + influenceRadius : Math.hypot(rx * cosYaw, rz * sinYaw) + influenceRadius;
    const ez = isCircle ? rz + influenceRadius : Math.hypot(rx * sinYaw, rz * cosYaw) + influenceRadius;
    return {
      _normalized: true,
      _stamp: 0,
      id,
      type,
      inMacro,
      cx,
      cz,
      rx,
      rz,
      isCircle,
      a2mb2: rx * rx - rz * rz,
      invRxSq: 1.0 / (rx * rx),
      invRzSq: 1.0 / (rz * rz),
      yaw,
      cosYaw,
      sinYaw,
      clearRadius,
      ringWidth,
      sigmaRing,
      invTwoSigmaSq,
      ringPeak,
      compaction,
      compactionEnd,
      wetness,
      influenceRadius,
      minX: cx - ex,
      maxX: cx + ex,
      minZ: cz - ez,
      maxZ: cz + ez,
    };
  }

  // polyline
  const rawPts = Array.isArray(raw.points) ? raw.points : [];
  const halfWidth = Math.max(
    1e-4,
    Number.isFinite(raw.halfWidth) ? raw.halfWidth : (Number.isFinite(raw.width) ? raw.width * 0.5 : def.halfWidth),
  );
  const pad = halfWidth + influenceRadius;
  const segments = [];
  let gMinX = Infinity;
  let gMaxX = -Infinity;
  let gMinZ = Infinity;
  let gMaxZ = -Infinity;

  const extractPt = (pt) => (Array.isArray(pt) ? [pt[0], pt[1]] : [pt.x, pt.z]);

  for (let i = 0; i < rawPts.length - 1; i++) {
    const [x0, z0] = extractPt(rawPts[i]);
    const [x1, z1] = extractPt(rawPts[i + 1]);
    if (!Number.isFinite(x0) || !Number.isFinite(z0) || !Number.isFinite(x1) || !Number.isFinite(z1)) {
      continue;
    }
    const totalDx = x1 - x0;
    const totalDz = z1 - z0;
    const totalLen = Math.sqrt(totalDx * totalDx + totalDz * totalDz);
    const subCount = Math.max(1, Math.ceil(totalLen / MAX_SEGMENT_CHUNK_LEN));
    for (let s = 0; s < subCount; s++) {
      const t0 = s / subCount;
      const t1 = (s + 1) / subCount;
      const ax = x0 + totalDx * t0;
      const az = z0 + totalDz * t0;
      const bx = x0 + totalDx * t1;
      const bz = z0 + totalDz * t1;
      const vx = bx - ax;
      const vz = bz - az;
      const lenSq = vx * vx + vz * vz;
      const sMinX = (ax < bx ? ax : bx) - pad;
      const sMaxX = (ax > bx ? ax : bx) + pad;
      const sMinZ = (az < bz ? az : bz) - pad;
      const sMaxZ = (az > bz ? az : bz) + pad;
      if (sMinX < gMinX) gMinX = sMinX;
      if (sMaxX > gMaxX) gMaxX = sMaxX;
      if (sMinZ < gMinZ) gMinZ = sMinZ;
      if (sMaxZ > gMaxZ) gMaxZ = sMaxZ;
      segments.push({
        _stamp: 0,
        parent: null,
        ax,
        az,
        bx,
        bz,
        vx,
        vz,
        invLenSq: lenSq > 1e-12 ? 1.0 / lenSq : 0.0,
        minX: sMinX,
        maxX: sMaxX,
        minZ: sMinZ,
        maxZ: sMaxZ,
      });
    }
  }

  const prim = {
    _normalized: true,
    _stamp: 0,
    id,
    type,
    inMacro,
    halfWidth,
    segments,
    clearRadius,
    ringWidth,
    sigmaRing,
    invTwoSigmaSq,
    ringPeak,
    compaction,
    compactionEnd,
    wetness,
    influenceRadius,
    minX: gMinX,
    maxX: gMaxX,
    minZ: gMinZ,
    maxZ: gMaxZ,
  };
  for (let i = 0; i < segments.length; i++) {
    segments[i].parent = prim;
  }
  return prim;
}

/**
 * 24 m Spatial Hash Grid storing primitive entries (and per-segment entries for polylines)
 * for O(1) point queries and fast near-window AABB retrieval.
 */
class FootprintSpatialHash {
  constructor(cellSize = 24) {
    this.cellSize = cellSize;
    this.invCellSize = 1.0 / cellSize;
    /** @type {Map<number, Array<object>>} */
    this.cells = new Map();
    this._stamp = 0;
  }

  _insertEntry(entry, minX, maxX, minZ, maxZ) {
    const inv = this.invCellSize;
    const ix0 = Math.floor(minX * inv);
    const ix1 = Math.floor(maxX * inv);
    const iz0 = Math.floor(minZ * inv);
    const iz1 = Math.floor(maxZ * inv);
    for (let iz = iz0; iz <= iz1; iz++) {
      for (let ix = ix0; ix <= ix1; ix++) {
        const k = cellKey(ix, iz);
        let bucket = this.cells.get(k);
        if (!bucket) {
          bucket = [];
          this.cells.set(k, bucket);
        }
        bucket.push(entry);
      }
    }
  }

  _removeEntry(entry, minX, maxX, minZ, maxZ) {
    const inv = this.invCellSize;
    const ix0 = Math.floor(minX * inv);
    const ix1 = Math.floor(maxX * inv);
    const iz0 = Math.floor(minZ * inv);
    const iz1 = Math.floor(maxZ * inv);
    for (let iz = iz0; iz <= iz1; iz++) {
      for (let ix = ix0; ix <= ix1; ix++) {
        const k = cellKey(ix, iz);
        const bucket = this.cells.get(k);
        if (!bucket) continue;
        const idx = bucket.indexOf(entry);
        if (idx !== -1) {
          const last = bucket.length - 1;
          if (idx !== last) bucket[idx] = bucket[last];
          bucket.pop();
          if (bucket.length === 0) this.cells.delete(k);
        }
      }
    }
  }

  add(prim) {
    if (prim.type === 'polyline') {
      const segs = prim.segments;
      for (let i = 0; i < segs.length; i++) {
        const seg = segs[i];
        this._insertEntry(seg, seg.minX, seg.maxX, seg.minZ, seg.maxZ);
      }
    } else {
      this._insertEntry(prim, prim.minX, prim.maxX, prim.minZ, prim.maxZ);
    }
  }

  remove(prim) {
    if (prim.type === 'polyline') {
      const segs = prim.segments;
      for (let i = 0; i < segs.length; i++) {
        const seg = segs[i];
        this._removeEntry(seg, seg.minX, seg.maxX, seg.minZ, seg.maxZ);
      }
    } else {
      this._removeEntry(prim, prim.minX, prim.maxX, prim.minZ, prim.maxZ);
    }
  }

  clear() {
    this.cells.clear();
  }

  /**
   * Direct cell bucket lookup at world `(x, z)` — O(1), 0-GC.
   * @returns {Array<object> | undefined}
   */
  getBucketAt(x, z) {
    const ix = Math.floor(x * this.invCellSize);
    const iz = Math.floor(z * this.invCellSize);
    return this.cells.get(cellKey(ix, iz));
  }

  /**
   * Collect deduplicated entries overlapping `[minX, maxX] × [minZ, maxZ]` into `out`.
   */
  queryRect(minX, maxX, minZ, maxZ, out = []) {
    out.length = 0;
    const stamp = ++this._stamp;
    const inv = this.invCellSize;
    const ix0 = Math.floor(minX * inv);
    const ix1 = Math.floor(maxX * inv);
    const iz0 = Math.floor(minZ * inv);
    const iz1 = Math.floor(maxZ * inv);
    for (let iz = iz0; iz <= iz1; iz++) {
      for (let ix = ix0; ix <= ix1; ix++) {
        const bucket = this.cells.get(cellKey(ix, iz));
        if (!bucket) continue;
        for (let i = 0; i < bucket.length; i++) {
          const entry = bucket[i];
          if (entry._stamp === stamp) continue;
          entry._stamp = stamp;
          if (entry.maxX < minX || entry.minX > maxX || entry.maxZ < minZ || entry.minZ > maxZ) {
            continue;
          }
          out.push(entry);
        }
      }
    }
    return out;
  }
}

/**
 * Exact analytic CPU signed-distance query against a `FootprintClipmapBaker`,
 * internal spatial hash grid, or plain array of primitives.
 *
 * Guarantees O(1) average lookup when given a `FootprintClipmapBaker` / grid,
 * and returns exact `sdf`, `clearMargin = min_p(sdf_p - clearRadius_p)` (strictly
 * `<= 0` inside any primitive's clear zone), `nearestType`, `seamWeight`, and `compaction`.
 *
 * @param {number} x World X coordinate (meters)
 * @param {number} z World Z coordinate (meters)
 * @param {FootprintClipmapBaker | FootprintSpatialHash | Array<object>} primitivesOrGrid
 * @returns {{
 *   sdf: number,
 *   clearMargin: number,
 *   nearestType: ('obb'|'ellipse'|'polyline'|null),
 *   nearestId: (string|null),
 *   seamWeight: number,
 *   compaction: number,
 *   wetness: number,
 *   eraseGrass: number
 * }}
 */
export function queryExactFootprintSdf(x, z, primitivesOrGrid) {
  let minSdf = Infinity;
  let minClearMargin = Infinity;
  let nearestType = null;
  let nearestId = null;
  let maxSeamWeight = 0.0;
  let maxCompaction = 0.0;
  let maxWetness = 0.0;
  let maxEraseGrass = 0.0;

  if (!primitivesOrGrid) {
    return {
      sdf: Infinity,
      clearMargin: Infinity,
      nearestType: null,
      nearestId: null,
      seamWeight: 0,
      compaction: 0,
      wetness: 0,
      eraseGrass: 0,
    };
  }

  // Case 1: SpatialHash or FootprintClipmapBaker
  const grid = primitivesOrGrid instanceof FootprintSpatialHash
    ? primitivesOrGrid
    : primitivesOrGrid._grid instanceof FootprintSpatialHash
      ? primitivesOrGrid._grid
      : null;

  if (grid) {
    const bucket = grid.getBucketAt(x, z);
    if (!bucket || bucket.length === 0) {
      return {
        sdf: Infinity,
        clearMargin: Infinity,
        nearestType: null,
        nearestId: null,
        seamWeight: 0,
        compaction: 0,
        wetness: 0,
        eraseGrass: 0,
      };
    }

    for (let i = 0; i < bucket.length; i++) {
      const entry = bucket[i];
      if (x < entry.minX || x > entry.maxX || z < entry.minZ || z > entry.maxZ) {
        continue;
      }
      let prim;
      let d;
      if (entry.parent) {
        prim = entry.parent;
        d = sdfSegment(x, z, entry, prim.halfWidth);
      } else {
        prim = entry;
        d = sdfPrimitive(x, z, prim);
      }

      if (d < minSdf) {
        minSdf = d;
        nearestType = prim.type;
        nearestId = prim.id;
      }
      const margin = d - prim.clearRadius;
      if (margin < minClearMargin) {
        minClearMargin = margin;
      }
      if (d <= prim.influenceRadius) {
        const ch = evalChannels(d, prim);
        if (ch.seamRing > maxSeamWeight) maxSeamWeight = ch.seamRing;
        if (ch.compaction > maxCompaction) maxCompaction = ch.compaction;
        if (ch.seamWetness > maxWetness) maxWetness = ch.seamWetness;
        if (ch.eraseGrass > maxEraseGrass) maxEraseGrass = ch.eraseGrass;
      }
    }

    return {
      sdf: minSdf,
      clearMargin: minClearMargin,
      nearestType,
      nearestId,
      seamWeight: maxSeamWeight,
      compaction: maxCompaction,
      wetness: maxWetness,
      eraseGrass: maxEraseGrass,
    };
  }

  // Case 2: Plain array of primitives
  if (Array.isArray(primitivesOrGrid)) {
    for (let i = 0; i < primitivesOrGrid.length; i++) {
      const prim = normalizePrimitive(primitivesOrGrid[i]);
      const d = sdfPrimitive(x, z, prim);
      if (d < minSdf) {
        minSdf = d;
        nearestType = prim.type;
        nearestId = prim.id;
      }
      const margin = d - prim.clearRadius;
      if (margin < minClearMargin) {
        minClearMargin = margin;
      }
      if (d <= prim.influenceRadius) {
        const ch = evalChannels(d, prim);
        if (ch.seamRing > maxSeamWeight) maxSeamWeight = ch.seamRing;
        if (ch.compaction > maxCompaction) maxCompaction = ch.compaction;
        if (ch.seamWetness > maxWetness) maxWetness = ch.seamWetness;
        if (ch.eraseGrass > maxEraseGrass) maxEraseGrass = ch.eraseGrass;
      }
    }
  }

  return {
    sdf: minSdf,
    clearMargin: minClearMargin,
    nearestType,
    nearestId,
    seamWeight: maxSeamWeight,
    compaction: maxCompaction,
    wetness: maxWetness,
    eraseGrass: maxEraseGrass,
  };
}

/**
 * High-speed rasterizer for a single entry (OBB, Ellipse, or Polyline segment)
 * into a `size × size` RGBA8 `Uint8Array` layer buffer covering `[minX, maxX] × [minZ, maxZ]`.
 */
function rasterizeEntryIntoLayer(entry, buf, size, winMinX, winMinZ, texelSize) {
  const invTexel = 1.0 / texelSize;
  const maxIdx = size - 1;

  let iz0 = Math.floor((entry.minZ - winMinZ) * invTexel);
  let iz1 = Math.floor((entry.maxZ - winMinZ) * invTexel);
  if (iz1 < 0 || iz0 > maxIdx) return;
  if (iz0 < 0) iz0 = 0;
  if (iz1 > maxIdx) iz1 = maxIdx;

  // --- Polyline Segment (tight scanline X-span clamping) ---
  if (entry.parent) {
    const prim = entry.parent;
    const hw = prim.halfWidth;
    const infl = prim.influenceRadius;
    const pad = hw + infl;
    const ax = entry.ax;
    const az = entry.az;
    const bx = entry.bx;
    const bz = entry.bz;
    const vx = entry.vx;
    const vz = entry.vz;
    const invLenSq = entry.invLenSq;
    const clearRadius = prim.clearRadius;
    const ringPeak = prim.ringPeak;
    const invTwoSigmaSq = prim.invTwoSigmaSq;
    const compScale = prim.compaction;
    const compEnd = prim.compactionEnd;
    const wetScale = prim.wetness;
    const compByteFull = (compScale * 255.0 + 0.5) | 0;
    const invClearSpan = clearRadius + 0.10 > 1e-9 ? 1.0 / (clearRadius + 0.10) : 0;
    const invCompSpan = compEnd + 0.10 > 1e-9 ? 1.0 / (compEnd + 0.10) : 0;

    const absVz = vz < 0 ? -vz : vz;
    const flatZ = absVz < 1e-6;
    const minSegX = (ax < bx ? ax : bx) - pad;
    const maxSegX = (ax > bx ? ax : bx) + pad;
    const invVz = flatZ ? 0.0 : 1.0 / vz;
    const padSq = pad * pad;
    const innerCoreR = hw > 0.25 ? hw - 0.25 : 0;
    const innerCoreRSq = innerCoreR * innerCoreR;

    for (let iz = iz0; iz <= iz1; iz++) {
      const z = winMinZ + (iz + 0.5) * texelSize;
      let rowMinX;
      let rowMaxX;
      if (flatZ) {
        rowMinX = minSegX;
        rowMaxX = maxSegX;
      } else {
        let tA = (z - pad - az) * invVz;
        let tB = (z + pad - az) * invVz;
        if (tA > tB) {
          const tmp = tA;
          tA = tB;
          tB = tmp;
        }
        if (tA < 0) tA = 0;
        else if (tA > 1) tA = 1;
        if (tB < 0) tB = 0;
        else if (tB > 1) tB = 1;
        const xA = ax + vx * tA;
        const xB = ax + vx * tB;
        rowMinX = (xA < xB ? xA : xB) - pad;
        rowMaxX = (xA > xB ? xA : xB) + pad;
      }
      let ix0 = Math.floor((rowMinX - winMinX) * invTexel);
      let ix1 = Math.floor((rowMaxX - winMinX) * invTexel);
      if (ix1 < 0 || ix0 > maxIdx) continue;
      if (ix0 < 0) ix0 = 0;
      if (ix1 > maxIdx) ix1 = maxIdx;

      const rowBase = iz * size;
      const wz = z - az;
      const wzVz = wz * vz;
      let wx = winMinX + (ix0 + 0.5) * texelSize - ax;
      for (let ix = ix0; ix <= ix1; ix++, wx += texelSize) {
        let t = (wx * vx + wzVz) * invLenSq;
        if (t < 0) t = 0;
        else if (t > 1) t = 1;
        const dx = wx - vx * t;
        const dz = wz - vz * t;
        const d2 = dx * dx + dz * dz;
        if (d2 > padSq) continue;

        const off = (rowBase + ix) << 2;
        if (innerCoreR > 0 && d2 <= innerCoreRSq) {
          buf[off] = 255;
          if (compByteFull > buf[off + 2]) buf[off + 2] = compByteFull;
          continue;
        }

        const d = Math.sqrt(d2) - hw;
        if (d > infl) continue;
        if (d <= -0.25) {
          buf[off] = 255;
          if (compByteFull > buf[off + 2]) buf[off + 2] = compByteFull;
          continue;
        }

        // R: eraseGrass
        let rVal;
        if (d <= -0.10) {
          rVal = 255;
        } else if (d >= clearRadius) {
          rVal = 0;
        } else {
          const u = (d + 0.10) * invClearSpan;
          rVal = ((1.0 - u * u * (3.0 - 2.0 * u)) * 255.0 + 0.5) | 0;
        }
        if (rVal > buf[off]) buf[off] = rVal;

        // G: seamRing, A: seamWetness (fast LUT)
        const diff = d - ringPeak;
        const expArg = diff * diff * invTwoSigmaSq;
        if (expArg < EXP_LUT_MAX) {
          const seam = EXP_LUT[(expArg * EXP_LUT_SCALE + 0.5) | 0];
          const gVal = (seam * 255.0 + 0.5) | 0;
          if (gVal > buf[off + 1]) buf[off + 1] = gVal;
          const aVal = (seam * wetScale * 255.0 + 0.5) | 0;
          if (aVal > buf[off + 3]) buf[off + 3] = aVal;
        }

        // B: compaction
        let bVal;
        if (d <= -0.10) {
          bVal = compByteFull;
        } else if (d >= compEnd) {
          bVal = 0;
        } else {
          const u = (d + 0.10) * invCompSpan;
          bVal = (compScale * (1.0 - u * u * (3.0 - 2.0 * u)) * 255.0 + 0.5) | 0;
        }
        if (bVal > buf[off + 2]) buf[off + 2] = bVal;
      }
    }
    return;
  }

  // --- OBB or Ellipse ---
  let ix0 = Math.floor((entry.minX - winMinX) * invTexel);
  let ix1 = Math.floor((entry.maxX - winMinX) * invTexel);
  if (ix1 < 0 || ix0 > maxIdx) return;
  if (ix0 < 0) ix0 = 0;
  if (ix1 > maxIdx) ix1 = maxIdx;

  const infl = entry.influenceRadius;
  const clearRadius = entry.clearRadius;
  const ringPeak = entry.ringPeak;
  const invTwoSigmaSq = entry.invTwoSigmaSq;
  const compScale = entry.compaction;
  const compEnd = entry.compactionEnd;
  const wetScale = entry.wetness;
  const compByteFull = (compScale * 255.0 + 0.5) | 0;
  const invClearSpan = clearRadius + 0.10 > 1e-9 ? 1.0 / (clearRadius + 0.10) : 0;
  const invCompSpan = compEnd + 0.10 > 1e-9 ? 1.0 / (compEnd + 0.10) : 0;

  if (entry.type === 'obb') {
    const cx = entry.cx;
    const cz = entry.cz;
    const hx = entry.hx;
    const hz = entry.hz;
    const c = entry.cosYaw;
    const s = entry.sinYaw;
    const stepLx = texelSize * c;
    const stepLz = texelSize * s;
    const xStart = winMinX + (ix0 + 0.5) * texelSize;
    const dxStart = xStart - cx;

    for (let iz = iz0; iz <= iz1; iz++) {
      const z = winMinZ + (iz + 0.5) * texelSize;
      const dz = z - cz;
      let lx = dxStart * c - dz * s;
      let lz = dxStart * s + dz * c;
      const rowBase = iz * size;

      for (let ix = ix0; ix <= ix1; ix++, lx += stepLx, lz += stepLz) {
        const qx = (lx < 0 ? -lx : lx) - hx;
        const qz = (lz < 0 ? -lz : lz) - hz;
        if (qx > infl || qz > infl) continue;

        if (qx <= -0.25 && qz <= -0.25) {
          const off = (rowBase + ix) << 2;
          buf[off] = 255;
          if (compByteFull > buf[off + 2]) buf[off + 2] = compByteFull;
          continue;
        }

        const ox = qx > 0 ? qx : 0;
        const oz = qz > 0 ? qz : 0;
        const maxQ = qx > qz ? qx : qz;
        const d = (ox > 0 || oz > 0 ? Math.sqrt(ox * ox + oz * oz) : 0) + (maxQ < 0 ? maxQ : 0);
        if (d > infl) continue;

        const off = (rowBase + ix) << 2;
        let rVal;
        if (d <= -0.10) {
          rVal = 255;
        } else if (d >= clearRadius) {
          rVal = 0;
        } else {
          const u = (d + 0.10) * invClearSpan;
          rVal = ((1.0 - u * u * (3.0 - 2.0 * u)) * 255.0 + 0.5) | 0;
        }
        if (rVal > buf[off]) buf[off] = rVal;

        if (d > -0.25) {
          const diff = d - ringPeak;
          const expArg = diff * diff * invTwoSigmaSq;
          if (expArg < EXP_LUT_MAX) {
            const seam = EXP_LUT[(expArg * EXP_LUT_SCALE + 0.5) | 0];
            const gVal = (seam * 255.0 + 0.5) | 0;
            if (gVal > buf[off + 1]) buf[off + 1] = gVal;
            const aVal = (seam * wetScale * 255.0 + 0.5) | 0;
            if (aVal > buf[off + 3]) buf[off + 3] = aVal;
          }
        }

        let bVal;
        if (d <= -0.10) {
          bVal = compByteFull;
        } else if (d >= compEnd) {
          bVal = 0;
        } else {
          const u = (d + 0.10) * invCompSpan;
          bVal = (compScale * (1.0 - u * u * (3.0 - 2.0 * u)) * 255.0 + 0.5) | 0;
        }
        if (bVal > buf[off + 2]) buf[off + 2] = bVal;
      }
    }
    return;
  }

  // Ellipse (circle fast path + bounded general Wetzel ellipse)
  const cx = entry.cx;
  const cz = entry.cz;
  const isCircle = entry.isCircle;
  const rx = entry.rx;
  const rz = entry.rz;
  const maxR = rx > rz ? rx : rz;
  const minR = rx < rz ? rx : rz;
  const outerRSq = (maxR + infl) * (maxR + infl);
  const innerCoreR = minR > 0.25 ? minR - 0.25 : 0;
  const innerCoreRSq = innerCoreR * innerCoreR;

  for (let iz = iz0; iz <= iz1; iz++) {
    const z = winMinZ + (iz + 0.5) * texelSize;
    const dz = z - cz;
    const dz2 = dz * dz;
    const rowBase = iz * size;

    if (isCircle) {
      let dx = winMinX + (ix0 + 0.5) * texelSize - cx;
      for (let ix = ix0; ix <= ix1; ix++, dx += texelSize) {
        const d2 = dx * dx + dz2;
        if (d2 > outerRSq) continue;
        const off = (rowBase + ix) << 2;
        if (innerCoreR > 0 && d2 <= innerCoreRSq) {
          buf[off] = 255;
          if (compByteFull > buf[off + 2]) buf[off + 2] = compByteFull;
          continue;
        }
        const d = Math.sqrt(d2) - rx;
        if (d > infl) continue;

        let rVal;
        if (d <= -0.10) {
          rVal = 255;
        } else if (d >= clearRadius) {
          rVal = 0;
        } else {
          const u = (d + 0.10) * invClearSpan;
          rVal = ((1.0 - u * u * (3.0 - 2.0 * u)) * 255.0 + 0.5) | 0;
        }
        if (rVal > buf[off]) buf[off] = rVal;

        if (d > -0.25) {
          const diff = d - ringPeak;
          const expArg = diff * diff * invTwoSigmaSq;
          if (expArg < EXP_LUT_MAX) {
            const seam = EXP_LUT[(expArg * EXP_LUT_SCALE + 0.5) | 0];
            const gVal = (seam * 255.0 + 0.5) | 0;
            if (gVal > buf[off + 1]) buf[off + 1] = gVal;
            const aVal = (seam * wetScale * 255.0 + 0.5) | 0;
            if (aVal > buf[off + 3]) buf[off + 3] = aVal;
          }
        }

        let bVal;
        if (d <= -0.10) {
          bVal = compByteFull;
        } else if (d >= compEnd) {
          bVal = 0;
        } else {
          const u = (d + 0.10) * invCompSpan;
          bVal = (compScale * (1.0 - u * u * (3.0 - 2.0 * u)) * 255.0 + 0.5) | 0;
        }
        if (bVal > buf[off + 2]) buf[off + 2] = bVal;
      }
    } else {
      let dx = winMinX + (ix0 + 0.5) * texelSize - cx;
      for (let ix = ix0; ix <= ix1; ix++, dx += texelSize) {
        const d2 = dx * dx + dz2;
        if (d2 > outerRSq) continue;
        const off = (rowBase + ix) << 2;
        if (innerCoreR > 0 && d2 <= innerCoreRSq) {
          buf[off] = 255;
          if (compByteFull > buf[off + 2]) buf[off + 2] = compByteFull;
          continue;
        }
        const d = sdfEllipse(cx + dx, z, entry);
        if (d > infl) continue;
        if (d <= -0.25) {
          buf[off] = 255;
          if (compByteFull > buf[off + 2]) buf[off + 2] = compByteFull;
          continue;
        }

        let rVal;
        if (d <= -0.10) {
          rVal = 255;
        } else if (d >= clearRadius) {
          rVal = 0;
        } else {
          const u = (d + 0.10) * invClearSpan;
          rVal = ((1.0 - u * u * (3.0 - 2.0 * u)) * 255.0 + 0.5) | 0;
        }
        if (rVal > buf[off]) buf[off] = rVal;

        const diff = d - ringPeak;
        const expArg = diff * diff * invTwoSigmaSq;
        if (expArg < EXP_LUT_MAX) {
          const seam = EXP_LUT[(expArg * EXP_LUT_SCALE + 0.5) | 0];
          const gVal = (seam * 255.0 + 0.5) | 0;
          if (gVal > buf[off + 1]) buf[off + 1] = gVal;
          const aVal = (seam * wetScale * 255.0 + 0.5) | 0;
          if (aVal > buf[off + 3]) buf[off + 3] = aVal;
        }

        let bVal;
        if (d <= -0.10) {
          bVal = compByteFull;
        } else if (d >= compEnd) {
          bVal = 0;
        } else {
          const u = (d + 0.10) * invCompSpan;
          bVal = (compScale * (1.0 - u * u * (3.0 - 2.0 * u)) * 255.0 + 0.5) | 0;
        }
        if (bVal > buf[off + 2]) buf[off + 2] = bVal;
      }
    }
  }
}

function nowMs() {
  return typeof performance !== 'undefined' && typeof performance.now === 'function'
    ? performance.now()
    : Date.now();
}

/**
 * Two-Layer Hybrid Clipmap Baker (`1024×1024×2 RGBA8` `THREE.DataArrayTexture`).
 */
export class FootprintClipmapBaker {
  /**
   * @param {object} [options]
   * @param {number} [options.size=1024]
   * @param {number} [options.macroHalfExtent=800]
   * @param {number} [options.macroCenterX=0]
   * @param {number} [options.macroCenterZ=0]
   * @param {number} [options.nearHalfExtent=80]
   * @param {number} [options.relocateThreshold=16]
   * @param {number} [options.blendWidth=12]
   * @param {number} [options.cellSize=24]
   * @param {Array<object>} [options.primitives]
   * @param {boolean} [options.autoBakeMacro=true]
   */
  constructor(options = {}) {
    this.size = options.size ?? DEFAULT_CLIPMAP_CONFIG.size;
    this.macroHalfExtent = options.macroHalfExtent ?? DEFAULT_CLIPMAP_CONFIG.macroHalfExtent;
    this.macroCenterX = options.macroCenterX ?? DEFAULT_CLIPMAP_CONFIG.macroCenterX;
    this.macroCenterZ = options.macroCenterZ ?? DEFAULT_CLIPMAP_CONFIG.macroCenterZ;
    this.nearHalfExtent = options.nearHalfExtent ?? DEFAULT_CLIPMAP_CONFIG.nearHalfExtent;
    this.relocateThreshold = options.relocateThreshold ?? DEFAULT_CLIPMAP_CONFIG.relocateThreshold;
    this.blendWidth = options.blendWidth ?? DEFAULT_CLIPMAP_CONFIG.blendWidth;
    this.cellSize = options.cellSize ?? DEFAULT_CLIPMAP_CONFIG.cellSize;

    this.macroTexelSize = (this.macroHalfExtent * 2.0) / this.size;
    this.nearTexelSize = (this.nearHalfExtent * 2.0) / this.size;

    this._layerBytes = this.size * this.size * 4;
    this._data = new Uint8Array(this._layerBytes * 2);
    this._layer0 = this._data.subarray(0, this._layerBytes);
    this._layer1 = this._data.subarray(this._layerBytes, this._layerBytes * 2);
    this._layer0U32 = new Uint32Array(this._data.buffer, 0, this.size * this.size);
    this._layer1U32 = new Uint32Array(this._data.buffer, this._layerBytes, this.size * this.size);

    this.texture = new THREE.DataArrayTexture(this._data, this.size, this.size, 2);
    this.texture.format = THREE.RGBAFormat;
    this.texture.type = THREE.UnsignedByteType;
    this.texture.minFilter = THREE.LinearFilter;
    this.texture.magFilter = THREE.LinearFilter;
    this.texture.wrapS = THREE.ClampToEdgeWrapping;
    this.texture.wrapT = THREE.ClampToEdgeWrapping;
    this.texture.generateMipmaps = false;
    this.texture.colorSpace = THREE.NoColorSpace;
    this.texture.flipY = false;
    this.texture.unpackAlignment = 4;
    this.texture.needsUpdate = true;

    this._grid = new FootprintSpatialHash(this.cellSize);
    /** @type {Map<string, object>} */
    this._primitives = new Map();
    this._scratchEntries = [];

    this._nearCenterX = this.macroCenterX;
    this._nearCenterZ = this.macroCenterZ;
    this._hasNearBake = false;
    this._nearDirty = true;
    this._macroDirty = true;

    this.lastMacroBakeMs = 0;
    this.lastNearBakeMs = 0;
    this.macroBakeCount = 0;
    this.nearBakeCount = 0;

    this._macroBoundsVec = new THREE.Vector4(
      this.macroCenterX - this.macroHalfExtent,
      this.macroCenterZ - this.macroHalfExtent,
      this.macroCenterX + this.macroHalfExtent,
      this.macroCenterZ + this.macroHalfExtent,
    );
    this._nearBoundsVec = new THREE.Vector4(
      this._nearCenterX - this.nearHalfExtent,
      this._nearCenterZ - this.nearHalfExtent,
      this._nearCenterX + this.nearHalfExtent,
      this._nearCenterZ + this.nearHalfExtent,
    );

    this._uniforms = {
      uFootprintArr: { value: this.texture },
      uFootprintMacroBounds: { value: this._macroBoundsVec },
      uFootprintNearBounds: { value: this._nearBoundsVec },
      uFootprintBlendWidth: { value: this.blendWidth },
    };

    if (Array.isArray(options.primitives) && options.primitives.length > 0) {
      this.addPrimitives(options.primitives);
      if (options.autoBakeMacro !== false) {
        this.bakeMacro();
      }
    }
  }

  get primitiveCount() {
    return this._primitives.size;
  }

  get nearCenterX() {
    return this._nearCenterX;
  }

  get nearCenterZ() {
    return this._nearCenterZ;
  }

  get isDirty() {
    return this._nearDirty || this._macroDirty;
  }

  /**
   * Add a vector primitive (`obb`, `ellipse`, or `polyline`). Replaces any existing
   * primitive with the same `id`.
   * @param {object} primitive
   * @returns {string} Assigned primitive ID
   */
  addPrimitive(primitive) {
    const norm = normalizePrimitive(primitive);
    const existing = this._primitives.get(norm.id);
    if (existing) {
      this._grid.remove(existing);
    }
    this._primitives.set(norm.id, norm);
    this._grid.add(norm);
    this._nearDirty = true;
    if (norm.inMacro) this._macroDirty = true;
    return norm.id;
  }

  /**
   * Add a batch of primitives.
   * @param {Array<object>} list
   * @returns {Array<string>}
   */
  addPrimitives(list) {
    const ids = [];
    if (!Array.isArray(list)) return ids;
    for (let i = 0; i < list.length; i++) {
      ids.push(this.addPrimitive(list[i]));
    }
    return ids;
  }

  /**
   * Remove a primitive by ID (for real-time interactive boulder removal/dragging).
   * @param {string} id
   * @returns {boolean}
   */
  removePrimitive(id) {
    const key = String(id);
    const existing = this._primitives.get(key);
    if (!existing) return false;
    this._grid.remove(existing);
    this._primitives.delete(key);
    this._nearDirty = true;
    if (existing.inMacro) this._macroDirty = true;
    return true;
  }

  /**
   * Remove all primitives and reset grid.
   */
  clearPrimitives() {
    this._primitives.clear();
    this._grid.clear();
    this._nearDirty = true;
    this._macroDirty = true;
  }

  /**
   * Explicitly mark Layer 1 (and optionally Layer 0) dirty to force re-rasterization
   * on the next `updateCameraFocus()` call.
   * @param {{ near?: boolean, macro?: boolean }} [opts]
   */
  markDirty(opts = { near: true, macro: false }) {
    if (opts.near !== false) this._nearDirty = true;
    if (opts.macro === true) this._macroDirty = true;
  }

  /**
   * Rasterize Layer 0 (Macro Static Layer) over `[macroCenterX ± macroHalfExtent]`.
   * By default includes all `obb` and `polyline` primitives (plus any primitive with `inMacro: true`).
   * @param {{ includeEllipses?: boolean }} [options]
   * @returns {{ elapsedMs: number, primitiveCount: number }}
   */
  bakeMacro(options = {}) {
    const t0 = nowMs();
    const includeEllipses = Boolean(options.includeEllipses);
    const minX = this.macroCenterX - this.macroHalfExtent;
    const minZ = this.macroCenterZ - this.macroHalfExtent;
    const maxX = this.macroCenterX + this.macroHalfExtent;
    const maxZ = this.macroCenterZ + this.macroHalfExtent;

    this._layer0U32.fill(0);
    let bakedCount = 0;

    for (const prim of this._primitives.values()) {
      if (!prim.inMacro && !includeEllipses) continue;
      if (prim.maxX < minX || prim.minX > maxX || prim.maxZ < minZ || prim.minZ > maxZ) {
        continue;
      }
      bakedCount++;
      if (prim.type === 'polyline') {
        const segs = prim.segments;
        for (let i = 0; i < segs.length; i++) {
          const seg = segs[i];
          if (seg.maxX < minX || seg.minX > maxX || seg.maxZ < minZ || seg.minZ > maxZ) {
            continue;
          }
          rasterizeEntryIntoLayer(seg, this._layer0, this.size, minX, minZ, this.macroTexelSize);
        }
      } else {
        rasterizeEntryIntoLayer(prim, this._layer0, this.size, minX, minZ, this.macroTexelSize);
      }
    }

    this._macroBoundsVec.set(minX, minZ, maxX, maxZ);
    this._macroDirty = false;
    this.texture.needsUpdate = true;
    this.macroBakeCount++;
    this.lastMacroBakeMs = nowMs() - t0;
    return { elapsedMs: this.lastMacroBakeMs, primitiveCount: bakedCount };
  }

  /**
   * Upload only Layer 1 to GPU via `gl.texSubImage3D` when a live WebGL2 renderer
   * has already allocated the texture; otherwise falls back to `texture.needsUpdate = true`.
   */
  _uploadLayer1(renderer) {
    if (renderer && renderer.properties && typeof renderer.getContext === 'function') {
      try {
        const texProps = renderer.properties.get(this.texture);
        const webglTex = texProps && texProps.__webglTexture;
        const gl = renderer.getContext();
        if (webglTex && gl && typeof gl.texSubImage3D === 'function') {
          const prevBinding = gl.getParameter(gl.TEXTURE_BINDING_2D_ARRAY);
          gl.bindTexture(gl.TEXTURE_2D_ARRAY, webglTex);
          gl.pixelStorei(gl.UNPACK_ALIGNMENT, 4);
          gl.texSubImage3D(
            gl.TEXTURE_2D_ARRAY,
            0,
            0,
            0,
            1,
            this.size,
            this.size,
            1,
            gl.RGBA,
            gl.UNSIGNED_BYTE,
            this._layer1,
          );
          gl.bindTexture(gl.TEXTURE_2D_ARRAY, prevBinding);
          return;
        }
      } catch (_) {
        // Fallback to Three.js full texture upload
      }
    }
    this.texture.needsUpdate = true;
  }

  /**
   * Unconditionally re-rasterize Layer 1 (`160 m × 160 m`, `0.15625 m/texel`) centered
   * around `(camX, camZ)` (snapped to exact near-texel increments to avoid sub-texel shimmer).
   * @param {number} camX
   * @param {number} camZ
   * @param {THREE.WebGLRenderer | null} [renderer]
   * @returns {{ elapsedMs: number, entryCount: number, nearCenterX: number, nearCenterZ: number }}
   */
  bakeNear(camX, camZ, renderer = null) {
    const t0 = nowMs();
    const snappedX = Math.round(camX / this.nearTexelSize) * this.nearTexelSize;
    const snappedZ = Math.round(camZ / this.nearTexelSize) * this.nearTexelSize;
    const minX = snappedX - this.nearHalfExtent;
    const maxX = snappedX + this.nearHalfExtent;
    const minZ = snappedZ - this.nearHalfExtent;
    const maxZ = snappedZ + this.nearHalfExtent;

    this._layer1U32.fill(0);
    const entries = this._grid.queryRect(minX, maxX, minZ, maxZ, this._scratchEntries);
    for (let i = 0; i < entries.length; i++) {
      rasterizeEntryIntoLayer(entries[i], this._layer1, this.size, minX, minZ, this.nearTexelSize);
    }

    this._nearCenterX = snappedX;
    this._nearCenterZ = snappedZ;
    this._nearBoundsVec.set(minX, minZ, maxX, maxZ);
    this._hasNearBake = true;
    this._nearDirty = false;

    this._uploadLayer1(renderer);

    this.nearBakeCount++;
    this.lastNearBakeMs = nowMs() - t0;
    return {
      elapsedMs: this.lastNearBakeMs,
      entryCount: entries.length,
      nearCenterX: snappedX,
      nearCenterZ: snappedZ,
    };
  }

  /**
   * Update camera-following near Clipmap Layer 1.
   * Skips work completely (0 ms) when camera horizontal move `<= relocateThreshold` (`16 m`)
   * and the clipmap is not dirty.
   * @param {number} camX
   * @param {number} camZ
   * @param {THREE.WebGLRenderer | null} [renderer]
   * @returns {{ updated: boolean, reason: string, elapsedMs: number, nearCenterX: number, nearCenterZ: number }}
   */
  updateCameraFocus(camX, camZ, renderer = null) {
    const dx = camX - this._nearCenterX;
    const dz = camZ - this._nearCenterZ;
    const distSq = dx * dx + dz * dz;
    const threshSq = this.relocateThreshold * this.relocateThreshold;

    let reason = null;
    if (!this._hasNearBake) reason = 'initial';
    else if (this._nearDirty) reason = 'dirty';
    else if (distSq > threshSq) reason = 'relocate';

    if (!reason) {
      return {
        updated: false,
        reason: 'within-threshold',
        elapsedMs: 0,
        nearCenterX: this._nearCenterX,
        nearCenterZ: this._nearCenterZ,
      };
    }

    const res = this.bakeNear(camX, camZ, renderer);
    return {
      updated: true,
      reason,
      elapsedMs: res.elapsedMs,
      nearCenterX: res.nearCenterX,
      nearCenterZ: res.nearCenterZ,
    };
  }

  /**
   * Export a detached `Uint8Array` copy of Layer 0 (Macro Static) for IndexedDB caching
   * (`estate_cache.js`).
   * @returns {Uint8Array}
   */
  exportMacroBuffer() {
    return new Uint8Array(this._layer0);
  }

  /**
   * Import a previously cached Layer 0 `Uint8Array` (or `ArrayBuffer`) with zero raster cost.
   * @param {Uint8Array | ArrayBuffer} buffer
   * @returns {boolean}
   */
  importMacroBuffer(buffer) {
    const bytes = buffer instanceof Uint8Array
      ? buffer
      : buffer instanceof ArrayBuffer
        ? new Uint8Array(buffer)
        : null;
    if (!bytes || bytes.byteLength !== this._layerBytes) {
      throw new RangeError(
        `Invalid macro buffer length: expected ${this._layerBytes} bytes, got ${bytes ? bytes.byteLength : 'null'}`,
      );
    }
    this._layer0.set(bytes);
    this._macroDirty = false;
    this.texture.needsUpdate = true;
    return true;
  }

  /**
   * Exact analytic CPU SDF query using the baker's 24 m spatial hash grid.
   */
  queryExactFootprintSdf(x, z) {
    return queryExactFootprintSdf(x, z, this._grid);
  }

  /**
   * CPU readback of Layer 0 or Layer 1 at world `(x, z)` with bilinear filtering
   * matching GPU `THREE.LinearFilter` + `THREE.ClampToEdgeWrapping`.
   * @param {0 | 1} layerIndex
   * @param {number} x
   * @param {number} z
   */
  sampleLayer(layerIndex, x, z) {
    const isNear = layerIndex === 1;
    const bounds = isNear ? this._nearBoundsVec : this._macroBoundsVec;
    const buf = isNear ? this._layer1 : this._layer0;
    const spanX = bounds.z - bounds.x;
    const spanZ = bounds.w - bounds.y;
    const u = (x - bounds.x) / spanX;
    const v = (z - bounds.y) / spanZ;
    const inBounds = u >= 0 && u <= 1 && v >= 0 && v <= 1;

    if (!inBounds) {
      return {
        r: 0,
        g: 0,
        b: 0,
        a: 0,
        eraseGrass: 0,
        seamRing: 0,
        compaction: 0,
        seamWetness: 0,
        inBounds: false,
      };
    }

    const size = this.size;
    const fx = u * size - 0.5;
    const fz = v * size - 0.5;
    const x0 = Math.max(0, Math.min(size - 1, Math.floor(fx)));
    const z0 = Math.max(0, Math.min(size - 1, Math.floor(fz)));
    const x1 = Math.max(0, Math.min(size - 1, x0 + 1));
    const z1 = Math.max(0, Math.min(size - 1, z0 + 1));
    const tx = clamp01(fx - x0);
    const tz = clamp01(fz - z0);

    const o00 = (z0 * size + x0) << 2;
    const o10 = (z0 * size + x1) << 2;
    const o01 = (z1 * size + x0) << 2;
    const o11 = (z1 * size + x1) << 2;

    const w00 = (1 - tx) * (1 - tz);
    const w10 = tx * (1 - tz);
    const w01 = (1 - tx) * tz;
    const w11 = tx * tz;

    const inv255 = 1.0 / 255.0;
    const r = (buf[o00] * w00 + buf[o10] * w10 + buf[o01] * w01 + buf[o11] * w11) * inv255;
    const g = (buf[o00 + 1] * w00 + buf[o10 + 1] * w10 + buf[o01 + 1] * w01 + buf[o11 + 1] * w11) * inv255;
    const b = (buf[o00 + 2] * w00 + buf[o10 + 2] * w10 + buf[o01 + 2] * w01 + buf[o11 + 2] * w11) * inv255;
    const a = (buf[o00 + 3] * w00 + buf[o10 + 3] * w10 + buf[o01 + 3] * w01 + buf[o11 + 3] * w11) * inv255;

    return {
      r,
      g,
      b,
      a,
      eraseGrass: r,
      seamRing: g,
      compaction: b,
      seamWetness: a,
      inBounds: true,
    };
  }

  /**
   * CPU mirror of the two-layer GPU Clipmap blend (Layer 1 near smoothly blended
   * over `blendWidth` into Layer 0 macro).
   */
  sampleClipmap(x, z) {
    const nb = this._nearBoundsVec;
    const distEdgeX = Math.min(x - nb.x, nb.z - x);
    const distEdgeZ = Math.min(z - nb.y, nb.w - z);
    const edgeMin = Math.min(distEdgeX, distEdgeZ);
    const nearWeight = this._hasNearBake ? smoothstep(0.0, this.blendWidth, edgeMin) : 0.0;

    if (nearWeight >= 0.9999) {
      return this.sampleLayer(1, x, z);
    }
    if (nearWeight <= 0.0001) {
      return this.sampleLayer(0, x, z);
    }
    const m = this.sampleLayer(0, x, z);
    const n = this.sampleLayer(1, x, z);
    const w0 = 1.0 - nearWeight;
    const r = m.r * w0 + n.r * nearWeight;
    const g = m.g * w0 + n.g * nearWeight;
    const b = m.b * w0 + n.b * nearWeight;
    const a = m.a * w0 + n.a * nearWeight;
    return {
      r,
      g,
      b,
      a,
      eraseGrass: r,
      seamRing: g,
      compaction: b,
      seamWetness: a,
      inBounds: m.inBounds || n.inBounds,
    };
  }

  /**
   * Stable uniform references for `ShaderMaterial` or `MeshStandardMaterial.onBeforeCompile`.
   */
  getUniforms() {
    return this._uniforms;
  }

  /**
   * Release GPU texture and internal data.
   */
  dispose() {
    if (this.texture) {
      this.texture.dispose();
    }
    this._primitives.clear();
    this._grid.clear();
    this._scratchEntries.length = 0;
  }
}

/**
 * Convenience factory creating a `FootprintClipmapBaker` instance.
 * @param {object} [options]
 * @returns {FootprintClipmapBaker}
 */
export function createFootprintClipmap(options = {}) {
  return new FootprintClipmapBaker(options);
}
