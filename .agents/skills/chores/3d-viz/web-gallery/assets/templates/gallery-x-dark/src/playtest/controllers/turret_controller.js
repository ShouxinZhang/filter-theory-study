import * as THREE from 'three';

const DEG2RAD = Math.PI / 180;
const RAD2DEG = 180 / Math.PI;

function wrapAngle(rad) {
  let a = rad;
  while (a > Math.PI) a -= Math.PI * 2;
  while (a < -Math.PI) a += Math.PI * 2;
  return a;
}

/**
 * Fixed Animated Turret / Standalone Weapon / Static Asset Inspection Controller (zero GC):
 * - plants.peashooter: plays Idle / Shoot / LookAround via AnimationMixer, swivels toward
 *   cameraRig.yaw, triggers Shoot clip & launches glossy 3D green 'pea' projectiles from PVZ_Pea_Muzzle.
 * - combat.weapons.ak47_combat: mounts at 1.35 m, aims toward cameraRig, kicks recoil on
 *   CMD_AK47_Root, and fires golden 'tracer' bursts from AK47_MuzzleFlash.
 * - Static fallback (chess.board.arena, trees, buildings, props): clean non-crashing inspection mode.
 */
export class TurretController {
  constructor({
    root,
    modelRoot = null,
    asset = null,
    caps = null,
    animations = [],
    weaponSystem = null,
    cameraRig = null,
    rangeStage = null,
  } = {}) {
    this.root = root;
    this.modelRoot = modelRoot || root?.children?.[0] || root;
    this.asset = asset;
    this.caps = caps || asset?.capabilities || {};
    this.animations = Array.isArray(animations) ? animations : [];
    this.weaponSystem = weaponSystem;
    this.cameraRig = cameraRig;
    this.rangeStage = rangeStage;

    const id = asset?.id || '';
    const sub = asset?.subcategory || '';
    const weaponCfg = this.caps.weapon || null;
    const turretCfg = this.caps.turret || null;
    const charCfg = this.caps.character || null;

    this.isPeashooter = id === 'plants.peashooter' || sub === 'pvz' || weaponCfg?.muzzleNode === 'PVZ_Pea_Muzzle';
    this.isWeaponOnly = !this.isPeashooter && Boolean(weaponCfg);
    this.isStaticOnly = !this.isPeashooter && !this.isWeaponOnly && this.animations.length === 0;

    this.mountHeight = typeof this.caps.mountHeight === 'number'
      ? this.caps.mountHeight
      : (this.isWeaponOnly ? 1.35 : 0);

    // Pitch limits
    const pitchDeg = Array.isArray(turretCfg?.pitchDeg) && turretCfg.pitchDeg.length === 2
      ? turretCfg.pitchDeg
      : (this.isPeashooter ? [-12, 26] : [-20, 25]);
    this.minPitchRad = pitchDeg[0] * DEG2RAD;
    this.maxPitchRad = pitchDeg[1] * DEG2RAD;

    // Resolve nodes
    this.yawNode = turretCfg?.yawNode ? (this.root?.getObjectByName(turretCfg.yawNode) || null) : null;
    this.pitchNode = turretCfg?.pitchNode ? (this.root?.getObjectByName(turretCfg.pitchNode) || null) : null;
    if (this.isWeaponOnly && !this.yawNode) {
      this.yawNode = this.root?.getObjectByName('CMD_AK47_Root') || this.modelRoot;
      this.pitchNode = this.yawNode;
    }

    this.muzzleNode = weaponCfg?.muzzleNode
      ? (this.root?.getObjectByName(weaponCfg.muzzleNode) || null)
      : null;
    if (this.muzzleNode && /flash/i.test(this.muzzleNode.name)) {
      this.muzzleNode.visible = false;
    }

    this.recoilNode = weaponCfg?.recoilNode
      ? (this.root?.getObjectByName(weaponCfg.recoilNode) || null)
      : (this.isWeaponOnly ? (this.root?.getObjectByName('CMD_AK47_Root') || this.modelRoot) : null);

    this._yawBase = this.yawNode ? this.yawNode.rotation.y : 0;
    this._pitchBase = this.pitchNode ? this.pitchNode.rotation.z : 0;
    this._recoilBasePos = this.recoilNode ? this.recoilNode.position.clone() : new THREE.Vector3();

    // AnimationMixer for peashooter / animated props
    this.clips = {
      active: false,
      mixer: null,
      actions: new Map(),
      clipNames: [],
      clipLabels: {},
      selectedClip: null,
      activeClip: null,
      speed: 1.0,
      shootOverrideTimer: 0,
    };

    if (this.animations.length > 0 && this.modelRoot) {
      this._setupClips(charCfg || {});
    }

    // Spawn & aiming state
    this._spawnPos = new THREE.Vector3();
    if (this.root) this._spawnPos.copy(this.root.position);
    this._spawnYaw = this.root ? (this.root.rotation.y || 0) : 0;

    this.yaw = this._spawnYaw;
    this.turretYaw = 0;
    this.turretPitch = 0;
    this._manualTargetYawRad = 0;
    this._manualTargetPitchRad = 0;
    this._manualOverrideTimer = 0;

    // Weapon timing state
    this._cooldownS = weaponCfg?.cooldownS ?? weaponCfg?.cooldown ?? (this.isPeashooter ? 0.65 : 0.11);
    this._shellSpeed = weaponCfg?.shellSpeed ?? weaponCfg?.tracerSpeed ?? (this.isPeashooter ? 28 : 160);
    this._recoilDist = weaponCfg?.recoilM ?? weaponCfg?.recoilDist ?? 0.045;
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
    this._tmpQuat = new THREE.Quaternion();
    this._xAxis = new THREE.Vector3(1, 0, 0);
    this._turretDegOut = { yawDeg: 0, pitchDeg: 0 };
    this._firePayload = {
      type: this.isPeashooter ? 'pea' : 'tracer',
      origin: this._muzzleOrigin,
      dir: this._muzzleDir,
      speed: this._shellSpeed,
      gravity: this.isPeashooter ? 1.8 : 1.5,
      rangeStage: this.rangeStage,
    };
  }

  _setupClips(cfg) {
    // Peashooter snout faces +X natively -> keep modelYawOffset = 0
    const mixer = new THREE.AnimationMixer(this.modelRoot);
    this.clips.mixer = mixer;
    this.clips.active = true;
    this.clips.actions.clear();
    this.clips.clipNames = [];
    this.clips.clipLabels = { ...(cfg.clipLabels || {}) };

    for (let i = 0; i < this.animations.length; i++) {
      const clip = this.animations[i];
      if (!clip || !clip.name) continue;
      const action = mixer.clipAction(clip);
      action.setLoop(THREE.LoopRepeat, Infinity);
      this.clips.actions.set(clip.name, action);
      this.clips.clipNames.push(clip.name);
      if (!this.clips.clipLabels[clip.name]) {
        this.clips.clipLabels[clip.name] = clip.name;
      }
    }

    const defaultClip = (cfg.defaultClip && this.clips.actions.has(cfg.defaultClip))
      ? cfg.defaultClip
      : this.clips.clipNames[0];
    if (defaultClip) {
      const act = this.clips.actions.get(defaultClip);
      act.reset().play();
      this.clips.selectedClip = defaultClip;
      this.clips.activeClip = defaultClip;
    }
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
    return this.isPeashooter ? wrapAngle(this.yaw + this.turretYaw) : this.yaw;
  }

  getSpeed() {
    return 0;
  }

  getStatusText() {
    if (this.isStaticOnly) return '静态检视';
    if (this.isPeashooter) {
      if (this._flashTimer > 0 || this.clips.shootOverrideTimer > 0) return '发射豌豆';
      const label = this.clips.clipLabels[this.clips.activeClip] || this.clips.activeClip;
      return label || '待机摇摆';
    }
    if (this._flashTimer > 0 || this._autoFireHeld || this._burstRemaining > 0) return '射击中';
    return '就绪';
  }

  getStatusMode() {
    if (this._flashTimer > 0 || this._autoFireHeld || this._burstRemaining > 0 || this.clips.shootOverrideTimer > 0) {
      return 'firing';
    }
    return 'ready';
  }

  getActionEntries() {
    if (!this.clips.active) return [];
    return this.clips.clipNames.map((name) => ({
      id: name,
      label: this.clips.clipLabels[name] || name,
    }));
  }

  getActiveActionId() {
    return this.clips.active ? (this.clips.selectedClip || this.clips.activeClip) : null;
  }

  getActionLabel(id) {
    return this.clips.clipLabels[id] || id;
  }

  selectAction(clipName, { restart = false, asUserSelection = true } = {}) {
    if (!this.clips.active || !this.clips.actions.has(clipName)) return false;
    const nextAction = this.clips.actions.get(clipName);
    const prevName = this.clips.activeClip;
    const prevAction = prevName ? this.clips.actions.get(prevName) : null;

    if (asUserSelection) {
      this.clips.selectedClip = clipName;
      this.clips.shootOverrideTimer = 0;
    }

    if (prevAction && prevAction !== nextAction) {
      nextAction.enabled = true;
      nextAction.reset();
      nextAction.play();
      prevAction.crossFadeTo(nextAction, 0.16, false);
    } else if (restart || !prevAction) {
      nextAction.enabled = true;
      nextAction.reset();
      nextAction.fadeIn(0.08);
      nextAction.play();
    }
    this.clips.activeClip = clipName;
    return true;
  }

  setAnimSpeed(rate) {
    const clamped = Math.max(0.25, Math.min(2.0, Number(rate) || 1.0));
    this.clips.speed = clamped;
    if (this.clips.mixer) this.clips.mixer.timeScale = clamped;
    return clamped;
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

    this._spawnPos.set(x, baseGround + this.mountHeight, z);
    this._spawnYaw = yaw;
    this.resetPosition();
  }

  resetPosition() {
    if (!this.root) return;
    let baseGround = this._spawnPos.y - this.mountHeight;
    if (this.rangeStage && typeof this.rangeStage.queryGroundY === 'function') {
      const gy = this.rangeStage.queryGroundY(this._spawnPos.x, this._spawnPos.z, baseGround);
      if (Number.isFinite(gy)) baseGround = gy;
    }

    this.yaw = this._spawnYaw;
    this.turretYaw = 0;
    this.turretPitch = 0;
    this._manualTargetYawRad = 0;
    this._manualTargetPitchRad = 0;
    this._manualOverrideTimer = 0;
    this._recoilOffset = 0;
    this._burstRemaining = 0;

    this.root.position.set(this._spawnPos.x, baseGround + this.mountHeight, this._spawnPos.z);
    this.root.rotation.set(0, this.yaw, 0);
    if (this.recoilNode) {
      this.recoilNode.position.copy(this._recoilBasePos);
    }
    this._applyAimTransforms();
  }

  // ---------------------------------------------------------------------------
  // Firing ('pea' for Peashooter, 'tracer' for AK-47)
  // ---------------------------------------------------------------------------

  fire() {
    if (this.isStaticOnly || !this.root) return false;
    if (!this.isPeashooter && !this.isWeaponOnly) return false;
    if (this._cooldownTimer > 0) return false;

    this._cooldownTimer = this._cooldownS;
    this._flashTimer = this.isPeashooter ? 0.25 : 0.06;
    this.root.updateMatrixWorld(true);

    if (this.isPeashooter) {
      // Trigger Shoot clip and auto-return smoothly after playback
      if (this.clips.active && this.clips.actions.has('Shoot')) {
        const shootAction = this.clips.actions.get('Shoot');
        const clipDur = Math.max(shootAction.getClip()?.duration || 0.55, 0.35);
        this.selectAction('Shoot', { restart: true, asUserSelection: false });
        this.clips.shootOverrideTimer = clipDur / Math.max(this.clips.speed, 0.25);
      }

      if (this.muzzleNode) {
        this.muzzleNode.getWorldPosition(this._muzzleOrigin);
      } else {
        this.root.getWorldPosition(this._muzzleOrigin);
        this._muzzleOrigin.y += 0.92;
      }

      const aimYaw = wrapAngle(this.yaw + this.turretYaw);
      const aimPitch = THREE.MathUtils.clamp(this.turretPitch + 0.06, this.minPitchRad, this.maxPitchRad);
      const cosP = Math.cos(aimPitch);
      this._muzzleDir.set(
        cosP * Math.cos(aimYaw),
        Math.sin(aimPitch),
        -cosP * Math.sin(aimYaw)
      ).normalize();

      if (this.weaponSystem && typeof this.weaponSystem.fireProjectile === 'function') {
        this._firePayload.type = 'pea';
        this._firePayload.origin = this._muzzleOrigin;
        this._firePayload.dir = this._muzzleDir;
        this._firePayload.speed = this._shellSpeed;
        this._firePayload.gravity = 1.8;
        this._firePayload.rangeStage = this.rangeStage;
        this.weaponSystem.fireProjectile(this._firePayload);
      }

      if (this.cameraRig && typeof this.cameraRig.addShake === 'function') {
        this.cameraRig.addShake(0.06);
      }
      return true;
    }

    // Standalone weapon (AK-47)
    this._recoilOffset = this._recoilDist;
    if (this.muzzleNode) {
      this.muzzleNode.getWorldPosition(this._muzzleOrigin);
      this.muzzleNode.getWorldQuaternion(this._tmpQuat);
      this._muzzleDir.copy(this._xAxis).applyQuaternion(this._tmpQuat).normalize();
    } else {
      this.root.getWorldPosition(this._muzzleOrigin);
      this.root.getWorldQuaternion(this._tmpQuat);
      this._muzzleDir.copy(this._xAxis).applyQuaternion(this._tmpQuat).normalize();
      this._muzzleOrigin.addScaledVector(this._muzzleDir, 0.65);
    }

    if (this.weaponSystem && typeof this.weaponSystem.fireProjectile === 'function') {
      this._firePayload.type = 'tracer';
      this._firePayload.origin = this._muzzleOrigin;
      this._firePayload.dir = this._muzzleDir;
      this._firePayload.speed = this._shellSpeed;
      this._firePayload.gravity = 1.5;
      this._firePayload.rangeStage = this.rangeStage;
      this.weaponSystem.fireProjectile(this._firePayload);
    }

    if (this.cameraRig && typeof this.cameraRig.addShake === 'function') {
      this.cameraRig.addShake(0.09);
    }
    return true;
  }

  triggerBurst(count = 3) {
    if (this.isStaticOnly) return;
    this._burstRemaining = Math.max(this._burstRemaining, count);
  }

  setAutoFire(held) {
    this._autoFireHeld = Boolean(held);
  }

  // ---------------------------------------------------------------------------
  // Main Simulation Step (Zero Allocations)
  // ---------------------------------------------------------------------------

  update(dt, inputState = null) {
    if (!this.root) return;
    const step = Math.min(Math.max(dt || 0.016, 0.0001), 0.05);
    const inp = inputState || {};

    const resetReq = Boolean(inp.reset);
    if (resetReq && !this._prevResetInput) {
      this.resetPosition();
    }
    this._prevResetInput = resetReq;

    // 1. Update skeletal AnimationMixer (Peashooter Idle/Shoot/LookAround)
    if (this.clips.active && this.clips.mixer) {
      this.clips.mixer.timeScale = this.clips.speed;
      this.clips.mixer.update(step);

      if (this.clips.shootOverrideTimer > 0) {
        this.clips.shootOverrideTimer -= step;
        if (this.clips.shootOverrideTimer <= 0) {
          this.clips.shootOverrideTimer = 0;
          const restore = (this.clips.selectedClip && this.clips.selectedClip !== 'Shoot')
            ? this.clips.selectedClip
            : (this.clips.actions.has('Idle') ? 'Idle' : this.clips.clipNames[0]);
          if (restore && this.clips.actions.has(restore)) {
            this.selectAction(restore, { asUserSelection: false });
          }
        }
      }
    }

    if (this.isStaticOnly) return;

    // 2. Smooth swivel toward cameraRig.yaw / pitch (or IJKL / popover slider override)
    const kYaw = (inp.turretLeft ? 1 : 0) - (inp.turretRight ? 1 : 0);
    const kPitch = (inp.turretUp ? 1 : 0) - (inp.turretDown ? 1 : 0);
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

    const yawRate = this.isPeashooter ? 3.2 : 3.6;
    const yawDiff = wrapAngle(desiredYaw - this.turretYaw);
    this.turretYaw = wrapAngle(this.turretYaw + THREE.MathUtils.clamp(yawDiff, -yawRate * step, yawRate * step));

    const pitchDiff = desiredPitch - this.turretPitch;
    this.turretPitch = THREE.MathUtils.clamp(
      this.turretPitch + THREE.MathUtils.clamp(pitchDiff, -2.4 * step, 2.4 * step),
      this.minPitchRad,
      this.maxPitchRad
    );
    this._applyAimTransforms();

    // 3. Cooldown, burst queue, autofire & recoil kick recovery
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

    if (this.recoilNode && !this.isPeashooter) {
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
  }

  _applyAimTransforms() {
    if (this.isPeashooter) {
      if (this.root) {
        this.root.rotation.y = wrapAngle(this.yaw + this.turretYaw);
      }
      return;
    }
    if (this.yawNode) {
      this.yawNode.rotation.y = this._yawBase + this.turretYaw;
    }
    if (this.pitchNode) {
      this.pitchNode.rotation.z = this._pitchBase + this.turretPitch;
    }
  }

  dispose() {
    if (this.clips.mixer) {
      this.clips.mixer.stopAllAction();
      if (this.modelRoot) this.clips.mixer.uncacheRoot(this.modelRoot);
      this.clips.mixer = null;
    }
    this.clips.actions.clear();
    this.yawNode = null;
    this.pitchNode = null;
    this.muzzleNode = null;
    this.recoilNode = null;
  }
}
