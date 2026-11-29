// Slot semantics belong to the sampler. A packed image can serve multiple slots.
const slots = {
  map: ['基础色', 'RGBA'], roughnessMap: ['粗糙度', 'G'], metalnessMap: ['金属度', 'B'],
  normalMap: ['法线', 'RGB'], aoMap: ['环境遮蔽', 'R'], emissiveMap: ['自发光', 'RGB'],
  alphaMap: ['透明度', 'G'], bumpMap: ['凹凸', 'R'], displacementMap: ['置换', 'R'],
  lightMap: ['光照', 'RGB'], envMap: ['环境', 'RGB'], specularMap: ['镜面反射', 'R'],
  specularColorMap: ['镜面色', 'RGB'], specularIntensityMap: ['镜面强度', 'A'],
  clearcoatMap: ['清漆', 'R'], clearcoatRoughnessMap: ['清漆粗糙度', 'G'],
  clearcoatNormalMap: ['清漆法线', 'RGB'], sheenColorMap: ['绒面颜色', 'RGB'],
  sheenRoughnessMap: ['绒面粗糙度', 'A'], transmissionMap: ['透射', 'R'],
  thicknessMap: ['厚度', 'G'], iridescenceMap: ['虹彩', 'R'],
  iridescenceThicknessMap: ['虹彩膜厚', 'G'], anisotropyMap: ['各向异性', 'RGB'],
};
export const textureKeys = Object.keys(slots);

export function describeMaterials(materialUsers) {
  const images = new Map();
  const materials = Array.from(materialUsers, ([material, users], index) => {
    const name = material.name || `材质 ${index + 1}`;
    const maps = [];
    for (const [key, [label, channel]] of Object.entries(slots)) {
      const texture = material[key];
      if (!texture?.isTexture) continue;
      const source = texture.source;
      if (!images.has(source)) images.set(source, { uses: [], number: images.size + 1 });
      const image = images.get(source);
      image.uses.push(`${name} · ${label} (${channel})`);
      maps.push({ label, channel, texture, image });
    }
    return { name, material, users, maps };
  });
  return { materials, imageCount: images.size };
}
