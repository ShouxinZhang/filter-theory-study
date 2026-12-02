const DEFAULT_RADIUS = 0.30;
const DEFAULT_HEIGHT = 1.65;
const SKIN = 0.005;
const IDENTITY = {x:0, y:0, z:0, w:1};

export function capsuleSize(options = {}) {
  const radius = options.radius ?? DEFAULT_RADIUS;
  const height = options.height ?? DEFAULT_HEIGHT;
  if (!Number.isFinite(radius) || radius <= SKIN || !Number.isFinite(height) || height < radius * 2) {
    throw new RangeError('Capsule requires a positive radius and height >= 2 × radius');
  }
  return {radius, height, halfSegment: height / 2 - radius};
}

export function canStand(session, feet, options) {
  const {radius, height, halfSegment} = capsuleSize(options);
  // A capsule on a slope touches on the side of its rounded sole. For a
  // geometric landing point the capsule center must rise by r(sec(theta)-1).
  const minNormalY = Math.cos(options.maxSlope ?? Math.PI/4);
  const support = session.groundAt(feet.x,feet.z,feet.y,{maxUp:.015,maxDown:.04,minNormalY});
  const rise = support ? Math.max(0, support.y-feet.y+radius*(1/support.normal.y-1)) : 0;
  // Shrink the shell and touch neither a coplanar floor nor the door lintel by roundoff.
  const capsule = new session.api.Capsule(halfSegment, radius - SKIN);
  const center = {x:feet.x, y:feet.y + height * .5 + rise + SKIN * .5, z:feet.z};
  const hit = session.world.intersectionWithShape(center, IDENTITY, capsule,
    session.api.QueryFilterFlags.EXCLUDE_SENSORS, undefined, undefined, undefined,
    collider => session.environment.has(collider.handle));
  return hit == null;
}

export class CharacterMotor {
  constructor(session, feet, options) {
    this.session = session;
    const {api,world} = session;
    const {radius,height,halfSegment} = capsuleSize(options);
    this.radius = radius;
    this.height = height;
    this.body = world.createRigidBody(api.RigidBodyDesc.kinematicPositionBased()
      .setTranslation(feet.x,feet.y+height/2,feet.z));
    this.collider = world.createCollider(api.ColliderDesc.capsule(halfSegment,radius),this.body);
    this.controller = world.createCharacterController(SKIN);
    this.controller.setSlideEnabled(true);
    this.controller.setApplyImpulsesToDynamicBodies(true);
    this.controller.setCharacterMass(65);
  }

  move(feet, delta, options) {
    const {controller,body,collider,session} = this;
    const angle = options.maxSlope ?? Math.PI/4;
    controller.setMaxSlopeClimbAngle(angle);
    controller.setMinSlopeSlideAngle(angle + .02);
    const step = options.maxStep ?? .26;
    if (step > 0) controller.enableAutostep(step,options.minStepWidth ?? this.radius*.6,false);
    else controller.disableAutostep();
    const snap = options.snap ?? .12;
    if (snap > 0 && delta.y <= 0) controller.enableSnapToGround(snap);
    else controller.disableSnapToGround();
    const center = {x:feet.x,y:feet.y+this.height/2,z:feet.z};
    body.setTranslation(center, true);
    session.world.propagateModifiedBodyPositionsToColliders();
    // Rapier accounts for the contacted rigid body's linear and angular velocity.
    // Its KCC takes the frame delta from the world's integration parameters.
    const originalDt = session.world.timestep;
    if (Number.isFinite(options.dt) && options.dt > 0) session.world.timestep = options.dt;
    try {
      controller.computeColliderMovement(collider,delta,session.api.QueryFilterFlags.EXCLUDE_SENSORS);
    } finally {
      session.world.timestep = originalDt;
    }
    const moved = controller.computedMovement();
    const position = {x:feet.x+moved.x,y:feet.y+moved.y,z:feet.z+moved.z};
    let grounded = controller.computedGrounded(), normal = null;
    for (let i=0; i<controller.numComputedCollisions(); i++) {
      const hit = controller.computedCollision(i);
      if (hit.normal1.y >= Math.cos(angle) - .005 && (!normal || hit.normal1.y > normal.y)) {
        normal = hit.normal1;
      }
    }
    if (delta.y <= 0) {
      // Sweep tolerances on very wide terrain triangles can put the sole under
      // a known support. Only correct against an immediately adjacent walkable face.
      const support = session.groundAt(position.x,position.z,position.y,{maxUp:grounded ? .06 : .012,maxDown:.018,minNormalY:Math.cos(angle)-.005});
      if (support) {
        grounded = true;
        normal = support.normal;
        position.y = Math.max(position.y,support.y);
      }
    }
    body.setNextKinematicTranslation({x:position.x,y:position.y+this.height/2,z:position.z});
    return {...position, grounded, normal};
  }

  dispose() {
    this.session.world.removeCharacterController(this.controller);
    this.session.world.removeRigidBody(this.body);
  }
}
