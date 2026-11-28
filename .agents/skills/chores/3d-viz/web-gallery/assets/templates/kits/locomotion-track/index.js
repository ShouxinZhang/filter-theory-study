/**
 * @module @viz3d/kit-locomotion-track
 * Differential tracked vehicle locomotion (154-node TrackInspectionLoop L/R split,
 * exact 15.15567 m M1A1 circuit, torsion-bar 2nd-order hull suspension, terrain slope alignment).
 * Zero coupling to weapons, camera rig, or gallery/playtest hosts.
 */
import * as THREE from 'three';

/** Exact verified M1A1 electromechanical track & wheel defaults. */
export const TRACK_DEFAULTS = Object.freeze({
  halfTrackM: 1.52,
  trackCircuitLenM: 15.155670055942,
  roadWheelRadiusM: 0.365,
  frontWheelRadiusM: 0.327,
  rearWheelRadiusM: 0.360,
  maxSpeed: 12.5,
  sprintSpeed: 16.5,
  accelRate: 14.0,
  brakeDecelRate: 18.0,
  turnRateMax: 1.15,
  suspPitchK: 34.0,
  suspPitchC: 7.8,
  suspRollK: 42.0,
  suspRollC: 8.8,
  suspMaxRad: 0.12,
});

const LEFT_TRACK_RE = /_L(?:_|$)/;
const RIGHT_TRACK_RE = /_R(?:_|$)/;
const FALLBACK_WHEEL_RE = /^(?:RoadWheel|FrontWheel|RearWheel)/i;

function wrapAngle(rad) {
  let a = rad;
  while (a > Math.PI) a -= Math.PI * 2;
  while (a < -Math.PI) a += Math.PI * 2;
  return a;
}

function wrapPositive(val, span) {
  if (span <= 0) return 0;
  return ((val % span) + span) % span;
}

function getClipActiveBounds(clip) {
  let tMin = Infinity;
  let tMax = -Infinity;
  const tracks = clip?.tracks || [];
  for (let i = 0; i < tracks.length; i++) {
    const times = tracks[i].times;
    if (!times || times.length === 0) continue;
    if (times[0] < tMin) tMin = times[0];
    const last = times[times.length - 1];
    if (last > tMax) tMax = last;
  }
  if (!Number.isFinite(tMin) || !Number.isFinite(tMax) || tMax <= tMin) {
    const dur = Math.max(clip?.duration || 0, 0.001);
    return { start: 0, end: dur, span: dur };
  }
  return { start: tMin, end: tMax, span: Math.max(tMax - tMin, 0.001) };
}

function extractTrackNodeName(trackName) {
  if (!trackName) return '';
  const dotIdx = trackName.indexOf('.');
  return dotIdx >= 0 ? trackName.slice(0, dotIdx) : trackName;
}

/**
 * Low-level differential track & road-wheel drive engine.
 * Splits a cyclic `TrackInspectionLoop` clip into independent L/R scrubbed AnimationActions
 * matching exact track circuit length (`15.155670055942 m` for M1A1), with automatic
 * road-wheel direct-spin fallback when no track clip exists.
 */
export class DifferentialTrackDrive {
  /**
   * @param {{
   *   root: THREE.Object3D,
   *   animations?: Array<THREE.AnimationClip>,
   *   clipName?: string,
   *   halfTrackM?: number,
   *   trackCircuitLenM?: number,
   *   roadWheelRadiusM?: number,
   *   frontWheelRadiusM?: number,
   *   rearWheelRadiusM?: number,
   * }} options
   */
  constructor({
    root,
    animations = [],
    clipName = 'TrackInspectionLoop',
    halfTrackM = TRACK_DEFAULTS.halfTrackM,
    trackCircuitLenM = TRACK_DEFAULTS.trackCircuitLenM,
    roadWheelRadiusM = TRACK_DEFAULTS.roadWheelRadiusM,
    frontWheelRadiusM = TRACK_DEFAULTS.frontWheelRadiusM,
    rearWheelRadiusM = TRACK_DEFAULTS.rearWheelRadiusM,
  } = {}) {
    this.root = root || null;
    this.animations = Array.isArray(animations) ? animations : [];
    this.clipName = clipName;
    this.halfTrackM = halfTrackM;
    this.trackCircuitLenM = trackCircuitLenM;
    this.roadWheelRadiusM = roadWheelRadiusM;
    this.frontWheelRadiusM = frontWheelRadiusM;
    this.rearWheelRadiusM = rearWheelRadiusM;

    this._mixer = null;
    this._actionL = null;
    this._actionR = null;
    this._timeStart = 0;
    this._timeSpan = 8.0;
    this._phaseL = 0;
    this._phaseR = 0;
    this._fallbackWheels = [];
    this.hasTrackClip = false;
    this.trackNodeCount = 0;

    this._setup();
  }

  _setup() {
    if (!this.root) return;

    let inspectionClip = null;
    for (let i = 0; i < this.animations.length; i++) {
      if (this.animations[i]?.name === this.clipName) {
        inspectionClip = this.animations[i];
        break;
      }
    }

    if (inspectionClip && Array.isArray(inspectionClip.tracks) && inspectionClip.tracks.length > 0) {
      const leftTracks = [];
      const rightTracks = [];
      const uniqueNodes = new Set();

      for (let i = 0; i < inspectionClip.tracks.length; i++) {
        const track = inspectionClip.tracks[i];
        const nodeName = extractTrackNodeName(track.name);
        if (LEFT_TRACK_RE.test(nodeName)) {
          leftTracks.push(track.clone());
          uniqueNodes.add(nodeName);
        } else if (RIGHT_TRACK_RE.test(nodeName)) {
          rightTracks.push(track.clone());
          uniqueNodes.add(nodeName);
        }
      }

      if (leftTracks.length > 0 && rightTracks.length > 0) {
        const bounds = getClipActiveBounds(inspectionClip);
        this._timeStart = bounds.start;
        this._timeSpan = bounds.span;
        this.trackNodeCount = uniqueNodes.size;

        const trackClipL = new THREE.AnimationClip(`${this.clipName}_L`, inspectionClip.duration, leftTracks);
        const trackClipR = new THREE.AnimationClip(`${this.clipName}_R`, inspectionClip.duration, rightTracks);

        this._mixer = new THREE.AnimationMixer(this.root);
        this._actionL = this._mixer.clipAction(trackClipL);
        this._actionR = this._mixer.clipAction(trackClipR);

        this._actionL.setLoop(THREE.LoopRepeat, Infinity);
        this._actionR.setLoop(THREE.LoopRepeat, Infinity);
        this._actionL.clampWhenFinished = false;
        this._actionR.clampWhenFinished = false;

        this._actionL.play();
        this._actionR.play();
        this._actionL.paused = true;
        this._actionR.paused = true;
        this._actionL.time = this._timeStart;
        this._actionR.time = this._timeStart;
        this._mixer.update(0);
        this.hasTrackClip = true;
        return;
      }
    }

    // Fallback: direct local-Z wheel spin (-ds / r)
    this.root.traverse((obj) => {
      if (!obj.name || !FALLBACK_WHEEL_RE.test(obj.name)) return;
      const side = LEFT_TRACK_RE.test(obj.name) ? 'L' : (RIGHT_TRACK_RE.test(obj.name) ? 'R' : 'C');
      let radius = this.roadWheelRadiusM;
      if (/^FrontWheel/i.test(obj.name)) radius = this.frontWheelRadiusM;
      else if (/^RearWheel/i.test(obj.name)) radius = this.rearWheelRadiusM;
      this._fallbackWheels.push({ node: obj, side, radius });
    });
    this.trackNodeCount = this._fallbackWheels.length;
  }

  /**
   * Step differential left/right track phases given linear speed (m/s) and yaw rate (rad/s).
   * @param {number} dt Seconds
   * @param {number} speedMps Forward speed along heading (+X)
   * @param {number} yawRateRad Yaw angular velocity (+CCW left)
   */
  update(dt, speedMps, yawRateRad) {
    const vL = speedMps - yawRateRad * this.halfTrackM;
    const vR = speedMps + yawRateRad * this.halfTrackM;

    if (this._mixer && this._actionL && this._actionR) {
      const timePerMeter = this._timeSpan / this.trackCircuitLenM;
      this._phaseL = wrapPositive(this._phaseL + vL * dt * timePerMeter, this._timeSpan);
      this._phaseR = wrapPositive(this._phaseR + vR * dt * timePerMeter, this._timeSpan);
      this._actionL.time = this._timeStart + this._phaseL;
      this._actionR.time = this._timeStart + this._phaseR;
      this._mixer.update(0);
      return;
    }

    if (this._fallbackWheels.length > 0) {
      const dsL = vL * dt;
      const dsR = vR * dt;
      const dsC = speedMps * dt;
      for (let i = 0; i < this._fallbackWheels.length; i++) {
        const w = this._fallbackWheels[i];
        const ds = w.side === 'L' ? dsL : (w.side === 'R' ? dsR : dsC);
        w.node.rotation.z -= ds / w.radius;
      }
    }
  }

  reset() {
    this._phaseL = 0;
    this._phaseR = 0;
    if (this._mixer && this._actionL && this._actionR) {
      this._actionL.time = this._timeStart;
      this._actionR.time = this._timeStart;
      this._mixer.update(0);
    }
  }

  dispose() {
    if (this._mixer) {
      this._mixer.stopAllAction();
      if (this.root) this._mixer.uncacheRoot(this.root);
      this._mixer = null;
    }
    this._actionL = null;
    this._actionR = null;
    this._fallbackWheels.length = 0;
  }
}

/**
 * Second-order spring-damper torsion-bar hull suspension (pitch & roll + directional recoil kicks).
 */
export class TorsionBarSuspension {
  /**
   * @param {{
   *   pitchK?: number,
   *   pitchC?: number,
   *   rollK?: number,
   *   rollC?: number,
   *   maxRad?: number,
   *   pitchAccelGain?: number,
   *   rollCentripetalGain?: number,
   * }} [options]
   */
  constructor({
    pitchK = TRACK_DEFAULTS.suspPitchK,
    pitchC = TRACK_DEFAULTS.suspPitchC,
    rollK = TRACK_DEFAULTS.suspRollK,
    rollC = TRACK_DEFAULTS.suspRollC,
    maxRad = TRACK_DEFAULTS.suspMaxRad,
    pitchAccelGain = 0.0026,
    rollCentripetalGain = 0.0042,
  } = {}) {
    this.pitchK = pitchK;
    this.pitchC = pitchC;
    this.rollK = rollK;
    this.rollC = rollC;
    this.maxRad = maxRad;
    this.pitchAccelGain = pitchAccelGain;
    this.rollCentripetalGain = rollCentripetalGain;

    this.pitch = 0;
    this.pitchVel = 0;
    this.roll = 0;
    this.rollVel = 0;
  }

  /**
   * Inject directional firing recoil impulse aligned with turret azimuth relative to hull.
   * @param {number} turretYawRad Azimuth relative to hull forward (0 = forward, +PI/2 = left)
   * @param {number} [pitchKick=0.52]
   * @param {number} [rollKick=0.62]
   */
  applyRecoilImpulse(turretYawRad = 0, pitchKick = 0.52, rollKick = 0.62) {
    this.pitchVel += pitchKick * Math.cos(turretYawRad);
    this.rollVel += rollKick * Math.sin(turretYawRad);
  }

  /**
   * Advance spring-damper ODE by `dt`.
   * @param {number} dt
   * @param {number} longAccelMps2 Longitudinal acceleration (m/s^2)
   * @param {number} lateralFactor `speed * yawRate` (m*rad/s^2)
   */
  update(dt, longAccelMps2, lateralFactor) {
    const eqPitch = THREE.MathUtils.clamp(longAccelMps2 * this.pitchAccelGain, -0.048, 0.048);
    const eqRoll = THREE.MathUtils.clamp(lateralFactor * this.rollCentripetalGain, -0.055, 0.055);

    const pitchAcc = this.pitchK * (eqPitch - this.pitch) - this.pitchC * this.pitchVel;
    const rollAcc = this.rollK * (eqRoll - this.roll) - this.rollC * this.rollVel;
    this.pitchVel += pitchAcc * dt;
    this.rollVel += rollAcc * dt;
    this.pitch = THREE.MathUtils.clamp(this.pitch + this.pitchVel * dt, -this.maxRad, this.maxRad);
    this.roll = THREE.MathUtils.clamp(this.roll + this.rollVel * dt, -this.maxRad, this.maxRad);
  }

  reset() {
    this.pitch = 0;
    this.pitchVel = 0;
    this.roll = 0;
    this.rollVel = 0;
  }
}

/**
 * Complete tracked chassis locomotion controller combining:
 * - Differential 154-node track & road-wheel drive
 * - 2nd-order torsion-bar hull suspension
 * - Terrain ground height & slope normal alignment + horizontal collision
 */
export class TrackedVehicleController {
  /**
   * @param {{
   *   root: THREE.Object3D,
   *   animations?: Array<THREE.AnimationClip>,
   *   world?: Object|null,
   *   hullNodeName?: string,
   *   tiltNodeName?: string,
   *   trackClipName?: string,
   *   collisionRadius?: number,
   *   maxSpeed?: number,
   *   sprintSpeed?: number,
   *   accelRate?: number,
   *   brakeDecelRate?: number,
   *   turnRateMax?: number,
   *   halfTrackM?: number,
   *   trackCircuitLenM?: number,
   * }} options
   */
  constructor({
    root,
    animations = [],
    world = null,
    hullNodeName = 'Hull',
    tiltNodeName = 'M1A1_Root',
    trackClipName = 'TrackInspectionLoop',
    collisionRadius = 1.9,
    maxSpeed = TRACK_DEFAULTS.maxSpeed,
    sprintSpeed = null,
    accelRate = TRACK_DEFAULTS.accelRate,
    brakeDecelRate = TRACK_DEFAULTS.brakeDecelRate,
    turnRateMax = TRACK_DEFAULTS.turnRateMax,
    halfTrackM = TRACK_DEFAULTS.halfTrackM,
    trackCircuitLenM = TRACK_DEFAULTS.trackCircuitLenM,
  } = {}) {
    this.root = root || null;
    this.world = world;
    this.collisionRadius = collisionRadius;

    this.maxSpeed = maxSpeed;
    this.sprintSpeed = typeof sprintSpeed === 'number'
      ? sprintSpeed
      : Math.max(this.maxSpeed * 1.32, TRACK_DEFAULTS.sprintSpeed);
    this.accelRate = accelRate;
    this.brakeDecelRate = brakeDecelRate;
    this.turnRateMax = turnRateMax;

    this.hullNode = hullNodeName ? (this.root?.getObjectByName(hullNodeName) || null) : null;
    const namedTilt = tiltNodeName ? (this.root?.getObjectByName(tiltNodeName) || null) : null;
    this._tiltNode = (namedTilt && namedTilt !== this.root)
      ? namedTilt
      : (this.root?.children?.length === 1 && this.root.children[0] !== this.hullNode
        ? this.root.children[0]
        : null);
    if (!this._tiltNode && this.root) {
      this.root.rotation.order = 'YZX';
    }

    this._tiltBaseX = this._tiltNode ? this._tiltNode.rotation.x : 0;
    this._tiltBaseZ = this._tiltNode ? this._tiltNode.rotation.z : 0;
    this._hullBaseX = this.hullNode ? this.hullNode.rotation.x : 0;
    this._hullBaseZ = this.hullNode ? this.hullNode.rotation.z : 0;

    this.trackDrive = new DifferentialTrackDrive({
      root: this.root,
      animations,
      clipName: trackClipName,
      halfTrackM,
      trackCircuitLenM,
    });
    this.suspension = new TorsionBarSuspension();

    this._spawnPos = new THREE.Vector3();
    if (this.root) this._spawnPos.copy(this.root.position);
    this._spawnYaw = this.root ? (this.root.rotation.y || 0) : 0;

    this.yaw = this._spawnYaw;
    this.speed = 0;
    this.yawRate = 0;
    this.slopePitch = 0;
    this.slopeRoll = 0;
    this._prevResetInput = false;

    this._posOut = new THREE.Vector3();
    this._groundNormal = new THREE.Vector3(0, 1, 0);
    this._bounds = { minX: -54, maxX: 102, minZ: -78, maxZ: 78 };
  }

  /** @param {Object|null} world */
  setWorld(world) {
    this.world = world;
  }

  /** @param {THREE.Vector3} [out] */
  getPosition(out) {
    const target = out || this._posOut;
    if (this.root) target.copy(this.root.position);
    else target.set(0, 0, 0);
    return target;
  }

  getHeadingYaw() {
    return this.yaw;
  }

  getSpeed() {
    return Math.abs(this.speed);
  }

  /**
   * Forward recoil kick from a mounted cannon into torsion-bar hull suspension.
   * @param {number} [turretYawRad=0]
   * @param {number} [pitchKick=0.52]
   * @param {number} [rollKick=0.62]
   */
  applyRecoilImpulse(turretYawRad = 0, pitchKick = 0.52, rollKick = 0.62) {
    this.suspension.applyRecoilImpulse(turretYawRad, pitchKick, rollKick);
  }

  /**
   * @param {{ x?: number, y?: number, z?: number, yaw?: number }} spawn
   */
  placeAtSpawn(spawn = { x: 0, y: 0, z: 0, yaw: 0 }) {
    if (!this.root) return;
    const x = Number.isFinite(spawn?.x) ? spawn.x : 0;
    const z = Number.isFinite(spawn?.z) ? spawn.z : 0;
    let y = Number.isFinite(spawn?.y) ? spawn.y : 0;
    if (this.world && typeof this.world.queryGroundY === 'function') {
      const gy = this.world.queryGroundY(x, z, y);
      if (Number.isFinite(gy)) y = gy;
    }
    const yaw = Number.isFinite(spawn?.yaw) ? wrapAngle(spawn.yaw) : 0;
    this._spawnPos.set(x, y, z);
    this._spawnYaw = yaw;
    this.resetPosition();
  }

  resetPosition() {
    if (!this.root) return;
    let gy = this._spawnPos.y;
    if (this.world && typeof this.world.queryGroundY === 'function') {
      const queried = this.world.queryGroundY(this._spawnPos.x, this._spawnPos.z, gy);
      if (Number.isFinite(queried)) gy = queried;
    }
    this.root.position.set(this._spawnPos.x, gy, this._spawnPos.z);
    this.yaw = this._spawnYaw;
    this.speed = 0;
    this.yawRate = 0;
    this.slopePitch = 0;
    this.slopeRoll = 0;
    this.suspension.reset();
    this._applyPoseTransforms();
  }

  _refreshBounds() {
    if (this.world && typeof this.world.getBounds === 'function') {
      const b = this.world.getBounds();
      if (b) {
        this._bounds.minX = b.minX ?? -54;
        this._bounds.maxX = b.maxX ?? 102;
        this._bounds.minZ = b.minZ ?? -78;
        this._bounds.maxZ = b.maxZ ?? 78;
        return;
      }
    }
    if (this.world?.activeWorld === 'utsz') {
      this._bounds.minX = -480; this._bounds.maxX = 480;
      this._bounds.minZ = -480; this._bounds.maxZ = 480;
    } else if (this.world?.activeWorld === 'chess') {
      this._bounds.minX = -58; this._bounds.maxX = 58;
      this._bounds.minZ = -58; this._bounds.maxZ = 58;
    } else {
      this._bounds.minX = -54; this._bounds.maxX = 102;
      this._bounds.minZ = -78; this._bounds.maxZ = 78;
    }
  }

  /**
   * Advance tracked chassis simulation one frame.
   * @param {number} dt Delta time in seconds
   * @param {Object|null} [inputState] Boolean or numeric `{ forward, backward, left, right, turn, sprint, reset }`
   */
  update(dt, inputState = null) {
    if (!this.root) return;
    const step = Math.min(Math.max(dt || 0.016, 0.0001), 0.05);
    this._refreshBounds();

    let throttle = 0;
    let steer = 0;
    let sprint = false;
    let resetReq = false;

    if (inputState) {
      throttle = typeof inputState.forward === 'number'
        ? THREE.MathUtils.clamp(inputState.forward, -1, 1)
        : ((inputState.forward ? 1 : 0) - (inputState.backward ? 1 : 0));
      steer = typeof inputState.turn === 'number'
        ? THREE.MathUtils.clamp(inputState.turn, -1, 1)
        : (((inputState.left || inputState.yawLeft) ? 1 : 0) - ((inputState.right || inputState.yawRight) ? 1 : 0));
      sprint = Boolean(inputState.sprint);
      resetReq = Boolean(inputState.reset);
    }

    if (resetReq && !this._prevResetInput) {
      this.resetPosition();
    }
    this._prevResetInput = resetReq;

    const prevX = this.root.position.x;
    const prevY = this.root.position.y;
    const prevZ = this.root.position.z;
    const prevSpeed = this.speed;

    const activeMaxSpeed = sprint ? this.sprintSpeed : this.maxSpeed;
    const targetSpeed = throttle * activeMaxSpeed;
    const isBraking = throttle !== 0 && Math.sign(throttle) !== Math.sign(this.speed) && Math.abs(this.speed) > 0.25;
    const accelCoeff = throttle !== 0
      ? (isBraking ? this.brakeDecelRate : (sprint ? this.accelRate * 1.2 : this.accelRate))
      : 10.5;
    this.speed += (targetSpeed - this.speed) * Math.min(1, step * accelCoeff * 0.35);
    if (Math.abs(this.speed) < 0.02 && throttle === 0) this.speed = 0;

    const targetYawRate = steer * this.turnRateMax;
    this.yawRate += (targetYawRate - this.yawRate) * Math.min(1, step * 10.0);
    if (Math.abs(this.yawRate) < 0.002 && steer === 0) this.yawRate = 0;

    this.yaw = wrapAngle(this.yaw + this.yawRate * step);

    const fwdX = Math.cos(this.yaw);
    const fwdZ = -Math.sin(this.yaw);
    const rightX = Math.sin(this.yaw);
    const rightZ = Math.cos(this.yaw);

    let nx = THREE.MathUtils.clamp(prevX + fwdX * this.speed * step, this._bounds.minX, this._bounds.maxX);
    let nz = THREE.MathUtils.clamp(prevZ + fwdZ * this.speed * step, this._bounds.minZ, this._bounds.maxZ);
    if (this.world && typeof this.world.resolveHorizontalCollision === 'function') {
      const col = this.world.resolveHorizontalCollision(nx, nz, prevY, this.collisionRadius);
      if (col && col.collided) {
        nx = col.x;
        nz = col.z;
      }
    }

    let ny = prevY;
    if (this.world && typeof this.world.queryGroundY === 'function') {
      const targetGroundY = this.world.queryGroundY(nx, nz, prevY);
      if (Number.isFinite(targetGroundY)) {
        ny = prevY + (targetGroundY - prevY) * Math.min(1, step * 16.0);
      }
    }
    this.root.position.set(nx, ny, nz);

    // Terrain slope alignment
    if (this.world && typeof this.world.queryGroundNormal === 'function') {
      this.world.queryGroundNormal(nx, nz, ny, this._groundNormal);
    } else {
      this._groundNormal.set(0, 1, 0);
    }
    const fwdDot = -(this._groundNormal.x * fwdX + this._groundNormal.z * fwdZ);
    const sideDot = this._groundNormal.x * rightX + this._groundNormal.z * rightZ;
    const targetSlopePitch = THREE.MathUtils.clamp(Math.asin(THREE.MathUtils.clamp(fwdDot, -0.5, 0.5)), -0.45, 0.45);
    const targetSlopeRoll = THREE.MathUtils.clamp(Math.asin(THREE.MathUtils.clamp(sideDot, -0.5, 0.5)), -0.35, 0.35);
    const slopeAlpha = Math.min(1, step * 9.0);
    this.slopePitch += (targetSlopePitch - this.slopePitch) * slopeAlpha;
    this.slopeRoll += (targetSlopeRoll - this.slopeRoll) * slopeAlpha;

    // Differential track & wheel motion
    this.trackDrive.update(step, this.speed, this.yawRate);

    // 2nd-order torsion-bar hull suspension
    const longAccel = (this.speed - prevSpeed) / step;
    this.suspension.update(step, longAccel, this.speed * this.yawRate);

    this._applyPoseTransforms();
  }

  _applyPoseTransforms() {
    if (this._tiltNode) {
      this.root.rotation.y = this.yaw;
      this._tiltNode.rotation.z = this._tiltBaseZ + this.slopePitch;
      this._tiltNode.rotation.x = this._tiltBaseX + this.slopeRoll;
    } else {
      this.root.rotation.set(this.slopeRoll, this.yaw, this.slopePitch);
    }

    if (this.hullNode) {
      this.hullNode.rotation.z = this._hullBaseZ + this.suspension.pitch;
      this.hullNode.rotation.x = this._hullBaseX + this.suspension.roll;
    }
  }

  dispose() {
    this.trackDrive.dispose();
    this.hullNode = null;
    this._tiltNode = null;
  }
}
