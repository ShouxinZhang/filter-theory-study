/* 多论文工作区外壳：左上常驻 Home 键零延迟显隐 210px 侧边栏 + 虚拟文件夹拖拽收纳 + visibility 叠放切换 + MAX_ALIVE=3 LRU 池 */
(() => {
  "use strict";
  const root = document.documentElement;
  const { api, escHtml, ico, ShellFolders: SF } = window.HTD;
  const MAX_ALIVE = 3;
  const KEY_ACTIVE = "htd:shell:active", KEY_RECENT = "htd:shell:recent", KEY_SIDE = "htd:shell:sidebarOpen";
  const SVG_HOME = ico('<path d="M2.2 7.4 8 2.5l5.8 4.9M3.8 6.4v6.6h3.1V9.6h2.2V13h3.1V6.4"/>', 16);
  const SVG_PLUS = ico('<path d="M8 3v10M3 8h10"/>', 14);
  const SVG_FADD = ico('<path d="M2 4.5a1 1 0 0 1 1-1h3l1.4 1.5H13a1 1 0 0 1 1 1v6a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1z"/><path d="M8 7v4M6 9h4"/>', 14);

  const getLS = (k) => { try { return localStorage.getItem(k); } catch { return null; } };
  const setLS = (k, v) => { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch {} };
  const getJSON = (k, fb) => { try { return JSON.parse(getLS(k) || "null") ?? fb; } catch { return fb; } };
  const setJSON = (k, v) => setLS(k, JSON.stringify(v));

  const applyTheme = () => { const t = getLS("reader.theme"); t === "light" || t === "dark" ? root.setAttribute("data-theme", t) : root.removeAttribute("data-theme"); };
  applyTheme();
  window.addEventListener("storage", (e) => { if (!e.key || e.key === "reader.theme") applyTheme(); });

  let libraryName = "", papers = [], byId = new Map();
  let sideOpen = getLS(KEY_SIDE) !== "0", activeId = "", clock = 0, creating = false, fParentId = null, ctxFid = null;
  const frames = new Map();
  let appEl, toggleBtn, railEl, libNameEl, libCntEl, newBtn, newFolderBtn, tabsEl, stageEl, loadingEl, emptyEl, tipEl, ctxEl;
  let popEl, nameIn, titleIn, errEl, submitBtn, fPopEl, fTitleEl, fNameIn, fErrEl;

  function applyPapers(rawList) {
    byId = new Map(rawList.map((p) => [p.id, p]));
    const st = SF.sync(rawList);
    papers = [...st.root, ...st.folders.flatMap((f) => f.items)].map((id) => byId.get(id)).filter(Boolean);
  }

  function showTip(anchor, title, sub = "") {
    if (!tipEl || !sideOpen || popEl?.classList.contains("is-open") || fPopEl?.classList.contains("is-open") || ctxEl?.classList.contains("is-open")) return;
    tipEl.innerHTML = `<div class="sh-tip-title">${escHtml(title)}</div>` + (sub ? `<div class="sh-tip-sub ui-hint">${escHtml(sub)}</div>` : "");
    tipEl.classList.add("is-open");
    const r = anchor.getBoundingClientRect();
    tipEl.style.top = `${Math.round(Math.max(6, Math.min(window.innerHeight - tipEl.offsetHeight - 6, r.top + (r.height - tipEl.offsetHeight) / 2)))}px`;
  }
  const hideTip = () => tipEl?.classList.remove("is-open");
  function closeCtx() {
    ctxEl?.classList.remove("is-open");
    tabsEl?.querySelectorAll(".sh-folder-hd.is-ctx").forEach((el) => el.classList.remove("is-ctx"));
    ctxFid = null;
  }
  const closePops = () => { popEl?.classList.remove("is-open"); fPopEl?.classList.remove("is-open"); fParentId = null; closeCtx(); };
  function openCtx(fid, x, y, hdEl) {
    hideTip(); closePops(); ctxFid = fid; hdEl?.classList.add("is-ctx");
    ctxEl.classList.add("is-open");
    ctxEl.style.left = `${Math.round(Math.max(6, Math.min(window.innerWidth - ctxEl.offsetWidth - 6, x)))}px`;
    ctxEl.style.top = `${Math.round(Math.max(6, Math.min(window.innerHeight - ctxEl.offsetHeight - 6, y)))}px`;
  }

  function setSidebarOpen(open, refresh = true) {
    sideOpen = Boolean(open);
    railEl?.classList.toggle("is-collapsed", !sideOpen);
    toggleBtn?.classList.toggle("is-open", sideOpen);
    toggleBtn?.setAttribute("aria-expanded", String(sideOpen));
    setLS(KEY_SIDE, sideOpen ? "1" : "0");
    if (!sideOpen) { hideTip(); closePops(); }
    else if (refresh) refreshPapersQuiet();
  }

  function syncRailState() {
    if (libNameEl) libNameEl.textContent = libraryName || "论文工作区";
    if (libCntEl) libCntEl.textContent = `${frames.size}/${MAX_ALIVE}`;
    tabsEl?.querySelectorAll(".sh-tab").forEach((b) => {
      const id = b.dataset.id, on = id === activeId;
      b.classList.toggle("is-current", on); b.classList.toggle("is-alive", frames.has(id)); b.setAttribute("aria-selected", String(on));
    });
    tabsEl?.querySelectorAll(".sh-folder").forEach((el) => {
      el.classList.toggle("has-current", SF.containsPaperRecursive(el.dataset.fid, activeId));
    });
    emptyEl?.classList.toggle("is-active", !papers.length);
  }

  function renderRail() {
    if (!tabsEl) return;
    tabsEl.innerHTML = SF.renderList(byId);
    syncRailState();
  }

  function bindFrameHotkeys(iframe) {
    try { iframe.contentWindow?.addEventListener("keydown", (e) => { if (e.altKey && (e.key === "b" || e.key === "B")) { e.preventDefault(); setSidebarOpen(!sideOpen); } }); } catch {}
  }

  function ensureFrame(id) {
    if (frames.has(id)) return frames.get(id);
    const p = byId.get(id);
    if (!p) return null;
    while (frames.size >= MAX_ALIVE) {
      const cands = [...frames.entries()].filter(([k]) => k !== id);
      if (!cands.length) break;
      cands.sort((a, b) => (a[0] === activeId) - (b[0] === activeId) || a[1].lastUsed - b[1].lastUsed);
      const [vid, vrec] = cands[0];
      vrec.el.remove(); frames.delete(vid);
    }
    const iframe = Object.assign(document.createElement("iframe"), { className: "sh-frame", src: p.url, allowFullscreen: true });
    iframe.dataset.id = id;
    const rec = { el: iframe, loaded: false, lastUsed: ++clock, onReady: [] };
    frames.set(id, rec); stageEl.appendChild(iframe); syncRailState();
    iframe.addEventListener("load", () => {
      rec.loaded = true; bindFrameHotkeys(iframe);
      if (activeId === id) loadingEl.classList.remove("is-active");
      while (rec.onReady.length) rec.onReady.shift()();
    });
    return rec;
  }

  function activatePaper(id) {
    const p = byId.get(id);
    if (!p) return;
    activeId = id;
    const rec = ensureFrame(id);
    rec.lastUsed = ++clock;
    for (const [fid, r] of frames) r.el.classList.toggle("is-active", fid === id);
    loadingEl.classList.toggle("is-active", !rec.loaded); syncRailState();
    const prev = getJSON(KEY_RECENT, []);
    setJSON(KEY_RECENT, [id, ...(Array.isArray(prev) ? prev.filter((x) => x !== id) : [])].slice(0, 12));
    setLS(KEY_ACTIVE, id); document.title = `${p.title} — ${libraryName || "论文工作区"}`;
  }

  async function refreshPapersQuiet() {
    try {
      const r = await fetch(api("__api/papers"), { cache: "no-store" });
      if (!r.ok) return;
      const d = await r.json();
      libraryName = d.library || libraryName; applyPapers(d.papers || []); renderRail();
      if (papers.length && (!activeId || !byId.has(activeId))) activatePaper(papers[0].id);
    } catch {}
  }

  function openPop(el, focusEl, fromEmpty = false, anchorEl = null) {
    hideTip(); closePops();
    if (!sideOpen && !fromEmpty) setSidebarOpen(true, false);
    const refTop = (anchorEl || newBtn)?.getBoundingClientRect().bottom || 78;
    const clampedTop = Math.round(Math.min(window.innerHeight - 150, Math.max(46, refTop + 6)));
    el.style.left = fromEmpty ? "50%" : "8px";
    el.style.top = fromEmpty ? "42%" : `${clampedTop}px`;
    el.style.transform = fromEmpty ? "translate(-50%, -50%)" : "none";
    el.classList.add("is-open"); focusEl?.focus();
  }

  function openFolderPop(parentId = null, anchorEl = null) {
    fErrEl.hidden = true; fNameIn.value = "";
    openPop(fPopEl, fNameIn, false, anchorEl);
    fParentId = parentId || null;
    const pf = fParentId ? SF.getState().folders.find((x) => x.id === fParentId) : null;
    if (fTitleEl) fTitleEl.textContent = pf ? `新建子文件夹 · ${pf.name}` : "新建收纳文件夹";
  }

  function schedulePrewarm(excludeId) {
    setTimeout(() => {
      const run = () => {
        const recent = getJSON(KEY_RECENT, []);
        const cand = (Array.isArray(recent) ? recent : []).find((id) => id !== excludeId && id !== activeId && byId.has(id) && !frames.has(id));
        if (cand && frames.size < MAX_ALIVE) { const rec = ensureFrame(cand); if (rec) rec.lastUsed = 0; }
      };
      window.requestIdleCallback ? requestIdleCallback(run, { timeout: 200 }) : run();
    }, 800);
  }

  async function boot() {
    appEl = document.getElementById("sh-app");
    if (!appEl) return;
    appEl.innerHTML = `<button type="button" id="sh-toggle" class="sh-toggle ui-btn" title="显示 / 隐藏论文栏 (Alt+B)" aria-label="显示或隐藏论文侧边栏">${SVG_HOME}</button><aside class="sh-rail" aria-label="论文垂直标签栏"><div class="sh-head"><span class="sh-lib-name"></span><span class="sh-lib-cnt ui-hint" title="内存已驻留 / 上限"></span></div><div class="sh-actions"><button type="button" class="sh-new-row ui-row" data-role="add">${SVG_PLUS}<span>新建论文</span></button><button type="button" class="sh-fadd-btn ui-btn" data-role="add-folder" title="新建文件夹" aria-label="新建文件夹">${SVG_FADD}</button></div><div class="ui-sep sh-rail-sep"></div><div class="sh-tabs" role="tablist"></div></aside><main class="sh-stage"><div id="sh-loading" class="sh-loading ui-hint">正在加载论文…</div><div id="sh-empty" class="sh-empty-wrap"><span class="ui-hint">当前论文库尚无工程</span><button type="button" class="sh-empty-btn ui-btn" data-role="empty-add">${SVG_PLUS}<span>新建第一篇论文</span></button></div></main>`;
    document.body.insertAdjacentHTML("beforeend", `<div id="sh-tip" class="sh-tip ui-popover" role="tooltip"></div><div id="sh-ctx" class="sh-ctx ui-popover" role="menu">${SF.renderFolderMenu()}</div><form id="sh-create-pop" class="sh-pop ui-popover"><div class="sh-pop-title">新建论文工作区</div><input class="sh-input ui-input" name="name" placeholder="目录名（如 kalman-note）" autocomplete="off"><input class="sh-input ui-input" name="title" placeholder="论文标题（可选）" autocomplete="off"><div class="sh-err ui-hint" hidden></div><div class="sh-pop-foot"><button type="button" class="ui-btn ui-btn--sm" data-act="cancel">取消</button><button type="submit" class="ui-btn ui-btn--sm is-active" data-act="submit">创建</button></div></form><form id="sh-folder-pop" class="sh-pop ui-popover"><div class="sh-pop-title">新建收纳文件夹</div><input class="sh-input ui-input" name="fname" placeholder="文件夹名（如 参考文献）" autocomplete="off"><div class="sh-err ui-hint" hidden></div><div class="sh-pop-foot"><button type="button" class="ui-btn ui-btn--sm" data-act="fcancel">取消</button><button type="submit" class="ui-btn ui-btn--sm is-active">创建</button></div></form>`);

    toggleBtn = document.getElementById("sh-toggle"); railEl = appEl.querySelector(".sh-rail"); libNameEl = appEl.querySelector(".sh-lib-name"); libCntEl = appEl.querySelector(".sh-lib-cnt");
    newBtn = appEl.querySelector('[data-role="add"]'); newFolderBtn = appEl.querySelector('[data-role="add-folder"]'); tabsEl = appEl.querySelector(".sh-tabs"); stageEl = appEl.querySelector(".sh-stage");
    loadingEl = document.getElementById("sh-loading"); emptyEl = document.getElementById("sh-empty"); tipEl = document.getElementById("sh-tip"); ctxEl = document.getElementById("sh-ctx");
    popEl = document.getElementById("sh-create-pop"); nameIn = popEl.elements.name; titleIn = popEl.elements.title; errEl = popEl.querySelector(".sh-err"); submitBtn = popEl.querySelector('[data-act="submit"]');
    fPopEl = document.getElementById("sh-folder-pop"); fTitleEl = fPopEl.querySelector(".sh-pop-title"); fNameIn = fPopEl.elements.fname; fErrEl = fPopEl.querySelector(".sh-err");

    setSidebarOpen(sideOpen, false);
    toggleBtn.onclick = () => setSidebarOpen(!sideOpen);
    newBtn.onclick = (e) => { e.stopPropagation(); errEl.hidden = true; popEl.classList.contains("is-open") ? closePops() : openPop(popEl, nameIn, false); };
    newFolderBtn.onclick = (e) => { e.stopPropagation(); fPopEl.classList.contains("is-open") && !fParentId ? closePops() : openFolderPop(null); };
    emptyEl.querySelector('[data-role="empty-add"]').onclick = (e) => { e.stopPropagation(); errEl.hidden = true; openPop(popEl, nameIn, true); };

    railEl.addEventListener("pointerover", (e) => { const b = e.target.closest?.("[data-tip]"); if (b) showTip(b, b.dataset.tip, b.dataset.sub); });
    railEl.addEventListener("pointerout", (e) => { if (!e.relatedTarget || !e.target.closest?.("[data-tip]")?.contains(e.relatedTarget)) hideTip(); });
    tabsEl.addEventListener("scroll", () => { hideTip(); closeCtx(); }, { passive: true });
    tabsEl.addEventListener("contextmenu", (e) => {
      const fhd = e.target.closest?.(".sh-folder-hd[data-fid]");
      if (!fhd) return;
      e.preventDefault();
      openCtx(fhd.dataset.fid, e.clientX, e.clientY, fhd);
    });
    ctxEl.addEventListener("click", (e) => {
      const act = e.target.closest?.("[data-fact]"), fid = ctxFid;
      if (!act || !fid) return;
      const hd = tabsEl.querySelector(`.sh-folder-hd[data-fid="${CSS.escape(fid)}"]`);
      closeCtx();
      if (act.dataset.fact === "add-sub") openFolderPop(fid, hd);
      else if (act.dataset.fact === "rename") SF.startInlineRename(tabsEl, fid, renderRail);
      else if (act.dataset.fact === "del") { SF.remove(fid); renderRail(); }
    });
    tabsEl.addEventListener("click", (e) => {
      const fhd = e.target.closest?.(".sh-folder-hd[data-fid]");
      if (fhd) { hideTip(); closePops(); SF.toggle(fhd.dataset.fid); renderRail(); return; }
      const b = e.target.closest?.(".sh-tab[data-id]");
      if (b) { hideTip(); closePops(); activatePaper(b.dataset.id); }
    });
    tabsEl.addEventListener("dblclick", (e) => { const nm = e.target.closest?.(".sh-folder-name"); if (nm) SF.startInlineRename(tabsEl, nm.closest(".sh-folder-hd").dataset.fid, renderRail); });
    SF.bindDnD(tabsEl, { onHideTip: hideTip, onRender: renderRail });

    popEl.querySelector('[data-act="cancel"]').onclick = closePops;
    fPopEl.querySelector('[data-act="fcancel"]').onclick = closePops;
    document.addEventListener("mousedown", (e) => {
      if (ctxEl.classList.contains("is-open") && !ctxEl.contains(e.target)) closeCtx();
      if (popEl.classList.contains("is-open") && !popEl.contains(e.target) && !newBtn.contains(e.target) && !e.target.closest?.('[data-role="empty-add"]')) closePops();
      if (fPopEl.classList.contains("is-open") && !fPopEl.contains(e.target) && !newFolderBtn.contains(e.target) && !ctxEl.contains(e.target)) closePops();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closePops();
      else if (e.altKey && (e.key === "b" || e.key === "B")) { e.preventDefault(); setSidebarOpen(!sideOpen); }
    });

    fPopEl.addEventListener("submit", (e) => {
      e.preventDefault();
      const fn = fNameIn.value.trim();
      if (!fn) { fErrEl.textContent = "请输入文件夹名称"; fErrEl.hidden = false; fNameIn.focus(); return; }
      SF.create(fn, fParentId); fNameIn.value = ""; fErrEl.hidden = true; closePops(); renderRail();
    });

    popEl.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (creating) return;
      const name = nameIn.value.trim(), title = titleIn.value.trim();
      if (!name) { errEl.textContent = "请输入新论文目录名"; errEl.hidden = false; nameIn.focus(); return; }
      creating = true; submitBtn.disabled = true; submitBtn.textContent = "创建中…"; errEl.hidden = true;
      try {
        const r = await fetch(api("__api/papers"), { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(title ? { name, title } : { name }) });
        const d = await r.json();
        if (!r.ok || !d.paper) { errEl.textContent = d.error || `创建失败 (${r.status})`; errEl.hidden = false; return; }
        const np = d.paper;
        SF.addPaperToRoot(np.id); byId.set(np.id, np); applyPapers([...byId.values()]);
        renderRail(); nameIn.value = ""; titleIn.value = ""; closePops(); activatePaper(np.id);
      } catch (err) { errEl.textContent = `请求出错：${err.message || err}`; errEl.hidden = false; }
      finally { creating = false; submitBtn.disabled = false; submitBtn.textContent = "创建"; }
    });

    try {
      const [rPapers, rFolders] = await Promise.all([
        fetch(api("__api/papers"), { cache: "no-store" }),
        fetch(api("__shell/folders"), { cache: "no-store" }).catch(() => null),
      ]);
      if (rFolders && rFolders.ok) {
        const fd = await rFolders.json().catch(() => null);
        if (fd && Array.isArray(fd.folders) && Array.isArray(fd.root)) SF.importState(fd);
      }
      const d = await rPapers.json();
      libraryName = d.library || ""; applyPapers(d.papers || []);
    } catch {}
    renderRail();

    if (papers.length) {
      const saved = getLS(KEY_ACTIVE), recent = getJSON(KEY_RECENT, []);
      const firstId = byId.has(saved) ? saved : ((Array.isArray(recent) && recent.find((id) => byId.has(id))) || papers[0].id);
      activatePaper(firstId);
      const rec = frames.get(firstId);
      if (rec) rec.loaded ? schedulePrewarm(firstId) : rec.onReady.push(() => schedulePrewarm(firstId));
    }
  }

  document.readyState === "loading" ? document.addEventListener("DOMContentLoaded", boot) : boot();
})();
