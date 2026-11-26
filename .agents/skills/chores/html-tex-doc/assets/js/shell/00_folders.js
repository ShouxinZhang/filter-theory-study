/* 多论文侧边栏多级虚拟文件夹树状态模型、递归渲染与 localStorage/服务端双向持久化 */
(() => {
  "use strict";
  const { escHtml, ico } = window.HTD;
  const KEY_FOLDERS = "htd:shell:folders", KEY_ORDER = "htd:shell:order";
  const SVG_DOC = ico('<path d="M4 2.2h5.4L12.5 5.3v8.5H4z"/><path d="M9.2 2.2v3.3h3.3"/>', 13);
  const SVG_FLDR = ico('<path d="M2 4.5a1 1 0 0 1 1-1h3l1.4 1.5H13a1 1 0 0 1 1 1v6a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1z"/>', 13);
  const SVG_CHEV = ico('<path d="M6 4.5 10 8l-4 3.5"/>', 11);
  const SVG_SUB = ico('<path d="M8 3.5v9M3.5 8h9"/>', 12);
  const SVG_EDIT = ico('<path d="M11.3 2.7 13.3 4.7 5.5 12.5 3 13l.5-2.5z"/>', 12);
  const SVG_DEL = ico('<path d="M4.5 4.5l7 7M11.5 4.5l-7 7"/>', 12);

  const getLS = (k) => { try { return localStorage.getItem(k); } catch { return null; } };
  const setLS = (k, v) => { try { localStorage.setItem(k, v); } catch {} };
  const getJSON = (k, fb) => { try { return JSON.parse(getLS(k) || "null") ?? fb; } catch { return fb; } };

  let state = { folders: [], root: [] }, idSeq = 0, remoteTimer = null;
  const byFid = (fid) => state.folders.find((x) => x.id === fid) || null;

  function normalizeState(raw) {
    if (!raw || !Array.isArray(raw.folders) || !Array.isArray(raw.root)) return null;
    const seenIds = new Set();
    const folders = raw.folders.map((f) => {
      let id = String((f && f.id) || `f_${++idSeq}`);
      while (seenIds.has(id)) id = `f_${++idSeq}`;
      seenIds.add(id);
      return {
        id, name: String((f && f.name) || "未命名文件夹"),
        parentId: f && f.parentId ? String(f.parentId) : null,
        open: f ? f.open !== false : true,
        items: f && Array.isArray(f.items) ? f.items.map(String) : [],
      };
    });
    const map = new Map(folders.map((f) => [f.id, f]));
    for (const f of folders) if (f.parentId && (!map.has(f.parentId) || f.parentId === f.id)) f.parentId = null;
    for (const f of folders) {
      if (!f.parentId) continue;
      const visited = new Set([f.id]);
      let cur = f;
      while (cur && cur.parentId) {
        if (visited.has(cur.parentId)) { cur.parentId = null; break; }
        visited.add(cur.parentId);
        cur = map.get(cur.parentId) || null;
      }
    }
    return { folders, root: raw.root.map(String) };
  }

  function loadRaw() {
    const norm = normalizeState(getJSON(KEY_FOLDERS, null));
    if (norm) { state = norm; return; }
    const oldOrder = getJSON(KEY_ORDER, []);
    state = { folders: [], root: Array.isArray(oldOrder) ? oldOrder.map(String) : [] };
  }

  function scheduleRemoteSave() {
    if (typeof fetch !== "function" || typeof setTimeout !== "function") return;
    if (remoteTimer !== null) clearTimeout(remoteTimer);
    remoteTimer = setTimeout(() => {
      remoteTimer = null;
      const url = typeof window.HTD.api === "function" ? window.HTD.api("__shell/folders") : "/__shell/folders";
      try {
        fetch(url, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(state) }).catch(() => {});
      } catch {}
    }, 150);
  }

  function save(pushRemote = true) {
    setLS(KEY_FOLDERS, JSON.stringify(state));
    setLS(KEY_ORDER, JSON.stringify([...state.root, ...state.folders.flatMap((f) => f.items)]));
    if (pushRemote) scheduleRemoteSave();
  }

  function importState(raw) {
    const norm = normalizeState(raw);
    if (!norm) return false;
    state = norm; save(false); return true;
  }

  function sync(rawPapers) {
    loadRaw();
    const before = JSON.stringify(state);
    const valid = new Set(rawPapers.map((p) => p.id)), seen = new Set();
    const clean = (arr) => arr.filter((id) => valid.has(id) && !seen.has(id) && (seen.add(id), true));
    state.root = clean(state.root);
    for (const f of state.folders) f.items = clean(f.items);
    for (const p of rawPapers) if (!seen.has(p.id)) { seen.add(p.id); state.root.push(p.id); }
    save(JSON.stringify(state) !== before);
    return state;
  }

  function removePaperFromAll(pid) {
    const rIdx = state.root.indexOf(pid);
    if (rIdx >= 0) state.root.splice(rIdx, 1);
    for (const f of state.folders) { const i = f.items.indexOf(pid); if (i >= 0) f.items.splice(i, 1); }
  }

  function isDescendant(ancestorId, targetId) {
    if (!ancestorId || !targetId || ancestorId === targetId) return false;
    const seen = new Set([targetId]);
    let cur = byFid(targetId);
    while (cur && cur.parentId) {
      if (cur.parentId === ancestorId) return true;
      if (seen.has(cur.parentId)) return false;
      seen.add(cur.parentId);
      cur = byFid(cur.parentId);
    }
    return false;
  }

  function create(name, parentId = null) {
    const cleanName = String(name || "").trim();
    if (!cleanName) return null;
    const pf = parentId ? byFid(String(parentId)) : null;
    const f = { id: `f_${Date.now().toString(36)}_${++idSeq}`, name: cleanName, parentId: pf ? pf.id : null, open: true, items: [] };
    if (pf) { pf.open = true; state.folders.push(f); } else state.folders.unshift(f);
    save(); return f;
  }

  function rename(fid, newName) {
    const cleanName = String(newName || "").trim(), f = byFid(fid);
    if (!f || !cleanName) return false;
    f.name = cleanName; save(); return true;
  }

  function remove(fid) {
    const idx = state.folders.findIndex((x) => x.id === fid);
    if (idx < 0) return false;
    const [f] = state.folders.splice(idx, 1);
    const upParentId = f.parentId && byFid(f.parentId) ? f.parentId : null;
    for (const child of state.folders) if (child.parentId === fid) child.parentId = upParentId;
    const targetList = upParentId ? byFid(upParentId).items : state.root;
    for (const pid of f.items) if (!targetList.includes(pid)) targetList.push(pid);
    save(); return true;
  }

  function toggle(fid) {
    const f = byFid(fid);
    if (!f) return false;
    f.open = !f.open; save(); return f.open;
  }

  function movePaperToFolder(pid, fid) {
    const f = byFid(fid);
    if (!f || !pid) return false;
    removePaperFromAll(pid); f.items.push(pid); f.open = true; save(); return true;
  }

  function movePaperBefore(pid, targetId) {
    if (!pid || !targetId || pid === targetId) return false;
    const findLoc = (id) => {
      const r = state.root.indexOf(id);
      if (r >= 0) return { list: state.root, idx: r };
      for (const f of state.folders) { const i = f.items.indexOf(id); if (i >= 0) return { list: f.items, idx: i }; }
      return null;
    };
    if (!findLoc(targetId)) return false;
    removePaperFromAll(pid);
    const loc = findLoc(targetId);
    if (!loc) return false;
    loc.list.splice(loc.idx, 0, pid); save(); return true;
  }

  function movePaperToRoot(pid) {
    if (!pid) return false;
    removePaperFromAll(pid); state.root.push(pid); save(); return true;
  }

  function moveFolderToFolder(fid, targetParentId) {
    if (!fid || !targetParentId || fid === targetParentId) return false;
    const f = byFid(fid), tgt = byFid(targetParentId);
    if (!f || !tgt || isDescendant(fid, targetParentId) || f.parentId === targetParentId) return false;
    f.parentId = targetParentId; tgt.open = true; save(); return true;
  }

  function moveFolderToRoot(fid) {
    const f = byFid(fid);
    if (!f || !f.parentId) return false;
    f.parentId = null; save(); return true;
  }

  function moveFolder(fid, targetFid) {
    if (!fid || !targetFid || fid === targetFid || isDescendant(fid, targetFid)) return false;
    const from = state.folders.findIndex((x) => x.id === fid), to = state.folders.findIndex((x) => x.id === targetFid);
    if (from < 0 || to < 0) return false;
    const targetParent = state.folders[to].parentId || null;
    const [f] = state.folders.splice(from, 1);
    f.parentId = targetParent;
    const newTo = state.folders.findIndex((x) => x.id === targetFid);
    state.folders.splice(newTo < 0 ? to : newTo, 0, f);
    save(); return true;
  }

  function addPaperToRoot(pid) { if (!pid) return; removePaperFromAll(pid); state.root.push(pid); save(); }

  function countRecursive(fid, byId = null, seen = new Set()) {
    if (!fid || seen.has(fid)) return 0;
    const f = byFid(fid);
    if (!f) return 0;
    seen.add(fid);
    let total = byId ? f.items.filter((id) => byId.has(id)).length : f.items.length;
    for (const c of state.folders) if (c.parentId === fid) total += countRecursive(c.id, byId, seen);
    return total;
  }

  function containsPaperRecursive(fid, pid, seen = new Set()) {
    if (!fid || !pid || seen.has(fid)) return false;
    const f = byFid(fid);
    if (!f) return false;
    seen.add(fid);
    if (f.items.includes(pid)) return true;
    return state.folders.some((c) => c.parentId === fid && containsPaperRecursive(c.id, pid, seen));
  }

  function renderPaperBtn(p) {
    const sub = p.entry ? `${p.id} · ${p.entry}` : p.id;
    return `<div role="tab" tabindex="0" class="sh-tab ui-row" data-id="${escHtml(p.id)}" data-tip="${escHtml(p.title)}" data-sub="${escHtml(sub)}" aria-label="${escHtml(p.title)}">${SVG_DOC}<span class="sh-tab-title">${escHtml(p.title)}</span><span class="sh-dot"></span></div>`;
  }

  function renderList(byId) {
    const children = new Map();
    for (const f of state.folders) {
      const k = f.parentId && byFid(f.parentId) ? f.parentId : "";
      if (!children.has(k)) children.set(k, []);
      children.get(k).push(f);
    }
    const renderFolder = (f, depth, seen) => {
      if (seen.has(f.id)) return "";
      seen.add(f.id);
      const ef = escHtml(f.id);
      const subs = (children.get(f.id) || []).map((c) => renderFolder(c, depth + 1, seen)).join("");
      const rows = f.items.map((id) => byId.get(id)).filter(Boolean).map(renderPaperBtn).join("");
      const body = (subs + rows) || `<div class="sh-folder-empty ui-hint">拖拽论文或子文件夹到此处</div>`;
      const cnt = countRecursive(f.id, byId);
      return `<div class="sh-folder${f.open ? " is-open" : ""}" data-fid="${ef}" data-depth="${depth}"><div class="sh-folder-hd ui-row" data-fid="${ef}"><span class="sh-chev">${SVG_CHEV}</span>${SVG_FLDR}<span class="sh-folder-name">${escHtml(f.name)}</span><span class="sh-folder-cnt ui-hint">${cnt}</span></div><div class="sh-folder-items" data-fid="${ef}">${body}</div></div>`;
    };
    const seen = new Set();
    const folderHtml = (children.get("") || []).map((f) => renderFolder(f, 0, seen)).join("");
    const rootHtml = state.root.map((id) => byId.get(id)).filter(Boolean).map(renderPaperBtn).join("");
    const rootDrop = state.folders.length ? `<div class="sh-root-drop ui-hint" data-role="root-drop">拖至此处移回顶层</div>` : "";
    return folderHtml + rootHtml + rootDrop;
  }

  function renderFolderMenu() {
    return `<button type="button" class="sh-ctx-item ui-row" data-fact="add-sub">${SVG_SUB}<span>新建子文件夹</span></button>` +
      `<button type="button" class="sh-ctx-item ui-row" data-fact="rename">${SVG_EDIT}<span>重命名</span></button>` +
      `<button type="button" class="sh-ctx-item sh-ctx-item--danger ui-row" data-fact="del">${SVG_DEL}<span>解散文件夹</span></button>`;
  }

  window.HTD = window.HTD || {};
  window.HTD.ShellFolders = {
    getState: () => state, importState, sync, create, rename, remove, toggle,
    isDescendant, countRecursive, containsPaperRecursive,
    movePaperToFolder, movePaperBefore, movePaperToRoot,
    moveFolderToFolder, moveFolderToRoot, moveFolder, addPaperToRoot,
    renderList, renderFolderMenu,
  };
})();
