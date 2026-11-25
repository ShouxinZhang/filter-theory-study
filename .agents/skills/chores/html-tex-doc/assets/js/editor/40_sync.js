  /* ---------------- 4. 类 SyncTeX 源码映射、配对高亮与统一阅读锚点引擎 ---------------- */
  function findRenderedForSource(file, line) {
    if (!docRoot || !file) return null;
    const ef = CSS.escape(file);
    // 1. 若当前编辑的是独立 TeX 算法/图形源码，直接匹配 figure[data-tex]
    const texFig = docRoot.querySelector(`figure[data-tex="${ef}"]`);
    if (texFig) return { el: texFig, l1: 1, l2: Math.max(1, edTa.value.split("\n").length) };

    // 2. 精确行匹配（如段内 <span class="sl" data-l="L">、标题、表格行）
    const exact = docRoot.querySelector(`[data-file="${ef}"][data-l="${line}"]`);
    if (exact) {
      return { el: exact, l1: line, l2: line, parent: exact.closest(`[data-file="${ef}"][data-l1]`) };
    }

    // 3. 最内层包络区间 l1 <= line <= l2（如多行公式、列表项、定理盒）
    let best = null, bestSpan = Infinity;
    for (const b of docRoot.querySelectorAll(`[data-file="${ef}"][data-l1]`)) {
      const l1 = Number(b.dataset.l1), l2 = Number(b.dataset.l2 || l1);
      if (line >= l1 && line <= l2 && (l2 - l1) <= bestSpan) { best = b; bestSpan = l2 - l1; }
    }
    if (best) return { el: best, l1: Number(best.dataset.l1), l2: Number(best.dataset.l2 || best.dataset.l1) };

    // 4. 光标位于空行时，吸附同文件距离最近的相邻锚点
    let near = null, nearDist = Infinity;
    for (const node of docRoot.querySelectorAll(`[data-file="${ef}"][data-l], [data-file="${ef}"][data-l1]`)) {
      const l1 = Number(node.dataset.l || node.dataset.l1), l2 = Number(node.dataset.l2 || l1);
      const d = line < l1 ? l1 - line : line > l2 ? line - l2 : 0;
      if (d < nearDist) { near = node; nearDist = d; }
    }
    if (!near) return null;
    const l1 = Number(near.dataset.l || near.dataset.l1);
    return { el: near, l1, l2: Number(near.dataset.l2 || l1) };
  }

  let lastTargetHlEl = null;
  let lastPeerEl = null;

  function clearPeerIndicator() {
    if (lastPeerEl) {
      lastPeerEl.classList.remove("sync-peer");
      lastPeerEl = null;
    }
  }

  function ensureRightElVisible(el, ratio = 0.38) {
    if (!el || !docRoot || !isSplit) return;
    const pr = docRoot.getBoundingClientRect();
    const er = el.getBoundingClientRect();
    if (er.top < pr.top + 40 || er.bottom > pr.bottom - 40) {
      const offsetInPane = er.top - pr.top + docRoot.scrollTop;
      docRoot.scrollTo({ top: Math.max(0, offsetInPane - docRoot.clientHeight * ratio), behavior: "auto" });
    }
  }

  function flashPairedHighlight(rightEl, l1, l2, scrollRight = false) {
    clearTimeout(hlClearTimer);
    let scrollTargetTop = null;
    if (rightEl && scrollRight && docRoot && isSplit) {
      const paneRect = docRoot.getBoundingClientRect();
      const r = rightEl.getBoundingClientRect();
      scrollTargetTop = Math.max(0, r.top - paneRect.top + docRoot.scrollTop - docRoot.clientHeight * 0.32);
    }
    if (lastTargetHlEl && lastTargetHlEl !== rightEl) {
      lastTargetHlEl.classList.remove("sync-target-hl");
    }
    lastTargetHlEl = rightEl || null;
    if (rightEl) {
      rightEl.classList.add("sync-target-hl");
      if (scrollRight) {
        if (scrollTargetTop != null) docRoot.scrollTo({ top: scrollTargetTop, behavior: "auto" });
        else if (!isSplit) rightEl.scrollIntoView({ behavior: "auto", block: "center" });
      }
    }
    updateSyncRangeHighlight(l1 != null ? { l1, l2: l2 ?? l1 } : null);
    hlClearTimer = setTimeout(() => {
      if (lastTargetHlEl) {
        lastTargetHlEl.classList.remove("sync-target-hl");
        lastTargetHlEl = null;
      }
      updateSyncRangeHighlight(null);
    }, 2400);
  }

  function updatePeerIndicator(scrollIfOut = false) {
    if (!docRoot) return;
    const hit = isSplit && linkSync && curFile ? findRenderedForSource(curFile, curLine) : null;
    const target = hit?.el || null;
    let nextScrollTop = null;
    if (target && scrollIfOut) {
      const pr = docRoot.getBoundingClientRect();
      const er = target.getBoundingClientRect();
      if (er.top < pr.top + 40 || er.bottom > pr.bottom - 40) {
        nextScrollTop = Math.max(0, er.top - pr.top + docRoot.scrollTop - docRoot.clientHeight * 0.35);
      }
    }
    if (lastPeerEl !== target) {
      if (lastPeerEl) lastPeerEl.classList.remove("sync-peer");
      lastPeerEl = target;
      if (lastPeerEl) lastPeerEl.classList.add("sync-peer");
    }
    if (nextScrollTop != null) docRoot.scrollTo({ top: nextScrollTop, behavior: "auto" });
  }

  function triggerForwardSync() {
    if (!curFile || !edTa) return;
    const { line } = getLineCol(edTa.selectionStart);
    curLine = line;
    const hit = findRenderedForSource(curFile, line);
    if (!hit) {
      setStatus(`未在渲染页找到 ${curFile}:${line} 对应块`);
      return;
    }
    flashPairedHighlight(hit.el, hit.l1, hit.l2, true);
    setStatus(`正向对齐 → ${curFile}:${line}`);
  }

  let anchorSaveTimer = null;
  let anchorLockUntil = 0;
  let anchorRestoreSeq = 0;
  let anchorRafId = 0;

  function lockAnchor(ms = 450) {
    anchorLockUntil = Date.now() + ms;
    clearTimeout(anchorSaveTimer);
  }

  function unlockAnchorByUser() {
    anchorLockUntil = 0;
    anchorRestoreSeq++;
    if (anchorRafId) { cancelAnimationFrame(anchorRafId); anchorRafId = 0; }
  }

  function pickFinestAnchor(el, probeY) {
    if (el.matches("[data-file][data-l]")) return { el, kind: "line" };
    const subs = el.querySelectorAll("[data-file][data-l], [data-file][data-l1]");
    if (!subs.length) return { el, kind: "block" };
    let best = null;
    for (const sub of subs) {
      const r = sub.getBoundingClientRect();
      if (r.height <= 0 || r.bottom <= probeY) continue;
      if (sub.matches("[data-file][data-l]")) return { el: sub, kind: "line" };
      if (!best || best.contains(sub)) best = sub;
      else break;
    }
    return best ? { el: best, kind: "block" } : { el, kind: "block" };
  }

  function probeAnchorAt(px, py) {
    if (px < 0 || py < 0 || px >= window.innerWidth || py >= window.innerHeight) return null;
    const stack = document.elementsFromPoint(px, py);
    let blockCand = null;
    for (const el of stack) {
      if (!docRoot.contains(el) || el === docRoot) continue;
      if (el.closest("nav.toc")) continue;
      if (el.matches("[data-file][data-l]")) return { el, kind: "line" };
      if (!blockCand && el.matches("[data-file][data-l1]")) blockCand = el;
    }
    return blockCand ? pickFinestAnchor(blockCand, py) : null;
  }

  function captureReadingAnchor() {
    if (!docRoot) return null;
    const scrolled = isSplit ? docRoot.scrollTop : window.scrollY;
    if (scrolled < 16) return { atTop: true };
    const dr = docRoot.getBoundingClientRect();
    const paneTop = isSplit ? dr.top : 0;
    const viewH = isSplit ? docRoot.clientHeight : window.innerHeight;
    const anchorY = paneTop + 48;
    const xs = [dr.left + dr.width * 0.5, dr.left + dr.width * 0.32, dr.left + dr.width * 0.68];
    const ys = [anchorY, anchorY + 24, anchorY + 48, anchorY + 84, paneTop + viewH * 0.42];
    let chosen = null;
    for (const py of ys) {
      for (const px of xs) {
        chosen = probeAnchorAt(px, py);
        if (chosen) break;
      }
      if (chosen) break;
    }
    if (!chosen) return null;
    const r = chosen.el.getBoundingClientRect();
    if (r.height <= 0) return null;
    const ratio = Math.max(0, Math.min(1, (anchorY - r.top) / Math.max(1, r.height)));
    return {
      file: chosen.el.dataset.file,
      line: Number(chosen.el.dataset.l || chosen.el.dataset.l1 || 1),
      kind: chosen.kind,
      ratio: Number(ratio.toFixed(4)),
      offsetY: Math.round(r.top - paneTop),
      atTop: false,
    };
  }

  function loadSavedAnchor() {
    try {
      const raw = store.get("reader.anchor");
      if (!raw) return null;
      const obj = JSON.parse(raw);
      return obj && (obj.atTop || obj.file) ? obj : null;
    } catch { return null; }
  }

  function saveReadingAnchor() {
    if (Date.now() < anchorLockUntil) return;
    const a = captureReadingAnchor();
    store.set("reader.anchor", a ? JSON.stringify(a) : null);
  }

  function findAnchorElement(anchor) {
    if (!anchor?.file || !docRoot) return null;
    const ef = CSS.escape(anchor.file);
    const line = anchor.line || 1;
    if (anchor.kind === "line") {
      const exact = docRoot.querySelector(`[data-file="${ef}"][data-l="${line}"]`);
      if (exact) return exact;
    } else if (anchor.kind === "block") {
      const matches = docRoot.querySelectorAll(`[data-file="${ef}"][data-l1="${line}"]`);
      if (matches.length) return matches[matches.length - 1];
    }
    return findRenderedForSource(anchor.file, line)?.el || null;
  }

  function computeAnchorDelta(el, anchor) {
    if (!el || !el.isConnected || !docRoot) return 0;
    const er = el.getBoundingClientRect();
    if (er.height <= 0) return 0;
    const paneTop = isSplit ? docRoot.getBoundingClientRect().top : 0;
    const viewH = isSplit ? docRoot.clientHeight : window.innerHeight;
    const desired = anchor.offsetY != null && anchor.offsetY > 48
      ? Math.min(viewH * 0.65, anchor.offsetY)
      : typeof anchor.ratio === "number"
        ? 48 - anchor.ratio * er.height
        : (anchor.offsetY ?? 48);
    return (er.top - paneTop) - desired;
  }

  function scrollByAnchorDelta(delta) {
    if (isSplit) docRoot.scrollTo({ top: Math.max(0, docRoot.scrollTop + delta), behavior: "auto" });
    else window.scrollTo({ top: Math.max(0, window.scrollY + delta), behavior: "auto" });
  }

  function syncAnchorOnce(anchor) {
    if (!anchor || !docRoot) return;
    if (anchor.atTop) {
      if (isSplit) docRoot.scrollTo({ top: 0, behavior: "auto" });
      else window.scrollTo({ top: 0, behavior: "auto" });
      return;
    }
    const el = findAnchorElement(anchor);
    if (!el) return;
    const d = computeAnchorDelta(el, anchor);
    if (Math.abs(d) > 1) scrollByAnchorDelta(d);
  }

  function restoreReadingAnchor(anchor, opts = {}) {
    if (!anchor || !docRoot) return;
    if (anchorRafId) { cancelAnimationFrame(anchorRafId); anchorRafId = 0; }
    const token = ++anchorRestoreSeq;
    lockAnchor(opts.lockMs ?? 450);
    if (anchor.atTop) {
      if (isSplit) docRoot.scrollTo({ top: 0, behavior: "auto" });
      else window.scrollTo({ top: 0, behavior: "auto" });
      return;
    }
    const el = findAnchorElement(anchor);
    if (!el) return;
    scrollByAnchorDelta(computeAnchorDelta(el, anchor));
    let framesLeft = 2;
    const refine = () => {
      anchorRafId = 0;
      if (token !== anchorRestoreSeq || Date.now() >= anchorLockUntil) return;
      const d = computeAnchorDelta(el, anchor);
      if (Math.abs(d) > 3) scrollByAnchorDelta(d);
      if (--framesLeft > 0) anchorRafId = requestAnimationFrame(refine);
    };
    anchorRafId = requestAnimationFrame(refine);
  }

  function setupReadingAnchorTracking() {
    const onScroll = (fromSplit) => {
      if (fromSplit !== isSplit || Date.now() < anchorLockUntil) return;
      clearTimeout(anchorSaveTimer);
      anchorSaveTimer = setTimeout(saveReadingAnchor, 180);
    };
    window.addEventListener("scroll", () => onScroll(false), { passive: true });
    docRoot?.addEventListener("scroll", () => onScroll(true), { passive: true });
    for (const ev of ["wheel", "touchstart", "pointerdown", "keydown"]) {
      window.addEventListener(ev, unlockAnchorByUser, { passive: true });
    }
  }


