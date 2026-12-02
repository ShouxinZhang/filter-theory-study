import { Group, Skeleton } from 'three';
import { disposeObject3D } from '@viz3d/kit-registry';

export const ORIGINAL = 'original';

export function wardrobeList(registry, rigId) {
  return registry.assets.filter(asset => asset.capabilities?.wardrobe?.rigId === rigId);
}

export function savedOutfit(rigId) {
  try { return localStorage.getItem('viz3d.wardrobe.' + rigId) || ORIGINAL; }
  catch { return ORIGINAL; }
}

export function saveOutfit(rigId, id) {
  try { localStorage.setItem('viz3d.wardrobe.' + rigId, id); } catch {}
}

export function disposeSkinnedAsset(root) {
  const skins = new Set();
  root.traverse(node => { if (node.isSkinnedMesh) skins.add(node.skeleton); });
  for (const skin of skins) skin.dispose();
  disposeObject3D(root);
}

// Shared bone objects drive all layers. Each garment owns its GPU bone texture.
function bindToCharacter(garment, character) {
  const target = new Map();
  character.traverse(node => {
    if (!node.isSkinnedMesh) return;
    node.skeleton.bones.forEach((bone, index) => {
      target.set(bone.name, { bone, inverse: node.skeleton.boneInverses[index] });
    });
  });
  const remapped = new Map();
  const oldRoots = [];
  garment.traverse(mesh => {
    if (mesh.isBone && !mesh.parent?.isBone) oldRoots.push(mesh);
    if (!mesh.isSkinnedMesh) return;
    const source = mesh.skeleton;
    if (!remapped.has(source)) {
      const bones = source.bones.map((bone, index) => {
        const joint = target.get(bone.name);
        if (!joint || source.boneInverses[index].elements.some((v,i) => Math.abs(v-joint.inverse.elements[i]) > .001)) {
          throw Error('服装骨架绑定不兼容：' + bone.name);
        }
        return joint.bone;
      });
      remapped.set(source, new Skeleton(bones, source.boneInverses.map(m => m.clone())));
    }
    mesh.bind(remapped.get(source), mesh.bindMatrix);
    mesh.castShadow = mesh.receiveShadow = true;
    // Animated skin bounds depend on the current pose, including when running.
    mesh.frustumCulled = false;
  });
  if (!remapped.size) throw Error('该服装缺少蒙皮网格');
  for (const root of oldRoots) root.removeFromParent();
  for (const skin of remapped.keys()) skin.dispose();
}

function coveredParts(character, names) {
  const parts = [];
  character.traverse(mesh => {
    if (!mesh.isSkinnedMesh || !mesh.parent || mesh.children.length) return;
    const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
    if (materials.length && materials.every(m => names.includes(m?.name))) {
      parts.push({ mesh, parent:mesh.parent });
    }
  });
  return parts;
}

export class CharacterWardrobe {
  constructor(character, rigId, loader) {
    this.character = character;
    this.rigId = rigId;
    this.loader = loader;
    this.id = ORIGINAL;
    this.character.userData.wardrobeId = ORIGINAL;
    this.pending = null;
    this.version = 0;
    this.garment = null;
    this.covered = [];
  }

  async wear(asset, beforeChange) {
    const id = asset?.id || ORIGINAL;
    const version = ++this.version;
    this.pending = id;
    let garment;
    try {
      if (id === this.id) return true;
      if (asset) {
        const spec = asset.capabilities?.wardrobe;
        if (spec?.rigId !== this.rigId) throw Error('该套装与角色骨架不匹配');
        garment = new Group();
        garment.name = asset.name;
        garment.add((await this.loader.loadAsync(asset.glb || asset.url)).scene);
        if (version !== this.version) return false;
        // Characters with cropped underlayers can supply a skinned limb insert
        // used only in the fitting room and the world; the catalog stays clothing-only.
        if (spec.bodyFill) {
          garment.add((await this.loader.loadAsync(spec.bodyFill)).scene);
          if (version !== this.version) return false;
        }
        // Validate the complete garment before touching the current outfit.
        bindToCharacter(garment, this.character);
      }
      beforeChange?.();
      this.removeGarment();
      if (garment) {
        this.covered = coveredParts(this.character, asset.capabilities.wardrobe.covers || []);
        for (const {mesh} of this.covered) mesh.removeFromParent();
        this.character.add(garment);
        this.garment = garment;
        garment = null;
      }
      this.id = id;
      this.character.userData.wardrobeId = id;
      return true;
    } finally {
      if (garment) disposeSkinnedAsset(garment);
      if (version === this.version) this.pending = null;
    }
  }

  removeGarment() {
    if (this.garment) {
      this.garment.removeFromParent();
      disposeSkinnedAsset(this.garment);
      this.garment = null;
    }
    for (const {parent,mesh} of this.covered) parent.add(mesh);
    this.covered = [];
    this.id = ORIGINAL;
    this.character.userData.wardrobeId = ORIGINAL;
  }

  dispose() {
    ++this.version;
    this.pending = null;
    this.removeGarment();
  }
}
