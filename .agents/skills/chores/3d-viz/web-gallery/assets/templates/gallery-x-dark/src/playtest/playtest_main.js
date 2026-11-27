import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { RangeStage } from './range_stage.js';
import { BehaviorRuntime, isInteractiveAsset } from './behavior_runtime.js';

const STANCES = [
  { id: 'idle', label: '待机' },
  { id: 'patrol', label: '巡逻' },
  { id: 'aim', label: '抬枪瞄准' },
  { id: 'shoot', label: '三连发射击' },
  { id: 'collapsed', label: '倒地' },
];

const CAP_LABELS = {
  locomotion: { tracked: '履带试驾', uav: '八旋翼飞行' },
  turret: '炮塔 / 云台',
  weapon: { cannon: '主炮射击', mg: '机枪连射', rifle: '步枪射击' },
  character: '关节姿态',
};

const dom = {
  viewport: document.getElementById('pt-viewport'),
  backLink: document.getElementById('pt-back-link'),
  assetName: document.getElementById('pt-asset-name'),
  capBadges: document.getElementById('pt-cap-badges'),
  assetSelect: document.getElementById('pt-asset-select'),
  chipHits: document.getElementById('pt-chip-hits'),
  chipSpeed: document.getElementById('pt-chip-speed'),
  chipState: document.getElementById('pt-chip-state'),
  stateText: document.getElementById('pt-state-text'),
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
  charStanceLabel: document.getElementById('char-stance-label'),
  charStancePills: document.getElementById('char-stance-pills'),
  secLocomotion: document.getElementById('sec-locomotion'),
  btnUavUp: document.getElementById('btn-uav-up'),
  btnUavDown: document.getElementById('btn-uav-down'),
  btnResetPos: document.getElementById('btn-reset-pos'),
  locomotionHints: document.getElementById('locomotion-hints'),
  lightingPills: document.getElementById('lighting-pills'),
  btnFire: document.getElementById('btn-fire'),
  btnBurst: document.getElementById('btn-burst'),
  btnCharCycle: document.getElementById('btn-char-cycle'),
  btnTogglePause: document.getElementById('btn-toggle-pause'),
  btnResetTargets: document.getElementById('btn-reset-targets'),
  btnTogglePopover: document.getElementById('btn-toggle-popover'),
};

let manifestAssets = {};
let currentAssetId = null;
let paused = false;
let popoverOpen = false;
let toastTimer = null;
let loadToken = 0;

function showToast(msg) {
  dom.toast.textContent = msg;
  dom.toast.classList.add('visible');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    dom.toast.classList.remove('visible');
  }, 1900);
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
  showToast(paused ? '仿真已冻结 · 可自由环绕检视' : '仿真已恢复');
}

const stage = new RangeStage(dom.viewport, {
  onHitChange(hits, total) {
    dom.chipHits.textContent = `命中 ${hits} / ${total}`;
    dom.chipHits.classList.toggle('hit-all', hits >= total && total > 0);
    if (hits >= total && total > 0) {
      showToast(`全部 ${total} 个钢板靶标命中！按 R 重置`);
    }
  },
});

const gltfLoader = new GLTFLoader();
const runtime = new BehaviorRuntime(stage, gltfLoader);

function renderCapabilityBadges(caps) {
  dom.capBadges.innerHTML = '';
  const badges = [];
  if (caps.locomotion) {
    badges.push({
      text: CAP_LABELS.locomotion[caps.locomotion.type] || '试驾',
      accent: true,
    });
  }
  if (caps.turret) {
    badges.push({ text: CAP_LABELS.turret, accent: false });
  }
  if (caps.weapon) {
    badges.push({
      text: CAP_LABELS.weapon[caps.weapon.type] || '射击',
      accent: true,
    });
  }
  if (caps.character) {
    badges.push({ text: CAP_LABELS.character, accent: true });
  }
  if (badges.length === 0) {
    badges.push({ text: '静态检视', accent: false });
  }

  for (const b of badges) {
    const el = document.createElement('span');
    el.className = b.accent ? 'pt-badge accent' : 'pt-badge';
    el.textContent = b.text;
    dom.capBadges.appendChild(el);
  }
}

function syncUiForCapabilities(caps) {
  const hasWeapon = Boolean(caps.weapon);
  const hasTurret = Boolean(caps.turret);
  const hasChar = Boolean(caps.character);
  const hasLoco = Boolean(caps.locomotion);
  const isUav = caps.locomotion?.type === 'uav';

  // Primary dock buttons
  dom.btnFire.classList.toggle('pt-hidden', !hasWeapon);
  dom.btnBurst.classList.toggle('pt-hidden', !hasWeapon);
  dom.btnCharCycle.classList.toggle('pt-hidden', !hasChar);

  // Popover sections
  dom.secTurret.classList.toggle('pt-hidden', !hasTurret);
  dom.secCharacter.classList.toggle('pt-hidden', !hasChar);
  dom.secLocomotion.classList.toggle('pt-hidden', !hasLoco);
  dom.btnUavUp.classList.toggle('pt-hidden', !isUav);
  dom.btnUavDown.classList.toggle('pt-hidden', !isUav);

  if (hasTurret) {
    const [minP, maxP] = Array.isArray(caps.turret.pitchDeg) ? caps.turret.pitchDeg : [-15, 25];
    dom.sliderYaw.value = '0';
    dom.valYaw.textContent = '0°';
    dom.sliderPitch.min = String(minP);
    dom.sliderPitch.max = String(maxP);
    dom.sliderPitch.value = '0';
    dom.valPitch.textContent = '0°';
  }

  if (hasLoco) {
    dom.locomotionHints.innerHTML = isUav
      ? '<span><kbd class="pt-kbd">W</kbd><kbd class="pt-kbd">A</kbd><kbd class="pt-kbd">S</kbd><kbd class="pt-kbd">D</kbd> 水平飞行</span>'
        + '<span><kbd class="pt-kbd">Q</kbd><kbd class="pt-kbd">E</kbd> 偏航</span>'
        + '<span><kbd class="pt-kbd">Shift</kbd>/<kbd class="pt-kbd">Ctrl</kbd> 升降</span>'
      : '<span><kbd class="pt-kbd">W</kbd><kbd class="pt-kbd">S</kbd> 前进 / 倒车</span>'
        + '<span><kbd class="pt-kbd">A</kbd><kbd class="pt-kbd">D</kbd> 原地转向</span>';
  }

  if (hasChar) {
    syncCharacterStanceUi('idle');
  }
}

function syncCharacterStanceUi(stanceId) {
  const found = STANCES.find((s) => s.id === stanceId) || STANCES[0];
  dom.charStanceLabel.textContent = found.label;
  const pills = dom.charStancePills.querySelectorAll('.pt-pill');
  for (const pill of pills) {
    pill.classList.toggle('active', pill.dataset.stance === found.id);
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
  currentAssetId = asset.id;
  dom.assetName.textContent = asset.name;
  dom.backLink.href = `./gallery.html?asset=${encodeURIComponent(asset.id)}`;

  const nextUrl = new URL(window.location.href);
  nextUrl.searchParams.set('asset', asset.id);
  window.history.replaceState({}, '', nextUrl.toString());

  populateAssetSelect(asset.id);
  setLoading(true, `正在加载 ${asset.name}…`);

  try {
    const caps = await runtime.loadAsset(asset);
    if (myToken !== loadToken) return;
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

function bindEvents() {
  // Asset switcher
  dom.assetSelect.addEventListener('change', (e) => {
    selectAsset(e.target.value);
    dom.assetSelect.blur();
  });

  // Primary dock actions
  dom.btnFire.addEventListener('click', () => {
    if (paused) setPaused(false);
    runtime.fireSingle();
  });

  dom.btnBurst.addEventListener('click', () => {
    if (paused) setPaused(false);
    runtime.triggerBurst(3);
  });

  dom.btnCharCycle.addEventListener('click', () => {
    if (paused) setPaused(false);
    const curIdx = STANCES.findIndex((s) => s.id === runtime.char.stance);
    const next = STANCES[(curIdx + 1) % STANCES.length];
    runtime.setCharacterStance(next.id);
    syncCharacterStanceUi(next.id);
    showToast(`姿态切换：${next.label}`);
  });

  dom.btnTogglePause.addEventListener('click', () => {
    setPaused(!paused);
  });

  dom.btnResetTargets.addEventListener('click', () => {
    stage.resetTargets();
    showToast('靶标已复位');
  });

  dom.btnTogglePopover.addEventListener('click', (e) => {
    e.stopPropagation();
    setPopoverOpen(!popoverOpen);
  });

  // Close popover on outside click
  document.addEventListener('click', (e) => {
    if (!popoverOpen) return;
    if (!dom.popover.contains(e.target) && !dom.btnTogglePopover.contains(e.target)) {
      setPopoverOpen(false);
    }
  });

  // Turret controls
  dom.sliderYaw.addEventListener('input', () => {
    const val = Number(dom.sliderYaw.value);
    dom.valYaw.textContent = `${val}°`;
    runtime.setTurretYawDeg(val);
  });

  dom.sliderPitch.addEventListener('input', () => {
    const val = Number(dom.sliderPitch.value);
    dom.valPitch.textContent = `${val}°`;
    runtime.setTurretPitchDeg(val);
  });

  dom.btnTurretCenter.addEventListener('click', () => {
    dom.sliderYaw.value = '0';
    dom.valYaw.textContent = '0°';
    dom.sliderPitch.value = '0';
    dom.valPitch.textContent = '0°';
    runtime.centerTurret();
  });

  // Character stances
  dom.charStancePills.addEventListener('click', (e) => {
    const btn = e.target.closest('.pt-pill[data-stance]');
    if (!btn) return;
    if (paused) setPaused(false);
    const stance = btn.dataset.stance;
    runtime.setCharacterStance(stance);
    syncCharacterStanceUi(stance);
  });

  // Locomotion buttons
  dom.btnResetPos.addEventListener('click', () => {
    runtime.resetPosition();
    showToast('载具位置已重置');
  });

  const bindHold = (el, key) => {
    el.addEventListener('pointerdown', () => { runtime.input[key] = true; });
    el.addEventListener('pointerup', () => { runtime.input[key] = false; });
    el.addEventListener('pointerleave', () => { runtime.input[key] = false; });
    el.addEventListener('pointercancel', () => { runtime.input[key] = false; });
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
    if (e.code === 'KeyP' && !e.repeat) {
      e.preventDefault();
      setPaused(!paused);
      return;
    }
    if (e.code === 'KeyR' && !e.repeat) {
      e.preventDefault();
      stage.resetTargets();
      showToast('靶标已复位');
      return;
    }
    if (e.code === 'Space') {
      e.preventDefault();
      if (!paused) runtime.fireSingle();
      return;
    }
    if (e.code === 'KeyF') {
      e.preventDefault();
      if (!paused) runtime.setAutoFire(true);
      return;
    }

    switch (e.code) {
      case 'KeyW': runtime.input.forward = true; break;
      case 'KeyS': runtime.input.backward = true; break;
      case 'KeyA': runtime.input.left = true; break;
      case 'KeyD': runtime.input.right = true; break;
      case 'KeyQ': runtime.input.yawLeft = true; break;
      case 'KeyE': runtime.input.yawRight = true; break;
      case 'ShiftLeft':
      case 'ShiftRight': runtime.input.up = true; break;
      case 'ControlLeft':
      case 'ControlRight': runtime.input.down = true; break;
      default: break;
    }
  });

  window.addEventListener('keyup', (e) => {
    if (e.code === 'KeyF') runtime.setAutoFire(false);
    switch (e.code) {
      case 'KeyW': runtime.input.forward = false; break;
      case 'KeyS': runtime.input.backward = false; break;
      case 'KeyA': runtime.input.left = false; break;
      case 'KeyD': runtime.input.right = false; break;
      case 'KeyQ': runtime.input.yawLeft = false; break;
      case 'KeyE': runtime.input.yawRight = false; break;
      case 'ShiftLeft':
      case 'ShiftRight': runtime.input.up = false; break;
      case 'ControlLeft':
      case 'ControlRight': runtime.input.down = false; break;
      default: break;
    }
  });

  window.addEventListener('blur', () => {
    runtime.setAutoFire(false);
    for (const k of Object.keys(runtime.input)) runtime.input[k] = false;
  });
}

let lastTime = performance.now();
let hudAccum = 0;

function tick(now) {
  requestAnimationFrame(tick);
  const dt = Math.min((now - lastTime) / 1000, 0.1);
  lastTime = now;

  runtime.update(dt, paused);
  stage.render();

  hudAccum += dt;
  if (hudAccum >= 0.08) {
    hudAccum = 0;
    const speed = runtime.getSpeedMetersPerSec();
    dom.chipSpeed.textContent = `速度 ${speed.toFixed(1)} m/s`;

    const st = runtime.getStatusSummary(paused);
    dom.stateText.textContent = st.text;
    dom.chipState.classList.toggle('paused', st.mode === 'paused');
    dom.chipState.classList.toggle('firing', st.mode === 'firing');
  }
}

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
    let initialId = requested && manifestAssets[requested] ? requested : null;
    if (!initialId) {
      if (manifestAssets['vehicles.m1a1']) {
        initialId = 'vehicles.m1a1';
      } else {
        const firstInteractive = Object.values(manifestAssets).find((a) => isInteractiveAsset(a));
        initialId = firstInteractive?.id || Object.keys(manifestAssets)[0];
      }
    }

    if (initialId) {
      await selectAsset(initialId);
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
