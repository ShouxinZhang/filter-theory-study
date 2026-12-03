/**
 * @viz3d/kit-atmosphere — Shared Weather Blackboard, Presets & Quality Tiers.
 * Pure JS (zero sibling imports, zero Three.js dependency).
 */

const DEG2RAD = Math.PI / 180;
const DEFAULT_TRANSITION_SEC = 1.5;

export const QUALITY_TIERS = Object.freeze({
  ultra_fps: Object.freeze({
    id: 'ultra_fps', label: '120 FPS Ultra',
    sunShadowSize: 1024, moonShadowSize: 512, shadowExtent: 110,
    shadowUpdateInterval: 2, shadowMoveThreshold: 0.25, moonShadowNightOnly: true,
    rainCount: 600, snowCount: 500, pmremHourThreshold: 0.45,
  }),
  balanced: Object.freeze({
    id: 'balanced', label: '60 FPS Balanced',
    sunShadowSize: 2048, moonShadowSize: 1024, shadowExtent: 180,
    shadowUpdateInterval: 1, shadowMoveThreshold: 0.15, moonShadowNightOnly: true,
    rainCount: 1200, snowCount: 1000, pmremHourThreshold: 0.35,
  }),
  cinema: Object.freeze({
    id: 'cinema', label: 'Cinema',
    sunShadowSize: 4096, moonShadowSize: 2048, shadowExtent: 260,
    shadowUpdateInterval: 1, shadowMoveThreshold: 0.05, moonShadowNightOnly: false,
    rainCount: 1800, snowCount: 1600, pmremHourThreshold: 0.35,
  }),
});

export const ATMOSPHERE_PRESETS = Object.freeze({
  clear_dawn: Object.freeze({
    id: 'clear_dawn', label: '朝霞清晨', hour: 6.15,
    windSpeed: 3.2, windDirDeg: 65, gust: 0.18,
    rain: 0.0, snow: 0.0, thunder: 0.0, cloudCover: 0.28, fogDensity: 0.00075, hazeGlow: 0.92,
  }),
  noon_sun: Object.freeze({
    id: 'noon_sun', label: '晴朗正午', hour: 12.5,
    windSpeed: 4.0, windDirDeg: 110, gust: 0.2,
    rain: 0.0, snow: 0.0, thunder: 0.0, cloudCover: 0.22, fogDensity: 0.00028, hazeGlow: 0.14,
  }),
  golden_sunset: Object.freeze({
    id: 'golden_sunset', label: '壮丽晚霞', hour: 18.2,
    windSpeed: 3.6, windDirDeg: 240, gust: 0.22,
    rain: 0.0, snow: 0.0, thunder: 0.0, cloudCover: 0.44, fogDensity: 0.00068, hazeGlow: 0.96,
  }),
  starry_night: Object.freeze({
    id: 'starry_night', label: '银河星夜', hour: 23.0,
    windSpeed: 2.1, windDirDeg: 310, gust: 0.12,
    rain: 0.0, snow: 0.0, thunder: 0.0, cloudCover: 0.14, fogDensity: 0.00045, hazeGlow: 0.06,
  }),
  monsoon_storm: Object.freeze({
    id: 'monsoon_storm', label: '狂风暴雨雷电', hour: 16.4,
    windSpeed: 15.5, windDirDeg: 215, gust: 0.85,
    rain: 0.95, snow: 0.0, thunder: 0.9, cloudCover: 0.94, fogDensity: 0.0018, hazeGlow: 0.18,
  }),
  winter_snow: Object.freeze({
    id: 'winter_snow', label: '飞雪严冬', hour: 9.8,
    windSpeed: 7.5, windDirDeg: 15, gust: 0.45,
    rain: 0.0, snow: 0.88, thunder: 0.0, cloudCover: 0.78, fogDensity: 0.0014, hazeGlow: 0.28,
  }),
});

const INTERP_SCALARS = ['gust', 'rain', 'snow', 'thunder', 'cloudCover', 'fogDensity', 'hazeGlow'];
const READONLY_SCALAR_KEYS = [
  'hour', 'gust', 'rain', 'snow', 'thunder', 'cloudCover', 'fogDensity',
  'hazeGlow', 'wetness', 'snowAccum', 'nightFactor', 'presetId', 'quality', 'lightningFlash',
];

function clamp(v, lo, hi) { return v < lo ? lo : (v > hi ? hi : v); }

function wrapHour(h) {
  const n = Number(h);
  return Number.isFinite(n) ? (((n % 24) + 24) % 24) : 12.0;
}

function lerpHour(a, b, t) {
  let diff = b - a;
  if (diff > 12) diff -= 24;
  else if (diff < -12) diff += 24;
  return wrapHour(a + diff * t);
}

function smoothstep01(t) {
  const x = clamp(t, 0, 1);
  return x * x * (3 - 2 * x);
}

function createVec3Array(x, y, z) {
  const arr = [x, y, z];
  Object.defineProperties(arr, {
    x: { get() { return this[0]; }, set(v) { this[0] = v; }, enumerable: false },
    y: { get() { return this[1]; }, set(v) { this[1] = v; }, enumerable: false },
    z: { get() { return this[2]; }, set(v) { this[2] = v; }, enumerable: false },
  });
  return arr;
}

function createReadonlyVec3Proxy(target) {
  return new Proxy(target, {
    get(t, prop) {
      if (prop === 'x') return t[0];
      if (prop === 'y') return t[1];
      if (prop === 'z') return t[2];
      const val = Reflect.get(t, prop, t);
      return typeof val === 'function' ? val.bind(t) : val;
    },
    set() { return false; },
    defineProperty() { return false; },
    deleteProperty() { return false; },
  });
}

function windFromSpeedDir(speed, dirDeg, out) {
  const rad = (Number(dirDeg) || 0) * DEG2RAD;
  const spd = Math.max(0, Number(speed) || 0);
  out[0] = Math.cos(rad) * spd;
  out[1] = 0;
  out[2] = Math.sin(rad) * spd;
}

export function resolveQualityTier(tier) {
  if (typeof tier === 'string' && Object.prototype.hasOwnProperty.call(QUALITY_TIERS, tier)) {
    return QUALITY_TIERS[tier];
  }
  if (tier && typeof tier === 'object' && typeof tier.id === 'string' && QUALITY_TIERS[tier.id]) {
    return QUALITY_TIERS[tier.id];
  }
  return QUALITY_TIERS.balanced;
}

/**
 * Create the shared weather blackboard and 1.5 s smooth-interpolation controller.
 * @param {{ preset?: string, hour?: number, quality?: string, transitionSec?: number }} [options]
 */
export function createWeatherState(options = {}) {
  const initPreset = ATMOSPHERE_PRESETS[options.preset] || ATMOSPHERE_PRESETS.noon_sun;
  const initQuality = resolveQualityTier(options.quality || 'balanced');
  const transitionDuration = Number.isFinite(options.transitionSec) && options.transitionSec > 0
    ? options.transitionSec
    : DEFAULT_TRANSITION_SEC;

  const baseWindStart = [0, 0, 0];
  const baseWindTarget = [0, 0, 0];
  const baseWindCurr = [0, 0, 0];
  windFromSpeedDir(initPreset.windSpeed, initPreset.windDirDeg, baseWindCurr);
  baseWindStart[0] = baseWindTarget[0] = baseWindCurr[0];
  baseWindStart[2] = baseWindTarget[2] = baseWindCurr[2];

  const raw = {
    hour: options.hour !== undefined ? wrapHour(options.hour) : initPreset.hour,
    sunDir: createVec3Array(0.45, 0.78, 0.43),
    moonDir: createVec3Array(-0.45, -0.78, -0.43),
    windVec3: createVec3Array(baseWindCurr[0], 0, baseWindCurr[2]),
    gust: initPreset.gust,
    rain: initPreset.rain,
    snow: initPreset.snow,
    thunder: initPreset.thunder,
    cloudCover: initPreset.cloudCover,
    fogDensity: initPreset.fogDensity,
    hazeGlow: initPreset.hazeGlow,
    wetness: initPreset.rain > 0.2 ? 0.35 : 0.0,
    snowAccum: initPreset.snow > 0.2 ? 0.35 : 0.0,
    nightFactor: 0.0,
    presetId: initPreset.id,
    quality: initQuality.id,
    lightningFlash: 0.0,
    lightningDir: createVec3Array(0, 1, 0),
    baseWindVec3: baseWindCurr,
    baseGust: initPreset.gust,
  };

  const start = { hour: raw.hour };
  const target = { hour: raw.hour };
  for (const key of INTERP_SCALARS) {
    start[key] = raw[key];
    target[key] = raw[key];
  }

  let transitionElapsed = transitionDuration;
  let animateHour = false;

  const readonlySun = createReadonlyVec3Proxy(raw.sunDir);
  const readonlyMoon = createReadonlyVec3Proxy(raw.moonDir);
  const readonlyWind = createReadonlyVec3Proxy(raw.windVec3);

  const viewProps = {
    sunDir: { get() { return readonlySun; }, enumerable: true },
    moonDir: { get() { return readonlyMoon; }, enumerable: true },
    windVec3: { get() { return readonlyWind; }, enumerable: true },
  };
  for (const key of READONLY_SCALAR_KEYS) {
    viewProps[key] = { get() { return raw[key]; }, enumerable: true };
  }
  const readonlyView = Object.freeze(Object.defineProperties({}, viewProps));

  function snapshotStart() {
    start.hour = raw.hour;
    for (const key of INTERP_SCALARS) start[key] = raw[key];
    start.gust = raw.baseGust;
    baseWindStart[0] = baseWindCurr[0];
    baseWindStart[1] = baseWindCurr[1];
    baseWindStart[2] = baseWindCurr[2];
  }

  function applyImmediate() {
    if (animateHour) raw.hour = target.hour;
    for (const key of INTERP_SCALARS) raw[key] = target[key];
    raw.baseGust = target.gust;
    for (let i = 0; i < 3; i++) {
      baseWindCurr[i] = baseWindTarget[i];
      raw.windVec3[i] = baseWindCurr[i];
    }
    transitionElapsed = transitionDuration;
    animateHour = false;
  }

  function setTimeOfDay(hour, opts = null) {
    const h = wrapHour(hour);
    if (opts && opts.smooth) {
      snapshotStart();
      target.hour = h;
      animateHour = true;
      transitionElapsed = 0;
    } else {
      raw.hour = start.hour = target.hour = h;
      animateHour = false;
    }
  }

  function setPreset(id, opts = null) {
    const preset = ATMOSPHERE_PRESETS[id];
    if (!preset) {
      throw new RangeError(`[kit-atmosphere] Unknown preset '${String(id)}'. Expected: ${Object.keys(ATMOSPHERE_PRESETS).join(', ')}`);
    }
    snapshotStart();
    raw.presetId = preset.id;
    target.hour = preset.hour;
    animateHour = true;
    for (const key of INTERP_SCALARS) target[key] = preset[key];
    windFromSpeedDir(preset.windSpeed, preset.windDirDeg, baseWindTarget);
    transitionElapsed = 0;
    if (opts && opts.immediate) applyImmediate();
  }

  function setWeather(spec, opts = null) {
    if (!spec || typeof spec !== 'object') return;
    snapshotStart();
    if (spec.hour !== undefined) {
      target.hour = wrapHour(spec.hour);
      animateHour = Boolean(opts && opts.smoothHour);
      if (!animateHour) raw.hour = start.hour = target.hour;
    }
    for (const key of INTERP_SCALARS) {
      if (spec[key] !== undefined) {
        const hi = key === 'fogDensity' ? 0.05 : 1;
        target[key] = clamp(Number(spec[key]) || 0, 0, hi);
      }
    }
    if (spec.wetness !== undefined) raw.wetness = clamp(Number(spec.wetness) || 0, 0, 1);
    if (spec.snowAccum !== undefined) raw.snowAccum = clamp(Number(spec.snowAccum) || 0, 0, 1);

    if (Array.isArray(spec.windVec3) && spec.windVec3.length >= 3) {
      baseWindTarget[0] = Number(spec.windVec3[0]) || 0;
      baseWindTarget[1] = Number(spec.windVec3[1]) || 0;
      baseWindTarget[2] = Number(spec.windVec3[2]) || 0;
    } else if (spec.windVec3 && typeof spec.windVec3 === 'object') {
      baseWindTarget[0] = Number(spec.windVec3.x) || 0;
      baseWindTarget[1] = Number(spec.windVec3.y) || 0;
      baseWindTarget[2] = Number(spec.windVec3.z) || 0;
    } else if (spec.windSpeed !== undefined || spec.windDirDeg !== undefined) {
      const curSpd = Math.hypot(baseWindTarget[0], baseWindTarget[2]);
      const curDeg = Math.atan2(baseWindTarget[2], baseWindTarget[0]) / DEG2RAD;
      windFromSpeedDir(
        spec.windSpeed !== undefined ? Number(spec.windSpeed) : curSpd,
        spec.windDirDeg !== undefined ? Number(spec.windDirDeg) : curDeg,
        baseWindTarget,
      );
    }
    transitionElapsed = 0;
    if (opts && opts.immediate) applyImmediate();
  }

  function setQuality(tier) {
    const resolved = resolveQualityTier(tier);
    raw.quality = resolved.id;
    return resolved;
  }

  function update(dt) {
    const step = Number.isFinite(dt) && dt > 0 ? Math.min(dt, 0.5) : 0;
    if (transitionElapsed < transitionDuration) {
      transitionElapsed = Math.min(transitionDuration, transitionElapsed + step);
      const a = smoothstep01(transitionElapsed / transitionDuration);
      if (animateHour) {
        raw.hour = lerpHour(start.hour, target.hour, a);
        if (transitionElapsed >= transitionDuration) animateHour = false;
      }
      for (const key of INTERP_SCALARS) raw[key] = start[key] + (target[key] - start[key]) * a;
      raw.baseGust = raw.gust;
      for (let i = 0; i < 3; i++) baseWindCurr[i] = baseWindStart[i] + (baseWindTarget[i] - baseWindStart[i]) * a;
    }

    if (step > 0) {
      const windMag = Math.hypot(raw.windVec3[0], raw.windVec3[2]);
      if (raw.rain > 0.02) {
        raw.wetness = clamp(raw.wetness + raw.rain * 0.14 * step, 0, 1);
      } else if (raw.wetness > 0) {
        const warmth = (1.0 - raw.nightFactor * 0.65) * (1.0 - raw.cloudCover * 0.35);
        raw.wetness = clamp(raw.wetness - (0.025 + 0.055 * warmth) * (1.0 + windMag * 0.04) * step, 0, 1);
      }

      if (raw.snow > 0.02) {
        raw.snowAccum = clamp(raw.snowAccum + raw.snow * 0.11 * step, 0, 1);
      } else if (raw.snowAccum > 0) {
        const melt = 0.02 + 0.035 * (1.0 - raw.nightFactor * 0.55) + raw.rain * 0.14;
        raw.snowAccum = clamp(raw.snowAccum - melt * step, 0, 1);
      }
    }
    return raw;
  }

  return {
    raw, readonly: readonlyView,
    setTimeOfDay, setPreset, setWeather, setQuality, update,
    getState() { return readonlyView; },
    getTransitionProgress() { return clamp(transitionElapsed / transitionDuration, 0, 1); },
  };
}
