/**
 * @viz3d/kit-atmosphere — Exponential Fog & Horizon Aerial Perspective.
 * Synchronizes THREE.FogExp2 color and density with sky glow, rain, snow,
 * cloud cover, night factor, and lightning flashes. Zero sibling imports.
 */
import * as THREE from 'three';

function clamp(v, lo, hi) {
  return v < lo ? lo : (v > hi ? hi : v);
}

/**
 * Create exponential fog & horizon haze controller attached to `scene.fog`.
 */
export function createFogHaze({ scene = null } = {}) {
  let disposed = false;
  const prevFog = scene ? scene.fog : null;

  const fog = new THREE.FogExp2(0x9ab8d6, 0.0004);
  fog.color.setRGB(0.60, 0.72, 0.84);
  if (scene) scene.fog = fog;

  // Pre-allocated scratch colors (0-GC)
  const dayCol = new THREE.Color().setRGB(0.60, 0.74, 0.88);
  const duskCol = new THREE.Color().setRGB(0.92, 0.52, 0.30);
  const nightCol = new THREE.Color().setRGB(0.045, 0.072, 0.135);
  const stormCol = new THREE.Color().setRGB(0.28, 0.33, 0.40);
  const snowCol = new THREE.Color().setRGB(0.76, 0.82, 0.90);
  const flashCol = new THREE.Color().setRGB(0.65, 0.80, 1.0);
  const targetCol = new THREE.Color();

  function update(dt, _elapsed, state) {
    if (disposed || !state) return;

    const night = clamp(state.nightFactor || 0, 0, 1);
    const glow = clamp(state.hazeGlow || 0, 0, 1);
    const rain = clamp(state.rain || 0, 0, 1);
    const snow = clamp(state.snow || 0, 0, 1);
    const cloud = clamp(state.cloudCover || 0, 0, 1);
    const flash = clamp(state.lightningFlash || 0, 0, 1);
    const baseDensity = Math.max(0, Number(state.fogDensity) || 0);

    // Blend horizon aerial color: day -> warm dawn/dusk -> night -> storm/snow
    targetCol.copy(dayCol);
    targetCol.lerp(duskCol, glow * (1.0 - night * 0.85) * (1.0 - rain * 0.65) * 0.82);
    targetCol.lerp(stormCol, clamp(cloud * 0.45 + rain * 0.55, 0, 0.88));
    targetCol.lerp(snowCol, snow * (1.0 - night * 0.65) * 0.72);
    targetCol.lerp(nightCol, night);
    if (flash > 0.01) {
      targetCol.lerp(flashCol, clamp(flash * 0.45, 0, 0.55));
    }

    const alpha = Number.isFinite(dt) && dt > 0 ? clamp(1.0 - Math.exp(-dt * 8.0), 0.15, 1.0) : 1.0;
    fog.color.lerp(targetCol, alpha);

    // Density scales with base fog + precipitation + cloud thickness
    const extraDensity = rain * 0.00145 + snow * 0.00185 + cloud * 0.00032;
    const targetDensity = clamp(baseDensity + extraDensity, 0.00005, 0.035);
    fog.density += (targetDensity - fog.density) * alpha;
  }

  function dispose() {
    if (disposed) return;
    disposed = true;
    if (scene && scene.fog === fog) {
      scene.fog = prevFog;
    }
  }

  return {
    fog,
    update,
    dispose,
  };
}
