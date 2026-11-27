import { StudioViewer } from './studio_viewer.js';
import { InspectorPanel } from './inspector_panel.js';

const SUBCATEGORY_LABELS = {
  uav: '无人机与载具',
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

function formatCompactSize(bytes) {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 KB';
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  return `${Math.round(bytes / 1024)} KB`;
}

function formatCompactTris(tris) {
  if (!Number.isFinite(tris)) return '0△';
  if (tris >= 1000) return `${(tris / 1000).toFixed(1)}k△`;
  return `${tris}△`;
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

class AssetGalleryApp {
  constructor() {
    this.elTotalCount = document.getElementById('catalog-total-count');
    this.elTotalSize = document.getElementById('catalog-total-size');
    this.elSearch = document.getElementById('catalog-search');
    this.btnSearchClear = document.getElementById('btn-search-clear');
    this.elCategoryPills = document.getElementById('category-pills');
    this.elCatalogCount = document.getElementById('catalog-count');
    this.elCatalogList = document.getElementById('catalog-list');

    this.elViewport = document.getElementById('studio-viewport');
    this.elVpAssetName = document.getElementById('vp-asset-name');
    this.elVpAssetId = document.getElementById('vp-asset-id');
    this.elVpScaleBadge = document.getElementById('vp-scale-badge');
    this.elVpIsolateBanner = document.getElementById('vp-isolate-banner');
    this.elVpIsolateName = document.getElementById('vp-isolate-name');
    this.btnExitIsolate = document.getElementById('btn-exit-isolate');
    this.elVpLoading = document.getElementById('vp-loading');
    this.elVpLoadingText = document.getElementById('vp-loading-text');

    this.btnLightDay = document.getElementById('btn-light-day');
    this.btnLightStudio = document.getElementById('btn-light-studio');
    this.btnLightNight = document.getElementById('btn-light-night');
    this.btnWireframe = document.getElementById('btn-toggle-wireframe');
    this.btnBBox = document.getElementById('btn-toggle-bbox');
    this.btnAxes = document.getElementById('btn-toggle-axes');
    this.btnHuman = document.getElementById('btn-toggle-human');
    this.btnTurntable = document.getElementById('btn-toggle-turntable');
    this.btnResetView = document.getElementById('btn-reset-view');

    this.manifest = null;
    this.categories = [];
    this.categoryMap = new Map();
    this.allAssets = [];
    this.assetMap = new Map();
    this.filteredAssets = [];

    this.activeCategory = 'all';
    this.searchQuery = '';
    this.selectedAssetId = null;

    this.toggleState = {
      wireframe: false,
      bbox: false,
      axes: false,
      human: false,
      turntable: false,
    };

    this.viewer = new StudioViewer(this.elViewport, {
      onScaleChange: (label) => {
        this.elVpScaleBadge.textContent = label;
      },
      onAnimationTick: (cur, dur, playing) => {
        this.inspector.updateAnimationTime(cur, dur, playing);
      },
    });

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
    });

    this._bindUI();
    this._init();
  }

  _bindUI() {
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

    // 光照预设
    const lightButtons = [
      ['day', this.btnLightDay],
      ['studio', this.btnLightStudio],
      ['night', this.btnLightNight],
    ];
    for (const [key, btn] of lightButtons) {
      btn.addEventListener('click', () => {
        this.viewer.setLightingPreset(key);
        for (const [k, b] of lightButtons) {
          b.classList.toggle('active', k === key);
        }
      });
    }

    // 视图工具开关
    this.btnWireframe.addEventListener('click', () => {
      this.toggleState.wireframe = !this.toggleState.wireframe;
      this.viewer.setWireframe(this.toggleState.wireframe);
      this.btnWireframe.classList.toggle('active', this.toggleState.wireframe);
    });

    this.btnBBox.addEventListener('click', () => {
      this.toggleState.bbox = !this.toggleState.bbox;
      this.viewer.setShowBBox(this.toggleState.bbox);
      this.btnBBox.classList.toggle('active', this.toggleState.bbox);
    });

    this.btnAxes.addEventListener('click', () => {
      this.toggleState.axes = !this.toggleState.axes;
      this.viewer.setShowAxes(this.toggleState.axes);
      this.btnAxes.classList.toggle('active', this.toggleState.axes);
    });

    this.btnHuman.addEventListener('click', () => {
      this.toggleState.human = !this.toggleState.human;
      this.viewer.setShowHuman(this.toggleState.human);
      this.btnHuman.classList.toggle('active-cyan', this.toggleState.human);
    });

    this.btnTurntable.addEventListener('click', () => {
      this.toggleState.turntable = !this.toggleState.turntable;
      this.viewer.setTurntable(this.toggleState.turntable);
      this.btnTurntable.classList.toggle('active', this.toggleState.turntable);
    });

    this.btnResetView.addEventListener('click', () => {
      this.viewer.resetView();
    });

    // 键盘快捷键：↑ / ↓ 切换资产，R 复位视角，Esc 退出孤立
    window.addEventListener('keydown', (e) => {
      const tag = document.activeElement ? document.activeElement.tagName : '';
      const inInput = tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT';

      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        if (tag === 'SELECT') return;
        e.preventDefault();
        this._stepSelection(e.key === 'ArrowDown' ? 1 : -1);
        return;
      }

      if (!inInput && (e.key === 'r' || e.key === 'R')) {
        e.preventDefault();
        this.viewer.resetView();
        return;
      }

      if (e.key === 'Escape') {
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
  }

  _applyIsolateUI(res) {
    const active = Boolean(res && res.isolatedUuid);
    this.inspector.setIsolateState(active ? res.isolatedUuid : null);
    this.elVpIsolateBanner.classList.toggle('visible', active);
    if (active) {
      this.elVpIsolateName.textContent = `孤立：${res.name}`;
    }
  }

  async _init() {
    this._setLoading(true, '正在读取 assets/manifest.json…');
    try {
      const resp = await fetch('./assets/manifest.json', { cache: 'no-cache' });
      if (!resp.ok) {
        throw new Error(`HTTP ${resp.status}`);
      }
      this.manifest = await resp.json();
      this.categories = Array.isArray(this.manifest.categories) ? this.manifest.categories : [];
      this.categoryMap = new Map(this.categories.map((c) => [c.id, c]));
      this.allAssets = Object.values(this.manifest.assets || {});
      this.assetMap = new Map(this.allAssets.map((a) => [a.id, a]));

      const totalBytes = this.allAssets.reduce((sum, a) => sum + (a.bytes || 0), 0);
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
      this._setLoading(true, `清单加载失败：${err.message}`);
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

    // 按 manifest.categories 与 subcategories 的权威顺序组织
    for (const cat of this.categories) {
      if (this.activeCategory !== 'all' && cat.id !== this.activeCategory) continue;
      for (const sub of cat.subcategories || []) {
        for (const asset of this.allAssets) {
          if (asset.category === cat.id && asset.subcategory === sub && this._matchesSearch(asset, q)) {
            ordered.push(asset);
          }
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

    // 按 category + subcategory 分组
    const groups = new Map();
    for (const asset of this.filteredAssets) {
      const key = `${asset.category}.${asset.subcategory}`;
      if (!groups.has(key)) {
        const cat = this.categoryMap.get(asset.category);
        const subName = SUBCATEGORY_LABELS[asset.subcategory] || asset.subcategory;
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

        btn.innerHTML = `
          <div class="asset-item-top">
            <span class="asset-item-name" title="${asset.name}">${asset.name}</span>
            <div class="asset-item-badges">
              <span class="mini-badge">${formatCompactTris(asset.triangles)}</span>
              <span class="mini-badge">${formatCompactSize(asset.bytes)}</span>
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

    this.selectedAssetId = asset.id;
    syncDeepLink(asset.id);

    // 更新目录高亮
    for (const el of this.elCatalogList.querySelectorAll('.asset-item')) {
      const isActive = el.dataset.assetId === asset.id;
      el.classList.toggle('active', isActive);
      if (isActive && options.scrollIntoView) {
        el.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
      }
    }

    const cat = this.categoryMap.get(asset.category);
    const catName = cat ? cat.name : asset.category;
    const subName = SUBCATEGORY_LABELS[asset.subcategory] || asset.subcategory;

    this.elVpAssetName.textContent = asset.name;
    this.elVpAssetId.textContent = `${asset.id} · ${formatCompactSize(asset.bytes)}`;
    this.elVpIsolateBanner.classList.remove('visible');

    this.inspector.setAssetMeta(asset, catName, subName);
    this._setLoading(true, `正在加载 ${asset.name} (${formatCompactSize(asset.bytes)})…`);

    try {
      const audit = await this.viewer.loadAsset(asset.url);
      if (!audit) return; // 已被后续快速切换取消
      this.inspector.setLiveAudit(audit, asset);
      this._setLoading(false);
    } catch (err) {
      this._setLoading(true, `模型加载失败：${err.message}`);
    }
  }
}

new AssetGalleryApp();
