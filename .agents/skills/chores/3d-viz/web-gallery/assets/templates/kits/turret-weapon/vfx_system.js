/**
 * @module @viz3d/kit-turret-weapon/vfx_system
 * Unified zero-GC 3D projectile, muzzle fireball, shockwave, explosion, blast crater,
 * smoke, spark, and brass-casing VFX pool system.
 * Supports: 'apfsds' (120 mm sabot), 'he155' (155 mm howitzer shell), 'pea' (PvZ 3D pea),
 * 'tracer' (rifle/LMG tracer), and 'pistol50' (.50 AE heavy pistol round).
 */
import * as THREE from 'three';

const POOL_APFSDS = 12;
const POOL_HE155 = 12;
const POOL_PEA = 28;
const POOL_TRACER = 56;
const POOL_MUZZLE_FX = 10;
const POOL_SHOCKWAVE = 16;
const POOL_EXPLOSION = 10;
const POOL_CRATER = 24;
const POOL_SMOKE = 80;
const POOL_SPARK = 144;
const POOL_BRASS = 36;

const MAX_TRAVEL_DIST = 520;

const MUZZLE_LOBE_OFFSETS = [
  [0.0, 0.0, 0.55, 0.72],
  [0.32, 0.24, 0.35, 0.52],
  [-0.34, 0.22, 0.32, 0.50],
  [0.26, -0.26, 0.38, 0.48],
  [-0.28, -0.22, 0.36, 0.48],
  [0.0, 0.0, 1.05, 0.58],
];

const EXPLOSION_LOBE_OFFSETS = [
  [0.0, 0.35, 0.0, 1.0],
  [0.58, 0.48, 0.28, 0.78],
  [-0.54, 0.52, -0.32, 0.76],
  [0.24, 0.72, -0.56, 0.72],
  [-0.36, 0.38, 0.58, 0.74],
  [0.06, 0.92, 0.08, 0.68],
];

/**
 * Unified zero-GC 3D projectile & weapon/explosion/crater VFX pool system.
 */
export class WeaponVfxSystem {
  /**
   * @param {THREE.Scene} scene
   * @param {{ onHit?: (event: { type: string, hit: any, point: THREE.Vector3, isGround: boolean }) => void }} [options]
   */
  constructor(scene, { onHit } = {}) {
    this.scene = scene;
    this.onHit = typeof onHit === 'function' ? onHit : null;

    this.root = new THREE.Group();
    this.root.name = '__Viz3D_WeaponVfxSystem';
    if (this.scene) {
      this.scene.add(this.root);
    }

    this._geometries = [];
    this._materials = [];

    // Pre-allocated scratch math objects (ZERO per-frame GC)
    this._zAxis = new THREE.Vector3(0, 0, 1);
    this._yAxis = new THREE.Vector3(0, 1, 0);
    this._xAxis = new THREE.Vector3(1, 0, 0);
    this._tmpDir = new THREE.Vector3();
    this._tmpRight = new THREE.Vector3();
    this._tmpUp = new THREE.Vector3();
    this._tmpPos = new THREE.Vector3();
    this._tmpVel = new THREE.Vector3();
    this._hitEvent = {
      type: '',
      hit: null,
      point: new THREE.Vector3(),
      isGround: false,
    };
    this._lastWorld = null;

    // Reusable dynamic flash lights (2 total; keep permanently mounted with intensity=0 when idle to avoid PBR shader recompilation)
    this._muzzleLight = new THREE.PointLight(0xffb703, 0, 24, 1.7);
    this._muzzleLight.position.set(0, -9999, 0);
    this._muzzleLightActive = false;
    this._muzzleLightAge = 0;
    this._muzzleLightMaxAge = 0.14;
    this._muzzleLightPeak = 0;
    this.root.add(this._muzzleLight);

    this._explosionLight = new THREE.PointLight(0xff7b00, 0, 38, 1.5);
    this._explosionLight.position.set(0, -9999, 0);
    this._explosionLightActive = false;
    this._explosionLightAge = 0;
    this._explosionLightMaxAge = 0.42;
    this._explosionLightPeak = 0;
    this.root.add(this._explosionLight);

    // Pre-allocated object pools
    this._apfsdsPool = [];
    this._he155Pool = [];
    this._peaPool = [];
    this._tracerPool = [];
    this._muzzleFxPool = [];
    this._shockwavePool = [];
    this._explosionPool = [];
    this._craterPool = [];
    this._smokePool = [];
    this._sparkPool = [];
    this._brassPool = [];
    this._allPools = [
      this._apfsdsPool,
      this._he155Pool,
      this._peaPool,
      this._tracerPool,
      this._muzzleFxPool,
      this._shockwavePool,
      this._explosionPool,
      this._craterPool,
      this._smokePool,
      this._sparkPool,
      this._brassPool,
    ];

    this._initSharedGeometriesAndMaterials();
    this._initApfsdsPool();
    this._initHe155Pool();
    this._initPeaPool();
    this._initTracerPool();
    this._initMuzzleFxPool();
    this._initShockwavePool();
    this._initExplosionPool();
    this._initCraterPool();
    this._initSmokePool();
    this._initSparkPool();
    this._initBrassPool();
  }

  _trackGeo(geo) {
    this._geometries.push(geo);
    return geo;
  }

  _trackMat(mat) {
    this._materials.push(mat);
    return mat;
  }

  _initSharedGeometriesAndMaterials() {
    // --- APFSDS-T dart (oriented along +Z nose -> -Z tail, L ~ 1.45 m) ---
    this._apfsdsNoseGeo = this._trackGeo(new THREE.ConeGeometry(0.044, 0.36, 8));
    this._apfsdsNoseGeo.rotateX(Math.PI / 2);

    this._apfsdsRodGeo = this._trackGeo(new THREE.CylinderGeometry(0.038, 0.046, 1.09, 8));
    this._apfsdsRodGeo.rotateX(Math.PI / 2);

    this._apfsdsCollarGeo = this._trackGeo(new THREE.CylinderGeometry(0.068, 0.068, 0.11, 10));
    this._apfsdsCollarGeo.rotateX(Math.PI / 2);

    this._apfsdsFinGeoH = this._trackGeo(new THREE.BoxGeometry(0.27, 0.014, 0.36));
    this._apfsdsFinGeoV = this._trackGeo(new THREE.BoxGeometry(0.014, 0.27, 0.36));

    this._apfsdsTracerCoreGeo = this._trackGeo(new THREE.ConeGeometry(0.062, 0.34, 8));
    this._apfsdsTracerCoreGeo.rotateX(-Math.PI / 2);

    this._apfsdsTracerOuterGeo = this._trackGeo(new THREE.ConeGeometry(0.115, 0.62, 8));
    this._apfsdsTracerOuterGeo.rotateX(-Math.PI / 2);

    this._apfsdsContrailGeo = this._trackGeo(new THREE.CylinderGeometry(0.065, 0.008, 4.4, 8, 1, true));
    this._apfsdsContrailGeo.rotateX(Math.PI / 2);
    this._apfsdsContrailGeo.translate(0, 0, -2.2);

    // --- 155 mm M795 HE Artillery Shell (oriented +Z nose -> -Z tail, L ~ 0.92 m, D ~ 0.155 m) ---
    this._heNoseGeo = this._trackGeo(new THREE.ConeGeometry(0.088, 0.36, 10));
    this._heNoseGeo.rotateX(Math.PI / 2);
    this._heBodyGeo = this._trackGeo(new THREE.CylinderGeometry(0.088, 0.084, 0.56, 10));
    this._heBodyGeo.rotateX(Math.PI / 2);
    this._heBandGeo = this._trackGeo(new THREE.CylinderGeometry(0.094, 0.094, 0.09, 10));
    this._heBandGeo.rotateX(Math.PI / 2);

    this._heBodyMat = this._trackMat(new THREE.MeshStandardMaterial({
      color: 0x4f5d3b,
      metalness: 0.45,
      roughness: 0.42,
      emissive: 0x242818,
      emissiveIntensity: 0.35,
    }));
    this._heFuseMat = this._trackMat(new THREE.MeshStandardMaterial({
      color: 0xd4a024,
      metalness: 0.82,
      roughness: 0.28,
      emissive: 0x5c3c00,
      emissiveIntensity: 0.4,
    }));

    this._apfsdsDartMat = this._trackMat(new THREE.MeshStandardMaterial({
      color: 0xe5e9f0,
      metalness: 0.92,
      roughness: 0.18,
      emissive: 0x3b4252,
      emissiveIntensity: 0.45,
    }));
    this._apfsdsCollarMat = this._trackMat(new THREE.MeshStandardMaterial({
      color: 0xd99b26,
      metalness: 0.85,
      roughness: 0.28,
      emissive: 0x5c3a00,
      emissiveIntensity: 0.25,
    }));
    this._apfsdsFinMat = this._trackMat(new THREE.MeshStandardMaterial({
      color: 0x111318,
      metalness: 0.65,
      roughness: 0.48,
    }));
    this._apfsdsTracerCoreMat = this._trackMat(new THREE.MeshBasicMaterial({
      color: 0xffd400,
      toneMapped: false,
    }));
    this._apfsdsTracerOuterMat = this._trackMat(new THREE.MeshBasicMaterial({
      color: 0xff6b1a,
      transparent: true,
      opacity: 0.82,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
      toneMapped: false,
    }));
    this._apfsdsContrailMat = this._trackMat(new THREE.MeshBasicMaterial({
      color: 0xffb703,
      transparent: true,
      opacity: 0.56,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
      side: THREE.DoubleSide,
      toneMapped: false,
    }));

    // --- PvZ Glossy Green Pea ---
    this._peaGeo = this._trackGeo(new THREE.SphereGeometry(0.14, 16, 12));
    this._peaHaloGeo = this._trackGeo(new THREE.SphereGeometry(0.19, 10, 8));
    this._peaMat = this._trackMat(new THREE.MeshStandardMaterial({
      color: 0x54e32b,
      roughness: 0.16,
      metalness: 0.04,
      emissive: 0x1f7a12,
      emissiveIntensity: 0.42,
    }));
    this._peaHaloMat = this._trackMat(new THREE.MeshBasicMaterial({
      color: 0x9ef01a,
      transparent: true,
      opacity: 0.28,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
      toneMapped: false,
    }));

    // --- Rifle / LMG / Pistol Tracer ---
    this._tracerCoreGeo = this._trackGeo(new THREE.CylinderGeometry(0.016, 0.01, 1.15, 6));
    this._tracerCoreGeo.rotateX(Math.PI / 2);
    this._tracerGlowGeo = this._trackGeo(new THREE.CylinderGeometry(0.042, 0.018, 1.55, 6));
    this._tracerGlowGeo.rotateX(Math.PI / 2);
    this._tracerCoreMat = this._trackMat(new THREE.MeshBasicMaterial({
      color: 0xfff3b0,
      toneMapped: false,
    }));
    this._tracerGlowMat = this._trackMat(new THREE.MeshBasicMaterial({
      color: 0xff9f1c,
      transparent: true,
      opacity: 0.62,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
      toneMapped: false,
    }));

    // --- Shared FX & Crater geometries ---
    this._sphereLowGeo = this._trackGeo(new THREE.IcosahedronGeometry(0.5, 1));
    this._sphereSmoothGeo = this._trackGeo(new THREE.SphereGeometry(0.5, 12, 10));
    this._ringTorusGeo = this._trackGeo(new THREE.TorusGeometry(0.5, 0.095, 8, 24));
    this._craterScorchGeo = this._trackGeo(new THREE.CircleGeometry(1.0, 20));
    this._craterScorchGeo.rotateX(-Math.PI / 2);
    this._craterRimGeo = this._trackGeo(new THREE.RingGeometry(0.62, 1.18, 20));
    this._craterRimGeo.rotateX(-Math.PI / 2);
    this._sparkGeo = this._trackGeo(new THREE.BoxGeometry(0.045, 0.045, 0.28));
    this._brassGeo = this._trackGeo(new THREE.CylinderGeometry(0.009, 0.009, 0.046, 6));
    this._brassMat = this._trackMat(new THREE.MeshStandardMaterial({
      color: 0xd9a73e,
      metalness: 0.9,
      roughness: 0.25,
    }));
  }

  _initApfsdsPool() {
    for (let i = 0; i < POOL_APFSDS; i++) {
      const group = new THREE.Group();
      group.visible = false;

      const nose = new THREE.Mesh(this._apfsdsNoseGeo, this._apfsdsDartMat);
      nose.position.z = 0.545;
      group.add(nose);

      const rod = new THREE.Mesh(this._apfsdsRodGeo, this._apfsdsDartMat);
      rod.position.z = -0.18;
      group.add(rod);

      const collar = new THREE.Mesh(this._apfsdsCollarGeo, this._apfsdsCollarMat);
      collar.position.z = 0.04;
      group.add(collar);

      const finH = new THREE.Mesh(this._apfsdsFinGeoH, this._apfsdsFinMat);
      finH.position.z = -0.54;
      group.add(finH);

      const finV = new THREE.Mesh(this._apfsdsFinGeoV, this._apfsdsFinMat);
      finV.position.z = -0.54;
      group.add(finV);

      const tracerCore = new THREE.Mesh(this._apfsdsTracerCoreGeo, this._apfsdsTracerCoreMat);
      tracerCore.position.z = -0.84;
      group.add(tracerCore);

      const tracerOuter = new THREE.Mesh(this._apfsdsTracerOuterGeo, this._apfsdsTracerOuterMat);
      tracerOuter.position.z = -0.98;
      group.add(tracerOuter);

      const contrail = new THREE.Mesh(this._apfsdsContrailGeo, this._apfsdsContrailMat);
      contrail.position.z = -0.76;
      group.add(contrail);

      this.root.add(group);
      this._apfsdsPool.push({
        type: 'apfsds',
        active: false,
        mesh: group,
        contrail,
        pos: new THREE.Vector3(),
        prevPos: new THREE.Vector3(),
        originPos: new THREE.Vector3(),
        vel: new THREE.Vector3(),
        gravity: 9.8,
        age: 0,
        maxLife: 5.0,
      });
    }
  }

  _initHe155Pool() {
    for (let i = 0; i < POOL_HE155; i++) {
      const group = new THREE.Group();
      group.visible = false;

      const nose = new THREE.Mesh(this._heNoseGeo, this._heFuseMat);
      nose.position.z = 0.42;
      group.add(nose);

      const body = new THREE.Mesh(this._heBodyGeo, this._heBodyMat);
      body.position.z = -0.02;
      group.add(body);

      const band = new THREE.Mesh(this._heBandGeo, this._apfsdsCollarMat);
      band.position.z = -0.22;
      group.add(band);

      const tracerCore = new THREE.Mesh(this._apfsdsTracerCoreGeo, this._apfsdsTracerCoreMat);
      tracerCore.scale.setScalar(1.35);
      tracerCore.position.z = -0.42;
      group.add(tracerCore);

      const tracerOuter = new THREE.Mesh(this._apfsdsTracerOuterGeo, this._apfsdsTracerOuterMat);
      tracerOuter.scale.setScalar(1.45);
      tracerOuter.position.z = -0.58;
      group.add(tracerOuter);

      const contrail = new THREE.Mesh(this._apfsdsContrailGeo, this._apfsdsContrailMat);
      contrail.scale.set(1.4, 1.4, 1.0);
      contrail.position.z = -0.42;
      group.add(contrail);

      this.root.add(group);
      this._he155Pool.push({
        type: 'he155',
        active: false,
        mesh: group,
        contrail,
        pos: new THREE.Vector3(),
        prevPos: new THREE.Vector3(),
        originPos: new THREE.Vector3(),
        vel: new THREE.Vector3(),
        gravity: 12.5,
        age: 0,
        maxLife: 7.0,
      });
    }
  }

  _initPeaPool() {
    for (let i = 0; i < POOL_PEA; i++) {
      const group = new THREE.Group();
      group.visible = false;

      const sphere = new THREE.Mesh(this._peaGeo, this._peaMat);
      group.add(sphere);

      const halo = new THREE.Mesh(this._peaHaloGeo, this._peaHaloMat);
      group.add(halo);

      this.root.add(group);
      this._peaPool.push({
        type: 'pea',
        active: false,
        mesh: group,
        pos: new THREE.Vector3(),
        prevPos: new THREE.Vector3(),
        originPos: new THREE.Vector3(),
        vel: new THREE.Vector3(),
        gravity: 1.8,
        age: 0,
        maxLife: 4.5,
      });
    }
  }

  _initTracerPool() {
    for (let i = 0; i < POOL_TRACER; i++) {
      const group = new THREE.Group();
      group.visible = false;

      const core = new THREE.Mesh(this._tracerCoreGeo, this._tracerCoreMat);
      group.add(core);

      const glow = new THREE.Mesh(this._tracerGlowGeo, this._tracerGlowMat);
      glow.position.z = -0.15;
      group.add(glow);

      this.root.add(group);
      this._tracerPool.push({
        type: 'tracer',
        active: false,
        mesh: group,
        pos: new THREE.Vector3(),
        prevPos: new THREE.Vector3(),
        originPos: new THREE.Vector3(),
        vel: new THREE.Vector3(),
        gravity: 1.5,
        age: 0,
        maxLife: 2.8,
      });
    }
  }

  _initMuzzleFxPool() {
    for (let i = 0; i < POOL_MUZZLE_FX; i++) {
      const group = new THREE.Group();
      group.visible = false;

      const coreMat = this._trackMat(new THREE.MeshBasicMaterial({
        color: 0xfff8c4,
        transparent: true,
        opacity: 1,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
        toneMapped: false,
      }));
      const lobeMat = this._trackMat(new THREE.MeshBasicMaterial({
        color: 0xff7b00,
        transparent: true,
        opacity: 0.9,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
        toneMapped: false,
      }));

      const core = new THREE.Mesh(this._sphereSmoothGeo, coreMat);
      core.scale.set(0.85, 0.85, 1.35);
      core.position.z = 0.42;
      group.add(core);

      for (let j = 0; j < MUZZLE_LOBE_OFFSETS.length; j++) {
        const [ox, oy, oz, sc] = MUZZLE_LOBE_OFFSETS[j];
        const lobe = new THREE.Mesh(this._sphereLowGeo, lobeMat);
        lobe.position.set(ox, oy, oz);
        lobe.scale.setScalar(sc);
        group.add(lobe);
      }

      this.root.add(group);
      this._muzzleFxPool.push({
        active: false,
        group,
        coreMat,
        lobeMat,
        age: 0,
        maxAge: 0.14,
        baseScale: 1.0,
      });
    }
  }

  _initShockwavePool() {
    for (let i = 0; i < POOL_SHOCKWAVE; i++) {
      const mat = this._trackMat(new THREE.MeshBasicMaterial({
        color: 0xdbe2ea,
        transparent: true,
        opacity: 0.65,
        depthWrite: false,
        side: THREE.DoubleSide,
      }));
      const mesh = new THREE.Mesh(this._ringTorusGeo, mat);
      mesh.visible = false;
      this.root.add(mesh);

      this._shockwavePool.push({
        active: false,
        mesh,
        mat,
        vel: new THREE.Vector3(),
        age: 0,
        maxAge: 0.45,
        startScale: 0.5,
        endScale: 3.6,
        startOpacity: 0.65,
      });
    }
  }

  _initExplosionPool() {
    for (let i = 0; i < POOL_EXPLOSION; i++) {
      const group = new THREE.Group();
      group.visible = false;

      const coreMat = this._trackMat(new THREE.MeshBasicMaterial({
        color: 0xfff5c0,
        transparent: true,
        opacity: 1.0,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
        toneMapped: false,
      }));
      const fireMat = this._trackMat(new THREE.MeshBasicMaterial({
        color: 0xff7b00,
        transparent: true,
        opacity: 0.92,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
        toneMapped: false,
      }));
      const goldMat = this._trackMat(new THREE.MeshBasicMaterial({
        color: 0xffd400,
        transparent: true,
        opacity: 0.88,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
        toneMapped: false,
      }));

      const core = new THREE.Mesh(this._sphereSmoothGeo, coreMat);
      core.position.y = 0.32;
      group.add(core);

      const lobes = [];
      for (let j = 0; j < EXPLOSION_LOBE_OFFSETS.length; j++) {
        const [ox, oy, oz, sc] = EXPLOSION_LOBE_OFFSETS[j];
        const m = new THREE.Mesh(this._sphereLowGeo, j % 2 === 0 ? fireMat : goldMat);
        m.position.set(ox, oy, oz);
        m.scale.setScalar(sc);
        group.add(m);
        lobes.push({ mesh: m, ox, oy, oz, sc });
      }

      this.root.add(group);
      this._explosionPool.push({
        active: false,
        group,
        core,
        lobes,
        coreMat,
        fireMat,
        goldMat,
        age: 0,
        maxAge: 0.68,
        scale: 1.0,
      });
    }
  }

  _initCraterPool() {
    for (let i = 0; i < POOL_CRATER; i++) {
      const group = new THREE.Group();
      group.visible = false;

      const scorchMat = this._trackMat(new THREE.MeshBasicMaterial({
        color: 0x161618,
        transparent: true,
        opacity: 0.78,
        depthWrite: false,
        polygonOffset: true,
        polygonOffsetFactor: -2,
      }));
      const rimMat = this._trackMat(new THREE.MeshBasicMaterial({
        color: 0x3b352e,
        transparent: true,
        opacity: 0.52,
        depthWrite: false,
        polygonOffset: true,
        polygonOffsetFactor: -1,
      }));

      const scorch = new THREE.Mesh(this._craterScorchGeo, scorchMat);
      scorch.position.y = 0.025;
      group.add(scorch);

      const rim = new THREE.Mesh(this._craterRimGeo, rimMat);
      rim.position.y = 0.02;
      group.add(rim);

      this.root.add(group);
      this._craterPool.push({
        active: false,
        group,
        scorchMat,
        rimMat,
        age: 0,
        maxAge: 22.0,
      });
    }
  }

  _initSmokePool() {
    for (let i = 0; i < POOL_SMOKE; i++) {
      const mat = this._trackMat(new THREE.MeshLambertMaterial({
        color: 0xcbd5e1,
        transparent: true,
        opacity: 0.45,
        depthWrite: false,
      }));
      const mesh = new THREE.Mesh(this._sphereLowGeo, mat);
      mesh.visible = false;
      this.root.add(mesh);

      this._smokePool.push({
        active: false,
        mesh,
        mat,
        vel: new THREE.Vector3(),
        age: 0,
        maxAge: 1.1,
        startScale: 0.5,
        growRate: 1.8,
        startOpacity: 0.45,
        drag: 2.2,
        buoyancy: 0.9,
      });
    }
  }

  _initSparkPool() {
    for (let i = 0; i < POOL_SPARK; i++) {
      const mat = this._trackMat(new THREE.MeshBasicMaterial({
        color: 0xffd400,
        transparent: true,
        opacity: 1.0,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
        toneMapped: false,
      }));
      const mesh = new THREE.Mesh(this._sparkGeo, mat);
      mesh.visible = false;
      this.root.add(mesh);

      this._sparkPool.push({
        active: false,
        mesh,
        mat,
        pos: new THREE.Vector3(),
        vel: new THREE.Vector3(),
        age: 0,
        maxAge: 0.6,
        gravity: 15.0,
        isDroplet: false,
      });
    }
  }

  _initBrassPool() {
    for (let i = 0; i < POOL_BRASS; i++) {
      const mesh = new THREE.Mesh(this._brassGeo, this._brassMat);
      mesh.visible = false;
      this.root.add(mesh);

      this._brassPool.push({
        active: false,
        mesh,
        vel: new THREE.Vector3(),
        spin: new THREE.Vector3(),
        age: 0,
        maxAge: 1.8,
      });
    }
  }

  _acquireSlot(pool) {
    let oldest = null;
    let oldestAge = -1;
    for (let i = 0; i < pool.length; i++) {
      const item = pool[i];
      if (!item.active) return item;
      if (item.age > oldestAge) {
        oldestAge = item.age;
        oldest = item;
      }
    }
    return oldest;
  }

  _acquireFreeSlot(pool) {
    for (let i = 0; i < pool.length; i++) {
      if (!pool[i].active) return pool[i];
    }
    return null;
  }

  _buildBasisFromDir(dir, outRight, outUp) {
    outRight.crossVectors(dir, this._yAxis);
    if (outRight.lengthSq() < 1e-5) {
      outRight.crossVectors(dir, this._xAxis);
    }
    outRight.normalize();
    outUp.crossVectors(outRight, dir).normalize();
  }

  _spawnMuzzleFireball(origin, dir, scale, colorCoreHex = 0xfff8c4, colorLobeHex = 0xff7b00, maxAge = 0.14) {
    const fx = this._acquireSlot(this._muzzleFxPool);
    if (!fx) return;
    fx.active = true;
    fx.age = 0;
    fx.maxAge = maxAge;
    fx.baseScale = scale;
    fx.coreMat.color.setHex(colorCoreHex);
    fx.lobeMat.color.setHex(colorLobeHex);
    fx.coreMat.opacity = 1.0;
    fx.lobeMat.opacity = 0.92;
    fx.group.position.copy(origin);
    fx.group.quaternion.setFromUnitVectors(this._zAxis, dir);
    fx.group.scale.setScalar(scale * 0.65);
    fx.group.visible = true;
  }

  _spawnShockwaveRing(pos, normalDir, colorHex, startScale, endScale, maxAge, startOpacity, driftSpeed, additive) {
    const sw = this._acquireSlot(this._shockwavePool);
    if (!sw) return;
    sw.active = true;
    sw.age = 0;
    sw.maxAge = maxAge;
    sw.startScale = startScale;
    sw.endScale = endScale;
    sw.startOpacity = startOpacity;
    sw.mat.color.setHex(colorHex);
    sw.mat.opacity = startOpacity;
    sw.mat.blending = additive ? THREE.AdditiveBlending : THREE.NormalBlending;
    sw.mat.toneMapped = !additive;
    sw.mesh.position.copy(pos);
    sw.mesh.quaternion.setFromUnitVectors(this._zAxis, normalDir);
    sw.mesh.scale.setScalar(startScale);
    sw.mesh.visible = true;
    sw.vel.copy(normalDir).multiplyScalar(driftSpeed);
  }

  _spawnSmokePuff(pos, vel, colorHex, startScale, growRate, maxAge, startOpacity, drag, buoyancy) {
    const s = this._acquireSlot(this._smokePool);
    if (!s) return;
    s.active = true;
    s.age = 0;
    s.maxAge = maxAge;
    s.startScale = startScale;
    s.growRate = growRate;
    s.startOpacity = startOpacity;
    s.drag = drag;
    s.buoyancy = buoyancy;
    s.mat.color.setHex(colorHex);
    s.mat.opacity = startOpacity;
    s.mesh.position.copy(pos);
    s.mesh.scale.setScalar(startScale);
    s.mesh.rotation.set(Math.random() * Math.PI, Math.random() * Math.PI, Math.random() * Math.PI);
    s.mesh.visible = true;
    s.vel.copy(vel);
  }

  _spawnSpark(pos, vel, colorHex, maxAge, gravity, scale, isDroplet) {
    const sp = this._acquireSlot(this._sparkPool);
    if (!sp) return;
    sp.active = true;
    sp.age = 0;
    sp.maxAge = maxAge;
    sp.gravity = gravity;
    sp.isDroplet = isDroplet;
    sp.pos.copy(pos);
    sp.vel.copy(vel);
    sp.mat.color.setHex(colorHex);
    sp.mat.opacity = 1.0;
    sp.mat.blending = isDroplet ? THREE.NormalBlending : THREE.AdditiveBlending;
    sp.mat.toneMapped = isDroplet;
    sp.mesh.position.copy(pos);
    if (isDroplet) {
      sp.mesh.scale.set(scale * 2.1, scale * 2.1, scale * 0.45);
    } else {
      sp.mesh.scale.set(scale, scale, scale * 1.45);
    }
    if (vel.lengthSq() > 1e-5) {
      this._tmpDir.copy(vel).normalize();
      sp.mesh.quaternion.setFromUnitVectors(this._zAxis, this._tmpDir);
    }
    sp.mesh.visible = true;
  }

  _spawnBrassCasing(origin, dir, scale = 1.0) {
    const b = this._acquireSlot(this._brassPool);
    if (!b) return;
    this._buildBasisFromDir(dir, this._tmpRight, this._tmpUp);
    b.active = true;
    b.age = 0;
    b.maxAge = 1.7;
    b.mesh.position
      .copy(origin)
      .addScaledVector(dir, -0.25)
      .addScaledVector(this._tmpRight, 0.12);
    b.mesh.scale.setScalar(scale);
    b.mesh.rotation.set(Math.random() * 6, Math.random() * 6, Math.random() * 6);
    b.mesh.visible = true;

    const rSpeed = 1.8 + Math.random() * 1.6;
    const uSpeed = 1.4 + Math.random() * 1.2;
    const bSpeed = -(0.4 + Math.random() * 0.7);
    b.vel
      .copy(this._tmpRight).multiplyScalar(rSpeed)
      .addScaledVector(this._tmpUp, uSpeed)
      .addScaledVector(dir, bSpeed);
    b.spin.set(
      (Math.random() - 0.5) * 24,
      (Math.random() - 0.5) * 24,
      (Math.random() - 0.5) * 24
    );
  }

  /**
   * Spawn a ground blast crater scorch decal (pooled, zero GC).
   * @param {THREE.Vector3} pos3
   * @param {number} [radius=1.8]
   */
  spawnCrater(pos3, radius = 1.8) {
    if (!pos3) return;
    const c = this._acquireSlot(this._craterPool);
    if (!c) return;
    c.active = true;
    c.age = 0;
    c.maxAge = 24.0;
    c.scorchMat.opacity = 0.78;
    c.rimMat.opacity = 0.52;
    c.group.position.set(pos3.x, pos3.y, pos3.z);
    c.group.rotation.y = Math.random() * Math.PI * 2;
    c.group.scale.set(radius, 1, radius * (0.88 + Math.random() * 0.24));
    c.group.visible = true;
  }

  _spawnPeaSplash(pos3) {
    this._spawnShockwaveRing(pos3, this._yAxis, 0x70e000, 0.22, 1.55, 0.32, 0.85, 0.35, true);
    for (let i = 0; i < 12; i++) {
      const ang = (i / 12) * Math.PI * 2 + (Math.random() - 0.5) * 0.4;
      const spd = 2.6 + Math.random() * 4.4;
      this._tmpVel.set(Math.cos(ang) * spd, 2.0 + Math.random() * 3.8, Math.sin(ang) * spd);
      this._spawnSpark(
        pos3,
        this._tmpVel,
        i % 3 === 0 ? 0xccff33 : 0x54e32b,
        0.34 + Math.random() * 0.22,
        13.5,
        0.9 + Math.random() * 0.55,
        true
      );
    }
  }

  _spawnTracerHitSparks(pos3) {
    for (let i = 0; i < 8; i++) {
      const ang = (i / 8) * Math.PI * 2 + (Math.random() - 0.5) * 0.5;
      const spd = 4.2 + Math.random() * 6.5;
      this._tmpVel.set(Math.cos(ang) * spd, 1.8 + Math.random() * 5.2, Math.sin(ang) * spd);
      this._spawnSpark(
        pos3,
        this._tmpVel,
        i % 2 === 0 ? 0xffd400 : 0xff8c00,
        0.24 + Math.random() * 0.22,
        16.0,
        0.85,
        false
      );
    }
  }

  /**
   * Fire a projectile. Supports both object payload `fireProjectile({ type, origin, dir, ... })`
   * and positional arguments `fireProjectile(type, origin, dir, opts)`.
   * @param {Object|string} payloadOrType
   * @param {THREE.Vector3} [posOrigin]
   * @param {THREE.Vector3} [posDir]
   * @param {Object} [posOpts]
   * @returns {boolean}
   */
  fireProjectile(payloadOrType = {}, posOrigin = null, posDir = null, posOpts = null) {
    let type;
    let origin;
    let dir;
    let speed;
    let gravity;
    let life;
    let world;
    let muzzleFlashScale;

    if (typeof payloadOrType === 'string') {
      const o = posOpts;
      type = payloadOrType || 'tracer';
      origin = posOrigin;
      dir = posDir;
      speed = o ? o.speed : undefined;
      gravity = o ? o.gravity : undefined;
      life = o ? o.life : undefined;
      world = o ? (o.world || o.rangeStage || null) : null;
      muzzleFlashScale = (o && Number.isFinite(o.muzzleFlashScale)) ? o.muzzleFlashScale : 1.0;
    } else {
      const o = payloadOrType;
      type = (o && o.type) || 'tracer';
      origin = o ? o.origin : null;
      dir = o ? (o.dir || o.direction) : null;
      speed = o ? o.speed : undefined;
      gravity = o ? o.gravity : undefined;
      life = o ? o.life : undefined;
      world = o ? (o.world || o.rangeStage || null) : null;
      muzzleFlashScale = (o && Number.isFinite(o.muzzleFlashScale)) ? o.muzzleFlashScale : 1.0;
    }

    if (!origin || !dir) return false;
    if (world) this._lastWorld = world;

    this._tmpDir.copy(dir);
    const lenSq = this._tmpDir.lengthSq();
    if (lenSq < 1e-8) {
      this._tmpDir.set(1, 0, 0);
    } else {
      this._tmpDir.divideScalar(Math.sqrt(lenSq));
    }

    if (type === 'apfsds' || type === 'he155') {
      const isHe155 = type === 'he155';
      const slot = this._acquireFreeSlot(isHe155 ? this._he155Pool : this._apfsdsPool);
      if (!slot) return false;

      const spd = Number.isFinite(speed) ? speed : (isHe155 ? 175 : 155);
      const grav = Number.isFinite(gravity) ? gravity : (isHe155 ? 12.5 : 9.8);
      const maxLife = Number.isFinite(life) ? life : (isHe155 ? 7.0 : 5.0);

      slot.active = true;
      slot.age = 0;
      slot.maxLife = maxLife;
      slot.gravity = grav;
      slot.originPos.copy(origin);
      slot.pos.copy(origin);
      slot.prevPos.copy(origin);
      slot.vel.copy(this._tmpDir).multiplyScalar(spd);
      slot.mesh.position.copy(origin);
      slot.mesh.quaternion.setFromUnitVectors(this._zAxis, this._tmpDir);
      slot.contrail.scale.set(isHe155 ? 1.4 : 1, isHe155 ? 1.4 : 1, 0.08);
      slot.mesh.visible = true;

      const fxScale = (isHe155 ? 2.25 : 1.8) * muzzleFlashScale;
      this._spawnMuzzleFireball(origin, this._tmpDir, fxScale, 0xfff8c4, 0xff6b1a, isHe155 ? 0.2 : 0.16);
      this._muzzleLight.position.copy(origin).addScaledVector(this._tmpDir, 0.65);
      this._muzzleLight.color.setHex(0xffb703);
      this._muzzleLight.intensity = isHe155 ? 30 : 24;
      this._muzzleLightActive = true;
      this._muzzleLightAge = 0;
      this._muzzleLightMaxAge = isHe155 ? 0.22 : 0.18;
      this._muzzleLightPeak = this._muzzleLight.intensity;

      this._tmpPos.copy(origin).addScaledVector(this._tmpDir, 0.35);
      this._spawnShockwaveRing(this._tmpPos, this._tmpDir, 0xdbe2ea, 0.5 * muzzleFlashScale, (isHe155 ? 4.8 : 3.9) * muzzleFlashScale, 0.48, 0.68, 6.5, false);

      this._buildBasisFromDir(this._tmpDir, this._tmpRight, this._tmpUp);
      for (let i = 0; i < 8; i++) {
        const lateral = (i % 2 === 0 ? 1 : -1) * (1.8 + Math.random() * 3.8);
        const fwd = i < 4 ? (4.5 + Math.random() * 5.0) : (1.2 + Math.random() * 2.5);
        const up = (Math.random() - 0.2) * 2.2;
        this._tmpVel
          .copy(this._tmpDir).multiplyScalar(fwd)
          .addScaledVector(this._tmpRight, lateral)
          .addScaledVector(this._tmpUp, up);
        this._tmpPos.copy(origin).addScaledVector(this._tmpDir, 0.2 + Math.random() * 0.45);
        this._spawnSmokePuff(
          this._tmpPos,
          this._tmpVel,
          i < 4 ? 0xd8dee9 : 0x94a3b8,
          (0.48 + Math.random() * 0.35) * muzzleFlashScale,
          2.3 + Math.random() * 1.1,
          0.85 + Math.random() * 0.55,
          0.52,
          2.6,
          0.8
        );
      }
      return true;
    }

    if (type === 'pea') {
      const slot = this._acquireFreeSlot(this._peaPool);
      if (!slot) return false;

      const spd = Number.isFinite(speed) ? speed : 26;
      const grav = Number.isFinite(gravity) ? gravity : 1.6;
      const maxLife = Number.isFinite(life) ? life : 4.5;

      slot.active = true;
      slot.age = 0;
      slot.maxLife = maxLife;
      slot.gravity = grav;
      slot.originPos.copy(origin);
      slot.pos.copy(origin);
      slot.prevPos.copy(origin);
      slot.vel.copy(this._tmpDir).multiplyScalar(spd);
      slot.mesh.position.copy(origin);
      slot.mesh.scale.setScalar(1.0);
      slot.mesh.visible = true;

      this._tmpVel.copy(this._tmpDir).multiplyScalar(2.4);
      this._tmpVel.y += 0.5;
      this._spawnSmokePuff(origin, this._tmpVel, 0x9ef01a, 0.22, 1.1, 0.28, 0.45, 3.5, 0.4);
      return true;
    }

    // 'tracer' or 'pistol50'
    const isPistol50 = type === 'pistol50';
    const slot = this._acquireFreeSlot(this._tracerPool);
    if (!slot) return false;

    const spd = Number.isFinite(speed) ? speed : (isPistol50 ? 150 : 125);
    const grav = Number.isFinite(gravity) ? gravity : 1.5;
    const maxLife = Number.isFinite(life) ? life : 2.6;

    slot.active = true;
    slot.age = 0;
    slot.maxLife = maxLife;
    slot.gravity = grav;
    slot.originPos.copy(origin);
    slot.pos.copy(origin);
    slot.prevPos.copy(origin);
    slot.vel.copy(this._tmpDir).multiplyScalar(spd);
    slot.mesh.position.copy(origin);
    slot.mesh.quaternion.setFromUnitVectors(this._zAxis, this._tmpDir);
    slot.mesh.scale.setScalar(isPistol50 ? 1.3 : 1.0);
    slot.mesh.visible = true;

    const flashScale = (isPistol50 ? 0.55 : 0.36) * muzzleFlashScale;
    this._spawnMuzzleFireball(origin, this._tmpDir, flashScale, 0xfff8c4, 0xff9f1c, isPistol50 ? 0.085 : 0.065);
    this._muzzleLight.position.copy(origin).addScaledVector(this._tmpDir, 0.2);
    this._muzzleLight.color.setHex(0xffc300);
    this._muzzleLight.intensity = isPistol50 ? 10.5 : 7.5;
    this._muzzleLightActive = true;
    this._muzzleLightAge = 0;
    this._muzzleLightMaxAge = isPistol50 ? 0.085 : 0.065;
    this._muzzleLightPeak = this._muzzleLight.intensity;

    for (let i = 0; i < (isPistol50 ? 3 : 2); i++) {
      this._tmpVel
        .copy(this._tmpDir).multiplyScalar(1.6 + Math.random() * 1.4)
        .addScaledVector(this._yAxis, 0.3 + Math.random() * 0.5);
      this._tmpVel.x += (Math.random() - 0.5) * 0.8;
      this._tmpVel.z += (Math.random() - 0.5) * 0.8;
      this._spawnSmokePuff(origin, this._tmpVel, 0xcbd5e1, 0.16 + Math.random() * 0.1, 1.15, 0.45 + Math.random() * 0.25, 0.34, 2.8, 0.6);
    }

    this._spawnBrassCasing(origin, this._tmpDir, isPistol50 ? 1.35 : 1.0);
    return true;
  }

  spawnMeleeImpact(pos3, colorHex = 0xffd400) {
    if (!pos3) return;
    this._spawnShockwaveRing(pos3, this._yAxis, colorHex, 0.2, 1.75, 0.28, 0.9, 0.2, true);
    for (let i = 0; i < 12; i++) {
      const ang = (i / 12) * Math.PI * 2 + (Math.random() - 0.5) * 0.35;
      const spd = 3.5 + Math.random() * 5.8;
      this._tmpVel.set(Math.cos(ang) * spd, 1.8 + Math.random() * 4.5, Math.sin(ang) * spd);
      this._spawnSpark(pos3, this._tmpVel, colorHex, 0.26 + Math.random() * 0.24, 14.0, 1.05, false);
    }
  }

  spawnExplosion(pos3, scale = 1.0) {
    if (!pos3) return;
    const sc = Math.max(0.25, Number.isFinite(scale) ? scale : 1.0);

    const ex = this._acquireSlot(this._explosionPool);
    if (ex) {
      ex.active = true;
      ex.age = 0;
      ex.maxAge = 0.68 * Math.sqrt(sc);
      ex.scale = sc;
      ex.coreMat.opacity = 1.0;
      ex.fireMat.opacity = 0.94;
      ex.goldMat.opacity = 0.9;
      ex.group.position.copy(pos3);
      ex.group.rotation.y = Math.random() * Math.PI * 2;
      ex.group.scale.setScalar(0.35 * sc);
      ex.group.visible = true;
    }

    this._explosionLight.position.set(pos3.x, pos3.y + 1.1 * sc, pos3.z);
    this._explosionLight.color.setHex(0xff7b00);
    this._explosionLight.intensity = 28 * sc;
    this._explosionLightActive = true;
    this._explosionLightAge = 0;
    this._explosionLightMaxAge = 0.42;
    this._explosionLightPeak = 28 * sc;

    this._tmpPos.set(pos3.x, pos3.y + 0.14, pos3.z);
    this._spawnShockwaveRing(this._tmpPos, this._yAxis, 0xffb703, 0.45 * sc, 5.4 * sc, 0.44, 0.85, 0.15, true);

    for (let i = 0; i < 8; i++) {
      const ang = (i / 8) * Math.PI * 2 + (Math.random() - 0.5) * 0.5;
      const spd = (1.6 + Math.random() * 3.4) * sc;
      this._tmpVel.set(Math.cos(ang) * spd, (2.4 + Math.random() * 4.2) * sc, Math.sin(ang) * spd);
      this._tmpPos.set(pos3.x + Math.cos(ang) * 0.45 * sc, pos3.y + 0.25 * sc, pos3.z + Math.sin(ang) * 0.45 * sc);
      this._spawnSmokePuff(
        this._tmpPos,
        this._tmpVel,
        i % 2 === 0 ? 0x26292e : 0x3f444c,
        (0.65 + Math.random() * 0.45) * sc,
        (2.2 + Math.random() * 1.1) * sc,
        1.15 + Math.random() * 0.65,
        0.62,
        1.8,
        1.45
      );
    }

    for (let i = 0; i < 16; i++) {
      const ang = (i / 16) * Math.PI * 2 + (Math.random() - 0.5) * 0.35;
      const spd = (6.5 + Math.random() * 11.5) * Math.sqrt(sc);
      this._tmpVel.set(Math.cos(ang) * spd, (4.5 + Math.random() * 10.0) * Math.sqrt(sc), Math.sin(ang) * spd);
      this._tmpPos.set(pos3.x, pos3.y + 0.25 * sc, pos3.z);
      this._spawnSpark(
        this._tmpPos,
        this._tmpVel,
        i % 3 === 0 ? 0xfff3b0 : (i % 2 === 0 ? 0xffd400 : 0xff6b1a),
        0.55 + Math.random() * 0.5,
        16.5,
        (1.05 + Math.random() * 0.55) * Math.sqrt(sc),
        false
      );
    }
  }

  _queryHit(world, prevPos, curPos) {
    if (!world) return null;
    if (typeof world.queryHit === 'function') return world.queryHit(prevPos, curPos);
    if (typeof world.checkTracerHit === 'function') return world.checkTracerHit(prevPos, curPos);
    if (typeof world.checkCombatHit === 'function') return world.checkCombatHit(prevPos, curPos);
    if (typeof world.testSegmentHit === 'function') return world.testSegmentHit(prevPos, curPos);
    return null;
  }

  _queryGround(world, x, z, y) {
    if (world && typeof world.queryGroundY === 'function') {
      const gy = world.queryGroundY(x, z, y);
      if (Number.isFinite(gy)) return gy;
    }
    return 0;
  }

  _emitHit(type, hit, point, isGround) {
    if (!this.onHit) return;
    this._hitEvent.type = type;
    this._hitEvent.hit = hit;
    this._hitEvent.point.copy(point);
    this._hitEvent.isGround = isGround;
    this.onHit(this._hitEvent);
  }

  _updateProjectilePool(pool, dt, world) {
    for (let i = 0; i < pool.length; i++) {
      const p = pool[i];
      if (!p.active) continue;

      p.age += dt;
      p.prevPos.copy(p.pos);
      p.vel.y -= p.gravity * dt;
      p.pos.addScaledVector(p.vel, dt);
      p.mesh.position.copy(p.pos);

      if (p.type === 'apfsds' || p.type === 'he155') {
        const spdSq = p.vel.lengthSq();
        if (spdSq > 1e-4) {
          this._tmpDir.copy(p.vel).divideScalar(Math.sqrt(spdSq));
          p.mesh.quaternion.setFromUnitVectors(this._zAxis, this._tmpDir);
        }
        const trailLen = Math.min(1.0, 0.08 + p.age * 16.0);
        const wScale = p.type === 'he155' ? 1.4 : 1.0;
        p.contrail.scale.set(wScale, wScale, trailLen);
      } else if (p.type === 'tracer') {
        const spdSq = p.vel.lengthSq();
        if (spdSq > 1e-4) {
          this._tmpDir.copy(p.vel).divideScalar(Math.sqrt(spdSq));
          p.mesh.quaternion.setFromUnitVectors(this._zAxis, this._tmpDir);
        }
      } else if (p.type === 'pea') {
        p.mesh.rotation.x += dt * 7.5;
        p.mesh.rotation.y += dt * 5.0;
      }

      const hit = this._queryHit(world, p.prevPos, p.pos);
      if (hit) {
        const hp = hit.hitPoint || hit.point || p.pos;
        this._tmpPos.copy(hp);
        if (p.type === 'apfsds') {
          this.spawnExplosion(this._tmpPos, 1.15);
        } else if (p.type === 'he155') {
          this.spawnExplosion(this._tmpPos, 1.55);
        } else if (p.type === 'pea') {
          this._spawnPeaSplash(this._tmpPos);
        } else {
          this._spawnTracerHitSparks(this._tmpPos);
        }
        this._emitHit(p.type, hit, this._tmpPos, false);
        p.active = false;
        p.mesh.visible = false;
        continue;
      }

      const groundY = this._queryGround(world, p.pos.x, p.pos.z, p.prevPos.y);
      const hitRadius = p.type === 'pea' ? 0.14 : 0.06;
      if (p.pos.y <= groundY + hitRadius) {
        this._tmpPos.set(p.pos.x, groundY + 0.04, p.pos.z);
        if (p.type === 'apfsds') {
          this.spawnExplosion(this._tmpPos, 1.0);
          this.spawnCrater(this._tmpPos, 1.85);
        } else if (p.type === 'he155') {
          this.spawnExplosion(this._tmpPos, 1.45);
          this.spawnCrater(this._tmpPos, 2.65);
        } else if (p.type === 'pea') {
          this._spawnPeaSplash(this._tmpPos);
        } else {
          this._spawnTracerHitSparks(this._tmpPos);
        }
        this._emitHit(p.type, null, this._tmpPos, true);
        p.active = false;
        p.mesh.visible = false;
        continue;
      }

      if (p.age >= p.maxLife || p.pos.distanceToSquared(p.originPos) > MAX_TRAVEL_DIST * MAX_TRAVEL_DIST) {
        p.active = false;
        p.mesh.visible = false;
      }
    }
  }

  update(dt, world = null) {
    const step = Math.min(Math.max(dt || 0.016, 0.001), 0.05);
    const stage = world || this._lastWorld || null;

    this._updateProjectilePool(this._apfsdsPool, step, stage);
    this._updateProjectilePool(this._he155Pool, step, stage);
    this._updateProjectilePool(this._peaPool, step, stage);
    this._updateProjectilePool(this._tracerPool, step, stage);

    if (this._muzzleLightActive) {
      this._muzzleLightAge += step;
      if (this._muzzleLightAge >= this._muzzleLightMaxAge) {
        this._muzzleLightActive = false;
        this._muzzleLight.intensity = 0;
        this._muzzleLight.position.set(0, -9999, 0);
      } else {
        const k = 1 - this._muzzleLightAge / this._muzzleLightMaxAge;
        this._muzzleLight.intensity = this._muzzleLightPeak * k * k;
      }
    }
    if (this._explosionLightActive) {
      this._explosionLightAge += step;
      if (this._explosionLightAge >= this._explosionLightMaxAge) {
        this._explosionLightActive = false;
        this._explosionLight.intensity = 0;
        this._explosionLight.position.set(0, -9999, 0);
      } else {
        const k = 1 - this._explosionLightAge / this._explosionLightMaxAge;
        this._explosionLight.intensity = this._explosionLightPeak * k * k;
      }
    }

    for (let i = 0; i < this._muzzleFxPool.length; i++) {
      const fx = this._muzzleFxPool[i];
      if (!fx.active) continue;
      fx.age += step;
      if (fx.age >= fx.maxAge) {
        fx.active = false;
        fx.group.visible = false;
        continue;
      }
      const t = fx.age / fx.maxAge;
      const grow = fx.baseScale * (0.65 + t * 0.85);
      fx.group.scale.setScalar(grow);
      fx.coreMat.opacity = Math.max(0, 1 - t * 1.35);
      fx.lobeMat.opacity = Math.max(0, (1 - t) * (1 - t) * 0.92);
    }

    for (let i = 0; i < this._shockwavePool.length; i++) {
      const sw = this._shockwavePool[i];
      if (!sw.active) continue;
      sw.age += step;
      if (sw.age >= sw.maxAge) {
        sw.active = false;
        sw.mesh.visible = false;
        continue;
      }
      const t = sw.age / sw.maxAge;
      const eased = 1 - (1 - t) * (1 - t);
      const sc = sw.startScale + (sw.endScale - sw.startScale) * eased;
      sw.mesh.scale.setScalar(sc);
      sw.mesh.position.addScaledVector(sw.vel, step);
      sw.vel.multiplyScalar(Math.exp(-3.2 * step));
      sw.mat.opacity = sw.startOpacity * (1 - t) * (1 - t);
    }

    for (let i = 0; i < this._explosionPool.length; i++) {
      const ex = this._explosionPool[i];
      if (!ex.active) continue;
      ex.age += step;
      if (ex.age >= ex.maxAge) {
        ex.active = false;
        ex.group.visible = false;
        continue;
      }
      const t = ex.age / ex.maxAge;
      const eased = 1 - Math.pow(1 - t, 3);
      const radiusScale = ex.scale * (0.45 + eased * 2.55);
      ex.group.scale.setScalar(radiusScale);
      ex.group.position.y += step * 1.15 * ex.scale * (1 - t);

      ex.coreMat.opacity = Math.max(0, 1 - t * 2.1);
      ex.goldMat.opacity = Math.max(0, (1 - t) * 0.95);
      ex.fireMat.opacity = Math.max(0, (1 - t) * (1 - t * 0.5) * 0.92);
    }

    for (let i = 0; i < this._craterPool.length; i++) {
      const c = this._craterPool[i];
      if (!c.active) continue;
      c.age += step;
      if (c.age >= c.maxAge) {
        c.active = false;
        c.group.visible = false;
        continue;
      }
      const fadeStart = c.maxAge * 0.72;
      if (c.age > fadeStart) {
        const k = 1 - (c.age - fadeStart) / (c.maxAge - fadeStart);
        c.scorchMat.opacity = 0.78 * k;
        c.rimMat.opacity = 0.52 * k;
      }
    }

    for (let i = 0; i < this._smokePool.length; i++) {
      const s = this._smokePool[i];
      if (!s.active) continue;
      s.age += step;
      if (s.age >= s.maxAge) {
        s.active = false;
        s.mesh.visible = false;
        continue;
      }
      const t = s.age / s.maxAge;
      s.vel.multiplyScalar(Math.exp(-s.drag * step));
      s.vel.y += s.buoyancy * step;
      s.mesh.position.addScaledVector(s.vel, step);
      s.mesh.scale.addScalar(s.growRate * step);
      s.mesh.rotation.y += step * 0.7;
      s.mat.opacity = s.startOpacity * (1 - t) * (1 - t * 0.35);
    }

    for (let i = 0; i < this._sparkPool.length; i++) {
      const sp = this._sparkPool[i];
      if (!sp.active) continue;
      sp.age += step;
      if (sp.age >= sp.maxAge) {
        sp.active = false;
        sp.mesh.visible = false;
        continue;
      }
      sp.vel.y -= sp.gravity * step;
      sp.vel.multiplyScalar(Math.exp(-1.1 * step));
      sp.pos.addScaledVector(sp.vel, step);

      const gy = this._queryGround(stage, sp.pos.x, sp.pos.z, sp.pos.y);
      if (sp.pos.y < gy + 0.03) {
        sp.pos.y = gy + 0.03;
        sp.vel.y = Math.abs(sp.vel.y) * (sp.isDroplet ? 0.18 : 0.42);
        sp.vel.x *= 0.68;
        sp.vel.z *= 0.68;
      }

      sp.mesh.position.copy(sp.pos);
      if (!sp.isDroplet && sp.vel.lengthSq() > 0.01) {
        this._tmpDir.copy(sp.vel).normalize();
        sp.mesh.quaternion.setFromUnitVectors(this._zAxis, this._tmpDir);
      }
      const t = sp.age / sp.maxAge;
      sp.mat.opacity = Math.max(0, 1 - t * t);
    }

    for (let i = 0; i < this._brassPool.length; i++) {
      const b = this._brassPool[i];
      if (!b.active) continue;
      b.age += step;
      if (b.age >= b.maxAge) {
        b.active = false;
        b.mesh.visible = false;
        continue;
      }
      b.vel.y -= 9.8 * step;
      b.mesh.position.addScaledVector(b.vel, step);
      b.mesh.rotation.x += b.spin.x * step;
      b.mesh.rotation.y += b.spin.y * step;
      b.mesh.rotation.z += b.spin.z * step;

      const gy = this._queryGround(stage, b.mesh.position.x, b.mesh.position.z, b.mesh.position.y);
      if (b.mesh.position.y < gy + 0.025) {
        b.mesh.position.y = gy + 0.025;
        b.vel.y = Math.abs(b.vel.y) * 0.35;
        b.vel.x *= 0.62;
        b.vel.z *= 0.62;
        b.spin.multiplyScalar(0.65);
      }
    }
  }

  clearAll() {
    const pools = this._allPools;
    for (let p = 0; p < pools.length; p++) {
      const pool = pools[p];
      for (let i = 0; i < pool.length; i++) {
        const item = pool[i];
        item.active = false;
        if (item.mesh) item.mesh.visible = false;
        if (item.group) item.group.visible = false;
      }
    }
    this._muzzleLightActive = false;
    this._muzzleLight.intensity = 0;
    this._muzzleLight.position.set(0, -9999, 0);
    this._explosionLightActive = false;
    this._explosionLight.intensity = 0;
    this._explosionLight.position.set(0, -9999, 0);
  }

  dispose() {
    this.clearAll();
    if (this.root.parent) {
      this.root.parent.remove(this.root);
    }
    for (let i = 0; i < this._materials.length; i++) {
      this._materials[i].dispose();
    }
    for (let i = 0; i < this._geometries.length; i++) {
      this._geometries[i].dispose();
    }
    this._materials.length = 0;
    this._geometries.length = 0;
    this._lastWorld = null;
  }
}

export { WeaponVfxSystem as WeaponReloadSystem };
