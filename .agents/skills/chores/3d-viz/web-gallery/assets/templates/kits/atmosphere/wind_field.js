/**
 * @viz3d/kit-atmosphere — 3D Vector Wind Field Service (Zero-GC).
 * Combines primary wind, multi-frequency gust pulses, altitude wind shear,
 * and smooth 3D spatial turbulence. Strictly zero sibling imports.
 */

function clamp(v, lo, hi) {
  return v < lo ? lo : (v > hi ? hi : v);
}

function finiteOr(v, fallback = 0) {
  const n = Number(v);
  return Number.isFinite(n) ? n : fallback;
}

function writeVec3(out, x, y, z) {
  if (Array.isArray(out)) {
    out[0] = x;
    out[1] = y;
    out[2] = z;
    return out;
  }
  out.x = x;
  out.y = y;
  out.z = z;
  return out;
}

/**
 * Create a deterministic zero-GC 3D wind field sampler and blackboard updater.
 */
export function createWindField() {
  const baseWind = [2.4, 0, 0.8];
  const scratchSample = { x: 0, y: 0, z: 0 };
  let baseGust = 0.18;
  let lastElapsed = 0;

  function computeGustEnvelope(t, gustLevel) {
    const g = clamp(gustLevel, 0, 1);
    const w1 = Math.sin(t * 0.27) * 0.5 + 0.5;
    const w2 = Math.sin(t * 0.71 + 1.37) * 0.5 + 0.5;
    const w3 = Math.sin(t * 1.63 + 2.81) * 0.5 + 0.5;
    const pulse = w1 * 0.5 + w2 * 0.32 + w3 * 0.18;
    // Multiplier ranges smoothly around 1.0 up to ~1.95 in peak storm gusts
    return 1.0 + g * (0.15 + 0.85 * pulse * pulse);
  }

  /**
   * Sample 3D wind velocity (m/s) at world position (x, y, z) and time t.
   * Pass `outVec3` (THREE.Vector3, `{x,y,z}`, or `[x,y,z]`) for zero-GC operation.
   */
  function sampleWind(x = 0, y = 0, z = 0, t = lastElapsed, outVec3 = null) {
    const px = finiteOr(x, 0);
    const py = finiteOr(y, 0);
    const pz = finiteOr(z, 0);
    const time = finiteOr(t, lastElapsed);

    // 1. Altitude wind shear (logarithmic atmospheric boundary layer)
    const alt = Math.max(0, py);
    const shear = clamp(0.82 + 0.36 * Math.log1p(alt * 0.085), 0.7, 2.35);

    // 2. Multi-frequency traveling gust wave
    const gustPhase = time - (px * 0.012 + pz * 0.012);
    const gustMul = computeGustEnvelope(gustPhase, baseGust);

    // 3. Smooth 3D local spatial turbulence (curl-inspired eddies)
    const baseSpeed = Math.hypot(baseWind[0], baseWind[2]);
    const turbAmp = (0.18 + baseGust * 0.75) * (0.4 + 0.12 * Math.min(baseSpeed, 20));
    const sx = px * 0.045 + time * 0.65;
    const sy = py * 0.06 + time * 0.42;
    const sz = pz * 0.045 - time * 0.53;

    const turbX = (Math.sin(sz + Math.cos(sy * 1.3)) + 0.5 * Math.cos(sx * 1.7 - time * 1.1)) * turbAmp;
    const turbZ = (Math.cos(sx + Math.sin(sy * 1.1)) + 0.5 * Math.sin(sz * 1.5 + time * 0.9)) * turbAmp;
    const turbY = Math.sin(sx * 0.9 + sz * 0.8 + time * 0.8) * turbAmp * 0.28;

    const scale = shear * gustMul;
    const wx = baseWind[0] * scale + turbX;
    const wy = baseWind[1] * scale + turbY;
    const wz = baseWind[2] * scale + turbZ;

    const target = outVec3 || { x: 0, y: 0, z: 0 };
    return writeVec3(target, wx, wy, wz);
  }

  /**
   * Synchronize baseline wind from shared blackboard and write instantaneous
   * wind velocity and gust factor back into `state.windVec3` / `state.gust`.
   */
  function update(_dt, elapsed, state) {
    lastElapsed = finiteOr(elapsed, lastElapsed);
    if (!state || typeof state !== 'object') return;

    const srcWind = state.baseWindVec3 || state.windVec3;
    if (Array.isArray(srcWind) && srcWind.length >= 3) {
      baseWind[0] = finiteOr(srcWind[0], baseWind[0]);
      baseWind[1] = finiteOr(srcWind[1], 0);
      baseWind[2] = finiteOr(srcWind[2], baseWind[2]);
    } else if (srcWind && typeof srcWind === 'object') {
      baseWind[0] = finiteOr(srcWind.x, baseWind[0]);
      baseWind[1] = finiteOr(srcWind.y, 0);
      baseWind[2] = finiteOr(srcWind.z, baseWind[2]);
    }

    if (Number.isFinite(state.baseGust)) {
      baseGust = clamp(state.baseGust, 0, 1);
    } else if (Number.isFinite(state.gust)) {
      baseGust = clamp(state.gust, 0, 1);
    }

    sampleWind(0, 8, 0, lastElapsed, scratchSample);
    const gustPulse = computeGustEnvelope(lastElapsed, baseGust);
    const instantGust = clamp(baseGust * (0.65 + 0.35 * (gustPulse - 1.0) / Math.max(baseGust, 0.05)), 0, 1);

    if (Array.isArray(state.windVec3)) {
      state.windVec3[0] = scratchSample.x;
      state.windVec3[1] = scratchSample.y;
      state.windVec3[2] = scratchSample.z;
    } else if (state.windVec3 && typeof state.windVec3 === 'object') {
      state.windVec3.x = scratchSample.x;
      state.windVec3.y = scratchSample.y;
      state.windVec3.z = scratchSample.z;
    }
    state.gust = instantGust;
  }

  function dispose() {
    baseWind[0] = 0;
    baseWind[1] = 0;
    baseWind[2] = 0;
    baseGust = 0;
  }

  return {
    sampleWind,
    update,
    dispose,
  };
}
