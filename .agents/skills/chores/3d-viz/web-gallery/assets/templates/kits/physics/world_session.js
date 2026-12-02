import {loadPhysics} from './loader.js';
import {meshColliders} from './collider_registry.js';
import {canStand, capsuleSize, CharacterMotor} from './character_motor.js';

const DOWN = {x:0, y:-1, z:0};
const ORIGIN = {x:0, y:0, z:0};
const noop = () => {};
const now = () => performance.now();

export async function createWorldPhysics(options = {}) {
  const api = await loadPhysics();
  return new WorldPhysics(api, options);
}

class WorldPhysics {
  constructor(api, {hz=60,gravity={x:0,y:-9.81,z:0}}) {
    if (!Number.isFinite(hz) || hz <= 0) throw new RangeError('Invalid fixed-step frequency');
    this.api = api;
    this.world = new api.World(gravity);
    this.dt = 1/hz;
    this.world.timestep = this.dt;
    this.world.maxCcdSubsteps = 3;
    this.environment = new Map();
    this.bodyOwners = new Map();
    this.characters = new Map();
    this.accumulator = 0;
    this.dirty = false;
    this.disposed = false;
    this.stepping = false;
    this.steps = 0;
    this.queryCount = 0;
    this.queryMs = 0;
    this.lastStepMs = 0;
  }

  addBody(position, {bodyType='fixed',rotation,owner,ccd} = {}) {
    const types = this.api.RigidBodyDesc;
    const body = bodyType === 'kinematic' ? types.kinematicPositionBased() :
      bodyType === 'dynamic' ? types.dynamic() : types.fixed();
    if (!['kinematic','dynamic','fixed'].includes(bodyType)) throw new TypeError('Unknown rigid body type');
    body.setTranslation(position.x,position.y,position.z);
    if (rotation) body.setRotation(rotation);
    if (ccd ?? bodyType === 'dynamic') body.setCcdEnabled(true);
    const result = this.world.createRigidBody(body);
    this.bodyOwners.set(result.handle, owner);
    this.dirty = true;
    return result;
  }

  attach(description, position, options) {
    let body = options.body;
    let local = position;
    let rotation = options.rotation;
    if (!body && options.bodyType && options.bodyType !== 'fixed') {
      body = this.addBody(position,options);
      local = ORIGIN;
      rotation = undefined;
    }
    description.setTranslation(local.x,local.y,local.z);
    if (rotation) description.setRotation(rotation);
    if (options.friction != null) description.setFriction(options.friction);
    if (options.mass != null) description.setMass(options.mass);
    if (options.restitution != null) description.setRestitution(options.restitution);
    if (options.sensor) description.setSensor(true);
    const collider = this.world.createCollider(description,body);
    this.environment.set(collider.handle,{owner:options.owner,tag:options.tag || '',walkable:options.walkable !== false});
    this.dirty = true;
    return collider;
  }

  addBox(center,halfExtents,options = {}) {
    const h = halfExtents;
    return this.attach(this.api.ColliderDesc.cuboid(h.x,h.y,h.z),center,options);
  }

  addTrimesh(vertices,indices,options = {}) {
    if (options.bodyType === 'dynamic' || options.body?.isDynamic()) throw new Error('Dynamic bodies require convex collision shapes');
    const v = vertices instanceof Float32Array ? vertices : Float32Array.from(vertices);
    const ix = indices instanceof Uint32Array ? indices : Uint32Array.from(indices);
    const flags = options.flags ?? this.api.TriMeshFlags.FIX_INTERNAL_EDGES_TWO_SIDED;
    return this.attach(this.api.ColliderDesc.trimesh(v,ix,flags),options.position || ORIGIN,options);
  }

  addHeightfield(rows,cols,heights,scale,options = {}) {
    if (heights.length !== (rows+1)*(cols+1)) throw new RangeError('Heightfield requires column-major (rows+1) × (cols+1) height samples');
    const h = heights instanceof Float32Array ? heights : Float32Array.from(heights);
    const desc = this.api.ColliderDesc.heightfield(rows,cols,h,scale,this.api.HeightFieldFlags.FIX_INTERNAL_EDGES);
    return this.attach(desc,options.position || ORIGIN,options);
  }

  addMesh(mesh, options = {}) {
    return meshColliders(this,mesh,options);
  }

  removeOwner(owner) {
    if (this.disposed || owner == null) return;
    for (const [handle,info] of this.environment) {
      if (info.owner !== owner) continue;
      const collider = this.world.getCollider(handle);
      if (collider) this.world.removeCollider(collider,true);
      this.environment.delete(handle);
    }
    for (const [handle,value] of this.bodyOwners) {
      if (value !== owner) continue;
      const body = this.world.getRigidBody(handle);
      if (body) {
        for (let i=0;i<body.numColliders();i++) this.environment.delete(body.collider(i).handle);
        this.world.removeRigidBody(body);
      }
      this.bodyOwners.delete(handle);
    }
    this.dirty = true;
  }

  setBodyPose(target, position, rotation) {
    const body = typeof target.parent === 'function' ? target.parent() : target;
    if (!body) {
      target.setTranslation(position);
      if (rotation) target.setRotation(rotation);
      this.dirty = true;
    } else if (body.isKinematic()) {
      body.setNextKinematicTranslation(position);
      if (rotation) body.setNextKinematicRotation(rotation);
    } else {
      body.setTranslation(position,true);
      if (rotation) body.setRotation(rotation,true);
      this.dirty = true;
    }
  }

  // Rapier 0.21 synchronizes its broad phase on world.step(). A zero-duration
  // step publishes newly registered shapes before the first spawn or scene query.
  flushQueries() {
    if (!this.dirty || this.stepping || this.disposed) return;
    this.world.timestep = 0;
    try { this.world.step(); } finally { this.world.timestep = this.dt; }
    this.dirty = false;
  }

  step(elapsed,before=noop,after=noop) {
    if (this.disposed || !Number.isFinite(elapsed)) return;
    this.accumulator = Math.min(this.accumulator+Math.max(0,elapsed),5*this.dt);
    while (this.accumulator+1e-9 >= this.dt) {
      const start = now();
      this.stepping = true;
      try {
        before(this.dt);
        this.world.step();
        this.dirty = false;
        this.steps++;
        this.accumulator = Math.max(0,this.accumulator-this.dt);
        after(this.dt);
      } finally {
        this.stepping = false;
        this.lastStepMs = now()-start;
      }
    }
  }

  groundAt(x,z,eyeY,{maxUp=0,maxDown=5.5,minNormalY=.05,excludeBody,excludeCollider,filter} = {}) {
    if (this.disposed || ![x,z,eyeY,maxUp,maxDown,minNormalY].every(Number.isFinite)) return null;
    const start = now();
    this.flushQueries();
    const offset = Math.max(0,maxUp);
    const origin = {x,y:eyeY+offset,z};
    const ray = new this.api.Ray(origin,DOWN);
    let closest = null;
    this.world.intersectionsWithRay(ray,offset+Math.max(0,maxDown),false,hit=>{
      if (hit.normal.y < minNormalY || (closest && closest.timeOfImpact <= hit.timeOfImpact)) return true;
      closest = hit;
      return true;
    },this.api.QueryFilterFlags.EXCLUDE_SENSORS,undefined,undefined,undefined,
    c=>{
      const info = this.environment.get(c.handle);
      return info?.walkable === true && c !== excludeCollider &&
        (!excludeBody || c.parent()?.handle !== excludeBody.handle) && (!filter || filter(c,info));
    });
    this.queryMs += now()-start;
    this.queryCount++;
    if (!closest) return null;
    const {collider,normal,timeOfImpact} = closest;
    return {x,y:origin.y-timeOfImpact,z,normal,collider,tag:this.environment.get(collider.handle)?.tag};
  }

  validLanding(feet,options={}) {
    if (this.disposed) return false;
    this.flushQueries();
    return canStand(this,feet,options);
  }

  moveCharacter(feet,displacement,options={}) {
    if (this.disposed) throw new Error('Physics world has been disposed');
    const id = options.motorId ?? 'player';
    const {radius,height} = capsuleSize(options);
    let motor = this.characters.get(id);
    if (!motor || motor.radius !== radius || motor.height !== height) {
      this.resetCharacter(id);
      motor = new CharacterMotor(this,feet,options);
      this.characters.set(id,motor);
      this.dirty = true;
    }
    this.flushQueries();
    return motor.move(feet,displacement,options);
  }

  resetCharacter(id='player') {
    this.characters.get(id)?.dispose();
    this.characters.delete(id);
  }

  stats() {
    return {bodies:this.world?.bodies.len() ?? 0,colliders:this.environment.size,
      characters:this.characters.size,steps:this.steps,lastStepMs:this.lastStepMs,
      queryCount:this.queryCount,queryMs:this.queryMs,disposed:this.disposed};
  }

  dispose() {
    if (this.disposed) return;
    for (const motor of this.characters.values()) motor.dispose();
    this.characters.clear();
    this.environment.clear();
    this.bodyOwners.clear();
    this.world.free();
    this.world = null;
    this.disposed = true;
  }
}
