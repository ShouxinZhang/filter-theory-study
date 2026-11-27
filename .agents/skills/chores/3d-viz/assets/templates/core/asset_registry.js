/**
 * core/asset_registry.js — 通用 L0 原子 3D 资产注册表与并行加载器
 * 单一真相源: ./assets/manifest.json (schemaVersion 2.0.0)
 */
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";

class AssetRegistry {
  constructor() {
    this._manifest = null;
    this._manifestPromise = null;
    this._urls = {};
    this._gltfCache = new Map();
    this._sharedLoader = null;
  }

  async init(manifestUrl = "./assets/manifest.json") {
    if (this._manifest) return this._manifest;
    if (this._manifestPromise) return this._manifestPromise;
    this._manifestPromise = (async () => {
      const res = await fetch(manifestUrl, { cache: "no-cache" });
      if (!res.ok) throw new Error(`[AssetRegistry] Failed to fetch ${manifestUrl}: ${res.status}`);
      const data = await res.json();
      this._manifest = data;
      if (data && data.assets) {
        for (const [id, meta] of Object.entries(data.assets)) {
          if (meta && meta.url) this._urls[id] = meta.url;
        }
      }
      return this._manifest;
    })();
    return this._manifestPromise;
  }

  getUrl(assetId) {
    const url = this._urls[assetId];
    if (!url) throw new Error(`[AssetRegistry] Unknown asset ID: "${assetId}"`);
    return url;
  }

  getMeta(assetId) {
    return this._manifest?.assets?.[assetId] || null;
  }

  listAssetIds() {
    return Object.keys(this._urls);
  }

  async loadGLTF(assetId, gltfLoader = null, { useCache = true } = {}) {
    await this.init();
    const url = this.getUrl(assetId);
    if (useCache && this._gltfCache.has(url)) return this._gltfCache.get(url);
    const loader = gltfLoader || (this._sharedLoader ||= new GLTFLoader());
    const promise = loader.loadAsync(url);
    if (useCache) {
      this._gltfCache.set(url, promise);
      promise.catch(() => this._gltfCache.delete(url));
    }
    return promise;
  }

  async loadAtomicGroup(assetIds, gltfLoader = null, { useCache = false } = {}) {
    await this.init();
    const gltfs = await Promise.all(assetIds.map((id) => this.loadGLTF(id, gltfLoader, { useCache })));
    const group = new THREE.Group();
    group.name = "AtomicAssetGroup";
    for (const gltf of gltfs) {
      if (!gltf?.scene) continue;
      gltf.scene.updateMatrixWorld(true);
      const children = [...gltf.scene.children];
      for (const ch of children) group.add(ch);
    }
    group.updateMatrixWorld(true);
    return group;
  }
}

export const assetRegistry = new AssetRegistry();
export const getAssetUrl = (id) => assetRegistry.getUrl(id);
export const loadAtomicGroup = (ids, loader, opts) => assetRegistry.loadAtomicGroup(ids, loader, opts);

export function extractMeshPart(gltfRoot, nodeName) {
  const found = gltfRoot.getObjectByName(nodeName);
  if (!found) return null;
  let meshObj = found.isMesh ? found : null;
  if (!meshObj) found.traverse((c) => { if (!meshObj && c.isMesh) meshObj = c; });
  if (!meshObj || !meshObj.geometry) return null;
  gltfRoot.updateMatrixWorld(true);
  const geo = meshObj.geometry.clone();
  geo.applyMatrix4(meshObj.matrixWorld);
  geo.computeBoundingSphere();
  geo.computeBoundingBox();
  const mat = Array.isArray(meshObj.material) ? meshObj.material[0] : meshObj.material;
  return { geometry: geo, material: mat };
}

export function disposeObject3D(root) {
  if (!root) return;
  const geos = new Set(), mats = new Set(), texs = new Set();
  root.traverse((obj) => {
    if (obj.geometry && !geos.has(obj.geometry)) { geos.add(obj.geometry); obj.geometry.dispose(); }
    if (obj.material) {
      for (const m of (Array.isArray(obj.material) ? obj.material : [obj.material])) {
        if (!m || mats.has(m)) continue;
        mats.add(m);
        for (const v of Object.values(m)) {
          if (v && v.isTexture && !texs.has(v)) { texs.add(v); v.dispose(); }
        }
        m.dispose();
      }
    }
  });
}
