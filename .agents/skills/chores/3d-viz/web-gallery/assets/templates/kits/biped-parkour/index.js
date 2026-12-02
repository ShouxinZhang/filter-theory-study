/**
 * @module @viz3d/kit-biped-parkour
 * Biped locomotion, sprint, jump, ladder climbing, ledge mantling, jump-pad boost,
 * melee combos, articulated tactical stances, and optional DragonFlight mount.
 * Zero host coupling — depends only on 'three' and '@viz3d/kit-registry'.
 */
import * as THREE from 'three';
import { WALK_CAPSULE, verticalSpeedAfterMove } from './ground_motion.js';
import { disposeObject3D } from '@viz3d/kit-registry';
import { DragonFlight } from './dragon_flight.js';
import { LayeredBipedAnimFSM, DEFAULT_BIPED_CLIP_LABELS } from './anim_fsm.js';

export { DragonFlight, LayeredBipedAnimFSM };

const GRAVITY = 19.6;
const JUMP_VEL = 7.4;

export const COMMANDO_STANCES = Object.freeze([
  { id: 'idle', label: '待机' },
  { id: 'patrol', label: '巡逻' },
  { id: 'aim', label: '抬枪瞄准' },
  { id: 'shoot', label: '三连发射击' },
  { id: 'collapsed', label: '倒地' },
]);

const COMMANDO_STANCE_STATUS = {
  idle: '待机',
  patrol: '巡逻中',
  aim: '瞄准就绪',
  shoot: '三连发射击',
  collapsed: '已倒地',
};

const COMMANDO_JOINTS = [
  'CMD_Pelvis', 'CMD_Torso', 'CMD_Head',
  'CMD_ArmL', 'CMD_ArmR', 'CMD_ArmR_WeaponAnchor',
  'CMD_LegL_Upper', 'CMD_LegL_Lower',
  'CMD_LegR_Upper', 'CMD_LegR_Lower',
];

const DEFAULT_CLIP_LABELS = DEFAULT_BIPED_CLIP_LABELS;

function wrapAngle(rad) {
  let a = rad;
  while (a > Math.PI) a -= Math.PI * 2;
  while (a < -Math.PI) a += Math.PI * 2;
  return a;
}

/**
 * Unified Biped / Parkour / Articulated Character / Optional Dragon Mount Controller.
 */
export class BipedParkourController {
  /**
   * @param {{
   *   root: THREE.Object3D,
   *   modelRoot?: THREE.Object3D|null,
   *   asset?: Object|null,
   *   caps?: Object|null,
   *   animations?: Array<THREE.AnimationClip>,
   *   weaponSystem?: Object|null,
   *   cameraRig?: Object|null,
   *   world?: Object|null,
   *   rangeStage?: Object|null,
   *   gltfLoader?: Object|null,
   * }} [options]
   */
  constructor({
    root,
    modelRoot = null,
    asset = null,
    caps = null,
    animations = [],
    weaponSystem = null,
    cameraRig = null,
    world = null,
    rangeStage = null,
    gltfLoader = null,
    onMeleeHit = null,
  } = {}) {
    this.root = root || null;
    this.modelRoot = modelRoot || this.root?.children?.[0] || this.root;
    this.asset = asset;
    this.caps = caps || asset?.capabilities || {};
    this.animations = Array.isArray(animations) ? animations : [];
    this.weaponSystem = weaponSystem;
    this.cameraRig = cameraRig;
    this.world = world || rangeStage || null;
    this.rangeStage = this.world;
    this.gltfLoader = gltfLoader;
    this._onMeleeHit = typeof onMeleeHit === 'function' ? onMeleeHit : null;

    this._spawnPos = new THREE.Vector3();
    if (this.root) this._spawnPos.copy(this.root.position);
    this._spawnYaw = this.root ? (this.root.rotation.y || 0) : 0;

    this.loco = {
      type: this.caps?.locomotion?.type || (this.caps?.character?.type === 'articulated_commando' ? 'commando' : 'biped'),
      speed: 0,
      vel: new THREE.Vector3(),
      velY: 0,
      grounded: true,
      yaw: this._spawnYaw,
      altitude: 0,
      climbing: false,
      climbSpeed: 0,
      climbTopY: 0,
      climbBaseY: 0,
      climbNormalX: 0,
      climbNormalZ: 1,
      climbAttachX: 0,
      climbAttachZ: 0,
      climbTopLandingX: 0,
      climbTopLandingZ: 0,
      climbCooldown: 0,
      mantling: false,
      mantleProgress: 0,
      mantleStart: new THREE.Vector3(),
      mantleEnd: new THREE.Vector3(),
      jumpPadBoostTimer: 0,
    };

    this.fsm = null;
    this._hitstopTimer = 0;
    this._hasMoveInput = false;
    this._motionScratch = {
      speed: 0,
      maxSpeed: 5.2,
      hasMoveInput: false,
      sprint: false,
      grounded: true,
      velY: 0,
      climbing: false,
      climbSpeed: 0,
      mantling: false,
      actorYaw: 0,
      cameraYaw: 0,
      cameraPitch: -0.16,
    };

    this.clips = {
      active: false,
      mixer: null,
      actions: new Map(),
      clipNames: [],
      clipLabels: {},
      clipMeta: {},
      selectedClip: null,
      activeClip: null,
      moveClip: null,
      jumpClip: null,
      combatClips: [],
      speed: 1.0,
      isMovingOverride: false,
      isAirborneOverride: false,
      strikeFlashTimer: 0,
      pendingStrikeTimer: 0,
      lungeTimer: 0,
      lungeSpeed: 0,
    };

    this.char = {
      active: false,
      stance: 'idle',
      time: 0,
      burstPause: 0,
      burstShotsLeft: 0,
      patrolAngle: 0,
      nodes: {},
      rest: {},
    };
    this.attachedWeapon = null;

    this._muzzleNode = null;
    this._cooldownS = this.caps?.weapon?.cooldownS ?? this.caps?.weapon?.cooldown ?? 0.12;
    this._shellSpeed = this.caps?.weapon?.shellSpeed ?? this.caps?.weapon?.tracerSpeed ?? 135;
    this._cooldownTimer = 0;
    this._burstRemaining = 0;
    this._autoFireHeld = false;
    this._flashTimer = 0;

    this.dragon = null;
    this.modelYawOffset = 0;
    this._dragonAdapter = null;
    this._dragonInput = {
      forward: false,
      backward: false,
      left: false,
      right: false,
      yawLeft: false,
      yawRight: false,
      up: false,
      down: false,
    };

    this._prevJumpInput = false;
    this._prevResetInput = false;

    // Pre-allocated scratch math objects (zero GC)
    this._bodyCapsule = {...WALK_CAPSULE, motorId: this.root?.uuid || 'player'};
    this._bodyDisplacement = new THREE.Vector3();
    this._posOut = new THREE.Vector3();
    this._vA = new THREE.Vector3();
    this._vB = new THREE.Vector3();
    this._vC = new THREE.Vector3();
    this._muzzleOrigin = new THREE.Vector3();
    this._muzzleDir = new THREE.Vector3(1, 0, 0);
    this._qA = new THREE.Quaternion();
    this._xAxis = new THREE.Vector3(1, 0, 0);
    this._bounds = { minX: -54, maxX: 102, minZ: -78, maxZ: 78 };
    this._firePayload = {
      type: 'tracer',
      origin: this._muzzleOrigin,
      dir: this._muzzleDir,
      speed: this._shellSpeed,
      gravity: 1.5,
      world: this.world,
    };
    this._meleeResult = { hit: false, clipName: null, buffered: false, started: false, comboStep: 0, mode: 'full' };

    this._setupRig();
  }

  setWorld(world) {
    this.world?.physics?.resetCharacter(this._bodyCapsule.motorId);
    this.world = world;
    this.rangeStage = world;
    if (this._dragonAdapter) {
      this._dragonAdapter.stage = world;
    }
  }

  _setupRig() {
    const charCfg = this.caps?.character || {};
    const isCommando = charCfg.type === 'articulated_commando';

    if (!isCommando && this.loco.type !== 'dragon' && this.animations.length > 0) {
      this._setupLayeredFsm(charCfg);
    } else if (!isCommando && this.animations.length > 0) {
      this._setupGltfClips(charCfg);
    } else if (isCommando) {
      this._setupCommandoNodes();
    }

    if (this.loco.type === 'dragon' && this.modelRoot) {
      this._dragonAdapter = {
        modelRoot: this.modelRoot,
        actorRoot: this.root,
        stage: this.world,
        caps: this.caps,
        input: this._dragonInput,
        loco: this.loco,
        clips: this.clips,
        modelYawOffset: this.modelYawOffset,
        setCharacterAction: (clipName, opts) => this.selectAction(clipName, opts),
      };
      this.dragon = new DragonFlight(this._dragonAdapter);
    }
  }

  _setupLayeredFsm(cfg) {
    if (!this.modelRoot) return;
    const yawOffset = typeof this.caps?.modelYawOffset === 'number'
      ? this.caps.modelYawOffset
      : Math.PI / 2;
    this.modelYawOffset = yawOffset;
    this.modelRoot.rotation.y = yawOffset;

    this.fsm = new LayeredBipedAnimFSM({
      modelRoot: this.modelRoot,
      animations: this.animations,
      cfg,
      onMeleeHitFrame: (clipName, comboStep) => {
        const hit = this._performMeleeHitCheck();
        if (hit) {
          this._hitstopTimer = 0.048;
          if (this._onMeleeHit) this._onMeleeHit(clipName, comboStep);
        }
      },
    });

    this.clips.active = true;
    this.clips.mixer = this.fsm.mixer;
    this.clips.clipNames = this.fsm.clipNames;
    this.clips.clipLabels = this.fsm.clipLabels;
    this.clips.clipMeta = this.fsm.clipMeta;
    this.clips.combatClips = this.fsm.combatClips;
    this.clips.moveClip = this.fsm.sourceClips.has('Run') ? 'Run' : (this.fsm.sourceClips.has('Walk') ? 'Walk' : null);
    this.clips.jumpClip = this.fsm.sourceClips.has('Jump') ? 'Jump' : null;
    this.clips.activeClip = this.fsm.getActiveDisplayClipId();
    this.clips.selectedClip = this.clips.activeClip;
  }

  _syncClipsFromFsm() {
    if (!this.fsm) return;
    this.clips.active = true;
    this.clips.mixer = this.fsm.mixer;
    this.clips.clipNames = this.fsm.clipNames;
    this.clips.clipLabels = this.fsm.clipLabels;
    this.clips.clipMeta = this.fsm.clipMeta;
    this.clips.combatClips = this.fsm.combatClips;
    this.clips.moveClip = this.fsm.sourceClips.has('Run') ? 'Run' : (this.fsm.sourceClips.has('Walk') ? 'Walk' : null);
    this.clips.jumpClip = this.fsm.sourceClips.has('Jump') ? 'Jump' : null;
    this.clips.activeClip = this.fsm.getActiveDisplayClipId();
    if (!this.clips.selectedClip || !this.fsm.sourceClips.has(this.clips.selectedClip)) {
      this.clips.selectedClip = this.clips.activeClip;
    }
  }

  /**
   * Zero-interruption hot-mounting of external skeleton `.anim.glb` clips onto this controller.
   * Syncs `refSpeed` anti-foot-sliding metadata and external/embedded source telemetry.
   *
   * @param {Array<THREE.AnimationClip>} clips
   * @param {Map<string, Object>|Record<string, Object>} [metaByName={}]
   * @returns {{ mountedCount: number, overriddenNames: string[], appendedNames: string[], clipNames: string[] }}
   */
  mountExternalClips(clips = [], metaByName = {}) {
    const emptyRes = {
      mountedCount: 0,
      overriddenNames: [],
      appendedNames: [],
      clipNames: this.clips.clipNames.slice(),
    };
    if (!Array.isArray(clips) || clips.length === 0) return emptyRes;

    const readMeta = (name) => {
      if (!metaByName || !name) return null;
      if (metaByName instanceof Map) return metaByName.get(name) || null;
      return metaByName[name] || null;
    };

    if (this.fsm) {
      const res = this.fsm.mountExternalClips(clips, metaByName);
      this._syncClipsFromFsm();
      return res;
    }

    // Character started without embedded animations -> bootstrap LayeredBipedAnimFSM directly
    const charCfg = this.caps?.character || {};
    if (!this.char.active && this.loco.type !== 'dragon' && this.modelRoot) {
      const nextMeta = { ...(charCfg.clipMeta || {}) };
      const nextLabels = { ...(charCfg.clipLabels || {}) };
      const appendedNames = [];
      for (let i = 0; i < clips.length; i++) {
        const c = clips[i];
        if (!c || !c.name) continue;
        const m = readMeta(c.name) || {};
        nextMeta[c.name] = { ...m, name: c.name, source: m.source || 'external' };
        if (m.label) nextLabels[c.name] = m.label;
        appendedNames.push(c.name);
      }
      this.animations = clips.slice();
      this._setupLayeredFsm({ ...charCfg, clipLabels: nextLabels, clipMeta: nextMeta });
      return {
        mountedCount: appendedNames.length,
        overriddenNames: [],
        appendedNames,
        clipNames: this.clips.clipNames.slice(),
      };
    }

    // Legacy non-FSM clip mixer (e.g. Dragon)
    if (this.clips.active && this.clips.mixer) {
      const overriddenNames = [];
      const appendedNames = [];
      for (let i = 0; i < clips.length; i++) {
        const clip = clips[i];
        if (!clip || !clip.name) continue;
        const name = clip.name;
        const meta = readMeta(name);
        const existed = this.clips.actions.has(name);
        if (existed && meta?.overrideEmbedded === false) continue;

        const wasActive = this.clips.activeClip === name;
        let prevTime = 0;
        if (existed) {
          const oldAction = this.clips.actions.get(name);
          prevTime = oldAction ? oldAction.time : 0;
          if (oldAction) {
            oldAction.stop();
            const oldClip = oldAction.getClip?.();
            if (oldClip) {
              this.clips.mixer.uncacheAction(oldClip, this.modelRoot);
              this.clips.mixer.uncacheClip(oldClip);
            }
          }
          overriddenNames.push(name);
        } else {
          this.clips.clipNames.push(name);
          appendedNames.push(name);
        }

        const nextAction = this.clips.mixer.clipAction(clip);
        nextAction.setLoop(meta?.loop === false ? THREE.LoopOnce : THREE.LoopRepeat, meta?.loop === false ? 1 : Infinity);
        this.clips.actions.set(name, nextAction);
        this.clips.clipLabels[name] = meta?.label || this.clips.clipLabels[name] || DEFAULT_CLIP_LABELS[name] || name;
        this.clips.clipMeta[name] = {
          ...(meta || {}),
          name,
          source: meta?.source || 'external',
          duration: clip.duration,
        };
        if (wasActive) {
          nextAction.reset();
          nextAction.time = clip.duration > 0 ? (prevTime % clip.duration) : 0;
          nextAction.play();
        }
      }
      this.clips.mixer.update(0);
      return {
        mountedCount: overriddenNames.length + appendedNames.length,
        overriddenNames,
        appendedNames,
        clipNames: this.clips.clipNames.slice(),
      };
    }

    return emptyRes;
  }

  getClipMeta(clipName) {
    if (this.fsm) return this.fsm.getClipMeta(clipName);
    return clipName ? (this.clips.clipMeta[clipName] || null) : null;
  }

  getClipSources() {
    if (this.fsm) return this.fsm.getClipSources();
    const out = {};
    for (let i = 0; i < this.clips.clipNames.length; i++) {
      const n = this.clips.clipNames[i];
      out[n] = this.clips.clipMeta[n]?.source || 'embedded';
    }
    return out;
  }

  getExternalClipNames() {
    if (this.fsm) return this.fsm.getExternalClipNames();
    return this.clips.clipNames.filter((n) => this.clips.clipMeta[n]?.source === 'external');
  }

  _setupGltfClips(cfg) {
    if (!this.modelRoot) return;
    const yawOffset = typeof this.caps?.modelYawOffset === 'number'
      ? this.caps.modelYawOffset
      : Math.PI / 2;
    this.modelYawOffset = yawOffset;
    this.modelRoot.rotation.y = yawOffset;

    const mixer = new THREE.AnimationMixer(this.modelRoot);
    this.clips.mixer = mixer;
    this.clips.active = true;
    this.clips.actions.clear();
    this.clips.clipNames = [];
    this.clips.clipLabels = { ...(cfg.clipLabels || {}) };
    this.clips.clipMeta = {};
    const initialMeta = cfg.clipMeta || null;

    for (let i = 0; i < this.animations.length; i++) {
      const clip = this.animations[i];
      if (!clip || !clip.name) continue;
      const action = mixer.clipAction(clip);
      action.setLoop(THREE.LoopRepeat, Infinity);
      this.clips.actions.set(clip.name, action);
      this.clips.clipNames.push(clip.name);
      const m = initialMeta instanceof Map ? initialMeta.get(clip.name) : initialMeta?.[clip.name];
      if (!this.clips.clipLabels[clip.name]) {
        this.clips.clipLabels[clip.name] = m?.label || DEFAULT_CLIP_LABELS[clip.name] || clip.name;
      }
      this.clips.clipMeta[clip.name] = {
        ...(m || {}),
        name: clip.name,
        source: m?.source || 'embedded',
        duration: clip.duration,
      };
    }

    this.clips.moveClip = cfg.moveClip || (this.clips.actions.has('Run') ? 'Run' : null);
    this.clips.jumpClip = cfg.jumpClip || (this.clips.actions.has('Jump') ? 'Jump' : null);
    if (Array.isArray(cfg.combatClips) && cfg.combatClips.length > 0) {
      this.clips.combatClips = cfg.combatClips.filter((n) => this.clips.actions.has(n));
    } else {
      const autoCombat = ['Boxing', 'HighKick', 'ElbowStrike'].filter((n) => this.clips.actions.has(n));
      this.clips.combatClips = autoCombat.length > 0 ? autoCombat : this.clips.clipNames.slice(0, 1);
    }

    const defaultClip = (cfg.defaultClip && this.clips.actions.has(cfg.defaultClip))
      ? cfg.defaultClip
      : this.clips.clipNames[0];

    if (defaultClip) {
      const firstAction = this.clips.actions.get(defaultClip);
      firstAction.reset().play();
      this.clips.selectedClip = defaultClip;
      this.clips.activeClip = defaultClip;
    }
  }

  _setupCommandoNodes() {
    if (!this.modelRoot) return;
    this.char.active = true;
    this.char.stance = 'idle';
    this.char.time = 0;
    this.char.burstPause = 0;
    this.char.burstShotsLeft = 0;
    this.char.patrolAngle = 0;
    this.char.nodes = {};
    this.char.rest = {};

    for (let i = 0; i < COMMANDO_JOINTS.length; i++) {
      const name = COMMANDO_JOINTS[i];
      const node = this.modelRoot.getObjectByName(name);
      if (node) {
        this.char.nodes[name] = node;
        this.char.rest[name] = {
          pos: node.position.clone(),
          rot: node.rotation.clone(),
        };
      }
    }

    const muzzleName = this.caps?.weapon?.muzzleNode || 'AK47_MuzzleFlash';
    this._muzzleNode = this.modelRoot.getObjectByName(muzzleName) || null;
  }

  /**
   * Optional async initialization (e.g. attach external weapon GLB specified via `weaponAssetUrl`).
   * @param {{ weaponAssetUrl?: string }} [opts]
   */
  async init({ weaponAssetUrl } = {}) {
    if (!this.char.active || !this.gltfLoader) return;
    const cfg = this.caps?.character || {};
    const url = weaponAssetUrl || cfg.weaponAssetUrl || null;
    const anchor = this.char.nodes[cfg.weaponAnchor || 'CMD_ArmR_WeaponAnchor'];
    if (!anchor || !url) return;

    try {
      const wGltf = await this.gltfLoader.loadAsync(url);
      const wRoot = wGltf.scene;
      wRoot.traverse((obj) => {
        if (obj.isMesh) {
          obj.castShadow = true;
          obj.receiveShadow = true;
        }
      });
      wRoot.position.set(0.06, -0.04, 0.0);
      wRoot.rotation.set(0, 0, 0);
      anchor.add(wRoot);
      this.attachedWeapon = wRoot;

      const muzzleName = this.caps?.weapon?.muzzleNode || 'AK47_MuzzleFlash';
      this._muzzleNode = wRoot.getObjectByName(muzzleName)
        || this.modelRoot?.getObjectByName(muzzleName)
        || null;
      if (this._muzzleNode && /flash/i.test(this._muzzleNode.name)) {
        this._muzzleNode.visible = false;
      }
    } catch (err) {
      console.warn('[kit-biped-parkour] Failed to attach weapon:', err);
    }
  }

  getPosition(out) {
    const target = out || this._posOut;
    if (this.root) target.copy(this.root.position);
    else target.set(0, 0, 0);
    return target;
  }

  getHeadingYaw() {
    return this.loco.yaw;
  }

  getSpeed() {
    return Math.abs(this.loco.speed || 0);
  }

  isDragon() {
    return Boolean(this.dragon);
  }

  isMeleeBiped() {
    return this.clips.active && !this.char.active && !this.dragon && !this.caps?.weapon;
  }

  getStatusText() {
    if (this.dragon) {
      return this.clips.clipLabels[this.clips.activeClip] || this.clips.activeClip || '栖地';
    }
    if (this._flashTimer > 0 || this._autoFireHeld || this._burstRemaining > 0) {
      return '开火中';
    }
    if (this.fsm) {
      if (this.loco.mantling) return '扒檐登台';
      if (this.loco.jumpPadBoostTimer > 0 && !this.loco.grounded) return '弹射腾空';
      return this.fsm.getStatusText();
    }
    if (this.clips.active) {
      if (this.loco.climbing) return '攀爬中';
      if (this.loco.mantling) return '扒檐登台';
      if (this.loco.jumpPadBoostTimer > 0 && !this.loco.grounded) return '弹射腾空';
      const label = this.clips.clipLabels[this.clips.activeClip] || this.clips.activeClip || '演练中';
      if (this.clips.strikeFlashTimer > 0) return `出招 · ${label}`;
      if (!this.loco.grounded) return '腾空跳跃';
      return label;
    }
    if (this.char.active) {
      return COMMANDO_STANCE_STATUS[this.char.stance] || '演练中';
    }
    return '就绪';
  }

  getStatusMode() {
    if (this.dragon) return 'ready';
    if (this._flashTimer > 0 || this._autoFireHeld || this._burstRemaining > 0) return 'firing';
    if (this.fsm) {
      if (
        this.loco.climbing
        || this.loco.mantling
        || (this.loco.jumpPadBoostTimer > 0 && !this.loco.grounded)
        || this.fsm.isMeleeActive()
      ) {
        return 'firing';
      }
      return 'ready';
    }
    if (this.clips.active) {
      if (
        this.loco.climbing
        || this.loco.mantling
        || (this.loco.jumpPadBoostTimer > 0 && !this.loco.grounded)
        || this.clips.strikeFlashTimer > 0
      ) {
        return 'firing';
      }
    }
    return 'ready';
  }

  getActionEntries() {
    if (this.clips.active) {
      return this.clips.clipNames.map((name) => ({
        id: name,
        label: this.clips.clipLabels[name] || name,
      }));
    }
    if (this.char.active) {
      return [...COMMANDO_STANCES];
    }
    return [];
  }

  getActiveActionId() {
    if (this.fsm) return this.fsm.getActiveDisplayClipId();
    if (this.clips.active) return this.clips.selectedClip || this.clips.activeClip;
    if (this.char.active) return this.char.stance;
    return null;
  }

  getActionLabel(id) {
    if (this.fsm) return this.fsm.getClipLabel(id);
    if (this.clips.active) return this.clips.clipLabels[id] || id;
    const found = COMMANDO_STANCES.find((s) => s.id === id);
    return found ? found.label : id;
  }

  getFsmDebugState() {
    return this.fsm ? this.fsm.getDebugState() : null;
  }

  selectAction(actionId, { restart = false, asUserSelection = true } = {}) {
    if (this.fsm) {
      const ok = this.fsm.selectManualAction(actionId, {
        restart,
        isMoving: this._hasMoveInput || this.loco.speed > 0.45,
      });
      if (ok) {
        if (asUserSelection) this.clips.selectedClip = actionId;
        this.clips.activeClip = this.fsm.getActiveDisplayClipId();
      }
      return ok;
    }

    if (this.clips.active) {
      if (!this.clips.actions.has(actionId)) return false;
      const nextAction = this.clips.actions.get(actionId);
      const prevName = this.clips.activeClip;
      const prevAction = prevName ? this.clips.actions.get(prevName) : null;

      if (asUserSelection) {
        this.clips.selectedClip = actionId;
      }

      if (prevAction && prevAction !== nextAction) {
        nextAction.enabled = true;
        nextAction.reset().play();
        prevAction.crossFadeTo(nextAction, 0.2, false);
      } else if (restart || !prevAction) {
        nextAction.enabled = true;
        nextAction.reset().fadeIn(0.1).play();
      }
      this.clips.activeClip = actionId;
      return true;
    }

    if (this.char.active) {
      this.char.stance = actionId;
      this.char.time = 0;
      if (actionId === 'shoot') {
        this.char.burstShotsLeft = 3;
        this.char.burstPause = 0.08;
      } else {
        this.char.burstShotsLeft = 0;
      }
      if (actionId !== 'patrol' && this.root) {
        const groundY = this.world && typeof this.world.queryGroundY === 'function'
          ? this.world.queryGroundY(this._spawnPos.x, this._spawnPos.z, this._spawnPos.y)
          : this._spawnPos.y;
        this.root.position.set(this._spawnPos.x, groundY, this._spawnPos.z);
        this.loco.yaw = this._spawnYaw;
        this.root.rotation.set(0, this.loco.yaw, 0);
      }
      return true;
    }
    return false;
  }

  setAnimSpeed(rate) {
    const clamped = Math.max(0.25, Math.min(2.0, Number(rate) || 1.0));
    this.clips.speed = clamped;
    if (this.fsm) {
      this.fsm.setAnimSpeed(clamped);
    } else if (this.clips.mixer) {
      this.clips.mixer.timeScale = clamped;
    }
    return clamped;
  }

  toggleFlight() {
    if (this.dragon) {
      this.dragon.toggle();
      return true;
    }
    return false;
  }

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
    this.world?.physics?.resetCharacter(this._bodyCapsule.motorId);
    let gy = this._spawnPos.y;
    if (this.world && typeof this.world.queryGroundY === 'function') {
      const queried = this.world.queryGroundY(this._spawnPos.x, this._spawnPos.z, gy);
      if (Number.isFinite(queried)) gy = queried;
    }

    this.loco.speed = 0;
    this.loco.vel.set(0, 0, 0);
    this.loco.velY = 0;
    this.loco.grounded = true;
    this.loco.yaw = this._spawnYaw;
    this.loco.altitude = gy;
    this.loco.climbing = false;
    this.loco.climbSpeed = 0;
    this.loco.climbCooldown = 0;
    this.loco.mantling = false;
    this.loco.mantleProgress = 0;
    this.loco.jumpPadBoostTimer = 0;

    this.clips.lungeTimer = 0;
    this.clips.pendingStrikeTimer = 0;
    this.clips.strikeFlashTimer = 0;
    this.clips.isMovingOverride = false;
    this.clips.isAirborneOverride = false;
    this._hitstopTimer = 0;
    this._hasMoveInput = false;

    this.root.position.set(this._spawnPos.x, gy, this._spawnPos.z);
    this.root.rotation.set(0, this.loco.yaw, 0);
    if (this.modelRoot && this.modelRoot !== this.root) {
      this.modelRoot.rotation.set(0, this.modelYawOffset, 0);
    }

    if (this.fsm) {
      this.fsm.reset();
      this.clips.activeClip = this.fsm.getActiveDisplayClipId();
      this.clips.selectedClip = this.clips.activeClip;
    }
    if (this.dragon) this.dragon.reset();
    this.root.updateMatrixWorld(true);
  }

  _startMantle(targetX, targetY, targetZ) {
    this.loco.climbing = false;
    this.loco.climbSpeed = 0;
    this.loco.mantling = true;
    this.loco.mantleProgress = 0;
    this.loco.grounded = false;
    this.loco.velY = 0;
    this.loco.vel.set(0, 0, 0);
    this.loco.mantleStart.copy(this.root.position);
    this.loco.mantleEnd.set(targetX, targetY, targetZ);

    if (!this.fsm) {
      const jumpClip = this.clips.jumpClip;
      if (this.clips.active && jumpClip && this.clips.actions.has(jumpClip)) {
        this.clips.isAirborneOverride = true;
        this.selectAction(jumpClip, { restart: true, asUserSelection: false });
      }
    }
  }

  _engageLadder(zone) {
    this.loco.climbing = true;
    this.loco.climbSpeed = 0;
    this.loco.mantling = false;
    this.loco.grounded = false;
    this.loco.velY = 0;
    this.loco.vel.set(0, 0, 0);
    this.loco.climbTopY = zone.topY;
    this.loco.climbBaseY = zone.baseY;
    this.loco.climbNormalX = zone.normalX;
    this.loco.climbNormalZ = zone.normalZ;
    this.loco.climbAttachX = zone.attachX;
    this.loco.climbAttachZ = zone.attachZ;
    this.loco.climbTopLandingX = zone.topLandingX ?? zone.attachX;
    this.loco.climbTopLandingZ = zone.topLandingZ ?? zone.attachZ;

    this.loco.yaw = Math.atan2(zone.normalZ, -zone.normalX);
    this.root.rotation.y = this.loco.yaw;

    if (!this.fsm) {
      const climbClip = this.clips.moveClip || this.clips.jumpClip;
      if (this.clips.active && climbClip && this.clips.actions.has(climbClip)) {
        this.clips.isAirborneOverride = false;
        this.clips.isMovingOverride = true;
        this.selectAction(climbClip, { asUserSelection: false });
      }
    }
  }

  triggerJump() {
    if (this.dragon) {
      this.dragon.toggle();
      return true;
    }
    if (!this.root || this.loco.type !== 'biped') return false;
    if (this.loco.mantling) return false;

    const pos = this.root.position;
    if (this.loco.climbing) {
      if (pos.y >= this.loco.climbTopY - 1.15) {
        this._startMantle(this.loco.climbTopLandingX, this.loco.climbTopY, this.loco.climbTopLandingZ);
        return true;
      }
      this.loco.climbing = false;
      this.loco.climbSpeed = 0;
      this.loco.climbCooldown = 0.35;
      this.loco.grounded = false;
      this.loco.velY = JUMP_VEL * 1.05;
      this.loco.vel.x = this.loco.climbNormalX * 3.8;
      this.loco.vel.z = this.loco.climbNormalZ * 3.8;
      if (!this.fsm) {
        const jumpClip = this.clips.jumpClip;
        if (this.clips.active && jumpClip && this.clips.actions.has(jumpClip)) {
          this.clips.isAirborneOverride = true;
          this.selectAction(jumpClip, { restart: true, asUserSelection: false });
        }
      }
      return true;
    }

    if (this.world && typeof this.world.queryClimbZone === 'function') {
      const zone = this.world.queryClimbZone(pos.x, pos.y, pos.z);
      if (zone && zone.canClimb) {
        if (zone.kind === 'ladder' && this.loco.climbCooldown <= 0) {
          this._engageLadder(zone);
          return true;
        }
        if (zone.kind === 'ledge') {
          this._startMantle(zone.topLandingX, zone.topY, zone.topLandingZ);
          return true;
        }
      }
    }

    if (!this.loco.grounded) return false;
    this.loco.velY = JUMP_VEL;
    this.loco.grounded = false;
    if (!this.fsm) {
      const jumpClip = this.clips.jumpClip;
      if (this.clips.active && jumpClip && this.clips.actions.has(jumpClip)) {
        this.clips.isAirborneOverride = true;
        this.selectAction(jumpClip, { restart: true, asUserSelection: false });
      }
    }
    return true;
  }

  /**
   * Set or clear persistent upper-body weapon hold pose (`PistolAim` / `RifleAim` / `StaffIdle` / `null`).
   * @param {string|null} clipName
   * @param {{ fadeDuration?: number, restart?: boolean }} [opts]
   * @returns {boolean}
   */
  setUpperHoldPose(clipName, opts) {
    if (!this.fsm) return false;
    const ok = this.fsm.setUpperHoldPose(clipName, opts);
    if (ok) {
      this.clips.activeClip = this.fsm.getActiveDisplayClipId();
    }
    return ok;
  }

  /**
   * Currently equipped persistent upper-body hold pose clip name, or `null`.
   * @returns {string|null}
   */
  getUpperHoldPose() {
    return this.fsm ? this.fsm.getUpperHoldPose() : null;
  }

  /**
   * Trigger a one-shot weapon or custom action clip via Layer 1 ping-pong slots.
   * @param {string} clipName
   * @param {{
   *   layer?: 'upper'|'full'|'auto',
   *   hitPhase?: number|number[]|null,
   *   lungeSpeed?: number,
   *   lungeDuration?: number,
   *   faceCamera?: boolean,
   *   fadeIn?: number|null,
   *   fadeOut?: number|null,
   *   allowInterrupt?: boolean|null,
   *   onHit?: ((clipName: string, hitIndex: number, phase: number) => void)|null,
   * }} [opts]
   */
  triggerActionClip(
    clipName,
    {
      layer = 'auto',
      hitPhase = null,
      lungeSpeed = 0,
      lungeDuration = 0.16,
      faceCamera = true,
      fadeIn = null,
      fadeOut = null,
      allowInterrupt = null,
      onHit = null,
    } = {}
  ) {
    this._meleeResult.hit = false;
    this._meleeResult.clipName = null;
    this._meleeResult.buffered = false;
    this._meleeResult.started = false;
    this._meleeResult.comboStep = 0;
    this._meleeResult.mode = 'full';
    if (!this.clips.active || this.dragon || !this.fsm) return this._meleeResult;

    const isMoving = this._hasMoveInput || this.loco.speed > 0.45;
    const res = this.fsm.triggerActionClip(clipName, {
      layer,
      hitPhase,
      fadeIn,
      fadeOut,
      allowInterrupt,
      onHit,
    });
    if (!res.accepted) return this._meleeResult;

    if (res.started) {
      if (faceCamera && this.cameraRig && (!isMoving || res.mode === 'full' || layer === 'upper')) {
        this.loco.yaw = this.cameraRig.yaw;
        this.root.rotation.y = this.loco.yaw;
      }
      if (lungeSpeed > 0) {
        this.clips.lungeTimer = Math.max(lungeDuration || 0.16, 0.04);
        this.clips.lungeSpeed = lungeSpeed;
      }
      this.clips.activeClip = res.clipName;
    }

    this._meleeResult.hit = false;
    this._meleeResult.clipName = res.clipName;
    this._meleeResult.buffered = res.buffered;
    this._meleeResult.started = res.started;
    this._meleeResult.comboStep = res.comboStep;
    this._meleeResult.mode = res.mode;
    return this._meleeResult;
  }

  /**
   * Perform a forward melee hit check with configurable range, spark color, hitstop, and camera shake.
   * @param {{ range?: number, impactColor?: number, hitstop?: number, shake?: number }} [opts]
   * @returns {boolean}
   */
  performMeleeHitCheck({ range = 3.4, impactColor = 0xffd400, hitstop = 0.048, shake = 0.16 } = {}) {
    const hit = this._performMeleeHitCheck(range, impactColor, shake);
    if (hit && hitstop > 0) {
      this._hitstopTimer = Math.max(this._hitstopTimer, hitstop);
    }
    return hit;
  }

  triggerMeleeCombo(slot = 'active') {
    this._meleeResult.hit = false;
    this._meleeResult.clipName = null;
    this._meleeResult.buffered = false;
    this._meleeResult.started = false;
    this._meleeResult.comboStep = 0;
    this._meleeResult.mode = 'full';
    if (!this.clips.active || this.dragon) return this._meleeResult;

    if (this.fsm) {
      const isMoving = this._hasMoveInput || this.loco.speed > 0.45;
      const res = this.fsm.triggerCombo(slot, { isMoving });
      if (!res.accepted) return this._meleeResult;

      if (res.started) {
        // Align to camera yaw when standing or performing full-body strike;
        // when running + upper-body strike, keep locomotion smooth and let Aim Offset track camera.
        if (this.cameraRig && (!isMoving || res.mode === 'full')) {
          this.loco.yaw = this.cameraRig.yaw;
          this.root.rotation.y = this.loco.yaw;
        }
        if (!isMoving || res.mode === 'full') {
          this.clips.lungeTimer = 0.16;
          this.clips.lungeSpeed = res.clipName === 'HighKick' ? 3.2 : 3.6;
        }
        this.clips.activeClip = res.clipName;
        this.clips.selectedClip = res.clipName;
      }

      this._meleeResult.hit = false; // Hit check fires precisely at 32% active frame via onMeleeHitFrame
      this._meleeResult.clipName = res.clipName;
      this._meleeResult.buffered = res.buffered;
      this._meleeResult.started = res.started;
      this._meleeResult.comboStep = res.comboStep;
      this._meleeResult.mode = res.mode;
      return this._meleeResult;
    }

    const combatClips = this.clips.combatClips;
    const pick = (preferredName, fallbackIdx) => {
      if (preferredName && this.clips.actions.has(preferredName)) return preferredName;
      if (combatClips[fallbackIdx] && this.clips.actions.has(combatClips[fallbackIdx])) {
        return combatClips[fallbackIdx];
      }
      return this.clips.selectedClip || this.clips.clipNames[0];
    };

    let targetClip;
    if (slot === 'boxing') targetClip = pick('Boxing', 0);
    else if (slot === 'kick') targetClip = pick('HighKick', 1);
    else if (slot === 'elbow') targetClip = pick('ElbowStrike', 2);
    else {
      targetClip = this.clips.selectedClip || this.clips.activeClip || this.clips.clipNames[0];
      if (targetClip === this.clips.moveClip && combatClips.length > 0 && this.clips.actions.has(combatClips[0])) {
        targetClip = combatClips[0];
      }
    }

    if (this.cameraRig) {
      this.loco.yaw = this.cameraRig.yaw;
      this.root.rotation.y = this.loco.yaw;
    }
    this.clips.lungeTimer = 0.18;
    this.clips.lungeSpeed = 4.2;

    if (targetClip) {
      this.selectAction(targetClip, { restart: true, asUserSelection: true });
    }
    this.clips.strikeFlashTimer = 0.36;
    this.clips.pendingStrikeTimer = 0.16;

    const hit = this._performMeleeHitCheck();
    this._meleeResult.hit = hit;
    this._meleeResult.clipName = targetClip;
    this._meleeResult.started = Boolean(targetClip);
    return this._meleeResult;
  }

  _performMeleeHitCheck(range = 3.4, impactColor = 0xffd400, shake = 0.16) {
    if (!this.root || !this.world || typeof this.world.checkMeleeCombatHit !== 'function') {
      return false;
    }
    this.root.updateMatrixWorld(true);
    this._vA.copy(this.root.position);
    this._vA.y += 1.25;
    this._vB.set(Math.cos(this.loco.yaw), 0, -Math.sin(this.loco.yaw)).normalize();

    const hit = this.world.checkMeleeCombatHit(this._vA, this._vB, range);
    if (hit) {
      const hp = hit.hitPoint || this._vA;
      if (this.weaponSystem && typeof this.weaponSystem.spawnMeleeImpact === 'function') {
        this.weaponSystem.spawnMeleeImpact(hp, impactColor);
      }
      if (this.cameraRig && typeof this.cameraRig.addShake === 'function' && shake > 0) {
        this.cameraRig.addShake(shake);
      }
      return true;
    }
    return false;
  }

  fire() {
    if (this.isMeleeBiped()) {
      const res = this.triggerMeleeCombo('boxing');
      return Boolean(res.clipName);
    }
    if (!this.caps?.weapon || !this.root) return false;
    if (this._cooldownTimer > 0) return false;

    this._cooldownTimer = this._cooldownS;
    this._flashTimer = 0.065;
    this.root.updateMatrixWorld(true);

    if (this._muzzleNode) {
      this._muzzleNode.getWorldPosition(this._muzzleOrigin);
      this._muzzleNode.getWorldQuaternion(this._qA);
      this._muzzleDir.copy(this._xAxis).applyQuaternion(this._qA).normalize();
    } else {
      this.root.getWorldPosition(this._muzzleOrigin);
      this._muzzleOrigin.y += 1.42;
      this.root.getWorldQuaternion(this._qA);
      this._muzzleDir.copy(this._xAxis).applyQuaternion(this._qA).normalize();
    }

    if (this.weaponSystem && typeof this.weaponSystem.fireProjectile === 'function') {
      this._firePayload.type = 'tracer';
      this._firePayload.origin = this._muzzleOrigin;
      this._firePayload.dir = this._muzzleDir;
      this._firePayload.speed = this._shellSpeed;
      this._firePayload.world = this.world;
      this.weaponSystem.fireProjectile(this._firePayload);
    }

    if (this.cameraRig && typeof this.cameraRig.addShake === 'function') {
      this.cameraRig.addShake(0.08);
    }
    return true;
  }

  triggerBurst(count = 3) {
    if (!this.caps?.weapon) return;
    this._burstRemaining = Math.max(this._burstRemaining, count);
  }

  setAutoFire(held) {
    this._autoFireHeld = Boolean(held);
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

  update(dt, inputState = null) {
    if (!this.root) return;
    const step = Math.min(Math.max(dt || 0.016, 0.0001), 0.05);
    this._refreshBounds();

    const input = inputState || this._dragonInput;
    const resetReq = Boolean(input.reset);
    if (resetReq && !this._prevResetInput) this.resetPosition();
    this._prevResetInput = resetReq;

    const jumpReq = Boolean(input.jump);
    if (jumpReq && !this._prevJumpInput) this.triggerJump();
    this._prevJumpInput = jumpReq;

    if (this.dragon) {
      this._dragonInput.forward = Boolean(input.forward);
      this._dragonInput.backward = Boolean(input.backward);
      this._dragonInput.left = Boolean(input.left);
      this._dragonInput.right = Boolean(input.right);
      this._dragonInput.yawLeft = Boolean(input.yawLeft);
      this._dragonInput.yawRight = Boolean(input.yawRight);
      this._dragonInput.up = Boolean(input.up);
      this._dragonInput.down = Boolean(input.down);

      this.dragon.update(step, this._bounds);
      if (this.clips.mixer) {
        this.clips.mixer.timeScale = this.clips.speed;
        this.dragon.restorePose();
        this.clips.mixer.update(step);
        this.dragon.pose();
      }
      return;
    }

    if (this.loco.type === 'biped') {
      this._updateBipedLocomotion(step, input);
    }

    if (this.char.active) {
      this._updateCommando(step);
    }

    if (this.fsm) {
      let animStep = step;
      if (this._hitstopTimer > 0) {
        this._hitstopTimer = Math.max(0, this._hitstopTimer - step);
        animStep = step * 0.15;
      }
      const m = this._motionScratch;
      m.speed = this.loco.speed;
      m.maxSpeed = this.caps?.locomotion?.maxSpeed ?? 5.2;
      m.hasMoveInput = this._hasMoveInput && (!this.world?.physics || this.loco.speed > 0.05);
      m.sprint = Boolean(input.sprint);
      m.grounded = this.loco.grounded;
      m.velY = this.loco.velY;
      m.climbing = this.loco.climbing;
      m.climbSpeed = this.loco.climbSpeed;
      m.mantling = this.loco.mantling;
      m.actorYaw = this.loco.yaw;
      m.cameraYaw = this.cameraRig ? this.cameraRig.yaw : this.loco.yaw;
      m.cameraPitch = this.cameraRig ? this.cameraRig.pitch : -0.16;

      this.fsm.update(animStep, m);
      this.clips.activeClip = this.fsm.getActiveDisplayClipId();
    } else if (this.clips.active && this.clips.mixer) {
      const sprintBoost = (this.loco.type === 'biped' && input.sprint && this.clips.isMovingOverride) ? 1.35 : 1.0;
      this.clips.mixer.timeScale = this.clips.speed * sprintBoost;
      this.clips.mixer.update(step);

      if (this.clips.strikeFlashTimer > 0) {
        this.clips.strikeFlashTimer = Math.max(0, this.clips.strikeFlashTimer - step);
      }
      if (this.clips.pendingStrikeTimer > 0) {
        this.clips.pendingStrikeTimer -= step;
        if (this.clips.pendingStrikeTimer <= 0) {
          this.clips.pendingStrikeTimer = 0;
          this._performMeleeHitCheck();
        }
      }
    }

    if (this._cooldownTimer > 0) this._cooldownTimer = Math.max(0, this._cooldownTimer - step);
    if (this._flashTimer > 0) this._flashTimer = Math.max(0, this._flashTimer - step);
    if (
      this.caps?.weapon
      && (this._autoFireHeld || this._burstRemaining > 0 || input.fire)
      && this._cooldownTimer <= 0
    ) {
      if (this.fire() && this._burstRemaining > 0) {
        this._burstRemaining -= 1;
      }
    }
  }

  _updateBipedLocomotion(dt, input) {
    if (this.loco.climbCooldown > 0) this.loco.climbCooldown = Math.max(0, this.loco.climbCooldown - dt);
    if (this.loco.jumpPadBoostTimer > 0) this.loco.jumpPadBoostTimer = Math.max(0, this.loco.jumpPadBoostTimer - dt);

    const prevX = this.root.position.x;
    const prevY = this.root.position.y;
    const prevZ = this.root.position.z;

    if (this.loco.mantling) {
      this.loco.mantleProgress = Math.min(1, this.loco.mantleProgress + dt / 0.28);
      const t = this.loco.mantleProgress;
      const ease = 1 - Math.pow(1 - t, 3);
      const mx = THREE.MathUtils.lerp(this.loco.mantleStart.x, this.loco.mantleEnd.x, ease);
      const mz = THREE.MathUtils.lerp(this.loco.mantleStart.z, this.loco.mantleEnd.z, ease);
      const my = THREE.MathUtils.lerp(this.loco.mantleStart.y, this.loco.mantleEnd.y, ease) + Math.sin(t * Math.PI) * 0.32;
      this.root.position.set(mx, my, mz);
      this.loco.speed = 4.2;
      if (t >= 1) {
        this.loco.mantling = false;
        this.loco.grounded = true;
        this.loco.velY = 0;
        this.root.position.copy(this.loco.mantleEnd);
      }
      return;
    }

    if (this.loco.climbing) {
      const climbIn = (input.forward ? 1 : 0) - (input.backward ? 1 : 0);
      const climbSpeed = climbIn > 0 ? 4.2 : (climbIn < 0 ? -3.6 : 0);
      const ny = prevY + climbSpeed * dt;
      const ax = prevX + (this.loco.climbAttachX - prevX) * Math.min(1, dt * 12);
      const az = prevZ + (this.loco.climbAttachZ - prevZ) * Math.min(1, dt * 12);
      this.root.position.set(ax, ny, az);
      this.loco.climbSpeed = climbSpeed;
      this.loco.speed = Math.abs(climbSpeed);
      this._hasMoveInput = Math.abs(climbIn) > 0;

      if (ny >= this.loco.climbTopY - 0.15 && climbIn > 0) {
        this._startMantle(this.loco.climbTopLandingX, this.loco.climbTopY, this.loco.climbTopLandingZ);
        return;
      }
      if (ny <= this.loco.climbBaseY + 0.05 && climbIn < 0) {
        this.loco.climbing = false;
        this.loco.climbSpeed = 0;
        this.loco.climbCooldown = 0.35;
        this.loco.grounded = true;
        this.root.position.set(
          this.loco.climbAttachX + this.loco.climbNormalX * 0.35,
          this.loco.climbBaseY,
          this.loco.climbAttachZ + this.loco.climbNormalZ * 0.35
        );
        return;
      }

      if (!this.fsm && this.clips.active) {
        const climbClip = this.clips.moveClip || this.clips.jumpClip;
        if (climbClip && this.clips.actions.has(climbClip) && Math.abs(climbSpeed) > 0.1 && this.clips.activeClip !== climbClip) {
          this.selectAction(climbClip, { asUserSelection: false });
        }
      }
      return;
    }

    this.loco.climbSpeed = 0;
    if (this.cameraRig) {
      this.cameraRig.getForwardXZ(this._vA);
      this.cameraRig.getRightXZ(this._vB);
    } else {
      this._vA.set(1, 0, 0);
      this._vB.set(0, 0, 1);
    }

    const fwdIn = (input.forward ? 1 : 0) - (input.backward ? 1 : 0);
    const rightIn = (input.right ? 1 : 0) - (input.left ? 1 : 0);

    this._vC.set(0, 0, 0).addScaledVector(this._vA, fwdIn).addScaledVector(this._vB, rightIn);

    const hasMoveInput = this._vC.lengthSq() > 0.001;
    this._hasMoveInput = hasMoveInput;
    const baseMax = this.caps?.locomotion?.maxSpeed ?? 5.2;
    const speedMult = input.sprint ? 1.5 : (input.down ? 0.46 : 1.0);

    if (hasMoveInput) {
      this._vC.normalize();
      const targetYaw = Math.atan2(-this._vC.z, this._vC.x);
      const diff = wrapAngle(targetYaw - this.loco.yaw);
      this.loco.yaw = wrapAngle(this.loco.yaw + diff * Math.min(1, dt * 11));
      const accel = Math.min(1, dt * 12);
      this.loco.vel.x += (this._vC.x * baseMax * speedMult - this.loco.vel.x) * accel;
      this.loco.vel.z += (this._vC.z * baseMax * speedMult - this.loco.vel.z) * accel;
    } else {
      const stopDamp = Math.exp(-12 * dt);
      this.loco.vel.x *= stopDamp;
      this.loco.vel.z *= stopDamp;
      if (Math.hypot(this.loco.vel.x, this.loco.vel.z) < 0.04) {
        this.loco.vel.x = 0;
        this.loco.vel.z = 0;
      }
    }

    let lungeVx = 0;
    let lungeVz = 0;
    if (this.clips.lungeTimer > 0) {
      this.clips.lungeTimer = Math.max(0, this.clips.lungeTimer - dt);
      const k = this.clips.lungeTimer / 0.18;
      lungeVx = Math.cos(this.loco.yaw) * this.clips.lungeSpeed * k;
      lungeVz = -Math.sin(this.loco.yaw) * this.clips.lungeSpeed * k;
    }

    this.root.rotation.y = this.loco.yaw;
    let nx = THREE.MathUtils.clamp(prevX + (this.loco.vel.x + lungeVx) * dt, this._bounds.minX, this._bounds.maxX);
    let nz = THREE.MathUtils.clamp(prevZ + (this.loco.vel.z + lungeVz) * dt, this._bounds.minZ, this._bounds.maxZ);

    let ny = prevY;
    const physics = this.world?.physics;
    if (physics) {
      const wasGrounded = this.loco.grounded;
      const velocityY = this.loco.velY - GRAVITY * dt;
      this._bodyDisplacement.set(nx - prevX, velocityY * dt, nz - prevZ);
      this._bodyCapsule.dt = dt;
      const result = physics.moveCharacter(this.root.position, this._bodyDisplacement, this._bodyCapsule);
      nx = result.x;
      ny = result.y;
      nz = result.z;
      this.loco.grounded = result.grounded && velocityY <= 0;
      this.loco.velY = verticalSpeedAfterMove(prevY, this._bodyDisplacement.y, velocityY, result);
      if (!wasGrounded && this.loco.grounded && velocityY < -2.0) {
        this.fsm?.notifyLanded(-velocityY);
      }
    } else {
      if (this.world && typeof this.world.resolveHorizontalCollision === 'function') {
        const horizCol = this.world.resolveHorizontalCollision(nx, nz, prevY, 0.45);
        if (horizCol && horizCol.collided) {
          nx = horizCol.x;
          nz = horizCol.z;
        }
      }

      const wasGrounded = this.loco.grounded;
      const preLandVelY = this.loco.velY;
      const groundY = this.world && typeof this.world.queryGroundY === 'function'
        ? this.world.queryGroundY(nx, nz, prevY)
        : 0;
      if (!this.loco.grounded || prevY > groundY + 0.06) {
        this.loco.grounded = false;
        this.loco.velY -= GRAVITY * dt;
        ny = prevY + this.loco.velY * dt;
        if (ny <= groundY && this.loco.velY <= 0) {
          const impactVy = Math.abs(this.loco.velY);
          ny = groundY;
          this.loco.velY = 0;
          this.loco.grounded = true;
          if (!wasGrounded && this.fsm && (impactVy > 2.0 || preLandVelY < -2.0)) {
            this.fsm.notifyLanded(Math.max(impactVy, Math.abs(preLandVelY)));
          }
        }
      } else {
        ny = groundY;
        this.loco.velY = 0;
        this.loco.grounded = true;
      }
    }

    this.root.position.set(nx, ny, nz);
    this.loco.speed = Math.hypot(nx - prevX, nz - prevZ) / dt;

    let pad = null;
    if (this.world && typeof this.world.queryJumpPad === 'function') {
      pad = this.world.queryJumpPad(nx, ny, nz);
      if (pad) {
        this.loco.velY = pad.vy;
        this.loco.grounded = false;
        this.loco.jumpPadBoostTimer = 1.1;
        this._vA.set(pad.padX, ny + 0.2, pad.padZ);
        if (this.weaponSystem && typeof this.weaponSystem.spawnMeleeImpact === 'function') {
          this.weaponSystem.spawnMeleeImpact(this._vA, 0x1d9bf0);
        }
        if (this.cameraRig && typeof this.cameraRig.addShake === 'function') {
          this.cameraRig.addShake(0.22);
        }
        if (!this.fsm) {
          const jumpClip = this.clips.jumpClip;
          if (this.clips.active && jumpClip && this.clips.actions.has(jumpClip)) {
            this.clips.isAirborneOverride = true;
            this.selectAction(jumpClip, { restart: true, asUserSelection: false });
          }
        }
      }
    }

    if (
      this.loco.climbCooldown <= 0
      && !pad
      && this.world
      && typeof this.world.queryClimbZone === 'function'
    ) {
      const zone = this.world.queryClimbZone(nx, ny, nz);
      if (zone && zone.canClimb) {
        if (zone.kind === 'ladder' && input.forward && ny < zone.topY - 0.35) {
          this._engageLadder(zone);
          return;
        }
        if (
          zone.kind === 'ledge'
          && !this.loco.grounded
          && input.forward
          && this.loco.velY > -5.5
          && this.loco.velY < 6.5
        ) {
          this._startMantle(zone.topLandingX, zone.topY, zone.topLandingZ);
          return;
        }
      }
    }

    if (!this.fsm && this.clips.active) {
      const moveClip = this.clips.moveClip;
      const jumpClip = this.clips.jumpClip;
      if (!this.loco.grounded) {
        if (jumpClip && this.clips.actions.has(jumpClip) && this.clips.activeClip !== jumpClip) {
          this.clips.isAirborneOverride = true;
          this.selectAction(jumpClip, { restart: true, asUserSelection: false });
        }
      } else if (this.clips.isAirborneOverride) {
        this.clips.isAirborneOverride = false;
        const resume = (hasMoveInput && moveClip && this.clips.actions.has(moveClip))
          ? moveClip
          : (this.clips.selectedClip || this.clips.clipNames[0]);
        if (resume && this.clips.actions.has(resume)) {
          this.clips.isMovingOverride = resume === moveClip && hasMoveInput;
          this.selectAction(resume, { asUserSelection: false });
        }
      } else if (moveClip && this.clips.actions.has(moveClip)) {
        const moving = hasMoveInput || this.loco.speed > 0.45;
        if (moving && !this.clips.isMovingOverride && this.clips.strikeFlashTimer <= 0) {
          this.clips.isMovingOverride = true;
          this.selectAction(moveClip, { asUserSelection: false });
        } else if (!moving && this.clips.isMovingOverride) {
          this.clips.isMovingOverride = false;
          const restore = this.clips.selectedClip || this.clips.clipNames[0];
          if (restore && this.clips.actions.has(restore)) {
            this.selectAction(restore, { asUserSelection: false });
          }
        }
      }
    }
  }

  _smoothJointRot(name, rx, ry, rz, lerp) {
    const node = this.char.nodes[name];
    const base = this.char.rest[name];
    if (!node || !base) return;
    node.rotation.x += (base.rot.x + rx - node.rotation.x) * lerp;
    node.rotation.y += (base.rot.y + ry - node.rotation.y) * lerp;
    node.rotation.z += (base.rot.z + rz - node.rotation.z) * lerp;
  }

  _smoothJointPos(name, px, py, pz, lerp) {
    const node = this.char.nodes[name];
    const base = this.char.rest[name];
    if (!node || !base) return;
    node.position.x += (base.pos.x + px - node.position.x) * lerp;
    node.position.y += (base.pos.y + py - node.position.y) * lerp;
    node.position.z += (base.pos.z + pz - node.position.z) * lerp;
  }

  _updateCommando(dt) {
    this.char.time += dt;
    const t = this.char.time;
    const lerp = Math.min(1, dt * 10);
    const stance = this.char.stance;

    if (stance === 'idle') {
      const breath = Math.sin(t * 2.2);
      this._smoothJointPos('CMD_Pelvis', 0, breath * 0.015, 0, lerp);
      this._smoothJointRot('CMD_Pelvis', 0, 0, 0, lerp);
      this._smoothJointRot('CMD_Torso', 0, Math.sin(t * 0.7) * 0.06, breath * 0.02, lerp);
      this._smoothJointRot('CMD_Head', 0, Math.sin(t * 0.9) * 0.16, 0, lerp);
      this._smoothJointRot('CMD_ArmR', 0, 0, -0.05 + breath * 0.02, lerp);
      this._smoothJointRot('CMD_ArmL', 0, 0, 0.05, lerp);
      this._smoothJointRot('CMD_LegL_Upper', 0, 0, 0, lerp);
      this._smoothJointRot('CMD_LegL_Lower', 0, 0, 0, lerp);
      this._smoothJointRot('CMD_LegR_Upper', 0, 0, 0, lerp);
      this._smoothJointRot('CMD_LegR_Lower', 0, 0, 0, lerp);
      this.loco.speed = 0;
    } else if (stance === 'patrol') {
      this.char.patrolAngle += dt * 0.65;
      const radius = 3.2;
      const px = this._spawnPos.x + Math.cos(this.char.patrolAngle) * radius - radius;
      const pz = this._spawnPos.z + Math.sin(this.char.patrolAngle) * radius;
      const py = this.world && typeof this.world.queryGroundY === 'function'
        ? this.world.queryGroundY(px, pz, this.root.position.y)
        : 0;
      this.root.position.set(px, py, pz);
      this.loco.yaw = wrapAngle(-this.char.patrolAngle - Math.PI * 0.5);
      this.root.rotation.y = this.loco.yaw;
      this.loco.speed = radius * 0.65;

      const stride = Math.sin(t * 5.8);
      const liftL = Math.max(0, -Math.cos(t * 5.8));
      const liftR = Math.max(0, Math.cos(t * 5.8));
      this._smoothJointPos('CMD_Pelvis', 0, Math.abs(stride) * 0.035, 0, lerp);
      this._smoothJointRot('CMD_Pelvis', 0, 0, -0.04, lerp);
      this._smoothJointRot('CMD_Torso', 0, stride * 0.12, -0.05, lerp);
      this._smoothJointRot('CMD_Head', 0, -stride * 0.08, 0, lerp);
      this._smoothJointRot('CMD_LegL_Upper', 0, 0, stride * 0.42, lerp);
      this._smoothJointRot('CMD_LegL_Lower', 0, 0, -liftL * 0.55, lerp);
      this._smoothJointRot('CMD_LegR_Upper', 0, 0, -stride * 0.42, lerp);
      this._smoothJointRot('CMD_LegR_Lower', 0, 0, -liftR * 0.55, lerp);
      this._smoothJointRot('CMD_ArmL', 0, 0, -stride * 0.35, lerp);
      this._smoothJointRot('CMD_ArmR', 0, 0, 0.12, lerp);
    } else if (stance === 'aim' || stance === 'shoot') {
      this.loco.speed = 0;
      const kick = this._flashTimer > 0 ? 0.07 : 0;
      this._smoothJointPos('CMD_Pelvis', 0, -0.06, 0, lerp);
      this._smoothJointRot('CMD_Pelvis', 0, -0.18, 0, lerp);
      this._smoothJointRot('CMD_Torso', 0, 0.18, -0.08 + kick * 0.5, lerp);
      this._smoothJointRot('CMD_Head', 0, 0.0, 0.04, lerp);
      this._smoothJointRot('CMD_ArmR', 0, 0.05, 0.14 + kick, lerp);
      this._smoothJointRot('CMD_ArmL', 0, -0.22, 0.28 + kick * 0.6, lerp);
      this._smoothJointRot('CMD_LegL_Upper', 0, 0, 0.22, lerp);
      this._smoothJointRot('CMD_LegL_Lower', 0, 0, -0.22, lerp);
      this._smoothJointRot('CMD_LegR_Upper', 0, 0, -0.26, lerp);
      this._smoothJointRot('CMD_LegR_Lower', 0, 0, -0.18, lerp);

      if (stance === 'shoot') {
        this.char.burstPause -= dt;
        if (this.char.burstPause <= 0) {
          if (this.char.burstShotsLeft > 0) {
            if (this.fire()) {
              this.char.burstShotsLeft -= 1;
              this.char.burstPause = 0.14;
            }
          } else {
            this.char.burstShotsLeft = 3;
            this.char.burstPause = 1.15;
          }
        }
      }
    } else if (stance === 'collapsed') {
      this.loco.speed = 0;
      this._smoothJointPos('CMD_Pelvis', -0.2, -0.78, 0, lerp);
      this._smoothJointRot('CMD_Pelvis', 0, 0.15, Math.PI * 0.48, lerp);
      this._smoothJointRot('CMD_Torso', 0, 0, 0.15, lerp);
      this._smoothJointRot('CMD_Head', 0, 0.25, -0.12, lerp);
      this._smoothJointRot('CMD_ArmL', 0.3, 0, 0.45, lerp);
      this._smoothJointRot('CMD_ArmR', -0.25, 0, -0.35, lerp);
      this._smoothJointRot('CMD_LegL_Upper', 0, 0, 0.18, lerp);
      this._smoothJointRot('CMD_LegL_Lower', 0, 0, -0.32, lerp);
      this._smoothJointRot('CMD_LegR_Upper', 0, 0, -0.12, lerp);
      this._smoothJointRot('CMD_LegR_Lower', 0, 0, -0.22, lerp);
    }
  }

  dispose() {
    this.world?.physics?.resetCharacter(this._bodyCapsule.motorId);
    this.dragon = null;
    this._dragonAdapter = null;
    if (this.fsm) {
      this.fsm.dispose();
      this.fsm = null;
      this.clips.mixer = null;
    } else if (this.clips.mixer) {
      this.clips.mixer.stopAllAction();
      if (this.modelRoot) this.clips.mixer.uncacheRoot(this.modelRoot);
      this.clips.mixer = null;
    }
    this.clips.actions.clear();
    if (this.attachedWeapon) {
      if (this.attachedWeapon.parent) {
        this.attachedWeapon.parent.remove(this.attachedWeapon);
      }
      disposeObject3D(this.attachedWeapon);
      this.attachedWeapon = null;
    }
    this.char.nodes = {};
    this.char.rest = {};
    this._muzzleNode = null;
  }
}

export { BipedParkourController as BipedController };
