import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { RangeStage, disposeObject3D } from './range_stage.js';
import { WeaponReloadSystem } from './weapons/weapon_reload_system.js';
import { TankController } from './controllers/tank_controller.js';
import { BipedController } from './controllers/biped_controller.js';
import { UavController } from './controllers/uav_controller.js';
import { TurretController } from './controllers/turret_controller.js';

const CAP_LABELS = {
  locomotion: { tracked: '履带试驾', uav: '八旋翼飞行', biped: '自由跑跳', dragon: '游龙飞行' },
  turret: '炮塔 / 云台',
  weapon: { cannon: '主炮射击', mg: '机枪连射', rifle: '步枪射击', pea: '豌豆发射' },
  character: '关节姿态',
};

const CAMERA_MODE_LABELS = {
  chase: '追尾',
  gunner: '炮长 1P',
  interior: '内舱特写',
};

const CAMERA_MODE_TOASTS = {
  chase: '视角：GTA 追尾（360° 自由环视 · 移动 1.5s 自动回正）',
  gunner: '视角：炮长 1P 光学测距（滚轮缩放 22°~46°）',
  interior: '视角：内舱特写（自动掀顶透视 120 mm 机械装填 · 拖动环视）',
};

const DEFAULT_ASTER_LABELS = {
  Boxing: '组合拳击',
  Jump: '腾空跳跃',
  Run: '疾速奔跑',
  HighKick: '高鞭腿',
  ElbowStrike: '霸王肘击',
};

const dom = {
  viewport: document.getElementById('pt-viewport'),
  backLink: document.getElementById('pt-back-link'),
  assetName: document.getElementById('pt-asset-name'),
  capBadges: document.getElementById('pt-cap-badges'),
  btnWorldArena: document.getElementById('btn-world-arena'),
  btnWorldChess: document.getElementById('btn-world-chess'),
  btnWorldUtsz: document.getElementById('btn-world-utsz'),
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
  secLocomotion: document.getElementById('sec-locomotion'),
  btnUavUp: document.getElementById('btn-uav-up'),
  btnUavDown: document.getElementById('btn-uav-down'),
  btnResetPos: document.getElementById('btn-reset-pos'),
  locomotionHints: document.getElementById('locomotion-hints'),
  lightingPills: document.getElementById('lighting-pills'),
  reloadWrap: document.getElementById('pt-reload-wrap'),
  reloadLabel: document.getElementById('pt-reload-label'),
  reloadFill: document.getElementById('pt-reload-fill'),
  btnFire: document.getElementById('btn-fire'),
  btnBurst: document.getElementById('btn-burst'),
  btnStrike: document.getElementById('btn-strike'),
  btnCharCycle: document.getElementById('btn-char-cycle'),
  btnCamMode: document.getElementById('btn-cam-mode'),
  btnToggleCutaway: document.getElementById('btn-toggle-cutaway'),
  btnTogglePause: document.getElementById('btn-toggle-pause'),
  btnResetTargets: document.getElementById('btn-reset-targets'),
  btnPointerLock: document.getElementById('btn-pointer-lock'),
  btnTogglePopover: document.getElementById('btn-toggle-popover'),
};

// Shared pre-allocated input state (zero per-frame GC)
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

let manifestAssets = {};
let currentAsset = null;
let currentCaps = null;
let activeController = null;
let currentSpawn = { x: 0, y: 0, z: 0, yaw: 0 };
let elapsedSec = 0;
let paused = false;
let popoverOpen = false;
let toastTimer = null;
let loadToken = 0;
let worldSwitching = false;
let sliderDragging = false;

// ---------------------------------------------------------------------------
// Capabilities Resolution & Controller Router
// ---------------------------------------------------------------------------

function resolveCapabilities(asset, animations = []) {
  if (!asset) return { staticOnly: true, forwardAxis: '+x', targetDistances: [5, 9, 18, 38, 62] };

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
      mode: 'tracked',
      forwardAxis: '+x',
      targetDistances: [5, 9, 18, 38, 62],
      locomotion: { type: 'tracked', maxSpeed: 12.5, accel: 14.0, turnRate: 1.15 },
      turret: { yawNode: 'TurretYaw', pitchNode: 'GunPitch', pitchDeg: [-8, 20] },
      weapon: { type: 'cannon', muzzleNode: 'M1A1_MuzzleAnchor', burstCount: 1 },
    };
  }

  if (id === 'vehicles.heavy_uav_h8' || sub === 'uav') {
    return {
      mode: 'uav',
      forwardAxis: '+x',
      targetDistances: [5, 9, 18, 38, 62],
      locomotion: { type: 'uav', maxSpeed: 14.0, climbSpeed: 5.0, turnRate: 1.6, hoverHeight: 2.2, rotorPrefix: 'H8_Rotor_' },
      turret: { yawNode: 'H8_Gimbal_Yaw', pitchNode: 'H8_Gimbal_Pitch', pitchDeg: [-45, 25] },
      weapon: { type: 'mg', muzzleNode: 'H8_Muzzle_Flash', recoilNode: 'H8_Recoil_Slide', cooldownS: 0.12, shellSpeed: 145, burstCount: 5 },
    };
  }

  if (id === 'combat.characters.commando' || sub === 'characters') {
    return {
      mode: 'character',
      forwardAxis: '+x',
      targetDistances: [5, 9, 18, 38, 62],
      character: { type: 'articulated_commando', weaponAssetUrl: './assets/combat/weapons/ak47_combat.glb', weaponAnchor: 'CMD_ArmR_WeaponAnchor' },
      weapon: { type: 'rifle', muzzleNode: 'AK47_MuzzleFlash', cooldownS: 0.12, shellSpeed: 135, burstCount: 3 },
    };
  }

  if (id === 'combat.weapons.ak47_combat' || sub === 'weapons') {
    return {
      mode: 'weapon',
      forwardAxis: '+x',
      targetDistances: [5, 9, 18, 38, 62],
      mountHeight: 1.35,
      turret: { yawNode: 'CMD_AK47_Root', pitchNode: 'CMD_AK47_Root', pitchDeg: [-20, 25] },
      weapon: { type: 'rifle', muzzleNode: 'AK47_MuzzleFlash', recoilNode: 'CMD_AK47_Root', cooldownS: 0.11, shellSpeed: 160, burstCount: 4 },
    };
  }

  if (clipList.length > 0) {
    const clipLabels = {};
    for (const name of clipList) clipLabels[name] = DEFAULT_ASTER_LABELS[name] || name;
    const combatClips = ['Boxing', 'HighKick', 'ElbowStrike'].filter((n) => clipList.includes(n));
    return {
      mode: 'biped',
      forwardAxis: '+x',
      targetDistances: [5, 9, 18, 38, 62],
      badges: ['自由跑跳', '近战连招', '5段骨骼动画'],
      character: {
        type: 'gltf_clips',
        defaultClip: clipList[0],
        moveClip: clipList.includes('Run') ? 'Run' : null,
        jumpClip: clipList.includes('Jump') ? 'Jump' : null,
        combatClips: combatClips.length > 0 ? combatClips : [clipList[0]],
        clipLabels,
      },
      locomotion: { type: 'biped', maxSpeed: 5.2, turnRate: 2.4 },
    };
  }

  return { staticOnly: true, forwardAxis: '+x', targetDistances: [5, 9, 18, 38, 62] };
}

function isInteractiveAsset(asset) {
  const caps = resolveCapabilities(asset);
  return !caps.staticOnly;
}

function createControllerForAsset({ asset, caps, root, modelRoot, animations, weaponSystem, cameraRig, rangeStage, gltfLoader }) {
  const id = asset?.id || '';
  const sub = asset?.subcategory || '';
  const locoType = caps?.locomotion?.type || null;
  const charType = caps?.character?.type || null;

  // 1) Tracked MBT -> TankController
  if (locoType === 'tracked' || id === 'vehicles.m1a1' || sub === 'tracked') {
    return new TankController({ root, asset, animations, weaponSystem, cameraRig, rangeStage });
  }

  // 2) Coaxial-8 UAV -> UavController
  if (locoType === 'uav' || id === 'vehicles.heavy_uav_h8' || sub === 'uav') {
    return new UavController({ root, modelRoot, asset, caps, weaponSystem, cameraRig, rangeStage });
  }

  // 3) Fixed animated plants (Peashooter), standalone firearms (AK-47), or static assets -> TurretController
  const isPeashooter = id === 'plants.peashooter' || sub === 'pvz' || caps?.weapon?.muzzleNode === 'PVZ_Pea_Muzzle';
  if (isPeashooter || caps?.staticOnly || (caps?.weapon && !charType && !locoType)) {
    return new TurretController({ root, modelRoot, asset, caps, animations, weaponSystem, cameraRig, rangeStage });
  }

  // 4) Biped / Commando / Dragon -> BipedController
  if (locoType === 'biped' || locoType === 'dragon' || charType === 'articulated_commando' || charType === 'gltf_clips') {
    return new BipedController({ root, modelRoot, asset, caps, animations, weaponSystem, cameraRig, rangeStage, gltfLoader });
  }

  // 5) Graceful static fallback
  return new TurretController({ root, modelRoot, asset, caps, animations, weaponSystem, cameraRig, rangeStage });
}

// ---------------------------------------------------------------------------
// UI Helpers
// ---------------------------------------------------------------------------

function showToast(msg) {
  dom.toast.textContent = msg;
  dom.toast.classList.add('visible');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    dom.toast.classList.remove('visible');
  }, 2200);
}

function setLoading(visible, text = '正在加载 GLB 模型…') {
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
  dom.btnTogglePause.classList.toggle('active', paused);
  dom.btnTogglePause.textContent = paused ? '继续 (P)' : '暂停 (P)';
  showToast(paused ? '仿真已冻结 · 拖动鼠标自由环绕检视' : '仿真已恢复');
}

function isMeleeBipedActive() {
  return Boolean(activeController && typeof activeController.isMeleeBiped === 'function' && activeController.isMeleeBiped());
}

function isDragonActive() {
  return Boolean(activeController && typeof activeController.isDragon === 'function' && activeController.isDragon());
}

function syncCameraModeUi(mode) {
  const label = CAMERA_MODE_LABELS[mode] || '追尾';
  dom.btnCamMode.textContent = `视角: ${label} (V)`;
  dom.btnCamMode.classList.toggle('active', mode !== 'chase');

  const isGunner = mode === 'gunner';
  const isInterior = mode === 'interior';
  const showCrosshair = !isGunner && !isInterior && (Boolean(currentCaps?.weapon) || isMeleeBipedActive());

  dom.gunnerReticle.classList.toggle('pt-hidden', !isGunner);
  dom.crosshair.classList.toggle('pt-hidden', !showCrosshair);

  syncCutawayButtonUi();
}

function syncCutawayButtonUi() {
  const supportsCutaway = Boolean(activeController && typeof activeController.toggleCutaway === 'function');
  dom.btnToggleCutaway.classList.toggle('pt-hidden', !supportsCutaway);
  if (!supportsCutaway) return;

  const isOpen = typeof activeController.isCutawayOpen === 'function'
    ? activeController.isCutawayOpen()
    : false;
  dom.btnToggleCutaway.classList.toggle('active', isOpen);
  dom.btnToggleCutaway.textContent = isOpen ? '合上顶甲 (O)' : '掀顶透视 (O)';
}

// ---------------------------------------------------------------------------
// Stage, CameraRig & WeaponReloadSystem Initialization
// ---------------------------------------------------------------------------

const stage = new RangeStage(dom.viewport, {
  onHitChange(hits, total, worldId = 'arena') {
    const label = worldId === 'utsz' ? '击倒' : '命中';
    dom.chipHits.textContent = `${label} ${hits} / ${total}`;
    dom.chipHits.classList.toggle('hit-all', hits >= total && total > 0);
    if (hits >= total && total > 0) {
      showToast(worldId === 'utsz'
        ? `已清空全部 ${total} 名特战目标！按 R 刷新波次`
        : (worldId === 'chess'
          ? `全部 ${total} 个棋盘靶标命中！按 R 重置`
          : `全部 ${total} 个训练靶标命中！按 R 重置`));
    }
  },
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
    showToast(CAMERA_MODE_TOASTS[mode] || `视角切换：${CAMERA_MODE_LABELS[mode] || mode}`);
  },
});

const gltfLoader = new GLTFLoader();
const weaponSystem = new WeaponReloadSystem(stage.scene, {
  onHit(evt) {
    if (evt && evt.type === 'apfsds' && !evt.isGround) {
      stage.cameraRig.addShake(0.26);
    }
  },
});

// ---------------------------------------------------------------------------
// Capability Badges & Action Pills
// ---------------------------------------------------------------------------

function renderCapabilityBadges(caps) {
  dom.capBadges.innerHTML = '';
  const badges = [];
  if (Array.isArray(caps.badges) && caps.badges.length > 0) {
    caps.badges.forEach((text, i) => {
      badges.push({ text, accent: i < 2 });
    });
  } else {
    if (caps.locomotion) {
      badges.push({ text: CAP_LABELS.locomotion[caps.locomotion.type] || '试驾', accent: true });
    }
    if (caps.turret) badges.push({ text: CAP_LABELS.turret, accent: false });
    if (caps.weapon) {
      badges.push({ text: CAP_LABELS.weapon[caps.weapon.type] || '射击', accent: true });
    }
    if (caps.character) badges.push({ text: CAP_LABELS.character, accent: true });
  }
  if (badges.length === 0) badges.push({ text: '静态检视', accent: false });

  for (const b of badges) {
    const el = document.createElement('span');
    el.className = b.accent ? 'pt-badge accent' : 'pt-badge';
    el.textContent = b.text;
    dom.capBadges.appendChild(el);
  }
}

function getActiveActionList() {
  if (activeController && typeof activeController.getActionEntries === 'function') {
    return activeController.getActionEntries();
  }
  return [];
}

function renderCharacterActionPills() {
  const actions = getActiveActionList();
  const dragon = isDragonActive();
  dom.charStancePills.innerHTML = '';
  actions.forEach((act, idx) => {
    const btn = document.createElement('button');
    btn.className = 'pt-pill';
    btn.type = 'button';
    btn.dataset.action = act.id;
    btn.disabled = dragon;
    btn.textContent = !dragon && idx < 5 ? `${idx + 1} · ${act.label}` : act.label;
    dom.charStancePills.appendChild(btn);
  });
}

function syncCharacterActionUi(actionId) {
  const actions = getActiveActionList();
  const found = actions.find((a) => a.id === actionId) || actions[0];
  if (!found) return;
  dom.charStanceLabel.textContent = found.label;
  const pills = dom.charStancePills.querySelectorAll('.pt-pill');
  for (const pill of pills) {
    pill.classList.toggle('active', pill.dataset.action === found.id);
  }
}

function selectCharacterAction(actionId, { silent = false } = {}) {
  if (!activeController || typeof activeController.selectAction !== 'function') return;
  if (paused) setPaused(false);
  if (activeController.selectAction(actionId, { restart: true, asUserSelection: true })) {
    syncCharacterActionUi(actionId);
    if (!silent) {
      const label = typeof activeController.getActionLabel === 'function'
        ? activeController.getActionLabel(actionId)
        : actionId;
      showToast(`切换动作：${label}`);
    }
  }
}

function cycleCharacterAction() {
  const actions = getActiveActionList();
  if (actions.length === 0) return;
  const curId = typeof activeController?.getActiveActionId === 'function'
    ? activeController.getActiveActionId()
    : null;
  const curIdx = actions.findIndex((a) => a.id === curId);
  const next = actions[(curIdx + 1) % actions.length];
  selectCharacterAction(next.id);
}

function triggerMeleeAction(slot = 'active') {
  if (!activeController || typeof activeController.triggerMeleeCombo !== 'function') return;
  if (paused) setPaused(false);
  const { hit, clipName } = activeController.triggerMeleeCombo(slot);
  if (clipName) {
    syncCharacterActionUi(clipName);
    if (hit) {
      const label = typeof activeController.getActionLabel === 'function'
        ? activeController.getActionLabel(clipName)
        : clipName;
      showToast(`${label} 命中目标！`);
    }
  }
}

function syncUiForCapabilities(caps) {
  const hasWeapon = Boolean(caps.weapon);
  const supportsTurret = Boolean(activeController && typeof activeController.getTurretDeg === 'function' && (caps.turret || caps.weapon?.muzzleNode === 'PVZ_Pea_Muzzle' || caps.mode === 'weapon'));
  const actions = getActiveActionList();
  const hasChar = actions.length > 0;
  const hasAnimSpeed = Boolean(activeController && typeof activeController.setAnimSpeed === 'function' && activeController.clips?.active);
  const hasLoco = Boolean(caps.locomotion);
  const isUav = caps.locomotion?.type === 'uav';
  const isBiped = caps.locomotion?.type === 'biped';
  const isTracked = caps.locomotion?.type === 'tracked';
  const isDragon = isDragonActive();
  const isMelee = isMeleeBipedActive();
  const isPeashooter = currentAsset?.id === 'plants.peashooter' || currentAsset?.subcategory === 'pvz';
  const supportsBurst = hasWeapon && !isTracked && !isPeashooter;
  const supportsReload = Boolean(activeController && typeof activeController.getReloadProgress === 'function');

  dom.chipHits.classList.toggle('pt-hidden', isDragon);
  dom.btnResetTargets.classList.toggle('pt-hidden', isDragon);

  dom.btnFire.classList.toggle('pt-hidden', !hasWeapon);
  dom.btnFire.textContent = isPeashooter ? '发射豌豆 [Space]' : (isTracked ? '主炮开火 [Space]' : '开火 [Space]');
  dom.btnBurst.classList.toggle('pt-hidden', !supportsBurst);
  dom.btnStrike.classList.toggle('pt-hidden', !isMelee);
  dom.btnCharCycle.classList.toggle('pt-hidden', !hasChar || isTracked);
  dom.btnCharCycle.textContent = isDragon ? '起飞 / 着陆 [Space]' : (isMelee ? '切招 [F]' : '动作切换');
  dom.btnCharCycle.title = isDragon ? '起飞或自动着陆' : '切换下一动作';

  dom.reloadWrap.classList.toggle('pt-hidden', !supportsReload);
  if (supportsReload) {
    dom.reloadWrap.classList.add('pt-hidden');
  }

  dom.secTurret.classList.toggle('pt-hidden', !supportsTurret);
  dom.secCharacter.classList.toggle('pt-hidden', !hasChar);
  dom.animSpeedRow.classList.toggle('pt-hidden', !hasAnimSpeed);
  dom.secLocomotion.classList.toggle('pt-hidden', !hasLoco);
  dom.btnUavUp.classList.toggle('pt-hidden', !isUav && !isDragon);
  dom.btnUavDown.classList.toggle('pt-hidden', !isUav && !isDragon);

  if (supportsTurret) {
    const [minP, maxP] = Array.isArray(caps.turret?.pitchDeg) ? caps.turret.pitchDeg : [-15, 25];
    dom.sliderYaw.value = '0';
    dom.valYaw.textContent = '0°';
    dom.sliderPitch.min = String(minP);
    dom.sliderPitch.max = String(maxP);
    dom.sliderPitch.value = '0';
    dom.valPitch.textContent = '0°';
  }

  if (isBiped) {
    dom.keyHint.textContent = stage.activeWorld === 'chess'
      ? 'WASD 奔跑 · Space 跳跃/攀爬扒檐 · 踩跳垫弹射 · 左键/J/K/E 出招 · V 视角'
      : 'WASD 跑动 · Shift 冲刺 · Space 跳跃 · 左键/J 拳击 · 右键/K 鞭腿 · E/L 肘击 · V 视角';
    dom.locomotionHints.innerHTML =
      '<span><kbd class="pt-kbd">W</kbd><kbd class="pt-kbd">A</kbd><kbd class="pt-kbd">S</kbd><kbd class="pt-kbd">D</kbd> 视角相对跑动</span>'
      + '<span><kbd class="pt-kbd">Shift</kbd> 冲刺</span>'
      + '<span><kbd class="pt-kbd">Space</kbd> 跳跃 / 攀爬扒檐</span>'
      + '<span><kbd class="pt-kbd">J</kbd>/<kbd class="pt-kbd">K</kbd>/<kbd class="pt-kbd">E</kbd> 连招</span>';
  } else if (isDragon) {
    dom.keyHint.textContent = 'Space 起降 · W 巡航 / S 制动 · A/D 转向 · Shift/Ctrl 升降 · V 视角 · R 复位';
    dom.locomotionHints.textContent = '松开 W 后逐渐悬停；Q/E 也可转向。着陆时会自动下降，触地后收势。';
  } else if (isTracked) {
    dom.keyHint.textContent = 'W/S 履带驱动 · A/D 差速转向 · 鼠标/IJKL 炮塔瞄准 · 左键/Space 120mm 主炮 · V 视角 · O 掀顶透视';
    dom.locomotionHints.innerHTML =
      '<span><kbd class="pt-kbd">W</kbd><kbd class="pt-kbd">S</kbd> 前进 / 倒车</span>'
      + '<span><kbd class="pt-kbd">A</kbd><kbd class="pt-kbd">D</kbd> 差速转向（炮塔稳像）</span>'
      + '<span><kbd class="pt-kbd">V</kbd> 追尾 / 炮长1P / 内舱</span>'
      + '<span><kbd class="pt-kbd">O</kbd> 掀顶透视装填</span>';
  } else if (isUav) {
    dom.keyHint.textContent = 'WASD 飞行 · Q/E 偏航 · Shift/Ctrl 升降 · 左键/Space 云台射击 · V 视角 · M 指针锁';
    dom.locomotionHints.innerHTML =
      '<span><kbd class="pt-kbd">W</kbd><kbd class="pt-kbd">A</kbd><kbd class="pt-kbd">S</kbd><kbd class="pt-kbd">D</kbd> 水平飞行</span>'
      + '<span><kbd class="pt-kbd">Q</kbd><kbd class="pt-kbd">E</kbd> 偏航</span>'
      + '<span><kbd class="pt-kbd">Shift</kbd>/<kbd class="pt-kbd">Ctrl</kbd> 升降</span>';
  } else if (isPeashooter) {
    dom.keyHint.textContent = '鼠标瞄准转向 · 左键/Space 发射 3D 豌豆 · 1~3 切换骨骼动作 · V 视角 · M 指针锁';
  } else {
    dom.keyHint.textContent = '拖动鼠标环视 · 滚轮缩放 · 左键/Space 开火 · V 视角 · P 冻结检视 · M 指针锁';
  }

  if (hasChar) {
    dom.charSecTitle.textContent = isDragon ? '飞行姿态' : (hasAnimSpeed ? '骨骼动作演练' : '人物姿态演练');
    renderCharacterActionPills();
    if (hasAnimSpeed) {
      dom.sliderAnimSpeed.value = '1.0';
      dom.valAnimSpeed.textContent = '1.00x';
    }
    syncCharacterActionUi(activeController?.getActiveActionId?.());
  }

  syncCameraModeUi(stage.cameraRig.mode);
}

// ---------------------------------------------------------------------------
// World & Asset Loading Lifecycle
// ---------------------------------------------------------------------------

function unloadCurrentActor() {
  if (activeController) {
    activeController.dispose();
    activeController = null;
  }
  weaponSystem.clearAll();
  stage.cameraRig.setGunnerAnchor(null, null);
  stage.cameraRig.setInteriorAnchor(null, null);

  while (stage.actorRoot.children.length > 0) {
    const child = stage.actorRoot.children[0];
    stage.actorRoot.remove(child);
    disposeObject3D(child);
  }
  stage.actorRoot.position.set(0, 0, 0);
  stage.actorRoot.rotation.set(0, 0, 0);
  stage.actorRoot.rotation.order = 'XYZ';
}

function syncWorldButtons(worldId) {
  dom.btnWorldArena.classList.toggle('active', worldId === 'arena');
  dom.btnWorldChess.classList.toggle('active', worldId === 'chess');
  dom.btnWorldUtsz.classList.toggle('active', worldId === 'utsz');
  dom.btnResetTargets.textContent = worldId === 'utsz' ? '刷新波次 [R]' : '重置靶标 [R]';
  if (currentCaps) {
    syncUiForCapabilities(currentCaps);
  }
}

async function switchWorld(worldId) {
  if (worldSwitching || stage.activeWorld === worldId) return;
  worldSwitching = true;
  if (worldId === 'utsz') {
    setLoading(true, '正在加载深圳大学城 106m 莲花山地形与 20 名特战敌军…');
  } else if (worldId === 'chess') {
    setLoading(true, '正在加载 64m 巨型国际象棋广场与 32 枚大理石棋子…');
  }
  try {
    const spawn = await stage.setWorld(worldId, gltfLoader, (msg) => {
      setLoading(true, msg);
    });
    currentSpawn = {
      x: spawn?.x ?? 0,
      y: spawn?.y ?? 0,
      z: spawn?.z ?? 0,
      yaw: spawn?.yaw ?? 0,
    };
    weaponSystem.clearAll();

    const nextUrl = new URL(window.location.href);
    if (worldId === 'arena') nextUrl.searchParams.delete('world');
    else nextUrl.searchParams.set('world', worldId);
    window.history.replaceState({}, '', nextUrl.toString());

    syncWorldButtons(worldId);
    if (activeController && typeof activeController.placeAtSpawn === 'function') {
      activeController.placeAtSpawn(currentSpawn);
    }
    stage.frameActor(stage.actorRoot, { yaw: currentSpawn.yaw, caps: currentCaps });
    setLoading(false);
    showToast(worldId === 'utsz'
      ? '已进入深圳大学城 106m 莲花山开放世界！'
      : (worldId === 'chess'
        ? '已进入 64m 巨型国际象棋跑酷广场！攀爬梯子、扒檐登台或踩跳垫弹射'
        : '已返回 160m 开放跑酷训练广场'));
  } catch (err) {
    console.error('[Playtest] World switch failed:', err);
    setLoading(false);
    showToast(`场景切换失败：${err.message || err}`);
  } finally {
    worldSwitching = false;
  }
}

function populateAssetSelect(selectedId) {
  const allAssets = Object.values(manifestAssets);
  const interactive = allAssets.filter((a) => isInteractiveAsset(a));
  const list = [...interactive];

  if (selectedId && manifestAssets[selectedId] && !list.some((a) => a.id === selectedId)) {
    list.push(manifestAssets[selectedId]);
  }

  dom.assetSelect.innerHTML = '';
  for (const asset of list) {
    const opt = document.createElement('option');
    opt.value = asset.id;
    opt.textContent = isInteractiveAsset(asset) ? asset.name : `${asset.name}（静态）`;
    dom.assetSelect.appendChild(opt);
  }
  if (selectedId && manifestAssets[selectedId]) {
    dom.assetSelect.value = selectedId;
  }
}

async function selectAsset(assetId) {
  const asset = manifestAssets[assetId];
  if (!asset) {
    showToast(`未找到资产：${assetId}`);
    return;
  }

  const myToken = ++loadToken;
  currentAsset = asset;
  dom.assetName.textContent = asset.name;
  dom.backLink.href = `./gallery.html?asset=${encodeURIComponent(asset.id)}`;

  const nextUrl = new URL(window.location.href);
  nextUrl.searchParams.set('asset', asset.id);
  window.history.replaceState({}, '', nextUrl.toString());

  populateAssetSelect(asset.id);
  setLoading(true, `正在加载 ${asset.name}…`);

  try {
    const gltf = await gltfLoader.loadAsync(asset.url);
    if (myToken !== loadToken) {
      disposeObject3D(gltf.scene);
      return;
    }

    unloadCurrentActor();
    stage.cameraRig.setMode('chase');

    const modelRoot = gltf.scene;
    const animations = gltf.animations || [];
    const caps = resolveCapabilities(asset, animations);
    currentCaps = caps;

    modelRoot.traverse((obj) => {
      if (obj.isMesh) {
        obj.castShadow = true;
        obj.receiveShadow = true;
      }
    });

    // Align base foot minY cleanly for non-UAV, non-mounted models
    const box = new THREE.Box3().setFromObject(modelRoot);
    const minY = Number.isFinite(box.min.y) ? box.min.y : 0;
    const isUav = caps.locomotion?.type === 'uav';
    const isMountedWeapon = typeof caps.mountHeight === 'number' || caps.mode === 'weapon';
    if (!isUav && !isMountedWeapon && (minY < -0.02 || minY > 0.05)) {
      modelRoot.position.y = -minY;
    }

    stage.actorRoot.add(modelRoot);

    const controller = createControllerForAsset({
      asset,
      caps,
      root: stage.actorRoot,
      modelRoot,
      animations,
      weaponSystem,
      cameraRig: stage.cameraRig,
      rangeStage: stage,
      gltfLoader,
    });

    if (typeof controller.init === 'function') {
      await controller.init();
      if (myToken !== loadToken) {
        controller.dispose();
        return;
      }
    }

    activeController = controller;
    if (typeof activeController.placeAtSpawn === 'function') {
      activeController.placeAtSpawn(currentSpawn);
    }
    stage.frameActor(stage.actorRoot, { yaw: currentSpawn.yaw, caps });

    renderCapabilityBadges(caps);
    syncUiForCapabilities(caps);
    if (paused) setPaused(false);
    setLoading(false);
  } catch (err) {
    if (myToken !== loadToken) return;
    console.error('[Playtest] Failed to load asset:', err);
    setLoading(false);
    showToast(`模型加载失败：${err.message || err}`);
  }
}

// ---------------------------------------------------------------------------
// Input & UI Event Bindings
// ---------------------------------------------------------------------------

function bindEvents() {
  // World switcher
  dom.btnWorldArena.addEventListener('click', () => switchWorld('arena'));
  dom.btnWorldChess.addEventListener('click', () => switchWorld('chess'));
  dom.btnWorldUtsz.addEventListener('click', () => switchWorld('utsz'));

  // Asset switcher
  dom.assetSelect.addEventListener('change', (e) => {
    selectAsset(e.target.value);
    dom.assetSelect.blur();
  });

  // Canvas combat mouse bindings
  dom.viewport.addEventListener('contextmenu', (e) => e.preventDefault());
  dom.viewport.addEventListener('pointerup', (e) => {
    if (paused || !activeController) return;
    if (e.button === 0) {
      if (!stage.cameraRig.isPointerLocked && stage.cameraRig.wasRecentDrag()) return;
      if (isMeleeBipedActive()) {
        triggerMeleeAction('boxing');
      } else if (currentCaps?.weapon) {
        activeController.fire();
      }
    } else if (e.button === 2) {
      if (isMeleeBipedActive()) {
        triggerMeleeAction('kick');
      }
    }
  });

  // Primary dock actions
  dom.btnFire.addEventListener('click', () => {
    if (!activeController) return;
    if (paused) setPaused(false);
    activeController.fire();
  });

  dom.btnBurst.addEventListener('click', () => {
    if (!activeController) return;
    if (paused) setPaused(false);
    if (typeof activeController.triggerBurst === 'function') {
      activeController.triggerBurst(currentCaps?.weapon?.burstCount || 3);
    } else {
      activeController.fire();
    }
  });

  dom.btnStrike.addEventListener('click', () => {
    triggerMeleeAction('active');
  });

  dom.btnCharCycle.addEventListener('click', () => {
    if (!activeController) return;
    if (isDragonActive()) {
      if (paused) setPaused(false);
      activeController.toggleFlight();
      return;
    }
    cycleCharacterAction();
  });

  dom.btnCamMode.addEventListener('click', () => {
    dom.btnCamMode.blur();
    stage.cameraRig.cycleMode();
  });

  dom.btnToggleCutaway.addEventListener('click', () => {
    dom.btnToggleCutaway.blur();
    if (!activeController || typeof activeController.toggleCutaway !== 'function') return;
    const isOpen = activeController.toggleCutaway();
    syncCutawayButtonUi();
    showToast(isOpen ? '已掀开炮塔顶甲 · 透视 120 mm 机械装填仓' : '已合上炮塔顶甲');
  });

  dom.btnTogglePause.addEventListener('click', () => {
    setPaused(!paused);
  });

  dom.btnResetTargets.addEventListener('click', () => {
    stage.resetTargets();
    showToast(stage.activeWorld === 'utsz' ? '特战敌军波次已刷新' : '训练靶标已复位');
  });

  dom.btnPointerLock.addEventListener('click', () => {
    stage.cameraRig.togglePointerLock();
  });

  dom.btnTogglePopover.addEventListener('click', (e) => {
    e.stopPropagation();
    setPopoverOpen(!popoverOpen);
  });

  document.addEventListener('click', (e) => {
    if (!popoverOpen) return;
    if (!dom.popover.contains(e.target) && !dom.btnTogglePopover.contains(e.target)) {
      setPopoverOpen(false);
    }
  });

  // Turret / gimbal sliders
  for (const sl of [dom.sliderYaw, dom.sliderPitch]) {
    sl.addEventListener('pointerdown', () => { sliderDragging = true; });
    sl.addEventListener('pointerup', () => { sliderDragging = false; });
    sl.addEventListener('change', () => { sliderDragging = false; });
  }

  dom.sliderYaw.addEventListener('input', () => {
    const val = Number(dom.sliderYaw.value);
    dom.valYaw.textContent = `${val}°`;
    if (activeController && typeof activeController.setTurretTargetDeg === 'function') {
      activeController.setTurretTargetDeg(val, undefined);
    }
  });

  dom.sliderPitch.addEventListener('input', () => {
    const val = Number(dom.sliderPitch.value);
    dom.valPitch.textContent = `${val}°`;
    if (activeController && typeof activeController.setTurretTargetDeg === 'function') {
      activeController.setTurretTargetDeg(undefined, val);
    }
  });

  dom.btnTurretCenter.addEventListener('click', () => {
    dom.sliderYaw.value = '0';
    dom.valYaw.textContent = '0°';
    dom.sliderPitch.value = '0';
    dom.valPitch.textContent = '0°';
    if (activeController && typeof activeController.centerTurret === 'function') {
      activeController.centerTurret();
    }
  });

  // Character / skeletal action pills & speed slider
  dom.charStancePills.addEventListener('click', (e) => {
    const btn = e.target.closest('.pt-pill[data-action]');
    if (!btn) return;
    selectCharacterAction(btn.dataset.action, { silent: true });
  });

  dom.sliderAnimSpeed.addEventListener('input', () => {
    if (activeController && typeof activeController.setAnimSpeed === 'function') {
      const rate = activeController.setAnimSpeed(Number(dom.sliderAnimSpeed.value));
      dom.valAnimSpeed.textContent = `${rate.toFixed(2)}x`;
    }
  });

  // Locomotion buttons
  dom.btnResetPos.addEventListener('click', () => {
    if (activeController && typeof activeController.resetPosition === 'function') {
      activeController.resetPosition();
      stage.frameActor(stage.actorRoot, { yaw: currentSpawn.yaw, caps: currentCaps });
      showToast('已重置到出生点');
    }
  });

  const bindHold = (el, key) => {
    el.addEventListener('pointerdown', () => { inputState[key] = true; });
    el.addEventListener('pointerup', () => { inputState[key] = false; });
    el.addEventListener('pointerleave', () => { inputState[key] = false; });
    el.addEventListener('pointercancel', () => { inputState[key] = false; });
  };
  bindHold(dom.btnUavUp, 'up');
  bindHold(dom.btnUavDown, 'down');

  // Lighting presets
  dom.lightingPills.addEventListener('click', (e) => {
    const btn = e.target.closest('.pt-pill[data-light]');
    if (!btn) return;
    const preset = btn.dataset.light;
    stage.setLightingPreset(preset);
    const pills = dom.lightingPills.querySelectorAll('.pt-pill');
    for (const p of pills) p.classList.toggle('active', p === btn);
  });

  // Keyboard shortcuts
  window.addEventListener('keydown', (e) => {
    const tag = e.target?.tagName;
    if (tag === 'INPUT' || tag === 'TEXTAREA') {
      if (e.code === 'Escape') setPopoverOpen(false);
      return;
    }

    if (e.code === 'Escape') {
      if (popoverOpen) setPopoverOpen(false);
      return;
    }
    if (e.code === 'KeyM' && !e.repeat) {
      e.preventDefault();
      stage.cameraRig.togglePointerLock();
      return;
    }
    if (e.code === 'KeyV' && !e.repeat) {
      e.preventDefault();
      stage.cameraRig.cycleMode();
      return;
    }
    if (e.code === 'KeyO' && !e.repeat) {
      if (activeController && typeof activeController.toggleCutaway === 'function') {
        e.preventDefault();
        const isOpen = activeController.toggleCutaway();
        syncCutawayButtonUi();
        showToast(isOpen ? '已掀开炮塔顶甲 · 透视 120 mm 机械装填仓' : '已合上炮塔顶甲');
      }
      return;
    }
    if (e.code === 'KeyP' && !e.repeat) {
      e.preventDefault();
      setPaused(!paused);
      return;
    }
    if (e.code === 'KeyR' && !e.repeat) {
      e.preventDefault();
      if (isDragonActive()) {
        activeController?.resetPosition?.();
        showToast('已回到起飞点');
        return;
      }
      stage.resetTargets();
      showToast(stage.activeWorld === 'utsz' ? '特战敌军波次已刷新' : '训练靶标已复位');
      return;
    }
    if (e.code === 'Space') {
      e.preventDefault();
      if (!paused && activeController) {
        if (isDragonActive()) {
          if (!e.repeat) activeController.toggleFlight();
        } else if (currentCaps?.locomotion?.type === 'biped') {
          if (!e.repeat) activeController.triggerJump?.();
        } else {
          activeController.fire();
        }
      }
      return;
    }
    if (e.code === 'KeyF' && !isDragonActive()) {
      e.preventDefault();
      if (!paused && activeController) {
        if (isMeleeBipedActive()) {
          if (!e.repeat) cycleCharacterAction();
        } else if (typeof activeController.setAutoFire === 'function') {
          activeController.setAutoFire(true);
        } else {
          activeController.fire();
        }
      }
      return;
    }

    // Melee combo keys for Biped vs Turret override keys for Tank/UAV/Turret
    if (isMeleeBipedActive()) {
      if (e.code === 'KeyJ' && !e.repeat && !paused) { triggerMeleeAction('boxing'); return; }
      if (e.code === 'KeyK' && !e.repeat && !paused) { triggerMeleeAction('kick'); return; }
      if ((e.code === 'KeyE' || e.code === 'KeyL') && !e.repeat && !paused) {
        triggerMeleeAction('elbow');
        return;
      }
    } else if (activeController && typeof activeController.setTurretTargetDeg === 'function') {
      if (e.code === 'KeyJ') { inputState.turretLeft = true; return; }
      if (e.code === 'KeyL') { inputState.turretRight = true; return; }
      if (e.code === 'KeyI') { inputState.turretUp = true; return; }
      if (e.code === 'KeyK') { inputState.turretDown = true; return; }
    }

    if (e.code.startsWith('Digit') && !e.repeat && !isDragonActive()) {
      const idx = Number(e.code.slice(5)) - 1;
      const actions = getActiveActionList();
      if (idx >= 0 && idx < actions.length) {
        e.preventDefault();
        selectCharacterAction(actions[idx].id);
        return;
      }
    }

    switch (e.code) {
      case 'KeyW': inputState.forward = true; break;
      case 'KeyS': inputState.backward = true; break;
      case 'KeyA': inputState.left = true; break;
      case 'KeyD': inputState.right = true; break;
      case 'KeyQ': inputState.yawLeft = true; break;
      case 'KeyE': inputState.yawRight = true; break;
      case 'ShiftLeft':
      case 'ShiftRight':
        inputState.sprint = true;
        inputState.up = true;
        break;
      case 'ControlLeft':
      case 'ControlRight':
        inputState.down = true;
        break;
      default: break;
    }
  });

  window.addEventListener('keyup', (e) => {
    if (e.code === 'KeyF' && activeController && typeof activeController.setAutoFire === 'function') {
      activeController.setAutoFire(false);
    }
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
      default: break;
    }
  });

  window.addEventListener('blur', () => {
    if (activeController && typeof activeController.setAutoFire === 'function') {
      activeController.setAutoFire(false);
    }
    for (const k of Object.keys(inputState)) inputState[k] = false;
  });
}

// ---------------------------------------------------------------------------
// Main Animation & Telemetry Loop
// ---------------------------------------------------------------------------

let lastTime = performance.now();
let hudAccum = 0;

function tick(now) {
  requestAnimationFrame(tick);
  const dt = Math.min((now - lastTime) / 1000, 0.1);
  lastTime = now;

  const step = Math.min(dt, 0.05);

  if (!paused) {
    elapsedSec += step;
    if (activeController) {
      activeController.update(step, inputState);
    }
    weaponSystem.update(step, stage);
    stage.updateWorld(step, elapsedSec, stage.actorRoot.position);
  }

  // Camera ALWAYS updates so user can inspect frozen actors smoothly while paused
  const headingYaw = activeController ? activeController.getHeadingYaw() : 0;
  const speedMps = activeController ? activeController.getSpeed() : 0;
  stage.updateCamera(step, paused, headingYaw, speedMps);
  stage.render();

  hudAccum += dt;
  if (hudAccum >= 0.06) {
    hudAccum = 0;
    dom.chipSpeed.textContent = `速度 ${speedMps.toFixed(1)} m/s`;

    const statusText = paused
      ? '已冻结'
      : (activeController ? activeController.getStatusText() : '就绪');
    dom.stateText.textContent = statusText;

    let isFiringMode = false;
    if (!paused && activeController) {
      if (typeof activeController.getStatusMode === 'function') {
        isFiringMode = activeController.getStatusMode() === 'firing';
      } else if (typeof activeController.getReloadProgress === 'function') {
        isFiringMode = activeController.getReloadProgress() < 0.999;
      }
    }
    dom.chipState.classList.toggle('paused', paused);
    dom.chipState.classList.toggle('firing', isFiringMode);

    // Sync dragon flight state badge
    if (isDragonActive() && activeController?.clips?.activeClip) {
      const lbl = activeController.getActionLabel(activeController.clips.activeClip);
      if (dom.charStanceLabel.textContent !== lbl) {
        syncCharacterActionUi(activeController.clips.activeClip);
      }
    }

    // Sync M1A1 120 mm reload progress bar
    if (activeController && typeof activeController.getReloadProgress === 'function') {
      const prog = activeController.getReloadProgress();
      const showBar = prog < 0.999;
      dom.reloadWrap.classList.toggle('pt-hidden', !showBar);
      if (showBar) {
        const pct = Math.max(0, Math.min(100, Math.round(prog * 100)));
        dom.reloadFill.style.width = `${pct}%`;
        dom.reloadLabel.textContent = prog <= 0.001
          ? '120 mm 主炮击发 · 液压制退复进中'
          : `120 mm 机械装填中 ${pct}%`;
      }
    } else {
      dom.reloadWrap.classList.add('pt-hidden');
    }

    // Sync Gunner 1P optical reticle telemetry
    if (stage.cameraRig.mode === 'gunner') {
      dom.reticleZoom.textContent = `GPS 1P · FOV ${Math.round(stage.camera.fov)}°`;
      dom.reticleStatus.textContent = statusText;
    }

    // Sync live turret/gimbal angles into popover sliders when user isn't dragging them
    if (activeController && typeof activeController.getTurretDeg === 'function' && !sliderDragging) {
      const { yawDeg, pitchDeg } = activeController.getTurretDeg();
      dom.sliderYaw.value = String(yawDeg);
      dom.valYaw.textContent = `${yawDeg}°`;
      dom.sliderPitch.value = String(pitchDeg);
      dom.valPitch.textContent = `${pitchDeg}°`;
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
    const resp = await fetch('./assets/manifest.json', { cache: 'no-store' });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const manifest = await resp.json();
    manifestAssets = manifest.assets || {};

    const params = new URLSearchParams(window.location.search);
    const requested = params.get('asset');
    const requestedWorld = params.get('world');
    let initialId = requested && manifestAssets[requested] ? requested : null;
    if (!initialId) {
      if (manifestAssets['vehicles.m1a1']) {
        initialId = 'vehicles.m1a1';
      } else if (manifestAssets['robots.athletic_humanoid']) {
        initialId = 'robots.athletic_humanoid';
      } else {
        const firstInteractive = Object.values(manifestAssets).find((a) => isInteractiveAsset(a));
        initialId = firstInteractive?.id || Object.keys(manifestAssets)[0];
      }
    }

    if (initialId) {
      await selectAsset(initialId);
      if (requestedWorld === 'utsz' || requestedWorld === 'chess') {
        await switchWorld(requestedWorld);
      }
    } else {
      setLoading(false);
      showToast('清单中未发现可用资产');
    }
  } catch (err) {
    console.error('[Playtest] Boot failed:', err);
    setLoading(false);
    showToast(`清单加载失败：${err.message || err}`);
  }
}

boot();
