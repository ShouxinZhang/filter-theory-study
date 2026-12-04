import { field, palettes } from './growth.js';

// Modify only the asset's crystal materials. Stock glTF viewers display the
// vertex colours; the gallery evaluates the same field per fragment.
export default function createCrystalShowcase() {
  const originals = new Map();
  function apply(material) {
    const { crystalRole, crystalUnit, crystalFloor } = material.userData;
    if (!crystalRole || originals.has(material)) return;
    originals.set(material, [material.onBeforeCompile, material.customProgramCacheKey]);
    material.onBeforeCompile = shader => {
      shader.uniforms.growthPalette = { value: new Float32Array(palettes[crystalRole].flat()) };
      shader.vertexShader = shader.vertexShader
        .replace('#include <common>', '#include <common>\nvarying vec3 vGrowthP;')
        .replace('#include <begin_vertex>', `#include <begin_vertex>
          vGrowthP = position / ${Number(crystalUnit).toPrecision(12)};
          vGrowthP.y += ${Number(crystalFloor).toPrecision(12)};`);
      shader.fragmentShader = shader.fragmentShader
        .replace('#include <common>', '#include <common>\n'+field)
        .replace('#include <color_fragment>', '#include <color_fragment>\ndiffuseColor.rgb = crystalGrowth(vGrowthP);');
    };
    material.customProgramCacheKey = () => `aurora-growth-1:${crystalRole}:${crystalUnit}:${crystalFloor}`;
    material.needsUpdate = true;
  }
  return {
    mount({ viewer }) {
      viewer._currentModel.traverse(obj => {
        if (obj.isMesh) for (const mat of [].concat(obj.material)) apply(mat);
      });
    },
    dispose() {
      for (const [material, hooks] of originals) {
        [material.onBeforeCompile, material.customProgramCacheKey] = hooks;
        material.needsUpdate = true;
      }
      originals.clear();
    }
  };
}
