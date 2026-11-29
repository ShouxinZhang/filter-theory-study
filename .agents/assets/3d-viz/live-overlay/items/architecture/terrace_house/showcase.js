/**
 * Autonomous Gallery Showcase Actor for `architecture.terrace_house`.
 * Uses `@viz3d/kit-tour-walkthrough` (`BuildingTour` + `MeshoptDecoder`) with zero host coupling.
 */
import { BuildingTour, MeshoptDecoder } from '@viz3d/kit-tour-walkthrough';

const DEFAULT_CONFIG = {
  sky: './architecture-packs/terrace-house/sky.jpg',
  site: './architecture-packs/terrace-house/site.glb?rev=40a519f70765',
  packs: {
    lobby: './architecture-packs/terrace-house/lobby.glb?rev=a2dc58a203e1',
    garden: './architecture-packs/terrace-house/garden.glb?rev=a78611cbcdc7',
    'home-a': './architecture-packs/terrace-house/home-a.glb?rev=d322361d6237',
    'home-b': './architecture-packs/terrace-house/home-b.glb?rev=c8f4e622679a',
  },
};

let _tour = null;
let _activeMode = 'whole';

function ensureMeshopt(viewer) {
  if (viewer?.loader?.setMeshoptDecoder) {
    viewer.loader.setMeshoptDecoder(MeshoptDecoder);
  }
}

export default {
  id: 'architecture.terrace_house',

  prepare(ctx) {
    ensureMeshopt(ctx?.viewer);
  },

  mount(ctx) {
    this.dispose();
    ensureMeshopt(ctx?.viewer);
    const config = ctx?.asset?.buildingTour || DEFAULT_CONFIG;
    _tour = new BuildingTour(ctx.viewer);
    _tour.mount(config);
    _activeMode = 'whole';
  },

  getActions() {
    return [
      {
        id: 'lobby',
        label: '1F 大厅',
        title: '进入 1F 售楼大厅室内漫游',
        active: _activeMode === 'lobby',
        onClick: () => this.enterMode('lobby'),
      },
      {
        id: 'garden',
        label: '2F 花园',
        title: '进入 2F 露台空中花园漫游',
        active: _activeMode === 'garden',
        onClick: () => this.enterMode('garden'),
      },
      {
        id: 'whole',
        label: '整楼鸟瞰',
        title: '返回十层公寓整栋鸟瞰视图',
        active: _activeMode === 'whole',
        onClick: () => this.exitMode(),
      },
    ];
  },

  enterMode(modeId) {
    if (!_tour) return;
    if (modeId === 'lobby') {
      _activeMode = 'lobby';
      _tour.select(1, 'lobby');
    } else if (modeId === 'garden') {
      _activeMode = 'garden';
      _tour.select(2, 'garden');
    } else if (modeId === 'ride') {
      _activeMode = 'ride';
      _tour.ride();
    } else if (modeId === 'whole' || modeId === 0) {
      _activeMode = 'whole';
      _tour.select(0, 'whole');
    } else if (typeof modeId === 'number' && modeId >= 1 && modeId <= 10) {
      _activeMode = `floor-${modeId}`;
      _tour.select(modeId);
    }
  },

  exitMode() {
    _activeMode = 'whole';
    _tour?.select(0, 'whole');
  },

  dispose() {
    if (_tour) {
      _tour.dispose();
      _tour = null;
    }
    _activeMode = 'whole';
  },
};
