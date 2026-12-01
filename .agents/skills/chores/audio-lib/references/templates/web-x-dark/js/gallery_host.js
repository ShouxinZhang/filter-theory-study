/* L4 Audio Atlas Workbench Host — registry.json, series folders, search/filter, waveform seek, stem & live DAG/sandbox audition */
(function (global) {
  "use strict";

  const CAT_LABELS = {
    all: "全部资产",
    atoms: "原子声源",
    sfx: "事件音效",
    music: "乐曲与乐段",
    ambience: "环境底噪",
  };

  function fmtTime(sec) {
    const s = Math.max(0, Number(sec) || 0);
    const m = Math.floor(s / 60);
    const rem = s - m * 60;
    return String(m).padStart(2, "0") + ":" + rem.toFixed(1).padStart(4, "0");
  }

  function setIcon(el, name) {
    if (!el) return;
    if (el.getAttribute("name") !== name) {
      el.setAttribute("name", name);
    }
  }

  function showToast(msg) {
    const el = document.getElementById("al-toast");
    if (!el) return;
    el.textContent = msg;
    el.hidden = false;
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => {
      el.hidden = true;
    }, 2200);
  }

  document.addEventListener("DOMContentLoaded", () => {
    const state = {
      registry: null,
      items: [],
      itemsById: new Map(),
      series: [],
      compositions: [],
      filtered: [],
      category: "all",
      seriesId: null,
      query: "",
      onlyStems: false,
      onlyLoop: false,
      selectedType: "item", // "item" | "composition" | "sandbox"
      selectedId: null,
      selectedCompId: null,
      stageTab: "wave",
      sandboxDuration: 36,
      sandboxTracks: [], // [{ source_item, stem, offset_s, gain_db, loop }]
    };

    const rowCanvases = new Map();
    const detailCanvas = document.getElementById("al-detail-canvas");

    const engine = new global.AudioAtlasEngine((audioState) => {
      syncPlaybackUI(audioState);
    });

    function getSelectedItem() {
      return state.selectedType === "item" ? (state.itemsById.get(state.selectedId) || null) : null;
    }

    function getSelectedComposition() {
      if (state.selectedType === "sandbox") {
        return buildSandboxComp();
      }
      if (state.selectedType !== "composition") return null;
      return state.compositions.find((c) => c.id === state.selectedCompId) || null;
    }

    function buildSandboxComp() {
      return {
        schema: "audiolib.composition/1.0",
        id: "comp/live-sandbox",
        title: "自由组合台（自定义实时混音）",
        description: "从左侧或列表中点击“+ 组合”自由叠加多条素材，现场调节音量、循环、起始秒数与分轨，满意后可一键复制标准 DAG 配方 JSON。",
        duration_s: state.sandboxDuration,
        tracks: state.sandboxTracks.map((t) => ({
          source_item: t.source_item,
          stem: t.stem || null,
          offset_s: Number(t.offset_s) || 0,
          gain_db: Number(t.gain_db) || 0,
          loop: Boolean(t.loop),
        })),
      };
    }

    function updateSandboxChip() {
      const btn = document.getElementById("al-sandbox-btn");
      if (!btn) return;
      const n = state.sandboxTracks.length;
      btn.textContent = `自由组合台 (${n})`;
      btn.classList.toggle("has-tracks", n > 0);
      btn.setAttribute("aria-pressed", String(state.selectedType === "sandbox"));
    }

    function applyFilter() {
      const q = state.query.trim().toLowerCase();
      state.filtered = state.items.filter((it) => {
        if (state.seriesId) {
          if (!it.series || it.series.id !== state.seriesId) return false;
        }
        if (state.category !== "all" && it.category !== state.category) return false;
        if (state.onlyStems && (!it.stems || it.stems.length === 0)) return false;
        if (state.onlyLoop && !(it.audio && it.audio.loopable)) return false;
        if (q) {
          const hay = [
            it.id,
            it.title,
            it.subtitle,
            it.description,
            (it.tags || []).join(" "),
            it.series ? it.series.title + " " + it.series.id : "",
            it.musical && it.musical.key ? it.musical.key : "",
            JSON.stringify((it.recipe && it.recipe.params) || {}),
          ]
            .join(" ")
            .toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      });
      renderFeed();
    }

    function renderRail() {
      const reg = state.registry;
      if (!reg) return;

      const totalBadge = document.getElementById("al-total-badge");
      totalBadge.textContent = `${reg.counts.total_items} 条资产`;

      const nav = document.getElementById("al-cat-nav");
      nav.innerHTML = "";
      const cats = [{ id: "all", label: "全部资产", count: reg.counts.total_items }];
      for (const c of reg.categories || []) {
        cats.push({ id: c.id, label: c.label, count: reg.counts[c.id] || 0 });
      }
      for (const c of cats) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "al-nav-item" + (!state.seriesId && state.category === c.id ? " is-active" : "");
        btn.innerHTML = `<span>${c.label}</span><span class="al-nav-count">${c.count}</span>`;
        btn.addEventListener("click", () => {
          state.category = c.id;
          state.seriesId = null;
          renderRail();
          applyFilter();
        });
        nav.appendChild(btn);
      }

      // Series / Theme Folders section
      const seriesSec = document.getElementById("al-series-section");
      const seriesNav = document.getElementById("al-series-nav");
      if (seriesSec && seriesNav) {
        seriesNav.innerHTML = "";
        if (state.series.length === 0) {
          seriesSec.hidden = true;
        } else {
          seriesSec.hidden = false;
          for (const ser of state.series) {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "al-nav-item" + (state.seriesId === ser.id ? " is-active" : "");
            btn.dataset.seriesId = ser.id;
            btn.innerHTML = `<span>${ser.title}</span><span class="al-nav-count">${ser.count}</span>`;
            btn.addEventListener("click", () => {
              if (state.seriesId === ser.id) {
                state.seriesId = null;
              } else {
                state.seriesId = ser.id;
                state.category = "all";
              }
              renderRail();
              applyFilter();
            });
            seriesNav.appendChild(btn);
          }
        }
      }

      // Clickable Compositions (DAG) list
      const compBox = document.getElementById("al-comp-list");
      compBox.innerHTML = "";
      const comps = state.compositions;
      const audioState = engine.getState();
      if (comps.length === 0) {
        compBox.innerHTML = `<div class="al-mini-item">暂无组合配方</div>`;
      } else {
        for (const cp of comps) {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "al-mini-item al-comp-btn";
          btn.dataset.compId = cp.id;
          const isSel = state.selectedType === "composition" && state.selectedCompId === cp.id;
          const isPlay = audioState.mode === "composition" && audioState.compId === cp.id && audioState.isPlaying;
          if (isSel) btn.classList.add("is-selected");
          if (isPlay) btn.classList.add("is-playing");

          const tracks = (cp.tracks || []).length;
          btn.innerHTML = `
            <div class="al-comp-top">
              <span class="al-comp-play-badge"><fs-icon name="${isPlay ? "pause" : "play"}" size="11"></fs-icon></span>
              <strong class="al-comp-title">${cp.title || cp.id}</strong>
            </div>
            <span class="al-mini-sub">${tracks} 轨 · ${cp.duration_s || "?"}s · 点击实时混播</span>
          `;
          btn.addEventListener("click", () => {
            if (state.selectedType === "composition" && state.selectedCompId === cp.id) {
              engine.togglePlay();
            } else {
              selectComposition(cp.id, true);
            }
          });
          compBox.appendChild(btn);
        }
      }

      // Shared banks list
      const bankBox = document.getElementById("al-bank-list");
      bankBox.innerHTML = "";
      const banks = reg.banks || [];
      if (banks.length === 0) {
        bankBox.innerHTML = `<div class="al-mini-item">banks/ 已就绪（待挂载 SF2 / IR / CC0 原料）</div>`;
      } else {
        for (const bk of banks) {
          const div = document.createElement("div");
          div.className = "al-mini-item";
          div.innerHTML = `<strong>${bk.name}</strong><span class="al-mini-sub">${bk.kind}</span>`;
          bankBox.appendChild(div);
        }
      }
    }

    function addItemToSandbox(item) {
      const isLoop = Boolean(item.audio && item.audio.loopable);
      state.sandboxTracks.push({
        source_item: item.id,
        stem: null,
        offset_s: 0.0,
        gain_db: isLoop ? -4.0 : 0.0,
        loop: isLoop,
      });
      const itemDur = (item.audio && Number(item.audio.duration_s)) || 0;
      if (itemDur > state.sandboxDuration && itemDur <= 90) {
        state.sandboxDuration = Math.ceil(itemDur);
      }
      updateSandboxChip();
      renderFeed();
      if (state.selectedType === "sandbox") {
        openSandbox(false, true);
      } else {
        showToast(`已加入自由组合台: ${item.title}`);
      }
    }

    function renderFeed() {
      const titleEl = document.getElementById("al-feed-title");
      const metaEl = document.getElementById("al-feed-meta");
      const listEl = document.getElementById("al-feed-list");

      if (state.seriesId) {
        const ser = state.series.find((s) => s.id === state.seriesId);
        titleEl.textContent = ser ? `文件夹 · ${ser.title}` : state.seriesId;
      } else {
        titleEl.textContent = CAT_LABELS[state.category] || state.category;
      }
      metaEl.textContent = `显示 ${state.filtered.length} / ${state.items.length} 条`;

      listEl.innerHTML = "";
      rowCanvases.clear();

      if (state.filtered.length === 0) {
        listEl.innerHTML = `<div class="al-empty">没有匹配当前筛选条件的音频资产</div>`;
        return;
      }

      const audioState = engine.getState();
      const inSandboxSet = new Set(state.sandboxTracks.map((t) => t.source_item));

      for (const item of state.filtered) {
        const row = document.createElement("div");
        row.className = "al-row";
        row.setAttribute("role", "option");
        row.dataset.itemId = item.id;
        if (state.selectedType === "item" && item.id === state.selectedId) row.classList.add("is-selected");
        if (audioState.mode !== "composition" && audioState.itemId === item.id && audioState.isPlaying) {
          row.classList.add("is-playing");
        }

        const durText = item.audio && item.audio.duration_s ? `${item.audio.duration_s.toFixed(1)}s` : "--";
        const stemCount = (item.stems || []).length;
        const stemBadge =
          stemCount > 0 ? `<span class="al-pill al-pill-success">${stemCount} 分轨</span>` : "";
        const keyBadge =
          item.musical && item.musical.key
            ? `<span class="al-pill al-pill-accent">${item.musical.key}</span>`
            : "";
        const inSb = inSandboxSet.has(item.id);

        row.innerHTML = `
          <div class="al-row-top">
            <button class="fs-icon-btn al-row-play" type="button" data-fs-tooltip="播放 / 暂停" aria-label="播放 ${item.title}">
              <fs-icon name="${audioState.mode !== "composition" && audioState.itemId === item.id && audioState.isPlaying ? "pause" : "play"}" size="15"></fs-icon>
            </button>
            <div class="al-row-meta">
              <span class="al-row-title">${item.title}</span>
              <span class="al-row-sub">${item.subtitle || item.id}</span>
            </div>
            <div class="al-row-badges">
              ${keyBadge}
              ${stemBadge}
              <span class="al-pill">${durText}</span>
              <button class="al-row-add-btn${inSb ? " is-in-sandbox" : ""}" type="button" title="加入自由组合台实时叠听">${inSb ? "+ 再叠" : "+ 组合"}</button>
            </div>
          </div>
          <div class="al-row-wave-wrap">
            <canvas class="al-row-canvas"></canvas>
          </div>
        `;

        const playBtn = row.querySelector(".al-row-play");
        playBtn.addEventListener("click", (ev) => {
          ev.stopPropagation();
          if (state.selectedType !== "item" || state.selectedId !== item.id) {
            selectItem(item.id, true);
          } else {
            engine.togglePlay();
          }
        });

        const addBtn = row.querySelector(".al-row-add-btn");
        addBtn.addEventListener("click", (ev) => {
          ev.stopPropagation();
          addItemToSandbox(item);
        });

        const canvas = row.querySelector(".al-row-canvas");
        const waveWrap = row.querySelector(".al-row-wave-wrap");
        waveWrap.addEventListener("click", (ev) => {
          ev.stopPropagation();
          const rect = waveWrap.getBoundingClientRect();
          const frac = (ev.clientX - rect.left) / Math.max(1, rect.width);
          if (state.selectedType !== "item" || state.selectedId !== item.id) {
            selectItem(item.id, false);
          }
          engine.seekFraction(frac, true);
        });

        row.addEventListener("click", () => {
          selectItem(item.id, false);
        });

        listEl.appendChild(row);
        rowCanvases.set(item.id, { canvas, item });
      }

      redrawAllWaveforms(engine.getState());
    }

    function syncSelectionHighlights() {
      document.querySelectorAll(".al-row").forEach((el) => {
        el.classList.toggle(
          "is-selected",
          state.selectedType === "item" && el.dataset.itemId === state.selectedId
        );
      });
      document.querySelectorAll(".al-comp-btn").forEach((el) => {
        el.classList.toggle(
          "is-selected",
          state.selectedType === "composition" && el.dataset.compId === state.selectedCompId
        );
      });
      updateSandboxChip();
    }

    function selectItem(itemId, autoplay) {
      const item = state.itemsById.get(itemId);
      if (!item) return;
      state.selectedType = "item";
      state.selectedId = itemId;
      state.selectedCompId = null;
      engine.selectItem(item, autoplay);
      renderInspector(item);
      syncSelectionHighlights();
      redrawAllWaveforms(engine.getState());
    }

    async function selectComposition(compId, autoplay) {
      const comp = state.compositions.find((c) => c.id === compId);
      if (!comp) return;
      state.selectedType = "composition";
      state.selectedCompId = compId;
      setStageTab("wave");
      await engine.selectComposition(comp, state.itemsById, false, false);
      renderCompositionInspector(comp, engine.getState().compTracks, false);
      syncSelectionHighlights();
      redrawAllWaveforms(engine.getState());
      if (autoplay) {
        showToast("正在加载多轨混播: " + (comp.title || comp.id));
        await engine.play();
      }
    }

    async function openSandbox(autoplay, forceRebuild) {
      state.selectedType = "sandbox";
      state.selectedCompId = "comp/live-sandbox";
      setStageTab("wave");
      const comp = buildSandboxComp();
      await engine.selectComposition(comp, state.itemsById, false, Boolean(forceRebuild));
      renderCompositionInspector(comp, engine.getState().compTracks, true);
      syncSelectionHighlights();
      redrawAllWaveforms(engine.getState());
      if (autoplay && state.sandboxTracks.length > 0) {
        await engine.play();
      }
    }

    function loadPresetIntoSandbox(comp) {
      state.sandboxDuration = Math.max(12, Math.round(Number(comp.duration_s) || 24));
      state.sandboxTracks = (comp.tracks || []).map((t) => ({
        source_item: t.source_item,
        stem: t.stem || null,
        offset_s: Number(t.offset_s) || 0,
        gain_db: Number(t.gain_db) || 0,
        loop: Boolean(t.loop),
      }));
      updateSandboxChip();
      renderFeed();
      openSandbox(false, true);
      showToast("已载入自由组合台，可自由增删轨与调音量");
    }

    function renderInspector(item) {
      document.getElementById("al-inspector-empty").hidden = true;
      document.getElementById("al-inspector-body").hidden = false;

      document.getElementById("al-insp-cat").textContent = CAT_LABELS[item.category] || item.category;
      document.getElementById("al-insp-id").textContent = item.id;
      document.getElementById("al-insp-title").textContent = item.title;
      document.getElementById("al-insp-subtitle").textContent = item.subtitle || "";
      document.getElementById("al-license-badge").textContent = item.license || "";
      document.getElementById("al-insp-desc").textContent = item.description || "";

      document.getElementById("al-tab-wave").textContent = "交互波形";
      document.getElementById("al-tab-spec").hidden = false;
      document.getElementById("al-stage-hint").textContent = "点击波形任意位置跳转";
      const dl = document.getElementById("al-download-btn");
      if (item.audio && item.audio.master_url) {
        dl.hidden = false;
        dl.href = "/" + item.audio.master_url.replace(/^\/+/, "");
        dl.setAttribute("download", `${item.slug}.mp3`);
      } else {
        dl.hidden = true;
      }

      const specImg = document.getElementById("al-spec-img");
      const specEmpty = document.getElementById("al-spec-empty");
      if (item.preview && item.preview.spectrogram_url) {
        specImg.src = "/" + item.preview.spectrogram_url.replace(/^\/+/, "");
        specImg.hidden = false;
        specEmpty.hidden = true;
      } else {
        specImg.hidden = true;
        specEmpty.hidden = false;
      }

      const stemsCard = document.getElementById("al-stems-card");
      const stemsTitle = stemsCard.querySelector(".al-card-title");
      if (stemsTitle) stemsTitle.textContent = "透明分轨试听（Stems）";
      const stemsList = document.getElementById("al-stems-list");
      stemsList.innerHTML = "";
      if (item.stems && item.stems.length > 0) {
        stemsCard.hidden = false;
        for (const st of item.stems) {
          const row = document.createElement("div");
          row.className = "al-stem-row";
          row.dataset.stemId = st.id;
          row.innerHTML = `
            <div class="al-stem-info">
              <span class="al-stem-label">${st.label || st.id}</span>
              <span class="al-stem-note">${st.notes || st.role || st.file}</span>
            </div>
            <button class="al-stem-btn" data-act="solo" type="button" title="独奏该分轨">S</button>
            <button class="al-stem-btn" data-act="mute" type="button" title="静音该分轨">M</button>
          `;
          row.querySelector('[data-act="solo"]').addEventListener("click", () => engine.toggleStemSolo(st.id));
          row.querySelector('[data-act="mute"]').addEventListener("click", () => engine.toggleStemMute(st.id));
          stemsList.appendChild(row);
        }
      } else {
        stemsCard.hidden = true;
      }

      const m = item.metrics || {};
      const mGrid = document.getElementById("al-metrics-grid");
      const cells = [
        ["时长", item.audio && item.audio.duration_s ? `${item.audio.duration_s.toFixed(2)} s` : "--"],
        ["采样率", item.audio && item.audio.sample_rate ? `${(item.audio.sample_rate / 1000).toFixed(0)} kHz` : "--"],
        ["RMS", m.rms_db !== undefined ? `${Number(m.rms_db).toFixed(1)} dBFS` : "--"],
        ["Peak", m.peak_db !== undefined ? `${Number(m.peak_db).toFixed(2)} dBFS` : "--"],
        ["Crest", m.crest_db !== undefined ? `${Number(m.crest_db).toFixed(1)} dB` : "--"],
        ["L/R 相关", m.lr_corr !== undefined ? `${Number(m.lr_corr) >= 0 ? "+" : ""}${Number(m.lr_corr).toFixed(2)}` : "--"],
      ];
      if (item.musical && item.musical.key) {
        cells[5] = ["调性 / 速度", `${item.musical.key}${item.musical.bpm ? " · " + item.musical.bpm + " BPM" : ""}`];
      }
      mGrid.innerHTML = cells
        .map(([k, v]) => `<div class="al-metric-cell"><span class="al-metric-k">${k}</span><span class="al-metric-v">${v}</span></div>`)
        .join("");

      const bandsWrap = document.getElementById("al-bands-bar");
      const bands = m.bands || null;
      if (bands) {
        bandsWrap.hidden = false;
        const rows = [
          ["20–80 Hz", bands.sub_20_80],
          ["80–500 Hz", bands.body_80_500],
          ["0.5–2 kHz", bands.mid_500_2k],
          ["2–12 kHz", bands.high_2k_12k],
        ];
        bandsWrap.innerHTML = rows
          .filter(([, v]) => typeof v === "number")
          .map(([label, v]) => {
            const pct = Math.max(0, Math.min(100, v * 100));
            return `<div class="al-band-row"><span>${label}</span><div class="al-band-track"><div class="al-band-fill" style="width:${pct.toFixed(1)}%"></div></div><span>${pct.toFixed(1)}%</span></div>`;
          })
          .join("");
      } else {
        bandsWrap.hidden = true;
      }

      const linEl = document.getElementById("al-lineage");
      const badges = [];
      if (item.series && item.series.title) {
        badges.push(`<span class="al-pill al-pill-accent">文件夹: ${item.series.title}</span>`);
      }
      if (item.origin) badges.push(`<span class="al-pill">来源: ${item.origin}</span>`);
      if (item.used_by && item.used_by.length > 0) {
        badges.push(`<span class="al-pill al-pill-accent">被引用: ${item.used_by.join(", ")}</span>`);
      }
      if (item.audio && typeof item.audio.anchor_s === "number") {
        badges.push(`<span class="al-pill">起爆/锚点: ${item.audio.anchor_s.toFixed(2)}s</span>`);
      }
      linEl.innerHTML = badges.join("");

      const paramsEl = document.getElementById("al-recipe-params");
      const recipe = item.recipe || {};
      paramsEl.textContent = JSON.stringify(
        {
          entrypoint: recipe.entrypoint || null,
          params: recipe.params || {},
          reproduce_cmd: recipe.reproduce_cmd || null,
        },
        null,
        2
      );

      const filesEl = document.getElementById("al-recipe-files");
      const links = [
        `<a class="al-file-link" href="/${item.item_json_url}" target="_blank" rel="noopener">item.json</a>`,
      ];
      for (const u of recipe.file_urls || []) {
        const name = u.split("/").pop();
        links.push(`<a class="al-file-link" href="/${u}" target="_blank" rel="noopener">${name}</a>`);
      }
      filesEl.innerHTML = links.join("");
    }

    function renderCompositionInspector(comp, resolvedTracks, isSandbox) {
      document.getElementById("al-inspector-empty").hidden = true;
      document.getElementById("al-inspector-body").hidden = false;

      const tracks = resolvedTracks || [];
      const dur = Number(comp.duration_s) || engine.getState().duration || 0;
      const loopCount = tracks.filter((t) => t.loop).length;
      const oneshotCount = tracks.length - loopCount;

      document.getElementById("al-insp-cat").textContent = isSandbox ? "自由组合台 (Live Sandbox)" : "组合配方 (DAG)";
      document.getElementById("al-insp-id").textContent = comp.id;
      document.getElementById("al-insp-title").textContent = comp.title || comp.id;
      document.getElementById("al-insp-subtitle").textContent = isSandbox
        ? `${tracks.length} 轨 · ${dur.toFixed(1)}s · 随时调音量/偏移/循环并实时混播`
        : `${tracks.length} 轨 · ${dur.toFixed(1)}s · 浏览器 Web Audio 实时多轨混播`;
      document.getElementById("al-license-badge").textContent = comp.schema || "audiolib.composition/1.0";
      document.getElementById("al-insp-desc").textContent = comp.description || "";

      document.getElementById("al-download-btn").hidden = true;
      document.getElementById("al-tab-wave").textContent = "多轨时间轴";
      document.getElementById("al-tab-spec").hidden = true;
      document.getElementById("al-stage-hint").textContent = "点击时间轴任意位置跳转";

      const stemsCard = document.getElementById("al-stems-card");
      const stemsTitle = stemsCard.querySelector(".al-card-title");
      if (stemsTitle) stemsTitle.textContent = isSandbox ? "自由组合轨道（实时可调）" : "组合轨道试听（DAG Tracks）";
      const stemsList = document.getElementById("al-stems-list");
      stemsList.innerHTML = "";
      stemsCard.hidden = false;

      if (isSandbox) {
        // Sandbox toolbar (duration selector, clear, copy JSON)
        const bar = document.createElement("div");
        bar.className = "al-sandbox-bar";
        bar.innerHTML = `
          <span class="al-mono-muted">总时长</span>
          <select class="al-sandbox-select" id="al-sb-dur">
            ${[16, 24, 36, 48, 60, 84].map((d) => `<option value="${d}"${state.sandboxDuration === d ? " selected" : ""}>${d}s</option>`).join("")}
          </select>
          <button class="fs-btn al-chip-btn" type="button" id="al-sb-copy">复制配方 JSON</button>
          <button class="fs-btn al-chip-btn" type="button" id="al-sb-clear">清空轨道</button>
        `;
        bar.querySelector("#al-sb-dur").addEventListener("change", (ev) => {
          state.sandboxDuration = Number(ev.target.value) || 36;
          openSandbox(false, true);
        });
        bar.querySelector("#al-sb-copy").addEventListener("click", async () => {
          const jsonText = JSON.stringify(buildSandboxComp(), null, 2);
          try {
            await navigator.clipboard.writeText(jsonText);
            showToast("已复制自由组合配方 JSON");
          } catch (_e) {
            showToast("请从下方配方框手动复制 JSON");
          }
        });
        bar.querySelector("#al-sb-clear").addEventListener("click", () => {
          state.sandboxTracks = [];
          engine.stop();
          updateSandboxChip();
          renderFeed();
          openSandbox(false, true);
          showToast("已清空自由组合台");
        });
        stemsList.appendChild(bar);
      }

      if (tracks.length === 0) {
        const empty = document.createElement("div");
        empty.className = "al-mini-item";
        empty.textContent = "组合台暂无轨道：在中间任意资产卡片右侧点“+ 组合”即可实时叠加混听！";
        stemsList.appendChild(empty);
      }

      tracks.forEach((tk, idx) => {
        const row = document.createElement("div");
        row.className = "al-stem-row" + (isSandbox ? " is-sandbox-row" : "");
        row.dataset.stemId = tk.id;
        const gainStr = `${tk.gain_db >= 0 ? "+" : ""}${tk.gain_db.toFixed(1)} dB`;
        const stemTag = tk.stem ? ` · 分轨 ${tk.stem_label || tk.stem}` : " · 完整母带";
        const modeTag = tk.loop ? "循环" : "单次";

        if (!isSandbox) {
          row.innerHTML = `
            <div class="al-stem-info">
              <span class="al-stem-label">${tk.source_title}</span>
              <span class="al-stem-note">t=${tk.offset_s.toFixed(1)}s · ${gainStr} · ${modeTag}${stemTag}</span>
            </div>
            <button class="al-track-jump-btn" data-act="jump" type="button" title="跳转检视源资产">源</button>
            <button class="al-stem-btn" data-act="solo" type="button" title="独奏该轨道">S</button>
            <button class="al-stem-btn" data-act="mute" type="button" title="静音该轨道">M</button>
          `;
        } else {
          const srcItem = state.itemsById.get(tk.source_item);
          const stemOpts = ['<option value="">完整母带</option>'];
          if (srcItem && Array.isArray(srcItem.stems)) {
            for (const s of srcItem.stems) {
              const sel = tk.stem === s.id ? " selected" : "";
              stemOpts.push(`<option value="${s.id}"${sel}>${s.label || s.id}</option>`);
            }
          }
          row.innerHTML = `
            <div class="al-sandbox-row-top">
              <div class="al-stem-info">
                <span class="al-stem-label">${tk.source_title}</span>
              </div>
              <button class="al-track-jump-btn" data-act="jump" type="button" title="跳转检视源资产">源</button>
              <button class="al-stem-btn" data-act="solo" type="button" title="独奏该轨道">S</button>
              <button class="al-stem-btn" data-act="mute" type="button" title="静音该轨道">M</button>
              <button class="al-sandbox-remove-btn" data-act="remove" type="button" title="移除该轨道">×</button>
            </div>
            <div class="al-sandbox-row-ctrl">
              <select class="al-sandbox-select" data-act="stem" aria-label="选择分轨">${stemOpts.join("")}</select>
              <label>起点 <input class="al-sandbox-num" data-act="offset" type="number" min="0" max="${dur}" step="0.5" value="${tk.offset_s.toFixed(1)}">s</label>
              <button class="fs-btn al-chip-btn" data-act="loop" type="button" aria-pressed="${tk.loop}">循环</button>
              <input class="al-sandbox-gain" data-act="gain" type="range" min="-24" max="6" step="0.5" value="${tk.gain_db.toFixed(1)}" aria-label="轨道音量">
              <span class="al-sandbox-db">${gainStr}</span>
            </div>
          `;
          row.querySelector('[data-act="remove"]').addEventListener("click", () => {
            state.sandboxTracks.splice(idx, 1);
            updateSandboxChip();
            renderFeed();
            openSandbox(false, true);
          });
          row.querySelector('[data-act="stem"]').addEventListener("change", (ev) => {
            state.sandboxTracks[idx].stem = ev.target.value || null;
            openSandbox(false, true);
          });
          row.querySelector('[data-act="offset"]').addEventListener("change", (ev) => {
            const v = Math.max(0, Number(ev.target.value) || 0);
            state.sandboxTracks[idx].offset_s = v;
            engine.setCompTrackOffset(tk.id, v);
            refreshSandboxJsonPreview();
          });
          const loopBtn = row.querySelector('[data-act="loop"]');
          loopBtn.addEventListener("click", () => {
            const next = !state.sandboxTracks[idx].loop;
            state.sandboxTracks[idx].loop = next;
            loopBtn.setAttribute("aria-pressed", String(next));
            engine.setCompTrackLoop(tk.id, next);
            refreshSandboxJsonPreview();
          });
          const gainRange = row.querySelector('[data-act="gain"]');
          const dbSpan = row.querySelector(".al-sandbox-db");
          gainRange.addEventListener("input", (ev) => {
            const v = Number(ev.target.value) || 0;
            state.sandboxTracks[idx].gain_db = v;
            dbSpan.textContent = `${v >= 0 ? "+" : ""}${v.toFixed(1)} dB`;
            engine.setCompTrackGainDb(tk.id, v);
            refreshSandboxJsonPreview();
          });
        }

        row.querySelector('[data-act="jump"]').addEventListener("click", () => {
          if (state.itemsById.has(tk.source_item)) {
            selectItem(tk.source_item, false);
          }
        });
        row.querySelector('[data-act="solo"]').addEventListener("click", () => engine.toggleStemSolo(tk.id));
        row.querySelector('[data-act="mute"]').addEventListener("click", () => engine.toggleStemMute(tk.id));
        stemsList.appendChild(row);
      });

      const mGrid = document.getElementById("al-metrics-grid");
      const cells = [
        ["总时长", `${dur.toFixed(1)} s`],
        ["参与轨道", `${tracks.length} 轨`],
        ["循环底噪轨", `${loopCount} 轨`],
        ["触发事件轨", `${oneshotCount} 轨`],
        ["混播引擎", "Web Audio 实时"],
        ["渲染开销", "零预渲染残留"],
      ];
      mGrid.innerHTML = cells
        .map(([k, v]) => `<div class="al-metric-cell"><span class="al-metric-k">${k}</span><span class="al-metric-v">${v}</span></div>`)
        .join("");
      document.getElementById("al-bands-bar").hidden = true;

      const linEl = document.getElementById("al-lineage");
      linEl.innerHTML = tracks
        .map((tk) => `<span class="al-pill al-pill-accent">${tk.source_item}${tk.stem ? "#" + tk.stem : ""}</span>`)
        .join("");

      document.getElementById("al-recipe-params").textContent = JSON.stringify(
        {
          id: comp.id,
          duration_s: comp.duration_s,
          tracks: comp.tracks || [],
        },
        null,
        2
      );

      const filesEl = document.getElementById("al-recipe-files");
      filesEl.innerHTML = "";
      if (!isSandbox) {
        if (comp.file_url) {
          const a = document.createElement("a");
          a.className = "al-file-link";
          a.href = "/" + comp.file_url.replace(/^\/+/, "");
          a.target = "_blank";
          a.rel = "noopener";
          a.textContent = comp.file_url;
          filesEl.appendChild(a);
        }
        const editBtn = document.createElement("button");
        editBtn.type = "button";
        editBtn.className = "al-file-link";
        editBtn.textContent = "载入自由组合台微调";
        editBtn.addEventListener("click", () => loadPresetIntoSandbox(comp));
        filesEl.appendChild(editBtn);
      }
    }

    function refreshSandboxJsonPreview() {
      if (state.selectedType !== "sandbox") return;
      const comp = buildSandboxComp();
      document.getElementById("al-recipe-params").textContent = JSON.stringify(
        { id: comp.id, duration_s: comp.duration_s, tracks: comp.tracks },
        null,
        2
      );
    }

    function syncPlaybackUI(audioState) {
      const playIcon = document.getElementById("al-play-icon");
      const playLabel = document.getElementById("al-play-label");
      const timeEl = document.getElementById("al-time-readout");
      const loopBtn = document.getElementById("al-loop-btn");
      const muteIcon = document.getElementById("al-mute-icon");
      const modeBadge = document.getElementById("al-stem-mode-badge");

      if (playIcon && playLabel) {
        const playingSelected =
          audioState.isPlaying &&
          ((state.selectedType === "item" && audioState.itemId === state.selectedId) ||
            ((state.selectedType === "composition" || state.selectedType === "sandbox") &&
              audioState.compId === state.selectedCompId));
        setIcon(playIcon, playingSelected ? "pause" : "play");
        playLabel.textContent = playingSelected ? "暂停" : "播放";
      }
      if (timeEl) {
        timeEl.textContent = `${fmtTime(audioState.currentTime)} / ${fmtTime(audioState.duration)}`;
      }
      if (loopBtn) {
        loopBtn.setAttribute("aria-pressed", String(audioState.loop));
      }
      if (muteIcon) {
        setIcon(muteIcon, audioState.muted ? "volume-off" : "volume-on");
      }
      if (modeBadge) {
        if (audioState.mode === "composition") {
          modeBadge.textContent = audioState.isPlaying ? "实时多轨混播中" : "实时多轨就绪";
        } else {
          modeBadge.textContent = audioState.mode === "stems" ? "分轨混音中" : "完整成片";
        }
      }

      document.querySelectorAll(".al-row").forEach((row) => {
        const id = row.dataset.itemId;
        const active = audioState.mode !== "composition" && audioState.itemId === id && audioState.isPlaying;
        row.classList.toggle("is-playing", active);
        const iconEl = row.querySelector(".al-row-play fs-icon");
        if (iconEl) setIcon(iconEl, active ? "pause" : "play");
      });

      document.querySelectorAll(".al-comp-btn").forEach((btn) => {
        const cid = btn.dataset.compId;
        const active = audioState.mode === "composition" && audioState.compId === cid && audioState.isPlaying;
        btn.classList.toggle("is-playing", active);
        const iconEl = btn.querySelector(".al-comp-play-badge fs-icon");
        if (iconEl) setIcon(iconEl, active ? "pause" : "play");
      });

      const activeMap = audioState.mode === "composition" ? audioState.compTrackStates : audioState.stemStates;
      document.querySelectorAll(".al-stem-row").forEach((row) => {
        const sid = row.dataset.stemId;
        const st = activeMap && activeMap.get(sid);
        if (!st) return;
        row.classList.toggle("is-solo", st.solo);
        row.classList.toggle("is-muted", st.muted);
        const sb = row.querySelector('[data-act="solo"]');
        const mb = row.querySelector('[data-act="mute"]');
        if (sb) sb.classList.toggle("is-solo-on", st.solo);
        if (mb) mb.classList.toggle("is-mute-on", st.muted);
      });

      redrawAllWaveforms(audioState);
    }

    function redrawAllWaveforms(audioState) {
      if (!global.AudioLibWaveform) return;
      for (const [id, entry] of rowCanvases.entries()) {
        const peaks = (entry.item.preview && entry.item.preview.peaks_inline) || [];
        const prog = audioState.mode !== "composition" && audioState.itemId === id ? audioState.progress : 0;
        const dur = (entry.item.audio && entry.item.audio.duration_s) || 0;
        const anc =
          entry.item.audio && typeof entry.item.audio.anchor_s === "number" && dur > 0
            ? entry.item.audio.anchor_s / dur
            : null;
        global.AudioLibWaveform.drawWaveform(entry.canvas, peaks, {
          progress: prog,
          anchorFrac: anc,
          stemMode: audioState.itemId === id && audioState.mode === "stems",
        });
      }

      if (detailCanvas && state.stageTab === "wave") {
        if (state.selectedType === "composition" || state.selectedType === "sandbox") {
          const comp = getSelectedComposition();
          if (comp && global.AudioLibWaveform.drawCompositionTimeline) {
            global.AudioLibWaveform.drawCompositionTimeline(
              detailCanvas,
              audioState.compTracks || [],
              audioState.duration || comp.duration_s || 10,
              {
                progress: audioState.compId === comp.id ? audioState.progress : 0,
                trackStates: audioState.compTrackStates,
              }
            );
          }
        } else {
          const sel = getSelectedItem();
          if (sel) {
            const peaks = (sel.preview && sel.preview.peaks_inline) || [];
            const dur = (sel.audio && sel.audio.duration_s) || 0;
            const anc =
              sel.audio && typeof sel.audio.anchor_s === "number" && dur > 0
                ? sel.audio.anchor_s / dur
                : null;
            global.AudioLibWaveform.drawWaveform(detailCanvas, peaks, {
              progress: audioState.itemId === sel.id ? audioState.progress : 0,
              anchorFrac: anc,
              stemMode: audioState.itemId === sel.id && audioState.mode === "stems",
            });
          }
        }
      }
    }

    // Bind controls
    const searchInput = document.getElementById("al-search-input");
    const searchClear = document.getElementById("al-search-clear");
    searchInput.addEventListener("input", () => {
      state.query = searchInput.value;
      searchClear.hidden = !state.query;
      applyFilter();
    });
    searchClear.addEventListener("click", () => {
      searchInput.value = "";
      state.query = "";
      searchClear.hidden = true;
      applyFilter();
    });

    const sandboxBtn = document.getElementById("al-sandbox-btn");
    if (sandboxBtn) {
      sandboxBtn.addEventListener("click", () => {
        openSandbox(false, true);
      });
    }

    const stemsFilterBtn = document.getElementById("al-filter-stems");
    stemsFilterBtn.addEventListener("click", () => {
      state.onlyStems = !state.onlyStems;
      stemsFilterBtn.setAttribute("aria-pressed", String(state.onlyStems));
      applyFilter();
    });

    const loopFilterBtn = document.getElementById("al-filter-loop");
    loopFilterBtn.addEventListener("click", () => {
      state.onlyLoop = !state.onlyLoop;
      loopFilterBtn.setAttribute("aria-pressed", String(state.onlyLoop));
      applyFilter();
    });

    document.getElementById("al-mute-btn").addEventListener("click", () => engine.toggleMute());
    document.getElementById("al-master-vol").addEventListener("input", (ev) => {
      engine.setVolume(ev.target.value);
    });
    document.getElementById("al-play-btn").addEventListener("click", () => engine.togglePlay());
    document.getElementById("al-stop-btn").addEventListener("click", () => engine.stop());
    document.getElementById("al-loop-btn").addEventListener("click", () => engine.toggleLoop());
    document.getElementById("al-stem-reset-btn").addEventListener("click", () => engine.resetStems());

    document.getElementById("al-stage-wave").addEventListener("click", (ev) => {
      const rect = ev.currentTarget.getBoundingClientRect();
      const frac = (ev.clientX - rect.left) / Math.max(1, rect.width);
      engine.seekFraction(frac, true);
    });

    const tabWave = document.getElementById("al-tab-wave");
    const tabSpec = document.getElementById("al-tab-spec");
    const stageWave = document.getElementById("al-stage-wave");
    const stageSpec = document.getElementById("al-stage-spec");
    function setStageTab(tab) {
      state.stageTab = tab;
      tabWave.classList.toggle("is-active", tab === "wave");
      tabSpec.classList.toggle("is-active", tab === "spec");
      tabWave.setAttribute("aria-selected", String(tab === "wave"));
      tabSpec.setAttribute("aria-selected", String(tab === "spec"));
      stageWave.hidden = tab !== "wave";
      stageSpec.hidden = tab !== "spec";
      if (tab === "wave") redrawAllWaveforms(engine.getState());
    }
    tabWave.addEventListener("click", () => setStageTab("wave"));
    tabSpec.addEventListener("click", () => setStageTab("spec"));

    document.getElementById("al-copy-id-btn").addEventListener("click", async () => {
      let text = "";
      let label = "";
      if (state.selectedType === "sandbox") {
        label = "自由组合配方 JSON";
        text = JSON.stringify(buildSandboxComp(), null, 2);
      } else if (state.selectedType === "composition") {
        const comp = getSelectedComposition();
        if (!comp) return;
        label = comp.id;
        text = `${comp.id} (${comp.file_url || ""})`;
      } else {
        const sel = getSelectedItem();
        if (!sel) return;
        label = sel.id;
        text = `${sel.id} (${sel.item_json_url})`;
      }
      try {
        await navigator.clipboard.writeText(text);
        showToast("已复制: " + label);
      } catch (_e) {
        showToast(text);
      }
    });

    document.getElementById("al-reload-btn").addEventListener("click", () => loadRegistry(true));

    document.addEventListener("keydown", (ev) => {
      const tag = (ev.target && ev.target.tagName) || "";
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (ev.code === "Space") {
        ev.preventDefault();
        engine.togglePlay();
      } else if (ev.code === "KeyL") {
        ev.preventDefault();
        engine.toggleLoop();
      } else if (ev.code === "ArrowDown" || ev.code === "ArrowUp") {
        ev.preventDefault();
        if (state.filtered.length === 0) return;
        const idx = state.filtered.findIndex((x) => x.id === state.selectedId);
        const delta = ev.code === "ArrowDown" ? 1 : -1;
        const nextIdx = (idx + delta + state.filtered.length) % state.filtered.length;
        selectItem(state.filtered[nextIdx].id, false);
      }
    });

    global.addEventListener("resize", () => redrawAllWaveforms(engine.getState()));

    async function loadRegistry(notify) {
      try {
        const resp = await fetch("/registry.json?t=" + Date.now());
        if (!resp.ok) throw new Error("HTTP " + resp.status);
        const reg = await resp.json();
        state.registry = reg;
        state.items = reg.items || [];
        state.itemsById = new Map(state.items.map((it) => [it.id, it]));
        state.series = reg.series || [];
        state.compositions = reg.compositions || [];
        renderRail();
        applyFilter();
        updateSandboxChip();
        if (state.selectedType === "sandbox") {
          await openSandbox(false, true);
        } else if (state.selectedType === "composition" && state.compositions.some((c) => c.id === state.selectedCompId)) {
          await selectComposition(state.selectedCompId, false);
        } else if (state.items.length > 0) {
          const keep = state.items.some((x) => x.id === state.selectedId);
          selectItem(keep ? state.selectedId : state.items[0].id, false);
        }
        if (notify) showToast("已刷新音频图鉴索引");
      } catch (err) {
        showToast("加载 registry.json 失败: " + err.message);
      }
    }

    loadRegistry(false);
  });
})(window);
