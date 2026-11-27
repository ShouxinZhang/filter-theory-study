import * as THREE from 'three';
import { disposeObject3D } from './range_stage.js';

const DEG2RAD = Math.PI / 180;
const RAD2DEG = 180 / Math.PI;
const GRAVITY = 19.6;
const JUMP_VEL = 7.4;

function wrapAngle(a) {
  let r = a;
  while (r > Math.PI) r -= Math.PI * 2;
  while (r < -Math.PI) r += Math.PI * 2;
  return r;
}

export function resolveCapabilities(asset, animations = []) {
  if (!asset) return { staticOnly: true, targetDistances: [5, 9, 18, 38, 62] };

  const declared = asset.capabilities && typeof asset.capabilities === 'object'
    ? asset.capabilities
    : null;

  if (declared && (declared.locomotion || declared.turret || declared.weapon || declared.character)) {
    const dists = declared.range?.targetDistances || declared.targetDistances || [5, 9, 18, 38, 62];
    const turret = declared.turret
      ? {
          ...declared.turret,
          pitchDeg: declared.turret.pitchDeg || [-8, 20],
        }
      : undefined;
    return {
      ...declared,
      ...(turret ? { turret } : {}),
      targetDistances: dists,
      forwardAxis: declared.forwardAxis || '+x',
    };
  }

  const clipList = Array.isArray(animations) && animations.length > 0
    ? animations.map((c) => c.name || '').filter(Boolean)
    : (Array.isArray(asset.animations) ? asset.animations : []);

  const id = asset.id || '';
  const sub = asset.subcategory || '';

  if (id === 'vehicles.m1a1' || sub === 'tracked') {
    return {
      forwardAxis: '+x',
      targetDistances: [5, 9, 18, 38, 62],
      locomotion: { type: 'tracked', maxSpeed: 12.5, accel: 14.0, turnRate: 1.15 },
      turret: { yawNode: 'TurretYaw', pitchNode: 'GunPitch', pitchAxis: 'z', pitchDeg: [-8, 20] },
      weapon: {
        type: 'cannon',
        muzzleNode: 'Muzzle crown external housing',
        muzzleLocalOffset: [4.85, 0, 0],
        recoilNode: 'GunPitch',
        recoilDist: 0.28,
        cooldown: 0.85,
        tracerSpeed: 165,
        tracerLength: 2.8,
        hullPitchRecoil: 0.028,
      },
    };
  }

  if (id === 'vehicles.heavy_uav_h8' || sub === 'uav') {
    return {
      forwardAxis: '+x',
      targetDistances: [5, 9, 18, 38, 62],
      locomotion: {
        type: 'uav',
        maxSpeed: 14.0,
        climbSpeed: 5.0,
        turnRate: 1.55,
        hoverHeight: 2.2,
        rotorPrefix: 'H8_Rotor_',
      },
      turret: { yawNode: 'H8_Gimbal_Yaw', pitchNode: 'H8_Gimbal_Pitch', pitchAxis: 'z', pitchDeg: [-40, 12] },
      weapon: {
        type: 'mg',
        muzzleNode: 'H8_Muzzle_Flash',
        ejectNode: 'H8_Eject_Anchor',
        recoilNode: 'H8_Recoil_Slide',
        recoilDist: 0.08,
        cooldown: 0.11,
        tracerSpeed: 145,
        tracerLength: 1.75,
      },
    };
  }

  if (id === 'combat.characters.commando' || sub === 'characters') {
    return {
      forwardAxis: '+x',
      targetDistances: [5, 9, 18, 38, 62],
      character: {
        type: 'articulated_commando',
        weaponAssetUrl: './assets/combat/weapons/ak47_combat.glb',
        weaponAnchor: 'CMD_ArmR_WeaponAnchor',
      },
      weapon: {
        type: 'rifle',
        muzzleNode: 'AK47_MuzzleFlash',
        ejectNode: 'AK47_EjectPort',
        cooldown: 0.12,
        tracerSpeed: 135,
        tracerLength: 1.45,
      },
    };
  }

  if (id === 'combat.weapons.ak47_combat' || sub === 'weapons') {
    return {
      forwardAxis: '+x',
      targetDistances: [5, 9, 18, 38, 62],
      mountHeight: 1.35,
      turret: { yawNode: 'CMD_AK47_Root', pitchNode: 'CMD_AK47_Root', pitchAxis: 'z', pitchDeg: [-20, 25] },
      weapon: {
        type: 'rifle',
        muzzleNode: 'AK47_MuzzleFlash',
        ejectNode: 'AK47_EjectPort',
        recoilNode: 'CMD_AK47_Root',
        recoilDist: 0.045,
        cooldown: 0.11,
        tracerSpeed: 135,
        tracerLength: 1.45,
      },
    };
  }

  if (clipList.length > 0) {
    const clipLabels = {};
    for (const name of clipList) clipLabels[name] = name;
    return {
      forwardAxis: '+x',
      targetDistances: [5, 9, 18, 38, 62],
      character: {
        type: 'gltf_clips',
        defaultClip: clipList[0],
        combatClips: [clipList[0]],
        clipLabels,
      },
      locomotion: { type: 'biped', maxSpeed: 5.2, turnRate: 2.4 },
    };
  }

  return { staticOnly: true, forwardAxis: '+x', targetDistances: [5, 9, 18, 38, 62] };
}

export function isInteractiveAsset(asset) {
  const caps = resolveCapabilities(asset);
  return !caps.staticOnly;
}

export class BehaviorRuntime {
  constructor(stage, gltfLoader) {
    this.stage = stage;
    this.loader = gltfLoader;

    this.asset = null;
    this.caps = null;
    this.modelRoot = null;
    this.attachedWeapon = null;
    this.modelYawOffset = 0;
    this.elapsedSec = 0;
    this.currentSpawn = { x: 0, y: 0, z: 0, yaw: 0 };

    // Generic glTF skeletal / clip AnimationMixer state
    this.clips = {
      active: false,
      mixer: null,
      actions: new Map(),
      clipNames: [],
      clipLabels: {},
      selectedClip: null,
      activeClip: null,
      speed: 1.0,
      isMovingOverride: false,
      isAirborneOverride: false,
      strikeFlashTimer: 0,
      pendingStrikeTimer: 0,
      lungeTimer: 0,
      lungeSpeed: 0,
    };

    // Turret state (continuous world-stabilized servo + manual override)
    this.turret = {
      yawNode: null,
      pitchNode: null,
      yawBase: 0,
      pitchBase: 0,
      pitchAxis: 'z',
      targetYawDeg: 0,
      targetPitchDeg: 0,
      curYawRad: 0,
      curPitchRad: 0,
      minPitchDeg: -8,
      maxPitchDeg: 20,
      manualOverrideTimer: 0,
    };

    // Weapon state
    this.weapon = {
      muzzleNode: null,
      ejectNode: null,
      recoilNode: null,
      recoilBasePos: new THREE.Vector3(),
      recoilOffset: 0,
      cooldownTimer: 0,
      burstRemaining: 0,
      autoFireHeld: false,
      flashTimer: 0,
      hullPitchKick: 0,
      hullPitchVel: 0,
    };

    // Locomotion state
    this.loco = {
      type: null,
      speed: 0,
      vel: new THREE.Vector3(),
      velY: 0,
      grounded: true,
      yaw: 0,
      altitude: 0,
      hoverHeight: 0,
      rotors: [],
      accelPitch: 0,
      slopePitch: 0,
      slopeRoll: 0,
      bankRoll: 0,
      bankPitch: 0,
    };

    // Procedural character state (articulated_commando)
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

    // Input state
    this.input = {
      forward: false,
      backward: false,
      left: false,
      right: false,
      yawLeft: false,
      yawRight: false,
      turretLeft: false,
      turretRight: false,
      turretUp: false,
      turretDown: false,
      sprint: false,
      up: false,
      down: false,
    };

    // Scratch math objects (zero GC in hot loop)
    this._vA = new THREE.Vector3();
    this._vB = new THREE.Vector3();
    this._vC = new THREE.Vector3();
    this._vN = new THREE.Vector3(0, 1, 0);
    this._qA = new THREE.Quaternion();
    this._xAxis = new THREE.Vector3(1, 0, 0);

    this._initVfxPools();
  }

  _initVfxPools() {
    const g = this.stage.vfxGroup;

    // 1. Tracers pool (36)
    this.tracers = [];
    const tracerGeo = new THREE.BoxGeometry(1, 0.06, 0.06);
    const tracerMat = new THREE.MeshBasicMaterial({ color: 0xffd400 });
    for (let i = 0; i < 36; i++) {
      const mesh = new THREE.Mesh(tracerGeo, tracerMat);
      mesh.visible = false;
      g.add(mesh);
      this.tracers.push({
        active: false,
        mesh,
        pos: new THREE.Vector3(),
        prevPos: new THREE.Vector3(),
        vel: new THREE.Vector3(),
        life: 0,
      });
    }

    // 2. Muzzle flash mesh + light
    const flashGroup = new THREE.Group();
    const coreMat = new THREE.MeshBasicMaterial({
      color: 0xfff3b0,
      transparent: true,
      opacity: 0.95,
    });
    const outerMat = new THREE.MeshBasicMaterial({
      color: 0xff9e00,
      transparent: true,
      opacity: 0.72,
    });
    const core = new THREE.Mesh(new THREE.SphereGeometry(0.16, 10, 10), coreMat);
    const spike = new THREE.Mesh(new THREE.ConeGeometry(0.24, 0.8, 8), outerMat);
    spike.rotation.z = -Math.PI / 2;
    spike.position.x = 0.34;
    flashGroup.add(core, spike);
    flashGroup.visible = false;
    g.add(flashGroup);
    this.muzzleFlashMesh = flashGroup;

    this.muzzleLight = new THREE.PointLight(0xffc34d, 0, 22, 1.8);
    this.muzzleLight.visible = false;
    g.add(this.muzzleLight);

    // 3. Smoke puffs pool (24)
    this.smokes = [];
    const smokeGeo = new THREE.SphereGeometry(0.18, 8, 8);
    for (let i = 0; i < 24; i++) {
      const mat = new THREE.MeshBasicMaterial({
        color: 0x8b949e,
        transparent: true,
        opacity: 0.38,
        depthWrite: false,
      });
      const mesh = new THREE.Mesh(smokeGeo, mat);
      mesh.visible = false;
      g.add(mesh);
      this.smokes.push({
        active: false,
        mesh,
        mat,
        vel: new THREE.Vector3(),
        age: 0,
        maxAge: 0.65,
      });
    }

    // 4. Brass casings pool (24)
    this.brasses = [];
    const brassGeo = new THREE.CylinderGeometry(0.012, 0.012, 0.055, 6);
    const brassMat = new THREE.MeshStandardMaterial({
      color: 0xe6b84c,
      metalness: 0.85,
      roughness: 0.25,
    });
    for (let i = 0; i < 24; i++) {
      const mesh = new THREE.Mesh(brassGeo, brassMat);
      mesh.visible = false;
      g.add(mesh);
      this.brasses.push({
        active: false,
        mesh,
        vel: new THREE.Vector3(),
        spin: new THREE.Vector3(),
        age: 0,
        maxAge: 1.6,
      });
    }

    // 5. Impact sparks pool (48)
    this.sparks = [];
    const sparkGeo = new THREE.BoxGeometry(0.24, 0.032, 0.032);
    const sparkMatGold = new THREE.MeshBasicMaterial({ color: 0xffd400 });
    const sparkMatRed = new THREE.MeshBasicMaterial({ color: 0xf4212e });
    for (let i = 0; i < 48; i++) {
      const mesh = new THREE.Mesh(sparkGeo, i % 3 === 0 ? sparkMatRed : sparkMatGold);
      mesh.visible = false;
      g.add(mesh);
      this.sparks.push({
        active: false,
        mesh,
        vel: new THREE.Vector3(),
        age: 0,
        maxAge: 0.45,
      });
    }
  }

  _clearActiveVfx() {
    for (const t of this.tracers) { t.active = false; t.mesh.visible = false; }
    for (const s of this.smokes) { s.active = false; s.mesh.visible = false; }
    for (const b of this.brasses) { b.active = false; b.mesh.visible = false; }
    for (const k of this.sparks) { k.active = false; k.mesh.visible = false; }
    this.muzzleFlashMesh.visible = false;
    this.muzzleLight.visible = false;
    this.weapon.flashTimer = 0;
  }

  unload() {
    this._clearActiveVfx();
    if (this.clips.mixer) {
      this.clips.mixer.stopAllAction();
      if (this.modelRoot) {
        this.clips.mixer.uncacheRoot(this.modelRoot);
      }
      this.clips.mixer = null;
    }
    this.clips.active = false;
    this.clips.actions.clear();
    this.clips.clipNames = [];
    this.clips.clipLabels = {};
    this.clips.selectedClip = null;
    this.clips.activeClip = null;
    this.clips.speed = 1.0;
    this.clips.isMovingOverride = false;
    this.clips.isAirborneOverride = false;
    this.clips.strikeFlashTimer = 0;
    this.clips.pendingStrikeTimer = 0;
    this.clips.lungeTimer = 0;
    this.clips.lungeSpeed = 0;
    this.modelYawOffset = 0;

    while (this.stage.actorRoot.children.length > 0) {
      const child = this.stage.actorRoot.children[0];
      this.stage.actorRoot.remove(child);
      disposeObject3D(child);
    }
    this.modelRoot = null;
    this.attachedWeapon = null;
    this.turret.yawNode = null;
    this.turret.pitchNode = null;
    this.turret.curYawRad = 0;
    this.turret.curPitchRad = 0;
    this.turret.manualOverrideTimer = 0;
    this.weapon.muzzleNode = null;
    this.weapon.ejectNode = null;
    this.weapon.recoilNode = null;
    this.weapon.burstRemaining = 0;
    this.weapon.autoFireHeld = false;
    this.loco.type = null;
    this.loco.rotors = [];
    this.loco.speed = 0;
    this.loco.vel.set(0, 0, 0);
    this.loco.velY = 0;
    this.loco.grounded = true;
    this.loco.hoverHeight = 0;
    this.loco.slopePitch = 0;
    this.loco.slopeRoll = 0;
    this.char.active = false;
    this.char.nodes = {};
    this.char.rest = {};
    this.stage.actorRoot.position.set(0, 0, 0);
    this.stage.actorRoot.rotation.set(0, 0, 0);
  }

  dispose() {
    this.unload();
  }

  async loadAsset(asset) {
    this.unload();
    const gltf = await this.loader.loadAsync(asset.url);
    return this.mountAsset(gltf.scene, asset, gltf.animations || []);
  }

  async mountAsset(root, asset, animations = []) {
    this.asset = asset;
    this.caps = resolveCapabilities(asset, animations);

    root.traverse((obj) => {
      if (obj.isMesh) {
        obj.castShadow = true;
        obj.receiveShadow = true;
      }
    });

    this.modelRoot = root;
    this.stage.actorRoot.add(root);

    // Align local foot/base minY
    const box = new THREE.Box3().setFromObject(root);
    const minY = Number.isFinite(box.min.y) ? box.min.y : 0;
    if (this.caps.locomotion?.type === 'uav') {
      this.loco.hoverHeight = this.caps.locomotion.hoverHeight ?? 2.2;
    } else if (typeof this.caps.mountHeight !== 'number' && (minY < -0.02 || minY > 0.05)) {
      root.position.y = -minY;
    }

    const wantsClips = this.caps.character?.type === 'gltf_clips'
      || (!this.caps.weapon && !this.caps.turret && animations.length > 0);
    if (wantsClips && animations.length > 0) {
      this._setupGltfClips(root, this.caps.character || {}, animations);
    } else if (this.caps.character) {
      await this._setupCharacter(root, this.caps.character);
    }

    if (this.caps.turret) {
      this._setupTurret(root, this.caps.turret);
    }
    if (this.caps.weapon) {
      this._setupWeapon(root, this.caps.weapon);
    }
    if (this.caps.locomotion) {
      this._setupLocomotion(root, this.caps.locomotion);
    }

    this.placeAtSpawn(this.currentSpawn);
    return this.caps;
  }

  placeAtSpawn(spawn = { x: 0, y: 0, z: 0, yaw: 0 }) {
    this.currentSpawn = {
      x: spawn?.x ?? 0,
      y: spawn?.y ?? 0,
      z: spawn?.z ?? 0,
      yaw: spawn?.yaw ?? 0,
    };

    this.loco.speed = 0;
    this.loco.vel.set(0, 0, 0);
    this.loco.velY = 0;
    this.loco.grounded = true;
    this.loco.yaw = this.currentSpawn.yaw;
    this.loco.accelPitch = 0;
    this.loco.slopePitch = 0;
    this.loco.slopeRoll = 0;
    this.loco.bankRoll = 0;
    this.loco.bankPitch = 0;

    const baseGround = this.stage.queryGroundY(this.currentSpawn.x, this.currentSpawn.z, this.currentSpawn.y);
    const y = this.loco.type === 'uav'
      ? baseGround + (this.loco.hoverHeight || 2.2)
      : (typeof this.caps?.mountHeight === 'number' ? baseGround + this.caps.mountHeight : baseGround);

    this.loco.altitude = y;
    this.stage.actorRoot.position.set(this.currentSpawn.x, y, this.currentSpawn.z);
    this.stage.actorRoot.rotation.set(0, this.loco.yaw, 0);
    if (this.modelRoot) {
      this.modelRoot.rotation.set(0, this.modelYawOffset, 0);
    }

    this.turret.curYawRad = 0;
    this.turret.curPitchRad = 0;
    this.turret.targetYawDeg = 0;
    this.turret.targetPitchDeg = 0;
    this.turret.manualOverrideTimer = 0;

    this.stage.actorRoot.updateMatrixWorld(true);
    this.stage.frameActor(this.stage.actorRoot, {
      yaw: this.currentSpawn.yaw,
      caps: this.caps,
    });
  }

  resetPosition() {
    this.placeAtSpawn(this.currentSpawn);
  }

  _findNode(root, name) {
    if (!name) return null;
    if (Array.isArray(name)) {
      for (const n of name) {
        const hit = root.getObjectByName(n);
        if (hit) return hit;
      }
      return null;
    }
    return root.getObjectByName(name) || null;
  }

  _setupTurret(root, cfg) {
    const yawNode = this._findNode(root, cfg.yawNode);
    const pitchNode = this._findNode(root, cfg.pitchNode);
    const [minP, maxP] = Array.isArray(cfg.pitchDeg) ? cfg.pitchDeg : [-8, 20];

    this.turret.yawNode = yawNode;
    this.turret.pitchNode = pitchNode;
    this.turret.pitchAxis = cfg.pitchAxis || 'z';
    this.turret.yawBase = yawNode ? yawNode.rotation.y : 0;
    this.turret.pitchBase = pitchNode ? pitchNode.rotation[this.turret.pitchAxis] : 0;
    this.turret.targetYawDeg = 0;
    this.turret.targetPitchDeg = 0;
    this.turret.curYawRad = 0;
    this.turret.curPitchRad = 0;
    this.turret.minPitchDeg = minP;
    this.turret.maxPitchDeg = maxP;
    this.turret.manualOverrideTimer = 0;
  }

  _setupWeapon(root, cfg) {
    this.weapon.muzzleNode = this._findNode(root, cfg.muzzleNode);
    this.weapon.ejectNode = this._findNode(root, cfg.ejectNode);
    this.weapon.recoilNode = this._findNode(root, cfg.recoilNode);
    if (this.weapon.recoilNode) {
      this.weapon.recoilBasePos.copy(this.weapon.recoilNode.position);
    }
    if (this.weapon.muzzleNode && /flash/i.test(this.weapon.muzzleNode.name)) {
      this.weapon.muzzleNode.visible = false;
    }
    this.weapon.recoilOffset = 0;
    this.weapon.cooldownTimer = 0;
    this.weapon.burstRemaining = 0;
    this.weapon.hullPitchKick = 0;
    this.weapon.hullPitchVel = 0;
  }

  _setupLocomotion(root, cfg) {
    this.loco.type = cfg.type;
    this.loco.speed = 0;
    this.loco.vel.set(0, 0, 0);
    this.loco.velY = 0;
    this.loco.grounded = true;
    this.loco.rotors = [];

    if (cfg.type === 'uav') {
      const prefix = cfg.rotorPrefix || 'H8_Rotor_';
      root.traverse((obj) => {
        if (obj.name && obj.name.startsWith(prefix)) {
          this.loco.rotors.push(obj);
        }
      });
    }
  }

  async _setupCharacter(root, cfg) {
    this.char.active = true;
    this.char.stance = 'idle';
    this.char.time = 0;
    this.char.burstPause = 0;
    this.char.burstShotsLeft = 0;
    this.char.patrolAngle = 0;

    const jointNames = [
      'CMD_Pelvis', 'CMD_Torso', 'CMD_Head',
      'CMD_ArmL', 'CMD_ArmR', 'CMD_ArmR_WeaponAnchor',
      'CMD_LegL_Upper', 'CMD_LegL_Lower',
      'CMD_LegR_Upper', 'CMD_LegR_Lower',
    ];
    this.char.nodes = {};
    this.char.rest = {};
    for (const name of jointNames) {
      const node = root.getObjectByName(name);
      if (node) {
        this.char.nodes[name] = node;
        this.char.rest[name] = {
          pos: node.position.clone(),
          rot: node.rotation.clone(),
        };
      }
    }

    const anchor = this.char.nodes[cfg.weaponAnchor || 'CMD_ArmR_WeaponAnchor'];
    if (anchor && cfg.weaponAssetUrl) {
      try {
        const wGltf = await this.loader.loadAsync(cfg.weaponAssetUrl);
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
      } catch (err) {
        console.warn('[Playtest] Failed to attach character weapon:', err);
      }
    }
  }

  _setupGltfClips(root, cfg, animations) {
    // Standard glTF humanoid rigs face +Z; rotate +90 deg around Y to face +X down the range
    const yawOffset = typeof this.caps?.modelYawOffset === 'number'
      ? this.caps.modelYawOffset
      : Math.PI / 2;
    this.modelYawOffset = yawOffset;
    root.rotation.y = yawOffset;

    const mixer = new THREE.AnimationMixer(root);
    this.clips.mixer = mixer;
    this.clips.active = true;
    this.clips.actions.clear();
    this.clips.clipNames = [];
    this.clips.clipLabels = { ...(cfg.clipLabels || {}) };
    this.clips.speed = 1.0;
    this.clips.isMovingOverride = false;
    this.clips.isAirborneOverride = false;
    this.clips.strikeFlashTimer = 0;
    this.clips.pendingStrikeTimer = 0;
    this.clips.lungeTimer = 0;

    for (const clip of animations) {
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
      const firstAction = this.clips.actions.get(defaultClip);
      firstAction.reset().play();
      this.clips.selectedClip = defaultClip;
      this.clips.activeClip = defaultClip;
    }
  }

  getClipEntries() {
    if (!this.clips.active) return [];
    return this.clips.clipNames.map((name) => ({
      id: name,
      label: this.clips.clipLabels[name] || name,
    }));
  }

  setCharacterAction(clipName, { restart = false, asUserSelection = true } = {}) {
    if (!this.clips.active || !this.clips.actions.has(clipName)) return false;
    const nextAction = this.clips.actions.get(clipName);
    const prevName = this.clips.activeClip;
    const prevAction = prevName ? this.clips.actions.get(prevName) : null;

    if (asUserSelection) {
      this.clips.selectedClip = clipName;
    }

    if (prevAction && prevAction !== nextAction) {
      nextAction.enabled = true;
      nextAction.reset();
      nextAction.play();
      prevAction.crossFadeTo(nextAction, 0.2, false);
    } else if (restart || !prevAction) {
      nextAction.enabled = true;
      nextAction.reset();
      nextAction.fadeIn(0.1);
      nextAction.play();
    }

    this.clips.activeClip = clipName;
    return true;
  }

  setAnimSpeed(rate) {
    const clamped = Math.max(0.25, Math.min(2.0, Number(rate) || 1.0));
    this.clips.speed = clamped;
    if (this.clips.mixer) {
      this.clips.mixer.timeScale = clamped;
    }
    return clamped;
  }

  triggerJump() {
    if (this.loco.type !== 'biped') return false;
    if (!this.loco.grounded) return false;
    this.loco.velY = JUMP_VEL;
    this.loco.grounded = false;
    const jumpClip = this.caps?.character?.jumpClip;
    if (this.clips.active && jumpClip && this.clips.actions.has(jumpClip)) {
      this.clips.isAirborneOverride = true;
      this.setCharacterAction(jumpClip, { restart: true, asUserSelection: false });
    }
    return true;
  }

  triggerMeleeCombo(slot = 'active') {
    if (!this.clips.active) return { hit: false, clipName: null };
    const cfg = this.caps?.character || {};
    const combatClips = Array.isArray(cfg.combatClips) ? cfg.combatClips : [];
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
      if (targetClip === cfg.moveClip && combatClips.length > 0 && this.clips.actions.has(combatClips[0])) {
        targetClip = combatClips[0];
      }
    }

    // Face camera aim yaw & apply crisp forward micro-lunge
    this.loco.yaw = this.stage.cameraRig.yaw;
    this.stage.actorRoot.rotation.y = this.loco.yaw;
    this.clips.lungeTimer = 0.18;
    this.clips.lungeSpeed = 4.2;

    if (targetClip) {
      this.setCharacterAction(targetClip, { restart: true, asUserSelection: true });
    }
    this.clips.strikeFlashTimer = 0.36;
    this.clips.pendingStrikeTimer = 0.16;

    const hit = this._performMeleeHitCheck();
    return { hit, clipName: targetClip };
  }

  triggerMeleeStrike() {
    return this.triggerMeleeCombo('active');
  }

  _performMeleeHitCheck() {
    this.stage.actorRoot.updateMatrixWorld(true);
    this._vA.copy(this.stage.actorRoot.position);
    this._vA.y += 1.25;
    this._vB.set(Math.cos(this.loco.yaw), 0, -Math.sin(this.loco.yaw)).normalize();

    const hit = this.stage.checkMeleeCombatHit(this._vA, this._vB, 3.4);
    if (hit) {
      this._spawnImpactSparks(hit.hitPoint);
      return true;
    }
    return false;
  }

  setTurretYawDeg(deg) {
    this.turret.targetYawDeg = Math.max(-180, Math.min(180, Number(deg) || 0));
    this.turret.manualOverrideTimer = 3.0;
  }

  setTurretPitchDeg(deg) {
    const clamped = Math.max(this.turret.minPitchDeg, Math.min(this.turret.maxPitchDeg, Number(deg) || 0));
    this.turret.targetPitchDeg = clamped;
    this.turret.manualOverrideTimer = 3.0;
  }

  centerTurret() {
    this.turret.targetYawDeg = 0;
    this.turret.targetPitchDeg = 0;
    this.turret.manualOverrideTimer = 2.0;
  }

  getTurretAnglesDeg() {
    return {
      yawDeg: Math.round(wrapAngle(this.turret.curYawRad) * RAD2DEG),
      pitchDeg: Math.round(this.turret.curPitchRad * RAD2DEG),
    };
  }

  setCharacterStance(stance) {
    if (!this.char.active) return;
    this.char.stance = stance;
    this.char.time = 0;
    if (stance === 'shoot') {
      this.char.burstShotsLeft = 3;
      this.char.burstPause = 0.08;
    } else {
      this.char.burstShotsLeft = 0;
    }
    if (stance !== 'patrol') {
      const groundY = this.stage.queryGroundY(this.currentSpawn.x, this.currentSpawn.z, this.currentSpawn.y);
      this.stage.actorRoot.position.set(this.currentSpawn.x, groundY, this.currentSpawn.z);
      this.stage.actorRoot.rotation.set(0, this.currentSpawn.yaw, 0);
    }
  }

  fireSingle() {
    if (!this.caps?.weapon) return false;
    if (this.weapon.cooldownTimer > 0) return false;
    this._executeShot();
    return true;
  }

  triggerBurst(count = 3) {
    if (!this.caps?.weapon) return;
    this.weapon.burstRemaining = Math.max(this.weapon.burstRemaining, count);
  }

  setAutoFire(held) {
    this.weapon.autoFireHeld = Boolean(held);
  }

  _executeShot() {
    const cfg = this.caps.weapon;
    this.weapon.cooldownTimer = cfg.cooldown ?? 0.2;

    this.stage.actorRoot.updateMatrixWorld(true);
    const muzzleOrigin = this._vA;
    const muzzleDir = this._vB;

    if (this.turret.pitchNode && (Array.isArray(cfg.muzzleLocalOffset) || cfg.type === 'cannon')) {
      const off = Array.isArray(cfg.muzzleLocalOffset) ? cfg.muzzleLocalOffset : [4.85, 0, 0];
      muzzleOrigin.set(off[0], off[1], off[2]);
      this.turret.pitchNode.localToWorld(muzzleOrigin);
      this.turret.pitchNode.getWorldQuaternion(this._qA);
      muzzleDir.copy(this._xAxis).applyQuaternion(this._qA).normalize();
    } else if (this.weapon.muzzleNode) {
      this.weapon.muzzleNode.getWorldPosition(muzzleOrigin);
      this.weapon.muzzleNode.getWorldQuaternion(this._qA);
      muzzleDir.copy(this._xAxis).applyQuaternion(this._qA).normalize();
    } else if (this.turret.pitchNode) {
      this.turret.pitchNode.getWorldPosition(muzzleOrigin);
      this.turret.pitchNode.getWorldQuaternion(this._qA);
      muzzleDir.copy(this._xAxis).applyQuaternion(this._qA).normalize();
      muzzleOrigin.addScaledVector(muzzleDir, 1.5);
    } else {
      this.stage.actorRoot.getWorldPosition(muzzleOrigin);
      muzzleOrigin.y += 1.5;
      this.stage.actorRoot.getWorldQuaternion(this._qA);
      muzzleDir.copy(this._xAxis).applyQuaternion(this._qA).normalize();
    }

    // Spawn tracer
    const tracer = this.tracers.find((t) => !t.active) || this.tracers[0];
    const speed = cfg.tracerSpeed ?? 145;
    const len = cfg.tracerLength ?? 1.8;
    tracer.active = true;
    tracer.pos.copy(muzzleOrigin);
    tracer.prevPos.copy(muzzleOrigin);
    tracer.vel.copy(muzzleDir).multiplyScalar(speed);
    tracer.life = 1.8;
    tracer.mesh.scale.set(len, cfg.type === 'cannon' ? 2.0 : 1.0, cfg.type === 'cannon' ? 2.0 : 1.0);
    tracer.mesh.position.copy(muzzleOrigin);
    this._qA.setFromUnitVectors(this._xAxis, muzzleDir);
    tracer.mesh.quaternion.copy(this._qA);
    tracer.mesh.visible = true;

    // Muzzle flash burst
    const flashScale = cfg.type === 'cannon' ? 2.8 : 0.85;
    this.muzzleFlashMesh.position.copy(muzzleOrigin);
    this.muzzleFlashMesh.quaternion.copy(this._qA);
    this.muzzleFlashMesh.scale.setScalar(flashScale);
    this.muzzleFlashMesh.visible = true;

    this.muzzleLight.position.copy(muzzleOrigin).addScaledVector(muzzleDir, 0.35);
    this.muzzleLight.intensity = cfg.type === 'cannon' ? 16 : 6;
    this.muzzleLight.visible = true;
    this.weapon.flashTimer = cfg.type === 'cannon' ? 0.09 : 0.055;

    // Recoil kick
    if (this.weapon.recoilNode) {
      this.weapon.recoilOffset = cfg.recoilDist ?? 0.1;
    }
    if (cfg.hullPitchRecoil) {
      this.weapon.hullPitchVel += cfg.hullPitchRecoil * 11;
    }

    // Smoke puffs
    const puffCount = cfg.type === 'cannon' ? 6 : 2;
    for (let i = 0; i < puffCount; i++) {
      this._spawnSmoke(muzzleOrigin, muzzleDir, cfg.type === 'cannon' ? 2.2 : 0.85);
    }

    if (this.weapon.ejectNode) {
      this._spawnBrass(this.weapon.ejectNode);
    }
  }

  _spawnSmoke(origin, dir, scale) {
    const s = this.smokes.find((p) => !p.active);
    if (!s) return;
    s.active = true;
    s.age = 0;
    s.maxAge = 0.55 + Math.random() * 0.35;
    s.mesh.position.copy(origin).addScaledVector(dir, 0.25 + Math.random() * 0.3);
    s.mesh.scale.setScalar(scale * (0.65 + Math.random() * 0.5));
    s.vel.set(
      dir.x * (2.5 + Math.random() * 2.5) + (Math.random() - 0.5) * 1.4,
      0.8 + Math.random() * 1.3,
      dir.z * (2.5 + Math.random() * 2.5) + (Math.random() - 0.5) * 1.4
    );
    s.mat.opacity = 0.42;
    s.mesh.visible = true;
  }

  _spawnBrass(ejectNode) {
    const b = this.brasses.find((p) => !p.active);
    if (!b) return;
    b.active = true;
    b.age = 0;
    b.maxAge = 1.6;
    ejectNode.getWorldPosition(b.mesh.position);
    ejectNode.getWorldQuaternion(this._qA);
    this._vC.set(-0.6 + (Math.random() - 0.5) * 0.4, 2.2 + Math.random() * 0.9, 2.4 + Math.random() * 0.9);
    this._vC.applyQuaternion(this._qA);
    b.vel.copy(this._vC);
    b.spin.set(12 + Math.random() * 10, 8 + Math.random() * 10, 14 + Math.random() * 8);
    b.mesh.visible = true;
  }

  _spawnImpactSparks(hitPoint) {
    let spawned = 0;
    for (const k of this.sparks) {
      if (k.active) continue;
      k.active = true;
      k.age = 0;
      k.maxAge = 0.28 + Math.random() * 0.26;
      k.mesh.position.copy(hitPoint);
      k.vel.set(
        (Math.random() - 0.5) * 9.0,
        2.0 + Math.random() * 5.4,
        (Math.random() - 0.5) * 9.0
      );
      k.mesh.visible = true;
      spawned += 1;
      if (spawned >= 16) break;
    }
  }

  update(dt, paused = false) {
    const step = Math.min(dt, 0.05);

    if (!paused) {
      this.elapsedSec += step;
      this._updateLocomotion(step);
      this._updateTurret(step);
      this._updateCharacter(step);
      if (this.clips.active && this.clips.mixer) {
        const sprintBoost = (this.loco.type === 'biped' && this.input.sprint && this.clips.isMovingOverride) ? 1.35 : 1.0;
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
      this._updateWeapon(step);
      this._updateVfx(step);
      this.stage.updateWorld(step, this.elapsedSec, this.stage.actorRoot.position);
    }

    // Camera ALWAYS updates so user can freely orbit around frozen actors when paused!
    this.stage.updateCamera(step, paused);
  }

  _getWorldBounds() {
    if (this.stage.activeWorld === 'utsz') {
      return { minX: -480, maxX: 480, minZ: -480, maxZ: 480 };
    }
    return { minX: -54, maxX: 102, minZ: -78, maxZ: 78 };
  }

  _updateLocomotion(dt) {
    const cfg = this.caps?.locomotion;
    if (!cfg) {
      this.loco.speed = 0;
      return;
    }

    const bounds = this._getWorldBounds();
    const prevX = this.stage.actorRoot.position.x;
    const prevY = this.stage.actorRoot.position.y;
    const prevZ = this.stage.actorRoot.position.z;

    if (cfg.type === 'tracked') {
      const throttle = (this.input.forward ? 1 : 0) - (this.input.backward ? 1 : 0);
      const steer = (this.input.left || this.input.yawLeft ? 1 : 0) - (this.input.right || this.input.yawRight ? 1 : 0);

      const targetSpeed = throttle * (cfg.maxSpeed ?? 12.5);
      const rate = throttle !== 0 ? (cfg.accel ?? 14) : 10;
      const prevSpeed = this.loco.speed;
      this.loco.speed += (targetSpeed - this.loco.speed) * Math.min(1, dt * rate * 0.35);
      if (Math.abs(this.loco.speed) < 0.02 && throttle === 0) this.loco.speed = 0;

      this.loco.yaw = wrapAngle(this.loco.yaw + steer * (cfg.turnRate ?? 1.15) * dt);
      this.stage.actorRoot.rotation.y = this.loco.yaw;

      const fwdX = Math.cos(this.loco.yaw);
      const fwdZ = -Math.sin(this.loco.yaw);
      const nx = THREE.MathUtils.clamp(prevX + fwdX * this.loco.speed * dt, bounds.minX, bounds.maxX);
      const nz = THREE.MathUtils.clamp(prevZ + fwdZ * this.loco.speed * dt, bounds.minZ, bounds.maxZ);
      const targetGroundY = this.stage.queryGroundY(nx, nz, prevY);
      const ny = prevY + (targetGroundY - prevY) * Math.min(1, dt * 16);
      this.stage.actorRoot.position.set(nx, ny, nz);

      // Align tank hull pitch & roll to terrain slope (12 deg ramps + 106m Lianhuashan!)
      this.stage.queryGroundNormal(nx, nz, ny, this._vN);
      const rightX = Math.sin(this.loco.yaw);
      const rightZ = Math.cos(this.loco.yaw);
      const fwdSlope = -(this._vN.x * fwdX + this._vN.z * fwdZ);
      const sideSlope = -(this._vN.x * rightX + this._vN.z * rightZ);
      const targetSlopePitch = THREE.MathUtils.clamp(Math.asin(THREE.MathUtils.clamp(fwdSlope, -0.5, 0.5)), -0.45, 0.45);
      const targetSlopeRoll = THREE.MathUtils.clamp(Math.asin(THREE.MathUtils.clamp(sideSlope, -0.5, 0.5)), -0.35, 0.35);
      this.loco.slopePitch += (targetSlopePitch - this.loco.slopePitch) * Math.min(1, dt * 9);
      this.loco.slopeRoll += (targetSlopeRoll - this.loco.slopeRoll) * Math.min(1, dt * 9);

      // Subtle suspension pitch on accel/braking + cannon recoil
      const accel = (this.loco.speed - prevSpeed) / Math.max(dt, 0.001);
      const targetPitch = THREE.MathUtils.clamp(accel * 0.0022, -0.028, 0.028);
      this.loco.accelPitch += (targetPitch - this.loco.accelPitch) * Math.min(1, dt * 8);

      this.weapon.hullPitchVel += (-38 * this.weapon.hullPitchKick - 8 * this.weapon.hullPitchVel) * dt;
      this.weapon.hullPitchKick += this.weapon.hullPitchVel * dt;

      if (this.modelRoot) {
        this.modelRoot.rotation.z = this.loco.slopePitch + this.loco.accelPitch + this.weapon.hullPitchKick;
        this.modelRoot.rotation.x = this.loco.slopeRoll;
      }
    } else if (cfg.type === 'uav') {
      this.loco.rotors.forEach((rotor, idx) => {
        const dir = idx % 2 === 0 ? 1 : -1;
        rotor.rotation.y += dir * 28.0 * dt;
      });

      const fwdIn = (this.input.forward ? 1 : 0) - (this.input.backward ? 1 : 0);
      const strafeIn = (this.input.right ? 1 : 0) - (this.input.left ? 1 : 0);
      const yawIn = (this.input.yawLeft ? 1 : 0) - (this.input.yawRight ? 1 : 0);
      const altIn = (this.input.up ? 1 : 0) - (this.input.down ? 1 : 0);

      this.loco.yaw = wrapAngle(this.loco.yaw + yawIn * (cfg.turnRate ?? 1.55) * dt);
      this.stage.actorRoot.rotation.y = this.loco.yaw;

      const cosY = Math.cos(this.loco.yaw);
      const sinY = Math.sin(this.loco.yaw);
      const maxSpd = cfg.maxSpeed ?? 14;
      const targetVx = (cosY * fwdIn + sinY * strafeIn) * maxSpd;
      const targetVz = (-sinY * fwdIn + cosY * strafeIn) * maxSpd;
      const targetVy = altIn * (cfg.climbSpeed ?? 5);

      const damp = Math.min(1, dt * 4.5);
      this.loco.vel.x += (targetVx - this.loco.vel.x) * damp;
      this.loco.vel.z += (targetVz - this.loco.vel.z) * damp;
      this.loco.vel.y += (targetVy - this.loco.vel.y) * Math.min(1, dt * 6);

      const nx = THREE.MathUtils.clamp(prevX + this.loco.vel.x * dt, bounds.minX, bounds.maxX);
      const nz = THREE.MathUtils.clamp(prevZ + this.loco.vel.z * dt, bounds.minZ, bounds.maxZ);
      const minAlt = this.stage.queryGroundY(nx, nz, prevY) + 0.85;
      const ny = THREE.MathUtils.clamp(prevY + this.loco.vel.y * dt, minAlt, minAlt + 120);
      this.loco.altitude = ny;
      this.loco.speed = this.loco.vel.length();

      const hoverBob = Math.sin(this.elapsedSec * 3.2) * 0.035;
      this.stage.actorRoot.position.set(nx, ny, nz);
      if (this.modelRoot) {
        const targetPitch = -fwdIn * 0.14;
        const targetRoll = strafeIn * 0.14;
        this.loco.bankPitch += (targetPitch - this.loco.bankPitch) * Math.min(1, dt * 5);
        this.loco.bankRoll += (targetRoll - this.loco.bankRoll) * Math.min(1, dt * 5);
        this.modelRoot.position.y = hoverBob;
        this.modelRoot.rotation.z = this.loco.bankPitch;
        this.modelRoot.rotation.x = this.loco.bankRoll;
      }
    } else if (cfg.type === 'biped') {
      // Camera-relative WASD running + sprint + melee micro-lunge + parabolic jump physics!
      this.stage.cameraRig.getForwardXZ(this._vA);
      this.stage.cameraRig.getRightXZ(this._vB);

      const fwdIn = (this.input.forward ? 1 : 0) - (this.input.backward ? 1 : 0);
      const rightIn = (this.input.right ? 1 : 0) - (this.input.left ? 1 : 0);

      this._vC.set(0, 0, 0)
        .addScaledVector(this._vA, fwdIn)
        .addScaledVector(this._vB, rightIn);

      const hasMoveInput = this._vC.lengthSq() > 0.001;
      const baseMax = cfg.maxSpeed ?? 5.2;
      const sprintMult = this.input.sprint ? 1.5 : 1.0;

      if (hasMoveInput) {
        this._vC.normalize();
        const targetYaw = Math.atan2(-this._vC.z, this._vC.x);
        const diff = wrapAngle(targetYaw - this.loco.yaw);
        this.loco.yaw = wrapAngle(this.loco.yaw + diff * Math.min(1, dt * 11));
        this.loco.vel.x += (this._vC.x * baseMax * sprintMult - this.loco.vel.x) * Math.min(1, dt * 12);
        this.loco.vel.z += (this._vC.z * baseMax * sprintMult - this.loco.vel.z) * Math.min(1, dt * 12);
      } else {
        const stopDamp = Math.exp(-12 * dt);
        this.loco.vel.x *= stopDamp;
        this.loco.vel.z *= stopDamp;
        if (Math.hypot(this.loco.vel.x, this.loco.vel.z) < 0.04) {
          this.loco.vel.x = 0;
          this.loco.vel.z = 0;
        }
      }

      // Apply forward micro-lunge during melee combo
      let lungeVx = 0;
      let lungeVz = 0;
      if (this.clips.lungeTimer > 0) {
        this.clips.lungeTimer = Math.max(0, this.clips.lungeTimer - dt);
        const k = this.clips.lungeTimer / 0.18;
        lungeVx = Math.cos(this.loco.yaw) * this.clips.lungeSpeed * k;
        lungeVz = -Math.sin(this.loco.yaw) * this.clips.lungeSpeed * k;
      }

      this.stage.actorRoot.rotation.y = this.loco.yaw;
      const nx = THREE.MathUtils.clamp(prevX + (this.loco.vel.x + lungeVx) * dt, bounds.minX, bounds.maxX);
      const nz = THREE.MathUtils.clamp(prevZ + (this.loco.vel.z + lungeVz) * dt, bounds.minZ, bounds.maxZ);

      // Parabolic jump & gravity physics against queryGroundY
      const groundY = this.stage.queryGroundY(nx, nz, prevY);
      let ny = prevY;
      if (!this.loco.grounded || prevY > groundY + 0.06) {
        this.loco.grounded = false;
        this.loco.velY -= GRAVITY * dt;
        ny = prevY + this.loco.velY * dt;
        if (ny <= groundY && this.loco.velY <= 0) {
          ny = groundY;
          this.loco.velY = 0;
          this.loco.grounded = true;
        }
      } else {
        ny = groundY;
        this.loco.velY = 0;
        this.loco.grounded = true;
      }

      this.stage.actorRoot.position.set(nx, ny, nz);
      this.loco.speed = Math.hypot(this.loco.vel.x, this.loco.vel.z);

      // Animation state machine: Airborne (Jump) > Moving (Run) > User Selected Clip
      if (this.clips.active) {
        const moveClip = this.caps?.character?.moveClip;
        const jumpClip = this.caps?.character?.jumpClip;
        if (!this.loco.grounded) {
          if (jumpClip && this.clips.actions.has(jumpClip) && this.clips.activeClip !== jumpClip) {
            this.clips.isAirborneOverride = true;
            this.setCharacterAction(jumpClip, { restart: true, asUserSelection: false });
          }
        } else {
          if (this.clips.isAirborneOverride) {
            this.clips.isAirborneOverride = false;
            const resume = (hasMoveInput && moveClip && this.clips.actions.has(moveClip))
              ? moveClip
              : (this.clips.selectedClip || this.caps?.character?.defaultClip);
            if (resume && this.clips.actions.has(resume)) {
              this.clips.isMovingOverride = resume === moveClip && hasMoveInput;
              this.setCharacterAction(resume, { asUserSelection: false });
            }
          } else if (moveClip && this.clips.actions.has(moveClip)) {
            const moving = hasMoveInput || this.loco.speed > 0.45;
            if (moving && !this.clips.isMovingOverride && this.clips.strikeFlashTimer <= 0) {
              this.clips.isMovingOverride = true;
              this.setCharacterAction(moveClip, { asUserSelection: false });
            } else if (!moving && this.clips.isMovingOverride) {
              this.clips.isMovingOverride = false;
              const restore = this.clips.selectedClip || this.caps?.character?.defaultClip;
              if (restore && this.clips.actions.has(restore)) {
                this.setCharacterAction(restore, { asUserSelection: false });
              }
            }
          }
        }
      }
    }
  }

  _updateTurret(dt) {
    if (!this.turret.yawNode && !this.turret.pitchNode) return;

    const minPRad = this.turret.minPitchDeg * DEG2RAD;
    const maxPRad = this.turret.maxPitchDeg * DEG2RAD;

    // Keyboard turret override (J/L yaw, I/K pitch)
    const kYaw = (this.input.turretLeft ? 1 : 0) - (this.input.turretRight ? 1 : 0);
    const kPitch = (this.input.turretUp ? 1 : 0) - (this.input.turretDown ? 1 : 0);
    if (kYaw !== 0 || kPitch !== 0) {
      this.turret.manualOverrideTimer = 2.5;
      this.turret.targetYawDeg = wrapAngle((this.turret.curYawRad + kYaw * 1.6 * dt)) * RAD2DEG;
      const nextP = THREE.MathUtils.clamp(this.turret.curPitchRad + kPitch * 1.1 * dt, minPRad, maxPRad);
      this.turret.targetPitchDeg = nextP * RAD2DEG;
    }

    let desiredYawRad;
    let desiredPitchRad;

    if (this.turret.manualOverrideTimer > 0) {
      this.turret.manualOverrideTimer = Math.max(0, this.turret.manualOverrideTimer - dt);
      desiredYawRad = this.turret.targetYawDeg * DEG2RAD;
      desiredPitchRad = THREE.MathUtils.clamp(this.turret.targetPitchDeg * DEG2RAD, minPRad, maxPRad);
    } else {
      // Real-time mouse-guided hull-stabilized turret servo!
      // Subtract hull yaw so turning hull with A/D keeps turret locked on world camera azimuth!
      desiredYawRad = wrapAngle(this.stage.cameraRig.yaw - this.loco.yaw);
      desiredPitchRad = THREE.MathUtils.clamp(this.stage.cameraRig.pitch, minPRad, maxPRad);
    }

    // Smooth rate-limited servo: ~1.8 rad/s yaw, ~1.2 rad/s elevation
    const yawDiff = wrapAngle(desiredYawRad - this.turret.curYawRad);
    const maxYawStep = 1.85 * dt;
    this.turret.curYawRad = wrapAngle(
      this.turret.curYawRad + THREE.MathUtils.clamp(yawDiff, -maxYawStep, maxYawStep)
    );

    const pitchDiff = desiredPitchRad - this.turret.curPitchRad;
    const maxPitchStep = 1.25 * dt;
    this.turret.curPitchRad = THREE.MathUtils.clamp(
      this.turret.curPitchRad + THREE.MathUtils.clamp(pitchDiff, -maxPitchStep, maxPitchStep),
      minPRad,
      maxPRad
    );

    if (this.turret.yawNode) {
      this.turret.yawNode.rotation.y = this.turret.yawBase + this.turret.curYawRad;
    }
    if (this.turret.pitchNode) {
      this.turret.pitchNode.rotation[this.turret.pitchAxis] =
        this.turret.pitchBase + this.turret.curPitchRad;
    }
  }

  _updateCharacter(dt) {
    if (!this.char.active) return;
    this.char.time += dt;
    const t = this.char.time;
    const n = this.char.nodes;
    const r = this.char.rest;
    const lerp = Math.min(1, dt * 10);

    const smoothRot = (name, rx, ry, rz) => {
      const node = n[name];
      const base = r[name];
      if (!node || !base) return;
      node.rotation.x += (base.rot.x + rx - node.rotation.x) * lerp;
      node.rotation.y += (base.rot.y + ry - node.rotation.y) * lerp;
      node.rotation.z += (base.rot.z + rz - node.rotation.z) * lerp;
    };
    const smoothPos = (name, px, py, pz) => {
      const node = n[name];
      const base = r[name];
      if (!node || !base) return;
      node.position.x += (base.pos.x + px - node.position.x) * lerp;
      node.position.y += (base.pos.y + py - node.position.y) * lerp;
      node.position.z += (base.pos.z + pz - node.position.z) * lerp;
    };

    const stance = this.char.stance;
    if (stance === 'idle') {
      const breath = Math.sin(t * 2.2);
      smoothPos('CMD_Pelvis', 0, breath * 0.015, 0);
      smoothRot('CMD_Pelvis', 0, 0, 0);
      smoothRot('CMD_Torso', 0, Math.sin(t * 0.7) * 0.06, breath * 0.02);
      smoothRot('CMD_Head', 0, Math.sin(t * 0.9) * 0.16, 0);
      smoothRot('CMD_ArmR', 0, 0, -0.05 + breath * 0.02);
      smoothRot('CMD_ArmL', 0, 0, 0.05);
      smoothRot('CMD_LegL_Upper', 0, 0, 0);
      smoothRot('CMD_LegL_Lower', 0, 0, 0);
      smoothRot('CMD_LegR_Upper', 0, 0, 0);
      smoothRot('CMD_LegR_Lower', 0, 0, 0);
      this.loco.speed = 0;
    } else if (stance === 'patrol') {
      this.char.patrolAngle += dt * 0.65;
      const radius = 3.2;
      const px = this.currentSpawn.x + Math.cos(this.char.patrolAngle) * radius - radius;
      const pz = this.currentSpawn.z + Math.sin(this.char.patrolAngle) * radius;
      const py = this.stage.queryGroundY(px, pz, this.stage.actorRoot.position.y);
      this.stage.actorRoot.position.set(px, py, pz);
      this.stage.actorRoot.rotation.y = -this.char.patrolAngle - Math.PI * 0.5;
      this.loco.speed = radius * 0.65;

      const stride = Math.sin(t * 5.8);
      const liftL = Math.max(0, -Math.cos(t * 5.8));
      const liftR = Math.max(0, Math.cos(t * 5.8));
      smoothPos('CMD_Pelvis', 0, Math.abs(stride) * 0.035, 0);
      smoothRot('CMD_Pelvis', 0, 0, -0.04);
      smoothRot('CMD_Torso', 0, stride * 0.12, -0.05);
      smoothRot('CMD_Head', 0, -stride * 0.08, 0);
      smoothRot('CMD_LegL_Upper', 0, 0, stride * 0.42);
      smoothRot('CMD_LegL_Lower', 0, 0, -liftL * 0.55);
      smoothRot('CMD_LegR_Upper', 0, 0, -stride * 0.42);
      smoothRot('CMD_LegR_Lower', 0, 0, -liftR * 0.55);
      smoothRot('CMD_ArmL', 0, 0, -stride * 0.35);
      smoothRot('CMD_ArmR', 0, 0, 0.12);
    } else if (stance === 'aim' || stance === 'shoot') {
      this.loco.speed = 0;
      const kick = this.weapon.flashTimer > 0 ? 0.07 : 0;
      smoothPos('CMD_Pelvis', 0, -0.06, 0);
      smoothRot('CMD_Pelvis', 0, -0.18, 0);
      smoothRot('CMD_Torso', 0, 0.18, -0.08 + kick * 0.5);
      smoothRot('CMD_Head', 0, 0.0, 0.04);
      smoothRot('CMD_ArmR', 0, 0.05, 0.14 + kick);
      smoothRot('CMD_ArmL', 0, -0.22, 0.28 + kick * 0.6);
      smoothRot('CMD_LegL_Upper', 0, 0, 0.22);
      smoothRot('CMD_LegL_Lower', 0, 0, -0.22);
      smoothRot('CMD_LegR_Upper', 0, 0, -0.26);
      smoothRot('CMD_LegR_Lower', 0, 0, -0.18);

      if (stance === 'shoot') {
        this.char.burstPause -= dt;
        if (this.char.burstPause <= 0) {
          if (this.char.burstShotsLeft > 0) {
            if (this.fireSingle()) {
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
      smoothPos('CMD_Pelvis', -0.2, -0.78, 0);
      smoothRot('CMD_Pelvis', 0, 0.15, Math.PI * 0.48);
      smoothRot('CMD_Torso', 0, 0, 0.15);
      smoothRot('CMD_Head', 0, 0.25, -0.12);
      smoothRot('CMD_ArmL', 0.3, 0, 0.45);
      smoothRot('CMD_ArmR', -0.25, 0, -0.35);
      smoothRot('CMD_LegL_Upper', 0, 0, 0.18);
      smoothRot('CMD_LegL_Lower', 0, 0, -0.32);
      smoothRot('CMD_LegR_Upper', 0, 0, -0.12);
      smoothRot('CMD_LegR_Lower', 0, 0, -0.22);
    }
  }

  _updateWeapon(dt) {
    if (this.weapon.cooldownTimer > 0) {
      this.weapon.cooldownTimer = Math.max(0, this.weapon.cooldownTimer - dt);
    }

    if ((this.weapon.autoFireHeld || this.weapon.burstRemaining > 0) && this.weapon.cooldownTimer <= 0) {
      if (this.fireSingle() && this.weapon.burstRemaining > 0) {
        this.weapon.burstRemaining -= 1;
      }
    }

    if (this.weapon.flashTimer > 0) {
      this.weapon.flashTimer = Math.max(0, this.weapon.flashTimer - dt);
      if (this.weapon.flashTimer <= 0) {
        this.muzzleFlashMesh.visible = false;
        this.muzzleLight.visible = false;
      }
    }

    if (this.weapon.recoilNode && this.weapon.recoilOffset > 0.0005) {
      this.weapon.recoilOffset *= Math.exp(-dt * 12);
      this.weapon.recoilNode.position.set(
        this.weapon.recoilBasePos.x - this.weapon.recoilOffset,
        this.weapon.recoilBasePos.y,
        this.weapon.recoilBasePos.z
      );
    } else if (this.weapon.recoilNode && this.weapon.recoilOffset > 0) {
      this.weapon.recoilOffset = 0;
      this.weapon.recoilNode.position.copy(this.weapon.recoilBasePos);
    }
  }

  _updateVfx(dt) {
    for (const tr of this.tracers) {
      if (!tr.active) continue;
      tr.prevPos.copy(tr.pos);
      tr.pos.addScaledVector(tr.vel, dt);
      tr.mesh.position.copy(tr.pos);
      tr.life -= dt;

      const hit = this.stage.checkCombatHit(tr.prevPos, tr.pos);
      if (hit) {
        this._spawnImpactSparks(hit.hitPoint);
        tr.active = false;
        tr.mesh.visible = false;
        continue;
      }

      const groundY = this.stage.queryGroundY(tr.pos.x, tr.pos.z, tr.pos.y);
      if (tr.life <= 0 || tr.pos.y <= groundY + 0.02 || tr.pos.distanceTo(this.stage.actorRoot.position) > 360) {
        if (tr.pos.y <= groundY + 0.04) {
          this._spawnImpactSparks(tr.pos);
        }
        tr.active = false;
        tr.mesh.visible = false;
      }
    }

    for (const s of this.smokes) {
      if (!s.active) continue;
      s.age += dt;
      if (s.age >= s.maxAge) {
        s.active = false;
        s.mesh.visible = false;
        continue;
      }
      const k = s.age / s.maxAge;
      s.mesh.position.addScaledVector(s.vel, dt);
      s.vel.multiplyScalar(Math.exp(-dt * 2.2));
      s.mesh.scale.addScalar(dt * 1.4);
      s.mat.opacity = 0.42 * (1 - k);
    }

    for (const b of this.brasses) {
      if (!b.active) continue;
      b.age += dt;
      if (b.age >= b.maxAge) {
        b.active = false;
        b.mesh.visible = false;
        continue;
      }
      b.vel.y -= 9.8 * dt;
      b.mesh.position.addScaledVector(b.vel, dt);
      b.mesh.rotation.x += b.spin.x * dt;
      b.mesh.rotation.y += b.spin.y * dt;
      b.mesh.rotation.z += b.spin.z * dt;
      const gY = this.stage.queryGroundY(b.mesh.position.x, b.mesh.position.z, b.mesh.position.y);
      if (b.mesh.position.y < gY + 0.025) {
        b.mesh.position.y = gY + 0.025;
        b.vel.y = Math.abs(b.vel.y) * 0.35;
        b.vel.x *= 0.65;
        b.vel.z *= 0.65;
        b.spin.multiplyScalar(0.5);
      }
    }

    for (const k of this.sparks) {
      if (!k.active) continue;
      k.age += dt;
      if (k.age >= k.maxAge) {
        k.active = false;
        k.mesh.visible = false;
        continue;
      }
      k.vel.y -= 14.0 * dt;
      k.mesh.position.addScaledVector(k.vel, dt);
      if (k.vel.lengthSq() > 0.01) {
        this._vC.copy(k.vel).normalize();
        this._qA.setFromUnitVectors(this._xAxis, this._vC);
        k.mesh.quaternion.copy(this._qA);
      }
    }
  }

  getSpeedMetersPerSec() {
    return Math.abs(this.loco.speed || 0);
  }

  getStatusSummary(paused) {
    if (paused) return { text: '已冻结', mode: 'paused' };
    if (this.weapon.flashTimer > 0 || this.weapon.autoFireHeld || this.weapon.burstRemaining > 0) {
      return { text: '开火中', mode: 'firing' };
    }
    if (this.clips.active) {
      const label = this.clips.clipLabels[this.clips.activeClip] || this.clips.activeClip || '演练中';
      if (this.clips.strikeFlashTimer > 0) {
        return { text: `出招 · ${label}`, mode: 'firing' };
      }
      if (!this.loco.grounded) {
        return { text: '腾空跳跃', mode: 'ready' };
      }
      return { text: label, mode: 'ready' };
    }
    if (this.char.active) {
      const map = {
        idle: '待机',
        patrol: '巡逻中',
        aim: '瞄准就绪',
        shoot: '三连发射击',
        collapsed: '已倒地',
      };
      return { text: map[this.char.stance] || '演练中', mode: 'ready' };
    }
    if (Math.abs(this.loco.speed) > 0.25) {
      return { text: this.loco.type === 'uav' ? '飞行中' : '行驶中', mode: 'ready' };
    }
    return { text: '就绪', mode: 'ready' };
  }
}
