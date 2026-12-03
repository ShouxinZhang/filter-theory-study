import { CompositionGraph, listPreviewFx, runPreviewFx } from '@viz3d/kit-composition';
import { StudioViewer } from './studio_viewer.js';

function createFsIcon(name, size, className = '') {
  const icon = document.createElement('fs-icon');
  icon.setAttribute('name', name);
  icon.setAttribute('size', String(size));
  if (className) icon.className = className;
  return icon;
}

function button(label, action, partId) {
  const item = document.createElement('button');
  item.type = 'button';
  item.textContent = label;
  if (partId) item.dataset.partId = partId;
  item.addEventListener('click', action);
  return item;
}

function replacePartLink(id) {
  const url = new URL(location.href);
  if (id) url.searchParams.set('part', id);
  else url.searchParams.delete('part');
  history.replaceState(history.state, '', url);
}

function resolveCompositionUrl(entry) {
  const raw = entry?.entries?.composition || entry?.composition || null;
  if (!raw || typeof raw !== 'string') return null;
  if (raw.startsWith('../')) {
    return new URL(raw, new URL('./assets/manifest.json', document.baseURI));
  }
  return new URL(raw, document.baseURI);
}

export class CompositionPanel {
  constructor(loader) {
    this.loader = loader;
    this.dialog = document.querySelector('#composition-dialog');
    this.openButton = document.querySelector('#btn-composition');
    for (const key of ['asset', 'trail', 'search', 'list-label', 'children', 'title', 'id', 'stage', 'summary',
                       'status', 'reset', 'locations', 'parents', 'uses', 'use-count', 'more', 'views', 'modes', 'model-mode', 'graph-mode']) {
      this[key] = this.dialog.querySelector('#composition-' + key);
    }
    this.openButton.addEventListener('click', () => this.open());
    this.dialog.querySelector('#composition-close').addEventListener('click', () => this.dialog.close());
    this.dialog.addEventListener('close', () => {
      if (!this.dialog.open) this.release();
    });
    this.dialog.addEventListener('keydown', (e) => e.stopPropagation());
    this.search.addEventListener('input', () => this.renderList());
    this['model-mode'].addEventListener('click', () => this.changeMode('model'));
    this['graph-mode'].addEventListener('click', () => this.changeMode('graph'));
    this.reset.addEventListener('click', () => this.viewer?.resetView());
    this.more.addEventListener('click', () => this.appendLocations());
    this.locations.addEventListener('toggle', () => {
      if (this.locations.open && !this.uses.childElementCount) this.appendLocations();
    });
    this.revision = 0;
    this.stopPreviewFx = null;
  }

  setAsset(entry) {
    if (this.dialog.open) {
      this.dialog.close();
      this.release();
    }
    this.entry = entry;
    this.graph = null;
    const compUrl = resolveCompositionUrl(entry);
    this.openButton.hidden = !compUrl;
    const url = new URL(location.href);
    const id = url.searchParams.get('part');
    if (id && compUrl && url.searchParams.get('asset') === entry.id) this.open(id);
    else if (id) replacePartLink(null);
  }

  release() {
    this.revision++;
    this.abort?.abort();
    this.clearViews();
    this.stopPreviewFx?.();
    this.stopPreviewFx = null;
    this.viewer?.dispose();
    this.viewer = null;
    this.previewId = null;
    replacePartLink(null);
  }

  async open(id) {
    this.dialog.showModal();
    this.asset.textContent = this.entry.name;
    this.search.disabled = true;
    this.search.value = '';
    this.locations.open = false;
    this.trail.replaceChildren();
    this.children.replaceChildren();
    this.title.textContent = '';
    this.id.textContent = '';
    this.summary.replaceChildren();
    this.locations.hidden = true;
    this.views.hidden = true;
    this.modes.hidden = true;
    this.reset.hidden = true;
    this.stage.dataset.state = 'loading';
    this.status.textContent = '正在读取部件清单…';
    this['list-label'].textContent = '直接组成';
    const rev = ++this.revision;
    try {
      if (!this.graph) {
        this.graphURL = resolveCompositionUrl(this.entry);
        if (!this.graphURL) throw new Error('该资产未声明部件清单');
        this.abort = new AbortController();
        const response = await fetch(this.graphURL, { signal: this.abort.signal });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const data = await response.json();
        if (rev !== this.revision) return;
        this.graph = new CompositionGraph(data);
      }
      this.search.disabled = false;
      const exists = id && this.graph.nodes.has(id);
      this.select(exists ? id : this.graph.root);
      if (id && !exists) this['list-label'].textContent = '部件链接已失效 · 直接组成';
    } catch (error) {
      if (this.revision === rev) {
        this.stage.dataset.state = 'error';
        this.status.textContent = `部件清单读取失败：${error.message}`;
      }
    }
  }

  select(id, path = this.graph.paths(id).next().value) {
    this.part = this.graph.nodes.get(id);
    this.path = path;
    replacePartLink(id);
    this.search.value = '';
    this.title.textContent = this.part.label;
    this.id.textContent = id;
    this.dialog.dataset.partId = id;
    this.renderTrail();
    this.renderList();
    this.renderLocations();
    this.changeMode(this.part.preview && (id !== this.graph.root || !this.part.children?.length) ? 'model' : 'graph');
  }

  changeMode(mode) {
    this.mode = mode;
    this.modes.hidden = !this.part.preview || !this.part.children?.length;
    for (const key of ['model', 'graph']) {
      const control = this[key + '-mode'];
      control.classList.toggle('active', key === mode);
      control.setAttribute('aria-pressed', String(key === mode));
    }
    this.renderPreview();
  }

  renderTrail() {
    this.trail.replaceChildren();
    const origin = this.graph.nodes.get(this.graph.root);
    this.trail.append(button(origin.label, () => this.select(origin.id, []), origin.id));
    this.path.forEach((edge, i) => {
      this.trail.append(
        createFsIcon('chevron-right', 13, 'comp-trail-sep'),
        button(
          edge.label || this.graph.nodes.get(edge.ref).label,
          () => this.select(edge.ref, this.path.slice(0, i + 1)),
          edge.ref
        )
      );
    });
    this.trail.lastElementChild.setAttribute('aria-current', 'page');
  }

  edgeButton(edge, withImage = false) {
    const node = this.graph.nodes.get(edge.ref);
    const label = edge.label || node.label;
    const item = button(label, () => this.select(node.id, [...this.path, edge]), node.id);
    item.dataset.slot = edge.slot;
    if (label !== node.label) {
      const detail = document.createElement('small');
      detail.textContent = node.label;
      item.append(detail);
    }
    if (withImage && node.thumbnail) {
      const img = new Image();
      img.alt = '';
      img.loading = 'lazy';
      img.src = new URL(node.thumbnail, this.graphURL);
      item.prepend(img);
    }
    return item;
  }

  renderList() {
    if (!this.part || !this.graph) return;
    this.children.replaceChildren();
    const query = this.search.value.trim();
    if (query) {
      const hits = this.graph.search(query);
      this['list-label'].textContent = `搜索结果（${hits.length}）`;
      for (const node of hits) this.children.append(button(node.label, () => this.select(node.id), node.id));
      return;
    }
    const edges = this.part.children || [];
    this['list-label'].textContent = edges.length ? `直接组成（${edges.length}）` : '所在装配';
    if (edges.length) {
      for (const edge of edges) this.children.append(this.edgeButton(edge, true));
    } else {
      for (const parent of new Set(this.graph.parents.get(this.part.id).map((usage) => usage.parent))) {
        this.children.append(button(this.graph.nodes.get(parent).label, () => this.select(parent), parent));
      }
    }
  }

  renderLocations() {
    const id = this.part.id;
    this.locations.hidden = id === this.graph.root;
    this.uses.replaceChildren();
    this.parents.replaceChildren();
    this.usageIterator = this.graph.paths(id);
    const count = this.graph.counts.get(id);
    this['use-count'].textContent = `使用位置（${count}）`;
    const labels = [...new Set(this.graph.parents.get(id).map(({ parent }) => this.graph.nodes.get(parent).label))];
    this.parents.textContent = labels.length ? '直接使用者 · ' + labels.join('、') : '';
    this.more.hidden = true;
    if (this.locations.open && !this.locations.hidden) this.appendLocations();
  }

  appendLocations() {
    if (!this.usageIterator || this.locations.hidden) return;
    for (let i = 0; i < 24; i++) {
      const next = this.usageIterator.next();
      if (next.done) break;
      const path = next.value;
      const labels = path.map((edge) => edge.label || this.graph.nodes.get(edge.ref).label);
      const item = document.createElement('li');
      const useBtn = button('', () => this.select(this.part.id, path));
      labels.forEach((lbl, idx) => {
        if (idx > 0) useBtn.append(createFsIcon('chevron-right', 12, 'comp-use-sep'));
        const span = document.createElement('span');
        span.textContent = lbl;
        useBtn.append(span);
      });
      item.append(useBtn);
      this.uses.append(item);
    }
    this.more.hidden = BigInt(this.uses.childElementCount) >= this.graph.counts.get(this.part.id);
  }

  _collectPreviewFxKeys(preview) {
    const keys = new Set();
    const add = (val) => {
      if (typeof val === 'string' && val.trim()) keys.add(val.trim());
      else if (Array.isArray(val)) val.forEach(add);
    };
    add(this.part?.previewFx);
    add(preview?.fx);
    add(this.entry?.previewFx);
    add(this.part?.id);
    add(preview?.node);
    add(this.entry?.id);

    const modelRoot = this.viewer?._currentModel;
    if (modelRoot && typeof modelRoot.getObjectByName === 'function') {
      for (const fxType of listPreviewFx()) {
        if (modelRoot.getObjectByName(fxType)) {
          keys.add(fxType);
        }
      }
    }
    return [...keys];
  }

  clearViews() {
    this.stopViewFx?.();
    this.stopViewFx = null;
    this.views.replaceChildren();
    this.views.hidden = true;
  }

  renderViews(preview) {
    const variants = preview.views || [];
    if (variants.length < 2) return;
    const select = (index) => {
      this.stopViewFx?.();
      const variant = variants[index];
      this.stopViewFx = runPreviewFx(variant.fx, this.viewer, {
        entry: this.entry, part: this.part, preview,
      });
      controls.forEach((control, i) => {
        control.classList.toggle('active', i === index);
        control.setAttribute('aria-pressed', String(i === index));
      });
    };
    const controls = variants.map((variant, index) => {
      const control = button(variant.label, () => select(index));
      control.className = 'tb-btn';
      return control;
    });
    this.views.append(...controls);
    this.views.hidden = false;
    select(0);
  }

  renderInspection(audit) {
    const viewer = this.viewer;
    const toggle = (label, apply) => {
      const control = button(label, () => set(control.getAttribute('aria-pressed') !== 'true'));
      control.className = 'tb-btn';
      const set = (enabled) => {
        apply(enabled);
        control.classList.toggle('active', enabled);
        control.setAttribute('aria-pressed', String(enabled));
      };
      set(false);
      this.views.append(control);
      return control;
    };
    this.views.setAttribute('aria-label', '部件显示与预览效果');
    this.views.style.flexWrap = 'wrap';
    toggle('线框', (enabled) => viewer.setWireframe(enabled));
    const skeleton = toggle('骨骼透视', (enabled) => viewer.setSkeletonXray(enabled));
    const { boneCount, mechJointCount, socketCount } = audit.rigStats;
    if (!boneCount && !mechJointCount && !socketCount) {
      skeleton.disabled = true;
      skeleton.title = '当前部件没有骨骼或机械关节';
    }
    if (audit.animations.length) {
      toggle('暂停动画', (paused) => viewer.setPaused(paused));
    }
    this.views.hidden = false;
  }

  async renderPreview() {
    const { id, preview, children = [] } = this.part;
    const selection = id + '/' + this.mode;
    if (this.previewId === selection) return;
    this.previewId = selection;
    const rev = ++this.revision;
    this.clearViews();
    this.stopPreviewFx?.();
    this.stopPreviewFx = null;
    this.viewer?.clearAsset();
    this.stage.hidden = this.mode === 'graph';
    this.reset.hidden = true;
    this.summary.replaceChildren();
    this.status.textContent = '';
    if (this.mode === 'graph') {
      this.stage.dataset.state = 'assembly';
      const graph = document.createElement('div');
      graph.className = 'comp-diagram';
      const parent = document.createElement('strong');
      parent.textContent = this.part.label;
      graph.append(parent);
      const branches = document.createElement('div');
      branches.className = 'comp-branches';
      for (const edge of children) branches.append(this.edgeButton(edge, true));
      graph.append(branches);
      this.summary.append(graph);
      return;
    }
    this.stage.dataset.state = 'loading';
    this.status.textContent = '正在加载独立模型…';
    try {
      if (!this.viewer) {
        this.viewer = new StudioViewer(this.stage);
        this.viewer.loader = this.loader;
      }
      const url = new URL(preview.file, this.graphURL);
      const assetURL = new URL(this.entry.glb || this.entry.url || '', document.baseURI);
      if (!url.search && url.origin === assetURL.origin && url.pathname === assetURL.pathname) url.search = assetURL.search;
      const presentation = { camera: { azimuth: -38, elevation: 20, distanceFactor: 1.12 } };
      const audit = await this.viewer.loadAsset(url.href, presentation, preview);
      if (!audit || this.revision !== rev) return;
      const fxKeys = this._collectPreviewFxKeys(preview);
      if (fxKeys.length > 0) {
        this.stopPreviewFx = runPreviewFx(fxKeys, this.viewer, {
          entry: this.entry,
          part: this.part,
          preview,
        });
      }
      this.renderViews(preview);
      this.renderInspection(audit);
      this.stage.dataset.state = 'ready';
      this.status.textContent = '';
      this.reset.hidden = false;
    } catch (error) {
      if (this.revision === rev) {
        this.previewId = null;
        this.stage.dataset.state = 'error';
        this.status.textContent = `模型载入失败：${error.message}`;
      }
    }
  }
}
