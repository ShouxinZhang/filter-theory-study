/**
 * Autonomous playtest entry for the Giant Chess 64m Full Arena Assembly (`chess.board.arena`).
 * Routes directly into the `giant-chess` parkour world and suppresses the duplicate actor board
 * mesh when `giant-chess` is active to prevent Z-fighting.
 */
let _root = null;
let _modelRoot = null;
let _world = null;
let _spawnPos = { x: 0, y: 0, z: 4, yaw: Math.PI / 2 };

function syncModelVisibility() {
  if (!_modelRoot) return;
  _modelRoot.visible = _world?.id !== 'giant-chess';
}

export default {
  id: 'chess.board.arena',
  actorKind: 'default',
  skipAutoGroundSnap: true,
  recommendedWorlds: ['giant-chess', 'firing-range', 'utsz-campus'],
  badges: ['跑酷棋盘', '32子开局', '10件套DAG'],
  controlsHint: '鼠标拖拽环视巨型 64m 国际象棋竞技场 · 切换角色资产可在此世界攀爬跑酷',
  showCrosshair: false,
  cameraOptions: { targetHeight: 4.0, minDist: 8.0, maxDist: 96.0, defaultDist: 38.0, pitch: -0.34 },

  async mount(ctx = {}) {
    _root = ctx.root || null;
    _modelRoot = ctx.modelRoot || null;
    _world = ctx.world || null;
    syncModelVisibility();
    if (ctx.spawn) this.placeAtSpawn(ctx.spawn);
  },

  setWorld(world) {
    _world = world || null;
    syncModelVisibility();
  },

  placeAtSpawn(spawn = { x: 0, y: 0, z: 4, yaw: Math.PI / 2 }) {
    _spawnPos = {
      x: Number.isFinite(spawn?.x) ? spawn.x : 0,
      y: Number.isFinite(spawn?.y) ? spawn.y : 0,
      z: Number.isFinite(spawn?.z) ? spawn.z : 4,
      yaw: Number.isFinite(spawn?.yaw) ? spawn.yaw : Math.PI / 2,
    };
    if (_root) {
      _root.position.set(_spawnPos.x, _spawnPos.y, _spawnPos.z);
      _root.rotation.set(0, _spawnPos.yaw, 0);
    }
  },

  resetPosition() {
    this.placeAtSpawn(_spawnPos);
  },

  update() {},

  getPosition(out) {
    if (out && _root) return out.copy(_root.position);
    return _root ? _root.position.clone() : null;
  },

  getHeadingYaw() {
    return _root ? _root.rotation.y : _spawnPos.yaw;
  },

  getSpeed() {
    return 0;
  },

  getTelemetry() {
    return {
      speed: 0,
      headingYaw: this.getHeadingYaw(),
      statusText: _world?.id === 'giant-chess' ? '64m 巨型棋盘世界已就绪' : '棋盘总成检视',
      statusMode: 'ready',
    };
  },

  getActions() {
    return [];
  },

  getStances() {
    return [];
  },

  dispose() {
    _root = null;
    _modelRoot = null;
    _world = null;
  },
};
