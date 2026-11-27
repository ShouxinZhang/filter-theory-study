import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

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
    fogNear: 95,
    fogFar: 220,
    exposure: 1.06,
    envIntensity: 0.85,
    hemiSky: 0xe7e9ea,
    hemiGround: 0x16181c,
    hemiIntensity: 0.72,
    keyColor: 0xffffff,
    keyIntensity: 2.25,
    keyPos: [22, 32, 24],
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
    fogNear: 75,
    fogFar: 185,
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
    bg: 0x14202e,
    fogColor: 0x14202e,
    fogNear: 110,
    fogFar: 250,
    exposure: 1.12,
    envIntensity: 0.95,
    hemiSky: 0xdbeafe,
    hemiGround: 0x2a313b,
    hemiIntensity: 0.92,
    keyColor: 0xfff5e0,
    keyIntensity: 2.6,
    keyPos: [26, 38, 22],
    fillColor: 0x93c5fd,
    fillIntensity: 0.72,
    fillPos: [-22, 14, -14],
    rimColor: 0xe0f2fe,
    rimIntensity: 0.55,
    rimPos: [0, 16, -28],
  },
};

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
  ctx.font = 'bold 42px ui-monospace, SFMono-Regular, Menlo, monospace';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(label, 138, 50);
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

function createBullseyeTexture(distanceLabel) {
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = 704;
  const ctx = canvas.getContext('2d');

  // X Dark steel plate background
  ctx.fillStyle = '#16181c';
  ctx.fillRect(0, 0, 512, 704);

  // Outer armored border
  ctx.strokeStyle = '#536471';
  ctx.lineWidth = 14;
  ctx.strokeRect(14, 14, 484, 676);

  // Subtle corner ticks
  ctx.fillStyle = '#2f3336';
  for (const [x, y] of [[34, 34], [462, 34], [34, 654], [462, 654]]) {
    ctx.fillRect(x, y, 16, 16);
  }

  // Concentric X Dark / Accent / Gold bullseye rings
  const cx = 256;
  const cy = 340;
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

  // Crosshair ticks
  ctx.strokeStyle = 'rgba(231, 233, 234, 0.45)';
  ctx.lineWidth = 3;
  ctx.beginPath();
  ctx.moveTo(cx - 210, cy);
  ctx.lineTo(cx - 56, cy);
  ctx.moveTo(cx + 56, cy);
  ctx.lineTo(cx + 210, cy);
  ctx.moveTo(cx, cy - 210);
  ctx.lineTo(cx, cy - 56);
  ctx.moveTo(cx, cy + 56);
  ctx.lineTo(cx, cy + 210);
  ctx.stroke();

  // Distance header text
  ctx.fillStyle = '#e7e9ea';
  ctx.font = 'bold 46px ui-monospace, SFMono-Regular, Menlo, monospace';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(distanceLabel, cx, 78);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

export class RangeStage {
  constructor(container, { onHitChange } = {}) {
    this.container = container;
    this.onHitChange = onHitChange || (() => {});

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0x000000);
    this.scene.fog = new THREE.Fog(0x000000, 95, 220);

    const w = container.clientWidth || window.innerWidth;
    const h = container.clientHeight || window.innerHeight;
    this.camera = new THREE.PerspectiveCamera(44, w / h, 0.1, 420);
    this.camera.position.set(-10, 5.5, 11);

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

    // OrbitControls
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.075;
    this.controls.maxPolarAngle = Math.PI * 0.495;
    this.controls.minDistance = 1.5;
    this.controls.maxDistance = 120;
    this.controls.target.set(4, 1.6, 0);

    // Lights
    this.hemiLight = new THREE.HemisphereLight(0xe7e9ea, 0x16181c, 0.72);
    this.scene.add(this.hemiLight);

    this.keyLight = new THREE.DirectionalLight(0xffffff, 2.25);
    this.keyLight.position.set(22, 32, 24);
    this.keyLight.castShadow = true;
    this.keyLight.shadow.mapSize.set(2048, 2048);
    this.keyLight.shadow.camera.near = 1;
    this.keyLight.shadow.camera.far = 140;
    const d = 48;
    this.keyLight.shadow.camera.left = -d;
    this.keyLight.shadow.camera.right = d;
    this.keyLight.shadow.camera.top = d;
    this.keyLight.shadow.camera.bottom = -d;
    this.keyLight.shadow.bias = -0.0005;
    this.scene.add(this.keyLight);

    this.fillLight = new THREE.DirectionalLight(0xdbeafe, 0.78);
    this.fillLight.position.set(-18, 12, 16);
    this.scene.add(this.fillLight);

    this.rimLight = new THREE.DirectionalLight(0x1d9bf0, 0.95);
    this.rimLight.position.set(-12, 14, -22);
    this.scene.add(this.rimLight);

    // Stage groups
    this.environmentGroup = new THREE.Group();
    this.environmentGroup.name = '__Range_Environment';
    this.scene.add(this.environmentGroup);

    this.targetsGroup = new THREE.Group();
    this.targetsGroup.name = '__Range_Targets';
    this.scene.add(this.targetsGroup);

    this.actorRoot = new THREE.Group();
    this.actorRoot.name = '__Range_ActorRoot';
    this.scene.add(this.actorRoot);

    this.vfxGroup = new THREE.Group();
    this.vfxGroup.name = '__Range_VFX';
    this.scene.add(this.vfxGroup);

    this.targets = [];
    this.hitCount = 0;
    this.forwardAxis = '+x';
    this.currentPreset = 'studio';

    // Scratch vectors for segment hit testing (zero GC)
    this._segDir = new THREE.Vector3();
    this._ray = new THREE.Ray();
    this._hitPt = new THREE.Vector3();

    this._buildRangeFloor();
    this.configureTargets([22, 42, 66], '+x');
    this.setLightingPreset('studio');

    this._onResize = () => this.resize();
    window.addEventListener('resize', this._onResize);
  }

  _buildRangeFloor() {
    // 140 m x 140 m matte dark range floor
    const floorGeo = new THREE.PlaneGeometry(180, 180);
    const floorMat = new THREE.MeshStandardMaterial({
      color: 0x050608,
      roughness: 0.92,
      metalness: 0.08,
    });
    const floor = new THREE.Mesh(floorGeo, floorMat);
    floor.rotation.x = -Math.PI / 2;
    floor.position.set(30, 0, 0);
    floor.receiveShadow = true;
    this.environmentGroup.add(floor);

    // 120 m primary grid (#2f3336)
    const grid = new THREE.GridHelper(120, 60, 0x2f3336, 0x1c2024);
    grid.position.set(30, 0.008, 0);
    this.environmentGroup.add(grid);

    // Firing lane guide lines along +X
    const laneMat = new THREE.MeshBasicMaterial({ color: 0x2f3336 });
    const accentMat = new THREE.MeshBasicMaterial({ color: 0x1d9bf0, transparent: true, opacity: 0.55 });
    for (const z of [-4.5, 4.5]) {
      const strip = new THREE.Mesh(new THREE.PlaneGeometry(92, 0.08), laneMat);
      strip.rotation.x = -Math.PI / 2;
      strip.position.set(36, 0.014, z);
      this.environmentGroup.add(strip);
    }
    const centerLine = new THREE.Mesh(new THREE.PlaneGeometry(86, 0.05), accentMat);
    centerLine.rotation.x = -Math.PI / 2;
    centerLine.position.set(38, 0.015, 0);
    this.environmentGroup.add(centerLine);

    // Origin firing pad ring
    const padRing = new THREE.Mesh(
      new THREE.RingGeometry(4.2, 4.35, 48),
      new THREE.MeshBasicMaterial({ color: 0x1d9bf0, transparent: true, opacity: 0.42, side: THREE.DoubleSide })
    );
    padRing.rotation.x = -Math.PI / 2;
    padRing.position.set(0, 0.018, 0);
    this.environmentGroup.add(padRing);

    // Distance markers at 25 m, 45 m, 70 m
    this.distanceMarkerGroup = new THREE.Group();
    this.environmentGroup.add(this.distanceMarkerGroup);
    for (const dist of [25, 45, 70]) {
      const tex = createDistanceMarkerTexture(`${dist} m`);
      const mat = new THREE.MeshBasicMaterial({ map: tex, transparent: true });
      const plaque = new THREE.Mesh(new THREE.PlaneGeometry(3.2, 1.2), mat);
      plaque.rotation.x = -Math.PI / 2;
      plaque.rotation.z = Math.PI / 2;
      plaque.position.set(dist, 0.022, 6.2);
      this.distanceMarkerGroup.add(plaque);

      const tick = new THREE.Mesh(new THREE.PlaneGeometry(0.12, 9.2), laneMat);
      tick.rotation.x = -Math.PI / 2;
      tick.position.set(dist, 0.016, 0);
      this.distanceMarkerGroup.add(tick);
    }
  }

  configureTargets(distances = [22, 42, 66], forwardAxis = '+x') {
    // Clear existing targets cleanly
    while (this.targetsGroup.children.length > 0) {
      const child = this.targetsGroup.children[0];
      this.targetsGroup.remove(child);
      disposeObject3D(child);
    }
    this.targets = [];
    this.hitCount = 0;
    this.forwardAxis = forwardAxis || '+x';

    const dists = Array.isArray(distances) && distances.length >= 3
      ? distances.slice(0, 3)
      : [22, 42, 66];

    const standMat = new THREE.MeshStandardMaterial({
      color: 0x1b1f24,
      roughness: 0.65,
      metalness: 0.72,
    });

    dists.forEach((dist, idx) => {
      const root = new THREE.Group();
      root.name = `RangeTarget_${idx + 1}`;

      // Slight lateral stagger within central firing corridor so all 3 are visible
      // Target 0 dead-center (z=0), Target 1 slight left, Target 2 slight right — or all easily hittable
      const lateralOffset = idx === 0 ? 0 : idx === 1 ? -0.35 : 0.35;
      if (this.forwardAxis === '-z') {
        root.position.set(lateralOffset, 0, -dist);
        root.rotation.y = Math.PI / 2;
      } else {
        root.position.set(dist, 0, lateralOffset);
      }

      // Steel H-stand base
      const baseBeam = new THREE.Mesh(new THREE.BoxGeometry(1.1, 0.14, 2.2), standMat);
      baseBeam.position.set(0, 0.07, 0);
      baseBeam.castShadow = true;
      baseBeam.receiveShadow = true;
      root.add(baseBeam);

      for (const sz of [-0.95, 0.95]) {
        const foot = new THREE.Mesh(new THREE.BoxGeometry(1.55, 0.1, 0.24), standMat);
        foot.position.set(0, 0.05, sz);
        foot.castShadow = true;
        foot.receiveShadow = true;
        root.add(foot);
      }

      // Hinge pivot at base so the steel plate tips backward 90 deg along +X
      const pivot = new THREE.Group();
      pivot.position.set(0, 0.16, 0);
      root.add(pivot);

      const post = new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.55, 0.18), standMat);
      post.position.set(0, 0.275, 0);
      post.castShadow = true;
      pivot.add(post);

      // Slightly larger plate at farther distances for comfortable visibility & hits
      const plateW = 1.85 + idx * 0.25;
      const plateH = 2.55 + idx * 0.18;
      const plateD = 0.12;
      const plateTex = createBullseyeTexture(`${Math.round(dist)} m`);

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

      // BoxGeometry material order: +x (back), -x (front facing shooter at origin!), +y, -y, +z, -z
      const plateMaterials = [sideMat, frontMat, sideMat, sideMat, sideMat, sideMat];
      const plate = new THREE.Mesh(
        new THREE.BoxGeometry(plateD, plateH, plateW),
        plateMaterials
      );
      plate.position.set(0, 0.45 + plateH * 0.5, 0);
      plate.castShadow = true;
      plate.receiveShadow = true;
      pivot.add(plate);

      // Subtle glowing top rim strip
      const rimMat = new THREE.MeshBasicMaterial({ color: 0x1d9bf0 });
      const topRim = new THREE.Mesh(new THREE.BoxGeometry(plateD + 0.03, 0.06, plateW + 0.04), rimMat);
      topRim.position.set(0, 0.45 + plateH + 0.03, 0);
      pivot.add(topRim);

      this.targetsGroup.add(root);

      const hitBox = new THREE.Box3();
      const targetEntry = {
        index: idx,
        distance: dist,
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
      hitBox.setFromObject(plate).expandByScalar(0.18);
      this.targets.push(targetEntry);
    });

    this.onHitChange(0, this.targets.length);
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

  testMeleeHit(origin, forwardDir, maxRange = 3.2) {
    let closest = null;
    let closestDist = maxRange;

    for (const t of this.targets) {
      if (t.hit) continue;
      // Closest point on target hitBox to origin (at chest height)
      this._hitPt.copy(origin);
      t.hitBox.clampPoint(this._hitPt, this._hitPt);
      const dx = this._hitPt.x - origin.x;
      const dz = this._hitPt.z - origin.z;
      const horizDist = Math.hypot(dx, dz);
      if (horizDist > closestDist) continue;

      if (horizDist > 0.05) {
        const dot = (dx * forwardDir.x + dz * forwardDir.z) / horizDist;
        if (dot < 0.25) continue;
      }

      closestDist = horizDist;
      closest = {
        target: t,
        hitPoint: new THREE.Vector3(this._hitPt.x, Math.max(origin.y, 1.35), this._hitPt.z),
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
    this.onHitChange(this.hitCount, this.targets.length);
    return true;
  }

  resetTargets() {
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
      t.rimMat.color.setHex(0x1d9bf0);
      t.root.updateMatrixWorld(true);
      t.hitBox.setFromObject(t.plate).expandByScalar(0.18);
    }
    this.onHitChange(0, this.targets.length);
  }

  updateTargets(dt) {
    for (const t of this.targets) {
      if (t.hit && t.fallProgress < 1) {
        t.fallProgress = Math.min(1, t.fallProgress + dt * 3.4);
        // Ease-out cubic with slight steel bounce
        const p = t.fallProgress;
        const eased = 1 - Math.pow(1 - p, 3);
        // Tip backward along +X (negative Z rotation)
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

  frameActor(object3D, { hoverHeight = 0 } = {}) {
    const box = new THREE.Box3().setFromObject(object3D);
    const size = box.getSize(new THREE.Vector3());
    const center = box.getCenter(new THREE.Vector3());
    const maxDim = Math.max(size.x, size.y, size.z, 1.4);

    // 3/4 rear-side tactical camera looking downrange toward +X targets
    const dist = Math.max(maxDim * 1.65, 3.6);
    const camY = Math.max(center.y + maxDim * 0.45 + hoverHeight * 0.25, 1.85);
    this.camera.position.set(
      center.x - dist * 0.72,
      camY,
      center.z + dist * 0.85
    );
    this.controls.target.set(
      center.x + Math.min(maxDim * 0.65, 4.5),
      Math.max(center.y * 0.9, 1.0),
      center.z
    );
    this.controls.update();
  }

  followDelta(dx, dy, dz) {
    if (Math.abs(dx) < 1e-6 && Math.abs(dy) < 1e-6 && Math.abs(dz) < 1e-6) return;
    this.camera.position.x += dx;
    this.camera.position.y += dy;
    this.camera.position.z += dz;
    this.controls.target.x += dx;
    this.controls.target.y += dy;
    this.controls.target.z += dz;
  }

  resize() {
    const w = this.container.clientWidth || window.innerWidth;
    const h = this.container.clientHeight || window.innerHeight;
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(w, h);
  }

  render() {
    this.controls.update();
    this.renderer.render(this.scene, this.camera);
  }

  dispose() {
    window.removeEventListener('resize', this._onResize);
    this.controls.dispose();
    disposeObject3D(this.actorRoot);
    disposeObject3D(this.targetsGroup);
    disposeObject3D(this.environmentGroup);
    disposeObject3D(this.vfxGroup);
    this.envRT.dispose();
    this.pmrem.dispose();
    this.renderer.dispose();
  }
}
