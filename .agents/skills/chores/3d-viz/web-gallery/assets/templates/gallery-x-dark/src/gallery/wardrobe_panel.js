import { CharacterWardrobe, ORIGINAL, saveOutfit, disposeSkinnedAsset } from '../../kits/wardrobe/index.js';

// Mount in the gallery dock so the same StudioViewer provides orbit, lights and animations.
export function createWardrobePanel({ loadCharacter, rememberCharacter, accepts }) {
  let context, select, input, wardrobe, revision = 0;
  let mode = 'standalone';

  async function change(next, file) {
    const token = ++revision;
    const ctx = context;
    let prepared = null;
    let candidate = null;
    try {
      const studio = ctx.viewer;
      const spec = ctx.asset.capabilities.wardrobe;
      if (next === 'standalone') {
        if (wardrobe) {
          prepared = await studio.loader.loadAsync(ctx.asset.glb || ctx.asset.url);
          if (revision !== token) return;
          ctx.beforePreviewChange();
          wardrobe.dispose(); wardrobe = null;
          ctx.showPreview(prepared); prepared = null;
        }
      } else {
        // A change of file prepares the complete replacement character off-screen.
        if (!wardrobe || file) {
          prepared = await loadCharacter(studio.loader,file);
          if (token !== revision) return;
          if (!accepts(prepared.scene)) throw Error('模型与此套装的骨架不兼容');
          candidate = new CharacterWardrobe(prepared.scene,spec.rigId,studio.loader);
        }
        const fitting = candidate || wardrobe;
        const ok = await fitting.wear(next === ORIGINAL ? null : ctx.asset, candidate ? undefined : ctx.beforePreviewChange);
        if (!ok || token !== revision) return;
        if (candidate) {
          ctx.beforePreviewChange();
          wardrobe?.dispose();
          wardrobe = candidate; candidate = null;
          ctx.showPreview(prepared); prepared = null;
        } else {
          ctx.refreshPreview();
        }
        // Persist only a complete valid import with a compatible garment.
        if (file) {
          try { await rememberCharacter(file); }
          catch { if (revision === token) ctx.onToast('角色已载入，本浏览器未能保存文件'); }
          if (token !== revision) return;
        }
        saveOutfit(spec.rigId, next);
      }
      mode = next;
      ctx.setPlaytestOutfit(next === 'standalone' ? ctx.asset.id : next);
      ctx.onStatus(next === 'standalone' ? '服装单览' : '试穿 · ' + (next === ORIGINAL ? '原装' : ctx.asset.name));
    } catch(error) {
      if (token === revision) ctx.onToast(error.message);
    } finally {
      candidate?.dispose();
      if (prepared) disposeSkinnedAsset(prepared.scene);
      if (token === revision && select) select.value = mode;
    }
  }

  return {
    mount(ctx) {
      context = ctx;
      select = document.createElement('select');
      select.id = 'gallery-wardrobe-view';
      select.className = 'tb-btn';
      select.setAttribute('aria-label','角色换装预览');
      select.append(new Option('服装单览','standalone'),new Option(ctx.asset.capabilities.wardrobe.label+' · 原装', ORIGINAL),
        new Option(ctx.asset.capabilities.wardrobe.label+' · '+ctx.asset.name,ctx.asset.id));
      select.addEventListener('change',()=>change(select.value));
      const importButton = document.createElement('button');
      importButton.type = 'button'; importButton.className = 'tb-btn';importButton.textContent = '导入试穿角色';
      input = document.createElement('input');
      input.id='gallery-wardrobe-file';input.type='file'; input.accept='.glb'; input.hidden=true;
      input.addEventListener('change',()=>{
        const file = input.files[0];
        input.value = '';
        if(file)change(ctx.asset.id,file);
      });
      importButton.addEventListener('click',()=>input.click());
      ctx.dockActionsSlot.append(select, importButton, input);
    },
    dispose() {
      ++revision;
      wardrobe?.dispose(); wardrobe = null;
      context = select = input = null;
    }
  };
}
