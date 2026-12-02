/**
 * @module @viz3d/kit-terrain-biomes/biome_scatter
 * Differential-Geometry Ecological Niche & Blue-Noise Poisson-Disk Scatter Engine.
 *
 * Key guarantees:
 * 1. 100% deterministic reproducible Mulberry32 PRNG + Bridson Poisson-Disk
 *    blue-noise sampling (`generatePoissonBlueNoise`).
 * 2. Differential-geometry ecological niche scoring (`computeNicheScore`) driven
 *    by manifold invariants `(slopeDeg, curvature, flow, dSoil, height)` across
 *    all 6 core biome species (broadleaf trees, coastal shrubs, wild grass,
 *    wildflowers, granite boulders, layered cliff rocks).
 * 3. Zero-leak vegetation culling: `BiomeScatterEngine.scatter(...)` strictly
 *    evaluates analytic CPU SDF via `footprintBaker.queryExactFootprintSdf(x, z)`
 *    and rejects 100% of vegetation where `sdf <= r_clear` (`clearMargin <= 0`),
 *    while elevating shrub & grass clustering probability along rock outer seam
 *    rings (`seamWeight > 0`).
 * 4. Compact `Float32Array` column-major `Matrix4` + TRS outputs for zero-copy
 *    `THREE.InstancedMesh` batching with slope-normal alignment & jitter.
 */
import { queryExactFootprintSdf } from './footprint_clipmap.js';

const TWO_PI = Math.PI * 2.0;
const RAD2DEG = 180.0 / Math.PI;

/**
 * Hash arbitrary numeric or string seed into a 32-bit unsigned integer.
 * @param {number | string} seed
 * @returns {number}
 */
function normalizeSeed(seed) {
  if (typeof seed === 'number' && Number.isFinite(seed)) {
    return (seed >>> 0) || 0x9e3779b9;
  }
  const str = String(seed ?? 'biome_scatter_default');
  let h = 2166136261 >>> 0;
  for (let i = 0; i < str.length; i++) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 16777619) >>> 0;
  }
  return h || 0x9e3779b9;
}

/**
 * Deterministic Mulberry32 PRNG returning floats in `[0, 1)`.
 * @param {number | string} [seed=1337]
 * @returns {() => number}
 */
export function createMulberry32(seed = 1337) {
  let state = normalizeSeed(seed);
  return function next() {
    state = (state + 0x6d2b79f5) | 0;
    let t = Math.imul(state ^ (state >>> 15), 1 | state);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function clamp01(v) {
  return v <= 0 ? 0 : v >= 1 ? 1 : v;
}

function smoothstep(edge0, edge1, x) {
  const span = edge1 - edge0;
  if (span <= 1e-9) return x >= edge1 ? 1.0 : 0.0;
  const t = clamp01((x - edge0) / span);
  return t * t * (3.0 - 2.0 * t);
}

/**
 * Smooth trapezoidal band response in `[0, 1]`: ramps up `[lo0..lo1]`, plateaus `[lo1..hi0]`,
 * ramps down `[hi0..hi1]`.
 */
function bandResponse(x, lo0, lo1, hi0, hi1) {
  const up = lo1 > lo0 ? smoothstep(lo0, lo1, x) : (x >= lo1 ? 1.0 : 0.0);
  const down = hi1 > hi0 ? 1.0 - smoothstep(hi0, hi1, x) : (x <= hi0 ? 1.0 : 0.0);
  return up * down;
}

/**
 * Gaussian preference response in `[0, 1]`.
 */
function gaussResponse(x, mean, sigma) {
  const d = (x - mean) / Math.max(1e-5, sigma);
  return Math.exp(-0.5 * d * d);
}

/**
 * Canonical ecological niche profiles for the 6 HD biome species.
 */
export const DEFAULT_SPECIES_PROFILES = Object.freeze({
  broadleaf_tree: Object.freeze({
    canonical: 'broadleaf_tree',
    isVegetation: true,
    slopeBand: [-1, 0, 22, 36],
    soilRange: [0.35, 0.70, 50, 100],
    curvMean: -0.04,
    curvSigma: 0.28,
    flowBand: [0.05, 0.22, 0.85, 1.05],
    heightBand: [0.5, 2.5, 210, 290],
    defaultSeamBoost: 0.0,
    defaultAlignToNormal: 0.14,
    defaultScaleRange: [0.82, 1.32],
    defaultSinkOffset: -0.12,
  }),
  coastal_shrub: Object.freeze({
    canonical: 'coastal_shrub',
    isVegetation: true,
    slopeBand: [-1, 0, 32, 46],
    soilRange: [0.12, 0.35, 50, 100],
    curvMean: 0.0,
    curvSigma: 0.35,
    flowBand: [0.0, 0.15, 0.90, 1.10],
    heightBand: [0.3, 1.5, 175, 250],
    defaultSeamBoost: 0.55,
    defaultAlignToNormal: 0.35,
    defaultScaleRange: [0.75, 1.35],
    defaultSinkOffset: -0.06,
  }),
  wild_grass: Object.freeze({
    canonical: 'wild_grass',
    isVegetation: true,
    slopeBand: [-1, 0, 28, 42],
    soilRange: [0.10, 0.28, 50, 100],
    curvMean: -0.02,
    curvSigma: 0.36,
    flowBand: [0.02, 0.14, 0.92, 1.12],
    heightBand: [0.2, 1.0, 200, 280],
    defaultSeamBoost: 0.60,
    defaultAlignToNormal: 0.55,
    defaultScaleRange: [0.72, 1.40],
    defaultSinkOffset: -0.03,
  }),
  wildflower: Object.freeze({
    canonical: 'wildflower',
    isVegetation: true,
    slopeBand: [-1, 0, 18, 30],
    soilRange: [0.20, 0.45, 50, 100],
    curvMean: -0.03,
    curvSigma: 0.24,
    flowBand: [0.12, 0.28, 0.72, 0.92],
    heightBand: [0.5, 2.0, 150, 220],
    defaultSeamBoost: 0.35,
    defaultAlignToNormal: 0.50,
    defaultScaleRange: [0.78, 1.30],
    defaultSinkOffset: -0.02,
  }),
  granite_boulder: Object.freeze({
    canonical: 'granite_boulder',
    isVegetation: false,
    slopeBand: [10, 20, 48, 64],
    soilRange: [-1, 0.0, 0.42, 0.85],
    curvMean: 0.14,
    curvSigma: 0.32,
    flowBand: [-0.2, 0.0, 0.65, 0.95],
    heightBand: [0.0, 1.5, 320, 460],
    defaultSeamBoost: 0.0,
    defaultAlignToNormal: 0.65,
    defaultScaleRange: [0.70, 1.45],
    defaultSinkOffset: -0.22,
  }),
  cliff_rock: Object.freeze({
    canonical: 'cliff_rock',
    isVegetation: false,
    slopeBand: [24, 34, 68, 86],
    soilRange: [-1, 0.0, 0.22, 0.50],
    curvMean: 0.20,
    curvSigma: 0.36,
    flowBand: [-0.2, 0.0, 0.50, 0.85],
    heightBand: [1.0, 4.0, 360, 520],
    defaultSeamBoost: 0.0,
    defaultAlignToNormal: 0.80,
    defaultScaleRange: [0.80, 1.55],
    defaultSinkOffset: -0.35,
  }),
});

const SPECIES_ALIASES = Object.freeze({
  broadleaf_tree: 'broadleaf_tree',
  lingnan_broadleaf_tree: 'broadleaf_tree',
  tree: 'broadleaf_tree',
  'mountain.forest.lingnan_broadleaf_tree': 'broadleaf_tree',

  coastal_shrub: 'coastal_shrub',
  coastal_shrub_cluster: 'coastal_shrub',
  shrub: 'coastal_shrub',
  'mountain.forest.coastal_shrub_cluster': 'coastal_shrub',

  wild_grass: 'wild_grass',
  wild_grass_tussock: 'wild_grass',
  grass: 'wild_grass',
  'mountain.forest.wild_grass_tussock': 'wild_grass',

  wildflower: 'wildflower',
  wildflower_patch: 'wildflower',
  flower: 'wildflower',
  'mountain.forest.wildflower_patch': 'wildflower',

  granite_boulder: 'granite_boulder',
  granite_boulder_hd: 'granite_boulder',
  boulder: 'granite_boulder',
  'mountain.forest.granite_boulder_hd': 'granite_boulder',

  cliff_rock: 'cliff_rock',
  layered_cliff_rock: 'cliff_rock',
  cliff: 'cliff_rock',
  'mountain.forest.layered_cliff_rock': 'cliff_rock',
});

function resolveSpeciesProfile(species) {
  if (species && typeof species === 'object') {
    return species;
  }
  const key = SPECIES_ALIASES[String(species || '').trim()];
  if (key && DEFAULT_SPECIES_PROFILES[key]) {
    return DEFAULT_SPECIES_PROFILES[key];
  }
  return DEFAULT_SPECIES_PROFILES.wild_grass;
}

/**
 * Compute ecological niche suitability score in `[0, 1]` from manifold
 * differential-geometry invariants.
 *
 * @param {object} params
 * @param {number} [params.slopeDeg=0]   Local surface slope in degrees `[0..90]`
 * @param {number} [params.curvature=0]  Mean curvature (`<0` concave valley, `>0` convex ridge)
 * @param {number} [params.flow=0.4]     Normalized catchment/wetness index `[0..1]`
 * @param {number} [params.dSoil=0.6]    Soil stratum thickness (meters)
 * @param {number} [params.height=20]    Elevation above datum (meters)
 * @param {string | object} [params.species='wild_grass'] Species key or custom profile
 * @returns {number} Suitability score in `[0, 1]`
 */
export function computeNicheScore({
  slopeDeg = 0,
  curvature = 0,
  flow = 0.4,
  dSoil = 0.6,
  height = 20,
  species = 'wild_grass',
} = {}) {
  const p = resolveSpeciesProfile(species);

  const sBand = p.slopeBand || [-1, 0, 28, 42];
  const slopeScore = bandResponse(slopeDeg, sBand[0], sBand[1], sBand[2], sBand[3]);
  if (slopeScore <= 1e-5) return 0.0;

  const soilBand = p.soilRange || [0.1, 0.3, 50, 100];
  const soilScore = bandResponse(dSoil, soilBand[0], soilBand[1], soilBand[2], soilBand[3]);
  if (soilScore <= 1e-5) return 0.0;

  const hBand = p.heightBand || [0.2, 1.0, 220, 300];
  const heightScore = bandResponse(height, hBand[0], hBand[1], hBand[2], hBand[3]);
  if (heightScore <= 1e-5) return 0.0;

  const fBand = p.flowBand || [0.0, 0.15, 0.9, 1.1];
  const flowScore = bandResponse(flow, fBand[0], fBand[1], fBand[2], fBand[3]);

  const curvScore = 0.35 + 0.65 * gaussResponse(curvature, p.curvMean ?? 0.0, p.curvSigma ?? 0.32);

  // Geometric mean blend so strong mismatch in any primary factor cleanly suppresses score
  const primary = slopeScore * soilScore * heightScore;
  const secondary = 0.25 + 0.75 * flowScore;
  return clamp01(primary * secondary * curvScore);
}

function normalizeBounds(bounds) {
  if (Array.isArray(bounds) && bounds.length >= 4) {
    return {
      minX: Math.min(bounds[0], bounds[2]),
      minZ: Math.min(bounds[1], bounds[3]),
      maxX: Math.max(bounds[0], bounds[2]),
      maxZ: Math.max(bounds[1], bounds[3]),
    };
  }
  const minX = Number.isFinite(bounds?.minX) ? bounds.minX : -50;
  const maxX = Number.isFinite(bounds?.maxX) ? bounds.maxX : 50;
  const minZ = Number.isFinite(bounds?.minZ) ? bounds.minZ : -50;
  const maxZ = Number.isFinite(bounds?.maxZ) ? bounds.maxZ : 50;
  return {
    minX: Math.min(minX, maxX),
    maxX: Math.max(minX, maxX),
    minZ: Math.min(minZ, maxZ),
    maxZ: Math.max(minZ, maxZ),
  };
}

/**
 * Deterministic Bridson 2D Poisson-Disk blue-noise sampler.
 * Every pair of returned points strictly satisfies `hypot(dx, dz) >= minDist`.
 *
 * @param {object} options
 * @param {{ minX: number, maxX: number, minZ: number, maxZ: number } | number[]} options.bounds
 * @param {number} options.minDist
 * @param {number | string} [options.seed=1337]
 * @param {number} [options.maxSamples=Infinity]
 * @param {number} [options.k=24]
 * @returns {Array<{ x: number, z: number }>}
 */
export function generatePoissonBlueNoise({
  bounds,
  minDist,
  seed = 1337,
  maxSamples = Infinity,
  k = 24,
} = {}) {
  const b = normalizeBounds(bounds);
  const width = b.maxX - b.minX;
  const depth = b.maxZ - b.minZ;
  if (width <= 0 || depth <= 0 || !Number.isFinite(minDist) || minDist <= 0 || maxSamples <= 0) {
    return [];
  }

  const rng = createMulberry32(seed);
  const cellSize = minDist / Math.SQRT2;
  const invCell = 1.0 / cellSize;
  const cols = Math.max(1, Math.ceil(width * invCell));
  const rows = Math.max(1, Math.ceil(depth * invCell));
  const minDistSq = minDist * minDist;

  // Guard pathological memory usage if caller passes tiny minDist on huge bounds
  const totalCells = cols * rows;
  const useDenseGrid = totalCells <= 4_000_000;
  const denseGrid = useDenseGrid ? new Int32Array(totalCells).fill(-1) : null;
  const sparseGrid = useDenseGrid ? null : new Map();

  const xs = [];
  const zs = [];
  const active = [];

  const getCell = (gx, gz) => {
    const idx = gz * cols + gx;
    return useDenseGrid ? denseGrid[idx] : (sparseGrid.get(idx) ?? -1);
  };
  const setCell = (gx, gz, val) => {
    const idx = gz * cols + gx;
    if (useDenseGrid) denseGrid[idx] = val;
    else sparseGrid.set(idx, val);
  };

  const addPoint = (x, z) => {
    const id = xs.length;
    xs.push(x);
    zs.push(z);
    active.push(id);
    const gx = Math.min(cols - 1, Math.max(0, Math.floor((x - b.minX) * invCell)));
    const gz = Math.min(rows - 1, Math.max(0, Math.floor((z - b.minZ) * invCell)));
    setCell(gx, gz, id);
  };

  // Seed initial sample
  addPoint(b.minX + rng() * width, b.minZ + rng() * depth);

  const cap = Number.isFinite(maxSamples) ? Math.floor(maxSamples) : Infinity;

  while (active.length > 0 && xs.length < cap) {
    const activeSlot = Math.floor(rng() * active.length);
    const baseIdx = active[activeSlot];
    const bx = xs[baseIdx];
    const bz = zs[baseIdx];

    let placed = false;
    for (let attempt = 0; attempt < k; attempt++) {
      const angle = rng() * TWO_PI;
      // Uniform-area annulus in [minDist, 2 * minDist]
      const radius = minDist * Math.sqrt(1.0 + 3.0 * rng());
      const cx = bx + Math.cos(angle) * radius;
      const cz = bz + Math.sin(angle) * radius;

      if (cx < b.minX || cx > b.maxX || cz < b.minZ || cz > b.maxZ) {
        continue;
      }

      const gx = Math.min(cols - 1, Math.max(0, Math.floor((cx - b.minX) * invCell)));
      const gz = Math.min(rows - 1, Math.max(0, Math.floor((cz - b.minZ) * invCell)));

      let ok = true;
      const gx0 = Math.max(0, gx - 2);
      const gx1 = Math.min(cols - 1, gx + 2);
      const gz0 = Math.max(0, gz - 2);
      const gz1 = Math.min(rows - 1, gz + 2);

      for (let nz = gz0; nz <= gz1 && ok; nz++) {
        for (let nx = gx0; nx <= gx1; nx++) {
          const neighborIdx = getCell(nx, nz);
          if (neighborIdx === -1) continue;
          const dx = cx - xs[neighborIdx];
          const dz = cz - zs[neighborIdx];
          if (dx * dx + dz * dz < minDistSq) {
            ok = false;
            break;
          }
        }
      }

      if (ok) {
        addPoint(cx, cz);
        placed = true;
        break;
      }
    }

    if (!placed) {
      const last = active.length - 1;
      if (activeSlot !== last) active[activeSlot] = active[last];
      active.pop();
    }
  }

  const out = new Array(xs.length);
  for (let i = 0; i < xs.length; i++) {
    out[i] = { x: xs[i], z: zs[i] };
  }
  return out;
}

/**
 * Extract normalized surface properties from `querySurface(x, z)` return value.
 */
function parseSurfaceSample(raw) {
  if (!raw || typeof raw !== 'object') {
    return null;
  }
  if (raw.water === true || raw.blocked === true || raw.valid === false) {
    return null;
  }
  const y = Number.isFinite(raw.y) ? raw.y : (Number.isFinite(raw.height) ? raw.height : 0);
  if (!Number.isFinite(y)) return null;

  let nx = 0;
  let ny = 1;
  let nz = 0;
  if (Array.isArray(raw.normal) && raw.normal.length >= 3) {
    nx = raw.normal[0];
    ny = raw.normal[1];
    nz = raw.normal[2];
  } else if (raw.normal && typeof raw.normal === 'object') {
    nx = raw.normal.x ?? 0;
    ny = raw.normal.y ?? 1;
    nz = raw.normal.z ?? 0;
  }
  const nLen = Math.sqrt(nx * nx + ny * ny + nz * nz);
  if (nLen > 1e-6) {
    nx /= nLen;
    ny /= nLen;
    nz /= nLen;
  } else {
    nx = 0;
    ny = 1;
    nz = 0;
  }

  const slopeDeg = Number.isFinite(raw.slopeDeg)
    ? raw.slopeDeg
    : Math.acos(clamp01(ny)) * RAD2DEG;
  const curvature = Number.isFinite(raw.curvature) ? raw.curvature : 0.0;
  const flow = Number.isFinite(raw.flow) ? raw.flow : 0.4;
  const dSoil = Number.isFinite(raw.dSoil) ? raw.dSoil : 0.6;
  const height = Number.isFinite(raw.height) ? raw.height : y;

  return { y, height, nx, ny, nz, slopeDeg, curvature, flow, dSoil };
}

/**
 * Write column-major 4×4 matrix & unit quaternion for an instance aligned to
 * `lerp(+Y, normal, alignToNormal)` with yaw rotation and non-uniform scale.
 * Zero object allocation!
 */
function writeInstanceTransform(
  index,
  x,
  y,
  z,
  nx,
  ny,
  nz,
  alignToNormal,
  yaw,
  sx,
  sy,
  sz,
  matrices,
  positions,
  quaternions,
  scales,
) {
  // Blended up vector
  let ux = nx * alignToNormal;
  let uy = 1.0 - alignToNormal + ny * alignToNormal;
  let uz = nz * alignToNormal;
  const uLen = Math.sqrt(ux * ux + uy * uy + uz * uz) || 1.0;
  ux /= uLen;
  uy /= uLen;
  uz /= uLen;

  // Yaw reference forward
  const f0x = Math.sin(yaw);
  const f0z = Math.cos(yaw);

  // right = normalize(cross(up, f0))
  let rx = uy * f0z;
  let ry = uz * f0x - ux * f0z;
  let rz = -uy * f0x;
  let rLen = Math.sqrt(rx * rx + ry * ry + rz * rz);
  if (rLen < 1e-6) {
    // Fallback if up is collinear with f0
    rx = 1;
    ry = 0;
    rz = 0;
  } else {
    rx /= rLen;
    ry /= rLen;
    rz /= rLen;
  }

  // forward = cross(right, up) -> right-handed basis (det([right, up, fwd]) = +1)
  const fx = ry * uz - rz * uy;
  const fy = rz * ux - rx * uz;
  const fz = rx * uy - ry * ux;

  // Column-major 4x4 matrix (Three.js Matrix4.elements layout)
  const m = index * 16;
  matrices[m] = rx * sx;
  matrices[m + 1] = ry * sx;
  matrices[m + 2] = rz * sx;
  matrices[m + 3] = 0;

  matrices[m + 4] = ux * sy;
  matrices[m + 5] = uy * sy;
  matrices[m + 6] = uz * sy;
  matrices[m + 7] = 0;

  matrices[m + 8] = fx * sz;
  matrices[m + 9] = fy * sz;
  matrices[m + 10] = fz * sz;
  matrices[m + 11] = 0;

  matrices[m + 12] = x;
  matrices[m + 13] = y;
  matrices[m + 14] = z;
  matrices[m + 15] = 1;

  // Position & Scale
  const p = index * 3;
  positions[p] = x;
  positions[p + 1] = y;
  positions[p + 2] = z;

  scales[p] = sx;
  scales[p + 1] = sy;
  scales[p + 2] = sz;

  // Rotation matrix [r, u, f] (columns) -> Quaternion (Shepperd's method)
  // m00=rx, m01=ux, m02=fx
  // m10=ry, m11=uy, m12=fy
  // m20=rz, m21=uz, m22=fz
  const trace = rx + uy + fz;
  let qx;
  let qy;
  let qz;
  let qw;
  if (trace > 0) {
    const s = 0.5 / Math.sqrt(trace + 1.0);
    qw = 0.25 / s;
    qx = (uz - fy) * s;
    qy = (fx - rz) * s;
    qz = (ry - ux) * s;
  } else if (rx > uy && rx > fz) {
    const s = 2.0 * Math.sqrt(1.0 + rx - uy - fz);
    qw = (uz - fy) / s;
    qx = 0.25 * s;
    qy = (ux + ry) / s;
    qz = (fx + rz) / s;
  } else if (uy > fz) {
    const s = 2.0 * Math.sqrt(1.0 + uy - rx - fz);
    qw = (fx - rz) / s;
    qx = (ux + ry) / s;
    qy = 0.25 * s;
    qz = (fy + uz) / s;
  } else {
    const s = 2.0 * Math.sqrt(1.0 + fz - rx - uy);
    qw = (ry - ux) / s;
    qx = (fx + rz) / s;
    qy = (fy + uz) / s;
    qz = 0.25 * s;
  }

  const q = index * 4;
  quaternions[q] = qx;
  quaternions[q + 1] = qy;
  quaternions[q + 2] = qz;
  quaternions[q + 3] = qw;
}

function nowMs() {
  return typeof performance !== 'undefined' && typeof performance.now === 'function'
    ? performance.now()
    : Date.now();
}

function normalizeSpeciesList(speciesConfig) {
  if (!speciesConfig) {
    return [{ species: 'wild_grass', minDist: 2.0 }];
  }
  if (Array.isArray(speciesConfig)) {
    return speciesConfig;
  }
  if (typeof speciesConfig === 'object') {
    if (speciesConfig.species || speciesConfig.minDist) {
      return [speciesConfig];
    }
    return Object.entries(speciesConfig).map(([key, cfg]) => ({
      id: key,
      species: cfg.species ?? key,
      ...cfg,
    }));
  }
  return [{ species: String(speciesConfig), minDist: 2.0 }];
}

/**
 * Copy a single-species scatter result directly into a `THREE.InstancedMesh`.
 * @param {object} instancedMesh THREE.InstancedMesh (or compatible duck-typed object)
 * @param {object} speciesResult Result entry from `BiomeScatterEngine.scatter`
 * @returns {number} Applied instance count
 */
export function applyScatterToInstancedMesh(instancedMesh, speciesResult) {
  if (!instancedMesh || !speciesResult) return 0;
  const maxCapacity = Math.floor((instancedMesh.instanceMatrix?.array?.length ?? 0) / 16);
  const count = Math.min(speciesResult.count, maxCapacity);
  if (count > 0) {
    instancedMesh.instanceMatrix.array.set(
      speciesResult.matrices.subarray(0, count * 16),
      0,
    );
  }
  instancedMesh.count = count;
  if (instancedMesh.instanceMatrix) {
    instancedMesh.instanceMatrix.needsUpdate = true;
  }
  return count;
}

/**
 * Differential-Geometry Ecological Scatter Engine.
 * Supports both static `BiomeScatterEngine.scatter(...)` and instance usage.
 */
export class BiomeScatterEngine {
  /**
   * @param {object} [options]
   * @param {number | string} [options.defaultSeed=1337]
   */
  constructor(options = {}) {
    this.defaultSeed = options.defaultSeed ?? 1337;
  }

  /**
   * Run deterministic multi-species ecological scatter over `bounds`.
   *
   * @param {object} params
   * @param {{ minX: number, maxX: number, minZ: number, maxZ: number } | number[]} params.bounds
   * @param {(x: number, z: number) => object} params.querySurface
   * @param {object | Array<object> | null} [params.footprintBaker]
   * @param {Array<object> | object} params.speciesConfig
   * @param {number | string} [params.seed=1337]
   * @returns {{
   *   species: Record<string, object>,
   *   list: Array<object>,
   *   totalCount: number,
   *   totalRejectedByFootprint: number,
   *   elapsedMs: number
   * }}
   */
  static scatter({
    bounds,
    querySurface,
    footprintBaker = null,
    speciesConfig,
    seed = 1337,
  } = {}) {
    const tTotal = nowMs();
    const normBounds = normalizeBounds(bounds);
    const configs = normalizeSpeciesList(speciesConfig);
    const hasFootprint = Boolean(footprintBaker);
    const queryFp = hasFootprint
      ? (typeof footprintBaker.queryExactFootprintSdf === 'function'
          ? (x, z) => footprintBaker.queryExactFootprintSdf(x, z)
          : (x, z) => queryExactFootprintSdf(x, z, footprintBaker))
      : null;

    const speciesMap = {};
    const resultList = [];
    let totalCount = 0;
    let totalRejectedByFootprint = 0;

    for (let cIdx = 0; cIdx < configs.length; cIdx++) {
      const cfg = configs[cIdx];
      const tSpec = nowMs();
      const profile = resolveSpeciesProfile(cfg.species ?? cfg.id);
      const id = String(cfg.id ?? cfg.species ?? profile.canonical ?? `species_${cIdx}`);
      const isVegetation = typeof cfg.isVegetation === 'boolean'
        ? cfg.isVegetation
        : (profile.isVegetation !== false);
      const minDist = Math.max(0.15, Number.isFinite(cfg.minDist) ? cfg.minDist : 2.0);
      const maxCount = Number.isFinite(cfg.maxCount) ? Math.max(0, Math.floor(cfg.maxCount)) : Infinity;
      const threshold = Number.isFinite(cfg.threshold) ? cfg.threshold : 0.16;
      const densityScale = Number.isFinite(cfg.densityScale) ? Math.max(0, cfg.densityScale) : 1.0;
      const scaleRange = Array.isArray(cfg.scaleRange) && cfg.scaleRange.length >= 2
        ? cfg.scaleRange
        : (profile.defaultScaleRange || [0.8, 1.3]);
      const yScaleJitter = Number.isFinite(cfg.yScaleJitter) ? cfg.yScaleJitter : 0.12;
      const sinkOffset = Number.isFinite(cfg.sinkOffset)
        ? cfg.sinkOffset
        : (profile.defaultSinkOffset ?? 0.0);
      const alignToNormal = Number.isFinite(cfg.alignToNormal)
        ? clamp01(cfg.alignToNormal)
        : (profile.defaultAlignToNormal ?? 0.35);
      const extraClearMargin = Number.isFinite(cfg.extraClearMargin) ? cfg.extraClearMargin : 0.0;
      const seamBoost = Number.isFinite(cfg.seamBoost)
        ? cfg.seamBoost
        : (profile.defaultSeamBoost ?? 0.0);
      const preferRockSeam = cfg.preferRockSeam !== false;

      const baseSeed = normalizeSeed(seed);
      const speciesSeed = (baseSeed ^ normalizeSeed(id) ^ Math.imul(cIdx + 1, 0x9e3779b1) ^ (cfg.seedOffset | 0)) >>> 0;
      const rng = createMulberry32(speciesSeed ^ 0x85ebca6b);

      const candidateCap = Number.isFinite(cfg.maxCandidates)
        ? cfg.maxCandidates
        : (Number.isFinite(maxCount) ? Math.max(maxCount * 4, 2000) : Infinity);

      const candidates = generatePoissonBlueNoise({
        bounds: normBounds,
        minDist,
        seed: speciesSeed,
        maxSamples: candidateCap,
      });

      const accepted = [];
      let rejectedByFootprint = 0;
      let rejectedByNiche = 0;
      let rejectedBySurface = 0;
      let seamBoostedCount = 0;

      for (let i = 0; i < candidates.length; i++) {
        if (accepted.length >= maxCount) break;
        const { x, z } = candidates[i];

        // 1. Strict Analytic Footprint SDF Culling (Zero-Leak Guarantee)
        let seamWeight = 0.0;
        let seamEligible = false;
        if (queryFp) {
          const fp = queryFp(x, z);
          if (isVegetation) {
            if (fp.clearMargin <= extraClearMargin || fp.eraseGrass >= 0.999) {
              rejectedByFootprint++;
              continue;
            }
          } else if (cfg.cullAgainstFootprints === true) {
            if (fp.clearMargin <= extraClearMargin) {
              rejectedByFootprint++;
              continue;
            }
          }
          if (fp.seamWeight > 0.05) {
            seamWeight = fp.seamWeight;
            seamEligible = !preferRockSeam || fp.nearestType === 'ellipse';
          }
        }

        // 2. Surface & Differential Geometry Query
        const surfRaw = typeof querySurface === 'function' ? querySurface(x, z) : { y: 0 };
        const surf = parseSurfaceSample(surfRaw);
        if (!surf) {
          rejectedBySurface++;
          continue;
        }

        // 3. Ecological Niche Score + Rock Seam Outer-Ring Boost
        const nicheScore = computeNicheScore({
          slopeDeg: surf.slopeDeg,
          curvature: surf.curvature,
          flow: surf.flow,
          dSoil: surf.dSoil,
          height: surf.height,
          species: cfg.species ?? profile,
        });

        let effectiveScore = nicheScore;
        const isSeamBoosted = seamBoost > 0 && seamEligible && seamWeight > 0.05;
        if (isSeamBoosted) {
          effectiveScore = clamp01(nicheScore + seamBoost * seamWeight);
        }

        if (effectiveScore < threshold) {
          rejectedByNiche++;
          continue;
        }

        const prob = clamp01(effectiveScore * densityScale);
        if (rng() > prob) {
          rejectedByNiche++;
          continue;
        }
        if (isSeamBoosted) {
          seamBoostedCount++;
        }

        // 4. Deterministic Yaw & Scale Jitter
        const yaw = rng() * TWO_PI;
        const baseScale = scaleRange[0] + rng() * (scaleRange[1] - scaleRange[0]);
        // Slightly lush near moist rock seams
        const seamScaleFactor = seamEligible ? 1.0 + 0.14 * seamWeight : 1.0;
        const sx = baseScale * seamScaleFactor;
        const sy = baseScale * seamScaleFactor * (1.0 + (rng() * 2.0 - 1.0) * yScaleJitter);
        const sz = baseScale * seamScaleFactor;

        accepted.push({
          x,
          y: surf.y + sinkOffset * sy,
          z,
          nx: surf.nx,
          ny: surf.ny,
          nz: surf.nz,
          yaw,
          sx,
          sy,
          sz,
          nicheScore: effectiveScore,
          seamWeight,
        });
      }

      // Pack into compact Float32Arrays for direct InstancedMesh batching
      const count = accepted.length;
      const matrices = new Float32Array(count * 16);
      const positions = new Float32Array(count * 3);
      const quaternions = new Float32Array(count * 4);
      const scales = new Float32Array(count * 3);
      const nicheScores = new Float32Array(count);
      const seamWeights = new Float32Array(count);

      for (let i = 0; i < count; i++) {
        const it = accepted[i];
        writeInstanceTransform(
          i,
          it.x,
          it.y,
          it.z,
          it.nx,
          it.ny,
          it.nz,
          alignToNormal,
          it.yaw,
          it.sx,
          it.sy,
          it.sz,
          matrices,
          positions,
          quaternions,
          scales,
        );
        nicheScores[i] = it.nicheScore;
        seamWeights[i] = it.seamWeight;
      }

      const entry = {
        id,
        species: profile.canonical || id,
        isVegetation,
        count,
        matrices,
        positions,
        quaternions,
        scales,
        nicheScores,
        seamWeights,
        stats: {
          candidates: candidates.length,
          accepted: count,
          rejectedByFootprint,
          rejectedByNiche,
          rejectedBySurface,
          seamBoostedCount,
          elapsedMs: nowMs() - tSpec,
        },
      };

      speciesMap[id] = entry;
      resultList.push(entry);
      totalCount += count;
      totalRejectedByFootprint += rejectedByFootprint;
    }

    return {
      species: speciesMap,
      list: resultList,
      totalCount,
      totalRejectedByFootprint,
      elapsedMs: nowMs() - tTotal,
    };
  }

  /**
   * Instance delegate forwarding to `BiomeScatterEngine.scatter`.
   */
  scatter(params = {}) {
    return BiomeScatterEngine.scatter({
      seed: this.defaultSeed,
      ...params,
    });
  }
}
