import * as THREE from 'three';

const DEG2RAD = Math.PI / 180;
const RAD2DEG = 180 / Math.PI;

const DEFAULT_MAX_SPEED = 14.0;
const DEFAULT_CLIMB_SPEED = 5.0;
const DEFAULT_TURN_RATE = 1.6;
const DEFAULT_HOVER_HEIGHT = 2.2;
const ROTOR_SPIN_RAD_S = 28.0;

function wrapAngle(rad) {
  let a = rad;
  while (a > Math.PI) a -= Math.PI * 2;
  while (a < -Math.PI) a += Math.PI * 2;
  return a;
}

/**
 * Heavy Coaxial-8 UAV Controller (H-8) with zero per-frame allocations:
 * - Counter-rotating coaxial rotors (H8_Rotor_0..7)
 * - Smooth 3D flight (WASD horizontal + banking pitch/roll, Q/E yaw, Shift/Ctrl altitude)
 * - 360 deg stabilized gimbal yaw (H8_Gimbal_Yaw + H8_EO_Yaw) & pitch (H8_Gimbal_Pitch)
 * - Recoil slide animation (H8_Recoil_Slide) + 'tracer' bursts via WeaponReloadSystem + camera shake
 */
export class UavController {
  constructor({
    root,
    modelRoot = null,
    asset = null,
    caps = null,
    weaponSystem = null,
    cameraRig = null,
    rangeStage = null,
  } = {}) {
    this.root = root;
    this.modelRoot = modelRoot || root?.children?.[0] || root;
    this.asset = asset;
    this.caps = caps || asset?.capabilities || {};
    this.weaponSystem = weaponSystem;
    this.cameraRig = cameraRig;
    this.rangeStage = rangeStage;

    const locoCfg = this.caps.locomotion || {};
    const turretCfg = this.caps.turret || {};
    const weaponCfg = this.caps.weapon || {};

    this.maxSpeed = typeof locoCfg.maxSpeed === 'number' ? locoCfg.maxSpeed : DEFAULT_MAX_SPEED;
    this.climbSpeed = typeof locoCfg.climbSpeed === 'number' ? locoCfg.climbSpeed : DEFAULT_CLIMB_SPEED;
    this.turnRate = typeof locoCfg.turnRate === 'number' ? locoCfg.turnRate : DEFAULT_TURN_RATE;
    this.hoverHeight = typeof locoCfg.hoverHeight === 'number' ? locoCfg.hoverHeight : DEFAULT_HOVER_HEIGHT;

    const pitchDeg = Array.isArray(turretCfg.pitchDeg) && turretCfg.pitchDeg.length === 2
      ? turretCfg.pitchDeg
      : [-45, 25];
    this.minPitchRad = pitchDeg[0] * DEG2RAD;
    this.maxPitchRad = pitchDeg[1] * DEG2RAD;

    // Resolve H-8 hierarchy nodes
    this.rotors = [];
    const rotorPrefix = locoCfg.rotorPrefix || 'H8_Rotor_';
    if (this.modelRoot) {
      this.modelRoot.traverse((obj) => {
        if (obj.name && obj.name.startsWith(rotorPrefix)) {
          this.rotors.push(obj);
        }
      });
    }

    this.gimbalYawNode = this.root?.getObjectByName(turretCfg.yawNode || 'H8_Gimbal_Yaw') || null;
    this.gimbalPitchNode = this.root?.getObjectByName(turretCfg.pitchNode || 'H8_Gimbal_Pitch') || null;
    this.eoYawNode = this.root?.getObjectByName('H8_EO_Yaw') || null;
    this.muzzleNode = this.root?.getObjectByName(weaponCfg.muzzleNode || 'H8_Muzzle_Flash') || null;
    this.recoilNode = this.root?.getObjectByName(weaponCfg.recoilNode || 'H8_Recoil_Slide') || null;

    if (this.muzzleNode && /flash/i.test(this.muzzleNode.name)) {
      this.muzzleNode.visible = false;
    }

    this._yawBase = this.gimbalYawNode ? this.gimbalYawNode.rotation.y : 0;
    this._eoYawBase = this.eoYawNode ? this.eoYawNode.rotation.y : 0;
    this._pitchBase = this.gimbalPitchNode ? this.gimbalPitchNode.rotation.z : 0;
    this._recoilBasePos = this.recoilNode ? this.recoilNode.position.clone() : new THREE.Vector3();

    // Flight & gimbal state
    this._spawnPos = new THREE.Vector3();
    if (this.root) this._spawnPos.copy(this.root.position);
    this._spawnYaw = this.root ? (this.root.rotation.y || 0) : 0;

    this.yaw = this._spawnYaw;
    this.vel = new THREE.Vector3();
    this.speed = 0;
    this.altitude = this.hoverHeight;
    this.bankPitch = 0;
    this.bankRoll = 0;
    this._elapsedSec = 0;

    this.turretYaw = 0;
    this.turretPitch = 0;
    this._manualTargetYawRad = 0;
    this._manualTargetPitchRad = 0;
    this._manualOverrideTimer = 0;

    // Weapon state
    this._cooldownS = weaponCfg.cooldownS ?? weaponCfg.cooldown ?? 0.12;
    this._shellSpeed = weaponCfg.shellSpeed ?? weaponCfg.tracerSpeed ?? 145;
    this._recoilDist = weaponCfg.recoilM ?? weaponCfg.recoilDist ?? 0.06;
    this._cooldownTimer = 0;
    this._burstRemaining = 0;
    this._autoFireHeld = false;
    this._recoilOffset = 0;
    this._flashTimer = 0;
    this._prevResetInput = false;

    // Pre-allocated scratch math objects (zero GC)
    this._posOut = new THREE.Vector3();
    this._muzzleOrigin = new THREE.Vector3();
    this._muzzleDir = new THREE.Vector3(1, 0, 0);
    this._gunnerPos = new THREE.Vector3();
    this._gunnerDir = new THREE.Vector3(1, 0, 0);
    this._tmpQuat = new THREE.Quaternion();
    this._xAxis = new THREE.Vector3(1, 0, 0);
    this._turretDegOut = { yawDeg: 0, pitchDeg: 0 };
    this._bounds = { minX: -54, maxX: 102, minZ: -78, maxZ: 78 };
    this._firePayload = {
      type: 'tracer',
      origin: this._muzzleOrigin,
      dir: this._muzzleDir,
      speed: this._shellSpeed,
      gravity: 1.4,
      rangeStage: this.rangeStage,
    };
  }

  // ---------------------------------------------------------------------------
  // Standardized IActorController Interface
  // ---------------------------------------------------------------------------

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

  getStatusText() {
    if (this._flashTimer > 0 || this._autoFireHeld || this._burstRemaining > 0) return '云台机枪连射';
    if (this.speed > 0.35) return '八旋翼飞行中';
    return '悬停待命';
  }

  getStatusMode() {
    if (this._flashTimer > 0 || this._autoFireHeld || this._burstRemaining > 0) return 'firing';
    return 'ready';
  }

  setTurretTargetDeg(yawDeg, pitchDeg) {
    if (typeof yawDeg === 'number' && Number.isFinite(yawDeg)) {
      this._manualTargetYawRad = wrapAngle(THREE.MathUtils.clamp(yawDeg, -180, 180) * DEG2RAD);
      this._manualOverrideTimer = 3.0;
    }
    if (typeof pitchDeg === 'number' && Number.isFinite(pitchDeg)) {
      this._manualTargetPitchRad = THREE.MathUtils.clamp(
        pitchDeg * DEG2RAD,
        this.minPitchRad,
        this.maxPitchRad
      );
      this._manualOverrideTimer = 3.0;
    }
  }

  getTurretDeg() {
    this._turretDegOut.yawDeg = Math.round(wrapAngle(this.turretYaw) * RAD2DEG);
    this._turretDegOut.pitchDeg = Math.round(this.turretPitch * RAD2DEG);
    return this._turretDegOut;
  }

  centerTurret() {
    this._manualTargetYawRad = 0;
    this._manualTargetPitchRad = 0;
    this._manualOverrideTimer = 2.0;
  }

  placeAtSpawn(spawn = { x: 0, y: 0, z: 0, yaw: 0 }) {
    if (!this.root) return;
    const x = Number.isFinite(spawn?.x) ? spawn.x : 0;
    const z = Number.isFinite(spawn?.z) ? spawn.z : 0;
    let baseGround = Number.isFinite(spawn?.y) ? spawn.y : 0;
    if (this.rangeStage && typeof this.rangeStage.queryGroundY === 'function') {
      const gy = this.rangeStage.queryGroundY(x, z, baseGround);
      if (Number.isFinite(gy)) baseGround = gy;
    }
    const yaw = Number.isFinite(spawn?.yaw) ? wrapAngle(spawn.yaw) : 0;

    this._spawnPos.set(x, baseGround + this.hoverHeight, z);
    this._spawnYaw = yaw;
    this.resetPosition();
  }

  resetPosition() {
    if (!this.root) return;
    let baseGround = this._spawnPos.y - this.hoverHeight;
    if (this.rangeStage && typeof this.rangeStage.queryGroundY === 'function') {
      const gy = this.rangeStage.queryGroundY(this._spawnPos.x, this._spawnPos.z, baseGround);
      if (Number.isFinite(gy)) baseGround = gy;
    }

    this.yaw = this._spawnYaw;
    this.vel.set(0, 0, 0);
    this.speed = 0;
    this.altitude = baseGround + this.hoverHeight;
    this.bankPitch = 0;
    this.bankRoll = 0;
    this.turretYaw = 0;
    this.turretPitch = 0;
    this._manualTargetYawRad = 0;
    this._manualTargetPitchRad = 0;
    this._manualOverrideTimer = 0;
    this._recoilOffset = 0;
    this._burstRemaining = 0;

    this.root.position.set(this._spawnPos.x, this.altitude, this._spawnPos.z);
    this.root.rotation.set(0, this.yaw, 0);
    if (this.modelRoot && this.modelRoot !== this.root) {
      this.modelRoot.position.y = 0;
      this.modelRoot.rotation.set(0, 0, 0);
    }
    if (this.recoilNode) {
      this.recoilNode.position.copy(this._recoilBasePos);
    }
    this._applyGimbalTransforms();
    this._pushCameraAnchors();
  }

  // ---------------------------------------------------------------------------
  // Gimbal LMG Firing
  // ---------------------------------------------------------------------------

  fire() {
    if (!this.root || this._cooldownTimer > 0) return false;

    this._cooldownTimer = this._cooldownS;
    this._flashTimer = 0.06;
    this._recoilOffset = this._recoilDist;

    this.root.updateMatrixWorld(true);
    if (this.muzzleNode) {
      this.muzzleNode.getWorldPosition(this._muzzleOrigin);
      this.muzzleNode.getWorldQuaternion(this._tmpQuat);
      this._muzzleDir.copy(this._xAxis).applyQuaternion(this._tmpQuat).normalize();
    } else if (this.gimbalPitchNode) {
      this.gimbalPitchNode.getWorldPosition(this._muzzleOrigin);
      this.gimbalPitchNode.getWorldQuaternion(this._tmpQuat);
      this._muzzleDir.copy(this._xAxis).applyQuaternion(this._tmpQuat).normalize();
      this._muzzleOrigin.addScaledVector(this._muzzleDir, 0.55);
    } else {
      this.root.getWorldPosition(this._muzzleOrigin);
      this.root.getWorldQuaternion(this._tmpQuat);
      this._muzzleDir.copy(this._xAxis).applyQuaternion(this._tmpQuat).normalize();
    }

    if (this.weaponSystem && typeof this.weaponSystem.fireProjectile === 'function') {
      this._firePayload.type = 'tracer';
      this._firePayload.origin = this._muzzleOrigin;
      this._firePayload.dir = this._muzzleDir;
      this._firePayload.speed = this._shellSpeed;
      this._firePayload.rangeStage = this.rangeStage;
      this.weaponSystem.fireProjectile(this._firePayload);
    }

    if (this.cameraRig && typeof this.cameraRig.addShake === 'function') {
      this.cameraRig.addShake(0.12);
    }
    return true;
  }

  triggerBurst(count = 5) {
    this._burstRemaining = Math.max(this._burstRemaining, count);
  }

  setAutoFire(held) {
    this._autoFireHeld = Boolean(held);
  }

  // ---------------------------------------------------------------------------
  // Main Simulation Step (Zero Allocations)
  // ---------------------------------------------------------------------------

  _refreshBounds() {
    if (this.rangeStage?.activeWorld === 'utsz') {
      this._bounds.minX = -480;
      this._bounds.maxX = 480;
      this._bounds.minZ = -480;
      this._bounds.maxZ = 480;
    } else if (this.rangeStage?.activeWorld === 'chess') {
      this._bounds.minX = -58;
      this._bounds.maxX = 58;
      this._bounds.minZ = -58;
      this._bounds.maxZ = 58;
    } else {
      this._bounds.minX = -54;
      this._bounds.maxX = 102;
      this._bounds.minZ = -78;
      this._bounds.maxZ = 78;
    }
  }

  update(dt, inputState = null) {
    if (!this.root) return;
    const step = Math.min(Math.max(dt || 0.016, 0.0001), 0.05);
    this._elapsedSec += step;
    this._refreshBounds();

    // 1. Spin Coaxial-8 rotors (even CW, odd CCW)
    for (let i = 0; i < this.rotors.length; i++) {
      const dir = i % 2 === 0 ? 1 : -1;
      this.rotors[i].rotation.y += dir * ROTOR_SPIN_RAD_S * step;
    }

    // 2. Parse inputs
    const inp = inputState || {};
    const resetReq = Boolean(inp.reset);
    if (resetReq && !this._prevResetInput) {
      this.resetPosition();
    }
    this._prevResetInput = resetReq;

    const fwdIn = (inp.forward ? 1 : 0) - (inp.backward ? 1 : 0);
    const strafeIn = (inp.right ? 1 : 0) - (inp.left ? 1 : 0);
    const yawIn = (inp.yawLeft ? 1 : 0) - (inp.yawRight ? 1 : 0);
    const altIn = (inp.up ? 1 : 0) - (inp.down ? 1 : 0);
    const kYaw = (inp.turretLeft ? 1 : 0) - (inp.turretRight ? 1 : 0);
    const kPitch = (inp.turretUp ? 1 : 0) - (inp.turretDown ? 1 : 0);

    // 3. Smooth 3D flight kinematics
    this.yaw = wrapAngle(this.yaw + yawIn * this.turnRate * step);
    this.root.rotation.y = this.yaw;

    const cosY = Math.cos(this.yaw);
    const sinY = Math.sin(this.yaw);
    const targetVx = (cosY * fwdIn + sinY * strafeIn) * this.maxSpeed;
    const targetVz = (-sinY * fwdIn + cosY * strafeIn) * this.maxSpeed;
    const targetVy = altIn * this.climbSpeed;

    const damp = Math.min(1, step * 4.5);
    this.vel.x += (targetVx - this.vel.x) * damp;
    this.vel.z += (targetVz - this.vel.z) * damp;
    this.vel.y += (targetVy - this.vel.y) * Math.min(1, step * 6.0);

    const prevX = this.root.position.x;
    const prevY = this.root.position.y;
    const prevZ = this.root.position.z;

    const nx = THREE.MathUtils.clamp(prevX + this.vel.x * step, this._bounds.minX, this._bounds.maxX);
    const nz = THREE.MathUtils.clamp(prevZ + this.vel.z * step, this._bounds.minZ, this._bounds.maxZ);
    const groundY = this.rangeStage ? this.rangeStage.queryGroundY(nx, nz, prevY) : 0;
    const minAlt = groundY + 0.85;
    const ny = THREE.MathUtils.clamp(prevY + this.vel.y * step, minAlt, minAlt + 120);

    this.altitude = ny;
    this.speed = this.vel.length();
    this.root.position.set(nx, ny, nz);

    // Banking & gentle hover oscillation on modelRoot
    if (this.modelRoot && this.modelRoot !== this.root) {
      const hoverBob = Math.sin(this._elapsedSec * 3.2) * 0.035;
      const targetPitch = -fwdIn * 0.14;
      const targetRoll = strafeIn * 0.14;
      const bankLerp = Math.min(1, step * 5.0);
      this.bankPitch += (targetPitch - this.bankPitch) * bankLerp;
      this.bankRoll += (targetRoll - this.bankRoll) * bankLerp;
      this.modelRoot.position.y = hoverBob;
      this.modelRoot.rotation.z = this.bankPitch;
      this.modelRoot.rotation.x = this.bankRoll;
    }

    // 4. 360 deg gimbal yaw/pitch servo tracking cameraRig
    if (kYaw !== 0 || kPitch !== 0) {
      this._manualOverrideTimer = 2.5;
      this._manualTargetYawRad = wrapAngle(this.turretYaw + kYaw * 1.8 * step);
      this._manualTargetPitchRad = THREE.MathUtils.clamp(
        this.turretPitch + kPitch * 1.2 * step,
        this.minPitchRad,
        this.maxPitchRad
      );
    }

    let desiredYaw = this.turretYaw;
    let desiredPitch = this.turretPitch;
    if (this._manualOverrideTimer > 0) {
      this._manualOverrideTimer = Math.max(0, this._manualOverrideTimer - step);
      desiredYaw = this._manualTargetYawRad;
      desiredPitch = this._manualTargetPitchRad;
    } else if (this.cameraRig && this.cameraRig.mode !== 'interior') {
      desiredYaw = wrapAngle(this.cameraRig.yaw - this.yaw);
      desiredPitch = THREE.MathUtils.clamp(this.cameraRig.pitch, this.minPitchRad, this.maxPitchRad);
    }

    const yawDiff = wrapAngle(desiredYaw - this.turretYaw);
    this.turretYaw = wrapAngle(this.turretYaw + THREE.MathUtils.clamp(yawDiff, -2.4 * step, 2.4 * step));
    const pitchDiff = desiredPitch - this.turretPitch;
    this.turretPitch = THREE.MathUtils.clamp(
      this.turretPitch + THREE.MathUtils.clamp(pitchDiff, -1.8 * step, 1.8 * step),
      this.minPitchRad,
      this.maxPitchRad
    );
    this._applyGimbalTransforms();

    // 5. Weapon cooldown, bursts, autofire & recoil slide recovery
    if (this._cooldownTimer > 0) {
      this._cooldownTimer = Math.max(0, this._cooldownTimer - step);
    }
    if (this._flashTimer > 0) {
      this._flashTimer = Math.max(0, this._flashTimer - step);
    }
    if ((this._autoFireHeld || this._burstRemaining > 0 || inp.fire) && this._cooldownTimer <= 0) {
      if (this.fire() && this._burstRemaining > 0) {
        this._burstRemaining -= 1;
      }
    }

    if (this.recoilNode) {
      if (this._recoilOffset > 0.0004) {
        this._recoilOffset *= Math.exp(-step * 14.0);
        this.recoilNode.position.set(
          this._recoilBasePos.x - this._recoilOffset,
          this._recoilBasePos.y,
          this._recoilBasePos.z
        );
      } else if (this._recoilOffset > 0) {
        this._recoilOffset = 0;
        this.recoilNode.position.copy(this._recoilBasePos);
      }
    }

    this._pushCameraAnchors();
  }

  _applyGimbalTransforms() {
    if (this.gimbalYawNode) {
      this.gimbalYawNode.rotation.y = this._yawBase + this.turretYaw;
    }
    if (this.eoYawNode) {
      this.eoYawNode.rotation.y = this._eoYawBase + this.turretYaw;
    }
    if (this.gimbalPitchNode) {
      this.gimbalPitchNode.rotation.z = this._pitchBase + this.turretPitch;
    }
  }

  _pushCameraAnchors() {
    if (!this.cameraRig || !this.root) return;
    if (typeof this.cameraRig.setGunnerAnchor === 'function' && this.gimbalPitchNode) {
      this.root.updateMatrixWorld(true);
      this._gunnerPos.set(0.28, -0.06, 0.14);
      this.gimbalPitchNode.localToWorld(this._gunnerPos);
      this.gimbalPitchNode.getWorldQuaternion(this._tmpQuat);
      this._gunnerDir.copy(this._xAxis).applyQuaternion(this._tmpQuat).normalize();
      this.cameraRig.setGunnerAnchor(this._gunnerPos, this._gunnerDir);
    }
  }

  dispose() {
    this.rotors.length = 0;
    this.gimbalYawNode = null;
    this.gimbalPitchNode = null;
    this.eoYawNode = null;
    this.muzzleNode = null;
    this.recoilNode = null;
  }
}
