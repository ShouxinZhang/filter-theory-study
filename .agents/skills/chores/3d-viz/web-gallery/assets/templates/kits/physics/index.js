// Each actor owns its world; only the asynchronously initialized WASM module is shared.
let engine;
export function loadPhysics() {
  if (!engine) {
    engine = import('./vendor/rapier-0.21.0/rapier.mjs').then(async ({default: api}) => {
      await api.init();
      return api;
    }).catch(error => {
      engine = undefined;
      throw error;
    });
  }
  return engine;
}

export class PhysicsSession {
  constructor(api, hz = 60) {
    this.api = api;
    this.step = 1 / hz;
    this.world = new api.World({x: 0, y: -9.81, z: 0});
    this.world.timestep = this.step;
    this.world.maxCcdSubsteps = 3;
    this.events = new api.EventQueue(true);
    this.accumulator = 0;
  }
  advance(elapsed, before, contacts, after) {
    this.accumulator = Math.min(this.accumulator + Math.max(0, elapsed), this.step * 5);
    while (this.accumulator + 1e-9 >= this.step) {
      before(this.step);
      this.world.step(this.events);
      this.events.drainCollisionEvents(contacts);
      after(this.step);
      this.accumulator = Math.max(0, this.accumulator - this.step);
    }
  }
  dispose() {
    this.events?.free();
    this.world?.free();
    this.events = this.world = null;
  }
}

export {createWorldPhysics} from './world_session.js';
