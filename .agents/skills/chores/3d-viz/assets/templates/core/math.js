/**
 * core/math.js — L0 公共数学与坐标变换底座（无 Three.js 依赖，可独立 Node 单测）
 */

export function mulberry32(seed) {
  let a = seed >>> 0;
  return function () {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function clamp(v, lo, hi) {
  return v < lo ? lo : v > hi ? hi : v;
}

export function lerp(a, b, t) {
  return a + (b - a) * t;
}

export function wrapPi(a) {
  let x = a;
  while (x > Math.PI) x -= Math.PI * 2;
  while (x < -Math.PI) x += Math.PI * 2;
  return x;
}

/**
 * ENU 物理坐标 (X East, Y North, Z Up) -> Three.js 右手 Y-up (x, z, -y)
 */
export function physToThreeVec(p, out) {
  out.set(p[0], p[2], -p[1]);
  return out;
}

/**
 * ENU 物理四元数 [w, x, y, z] -> Three.js Quaternion (x, z, -y, w)
 */
export function physQuatToThree(q, out) {
  out.set(q[1], q[3], -q[2], q[0]);
  return out;
}
