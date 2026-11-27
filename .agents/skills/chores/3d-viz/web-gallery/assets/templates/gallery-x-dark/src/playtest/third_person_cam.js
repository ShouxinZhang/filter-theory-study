import * as THREE from 'three';

const MIN_PITCH = -0.58;
const MAX_PITCH = 0.72;
const MIN_DIST = 3.0;
const MAX_DIST = 28.0;

/**
 * Smooth spring third-person action chase camera with mouse-drag + optional Pointer Lock (M),
 * wheel zoom, terrain anti-clip clamping, and zero per-frame allocations.
 *
 * Coordinate convention (matches Three.js right-handed +X forward):
 * - yaw = 0 -> looking along +X; +yaw rotates CCW toward -Z (left)
 * - pitch > 0 -> aiming UP (+Y); pitch < 0 -> aiming DOWN (-Y)
 */
export class ThirdPersonCamera {
  constructor(camera, domElement, { onPointerLockChange } = {}) {
    this.camera = camera;
    this.domElement = domElement;
    this.onPointerLockChange = onPointerLockChange || (() => {});

    this.yaw = 0;
    this.pitch = -0.18;
    this.distance = 8.5;
    this.targetDistance = 8.5;
    this.heightOffset = 1.65;
    this.shoulderOffset = 0.0;

    this.isPointerLocked = false;
    this.isDragging = false;
    this._pointerDown = false;
    this._dragMoved = false;
    this._lastX = 0;
    this._lastY = 0;
    this._downX = 0;
    this._downY = 0;

    // Pre-allocated scratch vectors (zero per-frame GC)
    this._pivot = new THREE.Vector3();
    this._aimDir = new THREE.Vector3(1, 0, 0);
    this._rightXZ = new THREE.Vector3(0, 0, 1);
    this._desiredPos = new THREE.Vector3();
    this._currentPos = new THREE.Vector3(-8, 4, 0);
    this._lookAt = new THREE.Vector3();
    this._initialized = false;

    this._bindEvents();
  }

  _bindEvents() {
    this._onPointerDown = (e) => {
      if (e.button !== 0 && e.button !== 1) return;
      this._pointerDown = true;
      this._dragMoved = false;
      this.isDragging = false;
      this._lastX = e.clientX;
      this._lastY = e.clientY;
      this._downX = e.clientX;
      this._downY = e.clientY;
    };

    this._onPointerMove = (e) => {
      if (this.isPointerLocked) {
        this._applyLookDelta(e.movementX || 0, e.movementY || 0, 0.0024);
        return;
      }
      if (!this._pointerDown) return;
      const dx = e.clientX - this._lastX;
      const dy = e.clientY - this._lastY;
      this._lastX = e.clientX;
      this._lastY = e.clientY;

      if (!this._dragMoved) {
        const total = Math.hypot(e.clientX - this._downX, e.clientY - this._downY);
        if (total > 5) {
          this._dragMoved = true;
          this.isDragging = true;
        }
      }
      if (this._dragMoved) {
        this._applyLookDelta(dx, dy, 0.0045);
      }
    };

    this._onPointerUp = () => {
      this._pointerDown = false;
      this.isDragging = false;
    };

    this._onWheel = (e) => {
      e.preventDefault();
      const step = Math.sign(e.deltaY) * Math.max(0.65, this.targetDistance * 0.11);
      this.targetDistance = THREE.MathUtils.clamp(this.targetDistance + step, MIN_DIST, MAX_DIST);
    };

    this._onPointerLockChange = () => {
      this.isPointerLocked = document.pointerLockElement === this.domElement;
      this.onPointerLockChange(this.isPointerLocked);
    };

    this.domElement.addEventListener('pointerdown', this._onPointerDown);
    window.addEventListener('pointermove', this._onPointerMove);
    window.addEventListener('pointerup', this._onPointerUp);
    this.domElement.addEventListener('wheel', this._onWheel, { passive: false });
    document.addEventListener('pointerlockchange', this._onPointerLockChange);
  }

  _applyLookDelta(dx, dy, sensitivity) {
    this.yaw -= dx * sensitivity;
    // Normalize yaw into [-PI, PI]
    if (this.yaw > Math.PI) this.yaw -= Math.PI * 2;
    if (this.yaw < -Math.PI) this.yaw += Math.PI * 2;
    // Mouse up (dy < 0) pitches aim UP (+pitch)
    this.pitch = THREE.MathUtils.clamp(this.pitch - dy * sensitivity, MIN_PITCH, MAX_PITCH);
  }

  wasRecentDrag() {
    return this._dragMoved;
  }

  togglePointerLock() {
    if (this.isPointerLocked) {
      if (document.exitPointerLock) document.exitPointerLock();
    } else if (this.domElement.requestPointerLock) {
      const res = this.domElement.requestPointerLock();
      if (res && typeof res.catch === 'function') res.catch(() => {});
    }
  }

  exitPointerLock() {
    if (this.isPointerLocked && document.exitPointerLock) {
      document.exitPointerLock();
    }
  }

  setView({ yaw, pitch, distance, heightOffset, shoulderOffset } = {}) {
    if (typeof yaw === 'number') this.yaw = yaw;
    if (typeof pitch === 'number') this.pitch = THREE.MathUtils.clamp(pitch, MIN_PITCH, MAX_PITCH);
    if (typeof distance === 'number') {
      this.targetDistance = THREE.MathUtils.clamp(distance, MIN_DIST, MAX_DIST);
      this.distance = this.targetDistance;
    }
    if (typeof heightOffset === 'number') this.heightOffset = heightOffset;
    if (typeof shoulderOffset === 'number') this.shoulderOffset = shoulderOffset;
  }

  snapTo(targetPos, groundQueryFn = null) {
    this._initialized = false;
    this.update(0.016, targetPos, groundQueryFn, false);
  }

  getForwardXZ(out) {
    return out.set(Math.cos(this.yaw), 0, -Math.sin(this.yaw));
  }

  getRightXZ(out) {
    return out.set(Math.sin(this.yaw), 0, Math.cos(this.yaw));
  }

  getAimWorldRay(outOrigin, outDir) {
    const cosP = Math.cos(this.pitch);
    outDir.set(
      cosP * Math.cos(this.yaw),
      Math.sin(this.pitch),
      -cosP * Math.sin(this.yaw)
    ).normalize();
    outOrigin.copy(this.camera.position);
    return outDir;
  }

  update(dt, targetPos, groundQueryFn = null, paused = false) {
    const step = Math.min(Math.max(dt, 0.001), 0.05);
    this.distance += (this.targetDistance - this.distance) * Math.min(1, step * 10);

    const cosP = Math.cos(this.pitch);
    this._aimDir.set(
      cosP * Math.cos(this.yaw),
      Math.sin(this.pitch),
      -cosP * Math.sin(this.yaw)
    );
    this._rightXZ.set(Math.sin(this.yaw), 0, Math.cos(this.yaw));

    // Pivot slightly above actor base
    this._pivot.set(
      targetPos.x + this._rightXZ.x * this.shoulderOffset,
      targetPos.y + this.heightOffset,
      targetPos.z + this._rightXZ.z * this.shoulderOffset
    );

    // Camera sits behind pivot along -aimDir
    this._desiredPos.copy(this._pivot).addScaledVector(this._aimDir, -this.distance);

    // Terrain anti-clip clamp
    if (typeof groundQueryFn === 'function') {
      const groundY = groundQueryFn(this._desiredPos.x, this._desiredPos.z, this._desiredPos.y);
      const minY = (Number.isFinite(groundY) ? groundY : 0) + 0.55;
      if (this._desiredPos.y < minY) {
        this._desiredPos.y = minY;
      }
    } else if (this._desiredPos.y < 0.55) {
      this._desiredPos.y = 0.55;
    }

    if (!this._initialized || paused) {
      this._currentPos.copy(this._desiredPos);
      this._initialized = true;
    } else {
      const smooth = 1 - Math.exp(-14 * step);
      this._currentPos.lerp(this._desiredPos, smooth);
    }

    this.camera.position.copy(this._currentPos);
    // Look slightly ahead along aim ray so crosshair aligns cleanly with world aim!
    this._lookAt.copy(this._pivot).addScaledVector(this._aimDir, 18.0);
    this.camera.lookAt(this._lookAt);
  }

  dispose() {
    this.exitPointerLock();
    this.domElement.removeEventListener('pointerdown', this._onPointerDown);
    window.removeEventListener('pointermove', this._onPointerMove);
    window.removeEventListener('pointerup', this._onPointerUp);
    this.domElement.removeEventListener('wheel', this._onWheel);
    document.removeEventListener('pointerlockchange', this._onPointerLockChange);
  }
}
