/* 多级虚拟文件夹内联重命名与 Pointer Events 拖拽（支持论文跨级移动与文件夹嵌套/提回顶层） */
(() => {
  "use strict";
  const SF = window.HTD?.ShellFolders;
  if (!SF) return;

  function startInlineRename(tabsEl, fid, onRender) {
    const f = SF.getState().folders.find((x) => x.id === fid);
    const nameEl = tabsEl?.querySelector(`.sh-folder-hd[data-fid="${CSS.escape(fid)}"] .sh-folder-name`);
    if (!f || !nameEl) return;
    const inp = Object.assign(document.createElement("input"), { className: "sh-rename-in ui-input", value: f.name });
    nameEl.replaceWith(inp);
    inp.focus();
    inp.select();
    let done = false;
    const finish = (commit) => {
      if (done) return;
      done = true;
      if (commit && inp.value.trim()) SF.rename(fid, inp.value.trim());
      onRender();
    };
    inp.addEventListener("keydown", (e) => {
      e.stopPropagation();
      if (e.key === "Enter") finish(true);
      else if (e.key === "Escape") finish(false);
    });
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
        if (fHd) return { type: "folder", fid: fHd.dataset.fid, el: fHd.closest(".sh-folder[data-fid]") || fHd };
        if (tab && tab.dataset.id !== drag.id) return { type: "before-paper", id: tab.dataset.id, el: tab };
        if (fEl) return { type: "folder", fid: fEl.dataset.fid, el: fEl };
        if (rDrop || hit === tabsEl) return { type: "root", el: rDrop || tabsEl };
      } else if (drag.kind === "folder") {
        if (fHd) {
          const tfid = fHd.dataset.fid;
          if (tfid && tfid !== drag.id && !SF.isDescendant(drag.id, tfid)) {
            return { type: "nest-folder", fid: tfid, el: fHd };
          }
          return null;
        }
        if (rDrop || hit === tabsEl) return { type: "root-folder", el: rDrop || tabsEl };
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
      if (tgt.type === "folder") changed = SF.movePaperToFolder(d.id, tgt.fid);
      else if (tgt.type === "before-paper") changed = SF.movePaperBefore(d.id, tgt.id);
      else if (tgt.type === "root") changed = SF.movePaperToRoot(d.id);
      else if (tgt.type === "nest-folder") changed = SF.moveFolderToFolder(d.id, tgt.fid);
      else if (tgt.type === "root-folder") changed = SF.moveFolderToRoot(d.id);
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

  Object.assign(SF, { startInlineRename, bindDnD });
})();
