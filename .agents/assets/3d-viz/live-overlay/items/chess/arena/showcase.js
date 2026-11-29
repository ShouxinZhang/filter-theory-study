/**
 * Autonomous Gallery Showcase Actor for `chess.board.arena` (64m Giant Chessboard Full Assembly).
 * Loads the 6 piece prototypes (32 standard opening instances: 16 ivory white + 16 obsidian black)
 * and 3 prop prototypes (8 bronze ladders + 6 glowing jump pads + 1 giant mechanical chess clock)
 * into the exact local coordinate space of `chessboard_arena.glb` with zero gallery host coupling.
 */
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

const TEXTURE_KEYS = [
  'map', 'normalMap', 'roughnessMap', 'metalnessMap', 'emissiveMap',
  'aoMap', 'alphaMap', 'bumpMap', 'displacementMap', 'lightMap',
  'envMap', 'specularMap', 'specularColorMap', 'specularIntensityMap',
  'clearcoatMap', 'clearcoatRoughnessMap', 'clearcoatNormalMap',
  'sheenColorMap', 'sheenRoughnessMap', 'transmissionMap', 'thicknessMap',
  'iridescenceMap', 'iridescenceThicknessMap', 'anisotropyMap',
];

const GLB_URLS = Object.freeze({
  pawn: new URL('../../../resources/giant-chess/pieces/pawn.glb', import.meta.url).href,
  rook: new URL('../../../resources/giant-chess/pieces/rook.glb', import.meta.url).href,
  knight: new URL('../../../resources/giant-chess/pieces/knight.glb', import.meta.url).href,
  bishop: new URL('../../../resources/giant-chess/pieces/bishop.glb', import.meta.url).href,
  queen: new URL('../../../resources/giant-chess/pieces/queen.glb', import.meta.url).href,
  king: new URL('../../../resources/giant-chess/pieces/king.glb', import.meta.url).href,
  ladder: new URL('../../../resources/giant-chess/props/ladder.glb', import.meta.url).href,
  jumpPad: new URL('../../../resources/giant-chess/props/jump_pad.glb', import.meta.url).href,
  clock: new URL('../../../resources/giant-chess/props/chess_clock.glb', import.meta.url).href,
});

const BACK_RANK = ['rook', 'knight', 'bishop', 'queen', 'king', 'bishop', 'knight', 'rook'];

const LEAN_RAD = (10 * Math.PI) / 180;

const LADDER_SPECS = [
  { x: -28, z: 28 - 2.32, baseY: 0, dirZ: -1, scaleY: 0.94 },
  { x: -28, z: -28 + 2.32, baseY: 0, dirZ: 1, scaleY: 0.94 },
  { x: -4, z: 28 - 2.55, baseY: 0, dirZ: -1, scaleY: 0.78 },
  { x: -4 - 1.55, z: 28, baseY: 4.20, dirX: -1, scaleY: 0.98 },
  { x: 4, z: 28 - 2.72, baseY: 0, dirZ: -1, scaleY: 0.80 },
  { x: 4 + 1.72, z: 28, baseY: 4.30, dirX: 1, scaleY: 1.05 },
  { x: 4, z: -28 + 2.72, baseY: 0, dirZ: 1, scaleY: 0.80 },
  { x: 4 + 1.72, z: -28, baseY: 4.30, dirX: 1, scaleY: 1.05 },
];

const JUMP_PAD_SQUARES = [
  { label: 'c4', col: 2, rank: 3 },
  { label: 'f4', col: 5, rank: 3 },
  { label: 'd5', col: 3, rank: 4 },
  { label: 'e5', col: 4, rank: 4 },
  { label: 'b3', col: 1, rank: 2 },
  { label: 'g6', col: 6, rank: 5 },
];

const CLOCK_PLACEMENT = Object.freeze({
  x: 46.5,
  y: -1.80,
  z: 0,
  rotY: -Math.PI / 2,
});

// 3/4 overhead hero angle from South-West (White front-left) so White/Black armies face each other
// and the giant East chess clock's twin dial faces point directly toward the viewer.
const HERO_CAMERA = Object.freeze({
  azimuthDeg: -36,
  elevationDeg: 34,
  distanceFactor: 0.84,
  targetY: 1.8,
});

let _mountRev = 0;
let _viewer = null;
let _assemblyGroup = null;
let _assemblyVisible = true;
let _elapsedSec = 0;
const _loadedTemplates = [];
const _ownedMaterials = [];
const _glowMats = [];

function squareCenter(col, rank) {
  return {
    x: -28 + col * 8,
    z: 28 - rank * 8,
  };
}

function applyMeshDefaults(root, wireframe) {
  root.traverse((obj) => {
    if (!obj.isMesh) return;
    obj.castShadow = true;
    obj.receiveShadow = true;
    if (!obj.material) return;
    const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
    for (let i = 0; i < mats.length; i++) {
      const mat = mats[i];
      if (mat && 'wireframe' in mat) {
        mat.wireframe = wireframe;
      }
    }
  });
}

function clonePieceMesh(template, isBlack, blackBodyMat, blackTrimMat, wireframe) {
  const clone = template.clone(true);
  clone.traverse((obj) => {
    if (!obj.isMesh) return;
    obj.castShadow = true;
    obj.receiveShadow = true;
    if (isBlack && obj.material) {
      const replaceOne = (mat) => {
        const name = mat?.name || '';
        if (name.includes('Body') || name.includes('Marble')) return blackBodyMat;
        if (name.includes('Trim') || name.includes('Brass')) return blackTrimMat;
        return blackBodyMat;
      };
      obj.material = Array.isArray(obj.material)
        ? obj.material.map(replaceOne)
        : replaceOne(obj.material);
    }
    if (obj.material) {
      const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
      for (let i = 0; i < mats.length; i++) {
        const mat = mats[i];
        if (mat && 'wireframe' in mat) {
          mat.wireframe = wireframe;
        }
      }
    }
  });
  return clone;
}

function build32PiecesGroup(assets, wireframe) {
  const group = new THREE.Group();
  group.name = 'CHESS_Pieces_32';

  const blackBodyMat = new THREE.MeshStandardMaterial({
    name: 'CHESS_Black_Obsidian',
    color: 0x1c2028,
    roughness: 0.24,
    metalness: 0.22,
    wireframe,
  });
  const blackTrimMat = new THREE.MeshStandardMaterial({
    name: 'CHESS_Black_Bronze',
    color: 0xc89b54,
    roughness: 0.34,
    metalness: 0.86,
    wireframe,
  });
  _ownedMaterials.push(blackBodyMat, blackTrimMat);

  const addPiece = (type, side, col, rank) => {
    const { x, z } = squareCenter(col, rank);
    const isBlack = side === 'black';
    const piece = clonePieceMesh(assets[type], isBlack, blackBodyMat, blackTrimMat, wireframe);
    piece.position.set(x, 0, z);
    if (type === 'knight') {
      piece.rotation.y = isBlack ? -Math.PI / 2 : Math.PI / 2;
    }
    piece.name = `CHESS_${side}_${type}_${col}_${rank}`;
    group.add(piece);
  };

  for (let col = 0; col < 8; col++) {
    addPiece(BACK_RANK[col], 'white', col, 0);
    addPiece('pawn', 'white', col, 1);
  }
  for (let col = 0; col < 8; col++) {
    addPiece(BACK_RANK[col], 'black', col, 7);
    addPiece('pawn', 'black', col, 6);
  }

  return group;
}

function build8LaddersGroup(ladderTemplate, wireframe) {
  const group = new THREE.Group();
  group.name = 'CHESS_Ladders_8';

  LADDER_SPECS.forEach((s, idx) => {
    const mesh = ladderTemplate.clone(true);
    applyMeshDefaults(mesh, wireframe);

    const holder = new THREE.Group();
    holder.name = `CHESS_Ladder_${idx + 1}`;
    holder.position.set(s.x, s.baseY, s.z);

    if (s.dirZ === -1) {
      holder.rotation.y = Math.PI;
      mesh.rotation.x = LEAN_RAD;
    } else if (s.dirZ === 1) {
      holder.rotation.y = 0;
      mesh.rotation.x = LEAN_RAD;
    } else if (s.dirX === -1) {
      holder.rotation.y = -Math.PI / 2;
      mesh.rotation.x = LEAN_RAD;
    } else if (s.dirX === 1) {
      holder.rotation.y = Math.PI / 2;
      mesh.rotation.x = LEAN_RAD;
    }

    mesh.scale.set(1, s.scaleY, 1);
    holder.add(mesh);
    group.add(holder);
  });

  return group;
}

function build6JumpPadsGroup(padTemplate, wireframe) {
  const group = new THREE.Group();
  group.name = 'CHESS_JumpPads_6';

  JUMP_PAD_SQUARES.forEach((sq) => {
    const { x, z } = squareCenter(sq.col, sq.rank);
    const pad = padTemplate.clone(true);

    pad.traverse((obj) => {
      if (!obj.isMesh) return;
      obj.castShadow = true;
      obj.receiveShadow = true;
      if (!obj.material) return;

      const handleMat = (mat) => {
        if (!mat) return mat;
        const matName = mat.name || '';
        if (matName.includes('XBlue') || matName.includes('Glow')) {
          const cloned = mat.clone();
          cloned.emissive = new THREE.Color(0x1d9bf0);
          cloned.emissiveIntensity = 1.4;
          if ('wireframe' in cloned) cloned.wireframe = wireframe;
          _ownedMaterials.push(cloned);
          _glowMats.push(cloned);
          return cloned;
        }
        if ('wireframe' in mat) mat.wireframe = wireframe;
        return mat;
      };

      obj.material = Array.isArray(obj.material)
        ? obj.material.map(handleMat)
        : handleMat(obj.material);
    });

    pad.position.set(x, 0, z);
    pad.name = `CHESS_JumpPad_${sq.label}`;
    group.add(pad);
  });

  return group;
}

function buildChessClockNode(clockScene, wireframe) {
  const clock = clockScene.clone(true);
  applyMeshDefaults(clock, wireframe);
  clock.position.set(CLOCK_PLACEMENT.x, CLOCK_PLACEMENT.y, CLOCK_PLACEMENT.z);
  clock.rotation.y = CLOCK_PLACEMENT.rotY;
  clock.name = 'CHESS_Giant_Clock';
  return clock;
}

function disposeObjectTrees(roots, extraMaterials = [], protectedEnvTex = null) {
  const geometries = new Set();
  const materials = new Set();
  const textures = new Set();

  for (let i = 0; i < extraMaterials.length; i++) {
    const m = extraMaterials[i];
    if (m) materials.add(m);
  }

  for (let r = 0; r < roots.length; r++) {
    const root = roots[r];
    if (!root) continue;
    root.traverse((obj) => {
      if (obj.geometry) geometries.add(obj.geometry);
      if (obj.material) {
        const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
        for (let i = 0; i < mats.length; i++) {
          const mat = mats[i];
          if (mat) materials.add(mat);
        }
      }
    });
  }

  for (const mat of materials) {
    for (let k = 0; k < TEXTURE_KEYS.length; k++) {
      const tex = mat[TEXTURE_KEYS[k]];
      if (tex && tex.isTexture && tex !== protectedEnvTex && typeof tex.dispose === 'function') {
        textures.add(tex);
      }
    }
  }

  for (const tex of textures) tex.dispose();
  for (const mat of materials) {
    if (typeof mat.dispose === 'function') mat.dispose();
  }
  for (const geo of geometries) {
    if (typeof geo.dispose === 'function') geo.dispose();
  }
}

function frameAssembledArena(viewer, root) {
  if (!viewer || !root) return;
  root.updateMatrixWorld(true);

  const bbox = new THREE.Box3().setFromObject(root);
  if (bbox.isEmpty()) return;

  const sphere = new THREE.Sphere();
  bbox.getBoundingSphere(sphere);
  const center = bbox.getCenter(new THREE.Vector3());
  const radius = Math.max(sphere.radius, 1);

  viewer._modelBBox = bbox;
  viewer._modelSphere = sphere;

  if (viewer._bboxHelper) {
    viewer._bboxHelper.setFromObject(root);
  }
  if (typeof viewer._updateShadowFrustum === 'function') {
    viewer._updateShadowFrustum(center, radius);
  }
  if (viewer._humanRef) {
    const humanX = bbox.max.x + Math.max(0.65, radius * 0.14);
    viewer._humanRef.position.set(humanX, 0, center.z);
  }

  if (viewer.camera && viewer.controls) {
    const fovRad = THREE.MathUtils.degToRad(viewer.camera.fov || 42);
    const aspect = Math.max(0.55, viewer.camera.aspect || 1.25);
    const fit = HERO_CAMERA.distanceFactor * Math.max(1, 1.12 / aspect);
    const dist = (radius / Math.sin(fovRad / 2)) * fit;
    const azimuth = THREE.MathUtils.degToRad(HERO_CAMERA.azimuthDeg);
    const elevation = THREE.MathUtils.degToRad(HERO_CAMERA.elevationDeg);
    const cosEl = Math.cos(elevation);

    const target = new THREE.Vector3(center.x, HERO_CAMERA.targetY, center.z);
    const camPos = new THREE.Vector3(
      target.x + dist * cosEl * Math.sin(azimuth),
      target.y + dist * Math.sin(elevation),
      target.z + dist * cosEl * Math.cos(azimuth)
    );

    if (viewer._frameHomeTarget) viewer._frameHomeTarget.copy(target);
    if (viewer._frameHomePos) viewer._frameHomePos.copy(camPos);

    viewer.camera.near = Math.max(0.05, Math.min(0.5, radius * 0.008));
    viewer.camera.far = Math.max(400, radius * 45);
    viewer.camera.updateProjectionMatrix();

    viewer.controls.minDistance = Math.max(4, radius * 0.15);
    viewer.controls.maxDistance = Math.max(120, radius * 14);

    if (typeof viewer.resetView === 'function') {
      viewer.resetView();
    } else {
      viewer.camera.position.copy(camPos);
      viewer.controls.target.copy(target);
      viewer.controls.update();
    }
  }
}

export default {
  id: 'chess.board.arena',

  async mount(ctx) {
    this.dispose();
    const rev = ++_mountRev;
    const viewer = ctx?.viewer;
    if (!viewer) return;

    const hostRoot = viewer._currentModel || viewer.scene;
    if (!hostRoot) return;

    const loader = viewer.loader || new GLTFLoader();
    const keys = Object.keys(GLB_URLS);
    const gltfs = await Promise.all(
      keys.map((key) => loader.loadAsync(GLB_URLS[key]))
    );

    // Abort & dispose cleanly if the user switched away while GLBs were still loading
    if (
      rev !== _mountRev ||
      viewer._disposed ||
      (viewer._currentModel && viewer._currentModel !== hostRoot)
    ) {
      disposeObjectTrees(
        gltfs.map((g) => g?.scene).filter(Boolean),
        [],
        viewer?.scene?.environment || null
      );
      return;
    }

    const assets = {};
    keys.forEach((key, idx) => {
      const scene = gltfs[idx].scene;
      assets[key] = scene;
      _loadedTemplates.push(scene);
    });

    const wireframe = Boolean(viewer._wireframe);
    const assembly = new THREE.Group();
    assembly.name = 'CHESS_Arena_Showcase_Assembly';

    assembly.add(build32PiecesGroup(assets, wireframe));
    assembly.add(build8LaddersGroup(assets.ladder, wireframe));
    assembly.add(build6JumpPadsGroup(assets.jumpPad, wireframe));
    assembly.add(buildChessClockNode(assets.clock, wireframe));

    // Attach directly under chessboard_arena.glb root so local coordinates match 1:1
    hostRoot.add(assembly);
    _viewer = viewer;
    _assemblyGroup = assembly;
    _assemblyVisible = true;
    _elapsedSec = 0;

    frameAssembledArena(viewer, hostRoot);
  },

  update(dt) {
    if (!_assemblyGroup || !_assemblyVisible || _glowMats.length === 0) return;
    const step = Math.min(Math.max(Number.isFinite(dt) ? dt : 0.016, 0), 0.1);
    _elapsedSec += step;
    const intensity = 1.15 + 0.45 * Math.sin(_elapsedSec * 3.8);
    for (let i = 0; i < _glowMats.length; i++) {
      _glowMats[i].emissiveIntensity = intensity;
    }
  },

  getActions() {
    return [
      {
        id: 'toggle-assembly',
        label: _assemblyVisible ? '隐藏棋子与道具' : '显示棋子与道具',
        title: _assemblyVisible
          ? '临时隐藏 32 枚棋子与 15 件跑酷设施，对比纯棋盘底座'
          : '恢复显示完整 32 枚棋子与 15 件跑酷设施',
        active: !_assemblyVisible,
        onClick: () => {
          _assemblyVisible = !_assemblyVisible;
          if (_assemblyGroup) {
            _assemblyGroup.visible = _assemblyVisible;
          }
        },
      },
    ];
  },

  dispose() {
    _mountRev++;
    const protectedEnv = _viewer?.scene?.environment || null;

    if (_assemblyGroup && _assemblyGroup.parent) {
      _assemblyGroup.parent.remove(_assemblyGroup);
    }

    const rootsToDispose = [];
    if (_assemblyGroup) rootsToDispose.push(_assemblyGroup);
    for (let i = 0; i < _loadedTemplates.length; i++) {
      rootsToDispose.push(_loadedTemplates[i]);
    }

    disposeObjectTrees(rootsToDispose, _ownedMaterials, protectedEnv);

    _assemblyGroup = null;
    _viewer = null;
    _loadedTemplates.length = 0;
    _ownedMaterials.length = 0;
    _glowMats.length = 0;
    _assemblyVisible = true;
    _elapsedSec = 0;
  },
};
