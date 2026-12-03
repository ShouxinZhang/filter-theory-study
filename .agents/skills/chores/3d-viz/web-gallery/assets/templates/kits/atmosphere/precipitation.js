/**
 * @viz3d/kit-atmosphere — Wind-Driven Adaptive Instanced Precipitation (Rain & Snow).
 * At most 2 Draw Calls (1 InstancedMesh rain + 1 InstancedMesh snow).
 * Automatically hides and skips updates when intensity < 0.02 (zero cost).
 * Zero sibling imports; depends only on 'three'.
 */
import * as THREE from 'three';

const VOLUME_RADIUS = 38;
const VOLUME_SPAN = VOLUME_RADIUS * 2;
const VOLUME_HEIGHT = 28;
const ACTIVE_THRESHOLD = 0.02;

const FALLBACK_COUNTS = Object.freeze({
  ultra_fps: { id: 'ultra_fps', rainCount: 600, snowCount: 500 },
  balanced: { id: 'balanced', rainCount: 1200, snowCount: 1000 },
  cinema: { id: 'cinema', rainCount: 1800, snowCount: 1600 },
});

function resolveCounts(quality) {
  if (quality && typeof quality === 'object' && Number.isFinite(quality.rainCount)) {
    return {
      id: quality.id || 'custom',
      rainCount: Math.max(1, Math.floor(quality.rainCount)),
      snowCount: Math.max(1, Math.floor(quality.snowCount || quality.rainCount)),
    };
  }
  return FALLBACK_COUNTS[quality] || FALLBACK_COUNTS.balanced;
}

function createMulberry32(seed) {
  let s = seed >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = Math.imul(s ^ (s >>> 15), 1 | s);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function wrapCoord(v, center, halfSpan) {
  const span = halfSpan * 2;
  let d = v - center;
  if (d > halfSpan || d < -halfSpan) {
    d = ((((d + halfSpan) % span) + span) % span) - halfSpan;
  }
  return center + d;
}

function allocateParticles(count, seed, minSpeed, maxSpeed) {
  const rng = createMulberry32(seed);
  const pos = new Float32Array(count * 3);
  const speed = new Float32Array(count);
  const phase = new Float32Array(count);
  const scale = new Float32Array(count);
  for (let i = 0; i < count; i++) {
    const i3 = i * 3;
    pos[i3] = (rng() - 0.5) * VOLUME_SPAN;
    pos[i3 + 1] = rng() * VOLUME_HEIGHT;
    pos[i3 + 2] = (rng() - 0.5) * VOLUME_SPAN;
    speed[i] = minSpeed + rng() * (maxSpeed - minSpeed);
    phase[i] = rng() * Math.PI * 2;
    scale[i] = 0.72 + rng() * 0.56;
  }
  return { count, pos, speed, phase, scale };
}

/**
 * Create adaptive instanced rain & snow particle renderer.
 */
export function createPrecipitation({ scene = null, quality = 'balanced' } = {}) {
  let disposed = false;
  let tier = resolveCounts(quality);

  const group = new THREE.Group();
  group.name = 'Viz3dAtmospherePrecipitation';

  const rainGeo = new THREE.BoxGeometry(0.022, 1.15, 0.022);
  const rainMat = new THREE.MeshBasicMaterial({
    transparent: true,
    opacity: 0.48,
    depthWrite: false,
  });
  rainMat.color.setRGB(0.76, 0.85, 0.96);

  const snowGeo = new THREE.OctahedronGeometry(0.055, 0);
  const snowMat = new THREE.MeshBasicMaterial({
    transparent: true,
    opacity: 0.86,
    depthWrite: false,
  });
  snowMat.color.setRGB(0.95, 0.97, 1.0);

  let rainMesh = null;
  let snowMesh = null;
  let rainData = null;
  let snowData = null;

  // Pre-allocated scratch transforms (0-GC per frame)
  const scratchMat = new THREE.Matrix4();
  const scratchPos = new THREE.Vector3();
  const scratchQuat = new THREE.Quaternion();
  const scratchScale = new THREE.Vector3();
  const scratchUp = new THREE.Vector3(0, 1, 0);
  const scratchDir = new THREE.Vector3(0, -1, 0);
  const scratchEuler = new THREE.Euler(0, 0, 0);

  function disposeMeshes() {
    if (rainMesh) {
      group.remove(rainMesh);
      if (typeof rainMesh.dispose === 'function') rainMesh.dispose();
      rainMesh = null;
    }
    if (snowMesh) {
      group.remove(snowMesh);
      if (typeof snowMesh.dispose === 'function') snowMesh.dispose();
      snowMesh = null;
    }
  }

  function buildMeshes(nextQuality) {
    tier = resolveCounts(nextQuality);
    disposeMeshes();

    rainData = allocateParticles(tier.rainCount, 1337, 19.0, 27.0);
    rainMesh = new THREE.InstancedMesh(rainGeo, rainMat, tier.rainCount);
    rainMesh.name = 'Viz3dRainInstanced';
    rainMesh.frustumCulled = false;
    rainMesh.visible = false;
    group.add(rainMesh);

    snowData = allocateParticles(tier.snowCount, 7331, 1.15, 2.45);
    snowMesh = new THREE.InstancedMesh(snowGeo, snowMat, tier.snowCount);
    snowMesh.name = 'Viz3dSnowInstanced';
    snowMesh.frustumCulled = false;
    snowMesh.visible = false;
    group.add(snowMesh);
  }

  buildMeshes(tier);
  if (scene && typeof scene.add === 'function') scene.add(group);

  function updateRain(step, rainIntensity, wx, wz, cx, cy, cz, night, flash) {
    if (!rainMesh || !rainData) return;
    if (rainIntensity < ACTIVE_THRESHOLD) {
      rainMesh.visible = false;
      rainMesh.count = 0;
      return;
    }
    rainMesh.visible = true;
    const active = Math.max(1, Math.round(rainData.count * Math.min(1, rainIntensity)));
    rainMesh.count = active;

    const bright = (0.78 - night * 0.36) + flash * 0.45;
    rainMat.color.setRGB(0.74 * bright, 0.84 * bright, 0.98 * bright);
    rainMat.opacity = 0.24 + rainIntensity * 0.36;

    const fallRef = 22.0;
    const driftX = wx * 0.55;
    const driftZ = wz * 0.55;
    scratchDir.set(-driftX, fallRef, -driftZ).normalize();
    scratchQuat.setFromUnitVectors(scratchUp, scratchDir);

    const halfH = VOLUME_HEIGHT * 0.5;
    const centerY = cy + halfH * 0.6;
    const { pos, speed, scale } = rainData;

    for (let i = 0; i < active; i++) {
      const i3 = i * 3;
      const spd = speed[i];
      const nx = wrapCoord(pos[i3] + driftX * step, cx, VOLUME_RADIUS);
      const ny = wrapCoord(pos[i3 + 1] - spd * step, centerY, halfH);
      const nz = wrapCoord(pos[i3 + 2] + driftZ * step, cz, VOLUME_RADIUS);
      pos[i3] = nx;
      pos[i3 + 1] = ny;
      pos[i3 + 2] = nz;

      const s = scale[i];
      scratchPos.set(nx, ny, nz);
      scratchScale.set(s, s * (0.85 + rainIntensity * 0.45), s);
      scratchMat.compose(scratchPos, scratchQuat, scratchScale);
      rainMesh.setMatrixAt(i, scratchMat);
    }
    rainMesh.instanceMatrix.needsUpdate = true;
  }

  function updateSnow(step, elapsed, snowIntensity, wx, wz, cx, cy, cz, night) {
    if (!snowMesh || !snowData) return;
    if (snowIntensity < ACTIVE_THRESHOLD) {
      snowMesh.visible = false;
      snowMesh.count = 0;
      return;
    }
    snowMesh.visible = true;
    const active = Math.max(1, Math.round(snowData.count * Math.min(1, snowIntensity)));
    snowMesh.count = active;

    const shade = 0.96 - night * 0.42;
    snowMat.color.setRGB(shade * 0.96, shade * 0.98, shade);
    snowMat.opacity = 0.45 + snowIntensity * 0.45;

    const driftX = wx * 0.45;
    const driftZ = wz * 0.45;
    const halfH = VOLUME_HEIGHT * 0.5;
    const centerY = cy + halfH * 0.6;
    const { pos, speed, phase, scale } = snowData;

    for (let i = 0; i < active; i++) {
      const i3 = i * 3;
      const ph = phase[i];
      const flutterX = Math.sin(elapsed * 1.4 + ph) * 0.85;
      const flutterZ = Math.cos(elapsed * 1.15 + ph * 1.3) * 0.85;
      const nx = wrapCoord(pos[i3] + (driftX + flutterX) * step, cx, VOLUME_RADIUS);
      const ny = wrapCoord(pos[i3 + 1] - speed[i] * step, centerY, halfH);
      const nz = wrapCoord(pos[i3 + 2] + (driftZ + flutterZ) * step, cz, VOLUME_RADIUS);
      pos[i3] = nx;
      pos[i3 + 1] = ny;
      pos[i3 + 2] = nz;

      const s = scale[i];
      scratchPos.set(nx, ny, nz);
      scratchEuler.set(elapsed * 0.8 + ph, elapsed * 1.1 + ph, ph);
      scratchQuat.setFromEuler(scratchEuler);
      scratchScale.set(s, s, s);
      scratchMat.compose(scratchPos, scratchQuat, scratchScale);
      snowMesh.setMatrixAt(i, scratchMat);
    }
    snowMesh.instanceMatrix.needsUpdate = true;
  }

  function update(dt, elapsed, state, cameraPos = null) {
    if (disposed || !state) return;
    const step = Number.isFinite(dt) && dt > 0 ? Math.min(dt, 0.25) : 0;
    const t = Number.isFinite(elapsed) ? elapsed : 0;
    const wx = Array.isArray(state.windVec3) ? (state.windVec3[0] || 0) : (state.windVec3?.x || 0);
    const wz = Array.isArray(state.windVec3) ? (state.windVec3[2] || 0) : (state.windVec3?.z || 0);
    const cx = Number.isFinite(cameraPos?.x) ? cameraPos.x : 0;
    const cy = Number.isFinite(cameraPos?.y) ? cameraPos.y : 0;
    const cz = Number.isFinite(cameraPos?.z) ? cameraPos.z : 0;
    const night = state.nightFactor || 0;
    const flash = state.lightningFlash || 0;

    updateRain(step, state.rain || 0, wx, wz, cx, cy, cz, night, flash);
    updateSnow(step, t, state.snow || 0, wx, wz, cx, cy, cz, night);
  }

  function setQuality(nextQuality) {
    if (disposed) return;
    buildMeshes(nextQuality);
  }

  function dispose() {
    if (disposed) return;
    disposed = true;
    disposeMeshes();
    if (group.parent && typeof group.parent.remove === 'function') group.parent.remove(group);
    rainGeo.dispose();
    rainMat.dispose();
    snowGeo.dispose();
    snowMat.dispose();
    rainData = null;
    snowData = null;
  }

  return {
    update,
    setQuality,
    getStats() {
      return {
        tier: tier.id,
        rainCapacity: tier.rainCount,
        snowCapacity: tier.snowCount,
        rainActive: rainMesh?.visible ? rainMesh.count : 0,
        snowActive: snowMesh?.visible ? snowMesh.count : 0,
        rainVisible: Boolean(rainMesh?.visible),
        snowVisible: Boolean(snowMesh?.visible),
        drawCalls: (rainMesh?.visible ? 1 : 0) + (snowMesh?.visible ? 1 : 0),
      };
    },
    dispose,
  };
}
