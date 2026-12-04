/**
 * Viz3D Playtest Microkernel Host
 * Zero concrete asset or legacy controller imports:
 * - Loads read-only asset & world registries via `@viz3d/kit-registry`
 * - Dynamically mounts any `IWorldMount` world from `./worlds/registry.json`
 * - Dynamically imports per-asset `IPlaytestActor` modules (`asset.entries.playtest`),
 *   falling back cleanly to `createDefaultPlaytestActor` for static assets
 * - Drives unified Three.js renderer, `GTACameraRig`, shared `WeaponVfxSystem`,
 *   keyboard/mouse input state, dynamic action dock, and telemetry HUD
 */
import * as THREE from 'three';
import { mountWorldPhysics } from './world_physics.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import {
  fetchRegistry,
  fetchWorldsRegistry,
  loadActorModule,
  createDefaultPlaytestActor,
  disposeObject3D,
  resolveAssetUrl,
} from '@viz3d/kit-registry';
import { GTACameraRig } from '@viz3d/kit-camera-gta';
import { WeaponVfxSystem } from '@viz3d/kit-turret-weapon';
import { createKeybindHelpModal } from '@viz3d/kit-input-map';
import { createWorldHubModal, isMountableWorldEntry } from '../gallery/world_hub_modal.js';
import { createWorldEnvHud } from './world_env_hud.js';
import { createSoulExplorer } from './soul_explorer.js';

// ---------------------------------------------------------------------------
// Generic Lighting & Camera Labels (World/Asset Agnostic)
// ---------------------------------------------------------------------------

const LIGHTING_PRESETS = Object.freeze({
  studio: {
    bg: 0x000000,
    fogColor: 0x000000,
    fogNear: 115,
    fogFar: 280,
    exposure: 1.06,
    envIntensity: 0.85,
    hemiSky: 0xe7e9ea,
    hemiGround: 0x16181c,
    hemiIntensity: 0.72,
    keyColor: 0xffffff,
    keyIntensity: 2.25,
    keyPos: [26, 36, 24],
    fillColor: 0xdbeafe,
    fillIntensity: 0.78,
    fillPos: [-18, 12, 16],
    rimColor: 0x1d9bf0,
    rimIntensity: 0.95,
    rimPos: [-12, 14, -22],
  },
  night: {
    bg: 0x000000,
    fogColor: 0x000000,
    fogNear: 85,
    fogFar: 220,
    exposure: 0.98,
    envIntensity: 0.34,
    hemiSky: 0x2f3336,
    hemiGround: 0x000000,
    hemiIntensity: 0.36,
    keyColor: 0xe7e9ea,
    keyIntensity: 0.85,
    keyPos: [18, 22, 16],
    fillColor: 0x16181c,
    fillIntensity: 0.45,
    fillPos: [-16, 8, 12],
    rimColor: 0x1d9bf0,
    rimIntensity: 2.5,
    rimPos: [-14, 16, -20],
  },
  day: {
    bg: 0x87b5d8,
    fogColor: 0x9ec4e0,
    fogNear: 240,
    fogFar: 1350,
    exposure: 1.12,
    envIntensity: 0.95,
    hemiSky: 0xdbeafe,
    hemiGround: 0x3b483d,
    hemiIntensity: 0.95,
    keyColor: 0xfff5e0,
    keyIntensity: 2.6,
    keyPos: [80, 110, 65],
    fillColor: 0x93c5fd,
    fillIntensity: 0.72,
    fillPos: [-40, 24, -30],
    rimColor: 0xe0f2fe,
    rimIntensity: 0.55,
    rimPos: [0, 30, -60],
  },
});

const CAMERA_MODE_LABELS = Object.freeze({
  chase: '追尾',
  gunner: '1P 光学',
  interior: '内构特写',
});

const CAMERA_MODE_TOASTS = Object.freeze({
  chase: '视角：GTA 追尾（360° 自由环视 · 移动自动回正）',
  gunner: '视角：1P 光学瞄准（滚轮缩放 22°~46°）',
  interior: '视角：特写检视（拖动环绕 · 滚轮缩放）',
});

// ---------------------------------------------------------------------------
// DOM References
// ---------------------------------------------------------------------------

const dom = {
  viewport: document.getElementById('pt-viewport'),
  backLink: document.getElementById('pt-back-link'),
  assetName: document.getElementById('pt-asset-name'),
  capBadges: document.getElementById('pt-cap-badges'),
  worldSwitch: document.getElementById('pt-world-switch'),
  worldNameSub: document.getElementById('pt-world-name-sub'),
  assetSelect: document.getElementById('pt-asset-select'),
  chipHits: document.getElementById('pt-chip-hits'),
  chipSpeed: document.getElementById('pt-chip-speed'),
  chipState: document.getElementById('pt-chip-state'),
  stateText: document.getElementById('pt-state-text'),
  crosshair: document.getElementById('pt-crosshair'),
  gunnerReticle: document.getElementById('pt-gunner-reticle'),
  reticleZoom: document.getElementById('pt-reticle-zoom'),
  reticleStatus: document.getElementById('pt-reticle-status'),
  keyHint: document.getElementById('pt-key-hint'),
  loading: document.getElementById('pt-loading'),
  loadingText: document.getElementById('pt-loading-text'),
  toast: document.getElementById('pt-toast'),
  popover: document.getElementById('pt-popover'),
  secTurret: document.getElementById('sec-turret'),
  btnTurretCenter: document.getElementById('btn-turret-center'),
  sliderYaw: document.getElementById('slider-yaw'),
  valYaw: document.getElementById('val-yaw'),
  sliderPitch: document.getElementById('slider-pitch'),
  valPitch: document.getElementById('val-pitch'),
  secCharacter: document.getElementById('sec-character'),
  charSecTitle: document.getElementById('char-sec-title'),
  charStanceLabel: document.getElementById('char-stance-label'),
  charStancePills: document.getElementById('char-stance-pills'),
  animSpeedRow: document.getElementById('anim-speed-row'),
  sliderAnimSpeed: document.getElementById('slider-anim-speed'),
  valAnimSpeed: document.getElementById('val-anim-speed'),
  btnAltUp: document.getElementById('btn-alt-up'),
  btnAltDown: document.getElementById('btn-alt-down'),
  btnResetPos: document.getElementById('btn-reset-pos'),
  locomotionHints: document.getElementById('locomotion-hints'),
  lightingPills: document.getElementById('lighting-pills'),
  reloadWrap: document.getElementById('pt-reload-wrap'),
  reloadLabel: document.getElementById('pt-reload-label'),
  reloadFill: document.getElementById('pt-reload-fill'),
  actorActions: document.getElementById('pt-actor-actions'),
  btnCamMode: document.getElementById('btn-cam-mode'),
  btnTogglePause: document.getElementById('btn-toggle-pause'),
  btnResetTargets: document.getElementById('btn-reset-targets'),
  btnPointerLock: document.getElementById('btn-pointer-lock'),
  btnTogglePopover: document.getElementById('btn-toggle-popover'),
  btnSoulMode: document.getElementById('btn-soul-mode'),
  btnFullscreenLock: document.getElementById('btn-fullscreen-lock'),
  btnKeybindHelp: document.getElementById('btn-keybind-help'),
};

// ---------------------------------------------------------------------------
// Zero-GC Shared Input State
// ---------------------------------------------------------------------------

const inputState = {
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
  jump: false,
  fire: false,
  reset: false,
};

// ---------------------------------------------------------------------------
// Core Three.js Stage + Lighting + Camera Rig + Shared Weapon VFX Pool
// ---------------------------------------------------------------------------

const scene = new THREE.Scene();
scene.background = new THREE.Color(0x000000);
scene.fog = new THREE.Fog(0x000000, 115, 280);

const initW = dom.viewport.clientWidth || window.innerWidth;
const initH = dom.viewport.clientHeight || window.innerHeight;
const camera = new THREE.PerspectiveCamera(52, initW / initH, 0.1, 2400);
camera.position.set(-9, 4.5, 0);

const renderer = new THREE.WebGLRenderer({
  antialias: true,
  powerPreference: 'high-performance',
});
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
renderer.setSize(initW, initH);
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.06;
dom.viewport.appendChild(renderer.domElement);

const pmrem = new THREE.PMREMGenerator(renderer);
const envRT = pmrem.fromScene(new RoomEnvironment(), 0.04);
scene.environment = envRT.texture;
scene.environmentIntensity = 0.85;

// Studio / outdoor three-point light rig
const hemiLight = new THREE.HemisphereLight(0xe7e9ea, 0x16181c, 0.72);
scene.add(hemiLight);

const keyLight = new THREE.DirectionalLight(0xffffff, 2.25);
keyLight.position.set(26, 36, 24);
keyLight.castShadow = true;
keyLight.shadow.mapSize.set(2048, 2048);
keyLight.shadow.camera.near = 2;
keyLight.shadow.camera.far = 260;
const shadowExt = 52;
keyLight.shadow.camera.left = -shadowExt;
keyLight.shadow.camera.right = shadowExt;
keyLight.shadow.camera.top = shadowExt;
keyLight.shadow.camera.bottom = -shadowExt;
keyLight.shadow.bias = -0.0005;
keyLight.shadow.normalBias = 0.025;
scene.add(keyLight);

const fillLight = new THREE.DirectionalLight(0xdbeafe, 0.78);
fillLight.position.set(-18, 12, 16);
scene.add(fillLight);

const rimLight = new THREE.DirectionalLight(0x1d9bf0, 0.95);
rimLight.position.set(-12, 14, -22);
scene.add(rimLight);

const actorRoot = new THREE.Group();
actorRoot.name = '__Viz3D_PlaytestActorRoot';
scene.add(actorRoot);

const gltfLoader = new GLTFLoader();

const cameraRig = new GTACameraRig(camera, renderer.domElement, {
  onPointerLockChange(locked) {
    dom.btnPointerLock.classList.toggle('active', locked);
    dom.btnPointerLock.textContent = locked ? '已锁定 (Esc)' : '指针锁 (M)';
    if (locked) {
      setPopoverOpen(false);
      showToast('指针已锁定 · 移动鼠标自由环视，Esc 退出');
    }
  },
  onModeChange(mode) {
    syncCameraModeUi(mode);
    activeActor?.onCameraModeChange?.(mode);
    renderActorActionButtons();
    showToast(CAMERA_MODE_TOASTS[mode] || `视角切换：${CAMERA_MODE_LABELS[mode] || mode}`);
  },
});

const weaponSystem = new WeaponVfxSystem(scene, {
  onHit(evt) {
    if (evt && !evt.isGround && (evt.type === 'apfsds' || evt.type === 'he155')) {
      cameraRig.addShake(evt.type === 'he155' ? 0.34 : 0.24);
    }
    syncTargetHud();
  },
});

// ---------------------------------------------------------------------------
// Host Runtime State
// ---------------------------------------------------------------------------

let assetRegistry = null;
let worldsRegistry = null;
let activeWorldEntry = null;
let activeWorldBridge = null;
let currentAsset = null;
let activeActor = null;
let currentSpawn = { x: 0, y: 0, z: 0, yaw: 0 };

let elapsedSec = 0;
let paused = false;
let popoverOpen = false;
let toastTimer = null;
let loadToken = 0;
let worldSwitching = false;
let sliderDragging = false;
let lastTargetToastKey = '';

const _scratchPos = new THREE.Vector3();
const _scratchDir = new THREE.Vector3();
const _scratchColPos = { x: 0, y: 0, z: 0 };
const _scratchColOut = { x: 0, z: 0, collided: false };
const _scratchNormal = new THREE.Vector3(0, 1, 0);

const FULLSCREEN_LOCK_KEYS = [
  'KeyW', 'KeyA', 'KeyS', 'KeyD', 'ControlLeft', 'ControlRight',
  'KeyR', 'KeyT', 'KeyF', 'KeyG', 'KeyH', 'Space',
];

function resolveActiveInputRole() {
  if (soulExplorer.isActive()) return 'soul';
  const kind = String(activeActor?.actorKind || currentAsset?.category || '').toLowerCase();
  if (kind.includes('air') || kind.includes('uav') || kind.includes('heli') || kind.includes('flight')) return 'air';
  if (kind.includes('vehicle') || kind.includes('ground') || kind.includes('track') || kind.includes('wheel')) return 'ground';
  return 'biped';
}

const keybindHelpModal = createKeybindHelpModal({
  getActiveRole: resolveActiveInputRole,
  onToggle(open) { dom.btnKeybindHelp?.classList.toggle('active', open); },
});

const worldEnvHud = createWorldEnvHud({
  renderer,
  scene,
  camera,
  getWorldBridge: () => activeWorldBridge,
  getRawWorld: () => activeWorldBridge?.raw || null,
  onToast: showToast,
});

const soulExplorer = createSoulExplorer({
  scene,
  camera,
  domElement: renderer.domElement,
  getActorRoot: () => actorRoot,
  getWorldBridge: () => activeWorldBridge,
  onToast: showToast,
  onModeChange(isSoul) {
    dom.btnSoulMode?.classList.toggle('active', isSoul);
    if (isSoul) {
      for (const k of Object.keys(inputState)) inputState[k] = false;
    }
  },
  onSummon(pose) {
    if (typeof activeActor?.placeAtSpawn === 'function') activeActor.placeAtSpawn(pose);
    else actorRoot.position.set(pose.x, pose.y, pose.z);
    cameraRig.snapTo(actorRoot.position, (x, z, y) => activeWorldBridge?.queryGround(x, z, y) ?? 0);
  },
});

async function toggleFullscreenLock() {
  if (!document.fullscreenElement) {
    try { await document.documentElement.requestFullscreen(); }
    catch { showToast('浏览器拒绝了全屏请求'); }
  } else {
    try { await document.exitFullscreen(); } catch {}
  }
}

// ---------------------------------------------------------------------------
// Built-in Fallback World & Universal `IWorldMount` Bridge
// ---------------------------------------------------------------------------

function createFallbackGroundWorld() {
  let group = null;
  return {
    id: 'fallback-ground',
    name: '基础平地',
    async load({ scene: targetScene }) {
      group = new THREE.Group();
      group.name = '__Viz3D_FallbackWorld';
      const plane = new THREE.Mesh(
        new THREE.PlaneGeometry(240, 240),
        new THREE.MeshStandardMaterial({ color: 0x111419, roughness: 0.92, metalness: 0.05 })
      );
      plane.rotation.x = -Math.PI / 2;
      plane.receiveShadow = true;
      group.add(plane);
      const grid = new THREE.GridHelper(200, 50, 0x1d9bf0, 0x222831);
      grid.position.y = 0.01;
      group.add(grid);
      targetScene.add(group);
      return {
        spawnPoint: { x: 0, y: 0, z: 0, yaw: 0 },
        bounds: { minX: -95, maxX: 95, minZ: -95, maxZ: 95 },
      };
    },
    queryGround() {
      return 0;
    },
    queryCollision(pos) {
      return { x: pos.x, y: pos.y, z: pos.z, hit: false };
    },
    queryHit() {
      return null;
    },
    getSpawnPoint() {
      return { x: 0, y: 0, z: 0, yaw: 0 };
    },
    update() {},
    dispose() {
      if (group) {
        group.parent?.remove(group);
        disposeObject3D(group);
        group = null;
      }
    },
  };
}

/**
 * Wrap any `IWorldMount` implementation so every `@viz3d/kit-*` package
 * (whether calling `queryGround` or `queryGroundY`, `queryCollision` or `resolveHorizontalCollision`,
 * 3-arg ray `queryHit(origin, dir, maxDist)` or 2-arg segment `queryHit(prev, cur)`)
 * works seamlessly with zero world-specific logic in the host.
 */
function createWorldBridge(rawWorld, entry, loadResult = {}, physicalWorld = null) {
  const id = rawWorld?.id || entry?.id || 'world';
  const name = rawWorld?.name || entry?.name || id;
  const loadBounds = loadResult?.bounds || entry?.bounds || null;
  const defaultSpawn = loadResult?.spawnPoint || entry?.defaultSpawn || { x: 0, y: 0, z: 0, yaw: 0 };

  const bridge = {
    raw: rawWorld,
    physics: physicalWorld?.physics || null,
    entry,
    id,
    name,
    activeWorld: id,

    queryGround(x, z, currentY = 0) {
      const floor = physicalWorld?.physics.groundAt(x, z, currentY, {maxUp: 0.35, maxDown: 4});
      if (floor) return floor.y;
      if (typeof rawWorld?.queryGround === 'function') {
        const gy = rawWorld.queryGround(x, z, currentY);
        if (Number.isFinite(gy)) return gy;
      }
      if (typeof rawWorld?.queryGroundY === 'function') {
        const gy = rawWorld.queryGroundY(x, z, currentY);
        if (Number.isFinite(gy)) return gy;
      }
      return 0;
    },

    queryGroundY(x, z, currentY = 0) {
      return bridge.queryGround(x, z, currentY);
    },

    queryGroundNormal(x, z, currentY = 0, out = _scratchNormal) {
      const floor = physicalWorld?.physics.groundAt(x, z, currentY, {maxUp: 0.35, maxDown: 4});
      if (floor?.normal) return out.copy(floor.normal);
      if (typeof rawWorld?.queryGroundNormal === 'function') {
        const res = rawWorld.queryGroundNormal(x, z, currentY, out);
        if (res && res.isVector3) return res;
        return out;
      }
      // Finite-difference surface normal from `queryGround`
      const eps = 0.45;
      const hL = bridge.queryGround(x - eps, z, currentY);
      const hR = bridge.queryGround(x + eps, z, currentY);
      const hD = bridge.queryGround(x, z - eps, currentY);
      const hU = bridge.queryGround(x, z + eps, currentY);
      const dhdX = (hR - hL) / (2 * eps);
      const dhdZ = (hU - hD) / (2 * eps);
      return out.set(-dhdX, 1, -dhdZ).normalize();
    },

    queryCollision(pos, radius = 0.5, height = 1.8) {
      if (typeof rawWorld?.queryCollision === 'function') {
        return rawWorld.queryCollision(pos, radius, height);
      }
      if (typeof rawWorld?.resolveHorizontalCollision === 'function') {
        const res = rawWorld.resolveHorizontalCollision(pos.x, pos.z, pos.y ?? 0, radius);
        if (res) {
          return { x: res.x, y: pos.y ?? 0, z: res.z, hit: Boolean(res.collided) };
        }
      }
      return { x: pos.x, y: pos.y ?? 0, z: pos.z, hit: false };
    },

    resolveHorizontalCollision(x, z, y = 0, radius = 0.5) {
      if (typeof rawWorld?.resolveHorizontalCollision === 'function') {
        return rawWorld.resolveHorizontalCollision(x, z, y, radius);
      }
      if (typeof rawWorld?.queryCollision === 'function') {
        _scratchColPos.x = x;
        _scratchColPos.y = y;
        _scratchColPos.z = z;
        const res = rawWorld.queryCollision(_scratchColPos, radius, 1.8);
        if (res) {
          _scratchColOut.x = Number.isFinite(res.x) ? res.x : x;
          _scratchColOut.z = Number.isFinite(res.z) ? res.z : z;
          _scratchColOut.collided = Boolean(res.hit || res.collided);
          return _scratchColOut;
        }
      }
      _scratchColOut.x = x;
      _scratchColOut.z = z;
      _scratchColOut.collided = false;
      return _scratchColOut;
    },

    queryClimbZone(x, y, z) {
      if (typeof rawWorld?.queryClimbZone === 'function') {
        return rawWorld.queryClimbZone(x, y, z);
      }
      if (typeof rawWorld?.queryCollision === 'function') {
        _scratchColPos.x = x;
        _scratchColPos.y = y;
        _scratchColPos.z = z;
        const res = rawWorld.queryCollision(_scratchColPos, 0.45, 1.8);
        if (res?.climbable) return res.climbable;
      }
      return null;
    },

    queryJumpPad(x, y, z) {
      if (typeof rawWorld?.queryJumpPad === 'function') {
        return rawWorld.queryJumpPad(x, y, z);
      }
      if (typeof rawWorld?.queryCollision === 'function') {
        _scratchColPos.x = x;
        _scratchColPos.y = y;
        _scratchColPos.z = z;
        const res = rawWorld.queryCollision(_scratchColPos, 0.45, 1.8);
        if (res?.jumpPad) return res.jumpPad;
      }
      return null;
    },

    queryHit(arg0, arg1, arg2) {
      if (!rawWorld) return null;
      let res = null;
      if (typeof arg2 === 'number') {
        // IWorldMount canonical signature: queryHit(origin, dir, maxDist)
        if (typeof rawWorld.queryHit === 'function') {
          res = rawWorld.queryHit(arg0, arg1, arg2);
        }
      } else if (arg0 && arg1) {
        // Segment signature from WeaponVfxSystem: queryHit(prevPos, curPos)
        if (typeof rawWorld.checkTracerHit === 'function') {
          res = rawWorld.checkTracerHit(arg0, arg1);
        } else if (typeof rawWorld.testSegmentHit === 'function') {
          res = rawWorld.testSegmentHit(arg0, arg1);
        } else if (typeof rawWorld.queryHit === 'function') {
          _scratchDir.subVectors(arg1, arg0);
          const dist = _scratchDir.length();
          if (dist > 1e-6) {
            _scratchDir.divideScalar(dist);
            res = rawWorld.queryHit(arg0, _scratchDir, dist);
          }
        }
      }
      if (!res || res.hit === false) return null;
      if (res.target && typeof rawWorld.onTargetHit === 'function' && !res.handled) {
        rawWorld.onTargetHit(res.target, res.point || res.hitPoint || arg1, 100);
        res.handled = true;
      }
      syncTargetHud();
      return res;
    },

    checkMeleeCombatHit(origin, dir, maxDist = 3.4) {
      if (typeof rawWorld?.checkMeleeCombatHit === 'function') {
        const hit = rawWorld.checkMeleeCombatHit(origin, dir, maxDist);
        if (hit) syncTargetHud();
        return hit;
      }
      return bridge.queryHit(origin, dir, maxDist);
    },

    onTargetHit(target, impactPoint, damage = 100) {
      if (typeof rawWorld?.onTargetHit === 'function') {
        rawWorld.onTargetHit(target, impactPoint, damage);
        syncTargetHud();
      }
    },

    getTargets() {
      return typeof rawWorld?.getTargets === 'function' ? rawWorld.getTargets() : [];
    },

    getInteractiveZones() {
      return typeof rawWorld?.getInteractiveZones === 'function' ? rawWorld.getInteractiveZones() : [];
    },

    getBounds() {
      if (typeof rawWorld?.getBounds === 'function') {
        const b = rawWorld.getBounds();
        if (b) return b;
      }
      if (loadBounds) return loadBounds;
      return { minX: -70, maxX: 110, minZ: -80, maxZ: 80 };
    },

    getSpawnPoint(actorKind = 'default') {
      const sp = typeof rawWorld?.getSpawnPoint === 'function'
        ? rawWorld.getSpawnPoint(actorKind)
        : null;
      const src = sp || defaultSpawn;
      const x = Number.isFinite(src?.x) ? src.x : 0;
      const z = Number.isFinite(src?.z) ? src.z : 0;
      const y = Number.isFinite(src?.y) ? src.y : bridge.queryGround(x, z, 0);
      const yaw = Number.isFinite(src?.yaw) ? src.yaw : 0;
      return { x, y, z, yaw };
    },

    resetTargets() {
      if (typeof rawWorld?.resetTargets === 'function') {
        rawWorld.resetTargets();
      }
      lastTargetToastKey = '';
      syncTargetHud();
    },

    getTargetStats() {
      if (typeof rawWorld?.getTargetStats === 'function') {
        return rawWorld.getTargetStats();
      }
      const list = bridge.getTargets();
      if (Array.isArray(list) && list.length > 0) {
        let hits = 0;
        for (let i = 0; i < list.length; i++) {
          if (list[i]?.hit || list[i]?.knocked || list[i]?.destroyed || list[i]?.alive === false) {
            hits += 1;
          }
        }
        return { hits, total: list.length, label: '命中' };
      }
      return { hits: 0, total: 0, label: '命中' };
    },

    update(dt, ctx) {
      if (typeof rawWorld?.update === 'function') {
        rawWorld.update(dt, ctx);
      }
      physicalWorld?.update(dt);
    },

    dispose() {
      try { physicalWorld?.dispose(); } finally { rawWorld?.dispose?.(); }
    },
  };

  return bridge;
}

// ---------------------------------------------------------------------------
// Lighting & Camera Framing Helpers
// ---------------------------------------------------------------------------

function applyLightingPreset(presetName, skyOverride = null) {
  const key = LIGHTING_PRESETS[presetName] ? presetName : 'studio';
  const p = LIGHTING_PRESETS[key];

  const bgColor = skyOverride != null ? skyOverride : p.bg;
  scene.background = new THREE.Color(bgColor);
  scene.fog = new THREE.Fog(skyOverride != null ? skyOverride : p.fogColor, p.fogNear, p.fogFar);
  renderer.toneMappingExposure = p.exposure;
  scene.environmentIntensity = p.envIntensity;

  hemiLight.color.setHex(p.hemiSky);
  hemiLight.groundColor.setHex(p.hemiGround);
  hemiLight.intensity = p.hemiIntensity;

  keyLight.color.setHex(p.keyColor);
  keyLight.intensity = p.keyIntensity;
  keyLight.position.set(p.keyPos[0], p.keyPos[1], p.keyPos[2]);

  fillLight.color.setHex(p.fillColor);
  fillLight.intensity = p.fillIntensity;
  fillLight.position.set(p.fillPos[0], p.fillPos[1], p.fillPos[2]);

  rimLight.color.setHex(p.rimColor);
  rimLight.intensity = p.rimIntensity;
  rimLight.position.set(p.rimPos[0], p.rimPos[1], p.rimPos[2]);

  const pills = dom.lightingPills.querySelectorAll('.pt-pill');
  for (let i = 0; i < pills.length; i++) {
    pills[i].classList.toggle('active', pills[i].dataset.light === key);
  }
}

function frameActor(spawn = currentSpawn) {
  actorRoot.updateMatrixWorld(true);
  const box = new THREE.Box3().setFromObject(actorRoot);
  const size = new THREE.Vector3();
  box.getSize(size);
  const maxDim = Math.max(size.x, size.y, size.z, 1.2);
  const height = Number.isFinite(size.y) && size.y > 0.1 ? size.y : 1.6;

  const opts = activeActor?.cameraOptions || {};
  const targetHeight = typeof opts.targetHeight === 'number'
    ? opts.targetHeight
    : THREE.MathUtils.clamp(height * 0.62, 0.7, 3.2);
  const defaultDist = typeof opts.defaultDist === 'number'
    ? opts.defaultDist
    : THREE.MathUtils.clamp(maxDim * 1.95, 3.2, 22.0);
  const minDist = typeof opts.minDist === 'number' ? opts.minDist : Math.max(1.6, defaultDist * 0.32);
  const maxDist = typeof opts.maxDist === 'number' ? opts.maxDist : Math.max(24.0, defaultDist * 3.5);
  const yaw = (Number.isFinite(spawn?.yaw) ? spawn.yaw : 0) + (opts.yawOffset || 0);
  const pitch = typeof opts.pitch === 'number' ? opts.pitch : -0.18;

  cameraRig.setTarget(actorRoot.position, yaw, 0, {
    targetHeight,
    minDist,
    maxDist,
    defaultDist,
  });
  cameraRig.setView({ yaw, pitch, distance: defaultDist, heightOffset: targetHeight });
  cameraRig.snapTo(actorRoot.position, (x, z, y) => activeWorldBridge?.queryGround(x, z, y) ?? 0);
}

// ---------------------------------------------------------------------------
// UI Helpers & Declarative Dynamic Action Bar
// ---------------------------------------------------------------------------

function showToast(msg) {
  dom.toast.textContent = msg;
  dom.toast.classList.add('visible');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    dom.toast.classList.remove('visible');
  }, 2400);
}

function setLoading(visible, text = '正在加载 3D 资产…') {
  dom.loadingText.textContent = text;
  dom.loading.classList.toggle('visible', visible);
}

function setPopoverOpen(open) {
  popoverOpen = Boolean(open);
  dom.popover.classList.toggle('open', popoverOpen);
  dom.btnTogglePopover.classList.toggle('active', popoverOpen);
  dom.btnTogglePopover.setAttribute('aria-expanded', String(popoverOpen));
}

function setPaused(nextPaused) {
  paused = Boolean(nextPaused);
  cameraRig.setPaused(paused);
  dom.btnTogglePause.classList.toggle('active', paused);
  dom.btnTogglePause.textContent = paused ? '继续 (P)' : '暂停 (P)';
  showToast(paused ? '仿真已冻结 · 拖动鼠标自由环绕检视' : '仿真已恢复');
}

function syncTargetHud() {
  if (!activeWorldBridge) return;
  const telemetry = activeActor?.getTelemetry?.() || null;
  const stats = activeWorldBridge.getTargetStats();
  const hide = Boolean(telemetry?.hideTargetHud || stats.total <= 0);
  dom.chipHits.classList.toggle('pt-hidden', hide);
  dom.btnResetTargets.classList.toggle('pt-hidden', stats.total <= 0);
  if (hide) return;

  const label = stats.label || '命中';
  dom.chipHits.textContent = `${label} ${stats.hits} / ${stats.total}`;
  const allCleared = stats.total > 0 && stats.hits >= stats.total;
  dom.chipHits.classList.toggle('hit-all', allCleared);
  const toastKey = `${activeWorldBridge.id}:${stats.total}`;
  if (allCleared && lastTargetToastKey !== toastKey) {
    lastTargetToastKey = toastKey;
    showToast(`全部 ${stats.total} 个目标已达成！按 R 重置`);
  }
}

function syncCameraModeUi(mode) {
  const label = CAMERA_MODE_LABELS[mode] || mode;
  dom.btnCamMode.textContent = `视角: ${label} (V)`;
  dom.btnCamMode.classList.toggle('active', mode !== 'chase');

  const isGunner = mode === 'gunner';
  const isInterior = mode === 'interior';
  const showCrosshair = !isGunner && !isInterior && Boolean(activeActor?.showCrosshair);

  dom.gunnerReticle.classList.toggle('pt-hidden', !isGunner);
  dom.crosshair.classList.toggle('pt-hidden', !showCrosshair);
}

function renderBadges(badges = []) {
  dom.capBadges.innerHTML = '';
  const list = Array.isArray(badges) && badges.length > 0 ? badges : ['静态检视'];
  list.forEach((text, i) => {
    const el = document.createElement('span');
    el.className = i < 2 ? 'pt-badge accent' : 'pt-badge';
    el.textContent = text;
    dom.capBadges.appendChild(el);
  });
}

function renderActorActionButtons() {
  dom.actorActions.innerHTML = '';
  const actions = typeof activeActor?.getActions === 'function' ? activeActor.getActions() : [];
  if (!Array.isArray(actions)) return;

  for (let i = 0; i < actions.length; i++) {
    const act = actions[i];
    if (!act || act.hidden) continue;
    const btn = document.createElement('button');
    btn.type = 'button';
    const variantClass = act.variant === 'primary'
      ? ' pt-btn-primary'
      : (act.variant === 'accent' ? ' pt-btn-accent' : (act.variant === 'warn' ? ' pt-btn-warn' : ''));
    const isActive = typeof act.active === 'function' ? Boolean(act.active()) : Boolean(act.active);
    btn.className = `pt-btn${variantClass}${isActive ? ' active' : ''}`;
    btn.dataset.actionId = act.id || String(i);
    btn.textContent = typeof act.label === 'function' ? act.label() : (act.label || act.id || '动作');
    if (act.title) btn.title = act.title;

    btn.addEventListener('click', (e) => {
      e.currentTarget.blur();
      if (paused && act.unpause !== false) setPaused(false);
      if (typeof act.onClick === 'function') {
        act.onClick();
      } else if (typeof activeActor?.onAction === 'function') {
        activeActor.onAction(act.id);
      }
      renderActorActionButtons();
      syncStancePanel();
    });

    dom.actorActions.appendChild(btn);
  }
}

function syncStancePanel() {
  const stances = typeof activeActor?.getStances === 'function' ? activeActor.getStances() : [];
  const hasStances = Array.isArray(stances) && stances.length > 0;
  dom.secCharacter.classList.toggle('pt-hidden', !hasStances);
  if (!hasStances) return;

  dom.charSecTitle.textContent = activeActor?.stanceSectionTitle || '动作与姿态';
  dom.charStancePills.innerHTML = '';
  let activeLabel = stances[0]?.label || '待机';

  stances.forEach((st, idx) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = `pt-pill${st.active ? ' active' : ''}`;
    btn.disabled = Boolean(st.disabled);
    btn.textContent = !st.disabled && idx < 9 ? `${idx + 1} · ${st.label}` : st.label;
    if (st.active) activeLabel = st.label;
    btn.addEventListener('click', (e) => {
      e.currentTarget.blur();
      if (paused) setPaused(false);
      activeActor?.selectStance?.(st.id);
      syncStancePanel();
    });
    dom.charStancePills.appendChild(btn);
  });

  dom.charStanceLabel.textContent = activeLabel;
  const showSpeed = Boolean(activeActor?.supportsAnimSpeed && typeof activeActor?.setAnimSpeed === 'function');
  dom.animSpeedRow.classList.toggle('pt-hidden', !showSpeed);
}

function syncActorUi() {
  const badges = activeActor?.badges || currentAsset?.capabilities?.badges || [];
  renderBadges(badges);
  renderActorActionButtons();
  syncStancePanel();

  dom.keyHint.textContent = activeActor?.controlsHint
    || '拖动鼠标环视 · 滚轮缩放 · V 切换视角 · P 冻结检视 · M 指针锁';

  const turretCfg = activeActor?.supportsTurretSliders || null;
  const hasTurret = Boolean(turretCfg && typeof activeActor?.getTurretDeg === 'function');
  dom.secTurret.classList.toggle('pt-hidden', !hasTurret);
  if (hasTurret) {
    dom.sliderYaw.value = '0';
    dom.valYaw.textContent = '0°';
    dom.sliderPitch.min = String(turretCfg.minPitchDeg ?? -15);
    dom.sliderPitch.max = String(turretCfg.maxPitchDeg ?? 45);
    dom.sliderPitch.value = '0';
    dom.valPitch.textContent = '0°';
  }

  const supportsAlt = Boolean(activeActor?.supportsAltitudeControls);
  dom.btnAltUp.classList.toggle('pt-hidden', !supportsAlt);
  dom.btnAltDown.classList.toggle('pt-hidden', !supportsAlt);

  dom.reloadWrap.classList.add('pt-hidden');
  syncCameraModeUi(cameraRig.mode);
  syncTargetHud();
}

// ---------------------------------------------------------------------------
// World Registry & Dynamic World Switching
// ---------------------------------------------------------------------------

const worldHubModal = createWorldHubModal({
  worldsUrl: './worlds/registry.json',
  getSelectedAsset: () => currentAsset,
  getCurrentWorldId: () => activeWorldBridge?.id || activeWorldEntry?.id || null,
  onSelectWorld(entry) {
    if (isMountableWorldEntry(entry)) {
      switchWorld(entry.id);
    } else if (entry?.launchUrl) {
      window.location.href = entry.launchUrl;
    }
  },
});

function getMountableWorlds() {
  return (worldsRegistry?.worlds || []).filter((w) => isMountableWorldEntry(w));
}

function getFeaturedWorlds() {
  const mountable = getMountableWorlds();
  const openWorlds = mountable.filter((w) => w.tier === 'open-world');
  if (openWorlds.length > 0) return openWorlds.slice(0, 2);
  return mountable.slice(0, 2);
}

function resolveWorldEntry(requestedId) {
  const worlds = getMountableWorlds();
  if (worlds.length === 0) return null;
  if (!requestedId) return worlds[0];
  const lower = String(requestedId).toLowerCase();
  return worlds.find((w) => {
    if (w.id === requestedId || String(w.id).toLowerCase() === lower) return true;
    if (Array.isArray(w.aliases) && w.aliases.some((a) => String(a).toLowerCase() === lower)) return true;
    return false;
  }) || null;
}

function renderWorldSwitcher() {
  dom.worldSwitch.replaceChildren();
  const featured = getFeaturedWorlds();

  for (let i = 0; i < featured.length; i++) {
    const w = featured[i];
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = `pt-world-btn${activeWorldEntry?.id === w.id ? ' active' : ''}`;
    btn.dataset.worldId = w.id;
    btn.textContent = w.shortBadge || w.badge || w.name || w.id;
    if (w.description) btn.title = `${w.name || w.id} · ${w.description}`;
    btn.addEventListener('click', (e) => {
      e.currentTarget.blur();
      switchWorld(w.id);
    });
    dom.worldSwitch.appendChild(btn);
  }

  if (featured.length > 0) {
    const sep = document.createElement('span');
    sep.className = 'pt-world-sep';
    sep.setAttribute('aria-hidden', 'true');
    dom.worldSwitch.appendChild(sep);
  }

  const hubBtn = document.createElement('button');
  hubBtn.id = 'btn-pt-world-hub';
  hubBtn.type = 'button';
  hubBtn.className = 'pt-world-btn pt-world-hub-btn';
  hubBtn.title = '打开三级世界大厅（旗舰大世界 / 专题沙盘 / 测试 Demo）';

  const globeIcon = document.createElement('fs-icon');
  globeIcon.setAttribute('name', 'globe');
  globeIcon.setAttribute('size', '13');

  const labelEl = document.createElement('span');
  labelEl.id = 'pt-world-hub-label';
  labelEl.textContent = '全部世界';

  const caretIcon = document.createElement('fs-icon');
  caretIcon.setAttribute('name', 'chevron-down');
  caretIcon.setAttribute('size', '12');

  hubBtn.append(globeIcon, labelEl, caretIcon);
  hubBtn.addEventListener('click', (e) => {
    e.currentTarget.blur();
    worldHubModal.open({ currentWorldId: activeWorldBridge?.id || activeWorldEntry?.id || null });
  });
  dom.worldSwitch.appendChild(hubBtn);

  syncWorldSwitcherActive(activeWorldBridge?.id || activeWorldEntry?.id || null);
}

function syncWorldSwitcherActive(worldId) {
  const btns = dom.worldSwitch.querySelectorAll('.pt-world-btn[data-world-id]');
  let matchedFeatured = false;
  for (let i = 0; i < btns.length; i++) {
    const isMatch = Boolean(worldId && btns[i].dataset.worldId === worldId);
    btns[i].classList.toggle('active', isMatch);
    if (isMatch) matchedFeatured = true;
  }

  const hubBtn = document.getElementById('btn-pt-world-hub');
  const hubLabel = document.getElementById('pt-world-hub-label');
  if (hubBtn && hubLabel) {
    const isOtherWorld = Boolean(worldId && !matchedFeatured);
    hubBtn.classList.toggle('active', isOtherWorld);
    hubLabel.textContent = isOtherWorld
      ? (activeWorldEntry?.shortBadge || activeWorldEntry?.badge || activeWorldBridge?.name || '全部世界')
      : '全部世界';
  }

  dom.worldNameSub.textContent = activeWorldBridge?.name || '世界环境';
}

async function instantiateWorldModule(worldEntry) {
  if (!worldEntry || !worldEntry.module) {
    return createFallbackGroundWorld();
  }
  const mod = await loadActorModule(worldEntry.module, {
    fallback: createFallbackGroundWorld,
    onError(err, href) {
      console.warn(`[PlaytestHost] World module load failed (${href}):`, err);
    },
  });
  if (typeof mod === 'function') return mod();
  if (typeof mod?.createWorld === 'function') return mod.createWorld();
  return mod || createFallbackGroundWorld();
}

async function switchWorld(worldId, { silent = false, updateUrl = true } = {}) {
  const targetEntry = resolveWorldEntry(worldId);
  const resolvedId = targetEntry?.id || 'fallback-ground';
  if (worldSwitching) return;
  if (activeWorldBridge && activeWorldBridge.id === resolvedId) return;

  let pendingWorld = null;
  worldSwitching = true;
  setLoading(true, `正在加载世界：${targetEntry?.name || resolvedId}…`);

  try {
    if (activeWorldBridge) {
      activeWorldBridge.dispose();
      activeWorldBridge = null;
    }
    weaponSystem.clearAll();
    lastTargetToastKey = '';

    const rawWorld = await instantiateWorldModule(targetEntry);
    pendingWorld = rawWorld;
    const loadResult = await rawWorld.load({
      scene,
      renderer,
      camera,
      gltfLoader,
      onProgress(msg) {
        if (msg) setLoading(true, msg);
      },
    });

    const physicalWorld = await mountWorldPhysics(targetEntry, rawWorld, scene);
    activeWorldEntry = targetEntry;
    activeWorldBridge = createWorldBridge(rawWorld, targetEntry, loadResult || {}, physicalWorld);
    pendingWorld = null;
    if (soulExplorer.isActive()) soulExplorer.exit({ silent: true });
    worldEnvHud.onWorldChanged(rawWorld, targetEntry);

    if (loadResult?.lightingPreset || targetEntry?.lightingPreset) {
      applyLightingPreset(loadResult?.lightingPreset || targetEntry?.lightingPreset, loadResult?.skyColor);
    } else if (loadResult?.skyColor != null) {
      applyLightingPreset('day', loadResult.skyColor);
    } else {
      applyLightingPreset('studio');
    }

    currentSpawn = activeWorldBridge.getSpawnPoint(activeActor?.actorKind || 'default');

    if (activeActor) {
      activeActor.setWorld?.(activeWorldBridge);
      activeActor.placeAtSpawn?.(currentSpawn);
      frameActor(currentSpawn);
    }

    if (updateUrl && targetEntry?.id) {
      const nextUrl = new URL(window.location.href);
      nextUrl.searchParams.set('world', targetEntry.id);
      window.history.replaceState({}, '', nextUrl.toString());
    }

    syncWorldSwitcherActive(activeWorldBridge.id);
    syncTargetHud();
    setLoading(false);

    if (!silent) {
      showToast(`已切换世界：${activeWorldBridge.name}`);
    }
  } catch (err) {
    pendingWorld?.dispose?.();
    console.error('[PlaytestHost] Failed to switch world:', err);
    if (!activeWorldBridge) {
      const fb = createFallbackGroundWorld();
      const fbRes = await fb.load({ scene, renderer, camera, gltfLoader });
      activeWorldBridge = createWorldBridge(fb, null, fbRes);
      worldEnvHud.onWorldChanged(fb, null);
      currentSpawn = activeWorldBridge.getSpawnPoint(activeActor?.actorKind || 'default');
      activeActor?.setWorld?.(activeWorldBridge);
      activeActor?.placeAtSpawn?.(currentSpawn);
    }
    setLoading(false);
    showToast(`世界加载失败，已回退基础平地：${err.message || err}`);
  } finally {
    worldSwitching = false;
  }
}

// ---------------------------------------------------------------------------
// Asset Registry & Dynamic Actor Loading
// ---------------------------------------------------------------------------

function isInteractiveEntry(asset) {
  return Boolean(asset?.entries?.playtest);
}

function populateAssetSelect(selectedId) {
  const all = assetRegistry?.assets || [];
  const interactive = all.filter((a) => isInteractiveEntry(a));
  const staticList = all.filter((a) => !isInteractiveEntry(a));

  dom.assetSelect.innerHTML = '';

  if (interactive.length > 0) {
    const grp = document.createElement('optgroup');
    grp.label = `可互动演练资产 (${interactive.length})`;
    for (let i = 0; i < interactive.length; i++) {
      const a = interactive[i];
      const opt = document.createElement('option');
      opt.value = a.id;
      opt.textContent = a.name || a.id;
      grp.appendChild(opt);
    }
    dom.assetSelect.appendChild(grp);
  }

  if (staticList.length > 0) {
    const grp = document.createElement('optgroup');
    grp.label = `图鉴静态检视资产 (${staticList.length})`;
    for (let i = 0; i < staticList.length; i++) {
      const a = staticList[i];
      const opt = document.createElement('option');
      opt.value = a.id;
      opt.textContent = `${a.name || a.id}（静物检视）`;
      grp.appendChild(opt);
    }
    dom.assetSelect.appendChild(grp);
  }

  if (selectedId) {
    dom.assetSelect.value = selectedId;
  }
}

function unloadCurrentActor() {
  if (activeActor) {
    try {
      activeActor.dispose?.();
    } catch (err) {
      console.warn('[PlaytestHost] Actor dispose error:', err);
    }
    activeActor = null;
  }
  weaponSystem.clearAll();
  cameraRig.setGunnerAnchor(null, null);
  cameraRig.setInteriorAnchor(null, null);

  while (actorRoot.children.length > 0) {
    const child = actorRoot.children[0];
    actorRoot.remove(child);
    disposeObject3D(child);
  }
  actorRoot.position.set(0, 0, 0);
  actorRoot.rotation.set(0, 0, 0);
  actorRoot.rotation.order = 'XYZ';
}

function buildActorHostContext({ gltf, modelRoot, asset, spawn }) {
  return {
    scene,
    camera,
    renderer,
    root: actorRoot,
    modelRoot,
    gltf,
    animations: gltf?.animations || [],
    asset,
    world: activeWorldBridge,
    cameraRig,
    weaponSystem,
    input: inputState,
    gltfLoader,
    spawn,
    ui: {
      toast: showToast,
      refreshActions: () => {
        renderActorActionButtons();
        syncStancePanel();
      },
      setPaused,
      resetTargets: () => activeWorldBridge?.resetTargets(),
      setCameraMode: (m) => cameraRig.setMode(m),
      syncTargetHud,
    },
  };
}

async function selectAsset(assetId, { requestedWorldId = null } = {}) {
  const selected = assetRegistry?.getAsset(assetId);
  const target = selected?.capabilities?.playtestTarget;
  const asset = target ? assetRegistry?.getAsset(target.asset) : selected;
  if (!asset) {
    showToast(`未在注册表中找到资产：${assetId}`);
    return;
  }

  const myToken = ++loadToken;
  currentAsset = asset;
  dom.assetName.textContent = asset.name || asset.id;
  dom.backLink.href = `./gallery.html?asset=${encodeURIComponent(asset.id)}`;

  const nextUrl = new URL(window.location.href);
  if (target) {
    requestedWorldId = target.world || requestedWorldId;
    for (const key of ['avatar','outfit']) {
      if (target[key]) nextUrl.searchParams.set(key, target[key]);
    }
  }
  nextUrl.searchParams.set('asset', asset.id);
  window.history.replaceState({}, '', nextUrl.toString());

  populateAssetSelect(asset.id);
  setLoading(true, `正在加载 ${asset.name || asset.id}…`);

  try {
    // 1. Dynamically load single-asset playtest module (or safe static fallback)
    const entryPath = asset.entries?.playtest || null;
    const rawActorMod = await loadActorModule(entryPath, {
      fallback: () => createDefaultPlaytestActor(asset),
      onError(err, href) {
        console.warn(`[PlaytestHost] Playtest module load failed (${href}), using fallback:`, err);
      },
    });
    if (myToken !== loadToken) return;

    const actor = typeof rawActorMod === 'function'
      ? rawActorMod(asset)
      : (typeof rawActorMod?.createActor === 'function' ? rawActorMod.createActor(asset) : rawActorMod);

    // 2. Ensure a world is loaded (respect explicit ?world=, else actor.recommendedWorlds[0], else first registry world)
    if (!activeWorldBridge || requestedWorldId) {
      let desiredWorld = requestedWorldId;
      if (!desiredWorld && Array.isArray(actor?.recommendedWorlds)) {
        for (let i = 0; i < actor.recommendedWorlds.length; i++) {
          if (resolveWorldEntry(actor.recommendedWorlds[i])) {
            desiredWorld = actor.recommendedWorlds[i];
            break;
          }
        }
      }
      await switchWorld(desiredWorld || getMountableWorlds()[0]?.id || 'fallback-ground', {
        silent: true,
        updateUrl: Boolean(requestedWorldId),
      });
      if (myToken !== loadToken) return;
    }

    // 3. Load GLB
    const glbHref = resolveAssetUrl(asset.glb || asset.url);
    const gltf = await gltfLoader.loadAsync(glbHref);
    if (myToken !== loadToken) {
      disposeObject3D(gltf.scene);
      return;
    }

    if (soulExplorer.isActive()) soulExplorer.exit({ silent: true });
    unloadCurrentActor();
    cameraRig.setMode('chase');

    const modelRoot = gltf.scene;
    modelRoot.traverse((obj) => {
      if (obj.isMesh) {
        obj.castShadow = true;
        obj.receiveShadow = true;
        if (obj.isSkinnedMesh) {
          obj.frustumCulled = false;
        }
      }
    });

    // Align base foot minY cleanly unless actor opts out of ground snapping
    if (!actor?.skipAutoGroundSnap) {
      // Assets with below-ground geometry may declare their planting plane in scene extras.
      const datum = modelRoot.userData.groundLevel;
      const minY = Number.isFinite(datum) ? datum : new THREE.Box3().setFromObject(modelRoot).min.y;
      if (Number.isFinite(minY) && (minY < -0.02 || minY > 0.05)) {
        modelRoot.position.y = -minY;
      }
    }

    actorRoot.add(modelRoot);

    currentSpawn = activeWorldBridge
      ? activeWorldBridge.getSpawnPoint(actor?.actorKind || 'default')
      : { x: 0, y: 0, z: 0, yaw: 0 };

    const ctx = buildActorHostContext({ gltf, modelRoot, asset, spawn: currentSpawn });
    if (typeof actor.mount === 'function') {
      await actor.mount(ctx);
      if (myToken !== loadToken) {
        actor.dispose?.();
        return;
      }
    }

    activeActor = actor;
    activeActor.placeAtSpawn?.(currentSpawn);
    frameActor(currentSpawn);

    syncActorUi();
    if (paused) setPaused(false);
    setLoading(false);
  } catch (err) {
    if (myToken !== loadToken) return;
    console.error('[PlaytestHost] Failed to load asset:', err);
    setLoading(false);
    showToast(`模型加载失败：${err.message || err}`);
  }
}

// ---------------------------------------------------------------------------
// Input & Global UI Event Bindings
// ---------------------------------------------------------------------------

function bindEvents() {
  window.addEventListener('resize', () => {
    const w = dom.viewport.clientWidth || window.innerWidth;
    const h = dom.viewport.clientHeight || window.innerHeight;
    camera.aspect = w / Math.max(h, 1);
    camera.updateProjectionMatrix();
    renderer.setSize(w, h);
  });

  // Global guard: blur clicked UI buttons so Space never re-triggers the last clicked button
  document.addEventListener('click', (e) => {
    const btn = e.target?.closest?.('button');
    if (btn) btn.blur();
  }, true);

  dom.assetSelect.addEventListener('change', (e) => {
    selectAsset(e.target.value);
    dom.assetSelect.blur();
  });

  // Viewport left/right click -> forward to activeActor
  dom.viewport.addEventListener('contextmenu', (e) => e.preventDefault());
  dom.viewport.addEventListener('pointerup', (e) => {
    if (paused || !activeActor || soulExplorer.isActive()) return;
    if (e.button === 0) {
      if (!cameraRig.isPointerLocked && cameraRig.wasRecentDrag()) return;
      if (typeof activeActor.onPrimaryClick === 'function') {
        activeActor.onPrimaryClick();
        renderActorActionButtons();
        syncStancePanel();
      }
    } else if (e.button === 2) {
      if (typeof activeActor.onSecondaryClick === 'function') {
        activeActor.onSecondaryClick();
        renderActorActionButtons();
        syncStancePanel();
      }
    }
  });

  // Host dock buttons
  dom.btnCamMode.addEventListener('click', () => {
    dom.btnCamMode.blur();
    cameraRig.cycleMode();
  });

  dom.btnTogglePause.addEventListener('click', () => {
    dom.btnTogglePause.blur();
    setPaused(!paused);
  });

  dom.btnResetTargets.addEventListener('click', () => {
    dom.btnResetTargets.blur();
    activeWorldBridge?.resetTargets();
    showToast('当前世界靶标已重置');
  });

  dom.btnPointerLock.addEventListener('click', () => {
    dom.btnPointerLock.blur();
    cameraRig.togglePointerLock();
  });

  dom.btnTogglePopover.addEventListener('click', (e) => {
    e.stopPropagation();
    dom.btnTogglePopover.blur();
    setPopoverOpen(!popoverOpen);
  });

  dom.btnSoulMode?.addEventListener('click', () => {
    dom.btnSoulMode.blur();
    soulExplorer.toggle();
  });

  dom.btnFullscreenLock?.addEventListener('click', () => {
    dom.btnFullscreenLock.blur();
    toggleFullscreenLock();
  });

  dom.btnKeybindHelp?.addEventListener('click', () => {
    dom.btnKeybindHelp.blur();
    keybindHelpModal.toggle(resolveActiveInputRole());
  });

  document.addEventListener('fullscreenchange', async () => {
    const isFs = Boolean(document.fullscreenElement);
    dom.btnFullscreenLock?.classList.toggle('active', isFs);
    if (isFs) {
      let locked = false;
      try {
        if (navigator.keyboard?.lock) {
          await navigator.keyboard.lock(FULLSCREEN_LOCK_KEYS);
          locked = true;
        }
      } catch {}
      showToast(locked
        ? '全屏沉浸已开启 · Chrome 热键已锁定（长按 Esc 退出）'
        : '全屏沉浸已开启（当前浏览器不支持 Keyboard Lock）');
    } else {
      try { navigator.keyboard?.unlock?.(); } catch {}
    }
  });

  document.addEventListener('click', (e) => {
    if (!popoverOpen) return;
    if (!dom.popover.contains(e.target) && !dom.btnTogglePopover.contains(e.target)) {
      setPopoverOpen(false);
    }
  });

  // Popover turret sliders
  for (const sl of [dom.sliderYaw, dom.sliderPitch]) {
    sl.addEventListener('pointerdown', () => { sliderDragging = true; });
    sl.addEventListener('pointerup', () => { sliderDragging = false; });
    sl.addEventListener('change', () => { sliderDragging = false; sl.blur(); });
  }

  dom.sliderYaw.addEventListener('input', () => {
    const val = Number(dom.sliderYaw.value);
    dom.valYaw.textContent = `${val}°`;
    activeActor?.setTurretTargetDeg?.(val, undefined);
  });

  dom.sliderPitch.addEventListener('input', () => {
    const val = Number(dom.sliderPitch.value);
    dom.valPitch.textContent = `${val}°`;
    activeActor?.setTurretTargetDeg?.(undefined, val);
  });

  dom.btnTurretCenter.addEventListener('click', () => {
    dom.sliderYaw.value = '0';
    dom.valYaw.textContent = '0°';
    dom.sliderPitch.value = '0';
    dom.valPitch.textContent = '0°';
    activeActor?.centerTurret?.();
  });

  dom.sliderAnimSpeed.addEventListener('input', () => {
    const rate = activeActor?.setAnimSpeed?.(Number(dom.sliderAnimSpeed.value));
    if (typeof rate === 'number') {
      dom.valAnimSpeed.textContent = `${rate.toFixed(2)}x`;
    }
  });

  dom.btnResetPos.addEventListener('click', () => {
    if (activeActor?.resetPosition) {
      activeActor.resetPosition();
    } else if (activeActor?.placeAtSpawn) {
      activeActor.placeAtSpawn(currentSpawn);
    }
    frameActor(currentSpawn);
    showToast('已重置到出生点');
  });

  const bindHold = (el, key) => {
    el.addEventListener('pointerdown', () => { inputState[key] = true; });
    el.addEventListener('pointerup', () => { inputState[key] = false; });
    el.addEventListener('pointerleave', () => { inputState[key] = false; });
    el.addEventListener('pointercancel', () => { inputState[key] = false; });
  };
  bindHold(dom.btnAltUp, 'up');
  bindHold(dom.btnAltDown, 'down');

  dom.lightingPills.addEventListener('click', (e) => {
    const btn = e.target.closest('.pt-pill[data-light]');
    if (!btn) return;
    applyLightingPreset(btn.dataset.light);
  });

  // Unified Keyboard Input Controller
  window.addEventListener('keydown', (e) => {
    if (document.querySelector('dialog[open]')) {
      if (e.code === 'KeyH' && !e.repeat && keybindHelpModal.isOpen()) {
        e.preventDefault();
        keybindHelpModal.close();
      }
      return;
    }
    const tag = e.target?.tagName;
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') {
      if (e.code === 'Escape') { setPopoverOpen(false); worldEnvHud.togglePanel(false); }
      return;
    }

    if (e.code === 'Escape') {
      if (popoverOpen) setPopoverOpen(false);
      if (worldEnvHud.isPanelOpen()) worldEnvHud.togglePanel(false);
      return;
    }
    if (e.code === 'KeyH' && !e.repeat) {
      e.preventDefault();
      keybindHelpModal.toggle(resolveActiveInputRole());
      return;
    }
    if (e.code === 'Backquote' && !e.repeat) {
      e.preventDefault();
      worldEnvHud.toggleDetailedPerf();
      return;
    }
    if (e.code === 'KeyT' && !e.repeat) {
      e.preventDefault();
      worldEnvHud.togglePanel();
      return;
    }
    if (e.code === 'KeyG' && !e.repeat) {
      e.preventDefault();
      soulExplorer.toggle();
      return;
    }
    if (soulExplorer.isActive()) {
      if (e.code === 'KeyF' && !e.repeat) {
        e.preventDefault();
        soulExplorer.summonActorHere();
        return;
      }
      if (e.code === 'KeyM' && !e.repeat) {
        e.preventDefault();
        cameraRig.togglePointerLock();
        return;
      }
      soulExplorer.handleKeyDown(e.code, e);
      return;
    }
    if (e.code === 'KeyM' && !e.repeat) {
      e.preventDefault();
      cameraRig.togglePointerLock();
      return;
    }
    if (e.code === 'KeyV' && !e.repeat) {
      e.preventDefault();
      cameraRig.cycleMode();
      return;
    }
    if (e.code === 'KeyP' && !e.repeat) {
      e.preventDefault();
      setPaused(!paused);
      return;
    }
    if (e.code === 'KeyR' && !e.repeat) {
      e.preventDefault();
      if (e.shiftKey || (activeWorldBridge && activeWorldBridge.getTargetStats().total === 0)) {
        activeActor?.resetPosition?.();
        frameActor(currentSpawn);
        showToast('已重置到出生点');
      } else {
        activeWorldBridge?.resetTargets();
        showToast('当前世界靶标已重置');
      }
      return;
    }

    // Prevent browser scroll on Space regardless of actor binding
    if (e.code === 'Space') {
      e.preventDefault();
    }

    // 1. Let active actor consume custom hotkeys first
    if (!paused && activeActor && typeof activeActor.onKeyDown === 'function') {
      const consumed = activeActor.onKeyDown(e.code, e);
      if (consumed) {
        renderActorActionButtons();
        syncStancePanel();
        return;
      }
    }

    // 2. Match actor declared dock actions by hotkey
    if (!paused && activeActor && typeof activeActor.getActions === 'function') {
      const actions = activeActor.getActions();
      for (let i = 0; i < actions.length; i++) {
        const act = actions[i];
        if (act?.hotkey === e.code && (!e.repeat || act.allowRepeat)) {
          e.preventDefault();
          if (typeof act.onClick === 'function') act.onClick();
          else activeActor.onAction?.(act.id);
          renderActorActionButtons();
          syncStancePanel();
          return;
        }
      }
    }

    // 3. Digit 1..9 stance selector
    if (!paused && e.code.startsWith('Digit') && !e.repeat && typeof activeActor?.getStances === 'function') {
      const idx = Number(e.code.slice(5)) - 1;
      const stances = activeActor.getStances();
      if (idx >= 0 && idx < stances.length && !stances[idx]?.disabled) {
        e.preventDefault();
        activeActor.selectStance?.(stances[idx].id);
        syncStancePanel();
        return;
      }
    }

    // 4. Continuous movement / turret / altitude inputs
    switch (e.code) {
      case 'KeyW': inputState.forward = true; break;
      case 'KeyS': inputState.backward = true; break;
      case 'KeyA': inputState.left = true; break;
      case 'KeyD': inputState.right = true; break;
      case 'KeyQ': inputState.yawLeft = true; break;
      case 'KeyE': inputState.yawRight = true; break;
      case 'KeyJ': inputState.turretLeft = true; break;
      case 'KeyL': inputState.turretRight = true; break;
      case 'KeyI': inputState.turretUp = true; break;
      case 'KeyK': inputState.turretDown = true; break;
      case 'ShiftLeft':
      case 'ShiftRight':
        inputState.sprint = true;
        inputState.up = true;
        break;
      case 'ControlLeft':
      case 'ControlRight':
        inputState.down = true;
        break;
      default:
        break;
    }
  });

  window.addEventListener('keyup', (e) => {
    soulExplorer.handleKeyUp(e.code);
    activeActor?.onKeyUp?.(e.code, e);
    switch (e.code) {
      case 'KeyW': inputState.forward = false; break;
      case 'KeyS': inputState.backward = false; break;
      case 'KeyA': inputState.left = false; break;
      case 'KeyD': inputState.right = false; break;
      case 'KeyQ': inputState.yawLeft = false; break;
      case 'KeyE': inputState.yawRight = false; break;
      case 'KeyJ': inputState.turretLeft = false; break;
      case 'KeyL': inputState.turretRight = false; break;
      case 'KeyI': inputState.turretUp = false; break;
      case 'KeyK': inputState.turretDown = false; break;
      case 'ShiftLeft':
      case 'ShiftRight':
        inputState.sprint = false;
        inputState.up = false;
        break;
      case 'ControlLeft':
      case 'ControlRight':
        inputState.down = false;
        break;
      default:
        break;
    }
  });

  window.addEventListener('blur', () => {
    soulExplorer.clearKeys();
    activeActor?.onBlur?.();
    for (const k of Object.keys(inputState)) inputState[k] = false;
  });
}

// ---------------------------------------------------------------------------
// Main 60 fps Simulation & Telemetry Loop
// ---------------------------------------------------------------------------

const frameCtx = {
  scene,
  camera,
  renderer,
  root: actorRoot,
  input: inputState,
  cameraRig,
  weaponSystem,
  world: null,
  elapsedSec: 0,
};

let lastTime = performance.now();
let hudAccum = 0;

function tick(now) {
  requestAnimationFrame(tick);
  const dt = Math.min((now - lastTime) / 1000, 0.1);
  lastTime = now;
  const step = Math.min(dt, 0.05);

  frameCtx.world = activeWorldBridge;

  // An actor can override cameraRig.update as well as update. Both retain
  // the previous world until setWorld runs at the end of the switch.
  if (worldSwitching || !activeWorldBridge) return;

  const soulActive = soulExplorer.isActive();

  if (!paused) {
    elapsedSec += step;
    frameCtx.elapsedSec = elapsedSec;
    activeWorldBridge?.update(step, {
      elapsedSec,
      actorPos: actorRoot.position,
      actorRoot,
      camera,
    });
    if (!soulActive) {
      activeActor?.update?.(step, frameCtx);
    }
    weaponSystem.update(step, activeWorldBridge);
  }

  worldEnvHud.update(dt, elapsedSec);

  // Camera always updates so users can orbit frozen actors smoothly when paused
  const telemetry = activeActor?.getTelemetry?.() || null;
  const headingYaw = typeof telemetry?.headingYaw === 'number'
    ? telemetry.headingYaw
    : (activeActor?.getHeadingYaw?.() ?? actorRoot.rotation.y);
  const speedMps = typeof telemetry?.speed === 'number'
    ? telemetry.speed
    : (activeActor?.getSpeed?.() ?? 0);

  if (soulActive) {
    soulExplorer.update(step, elapsedSec);
  } else {
    if (typeof activeActor?.getPosition === 'function') {
      activeActor.getPosition(_scratchPos);
    } else {
      _scratchPos.copy(actorRoot.position);
    }
    cameraRig.setTarget(_scratchPos, headingYaw, paused ? 0 : speedMps);
    cameraRig.update(step, (x, z, y) => activeWorldBridge?.queryGround(x, z, y) ?? 0);
  }
  renderer.render(scene, camera);

  hudAccum += dt;
  if (hudAccum >= 0.06) {
    hudAccum = 0;

    dom.chipSpeed.textContent = telemetry?.extraChip
      ? `${telemetry.extraChip} · ${speedMps.toFixed(1)} m/s`
      : `${speedMps.toFixed(1)} m/s`;

    const statusText = paused
      ? '已冻结'
      : (telemetry?.statusText || activeActor?.getStatusText?.() || '就绪');
    dom.stateText.textContent = statusText;

    const statusMode = paused
      ? 'paused'
      : (telemetry?.statusMode || activeActor?.getStatusMode?.() || 'ready');
    dom.chipState.classList.toggle('paused', paused);
    dom.chipState.classList.toggle('firing', !paused && (statusMode === 'firing' || statusMode === 'reloading'));

    // Reload / cooldown bar
    const reloadProg = typeof telemetry?.reloadProgress === 'number'
      ? telemetry.reloadProgress
      : null;
    if (reloadProg !== null && reloadProg < 0.999) {
      const pct = Math.max(0, Math.min(100, Math.round(reloadProg * 100)));
      dom.reloadWrap.classList.remove('pt-hidden');
      dom.reloadFill.style.width = `${pct}%`;
      dom.reloadLabel.textContent = telemetry.reloadLabel || `装填中 ${pct}%`;
    } else {
      dom.reloadWrap.classList.add('pt-hidden');
    }

    // 1P optical reticle telemetry
    if (cameraRig.mode === 'gunner') {
      dom.reticleZoom.textContent = `GPS 1P · FOV ${Math.round(camera.fov)}°`;
      dom.reticleStatus.textContent = statusText;
    }

    // Live turret slider sync when not dragging
    if (!sliderDragging && typeof activeActor?.getTurretDeg === 'function') {
      const deg = activeActor.getTurretDeg();
      if (deg) {
        dom.sliderYaw.value = String(deg.yawDeg);
        dom.valYaw.textContent = `${deg.yawDeg}°`;
        dom.sliderPitch.value = String(deg.pitchDeg);
        dom.valPitch.textContent = `${deg.pitchDeg}°`;
      }
    }

    // Live stance label sync (e.g. flight state transitions)
    if (telemetry?.activeStanceLabel && dom.charStanceLabel.textContent !== telemetry.activeStanceLabel) {
      dom.charStanceLabel.textContent = telemetry.activeStanceLabel;
    }
  }
}

// ---------------------------------------------------------------------------
// Boot
// ---------------------------------------------------------------------------

async function boot() {
  bindEvents();
  requestAnimationFrame(tick);

  try {
    const [reg, wReg] = await Promise.all([
      fetchRegistry('./assets/registry.json'),
      fetchWorldsRegistry('./worlds/registry.json', { allowMissing: true }),
    ]);

    assetRegistry = reg;
    worldsRegistry = wReg;
    renderWorldSwitcher();

    const params = new URLSearchParams(window.location.search);
    const requestedAsset = params.get('asset');
    const requestedWorld = params.get('world');

    let initialAssetId = requestedAsset && assetRegistry.getAsset(requestedAsset)
      ? requestedAsset
      : null;
    if (!initialAssetId) {
      const firstInteractive = assetRegistry.assets.find((a) => isInteractiveEntry(a));
      initialAssetId = firstInteractive?.id || assetRegistry.assets[0]?.id || null;
    }

    if (initialAssetId) {
      await selectAsset(initialAssetId, { requestedWorldId: requestedWorld });
    } else {
      await switchWorld(requestedWorld || getMountableWorlds()[0]?.id || 'fallback-ground', {
        silent: true,
        updateUrl: false,
      });
      setLoading(false);
      showToast('资产注册表中未发现可用条目');
    }
  } catch (err) {
    console.error('[PlaytestHost] Boot failed:', err);
    setLoading(false);
    showToast(`注册表加载失败：${err.message || err}`);
  }
}

boot();
