/**
 * @viz3d/kit-atmosphere — Dual-Layer Procedural Cloud Dome (1 Draw Call).
 * Combines high-altitude cirrus and mid-altitude cumulus/cumulonimbus deck,
 * driven by wind drift, cloudCover, hazeGlow sunset rim, and lightning under-glow.
 * Zero sibling imports; depends only on 'three'.
 */
import * as THREE from 'three';

const CLOUDS_VERT = /* glsl */ `
varying vec3 vLocalDir;
void main() {
  vLocalDir = normalize(position);
  vec4 mvPos = modelViewMatrix * vec4(position, 1.0);
  gl_Position = projectionMatrix * mvPos;
}
`;

const CLOUDS_FRAG = /* glsl */ `
uniform vec3 uSunDir;
uniform vec3 uMoonDir;
uniform vec3 uLightningDir;
uniform vec2 uWindOffset;
uniform float uCloudCover;
uniform float uHazeGlow;
uniform float uNightFactor;
uniform float uRain;
uniform float uLightningFlash;
varying vec3 vLocalDir;

float hash21(vec2 p) {
  p = fract(p * vec2(234.34, 435.345));
  p += dot(p, p + 34.23);
  return fract(p.x * p.y);
}

float noise2(vec2 p) {
  vec2 i = floor(p);
  vec2 f = fract(p);
  vec2 u = f * f * (3.0 - 2.0 * f);
  float a = hash21(i);
  float b = hash21(i + vec2(1.0, 0.0));
  float c = hash21(i + vec2(0.0, 1.0));
  float d = hash21(i + vec2(1.0, 1.0));
  return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
}

float fbm4(vec2 p) {
  float v = 0.0;
  float amp = 0.5;
  mat2 rot = mat2(0.8, 0.6, -0.6, 0.8);
  for (int i = 0; i < 4; i++) {
    v += amp * noise2(p);
    p = rot * p * 2.03 + vec2(13.1, 7.7);
    amp *= 0.5;
  }
  return v;
}

void main() {
  vec3 dir = normalize(vLocalDir);
  if (dir.y < 0.015) discard;

  // Project sky ray onto curved high/mid cloud planes
  float invY = 1.0 / (dir.y + 0.14);
  vec2 uvBase = dir.xz * invY;

  // Layer 1: High-altitude wispy cirrus
  vec2 cirrusUv = uvBase * vec2(0.55, 1.15) + uWindOffset * 0.42;
  float cirrusRaw = fbm4(cirrusUv * 1.45);
  float cirrusThresh = mix(0.66, 0.36, uCloudCover);
  float cirrus = smoothstep(cirrusThresh, cirrusThresh + 0.34, cirrusRaw) * 0.52;

  // Layer 2: Mid-altitude cumulus / thunderhead deck
  vec2 cumUv = uvBase * 0.92 + uWindOffset;
  float cumRaw = fbm4(cumUv) * 0.72 + fbm4(cumUv * 2.4 + vec2(4.2, -3.1)) * 0.28;
  float cumThresh = mix(0.76, 0.24, uCloudCover);
  float cumulus = smoothstep(cumThresh, cumThresh + 0.28, cumRaw);

  float density = clamp(max(cumulus, cirrus * (1.0 - cumulus * 0.45)), 0.0, 1.0);
  float horizonFade = smoothstep(0.015, 0.22, dir.y);
  float alpha = density * horizonFade * smoothstep(0.03, 0.12, uCloudCover);
  if (alpha < 0.005) discard;

  // Base cloud albedo: bright white cumulus -> slate storm deck -> night indigo
  float stormDark = clamp(uCloudCover * 0.55 + uRain * 0.55, 0.0, 1.0);
  vec3 dayTop = mix(vec3(0.96, 0.97, 0.99), vec3(0.46, 0.50, 0.56), stormDark);
  vec3 dayBase = mix(vec3(0.62, 0.68, 0.78), vec3(0.20, 0.23, 0.29), stormDark);
  vec3 nightTop = vec3(0.11, 0.15, 0.25);
  vec3 nightBase = vec3(0.04, 0.06, 0.11);

  vec3 topCol = mix(dayTop, nightTop, uNightFactor);
  vec3 baseCol = mix(dayBase, nightBase, uNightFactor);

  // Self-shadowing thickness + sunlit silver/crimson sunrise-sunset rim
  float sunAlign = max(dot(dir, normalize(uSunDir)), 0.0);
  float moonAlign = max(dot(dir, normalize(uMoonDir)), 0.0);
  float heightShade = clamp(cumRaw * 1.15 - density * 0.32, 0.0, 1.0);
  vec3 col = mix(baseCol, topCol, heightShade);

  // Dawn/dusk golden-crimson cloud rims
  float sunsetMask = uHazeGlow * (1.0 - uNightFactor * 0.85) * (1.0 - uRain * 0.65);
  float rimFactor = pow(sunAlign, 3.0) * (1.15 - density * 0.55);
  vec3 warmRim = mix(vec3(1.0, 0.64, 0.28), vec3(1.0, 0.34, 0.22), uHazeGlow * 0.65);
  col += warmRim * sunsetMask * (0.28 + 0.85 * rimFactor);

  // Lunar silver lining at night
  col += vec3(0.45, 0.58, 0.82) * pow(moonAlign, 5.0) * uNightFactor * (1.0 - stormDark * 0.5) * 0.32;

  // Thundercloud underside flash illumination
  float boltAlign = max(dot(dir, normalize(uLightningDir)), 0.0);
  float underGlow = uLightningFlash * (0.35 + 1.35 * pow(boltAlign, 3.0)) * (0.45 + 0.55 * density);
  col += vec3(0.68, 0.84, 1.0) * underGlow;

  gl_FragColor = vec4(col, clamp(alpha * 0.94, 0.0, 0.96));
}
`;

/**
 * Create a single-draw-call dual-layer cloud dome synchronized to the atmosphere blackboard.
 */
export function createCloudsLayer({ scene = null } = {}) {
  let disposed = false;
  let driftX = 0;
  let driftZ = 0;

  const sunDir = new THREE.Vector3(0.45, 0.78, 0.43);
  const moonDir = new THREE.Vector3(-0.45, -0.78, -0.43);
  const lightningDir = new THREE.Vector3(0, 1, 0);
  const windOffset = new THREE.Vector2(0, 0);

  const uniforms = {
    uSunDir: { value: sunDir },
    uMoonDir: { value: moonDir },
    uLightningDir: { value: lightningDir },
    uWindOffset: { value: windOffset },
    uCloudCover: { value: 0.25 },
    uHazeGlow: { value: 0.18 },
    uNightFactor: { value: 0.0 },
    uRain: { value: 0.0 },
    uLightningFlash: { value: 0.0 },
  };

  const geo = new THREE.SphereGeometry(820, 32, 16, 0, Math.PI * 2, 0, Math.PI * 0.54);
  const mat = new THREE.ShaderMaterial({
    vertexShader: CLOUDS_VERT,
    fragmentShader: CLOUDS_FRAG,
    uniforms,
    transparent: true,
    depthWrite: false,
    side: THREE.BackSide,
    fog: false,
  });

  const dome = new THREE.Mesh(geo, mat);
  dome.name = 'Viz3dCloudsDome';
  dome.frustumCulled = false;
  dome.renderOrder = -90;
  if (scene && typeof scene.add === 'function') scene.add(dome);

  function update(dt, _elapsed, state, cameraPos = null) {
    if (disposed || !state) return;

    const step = Number.isFinite(dt) && dt > 0 ? Math.min(dt, 0.5) : 0;
    const wx = Array.isArray(state.windVec3) ? (state.windVec3[0] || 0) : (state.windVec3?.x || 0);
    const wz = Array.isArray(state.windVec3) ? (state.windVec3[2] || 0) : (state.windVec3?.z || 0);
    driftX = (driftX + wx * step * 0.0085) % 1000;
    driftZ = (driftZ + wz * step * 0.0085) % 1000;
    windOffset.set(driftX, driftZ);

    if (Array.isArray(state.sunDir)) sunDir.set(state.sunDir[0], state.sunDir[1], state.sunDir[2]);
    if (Array.isArray(state.moonDir)) moonDir.set(state.moonDir[0], state.moonDir[1], state.moonDir[2]);
    if (Array.isArray(state.lightningDir)) {
      lightningDir.set(state.lightningDir[0], state.lightningDir[1], state.lightningDir[2]);
    }

    const cover = state.cloudCover || 0;
    uniforms.uCloudCover.value = cover;
    uniforms.uHazeGlow.value = state.hazeGlow || 0;
    uniforms.uNightFactor.value = state.nightFactor || 0;
    uniforms.uRain.value = state.rain || 0;
    uniforms.uLightningFlash.value = state.lightningFlash || 0;

    dome.visible = cover >= 0.03;
    const cx = Number.isFinite(cameraPos?.x) ? cameraPos.x : 0;
    const cy = Number.isFinite(cameraPos?.y) ? cameraPos.y : 0;
    const cz = Number.isFinite(cameraPos?.z) ? cameraPos.z : 0;
    dome.position.set(cx, cy, cz);
  }

  function dispose() {
    if (disposed) return;
    disposed = true;
    if (dome.parent && typeof dome.parent.remove === 'function') dome.parent.remove(dome);
    geo.dispose();
    mat.dispose();
  }

  return {
    update,
    getDrawCallCount() { return dome.visible ? 1 : 0; },
    dispose,
  };
}
