import { setMaterialInspector } from './material_inspector.js';

function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 KB';
  if (bytes >= 1024 * 1024) {
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  }
  return `${(bytes / 1024).toFixed(1)} KB`;
}

function formatInt(n) {
  if (!Number.isFinite(n)) return '--';
  return Math.round(n).toLocaleString('en-US');
}

function formatVec3(arr, digits = 3) {
  return arr.map((v) => Number(v).toFixed(digits)).join(', ');
}

async function copyText(text, btn) {
  if (!text) return;
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    document.execCommand('copy');
    ta.remove();
  }
  const orig = btn.textContent;
  btn.textContent = '已复制';
  btn.classList.add('copied');
  window.setTimeout(() => {
    btn.textContent = orig;
    btn.classList.remove('copied');
  }, 1100);
}

export class InspectorPanel {
  constructor(callbacks = {}) {
    this.callbacks = callbacks;

    this.materialPanel = document.getElementById('material-inspector');
    this.elName = document.getElementById('insp-name');
    this.elCatBadge = document.getElementById('insp-cat-badge');
    this.elPlaytestLink = document.getElementById('insp-playtest-link');
    this.elId = document.getElementById('insp-id');
    this.btnCopyId = document.getElementById('btn-copy-id');
    this.elUrl = document.getElementById('insp-url');
    this.btnCopyUrl = document.getElementById('btn-copy-url');
    this.elDesc = document.getElementById('insp-desc');
    this.elTags = document.getElementById('insp-tags');
    this.elPipeline = document.getElementById('insp-pipeline');

    this.elStatSize = document.getElementById('stat-size');
    this.elStatTris = document.getElementById('stat-tris');
    this.elStatVerts = document.getElementById('stat-verts');
    this.elStatMeshes = document.getElementById('stat-meshes');
    this.elStatMats = document.getElementById('stat-mats');
    this.elStatTexs = document.getElementById('stat-texs');
    this.elStatBBox = document.getElementById('stat-bbox');
    this.elStatMinYVal = document.getElementById('stat-miny-val');
    this.elStatMinYBadge = document.getElementById('stat-miny-badge');

    this.btnClearIsolate = document.getElementById('btn-clear-isolate');
    this.elNodeTreeCount = document.getElementById('node-tree-count');
    this.elNodeTransformBox = document.getElementById('node-transform-box');
    this.elNodeTransformTitle = document.getElementById('node-transform-title');
    this.elNodeTransformDetail = document.getElementById('node-transform-detail');
    this.elNodeTreeList = document.getElementById('node-tree-list');

    this.elAnimCountBadge = document.getElementById('anim-count-badge');
    this.elAnimStatusBadge = document.getElementById('anim-status-badge');
    this.elAnimControls = document.getElementById('anim-controls');
    this.elAnimSelect = document.getElementById('anim-select');
    this.btnAnimPlay = document.getElementById('btn-anim-play');
    this.elAnimTime = document.getElementById('anim-time');
    this.elAnimSpeed = document.getElementById('anim-speed');
    this.elAnimSpeedVal = document.getElementById('anim-speed-val');

    this._currentId = '';
    this._currentUrl = '';
    this._selectedUuid = null;
    this._isolatedUuid = null;

    this._bindEvents();
  }

  _bindEvents() {
    this.btnCopyId.addEventListener('click', () => copyText(this._currentId, this.btnCopyId));
    this.btnCopyUrl.addEventListener('click', () => copyText(this._currentUrl, this.btnCopyUrl));

    this.btnClearIsolate.addEventListener('click', () => {
      if (this.callbacks.onClearIsolate) this.callbacks.onClearIsolate();
    });

    this.elAnimSelect.addEventListener('change', () => {
      const idx = Number(this.elAnimSelect.value);
      if (this.callbacks.onAnimSelect) this.callbacks.onAnimSelect(idx);
    });

    this.btnAnimPlay.addEventListener('click', () => {
      if (this.callbacks.onAnimTogglePlay) this.callbacks.onAnimTogglePlay();
    });

    this.elAnimSpeed.addEventListener('input', () => {
      const spd = Number(this.elAnimSpeed.value);
      this.elAnimSpeedVal.textContent = `${spd.toFixed(1)}x`;
      if (this.callbacks.onAnimSpeed) this.callbacks.onAnimSpeed(spd);
    });
  }

  setAssetMeta(asset, categoryLabel, subcategoryLabel) {
    setMaterialInspector(this.materialPanel, null);
    this._currentId = asset.id || '';
    this._currentUrl = asset.url || '';

    this.elName.textContent = asset.name || asset.id;
    this.elCatBadge.textContent = `${categoryLabel} · ${subcategoryLabel}`;
    if (this.elPlaytestLink) {
      const hasCaps = Boolean(asset.capabilities);
      this.elPlaytestLink.hidden = !hasCaps;
      if (hasCaps) {
        this.elPlaytestLink.href = `./playtest.html?asset=${encodeURIComponent(asset.id)}`;
      }
    }
    this.elId.textContent = this._currentId;
    this.elId.title = this._currentId;
    this.elUrl.textContent = this._currentUrl;
    this.elUrl.title = this._currentUrl;
    this.elDesc.textContent = asset.description || '暂无资产描述。';
    if (asset.sourceUrl && /^https?:\/\//i.test(asset.sourceUrl)) {
      const source = document.createElement('a');
      source.href = asset.sourceUrl;
      source.target = '_blank';
      source.rel = 'noopener noreferrer';
      source.textContent = '模型来源';
      this.elDesc.append(' ', source);
    }

    this.elTags.innerHTML = '';
    const tags = Array.isArray(asset.tags) ? asset.tags : [];
    for (const tag of tags) {
      const span = document.createElement('span');
      span.className = 'tag-pill';
      span.textContent = `#${tag}`;
      this.elTags.appendChild(span);
    }

    this.elPipeline.textContent = asset.pipeline
      ? `管线脚本：${asset.pipeline}`
      : '管线脚本：内置资产 / 手工装配';

    this.elStatSize.textContent = formatBytes(asset.bytes);
    this.elStatTris.textContent = '解析中…';
    this.elStatVerts.textContent = '--';
    this.elStatMeshes.textContent = '--';
    this.elStatMats.textContent = '--';
    this.elStatTexs.textContent = '--';
    this.elStatBBox.textContent = '--';
    this.elStatMinYVal.textContent = '--';
    this.elStatMinYBadge.textContent = '--';
    this.elStatMinYBadge.className = 'ground-badge ok';

    this.setSelectedNode(null);
    this.setIsolateState(null);
  }

  setLiveAudit(audit, manifestAsset) {
    this.elStatSize.textContent = formatBytes(manifestAsset.bytes);
    setMaterialInspector(this.materialPanel, audit, () => {
      if (this._selectedUuid) this.callbacks.onNodeSelect?.(null);
    });
    this.elStatTris.textContent = formatInt(audit.triangles);
    this.elStatVerts.textContent = formatInt(audit.vertices);
    this.elStatMeshes.textContent = formatInt(audit.meshes);
    this.elStatMats.textContent = formatInt(audit.materials);
    this.elStatTexs.textContent = formatInt(audit.textures);

    const { w, h, d, minY } = audit.bbox;
    this.elStatBBox.textContent = `${w.toFixed(2)} × ${h.toFixed(2)} × ${d.toFixed(2)} m`;

    const sign = minY >= 0 ? '+' : '';
    this.elStatMinYVal.textContent = `${sign}${minY.toFixed(3)} m`;
    const grounded = Math.abs(minY) < 0.05;
    this.elStatMinYBadge.textContent = grounded ? '贴地对齐' : '偏移检查';
    this.elStatMinYBadge.className = `ground-badge ${grounded ? 'ok' : 'warn'}`;

    this.setNodeTree(audit.nodes, manifestAsset.requiredNodes || []);
    this.setAnimations(audit.animations || []);
  }

  setNodeTree(nodes, requiredNodes = []) {
    const reqSet = new Set(requiredNodes);
    this.elNodeTreeCount.textContent = `${nodes.length} 节点`;
    this.elNodeTreeList.innerHTML = '';

    if (nodes.length === 0) {
      const empty = document.createElement('div');
      empty.className = 'catalog-empty';
      empty.textContent = '无可检视的场景节点';
      this.elNodeTreeList.appendChild(empty);
      return;
    }

    for (const node of nodes) {
      const row = document.createElement('div');
      row.className = 'node-row';
      row.dataset.uuid = node.uuid;

      const left = document.createElement('div');
      left.className = 'node-row-left';
      left.style.paddingLeft = `${Math.min(node.depth, 6) * 10}px`;

      const dot = document.createElement('span');
      const isReq = reqSet.has(node.name);
      dot.className = `node-type-dot${node.isMesh ? ' mesh' : ''}${isReq ? ' required' : ''}`;
      dot.title = isReq ? '契约必需节点 (requiredNode)' : node.type;

      const nameEl = document.createElement('span');
      nameEl.className = 'node-name';
      nameEl.textContent = node.name;
      nameEl.title = `${node.name} [${node.type}]`;

      left.appendChild(dot);
      left.appendChild(nameEl);

      const right = document.createElement('div');
      right.className = 'node-row-right';

      if (node.isMesh) {
        const trisEl = document.createElement('span');
        trisEl.className = 'node-tris';
        const iconEl = document.createElement('fs-icon');
        iconEl.setAttribute('name', 'triangle-mesh');
        iconEl.setAttribute('size', '12');
        const valEl = document.createElement('span');
        valEl.textContent = node.triangles >= 1000 ? `${(node.triangles / 1000).toFixed(1)}k` : String(node.triangles);
        trisEl.append(iconEl, valEl);
        right.appendChild(trisEl);
      }

      const isoBtn = document.createElement('button');
      isoBtn.type = 'button';
      isoBtn.className = 'node-iso-btn';
      isoBtn.dataset.uuid = node.uuid;
      isoBtn.textContent = '孤立';
      isoBtn.title = '孤立显示该节点子树（再次点击恢复）';
      isoBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        if (this.callbacks.onNodeIsolate) this.callbacks.onNodeIsolate(node.uuid);
      });
      right.appendChild(isoBtn);

      row.appendChild(left);
      row.appendChild(right);

      row.addEventListener('click', () => {
        if (this.callbacks.onNodeSelect) this.callbacks.onNodeSelect(node.uuid);
      });
      row.addEventListener('dblclick', () => {
        if (this.callbacks.onNodeIsolate) this.callbacks.onNodeIsolate(node.uuid);
      });

      this.elNodeTreeList.appendChild(row);
    }
  }

  setSelectedNode(nodeInfo) {
    this._selectedUuid = nodeInfo ? nodeInfo.uuid : null;

    for (const row of this.elNodeTreeList.querySelectorAll('.node-row')) {
      row.classList.toggle('selected', row.dataset.uuid === this._selectedUuid);
    }

    if (!nodeInfo) {
      this.elNodeTransformBox.classList.remove('visible');
      return;
    }

    this.elNodeTransformTitle.textContent = `${nodeInfo.name} · ${nodeInfo.type}`;
    this.elNodeTransformDetail.innerHTML =
      `POS (${formatVec3(nodeInfo.position, 2)})<br>` +
      `ROT (${formatVec3(nodeInfo.rotationDeg, 1)}°)<br>` +
      `SCL (${formatVec3(nodeInfo.scale, 2)})`;
    this.elNodeTransformBox.classList.add('visible');
  }

  setIsolateState(isolatedUuid) {
    this._isolatedUuid = isolatedUuid || null;
    this.btnClearIsolate.classList.toggle('visible', Boolean(this._isolatedUuid));

    for (const btn of this.elNodeTreeList.querySelectorAll('.node-iso-btn')) {
      const active = btn.dataset.uuid === this._isolatedUuid;
      btn.classList.toggle('active', active);
      btn.textContent = active ? '已孤立' : '孤立';
    }
  }

  setAnimations(clips) {
    this.elAnimCountBadge.textContent = `${clips.length} Clips`;
    this.elAnimSelect.innerHTML = '';

    if (!clips || clips.length === 0) {
      this.elAnimStatusBadge.textContent = '静态 / 刚体分段模型（待接入骨骼蒙皮动画）';
      this.elAnimStatusBadge.classList.remove('has-clips');
      this.elAnimControls.classList.remove('visible');
      return;
    }

    const externalCount = clips.filter((c) => c && c.source === 'external').length;
    this.elAnimStatusBadge.textContent = externalCount > 0
      ? `检测到 ${clips.length} 段骨骼动画（含 ${externalCount} 段独立动画库热挂载）`
      : `检测到 ${clips.length} 段内嵌动画，已自动循环播放`;
    this.elAnimStatusBadge.classList.add('has-clips');
    this.elAnimControls.classList.add('visible');

    for (const clip of clips) {
      const opt = document.createElement('option');
      opt.value = String(clip.index);
      const extTag = clip.source === 'external' ? ' [动画库]' : '';
      opt.textContent = `${clip.name}${extTag} (${clip.duration.toFixed(2)}s)`;
      this.elAnimSelect.appendChild(opt);
    }

    this.btnAnimPlay.textContent = '暂停';
    this.elAnimSpeed.value = '1.0';
    this.elAnimSpeedVal.textContent = '1.0x';
    this.elAnimTime.textContent = `0.00s / ${clips[0].duration.toFixed(2)}s`;
  }

  updateAnimationTime(current, duration, isPlaying) {
    this.btnAnimPlay.textContent = isPlaying ? '暂停' : '播放';
    this.elAnimTime.textContent = `${current.toFixed(2)}s / ${duration.toFixed(2)}s`;
  }
}
