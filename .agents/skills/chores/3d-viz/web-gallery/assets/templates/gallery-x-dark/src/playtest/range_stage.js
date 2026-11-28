import * as THREE from 'three';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { GTACameraRig } from './camera/gta_camera_rig.js';

const TEXTURE_KEYS = [
  'map', 'normalMap', 'roughnessMap', 'metalnessMap', 'emissiveMap',
  'aoMap', 'alphaMap', 'bumpMap', 'displacementMap', 'lightMap',
  'envMap', 'specularMap', 'specularColorMap', 'specularIntensityMap',
  'clearcoatMap', 'clearcoatRoughnessMap', 'clearcoatNormalMap',
  'sheenColorMap', 'sheenRoughnessMap', 'transmissionMap', 'thicknessMap',
];

const LIGHTING_PRESETS = {
  studio: {
    bg: 0x000000,
    fogColor: 0x000000,
    fogNear: 115,
    fogFar: 260,
    exposure: 1.06,
    envIntensity: 0.85,
    hemiSky: 0xe7e9ea,
    hemiGround: 0x16181c,
    hemiIntensity: 0.72,
    keyColor: 0xffffff,
    keyIntensity: 2.25,
    keyPos: [26, 36, 24],
    fillColor: 0xdbeafe,
    fillIntensity: 0.78,
    fillPos: [-18, 12, 16],
    rimColor: 0x1d9bf0,
    rimIntensity: 0.95,
    rimPos: [-12, 14, -22],
  },
  night: {
    bg: 0x000000,
    fogColor: 0x000000,
    fogNear: 85,
    fogFar: 210,
    exposure: 0.98,
    envIntensity: 0.34,
    hemiSky: 0x2f3336,
    hemiGround: 0x000000,
    hemiIntensity: 0.36,
    keyColor: 0xe7e9ea,
    keyIntensity: 0.85,
    keyPos: [18, 22, 16],
    fillColor: 0x16181c,
    fillIntensity: 0.45,
    fillPos: [-16, 8, 12],
    rimColor: 0x1d9bf0,
    rimIntensity: 2.5,
    rimPos: [-14, 16, -20],
  },
  day: {
    bg: 0x87b5d8,
    fogColor: 0x9ec4e0,
    fogNear: 260,
    fogFar: 1350,
    exposure: 1.12,
    envIntensity: 0.95,
    hemiSky: 0xdbeafe,
    hemiGround: 0x3b483d,
    hemiIntensity: 0.95,
    keyColor: 0xfff5e0,
    keyIntensity: 2.6,
    keyPos: [80, 110, 65],
    fillColor: 0x93c5fd,
    fillIntensity: 0.72,
    fillPos: [-40, 24, -30],
    rimColor: 0xe0f2fe,
    rimIntensity: 0.55,
    rimPos: [0, 30, -60],
  },
  chess: {
    bg: 0xc9d7e3,
    fogColor: 0xe2d5be,
    fogNear: 120,
    fogFar: 380,
    exposure: 1.08,
    envIntensity: 1.0,
    hemiSky: 0xfff7e8,
    hemiGround: 0x3b3126,
    hemiIntensity: 0.92,
    keyColor: 0xfff1d6,
    keyIntensity: 2.55,
    keyPos: [44, 68, 38],
    fillColor: 0x9ec5e8,
    fillIntensity: 0.72,
    fillPos: [-36, 26, -28],
    rimColor: 0xffe4b5,
    rimIntensity: 0.62,
    rimPos: [-18, 22, -48],
  },
};

const DEFAULT_ARENA_TARGETS = [
  { dist: 5, z: 0, melee: true },
  { dist: 9, z: -1.6, melee: true },
  { dist: 18, z: 0, melee: false },
  { dist: 38, z: 1.4, melee: false },
  { dist: 62, z: -1.2, melee: false },
];

export function disposeObject3D(root) {
  if (!root) return;
  const geometries = new Set();
  const materials = new Set();
  const textures = new Set();

  root.traverse((obj) => {
    if (obj.geometry) geometries.add(obj.geometry);
    if (obj.material) {
      const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
      for (const m of mats) {
        if (!m) continue;
        materials.add(m);
        for (const k of TEXTURE_KEYS) {
          if (m[k] && m[k].isTexture) textures.add(m[k]);
        }
      }
    }
  });

  for (const t of textures) t.dispose();
  for (const m of materials) m.dispose();
  for (const g of geometries) g.dispose();
}

function createDistanceMarkerTexture(label) {
  const canvas = document.createElement('canvas');
  canvas.width = 256;
  canvas.height = 96;
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = '#0a0c0f';
  ctx.fillRect(0, 0, 256, 96);
  ctx.strokeStyle = '#2f3336';
  ctx.lineWidth = 4;
  ctx.strokeRect(4, 4, 248, 88);
  ctx.fillStyle = '#1d9bf0';
  ctx.fillRect(14, 18, 6, 60);
  ctx.fillStyle = '#e7e9ea';
  ctx.font = 'bold 40px ui-monospace, SFMono-Regular, Menlo, monospace';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(label, 138, 50);
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

function createBullseyeTexture(distanceLabel, isMeleeDummy = false) {
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = 704;
  const ctx = canvas.getContext('2d');

  ctx.fillStyle = '#16181c';
  ctx.fillRect(0, 0, 512, 704);
  ctx.strokeStyle = isMeleeDummy ? '#1d9bf0' : '#536471';
  ctx.lineWidth = 14;
  ctx.strokeRect(14, 14, 484, 676);

  const cx = 256;
  const cy = 350;
  if (isMeleeDummy) {
    // Tactical humanoid combat dummy silhouette
    ctx.fillStyle = '#0d1117';
    ctx.beginPath();
    ctx.arc(cx, 195, 58, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = '#1d9bf0';
    ctx.lineWidth = 8;
    ctx.stroke();

    ctx.fillRect(cx - 120, 275, 240, 290);
    ctx.strokeRect(cx - 120, 275, 240, 290);

    // Chest impact core
    ctx.beginPath();
    ctx.arc(cx, 395, 68, 0, Math.PI * 2);
    ctx.fillStyle = '#1c1908';
    ctx.fill();
    ctx.strokeStyle = '#ffd400';
    ctx.lineWidth = 9;
    ctx.stroke();

    ctx.beginPath();
    ctx.arc(cx, 395, 26, 0, Math.PI * 2);
    ctx.fillStyle = '#ffd400';
    ctx.fill();
  } else {
    const rings = [
      { r: 190, fill: '#0c0f14', stroke: '#1d9bf0', lw: 10 },
      { r: 140, fill: '#101620', stroke: '#1d9bf0', lw: 8 },
      { r: 92, fill: '#1a1a12', stroke: '#ffd400', lw: 8 },
      { r: 44, fill: '#ffd400', stroke: '#ffffff', lw: 4 },
    ];
    for (const ring of rings) {
      ctx.beginPath();
      ctx.arc(cx, cy, ring.r, 0, Math.PI * 2);
      ctx.fillStyle = ring.fill;
      ctx.fill();
      ctx.strokeStyle = ring.stroke;
      ctx.lineWidth = ring.lw;
      ctx.stroke();
    }
    ctx.strokeStyle = 'rgba(231, 233, 234, 0.45)';
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(cx - 210, cy); ctx.lineTo(cx - 56, cy);
    ctx.moveTo(cx + 56, cy); ctx.lineTo(cx + 210, cy);
    ctx.moveTo(cx, cy - 210); ctx.lineTo(cx, cy - 56);
    ctx.moveTo(cx, cy + 56); ctx.lineTo(cx, cy + 210);
    ctx.stroke();
  }

  ctx.fillStyle = '#e7e9ea';
  ctx.font = 'bold 44px ui-monospace, SFMono-Regular, Menlo, monospace';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(distanceLabel, cx, 78);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

export class RangeStage {
  constructor(container, { onHitChange, onPointerLockChange, onModeChange } = {}) {
    this.container = container;
    this.onHitChange = onHitChange || (() => {});

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0x000000);
    this.scene.fog = new THREE.Fog(0x000000, 115, 260);

    const w = container.clientWidth || window.innerWidth;
    const h = container.clientHeight || window.innerHeight;
    this.camera = new THREE.PerspectiveCamera(52, w / h, 0.1, 2400);
    this.camera.position.set(-9, 4.5, 0);

    this.renderer = new THREE.WebGLRenderer({
      antialias: true,
      powerPreference: 'high-performance',
    });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.setSize(w, h);
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.06;
    container.appendChild(this.renderer.domElement);

    // RoomEnvironment PMREM IBL
    this.pmrem = new THREE.PMREMGenerator(this.renderer);
    this.envRT = this.pmrem.fromScene(new RoomEnvironment(), 0.04);
    this.scene.environment = this.envRT.texture;
    this.scene.environmentIntensity = 0.85;

    // Multi-mode GTA camera rig (chase / gunner 1P / interior close-up)
    this.cameraRig = new GTACameraRig(this.camera, this.renderer.domElement, {
      onModeChange,
      onPointerLockChange,
    });
    this._queryGroundYBound = (x, z, y) => this.queryGroundY(x, z, y);
    this._camTargetOpts = {
      targetHeight: 1.65,
      minDist: 3.5,
      maxDist: 28.0,
      defaultDist: 9.5,
    };

    // Lights
    this.hemiLight = new THREE.HemisphereLight(0xe7e9ea, 0x16181c, 0.72);
    this.scene.add(this.hemiLight);

    this.keyLight = new THREE.DirectionalLight(0xffffff, 2.25);
    this.keyLight.position.set(26, 36, 24);
    this.keyLight.castShadow = true;
    this.keyLight.shadow.mapSize.set(2048, 2048);
    this.keyLight.shadow.camera.near = 1;
    this.keyLight.shadow.camera.far = 160;
    const d = 56;
    this.keyLight.shadow.camera.left = -d;
    this.keyLight.shadow.camera.right = d;
    this.keyLight.shadow.camera.top = d;
    this.keyLight.shadow.camera.bottom = -d;
    this.keyLight.shadow.bias = -0.0005;
    this.scene.add(this.keyLight);
    this.scene.add(this.keyLight.target);

    this.fillLight = new THREE.DirectionalLight(0xdbeafe, 0.78);
    this.fillLight.position.set(-18, 12, 16);
    this.scene.add(this.fillLight);

    this.rimLight = new THREE.DirectionalLight(0x1d9bf0, 0.95);
    this.rimLight.position.set(-12, 14, -22);
    this.scene.add(this.rimLight);

    // Stage groups
    this.environmentGroup = new THREE.Group();
    this.environmentGroup.name = '__Arena_Environment';
    this.scene.add(this.environmentGroup);

    this.targetsGroup = new THREE.Group();
    this.targetsGroup.name = '__Arena_Targets';
    this.scene.add(this.targetsGroup);

    this.actorRoot = new THREE.Group();
    this.actorRoot.name = '__Range_ActorRoot';
    this.scene.add(this.actorRoot);

    this.vfxGroup = new THREE.Group();
    this.vfxGroup.name = '__Range_VFX';
    this.scene.add(this.vfxGroup);

    // Multi-world state ('arena' | 'chess' | 'utsz')
    this.activeWorld = 'arena';
    this.utszWorld = null;
    this.utszLoading = false;
    this.chessWorld = null;
    this.chessLoading = false;
    this.arenaSurfaces = [];

    this.targets = [];
    this.hitCount = 0;
    this.utszHits = 0;
    this.utszTotalEnemies = 20;
    this.forwardAxis = '+x';
    this.currentPreset = 'studio';

    // Scratch math objects (zero GC)
    this._segDir = new THREE.Vector3();
    this._ray = new THREE.Ray();
    this._hitPt = new THREE.Vector3();
    this._meleeEnd = new THREE.Vector3();

    this._buildArenaPlayground();
    this.configureTargets(null, '+x');
    this.setLightingPreset('studio');

    this._onResize = () => this.resize();
    window.addEventListener('resize', this._onResize);
  }

  _addBoxPlatform(x0, x1, z0, z1, height, mat, trimMat) {
    const w = x1 - x0;
    const d = z1 - z0;
    const cx = (x0 + x1) * 0.5;
    const cz = (z0 + z1) * 0.5;

    const mesh = new THREE.Mesh(new THREE.BoxGeometry(w, height, d), mat);
    mesh.position.set(cx, height * 0.5, cz);
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    this.environmentGroup.add(mesh);

    // Crisp luminous top edge accent
    const rim = new THREE.Mesh(new THREE.BoxGeometry(w + 0.04, 0.04, d + 0.04), trimMat);
    rim.position.set(cx, height - 0.015, cz);
    this.environmentGroup.add(rim);

    this.arenaSurfaces.push({
      type: 'box',
      minX: x0,
      maxX: x1,
      minZ: z0,
      maxZ: z1,
      topY: height,
    });
  }

  _addRampX(x0, x1, z0, z1, yStart, yEnd, mat, trimMat) {
    const len = x1 - x0;
    const width = z1 - z0;
    const cz = (z0 + z1) * 0.5;

    // Build exact wedge BufferGeometry along X so visual slope == collision slope
    const shape = new THREE.Shape();
    shape.moveTo(0, 0);
    shape.lineTo(len, 0);
    shape.lineTo(len, Math.max(yEnd, 0.02));
    shape.lineTo(0, Math.max(yStart, 0.02));
    shape.closePath();

    const geo = new THREE.ExtrudeGeometry(shape, { depth: width, bevelEnabled: false });
    geo.translate(x0, 0, z0);
    const mesh = new THREE.Mesh(geo, mat);
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    this.environmentGroup.add(mesh);

    // Side safety trim rails along ramp slope
    const slopeLen = Math.hypot(len, yEnd - yStart);
    const slopeAngle = Math.atan2(yEnd - yStart, len);
    for (const sz of [z0 + 0.12, z1 - 0.12]) {
      const strip = new THREE.Mesh(new THREE.BoxGeometry(slopeLen, 0.05, 0.12), trimMat);
      strip.position.set((x0 + x1) * 0.5, (yStart + yEnd) * 0.5 + 0.03, sz);
      strip.rotation.z = slopeAngle;
      this.environmentGroup.add(strip);
    }

    this.arenaSurfaces.push({
      type: 'ramp',
      axis: 'x',
      minX: x0,
      maxX: x1,
      minZ: z0,
      maxZ: z1,
      yStart,
      yEnd,
    });
  }

  _buildArenaPlayground() {
    this.arenaSurfaces = [];

    // 160 m x 160 m sleek X Dark proving ground
    const floorMat = new THREE.MeshStandardMaterial({
      color: 0x050608,
      roughness: 0.92,
      metalness: 0.08,
    });
    const floor = new THREE.Mesh(new THREE.PlaneGeometry(160, 160), floorMat);
    floor.rotation.x = -Math.PI / 2;
    floor.position.set(24, 0, 0);
    floor.receiveShadow = true;
    this.environmentGroup.add(floor);

    // 160 m crisp #2f3336 grid
    const grid = new THREE.GridHelper(160, 80, 0x2f3336, 0x16181c);
    grid.position.set(24, 0.008, 0);
    this.environmentGroup.add(grid);

    // Perimeter low boundary curbs (160 m square centered at x=24, z=0)
    const wallMat = new THREE.MeshStandardMaterial({
      color: 0x16181c,
      roughness: 0.72,
      metalness: 0.35,
    });
    const accentTrimMat = new THREE.MeshBasicMaterial({
      color: 0x1d9bf0,
      transparent: true,
      opacity: 0.72,
    });
    const deckMat = new THREE.MeshStandardMaterial({
      color: 0x1a1e24,
      roughness: 0.65,
      metalness: 0.45,
    });

    // Firing lane lines along +X
    const laneMat = new THREE.MeshBasicMaterial({ color: 0x2f3336 });
    for (const z of [-4.2, 4.2]) {
      const strip = new THREE.Mesh(new THREE.PlaneGeometry(88, 0.08), laneMat);
      strip.rotation.x = -Math.PI / 2;
      strip.position.set(34, 0.014, z);
      this.environmentGroup.add(strip);
    }
    const centerLine = new THREE.Mesh(new THREE.PlaneGeometry(80, 0.05), accentTrimMat);
    centerLine.rotation.x = -Math.PI / 2;
    centerLine.position.set(34, 0.015, 0);
    this.environmentGroup.add(centerLine);

    // Origin spawn pad ring
    const padRing = new THREE.Mesh(
      new THREE.RingGeometry(3.8, 3.96, 48),
      new THREE.MeshBasicMaterial({ color: 0x1d9bf0, transparent: true, opacity: 0.48, side: THREE.DoubleSide })
    );
    padRing.rotation.x = -Math.PI / 2;
    padRing.position.set(0, 0.018, 0);
    this.environmentGroup.add(padRing);

    // 1) 3-tier jumpable parkour staircase (0.6 m, 1.2 m, 1.8 m)
    this._addBoxPlatform(6.0, 9.6, -11.0, -6.5, 0.6, deckMat, accentTrimMat);
    this._addBoxPlatform(9.6, 13.4, -11.0, -6.5, 1.2, deckMat, accentTrimMat);
    this._addBoxPlatform(13.4, 19.0, -11.0, -6.5, 1.8, deckMat, accentTrimMat);

    // 2) Elevated jump boxes (1.0 m, 1.6 m) on right flank
    this._addBoxPlatform(6.5, 10.2, 6.2, 9.8, 1.0, wallMat, accentTrimMat);
    this._addBoxPlatform(12.4, 16.6, 6.4, 10.6, 1.6, wallMat, accentTrimMat);

    // 3) Wide 12 deg drivable tank ramp + 2.4 m elevated firing deck + exit ramp
    this._addRampX(4.0, 15.3, -25.0, -15.0, 0.0, 2.4, deckMat, accentTrimMat);
    this._addBoxPlatform(15.3, 29.3, -25.0, -15.0, 2.4, deckMat, accentTrimMat);
    this._addRampX(29.3, 40.6, -25.0, -15.0, 2.4, 0.0, deckMat, accentTrimMat);

    // Distance plaques along range corridor
    for (const dist of [18, 38, 62]) {
      const tex = createDistanceMarkerTexture(`${dist} m`);
      const plaque = new THREE.Mesh(
        new THREE.PlaneGeometry(3.0, 1.1),
        new THREE.MeshBasicMaterial({ map: tex, transparent: true })
      );
      plaque.rotation.x = -Math.PI / 2;
      plaque.rotation.z = Math.PI / 2;
      plaque.position.set(dist, 0.022, 5.4);
      this.environmentGroup.add(plaque);
    }
  }

  queryGroundY(x, z, currentY = 0) {
    if (this.activeWorld === 'chess') {
      if (this.chessWorld) {
        return this.chessWorld.queryGroundY(x, z, currentY);
      }
      return 0;
    }
    if (this.activeWorld === 'utsz') {
      if (this.utszWorld && typeof this.utszWorld.sampleLawnY === 'function') {
        const y = this.utszWorld.sampleLawnY(x, -z);
        return Number.isFinite(y) ? y : 0;
      }
      return 0;
    }

    let ground = 0;
    for (const s of this.arenaSurfaces) {
      if (x < s.minX || x > s.maxX || z < s.minZ || z > s.maxZ) continue;
      if (s.type === 'ramp') {
        const t = THREE.MathUtils.clamp((x - s.minX) / Math.max(s.maxX - s.minX, 0.001), 0, 1);
        const y = s.yStart + (s.yEnd - s.yStart) * t;
        if (y <= currentY + 1.25 && y > ground) {
          ground = y;
        }
      } else if (s.type === 'box') {
        // Step-up threshold 0.55 m: forces real jump for 0.6/1.0/1.2/1.6/1.8 m boxes, lands cleanly from above
        if (s.topY <= currentY + 0.55 && s.topY > ground) {
          ground = s.topY;
        }
      }
    }
    return ground;
  }

  queryGroundNormal(x, z, currentY, outNormal) {
    const eps = 0.85;
    const hL = this.queryGroundY(x - eps, z, currentY);
    const hR = this.queryGroundY(x + eps, z, currentY);
    const hB = this.queryGroundY(x, z - eps, currentY);
    const hF = this.queryGroundY(x, z + eps, currentY);
    return outNormal.set(hL - hR, 2 * eps, hB - hF).normalize();
  }

  resolveHorizontalCollision(x, z, y, radius = 0.45) {
    if (this.activeWorld === 'chess' && this.chessWorld) {
      return this.chessWorld.resolveHorizontalCollision(x, z, y, radius);
    }
    return null;
  }

  queryClimbZone(x, y, z) {
    if (this.activeWorld === 'chess' && this.chessWorld) {
      return this.chessWorld.queryClimbZone(x, y, z);
    }
    return null;
  }

  queryJumpPad(x, y, z) {
    if (this.activeWorld === 'chess' && this.chessWorld) {
      return this.chessWorld.queryJumpPad(x, y, z);
    }
    return null;
  }

  configureTargets(distances = null, forwardAxis = '+x') {
    while (this.targetsGroup.children.length > 0) {
      const child = this.targetsGroup.children[0];
      this.targetsGroup.remove(child);
      disposeObject3D(child);
    }
    this.targets = [];
    this.hitCount = 0;
    this.forwardAxis = forwardAxis || '+x';

    // Always build 5 reactive knockdown training targets (2 close melee dummies + 3 mid/long steel targets)
    const specs = DEFAULT_ARENA_TARGETS.map((spec, idx) => {
      if (Array.isArray(distances) && distances.length >= 5) {
        return { dist: distances[idx], z: spec.z, melee: idx < 2 };
      }
      return spec;
    });

    const standMat = new THREE.MeshStandardMaterial({
      color: 0x1b1f24,
      roughness: 0.65,
      metalness: 0.72,
    });

    specs.forEach((spec, idx) => {
      const root = new THREE.Group();
      root.name = `ArenaTarget_${idx + 1}`;
      if (this.forwardAxis === '-z') {
        root.position.set(spec.z, 0, -spec.dist);
        root.rotation.y = Math.PI / 2;
      } else {
        root.position.set(spec.dist, 0, spec.z);
      }

      const baseW = spec.melee ? 1.2 : 2.1;
      const baseBeam = new THREE.Mesh(new THREE.BoxGeometry(0.95, 0.12, baseW), standMat);
      baseBeam.position.set(0, 0.06, 0);
      baseBeam.castShadow = true;
      baseBeam.receiveShadow = true;
      root.add(baseBeam);

      const pivot = new THREE.Group();
      pivot.position.set(0, 0.14, 0);
      root.add(pivot);

      const post = new THREE.Mesh(new THREE.BoxGeometry(0.12, 0.45, 0.16), standMat);
      post.position.set(0, 0.225, 0);
      post.castShadow = true;
      pivot.add(post);

      const plateW = spec.melee ? 1.1 : (1.85 + (idx - 2) * 0.24);
      const plateH = spec.melee ? 1.75 : (2.5 + (idx - 2) * 0.18);
      const plateD = 0.12;
      const label = spec.melee ? `近战 ${spec.dist}m` : `${Math.round(spec.dist)} m`;
      const plateTex = createBullseyeTexture(label, spec.melee);

      const frontMat = new THREE.MeshStandardMaterial({
        map: plateTex,
        roughness: 0.42,
        metalness: 0.45,
        emissive: new THREE.Color(0x000000),
        emissiveIntensity: 0,
      });
      const sideMat = new THREE.MeshStandardMaterial({
        color: 0x2f3336,
        roughness: 0.5,
        metalness: 0.8,
        emissive: new THREE.Color(0x000000),
        emissiveIntensity: 0,
      });

      const plateMaterials = [sideMat, frontMat, sideMat, sideMat, sideMat, sideMat];
      const plate = new THREE.Mesh(
        new THREE.BoxGeometry(plateD, plateH, plateW),
        plateMaterials
      );
      plate.position.set(0, 0.38 + plateH * 0.5, 0);
      plate.castShadow = true;
      plate.receiveShadow = true;
      pivot.add(plate);

      const rimMat = new THREE.MeshBasicMaterial({ color: spec.melee ? 0xffd400 : 0x1d9bf0 });
      const topRim = new THREE.Mesh(new THREE.BoxGeometry(plateD + 0.03, 0.06, plateW + 0.04), rimMat);
      topRim.position.set(0, 0.38 + plateH + 0.03, 0);
      pivot.add(topRim);

      this.targetsGroup.add(root);

      const hitBox = new THREE.Box3();
      const targetEntry = {
        index: idx,
        distance: spec.dist,
        melee: spec.melee,
        root,
        pivot,
        plate,
        frontMat,
        sideMat,
        rimMat,
        hitBox,
        hit: false,
        fallProgress: 0,
        flashTimer: 0,
      };
      root.updateMatrixWorld(true);
      hitBox.setFromObject(plate).expandByScalar(0.2);
      this.targets.push(targetEntry);
    });

    if (this.activeWorld === 'arena') {
      this.onHitChange(0, this.targets.length, 'arena');
    }
  }

  async setWorld(worldId, gltfLoader, onStatus = () => {}) {
    const targetWorld = worldId === 'utsz' ? 'utsz' : (worldId === 'chess' ? 'chess' : 'arena');

    if (targetWorld === 'arena') {
      this.activeWorld = 'arena';
      this.environmentGroup.visible = true;
      this.targetsGroup.visible = true;
      if (this.utszWorld) this.utszWorld.setVisible(false);
      if (this.chessWorld) this.chessWorld.setVisible(false);
      this.keyLight.target.position.set(0, 0, 0);
      this.setLightingPreset('studio');
      this.onHitChange(this.hitCount, this.targets.length, 'arena');
      return { x: 0, y: 0, z: 0, yaw: 0 };
    }

    if (targetWorld === 'chess') {
      if (!this.chessWorld) {
        this.chessLoading = true;
        onStatus('正在加载 64m 巨型国际象棋广场与 32 枚大理石棋子…');
        const { ChessWorld } = await import('./chess_world.js');
        const world = new ChessWorld(this.scene);
        await world.load(gltfLoader, onStatus);
        this.chessWorld = world;
        this.chessLoading = false;
      }

      this.activeWorld = 'chess';
      this.environmentGroup.visible = false;
      this.targetsGroup.visible = false;
      if (this.utszWorld) this.utszWorld.setVisible(false);
      this.chessWorld.setVisible(true);
      this.keyLight.target.position.set(0, 0, 0);
      this.setLightingPreset('chess');

      const stats = this.chessWorld.getTargetStats();
      this.onHitChange(stats.hits, stats.total, 'chess');

      // Spawn at center of grand chessboard (x=0, y=0, z=4), facing -Z (yaw=+PI/2) toward royal pieces & Jump Pads
      return { x: 0, y: 0, z: 4, yaw: Math.PI / 2 };
    }

    // Lazy-load Shenzhen UTSZ 106m Lianhuashan world
    if (!this.utszWorld) {
      this.utszLoading = true;
      onStatus('正在加载深圳大学城 106m 莲花山地形与 20 名特战敌军…');
      const [{ UTSZWorld }, cityResp] = await Promise.all([
        import('../worlds/utsz/utsz_world.js'),
        fetch('./data/city_utsz_1km.json'),
      ]);
      if (!cityResp.ok) throw new Error(`city_utsz_1km.json HTTP ${cityResp.status}`);
      const cityData = await cityResp.json();
      const world = new UTSZWorld(this.scene);
      await world.load(cityData, gltfLoader);
      this.utszWorld = world;
      this.utszLoading = false;
    }

    this.activeWorld = 'utsz';
    this.environmentGroup.visible = false;
    this.targetsGroup.visible = false;
    if (this.chessWorld) this.chessWorld.setVisible(false);
    this.utszWorld.setVisible(true);
    this.setLightingPreset('day');

    const stats = this.utszWorld.getEnemyStats?.();
    this.utszTotalEnemies = stats?.total ?? 20;
    this.utszHits = stats ? (stats.total - stats.alive) : 0;
    this.onHitChange(this.utszHits, this.utszTotalEnemies, 'utsz');

    // Open avenue facing 106m Lianhuashan: Three.js (x=-2, z=-340) = ENU (-2, +340), yaw=+PI/2 -> -Z (North)
    const spawnX = -2;
    const spawnZ = -340;
    const spawnY = this.queryGroundY(spawnX, spawnZ, 0);
    return { x: spawnX, y: spawnY, z: spawnZ, yaw: Math.PI / 2 };
  }

  checkCombatHit(p0, p1) {
    if (this.activeWorld === 'chess' && this.chessWorld) {
      const chessHit = this.chessWorld.checkTargetHit(p0, p1);
      if (chessHit) {
        const stats = this.chessWorld.getTargetStats();
        this.onHitChange(stats.hits, stats.total, 'chess');
        return chessHit;
      }
      return null;
    }
    if (this.activeWorld === 'utsz' && this.utszWorld) {
      const enemyHit = this.utszWorld.checkEnemyHit(p0, p1);
      if (enemyHit) {
        const stats = this.utszWorld.getEnemyStats?.();
        if (stats) {
          this.utszHits = stats.total - stats.alive;
          this.utszTotalEnemies = stats.total;
          this.onHitChange(this.utszHits, this.utszTotalEnemies, 'utsz');
        }
        const hitPoint = enemyHit.point
          ? enemyHit.point.clone()
          : p1.clone();
        return { utszHit: enemyHit, hitPoint };
      }
      return null;
    }

    const arenaHit = this.testSegmentHit(p0, p1);
    if (arenaHit) {
      this.markTargetHit(arenaHit.target);
      return arenaHit;
    }
    return null;
  }

  checkMeleeCombatHit(origin, forwardDir, maxRange = 3.4) {
    if (this.activeWorld === 'chess' && this.chessWorld) {
      const chessHit = this.chessWorld.checkMeleeTargetHit(origin, forwardDir, maxRange);
      if (chessHit) {
        const stats = this.chessWorld.getTargetStats();
        this.onHitChange(stats.hits, stats.total, 'chess');
        return chessHit;
      }
      return null;
    }
    if (this.activeWorld === 'utsz' && this.utszWorld) {
      this._meleeEnd.copy(origin).addScaledVector(forwardDir, maxRange);
      const enemyHit = this.utszWorld.checkEnemyHit(origin, this._meleeEnd);
      if (enemyHit) {
        const stats = this.utszWorld.getEnemyStats?.();
        if (stats) {
          this.utszHits = stats.total - stats.alive;
          this.utszTotalEnemies = stats.total;
          this.onHitChange(this.utszHits, this.utszTotalEnemies, 'utsz');
        }
        const hitPoint = enemyHit.point
          ? enemyHit.point.clone()
          : this._meleeEnd.clone();
        return { utszHit: enemyHit, hitPoint };
      }
      return null;
    }

    const arenaHit = this.testMeleeHit(origin, forwardDir, maxRange);
    if (arenaHit) {
      this.markTargetHit(arenaHit.target);
      return arenaHit;
    }
    return null;
  }

  testSegmentHit(p0, p1) {
    this._segDir.subVectors(p1, p0);
    const segLen = this._segDir.length();
    if (segLen < 1e-5) return null;
    this._segDir.divideScalar(segLen);
    this._ray.set(p0, this._segDir);

    let closest = null;
    let closestDist = segLen;

    for (const t of this.targets) {
      if (t.hit) continue;
      const pt = this._ray.intersectBox(t.hitBox, this._hitPt);
      if (pt) {
        const d = p0.distanceTo(pt);
        if (d <= closestDist) {
          closestDist = d;
          closest = { target: t, hitPoint: pt.clone() };
        }
      }
    }
    return closest;
  }

  testMeleeHit(origin, forwardDir, maxRange = 3.4) {
    let closest = null;
    let closestDist = maxRange;

    for (const t of this.targets) {
      if (t.hit) continue;
      this._hitPt.copy(origin);
      t.hitBox.clampPoint(this._hitPt, this._hitPt);
      const dx = this._hitPt.x - origin.x;
      const dz = this._hitPt.z - origin.z;
      const horizDist = Math.hypot(dx, dz);
      if (horizDist > closestDist) continue;

      if (horizDist > 0.05) {
        const dot = (dx * forwardDir.x + dz * forwardDir.z) / horizDist;
        if (dot < 0.2) continue;
      }

      closestDist = horizDist;
      closest = {
        target: t,
        hitPoint: new THREE.Vector3(this._hitPt.x, Math.max(origin.y, 1.25), this._hitPt.z),
      };
    }
    return closest;
  }

  markTargetHit(target) {
    if (!target || target.hit) return false;
    target.hit = true;
    target.flashTimer = 0.42;
    target.frontMat.emissive.setHex(0xffd400);
    target.frontMat.emissiveIntensity = 1.65;
    target.sideMat.emissive.setHex(0xf4212e);
    target.sideMat.emissiveIntensity = 1.25;
    target.rimMat.color.setHex(0xf4212e);

    this.hitCount += 1;
    this.onHitChange(this.hitCount, this.targets.length, 'arena');
    return true;
  }

  resetTargets() {
    if (this.activeWorld === 'chess' && this.chessWorld) {
      this.chessWorld.resetTargets();
      const stats = this.chessWorld.getTargetStats();
      this.onHitChange(stats.hits, stats.total, 'chess');
      return;
    }
    if (this.activeWorld === 'utsz' && this.utszWorld) {
      this.utszWorld.resetEnemyWave?.();
      const stats = this.utszWorld.getEnemyStats?.();
      this.utszTotalEnemies = stats?.total ?? 20;
      this.utszHits = 0;
      this.onHitChange(0, this.utszTotalEnemies, 'utsz');
      return;
    }

    this.hitCount = 0;
    for (const t of this.targets) {
      t.hit = false;
      t.fallProgress = 0;
      t.flashTimer = 0;
      t.pivot.rotation.z = 0;
      t.frontMat.emissive.setHex(0x000000);
      t.frontMat.emissiveIntensity = 0;
      t.sideMat.emissive.setHex(0x000000);
      t.sideMat.emissiveIntensity = 0;
      t.rimMat.color.setHex(t.melee ? 0xffd400 : 0x1d9bf0);
      t.root.updateMatrixWorld(true);
      t.hitBox.setFromObject(t.plate).expandByScalar(0.2);
    }
    this.onHitChange(0, this.targets.length, 'arena');
  }

  updateWorld(dt, elapsedSec, actorPos = null) {
    if (this.activeWorld === 'chess' && this.chessWorld) {
      this.chessWorld.update(dt, elapsedSec);
      if (actorPos) {
        this.keyLight.position.set(actorPos.x + 36, actorPos.y + 56, actorPos.z + 32);
        this.keyLight.target.position.copy(actorPos);
      }
      return;
    }
    if (this.activeWorld === 'utsz' && this.utszWorld) {
      this.utszWorld.update(dt, elapsedSec, actorPos);
      // Keep directional sun shadow centered around player
      if (actorPos) {
        this.keyLight.position.set(actorPos.x + 55, actorPos.y + 72, actorPos.z + 42);
        this.keyLight.target.position.copy(actorPos);
      }
      return;
    }

    for (const t of this.targets) {
      if (t.hit && t.fallProgress < 1) {
        t.fallProgress = Math.min(1, t.fallProgress + dt * 3.4);
        const eased = 1 - Math.pow(1 - t.fallProgress, 3);
        t.pivot.rotation.z = -eased * (Math.PI * 0.49);
      }
      if (t.flashTimer > 0) {
        t.flashTimer = Math.max(0, t.flashTimer - dt);
        const k = t.flashTimer / 0.42;
        t.frontMat.emissiveIntensity = k * 1.65;
        t.sideMat.emissiveIntensity = k * 1.25;
        if (k < 0.45) {
          t.frontMat.emissive.setHex(0xf4212e);
        }
      }
    }
  }

  setLightingPreset(presetName) {
    const p = LIGHTING_PRESETS[presetName] || LIGHTING_PRESETS.studio;
    this.currentPreset = presetName;
    this.scene.background.setHex(p.bg);
    this.scene.fog.color.setHex(p.fogColor);
    this.scene.fog.near = p.fogNear;
    this.scene.fog.far = p.fogFar;
    this.renderer.toneMappingExposure = p.exposure;
    this.scene.environmentIntensity = p.envIntensity;

    this.hemiLight.color.setHex(p.hemiSky);
    this.hemiLight.groundColor.setHex(p.hemiGround);
    this.hemiLight.intensity = p.hemiIntensity;

    this.keyLight.color.setHex(p.keyColor);
    this.keyLight.intensity = p.keyIntensity;
    this.keyLight.position.set(...p.keyPos);

    this.fillLight.color.setHex(p.fillColor);
    this.fillLight.intensity = p.fillIntensity;
    this.fillLight.position.set(...p.fillPos);

    this.rimLight.color.setHex(p.rimColor);
    this.rimLight.intensity = p.rimIntensity;
    this.rimLight.position.set(...p.rimPos);
  }

  frameActor(object3D, { yaw = 0, caps = null } = {}) {
    const box = new THREE.Box3().setFromObject(object3D);
    const size = box.getSize(new THREE.Vector3());
    const maxDim = Math.max(size.x, size.y, size.z, 1.5);

    const isTracked = caps?.locomotion?.type === 'tracked';
    const isBiped = caps?.locomotion?.type === 'biped' || caps?.character;
    if (caps?.locomotion?.type === 'dragon') {
      const dist = Math.max(12, maxDim * 1.12);
      const heightOffset = size.y * 0.52;
      this._camTargetOpts.targetHeight = heightOffset;
      this._camTargetOpts.minDist = 4.5;
      this._camTargetOpts.maxDist = Math.max(36, dist * 2.4);
      this._camTargetOpts.defaultDist = dist;
      this.cameraRig.setTarget(object3D.position, yaw, 0, this._camTargetOpts);
      this.cameraRig.setView({
        yaw: yaw - 1.85,
        pitch: -0.20,
        distance: dist,
        heightOffset,
      });
      this.cameraRig.snapTo(object3D.position, this._queryGroundYBound);
      return;
    }

    const distance = isTracked ? 12.2 : isBiped ? 5.2 : Math.max(maxDim * 2.2, 4.2);
    const heightOffset = isTracked ? 2.55 : isBiped ? 1.48 : Math.max(size.y * 0.65, 1.2);
    const pitch = isTracked ? -0.14 : -0.16;

    this._camTargetOpts.targetHeight = heightOffset;
    this._camTargetOpts.minDist = isTracked ? 4.2 : 2.6;
    this._camTargetOpts.maxDist = Math.max(28.0, distance * 2.4);
    this._camTargetOpts.defaultDist = distance;

    this.cameraRig.setTarget(this.actorRoot.position, yaw, 0, this._camTargetOpts);
    this.cameraRig.setView({
      yaw,
      pitch,
      distance,
      heightOffset,
    });
    this.cameraRig.snapTo(this.actorRoot.position, this._queryGroundYBound);
  }

  updateCamera(dt, paused = false, headingYaw = 0, speedMps = 0) {
    this.cameraRig.setPaused(paused);
    this.cameraRig.setTarget(this.actorRoot.position, headingYaw, speedMps, null);
    this.cameraRig.update(dt, this._queryGroundYBound);
  }

  resize() {
    const w = this.container.clientWidth || window.innerWidth;
    const h = this.container.clientHeight || window.innerHeight;
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(w, h);
  }

  render() {
    this.renderer.render(this.scene, this.camera);
  }

  dispose() {
    window.removeEventListener('resize', this._onResize);
    this.cameraRig.dispose();
    if (this.utszWorld) {
      this.utszWorld.dispose();
      this.utszWorld = null;
    }
    if (this.chessWorld) {
      this.chessWorld.dispose();
      this.chessWorld = null;
    }
    disposeObject3D(this.actorRoot);
    disposeObject3D(this.targetsGroup);
    disposeObject3D(this.environmentGroup);
    disposeObject3D(this.vfxGroup);
    this.envRT.dispose();
    this.pmrem.dispose();
    this.renderer.dispose();
  }
}
