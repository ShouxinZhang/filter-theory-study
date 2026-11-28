import * as THREE from 'three';

const DEG2RAD = Math.PI / 180;
const RAD2DEG = 180 / Math.PI;

// Exact electromechanical geometry verified from pipeline/vehicles/m1a1.py (lines 800-833)
const HALF_TRACK_M = 1.52;
const TRACK_CIRCUIT_LEN_M = 15.155670055942;
const ROAD_WHEEL_RADIUS_M = 0.365;
const FRONT_WHEEL_RADIUS_M = 0.327;
const REAR_WHEEL_RADIUS_M = 0.360;

// M1A1 locomotion & turret servo limits
const DEFAULT_MAX_SPEED_MPS = 12.5;
const SPRINT_MAX_SPEED_MPS = 16.5;
const DEFAULT_ACCEL_MPS2 = 14.0;
const DEFAULT_BRAKE_DECEL_MPS2 = 18.0;
const DEFAULT_TURN_RATE_RAD = 1.15;

const TURRET_YAW_RATE_RAD = 1.85;
const GUN_PITCH_RATE_RAD = 1.25;
const DEFAULT_MIN_PITCH_DEG = -8;
const DEFAULT_MAX_PITCH_DEG = 20;

// Torsion-bar hull suspension (2nd-order spring-damper)
const SUSP_PITCH_K = 34.0;
const SUSP_PITCH_C = 7.8;
const SUSP_ROLL_K = 42.0;
const SUSP_ROLL_C = 8.8;
const SUSP_MAX_RAD = 0.12;

// Fallback fire / reload timing if GLB clips are absent
const FALLBACK_FIRE_DURATION_S = 1.17;
const FALLBACK_RELOAD_DURATION_S = 2.75;
const FALLBACK_RECOIL_DIST_M = 0.36;

// OpenCutaway scrubbing ceiling (0.55 * duration lands squarely on the fully-open plateau f64..126)
const CUTAWAY_OPEN_FRACTION = 0.55;
const CUTAWAY_SCRUB_RATE = 1.85;

// Camera anchor local coordinates inside TurretYaw space (Y-up, +X forward, +Z starboard)
// Gunner primary sight sits cleanly 0.19 m forward of Optical head dark face (0.604, 1.196, 0.82)
const GUNNER_LOCAL_X = 0.92;
const GUNNER_LOCAL_Y = 1.24;
const GUNNER_LOCAL_Z = 0.82;

// Interior reload close-up looks down from starboard-rear roof clear of TurretCover (lifts toward -Z)
const INTERIOR_CAM_LOCAL_X = -0.35;
const INTERIOR_CAM_LOCAL_Y = 2.38;
const INTERIOR_CAM_LOCAL_Z = 1.38;
const INTERIOR_LOOK_LOCAL_X = -0.08;
const INTERIOR_LOOK_LOCAL_Y = 0.52;
const INTERIOR_LOOK_LOCAL_Z = 0.0;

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
 * Museum-grade electromechanical controller for the M1A1 Abrams main battle tank:
 * - Differential 18-wheel + 136-track-shoe rolling via split TrackInspectionLoop L/R clips
 *   (exact 15.15567 m circuit, 1.52 m half-track, counter-rotating pivot steer, wheel-spin fallback)
 * - 2nd-order torsion-bar hull suspension pitch/roll on Hull + terrain slope alignment
 * - 360 deg hull-stabilized TurretYaw + [-8 deg, +20 deg] GunPitch servos + 1P/interior anchors
 * - Complete FireAndRecoil -> MechanicalReload + OpenCutaway (O key & interior auto-open) state machine
 */
export class TankController {
  constructor({ root, asset = null, animations = [], weaponSystem = null, cameraRig = null, rangeStage = null } = {}) {
    this.root = root;
    this.asset = asset;
    this.animations = Array.isArray(animations) ? animations : [];
    this.weaponSystem = weaponSystem;
    this.cameraRig = cameraRig;
    this.rangeStage = rangeStage;

    const caps = asset?.capabilities || {};
    const locoCfg = caps.locomotion || {};
    const turretCfg = caps.turret || {};

    this.maxSpeed = typeof locoCfg.maxSpeed === 'number' ? locoCfg.maxSpeed : DEFAULT_MAX_SPEED_MPS;
    this.sprintSpeed = Math.max(this.maxSpeed * 1.32, SPRINT_MAX_SPEED_MPS);
    this.accelRate = typeof locoCfg.accel === 'number' ? locoCfg.accel : DEFAULT_ACCEL_MPS2;
    this.turnRateMax = typeof locoCfg.turnRate === 'number' ? locoCfg.turnRate : DEFAULT_TURN_RATE_RAD;

    const pitchRange = Array.isArray(turretCfg.pitchDeg) && turretCfg.pitchDeg.length === 2
      ? turretCfg.pitchDeg
      : [DEFAULT_MIN_PITCH_DEG, DEFAULT_MAX_PITCH_DEG];
    this.minPitchRad = pitchRange[0] * DEG2RAD;
    this.maxPitchRad = pitchRange[1] * DEG2RAD;

    // Resolve GLB hierarchy nodes
    this.m1a1RootNode = this.root?.getObjectByName('M1A1_Root') || null;
    this.hullNode = this.root?.getObjectByName('Hull') || null;
    this.turretYawNode = this.root?.getObjectByName(turretCfg.yawNode || 'TurretYaw') || null;
    this.gunPitchNode = this.root?.getObjectByName(turretCfg.pitchNode || 'GunPitch') || null;
    this.gunRecoilSlideNode = this.root?.getObjectByName('GunRecoilSlide') || null;
    this.muzzleAnchorNode = this.root?.getObjectByName('M1A1_MuzzleAnchor') || null;
    this.turretCoverNode = this.root?.getObjectByName('TurretCover') || null;
    this.opticalHeadNode = this.root?.getObjectByName('Optical head dark face')
      || this.root?.getObjectByName('Optical head raised plinth')
      || null;

    // Terrain slope tilt sits on M1A1_Root (tilts tracks + running gear + hull together)
    // while torsion-bar suspension rocks Hull independently above ground-planted tracks!
    this._tiltNode = (this.m1a1RootNode && this.m1a1RootNode !== this.root)
      ? this.m1a1RootNode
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
    this._turretBaseYaw = this.turretYawNode ? this.turretYawNode.rotation.y : 0;
    this._gunBasePitch = this.gunPitchNode ? this.gunPitchNode.rotation.z : 0;
    this._recoilBaseX = this.gunRecoilSlideNode ? this.gunRecoilSlideNode.position.x : 0;

    // Locomotion & terrain alignment state
    this._spawnPos = new THREE.Vector3();
    if (this.root) this._spawnPos.copy(this.root.position);
    this._spawnYaw = this.root ? (this.root.rotation.y || 0) : 0;

    this.yaw = this._spawnYaw;
    this.speed = 0;
    this.yawRate = 0;
    this.slopePitch = 0;
    this.slopeRoll = 0;

    // Torsion-bar suspension state (on Hull)
    this.hullPitch = 0;
    this.hullPitchVel = 0;
    this.hullRoll = 0;
    this.hullRollVel = 0;

    // Stabilized turret servo state (relative to hull)
    this.turretYaw = 0;
    this.gunPitch = 0;
    this._manualTargetYawRad = 0;
    this._manualTargetPitchRad = 0;
    this._manualOverrideTimer = 0;

    // Fire -> Recoil -> Reload state machine
    this._fireState = 'ready'; // 'ready' | 'firing' | 'reloading'
    this._stateElapsed = 0;
    this._reloadProgress = 1.0;
    this._fallbackRecoilOffset = 0;
    this._prevResetInput = false;

    // Cutaway state ('O' key toggle + automatic open in 'interior' camera mode)
    this._userCutawayOpen = false;
    this._cutawayFactor = 0;

    // Animation mixers & track/action handles
    this._trackMixer = null;
    this._trackActionL = null;
    this._trackActionR = null;
    this._trackTimeStart = 0;
    this._trackTimeSpan = 8.0;
    this._phaseL = 0;
    this._phaseR = 0;
    this._fallbackWheels = [];

    this._actionMixer = null;
    this._fireAction = null;
    this._fireStartTime = 0;
    this._fireSpan = FALLBACK_FIRE_DURATION_S;
    this._reloadAction = null;
    this._reloadStartTime = 0;
    this._reloadSpan = FALLBACK_RELOAD_DURATION_S;

    this._cutawayMixer = null;
    this._cutawayAction = null;
    this._cutawayDuration = 0;

    // Pre-allocated scratch math & payloads (ZERO GC in update() / fire())
    this._posOut = new THREE.Vector3();
    this._groundNormal = new THREE.Vector3(0, 1, 0);
    this._muzzleOrigin = new THREE.Vector3();
    this._muzzleDir = new THREE.Vector3(1, 0, 0);
    this._gunnerPosScratch = new THREE.Vector3();
    this._gunnerDirScratch = new THREE.Vector3(1, 0, 0);
    this._interiorPosScratch = new THREE.Vector3();
    this._interiorLookScratch = new THREE.Vector3();
    this._tmpQuat = new THREE.Quaternion();
    this._xAxis = new THREE.Vector3(1, 0, 0);
    this._turretDegOut = { yawDeg: 0, pitchDeg: 0 };
    this._fireOptions = { speed: 165, muzzleFlashScale: 1.0 };
    this._firePayload = {
      type: 'apfsds',
      origin: this._muzzleOrigin,
      direction: this._muzzleDir,
      dir: this._muzzleDir,
      speed: 165,
      muzzleFlashScale: 1.0,
    };

    this._setupTrackDrive();
    this._setupActionAnimations();
  }

  _findClip(name) {
    for (let i = 0; i < this.animations.length; i++) {
      if (this.animations[i]?.name === name) return this.animations[i];
    }
    return null;
  }

  _setupTrackDrive() {
    if (!this.root) return;

    const inspectionClip = this._findClip('TrackInspectionLoop');
    if (inspectionClip && Array.isArray(inspectionClip.tracks) && inspectionClip.tracks.length > 0) {
      const leftTracks = [];
      const rightTracks = [];

      for (let i = 0; i < inspectionClip.tracks.length; i++) {
        const track = inspectionClip.tracks[i];
        const nodeName = extractTrackNodeName(track.name);
        if (LEFT_TRACK_RE.test(nodeName)) {
          leftTracks.push(track.clone());
        } else if (RIGHT_TRACK_RE.test(nodeName)) {
          rightTracks.push(track.clone());
        }
      }

      if (leftTracks.length > 0 && rightTracks.length > 0) {
        const bounds = getClipActiveBounds(inspectionClip);
        this._trackTimeStart = bounds.start;
        this._trackTimeSpan = bounds.span;

        const trackClipL = new THREE.AnimationClip(
          'TrackInspectionLoop_L',
          inspectionClip.duration,
          leftTracks
        );
        const trackClipR = new THREE.AnimationClip(
          'TrackInspectionLoop_R',
          inspectionClip.duration,
          rightTracks
        );

        this._trackMixer = new THREE.AnimationMixer(this.root);
        this._trackActionL = this._trackMixer.clipAction(trackClipL);
        this._trackActionR = this._trackMixer.clipAction(trackClipR);

        this._trackActionL.setLoop(THREE.LoopRepeat, Infinity);
        this._trackActionR.setLoop(THREE.LoopRepeat, Infinity);
        this._trackActionL.clampWhenFinished = false;
        this._trackActionR.clampWhenFinished = false;

        this._trackActionL.play();
        this._trackActionR.play();
        this._trackActionL.paused = true;
        this._trackActionR.paused = true;
        this._trackActionL.time = this._trackTimeStart;
        this._trackActionR.time = this._trackTimeStart;
        this._trackMixer.update(0);
        return;
      }
    }

    // Fallback: collect RoadWheel* / FrontWheel* / RearWheel* for direct local-Z spin (-ds / r)
    this.root.traverse((obj) => {
      if (!obj.name || !FALLBACK_WHEEL_RE.test(obj.name)) return;
      const side = LEFT_TRACK_RE.test(obj.name) ? 'L' : (RIGHT_TRACK_RE.test(obj.name) ? 'R' : 'C');
      let radius = ROAD_WHEEL_RADIUS_M;
      if (/^FrontWheel/i.test(obj.name)) radius = FRONT_WHEEL_RADIUS_M;
      else if (/^RearWheel/i.test(obj.name)) radius = REAR_WHEEL_RADIUS_M;
      this._fallbackWheels.push({ node: obj, side, radius });
    });
  }

  _setupActionAnimations() {
    if (!this.root) return;

    // Dedicated actionMixer ONLY for FireAndRecoil & MechanicalReload
    // (Explicitly excludes TurretTurn / GunElevate / RoofMGTurn so live servo angles are never overwritten!)
    const fireClip = this._findClip('FireAndRecoil');
    const reloadClip = this._findClip('MechanicalReload');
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

    // Dedicated cutawayMixer for OpenCutaway so scrubbing never interferes with fire/reload playback
    const cutawayClip = this._findClip('OpenCutaway');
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

  // ---------------------------------------------------------------------------
  // Standardized IActorController Interface
  // ---------------------------------------------------------------------------

  getPosition(out) {
    const target = out || this._posOut;
    if (this.root) {
      target.copy(this.root.position);
    } else {
      target.set(0, 0, 0);
    }
    return target;
  }

  getHeadingYaw() {
    return this.yaw;
  }

  getSpeed() {
    return Math.abs(this.speed);
  }

  getStatusText() {
    if (this._fireState === 'firing') return '主炮击发 / 制退';
    if (this._fireState === 'reloading') {
      const pct = Math.min(99, Math.max(0, Math.round(this._reloadProgress * 100)));
      return `机械装填中 ${pct}%`;
    }
    return '主炮就绪';
  }

  getReloadProgress() {
    if (this._fireState === 'ready') return 1.0;
    if (this._fireState === 'firing') return 0.0;
    return this._reloadProgress;
  }

  isCutawayOpen() {
    return Boolean(this._userCutawayOpen || this.cameraRig?.mode === 'interior');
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
    this._turretDegOut.pitchDeg = Math.round(this.gunPitch * RAD2DEG);
    return this._turretDegOut;
  }

  centerTurret() {
    this._manualTargetYawRad = 0;
    this._manualTargetPitchRad = 0;
    this._manualOverrideTimer = 2.0;
  }

  toggleCutaway(forceState) {
    if (typeof forceState === 'boolean') {
      this._userCutawayOpen = forceState;
    } else {
      this._userCutawayOpen = !this._userCutawayOpen;
    }
    return this.isCutawayOpen();
  }

  placeAtSpawn(spawn) {
    if (!spawn || !this.root) return;
    const x = Number.isFinite(spawn.x) ? spawn.x : 0;
    const z = Number.isFinite(spawn.z) ? spawn.z : 0;
    let y = Number.isFinite(spawn.y) ? spawn.y : 0;
    if (this.rangeStage && typeof this.rangeStage.queryGroundY === 'function') {
      const gy = this.rangeStage.queryGroundY(x, z, y);
      if (Number.isFinite(gy)) y = gy;
    }
    const yaw = Number.isFinite(spawn.yaw) ? wrapAngle(spawn.yaw) : 0;

    this._spawnPos.set(x, y, z);
    this._spawnYaw = yaw;
    this.resetPosition();
  }

  resetPosition() {
    if (!this.root) return;
    let gy = this._spawnPos.y;
    if (this.rangeStage && typeof this.rangeStage.queryGroundY === 'function') {
      const queried = this.rangeStage.queryGroundY(this._spawnPos.x, this._spawnPos.z, gy);
      if (Number.isFinite(queried)) gy = queried;
    }

    this.root.position.set(this._spawnPos.x, gy, this._spawnPos.z);
    this.yaw = this._spawnYaw;
    this.speed = 0;
    this.yawRate = 0;
    this.slopePitch = 0;
    this.slopeRoll = 0;
    this.hullPitch = 0;
    this.hullPitchVel = 0;
    this.hullRoll = 0;
    this.hullRollVel = 0;
    this.turretYaw = 0;
    this.gunPitch = 0;
    this._manualTargetYawRad = 0;
    this._manualTargetPitchRad = 0;
    this._manualOverrideTimer = 0;

    this._applyPoseTransforms();
    this._pushCameraAnchors();
  }

  // ---------------------------------------------------------------------------
  // Camera Anchors (Zero-GC)
  // ---------------------------------------------------------------------------

  getGunnerAnchor(posOut, dirOut) {
    if (!this.root) return false;
    this.root.updateMatrixWorld(true);

    const pOut = posOut || this._gunnerPosScratch;
    const dOut = dirOut || this._gunnerDirScratch;

    if (this.turretYawNode) {
      pOut.set(GUNNER_LOCAL_X, GUNNER_LOCAL_Y, GUNNER_LOCAL_Z);
      this.turretYawNode.localToWorld(pOut);
    } else {
      this.root.getWorldPosition(pOut);
      pOut.y += 2.8;
    }

    const aimNode = this.gunPitchNode || this.turretYawNode || this.root;
    aimNode.getWorldQuaternion(this._tmpQuat);
    dOut.copy(this._xAxis).applyQuaternion(this._tmpQuat).normalize();
    return true;
  }

  getInteriorAnchor(posOut, lookOut) {
    if (!this.root) return false;
    this.root.updateMatrixWorld(true);

    const pOut = posOut || this._interiorPosScratch;
    const lOut = lookOut || this._interiorLookScratch;

    if (this.turretYawNode) {
      pOut.set(INTERIOR_CAM_LOCAL_X, INTERIOR_CAM_LOCAL_Y, INTERIOR_CAM_LOCAL_Z);
      this.turretYawNode.localToWorld(pOut);
      lOut.set(INTERIOR_LOOK_LOCAL_X, INTERIOR_LOOK_LOCAL_Y, INTERIOR_LOOK_LOCAL_Z);
      this.turretYawNode.localToWorld(lOut);
    } else {
      this.root.getWorldPosition(lOut);
      lOut.y += 2.05;
      pOut.set(lOut.x - 0.35, lOut.y + 1.85, lOut.z + 1.38);
    }
    return true;
  }

  // ---------------------------------------------------------------------------
  // 120 mm Main Cannon Fire -> Recoil -> Mechanical Reload
  // ---------------------------------------------------------------------------

  fire() {
    if (!this.root || this._fireState !== 'ready') return false;

    this.root.updateMatrixWorld(true);

    // Exact world muzzle position from M1A1_MuzzleAnchor (or GunPitch fallback)
    if (this.muzzleAnchorNode) {
      this.muzzleAnchorNode.getWorldPosition(this._muzzleOrigin);
    } else if (this.gunPitchNode) {
      this._muzzleOrigin.set(4.103, 0, 0);
      this.gunPitchNode.localToWorld(this._muzzleOrigin);
    } else {
      this.root.getWorldPosition(this._muzzleOrigin);
      this._muzzleOrigin.y += 2.12;
    }

    // Exact firing axis along GunPitch world +X
    const dirNode = this.gunPitchNode || this.turretYawNode || this.root;
    dirNode.getWorldQuaternion(this._tmpQuat);
    this._muzzleDir.copy(this._xAxis).applyQuaternion(this._tmpQuat).normalize();

    // Launch visible 3D 120 mm APFSDS shell + muzzle shockwave through unified WeaponSystem
    if (this.weaponSystem && typeof this.weaponSystem.fireProjectile === 'function') {
      if (this.weaponSystem.fireProjectile.length >= 2) {
        this.weaponSystem.fireProjectile('apfsds', this._muzzleOrigin, this._muzzleDir, this._fireOptions);
      } else {
        this._firePayload.type = 'apfsds';
        this._firePayload.origin = this._muzzleOrigin;
        this._firePayload.direction = this._muzzleDir;
        this._firePayload.dir = this._muzzleDir;
        this.weaponSystem.fireProjectile(this._firePayload);
      }
    }

    // Camera recoil shake
    if (this.cameraRig && typeof this.cameraRig.addShake === 'function') {
      this.cameraRig.addShake(0.48);
    }

    // Directional torsion-bar hull recoil impulse aligned with current turret azimuth:
    // theta=0 (+X forward) -> nose pitches up (+hullPitchVel);
    // theta=+PI/2 (-Z left) -> hull rolls right (+hullRollVel).
    this.hullPitchVel += 0.52 * Math.cos(this.turretYaw);
    this.hullRollVel += 0.62 * Math.sin(this.turretYaw);

    // Transition to FireAndRecoil clip
    this._fireState = 'firing';
    this._stateElapsed = 0;
    this._reloadProgress = 0;

    if (this._reloadAction) {
      this._reloadAction.stop();
    }
    if (this._fireAction) {
      this._fireAction.reset();
      this._fireAction.time = this._fireStartTime;
      this._fireAction.play();
    } else {
      this._fallbackRecoilOffset = FALLBACK_RECOIL_DIST_M;
    }

    return true;
  }

  // ---------------------------------------------------------------------------
  // Main Simulation Step (Zero Allocations)
  // ---------------------------------------------------------------------------

  update(dt, inputState = null) {
    if (!this.root) return;
    const step = Math.min(Math.max(dt || 0.016, 0.0001), 0.05);

    // 1. Parse inputs (supports both normalized numeric { forward, turn } and boolean key maps)
    let throttle = 0;
    let steer = 0;
    let kYaw = 0;
    let kPitch = 0;
    let sprint = false;
    let fireRequested = false;
    let resetRequested = false;

    if (inputState) {
      if (typeof inputState.forward === 'number') {
        throttle = THREE.MathUtils.clamp(inputState.forward, -1, 1);
      } else {
        throttle = (inputState.forward ? 1 : 0) - (inputState.backward ? 1 : 0);
      }

      if (typeof inputState.turn === 'number') {
        steer = THREE.MathUtils.clamp(inputState.turn, -1, 1);
      } else {
        steer = ((inputState.left || inputState.yawLeft) ? 1 : 0)
          - ((inputState.right || inputState.yawRight) ? 1 : 0);
      }

      if (typeof inputState.turretYaw === 'number') {
        kYaw = THREE.MathUtils.clamp(inputState.turretYaw, -1, 1);
      } else {
        kYaw = (inputState.turretLeft ? 1 : 0) - (inputState.turretRight ? 1 : 0);
      }

      if (typeof inputState.turretPitch === 'number') {
        kPitch = THREE.MathUtils.clamp(inputState.turretPitch, -1, 1);
      } else {
        kPitch = (inputState.turretUp ? 1 : 0) - (inputState.turretDown ? 1 : 0);
      }

      sprint = Boolean(inputState.sprint);
      fireRequested = Boolean(inputState.fire);
      resetRequested = Boolean(inputState.reset);
    }

    if (resetRequested && !this._prevResetInput) {
      this.resetPosition();
    }
    this._prevResetInput = resetRequested;

    // 2. Tracked chassis kinematics & world-bound + slope ground contact
    const prevX = this.root.position.x;
    const prevY = this.root.position.y;
    const prevZ = this.root.position.z;
    const prevSpeed = this.speed;

    const activeMaxSpeed = sprint ? this.sprintSpeed : this.maxSpeed;
    const targetSpeed = throttle * activeMaxSpeed;
    const isBraking = (throttle !== 0 && Math.sign(throttle) !== Math.sign(this.speed) && Math.abs(this.speed) > 0.25);
    const accelCoeff = throttle !== 0
      ? (isBraking ? DEFAULT_BRAKE_DECEL_MPS2 : (sprint ? this.accelRate * 1.2 : this.accelRate))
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

    // Clamp inside active world arena / chess / UTSZ bounds
    let minX = -54;
    let maxX = 102;
    let minZ = -78;
    let maxZ = 78;
    if (this.rangeStage) {
      if (this.rangeStage.activeWorld === 'utsz') {
        minX = -480; maxX = 480; minZ = -480; maxZ = 480;
      } else if (this.rangeStage.activeWorld === 'chess') {
        minX = -58; maxX = 58; minZ = -58; maxZ = 58;
      }
    }

    let nx = THREE.MathUtils.clamp(prevX + fwdX * this.speed * step, minX, maxX);
    let nz = THREE.MathUtils.clamp(prevZ + fwdZ * this.speed * step, minZ, maxZ);
    if (this.rangeStage && typeof this.rangeStage.resolveHorizontalCollision === 'function') {
      const col = this.rangeStage.resolveHorizontalCollision(nx, nz, prevY, 1.9);
      if (col && col.collided) {
        nx = col.x;
        nz = col.z;
      }
    }

    let ny = prevY;
    if (this.rangeStage && typeof this.rangeStage.queryGroundY === 'function') {
      const targetGroundY = this.rangeStage.queryGroundY(nx, nz, prevY);
      if (Number.isFinite(targetGroundY)) {
        ny = prevY + (targetGroundY - prevY) * Math.min(1, step * 16.0);
      }
    }
    this.root.position.set(nx, ny, nz);

    // 3. Terrain slope alignment (12 deg arena ramp, chessboard perimeter stairs, 106 m Lianhuashan)
    if (this.rangeStage && typeof this.rangeStage.queryGroundNormal === 'function') {
      this.rangeStage.queryGroundNormal(nx, nz, ny, this._groundNormal);
    } else {
      this._groundNormal.set(0, 1, 0);
    }
    // +rotation.z lifts +X nose; +rotation.x tilts +Y toward +Z (drops right side)
    const fwdDot = -(this._groundNormal.x * fwdX + this._groundNormal.z * fwdZ);
    const sideDot = (this._groundNormal.x * rightX + this._groundNormal.z * rightZ);
    const targetSlopePitch = THREE.MathUtils.clamp(Math.asin(THREE.MathUtils.clamp(fwdDot, -0.5, 0.5)), -0.45, 0.45);
    const targetSlopeRoll = THREE.MathUtils.clamp(Math.asin(THREE.MathUtils.clamp(sideDot, -0.5, 0.5)), -0.35, 0.35);
    const slopeAlpha = Math.min(1, step * 9.0);
    this.slopePitch += (targetSlopePitch - this.slopePitch) * slopeAlpha;
    this.slopeRoll += (targetSlopeRoll - this.slopeRoll) * slopeAlpha;

    // 4. Real Differential 18-Wheel & 136-Track-Shoe Rolling (ZERO soap-bar sliding!)
    this._updateTracksAndWheels(step);

    // 5. Torsion-Bar Hull Suspension Physics (2nd-order spring-damper on Hull)
    const longAccel = (this.speed - prevSpeed) / step;
    const eqPitch = THREE.MathUtils.clamp(longAccel * 0.0026, -0.048, 0.048);
    // Turning left (yawRate > 0) while moving forward (speed > 0) leans outward right (+rotation.x)
    const eqRoll = THREE.MathUtils.clamp(this.speed * this.yawRate * 0.0042, -0.055, 0.055);

    const pitchAcc = SUSP_PITCH_K * (eqPitch - this.hullPitch) - SUSP_PITCH_C * this.hullPitchVel;
    const rollAcc = SUSP_ROLL_K * (eqRoll - this.hullRoll) - SUSP_ROLL_C * this.hullRollVel;
    this.hullPitchVel += pitchAcc * step;
    this.hullRollVel += rollAcc * step;
    this.hullPitch = THREE.MathUtils.clamp(this.hullPitch + this.hullPitchVel * step, -SUSP_MAX_RAD, SUSP_MAX_RAD);
    this.hullRoll = THREE.MathUtils.clamp(this.hullRoll + this.hullRollVel * step, -SUSP_MAX_RAD, SUSP_MAX_RAD);

    // 6. 360 deg Stabilized TurretYaw + GunPitch Servos
    this._updateTurretServos(step, kYaw, kPitch);

    // 7. Apply chassis, slope, suspension & turret transforms BEFORE fire() or anchor queries
    this._applyPoseTransforms();

    // 8. Handle fire request (after transforms are fresh so muzzle world ray is exact)
    if (fireRequested) {
      this.fire();
    }

    // 9. Advance FireAndRecoil -> MechanicalReload state machine & OpenCutaway scrub
    this._updateWeaponAnimations(step);
    this._updateCutaway(step);

    // 10. Push live gunner & interior camera anchors to GTACameraRig
    this._pushCameraAnchors();
  }

  _updateTracksAndWheels(step) {
    const vL = this.speed - this.yawRate * HALF_TRACK_M;
    const vR = this.speed + this.yawRate * HALF_TRACK_M;

    if (this._trackMixer && this._trackActionL && this._trackActionR) {
      const timePerMeter = this._trackTimeSpan / TRACK_CIRCUIT_LEN_M;
      this._phaseL = wrapPositive(this._phaseL + vL * step * timePerMeter, this._trackTimeSpan);
      this._phaseR = wrapPositive(this._phaseR + vR * step * timePerMeter, this._trackTimeSpan);

      this._trackActionL.time = this._trackTimeStart + this._phaseL;
      this._trackActionR.time = this._trackTimeStart + this._phaseR;
      this._trackMixer.update(0);
    } else if (this._fallbackWheels.length > 0) {
      const dsL = vL * step;
      const dsR = vR * step;
      const dsC = this.speed * step;
      for (let i = 0; i < this._fallbackWheels.length; i++) {
        const w = this._fallbackWheels[i];
        const ds = w.side === 'L' ? dsL : (w.side === 'R' ? dsR : dsC);
        w.node.rotation.z -= ds / w.radius;
      }
    }
  }

  _updateTurretServos(step, kYaw, kPitch) {
    if (kYaw !== 0 || kPitch !== 0) {
      this._manualOverrideTimer = 2.5;
      this._manualTargetYawRad = wrapAngle(this.turretYaw + kYaw * 1.6 * step);
      this._manualTargetPitchRad = THREE.MathUtils.clamp(
        this.gunPitch + kPitch * 1.1 * step,
        this.minPitchRad,
        this.maxPitchRad
      );
    }

    let desiredYawRad = this.turretYaw;
    let desiredPitchRad = this.gunPitch;

    if (this._manualOverrideTimer > 0) {
      this._manualOverrideTimer = Math.max(0, this._manualOverrideTimer - step);
      desiredYawRad = this._manualTargetYawRad;
      desiredPitchRad = THREE.MathUtils.clamp(
        this._manualTargetPitchRad,
        this.minPitchRad,
        this.maxPitchRad
      );
    } else if (this.cameraRig && this.cameraRig.mode !== 'interior') {
      // Hull-turn stabilization: subtract hull yaw so barrel stays locked on world camera azimuth
      desiredYawRad = wrapAngle(this.cameraRig.yaw - this.yaw);
      desiredPitchRad = THREE.MathUtils.clamp(
        this.cameraRig.pitch,
        this.minPitchRad,
        this.maxPitchRad
      );
    }

    const yawDiff = wrapAngle(desiredYawRad - this.turretYaw);
    const maxYawStep = TURRET_YAW_RATE_RAD * step;
    this.turretYaw = wrapAngle(
      this.turretYaw + THREE.MathUtils.clamp(yawDiff, -maxYawStep, maxYawStep)
    );

    const pitchDiff = desiredPitchRad - this.gunPitch;
    const maxPitchStep = GUN_PITCH_RATE_RAD * step;
    this.gunPitch = THREE.MathUtils.clamp(
      this.gunPitch + THREE.MathUtils.clamp(pitchDiff, -maxPitchStep, maxPitchStep),
      this.minPitchRad,
      this.maxPitchRad
    );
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
      this.hullNode.rotation.z = this._hullBaseZ + this.hullPitch;
      this.hullNode.rotation.x = this._hullBaseX + this.hullRoll;
    }

    if (this.turretYawNode) {
      this.turretYawNode.rotation.y = this._turretBaseYaw + this.turretYaw;
    }

    if (this.gunPitchNode) {
      // Verified GLB axis: +rotation.z raises barrel UP
      this.gunPitchNode.rotation.z = this._gunBasePitch + this.gunPitch;
    }
  }

  _updateWeaponAnimations(step) {
    if (this._actionMixer) {
      this._actionMixer.update(step);
    }

    // Procedural recoil fallback if GLB lacks FireAndRecoil clip
    if (!this._fireAction && this.gunRecoilSlideNode && this._fallbackRecoilOffset > 0) {
      this._fallbackRecoilOffset = Math.max(0, this._fallbackRecoilOffset - step * 1.15);
      this.gunRecoilSlideNode.position.x = this._recoilBaseX - this._fallbackRecoilOffset;
    }

    if (this._fireState === 'firing') {
      this._stateElapsed += step;
      if (this._stateElapsed >= this._fireSpan) {
        // Automatically chain MechanicalReload right as FireAndRecoil finishes!
        this._fireState = 'reloading';
        this._stateElapsed = 0;
        this._reloadProgress = 0;

        if (this._fireAction) {
          this._fireAction.stop();
        }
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

  _updateCutaway(step) {
    if (!this._cutawayMixer || !this._cutawayAction) return;

    const wantOpen = this._userCutawayOpen || this.cameraRig?.mode === 'interior';
    const target = wantOpen ? 1.0 : 0.0;
    if (this._cutawayFactor !== target) {
      const delta = CUTAWAY_SCRUB_RATE * step;
      if (this._cutawayFactor < target) {
        this._cutawayFactor = Math.min(target, this._cutawayFactor + delta);
      } else {
        this._cutawayFactor = Math.max(target, this._cutawayFactor - delta);
      }
      // Smoothstep hydraulic easing between 0.0 (closed) and 0.55 * clipDuration (fully lifted)
      const f = this._cutawayFactor;
      const smooth = f * f * (3.0 - 2.0 * f);
      this._cutawayAction.time = smooth * (CUTAWAY_OPEN_FRACTION * this._cutawayDuration);
      this._cutawayMixer.update(0);
    }
  }

  _pushCameraAnchors() {
    if (!this.cameraRig) return;
    if (typeof this.cameraRig.setGunnerAnchor === 'function') {
      this.getGunnerAnchor(this._gunnerPosScratch, this._gunnerDirScratch);
      this.cameraRig.setGunnerAnchor(this._gunnerPosScratch, this._gunnerDirScratch);
    }
    if (typeof this.cameraRig.setInteriorAnchor === 'function') {
      this.getInteriorAnchor(this._interiorPosScratch, this._interiorLookScratch);
      this.cameraRig.setInteriorAnchor(this._interiorPosScratch, this._interiorLookScratch);
    }
  }

  dispose() {
    if (this._trackMixer) {
      this._trackMixer.stopAllAction();
      if (this.root) this._trackMixer.uncacheRoot(this.root);
      this._trackMixer = null;
    }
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
    this._trackActionL = null;
    this._trackActionR = null;
    this._fireAction = null;
    this._reloadAction = null;
    this._cutawayAction = null;
    this._fallbackWheels.length = 0;
  }
}
