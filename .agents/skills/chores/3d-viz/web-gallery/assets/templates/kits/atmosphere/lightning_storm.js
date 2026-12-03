/**
 * @viz3d/kit-atmosphere — Cumulonimbus Sheet Flash, 3D Forked Lightning Bolt,
 * Transient Directional Flash Light & Acoustic Thunder Delay Hook (d / 343 s).
 * Pre-allocated single LineSegments buffer (Zero-GC per strike). Zero sibling imports.
 */
import * as THREE from 'three';

const SPEED_OF_SOUND_MPS = 343.0;
const MAX_SEGMENTS = 96;
const THUNDER_THRESHOLD = 0.05;
const FLASH_DURATION_SEC = 0.42;

function createRng(seed) {
  let s = (seed >>> 0) || 2463534242;
  return () => {
    s ^= s << 13;
    s ^= s >>> 17;
    s ^= s << 5;
    return ((s >>> 0) % 1000000) / 1000000;
  };
}

function clamp(v, lo, hi) {
  return v < lo ? lo : (v > hi ? hi : v);
}

/**
 * Create a zero-GC 3D lightning storm subsystem with acoustic delay event dispatch.
 */
export function createLightningStorm({ scene = null, events = null, seed = 918273 } = {}) {
  let disposed = false;
  let eventBus = events;
  const rng = createRng(seed);

  const group = new THREE.Group();
  group.name = 'Viz3dAtmosphereLightning';

  // Single pre-allocated LineSegments buffer for jagged main trunk + forks (0-GC)
  const positions = new Float32Array(MAX_SEGMENTS * 2 * 3);
  const posAttr = new THREE.BufferAttribute(positions, 3);
  const boltGeo = new THREE.BufferGeometry();
  boltGeo.setAttribute('position', posAttr);
  boltGeo.setDrawRange(0, 0);

  const boltMat = new THREE.LineBasicMaterial({
    transparent: true,
    opacity: 0.96,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
  });
  boltMat.color.setRGB(0.84, 0.93, 1.0);

  const boltLines = new THREE.LineSegments(boltGeo, boltMat);
  boltLines.name = 'Viz3dLightningBolt';
  boltLines.frustumCulled = false;
  boltLines.visible = false;
  group.add(boltLines);

  const flashLight = new THREE.DirectionalLight();
  flashLight.name = 'Viz3dLightningFlashLight';
  flashLight.color.setRGB(0.76, 0.88, 1.0);
  flashLight.intensity = 0;
  flashLight.castShadow = false;
  group.add(flashLight);
  group.add(flashLight.target);

  if (scene && typeof scene.add === 'function') scene.add(group);

  let cooldown = 1.4;
  let flashAge = FLASH_DURATION_SEC + 1;
  let flashPeak = 0;
  let flashIntensity = 0;
  let activeBoltVisible = false;
  let strikeCount = 0;

  // Scratch coordinate arrays for iterative trunk/branch generation (0-GC)
  const trunkX = new Float32Array(32);
  const trunkY = new Float32Array(32);
  const trunkZ = new Float32Array(32);
  const strikeDir = [0, 1, 0];

  function pushSegment(segIdx, ax, ay, az, bx, by, bz) {
    if (segIdx >= MAX_SEGMENTS) return segIdx;
    const o = segIdx * 6;
    positions[o] = ax;
    positions[o + 1] = ay;
    positions[o + 2] = az;
    positions[o + 3] = bx;
    positions[o + 4] = by;
    positions[o + 5] = bz;
    return segIdx + 1;
  }

  function buildForkedBolt(topX, topY, topZ, endX, endY, endZ) {
    const trunkSteps = 14;
    let segIdx = 0;
    trunkX[0] = topX;
    trunkY[0] = topY;
    trunkZ[0] = topZ;

    for (let i = 1; i <= trunkSteps; i++) {
      const f = i / trunkSteps;
      const jitter = Math.sin(f * Math.PI) * 14.0;
      const jx = i === trunkSteps ? 0 : (rng() - 0.5) * 2 * jitter;
      const jz = i === trunkSteps ? 0 : (rng() - 0.5) * 2 * jitter;
      trunkX[i] = topX + (endX - topX) * f + jx;
      trunkY[i] = topY + (endY - topY) * f;
      trunkZ[i] = topZ + (endZ - topZ) * f + jz;
      segIdx = pushSegment(
        segIdx,
        trunkX[i - 1], trunkY[i - 1], trunkZ[i - 1],
        trunkX[i], trunkY[i], trunkZ[i],
      );
    }

    // 3–5 forked secondary branches radiating off mid-trunk vertices
    const branchCount = 3 + Math.floor(rng() * 3);
    for (let b = 0; b < branchCount; b++) {
      const anchor = 2 + Math.floor(rng() * (trunkSteps - 4));
      let bx = trunkX[anchor];
      let by = trunkY[anchor];
      let bz = trunkZ[anchor];
      const angle = rng() * Math.PI * 2;
      const spread = 16 + rng() * 24;
      const dxStep = Math.cos(angle) * spread * 0.25;
      const dzStep = Math.sin(angle) * spread * 0.25;
      const subSteps = 4 + Math.floor(rng() * 3);
      for (let s = 0; s < subSteps; s++) {
        const nx = bx + dxStep + (rng() - 0.5) * 7.5;
        const ny = Math.max(2, by - (10 + rng() * 14));
        const nz = bz + dzStep + (rng() - 0.5) * 7.5;
        segIdx = pushSegment(segIdx, bx, by, bz, nx, ny, nz);
        bx = nx;
        by = ny;
        bz = nz;
      }
    }

    boltGeo.setDrawRange(0, segIdx * 2);
    posAttr.needsUpdate = true;
    return segIdx;
  }

  function triggerStrike(cameraPos = null, opts = null) {
    const cx = Number.isFinite(cameraPos?.x) ? cameraPos.x : 0;
    const cy = Number.isFinite(cameraPos?.y) ? cameraPos.y : 0;
    const cz = Number.isFinite(cameraPos?.z) ? cameraPos.z : 0;

    const kind = opts?.kind || (rng() < 0.32 ? 'sheet' : 'bolt');
    const az = rng() * Math.PI * 2;
    const horizDist = Number.isFinite(opts?.distance)
      ? Math.max(15, opts.distance)
      : (kind === 'sheet' ? (180 + rng() * 240) : (42 + rng() * 195));

    const sx = cx + Math.cos(az) * horizDist;
    const sz = cz + Math.sin(az) * horizDist;
    const topY = cy + 125 + rng() * 55;
    const groundY = kind === 'sheet' ? (cy + 85 + rng() * 45) : Math.max(0, cy - 2);

    if (kind === 'bolt') {
      buildForkedBolt(sx + (rng() - 0.5) * 20, topY, sz + (rng() - 0.5) * 20, sx, groundY, sz);
      activeBoltVisible = true;
      boltLines.visible = true;
    } else {
      activeBoltVisible = false;
      boltLines.visible = false;
      boltGeo.setDrawRange(0, 0);
    }

    const dx = sx - cx;
    const dy = (kind === 'sheet' ? topY : (groundY + topY) * 0.35) - cy;
    const dz = sz - cz;
    const distance = Math.hypot(dx, dy, dz);
    const invLen = distance > 1e-4 ? (1 / distance) : 1;
    strikeDir[0] = dx * invLen;
    strikeDir[1] = Math.max(0.15, dy * invLen);
    strikeDir[2] = dz * invLen;

    flashLight.target.position.set(cx, cy, cz);
    flashLight.position.set(cx + strikeDir[0] * 120, cy + strikeDir[1] * 120, cz + strikeDir[2] * 120);

    flashAge = 0;
    flashPeak = kind === 'bolt' ? (0.85 + rng() * 0.25) : (0.55 + rng() * 0.25);
    flashIntensity = flashPeak;
    strikeCount += 1;

    const soundDelaySec = distance / SPEED_OF_SOUND_MPS;
    const payload = {
      pos: { x: sx, y: groundY, z: sz },
      distance,
      soundDelaySec,
      kind,
      intensity: flashPeak,
    };
    eventBus?.emit?.('atmosphere:thunderStrike', payload);
    return payload;
  }

  function nextCooldown(thunderLevel) {
    const t = clamp(thunderLevel, 0.05, 1.0);
    const minWait = 1.1 + (1.0 - t) * 4.5;
    const maxWait = 2.6 + (1.0 - t) * 9.5;
    return minWait + rng() * (maxWait - minWait);
  }

  function update(dt, _elapsed, state, cameraPos = null) {
    if (disposed || !state) return 0;
    const step = Number.isFinite(dt) && dt > 0 ? Math.min(dt, 0.5) : 0;
    const thunder = clamp(state.thunder || 0, 0, 1);

    if (thunder > THUNDER_THRESHOLD && step > 0) {
      cooldown -= step;
      if (cooldown <= 0) {
        triggerStrike(cameraPos);
        cooldown = nextCooldown(thunder);
      }
    } else if (thunder <= THUNDER_THRESHOLD) {
      cooldown = Math.min(cooldown, 1.2);
    }

    // Double-pulse realistic flash decay envelope
    if (flashAge < FLASH_DURATION_SEC) {
      flashAge += step;
      const p = clamp(flashAge / FLASH_DURATION_SEC, 0, 1);
      const pulse1 = Math.exp(-p * 11.0);
      const pulse2 = 0.68 * Math.exp(-Math.pow((p - 0.34) * 10.5, 2));
      flashIntensity = clamp(flashPeak * Math.max(pulse1, pulse2) * (1.0 - p * 0.55), 0, 1.2);
      flashLight.intensity = flashIntensity * 4.2;
      if (activeBoltVisible) {
        boltLines.visible = p < 0.72;
        boltMat.opacity = clamp(flashIntensity * 1.15, 0, 1);
      }
    } else {
      flashIntensity = 0;
      flashLight.intensity = 0;
      boltLines.visible = false;
      activeBoltVisible = false;
    }

    state.lightningFlash = flashIntensity;
    if (Array.isArray(state.lightningDir)) {
      state.lightningDir[0] = strikeDir[0];
      state.lightningDir[1] = strikeDir[1];
      state.lightningDir[2] = strikeDir[2];
    }
    return flashIntensity;
  }

  function setEvents(nextEvents) {
    eventBus = nextEvents || null;
  }

  function dispose() {
    if (disposed) return;
    disposed = true;
    if (group.parent && typeof group.parent.remove === 'function') group.parent.remove(group);
    boltGeo.dispose();
    boltMat.dispose();
    flashLight.intensity = 0;
    eventBus = null;
  }

  return {
    update,
    triggerStrike,
    setEvents,
    getFlashIntensity() { return flashIntensity; },
    getStrikeCount() { return strikeCount; },
    getDrawCallCount() { return boltLines.visible ? 1 : 0; },
    dispose,
  };
}
