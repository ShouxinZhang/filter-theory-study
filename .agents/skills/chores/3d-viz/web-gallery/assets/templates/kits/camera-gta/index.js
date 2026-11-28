/**
 * @module @viz3d/kit-camera-gta
 * Multi-mode GTA-style camera rig (chase / 1P gunner / open-top interior close-up)
 * with zero per-frame allocations.
 */
import * as THREE from 'three';

/** @type {readonly ['chase', 'gunner', 'interior']} */
export const CAMERA_MODES = Object.freeze(['chase', 'gunner', 'interior']);

const MIN_PITCH = -0.62;
const MAX_PITCH = 0.78;
const DEFAULT_MIN_DIST = 3.5;
const DEFAULT_MAX_DIST = 28.0;
const DEFAULT_CHASE_DIST = 9.5;
const DEFAULT_TARGET_HEIGHT = 1.65;

const CHASE_FOV_REST = 52.0;
const CHASE_FOV_MAX = 63.0;
const CHASE_FOV_TOP_SPEED = 18.0;
const AUTO_RECENTER_DELAY = 1.5;
const AUTO_RECENTER_SPEED_THRESHOLD = 0.6;

const GUNNER_FOV_MIN = 22.0;
const GUNNER_FOV_MAX = 46.0;
const GUNNER_FOV_DEFAULT = 34.0;

const INTERIOR_FOV = 46.0;
const INTERIOR_MIN_ELEV = 0.14;
const INTERIOR_MAX_ELEV = 1.38;
const INTERIOR_MIN_SCALE = 0.55;
const INTERIOR_MAX_SCALE = 2.2;

const GROUND_CLEARANCE = 0.45;

function wrapAngle(rad) {
  let a = rad;
  while (a > Math.PI) a -= Math.PI * 2;
  while (a < -Math.PI) a += Math.PI * 2;
  return a;
}

/**
 * Multi-mode GTA-style camera rig with zero per-frame allocations:
 * - `'chase'`: 360 deg free orbit + mouse drag + Pointer Lock + wheel zoom (3.5..28 m),
 *              1.5 s auto-recenter behind heading while moving, speed FOV (52..63 deg),
 *              damped fire/explosion shake, terrain anti-clip (+0.45 m).
 * - `'gunner'`: 1P optical sight pinned to injected gunner anchor with 22..46 deg zoom & recoil shake.
 * - `'interior'`: High-angle open-top mechanical reload close-up with mouse-drag inspection.
 *
 * Coordinate convention (Three.js Y-up, +X forward):
 * - `yaw = 0` -> `+X`; `+yaw` rotates CCW toward `-Z` (left)
 * - `pitch > 0` -> up (`+Y`); `pitch < 0` -> down (`-Y`)
 */
export class GTACameraRig {
  /**
   * @param {THREE.PerspectiveCamera} camera
   * @param {HTMLElement|null} domElement
   * @param {{ onModeChange?: (mode: string, prev: string) => void, onPointerLockChange?: (locked: boolean) => void }} [options]
   */
  constructor(camera, domElement, { onModeChange, onPointerLockChange } = {}) {
    this.camera = camera;
    this.domElement = domElement;
    this.onModeChange = typeof onModeChange === 'function' ? onModeChange : () => {};
    this.onPointerLockChange = typeof onPointerLockChange === 'function' ? onPointerLockChange : () => {};

    // Public state
    this.yaw = 0;
    this.pitch = -0.16;
    this.mode = 'chase';
    this.distance = DEFAULT_CHASE_DIST;
    this.isPointerLocked = false;

    // Chase zoom & target bounds
    this._targetDistance = DEFAULT_CHASE_DIST;
    this._minDist = DEFAULT_MIN_DIST;
    this._maxDist = DEFAULT_MAX_DIST;
    this._defaultDist = DEFAULT_CHASE_DIST;
    this._lastDefaultDist = null;
    this._targetHeight = DEFAULT_TARGET_HEIGHT;
    this._targetHeadingYaw = 0;
    this._targetSpeedMps = 0;

    // Gunner optical sight state
    this._gunnerFov = GUNNER_FOV_DEFAULT;
    this._gunnerTargetFov = GUNNER_FOV_DEFAULT;
    this._hasGunnerAnchor = false;

    // Interior inspection state
    this._hasInteriorAnchor = false;
    this._interiorYawOffset = 0;
    this._interiorPitchOffset = 0;
    this._interiorDistScale = 1.0;
    this._interiorTargetDistScale = 1.0;

    // Input & timing state
    this._paused = false;
    this._pointerDown = false;
    this._dragMoved = false;
    this._isDragging = false;
    this._lastX = 0;
    this._lastY = 0;
    this._downX = 0;
    this._downY = 0;
    this._idleMouseTimer = 0;
    this._initialized = false;

    // Damped shake state
    this._shakeIntensity = 0;
    this._shakePhase = 0;

    // Pre-allocated scratch math objects (zero per-frame GC)
    this._targetPos = new THREE.Vector3();
    this._pivot = new THREE.Vector3();
    this._aimDir = new THREE.Vector3(1, 0, 0);
    this._rightXZ = new THREE.Vector3(0, 0, 1);
    this._desiredPos = new THREE.Vector3(-DEFAULT_CHASE_DIST, 3.8, 0);
    this._currentPos = new THREE.Vector3(-DEFAULT_CHASE_DIST, 3.8, 0);
    this._lookAt = new THREE.Vector3();
    this._gunnerPos = new THREE.Vector3();
    this._gunnerDir = new THREE.Vector3(1, 0, 0);
    this._interiorPos = new THREE.Vector3();
    this._interiorLook = new THREE.Vector3();
    this._interiorOffset = new THREE.Vector3();
    this._shakeOffset = new THREE.Vector3();
    this._shakeLookOffset = new THREE.Vector3();
    this._camRight = new THREE.Vector3(0, 0, 1);
    this._camUp = new THREE.Vector3(0, 1, 0);
    this._worldUp = new THREE.Vector3(0, 1, 0);

    this._bindEvents();
  }

  _bindEvents() {
    this._onPointerDown = (e) => {
      if (e.button !== 0 && e.button !== 1) return;
      this._pointerDown = true;
      this._dragMoved = false;
      this._isDragging = false;
      this._lastX = e.clientX;
      this._lastY = e.clientY;
      this._downX = e.clientX;
      this._downY = e.clientY;
    };

    this._onPointerMove = (e) => {
      if (this.isPointerLocked) {
        const mx = e.movementX || 0;
        const my = e.movementY || 0;
        if (mx !== 0 || my !== 0) {
          this._applyLookDelta(mx, my, 0.0024);
        }
        return;
      }
      if (!this._pointerDown) return;
      const dx = e.clientX - this._lastX;
      const dy = e.clientY - this._lastY;
      this._lastX = e.clientX;
      this._lastY = e.clientY;

      if (!this._dragMoved) {
        const total = Math.hypot(e.clientX - this._downX, e.clientY - this._downY);
        if (total > 4) {
          this._dragMoved = true;
          this._isDragging = true;
        }
      }
      if (this._dragMoved && (dx !== 0 || dy !== 0)) {
        this._applyLookDelta(dx, dy, 0.0046);
      }
    };

    this._onPointerUp = () => {
      this._pointerDown = false;
      this._isDragging = false;
    };

    this._onWheel = (e) => {
      e.preventDefault();
      const dir = Math.sign(e.deltaY);
      if (dir === 0) return;

      if (this.mode === 'gunner') {
        this._gunnerTargetFov = THREE.MathUtils.clamp(
          this._gunnerTargetFov + dir * 3.0,
          GUNNER_FOV_MIN,
          GUNNER_FOV_MAX
        );
      } else if (this.mode === 'interior') {
        this._interiorTargetDistScale = THREE.MathUtils.clamp(
          this._interiorTargetDistScale + dir * 0.12,
          INTERIOR_MIN_SCALE,
          INTERIOR_MAX_SCALE
        );
      } else {
        const step = dir * Math.max(0.65, this._targetDistance * 0.11);
        this._targetDistance = THREE.MathUtils.clamp(
          this._targetDistance + step,
          this._minDist,
          this._maxDist
        );
      }
    };

    this._onPointerLockChange = () => {
      this.isPointerLocked = typeof document !== 'undefined' && document.pointerLockElement === this.domElement;
      this.onPointerLockChange(this.isPointerLocked);
    };

    if (this.domElement) {
      this.domElement.addEventListener('pointerdown', this._onPointerDown);
      this.domElement.addEventListener('wheel', this._onWheel, { passive: false });
    }
    if (typeof window !== 'undefined') {
      window.addEventListener('pointermove', this._onPointerMove);
      window.addEventListener('pointerup', this._onPointerUp);
    }
    if (typeof document !== 'undefined') {
      document.addEventListener('pointerlockchange', this._onPointerLockChange);
    }
  }

  _applyLookDelta(dx, dy, baseSensitivity) {
    this._idleMouseTimer = 0;

    if (this.mode === 'interior') {
      this._interiorYawOffset = wrapAngle(this._interiorYawOffset - dx * baseSensitivity * 1.15);
      this._interiorPitchOffset = THREE.MathUtils.clamp(
        this._interiorPitchOffset + dy * baseSensitivity * 0.9,
        -0.65,
        0.75
      );
      return;
    }

    const zoomScale = this.mode === 'gunner'
      ? THREE.MathUtils.clamp(this._gunnerFov / GUNNER_FOV_MAX, 0.35, 1.0)
      : 1.0;
    const sens = baseSensitivity * zoomScale;

    this.yaw = wrapAngle(this.yaw - dx * sens);
    // Mouse up (dy < 0) pitches aim UP (+pitch)
    this.pitch = THREE.MathUtils.clamp(this.pitch - dy * sens, MIN_PITCH, MAX_PITCH);
  }

  /** @returns {boolean} */
  wasRecentDrag() {
    return this._dragMoved;
  }

  /**
   * Explicitly set camera yaw/pitch/distance/heightOffset.
   * @param {{ yaw?: number, pitch?: number, distance?: number, heightOffset?: number }} [opts]
   */
  setView({ yaw, pitch, distance, heightOffset } = {}) {
    if (typeof yaw === 'number' && Number.isFinite(yaw)) this.yaw = wrapAngle(yaw);
    if (typeof pitch === 'number' && Number.isFinite(pitch)) {
      this.pitch = THREE.MathUtils.clamp(pitch, MIN_PITCH, MAX_PITCH);
    }
    if (typeof distance === 'number' && Number.isFinite(distance)) {
      this._targetDistance = THREE.MathUtils.clamp(distance, this._minDist, this._maxDist);
      this.distance = this._targetDistance;
      this._defaultDist = this._targetDistance;
      this._lastDefaultDist = distance;
    }
    if (typeof heightOffset === 'number' && Number.isFinite(heightOffset)) {
      this._targetHeight = heightOffset;
    }
  }

  /**
   * Snap camera immediately to target position without damping lag.
   * @param {THREE.Vector3|null} [targetPos]
   * @param {((x: number, z: number, y?: number) => number)|null} [queryGroundY]
   */
  snapTo(targetPos = null, queryGroundY = null) {
    if (targetPos) this._targetPos.copy(targetPos);
    this._initialized = false;
    this.update(0.016, queryGroundY);
  }

  /**
   * Switch between 'chase' | 'gunner' | 'interior'.
   * @param {'chase'|'gunner'|'interior'} mode
   * @returns {string}
   */
  setMode(mode) {
    if (!CAMERA_MODES.includes(mode)) return this.mode;
    const prev = this.mode;
    if (prev === mode) return this.mode;

    this.mode = mode;
    this._idleMouseTimer = 0;

    if (mode === 'interior') {
      this._interiorYawOffset = 0;
      this._interiorPitchOffset = 0;
      this._interiorDistScale = 1.0;
      this._interiorTargetDistScale = 1.0;
      this._initialized = false;
    } else if (mode === 'gunner' || prev === 'gunner') {
      this._initialized = false;
    }

    this.onModeChange(this.mode, prev);
    return this.mode;
  }

  /** @returns {string} */
  cycleMode() {
    const idx = CAMERA_MODES.indexOf(this.mode);
    const next = CAMERA_MODES[(idx + 1) % CAMERA_MODES.length];
    return this.setMode(next);
  }

  /** @param {boolean} paused */
  setPaused(paused) {
    this._paused = Boolean(paused);
  }

  togglePointerLock() {
    if (this.isPointerLocked) {
      if (typeof document !== 'undefined' && document.exitPointerLock) document.exitPointerLock();
    } else if (this.domElement && this.domElement.requestPointerLock) {
      const res = this.domElement.requestPointerLock();
      if (res && typeof res.catch === 'function') res.catch(() => {});
    }
  }

  exitPointerLock() {
    if (this.isPointerLocked && typeof document !== 'undefined' && document.exitPointerLock) {
      document.exitPointerLock();
    }
  }

  /** @param {number} [headingYaw] */
  resetView(headingYaw = this._targetHeadingYaw) {
    if (typeof headingYaw === 'number' && Number.isFinite(headingYaw)) {
      this.yaw = wrapAngle(headingYaw);
      this._targetHeadingYaw = this.yaw;
    }
    this.pitch = -0.16;
    this._targetDistance = THREE.MathUtils.clamp(this._defaultDist, this._minDist, this._maxDist);
    this.distance = this._targetDistance;
    this._gunnerTargetFov = GUNNER_FOV_DEFAULT;
    this._gunnerFov = GUNNER_FOV_DEFAULT;
    this._interiorYawOffset = 0;
    this._interiorPitchOffset = 0;
    this._interiorDistScale = 1.0;
    this._interiorTargetDistScale = 1.0;
    this._idleMouseTimer = 0;
    this._shakeIntensity = 0;
    this._initialized = false;
  }

  /**
   * Update follow target world position, heading, speed, and optional framing bounds.
   * @param {THREE.Vector3} pos3
   * @param {number} [headingYaw=0]
   * @param {number} [speedMps=0]
   * @param {{ targetHeight?: number, minDist?: number, maxDist?: number, defaultDist?: number }|null} [opts]
   */
  setTarget(pos3, headingYaw = 0, speedMps = 0, opts = null) {
    if (pos3) {
      this._targetPos.copy(pos3);
    }
    if (typeof headingYaw === 'number' && Number.isFinite(headingYaw)) {
      this._targetHeadingYaw = wrapAngle(headingYaw);
    }
    if (typeof speedMps === 'number' && Number.isFinite(speedMps)) {
      this._targetSpeedMps = speedMps;
    }
    if (opts) {
      if (typeof opts.targetHeight === 'number' && Number.isFinite(opts.targetHeight)) {
        this._targetHeight = opts.targetHeight;
      }
      if (typeof opts.minDist === 'number' && Number.isFinite(opts.minDist)) {
        this._minDist = Math.max(1.5, opts.minDist);
      }
      if (typeof opts.maxDist === 'number' && Number.isFinite(opts.maxDist)) {
        this._maxDist = Math.max(this._minDist + 1.0, opts.maxDist);
      }
      if (typeof opts.defaultDist === 'number' && Number.isFinite(opts.defaultDist)) {
        this._defaultDist = THREE.MathUtils.clamp(opts.defaultDist, this._minDist, this._maxDist);
        if (this._lastDefaultDist !== opts.defaultDist) {
          this._lastDefaultDist = opts.defaultDist;
          this._targetDistance = this._defaultDist;
        }
      }
      this._targetDistance = THREE.MathUtils.clamp(this._targetDistance, this._minDist, this._maxDist);
    }
  }

  /**
   * Inject live 1P optical gunner anchor (pass null to clear).
   * @param {THREE.Vector3|null} pos3
   * @param {THREE.Vector3|null} dir3
   */
  setGunnerAnchor(pos3, dir3) {
    if (!pos3 || !dir3) {
      this._hasGunnerAnchor = false;
      return;
    }
    this._gunnerPos.copy(pos3);
    this._gunnerDir.copy(dir3);
    const lenSq = this._gunnerDir.lengthSq();
    if (lenSq > 1e-8) {
      this._gunnerDir.divideScalar(Math.sqrt(lenSq));
    } else {
      this._gunnerDir.set(Math.cos(this.yaw), 0, -Math.sin(this.yaw));
    }
    this._hasGunnerAnchor = true;
  }

  /**
   * Inject live open-top interior close-up anchor (pass null to clear).
   * @param {THREE.Vector3|null} pos3
   * @param {THREE.Vector3|null} lookPos3
   */
  setInteriorAnchor(pos3, lookPos3) {
    if (!pos3 || !lookPos3) {
      this._hasInteriorAnchor = false;
      return;
    }
    this._interiorPos.copy(pos3);
    this._interiorLook.copy(lookPos3);
    this._hasInteriorAnchor = true;
  }

  /**
   * Add transient damped camera shake impulse (e.g. cannon fire, explosion).
   * @param {number} [intensity=0.35]
   */
  addShake(intensity = 0.35) {
    if (!Number.isFinite(intensity) || intensity <= 0) return;
    this._shakeIntensity = Math.min(1.85, this._shakeIntensity + intensity);
    this._shakePhase += 1.37;
  }

  /** @param {THREE.Vector3} out */
  getForwardXZ(out) {
    return out.set(Math.cos(this.yaw), 0, -Math.sin(this.yaw));
  }

  /** @param {THREE.Vector3} out */
  getRightXZ(out) {
    return out.set(Math.sin(this.yaw), 0, Math.cos(this.yaw));
  }

  /**
   * @param {THREE.Vector3} originOut
   * @param {THREE.Vector3} dirOut
   * @returns {THREE.Vector3}
   */
  getAimWorldRay(originOut, dirOut) {
    const cosP = Math.cos(this.pitch);
    dirOut.set(
      cosP * Math.cos(this.yaw),
      Math.sin(this.pitch),
      -cosP * Math.sin(this.yaw)
    ).normalize();
    originOut.copy(this.camera.position);
    return dirOut;
  }

  _setFovSmooth(targetFov, step, rate) {
    const nextFov = this._initialized
      ? this.camera.fov + (targetFov - this.camera.fov) * (1 - Math.exp(-rate * step))
      : targetFov;
    if (Math.abs(nextFov - this.camera.fov) > 0.01) {
      this.camera.fov = nextFov;
      this.camera.updateProjectionMatrix();
    }
  }

  _clampAboveGround(vec3, queryGroundY) {
    if (typeof queryGroundY === 'function') {
      const groundY = queryGroundY(vec3.x, vec3.z, vec3.y);
      const minY = (Number.isFinite(groundY) ? groundY : 0) + GROUND_CLEARANCE;
      if (vec3.y < minY) vec3.y = minY;
    } else if (vec3.y < GROUND_CLEARANCE) {
      vec3.y = GROUND_CLEARANCE;
    }
  }

  _updateShake(step, forwardDir, posScale, lookScale) {
    if (this._shakeIntensity <= 0.0008) {
      this._shakeIntensity = 0;
      this._shakeOffset.set(0, 0, 0);
      this._shakeLookOffset.set(0, 0, 0);
      return;
    }

    if (!this._paused) {
      this._shakePhase += step * 44.0;
      this._shakeIntensity *= Math.exp(-8.8 * step);
    }

    const amp = this._shakeIntensity;
    const p = this._shakePhase;

    this._camRight.crossVectors(forwardDir, this._worldUp);
    if (this._camRight.lengthSq() < 1e-6) {
      this._camRight.set(1, 0, 0);
    } else {
      this._camRight.normalize();
    }
    this._camUp.crossVectors(this._camRight, forwardDir).normalize();

    const sx = (Math.sin(p * 1.13) * 0.65 + Math.cos(p * 2.41) * 0.35) * amp * posScale;
    const sy = (Math.cos(p * 1.47) * 0.65 + Math.sin(p * 2.89) * 0.35) * amp * posScale;
    const sz = -Math.abs(Math.sin(p * 0.91)) * amp * posScale * 0.85;

    this._shakeOffset
      .copy(this._camRight).multiplyScalar(sx)
      .addScaledVector(this._camUp, sy)
      .addScaledVector(forwardDir, sz);

    const lx = Math.sin(p * 1.79) * amp * lookScale;
    const ly = Math.cos(p * 1.31) * amp * lookScale;
    this._shakeLookOffset
      .copy(this._camRight).multiplyScalar(lx)
      .addScaledVector(this._camUp, ly);
  }

  /**
   * Advance camera simulation one frame.
   * @param {number} dt Delta time in seconds
   * @param {((x: number, z: number, y?: number) => number)|null} [queryGroundY=null]
   */
  update(dt, queryGroundY = null) {
    const step = Math.min(Math.max(dt || 0.016, 0.001), 0.05);

    if (this.mode === 'gunner') {
      this._updateGunner(step, queryGroundY);
      return;
    }
    if (this.mode === 'interior') {
      this._updateInterior(step, queryGroundY);
      return;
    }
    this._updateChase(step, queryGroundY);
  }

  _updateChase(step, queryGroundY) {
    if (!this._paused && !this._pointerDown) {
      this._idleMouseTimer += step;
    }

    const absSpeed = Math.abs(this._targetSpeedMps);
    if (
      !this._paused &&
      !this._pointerDown &&
      absSpeed > AUTO_RECENTER_SPEED_THRESHOLD &&
      this._idleMouseTimer >= AUTO_RECENTER_DELAY
    ) {
      const yawDiff = wrapAngle(this._targetHeadingYaw - this.yaw);
      const speedFactor = THREE.MathUtils.clamp((absSpeed - AUTO_RECENTER_SPEED_THRESHOLD) / 6.0, 0.4, 1.5);
      const recenterLerp = 1 - Math.exp(-3.4 * speedFactor * step);
      this.yaw = wrapAngle(this.yaw + yawDiff * recenterLerp);
    }

    const distAlpha = 1 - Math.exp(-11.0 * step);
    this.distance += (this._targetDistance - this.distance) * distAlpha;

    const cosP = Math.cos(this.pitch);
    this._aimDir.set(
      cosP * Math.cos(this.yaw),
      Math.sin(this.pitch),
      -cosP * Math.sin(this.yaw)
    );

    this._pivot.set(
      this._targetPos.x,
      this._targetPos.y + this._targetHeight,
      this._targetPos.z
    );

    this._desiredPos.copy(this._pivot).addScaledVector(this._aimDir, -this.distance);
    this._clampAboveGround(this._desiredPos, queryGroundY);

    if (!this._initialized || this._paused) {
      this._currentPos.copy(this._desiredPos);
      this._initialized = true;
    } else {
      const posAlpha = 1 - Math.exp(-14.0 * step);
      this._currentPos.lerp(this._desiredPos, posAlpha);
      this._clampAboveGround(this._currentPos, queryGroundY);
    }

    this._updateShake(step, this._aimDir, 0.24, 0.55);

    this.camera.position.copy(this._currentPos).add(this._shakeOffset);
    this._clampAboveGround(this.camera.position, queryGroundY);

    this._lookAt
      .copy(this._pivot)
      .addScaledVector(this._aimDir, 22.0)
      .add(this._shakeLookOffset);
    this.camera.lookAt(this._lookAt);

    const speedNorm = THREE.MathUtils.clamp(absSpeed / CHASE_FOV_TOP_SPEED, 0, 1);
    const desiredFov = CHASE_FOV_REST + (CHASE_FOV_MAX - CHASE_FOV_REST) * speedNorm;
    this._setFovSmooth(desiredFov, step, 6.5);
  }

  _updateGunner(step, queryGroundY) {
    const fovAlpha = 1 - Math.exp(-12.0 * step);
    this._gunnerFov += (this._gunnerTargetFov - this._gunnerFov) * fovAlpha;
    this._setFovSmooth(this._gunnerFov, step, 18.0);

    if (this._hasGunnerAnchor) {
      this._desiredPos.copy(this._gunnerPos);
      this._aimDir.copy(this._gunnerDir);
    } else {
      const cosP = Math.cos(this.pitch);
      this._aimDir.set(
        cosP * Math.cos(this.yaw),
        Math.sin(this.pitch),
        -cosP * Math.sin(this.yaw)
      );
      this._desiredPos.set(
        this._targetPos.x,
        this._targetPos.y + this._targetHeight + 0.55,
        this._targetPos.z
      );
    }

    this._currentPos.copy(this._desiredPos);
    this._initialized = true;

    const zoomDamp = THREE.MathUtils.clamp(this._gunnerFov / GUNNER_FOV_MAX, 0.45, 1.0);
    this._updateShake(step, this._aimDir, 0.08 * zoomDamp, 1.35 * zoomDamp);

    this.camera.position.copy(this._currentPos).add(this._shakeOffset);
    this._clampAboveGround(this.camera.position, queryGroundY);

    this._lookAt
      .copy(this._currentPos)
      .addScaledVector(this._aimDir, 80.0)
      .add(this._shakeLookOffset);
    this.camera.lookAt(this._lookAt);
  }

  _updateInterior(step, queryGroundY) {
    const scaleAlpha = 1 - Math.exp(-12.0 * step);
    this._interiorDistScale += (this._interiorTargetDistScale - this._interiorDistScale) * scaleAlpha;

    if (this._hasInteriorAnchor) {
      this._lookAt.copy(this._interiorLook);
      this._interiorOffset.subVectors(this._interiorPos, this._interiorLook);
    } else {
      this._lookAt.set(
        this._targetPos.x,
        this._targetPos.y + this._targetHeight * 0.85,
        this._targetPos.z
      );
      this._interiorOffset.set(-1.55, 1.35, 1.15);
    }

    let radius = this._interiorOffset.length();
    if (radius < 0.25) {
      this._interiorOffset.set(-1.2, 1.1, 0.9);
      radius = this._interiorOffset.length();
    }

    const baseHoriz = Math.hypot(this._interiorOffset.x, this._interiorOffset.z);
    const baseAz = Math.atan2(-this._interiorOffset.z, this._interiorOffset.x);
    const baseElev = Math.atan2(this._interiorOffset.y, Math.max(baseHoriz, 1e-4));

    const az = wrapAngle(baseAz + this._interiorYawOffset);
    const elev = THREE.MathUtils.clamp(
      baseElev + this._interiorPitchOffset,
      INTERIOR_MIN_ELEV,
      INTERIOR_MAX_ELEV
    );
    const scaledRadius = radius * this._interiorDistScale;

    const cosE = Math.cos(elev);
    this._desiredPos.set(
      this._lookAt.x + scaledRadius * cosE * Math.cos(az),
      this._lookAt.y + scaledRadius * Math.sin(elev),
      this._lookAt.z - scaledRadius * cosE * Math.sin(az)
    );
    this._clampAboveGround(this._desiredPos, queryGroundY);

    if (!this._initialized || this._paused) {
      this._currentPos.copy(this._desiredPos);
      this._initialized = true;
    } else {
      const alpha = 1 - Math.exp(-16.0 * step);
      this._currentPos.lerp(this._desiredPos, alpha);
      this._clampAboveGround(this._currentPos, queryGroundY);
    }

    this._aimDir.subVectors(this._lookAt, this._currentPos);
    if (this._aimDir.lengthSq() > 1e-6) {
      this._aimDir.normalize();
    } else {
      this._aimDir.set(0, -1, 0);
    }

    this._updateShake(step, this._aimDir, 0.06, 0.08);

    this.camera.position.copy(this._currentPos).add(this._shakeOffset);
    this._clampAboveGround(this.camera.position, queryGroundY);

    this._pivot.copy(this._lookAt).add(this._shakeLookOffset);
    this.camera.lookAt(this._pivot);

    this._setFovSmooth(INTERIOR_FOV, step, 10.0);
  }

  dispose() {
    this.exitPointerLock();
    if (this.domElement) {
      this.domElement.removeEventListener('pointerdown', this._onPointerDown);
      this.domElement.removeEventListener('wheel', this._onWheel);
    }
    if (typeof window !== 'undefined') {
      window.removeEventListener('pointermove', this._onPointerMove);
      window.removeEventListener('pointerup', this._onPointerUp);
    }
    if (typeof document !== 'undefined') {
      document.removeEventListener('pointerlockchange', this._onPointerLockChange);
    }
  }
}
