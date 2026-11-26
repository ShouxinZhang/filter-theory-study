/* L1 -> L4 跨介质令牌桥接器：让 Canvas / SVG / 游戏渲染器直接消费 CSS Design Tokens（零依赖，支持 file://） */
(function (global) {
  "use strict";

  function readVar(styles, name, fallback) {
    const val = styles.getPropertyValue(name);
    const trimmed = val ? val.trim() : "";
    return trimmed || fallback;
  }

  function readNumber(styles, name, fallback) {
    const parsed = Number.parseFloat(readVar(styles, name, ""));
    return Number.isFinite(parsed) ? parsed : fallback;
  }

  function readTokens(targetEl) {
    const el = targetEl || document.documentElement;
    const cs = global.getComputedStyle(el);
    return {
      surface: {
        bg: readVar(cs, "--fs-bg", "#000000"),
        elevated: readVar(cs, "--fs-bg-elevated", "#000000"),
        subtle: readVar(cs, "--fs-bg-subtle", "#16181c"),
        border: readVar(cs, "--fs-border", "#2f3336"),
        borderStrong: readVar(cs, "--fs-border-strong", "#536471"),
      },
      text: {
        fg: readVar(cs, "--fs-fg", "#e7e9ea"),
        muted: readVar(cs, "--fs-fg-muted", "#71767b"),
        inverse: readVar(cs, "--fs-fg-inverse", "#0f1419"),
      },
      accent: {
        primary: readVar(cs, "--fs-primary", "#eff3f4"),
        accent: readVar(cs, "--fs-accent", "#1d9bf0"),
        danger: readVar(cs, "--fs-danger", "#f4212e"),
        success: readVar(cs, "--fs-success", "#00ba7c"),
        warn: readVar(cs, "--fs-warn", "#ffd400"),
      },
      canvas: {
        bg: readVar(cs, "--fs-canvas-bg", "#000000"),
        grid: readVar(cs, "--fs-canvas-grid", "rgba(47, 51, 54, 0.75)"),
        star: readVar(cs, "--fs-canvas-star", "#e7e9ea"),
        fg: readVar(cs, "--fs-canvas-fg", "#eff3f4"),
        accent: readVar(cs, "--fs-canvas-accent", "#1d9bf0"),
        enemy: readVar(cs, "--fs-canvas-enemy", "#ffd400"),
        danger: readVar(cs, "--fs-canvas-danger", "#f4212e"),
        glowBlur: readNumber(cs, "--fs-canvas-glow-blur", 3),
        crtDefault: readNumber(cs, "--fs-canvas-crt-default", 0) > 0,
      },
      get: (name, fallback) => readVar(cs, name, fallback || ""),
    };
  }

  function watchTheme(onChange, targetEl) {
    if (typeof onChange !== "function" || typeof MutationObserver !== "function") {
      return () => {};
    }
    const el = targetEl || document.documentElement;
    const observer = new MutationObserver(() => onChange(readTokens(el)));
    observer.observe(el, { attributes: true, attributeFilter: ["data-theme", "class", "style"] });
    return () => observer.disconnect();
  }

  global.FrontendStyleTheme = { readTokens, watchTheme };
})(window);
