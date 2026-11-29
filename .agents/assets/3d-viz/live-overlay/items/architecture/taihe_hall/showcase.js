/**
 * Autonomous Gallery Showcase Actor for `architecture.taihe_hall`.
 * Uses `@viz3d/kit-tour-walkthrough` (`TaiheTour`) with zero host coupling.
 */
import { TaiheTour } from '@viz3d/kit-tour-walkthrough';

const DEFAULT_CONFIG = {
  sky: './architecture-packs/taihe-hall/sky.jpg',
  roofDetail: './architecture-packs/taihe-hall/roof-detail.glb',
  photos: './architecture-packs/taihe-hall/photos',
};

let _tour = null;
let _activeMode = 'hero';

export default {
  id: 'architecture.taihe_hall',

  mount(ctx) {
    this.dispose();
    const config = ctx?.asset?.taiheTour || DEFAULT_CONFIG;
    _tour = new TaiheTour(ctx.viewer);
    _tour.mount(config);
    _activeMode = _tour.select?.value || 'hero';
  },

  getActions() {
    const current = _tour?.select?.value || _activeMode;
    return [
      {
        id: 'hero',
        label: '东南全景',
        title: '返回故宫太和殿东南全景视角',
        active: current === 'hero',
        onClick: () => this.enterMode('hero'),
      },
      {
        id: 'interior',
        label: '殿内宝座',
        title: '进入太和殿殿内查看金漆宝座与座屏',
        active: current === 'interior',
        onClick: () => this.enterMode('interior'),
      },
      {
        id: 'section',
        label: '木架剖视',
        title: '剖开屋面查看太和殿重檐木构架',
        active: current === 'section',
        onClick: () => this.enterMode('section'),
      },
    ];
  },

  enterMode(modeId) {
    if (!_tour || !modeId) return;
    _activeMode = modeId;
    _tour.show(modeId);
  },

  exitMode() {
    _activeMode = 'hero';
    _tour?.show('hero');
  },

  dispose() {
    if (_tour) {
      _tour.dispose();
      _tour = null;
    }
    _activeMode = 'hero';
  },
};
