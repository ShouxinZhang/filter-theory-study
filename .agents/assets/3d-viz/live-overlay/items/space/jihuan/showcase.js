/**
 * Autonomous Gallery Showcase Actor for `space.jihuan`.
 * Dynamically loads orbital scene runtime & registers `'core-orb'` composition preview FX
 * via `@viz3d/kit-composition`, with zero hardcoding in the gallery host or composition panel.
 */
import { registerPreviewFx } from '@viz3d/kit-composition';

const ORBITAL_SCENE_URL = new URL('../../../resources/jihuan/runtime/orbital-scene.js', import.meta.url).href;
const CORE_FX_URL = new URL('../../../resources/jihuan/runtime/core-fx.js', import.meta.url).href;

const DEFAULT_CONFIG = {
  moon: './resources/jihuan/moon.glb',
  earth: './resources/jihuan/earth-low.glb',
  earthHigh: './resources/jihuan/earth.glb',
  tycho: './resources/jihuan/tycho.glb',
};

let _fxRegisterPromise = null;
let _orbital = null;
let _mountRev = 0;

function ensureCoreFxRegistered() {
  if (!_fxRegisterPromise) {
    _fxRegisterPromise = import(CORE_FX_URL)
      .then(({ animateCorePreview }) => {
        if (typeof animateCorePreview === 'function') {
          registerPreviewFx('core-orb', (viewer) => animateCorePreview(viewer));
        }
      })
      .catch((err) => {
        _fxRegisterPromise = null;
        console.warn('[jihuan/showcase] Failed to register core-orb preview FX:', err);
      });
  }
  return _fxRegisterPromise;
}

// Kick off FX registration immediately when this showcase module is imported
ensureCoreFxRegistered();

function teardownOrbitalDom(instance) {
  if (!instance) return;
  instance.clear();
  instance.panel?.remove();
  instance.marker?.remove();
  if (instance.planetButtons) {
    for (const btn of Object.values(instance.planetButtons)) {
      btn?.remove();
    }
  }
}

export default {
  id: 'space.jihuan',

  async prepare() {
    await ensureCoreFxRegistered();
  },

  async mount(ctx) {
    this.dispose();
    const rev = ++_mountRev;

    const [, orbitalMod] = await Promise.all([
      ensureCoreFxRegistered(),
      import(ORBITAL_SCENE_URL),
    ]);
    if (rev !== _mountRev) return;

    const { OrbitalScene } = orbitalMod;
    const instance = new OrbitalScene(ctx.viewer);
    _orbital = instance;

    const config = ctx?.asset?.orbitalScene || DEFAULT_CONFIG;
    await instance.mount(config);
    if (rev !== _mountRev) {
      teardownOrbitalDom(instance);
      if (_orbital === instance) _orbital = null;
    }
  },

  getActions() {
    const current = _orbital?.mode || 'station';
    return [
      {
        id: 'station',
        label: '整星近景',
        title: '切换至霁环卫星整星近景视角',
        active: current === 'station',
        onClick: () => this.enterMode('station'),
      },
      {
        id: 'core',
        label: '能量核心',
        title: '近观玻璃舱内的蓝釉能量核心球',
        active: current === 'core',
        onClick: () => this.enterMode('core'),
      },
      {
        id: 'diagram',
        label: '地月轨道',
        title: '切换至地月轨道展陈全景',
        active: current === 'diagram' || current === 'actual',
        onClick: () => this.enterMode('diagram'),
      },
    ];
  },

  enterMode(modeId) {
    if (!_orbital || !modeId) return;
    _orbital.select(modeId);
  },

  exitMode() {
    _orbital?.select('station');
  },

  dispose() {
    _mountRev++;
    if (_orbital) {
      teardownOrbitalDom(_orbital);
      _orbital = null;
    }
  },
};
