import * as THREE from 'three';
export default function gardenStudio() {
  let overlay, photo, views, model, previousLayer;
  let viewer, surroundings, gridVisible, floorVisible, previousSky, sky, previousFog, fog, disposed = false;
  let current = 'exterior';

  function select(id) {
    current = id;
    const view = views.find(item => item.id === id);
    model.visible = !view;
    if (surroundings) surroundings.visible = !view;
    if (!view) {
      overlay.hidden = true;
      return;
    }
    photo.alt = view.label;
    photo.src = new URL(view.url, document.baseURI).href;
    overlay.hidden = false;
  }

  function releaseSurroundings(scene) {
    scene.removeFromParent();
    scene.traverse(node => { if (node.isInstancedMesh) node.dispose(); });
    viewer._disposeObjectTree(scene);
  }

  return {
    async prepare() {
      const response = await fetch(new URL('./views.json', import.meta.url), {cache: 'no-cache'});
      if (!response.ok) throw new Error('无法读取花园住宅的渲染视图');
      views = await response.json();
    },
    async mount(ctx) {
      overlay = ctx.overlayEl;
      viewer = ctx.viewer;
      model = viewer._currentModel;
      previousSky = viewer.scene.background;
      sky = new THREE.Color(0xc4d3dc);
      viewer.scene.background = sky;
      previousFog = viewer.scene.fog;
      fog = new THREE.Fog(sky, 55, 180);
      viewer.scene.fog = fog;
      gridVisible = viewer._gridHelper.visible;
      floorVisible = viewer._shadowFloor.visible;
      viewer._gridHelper.visible = viewer._shadowFloor.visible = false;
      const light = viewer.keyLight;
      const center = viewer._modelSphere.center;
      const range = light.position.distanceTo(center);
      light.position.set(.371, .824, -.428).normalize().multiplyScalar(range).add(center);
      model.traverse(node => {
        const materials = Array.isArray(node.material) ? node.material : [node.material];
        for (const mat of materials) {
          if (mat?.isMeshBasicMaterial && mat.map) mat.toneMapped = false;
          if (mat?.alphaTest && node.userData.gallery_tree_part === 'foliage') mat.alphaToCoverage = true;
        }
      });
      previousLayer = overlay.style.zIndex;
      overlay.style.zIndex = 'var(--fs-z-canvas)';
      photo = document.createElement('img');
      photo.style.cssText = 'display:block;width:100%;height:100%;object-fit:contain;background:var(--fs-bg);pointer-events:auto';
      photo.draggable = false;
      overlay.replaceChildren(photo);
      const requested = new URLSearchParams(location.search).get('view');
      select(requested === 'orbit' || views.some(view => view.id === requested) ? requested : 'exterior');
      const url = ctx.asset.render?.surroundings;
      if (url) {
        const {scene} = await viewer.loader.loadAsync(new URL(url, document.baseURI).href);
        if (disposed) {
          releaseSurroundings(scene);
          return;
        }
        surroundings = scene;
        surroundings.traverse(node => {
          if (node.material?.name.startsWith('Orchard meadow')) {
            const previous = node.material;
            node.material = new THREE.MeshBasicMaterial({map: previous.map, toneMapped: false});
            previous.dispose();
          } else if (node.material?.alphaTest) {
            node.material.alphaToCoverage = true;
          }
        });
        surroundings.visible = current === 'orbit';
        viewer.scene.add(surroundings);
      }
    },
    getActions() {
      return [...views, {id: 'orbit', label: '三维漫看'}].map(({id, label}) => ({
        id, label, active: current === id, onClick: () => select(id),
      }));
    },
    dispose() {
      if (disposed) return;
      disposed = true;
      if (viewer) {
        if (surroundings) releaseSurroundings(surroundings);
        if (viewer.scene.fog === fog) viewer.scene.fog = previousFog;
        if (viewer.scene.background === sky) viewer.scene.background = previousSky;
        if (viewer._gridHelper) viewer._gridHelper.visible = gridVisible;
        viewer._shadowFloor.visible = floorVisible;
      }
      photo?.remove();
      if (model) model.visible = true;
      if (overlay) overlay.style.zIndex = previousLayer;
      if (overlay && !overlay.childElementCount) overlay.hidden = true;
    },
  };
}
