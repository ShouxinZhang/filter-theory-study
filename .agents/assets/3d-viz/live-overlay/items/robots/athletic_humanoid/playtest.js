/** Autonomous playtest actor: Aster 07 Athletic Humanoid (@viz3d/kit-biped-parkour). */
import { BipedParkourController } from '@viz3d/kit-biped-parkour';

let biped = null;
let hostUi = null;

function triggerCombo(slot) {
  if (!biped) return;
  const res = biped.triggerMeleeCombo(slot);
  if (res?.hit) hostUi?.toast(`${biped.getActionLabel(res.clipName)} 命中目标！`);
}

export default {
  id: 'robots.athletic_humanoid',
  actorKind: 'biped',
  recommendedWorlds: ['giant-chess', 'utsz-campus', 'firing-range'],
  badges: ['自由跑跳攀爬', '近战连招', '5段骨骼动画'],
  controlsHint: 'WASD 跑动 · Shift 冲刺 · Space 跳跃/梯子攀爬/扒檐 · 左键/J 拳击 · 右键/K 鞭腿 · E/L 肘击 · F 切招',
  showCrosshair: true,
  stanceSectionTitle: '骨骼动作演练',
  supportsAnimSpeed: true,
  cameraOptions: { targetHeight: 1.35, minDist: 2.6, maxDist: 16, defaultDist: 5.2, pitch: -0.16 },

  async mount(ctx) {
    hostUi = ctx.ui;
    biped = new BipedParkourController({
      root: ctx.root, modelRoot: ctx.modelRoot, asset: ctx.asset,
      caps: ctx.asset?.capabilities || {
        locomotion: { type: 'biped', maxSpeed: 5.2, turnRate: 2.4 },
        character: { type: 'gltf_clips', defaultClip: 'Boxing', moveClip: 'Run', jumpClip: 'Jump' },
      },
      animations: ctx.animations, weaponSystem: ctx.weaponSystem,
      cameraRig: ctx.cameraRig, world: ctx.world, gltfLoader: ctx.gltfLoader,
    });
    if (ctx.spawn) biped.placeAtSpawn(ctx.spawn);
  },

  setWorld(world) { biped?.setWorld(world); },
  placeAtSpawn(spawn) { biped?.placeAtSpawn(spawn); },
  resetPosition() { biped?.resetPosition(); },
  update(dt, ctx) { biped?.update(dt, ctx.input); },
  onPrimaryClick() { triggerCombo('boxing'); },
  onSecondaryClick() { triggerCombo('kick'); },

  onKeyDown(code, e) {
    if (e.repeat) return false;
    if (code === 'Space') { biped?.triggerJump(); return true; }
    if (code === 'KeyJ') { triggerCombo('boxing'); return true; }
    if (code === 'KeyK') { triggerCombo('kick'); return true; }
    if (code === 'KeyE' || code === 'KeyL') { triggerCombo('elbow'); return true; }
    if (code === 'KeyF') { this.cycleStance(); return true; }
    return false;
  },

  cycleStance() {
    const entries = biped?.getActionEntries() || [];
    if (entries.length === 0) return;
    const idx = entries.findIndex((a) => a.id === biped.getActiveActionId());
    const next = entries[(idx + 1) % entries.length];
    biped.selectAction(next.id, { restart: true, asUserSelection: true });
    hostUi?.toast(`切换动作：${next.label}`);
  },

  getActions() {
    return [
      { id: 'strike', label: '出招 [J/左键]', variant: 'primary', onClick: () => triggerCombo('active') },
      { id: 'jump', label: '跳跃/攀爬 [Space]', variant: 'accent', onClick: () => biped?.triggerJump() },
      { id: 'cycle', label: '切招 [F]', onClick: () => this.cycleStance() },
    ];
  },

  getStances() {
    const cur = biped?.getActiveActionId();
    return (biped?.getActionEntries() || []).map((a) => ({ id: a.id, label: a.label, active: a.id === cur }));
  },

  selectStance(id) { biped?.selectAction(id, { restart: true, asUserSelection: true }); },
  setAnimSpeed(rate) { return biped?.setAnimSpeed(rate) ?? 1.0; },

  getTelemetry() {
    return {
      speed: biped?.getSpeed() ?? 0,
      headingYaw: biped?.getHeadingYaw() ?? 0,
      statusText: biped?.getStatusText() ?? '待机',
      statusMode: biped?.getStatusMode() ?? 'ready',
      activeStanceLabel: biped ? biped.getActionLabel(biped.getActiveActionId()) : '待机',
    };
  },

  dispose() { biped?.dispose(); biped = null; hostUi = null; },
};
