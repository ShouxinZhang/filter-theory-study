/** Autonomous playtest actor: PvZ Peashooter (@viz3d/kit-turret-weapon 3D pea + skeletal clips). */
import { TurretWeaponRig } from '@viz3d/kit-turret-weapon';

let rig = null;
let hostUi = null;
let spawnPos = { x: 0, y: 0, z: 0, yaw: 0 };

const CLIP_LABELS = { Idle: '待机摇摆', Shoot: '发射豌豆', LookAround: '左右张望' };

export default {
  id: 'plants.peashooter',
  actorKind: 'turret',
  recommendedWorlds: ['firing-range', 'giant-chess', 'utsz-campus'],
  badges: ['3D 豌豆发射', '6骨有机蒙皮', '3段骨骼动画'],
  controlsHint: '鼠标瞄准转向 · Space/左键 发射 3D 翠绿豌豆 · 1~3 切换骨骼动作 · V 切换视角 · M 指针锁',
  showCrosshair: true,
  stanceSectionTitle: '植物骨骼动作',
  supportsAnimSpeed: true,
  supportsTurretSliders: { minPitchDeg: -12, maxPitchDeg: 26 },
  cameraOptions: { targetHeight: 0.95, minDist: 2.2, maxDist: 14, defaultDist: 4.6, pitch: -0.14 },

  async mount(ctx) {
    hostUi = ctx.ui;
    rig = new TurretWeaponRig({
      root: ctx.root, modelRoot: ctx.modelRoot, animations: ctx.animations,
      weaponSystem: ctx.weaponSystem, cameraRig: ctx.cameraRig, world: ctx.world,
      muzzleNode: 'PVZ_Pea_Muzzle', rotateRootForYaw: true,
      pitchLimitsDeg: [-12, 26], yawRateRad: 3.2, projectileType: 'pea',
      shellSpeed: 28, gravity: 1.8, cooldownS: 0.65, shakeIntensity: 0.14,
      fireClipName: 'Shoot', idleClipName: 'Idle', clipLabels: CLIP_LABELS,
    });
    if (ctx.spawn) this.placeAtSpawn(ctx.spawn);
  },

  setWorld(world) { rig?.setWorld(world); },

  placeAtSpawn(spawn) {
    spawnPos = { x: spawn?.x ?? 0, y: spawn?.y ?? 0, z: spawn?.z ?? 0, yaw: spawn?.yaw ?? 0 };
    if (rig?.root) {
      rig.root.position.set(spawnPos.x, spawnPos.y, spawnPos.z);
      rig.root.rotation.set(0, spawnPos.yaw, 0);
    }
    rig?.reset();
  },

  resetPosition() { this.placeAtSpawn(spawnPos); },
  update(dt, ctx) { rig?.update(dt, ctx.input, spawnPos.yaw); },
  onPrimaryClick() { rig?.fire(); },

  getActions() {
    return [
      { id: 'fire', label: '发射豌豆 [Space]', variant: 'primary', hotkey: 'Space', allowRepeat: true, onClick: () => rig?.fire() },
      {
        id: 'look', label: '左右张望',
        onClick: () => {
          rig?.selectClipAction('LookAround', { restart: true, asUserSelection: true });
          hostUi?.toast('切换动作：左右张望');
        },
      },
    ];
  },

  getStances() {
    const cur = rig?.clips?.selectedClip || rig?.clips?.activeClip;
    return (rig?.clips?.clipNames || []).map((name) => ({ id: name, label: rig.clips.clipLabels[name] || name, active: name === cur }));
  },

  selectStance(id) { rig?.selectClipAction(id, { restart: true, asUserSelection: true }); },
  setAnimSpeed(rate) { if (!rig) return 1.0; rig.clips.speed = Math.max(0.25, Math.min(2.0, Number(rate) || 1.0)); return rig.clips.speed; },
  getTurretDeg() { return rig?.getTurretDeg() || { yawDeg: 0, pitchDeg: 0 }; },
  setTurretTargetDeg(y, p) { rig?.setTurretTargetDeg(y, p); },
  centerTurret() { rig?.centerTurret(); },

  getTelemetry() {
    return {
      speed: 0,
      headingYaw: spawnPos.yaw + (rig?.turretYaw ?? 0),
      statusText: rig?.getStatusText() ?? '就绪',
      statusMode: rig?.getStatusMode() ?? 'ready',
    };
  },

  dispose() { rig?.dispose(); rig = null; hostUi = null; },
};
