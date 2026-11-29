/**
 * Autonomous Gallery Showcase Actor for `architecture.cloud_palace`.
 * Uses `@viz3d/kit-tour-walkthrough` (`PalaceTour`) with zero host coupling.
 */
import { PalaceTour } from '@viz3d/kit-tour-walkthrough';

const DEFAULT_CONFIG = {
  base: './architecture-packs/cloud-palace',
};

let _tour = null;
let _activeMode = 'overview';

export default {
  id: 'architecture.cloud_palace',

  mount(ctx) {
    this.dispose();
    const config = ctx?.asset?.palaceTour || DEFAULT_CONFIG;
    _tour = new PalaceTour(ctx.viewer, {
      assetId: ctx?.asset?.id || 'architecture.cloud_palace',
    });
    _tour.mount(config);
    _activeMode = _tour.select?.value || 'overview';
  },

  getActions() {
    const current = _tour?.select?.value || _activeMode;
    return [
      {
        id: 'overview',
        label: '全城鸟瞰',
        title: '云海天宫全城鸟瞰视角',
        active: current === 'overview',
        onClick: () => this.enterMode('overview'),
      },
      {
        id: 'walk',
        label: '高廊平视',
        title: '进入擎云长廊高廊内部平视漫游',
        active: current === 'walk',
        onClick: () => this.enterMode('walk'),
      },
      {
        id: 'mirror',
        label: '双镜池',
        title: '前往双镜池水岸观察实时倒影',
        active: current === 'mirror',
        onClick: () => this.enterMode('mirror'),
      },
    ];
  },

  enterMode(modeId) {
    if (!_tour || !modeId) return;
    _activeMode = modeId;
    _tour.view(modeId);
  },

  exitMode() {
    _activeMode = 'overview';
    _tour?.view('overview');
  },

  dispose() {
    if (_tour) {
      _tour.dispose();
      _tour = null;
    }
    _activeMode = 'overview';
  },
};
