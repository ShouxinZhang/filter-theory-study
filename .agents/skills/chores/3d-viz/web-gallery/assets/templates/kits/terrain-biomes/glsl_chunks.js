/**
 * @viz3d/kit-terrain-biomes — GLSL 300 es Shared Terrain Chunks & Dual-Shell Materials
 *
 * Dual-shell architecture (strictly 2.5D manifold / heightfield + 1024px DataArrayTexture):
 * - Shell B (`enhanceStandardTerrainMaterial`): injects into THREE.MeshStandardMaterial via
 *   `onBeforeCompile` for the 2400 m x 2400 m estate world. Forces native map/normalMap/
 *   roughnessMap/aoMap to `null` (saving 4 texture units -> 6-8 / 16 total), preserves 4K
 *   directional shadows, dynamic sky PMREM, FogExp2, seasonal snow/rain, B1 basement `discard`,
 *   1024x1024x2 macro+160m near Clipmap footprint blending, and 96% GGX/PMREM suppression +
 *   Oren-Nayar + burnt-orange bounce + 3-tier circular pinpoint quartz glints on dry sand.
 * - Shell A (`createStratifiedTerrainShaderMaterial`): standalone GLSL 300 es ShaderMaterial
 *   consuming real manifold attributes `aStrata = [dSoil, dRegolith, vegMask, compaction]`
 *   and `aGeom = [h0, geomSlopeDeg, curvature, flow]` with 6 diagnostic views, X/Z cross-section
 *   clipping, interactive brush ring, Clipmap boulder footprint blending, and unified Linear +
 *   Three.js ACES tone mapping output.
 *
 * Strict WebGL2 / GLSL 300 es invariants:
 * - Every custom GLSL symbol uses the `tb_` / `Tb` prefix (zero collision with Three.js built-ins).
 * - All sampler2DArray lookups use `texture(uArr, vec3(uv, layer))`.
 * - Every `pow(x, p)` is guarded via `pow(max(x, 1e-4), p)` or `tb_powSafe(x, p)`.
 * - Explicit `tb_srgbToLinear()` sRGB decode from `NoColorSpace` DataArrayTextures.
 * - Slope-Adaptive (< 28 deg top-down, >= 28 deg smooth triplanar) + Distance-LOD (> 90 m single-freq)
 *   keeping average pixel budget at 10-14 taps for steady 60 FPS.
 */

import * as THREE from 'three';

export const TERRAIN_DIAGNOSTIC_MODES = Object.freeze({
  realistic: 0,
  manifold: 1,
  slope: 2,
  curvature: 3,
  soil_depth: 4,
  soil: 4,
  soilDepth: 4,
  strata: 5,
});

const TOOL_TYPE_MAP = Object.freeze({
  excavate: 0,
  dig: 0,
  soil: 0,
  deposit: 1,
  dump: 1,
  fill: 1,
  breaker: 2,
  rock: 2,
  hammer: 2,
  compact: 3,
  grade: 3,
  roller: 3,
  sculpt: 4,
  manifold: 4,
  ridge: 4,
});

function resolveDiagnosticMode(mode) {
  if (typeof mode === 'number' && Number.isFinite(mode)) {
    return Math.max(0, Math.min(5, Math.round(mode)));
  }
  const key = String(mode ?? 'realistic').trim();
  if (key in TERRAIN_DIAGNOSTIC_MODES) return TERRAIN_DIAGNOSTIC_MODES[key];
  const lower = key.toLowerCase();
  if (lower in TERRAIN_DIAGNOSTIC_MODES) return TERRAIN_DIAGNOSTIC_MODES[lower];
  return 0;
}

function resolveClipAxis(axis) {
  if (typeof axis === 'number' && Number.isFinite(axis)) {
    return Math.max(0, Math.min(2, Math.round(axis)));
  }
  const key = String(axis ?? 'none').trim().toLowerCase();
  if (key === 'x' || key === '1') return 1;
  if (key === 'z' || key === '2') return 2;
  return 0;
}

function resolveToolType(toolType) {
  if (typeof toolType === 'number' && Number.isFinite(toolType)) {
    return Math.max(0, Math.min(4, Math.round(toolType)));
  }
  const key = String(toolType ?? 'excavate').trim().toLowerCase();
  if (key in TOOL_TYPE_MAP) return TOOL_TYPE_MAP[key];
  return 0;
}

function toVec3(input, fallback) {
  if (!input) return fallback.clone();
  if (input.isVector3) return input.clone();
  if (Array.isArray(input) && input.length >= 3) {
    return new THREE.Vector3(Number(input[0]) || 0, Number(input[1]) || 0, Number(input[2]) || 0);
  }
  if (typeof input === 'object' && Number.isFinite(input.x)) {
    return new THREE.Vector3(Number(input.x) || 0, Number(input.y) || 0, Number(input.z) || 0);
  }
  return fallback.clone();
}

function toVec2(input, fallback) {
  if (!input) return fallback.clone();
  if (input.isVector2) return input.clone();
  if (Array.isArray(input) && input.length >= 2) {
    return new THREE.Vector2(Number(input[0]) || 0, Number(input[1]) || 0);
  }
  if (typeof input === 'object' && Number.isFinite(input.x)) {
    return new THREE.Vector2(Number(input.x) || 0, Number(input.y) || 0);
  }
  return fallback.clone();
}

function toColor(input, fallbackHexOrRgb) {
  if (input && input.isColor) return input.clone();
  if (typeof input === 'number' || typeof input === 'string') return new THREE.Color(input);
  if (Array.isArray(input) && input.length >= 3) {
    return new THREE.Color().setRGB(Number(input[0]) || 0, Number(input[1]) || 0, Number(input[2]) || 0);
  }
  if (fallbackHexOrRgb instanceof THREE.Color) return fallbackHexOrRgb.clone();
  if (Array.isArray(fallbackHexOrRgb)) {
    return new THREE.Color().setRGB(fallbackHexOrRgb[0], fallbackHexOrRgb[1], fallbackHexOrRgb[2]);
  }
  return new THREE.Color(fallbackHexOrRgb);
}

function createPlaceholderArray(r, g, b, a, layers) {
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
  tex.colorSpace = THREE.NoColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.minFilter = THREE.LinearFilter;
  tex.magFilter = THREE.LinearFilter;
  tex.generateMipmaps = false;
  tex.needsUpdate = true;
  return tex;
}

/**
 * Creates a zero-footprint 1x1x2 RGBA8 DataArrayTexture fallback so shaders compile and render
 * cleanly before a FootprintClipmapBaker uploads real macro + near Clipmap slices.
 */
export function createFallbackFootprintArrayTexture() {
  const tex = createPlaceholderArray(0, 0, 0, 0, 2);
  tex.wrapS = THREE.ClampToEdgeWrapping;
  tex.wrapT = THREE.ClampToEdgeWrapping;
  tex.needsUpdate = true;
  return tex;
}

/* ========================================================================== *
 * 1. Shared GLSL 300 es Helpers (all `tb_` prefixed, zero built-in clashes)
 * ========================================================================== */

export const TERRAIN_HD_GLSL_HELPERS = /* glsl */ `
float tb_clamp01(float x) {
  return clamp(x, 0.0, 1.0);
}

vec3 tb_clamp01v3(vec3 v) {
  return clamp(v, vec3(0.0), vec3(1.0));
}

float tb_powSafe(float baseVal, float expVal) {
  return pow(max(baseVal, 1e-4), expVal);
}

vec3 tb_powSafe3(vec3 baseVal, vec3 expVal) {
  return pow(max(baseVal, vec3(1e-4)), expVal);
}

vec3 tb_safeNormalize(vec3 v) {
  float lenSq = dot(v, v);
  return lenSq > 1e-10 ? (v * inversesqrt(lenSq)) : vec3(0.0, 1.0, 0.0);
}

vec3 tb_srgbToLinear(vec3 c) {
  vec3 sc = max(c, vec3(0.0));
  vec3 lo = sc / 12.92;
  vec3 hi = tb_powSafe3((sc + vec3(0.055)) / 1.055, vec3(2.4));
  return mix(lo, hi, step(vec3(0.04045), sc));
}

float tb_hash21(vec2 p) {
  p = fract(p * vec2(234.34, 435.345));
  p += dot(p, p + 34.23);
  return fract(p.x * p.y);
}

vec2 tb_hash22(vec2 p) {
  vec3 p3 = fract(vec3(p.xyx) * vec3(0.1031, 0.1030, 0.0973));
  p3 += dot(p3, p3.yzx + 33.33);
  return fract((p3.xx + p3.yz) * p3.zy);
}

vec3 tb_hash33(vec3 p) {
  p = fract(p * vec3(0.1031, 0.1030, 0.0973));
  p += dot(p, p.yxz + 33.33);
  return fract((p.xxy + p.yxx) * p.zyx);
}

float tb_noise2(vec2 p) {
  vec2 i = floor(p);
  vec2 f = fract(p);
  vec2 u = f * f * (3.0 - 2.0 * f);
  float a = tb_hash21(i);
  float b = tb_hash21(i + vec2(1.0, 0.0));
  float c = tb_hash21(i + vec2(0.0, 1.0));
  float d = tb_hash21(i + vec2(1.0, 1.0));
  return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
}

vec3 tb_noise2Deriv(vec2 p) {
  vec2 i = floor(p);
  vec2 f = fract(p);
  vec2 u = f * f * (3.0 - 2.0 * f);
  vec2 du = 6.0 * f * (1.0 - f);
  float a = tb_hash21(i);
  float b = tb_hash21(i + vec2(1.0, 0.0));
  float c = tb_hash21(i + vec2(0.0, 1.0));
  float d = tb_hash21(i + vec2(1.0, 1.0));
  float k0 = a;
  float k1 = b - a;
  float k2 = c - a;
  float k3 = a - b - c + d;
  float val = k0 + k1 * u.x + k2 * u.y + k3 * u.x * u.y;
  vec2 deriv = du * vec2(k1 + k3 * u.y, k2 + k3 * u.x);
  return vec3(val, deriv.x, deriv.y);
}

float tb_fbm2(vec2 p) {
  float sum = 0.0;
  float amp = 0.5;
  mat2 rot = mat2(0.80, 0.60, -0.60, 0.80);
  for (int i = 0; i < 3; i++) {
    sum += amp * tb_noise2(p);
    p = rot * p * 2.03 + vec2(11.7, 5.3);
    amp *= 0.5;
  }
  return sum;
}

float tb_strataFoldY(vec3 p) {
  float anticline = sin(p.x * 0.048 + p.z * 0.036) * 2.15 + cos(p.z * 0.064 - p.x * 0.028) * 1.05;
  float gentleWarp = (tb_noise2(p.xz * 0.035) - 0.5) * 2.8;
  return p.y + p.x * 0.12 - p.z * 0.09 + anticline + gentleWarp;
}

float tb_hdLayerScale(int layerIdx) {
  if (layerIdx == 0) return 0.28; // grass_meadow_hd (~3.6 m tile, crisp close-up)
  if (layerIdx == 1) return 0.30; // soil_lingnan_humus_hd (~3.3 m tile)
  if (layerIdx == 2) return 0.22; // sandstone_folded_hd (~4.5 m tile)
  if (layerIdx == 3) return 0.24; // limestone_shale_hd (~4.2 m tile)
  if (layerIdx == 4) return 0.19; // granite_fractured_hd (~5.3 m tile)
  if (layerIdx == 5) return 0.24; // ore_copper_iron_hd (~4.2 m tile)
  if (layerIdx == 6) return 0.24; // coal_anthracite_hd (~4.2 m tile)
  return 0.28;                    // sand_sahara_dry_hd (layer 7, ~3.6 m tile)
}

float tb_hdNormalStrength(int layerIdx) {
  if (layerIdx == 0) return 1.08;
  if (layerIdx == 1) return 1.24;
  if (layerIdx == 2) return 1.28;
  if (layerIdx == 3) return 1.24;
  if (layerIdx == 4) return 1.38;
  if (layerIdx == 5) return 1.28;
  if (layerIdx == 6) return 1.22;
  return 0.78; // sand relies mainly on analytical aeolian ripples + dry fine grain
}

// Slope-Adaptive triplanar weights:
// - Flat/gentle terrain (< 28 deg, abs(geomN.y) >= 0.883): pure top-down Y projection (0, 1, 0)
// - Steep slopes (>= 28 deg): smoothly ramps into sharp triplanar X/Y/Z projection
vec3 tb_slopeAdaptiveTriWeights(vec3 geomN) {
  float absNy = abs(geomN.y);
  if (absNy >= 0.883) {
    return vec3(0.0, 1.0, 0.0);
  }
  float sideBlend = smoothstep(0.883, 0.72, absNy);
  vec3 a = max(abs(geomN), vec3(1e-4));
  vec3 rawW = tb_powSafe3(a, vec3(5.0));
  rawW /= max(rawW.x + rawW.y + rawW.z, 1e-5);
  vec3 w = vec3(rawW.x * sideBlend, mix(1.0, rawW.y, sideBlend), rawW.z * sideBlend);
  return w / max(w.x + w.y + w.z, 1e-5);
}

struct TbHdSample {
  vec3 albedo;
  float roughness;
  float height;
  float ao;
  vec3 worldNormal;
};

// Slope-Adaptive + Distance-LOD sampler targeting 10-14 taps/pixel average:
// - Single-plane Y top-down below 28 deg slope; smooth triplanar >= 28 deg
// - Dual-scale (near + 37-deg rotated 0.29x macro) below 90 m; single-freq macro beyond 90 m
TbHdSample tb_sampleHdLayerLod(
  sampler2DArray albedoArr,
  sampler2DArray normalArr,
  sampler2DArray rhArr,
  int layerIdx,
  vec3 worldPos,
  vec3 geomN,
  vec3 triW,
  float camDist,
  float normalScale
) {
  float layerF = float(layerIdx);
  float scale = tb_hdLayerScale(layerIdx);
  float nStr = tb_hdNormalStrength(layerIdx) * normalScale;

  vec3 sp = worldPos;
  if (layerIdx == 2) {
    sp.y = mix(worldPos.y, tb_strataFoldY(worldPos), 0.68);
  } else if (layerIdx == 3) {
    sp.y = mix(worldPos.y, tb_strataFoldY(worldPos * 0.92 + vec3(7.3, 0.0, 4.1)), 0.54);
  }

  const mat2 rotMacro = mat2(0.7986355, -0.6018150, 0.6018150, 0.7986355);
  const float macroRatio = 0.29;
  const vec2 macroOffset = vec2(0.37, 0.61);

  bool useDualScale = (camDist < 260.0);
  float detailWeight = 1.0 - smoothstep(160.0, 260.0, camDist);

  vec3 nSign = vec3(
    geomN.x < 0.0 ? -1.0 : 1.0,
    geomN.y < 0.0 ? -1.0 : 1.0,
    geomN.z < 0.0 ? -1.0 : 1.0
  );

  vec3 albAccum = vec3(0.0);
  vec3 rhAccum = vec3(0.0);
  vec3 normAccum = vec3(0.0);
  float wAccum = 0.0;

  if (triW.y > 0.02) {
    vec2 uvY = sp.xz * scale;
    vec2 uvYM = rotMacro * (uvY * macroRatio) + macroOffset;
    vec3 aFar = tb_srgbToLinear(texture(albedoArr, vec3(uvYM, layerF)).rgb);
    vec3 aMix = aFar;
    vec3 rhMix;
    vec3 tn;
    if (useDualScale) {
      vec3 aNear = tb_srgbToLinear(texture(albedoArr, vec3(uvY, layerF)).rgb);
      aMix = mix(aFar, mix(aNear, aFar, 0.26), detailWeight);
      rhMix = texture(rhArr, vec3(uvY, layerF)).rgb;
      tn = texture(normalArr, vec3(uvY, layerF)).xyz * 2.0 - 1.0;
    } else {
      rhMix = texture(rhArr, vec3(uvYM, layerF)).rgb;
      tn = texture(normalArr, vec3(uvYM, layerF)).xyz * 2.0 - 1.0;
      nStr *= 0.65;
    }
    tn.xy *= nStr;
    tn.z = max(tn.z, 0.14);
    vec3 wNY = vec3(tn.x + geomN.x, tn.z * nSign.y, tn.y + geomN.z);
    albAccum += aMix * triW.y;
    rhAccum += rhMix * triW.y;
    normAccum += wNY * triW.y;
    wAccum += triW.y;
  }

  if (triW.x > 0.02) {
    vec2 uvX = vec2(sp.z, sp.y) * scale;
    vec2 uvXM = rotMacro * (uvX * macroRatio) + macroOffset;
    vec3 aFar = tb_srgbToLinear(texture(albedoArr, vec3(uvXM, layerF)).rgb);
    vec3 aMix = aFar;
    vec3 rhMix;
    vec3 tn;
    if (useDualScale) {
      vec3 aNear = tb_srgbToLinear(texture(albedoArr, vec3(uvX, layerF)).rgb);
      aMix = mix(aFar, mix(aNear, aFar, 0.26), detailWeight);
      rhMix = texture(rhArr, vec3(uvX, layerF)).rgb;
      tn = texture(normalArr, vec3(uvX, layerF)).xyz * 2.0 - 1.0;
    } else {
      rhMix = texture(rhArr, vec3(uvXM, layerF)).rgb;
      tn = texture(normalArr, vec3(uvXM, layerF)).xyz * 2.0 - 1.0;
    }
    tn.xy *= nStr;
    tn.z = max(tn.z, 0.14);
    vec3 wNX = vec3(tn.z * nSign.x, tn.y + geomN.y, tn.x + geomN.z);
    albAccum += aMix * triW.x;
    rhAccum += rhMix * triW.x;
    normAccum += wNX * triW.x;
    wAccum += triW.x;
  }

  if (triW.z > 0.02) {
    vec2 uvZ = vec2(sp.x, sp.y) * scale;
    vec2 uvZM = rotMacro * (uvZ * macroRatio) + macroOffset;
    vec3 aFar = tb_srgbToLinear(texture(albedoArr, vec3(uvZM, layerF)).rgb);
    vec3 aMix = aFar;
    vec3 rhMix;
    vec3 tn;
    if (useDualScale) {
      vec3 aNear = tb_srgbToLinear(texture(albedoArr, vec3(uvZ, layerF)).rgb);
      aMix = mix(aFar, mix(aNear, aFar, 0.26), detailWeight);
      rhMix = texture(rhArr, vec3(uvZ, layerF)).rgb;
      tn = texture(normalArr, vec3(uvZ, layerF)).xyz * 2.0 - 1.0;
    } else {
      rhMix = texture(rhArr, vec3(uvZM, layerF)).rgb;
      tn = texture(normalArr, vec3(uvZM, layerF)).xyz * 2.0 - 1.0;
    }
    tn.xy *= nStr;
    tn.z = max(tn.z, 0.14);
    vec3 wNZ = vec3(tn.x + geomN.x, tn.y + geomN.y, tn.z * nSign.z);
    albAccum += aMix * triW.z;
    rhAccum += rhMix * triW.z;
    normAccum += wNZ * triW.z;
    wAccum += triW.z;
  }

  float invW = 1.0 / max(wAccum, 1e-4);
  TbHdSample res;
  res.albedo = tb_clamp01v3(albAccum * invW);
  vec3 rh = rhAccum * invW;
  // rh.webp contract: R = Roughness, G = Height, B = AO
  res.roughness = clamp(rh.r, 0.14, 0.99);
  res.height = tb_clamp01(rh.g);
  res.ao = tb_clamp01(rh.b);
  res.worldNormal = tb_safeNormalize(normAccum * invW);
  return res;
}

// Height-Blend top-3 layer weights:
// w_i' = max(0, w_i + h_i * heightWeight - (M - delta)), normalized.
vec3 tb_heightBlend3(vec3 wRaw, vec3 heights, float heightWeight, float delta) {
  float d = clamp(delta, 0.06, 0.16);
  vec3 score = wRaw + heights * heightWeight;
  // Mask out inactive layers (weight <= 0.001) so their height cannot hijack M
  vec3 activeMask = step(vec3(0.001), wRaw);
  score = mix(vec3(-2.0), score, activeMask);
  float m = max(score.x, max(score.y, score.z)) - d;
  vec3 wOut = max(score - vec3(m), vec3(0.0)) * activeMask;
  float s = wOut.x + wOut.y + wOut.z;
  return s > 1e-5 ? (wOut / s) : vec3(1.0, 0.0, 0.0);
}

// Sample 2-layer 1024x1024x2 Footprint Clipmap (Layer 0 = Macro static, Layer 1 = 160 m near field)
// Bounds layout matches FootprintClipmapBaker.getUniforms(): vec4(minX, minZ, maxX, maxZ)
// Channels: R = eraseGrass, G = seamRing, B = compaction, A = seamWetness
vec4 tb_sampleFootprintClipmap(
  sampler2DArray fpArr,
  vec2 worldXZ,
  vec4 macroBounds,
  vec4 nearBounds,
  float blendWidthMeters,
  float enabled
) {
  if (enabled < 0.5) {
    return vec4(0.0);
  }

  vec2 macroSpan = max(macroBounds.zw - macroBounds.xy, vec2(1e-3));
  vec2 nearSpan = max(nearBounds.zw - nearBounds.xy, vec2(1e-3));

  // Subtle +/-0.28 m breakup jitter on coarse macro layer to eliminate texel staircase at distance
  vec2 jitter = vec2(
    tb_noise2(worldXZ * 0.42 + vec2(3.1, 7.9)) - 0.5,
    tb_noise2(worldXZ * 0.42 + vec2(17.4, 2.3)) - 0.5
  ) * 0.56;

  vec2 uvMacro = (worldXZ + jitter - macroBounds.xy) / macroSpan;
  vec4 fpMacro = vec4(0.0);
  if (uvMacro.x >= 0.0 && uvMacro.x <= 1.0 && uvMacro.y >= 0.0 && uvMacro.y <= 1.0) {
    fpMacro = texture(fpArr, vec3(uvMacro, 0.0));
  }

  vec2 uvNear = (worldXZ - nearBounds.xy) / nearSpan;
  if (uvNear.x > 0.0 && uvNear.x < 1.0 && uvNear.y > 0.0 && uvNear.y < 1.0) {
    vec4 fpNear = texture(fpArr, vec3(uvNear, 1.0));
    // Smooth edge feather (default 12 m) in world meters into Layer 0 macro
    float edgeMetersX = min(worldXZ.x - nearBounds.x, nearBounds.z - worldXZ.x);
    float edgeMetersZ = min(worldXZ.y - nearBounds.y, nearBounds.w - worldXZ.y);
    float edgeMeters = min(edgeMetersX, edgeMetersZ);
    float nearBlend = smoothstep(0.0, max(blendWidthMeters, 0.5), edgeMeters);
    return mix(fpMacro, fpNear, nearBlend);
  }

  return fpMacro;
}
`;

/* ========================================================================== *
 * 2. Dry-Powder Sahara Sand Matte GLSL Chunk (all `tb_` prefixed)
 *    - 3-layer fwidth AA fine quartz micro-grain
 *    - Bifurcating asymmetric aeolian wind ripples
 *    - Ultra-matte Oren-Nayar diffuse (sigma in [0.85, 1.0])
 *    - 3-tier distance-adaptive circular pinpoint quartz micro-glints
 * ========================================================================== */

export const TERRAIN_SAND_MATTE_GLSL = /* glsl */ `
// 3-layer continuous dry quartz powder micro-texture (zero grid blocks, fwidth AA)
// Returns vec3(microGradX, microGradZ, microAlbedoDelta [-1..1])
vec3 tb_dryFineGrain(vec2 posXZ, float grainScale) {
  mat2 rot1 = mat2(0.80, 0.60, -0.60, 0.80);
  mat2 rot2 = mat2(0.42, -0.9075, 0.9075, 0.42);
  mat2 rot3 = mat2(-0.73, 0.6834, -0.6834, -0.73);

  vec2 p1 = rot1 * (posXZ * (22.0 * grainScale)) + vec2(3.1, 7.4);
  vec2 p2 = rot2 * (posXZ * (68.0 * grainScale)) + vec2(17.9, 5.2);
  vec2 p3 = rot3 * (posXZ * (185.0 * grainScale)) + vec2(41.3, 29.7);

  float aa1 = 1.0 - smoothstep(0.18, 0.54, max(fwidth(p1.x), fwidth(p1.y)));
  float aa2 = 1.0 - smoothstep(0.18, 0.54, max(fwidth(p2.x), fwidth(p2.y)));
  float aa3 = 1.0 - smoothstep(0.18, 0.54, max(fwidth(p3.x), fwidth(p3.y)));

  vec3 n1 = tb_noise2Deriv(p1);
  vec3 n2 = tb_noise2Deriv(p2);
  vec3 n3 = tb_noise2Deriv(p3);

  vec2 g1 = (n1.yz * rot1) * aa1 * 0.042;
  vec2 g2 = (n2.yz * rot2) * aa2 * 0.056;
  vec2 g3 = (n3.yz * rot3) * aa3 * 0.068;

  float tone1 = (n1.x - 0.5) * aa1 * 0.55;
  float tone2 = (n2.x - 0.5) * aa2 * 0.72;
  float tone3 = (n3.x - 0.5) * aa3 * 0.85;

  return vec3(g1.x + g2.x + g3.x, g1.y + g2.y + g3.y, clamp(tone1 + tone2 + tone3, -1.0, 1.0));
}

// Asymmetric aeolian ripple profile: gentle stoss, crisp crest, steep leeward trough
vec2 tb_asymWave(float phi) {
  float s1 = sin(phi);
  float c1 = cos(phi);
  float s2 = sin(2.0 * phi - 0.42);
  float c2 = cos(2.0 * phi - 0.42);
  float s3 = sin(3.0 * phi - 0.80);
  float c3 = cos(3.0 * phi - 0.80);
  float s4 = sin(4.0 * phi - 1.15);
  float c4 = cos(4.0 * phi - 1.15);
  float h = (s1 + 0.38 * s2 + 0.14 * s3 + 0.045 * s4) / 1.38;
  float dh = (c1 + 0.76 * c2 + 0.42 * c3 + 0.18 * c4) / 1.38;
  return vec2(h, dh);
}

// Bifurcating two-band wind ripples with fwidth anti-aliasing.
// Returns vec4(dH/dx, dH/dz, rippleHeight, aaStrength)
vec4 tb_evalRipples(vec2 posXZ, vec2 windDir, float freq, float depth) {
  vec2 wd = length(windDir) > 1e-4 ? normalize(windDir) : vec2(0.866, 0.5);
  vec2 windPerp = vec2(-wd.y, wd.x);

  float u = dot(posXZ, wd);
  float v = dot(posXZ, windPerp);

  float warpA = tb_noise2(vec2(u * 0.036, v * 0.022) + vec2(4.1, 1.7)) * 1.85;
  float warpB = tb_noise2(vec2(u * 0.105, v * 0.062) + vec2(19.3, 8.2)) * 0.45;
  float warp = warpA + warpB;

  float ca = 0.99219767; // cos(0.125)
  float sa = 0.12467473; // sin(0.125)
  vec2 dir2 = vec2(wd.x * ca - wd.y * sa, wd.x * sa + wd.y * ca);
  float u2 = dot(posXZ, dir2);

  float phase1 = (u + warp) * freq;
  float phase2 = (u2 + warp * 0.90 + 1.45) * (freq * 1.11);
  float bifMask = smoothstep(0.26, 0.74, tb_noise2(vec2(u * 0.050, v * 0.026) + vec2(31.4, 12.9)));

  vec2 w1 = tb_asymWave(phase1);
  vec2 w2 = tb_asymWave(phase2);

  float cyclesPerPx1 = max(fwidth(phase1), 1e-5) / 6.2831853;
  float aa1 = 1.0 - smoothstep(0.16, 0.46, cyclesPerPx1);

  float hPrimary = mix(w1.x, w2.x, bifMask);
  vec2 gradPrimary = mix(wd * w1.y, dir2 * (w2.y * 1.11), bifMask);

  float freqMed = freq * 0.44;
  float phaseMed = (u * 0.96 + warp * 1.25 + 2.7) * freqMed;
  vec2 wMed = tb_asymWave(phaseMed);
  float cyclesPerPxMed = max(fwidth(phaseMed), 1e-5) / 6.2831853;
  float aaMed = (1.0 - smoothstep(0.18, 0.48, cyclesPerPxMed)) * 0.34;

  float gustMod = 0.80 + 0.30 * tb_noise2(vec2(u * 0.025, v * 0.045) + vec2(7.2, 23.1));

  vec2 totalGrad = (gradPrimary * aa1 + wd * (wMed.y * aaMed)) * depth * gustMod;
  float totalH = (hPrimary * aa1 + wMed.x * aaMed) * gustMod;
  float effectiveAA = clamp(aa1 + aaMed * 0.65, 0.0, 1.0);

  return vec4(totalGrad.x, totalGrad.y, totalH, effectiveAA);
}

// Physically-based ultra-matte Oren-Nayar diffuse reflectance for dry powdery sand
float tb_orenNayar(vec3 N, vec3 L, vec3 V, float roughness) {
  float NdotL = max(dot(N, L), 0.0);
  float NdotV = max(dot(N, V), 0.0);
  float sigma = clamp(mix(0.85, 1.0, clamp(roughness, 0.0, 1.0)), 0.85, 1.0);
  float s2 = sigma * sigma;
  float A = 1.0 - 0.5 * (s2 / (s2 + 0.33));
  float B = 0.45 * (s2 / (s2 + 0.09));

  float thetaI = acos(clamp(NdotL, 0.0, 1.0));
  float thetaR = acos(clamp(NdotV, 0.0, 1.0));
  float alpha = max(thetaI, thetaR);
  float beta = min(thetaI, thetaR);

  vec3 Lproj = L - N * NdotL;
  vec3 Vproj = V - N * NdotV;
  float denom = length(Lproj) * length(Vproj);
  float cosPhiDiff = denom > 1e-4 ? clamp(dot(Lproj, Vproj) / denom, 0.0, 1.0) : 0.0;

  return NdotL * (A + B * cosPhiDiff * sin(alpha) * tan(min(beta, 1.42)));
}

// Single high-frequency jittered circular pinpoint quartz micro-crystal glint layer
float tb_pinpointGlintLayer(vec2 posXZ, vec3 N, vec3 H, float freq, float seedOffset) {
  vec2 p = posXZ * freq;
  float pxFootprint = max(fwidth(p.x), fwidth(p.y));
  float aaFade = 1.0 - smoothstep(0.55, 2.25, pxFootprint);
  if (aaFade <= 0.002) return 0.0;

  vec2 cellId = floor(p);
  vec2 cellUv = fract(p);

  vec2 h2 = tb_hash22(cellId + seedOffset);
  vec3 h3 = tb_hash33(vec3(cellId, seedOffset * 1.37));

  if (h3.z < 0.58) return 0.0;

  vec2 center = vec2(0.24) + 0.52 * h2;
  float dist = length(cellUv - center);

  float pinRadius = clamp(pxFootprint * 0.85, 0.08, 0.22);
  float circle = smoothstep(pinRadius * 1.35, pinRadius * 0.12, dist);
  if (circle <= 0.001) return 0.0;

  vec3 microN = tb_safeNormalize(N + (h3 - 0.5) * 1.15);
  float ndh = dot(microN, H);
  if (ndh <= 0.945) return 0.0;

  float spec = tb_powSafe(ndh, 72.0) * smoothstep(0.952, 0.993, ndh);
  return spec * circle * aaFade;
}

// 3-tier distance-adaptive rotated circular pinpoint quartz micro-glints (zero square tiles)
float tb_quartzGlint(vec3 worldPos, vec3 N, vec3 L, vec3 V, float viewDist, float density, float glintScale) {
  if (density <= 0.005) return 0.0;

  vec3 H = tb_safeNormalize(L + V);
  float litGate = smoothstep(0.05, 0.24, dot(N, L));

  mat2 rotA = mat2(0.84, 0.5426, -0.5426, 0.84);
  mat2 rotB = mat2(0.58, -0.8146, 0.8146, 0.58);
  mat2 rotC = mat2(-0.34, 0.9404, -0.9404, -0.34);

  float nearFade = 1.0 - smoothstep(14.0, 42.0, viewDist);
  float midFade = (1.0 - smoothstep(38.0, 115.0, viewDist)) * smoothstep(5.0, 16.0, viewDist);
  float farFade = (1.0 - smoothstep(85.0, 210.0, viewDist)) * smoothstep(22.0, 50.0, viewDist);

  float gs = max(glintScale, 0.1);
  float gNear = tb_pinpointGlintLayer(rotA * worldPos.xz, N, H, 42.0 * gs, 13.7) * nearFade;
  float gMid = tb_pinpointGlintLayer(rotB * worldPos.xz, N, H, 18.0 * gs, 71.3) * midFade * 0.95;
  float gFar = tb_pinpointGlintLayer(rotC * worldPos.xz, N, H, 8.5 * gs, 129.1) * farFade * 0.72;

  return (gNear + gMid + gFar) * density * litGate * 1.95;
}
`;

export const TERRAIN_BIOMES_GLSL_CHUNKS = Object.freeze({
  helpers: TERRAIN_HD_GLSL_HELPERS,
  sandMatte: TERRAIN_SAND_MATTE_GLSL,
});

/* ========================================================================== *
 * 3. Shell B: enhanceStandardTerrainMaterial(material, opts)
 *    - MeshStandardMaterial.onBeforeCompile for 2400 m estate world & cliffs
 *    - Forces native map/normalMap/roughnessMap/aoMap = null (<= 8/16 units)
 *    - Preserves 4K sun shadows, PMREM, FogExp2, seasonal snow/rain, B1 discard
 *    - Integrates 1024px HD arrays, 1024x1024x2 Footprint Clipmap, & Matte Sand
 * ========================================================================== */

const STANDARD_VERT_PARS = /* glsl */ `
#include <common>
#ifdef TB_HAS_ESTATE_ATTRS
attribute vec4 aZoneWeights;
attribute vec2 aWaterDist;
varying vec4 vTbZoneWeights;
varying vec2 vTbWaterDist;
#endif
#ifdef TB_HAS_DESERT_ATTR
attribute float aDesertWeight;
varying float vTbDesertWeight;
#endif
varying vec3 vTbWorldPos;
varying vec3 vTbWorldNormal;
`;

const STANDARD_VERT_WORLDPOS = /* glsl */ `
#include <worldpos_vertex>
vec4 tbWorldPos4 = modelMatrix * vec4( transformed, 1.0 );
vTbWorldPos = tbWorldPos4.xyz;
vTbWorldNormal = normalize( mat3( modelMatrix ) * objectNormal );
#ifdef TB_HAS_ESTATE_ATTRS
vTbZoneWeights = aZoneWeights;
vTbWaterDist = aWaterDist;
#endif
#ifdef TB_HAS_DESERT_ATTR
vTbDesertWeight = aDesertWeight;
#endif
`;

const STANDARD_FRAG_PARS = /* glsl */ `
#include <common>
precision highp sampler2DArray;

uniform sampler2DArray uAlbedoArr;
uniform sampler2DArray uNormalArr;
uniform sampler2DArray uRhArr;
uniform sampler2DArray uFootprintArr;

uniform float uTexReady;
uniform float uHdEnabled;
uniform float uHeightBlendDelta;
uniform float uHeightWeight;
uniform float uNormalStrength;

uniform float uFootprintEnabled;
uniform vec4 uFootprintMacroBounds; // xy=minXZ, zw=maxXZ
uniform vec4 uFootprintNearBounds;  // xy=minXZ, zw=maxXZ
uniform float uFootprintBlendWidth; // edge feather width in meters (default 12.0)

// Estate environment & B1 basement culling hooks (preserved 100%)
uniform vec4 uSeasonWeights;        // x=spring, y=summer, z=autumn, w=winter
uniform float uSnowAmount;
uniform float uRainWetness;
uniform float uTime;
uniform vec3 uSunDir;
uniform float uCameraY;
uniform float uBasementClipEnabled;
uniform vec4 uFarmRect;
uniform vec4 uBasementBoxes[3];
uniform vec4 uBasementMeta[3];

// Dry-powder desert zone controls
uniform vec2 uWindDir;
uniform vec4 uDesertZoneRect;       // xy=centerXZ, zw=halfExtents (z<=0 disables rect)
uniform float uDesertStrength;
uniform float uSandRippleFreq;
uniform float uSandRippleDepth;
uniform float uSandRoughness;
uniform float uSandGlintDensity;
uniform float uSandGlintScale;
uniform vec3 uSandBounceColor;
uniform vec3 uSandCrestColor;

varying vec3 vTbWorldPos;
varying vec3 vTbWorldNormal;
#ifdef TB_HAS_ESTATE_ATTRS
varying vec4 vTbZoneWeights;
varying vec2 vTbWaterDist;
#endif
#ifdef TB_HAS_DESERT_ATTR
varying float vTbDesertWeight;
#endif

${TERRAIN_HD_GLSL_HELPERS}
${TERRAIN_SAND_MATTE_GLSL}
`;

const STANDARD_FRAG_MAP = /* glsl */ `
#include <map_fragment>

// 1. Preserve B1 basement interior unobstructed view when camera descends underground
if (uBasementClipEnabled > 0.5 && uCameraY < 1.2) {
  for (int tbBi = 0; tbBi < 3; tbBi++) {
    vec2 tbBDelta = vTbWorldPos.xz - uBasementBoxes[tbBi].xy;
    float tbBCos = uBasementMeta[tbBi].z;
    float tbBSin = uBasementMeta[tbBi].w;
    vec2 tbBLoc = vec2(tbBDelta.x * tbBCos - tbBDelta.y * tbBSin, tbBDelta.x * tbBSin + tbBDelta.y * tbBCos);
    vec2 tbBExt = uBasementBoxes[tbBi].zw + vec2(8.0);
    if (abs(tbBLoc.x) < tbBExt.x && abs(tbBLoc.y) < tbBExt.y) {
      discard;
    }
  }
}

vec3 tbGeomN = tb_safeNormalize(vTbWorldNormal);
if (!gl_FrontFacing) {
  tbGeomN = -tbGeomN;
}
vec2 tbXZ = vTbWorldPos.xz;
float tbY = vTbWorldPos.y;
float tbCamDist = length(vViewPosition);
float tbUpness = tb_clamp01(tbGeomN.y);

// 2. Sample 2-layer 1024x1024x2 Footprint Clipmap (1 WebGL2 texture unit)
//    R=eraseGrass, G=seamRing, B=compaction, A=seamWetness
vec4 tbFp = tb_sampleFootprintClipmap(
  uFootprintArr,
  tbXZ,
  uFootprintMacroBounds,
  uFootprintNearBounds,
  uFootprintBlendWidth,
  uFootprintEnabled
);
float tbEraseGrass = tb_clamp01(tbFp.r);
float tbSeamRing = tb_clamp01(tbFp.g);
float tbCompaction = tb_clamp01(tbFp.b);
float tbSeamWet = tb_clamp01(tbFp.a);

// 3. Evaluate continuous regional biome weights (layers: 0=grass, 1=soil, 2=sandstone, 3=limestone, 4=granite, 7=sand)
float tbMacroN = tb_fbm2(tbXZ * 0.0085);
float tbMidN = tb_fbm2(tbXZ * 0.048);

float tbZoneLawn = 0.0;
float tbZoneDirt = 0.0;
float tbZoneGravel = 0.0;
float tbZoneMud = 0.0;
float tbDOcean = 999.0;
float tbDLake = 999.0;

#ifdef TB_HAS_ESTATE_ATTRS
tbZoneLawn = tb_clamp01(vTbZoneWeights.x);
tbZoneDirt = tb_clamp01(vTbZoneWeights.y);
tbZoneGravel = tb_clamp01(vTbZoneWeights.z);
tbZoneMud = tb_clamp01(vTbZoneWeights.w);
tbDOcean = vTbWaterDist.x;
tbDLake = vTbWaterDist.y;
#endif

float tbAltRockBias = smoothstep(24.0, 92.0, tbY) * 0.11;
float tbRockRaw = smoothstep(0.84 + tbAltRockBias, 0.62 + tbAltRockBias * 0.45, tbUpness + (tbMidN - 0.5) * 0.09);
#ifdef TB_HAS_ESTATE_ATTRS
tbRockRaw = max(tbRockRaw, smoothstep(0.89, 0.74, tbUpness) * (1.0 - smoothstep(0.0, 48.0, tbDOcean)));
#endif

// Dry desert belt + coastal beach sand weight
float tbSandRaw = 0.0;
#ifdef TB_HAS_ESTATE_ATTRS
float tbNearCoast = 1.0 - smoothstep(10.0, 36.0, tbDOcean);
float tbSandElev = (1.0 - smoothstep(2.4, 4.8, tbY)) * smoothstep(-14.0, -1.5, tbY);
tbSandRaw = tb_clamp01(tbNearCoast * tbSandElev * (1.0 - tbRockRaw * 0.75));
#endif
if (uDesertZoneRect.z > 0.5 && uDesertZoneRect.w > 0.5 && uDesertStrength > 0.005) {
  vec2 tbDRel = (tbXZ - uDesertZoneRect.xy) / max(uDesertZoneRect.zw, vec2(1.0));
  float tbDEllipse = length(tbDRel) + (tbMacroN - 0.5) * 0.24;
  float tbDZone = (1.0 - smoothstep(0.68, 1.08, tbDEllipse)) * smoothstep(0.45, 0.78, tbUpness) * uDesertStrength;
  tbSandRaw = max(tbSandRaw, tb_clamp01(tbDZone));
}
#ifdef TB_HAS_DESERT_ATTR
tbSandRaw = max(tbSandRaw, tb_clamp01(vTbDesertWeight * uDesertStrength));
#endif

float tbSoilRaw = tb_clamp01(tbZoneDirt * 0.92 + tbZoneMud * 0.75 + tbCompaction * 0.45 + tbSeamRing * 0.55);
float tbGravelRaw = tb_clamp01(tbZoneGravel * 0.88 + tbCompaction * 0.40 + tbSeamRing * 0.48);

// Grass dominates gentle vegetated slopes, cleanly cleared by Footprint Clipmap R channel
float tbGrassRaw = tb_clamp01(
  (1.0 - tbRockRaw * 0.95) *
  (1.0 - tbSandRaw * 0.95) *
  (1.0 - tbSoilRaw * 0.75) *
  (1.0 - tbGravelRaw * 0.72)
);
float tbClearedGrass = tbGrassRaw * tbEraseGrass;
tbGrassRaw = max(tbGrassRaw - tbClearedGrass, 0.0);
// Footprint-cleared turf reveals dark moist humus soil + crushed granite gravel
tbSoilRaw = tb_clamp01(tbSoilRaw + tbClearedGrass * 0.65);
tbGravelRaw = tb_clamp01(tbGravelRaw + tbClearedGrass * 0.45);

// Split rock exposure into granite (high cliffs / fractured outcrops) vs sandstone/limestone ledges
float tbGraniteSplit = smoothstep(0.32, 0.74, tbMacroN * 0.65 + smoothstep(26.0, 95.0, tbY) * 0.45);
float tbW0_grass = tbGrassRaw;
float tbW1_soil = tbSoilRaw;
float tbW2_sandstone = tbRockRaw * (1.0 - tbGraniteSplit) * 0.75 + tbGravelRaw * 0.30;
float tbW4_granite = tbRockRaw * tbGraniteSplit + tbGravelRaw * 0.68;
float tbW7_sand = tbSandRaw;

// Select Top-3 layers above 0.04 threshold for Slope-Adaptive + Distance-LOD Height-Blend
int tbIdx0 = 0; int tbIdx1 = -1; int tbIdx2 = -1;
float tbTop0 = 0.0; float tbTop1 = 0.0; float tbTop2 = 0.0;

float tbCandW[5];
int tbCandL[5];
tbCandW[0] = tbW0_grass;     tbCandL[0] = 0;
tbCandW[1] = tbW1_soil;      tbCandL[1] = 1;
tbCandW[2] = tbW2_sandstone; tbCandL[2] = 2;
tbCandW[3] = tbW4_granite;   tbCandL[3] = 4;
tbCandW[4] = tbW7_sand;      tbCandL[4] = 7;

for (int tbCi = 0; tbCi < 5; tbCi++) {
  float tbWi = tbCandW[tbCi];
  if (tbWi <= 0.04) continue;
  int tbLi = tbCandL[tbCi];
  if (tbWi > tbTop0) {
    tbTop2 = tbTop1; tbIdx2 = tbIdx1;
    tbTop1 = tbTop0; tbIdx1 = tbIdx0;
    tbTop0 = tbWi;   tbIdx0 = tbLi;
  } else if (tbWi > tbTop1) {
    tbTop2 = tbTop1; tbIdx2 = tbIdx1;
    tbTop1 = tbWi;   tbIdx1 = tbLi;
  } else if (tbWi > tbTop2) {
    tbTop2 = tbWi;   tbIdx2 = tbLi;
  }
}

if (tbTop0 <= 1e-4) {
  tbIdx0 = 4;
  tbTop0 = 1.0;
} else {
  float tbTopInv = 1.0 / max(tbTop0 + tbTop1 + tbTop2, 1e-5);
  tbTop0 *= tbTopInv;
  tbTop1 *= tbTopInv;
  tbTop2 *= tbTopInv;
}

vec3 tbAlbedo = vec3(0.14, 0.22, 0.09);
float tbRoughness = 0.88;
float tbMicroAO = 1.0;
vec3 tbWorldN = tbGeomN;
float tbWSand = 0.0;
float tbWGrassFinal = 0.0;

if (uHdEnabled > 0.5 && uTexReady > 0.5) {
  vec3 tbTriW = tb_slopeAdaptiveTriWeights(tbGeomN);
  TbHdSample tbS0 = tb_sampleHdLayerLod(uAlbedoArr, uNormalArr, uRhArr, tbIdx0, vTbWorldPos, tbGeomN, tbTriW, tbCamDist, uNormalStrength);

  if (tbIdx1 < 0) {
    tbAlbedo = tbS0.albedo;
    tbRoughness = tbS0.roughness;
    tbMicroAO = tbS0.ao;
    tbWorldN = tbS0.worldNormal;
    tbWSand = (tbIdx0 == 7) ? 1.0 : 0.0;
    tbWGrassFinal = (tbIdx0 == 0) ? 1.0 : 0.0;
  } else {
    TbHdSample tbS1 = tb_sampleHdLayerLod(uAlbedoArr, uNormalArr, uRhArr, tbIdx1, vTbWorldPos, tbGeomN, tbTriW, tbCamDist, uNormalStrength);
    TbHdSample tbS2 = tbS1;
    float tbH2 = 0.0;
    if (tbIdx2 >= 0) {
      tbS2 = tb_sampleHdLayerLod(uAlbedoArr, uNormalArr, uRhArr, tbIdx2, vTbWorldPos, tbGeomN, tbTriW, tbCamDist, uNormalStrength);
      tbH2 = tbS2.height;
    }

    vec3 tbHb = tb_heightBlend3(
      vec3(tbTop0, tbTop1, tbIdx2 >= 0 ? tbTop2 : 0.0),
      vec3(tbS0.height, tbS1.height, tbH2),
      uHeightWeight,
      uHeightBlendDelta
    );

    tbAlbedo = tbS0.albedo * tbHb.x + tbS1.albedo * tbHb.y + tbS2.albedo * tbHb.z;
    tbRoughness = tbS0.roughness * tbHb.x + tbS1.roughness * tbHb.y + tbS2.roughness * tbHb.z;
    tbMicroAO = tbS0.ao * tbHb.x + tbS1.ao * tbHb.y + tbS2.ao * tbHb.z;
    tbWorldN = tb_safeNormalize(tbS0.worldNormal * tbHb.x + tbS1.worldNormal * tbHb.y + tbS2.worldNormal * tbHb.z);

    tbWSand = ((tbIdx0 == 7) ? tbHb.x : 0.0) + ((tbIdx1 == 7) ? tbHb.y : 0.0) + ((tbIdx2 == 7) ? tbHb.z : 0.0);
    tbWGrassFinal = ((tbIdx0 == 0) ? tbHb.x : 0.0) + ((tbIdx1 == 0) ? tbHb.y : 0.0) + ((tbIdx2 == 0) ? tbHb.z : 0.0);
  }
} else {
  // Lightweight linear procedural fallback before 1024px arrays finish decoding
  vec3 tbGrassFb = vec3(0.10, 0.19, 0.065) * (0.86 + 0.28 * tbMacroN);
  vec3 tbSoilFb = vec3(0.24, 0.15, 0.09) * (0.88 + 0.24 * tbMidN);
  vec3 tbRockFb = vec3(0.20, 0.21, 0.22) * (0.84 + 0.30 * tbMidN);
  vec3 tbSandFb = vec3(0.56, 0.44, 0.26) * (0.90 + 0.18 * tbMidN);
  float tbNormSum = max(tbW0_grass + tbW1_soil + tbW2_sandstone + tbW4_granite + tbW7_sand, 1e-4);
  tbAlbedo = (
    tbGrassFb * tbW0_grass +
    tbSoilFb * tbW1_soil +
    tbRockFb * (tbW2_sandstone + tbW4_granite) +
    tbSandFb * tbW7_sand
  ) / tbNormSum;
  tbRoughness = mix(0.86, 0.94, tbW7_sand / tbNormSum);
  tbWSand = tb_clamp01(tbW7_sand / tbNormSum);
  tbWGrassFinal = tb_clamp01(tbW0_grass / tbNormSum);
}

// 4. Subtle seasonal tint on vegetated grass + lawn mowing variation
if (tbWGrassFinal > 0.01) {
  vec3 tbSeasonTint =
    vec3(1.06, 1.12, 0.94) * uSeasonWeights.x +
    vec3(0.95, 1.00, 0.92) * uSeasonWeights.y +
    vec3(1.38, 0.98, 0.56) * uSeasonWeights.z +
    vec3(1.12, 0.96, 0.78) * uSeasonWeights.w;
  float tbSeasonSum = max(uSeasonWeights.x + uSeasonWeights.y + uSeasonWeights.z + uSeasonWeights.w, 1e-4);
  tbAlbedo = mix(tbAlbedo, tbAlbedo * (tbSeasonTint / tbSeasonSum), tbWGrassFinal * 0.72);
}

// 5. Footprint Clipmap seam darkening, wetness (A channel), and contact AO (G channel)
float tbSeamAO = 1.0 - 0.42 * tbSeamRing;
if (tbSeamWet > 0.005) {
  tbAlbedo *= mix(1.0, 0.65, tbSeamWet);
  tbRoughness = max(0.18, tbRoughness - 0.22 * tbSeamWet);
}
if (tbCompaction > 0.01) {
  tbAlbedo *= mix(1.0, 0.86, tbCompaction * 0.6);
  tbRoughness = mix(tbRoughness, clamp(tbRoughness - 0.08, 0.42, 0.88), tbCompaction);
}

// 6. Submerged seabed/lakebed, coastal swash wetness, snow, and rain wetness
float tbWetSwash = 0.0;
#ifdef TB_HAS_ESTATE_ATTRS
tbWetSwash = (1.0 - smoothstep(-0.2, 1.35 + 0.22 * sin(uTime * 0.7 + tbXZ.x * 0.05), tbY)) *
  (1.0 - smoothstep(10.0, 32.0, tbDOcean));
if (tbWetSwash > 0.01) {
  tbAlbedo = mix(tbAlbedo, tbAlbedo * vec3(0.44, 0.42, 0.40), tbWetSwash);
  tbRoughness = mix(tbRoughness, 0.16, tbWetSwash);
  // Wet shoreline swash behaves like wet specular beach, not dry Sahara powder
  tbWSand *= (1.0 - tbWetSwash * 0.92);
}
float tbWSeabed = smoothstep(-2.0, -9.0, tbY) * (1.0 - smoothstep(-5.0, 5.0, tbDOcean));
float tbWLakeBed = smoothstep(4.2, 2.2, tbY) * (1.0 - smoothstep(-2.0, 6.0, tbDLake));
tbAlbedo = mix(tbAlbedo, vec3(0.085, 0.115, 0.110) * (0.85 + 0.3 * tbMidN), tbWSeabed);
tbAlbedo = mix(tbAlbedo, vec3(0.075, 0.132, 0.104) * (0.85 + 0.3 * tbMidN), tbWLakeBed);
#endif

// Dry sand aeolian ripples + 3-layer fine powder micro-grain normal perturbation
vec3 tbSandN = tbWorldN;
float tbSandMicroShadow = 1.0;
float tbSandTroughDepth = 0.0;
if (tbWSand > 0.01) {
  vec4 tbRip = tb_evalRipples(tbXZ, uWindDir, uSandRippleFreq, uSandRippleDepth);
  vec3 tbGrain = tb_dryFineGrain(tbXZ, uSandGlintScale);
  float tbSlopeRad = acos(clamp(tbGeomN.y, 0.0, 1.0));
  float tbSteepSlip = smoothstep(0.32, 0.56, tbSlopeRad);
  float tbRipWeight = (1.0 - tbSteepSlip * 0.85) * tbWSand;
  tbSandN = tb_safeNormalize(
    tbWorldN +
    vec3(-tbRip.x * 0.58 * tbRipWeight, 0.0, -tbRip.y * 0.58 * tbRipWeight) +
    vec3(tbGrain.x * tbWSand, 0.0, tbGrain.y * tbWSand)
  );
  tbWorldN = tb_safeNormalize(mix(tbWorldN, tbSandN, tbWSand));
  tbAlbedo *= mix(1.0, 1.0 + tbGrain.z * 0.065, tbWSand);
  tbRoughness = mix(tbRoughness, max(tbRoughness, 0.94), tbWSand);

  vec3 tbSunN0 = tb_safeNormalize(uSunDir);
  float tbGrazing = smoothstep(0.66, 0.08, tbSunN0.y);
  tbSandTroughDepth = tb_clamp01(-tbRip.z * 0.62 + 0.34);
  tbSandMicroShadow = 1.0 - tbSandTroughDepth * tbGrazing * tbRipWeight * tbRip.w *
    tb_clamp01(uSandRippleDepth) * 0.62 * smoothstep(-0.12, 0.28, dot(tbGeomN, tbSunN0));
}

// Snow blanket + rain wetness
float tbSnowDriver = tb_clamp01(uSnowAmount);
float tbSummitFrost = smoothstep(82.0, 112.0, tbY) *
  smoothstep(0.42, 0.80, tbGeomN.y) *
  smoothstep(0.30, 0.72, tbMidN) *
  (0.32 + 0.68 * max(uSeasonWeights.w, tbSnowDriver));
float tbSnowMask = 0.0;
if (tbSnowDriver > 0.001) {
  float tbSlopeSnow = smoothstep(0.52, 0.86, tbGeomN.y);
  float tbAltBoost = smoothstep(12.0, 78.0, tbY) * 0.32;
  float tbShoreSup = smoothstep(0.8, 3.2, tbY);
  tbSnowMask = smoothstep(0.18, 0.72, tbSnowDriver * (tbSlopeSnow + tbAltBoost) + (tbMidN - 0.48) * 0.34) * tbShoreSup;
}
float tbCombinedSnow = tb_clamp01(max(tbSnowMask, tbSummitFrost));
if (tbCombinedSnow > 0.001) {
  vec3 tbSnowCol = mix(vec3(0.76, 0.83, 0.92), vec3(0.93, 0.96, 1.00), tbMidN);
  tbAlbedo = mix(tbAlbedo, tbSnowCol, tbCombinedSnow);
  tbRoughness = mix(tbRoughness, 0.56, tbCombinedSnow);
  tbWSand *= (1.0 - tbCombinedSnow);
}

float tbRainWet = tb_clamp01(uRainWetness);
if (tbRainWet > 0.001) {
  tbAlbedo *= mix(1.0, 0.58, tbRainWet * (1.0 - tbRockRaw * 0.25));
  float tbFlatPuddle = smoothstep(0.86, 0.98, tbGeomN.y) * smoothstep(0.4, 2.0, tbY);
  float tbPNoise = tb_fbm2(tbXZ * 0.12 + vec2(3.1, -1.9));
  float tbPuddle = smoothstep(0.62 - tbRainWet * 0.28, 0.78 - tbRainWet * 0.22, tbPNoise) * tbFlatPuddle * tbRainWet;
  tbRoughness = mix(tbRoughness, clamp(tbRoughness * 0.44, 0.22, 0.38), tbRainWet);
  tbRoughness = mix(tbRoughness, 0.12, tbPuddle);
  tbWSand *= (1.0 - tbRainWet * 0.85);
}

// Combined terrain macro + micro + footprint seam AO
float tbMacroAO = mix(0.68, 1.0, smoothstep(0.24, 0.90, tbUpness)) * mix(0.84, 1.0, smoothstep(0.18, 0.74, tbMacroN));
float tbTotalAO = clamp(tbMacroAO * mix(0.65, 1.0, tbMicroAO) * tbSeamAO, 0.36, 1.0);

diffuseColor.rgb = tb_clamp01v3(tbAlbedo);
`;

const STANDARD_FRAG_ROUGHNESS = /* glsl */ `
#include <roughnessmap_fragment>
roughnessFactor = clamp(tbRoughness, 0.08, 0.99);
`;

const STANDARD_FRAG_METALNESS = /* glsl */ `
#include <metalnessmap_fragment>
metalnessFactor = 0.0;
`;

const STANDARD_FRAG_NORMAL_MAPS = /* glsl */ `
#include <normal_fragment_maps>
// Transform world-space triplanar normal cleanly into Three.js view-space normal
vec3 tbViewN = tb_safeNormalize((viewMatrix * vec4(tbWorldN, 0.0)).xyz);
normal = tbViewN;
`;

const STANDARD_FRAG_LIGHTS_END = /* glsl */ `
#include <lights_fragment_end>
// Dry-powder Sahara sand matte override: extinguish 96% oily GGX / 95% PMREM specular,
// apply Oren-Nayar powdery diffuse correction, warm burnt-orange bounce, & 3-tier circular glints
if (tbWSand > 0.01) {
  vec3 tbSunL = tb_safeNormalize(uSunDir);
  vec3 tbViewW = tb_safeNormalize(cameraPosition - vTbWorldPos);

  reflectedLight.directSpecular   *= (1.0 - tbWSand * 0.96);
  reflectedLight.indirectSpecular *= (1.0 - tbWSand * 0.95);

  float tbOnVal = tb_orenNayar(tbSandN, tbSunL, tbViewW, uSandRoughness);
  float tbNdlRaw = max(dot(tbSandN, tbSunL), 0.001);
  float tbOnRatio = clamp(tbOnVal / tbNdlRaw, 0.72, 1.38);
  reflectedLight.directDiffuse *= mix(1.0, tbOnRatio * tbSandMicroShadow, tbWSand);

  float tbNdlSand = dot(tbSandN, tbSunL);
  float tbWrapNdl = tb_clamp01((tbNdlSand + 0.46) / 1.46);
  float tbShadowZone = 1.0 - smoothstep(-0.08, 0.34, tbNdlSand);
  vec3 tbSandBounceCol = uSandBounceColor * (0.20 + 0.38 * tbWrapNdl + 0.22 * tbShadowZone) * (1.0 + tbSandTroughDepth * 0.22);

  // Subtle backlit dry-dust grazing sheen only (zero front-lit plastic Fresnel)
  float tbForward = tb_powSafe(max(dot(-tbViewW, tbSunL), 0.0), 3.0);
  float tbGraze = tb_powSafe(1.0 - max(dot(tbSandN, tbViewW), 0.0), 5.0);
  vec3 tbDrySheen = uSandCrestColor * tbGraze * tbForward * smoothstep(-0.04, 0.35, dot(tbGeomN, tbSunL)) * 0.065;

  float tbGlint = tb_quartzGlint(vTbWorldPos, tbSandN, tbSunL, tbViewW, tbCamDist, uSandGlintDensity, uSandGlintScale);
  vec3 tbGlintCol = vec3(1.0, 0.902, 0.690) * tbGlint * 0.92;

  totalEmissiveRadiance += tbWSand * (tbSandBounceCol * 0.45 + tbDrySheen + tbGlintCol);
}
`;

const STANDARD_FRAG_AOMAP = /* glsl */ `
#include <aomap_fragment>
reflectedLight.indirectDiffuse *= tbTotalAO;
#if defined( USE_ENVMAP ) && defined( STANDARD )
  float tbDotNV = tb_clamp01(dot(geometryNormal, geometryViewDir));
  reflectedLight.indirectSpecular *= computeSpecularOcclusion(tbDotNV, tbTotalAO, material.roughness);
#else
  reflectedLight.indirectSpecular *= tbTotalAO;
#endif
`;

/**
 * Enhances a `THREE.MeshStandardMaterial` via `onBeforeCompile` with 1024px HD natural PBR arrays,
 * Slope-Adaptive + Distance-LOD Triplanar Height-Blend, 1024x1024x2 Footprint Clipmap,
 * dry-powder sand 96% GGX/PMREM suppression + Oren-Nayar + glints, and B1 basement culling.
 *
 * Strictly zeroes `map/normalMap/roughnessMap/aoMap` to keep total WebGL2 texture units <= 8/16.
 *
 * @param {THREE.MeshStandardMaterial} material
 * @param {object} [opts]
 * @returns {object} Controller handle (also stored on `material.userData.terrainBiomes`)
 */
export function enhanceStandardTerrainMaterial(material, opts = {}) {
  if (!material || !material.isMaterial) {
    throw new TypeError('[kit-terrain-biomes] enhanceStandardTerrainMaterial requires a THREE.MeshStandardMaterial.');
  }

  // Enforce 4-slot reclamation so total WebGL2 texture unit count stays 6-8 / 16
  material.map = null;
  material.normalMap = null;
  material.roughnessMap = null;
  material.aoMap = null;
  material.metalness = 0.0;

  const hasEstateAttrs = opts.hasEstateAttributes !== false;
  const hasDesertAttr = Boolean(opts.hasDesertAttribute);

  const ownFallbackAlbedo = !opts.albedoArr ? createPlaceholderArray(136, 136, 136, 255, 8) : null;
  const ownFallbackNormal = !opts.normalArr ? createPlaceholderArray(128, 128, 255, 255, 8) : null;
  const ownFallbackRh = !opts.rhArr ? createPlaceholderArray(224, 128, 255, 255, 8) : null;
  const ownFallbackFootprint = !opts.footprintArr ? createFallbackFootprintArrayTexture() : null;

  const basementBoxes = opts.basementBoxes || [
    new THREE.Vector4(99999, 99999, 0, 0),
    new THREE.Vector4(99999, 99999, 0, 0),
    new THREE.Vector4(99999, 99999, 0, 0),
  ];
  const basementMeta = opts.basementMeta || [
    new THREE.Vector4(99999, 99999, 1, 0),
    new THREE.Vector4(99999, 99999, 1, 0),
    new THREE.Vector4(99999, 99999, 1, 0),
  ];

  const uniforms = {
    uAlbedoArr: { value: opts.albedoArr || ownFallbackAlbedo },
    uNormalArr: { value: opts.normalArr || ownFallbackNormal },
    uRhArr: { value: opts.rhArr || ownFallbackRh },
    uFootprintArr: { value: opts.footprintArr || ownFallbackFootprint },

    uTexReady: { value: opts.texReady ? 1.0 : 0.0 },
    uHdEnabled: { value: opts.hdEnabled === false ? 0.0 : 1.0 },
    uHeightBlendDelta: { value: Number.isFinite(opts.heightBlendDelta) ? opts.heightBlendDelta : 0.12 },
    uHeightWeight: { value: Number.isFinite(opts.heightWeight) ? opts.heightWeight : 0.42 },
    uNormalStrength: { value: Number.isFinite(opts.normalStrength) ? opts.normalStrength : 1.0 },

    uFootprintEnabled: { value: opts.footprintEnabled ? 1.0 : 0.0 },
    uFootprintMacroBounds: {
      value: opts.footprintMacroBounds
        ? opts.footprintMacroBounds.clone()
        : new THREE.Vector4(-800, -800, 800, 800),
    },
    uFootprintNearBounds: {
      value: opts.footprintNearBounds
        ? opts.footprintNearBounds.clone()
        : new THREE.Vector4(-80, -80, 80, 80),
    },
    uFootprintBlendWidth: { value: Number.isFinite(opts.footprintBlendWidth) ? opts.footprintBlendWidth : 12.0 },

    uSeasonWeights: { value: opts.seasonWeights ? opts.seasonWeights.clone() : new THREE.Vector4(0, 1, 0, 0) },
    uSnowAmount: { value: Number.isFinite(opts.snowAmount) ? opts.snowAmount : 0.0 },
    uRainWetness: { value: Number.isFinite(opts.rainWetness) ? opts.rainWetness : 0.0 },
    uTime: { value: 0.0 },
    uSunDir: { value: toVec3(opts.sunDir, new THREE.Vector3(0.55, 0.72, 0.42)).normalize() },
    uCameraY: { value: Number.isFinite(opts.cameraY) ? opts.cameraY : 25.0 },
    uBasementClipEnabled: { value: opts.preserveBasementClip === false ? 0.0 : 1.0 },
    uFarmRect: { value: opts.farmRect ? opts.farmRect.clone() : new THREE.Vector4(99999, 99999, 1, 1) },
    uBasementBoxes: { value: basementBoxes },
    uBasementMeta: { value: basementMeta },

    uWindDir: { value: toVec2(opts.windDir, new THREE.Vector2(0.866, 0.5)).normalize() },
    uDesertZoneRect: {
      value: opts.desertZoneRect
        ? opts.desertZoneRect.clone()
        : new THREE.Vector4(0, 0, 0, 0),
    },
    uDesertStrength: { value: Number.isFinite(opts.desertStrength) ? opts.desertStrength : 1.0 },
    uSandRippleFreq: { value: Number.isFinite(opts.sandRippleFreq) ? opts.sandRippleFreq : 4.8 },
    uSandRippleDepth: { value: Number.isFinite(opts.sandRippleDepth) ? opts.sandRippleDepth : 0.75 },
    uSandRoughness: { value: Number.isFinite(opts.sandRoughness) ? opts.sandRoughness : 0.94 },
    uSandGlintDensity: { value: Number.isFinite(opts.sandGlintDensity) ? opts.sandGlintDensity : 0.65 },
    uSandGlintScale: { value: Number.isFinite(opts.sandGlintScale) ? opts.sandGlintScale : 1.0 },
    uSandBounceColor: { value: toColor(opts.sandBounceColor, [0.42, 0.16, 0.055]) },
    uSandCrestColor: { value: toColor(opts.sandCrestColor, [0.96, 0.80, 0.54]) },
  };

  // Allow caller to share pre-existing uniform objects (e.g. terrain.js zero-GC refs)
  if (opts.sharedUniforms && typeof opts.sharedUniforms === 'object') {
    for (const [key, uObj] of Object.entries(opts.sharedUniforms)) {
      if (uObj && typeof uObj === 'object' && 'value' in uObj) {
        uniforms[key] = uObj;
      }
    }
  }

  material.defines = {
    ...(material.defines || {}),
    ...(hasEstateAttrs ? { TB_HAS_ESTATE_ATTRS: 1 } : {}),
    ...(hasDesertAttr ? { TB_HAS_DESERT_ATTR: 1 } : {}),
  };

  const cacheSuffix = `${hasEstateAttrs ? 'E1' : 'E0'}_${hasDesertAttr ? 'D1' : 'D0'}_${opts.cacheKeySuffix || 'v1'}`;
  material.customProgramCacheKey = () => `viz3d_terrain_biomes_std_${cacheSuffix}`;

  const userOnBeforeCompile = typeof opts.onBeforeCompile === 'function' ? opts.onBeforeCompile : null;

  material.onBeforeCompile = (shader, renderer) => {
    for (const [k, v] of Object.entries(uniforms)) {
      shader.uniforms[k] = v;
    }

    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', STANDARD_VERT_PARS)
      .replace('#include <worldpos_vertex>', STANDARD_VERT_WORLDPOS);

    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', STANDARD_FRAG_PARS)
      .replace('#include <map_fragment>', STANDARD_FRAG_MAP)
      .replace('#include <roughnessmap_fragment>', STANDARD_FRAG_ROUGHNESS)
      .replace('#include <metalnessmap_fragment>', STANDARD_FRAG_METALNESS)
      .replace('#include <normal_fragment_maps>', STANDARD_FRAG_NORMAL_MAPS)
      .replace('#include <lights_fragment_end>', STANDARD_FRAG_LIGHTS_END)
      .replace('#include <aomap_fragment>', STANDARD_FRAG_AOMAP);

    if (userOnBeforeCompile) {
      userOnBeforeCompile(shader, renderer);
    }
  };

  material.needsUpdate = true;

  const controller = {
    material,
    uniforms,
    setTextureArrays(arrays) {
      if (!arrays || typeof arrays !== 'object') return controller;
      const alb = arrays.albedoArr || arrays.albedoTex;
      const nrm = arrays.normalArr || arrays.normalTex;
      const rh = arrays.rhArr || arrays.rhTex;
      if (alb) uniforms.uAlbedoArr.value = alb;
      if (nrm) uniforms.uNormalArr.value = nrm;
      if (rh) uniforms.uRhArr.value = rh;
      if (arrays.ready !== undefined) {
        uniforms.uTexReady.value = arrays.ready ? 1.0 : 0.0;
      } else if (alb && nrm && rh) {
        uniforms.uTexReady.value = 1.0;
      }
      return controller;
    },
    setFootprintClipmap(clipmapOrTex, macroBounds, nearBounds, blendWidth) {
      if (clipmapOrTex && typeof clipmapOrTex.getUniforms === 'function') {
        const fpU = clipmapOrTex.getUniforms();
        if (fpU.uFootprintArr) uniforms.uFootprintArr.value = fpU.uFootprintArr.value;
        if (fpU.uFootprintMacroBounds) uniforms.uFootprintMacroBounds.value = fpU.uFootprintMacroBounds.value;
        if (fpU.uFootprintNearBounds) uniforms.uFootprintNearBounds.value = fpU.uFootprintNearBounds.value;
        if (fpU.uFootprintBlendWidth) uniforms.uFootprintBlendWidth.value = fpU.uFootprintBlendWidth.value;
        uniforms.uFootprintEnabled.value = 1.0;
        return controller;
      }
      if (clipmapOrTex) {
        uniforms.uFootprintArr.value = clipmapOrTex;
        uniforms.uFootprintEnabled.value = 1.0;
      } else if (clipmapOrTex === null) {
        uniforms.uFootprintEnabled.value = 0.0;
      }
      if (macroBounds) {
        if (macroBounds.isVector4) uniforms.uFootprintMacroBounds.value.copy(macroBounds);
        else if (Array.isArray(macroBounds) && macroBounds.length >= 4) {
          uniforms.uFootprintMacroBounds.value.set(macroBounds[0], macroBounds[1], macroBounds[2], macroBounds[3]);
        }
      }
      if (nearBounds) {
        if (nearBounds.isVector4) uniforms.uFootprintNearBounds.value.copy(nearBounds);
        else if (Array.isArray(nearBounds) && nearBounds.length >= 4) {
          uniforms.uFootprintNearBounds.value.set(nearBounds[0], nearBounds[1], nearBounds[2], nearBounds[3]);
        }
      }
      if (Number.isFinite(blendWidth)) {
        uniforms.uFootprintBlendWidth.value = Math.max(0.5, blendWidth);
      }
      return controller;
    },
    setSunDir(dir) {
      const v = toVec3(dir, uniforms.uSunDir.value);
      if (v.lengthSq() > 1e-8) uniforms.uSunDir.value.copy(v.normalize());
      return controller;
    },
    setWindDir(dir) {
      const v = toVec2(dir, uniforms.uWindDir.value);
      if (v.lengthSq() > 1e-8) uniforms.uWindDir.value.copy(v.normalize());
      return controller;
    },
    setCameraY(camY) {
      if (Number.isFinite(camY)) uniforms.uCameraY.value = camY;
      return controller;
    },
    setDesertZone(cx, cz, halfW, halfD, strength = 1.0) {
      uniforms.uDesertZoneRect.value.set(cx, cz, halfW, halfD);
      uniforms.uDesertStrength.value = Math.max(0, Math.min(1, strength));
      return controller;
    },
    disposeFallbacks() {
      if (ownFallbackAlbedo) ownFallbackAlbedo.dispose();
      if (ownFallbackNormal) ownFallbackNormal.dispose();
      if (ownFallbackRh) ownFallbackRh.dispose();
      if (ownFallbackFootprint) ownFallbackFootprint.dispose();
    },
  };

  material.userData = material.userData || {};
  material.userData.terrainBiomes = controller;
  return controller;
}

/* ========================================================================== *
 * 4. Shell A: createStratifiedTerrainShaderMaterial(opts)
 *    - WebGL2 GLSL 300 es (`glslVersion: THREE.GLSL3`)
 *    - Real manifold attributes:
 *        aStrata = [dSoil, dRegolith, vegMask, compaction]
 *        aGeom   = [h0, geomSlopeDeg, curvature, flow]
 *    - 6 diagnostic views + X/Z cross-section + brush ring + Footprint Clipmap
 *    - Unified Linear output + Three.js single ACES tone mapping & sRGB encode
 * ========================================================================== */

const STRATIFIED_VERT_SHADER = /* glsl */ `
precision highp float;

in vec4 aStrata; // x=dSoil, y=dRegolith, z=vegMask, w=compaction
in vec4 aGeom;   // x=h0, y=geomSlopeDeg, z=curvature, w=flow
#ifdef TB_HAS_DESERT_ATTR
in float aDesertWeight;
out float vTbDesertW;
#endif

out vec3 vTbWorldPos;
out vec3 vTbWorldNormal;
out vec4 vTbStrata;
out vec4 vTbGeom;
out float vTbCamDist;

void main() {
  vTbStrata = aStrata;
  vTbGeom = aGeom;
  #ifdef TB_HAS_DESERT_ATTR
  vTbDesertW = aDesertWeight;
  #endif

  vec4 worldPosition = modelMatrix * vec4(position, 1.0);
  vTbWorldPos = worldPosition.xyz;
  vTbWorldNormal = normalize(mat3(modelMatrix) * normal);

  vec4 mvPosition = viewMatrix * worldPosition;
  vTbCamDist = length(mvPosition.xyz);

  gl_Position = projectionMatrix * mvPosition;
}
`;

const STRATIFIED_FRAG_SHADER = /* glsl */ `
precision highp float;
precision highp sampler2DArray;

layout(location = 0) out highp vec4 pc_fragColor;
#define gl_FragColor pc_fragColor

uniform float uTime;
uniform vec3 uSunDir;
uniform vec2 uWindDir;
uniform int uViewMode;
uniform int uClipAxis;
uniform float uClipCoord;
uniform vec3 uBrushPos;
uniform float uBrushRadius;
uniform float uBrushActive;
uniform int uToolType;
uniform vec3 uFogColor;
uniform float uFogDensity;
uniform float uMaxHeight;

uniform sampler2DArray uAlbedoArr;
uniform sampler2DArray uNormalArr;
uniform sampler2DArray uRhArr;
uniform sampler2DArray uFootprintArr;

uniform float uTexReady;
uniform float uHdEnabled;
uniform float uHeightBlendDelta;
uniform float uHeightWeight;
uniform float uNormalStrength;

uniform float uFootprintEnabled;
uniform vec4 uFootprintMacroBounds;
uniform vec4 uFootprintNearBounds;
uniform float uFootprintBlendWidth;

uniform float uSandRoughness;
uniform float uSandGlintDensity;
uniform float uSandGlintScale;
uniform float uSandRippleFreq;
uniform float uSandRippleDepth;
uniform vec3 uSandBounceColor;

in vec3 vTbWorldPos;
in vec3 vTbWorldNormal;
in vec4 vTbStrata;
in vec4 vTbGeom;
in float vTbCamDist;
#ifdef TB_HAS_DESERT_ATTR
in float vTbDesertW;
#endif

${TERRAIN_HD_GLSL_HELPERS}
${TERRAIN_SAND_MATTE_GLSL}

float tb_contourLine(float val, float spacing, float widthPx) {
  float scaled = val / max(spacing, 0.001);
  float fw = max(fwidth(scaled), 0.0005);
  float dist = abs(fract(scaled - 0.5) - 0.5) / fw;
  return 1.0 - smoothstep(widthPx * 0.5, widthPx * 1.4, dist);
}

vec3 tb_heatSlope(float deg) {
  vec3 c0 = vec3(0.025, 0.16, 0.055);
  vec3 c1 = vec3(0.14, 0.44, 0.065);
  vec3 c2 = vec3(0.84, 0.54, 0.055);
  vec3 c3 = vec3(0.84, 0.14, 0.02);
  vec3 c4 = vec3(0.56, 0.018, 0.032);

  if (deg < 16.0) return mix(c0, c1, tb_clamp01(deg / 16.0));
  if (deg < 28.0) return mix(c1, c2, tb_clamp01((deg - 16.0) / 12.0));
  if (deg < 38.0) return mix(c2, c3, tb_clamp01((deg - 28.0) / 10.0));
  return mix(c3, c4, tb_clamp01((deg - 38.0) / 12.0));
}

vec3 tb_heatCurvature(float k) {
  float t = clamp(k * 2.2, -1.0, 1.0);
  vec3 ridgeCyan = vec3(0.015, 0.56, 0.90);
  vec3 ridgeBlue = vec3(0.04, 0.22, 0.68);
  vec3 neutral = vec3(0.54, 0.60, 0.64);
  vec3 valleyOrange = vec3(0.86, 0.24, 0.03);
  vec3 valleyDeep = vec3(0.42, 0.03, 0.012);

  if (t < 0.0) {
    float a = -t;
    return a < 0.45 ? mix(neutral, ridgeBlue, a / 0.45) : mix(ridgeBlue, ridgeCyan, (a - 0.45) / 0.55);
  }
  return t < 0.45 ? mix(neutral, valleyOrange, t / 0.45) : mix(valleyOrange, valleyDeep, (t - 0.45) / 0.55);
}

vec3 tb_heatSoilDepth(float dSoil) {
  vec3 bareRock = vec3(0.10, 0.13, 0.17);
  vec3 thinSand = vec3(0.70, 0.58, 0.28);
  vec3 midOchre = vec3(0.58, 0.22, 0.04);
  vec3 deepAmber = vec3(0.14, 0.03, 0.008);

  if (dSoil < 0.08) return bareRock;
  if (dSoil < 0.65) return mix(bareRock, thinSand, tb_clamp01((dSoil - 0.08) / 0.57));
  if (dSoil < 2.10) return mix(thinSand, midOchre, tb_clamp01((dSoil - 0.65) / 1.45));
  return mix(midOchre, deepAmber, tb_clamp01((dSoil - 2.10) / 2.40));
}

vec3 tb_applyBrushRingLinear(vec3 baseCol, vec3 wp) {
  if (uBrushActive < 0.5 || uBrushRadius <= 0.05) {
    return baseCol;
  }
  vec2 delta = wp.xz - uBrushPos.xz;
  float dist = length(delta);
  if (dist > uBrushRadius * 1.18) {
    return baseCol;
  }

  vec3 ringCol = vec3(1.15, 0.30, 0.03);
  if (uToolType == 1) ringCol = vec3(0.06, 0.85, 0.22);
  else if (uToolType == 2) ringCol = vec3(1.15, 0.07, 0.10);
  else if (uToolType == 3) ringCol = vec3(0.08, 0.38, 1.15);
  else if (uToolType == 4) ringCol = vec3(0.54, 0.14, 1.15);

  float edgeWidth = max(0.18, uBrushRadius * 0.045);
  float outerRing = 1.0 - smoothstep(edgeWidth * 0.35, edgeWidth, abs(dist - uBrushRadius));
  float angle = atan(delta.y, delta.x);
  float dash = smoothstep(0.15, 0.35, sin(angle * 16.0 - uTime * 3.2));
  float innerRing = (1.0 - smoothstep(edgeWidth * 0.25, edgeWidth * 0.72, abs(dist - uBrushRadius * 0.62))) * dash * 0.55;
  float insideGlow = (1.0 - smoothstep(0.0, uBrushRadius, dist)) * 0.14;
  float centerDot = 1.0 - smoothstep(0.14, 0.30, dist);
  float pulse = 0.85 + 0.15 * sin(uTime * 5.0);

  float overlay = tb_clamp01(outerRing * 0.90 * pulse + innerRing + insideGlow + centerDot * 0.70);
  return mix(baseCol, ringCol, overlay);
}

void main() {
  if (uClipAxis == 1 && vTbWorldPos.x > uClipCoord) discard;
  if (uClipAxis == 2 && vTbWorldPos.z > uClipCoord) discard;

  vec3 geomN = tb_safeNormalize(vTbWorldNormal);
  if (!gl_FrontFacing) {
    geomN = -geomN;
  }

  // Exact real manifold vertex attributes:
  // aStrata = [dSoil, dRegolith, vegMask, compaction]
  // aGeom   = [h0, geomSlopeDeg, curvature, flow]
  float dSoil = max(vTbStrata.x, 0.0);
  float dRegolith = max(vTbStrata.y, 0.0);
  float vegMask = tb_clamp01(vTbStrata.z);
  float compaction = tb_clamp01(vTbStrata.w);

  float h0 = vTbGeom.x;
  float geomSlopeDeg = vTbGeom.y;
  float curvature = vTbGeom.z;
  float flow = max(vTbGeom.w, 0.0);

  float liveSlopeDeg = degrees(acos(tb_clamp01(geomN.y)));
  float effSlopeDeg = max(geomSlopeDeg * 0.72, liveSlopeDeg);
  float hNorm = tb_clamp01(vTbWorldPos.y / max(uMaxHeight, 10.0));

  vec3 sunDir = tb_safeNormalize(uSunDir);
  vec3 viewDir = tb_safeNormalize(cameraPosition - vTbWorldPos);
  vec3 halfDir = tb_safeNormalize(sunDir + viewDir);

  float valleyAO = tb_clamp01(1.0 - smoothstep(0.02, 0.35, curvature) * 0.24 - smoothstep(1.2, 6.0, flow) * 0.14);
  valleyAO *= mix(0.86, 1.0, tb_clamp01(geomN.y * 0.75 + 0.25));

  vec3 finalLinear = vec3(0.0);

  if (uViewMode == 0) {
    // === Mode 0: Realistic 1024px HD Stratified Slope-Adaptive Triplanar + Height-Blend ===
    vec4 fp = tb_sampleFootprintClipmap(
      uFootprintArr,
      vTbWorldPos.xz,
      uFootprintMacroBounds,
      uFootprintNearBounds,
      uFootprintBlendWidth,
      uFootprintEnabled
    );
    float fpErase = tb_clamp01(fp.r);
    float fpSeam = tb_clamp01(fp.g);
    float fpCompact = tb_clamp01(fp.b);
    float fpWet = tb_clamp01(fp.a);

    float edgeNoise = (tb_noise2(vTbWorldPos.xz * 0.35) - 0.5) * 0.14;
    float totalCover = dSoil + dRegolith;

    float wReg = smoothstep(0.03, 0.18, dRegolith + edgeNoise * 0.45) * smoothstep(56.0, 38.0, effSlopeDeg);
    float soilCliffLimit = mix(43.0, 74.0, smoothstep(0.10, 0.45, dSoil) * (1.0 - vegMask * 0.65));
    float wSoil = smoothstep(0.04, 0.19, dSoil + edgeNoise * 0.5) *
      smoothstep(soilCliffLimit + 6.0, soilCliffLimit - 6.0, effSlopeDeg);
    float wVeg = smoothstep(0.18, 0.52, vegMask + edgeNoise * 0.55) *
      smoothstep(42.0, 29.0, effSlopeDeg) *
      smoothstep(0.11, 0.28, dSoil + edgeNoise * 0.35);

    // Apply Footprint Clipmap: R clears grass turf into exposed soil & crushed granite ring
    float clearedVeg = wVeg * fpErase;
    wVeg = max(wVeg - clearedVeg, 0.0);
    wSoil = tb_clamp01(wSoil + clearedVeg * 0.65 + fpSeam * 0.45);
    wReg = tb_clamp01(wReg + clearedVeg * 0.35 + fpSeam * 0.55 + fpCompact * 0.40);

    float pureBedrock = 1.0 - smoothstep(0.02, 0.09, totalCover);
    float wGranite = tb_clamp01(max(1.0 - max(wVeg, max(wSoil, wReg)), pureBedrock) + fpSeam * 0.25);

    float wSand = 0.0;
    #ifdef TB_HAS_DESERT_ATTR
    wSand = tb_clamp01(vTbDesertW);
    #endif

    // Map strata to 1024px HD layers: 0=grass, 1=soil, 2=sandstone(regolith), 4=granite(bedrock), 7=sand
    float candW[5];
    int candL[5];
    candW[0] = wVeg * (1.0 - wSand * 0.9);
    candL[0] = 0;
    candW[1] = wSoil * (1.0 - wVeg * 0.8) * (1.0 - wSand * 0.9);
    candL[1] = 1;
    candW[2] = wReg * (1.0 - wVeg * 0.85) * (1.0 - wSoil * 0.65) * (1.0 - wSand * 0.9);
    candL[2] = 2;
    candW[3] = wGranite * (1.0 - wSand * 0.9);
    candL[3] = 4;
    candW[4] = wSand;
    candL[4] = 7;

    int idx0 = 4; int idx1 = -1; int idx2 = -1;
    float tw0 = 0.0; float tw1 = 0.0; float tw2 = 0.0;
    for (int i = 0; i < 5; i++) {
      float wi = candW[i];
      if (wi <= 0.04) continue;
      if (wi > tw0) {
        tw2 = tw1; idx2 = idx1;
        tw1 = tw0; idx1 = idx0;
        tw0 = wi;  idx0 = candL[i];
      } else if (wi > tw1) {
        tw2 = tw1; idx2 = idx1;
        tw1 = wi;  idx1 = candL[i];
      } else if (wi > tw2) {
        tw2 = wi;  idx2 = candL[i];
      }
    }
    if (tw0 <= 1e-4) {
      idx0 = 4;
      tw0 = 1.0;
    } else {
      float invT = 1.0 / max(tw0 + tw1 + tw2, 1e-5);
      tw0 *= invT;
      tw1 *= invT;
      tw2 *= invT;
    }

    vec3 albedo = vec3(0.22);
    float roughness = 0.86;
    float microAO = 1.0;
    vec3 shadeN = geomN;
    float wVegFinal = 0.0;
    float wSandFinal = 0.0;

    if (uHdEnabled > 0.5 && uTexReady > 0.5) {
      vec3 triW = tb_slopeAdaptiveTriWeights(geomN);
      TbHdSample s0 = tb_sampleHdLayerLod(uAlbedoArr, uNormalArr, uRhArr, idx0, vTbWorldPos, geomN, triW, vTbCamDist, uNormalStrength);

      if (idx1 < 0) {
        albedo = s0.albedo;
        roughness = s0.roughness;
        microAO = s0.ao;
        shadeN = s0.worldNormal;
        wVegFinal = (idx0 == 0) ? 1.0 : 0.0;
        wSandFinal = (idx0 == 7) ? 1.0 : 0.0;
      } else {
        TbHdSample s1 = tb_sampleHdLayerLod(uAlbedoArr, uNormalArr, uRhArr, idx1, vTbWorldPos, geomN, triW, vTbCamDist, uNormalStrength);
        TbHdSample s2 = s1;
        float h2 = 0.0;
        if (idx2 >= 0) {
          s2 = tb_sampleHdLayerLod(uAlbedoArr, uNormalArr, uRhArr, idx2, vTbWorldPos, geomN, triW, vTbCamDist, uNormalStrength);
          h2 = s2.height;
        }
        vec3 hb = tb_heightBlend3(
          vec3(tw0, tw1, idx2 >= 0 ? tw2 : 0.0),
          vec3(s0.height, s1.height, h2),
          uHeightWeight,
          uHeightBlendDelta
        );
        albedo = s0.albedo * hb.x + s1.albedo * hb.y + s2.albedo * hb.z;
        roughness = s0.roughness * hb.x + s1.roughness * hb.y + s2.roughness * hb.z;
        microAO = s0.ao * hb.x + s1.ao * hb.y + s2.ao * hb.z;
        shadeN = tb_safeNormalize(s0.worldNormal * hb.x + s1.worldNormal * hb.y + s2.worldNormal * hb.z);
        wVegFinal = ((idx0 == 0) ? hb.x : 0.0) + ((idx1 == 0) ? hb.y : 0.0) + ((idx2 == 0) ? hb.z : 0.0);
        wSandFinal = ((idx0 == 7) ? hb.x : 0.0) + ((idx1 == 7) ? hb.y : 0.0) + ((idx2 == 7) ? hb.z : 0.0);
      }
    } else {
      // Linear procedural fallback while 1024px arrays decode
      float macroVar = tb_fbm2(vTbWorldPos.xz * 0.04);
      vec3 cRock = vec3(0.14, 0.16, 0.18) * (0.85 + 0.30 * macroVar);
      vec3 cReg = vec3(0.24, 0.20, 0.13) * (0.86 + 0.28 * macroVar);
      vec3 cSoil = vec3(0.19, 0.08, 0.035) * (0.86 + 0.28 * macroVar);
      vec3 cVeg = mix(vec3(0.04, 0.13, 0.045), vec3(0.15, 0.24, 0.04), smoothstep(0.25, 0.78, hNorm));
      vec3 cSand = vec3(0.55, 0.40, 0.21);
      float sSum = max(candW[0] + candW[1] + candW[2] + candW[3] + candW[4], 1e-4);
      albedo = (cVeg * candW[0] + cSoil * candW[1] + cReg * candW[2] + cRock * candW[3] + cSand * candW[4]) / sSum;
      wVegFinal = candW[0] / sSum;
      wSandFinal = candW[4] / sSum;
    }

    // Ecological ridge-vs-valley tint on meadow grass + compaction darkening on soil
    if (wVegFinal > 0.01) {
      float ridgeTint = tb_clamp01(smoothstep(0.08, -0.25, curvature) * 0.6 + smoothstep(0.28, 0.78, hNorm) * 0.5);
      albedo *= mix(vec3(1.0), mix(vec3(0.82, 0.96, 0.88), vec3(1.18, 1.12, 0.78), ridgeTint), wVegFinal * 0.55);
    }
    float totalComp = tb_clamp01(max(compaction, fpCompact));
    albedo *= mix(1.0, 0.72, totalComp * (1.0 - wVegFinal));
    roughness = mix(roughness, clamp(roughness - 0.12, 0.40, 0.88), totalComp);

    // Footprint Clipmap seam AO & wetness
    float seamAO = 1.0 - 0.42 * fpSeam;
    albedo *= mix(1.0, 0.65, fpWet);
    roughness = max(0.18, roughness - 0.22 * fpWet);

    // Optional dry sand matte ripples & glints
    vec3 sandExtra = vec3(0.0);
    if (wSandFinal > 0.01) {
      vec4 rip = tb_evalRipples(vTbWorldPos.xz, uWindDir, uSandRippleFreq, uSandRippleDepth);
      vec3 grain = tb_dryFineGrain(vTbWorldPos.xz, uSandGlintScale);
      shadeN = tb_safeNormalize(shadeN + vec3(-rip.x * 0.58 + grain.x, 0.0, -rip.y * 0.58 + grain.y) * wSandFinal);
      albedo *= mix(1.0, 1.0 + grain.z * 0.065, wSandFinal);
      float glint = tb_quartzGlint(vTbWorldPos, shadeN, sunDir, viewDir, vTbCamDist, uSandGlintDensity, uSandGlintScale);
      float wrapS = tb_clamp01((dot(shadeN, sunDir) + 0.46) / 1.46);
      sandExtra = wSandFinal * (uSandBounceColor * (0.24 + 0.36 * wrapS) + vec3(1.0, 0.902, 0.690) * glint * 0.92);
    }

    float combinedAO = clamp(valleyAO * mix(0.68, 1.0, microAO) * seamAO, 0.34, 1.0);
    float ndl = max(dot(shadeN, sunDir), 0.0);
    float wrapDiff = tb_clamp01((dot(shadeN, sunDir) + 0.22) / 1.22);
    float orenDiff = tb_orenNayar(shadeN, sunDir, viewDir, uSandRoughness);
    float diffTerm = mix(mix(ndl, wrapDiff, wVegFinal * 0.35), orenDiff, wSandFinal);

    float hemi = shadeN.y * 0.5 + 0.5;
    vec3 sunCol = vec3(1.65, 1.56, 1.38);
    vec3 skyAmb = vec3(0.24, 0.42, 0.58);
    vec3 groundAmb = vec3(0.09, 0.12, 0.08);
    vec3 ambient = mix(groundAmb, skyAmb, hemi) * combinedAO;

    float ndh = max(dot(shadeN, halfDir), 0.0);
    float specPower = mix(18.0, 64.0, 1.0 - roughness);
    float specStrength = (1.0 - roughness) * 0.28 * (1.0 - wSandFinal * 0.96);
    float spec = tb_powSafe(ndh, specPower) * specStrength * ndl;

    float ridgeRim = tb_powSafe(1.0 - max(dot(shadeN, viewDir), 0.0), 3.0) * wVegFinal * ndl;
    vec3 grassRim = vec3(0.14, 0.22, 0.05) * ridgeRim * 0.42;

    finalLinear = albedo * (ambient + sunCol * diffTerm) + vec3(spec) * sunCol + grassRim + sandExtra;

    // South China humid coastal aerial perspective (Linear space)
    float distFog = 1.0 - exp(-tb_powSafe(vTbCamDist * uFogDensity, 1.38));
    float heightAtten = mix(1.0, 0.58, smoothstep(0.15, 0.92, hNorm));
    float fogFactor = tb_clamp01(distFog * heightAtten * 0.86);
    float sunGlow = tb_powSafe(max(dot(tb_safeNormalize(vTbWorldPos - cameraPosition), sunDir), 0.0), 6.0);
    vec3 aerialCol = mix(uFogColor, vec3(0.76, 0.84, 0.90), sunGlow * 0.28);
    finalLinear = mix(finalLinear, aerialCol, fogFactor);
  } else if (uViewMode == 1) {
    // === Mode 1: Pure Smooth Base Manifold M0 Inspection ===
    float h0Norm = tb_clamp01(h0 / max(uMaxHeight, 10.0));
    vec3 baseClay = mix(vec3(0.10, 0.15, 0.21), vec3(0.52, 0.62, 0.72), h0Norm);
    float ndl = max(dot(geomN, sunDir), 0.0);
    float hemi = geomN.y * 0.5 + 0.5;
    vec3 lit = baseClay * (mix(vec3(0.16, 0.20, 0.26), vec3(0.42, 0.50, 0.60), hemi) + vec3(0.95, 0.96, 1.0) * ndl);
    float minorLine = tb_contourLine(h0, 6.0, 1.0);
    float majorLine = tb_contourLine(h0, 30.0, 1.8);
    lit = mix(lit, vec3(0.02, 0.08, 0.14), minorLine * 0.32);
    lit = mix(lit, vec3(0.008, 0.04, 0.08), majorLine * 0.70);
    finalLinear = lit;
  } else if (uViewMode == 2) {
    // === Mode 2: Slope Angle Heatmap ===
    vec3 heat = tb_heatSlope(effSlopeDeg);
    float ndl = 0.52 + 0.48 * max(dot(geomN, sunDir), 0.0);
    float cliffLine = tb_contourLine(effSlopeDeg, 38.0, 1.6) * step(35.0, effSlopeDeg) * step(effSlopeDeg, 41.0);
    finalLinear = mix(heat * ndl, vec3(1.0, 0.95, 0.80), cliffLine * 0.68);
  } else if (uViewMode == 3) {
    // === Mode 3: Mean Curvature Heatmap ===
    vec3 heat = tb_heatCurvature(curvature);
    float ndl = 0.55 + 0.45 * max(dot(geomN, sunDir), 0.0);
    float zeroLine = tb_contourLine(curvature + 0.5, 0.5, 1.1) * (1.0 - smoothstep(0.0, 0.03, abs(curvature)));
    finalLinear = mix(heat * ndl, vec3(0.06, 0.08, 0.10), zeroLine * 0.45);
  } else if (uViewMode == 4) {
    // === Mode 4: Soil Depth Heatmap ===
    vec3 heat = tb_heatSoilDepth(dSoil);
    float ndl = 0.54 + 0.46 * max(dot(geomN, sunDir), 0.0);
    float depthIso = tb_contourLine(dSoil, 0.5, 1.1);
    finalLinear = mix(heat * ndl, vec3(0.90, 0.90, 0.85), depthIso * 0.24);
  } else {
    // === Mode 5: Clear 4-Layer Geological Strata Classification ===
    vec3 cRock = vec3(0.08, 0.12, 0.18);
    vec3 cReg = vec3(0.54, 0.34, 0.06);
    vec3 cSoil = vec3(0.42, 0.07, 0.02);
    vec3 cVeg = vec3(0.03, 0.36, 0.08);
    vec3 tag = cRock;
    if (dRegolith > 0.06 && effSlopeDeg < 46.0) tag = cReg;
    if (dSoil > 0.10 && effSlopeDeg < 58.0) tag = cSoil;
    if (vegMask > 0.32 && dSoil > 0.15 && effSlopeDeg < 40.0) tag = cVeg;
    float ndl = 0.52 + 0.48 * max(dot(geomN, sunDir), 0.0);
    finalLinear = tag * ndl * valleyAO;
  }

  finalLinear = tb_applyBrushRingLinear(finalLinear, vTbWorldPos);

  // Unified Linear output -> Three.js single ACESFilmicToneMapping + output color space
  pc_fragColor = vec4(max(finalLinear, vec3(0.0)), 1.0);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}
`;

/**
 * Creates the standalone WebGL2 GLSL 300 es Stratified Manifold Terrain ShaderMaterial
 * for the Wutongshan / manifold geological workbench.
 *
 * Consumes exact vertex attributes:
 * - `aStrata = [dSoil, dRegolith, vegMask, compaction]`
 * - `aGeom   = [h0, geomSlopeDeg, curvature, flow]`
 *
 * @param {object} [opts]
 * @returns {THREE.ShaderMaterial}
 */
export function createStratifiedTerrainShaderMaterial(opts = {}) {
  const sunDir = toVec3(opts.sunDir, new THREE.Vector3(0.55, 0.72, 0.42)).normalize();
  const windDir = toVec2(opts.windDir, new THREE.Vector2(0.866, 0.5)).normalize();
  const fogColor = toColor(opts.fogColor, [0.16, 0.34, 0.52]);

  const ownFallbackAlbedo = !opts.albedoArr ? createPlaceholderArray(136, 136, 136, 255, 8) : null;
  const ownFallbackNormal = !opts.normalArr ? createPlaceholderArray(128, 128, 255, 255, 8) : null;
  const ownFallbackRh = !opts.rhArr ? createPlaceholderArray(224, 128, 255, 255, 8) : null;
  const ownFallbackFootprint = !opts.footprintArr ? createFallbackFootprintArrayTexture() : null;

  const uniforms = {
    uTime: { value: 0.0 },
    uSunDir: { value: sunDir },
    uWindDir: { value: windDir },
    uViewMode: { value: resolveDiagnosticMode(opts.viewMode ?? 'realistic') },
    uClipAxis: { value: resolveClipAxis(opts.clipAxis ?? 0) },
    uClipCoord: { value: Number.isFinite(opts.clipCoord) ? opts.clipCoord : 9999.0 },
    uBrushPos: { value: new THREE.Vector3(0, 0, 0) },
    uBrushRadius: { value: 0.0 },
    uBrushActive: { value: 0.0 },
    uToolType: { value: 0 },
    uFogColor: { value: fogColor },
    uFogDensity: { value: Number.isFinite(opts.fogDensity) ? opts.fogDensity : 0.00105 },
    uMaxHeight: { value: Number.isFinite(opts.maxHeight) ? opts.maxHeight : 130.0 },

    uAlbedoArr: { value: opts.albedoArr || ownFallbackAlbedo },
    uNormalArr: { value: opts.normalArr || ownFallbackNormal },
    uRhArr: { value: opts.rhArr || ownFallbackRh },
    uFootprintArr: { value: opts.footprintArr || ownFallbackFootprint },

    uTexReady: { value: opts.texReady ? 1.0 : 0.0 },
    uHdEnabled: { value: opts.hdEnabled === false ? 0.0 : 1.0 },
    uHeightBlendDelta: { value: Number.isFinite(opts.heightBlendDelta) ? opts.heightBlendDelta : 0.12 },
    uHeightWeight: { value: Number.isFinite(opts.heightWeight) ? opts.heightWeight : 0.42 },
    uNormalStrength: { value: Number.isFinite(opts.normalStrength) ? opts.normalStrength : 1.0 },

    uFootprintEnabled: { value: opts.footprintEnabled ? 1.0 : 0.0 },
    uFootprintMacroBounds: {
      value: opts.footprintMacroBounds
        ? opts.footprintMacroBounds.clone()
        : new THREE.Vector4(-256, -256, 256, 256),
    },
    uFootprintNearBounds: {
      value: opts.footprintNearBounds
        ? opts.footprintNearBounds.clone()
        : new THREE.Vector4(-80, -80, 80, 80),
    },
    uFootprintBlendWidth: { value: Number.isFinite(opts.footprintBlendWidth) ? opts.footprintBlendWidth : 12.0 },

    uSandRoughness: { value: Number.isFinite(opts.sandRoughness) ? opts.sandRoughness : 0.94 },
    uSandGlintDensity: { value: Number.isFinite(opts.sandGlintDensity) ? opts.sandGlintDensity : 0.65 },
    uSandGlintScale: { value: Number.isFinite(opts.sandGlintScale) ? opts.sandGlintScale : 1.0 },
    uSandRippleFreq: { value: Number.isFinite(opts.sandRippleFreq) ? opts.sandRippleFreq : 4.8 },
    uSandRippleDepth: { value: Number.isFinite(opts.sandRippleDepth) ? opts.sandRippleDepth : 0.75 },
    uSandBounceColor: { value: toColor(opts.sandBounceColor, [0.42, 0.16, 0.055]) },
  };

  const defines = opts.hasDesertAttribute ? { TB_HAS_DESERT_ATTR: 1 } : {};

  const material = new THREE.ShaderMaterial({
    name: opts.name || 'Viz3D_StratifiedTerrainGLSL3',
    glslVersion: THREE.GLSL3,
    uniforms,
    defines,
    vertexShader: STRATIFIED_VERT_SHADER,
    fragmentShader: STRATIFIED_FRAG_SHADER,
    side: opts.doubleSide === false ? THREE.FrontSide : THREE.DoubleSide,
    toneMapped: true,
  });

  material.setViewMode = function setViewMode(mode) {
    uniforms.uViewMode.value = resolveDiagnosticMode(mode);
    return material;
  };

  material.setClipPlane = function setClipPlane(axis, coord) {
    const resolvedAxis = resolveClipAxis(axis);
    uniforms.uClipAxis.value = resolvedAxis;
    if (Number.isFinite(coord)) {
      uniforms.uClipCoord.value = coord;
    } else if (resolvedAxis === 0) {
      uniforms.uClipCoord.value = 9999.0;
    }
    return material;
  };

  material.setSunDir = function setSunDir(vec3) {
    const dir = toVec3(vec3, uniforms.uSunDir.value);
    if (dir.lengthSq() > 1e-8) {
      uniforms.uSunDir.value.copy(dir.normalize());
    }
    return material;
  };

  material.setWindDir = function setWindDir(vec2) {
    const dir = toVec2(vec2, uniforms.uWindDir.value);
    if (dir.lengthSq() > 1e-8) {
      uniforms.uWindDir.value.copy(dir.normalize());
    }
    return material;
  };

  material.setBrushCursor = function setBrushCursor(pos, radius, active, toolType) {
    if (pos) {
      uniforms.uBrushPos.value.copy(toVec3(pos, uniforms.uBrushPos.value));
    }
    if (Number.isFinite(radius)) {
      uniforms.uBrushRadius.value = Math.max(0.0, radius);
    }
    if (active !== undefined) {
      uniforms.uBrushActive.value = active ? 1.0 : 0.0;
    }
    if (toolType !== undefined) {
      uniforms.uToolType.value = resolveToolType(toolType);
    }
    return material;
  };

  material.setTextureArrays = function setTextureArrays(arrays) {
    if (!arrays || typeof arrays !== 'object') return material;
    const alb = arrays.albedoArr || arrays.albedoTex;
    const nrm = arrays.normalArr || arrays.normalTex;
    const rh = arrays.rhArr || arrays.rhTex;
    if (alb) uniforms.uAlbedoArr.value = alb;
    if (nrm) uniforms.uNormalArr.value = nrm;
    if (rh) uniforms.uRhArr.value = rh;
    if (arrays.ready !== undefined) {
      uniforms.uTexReady.value = arrays.ready ? 1.0 : 0.0;
    } else if (alb && nrm && rh) {
      uniforms.uTexReady.value = 1.0;
    }
    return material;
  };

  material.setFootprintClipmap = function setFootprintClipmap(clipmapOrTex, macroBounds, nearBounds, blendWidth) {
    if (clipmapOrTex && typeof clipmapOrTex.getUniforms === 'function') {
      const fpU = clipmapOrTex.getUniforms();
      if (fpU.uFootprintArr) uniforms.uFootprintArr.value = fpU.uFootprintArr.value;
      if (fpU.uFootprintMacroBounds) uniforms.uFootprintMacroBounds.value = fpU.uFootprintMacroBounds.value;
      if (fpU.uFootprintNearBounds) uniforms.uFootprintNearBounds.value = fpU.uFootprintNearBounds.value;
      if (fpU.uFootprintBlendWidth) uniforms.uFootprintBlendWidth.value = fpU.uFootprintBlendWidth.value;
      uniforms.uFootprintEnabled.value = 1.0;
      return material;
    }
    if (clipmapOrTex) {
      uniforms.uFootprintArr.value = clipmapOrTex;
      uniforms.uFootprintEnabled.value = 1.0;
    } else if (clipmapOrTex === null) {
      uniforms.uFootprintEnabled.value = 0.0;
    }
    if (macroBounds) {
      if (macroBounds.isVector4) uniforms.uFootprintMacroBounds.value.copy(macroBounds);
      else if (Array.isArray(macroBounds) && macroBounds.length >= 4) {
        uniforms.uFootprintMacroBounds.value.set(macroBounds[0], macroBounds[1], macroBounds[2], macroBounds[3]);
      }
    }
    if (nearBounds) {
      if (nearBounds.isVector4) uniforms.uFootprintNearBounds.value.copy(nearBounds);
      else if (Array.isArray(nearBounds) && nearBounds.length >= 4) {
        uniforms.uFootprintNearBounds.value.set(nearBounds[0], nearBounds[1], nearBounds[2], nearBounds[3]);
      }
    }
    if (Number.isFinite(blendWidth)) {
      uniforms.uFootprintBlendWidth.value = Math.max(0.5, blendWidth);
    }
    return material;
  };

  material.update = function update(timeSec) {
    if (Number.isFinite(timeSec)) {
      uniforms.uTime.value = timeSec;
    }
    return material;
  };

  const origDispose = material.dispose.bind(material);
  material.dispose = function disposeWithFallbacks() {
    if (ownFallbackAlbedo) ownFallbackAlbedo.dispose();
    if (ownFallbackNormal) ownFallbackNormal.dispose();
    if (ownFallbackRh) ownFallbackRh.dispose();
    if (ownFallbackFootprint) ownFallbackFootprint.dispose();
    origDispose();
  };

  return material;
}

// Blueprint-compatible alias
export const createManifoldLabMaterial = createStratifiedTerrainShaderMaterial;
