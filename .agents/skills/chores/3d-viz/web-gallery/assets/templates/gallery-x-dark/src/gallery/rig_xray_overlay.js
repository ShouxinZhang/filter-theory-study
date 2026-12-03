/**
 * Global Skeleton, Mechanical Joint & Socket X-Ray Overlay for StudioViewer.
 *
 * Three non-destructive visualization layers:
 * 1. Real skinned armature bones (`THREE.Bone` / `SkinnedMesh`):
 *    always-on-top cyan octahedral tapered bones + amber joint spheres + centerline.
 * 2. Mechanical movable joints (Hub, Rotor, Turret, Pivot, Door, Wheel, ...) in magenta
 *    & external attachment sockets (Socket_*, Mount_*, WeaponAnchor*) in emerald + local XYZ triads.
 * 3. Safe X-Ray Ghost skin mode (26% translucent, depthWrite=false) via non-destructive
 *    material cloning that NEVER mutates `@viz3d/kit-materials` singletons and NEVER disposes
 *    shared textures.
 */
import * as THREE from 'three';

export const SOCKET_NAME_RE = /^(Socket_|Mount_|WeaponAnchor)/i;
export const MECH_JOINT_NAME_RE = /(Hub|Rotor|Turret|Pivot|Door|Wheel|Boom|Arm|Bucket|Pitch|Azimuth|Gimbal|Stabilator|Rudder)/i;
export const GROUND_ROOT_NAME_RE = /^(root|armature|master|origin|bip001|操作中心|全ての親|センター|グルーブ)$/i;
export const PELVIS_ROOT_NAME_RE = /^(hips?|pelvis|cog|waist|spine_?0?0?|bip001[\s_-]?pelvis|センター2?|グルーブ2?|腰|下半身)$/i;
const VEHICLE_BONE_NAME_RE = /(Hull|Chassis|Fuselage|Cabin|Cockpit|Canopy|Wing|Tail|Skid|Track|Tread|Barrel|Gun|Cannon|Mast)/i;

const COLOR_BONE_BODY = 0x38bdf8;
const COLOR_BONE_EMISSIVE = 0x0ea5e9;
const COLOR_BONE_LINE = 0x7dd3fc;
const COLOR_JOINT_BODY = 0xfbbf24;
const COLOR_JOINT_EMISSIVE = 0xf59e0b;
const COLOR_MECH_BODY = 0xf472b6;
const COLOR_MECH_EMISSIVE = 0xdb2777;
const COLOR_SOCKET_BODY = 0x22c55e;
const COLOR_SOCKET_EMISSIVE = 0x16a34a;

const AXIS_X_COLOR = [0.94, 0.27, 0.27]; // X axis red
const AXIS_Y_COLOR = [0.13, 0.77, 0.37]; // Y axis green
const AXIS_Z_COLOR = [0.23, 0.51, 0.96]; // Z axis blue

const GHOST_OPACITY = 0.26;
const UP_VEC = new THREE.Vector3(0, 1, 0);
const CARDINAL_LOCAL_AXES = [
  new THREE.Vector3(0, 0, 1),
  new THREE.Vector3(0, 0, -1),
  new THREE.Vector3(0, -1, 0),
  new THREE.Vector3(0, 1, 0),
  new THREE.Vector3(1, 0, 0),
  new THREE.Vector3(-1, 0, 0),
];

function normalizeBoneName(name) {
  if (!name) return '';
  return String(name).trim().replace(/^mixamorig[:_]?/i, '');
}

/**
 * Detect virtual humanoid ground-root -> pelvis positioning links
 * (e.g. floor Root -> Hips) while strictly avoiding vehicle/mechanical bones.
 */
function classifyGroundRootPair(pair, boneSet, boneCount, modelMinY, modelHeight, posA, posB) {
  const pName = normalizeBoneName(pair.parent.name);
  const cName = normalizeBoneName(pair.child.name);

  if (
    MECH_JOINT_NAME_RE.test(pName) ||
    MECH_JOINT_NAME_RE.test(cName) ||
    VEHICLE_BONE_NAME_RE.test(pName) ||
    VEHICLE_BONE_NAME_RE.test(cName)
  ) {
    return { isVirtualRootLink: false, drawCompassOnParent: false };
  }

  posA.setFromMatrixPosition(pair.parent.matrixWorld);
  posB.setFromMatrixPosition(pair.child.matrixWorld);

  const parentRelY = posA.y - modelMinY;
  const dy = posB.y - posA.y;
  const horizDist = Math.hypot(posB.x - posA.x, posB.z - posA.z);

  const nameMatch = GROUND_ROOT_NAME_RE.test(pName) && PELVIS_ROOT_NAME_RE.test(cName);
  const isTopRootBone = !(
    pair.parent.parent &&
    pair.parent.parent.isBone &&
    boneSet.has(pair.parent.parent)
  );
  const geoMatch =
    isTopRootBone &&
    boneCount >= 6 &&
    modelHeight > 1e-4 &&
    parentRelY < 0.18 * modelHeight &&
    dy > 0.32 * modelHeight &&
    horizDist < 0.12 * modelHeight;

  if (!nameMatch && !geoMatch) {
    return { isVirtualRootLink: false, drawCompassOnParent: false };
  }

  const parentNearGround = modelHeight <= 1e-4 || parentRelY < 0.25 * modelHeight;
  return {
    isVirtualRootLink: true,
    drawCompassOnParent: parentNearGround,
  };
}

/**
 * Scan a loaded Three.js model tree and classify bones, skinned meshes,
 * mechanical movable joints, and external sockets.
 * @param {THREE.Object3D | null} root
 */
export function scanRigStructure(root) {
  const bones = [];
  const boneSet = new Set();
  const bonePairs = [];
  const sockets = [];
  const socketSet = new Set();
  const mechJoints = [];
  const mechJointSet = new Set();
  let skinnedMeshCount = 0;

  if (!root || typeof root.traverse !== 'function') {
    return {
      bones,
      bonePairs,
      sockets,
      mechJoints,
      mechPairs: [],
      stats: {
        boneCount: 0,
        skinnedMeshCount: 0,
        mechJointCount: 0,
        socketCount: 0,
      },
    };
  }

  root.traverse((obj) => {
    if (!obj || obj.userData?.__rigXrayInternal) return;

    if (obj.isSkinnedMesh) {
      skinnedMeshCount += 1;
      const skelBones = obj.skeleton?.bones;
      if (Array.isArray(skelBones)) {
        for (const b of skelBones) {
          if (b && b.isBone && !boneSet.has(b)) {
            boneSet.add(b);
            bones.push(b);
          }
        }
      }
    }

    if (obj.isBone) {
      if (!boneSet.has(obj)) {
        boneSet.add(obj);
        bones.push(obj);
      }
      return;
    }

    const name = obj.name || '';
    if (name && SOCKET_NAME_RE.test(name)) {
      if (!socketSet.has(obj)) {
        socketSet.add(obj);
        sockets.push(obj);
      }
      return;
    }

    if (
      obj !== root &&
      !obj.isSkinnedMesh &&
      name &&
      MECH_JOINT_NAME_RE.test(name)
    ) {
      if (!mechJointSet.has(obj)) {
        mechJointSet.add(obj);
        mechJoints.push(obj);
      }
    }
  });

  for (const bone of bones) {
    if (bone.parent && bone.parent.isBone && boneSet.has(bone.parent)) {
      bonePairs.push({ parent: bone.parent, child: bone });
    }
  }

  const mechPairs = [];
  for (const joint of mechJoints) {
    let ancestor = joint.parent;
    let linkParent = null;
    while (ancestor && ancestor !== root) {
      if (mechJointSet.has(ancestor) || boneSet.has(ancestor)) {
        linkParent = ancestor;
        break;
      }
      ancestor = ancestor.parent;
    }
    if (!linkParent && joint.parent) {
      linkParent = joint.parent;
    }
    if (linkParent && linkParent !== joint) {
      mechPairs.push({ parent: linkParent, child: joint });
    }
  }

  return {
    bones,
    bonePairs,
    sockets,
    mechJoints,
    mechPairs,
    stats: {
      boneCount: bones.length,
      skinnedMeshCount,
      mechJointCount: mechJoints.length,
      socketCount: sockets.length,
    },
  };
}

/**
 * Lightweight stats-only helper for StudioViewer._collectAuditAndNodes().
 * @param {THREE.Object3D | null} root
 */
export function collectRigStats(root) {
  return scanRigStructure(root).stats;
}

/**
 * Build a unit Blender-style octahedral bone geometry aligned along +Y from y=0 to y=1.
 * Waist at y=0.18 with half-width 1.0 (scaled dynamically per instance along X/Z).
 */
function createOctahedralBoneGeometry() {
  const w = 1.0;
  const waistY = 0.18;
  const pBase = [0, 0, 0];
  const pTip = [0, 1, 0];
  const c0 = [w, waistY, 0];
  const c1 = [0, waistY, w];
  const c2 = [-w, waistY, 0];
  const c3 = [0, waistY, -w];

  const tris = [
    // Lower pyramid (base -> waist)
    pBase, c1, c0,
    pBase, c2, c1,
    pBase, c3, c2,
    pBase, c0, c3,
    // Upper tapered shaft (waist -> tip)
    c0, c1, pTip,
    c1, c2, pTip,
    c2, c3, pTip,
    c3, c0, pTip,
  ];

  const positions = new Float32Array(tris.length * 3);
  for (let i = 0; i < tris.length; i++) {
    positions[i * 3] = tris[i][0];
    positions[i * 3 + 1] = tris[i][1];
    positions[i * 3 + 2] = tris[i][2];
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  geo.computeVertexNormals();
  return geo;
}

/**
 * Unit XZ-plane ground root compass outer ring + cardinal ticks + forward (+Z) chevron.
 * Radius = 1.0, rendered with amber LineBasicMaterial (`depthTest: false`).
 */
function createGroundCompassRingGeometry() {
  const segs = 48;
  const pts = [];
  const pushSeg = (x0, z0, x1, z1) => {
    pts.push(x0, 0, z0, x1, 0, z1);
  };

  for (let i = 0; i < segs; i++) {
    const a0 = (i / segs) * Math.PI * 2;
    const a1 = ((i + 1) / segs) * Math.PI * 2;
    pushSeg(Math.cos(a0), Math.sin(a0), Math.cos(a1), Math.sin(a1));
  }

  // Side & rear cardinal ticks (+X, -X, -Z)
  pushSeg(1.0, 0, 1.15, 0);
  pushSeg(-1.0, 0, -1.15, 0);
  pushSeg(0, -1.0, 0, -1.15);

  // Forward (+Z) directional chevron arrow
  pushSeg(-0.17, 1.04, 0, 1.36);
  pushSeg(0.17, 1.04, 0, 1.36);
  pushSeg(-0.17, 1.04, 0.17, 1.04);

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(pts), 3));
  return geo;
}

/**
 * Unit XZ-plane ground root inner dashed ring + centered crosshair reticle + 45° micro ticks.
 * Rendered with cyan LineBasicMaterial (`depthTest: false`).
 */
function createGroundCompassReticleGeometry() {
  const segs = 32;
  const innerR = 0.64;
  const pts = [];
  const pushSeg = (x0, z0, x1, z1) => {
    pts.push(x0, 0, z0, x1, 0, z1);
  };

  // Inner dashed circle (alternating arcs)
  for (let i = 0; i < segs; i += 2) {
    const a0 = (i / segs) * Math.PI * 2;
    const a1 = ((i + 1) / segs) * Math.PI * 2;
    pushSeg(Math.cos(a0) * innerR, Math.sin(a0) * innerR, Math.cos(a1) * innerR, Math.sin(a1) * innerR);
  }

  // Center crosshair with clean hub gap
  const gap = 0.16;
  const arm = 0.56;
  pushSeg(gap, 0, arm, 0);
  pushSeg(-gap, 0, -arm, 0);
  pushSeg(0, gap, 0, arm);
  pushSeg(0, -gap, 0, -arm);

  // Diagonal 45° micro ticks near outer rim
  const diag = Math.SQRT1_2;
  const r0 = 0.87;
  const r1 = 0.98;
  pushSeg(diag * r0, diag * r0, diag * r1, diag * r1);
  pushSeg(-diag * r0, diag * r0, -diag * r1, diag * r1);
  pushSeg(diag * r0, -diag * r0, diag * r1, -diag * r1);
  pushSeg(-diag * r0, -diag * r0, -diag * r1, -diag * r1);

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(pts), 3));
  return geo;
}

function setAxisVertexColors(colorArray, offset) {
  // X axis (2 vertices)
  colorArray[offset + 0] = AXIS_X_COLOR[0];
  colorArray[offset + 1] = AXIS_X_COLOR[1];
  colorArray[offset + 2] = AXIS_X_COLOR[2];
  colorArray[offset + 3] = AXIS_X_COLOR[0];
  colorArray[offset + 4] = AXIS_X_COLOR[1];
  colorArray[offset + 5] = AXIS_X_COLOR[2];
  // Y axis (2 vertices)
  colorArray[offset + 6] = AXIS_Y_COLOR[0];
  colorArray[offset + 7] = AXIS_Y_COLOR[1];
  colorArray[offset + 8] = AXIS_Y_COLOR[2];
  colorArray[offset + 9] = AXIS_Y_COLOR[0];
  colorArray[offset + 10] = AXIS_Y_COLOR[1];
  colorArray[offset + 11] = AXIS_Y_COLOR[2];
  // Z axis (2 vertices)
  colorArray[offset + 12] = AXIS_Z_COLOR[0];
  colorArray[offset + 13] = AXIS_Z_COLOR[1];
  colorArray[offset + 14] = AXIS_Z_COLOR[2];
  colorArray[offset + 15] = AXIS_Z_COLOR[0];
  colorArray[offset + 16] = AXIS_Z_COLOR[1];
  colorArray[offset + 17] = AXIS_Z_COLOR[2];
}

export class RigXrayOverlay {
  constructor(scene) {
    this.scene = scene;
    this.group = new THREE.Group();
    this.group.name = '__Studio_RigXrayOverlay';
    this.group.userData.__rigXrayInternal = true;
    this.group.visible = false;
    this.scene.add(this.group);

    this._root = null;
    this._charRadius = 1.0;
    this._modelHeight = 1.0;
    this._skeletonVisible = false;
    this._ghostEnabled = false;

    this._bones = [];
    this._bonePairs = [];
    this._bonePairGirthScales = null;
    this._groundRoots = [];
    this._groundRootSet = new Set();
    this._groundRootForwardAxes = [];
    this._boneJointScales = [];
    this._sockets = [];
    this._mechJoints = [];
    this._mechPairs = [];
    this._stats = {
      boneCount: 0,
      skinnedMeshCount: 0,
      mechJointCount: 0,
      socketCount: 0,
    };

    // Shared reusable geometries & materials owned strictly by RigXrayOverlay
    this._boneOctaGeo = createOctahedralBoneGeometry();
    this._jointSphereGeo = new THREE.SphereGeometry(1, 12, 10);
    this._diamondGeo = new THREE.OctahedronGeometry(1, 0);
    this._compassRingGeo = createGroundCompassRingGeometry();
    this._compassReticleGeo = createGroundCompassReticleGeometry();

    this._boneMat = new THREE.MeshLambertMaterial({
      color: COLOR_BONE_BODY,
      emissive: COLOR_BONE_EMISSIVE,
      emissiveIntensity: 0.55,
      transparent: true,
      opacity: 0.72,
      flatShading: true,
      depthTest: false,
      depthWrite: false,
      side: THREE.DoubleSide,
    });
    this._boneLineMat = new THREE.LineBasicMaterial({
      color: COLOR_BONE_LINE,
      transparent: true,
      opacity: 0.92,
      depthTest: false,
      depthWrite: false,
    });
    this._jointMat = new THREE.MeshLambertMaterial({
      color: COLOR_JOINT_BODY,
      emissive: COLOR_JOINT_EMISSIVE,
      emissiveIntensity: 0.65,
      transparent: true,
      opacity: 0.96,
      depthTest: false,
      depthWrite: false,
    });
    this._compassRingMat = new THREE.LineBasicMaterial({
      color: COLOR_JOINT_BODY,
      transparent: true,
      opacity: 0.92,
      depthTest: false,
      depthWrite: false,
    });
    this._compassReticleMat = new THREE.LineBasicMaterial({
      color: COLOR_BONE_LINE,
      transparent: true,
      opacity: 0.78,
      depthTest: false,
      depthWrite: false,
    });
    this._mechMat = new THREE.MeshLambertMaterial({
      color: COLOR_MECH_BODY,
      emissive: COLOR_MECH_EMISSIVE,
      emissiveIntensity: 0.6,
      transparent: true,
      opacity: 0.92,
      flatShading: true,
      depthTest: false,
      depthWrite: false,
    });
    this._mechLineMat = new THREE.LineBasicMaterial({
      color: COLOR_MECH_BODY,
      transparent: true,
      opacity: 0.85,
      depthTest: false,
      depthWrite: false,
    });
    this._socketMat = new THREE.MeshLambertMaterial({
      color: COLOR_SOCKET_BODY,
      emissive: COLOR_SOCKET_EMISSIVE,
      emissiveIntensity: 0.62,
      transparent: true,
      opacity: 0.96,
      flatShading: true,
      depthTest: false,
      depthWrite: false,
    });
    this._triadLineMat = new THREE.LineBasicMaterial({
      vertexColors: true,
      transparent: true,
      opacity: 0.95,
      depthTest: false,
      depthWrite: false,
    });

    // Dynamic per-model renderables
    this._boneInst = null;
    this._boneLines = null;
    this._jointInst = null;
    this._groundCompassGroups = [];
    this._mechInst = null;
    this._mechLines = null;
    this._mechTriads = null;
    this._socketInst = null;
    this._socketTriads = null;

    // Ghost material tracking (strictly restored & cloned-only disposal)
    this._ghostRecords = new Map();
    this._ghostClones = new Set();

    // Scratch math objects for zero-GC per-frame update()
    this._posA = new THREE.Vector3();
    this._posB = new THREE.Vector3();
    this._dir = new THREE.Vector3();
    this._scale = new THREE.Vector3();
    this._tmpScale = new THREE.Vector3();
    this._axisVec = new THREE.Vector3();
    this._quat = new THREE.Quaternion();
    this._mat4 = new THREE.Matrix4();
  }

  /**
   * Bind overlay to a loaded model root and rebuild overlay renderables.
   * @param {THREE.Object3D | null} root
   * @param {THREE.Vector3 | null} [bboxSize]
   */
  attach(root, bboxSize = null) {
    this.detach();
    if (!root) return { ...this._stats };

    this._root = root;
    root.updateMatrixWorld(true);

    const scan = scanRigStructure(root);

    const box = new THREE.Box3().setFromObject(root);
    let diag = 2.0;
    let modelMinY = 0;
    let modelHeight = 0;

    if (!box.isEmpty()) {
      const size = box.getSize(this._posA);
      diag = size.length();
      modelMinY = box.min.y;
      modelHeight = Math.max(0, size.y);
    }
    if (bboxSize && typeof bboxSize.length === 'function') {
      diag = bboxSize.length();
      if (modelHeight <= 1e-4 && Number.isFinite(bboxSize.y)) {
        modelHeight = Math.max(0, bboxSize.y);
      }
    }
    if (modelHeight <= 1e-4 && scan.bones.length > 0) {
      let minY = Infinity;
      let maxY = -Infinity;
      for (const b of scan.bones) {
        this._posA.setFromMatrixPosition(b.matrixWorld);
        if (this._posA.y < minY) minY = this._posA.y;
        if (this._posA.y > maxY) maxY = this._posA.y;
      }
      if (Number.isFinite(minY) && Number.isFinite(maxY) && maxY > minY) {
        modelMinY = minY;
        modelHeight = maxY - minY;
      }
    }

    // Keep marker proportions on millimetre-scale parts as well as full-size rigs.
    this._charRadius = diag > 0 && Number.isFinite(diag) ? diag * 0.5 : 0.12;
    this._modelHeight = modelHeight > 1e-4 ? modelHeight : this._charRadius * 1.8;

    this._bones = scan.bones;
    this._sockets = scan.sockets;
    this._mechJoints = scan.mechJoints;
    this._mechPairs = scan.mechPairs;
    this._stats = scan.stats;

    // Separate virtual humanoid ground-root -> pelvis links from octahedral bone shafts
    const boneSet = new Set(this._bones);
    const filteredPairs = [];
    const groundRoots = [];
    const groundRootSet = new Set();

    for (const pair of scan.bonePairs) {
      const verdict = classifyGroundRootPair(
        pair,
        boneSet,
        this._bones.length,
        modelMinY,
        this._modelHeight,
        this._posA,
        this._posB
      );
      if (verdict.isVirtualRootLink) {
        if (verdict.drawCompassOnParent && !groundRootSet.has(pair.parent)) {
          groundRootSet.add(pair.parent);
          groundRoots.push(pair.parent);
        }
        continue;
      }
      filteredPairs.push(pair);
    }

    this._bonePairs = filteredPairs;
    this._groundRoots = groundRoots;
    this._groundRootSet = groundRootSet;
    this._groundRootForwardAxes = this._resolveGroundRootForwardAxes(groundRoots);

    // Narrow octahedral width slightly on dense multi-child hubs (e.g. chest/pelvis/hand)
    const childCountByParent = new Map();
    for (const pair of this._bonePairs) {
      childCountByParent.set(pair.parent, (childCountByParent.get(pair.parent) || 0) + 1);
    }
    this._bonePairGirthScales = new Float32Array(this._bonePairs.length);
    for (let i = 0; i < this._bonePairs.length; i++) {
      const c = childCountByParent.get(this._bonePairs[i].parent) || 1;
      if (c >= 4) {
        this._bonePairGirthScales[i] = 0.66;
      } else if (c > 2) {
        this._bonePairGirthScales[i] = 0.72;
      } else {
        this._bonePairGirthScales[i] = 1.0;
      }
    }

    this._computeAdaptiveBoneJointScales();
    this._buildRenderables();

    this.group.visible = this._skeletonVisible;
    if (this._skeletonVisible) {
      this.update();
    }

    return { ...this._stats };
  }

  /**
   * Calibrate each ground root bone's local forward axis against the model root's
   * world +Z forward at rest pose so Blender/Maya/Mixamo Z-up & Y-up rigs all point accurately.
   */
  _resolveGroundRootForwardAxes(groundRoots) {
    if (!groundRoots.length || !this._root) return [];

    this._root.matrixWorld.decompose(this._posA, this._quat, this._tmpScale);
    this._dir.set(0, 0, 1).applyQuaternion(this._quat);
    this._dir.y = 0;
    if (this._dir.lengthSq() < 1e-6) {
      this._dir.set(0, 0, 1);
    } else {
      this._dir.normalize();
    }

    const axes = [];
    for (const rootBone of groundRoots) {
      rootBone.matrixWorld.decompose(this._posA, this._quat, this._tmpScale);
      let bestAxis = CARDINAL_LOCAL_AXES[0];
      let bestScore = -Infinity;
      for (const candidate of CARDINAL_LOCAL_AXES) {
        this._axisVec.copy(candidate).applyQuaternion(this._quat);
        this._axisVec.y = 0;
        const horizLen = Math.hypot(this._axisVec.x, this._axisVec.z);
        if (horizLen < 0.25) continue;
        const score = (this._axisVec.x * this._dir.x + this._axisVec.z * this._dir.z) / horizLen;
        if (score > bestScore) {
          bestScore = score;
          bestAxis = candidate;
        }
      }
      axes.push(bestAxis);
    }
    return axes;
  }

  /**
   * Detach from current model, restore any Ghost materials cleanly, and dispose
   * per-model dynamic buffers/instances.
   */
  detach() {
    this._restoreGhostMaterials();
    this._clearRenderables();
    this._root = null;
    this._modelHeight = 1.0;
    this._bones = [];
    this._bonePairs = [];
    this._bonePairGirthScales = null;
    this._groundRoots = [];
    this._groundRootSet.clear();
    this._groundRootForwardAxes = [];
    this._boneJointScales = [];
    this._sockets = [];
    this._mechJoints = [];
    this._mechPairs = [];
    this._stats = {
      boneCount: 0,
      skinnedMeshCount: 0,
      mechJointCount: 0,
      socketCount: 0,
    };
    this.group.visible = false;
  }

  _clearRenderables() {
    const lineObjs = [this._boneLines, this._mechLines, this._mechTriads, this._socketTriads];
    for (const line of lineObjs) {
      if (line) {
        this.group.remove(line);
        line.geometry.dispose();
      }
    }
    const instObjs = [this._boneInst, this._jointInst, this._mechInst, this._socketInst];
    for (const inst of instObjs) {
      if (inst) {
        this.group.remove(inst);
        if (typeof inst.dispose === 'function') {
          inst.dispose();
        }
      }
    }
    for (const compass of this._groundCompassGroups) {
      if (compass) {
        this.group.remove(compass);
      }
    }
    this._groundCompassGroups = [];
    this._boneInst = null;
    this._boneLines = null;
    this._jointInst = null;
    this._mechInst = null;
    this._mechLines = null;
    this._mechTriads = null;
    this._socketInst = null;
    this._socketTriads = null;
  }

  _computeAdaptiveBoneJointScales() {
    const r = this._charRadius;
    const unit = Math.min(1, r / 0.12);
    const minJointR = THREE.MathUtils.clamp(r * 0.0042, 0.0035 * unit, 0.06);
    const defaultJointR = THREE.MathUtils.clamp(r * 0.015, 0.0055 * unit, 0.16);
    const maxJointR = THREE.MathUtils.clamp(r * 0.022, 0.008 * unit, 0.22);

    const boneIndex = new Map();
    for (let i = 0; i < this._bones.length; i++) {
      boneIndex.set(this._bones[i], i);
    }

    const minLenPerBone = new Float32Array(this._bones.length);
    minLenPerBone.fill(Infinity);

    for (const pair of this._bonePairs) {
      this._posA.setFromMatrixPosition(pair.parent.matrixWorld);
      this._posB.setFromMatrixPosition(pair.child.matrixWorld);
      const len = this._posA.distanceTo(this._posB);
      if (len <= 1e-4 * unit) continue;
      const pi = boneIndex.get(pair.parent);
      const ci = boneIndex.get(pair.child);
      if (pi !== undefined && len < minLenPerBone[pi]) minLenPerBone[pi] = len;
      if (ci !== undefined && len < minLenPerBone[ci]) minLenPerBone[ci] = len;
    }

    this._boneJointScales = new Array(this._bones.length);
    for (let i = 0; i < this._bones.length; i++) {
      if (this._groundRootSet.has(this._bones[i])) {
        this._boneJointScales[i] = THREE.MathUtils.clamp(defaultJointR * 0.62, minJointR, maxJointR);
        continue;
      }
      const seg = minLenPerBone[i];
      if (Number.isFinite(seg)) {
        const jointRadius = THREE.MathUtils.clamp(seg * 0.14, minJointR, maxJointR);
        this._boneJointScales[i] = unit < 1 ? Math.min(jointRadius, seg * 0.2) : jointRadius;
      } else {
        this._boneJointScales[i] = defaultJointR;
      }
    }
  }

  _buildRenderables() {
    // Layer 1: Skinned Bones (octahedral shafts + centerline + amber joint spheres)
    if (this._bonePairs.length > 0) {
      const inst = new THREE.InstancedMesh(this._boneOctaGeo, this._boneMat, this._bonePairs.length);
      inst.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
      inst.frustumCulled = false;
      inst.renderOrder = 999;
      inst.userData.__rigXrayInternal = true;
      this.group.add(inst);
      this._boneInst = inst;

      const lineGeo = new THREE.BufferGeometry();
      const linePos = new Float32Array(this._bonePairs.length * 2 * 3);
      const posAttr = new THREE.BufferAttribute(linePos, 3);
      posAttr.setUsage(THREE.DynamicDrawUsage);
      lineGeo.setAttribute('position', posAttr);
      const lines = new THREE.LineSegments(lineGeo, this._boneLineMat);
      lines.frustumCulled = false;
      lines.renderOrder = 1000;
      lines.userData.__rigXrayInternal = true;
      this.group.add(lines);
      this._boneLines = lines;
    }

    // Layer 1b: Ground root compass ring + crosshair reticle (replaces vertical Root->Hips pole)
    for (let i = 0; i < this._groundRoots.length; i++) {
      const compassGroup = new THREE.Group();
      compassGroup.name = `__Studio_GroundRootCompass_${i}`;
      compassGroup.userData.__rigXrayInternal = true;

      const ring = new THREE.LineSegments(this._compassRingGeo, this._compassRingMat);
      ring.frustumCulled = false;
      ring.renderOrder = 1000;
      ring.userData.__rigXrayInternal = true;
      compassGroup.add(ring);

      const reticle = new THREE.LineSegments(this._compassReticleGeo, this._compassReticleMat);
      reticle.frustumCulled = false;
      reticle.renderOrder = 1000;
      reticle.userData.__rigXrayInternal = true;
      compassGroup.add(reticle);

      this.group.add(compassGroup);
      this._groundCompassGroups.push(compassGroup);
    }

    if (this._bones.length > 0) {
      const inst = new THREE.InstancedMesh(this._jointSphereGeo, this._jointMat, this._bones.length);
      inst.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
      inst.frustumCulled = false;
      inst.renderOrder = 1001;
      inst.userData.__rigXrayInternal = true;
      this.group.add(inst);
      this._jointInst = inst;
    }

    // Layer 2a: Mechanical movable joints (magenta pivots + chain lines + mini XYZ axes)
    if (this._mechJoints.length > 0) {
      const inst = new THREE.InstancedMesh(this._diamondGeo, this._mechMat, this._mechJoints.length);
      inst.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
      inst.frustumCulled = false;
      inst.renderOrder = 998;
      inst.userData.__rigXrayInternal = true;
      this.group.add(inst);
      this._mechInst = inst;

      const triadGeo = new THREE.BufferGeometry();
      const triadPos = new Float32Array(this._mechJoints.length * 6 * 3);
      const triadCol = new Float32Array(this._mechJoints.length * 6 * 3);
      for (let i = 0; i < this._mechJoints.length; i++) {
        setAxisVertexColors(triadCol, i * 18);
      }
      const posAttr = new THREE.BufferAttribute(triadPos, 3);
      posAttr.setUsage(THREE.DynamicDrawUsage);
      triadGeo.setAttribute('position', posAttr);
      triadGeo.setAttribute('color', new THREE.BufferAttribute(triadCol, 3));
      const triads = new THREE.LineSegments(triadGeo, this._triadLineMat);
      triads.frustumCulled = false;
      triads.renderOrder = 999;
      triads.userData.__rigXrayInternal = true;
      this.group.add(triads);
      this._mechTriads = triads;
    }

    if (this._mechPairs.length > 0) {
      const lineGeo = new THREE.BufferGeometry();
      const linePos = new Float32Array(this._mechPairs.length * 2 * 3);
      const posAttr = new THREE.BufferAttribute(linePos, 3);
      posAttr.setUsage(THREE.DynamicDrawUsage);
      lineGeo.setAttribute('position', posAttr);
      const lines = new THREE.LineSegments(lineGeo, this._mechLineMat);
      lines.frustumCulled = false;
      lines.renderOrder = 997;
      lines.userData.__rigXrayInternal = true;
      this.group.add(lines);
      this._mechLines = lines;
    }

    // Layer 2b: External attachment sockets (emerald diamonds + mini local XYZ axes)
    if (this._sockets.length > 0) {
      const inst = new THREE.InstancedMesh(this._diamondGeo, this._socketMat, this._sockets.length);
      inst.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
      inst.frustumCulled = false;
      inst.renderOrder = 1002;
      inst.userData.__rigXrayInternal = true;
      this.group.add(inst);
      this._socketInst = inst;

      const triadGeo = new THREE.BufferGeometry();
      const triadPos = new Float32Array(this._sockets.length * 6 * 3);
      const triadCol = new Float32Array(this._sockets.length * 6 * 3);
      for (let i = 0; i < this._sockets.length; i++) {
        setAxisVertexColors(triadCol, i * 18);
      }
      const posAttr = new THREE.BufferAttribute(triadPos, 3);
      posAttr.setUsage(THREE.DynamicDrawUsage);
      triadGeo.setAttribute('position', posAttr);
      triadGeo.setAttribute('color', new THREE.BufferAttribute(triadCol, 3));
      const triads = new THREE.LineSegments(triadGeo, this._triadLineMat);
      triads.frustumCulled = false;
      triads.renderOrder = 1003;
      triads.userData.__rigXrayInternal = true;
      this.group.add(triads);
      this._socketTriads = triads;
    }
  }

  /**
   * Toggle Layer 1 + Layer 2 visibility.
   * @param {boolean} enabled
   */
  setSkeletonVisible(enabled) {
    this._skeletonVisible = Boolean(enabled);
    this.group.visible = this._skeletonVisible && Boolean(this._root);
    if (this.group.visible) {
      this.update();
    }
  }

  isSkeletonVisible() {
    return this._skeletonVisible;
  }

  /**
   * Toggle Layer 3: translucent 26% Ghost X-Ray mode on model meshes.
   * Safely clones materials without mutating shared `@viz3d/kit-materials` singletons
   * and restores exact original material references on disable/detach.
   * @param {boolean} enabled
   */
  setMeshXrayGhost(enabled) {
    const next = Boolean(enabled);
    this._ghostEnabled = next;
    if (!this._root) return;
    if (next) {
      this._applyGhostMaterials();
    } else {
      this._restoreGhostMaterials();
    }
  }

  isMeshXrayGhost() {
    return this._ghostEnabled && this._ghostRecords.size > 0;
  }

  _cloneAsGhost(origMat, cloneCache) {
    if (!origMat || typeof origMat.clone !== 'function') return origMat;
    if (origMat.userData?.__rigXrayGhostClone) return origMat;
    if (cloneCache.has(origMat)) return cloneCache.get(origMat);

    const ghost = origMat.clone();
    ghost.transparent = true;
    ghost.opacity = GHOST_OPACITY;
    ghost.depthWrite = false;
    ghost.userData = { ...(origMat.userData || {}), __rigXrayGhostClone: true };
    ghost.needsUpdate = true;

    cloneCache.set(origMat, ghost);
    this._ghostClones.add(ghost);
    return ghost;
  }

  _applyGhostMaterials() {
    if (!this._root) return;
    if (this._ghostRecords.size > 0) return;

    const cloneCache = new Map();
    this._root.traverse((obj) => {
      if (!obj || !obj.isMesh || !obj.material || obj.userData?.__rigXrayInternal) return;
      const orig = obj.material;
      if (Array.isArray(orig)) {
        const ghostArr = orig.map((m) => this._cloneAsGhost(m, cloneCache));
        this._ghostRecords.set(obj, { originalMaterial: orig, ghostMaterial: ghostArr });
        obj.material = ghostArr;
      } else {
        const ghostMat = this._cloneAsGhost(orig, cloneCache);
        this._ghostRecords.set(obj, { originalMaterial: orig, ghostMaterial: ghostMat });
        obj.material = ghostMat;
      }
    });
  }

  _restoreGhostMaterials() {
    if (this._ghostRecords.size > 0) {
      for (const [mesh, rec] of this._ghostRecords.entries()) {
        if (mesh && rec) {
          mesh.material = rec.originalMaterial;
        }
      }
      this._ghostRecords.clear();
    }
    if (this._ghostClones.size > 0) {
      // Dispose ONLY the temporary cloned Material wrappers — NEVER dispose textures!
      for (const mat of this._ghostClones) {
        if (mat && typeof mat.dispose === 'function') {
          mat.dispose();
        }
      }
      this._ghostClones.clear();
    }
  }

  getStats() {
    return { ...this._stats };
  }

  /**
   * Zero-GC per-frame synchronization of bones, mechanical joints, and sockets.
   */
  update() {
    if (!this._skeletonVisible || !this._root) return;

    this._root.updateMatrixWorld(false);

    const r = this._charRadius;
    const unit = Math.min(1, r / 0.12);
    const minGirth = THREE.MathUtils.clamp(r * 0.004, 0.003 * unit, 0.04);
    const maxGirth = THREE.MathUtils.clamp(r * 0.024, 0.012 * unit, 0.24);
    const mechRadius = THREE.MathUtils.clamp(r * 0.018, 0.007 * unit, 0.22);
    const socketRadius = THREE.MathUtils.clamp(r * 0.022, 0.008 * unit, 0.26);
    const socketAxisLen = THREE.MathUtils.clamp(r * 0.075, 0.032 * unit, 0.85);
    const mechAxisLen = socketAxisLen * 0.65;

    // 1. Update octahedral bone shafts & centerlines
    if (this._boneInst && this._boneLines) {
      const linePos = this._boneLines.geometry.attributes.position.array;
      for (let i = 0; i < this._bonePairs.length; i++) {
        const pair = this._bonePairs[i];
        this._posA.setFromMatrixPosition(pair.parent.matrixWorld);
        this._posB.setFromMatrixPosition(pair.child.matrixWorld);

        const base = i * 6;
        linePos[base + 0] = this._posA.x;
        linePos[base + 1] = this._posA.y;
        linePos[base + 2] = this._posA.z;
        linePos[base + 3] = this._posB.x;
        linePos[base + 4] = this._posB.y;
        linePos[base + 5] = this._posB.z;

        this._dir.subVectors(this._posB, this._posA);
        const len = this._dir.length();
        if (len > 1e-5 * unit) {
          this._dir.divideScalar(len);
          this._quat.setFromUnitVectors(UP_VEC, this._dir);
          const girthScale = this._bonePairGirthScales ? this._bonePairGirthScales[i] : 1.0;
          const baseGirth = THREE.MathUtils.clamp(len * 0.13, minGirth, Math.min(maxGirth, len * 0.24));
          const girth = Math.max(minGirth * 0.65, baseGirth * girthScale);
          const width = unit < 1 ? Math.min(girth, len * 0.24) : girth;
          this._scale.set(width, len, width);
          this._mat4.compose(this._posA, this._quat, this._scale);
        } else {
          this._scale.set(0, 0, 0);
          this._quat.identity();
          this._mat4.compose(this._posA, this._quat, this._scale);
        }
        this._boneInst.setMatrixAt(i, this._mat4);
      }
      this._boneInst.instanceMatrix.needsUpdate = true;
      this._boneLines.geometry.attributes.position.needsUpdate = true;
    }

    // 1b. Update ground root compass rings & crosshairs (flat on XZ plane, yaw-aligned)
    if (this._groundCompassGroups.length > 0) {
      const compassR = THREE.MathUtils.clamp(this._modelHeight * 0.145, r * 0.14, r * 0.34);
      for (let i = 0; i < this._groundCompassGroups.length; i++) {
        const rootBone = this._groundRoots[i];
        const compass = this._groundCompassGroups[i];
        const fwdAxis = this._groundRootForwardAxes[i] || CARDINAL_LOCAL_AXES[0];

        rootBone.matrixWorld.decompose(this._posA, this._quat, this._tmpScale);
        this._axisVec.copy(fwdAxis).applyQuaternion(this._quat);

        let yaw = 0;
        if (Math.hypot(this._axisVec.x, this._axisVec.z) > 0.15) {
          yaw = Math.atan2(this._axisVec.x, this._axisVec.z);
        } else {
          this._root.matrixWorld.decompose(this._posB, this._quat, this._tmpScale);
          this._axisVec.set(0, 0, 1).applyQuaternion(this._quat);
          if (Math.hypot(this._axisVec.x, this._axisVec.z) > 1e-4) {
            yaw = Math.atan2(this._axisVec.x, this._axisVec.z);
          }
        }

        compass.position.copy(this._posA);
        compass.rotation.set(0, yaw, 0);
        compass.scale.setScalar(compassR);
      }
    }

    // 2. Update amber bone joint spheres
    if (this._jointInst) {
      this._quat.identity();
      for (let i = 0; i < this._bones.length; i++) {
        this._posA.setFromMatrixPosition(this._bones[i].matrixWorld);
        const s = this._boneJointScales[i];
        this._scale.set(s, s, s);
        this._mat4.compose(this._posA, this._quat, this._scale);
        this._jointInst.setMatrixAt(i, this._mat4);
      }
      this._jointInst.instanceMatrix.needsUpdate = true;
    }

    // 3. Update mechanical joint pivots, kinematic chain lines & mini XYZ triads
    if (this._mechInst && this._mechTriads) {
      const triadPos = this._mechTriads.geometry.attributes.position.array;
      for (let i = 0; i < this._mechJoints.length; i++) {
        this._mechJoints[i].matrixWorld.decompose(this._posA, this._quat, this._tmpScale);
        this._scale.set(mechRadius, mechRadius, mechRadius);
        this._mat4.compose(this._posA, this._quat, this._scale);
        this._mechInst.setMatrixAt(i, this._mat4);
        this._writeTriadSegments(triadPos, i * 18, this._posA, this._quat, mechAxisLen);
      }
      this._mechInst.instanceMatrix.needsUpdate = true;
      this._mechTriads.geometry.attributes.position.needsUpdate = true;
    }

    if (this._mechLines) {
      const linePos = this._mechLines.geometry.attributes.position.array;
      for (let i = 0; i < this._mechPairs.length; i++) {
        const pair = this._mechPairs[i];
        this._posA.setFromMatrixPosition(pair.parent.matrixWorld);
        this._posB.setFromMatrixPosition(pair.child.matrixWorld);
        const base = i * 6;
        linePos[base + 0] = this._posA.x;
        linePos[base + 1] = this._posA.y;
        linePos[base + 2] = this._posA.z;
        linePos[base + 3] = this._posB.x;
        linePos[base + 4] = this._posB.y;
        linePos[base + 5] = this._posB.z;
      }
      this._mechLines.geometry.attributes.position.needsUpdate = true;
    }

    // 4. Update external Socket diamonds & mini local XYZ triads
    if (this._socketInst && this._socketTriads) {
      const triadPos = this._socketTriads.geometry.attributes.position.array;
      for (let i = 0; i < this._sockets.length; i++) {
        this._sockets[i].matrixWorld.decompose(this._posA, this._quat, this._tmpScale);
        this._scale.set(socketRadius, socketRadius, socketRadius);
        this._mat4.compose(this._posA, this._quat, this._scale);
        this._socketInst.setMatrixAt(i, this._mat4);
        this._writeTriadSegments(triadPos, i * 18, this._posA, this._quat, socketAxisLen);
      }
      this._socketInst.instanceMatrix.needsUpdate = true;
      this._socketTriads.geometry.attributes.position.needsUpdate = true;
    }
  }

  _writeTriadSegments(posArray, offset, origin, quat, axisLen) {
    // X axis
    this._axisVec.set(axisLen, 0, 0).applyQuaternion(quat);
    posArray[offset + 0] = origin.x;
    posArray[offset + 1] = origin.y;
    posArray[offset + 2] = origin.z;
    posArray[offset + 3] = origin.x + this._axisVec.x;
    posArray[offset + 4] = origin.y + this._axisVec.y;
    posArray[offset + 5] = origin.z + this._axisVec.z;

    // Y axis
    this._axisVec.set(0, axisLen, 0).applyQuaternion(quat);
    posArray[offset + 6] = origin.x;
    posArray[offset + 7] = origin.y;
    posArray[offset + 8] = origin.z;
    posArray[offset + 9] = origin.x + this._axisVec.x;
    posArray[offset + 10] = origin.y + this._axisVec.y;
    posArray[offset + 11] = origin.z + this._axisVec.z;

    // Z axis
    this._axisVec.set(0, 0, axisLen).applyQuaternion(quat);
    posArray[offset + 12] = origin.x;
    posArray[offset + 13] = origin.y;
    posArray[offset + 14] = origin.z;
    posArray[offset + 15] = origin.x + this._axisVec.x;
    posArray[offset + 16] = origin.y + this._axisVec.y;
    posArray[offset + 17] = origin.z + this._axisVec.z;
  }

  dispose() {
    this.detach();
    this.scene.remove(this.group);
    this._boneOctaGeo.dispose();
    this._jointSphereGeo.dispose();
    this._diamondGeo.dispose();
    this._compassRingGeo.dispose();
    this._compassReticleGeo.dispose();
    this._boneMat.dispose();
    this._boneLineMat.dispose();
    this._jointMat.dispose();
    this._compassRingMat.dispose();
    this._compassReticleMat.dispose();
    this._mechMat.dispose();
    this._mechLineMat.dispose();
    this._socketMat.dispose();
    this._triadLineMat.dispose();
  }
}
