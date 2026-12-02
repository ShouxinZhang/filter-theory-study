// Bake the same indexed vertices that Three renders, including parent transforms,
// interleaved buffers, draw ranges and negative-scale instances.
function meshIndices(geometry, mirrored, selected) {
  const source = selected || geometry.index;
  const count = selected?.length ?? geometry.index?.count ?? geometry.attributes.position.count;
  const start = selected ? 0 : Math.max(0, geometry.drawRange.start);
  const end = selected ? count : Math.min(count, start + geometry.drawRange.count);
  const result = new Uint32Array(Math.floor(Math.max(0, end - start) / 3) * 3);
  const at = source?.getX ? i => source.getX(i) : source ? i => source[i] : i => i;
  for (let i = 0; i < result.length; i += 3) {
    result[i] = at(start + i);
    result[i + 1] = at(start + i + (mirrored ? 2 : 1));
    result[i + 2] = at(start + i + (mirrored ? 1 : 2));
  }
  return result;
}

function transformPositions(position, matrix) {
  const m = matrix.elements;
  const a = new Float32Array(position.count * 3);
  for (let i = 0; i < position.count; i++) {
    const x = position.getX(i), y = position.getY(i), z = position.getZ(i);
    a[3 * i] = m[0] * x + m[4] * y + m[8] * z + m[12];
    a[3 * i + 1] = m[1] * x + m[5] * y + m[9] * z + m[13];
    a[3 * i + 2] = m[2] * x + m[6] * y + m[10] * z + m[14];
  }
  return a;
}

export function meshColliders(session, mesh, options) {
  const geometry = mesh?.geometry;
  if (!geometry?.attributes.position || mesh.isSkinnedMesh) return [];
  if (options.body || (options.bodyType && options.bodyType !== 'fixed')) {
    throw new Error('Animated objects require a body-local collision proxy');
  }
  mesh.updateWorldMatrix(true, false);
  const result = [];
  const indices = new Map();
  const matrix = mesh.matrixWorld.clone();
  const add = () => {
    const determinant = matrix.determinant();
    if (Math.abs(determinant) < 1e-12) return;
    const mirrored = determinant < 0;
    if (!indices.has(mirrored)) indices.set(mirrored, meshIndices(geometry, mirrored, options.indices));
    const triangles = indices.get(mirrored);
    if (!triangles.length) return;
    const vertices = transformPositions(geometry.attributes.position, matrix);
    result.push(session.addTrimesh(vertices, triangles, options));
  };
  if (!mesh.isInstancedMesh) add();
  else {
    const instance = matrix.clone();
    const count = options.instances?.length ?? mesh.count;
    for (let i = 0; i < count; i++) {
      const index = options.instances?.[i] ?? i;
      if (!Number.isInteger(index) || index < 0 || index >= mesh.count) continue;
      mesh.getMatrixAt(index, instance);
      matrix.multiplyMatrices(mesh.matrixWorld, instance);
      add();
    }
  }
  return result;
}
