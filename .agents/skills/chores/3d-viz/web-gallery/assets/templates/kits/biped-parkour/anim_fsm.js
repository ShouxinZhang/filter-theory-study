/**
 * @module @viz3d/kit-biped-parkour/anim_fsm
 * AAA Layered Biped Animation State Machine:
 * - Layer 0 (Base Locomotion): idle / walk / run / sprint / airborne / land / climb
 *   Guaranteed sum(weight) === 1.0 on every bone — mathematically eliminates bind T-Pose.
 * - Layer 1 (Upper / Full One-Shot Melee + Combo Input Buffer):
 *   Auto-derived Upper-Body masked clips (UE5 89-bone + legacy 46-bone compatible),
 *   move-while-punching lower/upper split, windup/active/recovery phases, 0.38s combo buffer,
 *   and dual-slot ping-pong crossfade for same-clip rapid fire with zero weight drop.
 * - Layer 2 (Zero-GC Procedural Bone Post-Overlay):
 *   Spine/Neck/Head camera aim offset, turning dynamic bank lean, landing pelvis compression,
 *   and 3-phalanx 5-finger fist clench / ladder rung grip refinement.
 */
import * as THREE from 'three';

export const DEFAULT_BIPED_CLIP_LABELS = Object.freeze({
  Idle: '战斗待机',
  Walk: '战术行进',
  Run: '疾速奔跑',
  Jump: '腾空跳跃',
  Climb: '梯子攀爬',
  Land: '落地缓冲',
  Boxing: '组合拳击',
  ElbowStrike: '霸王肘击',
  HighKick: '高鞭腿',
  PistolAim: '手枪瞄准',
  PistolFire: '手枪开火',
  RifleAim: 'AK-47 抵肩瞄准',
  RifleFire: 'AK-47 连发开火',
  StaffIdle: '金箍棒持棍架势',
  StaffSwing: '挥舞如意金箍棒',
});

const BASE_STATE_LABELS = Object.freeze({
  idle: '战斗待机',
  walk: '行进',
  run: '奔跑',
  sprint: '冲刺',
  airborne: '腾空跳跃',
  land: '落地缓冲',
  climb: '梯子攀爬',
});

const COMBO_DEFAULT_SEQUENCE = Object.freeze(['Boxing', 'ElbowStrike', 'HighKick']);
const UPPER_MASK_ELIGIBLE = new Set(['Boxing', 'ElbowStrike', 'PistolFire', 'RifleFire']);
const FULL_BODY_ONLY_COMBAT = new Set(['HighKick', 'StaffSwing']);
const WEAPON_HOLD_CLIPS = new Set(['PistolAim', 'RifleAim', 'StaffIdle']);
const WEAPON_ATTACK_CLIPS = new Set(['PistolFire', 'RifleFire', 'StaffSwing']);
const DEFAULT_CLIP_REF_SPEEDS = Object.freeze({
  Walk: 2.35,
  Run: 5.2,
  Climb: 3.6,
});

function readMetaEntry(metaSource, name) {
  if (!metaSource || !name) return null;
  if (metaSource instanceof Map) return metaSource.get(name) || null;
  if (typeof metaSource === 'object') return metaSource[name] || null;
  return null;
}

function parsePositiveNumber(val) {
  if (val === null || val === undefined || val === '') return null;
  const n = Number(val);
  return Number.isFinite(n) && n > 0 ? n : null;
}

/**
 * Matches all upper-body skeleton joints for both UE5 89-bone and legacy 46-bone rigs,
 * including Three.js GLTFLoader sanitized names (dots removed, e.g. `UpperArmL`, `Index1R`)
 * as well as raw `.L`/`.R` or `_L`/`_R` names.
 * Lower-body joints (`Root`, `Pelvis`, `Thigh*`, `KneePlate*`, `Shin*`, `Calf*`, `Foot*`, `Toe*`, `Heel*`)
 * are strictly excluded so Layer 0 retains full control over legs and root motion.
 */
const UPPER_BODY_BONE_RE = /^(Spine\d*|Chest|Neck\d*|Head|Clavicle|Shoulder(?:Plate)?|UpperArm(?:Twist\d*)?|Forearm(?:Twist\d*)?|Hand|WeaponAnchor|(?:Thumb|Index|Middle|Ring|Pinky)(?:Meta|\d+)?)(?:[._-]?(?:L|R|Left|Right))?(?:_\d+)?$/i;

const FINGER_BONE_RE = /^(Thumb|Index|Middle|Ring|Pinky)([123])(?:[._-]?(L|R|Left|Right))?(?:_\d+)?$/i;

const KNOWN_TRACK_PROPS = new Set(['position', 'quaternion', 'scale', 'morphTargetInfluences']);

/**
 * Extract the target bone/node name from a Three.js KeyframeTrack name.
 * Handles both `UpperArmL.quaternion`, `UpperArm.L.quaternion`, and `Armature/UpperArm.L.position`.
 * @param {string} trackName
 * @returns {string}
 */
export function extractTrackBoneName(trackName) {
  if (!trackName || typeof trackName !== 'string') return '';
  let name = trackName;
  const lastDot = name.lastIndexOf('.');
  if (lastDot > 0) {
    const prop = name.slice(lastDot + 1);
    if (KNOWN_TRACK_PROPS.has(prop)) {
      name = name.slice(0, lastDot);
    }
  }
  const slashIdx = name.lastIndexOf('/');
  if (slashIdx >= 0) {
    name = name.slice(slashIdx + 1);
  }
  const bracketIdx = name.indexOf('[');
  if (bracketIdx >= 0) {
    name = name.slice(0, bracketIdx);
  }
  return name.trim();
}

/**
 * Test whether a bone/node name belongs to the upper-body mask set.
 * @param {string} boneName
 * @returns {boolean}
 */
export function isUpperBodyBone(boneName) {
  if (!boneName) return false;
  return UPPER_BODY_BONE_RE.test(boneName);
}

/**
 * Derive a masked AnimationClip sharing source KeyframeTrack buffers (zero keyframe copy).
 * @param {THREE.AnimationClip} sourceClip
 * @param {string} suffix
 * @param {(track: THREE.KeyframeTrack) => boolean} predicate
 * @returns {THREE.AnimationClip|null}
 */
function deriveMaskedClip(sourceClip, suffix, predicate) {
  if (!sourceClip || !Array.isArray(sourceClip.tracks)) return null;
  const tracks = [];
  for (let i = 0; i < sourceClip.tracks.length; i++) {
    const tr = sourceClip.tracks[i];
    if (predicate(tr)) tracks.push(tr);
  }
  if (tracks.length === 0) return null;
  return new THREE.AnimationClip(
    `${sourceClip.name}${suffix}`,
    sourceClip.duration,
    tracks,
    sourceClip.blendMode
  );
}

/**
 * Clone an AnimationClip wrapper with a unique UUID so AnimationMixer creates an independent
 * AnimationAction instance for ping-pong crossfading of the exact same clip.
 * @param {THREE.AnimationClip} sourceClip
 * @param {string} suffix
 * @returns {THREE.AnimationClip}
 */
function cloneClipWrapper(sourceClip, suffix) {
  return new THREE.AnimationClip(
    `${sourceClip.name}${suffix}`,
    sourceClip.duration,
    sourceClip.tracks,
    sourceClip.blendMode
  );
}

function wrapAngle(rad) {
  let a = rad;
  while (a > Math.PI) a -= Math.PI * 2;
  while (a < -Math.PI) a += Math.PI * 2;
  return a;
}

function clamp(v, lo, hi) {
  return v < lo ? lo : (v > hi ? hi : v);
}

function damp(current, target, lambda, dt) {
  return current + (target - current) * (1 - Math.exp(-lambda * dt));
}

function normalizeBoneKey(name) {
  return String(name || '').replace(/[._-]/g, '').toLowerCase();
}

/**
 * Determine transition fade duration (seconds) between Layer 0 locomotion states.
 * @param {string} fromState
 * @param {string} toState
 * @returns {number}
 */
function getBaseFadeDuration(fromState, toState) {
  if (toState === 'airborne') return 0.08;
  if (fromState === 'airborne' && toState === 'land') return 0.06;
  if (toState === 'land') return 0.06;
  if (fromState === 'land') return 0.14;
  if (fromState === 'climb' || toState === 'climb') return 0.12;
  if (
    (fromState === 'idle' && toState === 'walk')
    || (fromState === 'walk' && toState === 'idle')
  ) {
    return 0.16;
  }
  if (
    (fromState === 'walk' && (toState === 'run' || toState === 'sprint'))
    || ((fromState === 'run' || fromState === 'sprint') && toState === 'walk')
    || (fromState === 'run' && toState === 'sprint')
    || (fromState === 'sprint' && toState === 'run')
  ) {
    return 0.14;
  }
  return 0.15;
}

/**
 * Layered Biped Animation Finite State Machine.
 */
export class LayeredBipedAnimFSM {
  /**
   * @param {{
   *   modelRoot: THREE.Object3D,
   *   animations: Array<THREE.AnimationClip>,
   *   cfg?: Object,
   *   onMeleeHitFrame?: (clipName: string, comboStep: number) => void,
   * }} options
   */
  constructor({ modelRoot, animations = [], cfg = {}, onMeleeHitFrame = null } = {}) {
    this.modelRoot = modelRoot || null;
    this.cfg = cfg || {};
    this.onMeleeHitFrame = typeof onMeleeHitFrame === 'function' ? onMeleeHitFrame : null;

    this.mixer = this.modelRoot ? new THREE.AnimationMixer(this.modelRoot) : null;
    this.animSpeed = 1.0;

    /** @type {Map<string, THREE.AnimationClip>} */
    this.sourceClips = new Map();
    /** @type {string[]} */
    this.clipNames = [];
    /** @type {Record<string, string>} */
    this.clipLabels = { ...(this.cfg.clipLabels || {}) };
    /** @type {Record<string, { source: string, refSpeed: number|null, label?: string, loop?: boolean, layer?: number, duration?: number, rigId?: string }>} */
    this.clipMeta = {};
    /** @type {Record<string, string>} */
    this._clipSources = {};
    /** @type {string[]} */
    this._externalClipNames = [];

    /** @type {Map<string, { clipName: string, lowerClip: THREE.AnimationClip, upperClip: THREE.AnimationClip|null, lowerAction: THREE.AnimationAction, upperAction: THREE.AnimationAction|null, weight: number, targetWeight: number, fadeRate: number, isLoopOnce: boolean, duration: number }>} */
    this._baseEntries = new Map();
    /** @type {Record<string, string|null>} */
    this._stateClipMap = {
      idle: null,
      walk: null,
      run: null,
      sprint: null,
      airborne: null,
      land: null,
      climb: null,
    };
    this.supportsUpperSplit = false;

    /** @type {Map<string, { fullClipA: THREE.AnimationClip, fullClipB: THREE.AnimationClip, upperClipA: THREE.AnimationClip|null, upperClipB: THREE.AnimationClip|null, upperA: THREE.AnimationAction|null, upperB: THREE.AnimationAction|null, fullA: THREE.AnimationAction, fullB: THREE.AnimationAction, duration: number }>} */
    this._combatBank = new Map();
    /** @type {string[]} */
    this.combatClips = [];

    // Layer 1A persistent upper-body hold pose bank (e.g. PistolAim__Upper / RifleAim__Upper / StaffIdle__Upper)
    /** @type {Map<string, { clipName: string, upperClip: THREE.AnimationClip, upperAction: THREE.AnimationAction, weight: number, targetWeight: number, fadeRate: number, duration: number }>} */
    this._upperHoldBank = new Map();
    /** @type {string|null} */
    this.upperHoldClip = null;
    this._upperHoldFadeDuration = 0.14;

    // Layer 0 state
    this.baseState = 'idle';
    this.activeBaseClip = null;
    this.manualBaseClip = null;
    this._landTimer = 0;
    this._landDuration = 0.28;
    this._wasGrounded = true;

    // Layer 1 ping-pong slots (zero-GC pre-allocated objects)
    this._slots = [
      this._createSlot('A'),
      this._createSlot('B'),
    ];
    this._activeSlotIdx = -1;
    this._comboSequence = [];
    this._comboStep = 0; // 0 = none, 1..N = current combo hit index
    this._comboChainResetTimer = 0;
    this._buffer = {
      clipName: null,
      slotHint: null,
      expiresIn: 0,
      forceFull: false,
      isWeaponAction: false,
      layer: 'auto',
      hitPhase: null,
      fadeIn: null,
      fadeOut: null,
      onHit: null,
    };

    // Layer 2 procedural bone post-overlay (zero-GC)
    this._procBones = [];
    this._pelvisProc = null;
    this._spineAimChain = [];
    this._leanBones = [];
    this._fingerBones = [];
    this._procApplied = false;

    this._aimYaw = 0;
    this._aimPitch = 0;
    this._bankAngle = 0;
    this._landSquash = 0;
    this._landSquashVel = 0;
    this._fistAlpha = 0.2;
    this._climbGripAlpha = 0;
    this._prevActorYaw = null;

    // Pre-allocated scratch math objects (zero GC)
    this._qDelta = new THREE.Quaternion();
    this._eTmp = new THREE.Euler(0, 0, 0, 'YXZ');
    this._triggerResult = {
      accepted: false,
      buffered: false,
      started: false,
      clipName: null,
      mode: 'full',
      comboStep: 0,
    };
    this._debugWeights = {
      lowerBaseWeight: 1,
      upperBaseWeight: 1,
      upperHoldClip: null,
      upperHoldWeight: 0,
      fullActionWeight: 0,
      upperActionWeight: 0,
      totalLowerWeight: 1,
      totalUpperWeight: 1,
      baseState: 'idle',
      activeBaseClip: null,
      activeBaseSource: 'embedded',
      activeBaseRefSpeed: null,
      activeBaseTimeScale: 1,
      activeActionClip: null,
      activeActionMode: null,
      activeActionPhase: null,
      activeActionProgress: 0,
      comboStep: 0,
      bufferedClip: null,
      fistAlpha: 0.2,
      externalClips: this._externalClipNames,
      clipSources: this._clipSources,
    };

    this._initClips(animations);
    this._initProceduralBones();
  }

  _createSlot(key) {
    return {
      key,
      active: false,
      clipName: null,
      mode: 'full', // 'upper' | 'full'
      action: null,
      duration: 1.0,
      elapsed: 0,
      progress: 0,
      phase: 'windup', // 'windup' | 'active' | 'recovery'
      weight: 0,
      targetWeight: 0,
      fadeRate: 1 / 0.07,
      fadeOutDuration: 0.14,
      hitFired: false,
      hitPhases: [0.32, 0, 0, 0],
      hitPhaseCount: 1,
      hitFiredMask: 0,
      onHit: null,
      isWeaponAction: false,
      allowInterrupt: false,
      comboStep: 0,
    };
  }

  _syncClipMetaEntry(clipName, clip, metaSource, fallbackSource = 'embedded') {
    const prev = this.clipMeta[clipName] || null;
    const incoming = readMetaEntry(metaSource, clipName);
    const source = incoming?.source === 'external' || incoming?.source === 'embedded'
      ? incoming.source
      : (prev?.source || fallbackSource);
    const refSpeed = parsePositiveNumber(incoming?.refSpeed)
      ?? parsePositiveNumber(prev?.refSpeed)
      ?? null;
    const label = incoming?.label
      || this.clipLabels[clipName]
      || DEFAULT_BIPED_CLIP_LABELS[clipName]
      || clipName;

    this.clipLabels[clipName] = label;
    this.clipMeta[clipName] = {
      ...(prev || {}),
      ...(incoming || {}),
      name: clipName,
      label,
      source,
      refSpeed,
      duration: Number.isFinite(clip?.duration) ? clip.duration : (incoming?.duration ?? prev?.duration ?? 0),
      loop: incoming?.loop !== undefined ? Boolean(incoming.loop) : (prev?.loop ?? clipName !== 'Land'),
    };
  }

  _rebuildClipTelemetryLists() {
    this._externalClipNames.length = 0;
    for (const key of Object.keys(this._clipSources)) {
      delete this._clipSources[key];
    }
    for (let i = 0; i < this.clipNames.length; i++) {
      const name = this.clipNames[i];
      const src = this.clipMeta[name]?.source || 'embedded';
      this._clipSources[name] = src;
      if (src === 'external') {
        this._externalClipNames.push(name);
      }
    }
    this._debugWeights.activeBaseClip = this.activeBaseClip;
    this._debugWeights.activeBaseSource = this.getClipSource(this.activeBaseClip);
    this._debugWeights.activeBaseRefSpeed = this.getClipRefSpeed(this.activeBaseClip);
  }

  _detectSupportsUpperSplit() {
    let hasUpperTracks = false;
    let hasLowerTracks = false;
    for (const clip of this.sourceClips.values()) {
      for (let i = 0; i < clip.tracks.length; i++) {
        const bone = extractTrackBoneName(clip.tracks[i].name);
        if (isUpperBodyBone(bone)) hasUpperTracks = true;
        else hasLowerTracks = true;
        if (hasUpperTracks && hasLowerTracks) break;
      }
      if (hasUpperTracks && hasLowerTracks) break;
    }
    this.supportsUpperSplit = hasUpperTracks && hasLowerTracks;
    return this.supportsUpperSplit;
  }

  _resolveStateClipMap() {
    const pickClip = (...candidates) => {
      for (let i = 0; i < candidates.length; i++) {
        const name = candidates[i];
        if (name && this.sourceClips.has(name)) return name;
      }
      return this.clipNames[0] || null;
    };

    const cfgDefault = this.cfg.defaultClip;
    const cfgMove = this.cfg.moveClip;
    const cfgJump = this.cfg.jumpClip;
    const cfgClimb = this.cfg.climbClip;
    const cfgLand = this.cfg.landClip;
    const cfgWalk = this.cfg.walkClip;

    this._stateClipMap.idle = pickClip('Idle', cfgDefault, 'Walk', 'Boxing', 'Run');
    this._stateClipMap.walk = pickClip(cfgWalk, 'Walk', cfgMove, 'Run', 'Idle');
    this._stateClipMap.run = pickClip(cfgMove, 'Run', 'Walk', 'Idle');
    this._stateClipMap.sprint = pickClip(cfgMove, 'Run', 'Walk', 'Idle');
    this._stateClipMap.airborne = pickClip(cfgJump, 'Jump', 'Run', 'Idle');
    this._stateClipMap.land = pickClip(cfgLand, 'Land', 'Idle', 'Walk', 'Boxing');
    this._stateClipMap.climb = pickClip(cfgClimb, 'Climb', 'Walk', cfgMove, 'Run', 'Jump');
  }

  _createBaseEntry(name, clip) {
    const isLandClip = name === 'Land' || this.clipMeta[name]?.loop === false;
    let lowerClip = clip;
    let upperClip = null;
    let lowerAction = null;
    let upperAction = null;

    if (this.supportsUpperSplit) {
      const derivedLower = deriveMaskedClip(clip, '__Lower', (tr) => !isUpperBodyBone(extractTrackBoneName(tr.name)));
      const derivedUpper = deriveMaskedClip(clip, '__UpperBase', (tr) => isUpperBodyBone(extractTrackBoneName(tr.name)));

      if (derivedLower && derivedUpper) {
        lowerClip = derivedLower;
        upperClip = derivedUpper;
        lowerAction = this.mixer.clipAction(lowerClip);
        upperAction = this.mixer.clipAction(upperClip);
      } else {
        lowerClip = clip;
        lowerAction = this.mixer.clipAction(clip);
        upperAction = null;
      }
    } else {
      lowerClip = clip;
      lowerAction = this.mixer.clipAction(clip);
    }

    const loopMode = isLandClip ? THREE.LoopOnce : THREE.LoopRepeat;
    const loopReps = isLandClip ? 1 : Infinity;
    lowerAction.setLoop(loopMode, loopReps);
    lowerAction.clampWhenFinished = isLandClip;
    lowerAction.enabled = true;
    lowerAction.setEffectiveWeight(0);
    lowerAction.play();

    if (upperAction) {
      upperAction.setLoop(loopMode, loopReps);
      upperAction.clampWhenFinished = isLandClip;
      upperAction.enabled = true;
      upperAction.setEffectiveWeight(0);
      upperAction.play();
    }

    return {
      clipName: name,
      lowerClip,
      upperClip,
      lowerAction,
      upperAction,
      weight: 0,
      targetWeight: 0,
      fadeRate: 1 / 0.16,
      isLoopOnce: isLandClip,
      duration: Math.max(clip.duration || 0.5, 0.05),
    };
  }

  _disposeBaseEntry(entry) {
    if (!entry || !this.mixer) return;
    if (entry.lowerAction) {
      entry.lowerAction.setEffectiveWeight(0);
      entry.lowerAction.enabled = false;
      entry.lowerAction.stop();
    }
    if (entry.upperAction) {
      entry.upperAction.setEffectiveWeight(0);
      entry.upperAction.enabled = false;
      entry.upperAction.stop();
    }
    if (entry.lowerClip) {
      this.mixer.uncacheAction(entry.lowerClip, this.modelRoot);
      this.mixer.uncacheClip(entry.lowerClip);
    }
    if (entry.upperClip) {
      this.mixer.uncacheAction(entry.upperClip, this.modelRoot);
      this.mixer.uncacheClip(entry.upperClip);
    }
  }

  _createCombatBankEntry(name, src) {
    const fullClipA = cloneClipWrapper(src, '__FullA');
    const fullClipB = cloneClipWrapper(src, '__FullB');
    const fullA = this._configureOneShotAction(this.mixer.clipAction(fullClipA));
    const fullB = this._configureOneShotAction(this.mixer.clipAction(fullClipB));

    let upperClipA = null;
    let upperClipB = null;
    let upperA = null;
    let upperB = null;
    if (this.supportsUpperSplit && !FULL_BODY_ONLY_COMBAT.has(name)) {
      const upperMaskA = deriveMaskedClip(src, '__Upper', (tr) => isUpperBodyBone(extractTrackBoneName(tr.name)));
      const upperMaskB = deriveMaskedClip(src, '__UpperB', (tr) => isUpperBodyBone(extractTrackBoneName(tr.name)));
      if (upperMaskA && upperMaskB) {
        upperClipA = upperMaskA;
        upperClipB = upperMaskB;
        upperA = this._configureOneShotAction(this.mixer.clipAction(upperMaskA));
        upperB = this._configureOneShotAction(this.mixer.clipAction(upperMaskB));
      }
    }

    return {
      fullClipA,
      fullClipB,
      upperClipA,
      upperClipB,
      upperA,
      upperB,
      fullA,
      fullB,
      duration: Math.max(src.duration || 0.8, 0.05),
    };
  }

  _ensureCombatBankEntry(name) {
    if (!name || !this.mixer) return null;
    const existing = this._combatBank.get(name);
    if (existing) return existing;
    const src = this.sourceClips.get(name);
    if (!src) return null;
    const entry = this._createCombatBankEntry(name, src);
    this._combatBank.set(name, entry);
    return entry;
  }

  _createUpperHoldEntry(name, src) {
    let upperClip = null;
    if (this.supportsUpperSplit) {
      upperClip = deriveMaskedClip(src, '__Upper', (tr) => isUpperBodyBone(extractTrackBoneName(tr.name)));
    }
    if (!upperClip) {
      upperClip = cloneClipWrapper(src, '__Upper');
    }
    const upperAction = this.mixer.clipAction(upperClip);
    upperAction.setLoop(THREE.LoopRepeat, Infinity);
    upperAction.clampWhenFinished = false;
    upperAction.enabled = false;
    upperAction.setEffectiveWeight(0);
    upperAction.play();

    return {
      clipName: name,
      upperClip,
      upperAction,
      weight: 0,
      targetWeight: 0,
      fadeRate: 1 / this._upperHoldFadeDuration,
      duration: Math.max(src.duration || 1.0, 0.05),
    };
  }

  _ensureUpperHoldEntry(name) {
    if (!name || !this.mixer) return null;
    const existing = this._upperHoldBank.get(name);
    if (existing) return existing;
    const src = this.sourceClips.get(name);
    if (!src) return null;
    const entry = this._createUpperHoldEntry(name, src);
    this._upperHoldBank.set(name, entry);
    return entry;
  }

  _disposeUpperHoldEntry(entry) {
    if (!entry || !this.mixer) return;
    if (entry.upperAction) {
      entry.upperAction.setEffectiveWeight(0);
      entry.upperAction.enabled = false;
      entry.upperAction.stop();
    }
    if (entry.upperClip) {
      this.mixer.uncacheAction(entry.upperClip, this.modelRoot);
      this.mixer.uncacheClip(entry.upperClip);
    }
  }

  _disposeCombatBankEntry(bank) {
    if (!bank || !this.mixer) return;
    const pairs = [
      [bank.fullA, bank.fullClipA],
      [bank.fullB, bank.fullClipB],
      [bank.upperA, bank.upperClipA],
      [bank.upperB, bank.upperClipB],
    ];
    for (let i = 0; i < pairs.length; i++) {
      const [action, clip] = pairs[i];
      if (action) {
        action.setEffectiveWeight(0);
        action.enabled = false;
        action.stop();
      }
      if (clip) {
        this.mixer.uncacheAction(clip, this.modelRoot);
        this.mixer.uncacheClip(clip);
      }
    }
  }

  _resolveCombatClipLists() {
    if (Array.isArray(this.cfg.combatClips) && this.cfg.combatClips.length > 0) {
      this.combatClips = this.cfg.combatClips.filter((n) => this.sourceClips.has(n));
    } else {
      const auto = COMBO_DEFAULT_SEQUENCE.filter((n) => this.sourceClips.has(n));
      this.combatClips = auto.length > 0 ? auto : this.clipNames.slice(0, 1);
    }

    // Include weapon one-shot attacks and any clip explicitly tagged for Layer 1 combat
    for (let i = 0; i < this.clipNames.length; i++) {
      const name = this.clipNames[i];
      const meta = this.clipMeta[name];
      const isTaggedAttack = meta?.layer === 1
        || WEAPON_ATTACK_CLIPS.has(name)
        || ((meta?.layer === 'upper' || meta?.layer === 'full') && meta?.loop === false);
      if (isTaggedAttack && !this.combatClips.includes(name)) {
        this.combatClips.push(name);
      }
    }

    this._comboSequence = COMBO_DEFAULT_SEQUENCE.filter((n) => this.sourceClips.has(n));
    if (this._comboSequence.length === 0) {
      this._comboSequence = this.combatClips.slice();
    }
  }

  _initClips(animations) {
    if (!this.mixer || !Array.isArray(animations) || animations.length === 0) return;

    const initialMeta = this.cfg.clipMeta || null;
    for (let i = 0; i < animations.length; i++) {
      const clip = animations[i];
      if (!clip || !clip.name) continue;
      if (this.sourceClips.has(clip.name)) continue;
      this.sourceClips.set(clip.name, clip);
      this.clipNames.push(clip.name);
      this._syncClipMetaEntry(clip.name, clip, initialMeta, 'embedded');
    }

    if (this.clipNames.length === 0) return;

    this._detectSupportsUpperSplit();
    this._resolveStateClipMap();

    // Build Layer 0 base entries for EVERY clip (so manual showcase can also run on Layer 0 cleanly)
    for (const [name, clip] of this.sourceClips.entries()) {
      this._baseEntries.set(name, this._createBaseEntry(name, clip));
    }

    // Resolve combat clips & build Layer 1 ping-pong bank (full + upper-masked)
    this._resolveCombatClipLists();
    for (let i = 0; i < this.combatClips.length; i++) {
      const name = this.combatClips[i];
      const src = this.sourceClips.get(name);
      if (!src) continue;
      this._combatBank.set(name, this._createCombatBankEntry(name, src));
    }

    // Activate initial idle base clip at full weight 1.0 (instantaneous, never T-Pose on frame 0)
    const initialClip = this._stateClipMap.idle || this.clipNames[0];
    if (initialClip && this._baseEntries.has(initialClip)) {
      const entry = this._baseEntries.get(initialClip);
      entry.weight = 1.0;
      entry.targetWeight = 1.0;
      entry.lowerAction.reset().setEffectiveWeight(1.0).play();
      if (entry.upperAction) entry.upperAction.reset().setEffectiveWeight(1.0).play();
      this.activeBaseClip = initialClip;
      this.baseState = 'idle';
      this.mixer.update(0);
    }

    this._rebuildClipTelemetryLists();
  }

  /**
   * Zero-interruption runtime hot-mounting of external animation library clips.
   * Replaces matching clip names (unless `meta.overrideEmbedded === false`), appends new clips,
   * preserves active Layer 0 / Layer 1 blend weights & normalized playback phase, and syncs `refSpeed`.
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
      clipNames: this.clipNames.slice(),
    };
    if (!this.mixer || !Array.isArray(clips) || clips.length === 0) {
      return emptyRes;
    }

    this._restoreProceduralPose();

    const changedNames = new Set();
    const overriddenNames = [];
    const appendedNames = [];

    for (let i = 0; i < clips.length; i++) {
      const clip = clips[i];
      if (!clip || !clip.name) continue;
      const name = clip.name;
      const meta = readMetaEntry(metaByName, name);
      const exists = this.sourceClips.has(name);

      if (exists && meta?.overrideEmbedded === false) {
        continue;
      }

      this.sourceClips.set(name, clip);
      if (!exists) {
        this.clipNames.push(name);
        appendedNames.push(name);
      } else {
        overriddenNames.push(name);
      }
      this._syncClipMetaEntry(name, clip, metaByName, 'external');
      changedNames.add(name);
    }

    if (changedNames.size === 0) {
      return emptyRes;
    }

    const prevSplit = this.supportsUpperSplit;
    this._detectSupportsUpperSplit();
    const splitChanged = prevSplit !== this.supportsUpperSplit;
    this._resolveStateClipMap();

    // 1. Hot-swap Layer 0 base entries while preserving exact weight & normalized phase
    const baseTargets = splitChanged ? Array.from(this.sourceClips.keys()) : Array.from(changedNames);
    for (let i = 0; i < baseTargets.length; i++) {
      const name = baseTargets[i];
      const clip = this.sourceClips.get(name);
      if (!clip) continue;

      const oldEntry = this._baseEntries.get(name) || null;
      let prevWeight = 0;
      let prevTargetWeight = 0;
      let prevFadeRate = 1 / 0.16;
      let prevPhase = 0;
      let prevTimeScale = this.animSpeed;

      if (oldEntry) {
        prevWeight = oldEntry.weight;
        prevTargetWeight = oldEntry.targetWeight;
        prevFadeRate = oldEntry.fadeRate;
        prevTimeScale = oldEntry.lowerAction ? oldEntry.lowerAction.timeScale : this.animSpeed;
        const oldDur = Math.max(oldEntry.duration || 0.5, 0.05);
        const curTime = oldEntry.lowerAction ? oldEntry.lowerAction.time : 0;
        prevPhase = ((curTime % oldDur) + oldDur) % oldDur / oldDur;
        this._disposeBaseEntry(oldEntry);
      }

      const nextEntry = this._createBaseEntry(name, clip);
      nextEntry.weight = prevWeight;
      nextEntry.targetWeight = prevTargetWeight;
      nextEntry.fadeRate = prevFadeRate;

      const syncedTime = nextEntry.isLoopOnce
        ? Math.min(prevPhase * nextEntry.duration, nextEntry.duration)
        : prevPhase * nextEntry.duration;

      nextEntry.lowerAction.time = syncedTime;
      nextEntry.lowerAction.timeScale = prevTimeScale;
      nextEntry.lowerAction.enabled = prevWeight > 1e-5;
      nextEntry.lowerAction.setEffectiveWeight(prevWeight);
      if (nextEntry.upperAction) {
        nextEntry.upperAction.time = syncedTime;
        nextEntry.upperAction.timeScale = prevTimeScale;
        nextEntry.upperAction.enabled = prevWeight > 1e-5;
        nextEntry.upperAction.setEffectiveWeight(prevWeight);
      }

      this._baseEntries.set(name, nextEntry);
    }

    // Guarantee Layer 0 total weight === 1.0 even if FSM previously started with 0 clips
    let baseSum = 0;
    for (const entry of this._baseEntries.values()) {
      baseSum += entry.weight;
    }
    if (baseSum <= 1e-5) {
      const fallbackName = this.activeBaseClip && this._baseEntries.has(this.activeBaseClip)
        ? this.activeBaseClip
        : (this._stateClipMap.idle || this.clipNames[0]);
      if (fallbackName && this._baseEntries.has(fallbackName)) {
        const fb = this._baseEntries.get(fallbackName);
        fb.weight = 1.0;
        fb.targetWeight = 1.0;
        fb.lowerAction.enabled = true;
        fb.lowerAction.reset().setEffectiveWeight(1.0).play();
        if (fb.upperAction) {
          fb.upperAction.enabled = true;
          fb.upperAction.reset().setEffectiveWeight(1.0).play();
        }
        this.activeBaseClip = fallbackName;
      }
    }

    // 2. Hot-swap Layer 1 combat bank while keeping any active ping-pong melee slot seamless
    this._resolveCombatClipLists();
    for (let i = 0; i < this.combatClips.length; i++) {
      const name = this.combatClips[i];
      if (!splitChanged && !changedNames.has(name) && this._combatBank.has(name)) continue;
      const src = this.sourceClips.get(name);
      if (!src) continue;

      const liveSlots = [];
      for (let sIdx = 0; sIdx < this._slots.length; sIdx++) {
        const s = this._slots[sIdx];
        if (s.active && s.clipName === name) {
          liveSlots.push({ sIdx, mode: s.mode, progress: s.progress, weight: s.weight });
        }
      }

      const oldBank = this._combatBank.get(name);
      if (oldBank) this._disposeCombatBankEntry(oldBank);

      const newBank = this._createCombatBankEntry(name, src);
      this._combatBank.set(name, newBank);

      for (let k = 0; k < liveSlots.length; k++) {
        const info = liveSlots[k];
        const slot = this._slots[info.sIdx];
        const useUpper = info.mode === 'upper' && Boolean(newBank.upperA && newBank.upperB);
        const nextAction = useUpper
          ? (info.sIdx === 0 ? newBank.upperA : newBank.upperB)
          : (info.sIdx === 0 ? newBank.fullA : newBank.fullB);
        slot.mode = useUpper ? 'upper' : 'full';
        slot.action = nextAction;
        slot.duration = newBank.duration;
        slot.elapsed = info.progress * newBank.duration;
        nextAction.reset();
        nextAction.time = slot.elapsed;
        nextAction.timeScale = this.animSpeed;
        nextAction.enabled = true;
        nextAction.setEffectiveWeight(info.weight);
        nextAction.play();
      }
    }

    // 3. Hot-swap any active Upper Hold bank entries while preserving weight & phase
    for (const [name, oldHold] of Array.from(this._upperHoldBank.entries())) {
      if (!splitChanged && !changedNames.has(name)) continue;
      const src = this.sourceClips.get(name);
      if (!src) continue;
      const prevWeight = oldHold.weight;
      const prevTarget = oldHold.targetWeight;
      const prevFade = oldHold.fadeRate;
      const oldDur = Math.max(oldHold.duration || 1.0, 0.05);
      const curTime = oldHold.upperAction ? oldHold.upperAction.time : 0;
      const prevPhase = ((curTime % oldDur) + oldDur) % oldDur / oldDur;
      this._disposeUpperHoldEntry(oldHold);

      const nextHold = this._createUpperHoldEntry(name, src);
      nextHold.weight = prevWeight;
      nextHold.targetWeight = prevTarget;
      nextHold.fadeRate = prevFade;
      nextHold.upperAction.time = prevPhase * nextHold.duration;
      nextHold.upperAction.timeScale = this.animSpeed;
      nextHold.upperAction.enabled = prevWeight > 1e-5;
      nextHold.upperAction.setEffectiveWeight(prevWeight);
      this._upperHoldBank.set(name, nextHold);
    }

    this._rebuildClipTelemetryLists();
    this.mixer.update(0);

    return {
      mountedCount: changedNames.size,
      overriddenNames,
      appendedNames,
      clipNames: this.clipNames.slice(),
    };
  }

  /**
   * Get metadata object for a clip (including `source` and `refSpeed`).
   * @param {string} clipName
   * @returns {Object|null}
   */
  getClipMeta(clipName) {
    return clipName ? (this.clipMeta[clipName] || null) : null;
  }

  /**
   * Get source tag (`'external'` | `'embedded'`) for a clip.
   * @param {string} clipName
   * @returns {string}
   */
  getClipSource(clipName) {
    return (clipName && this.clipMeta[clipName]?.source) || 'embedded';
  }

  /**
   * Get positive reference locomotion speed (m/s) declared in clip metadata, or `null` if unset.
   * @param {string} clipName
   * @returns {number|null}
   */
  getClipRefSpeed(clipName) {
    if (!clipName) return null;
    return parsePositiveNumber(this.clipMeta[clipName]?.refSpeed);
  }

  /**
   * Return names of clips currently mounted from the external animation library.
   * @returns {string[]}
   */
  getExternalClipNames() {
    return this._externalClipNames.slice();
  }

  /**
   * Return map of clipName -> `'external' | 'embedded'`.
   * @returns {Record<string, string>}
   */
  getClipSources() {
    return { ...this._clipSources };
  }

  _configureOneShotAction(action) {
    action.setLoop(THREE.LoopOnce, 1);
    // Keep final recovery pose held during any final milliseconds of FSM fade-out
    // so Three.js never auto-disables the action early and flashes T-Pose;
    // the FSM explicitly fades weight to 0 and calls stop() once finished.
    action.clampWhenFinished = true;
    action.enabled = false;
    action.setEffectiveWeight(0);
    return action;
  }

  _initProceduralBones() {
    if (!this.modelRoot) return;
    /** @type {Map<string, THREE.Object3D>} */
    const byKey = new Map();
    const seen = new Set();

    this.modelRoot.traverse((node) => {
      if (!node || !node.name) return;
      const key = normalizeBoneKey(node.name);
      if (!byKey.has(key)) {
        byKey.set(key, node);
      }
      // Register fingers for Layer 2 fist/climb grip
      const fMatch = FINGER_BONE_RE.exec(node.name);
      if (fMatch) {
        const fingerKind = fMatch[1].toLowerCase();
        const phalanx = Number(fMatch[2]) || 1;
        const sideRaw = (fMatch[3] || '').toLowerCase();
        const side = sideRaw.startsWith('r') ? -1 : 1;
        const rec = this._registerProcBone(node, seen);
        this._fingerBones.push({
          rec,
          isThumb: fingerKind === 'thumb',
          phalanx,
          side,
        });
      }
    });

    const findBone = (...candidates) => {
      for (let i = 0; i < candidates.length; i++) {
        const b = byKey.get(normalizeBoneKey(candidates[i]));
        if (b) return b;
      }
      return null;
    };

    const pelvis = findBone('Pelvis');
    if (pelvis) {
      this._pelvisProc = this._registerProcBone(pelvis, seen);
      this._leanBones.push({ rec: this._pelvisProc, weight: 0.4 });
    }

    // Aim Offset distribution: UE5 89-bone chain (Spine02 18%, Spine03 22%, Chest 25%, Neck/Head 35%)
    const spine02 = findBone('Spine02');
    const spine03 = findBone('Spine03');
    const chest = findBone('Chest');
    const neck01 = findBone('Neck01');
    const neck02 = findBone('Neck02');
    const head = findBone('Head');

    if (spine02 && spine03) {
      const s2Rec = this._registerProcBone(spine02, seen);
      const s3Rec = this._registerProcBone(spine03, seen);
      this._spineAimChain.push({ rec: s2Rec, weight: 0.18 });
      this._spineAimChain.push({ rec: s3Rec, weight: 0.22 });
      this._leanBones.push({ rec: s2Rec, weight: 0.6 });
      if (chest) {
        this._spineAimChain.push({ rec: this._registerProcBone(chest, seen), weight: 0.25 });
      }
      if (neck01 && neck02 && head) {
        this._spineAimChain.push({ rec: this._registerProcBone(neck01, seen), weight: 0.10 });
        this._spineAimChain.push({ rec: this._registerProcBone(neck02, seen), weight: 0.10 });
        this._spineAimChain.push({ rec: this._registerProcBone(head, seen), weight: 0.15 });
      } else if (neck01 && head) {
        this._spineAimChain.push({ rec: this._registerProcBone(neck01, seen), weight: 0.15 });
        this._spineAimChain.push({ rec: this._registerProcBone(head, seen), weight: 0.20 });
      } else if (head) {
        this._spineAimChain.push({ rec: this._registerProcBone(head, seen), weight: 0.35 });
      }
    } else {
      // Legacy 46-bone fallback: Spine / Chest / Neck / Head
      const spine = findBone('Spine', 'Spine01');
      const neck = findBone('Neck', 'Neck01');
      if (spine) {
        const sRec = this._registerProcBone(spine, seen);
        this._spineAimChain.push({ rec: sRec, weight: 0.35 });
        this._leanBones.push({ rec: sRec, weight: 0.6 });
      }
      if (chest) this._spineAimChain.push({ rec: this._registerProcBone(chest, seen), weight: 0.30 });
      if (neck) this._spineAimChain.push({ rec: this._registerProcBone(neck, seen), weight: 0.15 });
      if (head) this._spineAimChain.push({ rec: this._registerProcBone(head, seen), weight: 0.20 });
    }
  }

  _registerProcBone(bone, seenSet) {
    for (let i = 0; i < this._procBones.length; i++) {
      if (this._procBones[i].bone === bone) return this._procBones[i];
    }
    const rec = {
      bone,
      restPos: bone.position.clone(),
      restQuat: bone.quaternion.clone(),
    };
    this._procBones.push(rec);
    if (seenSet) seenSet.add(bone);
    return rec;
  }

  /**
   * Global animation playback speed multiplier (UI slider).
   * @param {number} rate
   * @returns {number}
   */
  setAnimSpeed(rate) {
    this.animSpeed = clamp(Number(rate) || 1.0, 0.25, 2.0);
    return this.animSpeed;
  }

  /**
   * Get label for a clip name.
   * @param {string} clipName
   * @returns {string}
   */
  getClipLabel(clipName) {
    return this.clipLabels[clipName] || DEFAULT_BIPED_CLIP_LABELS[clipName] || clipName || '待机';
  }

  /**
   * Whether any Layer 1 melee action is actively playing (weight > 0.05).
   * @returns {boolean}
   */
  isMeleeActive() {
    for (let i = 0; i < this._slots.length; i++) {
      if (this._slots[i].active && this._slots[i].weight > 0.05) return true;
    }
    return false;
  }

  /**
   * Currently primary Layer 1 slot (if any).
   */
  _getPrimarySlot() {
    if (this._activeSlotIdx < 0) return null;
    const s = this._slots[this._activeSlotIdx];
    return s && s.active ? s : null;
  }

  /**
   * Resolve which combat clip name should play next for a given input slot.
   * @param {string} slot
   * @param {boolean} advanceCombo
   * @returns {string|null}
   */
  _resolveCombatClip(slot, advanceCombo) {
    if (slot === 'kick') {
      if (this._combatBank.has('HighKick')) return 'HighKick';
    } else if (slot === 'elbow') {
      if (this._combatBank.has('ElbowStrike')) return 'ElbowStrike';
    } else if (slot === 'boxing_only') {
      if (this._combatBank.has('Boxing')) return 'Boxing';
    } else if (this._combatBank.has(slot)) {
      return slot;
    }

    // Default / 'boxing' / 'combo' / 'active' -> smooth 3-hit combo progression
    const seq = this._comboSequence;
    if (seq.length === 0) return this.combatClips[0] || this.clipNames[0] || null;
    if (!advanceCombo) return seq[0];
    const nextIdx = this._comboStep % seq.length;
    return seq[nextIdx];
  }

  /**
   * Set or clear the persistent Upper-Body Hold Pose sub-layer (e.g. PistolAim / RifleAim / StaffIdle).
   * Automatically derives an upper-body masked clip (`<clipName>__Upper`) and crossfades smoothly
   * over `fadeDuration` (default `0.14s`) while Layer 0 retains 100% control over lower-body locomotion.
   *
   * @param {string|null} clipName
   * @param {{ fadeDuration?: number, restart?: boolean }} [opts]
   * @returns {boolean}
   */
  setUpperHoldPose(clipName, { fadeDuration = 0.14, restart = false } = {}) {
    const dur = Math.max(Number(fadeDuration) || 0.14, 0.02);
    const rate = 1 / dur;

    if (!clipName) {
      this.upperHoldClip = null;
      this._upperHoldFadeDuration = dur;
      for (const hEntry of this._upperHoldBank.values()) {
        hEntry.targetWeight = 0;
        hEntry.fadeRate = rate;
      }
      this._debugWeights.upperHoldClip = null;
      return true;
    }

    if (!this.mixer || !this.sourceClips.has(clipName)) {
      return false;
    }

    const entry = this._ensureUpperHoldEntry(clipName);
    if (!entry) return false;

    this.upperHoldClip = clipName;
    this._upperHoldFadeDuration = dur;
    if (this.manualBaseClip && WEAPON_HOLD_CLIPS.has(this.manualBaseClip)) {
      this.manualBaseClip = null;
    }

    for (const [name, hEntry] of this._upperHoldBank.entries()) {
      hEntry.fadeRate = rate;
      if (name === clipName) {
        hEntry.targetWeight = 1.0;
        hEntry.upperAction.enabled = true;
        if (restart || hEntry.weight <= 1e-4) {
          hEntry.upperAction.reset().play();
        }
      } else {
        hEntry.targetWeight = 0.0;
      }
    }

    this._debugWeights.upperHoldClip = clipName;
    return true;
  }

  /**
   * Current persistent upper-body hold pose clip name (or `null` when unarmed).
   * @returns {string|null}
   */
  getUpperHoldPose() {
    return this.upperHoldClip;
  }

  /**
   * Trigger a one-shot weapon or custom action clip on Layer 1 using dual-slot ping-pong crossfade.
   * - `layer: 'upper'`: plays `<clipName>__Upper` over lower-body locomotion; supports rapid-fire ping-pong
   *   interrupts (zero weight drop, zero T-Pose) and blends seamlessly back into `upperHoldClip` on completion.
   * - `layer: 'full'`: plays full-body clip (e.g. `StaffSwing`) with optional multi-phase `hitPhase` callbacks,
   *   and blends smoothly back into locomotion + `upperHoldClip` on completion.
   *
   * @param {string} clipName
   * @param {{
   *   layer?: 'upper'|'full'|'auto',
   *   hitPhase?: number|number[]|null,
   *   fadeIn?: number|null,
   *   fadeOut?: number|null,
   *   allowInterrupt?: boolean|null,
   *   comboStep?: number,
   *   onHit?: ((clipName: string, hitIndex: number, phase: number) => void)|null,
   * }} [opts]
   * @returns {{ accepted: boolean, buffered: boolean, started: boolean, clipName: string|null, mode: string, comboStep: number }}
   */
  triggerActionClip(
    clipName,
    {
      layer = 'auto',
      hitPhase = null,
      fadeIn = null,
      fadeOut = null,
      allowInterrupt = null,
      comboStep = 1,
      onHit = null,
    } = {}
  ) {
    const out = this._triggerResult;
    out.accepted = false;
    out.buffered = false;
    out.started = false;
    out.clipName = null;
    out.mode = 'full';
    out.comboStep = comboStep;

    if (!this.mixer || !clipName || !this.sourceClips.has(clipName)) return out;
    const bank = this._ensureCombatBankEntry(clipName);
    if (!bank) return out;

    this.manualBaseClip = null;

    let resolvedLayer = 'full';
    if (layer === 'upper') {
      resolvedLayer = (this.supportsUpperSplit && bank.upperA && bank.upperB) ? 'upper' : 'full';
    } else if (layer === 'full') {
      resolvedLayer = 'full';
    } else {
      resolvedLayer = (this.supportsUpperSplit && !FULL_BODY_ONLY_COMBAT.has(clipName) && bank.upperA && bank.upperB)
        ? 'upper'
        : 'full';
    }

    const canInterrupt = typeof allowInterrupt === 'boolean'
      ? allowInterrupt
      : resolvedLayer === 'upper';

    const primary = this._getPrimarySlot();
    if (primary && !canInterrupt && primary.targetWeight > 0.5 && primary.progress < 0.82) {
      this._buffer.clipName = clipName;
      this._buffer.slotHint = clipName;
      this._buffer.expiresIn = 0.45;
      this._buffer.forceFull = resolvedLayer === 'full';
      this._buffer.isWeaponAction = true;
      this._buffer.layer = resolvedLayer;
      this._buffer.hitPhase = hitPhase;
      this._buffer.fadeIn = fadeIn;
      this._buffer.fadeOut = fadeOut;
      this._buffer.onHit = typeof onHit === 'function' ? onHit : null;

      out.accepted = true;
      out.buffered = true;
      out.started = false;
      out.clipName = clipName;
      out.mode = primary.mode;
      out.comboStep = comboStep;
      return out;
    }

    const resolvedFadeIn = Number.isFinite(fadeIn) && fadeIn > 0
      ? fadeIn
      : (resolvedLayer === 'upper' ? 0.035 : 0.08);
    const resolvedFadeOut = Number.isFinite(fadeOut) && fadeOut > 0
      ? fadeOut
      : (resolvedLayer === 'upper' ? Math.min(0.08, Math.max(0.04, bank.duration * 0.24)) : 0.16);

    this._launchCombatSlot(clipName, {
      isMoving: resolvedLayer === 'upper',
      forceFull: resolvedLayer === 'full',
      forcedMode: resolvedLayer,
      fadeDuration: resolvedFadeIn,
      fadeOutDuration: resolvedFadeOut,
      comboStep,
      hitPhase,
      onHit: typeof onHit === 'function' ? onHit : null,
      isWeaponAction: true,
      allowInterrupt: canInterrupt,
    });

    out.accepted = true;
    out.buffered = false;
    out.started = true;
    out.clipName = clipName;
    out.mode = this._slots[this._activeSlotIdx].mode;
    out.comboStep = comboStep;
    return out;
  }

  /**
   * Trigger or buffer a melee combo strike.
   * - Never resets frame 0 during windup/active; queues into 0.38s input buffer instead.
   * - In recovery (>= 55% progress), immediately ping-pong crossfades into the next move.
   * @param {string} [slot='boxing'] - 'boxing' | 'combo' | 'active' | 'elbow' | 'kick' | clipName
   * @param {{ isMoving?: boolean, forceFull?: boolean }} [opts]
   * @returns {{ accepted: boolean, buffered: boolean, started: boolean, clipName: string|null, mode: string, comboStep: number }}
   */
  triggerCombo(slot = 'boxing', { isMoving = false, forceFull = false } = {}) {
    const out = this._triggerResult;
    out.accepted = false;
    out.buffered = false;
    out.started = false;
    out.clipName = null;
    out.mode = 'full';
    out.comboStep = this._comboStep;

    if (!this.mixer || this._combatBank.size === 0) return out;
    // Release any manual base showcase when player actively attacks
    this.manualBaseClip = null;

    const primary = this._getPrimarySlot();

    // Case 1: Active melee strike is currently in windup/active (< 55% progress) -> BUFFER IT!
    if (primary && primary.targetWeight > 0.5 && primary.progress < 0.55) {
      const explicitMove = slot === 'kick' || slot === 'elbow' || slot === 'boxing_only' || this._combatBank.has(slot);
      const nextClip = this._resolveCombatClip(slot, !explicitMove);
      if (!nextClip || !this._combatBank.has(nextClip)) return out;

      this._buffer.clipName = nextClip;
      this._buffer.slotHint = slot;
      this._buffer.expiresIn = 0.38;
      this._buffer.forceFull = Boolean(forceFull);
      this._buffer.isWeaponAction = false;
      this._buffer.layer = 'auto';
      this._buffer.hitPhase = null;
      this._buffer.fadeIn = null;
      this._buffer.fadeOut = null;
      this._buffer.onHit = null;

      out.accepted = true;
      out.buffered = true;
      out.started = false;
      out.clipName = nextClip;
      out.mode = primary.mode;
      out.comboStep = this._comboStep;
      return out;
    }

    // Case 2: Either idle/moving OR currently inside recovery cancel window (>= 55%) -> LAUNCH IMMEDIATELY!
    const isChaining = Boolean(primary && primary.targetWeight > 0.5 && primary.progress >= 0.55)
      || this._comboChainResetTimer > 0;
    const explicitMove = slot === 'kick' || slot === 'elbow' || slot === 'boxing_only' || this._combatBank.has(slot);
    const clipName = this._resolveCombatClip(slot, isChaining && !explicitMove);
    if (!clipName || !this._combatBank.has(clipName)) return out;

    const nextStep = isChaining ? (this._comboStep + 1) : 1;
    const crossfadeFromActive = Boolean(primary && primary.weight > 0.02);
    const fadeDuration = crossfadeFromActive ? 0.08 : 0.07;

    this._launchCombatSlot(clipName, {
      isMoving,
      forceFull,
      fadeDuration,
      fadeOutDuration: 0.14,
      comboStep: nextStep,
      hitPhase: 0.32,
      onHit: null,
      isWeaponAction: false,
      allowInterrupt: false,
    });

    out.accepted = true;
    out.buffered = false;
    out.started = true;
    out.clipName = clipName;
    out.mode = this._slots[this._activeSlotIdx].mode;
    out.comboStep = this._comboStep;
    return out;
  }

  _launchCombatSlot(
    clipName,
    {
      isMoving = false,
      forceFull = false,
      forcedMode = null,
      fadeDuration = 0.07,
      fadeOutDuration = 0.14,
      comboStep = 1,
      hitPhase = 0.32,
      onHit = null,
      isWeaponAction = false,
      allowInterrupt = false,
    } = {}
  ) {
    const bank = this._ensureCombatBankEntry(clipName);
    if (!bank) return;

    // Pick opposite ping-pong slot so even same-clip rapid fire crossfades smoothly with sum === 1.0!
    const prevIdx = this._activeSlotIdx;
    const nextIdx = prevIdx === 0 ? 1 : 0;
    const prevSlot = prevIdx >= 0 ? this._slots[prevIdx] : null;
    const nextSlot = this._slots[nextIdx];

    let mode = 'full';
    if (forcedMode === 'upper') {
      mode = (this.supportsUpperSplit && bank.upperA && bank.upperB) ? 'upper' : 'full';
    } else if (forcedMode === 'full') {
      mode = 'full';
    } else {
      const wantUpper = !forceFull
        && isMoving
        && this.supportsUpperSplit
        && UPPER_MASK_ELIGIBLE.has(clipName)
        && Boolean(bank.upperA && bank.upperB);
      mode = wantUpper ? 'upper' : 'full';
    }

    const action = mode === 'upper'
      ? (nextIdx === 0 ? bank.upperA : bank.upperB)
      : (nextIdx === 0 ? bank.fullA : bank.fullB);

    // Stop any stale action that might have been living on nextSlot
    if (nextSlot.action && nextSlot.action !== action) {
      nextSlot.action.setEffectiveWeight(0);
      nextSlot.action.enabled = false;
      nextSlot.action.stop();
    }

    // Fade out outgoing slot cleanly over exact same duration
    const fadeRate = 1 / Math.max(fadeDuration, 0.02);
    if (prevSlot && prevSlot.active) {
      prevSlot.targetWeight = 0;
      prevSlot.fadeRate = fadeRate;
    }

    action.reset();
    action.setLoop(THREE.LoopOnce, 1);
    action.clampWhenFinished = true;
    action.enabled = true;
    action.timeScale = this.animSpeed;
    action.setEffectiveWeight(0.0001);
    action.play();

    // Populate zero-GC hitPhase slots
    let hitCount = 0;
    if (Array.isArray(hitPhase)) {
      for (let i = 0; i < hitPhase.length && hitCount < nextSlot.hitPhases.length; i++) {
        const p = Number(hitPhase[i]);
        if (Number.isFinite(p) && p >= 0 && p <= 1) {
          nextSlot.hitPhases[hitCount++] = p;
        }
      }
    } else if (typeof hitPhase === 'number' && Number.isFinite(hitPhase) && hitPhase >= 0 && hitPhase <= 1) {
      nextSlot.hitPhases[0] = hitPhase;
      hitCount = 1;
    }

    nextSlot.active = true;
    nextSlot.clipName = clipName;
    nextSlot.mode = mode;
    nextSlot.action = action;
    nextSlot.duration = bank.duration;
    nextSlot.elapsed = 0;
    nextSlot.progress = 0;
    nextSlot.phase = 'windup';
    nextSlot.weight = 0;
    nextSlot.targetWeight = 1;
    nextSlot.fadeRate = fadeRate;
    nextSlot.fadeOutDuration = Math.max(Number(fadeOutDuration) || 0.14, 0.02);
    nextSlot.hitFired = false;
    nextSlot.hitPhaseCount = hitCount;
    nextSlot.hitFiredMask = 0;
    nextSlot.onHit = typeof onHit === 'function' ? onHit : null;
    nextSlot.isWeaponAction = Boolean(isWeaponAction);
    nextSlot.allowInterrupt = Boolean(allowInterrupt);
    nextSlot.comboStep = comboStep;

    this._activeSlotIdx = nextIdx;
    this._comboStep = isWeaponAction ? 0 : comboStep;
    this._comboChainResetTimer = isWeaponAction ? 0 : 0.85;
    this._buffer.clipName = null;
    this._buffer.slotHint = null;
    this._buffer.expiresIn = 0;
    this._buffer.isWeaponAction = false;
    this._buffer.onHit = null;
  }

  /**
   * Manually trigger/preview any clip from the UI stance panel without breaking invariants.
   * @param {string} clipName
   * @param {{ restart?: boolean, isMoving?: boolean }} [opts]
   * @returns {boolean}
   */
  selectManualAction(clipName, { restart = false, isMoving = false } = {}) {
    if (!this.sourceClips.has(clipName)) return false;

    if (this._combatBank.has(clipName) || WEAPON_ATTACK_CLIPS.has(clipName)) {
      if (WEAPON_ATTACK_CLIPS.has(clipName)) {
        const layer = FULL_BODY_ONLY_COMBAT.has(clipName) ? 'full' : 'upper';
        this.triggerActionClip(clipName, { layer, allowInterrupt: true });
        return true;
      }
      // Combat showcase: launch immediately cleanly via Layer 1 ping-pong (never T-Pose!)
      this.manualBaseClip = null;
      const primary = this._getPrimarySlot();
      const fadeDuration = primary && primary.weight > 0.02 ? 0.08 : 0.07;
      this._launchCombatSlot(clipName, {
        isMoving: false,
        forceFull: true,
        fadeDuration,
        comboStep: 1,
      });
      return true;
    }

    // Locomotion / base clip preview on Layer 0
    this.manualBaseClip = clipName;
    // Fade out any running Layer 1 melee slot cleanly
    for (let i = 0; i < this._slots.length; i++) {
      if (this._slots[i].active) {
        this._slots[i].targetWeight = 0;
        this._slots[i].fadeRate = 1 / 0.12;
      }
    }
    this._buffer.clipName = null;
    this._buffer.expiresIn = 0;
    this._buffer.isWeaponAction = false;
    this._buffer.onHit = null;

    if (restart) {
      const entry = this._baseEntries.get(clipName);
      if (entry) {
        entry.lowerAction.time = 0;
        if (entry.upperAction) entry.upperAction.time = 0;
      }
    }
    return true;
  }

  /**
   * Explicitly trigger landing state (e.g. when controller detects touchdown).
   * @param {number} [impactSpeed=5.0]
   */
  notifyLanded(impactSpeed = 5.0) {
    this._landTimer = this._landDuration;
    const intensity = clamp(Math.abs(impactSpeed) / 10.0, 0.25, 1.0);
    this._landSquashVel = -intensity * 1.65;

    const landClip = this._stateClipMap.land;
    if (landClip === 'Land' && this._baseEntries.has('Land')) {
      const entry = this._baseEntries.get('Land');
      entry.lowerAction.reset().play();
      if (entry.upperAction) entry.upperAction.reset().play();
    }
  }

  /**
   * Reset all FSM state cleanly back to Idle (used on respawn / resetPosition).
   */
  reset() {
    this._restoreProceduralPose();
    this.manualBaseClip = null;
    this._landTimer = 0;
    this._wasGrounded = true;
    this._comboStep = 0;
    this._comboChainResetTimer = 0;
    this._buffer.clipName = null;
    this._buffer.slotHint = null;
    this._buffer.expiresIn = 0;
    this._buffer.isWeaponAction = false;
    this._buffer.onHit = null;

    for (let i = 0; i < this._slots.length; i++) {
      const s = this._slots[i];
      if (s.action) {
        s.action.setEffectiveWeight(0);
        s.action.enabled = false;
        s.action.stop();
      }
      s.active = false;
      s.clipName = null;
      s.action = null;
      s.weight = 0;
      s.targetWeight = 0;
      s.elapsed = 0;
      s.progress = 0;
      s.hitFired = false;
      s.hitFiredMask = 0;
      s.onHit = null;
      s.isWeaponAction = false;
    }
    this._activeSlotIdx = -1;

    // Preserve equipped Upper Hold pose cleanly across respawn/reset
    let hasActiveHold = false;
    for (const [name, hEntry] of this._upperHoldBank.entries()) {
      const isHold = name === this.upperHoldClip;
      hEntry.weight = isHold ? 1.0 : 0.0;
      hEntry.targetWeight = isHold ? 1.0 : 0.0;
      hEntry.upperAction.enabled = isHold;
      hEntry.upperAction.setEffectiveWeight(isHold ? 1.0 : 0.0);
      if (isHold) {
        hEntry.upperAction.reset().setEffectiveWeight(1.0).play();
        hasActiveHold = true;
      }
    }

    const idleClip = this._stateClipMap.idle || this.clipNames[0];
    for (const [name, entry] of this._baseEntries.entries()) {
      const isIdle = name === idleClip;
      entry.weight = isIdle ? 1.0 : 0.0;
      entry.targetWeight = isIdle ? 1.0 : 0.0;
      const upperIdleW = isIdle ? (hasActiveHold ? 0.0 : 1.0) : 0.0;
      entry.lowerAction.setEffectiveWeight(entry.weight);
      if (entry.upperAction) {
        entry.upperAction.enabled = upperIdleW > 1e-5;
        entry.upperAction.setEffectiveWeight(upperIdleW);
      }
      if (isIdle) {
        entry.lowerAction.reset().setEffectiveWeight(1.0).play();
        if (entry.upperAction) entry.upperAction.reset().setEffectiveWeight(upperIdleW).play();
      }
    }
    this.baseState = 'idle';
    this.activeBaseClip = idleClip;

    this._aimYaw = 0;
    this._aimPitch = 0;
    this._bankAngle = 0;
    this._landSquash = 0;
    this._landSquashVel = 0;
    this._fistAlpha = hasActiveHold ? 0.0 : 0.2;
    this._climbGripAlpha = 0;
    this._prevActorYaw = null;

    if (this.mixer) this.mixer.update(0);
  }

  /**
   * Advance Layer 0, Layer 1, AnimationMixer, and Layer 2 procedural bones for one frame.
   * @param {number} dt
   * @param {{
   *   speed?: number,
   *   maxSpeed?: number,
   *   hasMoveInput?: boolean,
   *   sprint?: boolean,
   *   grounded?: boolean,
   *   velY?: number,
   *   climbing?: boolean,
   *   climbSpeed?: number,
   *   mantling?: boolean,
   *   actorYaw?: number,
   *   cameraYaw?: number,
   *   cameraPitch?: number,
   * }} [motion]
   */
  update(dt, motion = {}) {
    if (!this.mixer) return;
    const step = clamp(dt || 0.016, 0.0001, 0.05);

    const speed = Number.isFinite(motion.speed) ? motion.speed : 0;
    const hasMoveInput = Boolean(motion.hasMoveInput);
    const sprint = Boolean(motion.sprint);
    const grounded = motion.grounded !== false;
    const velY = Number.isFinite(motion.velY) ? motion.velY : 0;
    const climbing = Boolean(motion.climbing);
    const climbSpeed = Number.isFinite(motion.climbSpeed) ? motion.climbSpeed : 0;
    const mantling = Boolean(motion.mantling);
    const actorYaw = Number.isFinite(motion.actorYaw) ? motion.actorYaw : 0;
    const cameraYaw = Number.isFinite(motion.cameraYaw) ? motion.cameraYaw : actorYaw;
    const cameraPitch = Number.isFinite(motion.cameraPitch) ? motion.cameraPitch : -0.16;

    const isMoving = hasMoveInput || speed > 0.45;

    // Auto-release manual showcase override as soon as player moves, jumps, or climbs
    if (this.manualBaseClip && (hasMoveInput || !grounded || climbing || mantling)) {
      this.manualBaseClip = null;
    }

    // Detect automatic touchdown if controller didn't explicitly call notifyLanded
    if (!this._wasGrounded && grounded && !climbing && !mantling) {
      if (this._landTimer <= 0) {
        this.notifyLanded(Math.max(3.5, Math.abs(velY)));
      }
    }
    this._wasGrounded = grounded;

    // -----------------------------------------------------------------------
    // 1. Update Layer 0 Base State Machine
    // -----------------------------------------------------------------------
    if (this._landTimer > 0) {
      this._landTimer = Math.max(0, this._landTimer - step);
      if (speed > 1.8 || !grounded || climbing || mantling) {
        this._landTimer = 0;
      }
    }

    const prevBaseState = this.baseState;
    let nextBaseState = 'idle';
    if (climbing) {
      nextBaseState = 'climb';
    } else if (!grounded || mantling) {
      nextBaseState = 'airborne';
    } else if (this._landTimer > 0) {
      nextBaseState = 'land';
    } else if (speed > 0.28 || hasMoveInput) {
      if (sprint && speed >= 5.2) nextBaseState = 'sprint';
      else if (speed < 3.35) nextBaseState = 'walk';
      else nextBaseState = 'run';
    } else {
      nextBaseState = 'idle';
    }

    this.baseState = nextBaseState;
    const targetBaseClip = this.manualBaseClip || this._stateClipMap[nextBaseState] || this.clipNames[0];
    const fadeDur = getBaseFadeDuration(prevBaseState, nextBaseState);
    const baseFadeRate = 1 / Math.max(fadeDur, 0.02);

    if (targetBaseClip !== this.activeBaseClip && targetBaseClip && this._baseEntries.has(targetBaseClip)) {
      const targetEntry = this._baseEntries.get(targetBaseClip);
      if (targetEntry.isLoopOnce) {
        targetEntry.lowerAction.reset().play();
        if (targetEntry.upperAction) targetEntry.upperAction.reset().play();
      }
      this.activeBaseClip = targetBaseClip;
    }

    // Smoothly ramp Layer 0 clip weights and normalize so sum === 1.0 ALWAYS
    let baseSum = 0;
    for (const [name, entry] of this._baseEntries.entries()) {
      const isTarget = name === this.activeBaseClip;
      entry.targetWeight = isTarget ? 1.0 : 0.0;
      if (entry.weight !== entry.targetWeight) {
        const delta = baseFadeRate * step;
        if (entry.weight < entry.targetWeight) {
          entry.weight = Math.min(entry.targetWeight, entry.weight + delta);
        } else {
          entry.weight = Math.max(entry.targetWeight, entry.weight - delta);
        }
      }
      if (entry.weight < 1e-4 && !isTarget) {
        entry.weight = 0;
      }
      baseSum += entry.weight;
    }

    // Hard guardrail: NEVER let Layer 0 total weight drop below 1.0!
    if (baseSum <= 1e-5) {
      const fallback = this._baseEntries.get(this.activeBaseClip)
        || this._baseEntries.values().next().value;
      if (fallback) {
        fallback.weight = 1.0;
        baseSum = 1.0;
      }
    } else if (Math.abs(baseSum - 1.0) > 1e-5) {
      const inv = 1.0 / baseSum;
      for (const entry of this._baseEntries.values()) {
        entry.weight *= inv;
      }
    }

    // Dynamic ground-speed timeScale matching (1:1 anti-foot-sliding synced with clipMeta.refSpeed)
    for (const [name, entry] of this._baseEntries.entries()) {
      let ts = this.animSpeed;
      if (!this.manualBaseClip) {
        const metaRefSpeed = this.getClipRefSpeed(name);
        if (name === 'Walk') {
          const refSpd = metaRefSpeed ?? DEFAULT_CLIP_REF_SPEEDS.Walk;
          ts = this.animSpeed * clamp(speed / refSpd, 0.45, 1.85);
        } else if (name === 'Run') {
          if (nextBaseState === 'walk' && !this.sourceClips.has('Walk')) {
            const refSpd = metaRefSpeed ?? 4.2;
            ts = this.animSpeed * clamp(speed / refSpd, 0.45, 1.25);
          } else if (nextBaseState === 'sprint') {
            const refSpd = metaRefSpeed ?? DEFAULT_CLIP_REF_SPEEDS.Run;
            ts = this.animSpeed * clamp(speed / refSpd, 1.0, 1.85);
          } else {
            const refSpd = metaRefSpeed ?? DEFAULT_CLIP_REF_SPEEDS.Run;
            ts = this.animSpeed * clamp(speed / refSpd, 0.55, 1.75);
          }
        } else if (name === 'Climb') {
          const refSpd = metaRefSpeed ?? DEFAULT_CLIP_REF_SPEEDS.Climb;
          ts = Math.abs(climbSpeed) > 0.08 ? this.animSpeed * clamp(climbSpeed / refSpd, -1.5, 1.5) : 0;
        } else if (
          metaRefSpeed !== null
          && (
            name === this._stateClipMap.walk
            || name === this._stateClipMap.run
            || name === this._stateClipMap.sprint
          )
        ) {
          ts = this.animSpeed * clamp(speed / metaRefSpeed, 0.45, 1.85);
        }
      }
      entry.lowerAction.timeScale = ts;
      if (entry.upperAction) {
        entry.upperAction.timeScale = ts;
        // Keep split upper/lower base actions strictly phase-locked
        if (Math.abs(entry.upperAction.time - entry.lowerAction.time) > 0.005) {
          entry.upperAction.time = entry.lowerAction.time;
        }
      }
    }

    // -----------------------------------------------------------------------
    // 2. Update Layer 1 Melee / Weapon Actions + Input Buffer + Ping-Pong Crossfade
    // -----------------------------------------------------------------------
    if (this._buffer.expiresIn > 0) {
      this._buffer.expiresIn -= step;
      if (this._buffer.expiresIn <= 0) {
        this._buffer.expiresIn = 0;
        this._buffer.clipName = null;
        this._buffer.slotHint = null;
        this._buffer.isWeaponAction = false;
        this._buffer.onHit = null;
      }
    }

    const primary = this._getPrimarySlot();
    if (!primary && this._comboChainResetTimer > 0) {
      this._comboChainResetTimer = Math.max(0, this._comboChainResetTimer - step);
      if (this._comboChainResetTimer === 0) {
        this._comboStep = 0;
      }
    }

    // Advance slot clocks, phases, multi-phase hit events
    for (let i = 0; i < this._slots.length; i++) {
      const s = this._slots[i];
      if (!s.active) continue;

      if (s.action) {
        s.action.timeScale = this.animSpeed;
      }

      s.elapsed += step * this.animSpeed;
      s.progress = clamp(s.elapsed / Math.max(s.duration, 0.05), 0, 1);

      if (s.progress < 0.22) s.phase = 'windup';
      else if (s.progress < 0.58) s.phase = 'active';
      else s.phase = 'recovery';

      // Fire exact active-frame hit callbacks (supports single & multi-phase hitPhases)
      if (s.targetWeight > 0.5 && s.hitPhaseCount > 0) {
        for (let h = 0; h < s.hitPhaseCount; h++) {
          const bit = 1 << h;
          if ((s.hitFiredMask & bit) === 0 && s.progress >= s.hitPhases[h]) {
            s.hitFiredMask |= bit;
            s.hitFired = true;
            if (typeof s.onHit === 'function') {
              s.onHit(s.clipName, h, s.hitPhases[h]);
            } else if (!s.isWeaponAction && this.onMeleeHitFrame) {
              this.onMeleeHitFrame(s.clipName, s.comboStep);
            }
          }
        }
      }
    }

    // Check buffered trigger on primary slot when entering recovery window
    const activePrimary = this._getPrimarySlot();
    if (activePrimary && activePrimary.targetWeight > 0.5) {
      const cancelThreshold = activePrimary.isWeaponAction ? 0.84 : 0.55;
      if (activePrimary.progress >= cancelThreshold && this._buffer.clipName) {
        const nextClip = this._buffer.clipName;
        const isWeaponBuf = this._buffer.isWeaponAction;
        if (isWeaponBuf) {
          const bufLayer = this._buffer.layer;
          const bufHitPhase = this._buffer.hitPhase;
          const bufFadeIn = this._buffer.fadeIn;
          const bufFadeOut = this._buffer.fadeOut;
          const bufOnHit = this._buffer.onHit;
          this.triggerActionClip(nextClip, {
            layer: bufLayer,
            hitPhase: bufHitPhase,
            fadeIn: bufFadeIn,
            fadeOut: bufFadeOut,
            allowInterrupt: true,
            onHit: bufOnHit,
          });
        } else {
          const forceFull = this._buffer.forceFull;
          this._launchCombatSlot(nextClip, {
            isMoving,
            forceFull,
            fadeDuration: 0.08,
            fadeOutDuration: 0.14,
            comboStep: this._comboStep + 1,
            hitPhase: 0.32,
            onHit: null,
            isWeaponAction: false,
            allowInterrupt: false,
          });
        }
      } else {
        // Begin natural smooth recovery fade-out near end of clip
        const fadeOutDur = activePrimary.fadeOutDuration || 0.14;
        const baseFadeOutStart = activePrimary.isWeaponAction
          ? clamp(1.0 - fadeOutDur / Math.max(activePrimary.duration, 0.08), 0.60, 0.92)
          : clamp(1.0 - fadeOutDur / Math.max(activePrimary.duration, 0.25), 0.65, 0.85);
        const fadeOutStart = (
          activePrimary.mode === 'full'
          && isMoving
          && !activePrimary.isWeaponAction
          && activePrimary.clipName !== 'HighKick'
        )
          ? Math.min(baseFadeOutStart, 0.72)
          : baseFadeOutStart;
        if (activePrimary.progress >= fadeOutStart) {
          activePrimary.targetWeight = 0;
          activePrimary.fadeRate = 1 / Math.max(fadeOutDur, 0.02);
        }
      }
    }

    // Update Layer 1 slot weights & prevent combined Layer 1 weight from exceeding 1.0
    let sumFull = 0;
    let sumUpper = 0;
    let weaponActionWeight = 0;
    for (let i = 0; i < this._slots.length; i++) {
      const s = this._slots[i];
      if (!s.active) continue;

      const delta = s.fadeRate * step;
      if (s.weight < s.targetWeight) {
        s.weight = Math.min(s.targetWeight, s.weight + delta);
      } else if (s.weight > s.targetWeight) {
        s.weight = Math.max(s.targetWeight, s.weight - delta);
      }

      if (s.targetWeight === 0 && s.weight <= 1e-4) {
        s.weight = 0;
        s.active = false;
        s.onHit = null;
        if (s.action) {
          s.action.setEffectiveWeight(0);
          s.action.enabled = false;
          s.action.stop();
        }
        if (this._activeSlotIdx === i) {
          this._activeSlotIdx = -1;
        }
        continue;
      }

      if (s.mode === 'upper') sumUpper += s.weight;
      else sumFull += s.weight;
      if (s.isWeaponAction || WEAPON_ATTACK_CLIPS.has(s.clipName)) {
        weaponActionWeight += s.weight;
      }
    }

    const totalLayer1 = sumFull + sumUpper;
    if (totalLayer1 > 1.0) {
      const inv = 1.0 / totalLayer1;
      sumFull *= inv;
      sumUpper *= inv;
      weaponActionWeight *= inv;
      for (let i = 0; i < this._slots.length; i++) {
        if (this._slots[i].active) {
          this._slots[i].weight *= inv;
        }
      }
    }

    // Apply exact Layer 1 action weights
    for (let i = 0; i < this._slots.length; i++) {
      const s = this._slots[i];
      if (s.active && s.action) {
        s.action.enabled = true;
        s.action.setEffectiveWeight(s.weight);
      }
    }

    // -----------------------------------------------------------------------
    // 2B. Update Layer 1A Persistent Upper-Body Hold Pose Sub-layer
    //     Suppressed cleanly during climbing/mantling; auto-resumes on landing.
    //     Always strictly complements Layer 1 one-shots & Layer 0 upper base -> sum === 1.0!
    // -----------------------------------------------------------------------
    const suppressUpperHold = climbing
      || mantling
      || (this.manualBaseClip !== null && (WEAPON_HOLD_CLIPS.has(this.manualBaseClip) || this.manualBaseClip === 'Climb'));

    let rawHoldSum = 0;
    for (const [name, hEntry] of this._upperHoldBank.entries()) {
      const isTarget = !suppressUpperHold && name === this.upperHoldClip;
      hEntry.targetWeight = isTarget ? 1.0 : 0.0;
      const rate = hEntry.fadeRate || (1 / this._upperHoldFadeDuration);
      if (hEntry.weight !== hEntry.targetWeight) {
        const delta = rate * step;
        if (hEntry.weight < hEntry.targetWeight) {
          hEntry.weight = Math.min(hEntry.targetWeight, hEntry.weight + delta);
        } else {
          hEntry.weight = Math.max(hEntry.targetWeight, hEntry.weight - delta);
        }
      }
      if (hEntry.weight < 1e-4 && !isTarget) {
        hEntry.weight = 0;
      }
      hEntry.upperAction.timeScale = this.animSpeed;
      rawHoldSum += hEntry.weight;
    }

    if (rawHoldSum > 1.0) {
      const invH = 1.0 / rawHoldSum;
      for (const hEntry of this._upperHoldBank.values()) {
        hEntry.weight *= invH;
      }
      rawHoldSum = 1.0;
    }

    const layer1UpperCov = Math.min(1.0, sumFull + sumUpper);
    const remainingUpper = Math.max(0.0, 1.0 - layer1UpperCov);
    let dbgUpperHold = 0;
    for (const hEntry of this._upperHoldBank.values()) {
      const effW = hEntry.weight * remainingUpper;
      hEntry.upperAction.enabled = effW > 1e-5;
      hEntry.upperAction.setEffectiveWeight(effW);
      dbgUpperHold += effW;
    }

    // Apply exact complementary weights to Layer 0 Base actions
    const lowerBaseScale = Math.max(0.0, 1.0 - sumFull);
    const upperBaseScale = Math.max(0.0, remainingUpper - dbgUpperHold);

    let dbgLowerBase = 0;
    let dbgUpperBase = 0;
    for (const entry of this._baseEntries.values()) {
      if (entry.upperAction) {
        const lw = entry.weight * lowerBaseScale;
        const uw = entry.weight * upperBaseScale;
        entry.lowerAction.enabled = lw > 1e-5;
        entry.lowerAction.setEffectiveWeight(lw);
        entry.upperAction.enabled = uw > 1e-5;
        entry.upperAction.setEffectiveWeight(uw);
        dbgLowerBase += lw;
        dbgUpperBase += uw;
      } else {
        const fw = entry.weight * upperBaseScale;
        entry.lowerAction.enabled = fw > 1e-5;
        entry.lowerAction.setEffectiveWeight(fw);
        dbgLowerBase += fw;
        dbgUpperBase += fw;
      }
    }

    // Record live telemetry / invariant snapshot
    const curPrimary = this._getPrimarySlot();
    const activeBaseEntry = this.activeBaseClip ? this._baseEntries.get(this.activeBaseClip) : null;
    this._debugWeights.lowerBaseWeight = dbgLowerBase;
    this._debugWeights.upperBaseWeight = dbgUpperBase;
    this._debugWeights.upperHoldClip = this.upperHoldClip;
    this._debugWeights.upperHoldWeight = dbgUpperHold;
    this._debugWeights.fullActionWeight = sumFull;
    this._debugWeights.upperActionWeight = sumUpper;
    this._debugWeights.totalLowerWeight = dbgLowerBase + sumFull;
    this._debugWeights.totalUpperWeight = dbgUpperBase + dbgUpperHold + sumFull + sumUpper;
    this._debugWeights.baseState = this.baseState;
    this._debugWeights.activeBaseClip = this.activeBaseClip;
    this._debugWeights.activeBaseSource = this.getClipSource(this.activeBaseClip);
    this._debugWeights.activeBaseRefSpeed = this.getClipRefSpeed(this.activeBaseClip);
    this._debugWeights.activeBaseTimeScale = activeBaseEntry ? activeBaseEntry.lowerAction.timeScale : this.animSpeed;
    this._debugWeights.activeActionClip = curPrimary ? curPrimary.clipName : null;
    this._debugWeights.activeActionMode = curPrimary ? curPrimary.mode : null;
    this._debugWeights.activeActionPhase = curPrimary ? curPrimary.phase : null;
    this._debugWeights.activeActionProgress = curPrimary ? curPrimary.progress : 0;
    this._debugWeights.comboStep = this._comboStep;
    this._debugWeights.bufferedClip = this._buffer.clipName;

    // -----------------------------------------------------------------------
    // 3. Restore Layer 2 Pose -> Step AnimationMixer -> Apply Layer 2 Overlay
    // -----------------------------------------------------------------------
    this._restoreProceduralPose();
    this.mixer.update(step);
    this._applyProceduralOverlay(step, {
      speed,
      grounded,
      climbing,
      mantling,
      actorYaw,
      cameraYaw,
      cameraPitch,
      meleeWeight: Math.min(1, sumFull + sumUpper),
      upperHoldWeight: dbgUpperHold,
      weaponActionWeight: Math.min(1, weaponActionWeight),
      fullActionWeight: sumFull,
    });
    this._debugWeights.fistAlpha = this._fistAlpha;
  }

  _restoreProceduralPose() {
    if (!this._procApplied) return;
    for (let i = 0; i < this._procBones.length; i++) {
      const rec = this._procBones[i];
      rec.bone.position.copy(rec.restPos);
      rec.bone.quaternion.copy(rec.restQuat);
    }
    this._procApplied = false;
  }

  _applyProceduralOverlay(
    dt,
    {
      speed,
      grounded,
      climbing,
      mantling = false,
      actorYaw,
      cameraYaw,
      cameraPitch,
      meleeWeight,
      upperHoldWeight = 0,
      weaponActionWeight = 0,
      fullActionWeight = 0,
    }
  ) {
    if (this._procBones.length === 0) return;

    // Snapshot post-mixer bone transforms before applying procedural deltas
    for (let i = 0; i < this._procBones.length; i++) {
      const rec = this._procBones[i];
      rec.restPos.copy(rec.bone.position);
      rec.restQuat.copy(rec.bone.quaternion);
    }

    // 1. Camera Aim Offset (Spine02 18% / Spine03 22% / Chest 25% / Neck+Head 35%)
    let relYaw = wrapAngle(cameraYaw - actorYaw);
    // Fade aim offset smoothly if camera looks behind the character (> ~105 deg)
    const absRelYaw = Math.abs(relYaw);
    let aimFade = 1.0;
    if (climbing) {
      aimFade = 0.25;
    } else if (absRelYaw > 1.75) {
      aimFade = clamp(1 - (absRelYaw - 1.75) / 0.9, 0, 1);
    }
    // Preserve full-body weapon swing clearances (e.g. StaffSwing 180-deg sweep & overhead smash)
    if (weaponActionWeight > 0.05 && fullActionWeight > 0.05) {
      aimFade *= clamp(1 - fullActionWeight * 0.85, 0.15, 1.0);
    }
    const targetAimYaw = clamp(relYaw, -0.95, 0.95) * aimFade;
    const targetAimPitch = clamp(cameraPitch + 0.14, -0.45, 0.45) * aimFade;

    this._aimYaw = damp(this._aimYaw, targetAimYaw, 9.5, dt);
    this._aimPitch = damp(this._aimPitch, targetAimPitch, 9.5, dt);

    if (Math.abs(this._aimYaw) > 1e-4 || Math.abs(this._aimPitch) > 1e-4) {
      for (let i = 0; i < this._spineAimChain.length; i++) {
        const item = this._spineAimChain[i];
        this._eTmp.set(-this._aimPitch * item.weight, this._aimYaw * item.weight, 0, 'YXZ');
        this._qDelta.setFromEuler(this._eTmp);
        item.rec.bone.quaternion.multiply(this._qDelta);
      }
    }

    // 2. Dynamic Turning Bank Lean
    let yawRate = 0;
    if (this._prevActorYaw !== null) {
      yawRate = wrapAngle(actorYaw - this._prevActorYaw) / Math.max(dt, 0.001);
    }
    this._prevActorYaw = actorYaw;

    const speedFactor = grounded && !climbing ? clamp(speed / 5.2, 0, 1.35) : 0;
    const targetBank = clamp(-yawRate * speedFactor * 0.042, -0.18, 0.18);
    this._bankAngle = damp(this._bankAngle, targetBank, 8.5, dt);

    if (Math.abs(this._bankAngle) > 1e-4) {
      for (let i = 0; i < this._leanBones.length; i++) {
        const item = this._leanBones[i];
        this._eTmp.set(0, 0, this._bankAngle * item.weight, 'YXZ');
        this._qDelta.setFromEuler(this._eTmp);
        item.rec.bone.quaternion.multiply(this._qDelta);
      }
    }

    // 3. Landing Pelvis Micro-Compression (spring-damped dip)
    const springK = 140.0;
    const springDamp = 22.0;
    const acc = -springK * this._landSquash - springDamp * this._landSquashVel;
    this._landSquashVel += acc * dt;
    this._landSquash += this._landSquashVel * dt;
    this._landSquash = clamp(this._landSquash, -0.14, 0.04);
    if (Math.abs(this._landSquash) < 1e-4 && Math.abs(this._landSquashVel) < 1e-4) {
      this._landSquash = 0;
      this._landSquashVel = 0;
    }

    if (this._pelvisProc && Math.abs(this._landSquash) > 1e-4) {
      this._pelvisProc.bone.position.y += this._landSquash;
    }

    // 4. 3-Phalanx 5-Finger Fist Clench & Ladder Grip Refinement
    //    Strictly disabled whenever Upper Hold Pose or weapon attack is active so hand-crafted
    //    trigger finger, thumbs-forward pistol/rifle grip, and 5-finger staff grip stay 100% intact!
    const weaponPoseActive = upperHoldWeight > 0.02
      || weaponActionWeight > 0.02
      || Boolean(this.upperHoldClip && !climbing && !mantling)
      || (this.manualBaseClip !== null && WEAPON_HOLD_CLIPS.has(this.manualBaseClip));

    const targetFist = (climbing || weaponPoseActive)
      ? 0
      : (meleeWeight > 0.08 ? 1.0 : (this.baseState === 'idle' ? 0.22 : 0.0));
    const targetClimbGrip = climbing ? 1.0 : 0.0;

    if (weaponPoseActive && !climbing) {
      this._fistAlpha = 0;
    } else {
      this._fistAlpha = damp(this._fistAlpha, targetFist, 14.0, dt);
      if (this._fistAlpha < 1e-4) this._fistAlpha = 0;
    }
    this._climbGripAlpha = damp(this._climbGripAlpha, targetClimbGrip, 14.0, dt);

    if (this._fingerBones.length > 0 && (this._fistAlpha > 1e-3 || this._climbGripAlpha > 1e-3)) {
      for (let i = 0; i < this._fingerBones.length; i++) {
        const f = this._fingerBones[i];
        let curlX = 0;
        let curlZ = 0;
        if (f.isThumb) {
          const fistCurl = f.phalanx === 1 ? 0.16 : (f.phalanx === 2 ? 0.22 : 0.18);
          const climbCurl = f.phalanx === 1 ? 0.20 : 0.24;
          curlX = fistCurl * this._fistAlpha + climbCurl * this._climbGripAlpha;
          curlZ = f.side * (0.12 * this._fistAlpha + 0.08 * this._climbGripAlpha);
        } else {
          const fistCurl = f.phalanx === 1 ? 0.22 : (f.phalanx === 2 ? 0.28 : 0.24);
          const climbCurl = f.phalanx === 1 ? 0.34 : (f.phalanx === 2 ? 0.42 : 0.30);
          curlX = fistCurl * this._fistAlpha + climbCurl * this._climbGripAlpha;
        }
        this._eTmp.set(curlX, 0, curlZ, 'XYZ');
        this._qDelta.setFromEuler(this._eTmp);
        f.rec.bone.quaternion.multiply(this._qDelta);
      }
    }

    this._procApplied = true;
  }

  /**
   * Human-readable telemetry status combining Layer 0 locomotion + Layer 1A hold + Layer 1 action.
   * @returns {string}
   */
  getStatusText() {
    const primary = this._getPrimarySlot();
    const baseLabel = this.manualBaseClip
      ? this.getClipLabel(this.manualBaseClip)
      : (BASE_STATE_LABELS[this.baseState] || '战斗待机');

    if (primary && primary.weight > 0.1) {
      const actionLabel = this.getClipLabel(primary.clipName);
      const comboTag = !primary.isWeaponAction && primary.comboStep >= 2 ? ` (${primary.comboStep}连)` : '';
      if (primary.mode === 'upper' && (this.baseState === 'walk' || this.baseState === 'run' || this.baseState === 'sprint')) {
        return `${baseLabel} + ${actionLabel}${comboTag}`;
      }
      return `${actionLabel}${comboTag}`;
    }

    if (this.upperHoldClip && this._debugWeights.upperHoldWeight > 0.25) {
      const holdLabel = this.getClipLabel(this.upperHoldClip);
      if (this.baseState === 'walk' || this.baseState === 'run' || this.baseState === 'sprint') {
        return `${baseLabel} · ${holdLabel}`;
      }
      if (this.baseState === 'idle') {
        return holdLabel;
      }
    }

    return baseLabel;
  }

  /**
   * Active clip ID for UI stance pill highlighting.
   * @returns {string|null}
   */
  getActiveDisplayClipId() {
    const primary = this._getPrimarySlot();
    if (primary && primary.weight > 0.15) return primary.clipName;
    if (this.manualBaseClip) return this.manualBaseClip;
    if (this.upperHoldClip && this.baseState === 'idle' && this._debugWeights.upperHoldWeight > 0.3) {
      return this.upperHoldClip;
    }
    return this.activeBaseClip || this.clipNames[0] || null;
  }

  /**
   * Zero-GC debug/telemetry snapshot of current layer weights and FSM state.
   */
  getDebugState() {
    return this._debugWeights;
  }

  dispose() {
    this._restoreProceduralPose();
    if (this.mixer) {
      this.mixer.stopAllAction();
      if (this.modelRoot) this.mixer.uncacheRoot(this.modelRoot);
      this.mixer = null;
    }
    this._baseEntries.clear();
    this._combatBank.clear();
    this._upperHoldBank.clear();
    this.upperHoldClip = null;
    this.sourceClips.clear();
    this.clipMeta = {};
    this._externalClipNames.length = 0;
    for (const key of Object.keys(this._clipSources)) delete this._clipSources[key];
    this._procBones.length = 0;
    this._spineAimChain.length = 0;
    this._leanBones.length = 0;
    this._fingerBones.length = 0;
    this._pelvisProc = null;
  }
}
