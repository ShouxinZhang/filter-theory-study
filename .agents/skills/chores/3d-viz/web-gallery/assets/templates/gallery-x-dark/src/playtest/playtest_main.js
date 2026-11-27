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
  locomotion: { tracked: '履带试驾', uav: '八旋翼飞行', biped: '自由跑跳' },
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
  btnFire: document.getElementById('btn-fire'),
  btnBurst: document.getElementById('btn-burst'),
  btnStrike: document.getElementById('btn-strike'),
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
  if (Array.isArray(caps.badges) && caps.badges.length > 0) {
    caps.badges.forEach((text, i) => {
      badges.push({ text, accent: i < 2 });
    });
  } else {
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

function getActiveActionList() {
  if (runtime.clips.active) {
    return runtime.getClipEntries();
  }
  if (runtime.char.active) {
    return STANCES;
  }
  return [];
}

function renderCharacterActionPills() {
  const actions = getActiveActionList();
  dom.charStancePills.innerHTML = '';
  actions.forEach((act, idx) => {
    const btn = document.createElement('button');
    btn.className = 'pt-pill';
    btn.type = 'button';
    btn.dataset.action = act.id;
    btn.textContent = idx < 5 ? `${idx + 1} · ${act.label}` : act.label;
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
  if (paused) setPaused(false);
  if (runtime.clips.active) {
    if (runtime.setCharacterAction(actionId, { restart: true, asUserSelection: true })) {
      syncCharacterActionUi(actionId);
      if (!silent) {
        const label = runtime.clips.clipLabels[actionId] || actionId;
        showToast(`切换动作：${label}`);
      }
    }
  } else if (runtime.char.active) {
    runtime.setCharacterStance(actionId);
    syncCharacterActionUi(actionId);
    if (!silent) {
      const found = STANCES.find((s) => s.id === actionId);
      if (found) showToast(`姿态切换：${found.label}`);
    }
  }
}

function cycleCharacterAction() {
  const actions = getActiveActionList();
  if (actions.length === 0) return;
  const curId = runtime.clips.active
    ? (runtime.clips.selectedClip || runtime.clips.activeClip)
    : runtime.char.stance;
  const curIdx = actions.findIndex((a) => a.id === curId);
  const next = actions[(curIdx + 1) % actions.length];
  selectCharacterAction(next.id);
}

function triggerMeleeAction() {
  if (paused) setPaused(false);
  const { hit, clipName } = runtime.triggerMeleeStrike();
  if (clipName) {
    syncCharacterActionUi(clipName);
    const label = runtime.clips.clipLabels[clipName] || clipName;
    if (hit) {
      showToast(`${label} 命中钢板靶标！`);
    }
  }
}

function syncUiForCapabilities(caps) {
  const hasWeapon = Boolean(caps.weapon);
  const hasTurret = Boolean(caps.turret);
  const hasClips = runtime.clips.active;
  const hasChar = hasClips || runtime.char.active;
  const hasLoco = Boolean(caps.locomotion);
  const isUav = caps.locomotion?.type === 'uav';
  const isBiped = caps.locomotion?.type === 'biped';
  const isMeleeClips = hasClips && !hasWeapon;

  // Primary dock buttons (strictly single-row)
  dom.btnFire.classList.toggle('pt-hidden', !hasWeapon);
  dom.btnBurst.classList.toggle('pt-hidden', !hasWeapon);
  dom.btnStrike.classList.toggle('pt-hidden', !isMeleeClips);
  dom.btnCharCycle.classList.toggle('pt-hidden', !hasChar);
  dom.btnCharCycle.textContent = isMeleeClips ? '切招 [F]' : '动作切换';

  // Popover sections
  dom.secTurret.classList.toggle('pt-hidden', !hasTurret);
  dom.secCharacter.classList.toggle('pt-hidden', !hasChar);
  dom.animSpeedRow.classList.toggle('pt-hidden', !hasClips);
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
    if (isUav) {
      dom.locomotionHints.innerHTML =
        '<span><kbd class="pt-kbd">W</kbd><kbd class="pt-kbd">A</kbd><kbd class="pt-kbd">S</kbd><kbd class="pt-kbd">D</kbd> 水平飞行</span>'
        + '<span><kbd class="pt-kbd">Q</kbd><kbd class="pt-kbd">E</kbd> 偏航</span>'
        + '<span><kbd class="pt-kbd">Shift</kbd>/<kbd class="pt-kbd">Ctrl</kbd> 升降</span>';
    } else if (isBiped) {
      dom.locomotionHints.innerHTML =
        '<span><kbd class="pt-kbd">W</kbd><kbd class="pt-kbd">S</kbd> 前进 / 后退</span>'
        + '<span><kbd class="pt-kbd">A</kbd><kbd class="pt-kbd">D</kbd> 转向</span>'
        + '<span><kbd class="pt-kbd">1</kbd>–<kbd class="pt-kbd">5</kbd> 快捷切招</span>';
    } else {
      dom.locomotionHints.innerHTML =
        '<span><kbd class="pt-kbd">W</kbd><kbd class="pt-kbd">S</kbd> 前进 / 倒车</span>'
        + '<span><kbd class="pt-kbd">A</kbd><kbd class="pt-kbd">D</kbd> 原地转向</span>';
    }
  }

  if (hasChar) {
    dom.charSecTitle.textContent = hasClips ? '骨骼动作演练' : '人物姿态演练';
    renderCharacterActionPills();
    if (hasClips) {
      dom.sliderAnimSpeed.value = '1.0';
      dom.valAnimSpeed.textContent = '1.00x';
      syncCharacterActionUi(runtime.clips.selectedClip || runtime.clips.activeClip);
    } else {
      syncCharacterActionUi('idle');
    }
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

  dom.btnStrike.addEventListener('click', () => {
    triggerMeleeAction();
  });

  dom.btnCharCycle.addEventListener('click', () => {
    cycleCharacterAction();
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

  // Character / skeletal actions
  dom.charStancePills.addEventListener('click', (e) => {
    const btn = e.target.closest('.pt-pill[data-action]');
    if (!btn) return;
    selectCharacterAction(btn.dataset.action, { silent: true });
  });

  dom.sliderAnimSpeed.addEventListener('input', () => {
    const rate = runtime.setAnimSpeed(Number(dom.sliderAnimSpeed.value));
    dom.valAnimSpeed.textContent = `${rate.toFixed(2)}x`;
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
      if (!paused) {
        if (runtime.clips.active && !runtime.caps?.weapon) {
          if (!e.repeat) triggerMeleeAction();
        } else {
          runtime.fireSingle();
        }
      }
      return;
    }
    if (e.code === 'KeyF') {
      e.preventDefault();
      if (!paused) {
        if (runtime.clips.active && !runtime.caps?.weapon) {
          if (!e.repeat) cycleCharacterAction();
        } else {
          runtime.setAutoFire(true);
        }
      }
      return;
    }
    if (e.code.startsWith('Digit') && !e.repeat) {
      const idx = Number(e.code.slice(5)) - 1;
      const actions = getActiveActionList();
      if (idx >= 0 && idx < actions.length) {
        e.preventDefault();
        selectCharacterAction(actions[idx].id);
        return;
      }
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
