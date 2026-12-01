/* L4 Canvas Waveform Renderer — zero hardcoded colors; consumes FrontendStyleTheme tokens */
(function (global) {
  "use strict";

  function readWavePalette() {
    const t = global.FrontendStyleTheme ? global.FrontendStyleTheme.readTokens() : null;
    if (!t) {
      return {
        bg: "transparent",
        grid: "currentColor",
        idle: "currentColor",
        played: "currentColor",
        cursor: "currentColor",
        anchor: "currentColor",
        stem: "currentColor",
      };
    }
    return {
      bg: t.canvas.bg,
      grid: t.canvas.grid,
      idle: t.get("--fs-wave-idle", t.text.muted),
      played: t.get("--fs-wave-played", t.accent.accent),
      cursor: t.get("--fs-wave-cursor", t.text.fg),
      anchor: t.get("--fs-wave-anchor", t.accent.warn),
      stem: t.get("--fs-wave-stem", t.accent.success),
    };
  }

  function drawWaveform(canvas, peaks, opts) {
    if (!canvas) return;
    const dpr = Math.max(1, global.devicePixelRatio || 1);
    const rect = canvas.getBoundingClientRect();
    const cssW = Math.max(40, Math.round(rect.width || canvas.clientWidth || 300));
    const cssH = Math.max(24, Math.round(rect.height || canvas.clientHeight || 40));

    if (canvas.width !== Math.round(cssW * dpr) || canvas.height !== Math.round(cssH * dpr)) {
      canvas.width = Math.round(cssW * dpr);
      canvas.height = Math.round(cssH * dpr);
    }

    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.save();
    ctx.scale(dpr, dpr);
    ctx.clearRect(0, 0, cssW, cssH);

    const pal = readWavePalette();
    const progress = Math.max(0, Math.min(1, (opts && opts.progress) || 0));
    const anchorFrac = opts && typeof opts.anchorFrac === "number" ? opts.anchorFrac : null;
    const isStemMode = Boolean(opts && opts.stemMode);
    const activeColor = isStemMode ? pal.stem : pal.played;

    // Subtle center baseline
    const midY = cssH * 0.5;
    ctx.strokeStyle = pal.grid;
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(0, midY);
    ctx.lineTo(cssW, midY);
    ctx.stroke();

    const data = Array.isArray(peaks) && peaks.length > 0 ? peaks : [];
    const n = data.length;
    if (n > 0) {
      const padX = 4;
      const drawW = Math.max(10, cssW - padX * 2);
      const maxAmp = Math.max(4, cssH * 0.44);
      const step = drawW / n;
      const barW = Math.max(1.2, step * 0.68);
      const playedX = padX + progress * drawW;

      for (let i = 0; i < n; i += 1) {
        const amp = Math.max(0.03, Math.min(1, Number(data[i]) || 0));
        const h = Math.max(2, amp * maxAmp * 2);
        const x = padX + i * step;
        const y = midY - h * 0.5;
        ctx.fillStyle = x <= playedX && progress > 0 ? activeColor : pal.idle;
        ctx.fillRect(x, y, barW, h);
      }

      // Optional physical anchor marker (e.g., detonation arrival t_det_s)
      if (anchorFrac !== null && anchorFrac > 0 && anchorFrac < 1) {
        const ax = padX + anchorFrac * drawW;
        ctx.strokeStyle = pal.anchor;
        ctx.lineWidth = 1.25;
        ctx.setLineDash([3, 3]);
        ctx.beginPath();
        ctx.moveTo(ax, 2);
        ctx.lineTo(ax, cssH - 2);
        ctx.stroke();
        ctx.setLineDash([]);
      }

      // Playhead cursor
      if (progress > 0 && progress < 1) {
        ctx.strokeStyle = pal.cursor;
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.moveTo(playedX, 1);
        ctx.lineTo(playedX, cssH - 1);
        ctx.stroke();
      }
    }

    ctx.restore();
  }

  global.AudioLibWaveform = { drawWaveform };
})(window);
