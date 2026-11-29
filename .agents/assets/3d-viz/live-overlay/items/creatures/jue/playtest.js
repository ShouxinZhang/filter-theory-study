/** Autonomous playtest actor: Jue Serpentine Dragon (@viz3d/kit-biped-parkour DragonFlight). */
import { BipedParkourController } from '@viz3d/kit-biped-parkour';

let dragonCtrl = null;
let hostUi = null;

export default {
  id: 'creatures.jue',
  actorKind: 'creature',
  recommendedWorlds: ['utsz-campus', 'giant-chess', 'firing-range'],
  badges: ['长身龙飞行', '原骨架蒙皮', '七段飞行动作'],
  controlsHint: 'Space 起飞/着陆 · W 巡航 / S 制动 · A/D/Q/E 游龙转向 · Shift/Ctrl 升降 · V 切换视角 · R 回起飞点',
  showCrosshair: false,
  stanceSectionTitle: '游龙飞行姿态',
  supportsAltitudeControls: true,
  supportsAnimSpeed: true,
  cameraOptions: { targetHeight: 2.2, minDist: 4.5, maxDist: 36, defaultDist: 12.5, pitch: -0.14 },

  async mount(ctx) {
    hostUi = ctx.ui;
    dragonCtrl = new BipedParkourController({
      root: ctx.root, modelRoot: ctx.modelRoot, asset: ctx.asset,
      caps: ctx.asset?.capabilities || {
        forwardAxis: '+x', modelYawOffset: 0, locomotion: { type: 'dragon' },
        character: {
          type: 'gltf_clips', defaultClip: 'Grounded',
          clipLabels: { Grounded: '栖地', Lift: '腾空', Hover: '悬停', Glide: '巡航', Climb: '爬升', Descend: '下降', Alight: '落地' },
        },
      },
      animations: ctx.animations, cameraRig: ctx.cameraRig, world: ctx.world,
    });
    if (ctx.spawn) dragonCtrl.placeAtSpawn(ctx.spawn);
  },

  setWorld(world) { dragonCtrl?.setWorld(world); },
  placeAtSpawn(spawn) { dragonCtrl?.placeAtSpawn(spawn); },
  resetPosition() { dragonCtrl?.resetPosition(); },
  update(dt, ctx) { dragonCtrl?.update(dt, ctx.input); },
  onKeyDown(code, e) { if (code === 'Space' && !e.repeat) { dragonCtrl?.toggleFlight(); return true; } return false; },

  getActions() {
    const airborne = (dragonCtrl?.dragon?.phase || 'ground') !== 'ground';
    return [
      {
        id: 'flight', label: airborne ? '自动着陆 [Space]' : '腾空起飞 [Space]', variant: 'primary', active: airborne,
        onClick: () => {
          dragonCtrl?.toggleFlight();
          hostUi?.toast(airborne ? '正在减速盘旋着陆…' : '腾空起飞！W 巡航 · Shift/Ctrl 升降');
        },
      },
      { id: 'reset', label: '回起飞点', onClick: () => { dragonCtrl?.resetPosition(); hostUi?.toast('已回到起飞点'); } },
    ];
  },

  getStances() {
    const cur = dragonCtrl?.clips?.activeClip;
    return (dragonCtrl?.getActionEntries() || []).map((a) => ({ id: a.id, label: a.label, active: a.id === cur, disabled: true }));
  },

  setAnimSpeed(rate) { return dragonCtrl?.setAnimSpeed(rate) ?? 1.0; },

  getTelemetry() {
    const pos = dragonCtrl?.getPosition();
    const curClip = dragonCtrl?.clips?.activeClip;
    return {
      speed: dragonCtrl?.getSpeed() ?? 0,
      headingYaw: dragonCtrl?.getHeadingYaw() ?? 0,
      statusText: dragonCtrl?.getStatusText() ?? '栖地',
      statusMode: 'ready',
      extraChip: `高度 ${(pos ? pos.y : 0).toFixed(1)} m`,
      hideTargetHud: true,
      activeStanceLabel: curClip ? dragonCtrl.getActionLabel(curClip) : '栖地',
    };
  },

  dispose() { dragonCtrl?.dispose(); dragonCtrl = null; hostUi = null; },
};
