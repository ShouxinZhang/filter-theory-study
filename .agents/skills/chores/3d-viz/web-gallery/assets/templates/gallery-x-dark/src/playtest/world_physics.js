// World providers bind their own scene geometry and moving bodies to this session.
export async function mountWorldPhysics(entry, rawWorld, scene) {
  if (!entry?.physicsProvider) return null;
  const [{createWorldPhysics}, provider] = await Promise.all([
    import('@viz3d/kit-physics'),
    import(new URL(entry.physicsProvider, document.baseURI).href),
  ]);
  const physics = await createWorldPhysics();
  let binding;
  try {
    binding = await provider.installWorldColliders(physics, rawWorld, scene, entry.id);
    physics.flushQueries();
  } catch (error) {
    try { binding?.dispose?.(); } finally { physics.dispose(); }
    throw error;
  }
  return {
    physics,
    update(dt) {
      physics.step(dt, binding?.beforeStep, binding?.afterStep);
    },
    dispose() {
      try { binding?.dispose?.(); } finally { physics.dispose(); }
    },
  };
}
