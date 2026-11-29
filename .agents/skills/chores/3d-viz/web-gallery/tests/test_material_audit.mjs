import assert from 'node:assert/strict';
import test from 'node:test';
import { describeMaterials } from '../assets/templates/gallery-x-dark/src/gallery/material_audit.js';

test('packed image keeps distinct slot semantics, UVs and material users', () => {
  const image = {};
  const uv0 = { isTexture: true, source: image, channel: 0 };
  const uv1 = { ...uv0, channel: 1 };
  const users = new Set([{ name: 'rim' }, { name: 'prong' }]);
  const silver = { name: 'Silver', metalnessMap: uv0, roughnessMap: uv1 };
  const result = describeMaterials(new Map([
    [silver, users], [{ aoMap: uv0 }, new Set()], [{ name: 'Glass' }, new Set()],
  ]));
  assert.equal(result.imageCount, 1);
  const [metal, occlusion, glass] = result.materials;
  assert.deepEqual(metal.maps.map(m => [m.channel, m.texture.channel]), [['G', 1], ['B', 0]]);
  assert.equal(metal.maps[0].image, occlusion.maps[0].image);
  assert.equal(occlusion.maps[0].image.uses.length, 3);
  assert.equal(metal.users, users);
  assert.equal(glass.maps.length, 0);
  assert.deepEqual(describeMaterials(new Map()), { imageCount: 0, materials: [] });
});
