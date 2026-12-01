#!/usr/bin/env python3
"""render_composition.py — Offline lossless DAG composition renderer and
aesthetic / venue / distance mastering engine for Audio Atlas.

Features:
- Loads composition recipes (audiolib.composition/1.0) and decodes source
  items or stems via ffmpeg at exact 48 kHz float64 stereo.
- Places non-looping and looping tracks (with smooth short equal-power
  crossfades to avoid loop clicks) onto a high-headroom float64 mix bus,
  respecting per-track offset_s, gain_db, loop, muted, and solo flags.
- Applies modular mastering chain:
    distance profile -> venue convolution reverb -> aesthetic preset ->
    K-weighted perceptual loudness normalization (-14.0 LUFS default) +
    lookahead soft-knee true-peak ceiling (-0.8 dBTP, zero clipped samples).
- Integrates seamlessly with sibling module `ir_vault.py` (`VENUES`,
  `DISTANCES`, `apply_venue_reverb`, `apply_distance_profile`) with an
  acoustic fallback when `ir_vault` is unavailable.
- Exports 48 kHz 16-bit PCM WAV and/or 320 kbps stereo MP3.

Pure NumPy + SciPy + ffmpeg — zero person-named physics/math terms.
"""
from __future__ import annotations

import argparse
import importlib
import json
import math
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
from scipy import ndimage, signal
from scipy.io import wavfile

SR_DEFAULT: int = 48_000
TRUE_PEAK_CEILING_DB: float = -0.8
DEFAULT_TARGET_LUFS: float = -14.0

# ---------------------------------------------------------------------------
# Public Aesthetic Presets (consumed by backend API and frontend mixer UI)
# ---------------------------------------------------------------------------

AESTHETICS: dict[str, dict[str, Any]] = {
    "neutral": {
        "id": "neutral",
        "label": "标准平衡",
        "label_en": "Neutral Balance",
        "summary": "直通无染色，忠实还原原始音色与空间比例。",
        "width": 1.0,
        "wet_scale": 1.0,
        "eq": [],
        "transient_boost": 0.0,
        "warmth_drive": 0.0,
    },
    "darker": {
        "id": "darker",
        "label": "更暗沉深邃",
        "label_en": "Darker & Deeper",
        "summary": "低频厚实下潜（+2.5 dB），3.5 kHz 以上柔和滚降（-4.5 dB），削去锋利亮刺。",
        "width": 0.96,
        "wet_scale": 1.0,
        "eq": [
            {"type": "lowshelf", "fc_hz": 120.0, "gain_db": 2.5, "slope": 0.72},
            {"type": "highshelf", "fc_hz": 3500.0, "gain_db": -4.5, "slope": 0.68},
        ],
        "transient_boost": 0.0,
        "warmth_drive": 0.08,
    },
    "ethereal": {
        "id": "ethereal",
        "label": "更空灵圣洁",
        "label_en": "Ethereal & Airy",
        "summary": "280 Hz 轻微去闷（-2.5 dB），6 kHz 空气微亮（+2.5 dB），立体声侧信号展宽 +25%。",
        "width": 1.25,
        "wet_scale": 1.15,
        "eq": [
            {"type": "peak", "fc_hz": 280.0, "gain_db": -2.5, "q": 1.15},
            {"type": "highshelf", "fc_hz": 6000.0, "gain_db": 2.5, "slope": 0.72},
        ],
        "transient_boost": 0.0,
        "warmth_drive": 0.0,
    },
    "epic": {
        "id": "epic",
        "label": "更宏大史诗",
        "label_en": "Epic & Grand",
        "summary": "75 Hz 震撼低频（+3.0 dB）与 2.8 kHz 中高频冲击（+2.0 dB），配合自然声场展宽。",
        "width": 1.12,
        "wet_scale": 1.05,
        "eq": [
            {"type": "lowshelf", "fc_hz": 75.0, "gain_db": 3.0, "slope": 0.75},
            {"type": "peak", "fc_hz": 2800.0, "gain_db": 2.0, "q": 1.25},
        ],
        "transient_boost": 0.06,
        "warmth_drive": 0.06,
    },
    "intimate": {
        "id": "intimate",
        "label": "更贴耳干爽",
        "label_en": "Intimate & Dry",
        "summary": "立体声侧信号收束至 0.72x，3.2 kHz 贴耳存在感 +2.0 dB，并抑制过多湿声尾音。",
        "width": 0.72,
        "wet_scale": 0.42,
        "eq": [
            {"type": "peak", "fc_hz": 3200.0, "gain_db": 2.0, "q": 1.4},
            {"type": "lowshelf", "fc_hz": 110.0, "gain_db": 1.0, "slope": 0.70},
        ],
        "transient_boost": 0.0,
        "warmth_drive": 0.0,
    },
    "punchy": {
        "id": "punchy",
        "label": "更劲爆脆利",
        "label_en": "Punchy & Crisp",
        "summary": "110 Hz 重击（+2.5 dB）与 4.5 kHz 瞬态清晰度（+3.0 dB），辅以快速微动态塑形。",
        "width": 1.04,
        "wet_scale": 0.85,
        "eq": [
            {"type": "peak", "fc_hz": 110.0, "gain_db": 2.5, "q": 1.3},
            {"type": "peak", "fc_hz": 4500.0, "gain_db": 3.0, "q": 1.35},
        ],
        "transient_boost": 0.22,
        "warmth_drive": 0.12,
    },
}


# ---------------------------------------------------------------------------
# Zero-person-name Second-Order (Biquad) Filter Primitives & M/S Control
# ---------------------------------------------------------------------------

def _clamp_freq(fc_hz: float, sr: int) -> float:
    return float(min(0.46 * sr, max(12.0, float(fc_hz))))


def biquad_peak_sos(fc_hz: float, q: float, gain_db: float, sr: int = SR_DEFAULT) -> np.ndarray:
    """Second-order parametric peaking filter in SOS format."""
    if abs(gain_db) < 1e-6:
        return np.array([[1.0, 0.0, 0.0, 1.0, 0.0, 0.0]], dtype=np.float64)
    a_lin = 10.0 ** (float(gain_db) / 40.0)
    w0 = 2.0 * math.pi * _clamp_freq(fc_hz, sr) / float(sr)
    c = math.cos(w0)
    s = math.sin(w0)
    alpha = s / (2.0 * max(0.15, float(q)))
    b0 = 1.0 + alpha * a_lin
    b1 = -2.0 * c
    b2 = 1.0 - alpha * a_lin
    a0 = 1.0 + alpha / a_lin
    a1 = -2.0 * c
    a2 = 1.0 - alpha / a_lin
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def biquad_lowshelf_sos(
    fc_hz: float,
    gain_db: float,
    slope: float = 0.707,
    sr: int = SR_DEFAULT,
) -> np.ndarray:
    """Second-order low-shelf filter in SOS format."""
    if abs(gain_db) < 1e-6:
        return np.array([[1.0, 0.0, 0.0, 1.0, 0.0, 0.0]], dtype=np.float64)
    a_lin = 10.0 ** (float(gain_db) / 40.0)
    w0 = 2.0 * math.pi * _clamp_freq(fc_hz, sr) / float(sr)
    c = math.cos(w0)
    s = math.sin(w0)
    q = max(0.2, float(slope))
    alpha = s / (2.0 * q)
    two_sqrt_a_alpha = 2.0 * math.sqrt(a_lin) * alpha

    b0 = a_lin * ((a_lin + 1.0) - (a_lin - 1.0) * c + two_sqrt_a_alpha)
    b1 = 2.0 * a_lin * ((a_lin - 1.0) - (a_lin + 1.0) * c)
    b2 = a_lin * ((a_lin + 1.0) - (a_lin - 1.0) * c - two_sqrt_a_alpha)
    a0 = (a_lin + 1.0) + (a_lin - 1.0) * c + two_sqrt_a_alpha
    a1 = -2.0 * ((a_lin - 1.0) + (a_lin + 1.0) * c)
    a2 = (a_lin + 1.0) + (a_lin - 1.0) * c - two_sqrt_a_alpha
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def biquad_highshelf_sos(
    fc_hz: float,
    gain_db: float,
    slope: float = 0.707,
    sr: int = SR_DEFAULT,
) -> np.ndarray:
    """Second-order high-shelf filter in SOS format."""
    if abs(gain_db) < 1e-6:
        return np.array([[1.0, 0.0, 0.0, 1.0, 0.0, 0.0]], dtype=np.float64)
    a_lin = 10.0 ** (float(gain_db) / 40.0)
    w0 = 2.0 * math.pi * _clamp_freq(fc_hz, sr) / float(sr)
    c = math.cos(w0)
    s = math.sin(w0)
    q = max(0.2, float(slope))
    alpha = s / (2.0 * q)
    two_sqrt_a_alpha = 2.0 * math.sqrt(a_lin) * alpha

    b0 = a_lin * ((a_lin + 1.0) + (a_lin - 1.0) * c + two_sqrt_a_alpha)
    b1 = -2.0 * a_lin * ((a_lin - 1.0) + (a_lin + 1.0) * c)
    b2 = a_lin * ((a_lin + 1.0) + (a_lin - 1.0) * c - two_sqrt_a_alpha)
    a0 = (a_lin + 1.0) - (a_lin - 1.0) * c + two_sqrt_a_alpha
    a1 = 2.0 * ((a_lin - 1.0) - (a_lin + 1.0) * c)
    a2 = (a_lin + 1.0) - (a_lin - 1.0) * c - two_sqrt_a_alpha
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def biquad_lowpass_sos(fc_hz: float, q: float = 0.7071, sr: int = SR_DEFAULT) -> np.ndarray:
    """Second-order low-pass filter in SOS format."""
    w0 = 2.0 * math.pi * _clamp_freq(fc_hz, sr) / float(sr)
    c = math.cos(w0)
    s = math.sin(w0)
    alpha = s / (2.0 * max(0.2, float(q)))
    b0 = 0.5 * (1.0 - c)
    b1 = 1.0 - c
    b2 = 0.5 * (1.0 - c)
    a0 = 1.0 + alpha
    a1 = -2.0 * c
    a2 = 1.0 - alpha
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def biquad_highpass_sos(fc_hz: float, q: float = 0.7071, sr: int = SR_DEFAULT) -> np.ndarray:
    """Second-order high-pass filter in SOS format."""
    w0 = 2.0 * math.pi * _clamp_freq(fc_hz, sr) / float(sr)
    c = math.cos(w0)
    s = math.sin(w0)
    alpha = s / (2.0 * max(0.2, float(q)))
    b0 = 0.5 * (1.0 + c)
    b1 = -(1.0 + c)
    b2 = 0.5 * (1.0 + c)
    a0 = 1.0 + alpha
    a1 = -2.0 * c
    a2 = 1.0 - alpha
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def ensure_stereo(audio: np.ndarray) -> np.ndarray:
    """Convert 1D or 2D audio array to contiguous float64 stereo shape (N, 2)."""
    arr = np.asarray(audio, dtype=np.float64)
    if arr.ndim == 1:
        return np.column_stack([arr, arr]).astype(np.float64, copy=False)
    if arr.ndim == 2:
        if arr.shape[1] == 2:
            return np.ascontiguousarray(arr, dtype=np.float64)
        if arr.shape[1] == 1:
            return np.repeat(arr, 2, axis=1).astype(np.float64, copy=False)
        if arr.shape[0] == 2 and arr.shape[1] > 2:
            return np.ascontiguousarray(arr.T, dtype=np.float64)
        return np.ascontiguousarray(arr[:, :2], dtype=np.float64)
    raise ValueError(f"Unsupported audio array shape: {arr.shape}")


def apply_ms_width(stereo: np.ndarray, width: float) -> np.ndarray:
    """Adjust stereo image width via mid-side matrix decomposition."""
    st = ensure_stereo(stereo)
    w = max(0.0, min(2.0, float(width)))
    if abs(w - 1.0) < 1e-6:
        return st.copy()
    mid = 0.5 * (st[:, 0] + st[:, 1])
    side = 0.5 * (st[:, 0] - st[:, 1]) * w
    out = np.empty_like(st)
    out[:, 0] = mid + side
    out[:, 1] = mid - side
    return out


def _one_pole_env(x: np.ndarray, tau_s: float, sr: int) -> np.ndarray:
    """First-order exponential smoothing envelope detector."""
    alpha = math.exp(-1.0 / max(1.0, float(tau_s) * float(sr)))
    return signal.lfilter([1.0 - alpha], [1.0, -alpha], x)


def _apply_micro_transient_shaper(
    stereo: np.ndarray,
    boost: float,
    warmth_drive: float,
    sr: int,
) -> np.ndarray:
    """Fast differential envelope transient enhancement and gentle warmth."""
    out = stereo.copy()
    if boost > 1e-6 and out.shape[0] > 16:
        mono_abs = np.maximum(np.abs(out[:, 0]), np.abs(out[:, 1]))
        env_fast = _one_pole_env(mono_abs, tau_s=0.004, sr=sr)
        env_slow = _one_pole_env(mono_abs, tau_s=0.048, sr=sr)
        ratio = np.clip((env_fast - env_slow) / (env_slow + 0.008), 0.0, 1.6)
        gain = 1.0 + float(boost) * ratio
        # Smooth gain curve slightly over 2 ms to prevent zipper noise
        gain = _one_pole_env(gain, tau_s=0.002, sr=sr)
        out *= gain[:, None]
    if warmth_drive > 1e-6:
        drive = 1.0 + 1.8 * float(warmth_drive)
        norm = math.tanh(drive)
        out = np.tanh(out * drive) / max(1e-6, norm)
    return out


def apply_aesthetic_preset(
    stereo: np.ndarray,
    aesthetic_id: str,
    sr: int = SR_DEFAULT,
) -> np.ndarray:
    """Apply one of the 6 public aesthetic mastering presets to stereo audio."""
    st = ensure_stereo(stereo)
    key = (aesthetic_id or "neutral").strip().lower()
    if key not in AESTHETICS:
        raise ValueError(
            f"Unknown aesthetic preset '{aesthetic_id}'. "
            f"Valid options: {', '.join(AESTHETICS.keys())}"
        )
    preset = AESTHETICS[key]
    if key == "neutral":
        return st.copy()

    out = st.copy()
    sos_sections: list[np.ndarray] = []
    for band in preset["eq"]:
        btype = band["type"]
        if btype == "lowshelf":
            sos_sections.append(
                biquad_lowshelf_sos(band["fc_hz"], band["gain_db"], band.get("slope", 0.707), sr)
            )
        elif btype == "highshelf":
            sos_sections.append(
                biquad_highshelf_sos(band["fc_hz"], band["gain_db"], band.get("slope", 0.707), sr)
            )
        elif btype == "peak":
            sos_sections.append(
                biquad_peak_sos(band["fc_hz"], band.get("q", 1.2), band["gain_db"], sr)
            )

    if sos_sections:
        sos = np.vstack(sos_sections)
        out = signal.sosfilt(sos, out, axis=0)

    out = _apply_micro_transient_shaper(
        out,
        boost=float(preset.get("transient_boost", 0.0)),
        warmth_drive=float(preset.get("warmth_drive", 0.0)),
        sr=sr,
    )
    out = apply_ms_width(out, float(preset.get("width", 1.0)))
    return out


# ---------------------------------------------------------------------------
# Sibling `ir_vault.py` Integration with Graceful Acoustic Fallback
# ---------------------------------------------------------------------------

_FALLBACK_VENUES: dict[str, dict[str, Any]] = {
    "dry": {
        "id": "dry",
        "label": "干声直出",
        "rt60_s": 0.0,
        "predelay_ms": 0.0,
        "hf_damp_hz": 18000.0,
    },
    "dry_studio": {
        "id": "dry_studio",
        "label": "棚录极干参考",
        "rt60_s": 0.16,
        "predelay_ms": 4.0,
        "hf_damp_hz": 11000.0,
    },
    "dark_study": {
        "id": "dark_study",
        "label": "暗木书房",
        "rt60_s": 0.65,
        "predelay_ms": 10.0,
        "hf_damp_hz": 6200.0,
    },
    "concrete_alley": {
        "id": "concrete_alley",
        "label": "混凝土巷战窄街",
        "rt60_s": 1.15,
        "predelay_ms": 16.0,
        "hf_damp_hz": 7400.0,
    },
    "steel_turret": {
        "id": "steel_turret",
        "label": "密闭厚钢装甲炮塔",
        "rt60_s": 0.55,
        "predelay_ms": 6.0,
        "hf_damp_hz": 8500.0,
    },
    "carrier_deck": {
        "id": "carrier_deck",
        "label": "航母开阔海面钢甲板",
        "rt60_s": 1.65,
        "predelay_ms": 28.0,
        "hf_damp_hz": 6000.0,
    },
    "mountain_valley": {
        "id": "mountain_valley",
        "label": "高原山脊与深谷",
        "rt60_s": 3.80,
        "predelay_ms": 68.0,
        "hf_damp_hz": 3600.0,
    },
    "celestial_hall": {
        "id": "celestial_hall",
        "label": "白玉巨构圣殿",
        "rt60_s": 4.20,
        "predelay_ms": 38.0,
        "hf_damp_hz": 5200.0,
    },
    "underground_bunker": {
        "id": "underground_bunker",
        "label": "地下混凝土军械掩体",
        "rt60_s": 2.20,
        "predelay_ms": 22.0,
        "hf_damp_hz": 3800.0,
    },
}

_FALLBACK_DISTANCES: dict[str, dict[str, Any]] = {
    "close": {
        "id": "close",
        "label": "贴脸近场",
        "air_fc_hz": 14000.0,
        "air_gain_db": 0.0,
        "prox_gain_db": 0.5,
        "width": 1.0,
        "diffuse_mix": 0.0,
    },
    "mid_100m": {
        "id": "mid_100m",
        "label": "百米中景",
        "air_fc_hz": 6800.0,
        "air_gain_db": -3.2,
        "prox_gain_db": -0.8,
        "width": 0.84,
        "diffuse_mix": 0.14,
    },
    "far_500m": {
        "id": "far_500m",
        "label": "五百米远景",
        "air_fc_hz": 3000.0,
        "air_gain_db": -7.5,
        "prox_gain_db": -2.2,
        "width": 0.60,
        "diffuse_mix": 0.28,
    },
    "occluded": {
        "id": "occluded",
        "label": "遮挡闷隔",
        "air_fc_hz": 1400.0,
        "air_gain_db": -12.0,
        "prox_gain_db": 1.0,
        "width": 0.65,
        "diffuse_mix": 0.18,
    },
}

_IR_VAULT_MOD: Any | None = None
_IR_CACHE: dict[tuple[str, int], np.ndarray] = {}


def _load_ir_vault() -> Any | None:
    """Attempt to import sibling `ir_vault` module with contract verification."""
    global _IR_VAULT_MOD
    if _IR_VAULT_MOD is not None:
        return _IR_VAULT_MOD
    scripts_dir = str(Path(__file__).resolve().parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        mod = importlib.import_module("ir_vault")
    except Exception:
        return None
    required = ("VENUES", "DISTANCES", "apply_venue_reverb", "apply_distance_profile")
    if all(hasattr(mod, name) for name in required):
        _IR_VAULT_MOD = mod
        return mod
    return None


def get_available_venues() -> dict[str, Any]:
    mod = _load_ir_vault()
    if mod is not None:
        return dict(mod.VENUES)
    return dict(_FALLBACK_VENUES)


def get_available_distances() -> dict[str, Any]:
    mod = _load_ir_vault()
    if mod is not None:
        return dict(mod.DISTANCES)
    return dict(_FALLBACK_DISTANCES)


def _synth_fallback_ir(venue_id: str, sr: int) -> np.ndarray:
    """Synthesize a clean decorrelated stereo impulse response for fallback mode."""
    key = (venue_id, sr)
    if key in _IR_CACHE:
        return _IR_CACHE[key]

    spec = _FALLBACK_VENUES.get(venue_id) or _FALLBACK_VENUES["celestial_hall"]
    rt60 = float(spec["rt60_s"])
    if rt60 <= 0.01:
        ir = np.zeros((2, 2), dtype=np.float64)
        ir[0, :] = 1.0
        _IR_CACHE[key] = ir
        return ir

    n_ir = max(256, int(round(min(5.0, rt60 * 1.15) * sr)))
    predelay = int(round(float(spec["predelay_ms"]) * 0.001 * sr))
    t = np.arange(n_ir, dtype=np.float64) / float(sr)

    seed = sum((i + 1) * ord(ch) for i, ch in enumerate(venue_id)) & 0xFFFFFFFF
    rng = np.random.default_rng(seed)
    ir = np.zeros((n_ir, 2), dtype=np.float64)

    # Early reflection taps (decorrelated left/right)
    early_ms_l = [11.0, 19.3, 27.8, 39.1, 52.7, 68.4]
    early_ms_r = [12.4, 21.1, 31.2, 42.6, 56.3, 73.1]
    for idx, (ml, mr) in enumerate(zip(early_ms_l, early_ms_r)):
        amp = 0.55 * (0.76 ** idx)
        il = predelay + int(round(ml * 0.001 * sr))
        ir_idx = predelay + int(round(mr * 0.001 * sr))
        if 0 <= il < n_ir:
            ir[il, 0] += amp * (1.0 if idx % 2 == 0 else -1.0)
        if 0 <= ir_idx < n_ir:
            ir[ir_idx, 1] += amp * (-1.0 if idx % 2 == 0 else 1.0)

    # Diffuse late tail: exponentially decaying independent noise bursts
    tail_start = min(n_ir - 1, predelay + int(round(0.025 * sr)))
    tail_len = n_ir - tail_start
    if tail_len > 32:
        t_tail = np.arange(tail_len, dtype=np.float64) / float(sr)
        decay_rate = 6.907755278982137 / max(0.15, rt60)
        env = np.exp(-decay_rate * t_tail)
        # Smooth onset ramp over 35 ms
        onset = np.minimum(1.0, t_tail / 0.035)
        env *= onset * onset
        noise = rng.uniform(-1.0, 1.0, size=(tail_len, 2))
        tail = noise * env[:, None]
        sos_lp = biquad_lowpass_sos(float(spec["hf_damp_hz"]), q=0.707, sr=sr)
        sos_hp = biquad_highpass_sos(85.0, q=0.707, sr=sr)
        tail = signal.sosfilt(np.vstack([sos_hp, sos_lp]), tail, axis=0)
        ir[tail_start:] += 0.35 * tail

    # Normalize IR energy for consistent wet/dry balance
    energy = float(np.sqrt(np.sum(ir * ir) / 2.0) + 1e-12)
    ir /= energy
    _IR_CACHE[key] = ir
    return ir


def _fallback_apply_venue_reverb(
    stereo: np.ndarray,
    venue_id: str,
    wet_mix: float,
    sr: int,
) -> np.ndarray:
    st = ensure_stereo(stereo)
    wet = max(0.0, min(1.0, float(wet_mix)))
    vid = (venue_id or "dry").strip().lower()
    if vid in ("", "dry", "none") or wet <= 1e-6:
        return st.copy()

    ir = _synth_fallback_ir(vid, sr)
    n = st.shape[0]
    wet_l = signal.oaconvolve(st[:, 0], ir[:, 0], mode="full")[:n]
    wet_r = signal.oaconvolve(st[:, 1], ir[:, 1], mode="full")[:n]
    wet_sig = np.column_stack([wet_l, wet_r])
    dry_gain = math.cos(0.5 * math.pi * wet)
    wet_gain = math.sin(0.5 * math.pi * wet)
    return dry_gain * st + wet_gain * wet_sig


def _fallback_apply_distance_profile(
    stereo: np.ndarray,
    distance_id: str,
    sr: int,
) -> np.ndarray:
    st = ensure_stereo(stereo)
    did = (distance_id or "").strip().lower()
    if not did or did in ("none", "neutral"):
        return st.copy()
    spec = _FALLBACK_DISTANCES.get(did)
    if spec is None:
        return st.copy()

    out = st.copy()
    sos_list = [
        biquad_highshelf_sos(spec["air_fc_hz"], spec["air_gain_db"], slope=0.65, sr=sr),
        biquad_lowshelf_sos(140.0, spec["prox_gain_db"], slope=0.70, sr=sr),
    ]
    out = signal.sosfilt(np.vstack(sos_list), out, axis=0)
    out = apply_ms_width(out, spec["width"])
    diffuse = float(spec.get("diffuse_mix", 0.0))
    if diffuse > 1e-4:
        out = _fallback_apply_venue_reverb(out, "dark_study", diffuse * 0.45, sr)
    return out


def apply_venue_reverb_safe(
    stereo: np.ndarray,
    venue_id: str | None,
    wet_mix: float,
    sr: int = SR_DEFAULT,
) -> tuple[np.ndarray, str]:
    """Dispatch venue reverb to `ir_vault` if available, else acoustic fallback."""
    st = ensure_stereo(stereo)
    vid = (venue_id or "").strip()
    wet = max(0.0, min(1.0, float(wet_mix)))
    if not vid or vid.lower() in ("none", "dry") or wet <= 1e-6:
        return st.copy(), "bypass"

    mod = _load_ir_vault()
    if mod is not None:
        try:
            res = mod.apply_venue_reverb(st, vid, wet, sr)
            return ensure_stereo(res), "ir_vault"
        except Exception:
            pass
    return _fallback_apply_venue_reverb(st, vid, wet, sr), "fallback"


def apply_distance_profile_safe(
    stereo: np.ndarray,
    distance_id: str | None,
    sr: int = SR_DEFAULT,
) -> tuple[np.ndarray, str]:
    """Dispatch distance profile to `ir_vault` if available, else acoustic fallback."""
    st = ensure_stereo(stereo)
    did = (distance_id or "").strip()
    if not did or did.lower() in ("none", "neutral"):
        return st.copy(), "bypass"

    mod = _load_ir_vault()
    if mod is not None:
        try:
            res = mod.apply_distance_profile(st, did, sr)
            return ensure_stereo(res), "ir_vault"
        except Exception:
            pass
    return _fallback_apply_distance_profile(st, did, sr), "fallback"


# ---------------------------------------------------------------------------
# Broadcast K-Weighted Loudness (LUFS) & Soft-Knee True-Peak Limiter
# ---------------------------------------------------------------------------

def _k_weight_sos(sr: int) -> np.ndarray:
    """Two-stage broadcast K-weighting filter in SOS format."""
    if sr == 48_000:
        stage1 = np.array(
            [[1.53512485958697, -2.69169618940638, 1.19839281085285,
              1.0, -1.69065929318241, 0.73248077421585]],
            dtype=np.float64,
        )
        stage2 = np.array(
            [[1.0, -2.0, 1.0,
              1.0, -1.99004745483398, 0.99007225036621]],
            dtype=np.float64,
        )
        return np.vstack([stage1, stage2])
    # Arbitrary sample rate equivalent high-shelf + low-cut stages
    stage1 = biquad_highshelf_sos(1681.974, 4.0, slope=0.7072, sr=sr)
    stage2 = biquad_highpass_sos(38.135, q=0.5003, sr=sr)
    return np.vstack([stage1, stage2])


def measure_integrated_lufs(stereo: np.ndarray, sr: int = SR_DEFAULT) -> float:
    """Compute gated integrated K-weighted loudness in LUFS."""
    st = ensure_stereo(stereo)
    n = st.shape[0]
    if n == 0:
        return -120.0
    weighted = signal.sosfilt(_k_weight_sos(sr), st, axis=0)

    block_len = max(1, int(round(0.400 * sr)))
    hop_len = max(1, int(round(0.100 * sr)))

    if n < block_len:
        power = float(np.mean(weighted[:, 0] ** 2) + np.mean(weighted[:, 1] ** 2))
        return -0.691 + 10.0 * math.log10(max(power, 1e-18))

    sq_sum = weighted[:, 0] ** 2 + weighted[:, 1] ** 2
    csum = np.concatenate([[0.0], np.cumsum(sq_sum, dtype=np.float64)])
    starts = np.arange(0, n - block_len + 1, hop_len)
    block_powers = (csum[starts + block_len] - csum[starts]) / float(block_len)
    block_lufs = -0.691 + 10.0 * np.log10(np.maximum(block_powers, 1e-18))

    # Stage 1: absolute gate at -70 LUFS
    abs_mask = block_lufs > -70.0
    if not np.any(abs_mask):
        return -120.0
    ungated_mean = float(np.mean(block_powers[abs_mask]))
    rel_thresh = (-0.691 + 10.0 * math.log10(max(ungated_mean, 1e-18))) - 10.0

    # Stage 2: relative gate at -10 LU below Stage-1 average
    rel_mask = abs_mask & (block_lufs > rel_thresh)
    if not np.any(rel_mask):
        return -0.691 + 10.0 * math.log10(max(ungated_mean, 1e-18))
    gated_mean = float(np.mean(block_powers[rel_mask]))
    return -0.691 + 10.0 * math.log10(max(gated_mean, 1e-18))


def measure_true_peak_db(stereo: np.ndarray, oversample: int = 4) -> float:
    """Measure inter-sample true peak (dBTP) via polyphase oversampling."""
    st = ensure_stereo(stereo)
    if st.shape[0] == 0:
        return -120.0
    if oversample > 1 and st.shape[0] >= 16:
        up = signal.resample_poly(st, oversample, 1, axis=0)
        peak = float(np.max(np.abs(up)))
    else:
        peak = float(np.max(np.abs(st)))
    return 20.0 * math.log10(max(peak, 1e-12))


def soft_knee_true_peak_limiter(
    stereo: np.ndarray,
    ceiling_db: float = TRUE_PEAK_CEILING_DB,
    sr: int = SR_DEFAULT,
) -> np.ndarray:
    """Transparent lookahead soft-knee limiter holding true peaks <= ceiling_db."""
    st = ensure_stereo(stereo)
    if st.shape[0] == 0:
        return st.copy()

    ceiling = 10.0 ** (float(ceiling_db) / 20.0)
    # Slight safety margin inside limiter envelope for inter-sample peaks
    target_env_ceil = ceiling * 0.965
    knee_start = target_env_ceil * (10.0 ** (-2.4 / 20.0))  # 2.4 dB soft knee below ceiling

    # 1. Linked stereo peak envelope with symmetric lookahead
    peak_raw = np.maximum(np.abs(st[:, 0]), np.abs(st[:, 1]))
    lookahead_win = max(5, int(round(0.005 * sr)) | 1)
    peak_hold = ndimage.maximum_filter1d(peak_raw, size=lookahead_win, mode="nearest")

    # Smooth release envelope (two-pass smoothing + maximum preservation)
    rel_alpha = math.exp(-1.0 / max(1.0, 0.055 * sr))
    atk_alpha = math.exp(-1.0 / max(1.0, 0.0012 * sr))
    smooth_rel = signal.lfilter([1.0 - rel_alpha], [1.0, -rel_alpha], peak_hold)
    peak_env = np.maximum(peak_hold, smooth_rel)
    env = signal.lfilter([1.0 - atk_alpha], [1.0, -atk_alpha], peak_env)
    env = np.maximum(env, peak_raw)

    # 2. Compute smooth soft-knee gain reduction curve
    gain = np.ones_like(env)
    knee_width = max(1e-6, target_env_ceil - knee_start)
    in_knee = (env > knee_start) & (env <= target_env_ceil)
    above = env > target_env_ceil

    if np.any(in_knee):
        x = (env[in_knee] - knee_start) / knee_width  # [0, 1]
        # Quadratic C1 soft-knee compression approaching target_env_ceil
        out_lvl = knee_start + knee_width * (x - 0.35 * x * x)
        gain[in_knee] = out_lvl / np.maximum(env[in_knee], 1e-12)
    if np.any(above):
        # Smooth asymptotic transition above knee to strict ceiling
        excess = env[above] - target_env_ceil
        out_lvl = knee_start + 0.65 * knee_width + (0.35 * knee_width) * np.tanh(
            excess / max(1e-6, 0.35 * knee_width)
        )
        gain[above] = np.minimum(1.0, out_lvl / np.maximum(env[above], 1e-12))

    # Gentle zero-phase smoothing of gain to eliminate modulation roughness
    smooth_win = max(3, int(round(0.002 * sr)))
    if smooth_win > 1 and st.shape[0] > smooth_win:
        kernel = np.ones(smooth_win, dtype=np.float64) / float(smooth_win)
        gain_sm = np.convolve(gain, kernel, mode="same")
        gain = np.minimum(gain, gain_sm)

    out = st * gain[:, None]

    # 3. Safety true-peak verification & micro-trim so dBTP strictly <= ceiling_db
    tp_db = measure_true_peak_db(out, oversample=4)
    if tp_db > ceiling_db:
        trim_lin = 10.0 ** ((ceiling_db - tp_db - 0.02) / 20.0)
        out *= trim_lin

    # Hard numerical guard against any floating-point drift past full scale
    max_abs = float(np.max(np.abs(out)))
    if max_abs > ceiling:
        out *= (ceiling / max_abs) * 0.999

    return out


def normalize_lufs_with_limiter(
    stereo: np.ndarray,
    target_lufs: float = DEFAULT_TARGET_LUFS,
    ceiling_db: float = TRUE_PEAK_CEILING_DB,
    sr: int = SR_DEFAULT,
) -> np.ndarray:
    """Normalize integrated loudness to target_lufs with true-peak soft-knee protection."""
    st = ensure_stereo(stereo)
    if st.shape[0] == 0:
        return st.copy()
    cur_lufs = measure_integrated_lufs(st, sr=sr)
    if cur_lufs <= -100.0:
        return st.copy()

    # Limit boost to +24 dB to avoid raising pure silence noise floors excessively
    gain_db = max(-36.0, min(24.0, float(target_lufs) - cur_lufs))
    out = st * (10.0 ** (gain_db / 20.0))
    out = soft_knee_true_peak_limiter(out, ceiling_db=ceiling_db, sr=sr)

    # Single refinement pass if limiter pulled integrated loudness slightly below target
    post_lufs = measure_integrated_lufs(out, sr=sr)
    delta_db = float(target_lufs) - post_lufs
    if 0.25 < delta_db <= 4.0:
        out = out * (10.0 ** (delta_db / 20.0))
        out = soft_knee_true_peak_limiter(out, ceiling_db=ceiling_db, sr=sr)
    return out


# ---------------------------------------------------------------------------
# Audio Decoding, Encoding, and Track Placement
# ---------------------------------------------------------------------------

def decode_audio_ffmpeg(path: Path, sr: int = SR_DEFAULT) -> np.ndarray:
    """Decode any audio file via ffmpeg to exact sr float64 stereo (N, 2)."""
    if not path.is_file():
        raise FileNotFoundError(f"Audio file not found: {path}")
    cmd = [
        "ffmpeg",
        "-v", "error",
        "-i", str(path),
        "-f", "f64le",
        "-acodec", "pcm_f64le",
        "-ac", "2",
        "-ar", str(int(sr)),
        "pipe:1",
    ]
    proc = subprocess.run(cmd, capture_output=True, check=False)
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"ffmpeg decode failed for {path}: {err}")
    raw = proc.stdout
    if not raw:
        return np.zeros((0, 2), dtype=np.float64)
    # Trim trailing partial frame if any
    frame_bytes = 16  # 2 channels * 8 bytes float64
    usable = (len(raw) // frame_bytes) * frame_bytes
    return np.frombuffer(raw[:usable], dtype=np.float64).reshape(-1, 2).copy()


def write_wav_16bit(path: Path, stereo: np.ndarray, sr: int = SR_DEFAULT) -> int:
    """Write 16-bit stereo PCM WAV and return count of clipped samples."""
    st = ensure_stereo(stereo)
    path.parent.mkdir(parents=True, exist_ok=True)
    clipped = int(np.sum(np.abs(st) >= 0.99999))
    pcm = np.clip(np.round(st * 32767.0), -32768, 32767).astype(np.int16)
    wavfile.write(str(path), int(sr), pcm)
    return clipped


def write_mp3_320k(path: Path, stereo: np.ndarray, sr: int = SR_DEFAULT) -> None:
    """Encode float64 stereo audio directly to 320 kbps CBR MP3 via ffmpeg."""
    st = ensure_stereo(stereo)
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = np.clip(np.round(st * 32767.0), -32768, 32767).astype(np.int16)
    cmd = [
        "ffmpeg",
        "-y",
        "-v", "error",
        "-f", "s16le",
        "-ar", str(int(sr)),
        "-ac", "2",
        "-i", "pipe:0",
        "-codec:a", "libmp3lame",
        "-b:a", "320k",
        "-ar", str(int(sr)),
        "-ac", "2",
        str(path),
    ]
    proc = subprocess.run(cmd, input=pcm.tobytes(), capture_output=True, check=False)
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"ffmpeg MP3 encode failed for {path}: {err}")


def _resolve_track_audio_path(assets_dir: Path, source_item: str, stem: str | None) -> Path:
    """Resolve source_item + optional stem to the highest-quality audio file."""
    item_dir = assets_dir / "items" / source_item
    if not item_dir.is_dir():
        raise FileNotFoundError(f"Source item directory not found: {item_dir}")

    meta_path = item_dir / "item.json"
    meta: dict[str, Any] = {}
    if meta_path.is_file():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))

    # Stem lookup
    if stem and str(stem).strip().lower() not in ("master", "none"):
        stem_id = str(stem).strip()
        # 1. Check item.json stems list
        for entry in meta.get("stems", []):
            if entry.get("id") == stem_id:
                rel = entry.get("file")
                if rel:
                    p = item_dir / rel
                    wav_alt = p.with_suffix(".wav")
                    if wav_alt.is_file():
                        return wav_alt
                    if p.is_file():
                        return p
        # 2. Direct path probes
        candidates = [
            item_dir / "stems" / f"{stem_id}.wav",
            item_dir / "stems" / f"{stem_id}.mp3",
            item_dir / stem_id,
        ]
        for cand in candidates:
            if cand.is_file():
                return cand
        raise FileNotFoundError(f"Stem '{stem_id}' not found under {item_dir}")

    # Master lookup (prefer lossless WAV for offline lossless bus mixing)
    audio_meta = meta.get("audio", {})
    candidates = []
    if audio_meta.get("lossless"):
        candidates.append(item_dir / audio_meta["lossless"])
    candidates.append(item_dir / "master.wav")
    if audio_meta.get("master"):
        candidates.append(item_dir / audio_meta["master"])
    candidates.append(item_dir / "master.mp3")

    for cand in candidates:
        if cand.is_file():
            return cand
    raise FileNotFoundError(f"Master audio not found under {item_dir}")


def _raised_cosine_fade(n: int, fade_in: bool = True) -> np.ndarray:
    """Smooth zero-derivative-endpoint raised-cosine fade curve of length n."""
    if n <= 0:
        return np.zeros(0, dtype=np.float64)
    if n == 1:
        return np.array([1.0 if fade_in else 0.0], dtype=np.float64)
    u = np.linspace(0.0, 1.0, n, dtype=np.float64)
    curve = 0.5 * (1.0 - np.cos(math.pi * u))
    return curve if fade_in else (1.0 - curve)


def _equal_power_fade(n: int) -> tuple[np.ndarray, np.ndarray]:
    """Equal-power sin/cos crossfade curves (fade_in, fade_out) of length n."""
    if n <= 0:
        empty = np.zeros(0, dtype=np.float64)
        return empty, empty
    ang = np.linspace(0.0, 0.5 * math.pi, n, dtype=np.float64)
    return np.sin(ang), np.cos(ang)


def _place_track_on_bus(
    bus: np.ndarray,
    clip: np.ndarray,
    start_idx: int,
    gain_lin: float,
    loop: bool,
    sr: int,
) -> None:
    """Mix a single track onto the stereo bus with click-free loop crossfading."""
    total_n = bus.shape[0]
    clip_n = clip.shape[0]
    if total_n == 0 or clip_n == 0 or start_idx >= total_n:
        return

    scaled = clip * float(gain_lin)

    if not loop:
        s0 = max(0, start_idx)
        c0 = s0 - start_idx
        take = min(total_n - s0, clip_n - c0)
        if take <= 0:
            return
        seg = scaled[c0 : c0 + take].copy()
        # Prevent click if clip is truncated early by composition end
        if c0 + take < clip_n:
            fade_n = min(take, int(round(0.020 * sr)))
            seg[-fade_n:] *= _raised_cosine_fade(fade_n, fade_in=False)[:, None]
        bus[s0 : s0 + take] += seg
        return

    # Looping placement with smooth short equal-power crossfade between repetitions
    xfade_n = min(clip_n // 4, int(round(0.025 * sr)))
    step = max(1, clip_n - xfade_n)
    fade_in_c, fade_out_c = _equal_power_fade(xfade_n)

    need_len = total_n - max(0, start_idx)
    if start_idx < 0:
        skip = -start_idx
        buf_len = skip + total_n
    else:
        skip = 0
        buf_len = need_len

    loop_buf = np.zeros((buf_len, 2), dtype=np.float64)
    pos = 0
    rep = 0
    while pos < buf_len:
        take = min(clip_n, buf_len - pos)
        chunk = scaled[:take].copy()
        if rep > 0 and xfade_n > 0:
            fi = min(xfade_n, take)
            chunk[:fi] *= fade_in_c[:fi, None]
        # Apply fade-out on the tail overlap if another repetition will follow
        if xfade_n > 0 and (pos + step) < buf_len and take > (clip_n - xfade_n):
            tail_start = clip_n - xfade_n
            avail = take - tail_start
            chunk[tail_start : tail_start + avail] *= fade_out_c[:avail, None]
        loop_buf[pos : pos + take] += chunk
        pos += step
        rep += 1

    # Gentle 25 ms fade-out at composition boundary so looped ambience ends cleanly
    out_seg = loop_buf[skip : skip + (total_n - max(0, start_idx))]
    fade_end = min(out_seg.shape[0], int(round(0.025 * sr)))
    if fade_end > 1:
        out_seg[-fade_end:] *= _raised_cosine_fade(fade_end, fade_in=False)[:, None]
    # Gentle 8 ms fade-in at loop entry to avoid startup transient click
    fade_beg = min(out_seg.shape[0], int(round(0.008 * sr)))
    if fade_beg > 1:
        out_seg[:fade_beg] *= _raised_cosine_fade(fade_beg, fade_in=True)[:, None]

    bus[max(0, start_idx) : max(0, start_idx) + out_seg.shape[0]] += out_seg


# ---------------------------------------------------------------------------
# Core Composition Renderer
# ---------------------------------------------------------------------------

def render_composition_dict(
    comp: dict[str, Any],
    assets_dir: Path,
    out_wav: Path | None = None,
    out_mp3: Path | None = None,
    sr: int = SR_DEFAULT,
) -> dict[str, Any]:
    """Render a composition dictionary into a mastered stereo mix and export files."""
    assets_root = Path(assets_dir).resolve()
    tracks = list(comp.get("tracks", []))
    if not tracks:
        raise ValueError("Composition contains no tracks.")

    # Resolve mute/solo state
    has_solo = any(bool(t.get("solo", False)) for t in tracks)
    active_tracks: list[dict[str, Any]] = []
    for t in tracks:
        if has_solo:
            if bool(t.get("solo", False)):
                active_tracks.append(t)
        else:
            if not bool(t.get("muted", False)):
                active_tracks.append(t)

    # Decode active clips
    decoded_tracks: list[tuple[dict[str, Any], np.ndarray, str]] = []
    inferred_end_s = 0.0
    for t in active_tracks:
        src_item = str(t["source_item"])
        stem = t.get("stem")
        audio_path = _resolve_track_audio_path(assets_root, src_item, stem)
        clip = decode_audio_ffmpeg(audio_path, sr=sr)
        offset_s = float(t.get("offset_s", 0.0))
        clip_end_s = offset_s + clip.shape[0] / float(sr)
        if not bool(t.get("loop", False)):
            inferred_end_s = max(inferred_end_s, clip_end_s)
        elif inferred_end_s <= 0.0:
            inferred_end_s = max(inferred_end_s, clip_end_s)
        decoded_tracks.append((t, clip, str(audio_path)))

    duration_s = float(comp.get("duration_s") or 0.0)
    if duration_s <= 0.0:
        duration_s = max(1.0, inferred_end_s)
    total_samples = max(1, int(round(duration_s * sr)))

    # 1. Mix active tracks onto float64 bus
    bus = np.zeros((total_samples, 2), dtype=np.float64)
    rendered_info: list[dict[str, Any]] = []
    for t, clip, resolved_path in decoded_tracks:
        offset_s = float(t.get("offset_s", 0.0))
        gain_db = float(t.get("gain_db", 0.0))
        gain_lin = 10.0 ** (gain_db / 20.0)
        loop = bool(t.get("loop", False))
        start_idx = int(round(offset_s * sr))
        _place_track_on_bus(bus, clip, start_idx, gain_lin, loop, sr)
        rendered_info.append(
            {
                "source_item": t["source_item"],
                "stem": t.get("stem"),
                "offset_s": offset_s,
                "gain_db": gain_db,
                "loop": loop,
                "resolved_file": resolved_path,
            }
        )

    # Remove residual DC offset before mastering chain
    bus -= np.mean(bus, axis=0, keepdims=True)

    # 2. Mastering chain: distance -> venue_ir + reverb_mix -> aesthetic -> LUFS + limiter
    mastering = dict(comp.get("mastering") or {})
    distance_id = mastering.get("distance")
    venue_ir = mastering.get("venue_ir")
    reverb_mix = float(mastering.get("reverb_mix", 0.0) or 0.0)
    aesthetic_id = str(mastering.get("aesthetic") or "neutral").strip().lower()
    target_lufs = float(mastering.get("target_lufs", DEFAULT_TARGET_LUFS))

    if aesthetic_id not in AESTHETICS:
        raise ValueError(
            f"Unknown aesthetic preset '{aesthetic_id}'. "
            f"Valid options: {', '.join(AESTHETICS.keys())}"
        )

    # Respect aesthetic wet-scaling (e.g. 'intimate' gently tames excessive wet tail)
    effective_wet = max(
        0.0,
        min(1.0, reverb_mix * float(AESTHETICS[aesthetic_id].get("wet_scale", 1.0))),
    )

    processed = bus
    processed, dist_engine = apply_distance_profile_safe(processed, distance_id, sr=sr)
    processed, venue_engine = apply_venue_reverb_safe(processed, venue_ir, effective_wet, sr=sr)

    # Keep exact composition length (in case convolution engine returned an extended tail)
    if processed.shape[0] > total_samples:
        processed = processed[:total_samples].copy()
        tail_fade = min(total_samples, int(round(0.035 * sr)))
        if tail_fade > 1:
            processed[-tail_fade:] *= _raised_cosine_fade(tail_fade, fade_in=False)[:, None]
    elif processed.shape[0] < total_samples:
        pad = np.zeros((total_samples - processed.shape[0], 2), dtype=np.float64)
        processed = np.vstack([processed, pad])

    processed = apply_aesthetic_preset(processed, aesthetic_id, sr=sr)
    processed = normalize_lufs_with_limiter(
        processed,
        target_lufs=target_lufs,
        ceiling_db=TRUE_PEAK_CEILING_DB,
        sr=sr,
    )

    # Micro 2 ms edge safety ramps to guarantee click-free file boundaries
    edge_n = min(total_samples // 10, int(round(0.002 * sr)))
    if edge_n > 1:
        processed[:edge_n] *= _raised_cosine_fade(edge_n, fade_in=True)[:, None]
        processed[-edge_n:] *= _raised_cosine_fade(edge_n, fade_in=False)[:, None]

    # 3. Export requested outputs
    clipped_samples = int(np.sum(np.abs(processed) >= 0.99999))
    outputs: dict[str, str] = {}
    if out_wav is not None:
        wav_path = Path(out_wav)
        clipped_samples = write_wav_16bit(wav_path, processed, sr=sr)
        outputs["wav"] = str(wav_path)
    if out_mp3 is not None:
        mp3_path = Path(out_mp3)
        write_mp3_320k(mp3_path, processed, sr=sr)
        outputs["mp3"] = str(mp3_path)

    # 4. Final objective acoustic metrics
    final_lufs = measure_integrated_lufs(processed, sr=sr)
    rms_val = float(np.sqrt(np.mean(processed * processed)) + 1e-12)
    peak_val = float(np.max(np.abs(processed)) + 1e-12)
    rms_db = 20.0 * math.log10(rms_val)
    peak_db = 20.0 * math.log10(peak_val)
    true_peak_db = measure_true_peak_db(processed, oversample=4)

    return {
        "composition_id": comp.get("id"),
        "title": comp.get("title"),
        "duration_s": round(total_samples / float(sr), 4),
        "sample_rate": int(sr),
        "tracks_rendered": len(rendered_info),
        "tracks": rendered_info,
        "mastering": {
            "distance": distance_id,
            "venue_ir": venue_ir,
            "reverb_mix": round(reverb_mix, 4),
            "effective_reverb_mix": round(effective_wet, 4),
            "aesthetic": aesthetic_id,
            "target_lufs": round(target_lufs, 3),
            "ceiling_dbtp": TRUE_PEAK_CEILING_DB,
            "distance_engine": dist_engine,
            "venue_engine": venue_engine,
        },
        "lufs": round(final_lufs, 3),
        "rms_db": round(rms_db, 3),
        "peak_db": round(peak_db, 3),
        "true_peak_db": round(true_peak_db, 3),
        "clipped_samples": int(clipped_samples),
        "outputs": outputs,
    }


# ---------------------------------------------------------------------------
# Command-Line Interface
# ---------------------------------------------------------------------------

def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Offline lossless DAG composition renderer and aesthetic/spatial mastering engine."
    )
    p.add_argument("composition", nargs="?", help="Path to composition JSON file.")
    p.add_argument(
        "--assets-dir",
        default=".agents/assets/audio-lib",
        help="Root directory of Audio Atlas assets (default: .agents/assets/audio-lib).",
    )
    p.add_argument("--out-mp3", default=None, help="Output 320 kbps stereo MP3 path.")
    p.add_argument("--out-wav", default=None, help="Output 48 kHz 16-bit PCM WAV path.")
    p.add_argument("--venue", default=None, help="Override mastering venue_ir preset ID.")
    p.add_argument("--wet", type=float, default=None, help="Override mastering reverb_mix (0.0-1.0).")
    p.add_argument("--distance", default=None, help="Override mastering distance preset ID.")
    p.add_argument(
        "--aesthetic",
        default=None,
        choices=list(AESTHETICS.keys()),
        help="Override aesthetic preset.",
    )
    p.add_argument(
        "--lufs",
        type=float,
        default=None,
        help="Override target integrated loudness in LUFS (default: -14.0).",
    )
    p.add_argument("--sr", type=int, default=SR_DEFAULT, help="Output sample rate in Hz (default: 48000).")
    p.add_argument(
        "--list-presets",
        action="store_true",
        help="Print available aesthetics, venues, and distances as JSON and exit.",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.list_presets:
        payload = {
            "aesthetics": AESTHETICS,
            "venues": get_available_venues(),
            "distances": get_available_distances(),
            "ir_vault_loaded": _load_ir_vault() is not None,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if not args.composition:
        parser.error("the following arguments are required: composition")

    comp_path = Path(args.composition)
    if not comp_path.is_file():
        print(f"Error: composition JSON not found: {comp_path}", file=sys.stderr)
        return 2

    comp = json.loads(comp_path.read_text(encoding="utf-8"))
    mastering = dict(comp.get("mastering") or {})
    if args.venue is not None:
        mastering["venue_ir"] = args.venue
    if args.wet is not None:
        mastering["reverb_mix"] = float(args.wet)
    if args.distance is not None:
        mastering["distance"] = args.distance
    if args.aesthetic is not None:
        mastering["aesthetic"] = args.aesthetic
    if args.lufs is not None:
        mastering["target_lufs"] = float(args.lufs)
    comp["mastering"] = mastering

    result = render_composition_dict(
        comp=comp,
        assets_dir=Path(args.assets_dir),
        out_wav=Path(args.out_wav) if args.out_wav else None,
        out_mp3=Path(args.out_mp3) if args.out_mp3 else None,
        sr=int(args.sr),
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
