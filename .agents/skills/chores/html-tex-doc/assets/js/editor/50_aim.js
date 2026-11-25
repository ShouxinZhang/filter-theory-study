  /* ---------------- 5. 右侧按住 Ctrl 悬停瞄准镜与反向同步 ---------------- */
  let aimedEl = null;

  function extractClickProbe(clientX, clientY) {
    try {
      let node = null, off = 0;
      if (document.caretRangeFromPoint) {
        const rg = document.caretRangeFromPoint(clientX, clientY);
        if (rg) { node = rg.startContainer; off = rg.startOffset; }
      } else if (document.caretPositionFromPoint) {
        const pos = document.caretPositionFromPoint(clientX, clientY);
        if (pos) { node = pos.offsetNode; off = pos.offset; }
      }
      if (node && node.nodeType === Node.TEXT_NODE) {
        const txt = node.nodeValue || "";
        const s = Math.max(0, off - 3);
        const snippet = txt.slice(s, s + 9).trim();
        if (snippet.length >= 2) return snippet;
      }
    } catch {}
    return "";
  }

  function resolveRightTarget(el, preferWrapper = false) {
    if (!el || !docRoot?.contains(el)) return null;
    // 若点击在独立 TeX 图/算法内部，默认跳往对应 .tex 源文件（按住 Shift 则跳往引用它的 .md 行）
    const figTex = el.closest("figure[data-tex]");
    if (figTex && !preferWrapper && !el.closest("figcaption")) {
      return {
        el: figTex,
        file: figTex.dataset.tex,
        line: 1,
        l1: 1,
        l2: 1,
        badge: `${figTex.dataset.tex}（Ctrl+Shift+单击 跳至调用处）`,
      };
    }
    const fine = el.closest("[data-file][data-l]");
    const block = el.closest("[data-file][data-l1]");
    const chosen = fine || block;
    if (!chosen) return null;
    const file = chosen.dataset.file;
    const line = Number(chosen.dataset.l || chosen.dataset.l1 || 1);
    const l1 = Number(chosen.dataset.l1 || line);
    const l2 = Number(chosen.dataset.l2 || line);
    const rangeStr = l1 === l2 ? `${line}` : `${line} (${l1}-${l2})`;
    return { el: chosen, file, line, l1, l2, badge: `${file} : ${rangeStr}` };
  }

  async function triggerInverseSync(e) {
    const info = resolveRightTarget(e.target, e.shiftKey);
    if (!info) return;
    e.preventDefault();
    e.stopPropagation();
    clearAim();
    const probe = extractClickProbe(e.clientX, e.clientY);
    const ok = !isSplit
      ? await setSplitMode(true, {
        skipAnchorSync: true,
        targetFile: info.file,
        targetLine: info.line,
        probeText: probe,
      })
      : await openFile(info.file, info.line, probe);
    if (ok) {
      ensureRightElVisible(info.el, 0.4);
      flashPairedHighlight(info.el, info.l1, info.l2, false);
      setStatus(`反向对齐 → ${info.file}:${info.line}`);
    }
  }

  function clearAim() {
    if (aimedEl) { aimedEl.classList.remove("sync-aim"); aimedEl = null; }
    if (aimBadge) aimBadge.classList.remove("show");
  }

  function setupRightPaneSyncEvents() {
    aimBadge = document.createElement("div");
    aimBadge.className = "sync-aim-badge ui-badge";
    document.body.appendChild(aimBadge);

    document.addEventListener("keydown", (e) => {
      if (e.key === "Control" || e.key === "Meta") docRoot?.classList.add("ctrl-aiming");
    });
    document.addEventListener("keyup", (e) => {
      if (e.key === "Control" || e.key === "Meta") {
        docRoot?.classList.remove("ctrl-aiming");
        clearAim();
      }
    });
    window.addEventListener("blur", () => {
      docRoot?.classList.remove("ctrl-aiming");
      clearAim();
    });

    docRoot.addEventListener("pointermove", (e) => {
      if (!(e.ctrlKey || e.metaKey)) {
        if (aimedEl) clearAim();
        return;
      }
      docRoot?.classList.add("ctrl-aiming");
      const info = resolveRightTarget(e.target, e.shiftKey);
      if (!info) { clearAim(); return; }
      if (aimedEl !== info.el) {
        if (aimedEl) aimedEl.classList.remove("sync-aim");
        aimedEl = info.el;
        aimedEl.classList.add("sync-aim");
      }
      aimBadge.textContent = `${info.badge} · 单击定位`;
      aimBadge.style.left = `${Math.min(window.innerWidth - 240, e.clientX + 14)}px`;
      aimBadge.style.top = `${Math.min(window.innerHeight - 36, e.clientY + 16)}px`;
      aimBadge.classList.add("show");
    });

    docRoot.addEventListener("pointerleave", clearAim);

    // Capture 阶段拦截 Ctrl+Click 或 Alt+Click，确保即使点击在链接或公式上也精准反向跳转
    docRoot.addEventListener("click", (e) => {
      if ((e.ctrlKey || e.metaKey || e.altKey) && e.button === 0) {
        triggerInverseSync(e);
      }
    }, true);

    window.addEventListener("toc:ctrl-jump", async (ev) => {
      const target = ev.detail?.target;
      if (!target) return;
      const info = resolveRightTarget(target, false);
      if (!info) return;
      clearAim();
      const ok = !isSplit
        ? await setSplitMode(true, { skipAnchorSync: true, targetFile: info.file, targetLine: info.line })
        : await openFile(info.file, info.line);
      if (ok) {
        ensureRightElVisible(info.el, 0.4);
        flashPairedHighlight(info.el, info.l1, info.l2, false);
        setStatus(`目录对齐 → ${info.file}:${info.line}`);
      }
    });
  }

