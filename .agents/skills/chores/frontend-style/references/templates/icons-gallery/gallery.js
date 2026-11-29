/* ChatGPT Minimal 离线交互式图标图鉴脚本（兼容 http:// 与 file://，零硬编码色值，纯 DOM API 构建） */
(function (global) {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";
  const DEFAULT_SIZE = 18;
  const DEFAULT_STROKE = 1.75;

  function escapeXml(value) {
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/"/g, "&quot;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
  }

  function ensureIconRuntime(iconDefs) {
    if (global.FrontendStyleIcons && customElements.get("fs-icon")) {
      return global.FrontendStyleIcons;
    }

    function createIcon(name, opts) {
      const def = iconDefs[name];
      if (!def) return null;
      const cfg = opts || {};
      const size = cfg.size != null ? cfg.size : DEFAULT_SIZE;
      const strokeWidth = cfg.strokeWidth != null ? cfg.strokeWidth : (def.strokeWidth || DEFAULT_STROKE);
      const className = cfg.className ? "fs-icon " + String(cfg.className).trim() : "fs-icon";
      const label = cfg.label ? String(cfg.label).trim() : "";

      const svg = document.createElementNS(SVG_NS, "svg");
      svg.setAttribute("xmlns", SVG_NS);
      svg.setAttribute("viewBox", def.viewBox || "0 0 24 24");
      svg.setAttribute("width", String(size));
      svg.setAttribute("height", String(size));
      svg.setAttribute("fill", "none");
      svg.setAttribute("stroke", "currentColor");
      svg.setAttribute("stroke-width", String(strokeWidth));
      svg.setAttribute("stroke-linecap", "round");
      svg.setAttribute("stroke-linejoin", "round");
      svg.setAttribute("class", className);
      if (label) {
        svg.setAttribute("role", "img");
        svg.setAttribute("aria-label", label);
      } else {
        svg.setAttribute("aria-hidden", "true");
        svg.setAttribute("focusable", "false");
      }

      for (const item of def.elements) {
        const el = document.createElementNS(SVG_NS, item[0]);
        const attrs = item[1];
        for (const key of Object.keys(attrs)) {
          el.setAttribute(key, String(attrs[key]));
        }
        svg.appendChild(el);
      }
      return svg;
    }

    function getIconSvg(name, opts) {
      const def = iconDefs[name];
      if (!def) return "";
      const cfg = opts || {};
      const size = cfg.size != null ? cfg.size : DEFAULT_SIZE;
      const strokeWidth = cfg.strokeWidth != null ? cfg.strokeWidth : (def.strokeWidth || DEFAULT_STROKE);
      const className = cfg.className ? "fs-icon " + String(cfg.className).trim() : "fs-icon";
      const label = cfg.label ? String(cfg.label).trim() : "";
      const aria = label
        ? 'role="img" aria-label="' + escapeXml(label) + '"'
        : 'aria-hidden="true" focusable="false"';
      const inner = def.elements
        .map((item) => {
          const attrs = Object.keys(item[1])
            .map((k) => k + '="' + escapeXml(item[1][k]) + '"')
            .join(" ");
          return "<" + item[0] + " " + attrs + " />";
        })
        .join("");
      return (
        '<svg xmlns="' +
        SVG_NS +
        '" viewBox="' +
        escapeXml(def.viewBox || "0 0 24 24") +
        '" width="' +
        escapeXml(size) +
        '" height="' +
        escapeXml(size) +
        '" fill="none" stroke="currentColor" stroke-width="' +
        escapeXml(strokeWidth) +
        '" stroke-linecap="round" stroke-linejoin="round" class="' +
        escapeXml(className) +
        '" ' +
        aria +
        ">" +
        inner +
        "</svg>"
      );
    }

    function listIcons() {
      return Object.keys(iconDefs);
    }

    if (typeof HTMLElement !== "undefined" && typeof customElements !== "undefined" && !customElements.get("fs-icon")) {
      class FsIconElement extends HTMLElement {
        static get observedAttributes() {
          return ["name", "size", "stroke-width", "label"];
        }
        connectedCallback() {
          this.render();
        }
        attributeChangedCallback() {
          this.render();
        }
        render() {
          const name = this.getAttribute("name") || "";
          const size = this.getAttribute("size") || DEFAULT_SIZE;
          const strokeWidth = this.getAttribute("stroke-width") || DEFAULT_STROKE;
          const label = this.getAttribute("label") || "";
          const svg = createIcon(name, { size, strokeWidth, label });
          while (this.firstChild) {
            this.removeChild(this.firstChild);
          }
          if (svg) {
            this.appendChild(svg);
          }
        }
      }
      customElements.define("fs-icon", FsIconElement);
    }

    const api = { ICONS: iconDefs, createIcon, getIconSvg, listIcons };
    global.FrontendStyleIcons = api;
    return api;
  }

  function copyText(text) {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      return navigator.clipboard.writeText(text).catch(() => fallbackCopy(text));
    }
    return fallbackCopy(text);
  }

  function fallbackCopy(text) {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    try {
      document.execCommand("copy");
    } finally {
      document.body.removeChild(area);
    }
    return Promise.resolve();
  }

  function buildSnippet(icon, mode, size, runtime) {
    if (mode === "button") {
      const pos = icon.navIconOnly ? "bottom" : "top";
      return (
        '<button class="fs-icon-btn" type="button" data-fs-tooltip="' +
        icon.label +
        '" data-fs-tooltip-pos="' +
        pos +
        '" aria-label="' +
        icon.label +
        '"><fs-icon name="' +
        icon.name +
        '" size="' +
        size +
        '"></fs-icon></button>'
      );
    }
    if (mode === "svg") {
      return runtime.getIconSvg(icon.name, { size });
    }
    return '<fs-icon name="' + icon.name + '" size="' + size + '"></fs-icon>';
  }

  function initGallery() {
    const bundle = global.__FS_GALLERY_BUNDLE__;
    if (!bundle || !bundle.manifest || !bundle.icons) {
      return;
    }
    const manifest = bundle.manifest;
    const runtime = ensureIconRuntime(bundle.icons);

    const state = {
      category: "all",
      query: "",
      size: 24,
      copyMode: "tag",
      demoTooltipsOpen: new URLSearchParams(global.location.search).get("demo-tooltips") === "1",
    };

    const badgeTotal = document.getElementById("badge-total");
    const summaryEl = document.getElementById("catalog-summary");
    const pillsEl = document.getElementById("category-pills");
    const catalogEl = document.getElementById("icon-catalog");
    const searchInput = document.getElementById("search-input");
    const clearBtn = document.getElementById("btn-clear-search");
    const toggleTooltipsBtn = document.getElementById("btn-toggle-tooltips");
    const demoTargets = Array.from(document.querySelectorAll(".demo-tip-target"));
    const toastEl = document.getElementById("copy-toast");
    const toastMsgEl = document.getElementById("copy-toast-msg");
    const toastCodeEl = document.getElementById("copy-toast-code");
    let toastTimer = 0;

    if (badgeTotal) {
      badgeTotal.textContent = manifest.totalIcons + " 枚";
    }

    function showToast(msg, code) {
      if (!toastEl) return;
      toastMsgEl.textContent = msg;
      toastCodeEl.textContent = code;
      toastEl.classList.add("is-visible");
      global.clearTimeout(toastTimer);
      toastTimer = global.setTimeout(() => {
        toastEl.classList.remove("is-visible");
      }, 2200);
    }

    function applyDemoTooltips() {
      for (const el of demoTargets) {
        el.classList.toggle("is-tooltip-open", state.demoTooltipsOpen);
      }
      if (toggleTooltipsBtn) {
        toggleTooltipsBtn.classList.toggle("is-active", state.demoTooltipsOpen);
        toggleTooltipsBtn.setAttribute("aria-pressed", state.demoTooltipsOpen ? "true" : "false");
        const labelSpan = toggleTooltipsBtn.querySelector("span");
        if (labelSpan) {
          labelSpan.textContent = state.demoTooltipsOpen ? "收起悬浮提示" : "展开悬浮提示";
        }
      }
    }

    if (toggleTooltipsBtn) {
      toggleTooltipsBtn.addEventListener("click", () => {
        state.demoTooltipsOpen = !state.demoTooltipsOpen;
        applyDemoTooltips();
      });
    }
    applyDemoTooltips();

    for (const btn of document.querySelectorAll("[data-size]")) {
      btn.addEventListener("click", () => {
        state.size = Number(btn.getAttribute("data-size")) || 24;
        for (const b of document.querySelectorAll("[data-size]")) {
          b.classList.toggle("is-active", b === btn);
        }
        for (const iconEl of catalogEl.querySelectorAll(".icon-stage fs-icon")) {
          iconEl.setAttribute("size", String(state.size));
        }
      });
    }

    for (const btn of document.querySelectorAll("[data-copy-mode]")) {
      btn.addEventListener("click", () => {
        state.copyMode = btn.getAttribute("data-copy-mode") || "tag";
        for (const b of document.querySelectorAll("[data-copy-mode]")) {
          b.classList.toggle("is-active", b === btn);
        }
      });
    }

    function renderPills() {
      while (pillsEl.firstChild) pillsEl.removeChild(pillsEl.firstChild);
      const items = [
        { id: "all", label: "全部", count: manifest.totalIcons },
        ...manifest.categories.map((c) => ({ id: c.id, label: c.label, count: c.count })),
      ];
      for (const item of items) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "cat-pill" + (state.category === item.id ? " is-active" : "");
        btn.setAttribute("role", "tab");
        btn.setAttribute("aria-selected", state.category === item.id ? "true" : "false");
        const label = document.createElement("span");
        label.textContent = item.label;
        const count = document.createElement("span");
        count.className = "cat-pill-count";
        count.textContent = String(item.count);
        btn.appendChild(label);
        btn.appendChild(count);
        btn.addEventListener("click", () => {
          state.category = item.id;
          renderPills();
          renderCatalog();
        });
        pillsEl.appendChild(btn);
      }
    }

    function matchesQuery(icon, q) {
      if (!q) return true;
      const needle = q.toLowerCase();
      if (icon.name.toLowerCase().includes(needle)) return true;
      if (icon.label.toLowerCase().includes(needle)) return true;
      if (icon.category.toLowerCase().includes(needle)) return true;
      return (icon.keywords || []).some((kw) => String(kw).toLowerCase().includes(needle));
    }

    function createCard(icon) {
      const card = document.createElement("button");
      card.type = "button";
      card.className = "icon-card";
      card.setAttribute("data-icon-name", icon.name);
      card.setAttribute("aria-label", icon.name + " " + icon.label + "，点击复制代码");

      if (icon.navIconOnly) {
        const navTag = document.createElement("span");
        navTag.className = "icon-card-nav-tag";
        navTag.textContent = "NAV";
        card.appendChild(navTag);
      }

      const stage = document.createElement("span");
      stage.className = "icon-stage";
      const iconEl = document.createElement("fs-icon");
      iconEl.setAttribute("name", icon.name);
      iconEl.setAttribute("size", String(state.size));
      stage.appendChild(iconEl);
      card.appendChild(stage);

      const meta = document.createElement("span");
      meta.className = "icon-meta";
      const nameEl = document.createElement("span");
      nameEl.className = "icon-name";
      nameEl.textContent = icon.name;
      const labelEl = document.createElement("span");
      labelEl.className = "icon-label";
      labelEl.textContent = icon.label;
      meta.appendChild(nameEl);
      meta.appendChild(labelEl);
      card.appendChild(meta);

      card.addEventListener("click", () => {
        const snippet = buildSnippet(icon, state.copyMode, state.size, runtime);
        copyText(snippet).then(() => {
          card.classList.add("is-copied");
          showToast("已复制 " + icon.name, snippet);
          global.setTimeout(() => card.classList.remove("is-copied"), 900);
        });
      });
      return card;
    }

    function renderCatalog() {
      while (catalogEl.firstChild) catalogEl.removeChild(catalogEl.firstChild);
      const q = state.query.trim();
      const filtered = manifest.icons.filter((icon) => {
        if (state.category !== "all" && icon.category !== state.category) return false;
        return matchesQuery(icon, q);
      });

      if (summaryEl) {
        if (!q && state.category === "all") {
          summaryEl.textContent =
            "共 " + manifest.totalIcons + " 枚图标，覆盖 " + manifest.categories.length + " 大高频工程与交互场景。";
        } else {
          summaryEl.textContent = "当前匹配 " + filtered.length + " / " + manifest.totalIcons + " 枚图标。";
        }
      }

      if (filtered.length === 0) {
        const empty = document.createElement("div");
        empty.className = "empty-state";
        empty.textContent = "未找到匹配「" + q + "」的图标，试试搜索 arrow、3d、play 或中文词。";
        catalogEl.appendChild(empty);
        return;
      }

      const catMap = new Map(manifest.categories.map((c) => [c.id, c]));
      const groupOrder =
        state.category === "all" ? manifest.categories.map((c) => c.id) : [state.category];

      for (const catId of groupOrder) {
        const groupIcons = filtered.filter((ic) => ic.category === catId);
        if (groupIcons.length === 0) continue;
        const catInfo = catMap.get(catId) || { id: catId, label: catId };

        const section = document.createElement("section");
        section.className = "catalog-group";

        const header = document.createElement("div");
        header.className = "group-header";

        const titleWrap = document.createElement("div");
        titleWrap.className = "group-title-wrap";
        const h3 = document.createElement("h3");
        h3.className = "group-title";
        h3.textContent = catInfo.label;
        const badge = document.createElement("span");
        badge.className = "fs-badge";
        badge.textContent = catInfo.id + " · " + groupIcons.length;
        titleWrap.appendChild(h3);
        titleWrap.appendChild(badge);
        header.appendChild(titleWrap);

        if (catId === "navigation") {
          const hint = document.createElement("span");
          hint.className = "group-hint";
          hint.textContent = "全类标记 navIconOnly：导航按钮严禁硬挤文字，统一纯图标 + Hover Tooltip";
          header.appendChild(hint);
        }

        const grid = document.createElement("div");
        grid.className = "icon-grid";
        for (const ic of groupIcons) {
          grid.appendChild(createCard(ic));
        }

        section.appendChild(header);
        section.appendChild(grid);
        catalogEl.appendChild(section);
      }
    }

    if (searchInput) {
      searchInput.addEventListener("input", () => {
        state.query = searchInput.value || "";
        if (clearBtn) clearBtn.hidden = state.query.length === 0;
        renderCatalog();
      });
    }

    if (clearBtn && searchInput) {
      clearBtn.addEventListener("click", () => {
        searchInput.value = "";
        state.query = "";
        clearBtn.hidden = true;
        searchInput.focus();
        renderCatalog();
      });
    }

    renderPills();
    renderCatalog();
  }

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", initGallery);
    } else {
      initGallery();
    }
  }
})(typeof globalThis !== "undefined" ? globalThis : window);
