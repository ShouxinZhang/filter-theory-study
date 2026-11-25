  /* ---------------- 1. 右侧 #doc-root 块级无闪烁热刷新 ---------------- */
  let liveVer = -1, rawChildren = [], liveReady = false;
  let lastSelfSavedMtime = 0;

  const parseHtmlChildren = (htmlText) => {
    const tpl = document.createElement("template");
    tpl.innerHTML = htmlText;
    return Array.from(tpl.content.children).map((e) => e.outerHTML);
  };
  const stripLineAttrs = (h) => h.replace(/\sdata-l[12]?="[^"]*"/g, "");

  async function fetchRawChildren() {
    const res = await fetch(api("__raw"), { cache: "no-store" });
    return parseHtmlChildren(await res.text());
  }

  function showErrBanner(msg) {
    if (!errBanner) {
      errBanner = document.createElement("pre");
      errBanner.className = "live-err";
      document.body.appendChild(errBanner);
    }
    errBanner.textContent = msg || "";
    errBanner.style.display = msg ? "block" : "none";
  }

  function makeNodes(htmlList) {
    const tpl = document.createElement("template");
    tpl.innerHTML = htmlList.join("");
    return Array.from(tpl.content.children);
  }

  function copyLineData(dst, src) {
    for (const k of ["file", "l", "l1", "l2"]) {
      if (src.dataset[k] != null) dst.dataset[k] = src.dataset[k];
      else delete dst.dataset[k];
    }
  }

  function syncLineAttrsInPlace(curEl, newHtml) {
    const fresh = makeNodes([newHtml])[0];
    if (!fresh || fresh.tagName !== curEl.tagName) return false;
    copyLineData(curEl, fresh);
    const sel = "[data-l],[data-l1],[data-l2]";
    const a = curEl.querySelectorAll(sel), b = fresh.querySelectorAll(sel);
    if (a.length !== b.length) return false;
    for (let i = 0; i < a.length; i++) {
      if (a[i].tagName !== b[i].tagName) return false;
      copyLineData(a[i], b[i]);
    }
    return true;
  }

  function captureViewportRef(curNodes) {
    const scrolled = isSplit ? docRoot.scrollTop : window.scrollY;
    if (scrolled < 8) return null;
    const paneTop = isSplit ? docRoot.getBoundingClientRect().top : 0;
    const refY = paneTop + 12;
    const list = [];
    for (let i = 0; i < curNodes.length; i++) {
      const r = curNodes[i].getBoundingClientRect();
      if (r.height > 0 && r.bottom > refY) {
        list.push({ node: curNodes[i], top: r.top });
        if (list.length >= 3) break;
      }
    }
    return list.length ? list : null;
  }

  function compensateViewportRef(refs) {
    if (!refs) return;
    const keep = refs.find((x) => x.node.isConnected);
    if (!keep) return;
    const dy = keep.node.getBoundingClientRect().top - keep.top;
    if (Math.abs(dy) < 1) return;
    if (isSplit) docRoot.scrollTop += dy;
    else window.scrollBy(0, dy);
  }

  async function patchDocRoot(fromExternal) {
    if (!docRoot) return;
    const next = await fetchRawChildren();
    const curNodes = Array.from(docRoot.children);
    const vpRefs = captureViewportRef(curNodes);
    if (rawChildren.length !== curNodes.length) {
      docRoot.innerHTML = next.join("");
      rawChildren = next;
      if (window.MathJax?.typesetPromise) await MathJax.typesetPromise([docRoot]);
      window.dispatchEvent(new CustomEvent("doc:patched"));
      if (isSplit && linkSync) updatePeerIndicator(false);
      return;
    }

    const added = [], gone = [];
    const rawNorm = rawChildren.map(stripLineAttrs);
    const nextNorm = next.map(stripLineAttrs);
    const slots = [
      { match: (h) => h.startsWith('<nav class="toc"'), keepCollapse: true },
      { match: (h) => h.startsWith('<ol class="refs"') },
      { match: (h) => h.startsWith('<section class="footnotes"') },
    ];
    for (const slot of slots) {
      const iOld = rawChildren.findIndex(slot.match);
      const iNew = next.findIndex(slot.match);
      const aligned = iOld >= 0 && iNew >= 0 && (iOld === iNew || rawChildren.length - iOld === next.length - iNew);
      if (!aligned || rawChildren[iOld] === next[iNew]) continue;
      if (rawNorm[iOld] === nextNorm[iNew] && syncLineAttrsInPlace(curNodes[iOld], next[iNew])) {
        rawChildren[iOld] = next[iNew];
        continue;
      }
      const n = makeNodes([next[iNew]])[0];
      if (slot.keepCollapse && curNodes[iOld].classList.contains("is-collapsed")) n.classList.add("is-collapsed");
      gone.push(curNodes[iOld]);
      curNodes[iOld].replaceWith(n);
      curNodes[iOld] = n;
      added.push(n);
      rawChildren[iOld] = next[iNew];
      rawNorm[iOld] = nextNorm[iNew];
    }

    let p = 0;
    while (p < rawNorm.length && p < nextNorm.length && rawNorm[p] === nextNorm[p]) {
      if (rawChildren[p] !== next[p] && !syncLineAttrsInPlace(curNodes[p], next[p])) break;
      p++;
    }
    let s = 0;
    while (s < rawNorm.length - p && s < nextNorm.length - p) {
      const oi = rawNorm.length - 1 - s, ni = nextNorm.length - 1 - s;
      if (rawNorm[oi] !== nextNorm[ni]) break;
      if (rawChildren[oi] !== next[ni] && !syncLineAttrsInPlace(curNodes[oi], next[ni])) break;
      s++;
    }

    const oldMid = curNodes.slice(p, curNodes.length - s);
    const newMid = next.slice(p, next.length - s);
    const tailAnchor = curNodes[curNodes.length - s] || null;

    if (oldMid.length === newMid.length) {
      oldMid.forEach((node, i) => {
        if (rawChildren[p + i] === newMid[i]) return;
        if (rawNorm[p + i] === nextNorm[p + i] && syncLineAttrsInPlace(node, newMid[i])) return;
        const m = makeNodes([newMid[i]])[0];
        node.replaceWith(m);
        gone.push(node);
        added.push(m);
      });
    } else {
      const fresh = makeNodes(newMid);
      oldMid.forEach((n) => { n.remove(); gone.push(n); });
      fresh.forEach((n) => { docRoot.insertBefore(n, tailAnchor); added.push(n); });
    }
    rawChildren = next;

    let jumpedExternal = false;
    if (added.length) {
      window.MathJax?.typesetClear?.(gone);
      if (window.MathJax?.typesetPromise) await MathJax.typesetPromise(added);
      if (fromExternal && !isSplit) {
        const r = added[0].getBoundingClientRect();
        if (r.bottom < 0 || r.top > window.innerHeight) {
          added[0].scrollIntoView({ behavior: "smooth", block: "center" });
          jumpedExternal = true;
        }
      }
      added.forEach((n) => n.classList.add("live-new"));
      setTimeout(() => added.forEach((n) => n.classList.remove("live-new")), 1400);
    }
    if (!jumpedExternal) compensateViewportRef(vpRefs);
    window.dispatchEvent(new CustomEvent("doc:patched"));
    if (isSplit && linkSync) updatePeerIndicator(false);
  }

  function isSelfSaveEvent(data) {
    if (data.source === "web" || data.source === "self") return true;
    const ch = Array.isArray(data.changed) ? data.changed : [];
    const mtimes = data.mtimes && typeof data.mtimes === "object" ? data.mtimes : null;
    if (mtimes && curFile && ch.length === 1 && ch[0] === curFile) {
      const sm = mtimes[curFile];
      if (sm != null && (String(sm) === String(baseMtime) || String(sm) === String(lastSelfSavedMtime))) return true;
    }
    if (lastSelfSavedFile && Date.now() - lastSelfSaveAt < 3000 && ch.length === 1 && ch[0] === lastSelfSavedFile) {
      return !mtimes || mtimes[lastSelfSavedFile] == null || String(mtimes[lastSelfSavedFile]) === String(lastSelfSavedMtime);
    }
    return false;
  }

  async function liveLoop() {
    for (;;) {
      try {
        const res = await fetch(api(`__live?v=${liveVer}`), { cache: "no-store" });
        const data = await res.json();
        if (data.v === liveVer) continue;
        const isFirst = liveVer < 0;
        liveVer = data.v;
        showErrBanner(data.err);
        if (isFirst) continue;

        const selfSave = isSelfSaveEvent(data);
        const ch = Array.isArray(data.changed) ? data.changed : [];
        if (isSplit && curFile && ch.includes(curFile)) {
          const srvMtime = data.mtimes?.[curFile];
          const sameMtime = srvMtime != null && (String(srvMtime) === String(baseMtime) || String(srvMtime) === String(lastSelfSavedMtime));
          if (!sameMtime && !selfSave) await syncExternalFileIfClean();
        }

        if (!data.err) {
          if (!liveReady && rawInitPromise) await rawInitPromise;
          if (liveReady) await patchDocRoot(!selfSave && !isSplit);
          else location.reload();
        }
      } catch {
        await new Promise((r) => setTimeout(r, 1000));
      }
    }
  }

  async function syncExternalFileIfClean() {
    try {
      const r = await fetch(api(`__api/file?path=${encodeURIComponent(curFile)}`), { cache: "no-store" });
      if (!r.ok) return;
      const d = await r.json();
      if (String(d.mtime_ns) === String(baseMtime) || String(d.mtime_ns) === String(lastSelfSavedMtime)) return;
      if (!isDirty) {
        diskContent = d.content;
        baseMtime = d.mtime_ns;
        const keepPos = edTa.selectionStart;
        edTa.value = d.content;
        edTa.setSelectionRange(Math.min(keepPos, d.content.length), Math.min(keepPos, d.content.length));
        recomputeSearchHits();
        renderBackdrop();
        setStatus(`已同步外部修改：${curFile}`);
      } else {
        setStatus(`⚠ 磁盘文件已被外部修改（保存时将提示合并选择）`);
      }
    } catch {}
  }
