/* L4 Audio Engine: unified-loudness single playback + real-time venue/distance/aesthetic Web Audio multi-track mixer */
(function (global) {
  "use strict";

  const DISTANCE_PROFILES = {
    close: { shelfHz: 12000, shelfDb: 0, lpHz: 20000, peakHz: 135, peakQ: 1.1, peakDb: 0, trim: 1.0 },
    mid_100m: { shelfHz: 2800, shelfDb: -4.8, lpHz: 7600, peakHz: 135, peakQ: 1.1, peakDb: 0, trim: 0.85 },
    far_500m: { shelfHz: 950, shelfDb: -8.5, lpHz: 2350, peakHz: 135, peakQ: 1.1, peakDb: 0, trim: 0.72 },
    occluded: { shelfHz: 420, shelfDb: -14.5, lpHz: 620, peakHz: 135, peakQ: 1.1, peakDb: 3.2, trim: 0.78 },
  };

  const AESTHETIC_PROFILES = {
    neutral: {
      wetScale: 1.0,
      eq1: { type: "peaking", freq: 1000, q: 1.0, gain: 0 },
      eq2: { type: "peaking", freq: 4000, q: 1.0, gain: 0 },
    },
    darker: {
      wetScale: 1.0,
      eq1: { type: "lowshelf", freq: 120, q: 0.72, gain: 2.5 },
      eq2: { type: "highshelf", freq: 3500, q: 0.68, gain: -4.5 },
    },
    ethereal: {
      wetScale: 1.15,
      eq1: { type: "peaking", freq: 280, q: 1.15, gain: -2.5 },
      eq2: { type: "highshelf", freq: 6000, q: 0.72, gain: 2.5 },
    },
    epic: {
      wetScale: 1.05,
      eq1: { type: "lowshelf", freq: 75, q: 0.75, gain: 3.0 },
      eq2: { type: "peaking", freq: 2800, q: 1.25, gain: 2.0 },
    },
    intimate: {
      wetScale: 0.42,
      eq1: { type: "peaking", freq: 3200, q: 1.4, gain: 2.0 },
      eq2: { type: "lowshelf", freq: 110, q: 0.7, gain: 1.0 },
    },
    punchy: {
      wetScale: 0.85,
      eq1: { type: "peaking", freq: 110, q: 1.3, gain: 2.5 },
      eq2: { type: "peaking", freq: 4500, q: 1.35, gain: 3.0 },
    },
  };

  function clamp(val, lo, hi) {
    return Math.max(lo, Math.min(hi, val));
  }

  function setAudioParam(param, val, now, immediate) {
    if (!param) return;
    try {
      if (immediate) {
        param.cancelScheduledValues(now);
        param.setValueAtTime(val, now);
      } else {
        param.setTargetAtTime(val, now, 0.02);
      }
    } catch (_e) {
      param.value = val;
    }
  }

  class AudioAtlasEngine {
    constructor(onUpdate) {
      this.onUpdate = typeof onUpdate === "function" ? onUpdate : () => {};
      this.masterAudio = new Audio();
      this.masterAudio.preload = "auto";

      this.ctx = null;
      this.masterGain = null;
      this.safetyLimiter = null;

      // Single-asset loudness normalization bus
      this.mediaSource = null;
      this.singleBus = null;
      this.singleNormGain = null;
      this.singleRawGain = null;
      this.normalizeLoudness = true;

      // Composition real-time mastering bus:
      // mixBus -> distanceFilter -> aestheticEqChain -> (dryGain + ConvolverNode(wetGain)) -> safetyLimiter -> masterGain
      this.mixBus = null;
      this.distShelf = null;
      this.distLowpass = null;
      this.distBodyPeak = null;
      this.distTrimGain = null;
      this.aesEq1 = null;
      this.aesEq2 = null;
      this.reverbDryGain = null;
      this.convolver = null;
      this.reverbWetGain = null;

      this.mastering = {
        venue_ir: "none",
        reverb_mix: 0.0,
        distance: "close",
        aesthetic: "neutral",
        target_lufs: -14.0,
      };
      this.venueIrCache = new Map();
      this.loadedVenueIr = null;
      this._venueLoadSeq = 0;

      this.volume = 0.9;
      this.muted = false;
      this.loop = false;

      this.currentItem = null;
      this.currentComp = null;
      this.compTracks = [];
      this.isPlaying = false;
      this.mode = "master"; // "master" | "stems" | "composition"
      this.duration = 0;
      this.currentTime = 0;

      // Multi-stem & composition Web Audio state
      this.stemBufferCache = new Map();
      this.urlBufferCache = new Map();
      this.stemStates = new Map(); // stemId -> { muted, solo, gain }
      this.compTrackStates = new Map(); // trackId -> { muted, solo, gain }
      this.activeSources = [];
      this.stemStartCtxTime = 0;
      this.stemOffset = 0;
      this.rafId = 0;

      this.masterAudio.addEventListener("ended", () => {
        if (this.mode === "master" && !this.loop) {
          this.isPlaying = false;
          this.currentTime = 0;
          this._stopTicker();
          this.onUpdate(this.getState());
        }
      });

      this.masterAudio.addEventListener("loadedmetadata", () => {
        if (this.mode === "master" && Number.isFinite(this.masterAudio.duration) && this.masterAudio.duration > 0) {
          this.duration = this.masterAudio.duration;
          this.onUpdate(this.getState());
        }
      });
    }

    _ensureContext() {
      if (!this.ctx) {
        const AudioCtx = global.AudioContext || global.webkitAudioContext;
        this.ctx = new AudioCtx();

        this.masterGain = this.ctx.createGain();
        this.masterGain.gain.value = this.muted ? 0 : this.volume;
        this.masterGain.connect(this.ctx.destination);

        this.safetyLimiter = this.ctx.createDynamicsCompressor();
        this.safetyLimiter.threshold.value = -1.5;
        this.safetyLimiter.knee.value = 3.0;
        this.safetyLimiter.ratio.value = 18.0;
        this.safetyLimiter.attack.value = 0.002;
        this.safetyLimiter.release.value = 0.06;
        this.safetyLimiter.connect(this.masterGain);

        // Single-asset unified loudness + raw bypass routing
        this.singleBus = this.ctx.createGain();
        this.singleNormGain = this.ctx.createGain();
        this.singleRawGain = this.ctx.createGain();
        this.singleBus.connect(this.singleNormGain);
        this.singleNormGain.connect(this.safetyLimiter);
        this.singleBus.connect(this.singleRawGain);
        this.singleRawGain.connect(this.masterGain);

        // Attach HTML5 media element once into Web Audio graph
        try {
          this.mediaSource = this.ctx.createMediaElementSource(this.masterAudio);
          this.mediaSource.connect(this.singleBus);
          this.masterAudio.volume = 1.0;
        } catch (_e) {
          this.mediaSource = null;
        }

        // Composition real-time mastering chain
        this.mixBus = this.ctx.createGain();
        this.distShelf = this.ctx.createBiquadFilter();
        this.distShelf.type = "highshelf";
        this.distLowpass = this.ctx.createBiquadFilter();
        this.distLowpass.type = "lowpass";
        this.distLowpass.Q.value = 0.7071;
        this.distBodyPeak = this.ctx.createBiquadFilter();
        this.distBodyPeak.type = "peaking";
        this.distTrimGain = this.ctx.createGain();

        this.aesEq1 = this.ctx.createBiquadFilter();
        this.aesEq2 = this.ctx.createBiquadFilter();

        this.reverbDryGain = this.ctx.createGain();
        this.convolver = this.ctx.createConvolver();
        this.convolver.normalize = true;
        this.reverbWetGain = this.ctx.createGain();

        this.mixBus.connect(this.distShelf);
        this.distShelf.connect(this.distLowpass);
        this.distLowpass.connect(this.distBodyPeak);
        this.distBodyPeak.connect(this.distTrimGain);
        this.distTrimGain.connect(this.aesEq1);
        this.aesEq1.connect(this.aesEq2);

        this.aesEq2.connect(this.reverbDryGain);
        this.reverbDryGain.connect(this.safetyLimiter);

        this.aesEq2.connect(this.convolver);
        this.convolver.connect(this.reverbWetGain);
        this.reverbWetGain.connect(this.safetyLimiter);

        this._applySingleLoudnessNodes(true);
        this._applyMasteringNodes(true);
      }
      if (this.ctx.state === "suspended") {
        this.ctx.resume();
      }
    }

    _computeSingleNormDb(item) {
      if (!this.normalizeLoudness || !item || !item.metrics) return 0;
      const raw = item.metrics.lufs;
      if (raw === null || raw === undefined || raw === "") return 0;
      const lufs = Number(raw);
      if (!Number.isFinite(lufs)) return 0;
      return clamp(-16.0 - lufs, -12.0, 9.0);
    }

    _applySingleLoudnessNodes(immediate) {
      if (!this.ctx || !this.singleNormGain || !this.singleRawGain) return;
      const now = this.ctx.currentTime;
      if (this.normalizeLoudness) {
        const db = this._computeSingleNormDb(this.currentItem);
        const lin = Math.pow(10, db / 20);
        setAudioParam(this.singleNormGain.gain, lin, now, immediate);
        setAudioParam(this.singleRawGain.gain, 0, now, immediate);
      } else {
        setAudioParam(this.singleNormGain.gain, 0, now, immediate);
        setAudioParam(this.singleRawGain.gain, 1.0, now, immediate);
      }
    }

    setLoudnessNorm(enabled) {
      this.normalizeLoudness = Boolean(enabled);
      this._applySingleLoudnessNodes(false);
      this.onUpdate(this.getState());
    }

    toggleLoudnessNorm() {
      this.setLoudnessNorm(!this.normalizeLoudness);
    }

    _applyMasteringNodes(immediate) {
      if (!this.ctx || !this.mixBus) return;
      const now = this.ctx.currentTime;

      const distKey = this.mastering.distance || "close";
      const dp = DISTANCE_PROFILES[distKey] || DISTANCE_PROFILES.close;
      setAudioParam(this.distShelf.frequency, dp.shelfHz, now, immediate);
      setAudioParam(this.distShelf.gain, dp.shelfDb, now, immediate);
      setAudioParam(this.distLowpass.frequency, dp.lpHz, now, immediate);
      setAudioParam(this.distBodyPeak.frequency, dp.peakHz, now, immediate);
      setAudioParam(this.distBodyPeak.Q, dp.peakQ, now, immediate);
      setAudioParam(this.distBodyPeak.gain, dp.peakDb, now, immediate);
      setAudioParam(this.distTrimGain.gain, dp.trim, now, immediate);

      const aesKey = this.mastering.aesthetic || "neutral";
      const ap = AESTHETIC_PROFILES[aesKey] || AESTHETIC_PROFILES.neutral;
      this.aesEq1.type = ap.eq1.type;
      setAudioParam(this.aesEq1.frequency, ap.eq1.freq, now, immediate);
      setAudioParam(this.aesEq1.Q, ap.eq1.q, now, immediate);
      setAudioParam(this.aesEq1.gain, ap.eq1.gain, now, immediate);

      this.aesEq2.type = ap.eq2.type;
      setAudioParam(this.aesEq2.frequency, ap.eq2.freq, now, immediate);
      setAudioParam(this.aesEq2.Q, ap.eq2.q, now, immediate);
      setAudioParam(this.aesEq2.gain, ap.eq2.gain, now, immediate);

      const vid = this.mastering.venue_ir || "none";
      const hasVenue = Boolean(vid && vid !== "none" && vid !== "dry" && this.loadedVenueIr === vid && this.convolver.buffer);
      const rawWet = clamp(Number(this.mastering.reverb_mix) || 0, 0, 1);
      const effWet = hasVenue ? clamp(rawWet * ap.wetScale, 0, 1) : 0;
      const dryG = Math.cos(0.5 * Math.PI * effWet);
      const wetG = Math.sin(0.5 * Math.PI * effWet);
      setAudioParam(this.reverbDryGain.gain, dryG, now, immediate);
      setAudioParam(this.reverbWetGain.gain, wetG, now, immediate);
    }

    async _ensureVenueIrLoaded(venueId) {
      const vid = (venueId || "none").trim();
      if (!vid || vid === "none" || vid === "dry") {
        this._applyMasteringNodes(false);
        return;
      }
      this._ensureContext();
      if (this.venueIrCache.has(vid)) {
        if (this.mastering.venue_ir === vid) {
          this.convolver.buffer = this.venueIrCache.get(vid);
          this.loadedVenueIr = vid;
          this._applyMasteringNodes(false);
        }
        return;
      }
      const seq = ++this._venueLoadSeq;
      try {
        const resp = await fetch("/api/venue-ir/" + encodeURIComponent(vid) + ".wav");
        if (!resp.ok) throw new Error("HTTP " + resp.status);
        const arr = await resp.arrayBuffer();
        const buf = await this.ctx.decodeAudioData(arr);
        this.venueIrCache.set(vid, buf);
        if (seq === this._venueLoadSeq && this.mastering.venue_ir === vid) {
          this.convolver.buffer = buf;
          this.loadedVenueIr = vid;
          this._applyMasteringNodes(false);
          this.onUpdate(this.getState());
        }
      } catch (_err) {
        if (seq === this._venueLoadSeq && this.mastering.venue_ir === vid) {
          this.loadedVenueIr = null;
          this._applyMasteringNodes(false);
        }
      }
    }

    async setMastering(partial) {
      const next = partial || {};
      if (next.venue_ir !== undefined) {
        this.mastering.venue_ir = String(next.venue_ir || "none").trim() || "none";
      }
      if (next.reverb_mix !== undefined) {
        this.mastering.reverb_mix = clamp(Number(next.reverb_mix) || 0, 0, 1);
      }
      if (next.distance !== undefined) {
        this.mastering.distance = String(next.distance || "close").trim() || "close";
      }
      if (next.aesthetic !== undefined) {
        const k = String(next.aesthetic || "neutral").trim().toLowerCase();
        this.mastering.aesthetic = AESTHETIC_PROFILES[k] ? k : "neutral";
      }
      if (next.target_lufs !== undefined) {
        const lv = Number(next.target_lufs);
        if (Number.isFinite(lv)) this.mastering.target_lufs = lv;
      }

      if (this.ctx) {
        this._applyMasteringNodes(false);
        if (this.mastering.venue_ir && this.mastering.venue_ir !== "none" && this.mastering.venue_ir !== "dry") {
          await this._ensureVenueIrLoaded(this.mastering.venue_ir);
        }
      }
      this.onUpdate(this.getState());
    }

    setVolume(v) {
      this.volume = clamp(Number(v) || 0, 0, 1);
      if (!this.mediaSource) {
        this.masterAudio.volume = this.muted ? 0 : this.volume;
      }
      if (this.masterGain) {
        this.masterGain.gain.value = this.muted ? 0 : this.volume;
      }
      this.onUpdate(this.getState());
    }

    toggleMute() {
      this.muted = !this.muted;
      if (!this.mediaSource) {
        this.masterAudio.volume = this.muted ? 0 : this.volume;
      }
      if (this.masterGain) {
        this.masterGain.gain.value = this.muted ? 0 : this.volume;
      }
      this.onUpdate(this.getState());
    }

    toggleLoop() {
      this.loop = !this.loop;
      this.masterAudio.loop = this.loop;
      if (this.mode === "stems" && this.isPlaying) {
        this._restartStemsFrom(this.getCurrentTime());
      } else if (this.mode === "composition" && this.isPlaying) {
        this._restartCompositionFrom(this.getCurrentTime());
      }
      this.onUpdate(this.getState());
    }

    selectItem(item, autoplay) {
      const same = this.mode !== "composition" && this.currentItem && item && this.currentItem.id === item.id;
      if (!same) {
        this.stop();
        this.currentComp = null;
        this.compTracks = [];
        this.compTrackStates.clear();
        this.currentItem = item;
        this.mode = "master";
        this.duration = (item && item.audio && item.audio.duration_s) || 0;
        this.currentTime = 0;
        this.stemStates.clear();
        if (item && Array.isArray(item.stems)) {
          for (const st of item.stems) {
            this.stemStates.set(st.id, { muted: false, solo: false, gain: Number(st.gain) || 1.0 });
          }
        }
        if (item && item.audio && item.audio.master_url) {
          this.masterAudio.src = "/" + item.audio.master_url.replace(/^\/+/, "");
          this.masterAudio.loop = this.loop;
          this.masterAudio.volume = this.mediaSource ? 1.0 : (this.muted ? 0 : this.volume);
        }
        this._applySingleLoudnessNodes(true);
      }
      if (autoplay) {
        this.play();
      } else {
        this.onUpdate(this.getState());
      }
    }

    resolveCompositionTracks(comp, itemsById) {
      const resolved = [];
      const rawTracks = (comp && Array.isArray(comp.tracks)) ? comp.tracks : [];
      rawTracks.forEach((tk, idx) => {
        const srcItem = itemsById.get(tk.source_item) || null;
        let url = null;
        let stemLabel = null;
        if (srcItem) {
          if (tk.stem) {
            const found = (srcItem.stems || []).find((s) => s.id === tk.stem);
            if (found && found.url) {
              url = "/" + found.url.replace(/^\/+/, "");
              stemLabel = found.label || found.id;
            }
          }
          if (!url && srcItem.audio && srcItem.audio.master_url) {
            url = "/" + srcItem.audio.master_url.replace(/^\/+/, "");
          }
        }
        const gainDb = Number(tk.gain_db) || 0;
        const gainLin = Math.pow(10, gainDb / 20);
        const offsetS = Math.max(0, Number(tk.offset_s) || 0);
        const itemDur = (srcItem && srcItem.audio && Number(srcItem.audio.duration_s)) || 0;
        resolved.push({
          id: "track-" + idx,
          index: idx,
          source_item: tk.source_item,
          source_title: srcItem ? srcItem.title : tk.source_item,
          stem: tk.stem || null,
          stem_label: stemLabel,
          url,
          offset_s: offsetS,
          gain_db: gainDb,
          gain_lin: gainLin,
          loop: Boolean(tk.loop),
          item_duration_s: itemDur,
        });
      });
      return resolved;
    }

    async selectComposition(comp, itemsById, autoplay, forceRebuild) {
      const same =
        !forceRebuild &&
        this.mode === "composition" &&
        this.currentComp &&
        comp &&
        this.currentComp.id === comp.id;

      const m = (comp && comp.mastering) || {};
      this.mastering = {
        venue_ir: String(m.venue_ir || "none").trim() || "none",
        reverb_mix: clamp(Number(m.reverb_mix) || 0, 0, 1),
        distance: String(m.distance || "close").trim() || "close",
        aesthetic: AESTHETIC_PROFILES[String(m.aesthetic || "neutral").toLowerCase()]
          ? String(m.aesthetic || "neutral").toLowerCase()
          : "neutral",
        target_lufs: Number.isFinite(Number(m.target_lufs)) ? Number(m.target_lufs) : -14.0,
      };
      if (this.ctx) {
        this._applyMasteringNodes(true);
      }

      if (!same) {
        const prevPlaying = Boolean(forceRebuild && this.isPlaying);
        const prevPos = forceRebuild ? this.getCurrentTime() : 0;
        const prevStates = forceRebuild ? new Map(this.compTrackStates) : null;
        this.stop();
        this.currentItem = null;
        this.stemStates.clear();
        this.currentComp = comp;
        this.mode = "composition";
        this.compTracks = this.resolveCompositionTracks(comp, itemsById);
        this.compTrackStates.clear();
        let maxEnd = Number(comp && comp.duration_s) || 0;
        for (const tk of this.compTracks) {
          const old = prevStates && prevStates.get(tk.id);
          this.compTrackStates.set(tk.id, {
            muted: old ? old.muted : false,
            solo: old ? old.solo : false,
            gain: tk.gain_lin,
          });
          if (!maxEnd && tk.item_duration_s > 0) {
            maxEnd = Math.max(maxEnd, tk.offset_s + tk.item_duration_s);
          }
        }
        this.duration = Math.max(0.5, maxEnd || 10);
        this.currentTime = Math.min(prevPos, Math.max(0, this.duration - 0.05));
        this.stemOffset = this.currentTime;
        if (prevPlaying && !autoplay) {
          await this.play();
          return;
        }
      }
      if (autoplay) {
        await this.play();
      } else {
        this.onUpdate(this.getState());
      }
    }

    setCompTrackGainDb(trackId, gainDb) {
      if (this.mode !== "composition") return;
      const tk = this.compTracks.find((t) => t.id === trackId);
      const st = this.compTrackStates.get(trackId);
      if (!tk || !st) return;
      const clamped = clamp(Number(gainDb) || 0, -36, 12);
      tk.gain_db = clamped;
      tk.gain_lin = Math.pow(10, clamped / 20);
      st.gain = tk.gain_lin;
      this._updateLiveCompGains();
      this.onUpdate(this.getState());
    }

    setCompTrackLoop(trackId, loopBool) {
      if (this.mode !== "composition") return;
      const tk = this.compTracks.find((t) => t.id === trackId);
      if (!tk) return;
      tk.loop = Boolean(loopBool);
      if (this.isPlaying) {
        this._restartCompositionFrom(this.getCurrentTime());
      } else {
        this.onUpdate(this.getState());
      }
    }

    setCompTrackOffset(trackId, offsetSec) {
      if (this.mode !== "composition") return;
      const tk = this.compTracks.find((t) => t.id === trackId);
      if (!tk) return;
      tk.offset_s = clamp(Number(offsetSec) || 0, 0, this.duration);
      if (this.isPlaying) {
        this._restartCompositionFrom(this.getCurrentTime());
      } else {
        this.onUpdate(this.getState());
      }
    }

    hasActiveStemFilter() {
      for (const st of this.stemStates.values()) {
        if (st.muted || st.solo) return true;
      }
      return false;
    }

    async toggleStemSolo(stemId) {
      if (this.mode === "composition") {
        const cur = this.compTrackStates.get(stemId);
        if (!cur) return;
        cur.solo = !cur.solo;
        if (cur.solo) cur.muted = false;
        this._updateLiveCompGains();
        this.onUpdate(this.getState());
        return;
      }
      const cur = this.stemStates.get(stemId);
      if (!cur) return;
      cur.solo = !cur.solo;
      if (cur.solo) cur.muted = false;
      await this._syncStemMode();
    }

    async toggleStemMute(stemId) {
      if (this.mode === "composition") {
        const cur = this.compTrackStates.get(stemId);
        if (!cur) return;
        cur.muted = !cur.muted;
        if (cur.muted) cur.solo = false;
        this._updateLiveCompGains();
        this.onUpdate(this.getState());
        return;
      }
      const cur = this.stemStates.get(stemId);
      if (!cur) return;
      cur.muted = !cur.muted;
      if (cur.muted) cur.solo = false;
      await this._syncStemMode();
    }

    async resetStems() {
      if (this.mode === "composition") {
        for (const st of this.compTrackStates.values()) {
          st.muted = false;
          st.solo = false;
        }
        this._updateLiveCompGains();
        this.onUpdate(this.getState());
        return;
      }
      for (const st of this.stemStates.values()) {
        st.muted = false;
        st.solo = false;
      }
      await this._syncStemMode();
    }

    _updateLiveCompGains() {
      if (!this.ctx) return;
      const now = this.ctx.currentTime;
      for (const node of this.activeSources) {
        const g = this._computeGainFromMap(this.compTrackStates, node.id);
        try {
          node.gain.gain.setTargetAtTime(g, now, 0.015);
        } catch (_e) {
          node.gain.gain.value = g;
        }
      }
    }

    async _syncStemMode() {
      const pos = this.getCurrentTime();
      const wasPlaying = this.isPlaying;
      const wantStems = this.hasActiveStemFilter();

      if (wantStems) {
        this.masterAudio.pause();
        this.mode = "stems";
        await this._preloadItemStems(this.currentItem);
        if (wasPlaying) {
          this._restartStemsFrom(pos);
        } else {
          this.stemOffset = pos;
          this.play();
        }
      } else {
        this._stopStemSources();
        this.mode = "master";
        this.masterAudio.currentTime = Math.min(pos, Math.max(0, this.duration - 0.05));
        if (wasPlaying) {
          this.play();
        } else {
          this.onUpdate(this.getState());
        }
      }
    }

    async _decodeUrl(url) {
      this._ensureContext();
      if (this.urlBufferCache.has(url)) return this.urlBufferCache.get(url);
      const resp = await fetch(url);
      if (!resp.ok) throw new Error("HTTP " + resp.status + " for " + url);
      const arr = await resp.arrayBuffer();
      const buf = await this.ctx.decodeAudioData(arr);
      this.urlBufferCache.set(url, buf);
      return buf;
    }

    async _preloadItemStems(item) {
      if (!item || !Array.isArray(item.stems) || item.stems.length === 0) return;
      this._ensureContext();
      const tasks = item.stems.map(async (st) => {
        const key = item.id + "::" + st.id;
        if (this.stemBufferCache.has(key)) return;
        const url = "/" + st.url.replace(/^\/+/, "");
        const buf = await this._decodeUrl(url);
        this.stemBufferCache.set(key, buf);
      });
      await Promise.all(tasks);
    }

    async _preloadCompTracks() {
      this._ensureContext();
      const tasks = this.compTracks
        .filter((tk) => Boolean(tk.url))
        .map((tk) => this._decodeUrl(tk.url));
      if (this.mastering.venue_ir && this.mastering.venue_ir !== "none" && this.mastering.venue_ir !== "dry") {
        tasks.push(this._ensureVenueIrLoaded(this.mastering.venue_ir));
      }
      await Promise.all(tasks);
    }

    _computeGainFromMap(stateMap, id) {
      let anySolo = false;
      for (const st of stateMap.values()) {
        if (st.solo) {
          anySolo = true;
          break;
        }
      }
      const st = stateMap.get(id);
      if (!st) return 0;
      if (anySolo) return st.solo ? st.gain : 0;
      return st.muted ? 0 : st.gain;
    }

    _computeStemGain(stemId) {
      return this._computeGainFromMap(this.stemStates, stemId);
    }

    _stopStemSources() {
      for (const node of this.activeSources) {
        try {
          node.src.onended = null;
          node.src.stop();
          node.src.disconnect();
          node.gain.disconnect();
        } catch (_e) {
          // ignore already stopped source
        }
      }
      this.activeSources = [];
    }

    _restartStemsFrom(offsetSec) {
      if (!this.currentItem) return;
      this._ensureContext();
      this._stopStemSources();
      this._applySingleLoudnessNodes(true);

      const dur = Math.max(0.1, this.duration || 1);
      const startAt = Math.max(0, Math.min(offsetSec, dur - 0.02));
      this.stemOffset = startAt;
      this.stemStartCtxTime = this.ctx.currentTime;

      let leadAssigned = false;
      for (const st of this.currentItem.stems || []) {
        const key = this.currentItem.id + "::" + st.id;
        const buf = this.stemBufferCache.get(key);
        if (!buf) continue;
        const src = this.ctx.createBufferSource();
        src.buffer = buf;
        src.loop = this.loop;
        const gain = this.ctx.createGain();
        gain.gain.value = this._computeStemGain(st.id);
        src.connect(gain);
        gain.connect(this.singleBus);

        if (!leadAssigned) {
          leadAssigned = true;
          src.onended = () => {
            if (this.mode === "stems" && this.isPlaying && !this.loop) {
              const elapsed = this.ctx.currentTime - this.stemStartCtxTime;
              if (this.stemOffset + elapsed >= dur - 0.08) {
                this.isPlaying = false;
                this.currentTime = 0;
                this.stemOffset = 0;
                this._stopTicker();
                this.onUpdate(this.getState());
              }
            }
          };
        }
        src.start(0, startAt % Math.max(0.05, buf.duration));
        this.activeSources.push({ id: st.id, src, gain });
      }
      this.isPlaying = true;
      this._startTicker();
      this.onUpdate(this.getState());
    }

    _restartCompositionFrom(offsetSec) {
      if (!this.currentComp) return;
      this._ensureContext();
      this._stopStemSources();
      this._applyMasteringNodes(true);

      const dur = Math.max(0.2, this.duration || 10);
      const startAt = Math.max(0, Math.min(offsetSec, dur - 0.02));
      const remaining = Math.max(0.02, dur - startAt);
      const now = this.ctx.currentTime;

      this.stemOffset = startAt;
      this.stemStartCtxTime = now;

      for (const tk of this.compTracks) {
        if (!tk.url) continue;
        const buf = this.urlBufferCache.get(tk.url);
        if (!buf) continue;
        const bDur = Math.max(0.05, buf.duration);

        let when = now;
        let bufOffset = 0;
        let playDur = 0;

        if (tk.offset_s >= startAt) {
          const delay = tk.offset_s - startAt;
          if (delay >= remaining) continue;
          when = now + delay;
          bufOffset = 0;
          playDur = tk.loop ? (remaining - delay) : Math.min(bDur, remaining - delay);
        } else {
          const elapsedInTrack = startAt - tk.offset_s;
          if (tk.loop) {
            when = now;
            bufOffset = elapsedInTrack % bDur;
            playDur = remaining;
          } else {
            if (elapsedInTrack >= bDur) continue;
            when = now;
            bufOffset = elapsedInTrack;
            playDur = Math.min(bDur - elapsedInTrack, remaining);
          }
        }

        if (playDur <= 0.01) continue;

        const src = this.ctx.createBufferSource();
        src.buffer = buf;
        src.loop = tk.loop;
        const gain = this.ctx.createGain();
        gain.gain.value = this._computeGainFromMap(this.compTrackStates, tk.id);
        src.connect(gain);
        gain.connect(this.mixBus);

        src.start(when, bufOffset, playDur);
        this.activeSources.push({ id: tk.id, src, gain });
      }

      this.isPlaying = true;
      this._startTicker();
      this.onUpdate(this.getState());
    }

    async play() {
      if (this.mode === "composition") {
        if (!this.currentComp) return;
        try {
          await this._preloadCompTracks();
          const startPos = this.currentTime >= this.duration - 0.06 ? 0 : this.currentTime;
          this._restartCompositionFrom(startPos);
        } catch (_err) {
          this.isPlaying = false;
          this.onUpdate(this.getState());
        }
        return;
      }
      if (!this.currentItem) return;
      if (this.mode === "stems") {
        await this._preloadItemStems(this.currentItem);
        this._restartStemsFrom(this.currentTime >= this.duration - 0.05 ? 0 : this.currentTime);
        return;
      }
      try {
        this._ensureContext();
        this._applySingleLoudnessNodes(true);
        if (this.masterAudio.ended || this.currentTime >= this.duration - 0.04) {
          this.masterAudio.currentTime = 0;
        }
        await this.masterAudio.play();
        this.isPlaying = true;
        this._startTicker();
        this.onUpdate(this.getState());
      } catch (_err) {
        this.isPlaying = false;
        this.onUpdate(this.getState());
      }
    }

    pause() {
      if (!this.isPlaying) return;
      this.currentTime = this.getCurrentTime();
      this.isPlaying = false;
      this._stopTicker();
      if (this.mode === "stems" || this.mode === "composition") {
        this.stemOffset = this.currentTime;
        this._stopStemSources();
      } else {
        this.masterAudio.pause();
      }
      this.onUpdate(this.getState());
    }

    togglePlay() {
      if (this.isPlaying) {
        this.pause();
      } else {
        this.play();
      }
    }

    stop() {
      this.isPlaying = false;
      this._stopTicker();
      this._stopStemSources();
      this.masterAudio.pause();
      try {
        this.masterAudio.currentTime = 0;
      } catch (_e) {
        // ignore if unloaded
      }
      this.currentTime = 0;
      this.stemOffset = 0;
      this.onUpdate(this.getState());
    }

    async seekFraction(frac, autoplay) {
      if (!this.currentItem && !this.currentComp) return;
      const clamped = Math.max(0, Math.min(0.995, frac));
      const target = clamped * Math.max(0.01, this.duration);
      this.currentTime = target;
      if (this.mode === "composition") {
        this.stemOffset = target;
        if (this.isPlaying || autoplay) {
          await this._preloadCompTracks();
          this._restartCompositionFrom(target);
          return;
        }
      } else if (this.mode === "stems") {
        this.stemOffset = target;
        if (this.isPlaying || autoplay) {
          this._restartStemsFrom(target);
          return;
        }
      } else {
        if (Number.isFinite(target)) {
          try {
            this.masterAudio.currentTime = target;
          } catch (_e) {
            // ignore before metadata ready
          }
        }
        if (autoplay && !this.isPlaying) {
          this.play();
          return;
        }
      }
      this.onUpdate(this.getState());
    }

    getCurrentTime() {
      if (this.mode === "stems" || this.mode === "composition") {
        if (!this.isPlaying || !this.ctx) return this.stemOffset;
        const dur = Math.max(0.05, this.duration || 1);
        const raw = this.stemOffset + (this.ctx.currentTime - this.stemStartCtxTime);
        return this.loop ? raw % dur : Math.min(dur, raw);
      }
      return Number.isFinite(this.masterAudio.currentTime) ? this.masterAudio.currentTime : 0;
    }

    _startTicker() {
      this._stopTicker();
      const step = () => {
        if (!this.isPlaying) return;
        if (this.mode === "composition" && this.ctx) {
          const dur = Math.max(0.05, this.duration || 1);
          const raw = this.stemOffset + (this.ctx.currentTime - this.stemStartCtxTime);
          if (raw >= dur - 0.015) {
            if (this.loop) {
              this._restartCompositionFrom(0);
              return;
            }
            this.isPlaying = false;
            this.currentTime = 0;
            this.stemOffset = 0;
            this._stopStemSources();
            this._stopTicker();
            this.onUpdate(this.getState());
            return;
          }
        }
        this.currentTime = this.getCurrentTime();
        this.onUpdate(this.getState());
        this.rafId = global.requestAnimationFrame(step);
      };
      this.rafId = global.requestAnimationFrame(step);
    }

    _stopTicker() {
      if (this.rafId) {
        global.cancelAnimationFrame(this.rafId);
        this.rafId = 0;
      }
    }

    getState() {
      const t = this.getCurrentTime();
      const d = Math.max(0, this.duration || 0);
      return {
        itemId: this.currentItem ? this.currentItem.id : null,
        compId: this.currentComp ? this.currentComp.id : null,
        isPlaying: this.isPlaying,
        mode: this.mode,
        loop: this.loop,
        muted: this.muted,
        volume: this.volume,
        normalizeLoudness: this.normalizeLoudness,
        currentNormDb: this._computeSingleNormDb(this.currentItem),
        mastering: { ...this.mastering },
        currentTime: t,
        duration: d,
        progress: d > 0 ? Math.min(1, t / d) : 0,
        stemStates: this.stemStates,
        compTrackStates: this.compTrackStates,
        compTracks: this.compTracks,
      };
    }
  }

  global.AudioAtlasEngine = AudioAtlasEngine;
})(window);
