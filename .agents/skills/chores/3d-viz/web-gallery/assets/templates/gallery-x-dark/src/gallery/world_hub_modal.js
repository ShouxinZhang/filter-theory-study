/**
 * Viz3D World Hub Modal — Three-Tier World & Sandbox Launcher
 * Shared across `gallery.html` and `playtest.html`.
 * 100% X-Dark `--fs-*` token driven, zero hardcoded colors, zero concrete asset hardcoding.
 */

const DEFAULT_TIER_META = Object.freeze([
  {
    id: 'open-world',
    label: '旗舰大世界',
    description: '平方公里级开放世界，支持昼夜气象、水体建筑碰撞与携带任意资产进场演练',
  },
  {
    id: 'cinematic',
    label: '动画布景与专题沙盘',
    description: '电影级沙盒战役、合成旅大阵与多尺度物理地貌实验室',
  },
  {
    id: 'demo',
    label: '测试 Demo 与历史归档',
    description: '轻量化射击靶场、跑酷棋盘、实验室空舞台与历史归档入口',
  },
]);

const VALID_TIERS = new Set(['open-world', 'cinematic', 'demo']);

/**
 * Determine whether a world registry entry is a dynamically mountable `IWorldMount` module.
 * @param {Object|null|undefined} entry
 * @returns {boolean}
 */
export function isMountableWorldEntry(entry) {
  return Boolean(entry && typeof entry.module === 'string' && entry.module.trim().length > 0);
}

function inferEntryType(raw) {
  if (raw?.entryType === 'world' || raw?.entryType === 'scene' || raw?.entryType === 'link') {
    return raw.entryType;
  }
  if (isMountableWorldEntry(raw)) return 'world';
  if (typeof raw?.assetId === 'string' && raw.assetId.trim().length > 0) return 'scene';
  return 'link';
}

function inferTier(raw, entryType) {
  if (typeof raw?.tier === 'string' && VALID_TIERS.has(raw.tier)) {
    return raw.tier;
  }
  if (entryType === 'scene') return 'cinematic';
  const badge = String(raw?.badge || '');
  const id = String(raw?.id || '').toLowerCase();
  if (badge.includes('大世界') || id.includes('campus') || id.includes('estate')) {
    return 'open-world';
  }
  return 'demo';
}

function resolveLaunchUrl(raw, entryType) {
  if (typeof raw?.launchUrl === 'string' && raw.launchUrl.trim().length > 0) {
    return raw.launchUrl.trim();
  }
  if (entryType === 'world' && raw?.id) {
    return `./playtest.html?world=${encodeURIComponent(raw.id)}`;
  }
  if (typeof raw?.assetId === 'string' && raw.assetId.trim().length > 0) {
    return `./playtest.html?asset=${encodeURIComponent(raw.assetId.trim())}`;
  }
  return './playtest.html';
}

function resolveGalleryUrl(raw) {
  if (typeof raw?.galleryUrl === 'string' && raw.galleryUrl.trim().length > 0) {
    return raw.galleryUrl.trim();
  }
  if (typeof raw?.assetId === 'string' && raw.assetId.trim().length > 0) {
    return `./gallery.html?asset=${encodeURIComponent(raw.assetId.trim())}`;
  }
  return null;
}

/**
 * Normalize v1.0 or v2.0 `worlds/registry.json` into three ordered tiers without crashing.
 * @param {Object|null|undefined} raw
 */
export function normalizeWorldsData(raw) {
  const src = raw && typeof raw === 'object' ? raw : {};
  const list = Array.isArray(src.worlds)
    ? src.worlds
    : (src.worlds && typeof src.worlds === 'object' ? Object.values(src.worlds) : []);

  const tierMap = new Map();
  const rawTiers = Array.isArray(src.tiers) ? src.tiers : [];
  for (const meta of DEFAULT_TIER_META) {
    tierMap.set(meta.id, { ...meta, entries: [] });
  }
  for (const t of rawTiers) {
    if (!t || !VALID_TIERS.has(t.id)) continue;
    const prev = tierMap.get(t.id);
    tierMap.set(t.id, {
      id: t.id,
      label: t.label || prev.label,
      description: t.description || prev.description,
      entries: prev.entries,
    });
  }

  const entries = [];
  for (let i = 0; i < list.length; i++) {
    const item = list[i];
    if (!item || !item.id) continue;
    const entryType = inferEntryType(item);
    const tier = inferTier(item, entryType);
    const tierObj = tierMap.get(tier) || tierMap.get('demo');
    const normalized = {
      ...item,
      entryType,
      tier,
      tierLabel: item.tierLabel || tierObj.label,
      scaleBadge: item.scaleBadge || item.badge || '',
      capabilities: Array.isArray(item.capabilities) ? item.capabilities.filter(Boolean) : [],
      launchUrl: resolveLaunchUrl(item, entryType),
      galleryUrl: resolveGalleryUrl(item),
    };
    entries.push(normalized);
    tierObj.entries.push(normalized);
  }

  return {
    schema: src.schema || 'viz3d.worlds-registry/1.0',
    total: entries.length,
    entries,
    tiers: [
      tierMap.get('open-world'),
      tierMap.get('cinematic'),
      tierMap.get('demo'),
    ],
  };
}

function truncateLabel(text, maxChars = 12) {
  const s = String(text || '').trim();
  if (s.length <= maxChars) return s;
  return `${s.slice(0, maxChars - 1)}…`;
}

function createIcon(name, size = 14) {
  const icon = document.createElement('fs-icon');
  icon.setAttribute('name', name);
  icon.setAttribute('size', String(size));
  return icon;
}

function buildCarryAssetUrl(worldId, assetId) {
  const params = new URLSearchParams({
    world: worldId,
    asset: assetId,
  });
  return `./playtest.html?${params.toString()}`;
}

/**
 * Create a lazy-loaded, X-Dark three-tier World Hub modal dialog.
 *
 * @param {{
 *   worldsUrl?: string,
 *   getSelectedAsset?: () => (Object|null),
 *   currentWorldId?: string|null,
 *   getCurrentWorldId?: (() => (string|null))|null,
 *   onSelectWorld?: ((entry: Object) => (void|Promise<void>))|null
 * }} [options]
 */
export function createWorldHubModal({
  worldsUrl = './worlds/registry.json',
  getSelectedAsset = () => null,
  currentWorldId = null,
  getCurrentWorldId = null,
  onSelectWorld = null,
} = {}) {
  let dialogEl = null;
  let bodyEl = null;
  let countEl = null;
  let cachedData = null;
  let loadPromise = null;
  let activeWorldOverride = null;

  function resolveActiveWorldId() {
    if (activeWorldOverride !== null) return activeWorldOverride;
    if (typeof getCurrentWorldId === 'function') {
      const dynamicId = getCurrentWorldId();
      if (dynamicId) return dynamicId;
    }
    return currentWorldId || null;
  }

  function resolveSelectedAsset() {
    if (typeof getSelectedAsset !== 'function') return null;
    try {
      const asset = getSelectedAsset();
      if (asset && typeof asset.id === 'string' && asset.id.trim().length > 0) {
        return asset;
      }
    } catch {
      // Ignore caller lookup errors
    }
    return null;
  }

  function ensureDialog() {
    if (dialogEl) return dialogEl;

    const dialog = document.createElement('dialog');
    dialog.className = 'wh-dialog';
    dialog.setAttribute('aria-labelledby', 'wh-modal-heading');

    const shell = document.createElement('div');
    shell.className = 'wh-shell';

    const header = document.createElement('header');
    header.className = 'wh-header';

    const titleWrap = document.createElement('div');
    titleWrap.className = 'wh-header-title';

    const headingRow = document.createElement('div');
    headingRow.className = 'wh-heading-row';

    const iconWrap = document.createElement('span');
    iconWrap.className = 'wh-brand-mark';
    iconWrap.setAttribute('aria-hidden', 'true');
    iconWrap.appendChild(createIcon('globe', 18));

    const h2 = document.createElement('h2');
    h2.id = 'wh-modal-heading';
    h2.textContent = '世界大厅';

    const countBadge = document.createElement('span');
    countBadge.className = 'wh-count-badge';
    countBadge.textContent = '加载中…';

    headingRow.append(iconWrap, h2, countBadge);

    const sub = document.createElement('p');
    sub.className = 'wh-header-sub';
    sub.textContent = '在旗舰大世界、动画布景沙盘与轻量化测试 Demo 之间一键切换';

    titleWrap.append(headingRow, sub);

    const closeBtn = document.createElement('button');
    closeBtn.type = 'button';
    closeBtn.className = 'fs-icon-btn fs-icon-btn--round';
    closeBtn.setAttribute('data-fs-tooltip', '关闭世界大厅 (Esc)');
    closeBtn.setAttribute('data-fs-tooltip-pos', 'left');
    closeBtn.setAttribute('aria-label', '关闭世界大厅');
    closeBtn.appendChild(createIcon('close', 18));
    closeBtn.addEventListener('click', () => close());

    header.append(titleWrap, closeBtn);

    const body = document.createElement('div');
    body.className = 'wh-body';

    shell.append(header, body);
    dialog.appendChild(shell);

    // Click on backdrop (outside .wh-shell) closes dialog cleanly
    dialog.addEventListener('click', (e) => {
      if (e.target === dialog) {
        close();
      }
    });

    document.body.appendChild(dialog);
    dialogEl = dialog;
    bodyEl = body;
    countEl = countBadge;
    return dialogEl;
  }

  async function fetchRegistryOnce({ force = false } = {}) {
    if (!force && cachedData) return cachedData;
    if (!force && loadPromise) return loadPromise;

    loadPromise = (async () => {
      const res = await fetch(worldsUrl, { cache: 'no-cache' });
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }
      const json = await res.json();
      cachedData = normalizeWorldsData(json);
      return cachedData;
    })();

    try {
      return await loadPromise;
    } finally {
      loadPromise = null;
    }
  }

  function handleActivateEntry(entry) {
    if (!entry) return;
    // Guardrail: `scene` and `link` entries always navigate via launchUrl; never pass to IWorldMount loader
    if (entry.entryType === 'scene' || entry.entryType === 'link' || !isMountableWorldEntry(entry)) {
      close();
      window.location.href = entry.launchUrl;
      return;
    }

    if (typeof onSelectWorld === 'function') {
      close();
      onSelectWorld(entry);
      return;
    }

    close();
    window.location.href = entry.launchUrl;
  }

  function renderLoadingState() {
    bodyEl.replaceChildren();
    const wrap = document.createElement('div');
    wrap.className = 'wh-state';
    const spinner = document.createElement('div');
    spinner.className = 'wh-spinner';
    const text = document.createElement('p');
    text.textContent = '正在加载世界注册表…';
    wrap.append(spinner, text);
    bodyEl.appendChild(wrap);
  }

  function renderErrorState(message) {
    bodyEl.replaceChildren();
    const wrap = document.createElement('div');
    wrap.className = 'wh-state';

    const title = document.createElement('p');
    title.className = 'wh-state-title';
    title.textContent = `无法读取世界列表（${message || '网络或路径错误'}）`;

    const actions = document.createElement('div');
    actions.className = 'wh-state-actions';

    const retryBtn = document.createElement('button');
    retryBtn.type = 'button';
    retryBtn.className = 'wh-btn wh-btn--accent';
    retryBtn.append(createIcon('refresh', 14), document.createTextNode('重新加载'));
    retryBtn.addEventListener('click', () => {
      open({ forceReload: true });
    });

    const fallbackLink = document.createElement('a');
    fallbackLink.className = 'wh-btn';
    fallbackLink.href = './playtest.html';
    fallbackLink.append(createIcon('play', 14), document.createTextNode('直接进入试玩场'));

    actions.append(retryBtn, fallbackLink);
    wrap.append(title, actions);
    bodyEl.appendChild(wrap);
  }

  function renderSectionHeader(tierMeta) {
    const head = document.createElement('div');
    head.className = 'wh-section-head';

    const left = document.createElement('div');
    left.className = 'wh-section-title-group';

    const h3 = document.createElement('h3');
    h3.className = 'wh-section-title';
    h3.textContent = tierMeta.label;

    const count = document.createElement('span');
    count.className = 'wh-section-count';
    count.textContent = String(tierMeta.entries.length);

    left.append(h3, count);

    const desc = document.createElement('span');
    desc.className = 'wh-section-desc';
    desc.textContent = tierMeta.description || '';

    head.append(left, desc);
    return head;
  }

  function renderHeroCard(entry, activeWorldId, selectedAsset) {
    const isCurrent = Boolean(activeWorldId && entry.id === activeWorldId);
    const card = document.createElement('article');
    card.className = `wh-hero-card${isCurrent ? ' is-current' : ''}`;

    const top = document.createElement('div');
    top.className = 'wh-card-top';

    const badgeGroup = document.createElement('div');
    badgeGroup.className = 'wh-badge-row';

    const tierTag = document.createElement('span');
    tierTag.className = 'wh-pill wh-pill--accent';
    tierTag.textContent = entry.tierLabel || '旗舰大世界';
    badgeGroup.appendChild(tierTag);

    if (entry.scaleBadge) {
      const scaleTag = document.createElement('span');
      scaleTag.className = 'wh-pill wh-pill--mono';
      scaleTag.textContent = entry.scaleBadge;
      badgeGroup.appendChild(scaleTag);
    }

    if (isCurrent) {
      const curTag = document.createElement('span');
      curTag.className = 'wh-pill wh-pill--current';
      curTag.append(createIcon('check', 11), document.createTextNode('当前所在'));
      badgeGroup.appendChild(curTag);
    }

    top.appendChild(badgeGroup);

    const name = document.createElement('h4');
    name.className = 'wh-hero-name';
    name.textContent = entry.name || entry.id;

    const desc = document.createElement('p');
    desc.className = 'wh-hero-desc';
    desc.textContent = entry.description || '开放世界三维实景沙盒';
    if (entry.description) desc.title = entry.description;

    const caps = document.createElement('div');
    caps.className = 'wh-caps';
    for (const cap of entry.capabilities.slice(0, 6)) {
      const chip = document.createElement('span');
      chip.className = 'wh-cap-chip';
      chip.textContent = cap;
      caps.appendChild(chip);
    }

    const actions = document.createElement('div');
    actions.className = 'wh-card-actions';

    const enterBtn = document.createElement('button');
    enterBtn.type = 'button';
    enterBtn.className = isCurrent ? 'wh-btn' : 'wh-btn wh-btn--primary';
    enterBtn.append(
      createIcon(isCurrent ? 'check' : 'play', 14),
      document.createTextNode(isCurrent ? '留在此世界' : '进入大世界')
    );
    enterBtn.addEventListener('click', () => {
      if (isCurrent) {
        close();
        return;
      }
      handleActivateEntry(entry);
    });
    actions.appendChild(enterBtn);

    const canCarryAsset = Boolean(
      selectedAsset
      && selectedAsset.id
      && selectedAsset.category !== 'scenes'
      && typeof onSelectWorld !== 'function'
    );
    if (canCarryAsset) {
      const carryLink = document.createElement('a');
      carryLink.className = 'wh-btn wh-btn--accent';
      carryLink.href = buildCarryAssetUrl(entry.id, selectedAsset.id);
      const shortAsset = truncateLabel(selectedAsset.name || selectedAsset.id, 10);
      carryLink.title = `携带当前图鉴资产「${selectedAsset.name || selectedAsset.id}」进入「${entry.name || entry.id}」`;
      carryLink.append(
        createIcon('compass', 14),
        document.createTextNode(`携带「${shortAsset}」进场`)
      );
      actions.appendChild(carryLink);
    }

    card.append(top, name, desc);
    if (caps.childElementCount > 0) card.appendChild(caps);
    card.appendChild(actions);
    return card;
  }

  function renderSceneCard(entry, activeWorldId) {
    const isCurrent = Boolean(activeWorldId && entry.id === activeWorldId);
    const card = document.createElement('article');
    card.className = `wh-scene-card${isCurrent ? ' is-current' : ''}`;

    const top = document.createElement('div');
    top.className = 'wh-card-top';

    const name = document.createElement('h4');
    name.className = 'wh-scene-name';
    name.textContent = entry.name || entry.id;
    name.title = entry.name || entry.id;

    const metaRow = document.createElement('div');
    metaRow.className = 'wh-badge-row';

    if (entry.scaleBadge) {
      const scaleTag = document.createElement('span');
      scaleTag.className = 'wh-pill wh-pill--mono';
      scaleTag.textContent = entry.scaleBadge;
      metaRow.appendChild(scaleTag);
    }

    if (isCurrent) {
      const curTag = document.createElement('span');
      curTag.className = 'wh-pill wh-pill--current';
      curTag.textContent = '当前所在';
      metaRow.appendChild(curTag);
    }

    top.append(name, metaRow);

    const desc = document.createElement('p');
    desc.className = 'wh-scene-desc';
    desc.textContent = entry.description || '专题三维实景沙盘';
    if (entry.description) desc.title = entry.description;

    const actions = document.createElement('div');
    actions.className = 'wh-scene-actions';

    const launchBtn = document.createElement('button');
    launchBtn.type = 'button';
    launchBtn.className = isCurrent ? 'wh-btn wh-btn--sm' : 'wh-btn wh-btn--sm wh-btn--accent';
    launchBtn.append(
      createIcon(isCurrent ? 'check' : 'play', 13),
      document.createTextNode(isCurrent ? '当前沙盘' : '进入实景')
    );
    launchBtn.addEventListener('click', () => {
      if (isCurrent) {
        close();
        return;
      }
      handleActivateEntry(entry);
    });
    actions.appendChild(launchBtn);

    if (entry.galleryUrl) {
      const previewLink = document.createElement('a');
      previewLink.className = 'wh-link-subtle';
      previewLink.href = entry.galleryUrl;
      previewLink.title = `在 3D 资产图鉴中检视「${entry.name || entry.id}」`;
      previewLink.append(createIcon('cube-3d', 12), document.createTextNode('图鉴预览'));
      actions.appendChild(previewLink);
    }

    card.append(top, desc, actions);
    return card;
  }

  function renderDemoPill(entry, activeWorldId) {
    const isCurrent = Boolean(activeWorldId && entry.id === activeWorldId);
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = `wh-demo-pill${isCurrent ? ' is-current' : ''}${entry.entryType === 'link' ? ' is-link' : ''}`;
    if (entry.description) btn.title = entry.description;

    const nameEl = document.createElement('span');
    nameEl.className = 'wh-demo-name';
    nameEl.textContent = entry.name || entry.id;
    btn.appendChild(nameEl);

    if (entry.scaleBadge) {
      const badgeEl = document.createElement('span');
      badgeEl.className = 'wh-demo-meta';
      badgeEl.textContent = entry.scaleBadge;
      btn.appendChild(badgeEl);
    }

    if (entry.entryType === 'link') {
      btn.appendChild(createIcon('external-link', 12));
    } else if (isCurrent) {
      btn.appendChild(createIcon('check', 12));
    }

    btn.addEventListener('click', () => {
      if (isCurrent) {
        close();
        return;
      }
      handleActivateEntry(entry);
    });
    return btn;
  }

  function renderContent(data) {
    bodyEl.replaceChildren();
    countEl.textContent = `${data.total} 处空间`;

    const activeWorldId = resolveActiveWorldId();
    const selectedAsset = resolveSelectedAsset();

    if (data.total === 0) {
      const empty = document.createElement('div');
      empty.className = 'wh-state';
      const p = document.createElement('p');
      p.textContent = '当前未在 worlds/registry.json 中发现任何世界条目。';
      empty.appendChild(p);
      bodyEl.appendChild(empty);
      return;
    }

    for (const tierMeta of data.tiers) {
      if (!tierMeta || tierMeta.entries.length === 0) continue;

      const section = document.createElement('section');
      section.className = `wh-section wh-section--${tierMeta.id}`;
      section.appendChild(renderSectionHeader(tierMeta));

      if (tierMeta.id === 'open-world') {
        const grid = document.createElement('div');
        grid.className = 'wh-hero-grid';
        for (const entry of tierMeta.entries) {
          grid.appendChild(renderHeroCard(entry, activeWorldId, selectedAsset));
        }
        section.appendChild(grid);
      } else if (tierMeta.id === 'cinematic') {
        const grid = document.createElement('div');
        grid.className = 'wh-scene-grid';
        for (const entry of tierMeta.entries) {
          grid.appendChild(renderSceneCard(entry, activeWorldId));
        }
        section.appendChild(grid);
      } else {
        const strip = document.createElement('div');
        strip.className = 'wh-demo-strip';
        for (const entry of tierMeta.entries) {
          strip.appendChild(renderDemoPill(entry, activeWorldId));
        }
        section.appendChild(strip);
      }

      bodyEl.appendChild(section);
    }
  }

  async function open({ currentWorldId: worldIdOverride = null, forceReload = false } = {}) {
    activeWorldOverride = worldIdOverride;
    const dialog = ensureDialog();
    if (!dialog.open) {
      dialog.showModal();
    }

    if (!cachedData || forceReload) {
      renderLoadingState();
      try {
        const data = await fetchRegistryOnce({ force: forceReload });
        renderContent(data);
      } catch (err) {
        renderErrorState(err?.message || String(err));
      }
    } else {
      renderContent(cachedData);
    }
  }

  function close() {
    if (dialogEl?.open) {
      dialogEl.close();
    }
  }

  function isOpen() {
    return Boolean(dialogEl?.open);
  }

  function invalidate() {
    cachedData = null;
  }

  function dispose() {
    close();
    dialogEl?.remove();
    dialogEl = null;
    bodyEl = null;
    countEl = null;
  }

  return {
    open,
    close,
    isOpen,
    invalidate,
    dispose,
  };
}
