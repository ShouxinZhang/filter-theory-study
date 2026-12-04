/**
 * @module playtest/world_env_hud
 * Topbar FPS/ms/DC perf pill (`Backquote` detail) + global Weather/Time/Quality popover (`T`).
 * Path A: native weather worlds (`setTimeOfDay`/`setWeather`, direct or via `estateDirector`).
 * Path B: lazy-mounts 7-factor `@viz3d/kit-atmosphere` (skips `empty-lab-stage`, `desert-assault`).
 */

const SKIP_ATMO_WORLDS = new Set(['empty-lab-stage', 'desert-assault']);
const NATIVE_TIMES = Object.freeze([['sunrise', '晨曦', 6.25], ['noon', '正午', 12.5], ['sunset', '晚霞', 17.75], ['night', '星夜', 22.5]]);
const NATIVE_WEATHERS = Object.freeze([['clear', '晴朗'], ['cloudy', '多云'], ['rain', '降雨'], ['snow', '降雪']]);
const NATIVE_SEASONS = Object.freeze([['spring', '春'], ['summer', '夏'], ['autumn', '秋'], ['winter', '冬']]);
const ATMO_PRESETS = Object.freeze([
  ['clear_dawn', '朝霞清晨'], ['noon_sun', '晴朗正午'], ['golden_sunset', '壮丽晚霞'],
  ['starry_night', '银河星夜'], ['monsoon_storm', '狂风暴雨雷电'], ['winter_snow', '飞雪严冬'],
]);
const QUALITY_ITEMS = Object.freeze([
  ['ultra_fps', 'performance', '极速 120FPS'], ['balanced', 'balanced', '平衡'], ['cinema', 'cinema', '电影 HDR'],
]);
const ATMO_SLIDERS = Object.freeze([
  ['windSpeed', '风力', 0, 20, 0.5, (v) => `${v.toFixed(1)} m/s`],
  ['rain', '降雨', 0, 1, 0.05, (v) => `${Math.round(v * 100)}%`],
  ['snow', '降雪', 0, 1, 0.05, (v) => `${Math.round(v * 100)}%`],
  ['thunder', '雷电', 0, 1, 0.05, (v) => `${Math.round(v * 100)}%`],
  ['cloudCover', '云量', 0, 1, 0.05, (v) => `${Math.round(v * 100)}%`],
]);

const fmtHour = (h) => {
  const w = ((Number(h) || 0) % 24 + 24) % 24;
  return `${String(Math.floor(w)).padStart(2, '0')}:${String(Math.floor((w % 1) * 60)).padStart(2, '0')}`;
};
const fmtNum = (n) => (Number.isFinite(n) ? (n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(Math.round(n))) : '0');
const mk = (tag, cls, text) => {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text != null) n.textContent = text;
  return n;
};

function resolveNativeApi(rawWorld) {
  if (!rawWorld) return null;
  const target = rawWorld.estateDirector || rawWorld;
  const hasTime = typeof target.setTimeOfDay === 'function';
  const hasWeather = typeof target.setWeather === 'function';
  if (!hasTime && !hasWeather) return null;
  return {
    target, hasTime, hasWeather,
    hasSeason: typeof target.setSeason === 'function',
    hasQuality: typeof target.setQuality === 'function',
    hasTimePreset: typeof target.setTimePreset === 'function',
  };
}

export function createWorldEnvHud({
  renderer, scene, camera, getWorldBridge, getRawWorld, onToast, dom = {}, atmosphereLoader = null,
} = {}) {
  const byId = (id) => (typeof document !== 'undefined' ? document.getElementById(id) : null);
  const perfBtn = dom.perfBtn || byId('pt-perf-pill');
  const perfDetail = dom.perfDetail || byId('pt-perf-detail');
  const envBtn = dom.envBtn || byId('btn-env-panel');
  const envPanel = dom.envPanel || byId('pt-env-panel');

  let mode = 'disabled';
  let nativeApi = null;
  let atmoService = null;
  let atmoPromise = null;
  let worldToken = 0;
  let savedScene = null;
  let panelOpen = false;
  let detailOpen = false;
  let disposed = false;
  let frames = 0;
  let sampleSec = 0;

  const state = {
    hour: 12.5, weather: 'clear', season: 'summer', preset: 'noon_sun', quality: 'balanced',
    windSpeed: 4.0, rain: 0, snow: 0, thunder: 0, cloudCover: 0.22,
  };
  const perf = { fps: 60, frameMs: 16.7, calls: 0, triangles: 0, geometries: 0, textures: 0 };

  function disposeAtmosphere(restoreScene = false) {
    atmoPromise = null;
    try { atmoService?.dispose?.(); } catch {}
    atmoService = null;
    if (restoreScene && savedScene && scene) {
      scene.background = savedScene.background;
      scene.fog = savedScene.fog;
      if (Number.isFinite(savedScene.envIntensity)) scene.environmentIntensity = savedScene.envIntensity;
      if (renderer && Number.isFinite(savedScene.exposure)) renderer.toneMappingExposure = savedScene.exposure;
    }
    savedScene = null;
  }

  async function ensureAtmosphere() {
    if (disposed || mode !== 'atmosphere') return null;
    if (atmoService) return atmoService;
    if (atmoPromise) return atmoPromise;
    const token = worldToken;
    if (!savedScene && scene) {
      savedScene = {
        background: scene.background?.clone ? scene.background.clone() : scene.background,
        fog: scene.fog?.clone ? scene.fog.clone() : scene.fog,
        envIntensity: scene.environmentIntensity,
        exposure: renderer?.toneMappingExposure,
      };
    }
    atmoPromise = (async () => {
      const mod = await (atmosphereLoader || (() => import('@viz3d/kit-atmosphere')))();
      if (disposed || token !== worldToken) return null;
      const factory = mod?.createAtmosphereService || mod?.default;
      if (typeof factory !== 'function') return null;
      atmoService = factory({ scene, renderer, camera, quality: state.quality, preset: state.preset, hour: state.hour });
      renderPanel();
      return atmoService;
    })();
    return atmoPromise;
  }

  async function applyAction(kind, value) {
    if (mode === 'native' && nativeApi) {
      const t = nativeApi.target;
      if (kind === 'hour' && nativeApi.hasTime) { state.hour = value; t.setTimeOfDay(value); }
      else if (kind === 'timePreset') {
        const hit = NATIVE_TIMES.find(([k]) => k === value);
        if (hit) state.hour = hit[2];
        if (nativeApi.hasTimePreset) t.setTimePreset(value);
        else if (nativeApi.hasTime && hit) t.setTimeOfDay(hit[2]);
      } else if (kind === 'weather' && nativeApi.hasWeather) { state.weather = value; t.setWeather(value); }
      else if (kind === 'season' && nativeApi.hasSeason) { state.season = value; t.setSeason(value); }
      else if (kind === 'quality' && nativeApi.hasQuality) {
        const q = QUALITY_ITEMS.find(([id, nat]) => id === value || nat === value);
        state.quality = q ? q[0] : value;
        t.setQuality(q ? (t.qualityTiers?.ultra_fps ? q[0] : q[1]) : value);
      }
      renderPanel();
      return;
    }
    if (mode !== 'atmosphere') return;
    if (kind === 'reset') { disposeAtmosphere(true); onToast?.('已恢复当前世界默认天空与光照'); renderPanel(); return; }
    const svc = await ensureAtmosphere();
    if (!svc) return;
    if (kind === 'preset') {
      state.preset = value;
      svc.setPreset(value);
      const st = svc.getState?.();
      if (st) Object.assign(state, { hour: st.hour, rain: st.rain, snow: st.snow, thunder: st.thunder, cloudCover: st.cloudCover });
    } else if (kind === 'hour') { state.hour = value; svc.setTimeOfDay(value); }
    else if (kind === 'quality') { state.quality = value; svc.setQuality(value); }
    else if (kind === 'weatherField') { state[value.key] = value.val; svc.setWeather({ [value.key]: value.val }); }
    renderPanel();
  }

  function addPills(parent, items, activeKey, onClick) {
    const row = mk('div', 'pt-pill-row');
    for (const [id, label] of items) {
      const btn = mk('button', `pt-pill${activeKey === id ? ' active' : ''}`, label);
      btn.type = 'button';
      btn.addEventListener('click', () => onClick(id));
      row.appendChild(btn);
    }
    parent.appendChild(row);
  }

  function addSlider(parent, label, min, max, step, val, fmt, onChange) {
    const row = mk('label', 'pt-slider-row');
    const valEl = mk('span', 'pt-slider-val', fmt(val));
    const input = mk('input', 'pt-range');
    Object.assign(input, { type: 'range', min: String(min), max: String(max), step: String(step), value: String(val) });
    input.addEventListener('input', () => { const num = Number(input.value); valEl.textContent = fmt(num); onChange(num); });
    row.append(mk('span', '', label), input, valEl);
    parent.appendChild(row);
  }

  function renderPanel() {
    if (!envPanel) return;
    envPanel.replaceChildren();
    const head = mk('div', 'pt-pop-head');
    const badge = mode === 'native' ? '原生气象直连' : (mode === 'atmosphere' ? (atmoService ? '7 要素已激活' : '7 要素按需挂载') : '独立管线');
    head.append(mk('span', 'pt-pop-title', '天气 · 时光 · 画质 (T)'), mk('span', 'pt-badge accent', badge));
    envPanel.appendChild(head);

    if (mode === 'disabled') {
      envPanel.appendChild(mk('p', 'pt-env-note', '当前世界采用独立渲染管线，已自动跳过通用气象覆盖。'));
      return;
    }
    if (mode === 'native') {
      const activeTime = NATIVE_TIMES.find(([, , h]) => Math.abs(state.hour - h) < 0.7)?.[0] || '';
      addSlider(envPanel, '24h 时光', 0, 23.75, 0.25, state.hour, fmtHour, (v) => applyAction('hour', v));
      addPills(envPanel, NATIVE_TIMES.map(([k, l]) => [k, l]), activeTime, (k) => applyAction('timePreset', k));
      if (nativeApi.hasWeather) addPills(envPanel, NATIVE_WEATHERS, state.weather, (k) => applyAction('weather', k));
      if (nativeApi.hasSeason) addPills(envPanel, NATIVE_SEASONS, state.season, (k) => applyAction('season', k));
      if (nativeApi.hasQuality) addPills(envPanel, QUALITY_ITEMS.map(([id, , l]) => [id, l]), state.quality, (k) => applyAction('quality', k));
      return;
    }
    addPills(envPanel, ATMO_PRESETS, state.preset, (k) => applyAction('preset', k));
    addSlider(envPanel, '24h 时光', 0, 23.75, 0.25, state.hour, fmtHour, (v) => applyAction('hour', v));
    for (const [key, label, min, max, step, fmt] of ATMO_SLIDERS) {
      addSlider(envPanel, label, min, max, step, state[key], fmt, (v) => applyAction('weatherField', { key, val: v }));
    }
    addPills(envPanel, QUALITY_ITEMS.map(([id, , l]) => [id, l]), state.quality, (k) => applyAction('quality', k));
    if (atmoService) {
      const foot = mk('div', 'pt-pop-head');
      const rst = mk('button', 'pt-tiny-btn', '恢复默认光照');
      rst.type = 'button';
      rst.addEventListener('click', () => applyAction('reset'));
      foot.append(mk('span', 'pt-pop-sub', '@viz3d/kit-atmosphere'), rst);
      envPanel.appendChild(foot);
    }
  }

  const setPanelOpen = (next) => {
    panelOpen = Boolean(next);
    envPanel?.classList.toggle('open', panelOpen);
    envBtn?.classList.toggle('active', panelOpen);
    envBtn?.setAttribute('aria-expanded', String(panelOpen));
    if (panelOpen) renderPanel();
  };
  const setDetailOpen = (next) => {
    detailOpen = Boolean(next);
    perfDetail?.classList.toggle('pt-hidden', !detailOpen);
    perfBtn?.classList.toggle('active', detailOpen);
    if (detailOpen) refreshPerfDom();
  };

  function onWorldChanged(rawWorld, worldEntry) {
    worldToken += 1;
    disposeAtmosphere(false);
    const id = worldEntry?.id || rawWorld?.id || getWorldBridge?.()?.id || '';
    nativeApi = resolveNativeApi(rawWorld);
    if (nativeApi) {
      mode = 'native';
      if (typeof nativeApi.target.getTimeOfDay === 'function') state.hour = nativeApi.target.getTimeOfDay();
      if (typeof nativeApi.target.getQuality === 'function') {
        const q = nativeApi.target.getQuality();
        state.quality = q === 'performance' ? 'ultra_fps' : (q || 'balanced');
      }
    } else {
      mode = SKIP_ATMO_WORLDS.has(id) ? 'disabled' : 'atmosphere';
    }
    envBtn?.classList.toggle('pt-env-muted', mode === 'disabled');
    renderPanel();
  }

  function refreshPerfDom() {
    const raw = getRawWorld?.();
    const ws = typeof raw?.getPerfStats === 'function' ? raw.getPerfStats() : null;
    const info = renderer?.info;
    perf.calls = ws?.calls > 0 ? ws.calls : (info?.render?.calls ?? 0);
    perf.triangles = ws?.triangles > 0 ? ws.triangles : (info?.render?.triangles ?? 0);
    perf.geometries = info?.memory?.geometries ?? 0;
    perf.textures = info?.memory?.textures ?? 0;
    if (perfBtn) perfBtn.textContent = `${Math.round(perf.fps)} FPS · ${perf.frameMs.toFixed(1)}ms · ${perf.calls} DC`;
    if (perfDetail && detailOpen) {
      perfDetail.textContent = `Tris ${fmtNum(perf.triangles)} · Geos ${perf.geometries} · Tex ${perf.textures}`;
    }
  }

  function update(dt, elapsed = 0) {
    if (disposed) return;
    if (atmoService) atmoService.update(dt, elapsed, camera?.position || null);
    if (Number.isFinite(dt) && dt > 0) {
      frames += 1;
      sampleSec += dt;
      if (sampleSec >= 0.25) {
        const instFps = frames / sampleSec;
        perf.fps = perf.fps * 0.35 + instFps * 0.65;
        perf.frameMs = perf.fps > 0.1 ? 1000 / perf.fps : 0;
        frames = sampleSec = 0;
        refreshPerfDom();
      }
    }
  }

  const onPerfClick = () => setDetailOpen(!detailOpen);
  const onEnvClick = (e) => { e.stopPropagation(); setPanelOpen(!panelOpen); };
  const onDocClick = (e) => {
    if (panelOpen && envPanel && !envPanel.contains(e.target) && !envBtn?.contains(e.target)) setPanelOpen(false);
  };
  perfBtn?.addEventListener('click', onPerfClick);
  envBtn?.addEventListener('click', onEnvClick);
  if (typeof document !== 'undefined') document.addEventListener('click', onDocClick);

  function dispose() {
    if (disposed) return;
    disposed = true;
    disposeAtmosphere(false);
    perfBtn?.removeEventListener('click', onPerfClick);
    envBtn?.removeEventListener('click', onEnvClick);
    if (typeof document !== 'undefined') document.removeEventListener('click', onDocClick);
  }

  return {
    onWorldChanged, togglePanel: (f) => setPanelOpen(f === undefined ? !panelOpen : f), isPanelOpen: () => panelOpen,
    toggleDetailedPerf: (f) => setDetailOpen(f === undefined ? !detailOpen : f), isDetailedPerfOpen: () => detailOpen,
    applyAction, getMode: () => mode, hasAtmosphereMounted: () => Boolean(atmoService),
    getPerfSnapshot: () => ({ ...perf }), update, dispose,
  };
}
