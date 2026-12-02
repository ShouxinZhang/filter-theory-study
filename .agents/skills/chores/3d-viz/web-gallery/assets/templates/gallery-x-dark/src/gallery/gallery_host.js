/**
 * Registry-driven ultra-thin Gallery Host.
 * Zero hardcoded concrete asset imports or asset-specific branches:
 * any specialized presentation is dynamically loaded from `asset.entries.showcase`.
 */
import { fetchRegistry, loadActorModule } from '@viz3d/kit-registry';
import { MeshoptDecoder } from '@viz3d/kit-tour-walkthrough';
import { loadRigAnimations, mergeAnimationClips } from '@viz3d/kit-anim-library';
import { CompositionPanel } from './composition_panel.js';
import { StudioViewer } from './studio_viewer.js';
import { InspectorPanel } from './inspector_panel.js';
import { createWorldHubModal } from './world_hub_modal.js';
import { refreshModelMaterialSlots } from '@viz3d/kit-materials';

const SUBCATEGORY_LABELS = {
  'fantasy-megastructures': '幻想巨构',
  loong: '龙形生物',
  'earth-moon-sf': '地月科幻',
  'photoreal-buildings': '超写实楼',
  humanoid: '人形',
  uav: '无人机与载具',
  tracked: '履带装甲',
  wheeled: '轮式载具',
  trees: '校园乔木',
  lawn: '草坪微生态',
  flora: '花卉灌丛',
  fish: '河道鱼群',
  river: '大沙河水岸',
  street: '校园市政设施',
  summit: '山顶广场',
  architecture: '公园建筑',
  trails: '登山步道',
  forest: '山体林木',
  kitelawn: '风筝草坪',
  characters: '特战兵种',
  weapons: '轻重武器',
};

const LIGHTING_ORDER = ['studio', 'day', 'night'];
const LIGHTING_SHORT_LABELS = {
  studio: '影棚光',
  day: '日光',
  night: '暗夜',
};

function getAssetBytes(asset) {
  return asset?.bytes ?? asset?.stats?.bytes ?? 0;
}

function getAssetTriangles(asset) {
  return asset?.triangles ?? asset?.stats?.triangles ?? 0;
}

function playtestUrl(asset, outfit = null) {
  const target = asset.capabilities?.playtestTarget;
  const params = new URLSearchParams({asset: target?.asset || asset.id});
  if (target) {
    for (const key of ['world','avatar','outfit']) {
      const value = key === 'outfit' ? outfit || target.outfit : target[key];
      if (value) params.set(key,value);
    }
  }
  return './playtest.html?' + params;
}

function isAssetPlayable(asset) {
  return Boolean(asset?.capabilities || asset?.entries?.playtest);
}

function formatCompactSize(bytes) {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 KB';
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  return `${Math.round(bytes / 1024)} KB`;
}

function formatCompactTris(tris) {
  if (!Number.isFinite(tris)) return '0';
  if (tris >= 1000) return `${(tris / 1000).toFixed(1)}k`;
  return `${tris}`;
}

function getDeepLinkAssetId() {
  const params = new URLSearchParams(window.location.search);
  const fromQuery = params.get('asset');
  if (fromQuery) return fromQuery.trim();
  if (window.location.hash && window.location.hash.length > 1) {
    return decodeURIComponent(window.location.hash.slice(1)).trim();
  }
  return null;
}

function syncDeepLink(assetId) {
  const url = new URL(window.location.href);
  url.searchParams.set('asset', assetId);
  url.hash = '';
  window.history.replaceState(null, '', url.toString());
}

class AssetGalleryHost {
  constructor() {
    this.btnWorldHub = document.getElementById('btn-world-hub');
    this.elTotalCount = document.getElementById('catalog-total-count');
    this.elTotalSize = document.getElementById('catalog-total-size');
    this.elSearch = document.getElementById('catalog-search');
    this.btnSearchClear = document.getElementById('btn-search-clear');
    this.elCategoryPills = document.getElementById('category-pills');
    this.elCatalogCount = document.getElementById('catalog-count');
    this.elCatalogList = document.getElementById('catalog-list');

    this.elViewport = document.getElementById('studio-viewport');
    this.elStage = this.elViewport.parentElement;
    this.elVpAssetName = document.getElementById('vp-asset-name');
    this.elVpAssetId = document.getElementById('vp-asset-id');
    this.elVpScaleBadge = document.getElementById('vp-scale-badge');
    this.elVpIsolateBanner = document.getElementById('vp-isolate-banner');
    this.elVpIsolateName = document.getElementById('vp-isolate-name');
    this.btnExitIsolate = document.getElementById('btn-exit-isolate');
    this.elVpLoading = document.getElementById('vp-loading');
    this.elVpLoadingText = document.getElementById('vp-loading-text');

    this.elDockWrap = document.getElementById('studio-dock-wrap');
    this.elStudioDock = document.getElementById('studio-dock');
    this.elStudioPopover = document.getElementById('studio-popover');
    this.btnLightCycle = document.getElementById('btn-light-cycle');
    this.btnPause = document.getElementById('btn-toggle-pause');
    this.btnTurntable = document.getElementById('btn-toggle-turntable');
    this.btnResetCam = document.getElementById('btn-reset-cam');
    this.btnDockMore = document.getElementById('btn-dock-more');
    this.elDockMoreBadge = document.getElementById('dock-more-badge');
    this.btnEnterPlaytest = document.getElementById('btn-enter-playtest');

    this.btnLightDay = document.getElementById('btn-light-day');
    this.btnLightStudio = document.getElementById('btn-light-studio');
    this.btnLightNight = document.getElementById('btn-light-night');
    this.btnWireframe = document.getElementById('btn-toggle-wireframe');
    this.btnBBox = document.getElementById('btn-toggle-bbox');
    this.btnAxes = document.getElementById('btn-toggle-axes');
    this.btnHuman = document.getElementById('btn-toggle-human');
    this.btnSkeleton = document.getElementById('btn-toggle-skeleton');
    this.btnXray = document.getElementById('btn-toggle-xray');

    // Dedicated host slots for dynamically mounted single-asset showcase actors
    this.elShowcaseOverlay = document.createElement('div');
    this.elShowcaseOverlay.className = 'showcase-overlay';
    this.elShowcaseOverlay.style.cssText = 'position:absolute;inset:0;pointer-events:none;z-index:var(--fs-z-panel, 20);';
    this.elShowcaseOverlay.hidden = true;
    this.elStage.appendChild(this.elShowcaseOverlay);

    this.elDockActionsSlot = document.createElement('span');
    this.elDockActionsSlot.id = 'showcase-dock-actions';
    this.elDockActionsSlot.style.display = 'none';
    this.elStudioDock.insertBefore(this.elDockActionsSlot, this.btnEnterPlaytest);

    this.registry = null;
    this.categories = [];
    this.categoryMap = new Map();
    this.allAssets = [];
    this.assetMap = new Map();
    this.filteredAssets = [];

    this.activeCategory = 'all';
    this.searchQuery = '';
    this.selectedAssetId = null;
    this.lightingPreset = 'studio';
    this.popoverOpen = false;

    this._selectToken = 0;
    this._activeShowcase = null;
    this._activeShowcaseCtx = null;
    this._showcaseRafId = 0;
    this._showcaseLastTs = 0;

    this.toggleState = {
      wireframe: false,
      bbox: false,
      axes: false,
      human: false,
      skeleton: false,
      xray: false,
      turntable: false,
      paused: false,
    };

    this.viewer = new StudioViewer(this.elViewport, {
      onScaleChange: (label) => {
        this.elVpScaleBadge.textContent = label;
      },
      onAnimationTick: (cur, dur, playing) => {
        this.inspector.updateAnimationTime(cur, dur, playing);
      },
    });
    if (this.viewer.loader?.setMeshoptDecoder) {
      this.viewer.loader.setMeshoptDecoder(MeshoptDecoder);
    }

    this.inspector = new InspectorPanel({
      onNodeSelect: (uuid) => {
        const info = this.viewer.selectNode(uuid);
        this.inspector.setSelectedNode(info);
      },
      onNodeIsolate: (uuid) => {
        const res = this.viewer.toggleIsolateNode(uuid);
        this._applyIsolateUI(res);
      },
      onClearIsolate: () => {
        const res = this.viewer.clearIsolate();
        this._applyIsolateUI(res);
      },
      onAnimSelect: (idx) => {
        this.viewer.playAnimation(idx);
      },
      onAnimTogglePlay: () => {
        const playing = this.viewer.toggleAnimationPlay();
        this.inspector.btnAnimPlay.textContent = playing ? '暂停' : '播放';
      },
      onAnimSpeed: (spd) => {
        this.viewer.setAnimationSpeed(spd);
      },
      onToggleSkeletonXray: () => {
        this._toggleSkeletonXray();
      },
      onToggleMeshXrayGhost: () => {
        this._toggleMeshXrayGhost();
      },
    });

    this.composition = new CompositionPanel(this.viewer.loader);
    this.worldHub = createWorldHubModal({
      worldsUrl: './worlds/registry.json',
      getSelectedAsset: () => (this.selectedAssetId ? this.assetMap.get(this.selectedAssetId) || null : null),
    });
    this._bindUI();
    this._init();
  }

  _bindUI() {
    if (this.btnWorldHub) {
      this.btnWorldHub.addEventListener('click', () => {
        this.worldHub.open();
      });
    }

    this.elSearch.addEventListener('input', () => {
      this.searchQuery = this.elSearch.value.trim();
      this.btnSearchClear.classList.toggle('visible', this.searchQuery.length > 0);
      this._applyFilterAndRender();
    });

    this.btnSearchClear.addEventListener('click', () => {
      this.elSearch.value = '';
      this.searchQuery = '';
      this.btnSearchClear.classList.remove('visible');
      this._applyFilterAndRender();
      this.elSearch.focus();
    });

    this.btnExitIsolate.addEventListener('click', () => {
      const res = this.viewer.clearIsolate();
      this._applyIsolateUI(res);
    });

    this._lightButtons = [
      ['day', this.btnLightDay],
      ['studio', this.btnLightStudio],
      ['night', this.btnLightNight],
    ];
    for (const [key, btn] of this._lightButtons) {
      btn.addEventListener('click', () => {
        this._applyLightingPreset(key);
      });
    }
    this.btnLightCycle.addEventListener('click', () => {
      const idx = LIGHTING_ORDER.indexOf(this.lightingPreset);
      const nextKey = LIGHTING_ORDER[(idx + 1) % LIGHTING_ORDER.length];
      this._applyLightingPreset(nextKey);
    });

    this.btnPause.addEventListener('click', () => {
      this._togglePause();
    });

    this.btnDockMore.addEventListener('click', (e) => {
      e.stopPropagation();
      this._setPopoverOpen(!this.popoverOpen);
    });

    document.addEventListener('pointerdown', (e) => {
      if (this.popoverOpen && this.elDockWrap && !this.elDockWrap.contains(e.target)) {
        this._setPopoverOpen(false);
      }
    });

    this.btnWireframe.addEventListener('click', () => {
      this.toggleState.wireframe = !this.toggleState.wireframe;
      this.viewer.setWireframe(this.toggleState.wireframe);
      this.btnWireframe.classList.toggle('active', this.toggleState.wireframe);
      this._updateDockMoreBadge();
    });

    this.btnBBox.addEventListener('click', () => {
      this.toggleState.bbox = !this.toggleState.bbox;
      this.viewer.setShowBBox(this.toggleState.bbox);
      this.btnBBox.classList.toggle('active', this.toggleState.bbox);
      this._updateDockMoreBadge();
    });

    this.btnAxes.addEventListener('click', () => {
      this.toggleState.axes = !this.toggleState.axes;
      this.viewer.setShowAxes(this.toggleState.axes);
      this.btnAxes.classList.toggle('active', this.toggleState.axes);
      this._updateDockMoreBadge();
    });

    this.btnHuman.addEventListener('click', () => {
      this.toggleState.human = !this.toggleState.human;
      this.viewer.setShowHuman(this.toggleState.human);
      this.btnHuman.classList.toggle('active-cyan', this.toggleState.human);
      this._updateDockMoreBadge();
    });

    if (this.btnSkeleton) {
      this.btnSkeleton.addEventListener('click', () => {
        this._toggleSkeletonXray();
      });
    }

    if (this.btnXray) {
      this.btnXray.addEventListener('click', () => {
        this._toggleMeshXrayGhost();
      });
    }

    this.btnTurntable.addEventListener('click', () => {
      this.toggleState.turntable = !this.toggleState.turntable;
      this.viewer.setTurntable(this.toggleState.turntable);
      this.btnTurntable.classList.toggle('active', this.toggleState.turntable);
    });

    this.btnResetCam.addEventListener('click', () => {
      this.viewer.resetView();
    });

    window.addEventListener('keydown', (e) => {
      const tag = document.activeElement ? document.activeElement.tagName : '';
      const inInput = tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT';

      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        if (tag === 'SELECT') return;
        e.preventDefault();
        this._stepSelection(e.key === 'ArrowDown' ? 1 : -1);
        return;
      }

      if (!inInput && (e.key === 'p' || e.key === 'P')) {
        e.preventDefault();
        this._togglePause();
        return;
      }

      if (!inInput && (e.key === 'r' || e.key === 'R')) {
        e.preventDefault();
        this.viewer.resetView();
        return;
      }

      if (!inInput && !e.ctrlKey && !e.metaKey && !e.altKey && (e.key === 'b' || e.key === 'B')) {
        e.preventDefault();
        this._toggleSkeletonXray();
        return;
      }

      if (!inInput && !e.ctrlKey && !e.metaKey && !e.altKey && (e.key === 'x' || e.key === 'X')) {
        e.preventDefault();
        this._toggleMeshXrayGhost();
        return;
      }

      if (e.key === 'Escape') {
        if (this.popoverOpen) {
          this._setPopoverOpen(false);
          return;
        }
        if (inInput && this.searchQuery) {
          this.elSearch.value = '';
          this.searchQuery = '';
          this.btnSearchClear.classList.remove('visible');
          this._applyFilterAndRender();
        } else {
          const res = this.viewer.clearIsolate();
          this._applyIsolateUI(res);
        }
      }
    });

    window.addEventListener('pagehide', () => {
      this._disposeActiveShowcase();
    });
  }

  _applyLightingPreset(key) {
    this.lightingPreset = key;
    this.viewer.setLightingPreset(key);
    this.btnLightCycle.textContent = LIGHTING_SHORT_LABELS[key] || key;
    for (const [k, b] of this._lightButtons) {
      b.classList.toggle('active', k === key);
    }
  }

  _togglePause() {
    this.toggleState.paused = !this.toggleState.paused;
    this.viewer.setPaused(this.toggleState.paused);
    this.btnPause.classList.toggle('active', this.toggleState.paused);
    this.btnPause.textContent = this.toggleState.paused ? '已暂停 (P)' : '暂停 (P)';
  }

  _setPopoverOpen(open) {
    this.popoverOpen = Boolean(open);
    this.elStudioPopover.hidden = !this.popoverOpen;
    this.btnDockMore.classList.toggle('open', this.popoverOpen);
    this.btnDockMore.setAttribute('aria-expanded', String(this.popoverOpen));
  }

  _toggleSkeletonXray(forceState) {
    this.toggleState.skeleton = typeof forceState === 'boolean' ? forceState : !this.toggleState.skeleton;
    this.viewer.setSkeletonXray(this.toggleState.skeleton);
    this.btnSkeleton?.classList.toggle('active-cyan', this.toggleState.skeleton);
    this.inspector.setRigOverlayState({
      skeletonXray: this.toggleState.skeleton,
      meshXrayGhost: this.toggleState.xray,
    });
    this._updateDockMoreBadge();
  }

  _toggleMeshXrayGhost(forceState) {
    this.toggleState.xray = typeof forceState === 'boolean' ? forceState : !this.toggleState.xray;
    this.viewer.setMeshXrayGhost(this.toggleState.xray);
    this.btnXray?.classList.toggle('active-cyan', this.toggleState.xray);
    this.inspector.setRigOverlayState({
      skeletonXray: this.toggleState.skeleton,
      meshXrayGhost: this.toggleState.xray,
    });
    this._updateDockMoreBadge();
  }

  _updateDockMoreBadge() {
    const activeCount =
      (this.toggleState.wireframe ? 1 : 0) +
      (this.toggleState.bbox ? 1 : 0) +
      (this.toggleState.axes ? 1 : 0) +
      (this.toggleState.human ? 1 : 0) +
      (this.toggleState.skeleton ? 1 : 0) +
      (this.toggleState.xray ? 1 : 0);
    if (activeCount > 0) {
      this.elDockMoreBadge.textContent = String(activeCount);
      this.elDockMoreBadge.hidden = false;
    } else {
      this.elDockMoreBadge.hidden = true;
    }
  }

  _applyIsolateUI(res) {
    const active = Boolean(res && res.isolatedUuid);
    this.inspector.setIsolateState(active ? res.isolatedUuid : null);
    this.elVpIsolateBanner.classList.toggle('visible', active);
    if (active) {
      this.elVpIsolateName.textContent = `孤立：${res.name}`;
    }
  }

  _disposeActiveShowcase() {
    if (this._showcaseRafId) {
      cancelAnimationFrame(this._showcaseRafId);
      this._showcaseRafId = 0;
    }
    const actor = this._activeShowcase;
    this._activeShowcase = null;
    this._activeShowcaseCtx = null;

    if (actor && typeof actor.dispose === 'function') {
      try {
        actor.dispose();
      } catch (err) {
        console.warn('[gallery-host] Showcase dispose failed:', err);
      }
    }

    this.elDockActionsSlot.replaceChildren();
    this.elDockActionsSlot.style.display = 'none';
    this.elShowcaseOverlay.replaceChildren();
    this.elShowcaseOverlay.hidden = true;
  }

  _renderShowcaseActions(actor, ctx) {
    if (!actor || typeof actor.getActions !== 'function') {
      if (this.elDockActionsSlot.childElementCount > 0) {
        this.elDockActionsSlot.style.display = 'contents';
      } else {
        this.elDockActionsSlot.style.display = 'none';
      }
      return;
    }

    const actions = actor.getActions(ctx);
    if (!Array.isArray(actions) || actions.length === 0) {
      if (this.elDockActionsSlot.childElementCount > 0) {
        this.elDockActionsSlot.style.display = 'contents';
      } else {
        this.elDockActionsSlot.style.display = 'none';
      }
      return;
    }

    this.elDockActionsSlot.replaceChildren();
    this.elDockActionsSlot.style.display = 'contents';

    for (const action of actions) {
      if (!action || !action.label) continue;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = `tb-btn${action.active ? ' active' : ''}`;
      btn.textContent = action.label;
      if (action.id) btn.dataset.showcaseAction = action.id;
      if (action.title) btn.title = action.title;
      btn.addEventListener('click', () => {
        if (typeof action.onClick === 'function') {
          action.onClick(ctx);
        } else if (action.modeId && typeof actor.enterMode === 'function') {
          actor.enterMode(action.modeId, ctx);
        }
        if (this._activeShowcase === actor) {
          this._renderShowcaseActions(actor, ctx);
        }
      });
      this.elDockActionsSlot.appendChild(btn);
    }
  }

  _startShowcaseUpdateLoop(actor, ctx) {
    if (!actor || typeof actor.update !== 'function') return;
    this._showcaseLastTs = performance.now();
    const tick = (now) => {
      if (this._activeShowcase !== actor) return;
      const dt = Math.min(0.1, Math.max(0, (now - this._showcaseLastTs) / 1000));
      this._showcaseLastTs = now;
      if (!this.viewer.isPaused()) {
        try {
          actor.update(dt, ctx);
        } catch (err) {
          console.warn('[gallery-host] Showcase update failed:', err);
        }
      }
      this._showcaseRafId = requestAnimationFrame(tick);
    };
    this._showcaseRafId = requestAnimationFrame(tick);
  }

  async _init() {
    this._setLoading(true, '正在读取资产注册表…');
    try {
      this.registry = await fetchRegistry('./assets/registry.json', {
        fallbackManifestUrl: './assets/manifest.json',
      });
      this.categories = this.registry.categories || [];
      this.categoryMap = new Map(this.categories.map((c) => [c.id, c]));
      this.allAssets = this.registry.assets || [];
      this.assetMap = this.registry.byId;

      const totalBytes = this.allAssets.reduce((sum, a) => sum + getAssetBytes(a), 0);
      this.elTotalCount.textContent = `${this.allAssets.length} 份原子 3D 资产`;
      this.elTotalSize.textContent = `${(totalBytes / (1024 * 1024)).toFixed(2)} MB`;

      this._renderCategoryPills();
      this._applyFilterAndRender();

      const deepId = getDeepLinkAssetId();
      const initialAsset = (deepId && this.assetMap.get(deepId)) || this.allAssets[0];
      if (initialAsset) {
        await this.selectAsset(initialAsset.id, { scrollIntoView: true });
      } else {
        this._setLoading(false);
      }
    } catch (err) {
      this._setLoading(true, `注册表加载失败：${err.message}`);
    }
  }

  _renderCategoryPills() {
    this.elCategoryPills.innerHTML = '';

    const items = [
      { id: 'all', label: `全部 (${this.allAssets.length})` },
      ...this.categories.map((cat) => {
        const count = this.allAssets.filter((a) => a.category === cat.id).length;
        return { id: cat.id, label: `${cat.name} (${count})` };
      }),
    ];

    for (const item of items) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = `cat-pill${this.activeCategory === item.id ? ' active' : ''}`;
      btn.dataset.catId = item.id;
      btn.textContent = item.label;
      btn.addEventListener('click', () => {
        this.activeCategory = item.id;
        for (const el of this.elCategoryPills.querySelectorAll('.cat-pill')) {
          el.classList.toggle('active', el.dataset.catId === item.id);
        }
        this._applyFilterAndRender();
      });
      this.elCategoryPills.appendChild(btn);
    }
  }

  _matchesSearch(asset, q) {
    if (!q) return true;
    const lower = q.toLowerCase();
    if ((asset.name || '').toLowerCase().includes(lower)) return true;
    if ((asset.id || '').toLowerCase().includes(lower)) return true;
    if ((asset.subcategory || '').toLowerCase().includes(lower)) return true;
    if ((SUBCATEGORY_LABELS[asset.subcategory] || '').toLowerCase().includes(lower)) return true;
    if ((asset.description || '').toLowerCase().includes(lower)) return true;
    if (Array.isArray(asset.tags) && asset.tags.some((t) => String(t).toLowerCase().includes(lower))) {
      return true;
    }
    return false;
  }

  _applyFilterAndRender() {
    const q = this.searchQuery;
    const ordered = [];
    const seen = new Set();

    for (const cat of this.categories) {
      if (this.activeCategory !== 'all' && cat.id !== this.activeCategory) continue;
      for (const sub of cat.subcategories || []) {
        for (const asset of this.allAssets) {
          if (asset.category === cat.id && asset.subcategory === sub && this._matchesSearch(asset, q)) {
            ordered.push(asset);
            seen.add(asset.id);
          }
        }
      }
      for (const asset of this.allAssets) {
        if (!seen.has(asset.id) && asset.category === cat.id && this._matchesSearch(asset, q)) {
          ordered.push(asset);
          seen.add(asset.id);
        }
      }
    }

    if (this.activeCategory === 'all') {
      for (const asset of this.allAssets) {
        if (!seen.has(asset.id) && this._matchesSearch(asset, q)) {
          ordered.push(asset);
          seen.add(asset.id);
        }
      }
    }

    this.filteredAssets = ordered;
    this.elCatalogCount.textContent = `显示 ${ordered.length} / ${this.allAssets.length}`;
    this._renderCatalogList();
  }

  _renderCatalogList() {
    this.elCatalogList.innerHTML = '';

    if (this.filteredAssets.length === 0) {
      const empty = document.createElement('div');
      empty.className = 'catalog-empty';
      empty.textContent = '未匹配到符合条件的 3D 资产，请尝试调整关键词或分类筛选。';
      this.elCatalogList.appendChild(empty);
      return;
    }

    const groups = new Map();
    for (const asset of this.filteredAssets) {
      const subKey = asset.subcategory || 'default';
      const key = `${asset.category}.${subKey}`;
      if (!groups.has(key)) {
        const cat = this.categoryMap.get(asset.category);
        const subName = SUBCATEGORY_LABELS[asset.subcategory] || asset.subcategory || '其他';
        groups.set(key, {
          title: this.activeCategory === 'all' && cat ? `${cat.name} / ${subName}` : subName,
          assets: [],
        });
      }
      groups.get(key).assets.push(asset);
    }

    for (const group of groups.values()) {
      const sec = document.createElement('div');
      sec.className = 'subcat-group';

      const head = document.createElement('div');
      head.className = 'subcat-header';
      head.innerHTML = `<span>${group.title}</span><span class="subcat-count">${group.assets.length}</span>`;
      sec.appendChild(head);

      for (const asset of group.assets) {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = `asset-item${asset.id === this.selectedAssetId ? ' active' : ''}`;
        btn.dataset.assetId = asset.id;

        const playtestBadge = isAssetPlayable(asset)
          ? '<span class="mini-badge mini-badge-playtest">试玩</span>'
          : '';

        btn.innerHTML = `
          <div class="asset-item-top">
            <span class="asset-item-name" title="${asset.name}">${asset.name}</span>
            <div class="asset-item-badges">
              ${playtestBadge}
              <span class="mini-badge mini-badge-tris" title="三角面数"><fs-icon name="triangle-mesh" size="13"></fs-icon><span>${formatCompactTris(getAssetTriangles(asset))}</span></span>
              <span class="mini-badge">${formatCompactSize(getAssetBytes(asset))}</span>
            </div>
          </div>
          <div class="asset-item-id">${asset.id}</div>
        `;

        btn.addEventListener('click', () => {
          this.selectAsset(asset.id);
        });
        sec.appendChild(btn);
      }

      this.elCatalogList.appendChild(sec);
    }
  }

  _stepSelection(delta) {
    if (this.filteredAssets.length === 0) return;
    const curIdx = this.filteredAssets.findIndex((a) => a.id === this.selectedAssetId);
    let nextIdx = curIdx === -1 ? 0 : curIdx + delta;
    if (nextIdx < 0) nextIdx = this.filteredAssets.length - 1;
    if (nextIdx >= this.filteredAssets.length) nextIdx = 0;
    this.selectAsset(this.filteredAssets[nextIdx].id, { scrollIntoView: true });
  }

  _setLoading(visible, text = '') {
    this.elVpLoading.classList.toggle('visible', visible);
    if (text) this.elVpLoadingText.textContent = text;
  }

  async selectAsset(assetId, options = {}) {
    const asset = this.assetMap.get(assetId);
    if (!asset) return;

    const token = ++this._selectToken;
    this._disposeActiveShowcase();
    this.selectedAssetId = asset.id;
    syncDeepLink(asset.id);

    for (const el of this.elCatalogList.querySelectorAll('.asset-item')) {
      const isActive = el.dataset.assetId === asset.id;
      el.classList.toggle('active', isActive);
      if (isActive && options.scrollIntoView) {
        el.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
      }
    }

    const cat = this.categoryMap.get(asset.category);
    const catName = cat ? cat.name : asset.category;
    const subName = SUBCATEGORY_LABELS[asset.subcategory] || asset.subcategory || '通用';
    const bytes = getAssetBytes(asset);

    this.elVpAssetName.textContent = asset.name;
    this.elVpAssetId.textContent = `${asset.id} · ${formatCompactSize(bytes)}`;
    this.elVpIsolateBanner.classList.remove('visible');

    const playable = isAssetPlayable(asset);
    this.btnEnterPlaytest.hidden = !playable;
    if (playable) {
      this.btnEnterPlaytest.href = playtestUrl(asset);
    }

    this.inspector.setAssetMeta(asset, catName, subName);
    if (this.inspector.elPlaytestLink) {
      this.inspector.elPlaytestLink.hidden = !playable;
      if (playable) {
        this.inspector.elPlaytestLink.href = playtestUrl(asset);
      }
    }

    this._setLoading(true, `正在加载 ${asset.name} (${formatCompactSize(bytes)})…`);

    // Start dynamic showcase actor import early so module-level FX/codecs register before composition/load
    const showcaseEntry = asset.entries?.showcase || null;
    const actorPromise = showcaseEntry
      ? loadActorModule(new URL(showcaseEntry, document.baseURI).href, {
          baseUrl: document.baseURI,
          fallback: null,
          instantiateArgs: [asset],
        })
      : null;

    // If deep-linking straight into a composition part, await showcase registration first
    const hasPartDeepLink = Boolean(new URL(window.location.href).searchParams.get('part'));
    let actor = null;
    if (actorPromise && hasPartDeepLink) {
      actor = await actorPromise;
      if (token !== this._selectToken) return;
    }

    this.composition.setAsset(asset);

    try {
      if (actorPromise && !actor) {
        actor = await actorPromise;
        if (token !== this._selectToken) return;
      }

      const ctx = {
        viewer: this.viewer,
        stageEl: this.elStage,
        viewportEl: this.elViewport,
        overlayEl: this.elShowcaseOverlay,
        asset,
        dockActionsSlot: this.elDockActionsSlot,
        onToast: message => { if (token === this._selectToken) this._showToast(message); },
        beforePreviewChange: () => {
          if (token !== this._selectToken) return;
          if (this.viewer._isolatedUuid) this._applyIsolateUI(this.viewer.clearIsolate());
          this.viewer.selectNode(null);
          refreshModelMaterialSlots(this.viewer._currentModel);
        },
        showPreview: gltf => {
          if (token !== this._selectToken) return;
          const audit = this.viewer.showLoadedAsset(gltf,asset.render || asset.presentation);
          this.inspector.setLiveAudit(audit,asset);
        },
        refreshPreview: () => {
          if (token !== this._selectToken) return;
          const audit = this.viewer.refreshLiveAudit();
          if (audit) {
            const selectedClip = this.inspector.elAnimSelect.value;
            const speed = this.inspector.elAnimSpeed.value;
            this.inspector.setLiveAudit(audit,asset);
            this.inspector.elAnimSelect.value = selectedClip;
            this.inspector.elAnimSpeed.value = speed;
            this.inspector.elAnimSpeedVal.textContent = Number(speed).toFixed(1) + 'x';
          }
        },
        setPlaytestOutfit: outfit => {
          if (token !== this._selectToken) return;
          this.btnEnterPlaytest.href = playtestUrl(asset,outfit);
          if (this.inspector.elPlaytestLink) this.inspector.elPlaytestLink.href = this.btnEnterPlaytest.href;
        },
        onStatus: (text) => {
          if (token === this._selectToken && typeof text === 'string' && text) {
            this.elVpScaleBadge.textContent = text;
          }
        },
        onExitMode: () => {
          if (token === this._selectToken && this._activeShowcase === actor) {
            actor?.exitMode?.(ctx);
            this._renderShowcaseActions(actor, ctx);
          }
        },
      };

      if (actor && typeof actor.prepare === 'function') {
        await actor.prepare(ctx);
        if (token !== this._selectToken) return;
      }

      const rawGlbUrl = asset.glb || asset.url;
      const cacheBytes = getAssetBytes(asset);
      const cacheTris = getAssetTriangles(asset);
      const cacheVer = cacheBytes > 0 ? `${cacheBytes}-${cacheTris || 0}` : '';
      const glbUrl = cacheVer && rawGlbUrl && !rawGlbUrl.includes('?') ? `${rawGlbUrl}?v=${cacheVer}` : rawGlbUrl;
      const presentation = asset.render || asset.presentation || {};
      const audit = await this.viewer.loadAsset(glbUrl, presentation);
      if (!audit || token !== this._selectToken) return;

      // Optional decoupled external animation library hot-mount for rigged characters
      const rigId = asset.rigId
        || asset.capabilities?.character?.rigId
        || (asset.capabilities?.mode === 'humanoid_clips' && asset.stats?.joints === 87 ? 'humanoid-87' : null);
      if (rigId && this.viewer._currentModel) {
        try {
          const ext = await loadRigAnimations({
            rigId,
            gltfLoader: this.viewer.loader,
            registryUrl: './animations/registry.json',
            targetRoot: this.viewer._currentModel,
          });
          if (token !== this._selectToken) return;
          if (ext && ext.loadedCount > 0) {
            const merged = mergeAnimationClips(this.viewer._clips || [], ext.clips, ext.metaByName);
            audit.animations = this.viewer.replaceAnimations(merged.clips, merged.clipMeta);
          }
        } catch (err) {
          console.warn(`[GalleryHost] External anim library fallback (${rigId}):`, err);
        }
      }

      this.inspector.setLiveAudit(audit, asset, { hasShowcase: Boolean(actor) });

      if (actor && typeof actor.mount === 'function') {
        this._activeShowcase = actor;
        this._activeShowcaseCtx = ctx;
        await actor.mount(ctx);
        if (token !== this._selectToken) {
          actor.dispose?.();
          return;
        }
        this._renderShowcaseActions(actor, ctx);
        this._startShowcaseUpdateLoop(actor, ctx);
      }

      this._setLoading(false);
    } catch (err) {
      if (token === this._selectToken) {
        this._setLoading(true, `模型加载失败：${err.message}`);
      }
    }
  }
}

new AssetGalleryHost();
