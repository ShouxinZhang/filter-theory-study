import assert from 'node:assert/strict';
import test from 'node:test';
import { register } from 'node:module';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const KIT_PATH = path.resolve(__dirname, '../assets/templates/kits/materials/index.js');

// Register an in-memory Node 22 ESM loader hook supplying a minimal zero-dependency 'three' mock
const THREE_MOCK_SOURCE = `
export const SRGBColorSpace = 'srgb';
export const NoColorSpace = '';
export const RepeatWrapping = 1000;
export const FrontSide = 0;
export const DoubleSide = 2;

export class Vector2 {
  constructor(x = 0, y = 0) { this.x = x; this.y = y; }
  set(x, y) { this.x = x; this.y = y; return this; }
}

export class Color {
  constructor(v = 0xffffff) {
    this._hex = typeof v === 'string'
      ? v.replace(/^#/, '').toLowerCase().padStart(6, '0')
      : Number(v || 0).toString(16).padStart(6, '0');
    const n = parseInt(this._hex, 16) || 0;
    this.r = ((n >> 16) & 255) / 255;
    this.g = ((n >> 8) & 255) / 255;
    this.b = (n & 255) / 255;
  }
  getHexString() { return this._hex; }
}

export class Texture {
  constructor() {
    this.colorSpace = NoColorSpace;
    this.wrapS = RepeatWrapping;
    this.wrapT = RepeatWrapping;
    this.repeat = new Vector2(1, 1);
    this.flipY = true;
    this.anisotropy = 1;
    this.userData = {};
    this.needsUpdate = false;
    this.disposed = false;
  }
  dispose() { this.disposed = true; }
}

export class TextureLoader {
  load() { return new Texture(); }
}

export class MeshStandardMaterial {
  constructor(params = {}) {
    Object.assign(this, params);
    this.userData = this.userData || {};
    this.disposed = false;
  }
  clone() {
    const copy = new MeshStandardMaterial({ ...this, userData: { ...this.userData } });
    return copy;
  }
  dispose() { this.disposed = true; }
}

export class MeshPhysicalMaterial extends MeshStandardMaterial {
  constructor(params = {}) {
    super(params);
    this.isMeshPhysicalMaterial = true;
  }
  clone() {
    const copy = new MeshPhysicalMaterial({ ...this, userData: { ...this.userData } });
    return copy;
  }
}
`;

const HOOK_SOURCE = `
const MOCK_URL = 'data:text/javascript;base64,' + Buffer.from(${JSON.stringify(THREE_MOCK_SOURCE)}).toString('base64');
export async function resolve(specifier, context, nextResolve) {
  if (specifier === 'three') {
    return { url: MOCK_URL, shortCircuit: true };
  }
  return nextResolve(specifier, context);
}
`;

register('data:text/javascript;base64,' + Buffer.from(HOOK_SOURCE).toString('base64'));

const kit = await import('../assets/templates/kits/materials/index.js');

const SAMPLE_REGISTRY = {
  version: 1,
  schema: 'viz3d.material-registry/1.0',
  revision: 'rev_test_001',
  textureResolution: 512,
  swatchResolution: 160,
  categories: [
    { id: 'facade', label: '建筑立面', order: 1 },
    { id: 'metal_tech', label: '现代金属', order: 2 },
    { id: 'glass', label: '玻璃幕墙', order: 3 },
    { id: 'emissive', label: '夜光照明', order: 4 },
  ],
  materials: {
    stone_travertine_white: {
      id: 'stone_travertine_white',
      label: '暖白石灰华洞石',
      category: 'facade',
      legacyNames: ['Mat_Travertine', 'Interior_WarmPlaster'],
      pbr: { color: '#ffffff', previewColor: '#b9b09f', roughness: 1.0, metalness: 1.0, normalScale: 0.95 },
      maps: {
        basecolor: 'textures/stone_travertine_white/basecolor.webp',
        normal: 'textures/stone_travertine_white/normal.webp',
        orm: 'textures/stone_travertine_white/orm.webp',
      },
      swatch: 'swatches/stone_travertine_white.webp',
      repeat: [1, 1],
      isGlass: false,
      isEmissive: false,
    },
    marble_obsidian_gold: {
      id: 'marble_obsidian_gold',
      label: '黑金大理石',
      category: 'facade',
      legacyNames: ['Mat_ObsidianMarble'],
      pbr: { color: '#ffffff', previewColor: '#22201d', roughness: 1.0, metalness: 1.0 },
      maps: {
        basecolor: 'textures/marble_obsidian_gold/basecolor.webp',
        normal: 'textures/marble_obsidian_gold/normal.webp',
        orm: 'textures/marble_obsidian_gold/orm.webp',
      },
      swatch: 'swatches/marble_obsidian_gold.webp',
      repeat: [1, 1],
      isGlass: false,
      isEmissive: false,
    },
    metal_champagne_gold: {
      id: 'metal_champagne_gold',
      label: '香槟金金属',
      category: 'metal_tech',
      legacyNames: ['Mat_ChampagneGold'],
      pbr: { color: '#ffffff', previewColor: '#c9a86a', roughness: 1.0, metalness: 1.0 },
      maps: {
        basecolor: 'textures/metal_champagne_gold/basecolor.webp',
        normal: 'textures/metal_champagne_gold/normal.webp',
        orm: 'textures/metal_champagne_gold/orm.webp',
      },
      swatch: 'swatches/metal_champagne_gold.webp',
      repeat: [1, 1],
      isGlass: false,
      isEmissive: false,
    },
    glass_tinted_dark: {
      id: 'glass_tinted_dark',
      label: '深灰幕墙玻璃',
      category: 'glass',
      legacyNames: ['Mat_DarkGlass'],
      pbr: { color: '#ffffff', previewColor: '#2d3740', opacity: 0.45, transparent: true },
      maps: {
        basecolor: 'textures/glass_tinted_dark/basecolor.webp',
        normal: 'textures/glass_tinted_dark/normal.webp',
        orm: 'textures/glass_tinted_dark/orm.webp',
      },
      repeat: [1, 1],
      isGlass: true,
      isEmissive: false,
    },
    WindowGlow_Warm3000K: {
      id: 'WindowGlow_Warm3000K',
      label: '暖白室内夜光',
      category: 'emissive',
      legacyNames: ['WindowGlow_Warm3000K'],
      pbr: { color: '#ffffff', previewColor: '#ffd996', emissive: '#ffcf80', emissiveIntensity: 1.8 },
      maps: {
        basecolor: 'textures/WindowGlow_Warm3000K/basecolor.webp',
        normal: 'textures/WindowGlow_Warm3000K/normal.webp',
        orm: 'textures/WindowGlow_Warm3000K/orm.webp',
      },
      repeat: [1, 1],
      isGlass: false,
      isEmissive: true,
    },
  },
  presets: {
    default_classic: {
      id: 'default_classic',
      label: '原版典藏',
      isReset: true,
      skipEmissive: true,
      categoryMap: {},
      materialMap: {},
      keywordRules: [],
    },
    obsidian_gold: {
      id: 'obsidian_gold',
      label: '黑金轻奢现代',
      isReset: false,
      skipEmissive: true,
      categoryMap: {
        facade: 'marble_obsidian_gold',
        metal_tech: 'metal_champagne_gold',
        glass: 'glass_tinted_dark',
      },
      materialMap: {
        stone_travertine_white: 'marble_obsidian_gold',
      },
      keywordRules: [
        { pattern: 'steel|alum|trim', target: 'metal_champagne_gold' },
      ],
    },
  },
};

function makeFakeRoot() {
  const matWall = { name: 'Mat_Travertine_uv0.55.001', color: { getHexString: () => 'cccccc' }, userData: {} };
  const matTrim = { name: 'Facade_AlumTrim', color: { getHexString: () => '888888' }, userData: {} };
  const matGlow = { name: 'WindowGlow_Warm3000K', color: { getHexString: () => 'ffe0a0' }, emissive: { r: 1, g: 0.85, b: 0.5 }, emissiveIntensity: 1.8, userData: {} };
  const matLawn = { name: 'Garden_LawnGrass', color: { getHexString: () => '448833' }, userData: {} };

  const meshWall = { isMesh: true, name: 'Wall', material: matWall, castShadow: true, receiveShadow: true };
  const meshMulti = { isMesh: true, name: 'WindowFrame', material: [matTrim, matGlow], castShadow: true, receiveShadow: false };
  const meshLawn = { isMesh: true, name: 'Lawn', material: matLawn, castShadow: false, receiveShadow: true };

  const children = [meshWall, meshMulti, meshLawn];
  const root = {
    name: 'BuildingRoot',
    traverse(fn) {
      fn(root);
      for (const c of children) fn(c);
    },
  };
  return { root, meshWall, meshMulti, meshLawn, matWall, matTrim, matGlow, matLawn };
}

test('kit-materials template passes node --check and exports full public API', () => {
  execFileSync(process.execPath, ['--check', KIT_PATH], { stdio: 'pipe' });
  const expectedExports = [
    'resolveMaterialAssetUrl',
    'setMaterialRegistry',
    'getCachedMaterialRegistry',
    'loadMaterialRegistry',
    'clearMaterialLibraryCache',
    'getMaterialLibraryStats',
    'resolveMaterialIdFromName',
    'getSharedMaterial',
    'inspectModelMaterialSlots',
    'applyMaterialOverride',
    'applyThemePreset',
    'resetMaterialOverrides',
    'exportMaterialOverrides',
    'importMaterialOverrides',
  ];
  for (const name of expectedExports) {
    assert.equal(typeof kit[name], 'function', `Expected export '${name}' to be a function`);
  }
});

test('registry matching, shared singleton pool, and single ORM texture reuse', () => {
  kit.clearMaterialLibraryCache();
  const reg = kit.setMaterialRegistry(SAMPLE_REGISTRY, './assets/materials/');
  assert.ok(reg);
  assert.equal(reg.revision, 'rev_test_001');
  assert.equal(kit.getCachedMaterialRegistry(), reg);

  // Multi-tier legacy matching: exact, suffix-stripped (.001 / _uv0.55), explicit userData
  assert.equal(kit.resolveMaterialIdFromName('Mat_Travertine_uv0.55.001'), 'stone_travertine_white');
  assert.equal(kit.resolveMaterialIdFromName({ name: 'Custom', userData: { viz3dMaterialId: 'metal_champagne_gold' } }), 'metal_champagne_gold');
  assert.equal(kit.resolveMaterialIdFromName('Unrelated_Mesh_Mat'), null);

  // Singleton material & ORM texture sharing (aoMap === roughnessMap === metalnessMap)
  const m1 = kit.getSharedMaterial('stone_travertine_white');
  const m2 = kit.getSharedMaterial('stone_travertine_white');
  assert.equal(m1, m2, 'getSharedMaterial must return singleton instance');
  assert.ok(m1.userData.viz3dSharedMaterial);
  assert.equal(m1.aoMap, m1.roughnessMap);
  assert.equal(m1.roughnessMap, m1.metalnessMap);
  assert.equal(m1.map.colorSpace, 'srgb');
  assert.equal(m1.normalMap.colorSpace, '');
  assert.equal(m1.aoMap.colorSpace, '');

  const glass = kit.getSharedMaterial('glass_tinted_dark');
  assert.equal(glass.transparent, true);
  assert.equal(glass.depthWrite, false);
  assert.equal(glass.side, 2); // DoubleSide

  const stats = kit.getMaterialLibraryStats();
  assert.equal(stats.sharedMaterials, 2);
  assert.equal(stats.sharedTextures, 6);
  assert.equal(stats.activeRevision, 'rev_test_001');
});

test('slot inspection, per-slot override, idempotent preset, protection guards, reset & recipe round-trip', () => {
  kit.clearMaterialLibraryCache();
  kit.setMaterialRegistry(SAMPLE_REGISTRY, './assets/materials/');
  const { root, meshWall, meshMulti, meshLawn, matWall, matTrim, matGlow, matLawn } = makeFakeRoot();

  const slots = kit.inspectModelMaterialSlots(root);
  assert.equal(slots.length, 4);
  const wallSlot = slots.find((s) => s.slotKey === 'Mat_Travertine_uv0.55.001');
  assert.equal(wallSlot.matchedMaterialId, 'stone_travertine_white');

  // One-click theme preset: walls -> marble_obsidian_gold, trim -> metal_champagne_gold,
  // WindowGlow_* protected (skipEmissive), Garden_LawnGrass protected (organic whitelist)
  const presetRes = kit.applyThemePreset(root, 'obsidian_gold');
  assert.equal(presetRes.isReset, false);
  assert.equal(meshWall.material.name, 'marble_obsidian_gold');
  assert.equal(meshMulti.material[0].name, 'metal_champagne_gold');
  assert.equal(meshMulti.material[1], matGlow, 'Emissive WindowGlow slot must be preserved');
  assert.equal(meshLawn.material, matLawn, 'Organic lawn slot must be protected from sweep');
  assert.equal(meshWall.castShadow, true);
  assert.equal(meshMulti.receiveShadow, false);

  // Per-slot override & recipe export/import round-trip
  kit.applyMaterialOverride(root, 'Mat_Travertine_uv0.55.001', 'metal_champagne_gold');
  assert.equal(meshWall.material.name, 'metal_champagne_gold');

  const recipe = kit.exportMaterialOverrides(root);
  assert.equal(recipe.schema, 'viz3d.material-overrides/1.0');
  assert.equal(recipe.overrides['Mat_Travertine_uv0.55.001'], 'metal_champagne_gold');

  // Reset restores exact original single & array material references without touching shared pool
  const resetRes = kit.applyThemePreset(root, 'default_classic');
  assert.equal(resetRes.isReset, true);
  assert.equal(meshWall.material, matWall);
  assert.equal(meshMulti.material[0], matTrim);
  assert.equal(meshMulti.material[1], matGlow);
  assert.equal(meshLawn.material, matLawn);

  // Re-import exported recipe
  const impRes = kit.importMaterialOverrides(root, recipe);
  assert.equal(impRes.appliedSlots, 2);
  assert.equal(meshWall.material.name, 'metal_champagne_gold');
  assert.equal(meshMulti.material[0].name, 'metal_champagne_gold');

  // Final lossless reset
  kit.resetMaterialOverrides(root);
  assert.equal(meshWall.material, matWall);
  assert.equal(meshMulti.material[0], matTrim);
});

test('MeshPhysicalMaterial (clearcoat/iridescence #43), fabric #44, and terrainHdArrays normalization', () => {
  kit.clearMaterialLibraryCache();
  const extendedRegistry = {
    ...SAMPLE_REGISTRY,
    terrainHdArrays: {
      resolution: 1024,
      rhChannels: ['roughness', 'height', 'ao'],
      reservedMatIds: { soil: 0, rock: 1 },
      layers: [{ id: 'soil', index: 0 }],
    },
    materials: {
      ...SAMPLE_REGISTRY.materials,
      armor_anti_laser_mirror_ceramic: {
        id: 'armor_anti_laser_mirror_ceramic',
        label: '反激光镜面陶瓷装甲',
        category: 'metal_tech',
        legacyNames: ['Mat_AntiLaserCeramic'],
        pbr: {
          color: '#ffffff',
          previewColor: '#d9e2ec',
          roughness: 0.12,
          metalness: 0.85,
          clearcoat: 1.0,
          clearcoatRoughness: 0.04,
          iridescence: 0.68,
          iridescenceIOR: 1.45,
          iridescenceThicknessRange: [180, 520],
          ior: 1.75,
        },
        maps: {
          basecolor: 'textures/armor_anti_laser_mirror_ceramic/basecolor.webp',
          normal: 'textures/armor_anti_laser_mirror_ceramic/normal.webp',
          orm: 'textures/armor_anti_laser_mirror_ceramic/orm.webp',
        },
      },
      fabric_tactical_cordura: {
        id: 'fabric_tactical_cordura',
        label: '战术考杜拉防撕裂布料',
        category: 'facade',
        legacyNames: ['Mat_TacticalCordura'],
        pbr: { color: '#ffffff', previewColor: '#3f473d', roughness: 0.92, metalness: 0.0 },
        maps: {
          basecolor: 'textures/fabric_tactical_cordura/basecolor.webp',
          normal: 'textures/fabric_tactical_cordura/normal.webp',
          orm: 'textures/fabric_tactical_cordura/orm.webp',
        },
      },
    },
  };

  const reg = kit.setMaterialRegistry(extendedRegistry, './assets/materials/');
  assert.ok(reg.terrainHdArrays);
  assert.equal(reg.terrainHdArrays.resolution, 1024);
  assert.deepEqual(reg.terrainHdArrays.rhChannels, ['roughness', 'height', 'ao']);

  const ceramic = kit.getSharedMaterial('armor_anti_laser_mirror_ceramic');
  assert.equal(ceramic.isMeshPhysicalMaterial, true);
  assert.equal(ceramic.clearcoat, 1.0);
  assert.equal(ceramic.clearcoatRoughness, 0.04);
  assert.equal(ceramic.iridescence, 0.68);
  assert.equal(ceramic.iridescenceIOR, 1.45);
  assert.deepEqual(ceramic.iridescenceThicknessRange, [180, 520]);

  const cordura = kit.getSharedMaterial('fabric_tactical_cordura');
  assert.equal(Boolean(cordura.isMeshPhysicalMaterial), false);
  assert.equal(cordura.name, 'fabric_tactical_cordura');
});
