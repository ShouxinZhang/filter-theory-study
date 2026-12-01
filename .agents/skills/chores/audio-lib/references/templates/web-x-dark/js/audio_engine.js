/* L4 Audio Engine: instant HTML5 master playback + synchronized Web Audio multi-stem & DAG composition audition */
(function (global) {
  "use strict";

  class AudioAtlasEngine {
    constructor(onUpdate) {
      this.onUpdate = typeof onUpdate === "function" ? onUpdate : () => {};
      this.masterAudio = new Audio();
      this.masterAudio.preload = "auto";

      this.ctx = null;
      this.masterGain = null;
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
      }
      if (this.ctx.state === "suspended") {
        this.ctx.resume();
      }
    }

    setVolume(v) {
      this.volume = Math.max(0, Math.min(1, Number(v) || 0));
      this.masterAudio.volume = this.muted ? 0 : this.volume;
      if (this.masterGain) {
        this.masterGain.gain.value = this.muted ? 0 : this.volume;
      }
      this.onUpdate(this.getState());
    }

    toggleMute() {
      this.muted = !this.muted;
      this.masterAudio.volume = this.muted ? 0 : this.volume;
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
          this.masterAudio.volume = this.muted ? 0 : this.volume;
        }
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
      const clamped = Math.max(-36, Math.min(12, Number(gainDb) || 0));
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
      tk.offset_s = Math.max(0, Math.min(this.duration, Number(offsetSec) || 0));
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
        gain.connect(this.masterGain);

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
        gain.connect(this.masterGain);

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
