/**
 * @viz3d/kit-atmosphere — 7-Factor General Atmosphere Engine Facade (L1).
 *
 * Unidirectional star topology: only this facade imports the 7 decoupled
 * submodules (wind, rain/snow, thunder/lightning, clouds, fog, ephemeris/sky,
 * and shared blackboard state). Zero lateral imports to other L1 peer kits.
 * Strictly conforms to `@viz3d/kit-world-sim` AtmosphereContract.
 */
import {
  ATMOSPHERE_PRESETS,
  QUALITY_TIERS,
  resolveQualityTier,
  createWeatherState,
} from './state.js';
import { createWindField } from './wind_field.js';
import { createEphemerisSky } from './ephemeris_sky.js';
import { createCloudsLayer } from './clouds_layer.js';
import { createFogHaze } from './fog_haze.js';
import { createPrecipitation } from './precipitation.js';
import { createLightningStorm } from './lightning_storm.js';

export { ATMOSPHERE_PRESETS, QUALITY_TIERS };

function resolveCameraPos(cameraOrCtx, fallbackCamera) {
  if (!cameraOrCtx) return fallbackCamera?.position || null;
  if (Number.isFinite(cameraOrCtx.x) && Number.isFinite(cameraOrCtx.y) && Number.isFinite(cameraOrCtx.z)) {
    return cameraOrCtx;
  }
  if (cameraOrCtx.camera?.position) return cameraOrCtx.camera.position;
  if (cameraOrCtx.position && Number.isFinite(cameraOrCtx.position.x)) return cameraOrCtx.position;
  return fallbackCamera?.position || null;
}

/**
 * Create the 7-factor atmosphere service.
 * Accepts either standalone `{ scene, renderer, events, camera, quality, preset, hour }`
 * or `(worldCtx, options)` when hosted inside `WorldHost.registerSubsystem('atmosphere', ...)`.
 */
export function createAtmosphereService(ctxOrOptions = {}, options = {}) {
  const merged = { ...(ctxOrOptions || {}), ...(options || {}) };
  let scene = merged.scene || null;
  let renderer = merged.renderer || null;
  let events = merged.events || null;
  let camera = merged.camera || null;

  let qualityTier = resolveQualityTier(merged.quality || 'balanced');
  let initializedVisuals = false;
  let disposed = false;

  const weatherState = createWeatherState({
    preset: merged.preset,
    hour: merged.hour,
    quality: qualityTier.id,
    transitionSec: merged.transitionSec,
  });
  const windField = createWindField();

  let sky = null;
  let clouds = null;
  let fog = null;
  let precip = null;
  let lightning = null;

  function ensureVisuals() {
    if (initializedVisuals || disposed) return;
    initializedVisuals = true;
    sky = createEphemerisSky({ scene, renderer, quality: qualityTier });
    clouds = createCloudsLayer({ scene });
    fog = createFogHaze({ scene });
    precip = createPrecipitation({ scene, quality: qualityTier });
    lightning = createLightningStorm({ scene, events, seed: merged.lightningSeed });
    syncStep(0, 0, camera?.position || null);
  }

  function syncStep(dt, elapsed, camPos) {
    if (disposed) return;
    const raw = weatherState.update(dt);
    windField.update(dt, elapsed, raw);
    if (lightning) lightning.update(dt, elapsed, raw, camPos);
    if (sky) sky.update(dt, elapsed, raw, camPos);
    if (clouds) clouds.update(dt, elapsed, raw, camPos);
    if (fog) fog.update(dt, elapsed, raw);
    if (precip) precip.update(dt, elapsed, raw, camPos);
  }

  // Eagerly mount visuals when scene is supplied upfront (standalone mode)
  if (scene) {
    ensureVisuals();
  } else {
    // Keep wind/ephemeris math consistent even in headless state-only mode
    windField.update(0, 0, weatherState.raw);
  }

  /**
   * Optional WorldHost lifecycle hook — lazily binds `WorldContext` resources.
   */
  function init(worldCtx) {
    if (disposed) return service;
    if (worldCtx && typeof worldCtx === 'object') {
      if (!scene && worldCtx.scene) scene = worldCtx.scene;
      if (!renderer && worldCtx.renderer) renderer = worldCtx.renderer;
      if (!camera && worldCtx.camera) camera = worldCtx.camera;
      if (!events && worldCtx.events) events = worldCtx.events;
      if (lightning && events) lightning.setEvents(events);
    }
    ensureVisuals();
    return service;
  }

  function setTimeOfDay(hour, opts) {
    weatherState.setTimeOfDay(hour, opts);
    if (sky && (!opts || !opts.smooth)) {
      sky.update(0, 0, weatherState.raw, camera?.position || null);
    }
  }

  function setPreset(id, opts) {
    weatherState.setPreset(id, opts);
    events?.emit?.('atmosphere:presetChanged', { presetId: weatherState.raw.presetId });
    if (opts && opts.immediate) {
      syncStep(0, 0, camera?.position || null);
    }
  }

  function setWeather(spec, opts) {
    weatherState.setWeather(spec, opts);
    if (opts && opts.immediate) {
      syncStep(0, 0, camera?.position || null);
    }
  }

  function setQuality(tier) {
    qualityTier = weatherState.setQuality(tier);
    if (sky) sky.setQuality(qualityTier);
    if (precip) precip.setQuality(qualityTier);
    events?.emit?.('atmosphere:qualityChanged', { quality: qualityTier.id });
    return qualityTier;
  }

  function getState() {
    return weatherState.getState();
  }

  function sampleWind(x, y, z, t, out) {
    return windField.sampleWind(x, y, z, t, out);
  }

  function getEnvTexture() {
    return sky ? sky.getEnvTexture() : null;
  }

  function update(dt, elapsed = 0, cameraPos = null) {
    if (disposed) return;
    if (!initializedVisuals) ensureVisuals();
    const camPos = resolveCameraPos(cameraPos, camera);
    syncStep(dt, elapsed, camPos);
  }

  function getDiagnostics() {
    return {
      quality: qualityTier.id,
      presetId: weatherState.raw.presetId,
      shadow: sky ? sky.getShadowConfig() : null,
      precipitation: precip ? precip.getStats() : null,
      lightningStrikes: lightning ? lightning.getStrikeCount() : 0,
      drawCalls:
        (sky ? sky.getDrawCallCount() : 0)
        + (clouds ? clouds.getDrawCallCount() : 0)
        + (precip ? precip.getStats().drawCalls : 0)
        + (lightning ? lightning.getDrawCallCount() : 0),
    };
  }

  function dispose() {
    if (disposed) return;
    disposed = true;
    if (precip) { precip.dispose(); precip = null; }
    if (lightning) { lightning.dispose(); lightning = null; }
    if (fog) { fog.dispose(); fog = null; }
    if (clouds) { clouds.dispose(); clouds = null; }
    if (sky) { sky.dispose(); sky = null; }
    windField.dispose();
    scene = null;
    renderer = null;
    events = null;
    camera = null;
  }

  const service = {
    init,
    setTimeOfDay,
    setPreset,
    setWeather,
    setQuality,
    getState,
    sampleWind,
    getEnvTexture,
    update,
    getDiagnostics,
    dispose,
  };

  return service;
}
