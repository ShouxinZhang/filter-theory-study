/* 多论文侧边栏虚拟文件夹状态模型与 Pointer Events 拖拽/重命名交互（纯前端 localStorage 持久化） */
(() => {
  "use strict";
  const { escHtml, ico } = window.HTD;
  const KEY_FOLDERS = "htd:shell:folders", KEY_ORDER = "htd:shell:order";
  const SVG_DOC = ico('<path d="M4 2.2h5.4L12.5 5.3v8.5H4z"/><path d="M9.2 2.2v3.3h3.3"/>', 13);
  const SVG_FLDR = ico('<path d="M2 4.5a1 1 0 0 1 1-1h3l1.4 1.5H13a1 1 0 0 1 1 1v6a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1z"/>', 13);
  const SVG_CHEV = ico('<path d="M6 4.5 10 8l-4 3.5"/>', 11);
  const SVG_EDIT = ico('<path d="M11.3 2.7 13.3 4.7 5.5 12.5 3 13l.5-2.5z"/>', 12);
  const SVG_DEL = ico('<path d="M4.5 4.5l7 7M11.5 4.5l-7 7"/>', 12);

  const getLS = (k) => { try { return localStorage.getItem(k); } catch { return null; } };
  const setLS = (k, v) => { try { localStorage.setItem(k, v); } catch {} };
  const getJSON = (k, fb) => { try { return JSON.parse(getLS(k) || "null") ?? fb; } catch { return fb; } };

  let state = { folders: [], root: [] };
  let idSeq = 0;

  function loadRaw() {
    const saved = getJSON(KEY_FOLDERS, null);
    if (saved && Array.isArray(saved.folders) && Array.isArray(saved.root)) {
      state = {
        folders: saved.folders.map((f) => ({
          id: String(f.id || `f_${++idSeq}`),
          name: String(f.name || "未命名文件夹"),
          open: f.open !== false,
          items: Array.isArray(f.items) ? f.items.map(String) : [],
        })),
        root: saved.root.map(String),
      };
      return;
    }
    const oldOrder = getJSON(KEY_ORDER, []);
    state = { folders: [], root: Array.isArray(oldOrder) ? oldOrder.map(String) : [] };
  }

  function save() {
    setLS(KEY_FOLDERS, JSON.stringify(state));
    const flat = [...state.root, ...state.folders.flatMap((f) => f.items)];
    setLS(KEY_ORDER, JSON.stringify(flat));
  }

  function sync(rawPapers) {
    loadRaw();
    const valid = new Set(rawPapers.map((p) => p.id)), seen = new Set();
    const clean = (arr) => arr.filter((id) => valid.has(id) && !seen.has(id) && (seen.add(id), true));
    state.root = clean(state.root);
    for (const f of state.folders) f.items = clean(f.items);
    for (const p of rawPapers) if (!seen.has(p.id)) { seen.add(p.id); state.root.push(p.id); }
    save();
    return state;
  }

  function removePaperFromAll(pid) {
    const rIdx = state.root.indexOf(pid);
    if (rIdx >= 0) state.root.splice(rIdx, 1);
    for (const f of state.folders) {
      const idx = f.items.indexOf(pid);
      if (idx >= 0) f.items.splice(idx, 1);
    }
  }

  function create(name) {
    const cleanName = String(name || "").trim();
    if (!cleanName) return null;
    const f = { id: `f_${Date.now().toString(36)}_${++idSeq}`, name: cleanName, open: true, items: [] };
    state.folders.unshift(f);
    save();
    return f;
  }

  function rename(fid, newName) {
    const cleanName = String(newName || "").trim(), f = state.folders.find((x) => x.id === fid);
    if (!f || !cleanName) return false;
    f.name = cleanName; save(); return true;
  }

  function remove(fid) {
    const idx = state.folders.findIndex((x) => x.id === fid);
    if (idx < 0) return false;
    const [f] = state.folders.splice(idx, 1);
    for (const pid of f.items) if (!state.root.includes(pid)) state.root.push(pid);
    save(); return true;
  }

  function toggle(fid) {
    const f = state.folders.find((x) => x.id === fid);
    if (!f) return false;
    f.open = !f.open; save(); return f.open;
  }

  function movePaperToFolder(pid, fid) {
    const f = state.folders.find((x) => x.id === fid);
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

  function moveFolder(fid, targetFid) {
    if (!fid || !targetFid || fid === targetFid) return false;
    const from = state.folders.findIndex((x) => x.id === fid), to = state.folders.findIndex((x) => x.id === targetFid);
    if (from < 0 || to < 0) return false;
    const [f] = state.folders.splice(from, 1);
    state.folders.splice(to, 0, f); save(); return true;
  }

  function addPaperToRoot(pid) {
    if (!pid) return;
    removePaperFromAll(pid); state.root.push(pid); save();
  }

  function renderPaperBtn(p) {
    const sub = p.entry ? `${p.id} · ${p.entry}` : p.id;
    return `<div role="tab" tabindex="0" class="sh-tab ui-row" data-id="${escHtml(p.id)}" data-tip="${escHtml(p.title)}" data-sub="${escHtml(sub)}" aria-label="${escHtml(p.title)}">${SVG_DOC}<span class="sh-tab-title">${escHtml(p.title)}</span><span class="sh-dot"></span></div>`;
  }

  function renderList(byId) {
    const folderHtml = state.folders.map((f) => {
      const rows = f.items.map((id) => byId.get(id)).filter(Boolean).map(renderPaperBtn).join("");
      const body = rows || `<div class="sh-folder-empty ui-hint">拖拽论文到此处收纳</div>`;
      return `<div class="sh-folder${f.open ? " is-open" : ""}" data-fid="${escHtml(f.id)}"><div class="sh-folder-hd ui-row" data-fid="${escHtml(f.id)}"><span class="sh-chev">${SVG_CHEV}</span>${SVG_FLDR}<span class="sh-folder-name">${escHtml(f.name)}</span><span class="sh-folder-cnt ui-hint">${f.items.length}</span><span class="sh-folder-acts"><button type="button" class="sh-act-btn" data-fact="rename" data-fid="${escHtml(f.id)}" title="重命名">${SVG_EDIT}</button><button type="button" class="sh-act-btn" data-fact="del" data-fid="${escHtml(f.id)}" title="解散文件夹">${SVG_DEL}</button></span></div><div class="sh-folder-items" data-fid="${escHtml(f.id)}">${body}</div></div>`;
    }).join("");
    const rootHtml = state.root.map((id) => byId.get(id)).filter(Boolean).map(renderPaperBtn).join("");
    const rootDrop = state.folders.length ? `<div class="sh-root-drop ui-hint" data-role="root-drop">拖至此处移出文件夹</div>` : "";
    return folderHtml + rootHtml + rootDrop;
  }

  function startInlineRename(tabsEl, fid, onRender) {
    const f = state.folders.find((x) => x.id === fid);
    const nameEl = tabsEl?.querySelector(`.sh-folder-hd[data-fid="${CSS.escape(fid)}"] .sh-folder-name`);
    if (!f || !nameEl) return;
    const inp = Object.assign(document.createElement("input"), { className: "sh-rename-in ui-input", value: f.name });
    nameEl.replaceWith(inp); inp.focus(); inp.select();
    let done = false;
    const finish = (commit) => { if (done) return; done = true; if (commit && inp.value.trim()) rename(fid, inp.value.trim()); onRender(); };
    inp.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Enter") finish(true); else if (e.key === "Escape") finish(false); });
    inp.addEventListener("blur", () => finish(true));
    inp.addEventListener("click", (e) => e.stopPropagation());
  }

  function bindDnD(tabsEl, { onHideTip, onRender }) {
    let drag = null, ghostEl = null, dropTarget = null, suppressClick = false;
    const clearHover = () => tabsEl.querySelectorAll(".is-drop-over").forEach((el) => el.classList.remove("is-drop-over"));

    tabsEl.addEventListener("click", (e) => {
      if (suppressClick) { suppressClick = false; e.stopImmediatePropagation(); e.preventDefault(); }
    }, true);

    const resolveTarget = (x, y) => {
      const hit = document.elementFromPoint(x, y);
      if (!hit || !tabsEl.contains(hit)) return null;
      const tab = hit.closest(".sh-tab[data-id]");
      const fHd = hit.closest(".sh-folder-hd[data-fid]");
      const fEl = hit.closest(".sh-folder[data-fid]");
      const rDrop = hit.closest('[data-role="root-drop"]');
      if (drag.kind === "paper") {
        if (fHd) return { type: "folder", fid: fHd.dataset.fid, el: fEl };
        if (tab && tab.dataset.id !== drag.id) return { type: "before-paper", id: tab.dataset.id, el: tab };
        if (fEl) return { type: "folder", fid: fEl.dataset.fid, el: fEl };
        if (rDrop || hit === tabsEl) return { type: "root", el: rDrop || tabsEl };
      } else if (drag.kind === "folder" && fEl && fEl.dataset.fid !== drag.id) {
        return { type: "reorder-folder", fid: fEl.dataset.fid, el: fEl };
      }
      return null;
    };

    const cleanup = () => {
      clearHover();
      drag?.srcEl?.classList.remove("is-dragging");
      ghostEl?.remove(); ghostEl = null;
      document.body.classList.remove("sh-dragging");
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onCancel);
      drag = null; dropTarget = null;
    };

    const onMove = (e) => {
      if (!drag) return;
      if (!drag.active) {
        if (Math.hypot(e.clientX - drag.x0, e.clientY - drag.y0) < 5) return;
        drag.active = true;
        onHideTip();
        document.body.classList.add("sh-dragging");
        drag.srcEl.classList.add("is-dragging");
        ghostEl = Object.assign(document.createElement("div"), { className: "sh-drag-ghost ui-popover", textContent: drag.label });
        document.body.appendChild(ghostEl);
      }
      ghostEl.style.left = `${e.clientX + 12}px`;
      ghostEl.style.top = `${e.clientY + 10}px`;
      clearHover();
      dropTarget = resolveTarget(e.clientX, e.clientY);
      if (dropTarget && dropTarget.el !== tabsEl) dropTarget.el.classList.add("is-drop-over");
    };

    const onUp = () => {
      if (!drag) return;
      const wasActive = drag.active, d = drag, tgt = dropTarget;
      cleanup();
      if (!wasActive) return;
      suppressClick = true;
      setTimeout(() => { suppressClick = false; }, 120);
      if (!tgt) return;
      let changed = false;
      if (tgt.type === "folder") changed = movePaperToFolder(d.id, tgt.fid);
      else if (tgt.type === "before-paper") changed = movePaperBefore(d.id, tgt.id);
      else if (tgt.type === "root") changed = movePaperToRoot(d.id);
      else if (tgt.type === "reorder-folder") changed = moveFolder(d.id, tgt.fid);
      if (changed) onRender();
    };

    const onCancel = () => cleanup();

    tabsEl.addEventListener("pointerdown", (e) => {
      if (e.button !== 0 || e.target.closest?.(".sh-act-btn, input")) return;
      const tab = e.target.closest?.(".sh-tab[data-id]");
      const fHd = !tab ? e.target.closest?.(".sh-folder-hd[data-fid]") : null;
      if (!tab && !fHd) return;
      drag = tab
        ? { kind: "paper", id: tab.dataset.id, label: tab.dataset.tip || tab.textContent.trim(), srcEl: tab, x0: e.clientX, y0: e.clientY, active: false }
        : { kind: "folder", id: fHd.dataset.fid, label: fHd.querySelector(".sh-folder-name")?.textContent || "文件夹", srcEl: fHd, x0: e.clientX, y0: e.clientY, active: false };
      window.addEventListener("pointermove", onMove);
      window.addEventListener("pointerup", onUp);
      window.addEventListener("pointercancel", onCancel);
    });
  }

  window.HTD = window.HTD || {};
  window.HTD.ShellFolders = {
    getState: () => state, sync, create, rename, remove, toggle,
    movePaperToFolder, movePaperBefore, movePaperToRoot, moveFolder, addPaperToRoot,
    renderList, startInlineRename, bindDnD,
  };
})();
