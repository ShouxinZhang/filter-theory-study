// The shared viewer owns orbit controls and the GLB. This actor owns only the stills.
export default function gardenStudio() {
  let overlay, photo, views, model, previousLayer;
  let current = 'exterior';

  function select(id) {
    current = id;
    const view = views.find(item => item.id === id);
    model.visible = !view;
    if (!view) {
      overlay.hidden = true;
      return;
    }
    photo.alt = view.label;
    photo.src = new URL(view.url, document.baseURI).href;
    overlay.hidden = false;
  }

  return {
    async prepare() {
      const response = await fetch(new URL('./views.json', import.meta.url), {cache: 'no-cache'});
      if (!response.ok) throw new Error('无法读取花园住宅的渲染视图');
      views = await response.json();
    },
    mount(ctx) {
      overlay = ctx.overlayEl;
      model = ctx.viewer._currentModel;
      previousLayer = overlay.style.zIndex;
      overlay.style.zIndex = 'var(--fs-z-canvas)';
      photo = document.createElement('img');
      photo.style.cssText = 'display:block;width:100%;height:100%;object-fit:contain;background:var(--fs-bg);pointer-events:auto';
      photo.draggable = false;
      overlay.replaceChildren(photo);
      select('exterior');
    },
    getActions() {
      return [...views, {id: 'orbit', label: '三维漫看'}].map(({id, label}) => ({
        id, label, active: current === id, onClick: () => select(id),
      }));
    },
    dispose() {
      photo?.remove();
      if (model) model.visible = true;
      if (overlay) overlay.style.zIndex = previousLayer;
      if (overlay && !overlay.childElementCount) overlay.hidden = true;
    },
  };
}
