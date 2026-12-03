import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

import { textureKeys as TEXTURE_KEYS, describeMaterials } from './material_audit.js';
import { drawMaterialSample } from './material_sample.js';
import { RigXrayOverlay, collectRigStats } from './rig_xray_overlay.js';

const LIGHTING_PRESETS = {
  day: {
    bg: 0x162231,
    exposure: 1.15,
    envIntensity: 0.95,
    hemiSky: 0xdbeafe,
    hemiGround: 0x3b4252,
    hemiIntensity: 0.95,
    keyColor: 0xfff5e0,
    keyIntensity: 2.5,
    keyPos: [14, 24, 16],
    fillColor: 0x93c5fd,
    fillIntensity: 0.65,
    fillPos: [-16, 10, -10],
    rimColor: 0xe0f2fe,
    rimIntensity: 0.5,
    rimPos: [0, 12, -20],
  },
  studio: {
    bg: 0x000000,
    exposure: 1.08,
    envIntensity: 0.92,
    hemiSky: 0xe7e9ea,
    hemiGround: 0x16181c,
    hemiIntensity: 0.72,
    keyColor: 0xffffff,
    keyIntensity: 2.1,
    keyPos: [12, 18, 14],
    fillColor: 0xdbeafe,
    fillIntensity: 0.85,
    fillPos: [-14, 9, 10],
    rimColor: 0x1d9bf0,
    rimIntensity: 0.95,
    rimPos: [-8, 12, -16],
  },
  night: {
    bg: 0x000000,
    exposure: 0.98,
    envIntensity: 0.35,
    hemiSky: 0x2f3336,
    hemiGround: 0x000000,
    hemiIntensity: 0.35,
    keyColor: 0xe7e9ea,
    keyIntensity: 0.72,
    keyPos: [10, 14, 12],
    fillColor: 0x16181c,
    fillIntensity: 0.55,
    fillPos: [-14, 6, 8],
    rimColor: 0x1d9bf0,
    rimIntensity: 2.6,
    rimPos: [-10, 12, -15],
  },
};

function createHumanSilhouette() {
  const group = new THREE.Group();
  group.name = '__Studio_HumanRef_180cm';

  const bodyMat = new THREE.MeshStandardMaterial({
    color: 0x1d9bf0,
    emissive: 0x0d4f7a,
    emissiveIntensity: 0.35,
    roughness: 0.45,
    metalness: 0.1,
    transparent: true,
    opacity: 0.72,
  });
  const ringMat = new THREE.MeshBasicMaterial({
    color: 0x1d9bf0,
    transparent: true,
    opacity: 0.48,
    side: THREE.DoubleSide,
  });

  // 底座比例环 (半径 0.32 m)
  const baseRing = new THREE.Mesh(new THREE.RingGeometry(0.28, 0.32, 32), ringMat);
  baseRing.rotation.x = -Math.PI / 2;
  baseRing.position.y = 0.004;
  group.add(baseRing);

  // 双腿 (0.00 ~ 0.88 m)
  const legGeo = new THREE.CylinderGeometry(0.068, 0.052, 0.88, 12);
  for (const sx of [-0.1, 0.1]) {
    const leg = new THREE.Mesh(legGeo, bodyMat);
    leg.position.set(sx, 0.44, 0);
    leg.castShadow = true;
    group.add(leg);
  }

  // 躯干 (0.88 ~ 1.46 m)
  const torso = new THREE.Mesh(new THREE.CylinderGeometry(0.185, 0.145, 0.58, 16), bodyMat);
  torso.position.set(0, 1.17, 0);
  torso.castShadow = true;
  group.add(torso);

  // 双肩横梁 (1.42 m)
  const shoulders = new THREE.Mesh(new THREE.CapsuleGeometry(0.065, 0.32, 6, 12), bodyMat);
  shoulders.rotation.z = Math.PI / 2;
  shoulders.position.set(0, 1.42, 0);
  group.add(shoulders);

  // 双臂 (0.86 ~ 1.42 m)
  const armGeo = new THREE.CylinderGeometry(0.048, 0.04, 0.56, 10);
  for (const sx of [-0.24, 0.24]) {
    const arm = new THREE.Mesh(armGeo, bodyMat);
    arm.position.set(sx, 1.13, 0);
    arm.rotation.z = sx < 0 ? 0.08 : -0.08;
    group.add(arm);
  }

  // 颈部 (1.46 ~ 1.56 m)
  const neck = new THREE.Mesh(new THREE.CylinderGeometry(0.052, 0.058, 0.1, 10), bodyMat);
  neck.position.set(0, 1.51, 0);
  group.add(neck);

  // 头部 (中心 1.68 m，半径 0.12 m -> 顶高精确 1.80 m)
  const head = new THREE.Mesh(new THREE.SphereGeometry(0.12, 16, 14), bodyMat);
  head.position.set(0, 1.68, 0);
  head.castShadow = true;
  group.add(head);

  group.visible = false;
  return group;
}

export class StudioViewer {
  constructor(container, callbacks = {}) {
    this.container = container;
    this.callbacks = callbacks;

    this._loadToken = 0;
    this._currentModel = null;
    this._modelBBox = null;
    this._modelSphere = null;
    this._bboxHelper = null;
    this._selectionBoxHelper = null;
    this._axesHelper = null;
    this._gridHelper = null;
    this._gridScaleLabel = '网格 1m / 格';

    this._wireframe = false;
    this._showBBox = false;
    this._showAxes = false;
    this._showHuman = false;
    this._skeletonXray = false;
    this._meshXrayGhost = false;
    this._ghostSuspended = false;
    this._rigOverlay = null;
    this._rigStats = { boneCount: 0, skinnedMeshCount: 0, mechJointCount: 0, socketCount: 0 };
    this._turntable = false;
    this._paused = false;
    this._lightingPreset = 'studio';

    this._nodeMap = new Map();
    this._selectedUuid = null;
    this._isolatedUuid = null;
    this._emissiveBackup = new Map();

    this._mixer = null;
    this._clips = [];
    this._activeAction = null;
    this._animPlaying = false;
    this._animSpeed = 1.0;

    this._frameHomePos = new THREE.Vector3(4, 3, 5);
    this._frameHomeTarget = new THREE.Vector3(0, 1, 0);

    this._clock = new THREE.Clock();
    this._rafId = 0;
    this._disposed = false;

    this._initRenderer();
    this._initScene();
    this._initLights();
    this._initStageHelpers();
    this._initControls();
    this._initResizeObserver();
    this.setLightingPreset('studio');
    this._animate();
  }

  _initRenderer() {
    this.renderer = new THREE.WebGLRenderer({
      antialias: true,
      powerPreference: 'high-performance',
    });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.setSize(this.container.clientWidth || 800, this.container.clientHeight || 600);
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.05;
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.container.appendChild(this.renderer.domElement);
  }

  _initScene() {
    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0x000000);

    this.camera = new THREE.PerspectiveCamera(
      42,
      (this.container.clientWidth || 800) / Math.max(1, this.container.clientHeight || 600),
      0.05,
      500
    );
    this.camera.position.copy(this._frameHomePos);

    // RoomEnvironment PMREM IBL
    const pmrem = new THREE.PMREMGenerator(this.renderer);
    const roomEnv = new RoomEnvironment();
    this._envRT = pmrem.fromScene(roomEnv, 0.04);
    this.scene.environment = this._envRT.texture;
    roomEnv.dispose();
    pmrem.dispose();

    this.loader = new GLTFLoader();
  }

  _initLights() {
    this.hemiLight = new THREE.HemisphereLight(0xe2e8f0, 0x1e2430, 0.65);
    this.scene.add(this.hemiLight);

    this.keyLight = new THREE.DirectionalLight(0xffffff, 1.85);
    this.keyLight.position.set(12, 18, 14);
    this.keyLight.castShadow = true;
    this.keyLight.shadow.mapSize.set(2048, 2048);
    this.keyLight.shadow.bias = -0.0004;
    this.keyLight.shadow.normalBias = 0.02;
    this.scene.add(this.keyLight);

    this.fillLight = new THREE.DirectionalLight(0xbcd4f5, 0.75);
    this.fillLight.position.set(-14, 9, 10);
    this.scene.add(this.fillLight);

    this.rimLight = new THREE.DirectionalLight(0x7dd3fc, 0.8);
    this.rimLight.position.set(-8, 12, -16);
    this.scene.add(this.rimLight);
  }

  _initStageHelpers() {
    // 阴影接收地面
    const shadowPlaneGeo = new THREE.PlaneGeometry(400, 400);
    const shadowPlaneMat = new THREE.ShadowMaterial({ opacity: 0.34 });
    this._shadowFloor = new THREE.Mesh(shadowPlaneGeo, shadowPlaneMat);
    this._shadowFloor.rotation.x = -Math.PI / 2;
    this._shadowFloor.position.y = -0.002;
    this._shadowFloor.receiveShadow = true;
    this.scene.add(this._shadowFloor);

    // 自适应网格（初始 20 m，1 m/格）
    this._rebuildGrid(2.0);

    // 世界坐标轴
    this._axesHelper = new THREE.AxesHelper(2.0);
    this._axesHelper.visible = false;
    this.scene.add(this._axesHelper);

    // 1.80 m 人物比例尺
    this._humanRef = createHumanSilhouette();
    this.scene.add(this._humanRef);

    // 骨骼 / 机械关节 / Socket X-Ray 透视层
    this._rigOverlay = new RigXrayOverlay(this.scene);
  }

  _initControls() {
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.07;
    this.controls.autoRotate = false;
    this.controls.autoRotateSpeed = 1.8;
    this.controls.target.copy(this._frameHomeTarget);
    this.controls.update();
  }

  _initResizeObserver() {
    this._resizeObserver = new ResizeObserver(() => {
      if (this._disposed) return;
      const w = Math.max(1, this.container.clientWidth);
      const h = Math.max(1, this.container.clientHeight);
      this.camera.aspect = w / h;
      this.camera.updateProjectionMatrix();
      this.renderer.setSize(w, h);
    });
    this._resizeObserver.observe(this.container);
  }

  _rebuildGrid(radius) {
    if (this._gridHelper) {
      this.scene.remove(this._gridHelper);
      this._gridHelper.geometry.dispose();
      if (Array.isArray(this._gridHelper.material)) {
        this._gridHelper.material.forEach((m) => m.dispose());
      } else {
        this._gridHelper.material.dispose();
      }
      this._gridHelper = null;
    }

    let size = 20;
    let divisions = 20;
    let label = '网格 1 m / 格';

    if (radius < 1.2) {
      size = 6;
      divisions = 30; // 0.2 m
      label = '网格 0.2 m / 格';
    } else if (radius < 4.5) {
      size = 16;
      divisions = 16; // 1 m
      label = '网格 1 m / 格';
    } else if (radius < 16) {
      size = 40;
      divisions = 40; // 1 m
      label = '网格 1 m / 格';
    } else {
      size = 120;
      divisions = 12; // 10 m
      label = '网格 10 m / 格';
    }

    this._gridHelper = new THREE.GridHelper(size, divisions, 0x2f3336, 0x16181c);
    this._gridHelper.position.y = -0.001;
    this.scene.add(this._gridHelper);
    this._gridScaleLabel = label;

    if (this.callbacks.onScaleChange) {
      this.callbacks.onScaleChange(label);
    }
  }

  _updateShadowFrustum(center, radius) {
    const extent = Math.max(2.5, radius * 1.65);
    const cam = this.keyLight.shadow.camera;
    cam.left = -extent;
    cam.right = extent;
    cam.top = extent;
    cam.bottom = -extent;
    cam.near = Math.max(0.1, radius * 0.1);
    cam.far = Math.max(50, radius * 12);
    cam.updateProjectionMatrix();

    const preset = LIGHTING_PRESETS[this._lightingPreset] || LIGHTING_PRESETS.studio;
    const dir = new THREE.Vector3(...preset.keyPos).normalize();
    this.keyLight.position.copy(center).addScaledVector(dir, Math.max(12, radius * 3.2));
    this.keyLight.target.position.copy(center);
    this.keyLight.target.updateMatrixWorld();
  }

  _clearCurrentModel() {
    this._restoreSelectionEmissive();
    if (this._rigOverlay) {
      this._rigOverlay.detach();
    }
    this._ghostSuspended = false;
    this._rigStats = { boneCount: 0, skinnedMeshCount: 0, mechJointCount: 0, socketCount: 0 };
    this._selectedUuid = null;
    this._isolatedUuid = null;
    this._nodeMap.clear();

    if (this._selectionBoxHelper) {
      this.scene.remove(this._selectionBoxHelper);
      this._selectionBoxHelper.dispose();
      this._selectionBoxHelper = null;
    }
    if (this._bboxHelper) {
      this.scene.remove(this._bboxHelper);
      this._bboxHelper.dispose();
      this._bboxHelper = null;
    }
    if (this._mixer) {
      this._mixer.stopAllAction();
      if (this._currentModel) {
        this._mixer.uncacheRoot(this._currentModel);
      }
      this._mixer = null;
    }
    this._clips = [];
    this._activeAction = null;
    this._animPlaying = false;

    if (this._currentModel) {
      this.scene.remove(this._currentModel);
      if (this._restorePart) {
        this._restorePart();
        this._restorePart = null;
      } else {
        this._disposeObjectTree(this._currentModel);
      }
      this._currentModel = null;
    }
    this._modelBBox = null;
    this._modelSphere = null;
  }

  _disposeObjectTree(root) {
    const skeletons = new Set();
    const geometries = new Set();
    const materials = new Set();
    const textures = new Set();

    root.traverse((obj) => {
      if (obj.isSkinnedMesh) skeletons.add(obj.skeleton);
      if (obj.geometry) {
        geometries.add(obj.geometry);
      }
      if (obj.material) {
        const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
        for (const mat of mats) {
          if (!mat) continue;
          materials.add(mat);
          for (const key of TEXTURE_KEYS) {
            if (mat[key] && typeof mat[key].dispose === 'function') {
              textures.add(mat[key]);
            }
          }
        }
      }
    });

    for (const skeleton of skeletons) skeleton.dispose();
    for (const tex of textures) tex.dispose();
    for (const mat of materials) mat.dispose();
    for (const geo of geometries) geo.dispose();
  }

  clearAsset() {
    this._loadToken++;
    this._clearCurrentModel();
  }

  // Preserve the source node's world orientation, and keep ownership of shared GPU
  // resources in the loaded scene until the isolated preview is released.
  _framePart(gltf, rawName) {
    const source = gltf.scene;
    source.updateMatrixWorld(true);
    let part = source;
    if (rawName !== undefined) {
      const matches = [];
      source.traverse((object) => {
        const index = gltf.parser.associations.get(object)?.nodes;
        if (index !== undefined && gltf.parser.json.nodes[index].name === rawName) matches.push(object);
      });
      if (matches.length !== 1) throw new Error(`模型中无法唯一定位部件 ${rawName}`);
      part = matches[0];
    }
    const bounds = new THREE.Box3().setFromObject(part, true);
    if (bounds.isEmpty()) throw new Error('部件没有可显示的几何体');
    const frame = new THREE.Group();
    const parent = part.parent;
    frame.attach(part);
    const center = bounds.getCenter(new THREE.Vector3());
    frame.position.set(-center.x, -bounds.min.y, -center.z);
    if (parent) {
      this._restorePart = () => {
        parent.add(part);
        this._disposeObjectTree(source);
      };
    }
    return frame;
  }

  async loadAsset(url, presentation = {}, partPreview = null) {
    const token = ++this._loadToken;
    const gltf = await this.loader.loadAsync(url);

    // 若在加载期间已切换资产，立刻释放过期模型避免显存泄漏
    if (token !== this._loadToken || this._disposed) {
      this._disposeObjectTree(gltf.scene);
      return null;
    }

    return this.showLoadedAsset(gltf,presentation,partPreview);
  }

  showLoadedAsset(gltf, presentation = {}, partPreview = null) {
    ++this._loadToken;
    this._clearCurrentModel();
    this._presentation = presentation;
    this.setLightingPreset(this._lightingPreset);

    let root = gltf.scene;
    if (partPreview) {
      try {
        root = this._framePart(gltf, partPreview.node);
      } catch (error) {
        this._disposeObjectTree(gltf.scene);
        throw error;
      }
    }
    const animations = partPreview?.node === undefined ? gltf.animations || [] : [];
    root.updateMatrixWorld(true);

    // 启用阴影并应用当前线框状态
    root.traverse((obj) => {
      if (obj.isMesh) {
        obj.castShadow = true;
        obj.receiveShadow = true;
        const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
        for (const mat of mats) {
          if (mat && 'wireframe' in mat) {
            mat.wireframe = this._wireframe;
          }
        }
      }
    });

    this.scene.add(root);
    this._currentModel = root;

    // 精确包围盒与包围球
    const bbox = new THREE.Box3().setFromObject(root);
    if (bbox.isEmpty()) {
      bbox.set(new THREE.Vector3(-0.5, 0, -0.5), new THREE.Vector3(0.5, 1, 0.5));
    }
    const sphere = new THREE.Sphere();
    bbox.getBoundingSphere(sphere);
    const size = new THREE.Vector3();
    bbox.getSize(size);
    const center = new THREE.Vector3();
    bbox.getCenter(center);

    this._modelBBox = bbox;
    this._modelSphere = sphere;

    const radius = Math.max(sphere.radius, 0.15);

    // 重建自适应网格、坐标轴、包围盒、阴影视锥和 1.8m 参考人位置
    this._rebuildGrid(radius);
    this._updateShadowFrustum(center, radius);

    this._axesHelper.scale.setScalar(Math.max(0.5, radius * 0.75));
    this._axesHelper.visible = this._showAxes;

    this._bboxHelper = new THREE.BoxHelper(root, 0x1d9bf0);
    this._bboxHelper.visible = this._showBBox;
    this.scene.add(this._bboxHelper);

    const humanX = bbox.max.x + Math.max(0.65, radius * 0.14);
    this._humanRef.position.set(humanX, 0, center.z);
    this._humanRef.visible = this._showHuman;

    // 智能相机自动取景
    // 部件预览按器官的真实尺寸取景；地面、灯光和比例尺仍使用展台尺度。
    const cameraRadius = partPreview && sphere.radius > 0 ? sphere.radius : radius;
    this._computeSmartCamera(center, cameraRadius);
    this.resetView();

    // 收集实时几何审计和场景节点树
    const audit = this._collectAuditAndNodes(root, bbox, size, animations);
    this._rigStats = audit.rigStats;

    // 绑定骨骼 & 机械关节 X-Ray 透视层
    if (this._rigOverlay) {
      this._rigOverlay.attach(root, size);
      this._rigOverlay.setSkeletonVisible(this._skeletonXray);
      this._syncMeshXrayGhost();
    }

    // 动画系统初始化
    if (animations.length > 0) {
      this._clips = animations;
      this._mixer = new THREE.AnimationMixer(root);
      this.playAnimation(0);
    }

    if (this._rigOverlay && this._skeletonXray) {
      this._rigOverlay.update();
    }

    return audit;
  }

  refreshLiveAudit() {
    const root = this._currentModel;
    if (!root) return null;
    this.selectNode(null);
    this._nodeMap.clear();
    const wasSuspended = this._ghostSuspended;
    if (!wasSuspended) this.suspendMeshXrayGhost();
    let audit = null;
    try {
      const bounds = new THREE.Box3().setFromObject(root);
      const size = bounds.getSize(new THREE.Vector3());
      this._modelBBox = bounds;
      audit = this._collectAuditAndNodes(root, bounds, size, this._clips);
      this._rigStats = audit.rigStats;
      if (this._rigOverlay) {
        this._rigOverlay.attach(root, size);
        this._rigOverlay.setSkeletonVisible(this._skeletonXray);
      }
    } finally {
      if (!wasSuspended) this.resumeMeshXrayGhost();
    }
    return audit;
  }

  _computeSmartCamera(center, radius) {
    const fovRad = THREE.MathUtils.degToRad(this.camera.fov);
    const framing = this._presentation?.camera;
    const fit = framing ? framing.distanceFactor * Math.max(1, 1.1 / this.camera.aspect) : 1.32;
    const dist = (radius / Math.sin(fovRad / 2)) * fit;
    const azimuth = THREE.MathUtils.degToRad(framing?.azimuth ?? 38);
    const elevation = THREE.MathUtils.degToRad(framing?.elevation ?? 22);

    const cosEl = Math.cos(elevation);
    this._frameHomeTarget.copy(center);
    this._frameHomePos.set(
      center.x + dist * cosEl * Math.sin(azimuth),
      center.y + dist * Math.sin(elevation),
      center.z + dist * cosEl * Math.cos(azimuth)
    );

    const macro = radius < 0.15;
    this.camera.near = macro ? radius * 0.02 : Math.max(0.01, Math.min(0.25, radius * 0.008));
    this.camera.far = Math.max(250, radius * 45);
    this.camera.updateProjectionMatrix();

    this.controls.minDistance = macro ? radius * 0.18 : Math.max(0.08, radius * 0.18);
    this.controls.maxDistance = Math.max(60, radius * 14);
  }

  _collectAuditAndNodes(root, bbox, size, animations) {
    let triangles = 0;
    let vertices = 0;
    let meshes = 0;
    const materialUsers = new Map();
    const nodes = [];

    const walk = (obj, depth) => {
      this._nodeMap.set(obj.uuid, obj);
      let meshTris = 0;

      if (obj.isMesh && obj.geometry) {
        meshes += 1;
        const posAttr = obj.geometry.attributes.position;
        const vCount = posAttr ? posAttr.count : 0;
        vertices += vCount;
        if (obj.geometry.index) {
          meshTris = Math.floor(obj.geometry.index.count / 3);
        } else {
          meshTris = Math.floor(vCount / 3);
        }
        triangles += meshTris;

        const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
        for (const mat of mats) {
          if (!mat) continue;
          if (!materialUsers.has(mat)) materialUsers.set(mat, new Set());
          materialUsers.get(mat).add(obj);
        }
      }

      if (depth > 0 || obj.children.length === 0) {
        nodes.push({
          uuid: obj.uuid,
          name: obj.name || `(${obj.type})`,
          type: obj.type,
          depth: Math.max(0, depth - 1),
          isMesh: Boolean(obj.isMesh),
          triangles: meshTris,
        });
      }

      for (const child of obj.children) {
        walk(child, depth + 1);
      }
    };

    walk(root, 0);
    const surfaces = describeMaterials(materialUsers);
    const rigStats = collectRigStats(root);

    return {
      triangles,
      vertices,
      meshes,
      materials: surfaces.materials.length,
      textures: surfaces.imageCount,
      surfaces,
      rigStats,
      drawMaterialSample: (mat, canvas) => drawMaterialSample(this, mat, canvas),
      bbox: {
        w: size.x,
        h: size.y,
        d: size.z,
        minY: bbox.min.y,
        maxY: bbox.max.y,
      },
      nodes,
      animations: animations.map((clip, idx) => ({
        index: idx,
        name: clip.name || `Clip_${idx}`,
        duration: clip.duration || 0,
      })),
    };
  }

  _restoreSelectionEmissive() {
    for (const [mat, saved] of this._emissiveBackup.entries()) {
      if (mat && mat.emissive) {
        mat.emissive.copy(saved.color);
        if ('emissiveIntensity' in mat) {
          mat.emissiveIntensity = saved.intensity;
        }
      }
    }
    this._emissiveBackup.clear();
  }

  _applySelectionEmissive(obj) {
    if (!obj) return;
    obj.traverse((child) => {
      if (!child.isMesh || !child.material) return;
      const mats = Array.isArray(child.material) ? child.material : [child.material];
      for (const mat of mats) {
        if (!mat || !mat.emissive || this._emissiveBackup.has(mat)) continue;
        this._emissiveBackup.set(mat, {
          color: mat.emissive.clone(),
          intensity: 'emissiveIntensity' in mat ? mat.emissiveIntensity : 1,
        });
        mat.emissive.setHex(0x1d9bf0);
        if ('emissiveIntensity' in mat) {
          mat.emissiveIntensity = Math.max(0.45, mat.emissiveIntensity);
        }
      }
    });
  }

  selectNode(uuid) {
    this._restoreSelectionEmissive();
    if (this._selectionBoxHelper) {
      this.scene.remove(this._selectionBoxHelper);
      this._selectionBoxHelper.dispose();
      this._selectionBoxHelper = null;
    }

    if (!uuid || !this._nodeMap.has(uuid)) {
      this._selectedUuid = null;
      return null;
    }

    const obj = this._nodeMap.get(uuid);
    this._selectedUuid = uuid;

    // 高亮选中节点及其子网格的 emissive
    this._applySelectionEmissive(obj);

    // 包围盒辅助线
    const box = new THREE.Box3().setFromObject(obj);
    if (!box.isEmpty()) {
      this._selectionBoxHelper = new THREE.BoxHelper(obj, 0x1d9bf0);
      this.scene.add(this._selectionBoxHelper);
    }

    const rad2deg = THREE.MathUtils.radToDeg;
    return {
      uuid: obj.uuid,
      name: obj.name || `(${obj.type})`,
      type: obj.type,
      position: [obj.position.x, obj.position.y, obj.position.z],
      rotationDeg: [rad2deg(obj.rotation.x), rad2deg(obj.rotation.y), rad2deg(obj.rotation.z)],
      scale: [obj.scale.x, obj.scale.y, obj.scale.z],
    };
  }

  toggleIsolateNode(uuid) {
    if (!this._currentModel) return { isolatedUuid: null, name: null };

    if (!uuid || this._isolatedUuid === uuid || !this._nodeMap.has(uuid)) {
      this._isolatedUuid = null;
      this._currentModel.traverse((obj) => {
        if (obj.isMesh) obj.visible = true;
      });
      return { isolatedUuid: null, name: null };
    }

    const target = this._nodeMap.get(uuid);
    const keepSet = new Set();
    target.traverse((child) => keepSet.add(child));

    this._currentModel.traverse((obj) => {
      if (obj.isMesh) {
        obj.visible = keepSet.has(obj);
      }
    });

    this._isolatedUuid = uuid;
    return {
      isolatedUuid: uuid,
      name: target.name || `(${target.type})`,
    };
  }

  clearIsolate() {
    return this.toggleIsolateNode(null);
  }

  setLightingPreset(presetKey) {
    const base = LIGHTING_PRESETS[presetKey] || LIGHTING_PRESETS.studio;
    const preset = presetKey === 'studio' ? { ...base, ...this._presentation?.studio } : base;
    this._lightingPreset = presetKey;

    this.scene.background = new THREE.Color(preset.bg);
    this.renderer.toneMappingExposure = preset.exposure;
    if ('environmentIntensity' in this.scene) {
      this.scene.environmentIntensity = preset.envIntensity;
    }

    this.hemiLight.color.setHex(preset.hemiSky);
    this.hemiLight.groundColor.setHex(preset.hemiGround);
    this.hemiLight.intensity = preset.hemiIntensity;

    this.keyLight.color.setHex(preset.keyColor);
    this.keyLight.intensity = preset.keyIntensity;
    this.keyLight.position.set(...preset.keyPos);

    this.fillLight.color.setHex(preset.fillColor);
    this.fillLight.intensity = preset.fillIntensity;
    this.fillLight.position.set(...preset.fillPos);

    this.rimLight.color.setHex(preset.rimColor);
    this.rimLight.intensity = preset.rimIntensity;
    this.rimLight.position.set(...preset.rimPos);

    if (this._modelSphere) {
      this._updateShadowFrustum(this._modelSphere.center, Math.max(this._modelSphere.radius, 0.15));
    }
  }

  setWireframe(enabled) {
    this._wireframe = Boolean(enabled);
    if (!this._currentModel) return;
    this._currentModel.traverse((obj) => {
      if (!obj.isMesh || !obj.material) return;
      const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
      for (const mat of mats) {
        if (mat && 'wireframe' in mat && mat.wireframe !== this._wireframe) {
          mat.wireframe = this._wireframe;
        }
      }
    });
  }

  setShowBBox(enabled) {
    this._showBBox = Boolean(enabled);
    if (this._bboxHelper) {
      this._bboxHelper.visible = this._showBBox;
    }
  }

  setShowAxes(enabled) {
    this._showAxes = Boolean(enabled);
    if (this._axesHelper) {
      this._axesHelper.visible = this._showAxes;
    }
  }

  setShowHuman(enabled) {
    this._showHuman = Boolean(enabled);
    if (this._humanRef) {
      this._humanRef.visible = this._showHuman;
    }
  }

  _syncMeshXrayGhost() {
    if (!this._rigOverlay || !this._currentModel) return;
    const shouldGhost = this._meshXrayGhost && !this._ghostSuspended;
    const selectedObj = this._selectedUuid ? this._nodeMap.get(this._selectedUuid) : null;
    if (selectedObj) this._restoreSelectionEmissive();
    this._rigOverlay.setMeshXrayGhost(shouldGhost);
    this.setWireframe(this._wireframe);
    if (selectedObj) this._applySelectionEmissive(selectedObj);
  }

  setSkeletonXray(enabled) {
    this._skeletonXray = Boolean(enabled);
    if (this._rigOverlay) {
      this._rigOverlay.setSkeletonVisible(this._skeletonXray);
      if (this._skeletonXray) this._rigOverlay.update();
    }
    return this._skeletonXray;
  }

  setMeshXrayGhost(enabled) {
    this._meshXrayGhost = Boolean(enabled);
    this._syncMeshXrayGhost();
    return this._meshXrayGhost;
  }

  suspendMeshXrayGhost() {
    this._ghostSuspended = true;
    this._syncMeshXrayGhost();
  }

  resumeMeshXrayGhost() {
    this._ghostSuspended = false;
    this._syncMeshXrayGhost();
  }

  refreshRigOverlay() {
    const root = this._currentModel;
    if (!root || !this._rigOverlay) {
      return { ...this._rigStats };
    }
    const wasSuspended = this._ghostSuspended;
    if (!wasSuspended) this.suspendMeshXrayGhost();
    try {
      const bounds = new THREE.Box3().setFromObject(root);
      const size = bounds.isEmpty() ? new THREE.Vector3(1, 1, 1) : bounds.getSize(new THREE.Vector3());
      this._rigStats = this._rigOverlay.attach(root, size);
      this._rigOverlay.setSkeletonVisible(this._skeletonXray);
    } finally {
      if (!wasSuspended) this.resumeMeshXrayGhost();
    }
    if (this._skeletonXray) {
      this._rigOverlay.update();
    }
    return { ...this._rigStats };
  }

  getRigOverlayState() {
    return {
      skeletonXray: this._skeletonXray,
      meshXrayGhost: this._meshXrayGhost,
      rigStats: { ...this._rigStats },
    };
  }

  setTurntable(enabled) {
    this._turntable = Boolean(enabled);
    this.controls.autoRotate = this._turntable && !this._paused;
  }

  setPaused(paused) {
    this._paused = Boolean(paused);
    this.controls.autoRotate = this._turntable && !this._paused;
    if (this._activeAction) {
      this._activeAction.paused = this._paused || !this._animPlaying;
    }
    return this._paused;
  }

  isPaused() {
    return this._paused;
  }

  resetView() {
    this.camera.position.copy(this._frameHomePos);
    this.controls.target.copy(this._frameHomeTarget);
    this.controls.update();
  }

  playAnimation(index) {
    if (!this._mixer || !this._clips[index]) return;
    this._mixer.stopAllAction();
    const clip = this._clips[index];
    this._activeAction = this._mixer.clipAction(clip);
    this._activeAction.reset();
    this._activeAction.timeScale = this._animSpeed;
    this._activeAction.play();
    this._animPlaying = true;
    this._activeAction.paused = this._paused;
  }

  /**
   * Hot-replace current model animation clips (e.g. merged with `@viz3d/kit-anim-library`).
   * Preserves the currently selected clip name when present and returns refreshed clip audit entries.
   * @param {Array<THREE.AnimationClip>} clips
   * @param {Record<string, Object>} [clipMeta={}]
   * @returns {Array<{ index: number, name: string, duration: number, source: string, label: string }>}
   */
  replaceAnimations(clips = [], clipMeta = {}) {
    if (!this._currentModel || !Array.isArray(clips)) return [];
    const prevClipName = this._activeAction?.getClip?.()?.name || null;
    if (this._mixer) {
      this._mixer.stopAllAction();
      this._mixer.uncacheRoot(this._currentModel);
      this._mixer = null;
    }
    this._activeAction = null;
    this._clips = clips.slice();

    if (this._clips.length > 0) {
      this._mixer = new THREE.AnimationMixer(this._currentModel);
      const nextIdx = prevClipName
        ? Math.max(0, this._clips.findIndex((c) => c && c.name === prevClipName))
        : 0;
      this.playAnimation(nextIdx);
    }

    return this._clips.map((clip, idx) => {
      const name = clip.name || `Clip_${idx}`;
      const meta = clipMeta?.[name] || null;
      return {
        index: idx,
        name,
        duration: clip.duration || 0,
        source: meta?.source || 'embedded',
        label: meta?.label || name,
      };
    });
  }

  toggleAnimationPlay() {
    if (!this._activeAction) return false;
    this._animPlaying = !this._animPlaying;
    this._activeAction.paused = this._paused || !this._animPlaying;
    return this._animPlaying;
  }

  setAnimationSpeed(speed) {
    this._animSpeed = Number(speed) || 1.0;
    if (this._activeAction) {
      this._activeAction.timeScale = this._animSpeed;
    }
  }

  _animate() {
    if (this._disposed) return;
    this._rafId = requestAnimationFrame(() => this._animate());

    const dt = Math.min(this._clock.getDelta(), 0.1);
    if (this._mixer && this._activeAction) {
      if (!this._paused) {
        this._mixer.update(dt);
        if (this._selectionBoxHelper) {
          this._selectionBoxHelper.update();
        }
      }
      if (this.callbacks.onAnimationTick) {
        const clip = this._activeAction.getClip();
        this.callbacks.onAnimationTick(
          this._activeAction.time,
          clip ? clip.duration : 0,
          this._animPlaying && !this._paused
        );
      }
    }

    if (this._rigOverlay) {
      this._rigOverlay.update();
    }

    this.controls.update();
    this.renderer.render(this.scene, this.camera);
  }

  dispose() {
    this._disposed = true;
    cancelAnimationFrame(this._rafId);
    if (this._resizeObserver) this._resizeObserver.disconnect();
    this._clearCurrentModel();
    if (this._rigOverlay) {
      this._rigOverlay.dispose();
      this._rigOverlay = null;
    }
    if (this._envRT) this._envRT.dispose();
    this.controls.dispose();
    this._disposeObjectTree(this.scene);
    this.keyLight.shadow.dispose();
    this.renderer.dispose();
    this.renderer.forceContextLoss();
    this.renderer.domElement.remove();
  }
}
