/* L4 Audio Engine: instant HTML5 master playback + synchronized Web Audio multi-stem audition */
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
      this.isPlaying = false;
      this.mode = "master"; // "master" | "stems"
      this.duration = 0;
      this.currentTime = 0;

      // Multi-stem Web Audio state
      this.stemBufferCache = new Map();
      this.stemStates = new Map(); // id -> { muted: bool, solo: bool, gain: number }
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
        if (Number.isFinite(this.masterAudio.duration) && this.masterAudio.duration > 0) {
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
      }
      this.onUpdate(this.getState());
    }

    selectItem(item, autoplay) {
      const same = this.currentItem && item && this.currentItem.id === item.id;
      if (!same) {
        this.stop();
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

    hasActiveStemFilter() {
      for (const st of this.stemStates.values()) {
        if (st.muted || st.solo) return true;
      }
      return false;
    }

    async toggleStemSolo(stemId) {
      const cur = this.stemStates.get(stemId);
      if (!cur) return;
      cur.solo = !cur.solo;
      if (cur.solo) cur.muted = false;
      await this._syncStemMode();
    }

    async toggleStemMute(stemId) {
      const cur = this.stemStates.get(stemId);
      if (!cur) return;
      cur.muted = !cur.muted;
      if (cur.muted) cur.solo = false;
      await this._syncStemMode();
    }

    async resetStems() {
      for (const st of this.stemStates.values()) {
        st.muted = false;
        st.solo = false;
      }
      await this._syncStemMode();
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

    async _preloadItemStems(item) {
      if (!item || !Array.isArray(item.stems) || item.stems.length === 0) return;
      this._ensureContext();
      const tasks = item.stems.map(async (st) => {
        const key = item.id + "::" + st.id;
        if (this.stemBufferCache.has(key)) return;
        const url = "/" + st.url.replace(/^\/+/, "");
        const resp = await fetch(url);
        const arr = await resp.arrayBuffer();
        const buf = await this.ctx.decodeAudioData(arr);
        this.stemBufferCache.set(key, buf);
      });
      await Promise.all(tasks);
    }

    _computeStemGain(stemId) {
      let anySolo = false;
      for (const st of this.stemStates.values()) {
        if (st.solo) {
          anySolo = true;
          break;
        }
      }
      const st = this.stemStates.get(stemId);
      if (!st) return 0;
      if (anySolo) return st.solo ? st.gain : 0;
      return st.muted ? 0 : st.gain;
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

    async play() {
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
      if (this.mode === "stems") {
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

    seekFraction(frac, autoplay) {
      if (!this.currentItem) return;
      const clamped = Math.max(0, Math.min(0.995, frac));
      const target = clamped * Math.max(0.01, this.duration);
      this.currentTime = target;
      if (this.mode === "stems") {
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
      if (this.mode === "stems") {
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
        isPlaying: this.isPlaying,
        mode: this.mode,
        loop: this.loop,
        muted: this.muted,
        volume: this.volume,
        currentTime: t,
        duration: d,
        progress: d > 0 ? Math.min(1, t / d) : 0,
        stemStates: this.stemStates,
      };
    }
  }

  global.AudioAtlasEngine = AudioAtlasEngine;
})(window);
