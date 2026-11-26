  /* ---------------- 5. 插图双击全屏预览与缩放 ---------------- */
  function setupZoom() {
    const MIN_SCALE = 0.25, MAX_SCALE = 5.0;
    const clamp = (v, a, b) => Math.min(b, Math.max(a, v));

    const box = document.createElement("div");
    box.className = "fig-zoom";
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-modal", "true");
    box.setAttribute("aria-label", "插图预览");
    box.innerHTML =
      '<div class="fig-zoom-stage"><div class="fig-zoom-content"></div></div>' +
      '<div class="fig-zoom-bar ui-bar ui-bar--float">' +
        '<button type="button" class="ui-btn ui-btn--sm" data-act="out" title="缩小 (-)">−</button>' +
        '<input type="range" class="fig-zoom-range" min="25" max="500" step="5" value="100" aria-label="缩放比例">' +
        '<button type="button" class="ui-btn ui-btn--sm fig-zoom-pct" data-act="reset" title="重置为 100% (0)">100%</button>' +
        '<button type="button" class="ui-btn ui-btn--sm" data-act="in" title="放大 (+)">+</button>' +
        '<button type="button" class="ui-btn ui-btn--sm" data-act="reset" title="重置适应视口 (0)">适应</button>' +
        '<button type="button" class="ui-btn ui-btn--sm" data-act="fs" title="切换浏览器全屏">全屏</button>' +
        '<button type="button" class="ui-btn ui-btn--sm" data-act="close" title="关闭 (Esc)">×</button>' +
      '</div>';
    document.body.appendChild(box);

    const stage = box.querySelector(".fig-zoom-stage");
    const content = box.querySelector(".fig-zoom-content");
    const bar = box.querySelector(".fig-zoom-bar");
    const range = box.querySelector(".fig-zoom-range");
    const pctBtn = box.querySelector(".fig-zoom-pct");
    const fsBtn = box.querySelector('[data-act="fs"]');

    let scale = 1, tx = 0, ty = 0;
    let dragging = false, dragMoved = false, suppressClick = false;
    let startX = 0, startY = 0, baseTx = 0, baseTy = 0, activePid = null;

    const isOpen = () => box.classList.contains("open");

    const applyTransform = () => {
      content.style.transform = `translate3d(${tx}px, ${ty}px, 0) scale(${scale})`;
      const pct = Math.round(scale * 100);
      pctBtn.textContent = `${pct}%`;
      range.value = String(pct);
    };

    const setScale = (next, pivotX, pivotY) => {
      const s2 = clamp(next, MIN_SCALE, MAX_SCALE);
      if (s2 === scale) return;
      const ratio = s2 / scale;
      if (typeof pivotX === "number" && typeof pivotY === "number") {
        const r = stage.getBoundingClientRect();
        const ox = pivotX - (r.left + r.width / 2);
        const oy = pivotY - (r.top + r.height / 2);
        tx += (1 - ratio) * (ox - tx);
        ty += (1 - ratio) * (oy - ty);
      } else {
        tx *= ratio;
        ty *= ratio;
      }
      scale = s2;
      applyTransform();
    };

    const stepScale = (dir) => {
      const raw = dir > 0 ? scale * 1.25 : scale / 1.25;
      let snapped = Math.round(raw * 20) / 20;
      if (snapped === scale) snapped = scale + (dir > 0 ? 0.05 : -0.05);
      setScale(snapped);
    };

    const resetView = () => { scale = 1; tx = 0; ty = 0; applyTransform(); };

    const onMove = (e) => {
      if (!dragging || e.pointerId !== activePid) return;
      const dx = e.clientX - startX, dy = e.clientY - startY;
      if (Math.hypot(dx, dy) > 4) dragMoved = true;
      tx = baseTx + dx;
      ty = baseTy + dy;
      applyTransform();
    };

    const endDrag = (e) => {
      if (!dragging || (e && e.pointerId !== undefined && e.pointerId !== activePid)) return;
      dragging = false;
      content.classList.remove("is-dragging");
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", endDrag);
      window.removeEventListener("pointercancel", endDrag);
      try { if (activePid != null) content.releasePointerCapture?.(activePid); } catch {}
      activePid = null;
      if (dragMoved) {
        suppressClick = true;
        setTimeout(() => { suppressClick = false; }, 0);
      }
      dragMoved = false;
    };

    const syncFsBtn = () => {
      const on = document.fullscreenElement === box;
      fsBtn.textContent = on ? "退出全屏" : "全屏";
      fsBtn.classList.toggle("is-active", on);
    };

    const toggleFs = () => {
      try {
        if (document.fullscreenElement === box) Promise.resolve(document.exitFullscreen?.()).catch(() => {});
        else if (box.requestFullscreen) Promise.resolve(box.requestFullscreen()).catch(() => {});
      } catch {}
    };

    const close = () => {
      if (!isOpen()) return;
      endDrag();
      box.classList.remove("open");
      content.innerHTML = "";
      if (document.fullscreenElement === box) {
        try { Promise.resolve(document.exitFullscreen?.()).catch(() => {}); } catch {}
      }
    };

    const openTarget = (el) => {
      content.innerHTML = "";
      const rect = el.getBoundingClientRect();
      let ar = (rect.width > 0 && rect.height > 0) ? rect.width / rect.height : 1.6;
      if (el.tagName.toLowerCase() === "svg") {
        const clone = el.cloneNode(true);
        clone.removeAttribute("id");
        clone.querySelectorAll("[id]").forEach((n) => n.removeAttribute("id"));
        const vb = clone.getAttribute("viewBox");
        if (vb) {
          const parts = vb.trim().split(/[\s,]+/).map(Number);
          if (parts.length === 4 && parts[2] > 0 && parts[3] > 0) ar = parts[2] / parts[3];
        } else if (rect.width > 0 && rect.height > 0) {
          clone.setAttribute("viewBox", `0 0 ${rect.width} ${rect.height}`);
        }
        clone.removeAttribute("width");
        clone.removeAttribute("height");
        clone.style.width = "";
        clone.style.height = "";
        clone.style.maxWidth = "";
        clone.style.maxHeight = "";
        clone.style.margin = "";
        content.appendChild(clone);
      } else {
        const big = document.createElement("img");
        big.src = el.currentSrc || el.src;
        big.alt = el.alt || "";
        big.draggable = false;
        if (el.naturalWidth && el.naturalHeight) ar = el.naturalWidth / el.naturalHeight;
        big.addEventListener("load", () => {
          if (big.naturalWidth && big.naturalHeight) {
            box.style.setProperty("--ar", String(big.naturalWidth / big.naturalHeight));
          }
        }, { once: true });
        content.appendChild(big);
      }
      box.style.setProperty("--ar", String(ar));
      resetView();
      syncFsBtn();
      box.classList.add("open");
      window.getSelection?.()?.removeAllRanges?.();
    };

    content.addEventListener("pointerdown", (e) => {
      if (!isOpen() || e.button !== 0) return;
      e.preventDefault();
      dragging = true; dragMoved = false; activePid = e.pointerId;
      startX = e.clientX; startY = e.clientY; baseTx = tx; baseTy = ty;
      content.classList.add("is-dragging");
      try { content.setPointerCapture?.(e.pointerId); } catch {}
      window.addEventListener("pointermove", onMove);
      window.addEventListener("pointerup", endDrag);
      window.addEventListener("pointercancel", endDrag);
    });

    box.addEventListener("click", (e) => {
      if (!isOpen() || suppressClick || bar.contains(e.target)) return;
      if (e.target === box || e.target === stage) close();
    });

    bar.addEventListener("click", (e) => {
      e.stopPropagation();
      const btn = e.target.closest?.("button[data-act]");
      if (!btn) return;
      const act = btn.dataset.act;
      if (act === "in") stepScale(1);
      else if (act === "out") stepScale(-1);
      else if (act === "reset") resetView();
      else if (act === "fs") toggleFs();
      else if (act === "close") close();
    });

    range.addEventListener("input", () => setScale(Number(range.value) / 100));

    box.addEventListener("wheel", (e) => {
      if (!isOpen()) return;
      e.preventDefault();
      const dy = e.deltaMode === 1 ? e.deltaY * 24 : e.deltaY;
      if (!dy) return;
      setScale(scale * Math.exp(-clamp(dy, -160, 160) * 0.0018), e.clientX, e.clientY);
    }, { passive: false });

    document.addEventListener("dblclick", (e) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (box.contains(e.target)) {
        if (!bar.contains(e.target) && (e.target === box || e.target === stage)) close();
        return;
      }
      let el = e.target.closest?.("figure.fig img, figure.fig svg, main.doc-pane img");
      if (!el) return;
      if (el.tagName.toLowerCase() === "svg") {
        if (e.target.closest?.("a") || el.closest?.("figcaption")) return;
        const fig = el.closest("figure.fig");
        while (el.parentElement && fig?.contains(el.parentElement)) {
          const up = el.parentElement.closest("svg");
          if (up && fig.contains(up)) el = up;
          else break;
        }
      }
      e.preventDefault();
      openTarget(el);
    });

    document.addEventListener("keydown", (e) => {
      if (!isOpen()) return;
      if (e.key === "Escape") { e.preventDefault(); close(); return; }
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.key === "+" || e.key === "=") { e.preventDefault(); stepScale(1); }
      else if (e.key === "-" || e.key === "_") { e.preventDefault(); stepScale(-1); }
      else if (e.key === "0") { e.preventDefault(); resetView(); }
    });

    document.addEventListener("fullscreenchange", syncFsBtn);
  }

