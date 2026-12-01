/* L4 Canvas Waveform & Composition Timeline Renderer — zero hardcoded colors; consumes FrontendStyleTheme tokens */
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
        mutedText: "currentColor",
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
      mutedText: t.text.muted,
    };
  }

  function prepareCanvas(canvas) {
    const dpr = Math.max(1, global.devicePixelRatio || 1);
    const rect = canvas.getBoundingClientRect();
    const cssW = Math.max(40, Math.round(rect.width || canvas.clientWidth || 300));
    const cssH = Math.max(24, Math.round(rect.height || canvas.clientHeight || 40));

    if (canvas.width !== Math.round(cssW * dpr) || canvas.height !== Math.round(cssH * dpr)) {
      canvas.width = Math.round(cssW * dpr);
      canvas.height = Math.round(cssH * dpr);
    }

    const ctx = canvas.getContext("2d");
    if (!ctx) return null;
    ctx.save();
    ctx.scale(dpr, dpr);
    ctx.clearRect(0, 0, cssW, cssH);
    return { ctx, cssW, cssH };
  }

  function drawWaveform(canvas, peaks, opts) {
    if (!canvas) return;
    const prep = prepareCanvas(canvas);
    if (!prep) return;
    const { ctx, cssW, cssH } = prep;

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

      // Optional physical anchor marker (e.g., detonation arrival)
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

  function drawCompositionTimeline(canvas, tracks, durationS, opts) {
    if (!canvas) return;
    const prep = prepareCanvas(canvas);
    if (!prep) return;
    const { ctx, cssW, cssH } = prep;

    const pal = readWavePalette();
    const progress = Math.max(0, Math.min(1, (opts && opts.progress) || 0));
    const trackStates = (opts && opts.trackStates) || null;
    const list = Array.isArray(tracks) ? tracks : [];
    const totalDur = Math.max(0.5, Number(durationS) || 10);

    const padX = 8;
    const padY = 10;
    const drawW = Math.max(20, cssW - padX * 2);
    const drawH = Math.max(16, cssH - padY * 2);

    // Subtle quarter-grid vertical guides
    ctx.strokeStyle = pal.grid;
    ctx.lineWidth = 1;
    for (let g = 1; g < 4; g += 1) {
      const gx = padX + (drawW * g) / 4;
      ctx.beginPath();
      ctx.moveTo(gx, padY * 0.5);
      ctx.lineTo(gx, cssH - padY * 0.5);
      ctx.stroke();
    }

    let anySolo = false;
    if (trackStates) {
      for (const st of trackStates.values()) {
        if (st.solo) {
          anySolo = true;
          break;
        }
      }
    }

    const n = Math.max(1, list.length);
    const gapY = 6;
    const laneH = Math.max(8, Math.min(20, (drawH - gapY * (n - 1)) / n));
    const startY = padY + Math.max(0, (drawH - (laneH * n + gapY * (n - 1))) * 0.5);
    const playedX = padX + progress * drawW;

    for (let i = 0; i < list.length; i += 1) {
      const tk = list[i];
      const st = trackStates ? trackStates.get(tk.id) : null;
      const audible = !st ? true : anySolo ? st.solo : !st.muted;

      const x0 = padX + Math.min(1, Math.max(0, tk.offset_s / totalDur)) * drawW;
      const endSec = tk.loop
        ? totalDur
        : Math.min(totalDur, tk.offset_s + Math.max(0.3, tk.item_duration_s || totalDur - tk.offset_s));
      const x1 = padX + Math.min(1, Math.max(tk.offset_s / totalDur, endSec / totalDur)) * drawW;
      const barW = Math.max(6, x1 - x0);
      const y = startY + i * (laneH + gapY);

      ctx.globalAlpha = audible ? 0.92 : 0.22;
      // Idle track span
      ctx.fillStyle = pal.idle;
      ctx.fillRect(x0, y, barW, laneH);

      // Played progress fill inside this track span
      if (progress > 0 && playedX > x0) {
        const fillW = Math.min(barW, playedX - x0);
        ctx.fillStyle = tk.loop ? pal.stem : pal.played;
        ctx.fillRect(x0, y, fillW, laneH);
      }

      // Onset tick marker
      ctx.fillStyle = pal.anchor;
      ctx.fillRect(x0, y, 2, laneH);
    }

    ctx.globalAlpha = 1.0;

    // Playhead cursor
    if (progress > 0 && progress < 1) {
      ctx.strokeStyle = pal.cursor;
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.moveTo(playedX, 2);
      ctx.lineTo(playedX, cssH - 2);
      ctx.stroke();
    }

    ctx.restore();
  }

  global.AudioLibWaveform = { drawWaveform, drawCompositionTimeline };
})(window);
