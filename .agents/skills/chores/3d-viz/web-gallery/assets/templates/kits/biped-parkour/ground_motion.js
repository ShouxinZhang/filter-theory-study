// Actor origins are at the soles. Rapier uses a Y-up capsule with this total height.
export const WALK_CAPSULE = Object.freeze({radius: 0.30, height: 1.65, maxStep: 0.27, snap: 0.16, maxSlope: Math.PI / 4});

// Input velocity includes gravity. Cancel ascent at a ceiling without mistaking a slide for a landing.
export function verticalSpeedAfterMove(beforeY, motionY, velocityY, result) {
  if (result.grounded && velocityY <= 0) return 0;
  if (velocityY > 0 && result.y - beforeY < motionY - 0.001) return 0;
  return velocityY;
}
