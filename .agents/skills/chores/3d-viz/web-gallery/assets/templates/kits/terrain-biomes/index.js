/**
 * @viz3d/kit-terrain-biomes — Shared 2.5D HD Manifold Terrain, Desert & Biome Rendering Kit
 *
 * Public entrypoint uniting:
 * - Singleton 1024px WebGL2 DataArrayTexture PBR pool (`texture_pool.js`) with 15 s VRAM auto-dispose
 * - GLSL 300 es Slope-Adaptive + Distance-LOD Triplanar, Height-Blend, Dry-Powder Sand Matte,
 *   and dual-shell materials (`glsl_chunks.js`)
 * - Two-layer 1024x1024x2 Macro + 160 m Near Footprint Clipmap & CPU analytic SDF (`footprint_clipmap.js`)
 * - Differential-geometry niche scoring & Bridson Poisson-Disk scatter engine (`biome_scatter.js`)
 *
 * Architectural boundary: strictly 2.5D manifold / heightfield biomes (zero 3D volumetric code).
 */

export {
  DEFAULT_HD_RESOLUTION,
  DEFAULT_DISPOSE_DELAY_MS,
  DEFAULT_REGISTRY_URL,
  DEFAULT_TERRAIN_HD_BASE_URL,
  TERRAIN_HD_LAYERS,
  TERRAIN_HD_LAYER_MAP,
  TerrainHdTexturePool,
  getTerrainHdTexturePool,
  acquireTerrainHdTextures,
  releaseTerrainHdTextures,
  acquireTerrainHdTextureArrays,
  releaseTerrainHdTextureArrays,
  loadTerrainHdTextureArrays,
} from './texture_pool.js';

export {
  TERRAIN_DIAGNOSTIC_MODES,
  TERRAIN_HD_GLSL_HELPERS,
  TERRAIN_SAND_MATTE_GLSL,
  TERRAIN_BIOMES_GLSL_CHUNKS,
  createFallbackFootprintArrayTexture,
  enhanceStandardTerrainMaterial,
  createStratifiedTerrainShaderMaterial,
  createManifoldLabMaterial,
} from './glsl_chunks.js';

export {
  DEFAULT_CLIPMAP_CONFIG,
  PRIMITIVE_DEFAULTS,
  FootprintClipmapBaker,
  queryExactFootprintSdf,
  createFootprintClipmap,
} from './footprint_clipmap.js';

export {
  createMulberry32,
  DEFAULT_SPECIES_PROFILES,
  BiomeScatterEngine,
  computeNicheScore,
  generatePoissonBlueNoise,
  applyScatterToInstancedMesh,
} from './biome_scatter.js';
