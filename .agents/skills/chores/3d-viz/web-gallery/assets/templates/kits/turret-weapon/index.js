/**
 * @module @viz3d/kit-turret-weapon
 * Unified turret/weapon servo, 3D projectile VFX (`WeaponVfxSystem` / `WeaponReloadSystem`),
 * and mechanical fire -> recoil -> reload + cutaway state machine.
 * Compatible with tanks (M1A1 +X), self-propelled & towed artillery (M777 -Z),
 * pistols/rifles (Desert Eagle / AK-47 +X), and animated turrets (Peashooter).
 */
import * as THREE from 'three';
import { WeaponVfxSystem, WeaponReloadSystem } from './vfx_system.js';

export { WeaponVfxSystem, WeaponReloadSystem };

const DEG2RAD = Math.PI / 180;
const RAD2DEG = 180 / Math.PI;

const CUTAWAY_OPEN_FRACTION = 0.55;
const CUTAWAY_SCRUB_RATE = 1.85;

function wrapAngle(rad) {
  let a = rad;
  while (a > Math.PI) a -= Math.PI * 2;
  while (a < -Math.PI) a += Math.PI * 2;
  return a;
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

function axisVector(axisName, out) {
  switch (axisName) {
    case '-z': return out.set(0, 0, -1);
    case '+z': return out.set(0, 0, 1);
    case '-x': return out.set(-1, 0, 0);
    case '+y': return out.set(0, 1, 0);
    case '-y': return out.set(0, -1, 0);
    case '+x':
    default:
      return out.set(1, 0, 0);
  }
}

/**
 * Generic stabilized turret / artillery / standalone weapon / animated plant-turret rig.
 */
export class TurretWeaponRig {
  /**
   * @param {{
   *   root: THREE.Object3D,
   *   modelRoot?: THREE.Object3D|null,
   *   animations?: Array<THREE.AnimationClip>,
   *   weaponSystem?: WeaponVfxSystem|null,
   *   cameraRig?: Object|null,
   *   world?: Object|null,
   *   yawNode?: THREE.Object3D|string|null,
   *   pitchNode?: THREE.Object3D|string|null,
   *   recoilNode?: THREE.Object3D|string|null,
   *   muzzleNode?: THREE.Object3D|string|null,
   *   pitchAxis?: 'z'|'x'|'auto',
   *   pitchSign?: number,
   *   muzzleAxis?: '+x'|'-z'|'+z'|'-x'|'auto',
   *   recoilAxis?: '-x'|'+z'|'+x'|'-z'|'auto',
   *   yawLimitsDeg?: [number, number]|null,
   *   pitchLimitsDeg?: [number, number],
   *   yawRateRad?: number,
   *   pitchRateRad?: number,
   *   projectileType?: 'apfsds'|'he155'|'pea'|'tracer'|'pistol50',
   *   shellSpeed?: number,
   *   gravity?: number|null,
   *   recoilDistM?: number,
   *   cooldownS?: number,
   *   fireDurationS?: number|null,
   *   reloadDurationS?: number|null,
   *   shakeIntensity?: number,
   *   fireClipName?: string|null,
   *   reloadClipName?: string|null,
   *   cutawayClipName?: string|null,
   *   idleClipName?: string|null,
   *   clipLabels?: Object<string, string>,
   *   rotateRootForYaw?: boolean,
   *   gunnerAnchorLocal?: [number, number, number]|null,
   *   interiorCamLocal?: [number, number, number]|null,
   *   interiorLookLocal?: [number, number, number]|null,
   *   onFire?: (info: { origin: THREE.Vector3, dir: THREE.Vector3, turretYaw: number, gunPitch: number }) => void,
   * }} options
   */
  constructor({
    root,
    modelRoot = null,
    animations = [],
    weaponSystem = null,
    cameraRig = null,
    world = null,
    yawNode = null,
    pitchNode = null,
    recoilNode = null,
    muzzleNode = null,
    pitchAxis = 'auto',
    pitchSign = 1,
    muzzleAxis = 'auto',
    recoilAxis = 'auto',
    yawLimitsDeg = null,
    pitchLimitsDeg = [-8, 25],
    yawRateRad = 1.85,
    pitchRateRad = 1.25,
    projectileType = 'apfsds',
    shellSpeed = 165,
    gravity = null,
    recoilDistM = 0.36,
    cooldownS = 0.25,
    fireDurationS = null,
    reloadDurationS = null,
    shakeIntensity = 0.35,
    fireClipName = null,
    reloadClipName = null,
    cutawayClipName = null,
    idleClipName = null,
    clipLabels = {},
    rotateRootForYaw = false,
    gunnerAnchorLocal = null,
    interiorCamLocal = null,
    interiorLookLocal = null,
    onFire = null,
  } = {}) {
    this.root = root || null;
    this.modelRoot = modelRoot || this.root?.children?.[0] || this.root;
    this.animations = Array.isArray(animations) ? animations : [];
    this.weaponSystem = weaponSystem;
    this.cameraRig = cameraRig;
    this.world = world;
    this.onFire = typeof onFire === 'function' ? onFire : null;

    const resolveNode = (spec) => {
      if (!spec) return null;
      if (typeof spec === 'string') return this.root?.getObjectByName(spec) || null;
      return spec.isObject3D ? spec : null;
    };

    this.yawNode = resolveNode(yawNode);
    this.pitchNode = resolveNode(pitchNode);
    this.recoilNode = resolveNode(recoilNode);
    this.muzzleNode = resolveNode(muzzleNode);
    this.rotateRootForYaw = Boolean(rotateRootForYaw);

    // Hide static placeholder muzzle FX meshes (e.g. FX_MuzzleBlast_Root / AK47_MuzzleFlash)
    if (this.muzzleNode) {
      if (/flash/i.test(this.muzzleNode.name)) {
        this.muzzleNode.visible = false;
      }
      this.muzzleNode.traverse((obj) => {
        if (obj !== this.muzzleNode && /^FX_Muzzle/i.test(obj.name)) {
          obj.visible = false;
        }
      });
    }

    // Auto-detect barrel axis convention ('-z' for M777 artillery vs '+x' for M1A1/AK/Deagle)
    const isMinusZArtillery = Boolean(
      (this.muzzleNode && /L4_Muzzle_Tip/i.test(this.muzzleNode.name))
      || (this.pitchNode && /L3_Cradle_Pivot/i.test(this.pitchNode.name))
      || (this.recoilNode && /L4_Ordnance_Recoil/i.test(this.recoilNode.name))
    );

    this.muzzleAxis = muzzleAxis === 'auto' ? (isMinusZArtillery ? '-z' : '+x') : muzzleAxis;
    this.pitchAxis = pitchAxis === 'auto' ? ((this.muzzleAxis === '-z' || this.muzzleAxis === '+z') ? 'x' : 'z') : pitchAxis;
    this.pitchSign = pitchSign;

    if (recoilAxis === 'auto') {
      const opposite = { '+x': '-x', '-x': '+x', '+z': '-z', '-z': '+z' };
      this.recoilAxis = opposite[this.muzzleAxis] || '-x';
    } else {
      this.recoilAxis = recoilAxis;
    }

    this.minYawRad = Array.isArray(yawLimitsDeg) ? yawLimitsDeg[0] * DEG2RAD : null;
    this.maxYawRad = Array.isArray(yawLimitsDeg) ? yawLimitsDeg[1] * DEG2RAD : null;
    this.minPitchRad = (Array.isArray(pitchLimitsDeg) ? pitchLimitsDeg[0] : -8) * DEG2RAD;
    this.maxPitchRad = (Array.isArray(pitchLimitsDeg) ? pitchLimitsDeg[1] : 25) * DEG2RAD;
    this.yawRateRad = yawRateRad;
    this.pitchRateRad = pitchRateRad;

    this.projectileType = projectileType;
    this.shellSpeed = shellSpeed;
    this.gravity = gravity;
    this.recoilDistM = recoilDistM;
    this.cooldownS = cooldownS;
    this.shakeIntensity = shakeIntensity;

    this.gunnerAnchorLocal = gunnerAnchorLocal;
    this.interiorCamLocal = interiorCamLocal;
    this.interiorLookLocal = interiorLookLocal;

    this._yawBase = this.yawNode ? this.yawNode.rotation.y : 0;
    this._pitchBase = this.pitchNode ? this.pitchNode.rotation[this.pitchAxis] : 0;
    this._recoilBasePos = this.recoilNode ? this.recoilNode.position.clone() : new THREE.Vector3();

    // Aiming state
    this.turretYaw = 0;
    this.gunPitch = 0;
    this._manualTargetYawRad = 0;
    this._manualTargetPitchRad = 0;
    this._manualOverrideTimer = 0;

    // Fire -> Recoil -> Reload state machine
    this.useReloadStateMachine = Boolean(reloadClipName || fireDurationS || reloadDurationS);
    this._fireState = 'ready'; // 'ready' | 'firing' | 'reloading'
    this._stateElapsed = 0;
    this._reloadProgress = 1.0;
    this._fireSpan = typeof fireDurationS === 'number' ? fireDurationS : 1.17;
    this._reloadSpan = typeof reloadDurationS === 'number' ? reloadDurationS : 2.75;
    this._cooldownTimer = 0;
    this._flashTimer = 0;
    this._burstRemaining = 0;
    this._autoFireHeld = false;
    this._recoilOffset = 0;

    // Cutaway state
    this._userCutawayOpen = false;
    this._cutawayFactor = 0;

    // Animation mixers
    this._actionMixer = null;
    this._fireAction = null;
    this._fireStartTime = 0;
    this._reloadAction = null;
    this._reloadStartTime = 0;

    this._cutawayMixer = null;
    this._cutawayAction = null;
    this._cutawayDuration = 0;

    // Optional looping character/turret clips (e.g. Peashooter Idle/Shoot/LookAround)
    this.clips = {
      active: false,
      mixer: null,
      actions: new Map(),
      clipNames: [],
      clipLabels: { ...clipLabels },
      selectedClip: null,
      activeClip: null,
      speed: 1.0,
      shootOverrideTimer: 0,
      shootClipName: fireClipName,
      idleClipName,
    };

    // Scratch math objects (zero GC)
    this._muzzleOrigin = new THREE.Vector3();
    this._muzzleDir = new THREE.Vector3(1, 0, 0);
    this._localMuzzleAxis = axisVector(this.muzzleAxis, new THREE.Vector3());
    this._localRecoilAxis = axisVector(this.recoilAxis, new THREE.Vector3());
    this._tmpQuat = new THREE.Quaternion();
    this._gunnerPosScratch = new THREE.Vector3();
    this._gunnerDirScratch = new THREE.Vector3();
    this._interiorPosScratch = new THREE.Vector3();
    this._interiorLookScratch = new THREE.Vector3();
    this._turretDegOut = { yawDeg: 0, pitchDeg: 0 };
    this._firePayload = {
      type: this.projectileType,
      origin: this._muzzleOrigin,
      dir: this._muzzleDir,
      speed: this.shellSpeed,
      gravity: this.gravity,
      world: this.world,
    };

    this._setupAnimations({ fireClipName, reloadClipName, cutawayClipName, idleClipName });
  }

  _findClip(name) {
    if (!name) return null;
    for (let i = 0; i < this.animations.length; i++) {
      if (this.animations[i]?.name === name) return this.animations[i];
    }
    return null;
  }

  _setupAnimations({ fireClipName, reloadClipName, cutawayClipName, idleClipName }) {
    if (!this.root || this.animations.length === 0) return;

    // Idle/Shoot looping clip mode (e.g. Peashooter)
    if (idleClipName && this._findClip(idleClipName)) {
      const mixer = new THREE.AnimationMixer(this.modelRoot || this.root);
      this.clips.mixer = mixer;
      this.clips.active = true;
      for (let i = 0; i < this.animations.length; i++) {
        const clip = this.animations[i];
        if (!clip || !clip.name) continue;
        const act = mixer.clipAction(clip);
        act.setLoop(THREE.LoopRepeat, Infinity);
        this.clips.actions.set(clip.name, act);
        this.clips.clipNames.push(clip.name);
        if (!this.clips.clipLabels[clip.name]) this.clips.clipLabels[clip.name] = clip.name;
      }
      const def = this.clips.actions.get(idleClipName);
      if (def) {
        def.reset().play();
        this.clips.selectedClip = idleClipName;
        this.clips.activeClip = idleClipName;
      }
      return;
    }

    // Mechanical fire / reload clips (e.g. M1A1 FireAndRecoil + MechanicalReload, Desert Eagle FiringCycle)
    const fireClip = this._findClip(fireClipName);
    const reloadClip = this._findClip(reloadClipName);
    if (fireClip || reloadClip) {
      this._actionMixer = new THREE.AnimationMixer(this.root);
      if (fireClip) {
        const b = getClipActiveBounds(fireClip);
        this._fireStartTime = b.start;
        this._fireSpan = b.span;
        this._fireAction = this._actionMixer.clipAction(fireClip);
        this._fireAction.setLoop(THREE.LoopOnce, 1);
        this._fireAction.clampWhenFinished = true;
      }
      if (reloadClip) {
        const b = getClipActiveBounds(reloadClip);
        this._reloadStartTime = b.start;
        this._reloadSpan = b.span;
        this._reloadAction = this._actionMixer.clipAction(reloadClip);
        this._reloadAction.setLoop(THREE.LoopOnce, 1);
        this._reloadAction.clampWhenFinished = true;
      }
    }

    const cutawayClip = this._findClip(cutawayClipName);
    if (cutawayClip) {
      this._cutawayDuration = Math.max(cutawayClip.duration, 0.001);
      this._cutawayMixer = new THREE.AnimationMixer(this.root);
      this._cutawayAction = this._cutawayMixer.clipAction(cutawayClip);
      this._cutawayAction.setLoop(THREE.LoopOnce, 1);
      this._cutawayAction.clampWhenFinished = true;
      this._cutawayAction.play();
      this._cutawayAction.paused = true;
      this._cutawayAction.time = 0;
      this._cutawayMixer.update(0);
    }
  }

  setWorld(world) {
    this.world = world;
  }

  setTurretTargetDeg(yawDeg, pitchDeg) {
    if (typeof yawDeg === 'number' && Number.isFinite(yawDeg)) {
      let rad = wrapAngle(THREE.MathUtils.clamp(yawDeg, -180, 180) * DEG2RAD);
      if (this.minYawRad !== null && this.maxYawRad !== null) {
        rad = THREE.MathUtils.clamp(rad, this.minYawRad, this.maxYawRad);
      }
      this._manualTargetYawRad = rad;
      this._manualOverrideTimer = 3.0;
    }
    if (typeof pitchDeg === 'number' && Number.isFinite(pitchDeg)) {
      this._manualTargetPitchRad = THREE.MathUtils.clamp(pitchDeg * DEG2RAD, this.minPitchRad, this.maxPitchRad);
      this._manualOverrideTimer = 3.0;
    }
  }

  getTurretDeg() {
    this._turretDegOut.yawDeg = Math.round(wrapAngle(this.turretYaw) * RAD2DEG);
    this._turretDegOut.pitchDeg = Math.round(this.gunPitch * RAD2DEG);
    return this._turretDegOut;
  }

  centerTurret() {
    this._manualTargetYawRad = 0;
    this._manualTargetPitchRad = 0;
    this._manualOverrideTimer = 2.0;
  }

  getReloadProgress() {
    if (!this.useReloadStateMachine) {
      return this._cooldownTimer > 0 ? THREE.MathUtils.clamp(1 - this._cooldownTimer / Math.max(this.cooldownS, 0.01), 0, 1) : 1.0;
    }
    if (this._fireState === 'ready') return 1.0;
    if (this._fireState === 'firing') return 0.0;
    return this._reloadProgress;
  }

  getStatusText() {
    if (this.useReloadStateMachine) {
      if (this._fireState === 'firing') return '主炮击发 / 制退';
      if (this._fireState === 'reloading') {
        const pct = Math.min(99, Math.max(0, Math.round(this._reloadProgress * 100)));
        return `机械装填中 ${pct}%`;
      }
      return '主炮就绪';
    }
    if (this._flashTimer > 0 || this._autoFireHeld || this._burstRemaining > 0 || this.clips.shootOverrideTimer > 0) {
      return this.projectileType === 'pea' ? '发射豌豆' : '射击中';
    }
    return '就绪';
  }

  getStatusMode() {
    if (
      this._fireState === 'firing'
      || this._flashTimer > 0
      || this._autoFireHeld
      || this._burstRemaining > 0
      || this.clips.shootOverrideTimer > 0
    ) {
      return 'firing';
    }
    if (this._fireState === 'reloading') return 'reloading';
    return 'ready';
  }

  isCutawayOpen() {
    return Boolean(this._userCutawayOpen || this.cameraRig?.mode === 'interior');
  }

  toggleCutaway(forceState) {
    this._userCutawayOpen = typeof forceState === 'boolean' ? forceState : !this._userCutawayOpen;
    return this.isCutawayOpen();
  }

  selectClipAction(clipName, { restart = false, asUserSelection = true } = {}) {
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
      nextAction.reset().play();
      prevAction.crossFadeTo(nextAction, 0.16, false);
    } else if (restart || !prevAction) {
      nextAction.enabled = true;
      nextAction.reset().fadeIn(0.08).play();
    }
    this.clips.activeClip = clipName;
    return true;
  }

  getGunnerAnchor(posOut, dirOut) {
    if (!this.root) return false;
    this.root.updateMatrixWorld(true);
    const pOut = posOut || this._gunnerPosScratch;
    const dOut = dirOut || this._gunnerDirScratch;
    const refNode = this.yawNode || this.pitchNode || this.root;
    if (Array.isArray(this.gunnerAnchorLocal)) {
      pOut.set(this.gunnerAnchorLocal[0], this.gunnerAnchorLocal[1], this.gunnerAnchorLocal[2]);
      refNode.localToWorld(pOut);
    } else {
      refNode.getWorldPosition(pOut);
      pOut.y += 1.25;
    }
    const aimNode = this.pitchNode || this.yawNode || this.root;
    aimNode.getWorldQuaternion(this._tmpQuat);
    dOut.copy(this._localMuzzleAxis).applyQuaternion(this._tmpQuat).normalize();
    return true;
  }

  getInteriorAnchor(posOut, lookOut) {
    if (!this.root || !Array.isArray(this.interiorCamLocal) || !Array.isArray(this.interiorLookLocal)) {
      return false;
    }
    this.root.updateMatrixWorld(true);
    const pOut = posOut || this._interiorPosScratch;
    const lOut = lookOut || this._interiorLookScratch;
    const refNode = this.yawNode || this.root;
    pOut.set(this.interiorCamLocal[0], this.interiorCamLocal[1], this.interiorCamLocal[2]);
    refNode.localToWorld(pOut);
    lOut.set(this.interiorLookLocal[0], this.interiorLookLocal[1], this.interiorLookLocal[2]);
    refNode.localToWorld(lOut);
    return true;
  }

  /**
   * Compute exact world muzzle origin and direction, launch 3D projectile VFX, trigger recoil/reload.
   * @returns {boolean}
   */
  fire() {
    if (!this.root) return false;
    if (this.useReloadStateMachine) {
      if (this._fireState !== 'ready') return false;
    } else if (this._cooldownTimer > 0) {
      return false;
    }

    this.root.updateMatrixWorld(true);

    // Muzzle world origin
    if (this.muzzleNode) {
      this.muzzleNode.getWorldPosition(this._muzzleOrigin);
    } else if (this.pitchNode) {
      this._muzzleOrigin.copy(this._localMuzzleAxis).multiplyScalar(3.5);
      this.pitchNode.localToWorld(this._muzzleOrigin);
    } else {
      this.root.getWorldPosition(this._muzzleOrigin);
      this._muzzleOrigin.y += 1.5;
    }

    // Muzzle world direction
    const dirNode = this.pitchNode || this.muzzleNode || this.yawNode || this.root;
    dirNode.getWorldQuaternion(this._tmpQuat);
    this._muzzleDir.copy(this._localMuzzleAxis).applyQuaternion(this._tmpQuat).normalize();

    // Launch projectile via unified WeaponVfxSystem
    if (this.weaponSystem && typeof this.weaponSystem.fireProjectile === 'function') {
      this._firePayload.type = this.projectileType;
      this._firePayload.origin = this._muzzleOrigin;
      this._firePayload.dir = this._muzzleDir;
      this._firePayload.speed = this.shellSpeed;
      this._firePayload.gravity = this.gravity;
      this._firePayload.world = this.world;
      this.weaponSystem.fireProjectile(this._firePayload);
    }

    if (this.cameraRig && typeof this.cameraRig.addShake === 'function' && this.shakeIntensity > 0) {
      this.cameraRig.addShake(this.shakeIntensity);
    }

    if (this.onFire) {
      this.onFire({
        origin: this._muzzleOrigin,
        dir: this._muzzleDir,
        turretYaw: this.turretYaw,
        gunPitch: this.gunPitch,
      });
    }

    this._flashTimer = this.projectileType === 'pea' ? 0.25 : 0.08;

    // Trigger clip or state machine
    if (this.clips.active && this.clips.shootClipName && this.clips.actions.has(this.clips.shootClipName)) {
      const shootAct = this.clips.actions.get(this.clips.shootClipName);
      const dur = Math.max(shootAct.getClip()?.duration || 0.55, 0.35);
      this.selectClipAction(this.clips.shootClipName, { restart: true, asUserSelection: false });
      this.clips.shootOverrideTimer = dur / Math.max(this.clips.speed, 0.25);
      this._cooldownTimer = this.cooldownS;
      return true;
    }

    if (this.useReloadStateMachine) {
      this._fireState = 'firing';
      this._stateElapsed = 0;
      this._reloadProgress = 0;
      if (this._reloadAction) this._reloadAction.stop();
      if (this._fireAction) {
        this._fireAction.reset();
        this._fireAction.time = this._fireStartTime;
        this._fireAction.play();
      } else {
        this._recoilOffset = this.recoilDistM;
      }
    } else {
      this._cooldownTimer = this.cooldownS;
      if (this._fireAction) {
        this._fireAction.reset();
        this._fireAction.time = this._fireStartTime;
        this._fireAction.play();
      } else {
        this._recoilOffset = this.recoilDistM;
      }
    }
    return true;
  }

  triggerBurst(count = 3) {
    this._burstRemaining = Math.max(this._burstRemaining, count);
  }

  setAutoFire(held) {
    this._autoFireHeld = Boolean(held);
  }

  reset() {
    this.turretYaw = 0;
    this.gunPitch = 0;
    this._manualTargetYawRad = 0;
    this._manualTargetPitchRad = 0;
    this._manualOverrideTimer = 0;
    this._recoilOffset = 0;
    this._burstRemaining = 0;
    this._cooldownTimer = 0;
    this._flashTimer = 0;
    this._fireState = 'ready';
    this._reloadProgress = 1.0;
    if (this.recoilNode) this.recoilNode.position.copy(this._recoilBasePos);
    this._applyAimTransforms(0);
  }

  /**
   * Advance turret servos, fire/reload state machine, cutaway scrub, and camera anchors.
   * @param {number} dt Delta time in seconds
   * @param {Object|null} [inputState]
   * @param {number} [parentHeadingYaw=0] Parent vehicle hull world yaw (for hull-turn stabilization)
   */
  update(dt, inputState = null, parentHeadingYaw = 0) {
    if (!this.root) return;
    const step = Math.min(Math.max(dt || 0.016, 0.0001), 0.05);
    const inp = inputState || {};

    // 1. Update looping clip mixer (e.g. Peashooter)
    if (this.clips.active && this.clips.mixer) {
      this.clips.mixer.timeScale = this.clips.speed;
      this.clips.mixer.update(step);
      if (this.clips.shootOverrideTimer > 0) {
        this.clips.shootOverrideTimer -= step;
        if (this.clips.shootOverrideTimer <= 0) {
          this.clips.shootOverrideTimer = 0;
          const restore = (this.clips.selectedClip && this.clips.selectedClip !== this.clips.shootClipName)
            ? this.clips.selectedClip
            : (this.clips.idleClipName || this.clips.clipNames[0]);
          if (restore) this.selectClipAction(restore, { asUserSelection: false });
        }
      }
    }

    // 2. Manual IJKL override or hull-stabilized camera tracking
    const kYaw = typeof inp.turretYaw === 'number'
      ? THREE.MathUtils.clamp(inp.turretYaw, -1, 1)
      : ((inp.turretLeft ? 1 : 0) - (inp.turretRight ? 1 : 0));
    const kPitch = typeof inp.turretPitch === 'number'
      ? THREE.MathUtils.clamp(inp.turretPitch, -1, 1)
      : ((inp.turretUp ? 1 : 0) - (inp.turretDown ? 1 : 0));

    if (kYaw !== 0 || kPitch !== 0) {
      this._manualOverrideTimer = 2.5;
      this._manualTargetYawRad = wrapAngle(this.turretYaw + kYaw * this.yawRateRad * 0.9 * step);
      this._manualTargetPitchRad = THREE.MathUtils.clamp(
        this.gunPitch + kPitch * this.pitchRateRad * 0.9 * step,
        this.minPitchRad,
        this.maxPitchRad
      );
    }

    let desiredYaw = this.turretYaw;
    let desiredPitch = this.gunPitch;
    if (this._manualOverrideTimer > 0) {
      this._manualOverrideTimer = Math.max(0, this._manualOverrideTimer - step);
      desiredYaw = this._manualTargetYawRad;
      desiredPitch = THREE.MathUtils.clamp(this._manualTargetPitchRad, this.minPitchRad, this.maxPitchRad);
    } else if (this.cameraRig && this.cameraRig.mode !== 'interior') {
      desiredYaw = wrapAngle(this.cameraRig.yaw - parentHeadingYaw);
      desiredPitch = THREE.MathUtils.clamp(this.cameraRig.pitch, this.minPitchRad, this.maxPitchRad);
    }

    if (this.minYawRad !== null && this.maxYawRad !== null) {
      desiredYaw = THREE.MathUtils.clamp(desiredYaw, this.minYawRad, this.maxYawRad);
    }

    const yawDiff = wrapAngle(desiredYaw - this.turretYaw);
    this.turretYaw = wrapAngle(this.turretYaw + THREE.MathUtils.clamp(yawDiff, -this.yawRateRad * step, this.yawRateRad * step));
    if (this.minYawRad !== null && this.maxYawRad !== null) {
      this.turretYaw = THREE.MathUtils.clamp(this.turretYaw, this.minYawRad, this.maxYawRad);
    }

    const pitchDiff = desiredPitch - this.gunPitch;
    this.gunPitch = THREE.MathUtils.clamp(
      this.gunPitch + THREE.MathUtils.clamp(pitchDiff, -this.pitchRateRad * step, this.pitchRateRad * step),
      this.minPitchRad,
      this.maxPitchRad
    );

    this._applyAimTransforms(parentHeadingYaw);

    // 3. Fire triggers & cooldowns
    if (this._cooldownTimer > 0) this._cooldownTimer = Math.max(0, this._cooldownTimer - step);
    if (this._flashTimer > 0) this._flashTimer = Math.max(0, this._flashTimer - step);

    if (inp.fire || this._autoFireHeld || this._burstRemaining > 0) {
      if (this.fire() && this._burstRemaining > 0) {
        this._burstRemaining -= 1;
      }
    }

    // 4. Advance mechanical action mixer + procedural recoil recovery
    if (this._actionMixer) {
      this._actionMixer.update(step);
    }
    if (!this._fireAction && this.recoilNode && this._recoilOffset > 0) {
      const recoveryRate = this.useReloadStateMachine ? 1.15 : Math.max(0.4, this.recoilDistM * 12);
      this._recoilOffset = Math.max(0, this._recoilOffset - step * recoveryRate);
      this.recoilNode.position.copy(this._recoilBasePos).addScaledVector(this._localRecoilAxis, this._recoilOffset);
    }

    if (this.useReloadStateMachine) {
      if (this._fireState === 'firing') {
        this._stateElapsed += step;
        if (this._stateElapsed >= this._fireSpan) {
          this._fireState = 'reloading';
          this._stateElapsed = 0;
          this._reloadProgress = 0;
          if (this._fireAction) this._fireAction.stop();
          if (this._reloadAction) {
            this._reloadAction.reset();
            this._reloadAction.time = this._reloadStartTime;
            this._reloadAction.play();
          }
        }
      } else if (this._fireState === 'reloading') {
        this._stateElapsed += step;
        this._reloadProgress = THREE.MathUtils.clamp(this._stateElapsed / this._reloadSpan, 0, 1);
        if (this._stateElapsed >= this._reloadSpan) {
          this._fireState = 'ready';
          this._reloadProgress = 1.0;
        }
      }
    }

    // 5. Cutaway hydraulic scrub
    if (this._cutawayMixer && this._cutawayAction) {
      const wantOpen = this.isCutawayOpen();
      const target = wantOpen ? 1.0 : 0.0;
      if (this._cutawayFactor !== target) {
        const delta = CUTAWAY_SCRUB_RATE * step;
        this._cutawayFactor = this._cutawayFactor < target
          ? Math.min(target, this._cutawayFactor + delta)
          : Math.max(target, this._cutawayFactor - delta);
        const f = this._cutawayFactor;
        const smooth = f * f * (3.0 - 2.0 * f);
        this._cutawayAction.time = smooth * (CUTAWAY_OPEN_FRACTION * this._cutawayDuration);
        this._cutawayMixer.update(0);
      }
    }

    // 6. Push camera anchors if configured
    if (this.cameraRig) {
      if (Array.isArray(this.gunnerAnchorLocal) && typeof this.cameraRig.setGunnerAnchor === 'function') {
        this.getGunnerAnchor(this._gunnerPosScratch, this._gunnerDirScratch);
        this.cameraRig.setGunnerAnchor(this._gunnerPosScratch, this._gunnerDirScratch);
      }
      if (Array.isArray(this.interiorCamLocal) && Array.isArray(this.interiorLookLocal) && typeof this.cameraRig.setInteriorAnchor === 'function') {
        this.getInteriorAnchor(this._interiorPosScratch, this._interiorLookScratch);
        this.cameraRig.setInteriorAnchor(this._interiorPosScratch, this._interiorLookScratch);
      }
    }
  }

  _applyAimTransforms(parentHeadingYaw) {
    if (this.rotateRootForYaw && this.root) {
      this.root.rotation.y = wrapAngle(parentHeadingYaw + this.turretYaw);
      return;
    }
    if (this.yawNode) {
      this.yawNode.rotation.y = this._yawBase + this.turretYaw;
    }
    if (this.pitchNode) {
      this.pitchNode.rotation[this.pitchAxis] = this._pitchBase + this.pitchSign * this.gunPitch;
    }
  }

  dispose() {
    if (this._actionMixer) {
      this._actionMixer.stopAllAction();
      if (this.root) this._actionMixer.uncacheRoot(this.root);
      this._actionMixer = null;
    }
    if (this._cutawayMixer) {
      this._cutawayMixer.stopAllAction();
      if (this.root) this._cutawayMixer.uncacheRoot(this.root);
      this._cutawayMixer = null;
    }
    if (this.clips.mixer) {
      this.clips.mixer.stopAllAction();
      if (this.modelRoot) this.clips.mixer.uncacheRoot(this.modelRoot);
      this.clips.mixer = null;
    }
    this.clips.actions.clear();
    this.yawNode = null;
    this.pitchNode = null;
    this.recoilNode = null;
    this.muzzleNode = null;
  }
}
