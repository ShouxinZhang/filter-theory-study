/**
 * @module @viz3d/kit-locomotion-wheel
 * Multi-axle wheeled vehicle locomotion kit (4x4 / 6x6 / 8x8):
 * - Auto-discovery or explicit wheel node mapping (`Wheel_Travel_*` / `Wheel_Steer_*` / `Wheel_Spin_*`)
 * - Exact rolling angular velocity `omega = v / R` with differential inner/outer speed
 * - Multi-axle Ackermann front steering (with optional rear counter-steer & low-speed pivot assist)
 * - 2nd-order chassis pitch/roll suspension (acceleration squat, brake dive, cornering roll, cannon recoil)
 * - Terrain slope alignment & optional drivetrain linkage (`Driveshaft_*_Spin`, `Engine_CoolingFan_Spin`, `Cab_SteeringWheel`)
 */
import * as THREE from 'three';

export const WHEEL_DEFAULTS = Object.freeze({
  maxSpeed: 15.0,
  reverseMaxSpeed: 6.5,
  sprintSpeed: 21.0,
  accelRate: 11.5,
  brakeDecelRate: 18.0,
  coastDrag: 5.5,
  maxSteerRad: 0.48,       // ~27.5 deg front axle lock
  steerRateRad: 2.8,
  pivotTurnRate: 0.65,     // Gentle in-place / crawl turn rate so heavy 8x8 never gets stuck
  defaultWheelRadius: 0.62, // Verified 1.24 m tire diameter on 8x8 SPG / EV Truck
  suspPitchK: 30.0,
  suspPitchC: 7.2,
  suspRollK: 38.0,
  suspRollC: 8.2,
  suspMaxRad: 0.10,
});

const WHEEL_SLOT_RE = /^Wheel_(?:Spin|Steer|Travel)_([A-Za-z0-9]+)$/;
const GENERIC_WHEEL_RE = /^(?:Wheel|Tire|Tyre|RoadWheel)[_\-]?([A-Za-z0-9_]*)$/i;

function wrapAngle(rad) {
  let a = rad;
  while (a > Math.PI) a -= Math.PI * 2;
  while (a < -Math.PI) a += Math.PI * 2;
  return a;
}

/**
 * Compute Ackermann left/right wheel steering angles for a single steerable axle.
 * Positive `centerSteerRad` turns LEFT (+yaw).
 *
 * @param {number} centerSteerRad Bicycle-model center steering angle in radians (+left, -right)
 * @param {number} axleDistanceM Signed distance from turning center (positive = front of pivot, negative = rear)
 * @param {number} trackWidthM Lateral distance between left and right wheel centers
 * @returns {{ left: number, right: number }}
 */
export function computeAckermannAngles(centerSteerRad, axleDistanceM, trackWidthM) {
  if (Math.abs(centerSteerRad) < 1e-4 || Math.abs(axleDistanceM) < 1e-3) {
    return { left: centerSteerRad, right: centerSteerRad };
  }
  const halfW = Math.max(0.2, Math.abs(trackWidthM) * 0.5);
  const sign = Math.sign(centerSteerRad);
  const absAngle = Math.min(Math.abs(centerSteerRad), 1.15);
  const turnRadius = Math.max(halfW + 0.35, Math.abs(axleDistanceM) / Math.tan(absAngle));
  const inner = Math.atan2(Math.abs(axleDistanceM), Math.max(0.35, turnRadius - halfW));
  const outer = Math.atan2(Math.abs(axleDistanceM), turnRadius + halfW);
  const axleSign = axleDistanceM >= 0 ? 1 : -1;

  if (sign > 0) {
    // Turning left: left wheel is inner, right wheel is outer
    return { left: axleSign * inner, right: axleSign * outer };
  }
  // Turning right: right wheel is inner, left wheel is outer
  return { left: -axleSign * outer, right: -axleSign * inner };
}

/**
 * Estimate physical radius of a wheel node from its descendant mesh bounding boxes (in root local space).
 * @param {THREE.Object3D} node
 * @param {THREE.Object3D} refRoot
 * @param {'x'|'z'} spinAxis
 * @param {number} fallbackRadius
 * @returns {number}
 */
function estimateWheelRadius(node, refRoot, spinAxis, fallbackRadius) {
  if (!node) return fallbackRadius;
  const box = new THREE.Box3();
  const invRoot = new THREE.Matrix4();
  refRoot.updateMatrixWorld(true);
  invRoot.copy(refRoot.matrixWorld).invert();
  const meshBox = new THREE.Box3();
  const tmpMat = new THREE.Matrix4();
  let found = false;

  node.traverse((obj) => {
    if (!obj.isMesh || !obj.geometry) return;
    if (!obj.geometry.boundingBox) obj.geometry.computeBoundingBox();
    if (!obj.geometry.boundingBox) return;
    tmpMat.multiplyMatrices(invRoot, obj.matrixWorld);
    meshBox.copy(obj.geometry.boundingBox).applyMatrix4(tmpMat);
    if (!found) {
      box.copy(meshBox);
      found = true;
    } else {
      box.union(meshBox);
    }
  });

  if (!found) return fallbackRadius;
  const size = new THREE.Vector3();
  box.getSize(size);
  // Wheel diameter is vertical Y and longitudinal axis (Z if spinAxis='x', X if spinAxis='z')
  const diamA = size.y;
  const diamB = spinAxis === 'x' ? size.z : size.x;
  const diam = Math.max(diamA, diamB);
  if (Number.isFinite(diam) && diam > 0.18 && diam < 3.5) {
    return diam * 0.5;
  }
  return fallbackRadius;
}

/**
 * Auto-discover multi-axle wheels on a vehicle GLB hierarchy.
 * Recognizes the canonical 3-tier `Wheel_Travel_<slot>` -> `Wheel_Steer_<slot>` -> `Wheel_Spin_<slot>`
 * convention (e.g. M777 SPG, M777 SPG EV, Electric Field Truck) as well as generic `Wheel_*` / `Tire_*` nodes.
 *
 * @param {THREE.Object3D} root
 * @param {{
 *   forwardAxis?: '-z'|'+x'|'auto',
 *   wheelRadius?: number|null,
 *   frontSteerAxles?: number|null,
 *   rearSteerFactor?: number,
 * }} [options]
 * @returns {{
 *   forwardAxis: '-z'|'+x',
 *   spinAxis: 'x'|'z',
 *   spinSign: number,
 *   wheelbase: number,
 *   trackWidth: number,
 *   wheels: Array<Object>
 * }}
 */
export function discoverWheels(
  root,
  { forwardAxis = 'auto', wheelRadius = null, frontSteerAxles = null, rearSteerFactor = 0 } = {}
) {
  const result = {
    forwardAxis: forwardAxis === '+x' ? '+x' : '-z',
    spinAxis: forwardAxis === '+x' ? 'z' : 'x',
    spinSign: -1,
    wheelbase: 4.5,
    trackWidth: 2.16,
    wheels: [],
  };
  if (!root) return result;

  root.updateMatrixWorld(true);
  const invRoot = new THREE.Matrix4().copy(root.matrixWorld).invert();
  const tmpPos = new THREE.Vector3();

  /** @type {Map<string, { slot: string, travelNode: THREE.Object3D|null, steerNode: THREE.Object3D|null, spinNode: THREE.Object3D|null }>} */
  const slotted = new Map();
  const generic = [];

  root.traverse((obj) => {
    if (!obj.name) return;
    const m = WHEEL_SLOT_RE.exec(obj.name);
    if (m) {
      const slot = m[1];
      let entry = slotted.get(slot);
      if (!entry) {
        entry = { slot, travelNode: null, steerNode: null, spinNode: null };
        slotted.set(slot, entry);
      }
      if (obj.name.startsWith('Wheel_Travel_')) entry.travelNode = obj;
      else if (obj.name.startsWith('Wheel_Steer_')) entry.steerNode = obj;
      else if (obj.name.startsWith('Wheel_Spin_')) entry.spinNode = obj;
      return;
    }

    if (
      GENERIC_WHEEL_RE.test(obj.name)
      && !/(?:SteeringWheel|Handwheel|Flywheel|Well|Fender|Arch|Guard|Bolt|Lug|Nut|Cap|Cover|Hose)/i.test(obj.name)
    ) {
      generic.push(obj);
    }
  });

  const rawEntries = [];
  if (slotted.size > 0) {
    for (const entry of slotted.values()) {
      const anchor = entry.spinNode || entry.steerNode || entry.travelNode;
      if (!anchor) continue;
      anchor.getWorldPosition(tmpPos).applyMatrix4(invRoot);
      rawEntries.push({
        slot: entry.slot,
        travelNode: entry.travelNode,
        steerNode: entry.steerNode,
        spinNode: entry.spinNode || anchor,
        localPos: tmpPos.clone(),
      });
    }
  } else if (generic.length > 0) {
    // Filter out descendants of already-matched generic wheel nodes
    const set = new Set(generic);
    for (let i = 0; i < generic.length; i++) {
      let p = generic[i].parent;
      let hasParentInSet = false;
      while (p) {
        if (set.has(p)) { hasParentInSet = true; break; }
        p = p.parent;
      }
      if (hasParentInSet) continue;
      generic[i].getWorldPosition(tmpPos).applyMatrix4(invRoot);
      rawEntries.push({
        slot: generic[i].name,
        travelNode: null,
        steerNode: null,
        spinNode: generic[i],
        localPos: tmpPos.clone(),
      });
    }
  }

  if (rawEntries.length === 0) return result;

  // Auto-detect vehicle forward axis from wheel spread (spanZ > spanX => '-z' forward; else '+x' forward)
  let minX = Infinity, maxX = -Infinity, minZ = Infinity, maxZ = -Infinity;
  for (let i = 0; i < rawEntries.length; i++) {
    const lp = rawEntries[i].localPos;
    if (lp.x < minX) minX = lp.x;
    if (lp.x > maxX) maxX = lp.x;
    if (lp.z < minZ) minZ = lp.z;
    if (lp.z > maxZ) maxZ = lp.z;
  }
  const spanX = maxX - minX;
  const spanZ = maxZ - minZ;

  let resolvedForward = forwardAxis;
  if (resolvedForward === 'auto') {
    resolvedForward = spanZ >= spanX ? '-z' : '+x';
  }
  result.forwardAxis = resolvedForward;
  // Local '-z' forward => wheels roll around local X (-ds/R moves top toward -Z)
  // Local '+x' forward => wheels roll around local Z (-ds/R moves top toward +X)
  result.spinAxis = resolvedForward === '-z' ? 'x' : 'z';
  result.spinSign = -1;

  // Cluster wheels into axles along longitudinal coordinate (front-most first)
  const longCoord = (lp) => (resolvedForward === '-z' ? -lp.z : lp.x); // higher = closer to front
  const latCoord = (lp) => (resolvedForward === '-z' ? lp.x : lp.z);   // higher = right side

  const sorted = [...rawEntries].sort((a, b) => longCoord(b.localPos) - longCoord(a.localPos));
  /** @type {Array<{ longAvg: number, members: Array<Object> }>} */
  const axles = [];
  for (let i = 0; i < sorted.length; i++) {
    const item = sorted[i];
    const lc = longCoord(item.localPos);
    let placed = false;
    for (let a = 0; a < axles.length; a++) {
      if (Math.abs(axles[a].longAvg - lc) < 0.45) {
        axles[a].members.push(item);
        axles[a].longAvg = axles[a].members.reduce((acc, m) => acc + longCoord(m.localPos), 0) / axles[a].members.length;
        placed = true;
        break;
      }
    }
    if (!placed) {
      axles.push({ longAvg: lc, members: [item] });
    }
  }
  axles.sort((a, b) => b.longAvg - a.longAvg);

  const numAxles = axles.length;
  const frontCount = typeof frontSteerAxles === 'number'
    ? frontSteerAxles
    : (numAxles >= 4 ? 2 : 1);

  const rearStart = Math.min(numAxles - 1, Math.max(1, frontCount));
  let rearPivotLong = axles[numAxles - 1].longAvg;
  if (numAxles - rearStart >= 2) {
    let sum = 0;
    for (let a = rearStart; a < numAxles; a++) sum += axles[a].longAvg;
    rearPivotLong = sum / (numAxles - rearStart);
  }
  const frontLong = axles[0].longAvg;
  result.wheelbase = Math.max(1.8, Math.abs(frontLong - rearPivotLong));
  result.trackWidth = Math.max(1.0, resolvedForward === '-z' ? spanX : spanZ);

  for (let a = 0; a < numAxles; a++) {
    const axle = axles[a];
    const distFromPivot = axle.longAvg - rearPivotLong;
    let steerFactor = 0;
    if (a < frontCount) {
      steerFactor = a === 0
        ? 1.0
        : THREE.MathUtils.clamp(distFromPivot / Math.max(result.wheelbase, 0.5), 0.35, 0.85);
    } else if (rearSteerFactor !== 0 && a === numAxles - 1) {
      steerFactor = -Math.abs(rearSteerFactor);
    }

    for (let j = 0; j < axle.members.length; j++) {
      const m = axle.members[j];
      const lat = latCoord(m.localPos);
      const side = lat < -0.05 ? 'L' : (lat > 0.05 ? 'R' : 'C');
      const radius = typeof wheelRadius === 'number' && wheelRadius > 0
        ? wheelRadius
        : estimateWheelRadius(m.spinNode, root, result.spinAxis, WHEEL_DEFAULTS.defaultWheelRadius);

      result.wheels.push({
        slot: m.slot,
        axleIndex: a,
        side,
        lateralOffset: lat,
        longitudinalOffset: distFromPivot,
        radius,
        steerFactor,
        travelNode: m.travelNode,
        steerNode: m.steerNode,
        spinNode: m.spinNode,
        baseTravelY: m.travelNode ? m.travelNode.position.y : 0,
        baseSteerY: m.steerNode ? m.steerNode.rotation.y : 0,
        baseSpinRot: m.spinNode ? m.spinNode.rotation[result.spinAxis] : 0,
        spinAngle: 0,
      });
    }
  }

  return result;
}

/**
 * Multi-axle wheeled armored / tactical vehicle locomotion controller.
 * Aligns `-Z`-forward GLBs automatically to the `+X`-forward world convention when `autoAlignForward` is enabled.
 */
export class WheeledVehicleController {
  /**
   * @param {{
   *   root: THREE.Object3D,
   *   modelRoot?: THREE.Object3D|null,
   *   chassisNode?: THREE.Object3D|string|null,
   *   world?: Object|null,
   *   wheels?: Array<Object>|null,
   *   forwardAxis?: '-z'|'+x'|'auto',
   *   autoAlignForward?: boolean,
   *   modelYawOffset?: number|null,
   *   wheelRadius?: number|null,
   *   frontSteerAxles?: number|null,
   *   rearSteerFactor?: number,
   *   maxSpeed?: number,
   *   reverseMaxSpeed?: number,
   *   sprintSpeed?: number,
   *   accelRate?: number,
   *   brakeDecelRate?: number,
   *   maxSteerRad?: number,
   *   steerRateRad?: number,
   *   pivotTurnRate?: number,
   *   collisionRadius?: number,
   *   animateDrivetrain?: boolean,
   * }} options
   */
  constructor({
    root,
    modelRoot = null,
    chassisNode = null,
    world = null,
    wheels = null,
    forwardAxis = 'auto',
    autoAlignForward = true,
    modelYawOffset = null,
    wheelRadius = null,
    frontSteerAxles = null,
    rearSteerFactor = 0,
    maxSpeed = WHEEL_DEFAULTS.maxSpeed,
    reverseMaxSpeed = WHEEL_DEFAULTS.reverseMaxSpeed,
    sprintSpeed = null,
    accelRate = WHEEL_DEFAULTS.accelRate,
    brakeDecelRate = WHEEL_DEFAULTS.brakeDecelRate,
    maxSteerRad = WHEEL_DEFAULTS.maxSteerRad,
    steerRateRad = WHEEL_DEFAULTS.steerRateRad,
    pivotTurnRate = WHEEL_DEFAULTS.pivotTurnRate,
    collisionRadius = 2.05,
    animateDrivetrain = true,
  } = {}) {
    this.root = root || null;
    this.modelRoot = modelRoot || this.root?.children?.[0] || this.root;
    this.world = world;
    this.collisionRadius = collisionRadius;

    this.maxSpeed = maxSpeed;
    this.reverseMaxSpeed = reverseMaxSpeed;
    this.sprintSpeed = typeof sprintSpeed === 'number'
      ? sprintSpeed
      : Math.max(this.maxSpeed * 1.35, WHEEL_DEFAULTS.sprintSpeed);
    this.accelRate = accelRate;
    this.brakeDecelRate = brakeDecelRate;
    this.maxSteerRad = maxSteerRad;
    this.steerRateRad = steerRateRad;
    this.pivotTurnRate = pivotTurnRate;

    // Discover wheels in modelRoot's native local frame BEFORE applying alignment rotation
    const scanTarget = this.modelRoot || this.root;
    const discovered = discoverWheels(scanTarget, {
      forwardAxis,
      wheelRadius,
      frontSteerAxles,
      rearSteerFactor,
    });

    this.forwardAxis = discovered.forwardAxis;
    this.spinAxis = discovered.spinAxis;
    this.spinSign = discovered.spinSign;
    this.wheelbase = discovered.wheelbase;
    this.trackWidth = discovered.trackWidth;

    if (Array.isArray(wheels) && wheels.length > 0) {
      this.wheels = wheels.map((w, idx) => {
        const spinNode = typeof w.spinNode === 'string' ? this.root?.getObjectByName(w.spinNode) : w.spinNode;
        const steerNode = typeof w.steerNode === 'string' ? this.root?.getObjectByName(w.steerNode) : (w.steerNode || null);
        const travelNode = typeof w.travelNode === 'string' ? this.root?.getObjectByName(w.travelNode) : (w.travelNode || null);
        const axis = w.spinAxis || this.spinAxis;
        return {
          slot: w.slot || `wheel_${idx}`,
          axleIndex: w.axleIndex ?? Math.floor(idx / 2),
          side: w.side || (idx % 2 === 0 ? 'L' : 'R'),
          lateralOffset: w.lateralOffset ?? ((w.side === 'L' ? -1 : 1) * this.trackWidth * 0.5),
          longitudinalOffset: w.longitudinalOffset ?? (w.steerFactor ? this.wheelbase * w.steerFactor : 0),
          radius: w.radius || wheelRadius || WHEEL_DEFAULTS.defaultWheelRadius,
          steerFactor: w.steerFactor ?? 0,
          travelNode,
          steerNode,
          spinNode,
          baseTravelY: travelNode ? travelNode.position.y : 0,
          baseSteerY: steerNode ? steerNode.rotation.y : 0,
          baseSpinRot: spinNode ? spinNode.rotation[axis] : 0,
          spinAngle: 0,
        };
      }).filter((w) => Boolean(w.spinNode));
    } else {
      this.wheels = discovered.wheels;
    }

    // Align local '-z' forward model to '+x' stage forward via modelRoot.rotation.y = -PI/2
    if (typeof modelYawOffset === 'number' && Number.isFinite(modelYawOffset)) {
      this.modelYawOffset = modelYawOffset;
    } else if (autoAlignForward && this.forwardAxis === '-z') {
      this.modelYawOffset = -Math.PI * 0.5;
    } else {
      this.modelYawOffset = 0;
    }
    if (this.modelRoot && this.modelRoot !== this.root) {
      this.modelRoot.rotation.order = 'YXZ';
      this.modelRoot.rotation.y = this.modelYawOffset;
    } else if (this.root) {
      this.root.rotation.order = 'YZX';
    }

    // Resolve chassis node for pitch/roll suspension rocking
    if (typeof chassisNode === 'string') {
      this.chassisNode = this.root?.getObjectByName(chassisNode) || null;
    } else if (chassisNode && chassisNode.isObject3D) {
      this.chassisNode = chassisNode;
    } else {
      this.chassisNode = this.root?.getObjectByName('SPG_Chassis_Body')
        || this.root?.getObjectByName('Rolling_Chassis')
        || null;
    }
    this._chassisBaseX = this.chassisNode ? this.chassisNode.rotation.x : 0;
    this._chassisBaseZ = this.chassisNode ? this.chassisNode.rotation.z : 0;

    // Optional mechanical drivetrain linkage (driveshafts, cooling fan, cab steering wheel)
    this._driveshafts = [];
    this._coolingFan = null;
    this._steeringWheel = null;
    this._steeringWheelBaseRot = 0;
    if (animateDrivetrain && scanTarget) {
      scanTarget.traverse((obj) => {
        if (!obj.name) return;
        if (/^Driveshaft_\d+_Spin$/i.test(obj.name)) {
          this._driveshafts.push(obj);
        } else if (/^Engine_CoolingFan_Spin$/i.test(obj.name)) {
          this._coolingFan = obj;
        } else if (/^Cab_SteeringWheel$/i.test(obj.name)) {
          this._steeringWheel = obj;
          this._steeringWheelBaseRot = obj.rotation.y;
        }
      });
    }

    // Spawn & kinematics state
    this._spawnPos = new THREE.Vector3();
    if (this.root) this._spawnPos.copy(this.root.position);
    this._spawnYaw = this.root ? (this.root.rotation.y || 0) : 0;

    this.yaw = this._spawnYaw;
    this.speed = 0;
    this.yawRate = 0;
    this.steerAngle = 0;
    this.slopePitch = 0;
    this.slopeRoll = 0;

    // 2nd-order chassis suspension pitch/roll state
    this.bodyPitch = 0;
    this.bodyPitchVel = 0;
    this.bodyRoll = 0;
    this.bodyRollVel = 0;
    this._prevResetInput = false;

    // Scratch math objects (zero GC)
    this._posOut = new THREE.Vector3();
    this._groundNormal = new THREE.Vector3(0, 1, 0);
    this._bounds = { minX: -54, maxX: 102, minZ: -78, maxZ: 78 };
  }

  /** @param {Object|null} world */
  setWorld(world) {
    this.world = world;
  }

  /** @param {THREE.Vector3} [out] */
  getPosition(out) {
    const target = out || this._posOut;
    if (this.root) target.copy(this.root.position);
    else target.set(0, 0, 0);
    return target;
  }

  getHeadingYaw() {
    return this.yaw;
  }

  getSpeed() {
    return Math.abs(this.speed);
  }

  getSteerAngleRad() {
    return this.steerAngle;
  }

  /**
   * Inject firing recoil impulse into wheeled chassis suspension (e.g. 155 mm M777 SPG shot).
   * @param {number} [turretYawRad=0]
   * @param {number} [pitchKick=0.58]
   * @param {number} [rollKick=0.68]
   */
  applyRecoilImpulse(turretYawRad = 0, pitchKick = 0.58, rollKick = 0.68) {
    this.bodyPitchVel += pitchKick * Math.cos(turretYawRad);
    this.bodyRollVel += rollKick * Math.sin(turretYawRad);
  }

  /**
   * @param {{ x?: number, y?: number, z?: number, yaw?: number }} spawn
   */
  placeAtSpawn(spawn = { x: 0, y: 0, z: 0, yaw: 0 }) {
    if (!this.root) return;
    const x = Number.isFinite(spawn?.x) ? spawn.x : 0;
    const z = Number.isFinite(spawn?.z) ? spawn.z : 0;
    let y = Number.isFinite(spawn?.y) ? spawn.y : 0;
    if (this.world && typeof this.world.queryGroundY === 'function') {
      const gy = this.world.queryGroundY(x, z, y);
      if (Number.isFinite(gy)) y = gy;
    }
    const yaw = Number.isFinite(spawn?.yaw) ? wrapAngle(spawn.yaw) : 0;
    this._spawnPos.set(x, y, z);
    this._spawnYaw = yaw;
    this.resetPosition();
  }

  resetPosition() {
    if (!this.root) return;
    let gy = this._spawnPos.y;
    if (this.world && typeof this.world.queryGroundY === 'function') {
      const queried = this.world.queryGroundY(this._spawnPos.x, this._spawnPos.z, gy);
      if (Number.isFinite(queried)) gy = queried;
    }
    this.root.position.set(this._spawnPos.x, gy, this._spawnPos.z);
    this.yaw = this._spawnYaw;
    this.speed = 0;
    this.yawRate = 0;
    this.steerAngle = 0;
    this.slopePitch = 0;
    this.slopeRoll = 0;
    this.bodyPitch = 0;
    this.bodyPitchVel = 0;
    this.bodyRoll = 0;
    this.bodyRollVel = 0;

    for (let i = 0; i < this.wheels.length; i++) {
      const w = this.wheels[i];
      w.spinAngle = 0;
      if (w.steerNode) w.steerNode.rotation.y = w.baseSteerY;
      if (w.spinNode) w.spinNode.rotation[this.spinAxis] = w.baseSpinRot;
      if (w.travelNode) w.travelNode.position.y = w.baseTravelY;
    }
    this._applyPoseTransforms();
  }

  _refreshBounds() {
    if (this.world && typeof this.world.getBounds === 'function') {
      const b = this.world.getBounds();
      if (b) {
        this._bounds.minX = b.minX ?? -54;
        this._bounds.maxX = b.maxX ?? 102;
        this._bounds.minZ = b.minZ ?? -78;
        this._bounds.maxZ = b.maxZ ?? 78;
        return;
      }
    }
    if (this.world?.activeWorld === 'utsz') {
      this._bounds.minX = -480; this._bounds.maxX = 480;
      this._bounds.minZ = -480; this._bounds.maxZ = 480;
    } else if (this.world?.activeWorld === 'chess') {
      this._bounds.minX = -58; this._bounds.maxX = 58;
      this._bounds.minZ = -58; this._bounds.maxZ = 58;
    } else {
      this._bounds.minX = -54; this._bounds.maxX = 102;
      this._bounds.minZ = -78; this._bounds.maxZ = 78;
    }
  }

  /**
   * Advance wheeled vehicle kinematics, Ackermann steering, wheel rolling (`omega = v / R`),
   * suspension pitch/roll, and drivetrain linkage.
   * @param {number} dt Delta time in seconds
   * @param {Object|null} [inputState]
   */
  update(dt, inputState = null) {
    if (!this.root) return;
    const step = Math.min(Math.max(dt || 0.016, 0.0001), 0.05);
    this._refreshBounds();

    let throttle = 0;
    let steerIn = 0;
    let sprint = false;
    let resetReq = false;

    if (inputState) {
      throttle = typeof inputState.forward === 'number'
        ? THREE.MathUtils.clamp(inputState.forward, -1, 1)
        : ((inputState.forward ? 1 : 0) - (inputState.backward ? 1 : 0));
      steerIn = typeof inputState.turn === 'number'
        ? THREE.MathUtils.clamp(inputState.turn, -1, 1)
        : (((inputState.left || inputState.yawLeft) ? 1 : 0) - ((inputState.right || inputState.yawRight) ? 1 : 0));
      sprint = Boolean(inputState.sprint);
      resetReq = Boolean(inputState.reset);
    }

    if (resetReq && !this._prevResetInput) {
      this.resetPosition();
    }
    this._prevResetInput = resetReq;

    const prevX = this.root.position.x;
    const prevY = this.root.position.y;
    const prevZ = this.root.position.z;
    const prevSpeed = this.speed;

    // 1. Longitudinal speed dynamics (acceleration, braking, coast drag)
    const fwdLimit = sprint ? this.sprintSpeed : this.maxSpeed;
    const targetSpeed = throttle >= 0 ? throttle * fwdLimit : throttle * this.reverseMaxSpeed;
    const isBraking = throttle !== 0 && Math.sign(throttle) !== Math.sign(this.speed) && Math.abs(this.speed) > 0.25;
    const rate = throttle !== 0
      ? (isBraking ? this.brakeDecelRate : (sprint ? this.accelRate * 1.25 : this.accelRate))
      : WHEEL_DEFAULTS.coastDrag;
    this.speed += (targetSpeed - this.speed) * Math.min(1, step * rate * 0.35);
    if (Math.abs(this.speed) < 0.02 && throttle === 0) this.speed = 0;

    // 2. Smooth steering rack angle (speed-sensitive clamp at high speed for stability)
    const speedRatio = THREE.MathUtils.clamp(Math.abs(this.speed) / Math.max(this.maxSpeed, 1), 0, 1);
    const dynamicMaxSteer = this.maxSteerRad * (1 - 0.38 * speedRatio);
    const targetSteer = steerIn * dynamicMaxSteer;
    const steerDiff = targetSteer - this.steerAngle;
    const maxSteerStep = this.steerRateRad * step;
    this.steerAngle += THREE.MathUtils.clamp(steerDiff, -maxSteerStep, maxSteerStep);
    if (Math.abs(this.steerAngle) < 0.001 && steerIn === 0) this.steerAngle = 0;

    // 3. Bicycle Ackermann heading rate + gentle crawl/in-place pivot turn assist
    const ackermannYawRate = (this.speed / Math.max(this.wheelbase, 1.5)) * Math.tan(this.steerAngle);
    let desiredYawRate = ackermannYawRate;
    if (Math.abs(this.speed) < 0.45 && Math.abs(steerIn) > 0.01 && this.pivotTurnRate > 0) {
      const blend = 1 - Math.abs(this.speed) / 0.45;
      desiredYawRate = ackermannYawRate + steerIn * this.pivotTurnRate * blend;
    }
    this.yawRate += (desiredYawRate - this.yawRate) * Math.min(1, step * 12.0);
    if (Math.abs(this.yawRate) < 0.001 && steerIn === 0) this.yawRate = 0;

    this.yaw = wrapAngle(this.yaw + this.yawRate * step);

    // 4. Integrate world position + bounds + horizontal collision + ground height
    const fwdX = Math.cos(this.yaw);
    const fwdZ = -Math.sin(this.yaw);
    const rightX = Math.sin(this.yaw);
    const rightZ = Math.cos(this.yaw);

    let nx = THREE.MathUtils.clamp(prevX + fwdX * this.speed * step, this._bounds.minX, this._bounds.maxX);
    let nz = THREE.MathUtils.clamp(prevZ + fwdZ * this.speed * step, this._bounds.minZ, this._bounds.maxZ);
    if (this.world && typeof this.world.resolveHorizontalCollision === 'function') {
      const col = this.world.resolveHorizontalCollision(nx, nz, prevY, this.collisionRadius);
      if (col && col.collided) {
        nx = col.x;
        nz = col.z;
      }
    }

    let ny = prevY;
    if (this.world && typeof this.world.queryGroundY === 'function') {
      const gy = this.world.queryGroundY(nx, nz, prevY);
      if (Number.isFinite(gy)) {
        ny = prevY + (gy - prevY) * Math.min(1, step * 16.0);
      }
    }
    this.root.position.set(nx, ny, nz);

    // 5. Terrain slope normal alignment
    if (this.world && typeof this.world.queryGroundNormal === 'function') {
      this.world.queryGroundNormal(nx, nz, ny, this._groundNormal);
    } else {
      this._groundNormal.set(0, 1, 0);
    }
    const fwdDot = -(this._groundNormal.x * fwdX + this._groundNormal.z * fwdZ);
    const sideDot = this._groundNormal.x * rightX + this._groundNormal.z * rightZ;
    const targetSlopePitch = THREE.MathUtils.clamp(Math.asin(THREE.MathUtils.clamp(fwdDot, -0.5, 0.5)), -0.42, 0.42);
    const targetSlopeRoll = THREE.MathUtils.clamp(Math.asin(THREE.MathUtils.clamp(sideDot, -0.5, 0.5)), -0.32, 0.32);
    const slopeAlpha = Math.min(1, step * 9.0);
    this.slopePitch += (targetSlopePitch - this.slopePitch) * slopeAlpha;
    this.slopeRoll += (targetSlopeRoll - this.slopeRoll) * slopeAlpha;

    // 6. 2nd-order chassis suspension (accelerate squat / brake dive / cornering roll)
    const longAccel = (this.speed - prevSpeed) / step;
    const eqPitch = THREE.MathUtils.clamp(longAccel * 0.0028, -0.045, 0.045);
    const eqRoll = THREE.MathUtils.clamp(this.speed * this.yawRate * 0.0046, -0.055, 0.055);
    const pitchAcc = WHEEL_DEFAULTS.suspPitchK * (eqPitch - this.bodyPitch) - WHEEL_DEFAULTS.suspPitchC * this.bodyPitchVel;
    const rollAcc = WHEEL_DEFAULTS.suspRollK * (eqRoll - this.bodyRoll) - WHEEL_DEFAULTS.suspRollC * this.bodyRollVel;
    this.bodyPitchVel += pitchAcc * step;
    this.bodyRollVel += rollAcc * step;
    this.bodyPitch = THREE.MathUtils.clamp(this.bodyPitch + this.bodyPitchVel * step, -WHEEL_DEFAULTS.suspMaxRad, WHEEL_DEFAULTS.suspMaxRad);
    this.bodyRoll = THREE.MathUtils.clamp(this.bodyRoll + this.bodyRollVel * step, -WHEEL_DEFAULTS.suspMaxRad, WHEEL_DEFAULTS.suspMaxRad);

    // 7. Update multi-axle Ackermann steering & exact omega = v / R wheel rolling
    this._updateWheels(step);

    // 8. Optional mechanical drivetrain (driveshafts, cooling fan, steering wheel)
    this._updateDrivetrain(step);

    // 9. Apply pose transforms
    this._applyPoseTransforms();
  }

  _updateWheels(step) {
    const halfTrack = this.trackWidth * 0.5;
    for (let i = 0; i < this.wheels.length; i++) {
      const w = this.wheels[i];

      // Ackermann steering per axle
      if (w.steerNode && w.steerFactor !== 0) {
        const axleSteerCenter = this.steerAngle * w.steerFactor;
        const ack = computeAckermannAngles(
          axleSteerCenter,
          w.longitudinalOffset || this.wheelbase,
          this.trackWidth
        );
        const angle = w.side === 'L' ? ack.left : (w.side === 'R' ? ack.right : axleSteerCenter);
        w.steerNode.rotation.y = w.baseSteerY + angle;
      }

      // Differential wheel linear speed v_wheel = v + yawRate * lateralOffset
      // (Left side has negative lateralOffset -> slows on left turn; right side speeds up)
      const latSign = w.side === 'L' ? -halfTrack : (w.side === 'R' ? halfTrack : 0);
      const wheelSpeed = this.speed + this.yawRate * latSign;
      const omega = wheelSpeed / Math.max(w.radius, 0.12);
      w.spinAngle = wrapAngle(w.spinAngle + this.spinSign * omega * step);
      if (w.spinNode) {
        w.spinNode.rotation[this.spinAxis] = w.baseSpinRot + w.spinAngle;
      }

      // Subtle counter-travel on Wheel_Travel_* so tires stay planted while chassis pitches/rolls
      if (w.travelNode) {
        const pitchComp = -this.bodyPitch * (w.longitudinalOffset * 0.18);
        const rollComp = this.bodyRoll * (latSign * 0.18);
        const offset = THREE.MathUtils.clamp(pitchComp + rollComp, -0.09, 0.09);
        w.travelNode.position.y = w.baseTravelY + offset;
      }
    }
  }

  _updateDrivetrain(step) {
    if (this._driveshafts.length > 0) {
      const shaftOmega = (this.speed / 0.62) * 3.8;
      for (let i = 0; i < this._driveshafts.length; i++) {
        this._driveshafts[i].rotation.z = wrapAngle(this._driveshafts[i].rotation.z + shaftOmega * step);
      }
    }
    if (this._coolingFan) {
      const fanOmega = 8.0 + Math.abs(this.speed) * 1.6;
      this._coolingFan.rotation.z = wrapAngle(this._coolingFan.rotation.z + fanOmega * step);
    }
    if (this._steeringWheel) {
      this._steeringWheel.rotation.y = this._steeringWheelBaseRot + this.steerAngle * 3.2;
    }
  }

  _applyPoseTransforms() {
    this.root.rotation.y = this.yaw;

    if (this.modelRoot && this.modelRoot !== this.root) {
      // Slope tilt in stage frame mapped into modelRoot local axes
      this.modelRoot.rotation.y = this.modelYawOffset;
      if (this.forwardAxis === '-z') {
        // Local -Z forward: +rotation.x lifts nose (-Z); -rotation.z leans right (+X down)
        this.modelRoot.rotation.x = this.slopePitch;
        this.modelRoot.rotation.z = -this.slopeRoll;
      } else {
        this.modelRoot.rotation.z = this.slopePitch;
        this.modelRoot.rotation.x = this.slopeRoll;
      }
    } else {
      this.root.rotation.set(this.slopeRoll, this.yaw, this.slopePitch);
    }

    if (this.chassisNode) {
      if (this.forwardAxis === '-z') {
        this.chassisNode.rotation.x = this._chassisBaseX + this.bodyPitch;
        this.chassisNode.rotation.z = this._chassisBaseZ - this.bodyRoll;
      } else {
        this.chassisNode.rotation.z = this._chassisBaseZ + this.bodyPitch;
        this.chassisNode.rotation.x = this._chassisBaseX + this.bodyRoll;
      }
    }
  }

  dispose() {
    this.wheels.length = 0;
    this._driveshafts.length = 0;
    this._coolingFan = null;
    this._steeringWheel = null;
    this.chassisNode = null;
  }
}
