// Decorative planetarium epoch and circular mean motions. Three.js right-handed Y-up.
// At t=0 the Moon is on +X. Its local −X meridian points back to the Earth.
export const MOON_DISTANCE_KM = 384400;
export const MOON_RADIUS_KM = 1737.4;
export const SIDEREAL_MONTH_DAYS = 27.321661;
export const SIDEREAL_DAY_DAYS = 0.99726968;
export const YEAR_DAYS = 365.25636;

function angle(days, period) {
  return ((days % period + period) % period) / period * 2 * Math.PI;
}

export function sampleOrbit(days) {
  if (!Number.isFinite(days)) throw new TypeError('Expected a finite elapsed day');
  const moonAngle = angle(days, SIDEREAL_MONTH_DAYS);
  // Start near quadrature for a clearly modelled terminator in the first frame.
  const solarLongitude = angle(days, YEAR_DAYS) + Math.PI / 2;
  return {
    moon: [MOON_DISTANCE_KM * Math.cos(moonAngle), 0, -MOON_DISTANCE_KM * Math.sin(moonAngle)],
    sun: [Math.cos(solarLongitude), 0, -Math.sin(solarLongitude)],
    earthAngle: angle(days, SIDEREAL_DAY_DAYS),
    moonAngle
  };
}
