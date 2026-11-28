/**
 * @module @viz3d/kit-biped-parkour/dragon_flight
 * Optional serpentine dragon flight mount plugin with 7-clip state machine
 * (Grounded / Lift / Hover / Glide / Climb / Descend / Alight) and delayed spine steering.
 */
import * as THREE from 'three';

const approach = (value, goal, rate, dt) => THREE.MathUtils.damp(value, goal, rate, dt);
const clamp = THREE.MathUtils.clamp;
const Y = new THREE.Vector3(0, 1, 0);
const smooth = (t) => t * t * (3 - 2 * t);

function steeringJoints(root) {
  let bones = null;
  root?.traverse((node) => {
    if (!bones && node.isSkinnedMesh) bones = node.skeleton.bones;
  });
  if (!bones || bones.length < 42) return [];
  const items = [];
  const add = (index, fraction, localAngle, delay) => {
    items.push({ bone: bones[index], fraction, localAngle, delay, rest: new THREE.Quaternion() });
  };
  for (let i = 34; i <= 41; i++) add(i, (i - 33) / 8, 0.046, 0.04 + (41 - i) * 0.025);
  for (let i = 19; i <= 33; i++) add(i, (i - 18) / 15, -0.049, 0.25 + (i - 19) * 0.050);
  return items;
}

/**
 * Serpentine dragon flight mount controller.
 */
export class DragonFlight {
  /**
   * @param {Object} runtime Runtime adapter `{ modelRoot, actorRoot, stage, caps, input, loco, clips, modelYawOffset, setCharacterAction }`
   */
  constructor(runtime) {
    this.r = runtime;
    this.joints = steeringJoints(runtime.modelRoot);
    this.rotation = new THREE.Quaternion();
    this.history = new Float32Array(64);
    this.reset();
  }

  _getActorRoot() {
    return this.r.actorRoot || this.r.stage?.actorRoot || this.r.modelRoot?.parent || this.r.modelRoot;
  }

  _queryGroundY(x, z, y) {
    if (this.r.stage && typeof this.r.stage.queryGroundY === 'function') {
      const gy = this.r.stage.queryGroundY(x, z, y);
      if (Number.isFinite(gy)) return gy;
    }
    return 0;
  }

  reset() {
    this.restorePose();
    this.phase = 'ground';
    this.landRequested = false;
    this.elapsed = 0;
    this.fromY = 0;
    this.turn = 0;
    this.pitch = 0;
    this.roll = 0;
    this.history.fill(0);
    this.historyClock = 0;
    this.cursor = 0;
    this.r.loco.grounded = true;
    this.r.loco.speed = 0;
    this.r.loco.velY = 0;
    const clips = this.r.clips;
    clips.mixer?.stopAllAction();
    const grounded = clips.actions.get('Grounded');
    if (grounded) {
      grounded.reset().setEffectiveWeight(1).play();
      clips.activeClip = 'Grounded';
      clips.selectedClip = 'Grounded';
      clips.mixer.update(0);
    }
  }

  toggle() {
    if (this.phase === 'ground') {
      this.enter('lift');
    } else if (this.phase === 'air') {
      this.landRequested = !this.landRequested;
    }
  }

  enter(phase) {
    const r = this.r;
    const actor = this._getActorRoot();
    this.phase = phase;
    this.elapsed = 0;
    this.fromY = actor ? actor.position.y : 0;
    this.landRequested = false;
    r.loco.grounded = phase === 'ground';
    this.play({ lift: 'Lift', air: 'Hover', settle: 'Alight', ground: 'Grounded' }[phase]);
    if (phase === 'ground') {
      r.loco.speed = 0;
      r.loco.velY = 0;
    }
  }

  play(name) {
    if (this.r.clips.activeClip === name) return;
    const action = this.r.clips.actions.get(name);
    if (!action) return;
    const once = name === 'Lift' || name === 'Alight';
    action.setLoop(once ? THREE.LoopOnce : THREE.LoopRepeat, once ? 1 : Infinity);
    action.clampWhenFinished = once;
    this.r.setCharacterAction(name, { asUserSelection: false });
  }

  update(dt, bounds) {
    const r = this.r;
    const cfg = r.caps?.locomotion || {};
    const input = r.input;
    const loco = r.loco;
    const actor = this._getActorRoot();
    if (!actor) return;
    const pos = actor.position;
    let floor = this._queryGroundY(pos.x, pos.z, pos.y);
    if (this.phase === 'ground' && (input.up || input.forward)) this.enter('lift');
    const inAir = this.phase === 'air';
    const axis = ((input.left || input.yawLeft) ? 1 : 0) - ((input.right || input.yawRight) ? 1 : 0);
    this.turn = approach(this.turn, inAir ? axis : 0, 4.0, dt);
    this.historyClock += dt;
    while (this.historyClock >= 1 / 60) {
      this.historyClock -= 1 / 60;
      this.cursor = (this.cursor + 1) % this.history.length;
      this.history[this.cursor] = this.turn;
    }
    const yaw = loco.yaw + this.turn * dt * (cfg.turnRate ?? 0.98);
    loco.yaw = Math.atan2(Math.sin(yaw), Math.cos(yaw));
    actor.rotation.y = loco.yaw;
    const oldY = pos.y;
    if (inAir) {
      const targetSpeed = input.forward && !input.backward && !this.landRequested ? (cfg.maxSpeed ?? 8) : 0;
      loco.speed = approach(loco.speed, targetSpeed, input.backward ? 6.5 : targetSpeed ? 2.0 : 2.7, dt);
      const oldX = pos.x;
      const oldZ = pos.z;
      pos.x = clamp(pos.x + Math.cos(loco.yaw) * loco.speed * dt, bounds.minX, bounds.maxX);
      pos.z = clamp(pos.z - Math.sin(loco.yaw) * loco.speed * dt, bounds.minZ, bounds.maxZ);
      const groundHere = this._queryGroundY(pos.x, pos.z, pos.y);
      if (groundHere > floor + 0.5 && groundHere > pos.y + 0.2) {
        pos.x = oldX;
        pos.z = oldZ;
        loco.speed = 0;
      } else {
        floor = groundHere;
      }
      const climb = (input.up ? 1 : 0) - ((input.down || this.landRequested) ? 1 : 0);
      const verticalSpeed = cfg.verticalSpeed ?? 3.2;
      loco.velY = approach(loco.velY, climb * verticalSpeed, 4.5, dt);
      pos.y = clamp(pos.y + loco.velY * dt, floor + 0.65, floor + (cfg.maxHeight ?? 34));
      if (pos.y - floor <= 0.95 && (this.landRequested || input.down)) {
        this.enter('settle');
      } else {
        const actualVy = (pos.y - oldY) / Math.max(dt, 1e-6);
        this.play(actualVy > 0.55 ? 'Climb' : actualVy < -0.55 ? 'Descend' : loco.speed > 0.40 ? 'Glide' : 'Hover');
      }
    }
    if (this.phase === 'lift' || this.phase === 'settle') {
      this.elapsed += dt * r.clips.speed;
      const duration = r.clips.actions.get(this.phase === 'lift' ? 'Lift' : 'Alight')?.getClip().duration || 1.4;
      const f = clamp(this.elapsed / duration, 0, 1);
      pos.y = THREE.MathUtils.lerp(this.fromY, floor + (this.phase === 'lift' ? (cfg.hoverHeight ?? 2.8) : 0), smooth(f));
      loco.speed = approach(loco.speed, 0, 5.0, dt);
      loco.velY = 0;
      if (f >= 1) this.enter(this.phase === 'lift' ? 'air' : 'ground');
    } else if (this.phase === 'ground') {
      pos.y = floor;
    }
    loco.altitude = pos.y;
    const measuredVy = (pos.y - oldY) / Math.max(dt, 1e-6);
    this.pitch = approach(this.pitch, inAir && this.phase === 'air' ? clamp(measuredVy * 0.025, -0.09, 0.09) : 0, 4, dt);
    this.roll = approach(this.roll, this.turn * Math.min(1, loco.speed / 3) * -0.22, 3.3, dt);
    r.modelRoot.rotation.set(this.roll, r.modelYawOffset, this.pitch, 'YXZ');
  }

  restorePose() {
    if (!this.poseApplied) return;
    for (const joint of this.joints) joint.bone.quaternion.copy(joint.rest);
    this.poseApplied = false;
  }

  pose() {
    for (const joint of this.joints) {
      const delay = Math.round(joint.delay * 60);
      const past = this.history[(this.cursor - delay + this.history.length) % this.history.length];
      this.rotation.setFromAxisAngle(Y, joint.localAngle * past * (0.72 + 0.28 * joint.fraction));
      joint.rest.copy(joint.bone.quaternion);
      joint.bone.quaternion.premultiply(this.rotation);
    }
    this.poseApplied = true;
  }
}
