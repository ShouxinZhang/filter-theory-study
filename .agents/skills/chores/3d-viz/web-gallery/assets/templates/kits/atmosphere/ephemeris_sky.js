/**
 * @viz3d/kit-atmosphere — 24h Ephemeris, Rayleigh+Mie Sky Dome, Starry Milky Way,
 * Quality-Adaptive Shadows & Throttled PMREM Baking.
 * Zero sibling imports; depends only on 'three'.
 */
import * as THREE from 'three';

const TWO_PI = Math.PI * 2;
const SHADOW_DIST = 140;

const FALLBACK_TIERS = Object.freeze({
  ultra_fps: {
    id: 'ultra_fps', sunShadowSize: 1024, moonShadowSize: 512, shadowExtent: 110,
    shadowUpdateInterval: 2, shadowMoveThreshold: 0.25, moonShadowNightOnly: true, pmremHourThreshold: 0.45,
  },
  balanced: {
    id: 'balanced', sunShadowSize: 2048, moonShadowSize: 1024, shadowExtent: 180,
    shadowUpdateInterval: 1, shadowMoveThreshold: 0.15, moonShadowNightOnly: true, pmremHourThreshold: 0.35,
  },
  cinema: {
    id: 'cinema', sunShadowSize: 4096, moonShadowSize: 2048, shadowExtent: 260,
    shadowUpdateInterval: 1, shadowMoveThreshold: 0.05, moonShadowNightOnly: false, pmremHourThreshold: 0.35,
  },
});

const SKY_VERT = /* glsl */ `
varying vec3 vWorldDir;
void main() {
  vWorldDir = normalize(position);
  gl_Position = projectionMatrix * (modelViewMatrix * vec4(position, 1.0));
}
`;

const SKY_FRAG = /* glsl */ `
uniform vec3 uSunDir;
uniform vec3 uMoonDir;
uniform float uNightFactor;
uniform float uHazeGlow;
uniform float uCloudCover;
uniform float uLightningFlash;
uniform float uTime;
varying vec3 vWorldDir;

float hash31(vec3 p) {
  p = fract(p * vec3(443.8975, 397.2973, 491.1871));
  p += dot(p, p.yxz + 19.19);
  return fract((p.x + p.y) * p.z);
}

void main() {
  vec3 dir = normalize(vWorldDir);
  float horizonBand = pow(1.0 - clamp(dir.y, 0.0, 1.0), 3.6);
  float sunElev = uSunDir.y;
  float twilight = smoothstep(-0.18, 0.04, sunElev) * (1.0 - smoothstep(0.08, 0.42, sunElev));
  float glow = clamp(twilight * 0.85 + uHazeGlow * 0.65, 0.0, 1.35) * (1.0 - uNightFactor * 0.85);

  vec3 zenithCol = mix(mix(vec3(0.11, 0.32, 0.68), vec3(0.14, 0.16, 0.36), clamp(twilight * 0.9, 0.0, 1.0)), vec3(0.012, 0.02, 0.055), uNightFactor);
  vec3 horizonCol = mix(mix(vec3(0.62, 0.78, 0.94), vec3(0.96, 0.46, 0.24), clamp(glow * 0.85, 0.0, 1.0)), vec3(0.045, 0.075, 0.14), uNightFactor);
  vec3 stormTint = mix(vec3(0.32, 0.36, 0.42), vec3(0.04, 0.05, 0.08), uNightFactor);
  zenithCol = mix(zenithCol, stormTint * 0.75, uCloudCover * 0.65);
  horizonCol = mix(horizonCol, stormTint, uCloudCover * 0.55);
  vec3 sky = mix(zenithCol, horizonCol, horizonBand);

  // Mie forward scattering aureole, dawn/dusk glow & solar disc
  float sunCos = max(dot(dir, normalize(uSunDir)), 0.0);
  float mieWide = pow(sunCos, 6.0) * glow * (1.0 - uCloudCover * 0.65);
  float mieCore = pow(sunCos, 64.0) * (1.0 - uNightFactor) * (1.0 - uCloudCover * 0.8);
  float sunDisc = smoothstep(0.9992, 0.99975, sunCos) * smoothstep(-0.04, 0.03, sunElev) * (1.0 - uCloudCover * 0.88);
  vec3 sunTint = mix(vec3(1.0, 0.96, 0.88), vec3(1.0, 0.48, 0.18), clamp(glow, 0.0, 1.0));
  sky += sunTint * (mieWide * 0.58 + mieCore * 0.72 + sunDisc * 3.2);

  // Lunar disc & cool silver-blue halo
  float moonCos = max(dot(dir, normalize(uMoonDir)), 0.0);
  float moonVis = smoothstep(-0.05, 0.08, uMoonDir.y) * (0.35 + 0.65 * uNightFactor) * (1.0 - uCloudCover * 0.78);
  sky += vec3(0.76, 0.84, 0.98) * (pow(moonCos, 32.0) * 0.28 + smoothstep(0.99935, 0.99975, moonCos) * 2.1) * moonVis;

  // Starfield + tilted Milky Way galactic band at night
  float starMask = uNightFactor * smoothstep(0.02, 0.25, dir.y) * (1.0 - uCloudCover * 0.9);
  if (starMask > 0.01) {
    float rnd = hash31(floor(dir * 260.0));
    float star = smoothstep(0.9935, 0.9995, rnd) * (0.72 + 0.28 * sin(uTime * 2.4 + rnd * 62.83));
    float mwPlane = abs(dot(dir, normalize(vec3(0.42, 0.68, -0.60))));
    float mwBand = exp(-mwPlane * mwPlane * 18.0) * (hash31(floor(dir * 52.0)) * 0.55 + 0.45);
    vec3 starCol = mix(vec3(0.82, 0.88, 1.0), vec3(1.0, 0.92, 0.78), fract(rnd * 31.7));
    sky += (starCol * star * 1.45 + vec3(0.14, 0.19, 0.34) * mwBand * 0.48) * starMask;
  }

  sky += vec3(0.55, 0.72, 1.0) * uLightningFlash * (0.28 + 0.42 * horizonBand);
  sky = mix(sky, horizonCol * 0.35, smoothstep(-0.02, -0.14, dir.y));
  gl_FragColor = vec4(sky, 1.0);
}
`;

function clamp(v, lo, hi) { return v < lo ? lo : (v > hi ? hi : v); }

function smoothstep(e0, e1, x) {
  const t = clamp((x - e0) / (e1 - e0), 0, 1);
  return t * t * (3 - 2 * t);
}

function circularHourDiff(a, b) {
  const d = Math.abs(a - b) % 24;
  return d > 12 ? 24 - d : d;
}

function normalizeTier(quality) {
  if (quality && typeof quality === 'object' && Number.isFinite(quality.sunShadowSize)) return quality;
  return FALLBACK_TIERS[quality] || FALLBACK_TIERS.balanced;
}

function computeCelestialDirs(hour, sunOut, moonOut) {
  const solarAngle = ((hour - 6.0) / 24.0) * TWO_PI;
  const sx = Math.cos(solarAngle);
  const sy = Math.sin(solarAngle) * 0.92;
  const sz = -0.34 * Math.sin(solarAngle) - 0.16;
  const sLen = Math.hypot(sx, sy, sz) || 1;
  sunOut[0] = sx / sLen; sunOut[1] = sy / sLen; sunOut[2] = sz / sLen;

  const moonAngle = solarAngle + Math.PI * 0.94;
  const mx = Math.cos(moonAngle);
  const my = Math.sin(moonAngle) * 0.86;
  const mz = 0.28 * Math.sin(moonAngle) + 0.22;
  const mLen = Math.hypot(mx, my, mz) || 1;
  moonOut[0] = mx / mLen; moonOut[1] = my / mLen; moonOut[2] = mz / mLen;

  return 1.0 - smoothstep(-0.14, 0.12, sunOut[1]);
}

/**
 * Create the 24h ephemeris sky dome, directional/hemisphere lights,
 * quality-adaptive shadows, and throttled PMREM environment baker.
 */
export function createEphemerisSky({ scene = null, renderer = null, quality = 'balanced' } = {}) {
  let tier = normalizeTier(quality);
  let disposed = false;

  const group = new THREE.Group();
  group.name = 'Viz3dAtmosphereEphemeris';

  const sunDirVec = new THREE.Vector3(0.45, 0.78, 0.43);
  const moonDirVec = new THREE.Vector3(-0.45, -0.78, -0.43);
  const uniforms = {
    uSunDir: { value: sunDirVec }, uMoonDir: { value: moonDirVec },
    uNightFactor: { value: 0.0 }, uHazeGlow: { value: 0.18 },
    uCloudCover: { value: 0.25 }, uLightningFlash: { value: 0.0 }, uTime: { value: 0.0 },
  };

  const skyGeo = new THREE.SphereGeometry(900, 32, 20);
  const skyMat = new THREE.ShaderMaterial({
    vertexShader: SKY_VERT, fragmentShader: SKY_FRAG, uniforms,
    side: THREE.BackSide, depthWrite: false, fog: false,
  });
  const skyDome = new THREE.Mesh(skyGeo, skyMat);
  skyDome.name = 'Viz3dSkyDome';
  skyDome.frustumCulled = false;
  skyDome.renderOrder = -100;
  group.add(skyDome);

  const sunLight = new THREE.DirectionalLight();
  sunLight.name = 'Viz3dSunLight';
  sunLight.color.setRGB(1.0, 0.96, 0.9);
  sunLight.intensity = 2.6;
  sunLight.castShadow = true;
  group.add(sunLight);
  group.add(sunLight.target);

  const moonLight = new THREE.DirectionalLight();
  moonLight.name = 'Viz3dMoonLight';
  moonLight.color.setRGB(0.62, 0.74, 0.96);
  moonLight.intensity = 0.0;
  moonLight.castShadow = false;
  group.add(moonLight);
  group.add(moonLight.target);

  const hemiLight = new THREE.HemisphereLight();
  hemiLight.name = 'Viz3dSkyHemiLight';
  hemiLight.color.setRGB(0.55, 0.72, 0.95);
  hemiLight.groundColor.setRGB(0.24, 0.22, 0.19);
  hemiLight.intensity = 0.65;
  group.add(hemiLight);

  if (scene && typeof scene.add === 'function') scene.add(group);

  const prevEnv = scene ? scene.environment : null;
  const prevAutoUpdate = renderer?.shadowMap ? renderer.shadowMap.autoUpdate : null;
  let pmremGen = null, pmremScene = null, pmremTarget = null;
  let pmremBakeCount = 0, lastBakeHour = -999, lastBakePreset = '', lastBakeCloud = -1;

  if (renderer && typeof renderer.render === 'function' && typeof THREE.PMREMGenerator === 'function') {
    try {
      pmremGen = new THREE.PMREMGenerator(renderer);
      pmremGen.compileEquirectangularShader?.();
      pmremScene = new THREE.Scene();
      pmremScene.add(new THREE.Mesh(skyGeo, skyMat));
    } catch { pmremGen = null; pmremScene = null; }
  }

  let frameCounter = 0, shadowUpdateCount = 0;
  let lastCamX = Number.NaN, lastCamY = Number.NaN, lastCamZ = Number.NaN;

  function configureLightShadow(light, mapSize, extent) {
    const half = extent * 0.5;
    const shadow = light.shadow;
    if (!shadow) return;
    if (shadow.mapSize && (shadow.mapSize.width !== mapSize || shadow.mapSize.height !== mapSize)) {
      shadow.mapSize.set(mapSize, mapSize);
      if (shadow.map?.dispose) { shadow.map.dispose(); shadow.map = null; }
    }
    const cam = shadow.camera;
    if (cam) {
      cam.left = -half; cam.right = half; cam.top = half; cam.bottom = -half;
      cam.near = 1; cam.far = SHADOW_DIST * 2.6;
      cam.updateProjectionMatrix?.();
    }
    shadow.bias = -0.0005;
    if ('normalBias' in shadow) shadow.normalBias = 0.025;
  }

  function applyQuality(nextQuality) {
    tier = normalizeTier(nextQuality);
    configureLightShadow(sunLight, tier.sunShadowSize, tier.shadowExtent);
    configureLightShadow(moonLight, tier.moonShadowSize, tier.shadowExtent);
    if (renderer?.shadowMap) {
      renderer.shadowMap.autoUpdate = tier.shadowUpdateInterval <= 1;
      renderer.shadowMap.needsUpdate = true;
    }
    lastCamX = Number.NaN;
  }
  applyQuality(tier);

  function maybeBakePmrem(state) {
    if (!pmremGen || !pmremScene) return;
    const hourDelta = lastBakeHour < -100 ? 99 : circularHourDiff(state.hour, lastBakeHour);
    const presetChanged = state.presetId !== lastBakePreset;
    const cloudDelta = Math.abs((state.cloudCover || 0) - lastBakeCloud);
    if (!presetChanged && hourDelta < Math.max(0.35, tier.pmremHourThreshold || 0.35) && cloudDelta < 0.22) return;

    const prevTarget = pmremTarget;
    pmremTarget = pmremGen.fromScene(pmremScene, 0.04);
    prevTarget?.dispose?.();
    if (scene) scene.environment = pmremTarget?.texture || null;
    lastBakeHour = state.hour;
    lastBakePreset = state.presetId || '';
    lastBakeCloud = state.cloudCover || 0;
    pmremBakeCount += 1;
  }

  function update(_dt, elapsed, state, cameraPos = null) {
    if (disposed || !state) return;

    const nightFactor = computeCelestialDirs(state.hour, state.sunDir, state.moonDir);
    state.nightFactor = nightFactor;

    sunDirVec.set(state.sunDir[0], state.sunDir[1], state.sunDir[2]);
    moonDirVec.set(state.moonDir[0], state.moonDir[1], state.moonDir[2]);
    uniforms.uNightFactor.value = nightFactor;
    uniforms.uHazeGlow.value = state.hazeGlow || 0;
    uniforms.uCloudCover.value = state.cloudCover || 0;
    uniforms.uLightningFlash.value = state.lightningFlash || 0;
    uniforms.uTime.value = Number.isFinite(elapsed) ? elapsed : 0;

    const cx = Number.isFinite(cameraPos?.x) ? cameraPos.x : 0;
    const cy = Number.isFinite(cameraPos?.y) ? cameraPos.y : 0;
    const cz = Number.isFinite(cameraPos?.z) ? cameraPos.z : 0;
    skyDome.position.set(cx, cy, cz);

    const cloudDim = 1.0 - clamp((state.cloudCover || 0) * 0.62 + (state.rain || 0) * 0.2, 0, 0.82);
    const dayVis = smoothstep(-0.06, 0.16, state.sunDir[1]);
    const warmFactor = smoothstep(0.35, -0.02, state.sunDir[1]) * dayVis;
    sunLight.color.setRGB(1.0, 0.96 - 0.36 * warmFactor, 0.90 - 0.62 * warmFactor);
    sunLight.intensity = 2.85 * dayVis * cloudDim;
    sunLight.castShadow = dayVis > 0.05;

    const moonVis = smoothstep(-0.04, 0.14, state.moonDir[1]);
    moonLight.color.setRGB(0.60, 0.74, 0.98);
    moonLight.intensity = 0.68 * moonVis * (0.25 + 0.75 * nightFactor) * (1.0 - (state.cloudCover || 0) * 0.55);
    moonLight.castShadow = moonVis > 0.05 && (!tier.moonShadowNightOnly || nightFactor > 0.5);

    const stormBoost = (state.lightningFlash || 0) * 0.9;
    hemiLight.color.setRGB(
      clamp(0.52 * (1 - nightFactor) + 0.08 * nightFactor + warmFactor * 0.35 + stormBoost * 0.5, 0, 1.5),
      clamp(0.68 * (1 - nightFactor) + 0.12 * nightFactor + warmFactor * 0.08 + stormBoost * 0.65, 0, 1.5),
      clamp(0.92 * (1 - nightFactor) + 0.24 * nightFactor - warmFactor * 0.22 + stormBoost * 0.95, 0, 1.5),
    );
    hemiLight.groundColor.setRGB(
      0.22 * (1 - nightFactor) + 0.04 * nightFactor,
      0.20 * (1 - nightFactor) + 0.05 * nightFactor,
      0.18 * (1 - nightFactor) + 0.08 * nightFactor,
    );
    hemiLight.intensity = (0.72 * (1 - nightFactor * 0.62)) * (0.65 + 0.35 * cloudDim) + stormBoost * 0.6;

    const texelWorld = tier.shadowExtent / Math.max(1, tier.sunShadowSize);
    const snapX = Math.round(cx / texelWorld) * texelWorld;
    const snapZ = Math.round(cz / texelWorld) * texelWorld;
    sunLight.target.position.set(snapX, cy, snapZ);
    sunLight.position.set(snapX + state.sunDir[0] * SHADOW_DIST, cy + Math.max(state.sunDir[1], 0.08) * SHADOW_DIST, snapZ + state.sunDir[2] * SHADOW_DIST);
    moonLight.target.position.set(snapX, cy, snapZ);
    moonLight.position.set(snapX + state.moonDir[0] * SHADOW_DIST, cy + Math.max(state.moonDir[1], 0.08) * SHADOW_DIST, snapZ + state.moonDir[2] * SHADOW_DIST);

    frameCounter += 1;
    const moveDist = Number.isNaN(lastCamX) ? Infinity : Math.hypot(cx - lastCamX, cy - lastCamY, cz - lastCamZ);
    if ((frameCounter % tier.shadowUpdateInterval === 0) || (moveDist > tier.shadowMoveThreshold)) {
      lastCamX = cx; lastCamY = cy; lastCamZ = cz;
      shadowUpdateCount += 1;
      if (renderer?.shadowMap && !renderer.shadowMap.autoUpdate) renderer.shadowMap.needsUpdate = true;
    }
    maybeBakePmrem(state);
  }

  function dispose() {
    if (disposed) return;
    disposed = true;
    group.parent?.remove?.(group);
    if (scene) scene.environment = prevEnv;
    if (renderer?.shadowMap && prevAutoUpdate !== null) renderer.shadowMap.autoUpdate = prevAutoUpdate;
    pmremTarget?.dispose?.();
    pmremGen?.dispose?.();
    sunLight.shadow?.map?.dispose?.();
    moonLight.shadow?.map?.dispose?.();
    skyGeo.dispose();
    skyMat.dispose();
    pmremTarget = null; pmremGen = null; pmremScene = null;
  }

  return {
    update,
    setQuality: applyQuality,
    getEnvTexture() { return pmremTarget ? pmremTarget.texture : null; },
    getShadowConfig() {
      return {
        tier: tier.id, sunShadowSize: tier.sunShadowSize, moonShadowSize: tier.moonShadowSize,
        shadowExtent: tier.shadowExtent, shadowUpdateInterval: tier.shadowUpdateInterval,
        shadowMoveThreshold: tier.shadowMoveThreshold, moonShadowCast: moonLight.castShadow,
        autoUpdate: renderer?.shadowMap ? renderer.shadowMap.autoUpdate : (tier.shadowUpdateInterval <= 1),
        shadowUpdateCount, pmremBakeCount,
      };
    },
    getDrawCallCount() { return 1; },
    dispose,
  };
}
