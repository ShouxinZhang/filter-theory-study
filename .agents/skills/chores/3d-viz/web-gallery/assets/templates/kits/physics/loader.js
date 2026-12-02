// Shared asynchronously initialized Rapier WASM module loader (breaks index <-> world_session cycle).
let engine;
export function loadPhysics() {
  if (!engine) {
    engine = import('./vendor/rapier-0.21.0/rapier.mjs').then(async ({default: api}) => {
      await api.init();
      return api;
    }).catch(error => {
      engine = undefined;
      throw error;
    });
  }
  return engine;
}
