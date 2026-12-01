#!/usr/bin/env python3
"""Permanent reusable DSP core, K-weighting perceptual loudness metering,
4x true-peak detection, zero-phase second-order biquad filtering, seamless
loop seam alignment, transparent linear-sum mastering, round-robin multi-variant
generation, audio I/O, and 3-panel dark diagnostic plotting for `audio-lib`.

Pure NumPy + SciPy + Matplotlib + ffmpeg.
"""
from __future__ import annotations

import math
import subprocess
from pathlib import Path
from typing import Any, Callable

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy import ndimage, signal
from scipy.io import wavfile

# ---------------------------------------------------------------------------
# 1. Constants & Category Perceptual Loudness Targets (LUFS)
# ---------------------------------------------------------------------------

SR: int = 48000

CATEGORY_TARGET_LUFS: dict[str, float] = {
    "weapon": -11.5,
    "impact": -12.0,
    "music": -14.0,
    "mechanism": -18.0,
    "ambience": -21.0,
    "vocal": -15.0,
}

_SQRT2_INV: float = 1.0 / math.sqrt(2.0)

__all__ = [
    "SR",
    "CATEGORY_TARGET_LUFS",
    "db_to_lin",
    "lin_to_db",
    "to_stereo",
    "rms_db",
    "peak_db",
    "midi_to_hz",
    "pan_gains",
    "raised_cosine_fade",
    "biquad_lowpass_sos",
    "biquad_highpass_sos",
    "biquad_bandpass_sos",
    "biquad_lowshelf_sos",
    "biquad_highshelf_sos",
    "biquad_peaking_sos",
    "sos_zero_phase",
    "circular_sosfilt",
    "apply_biquad",
    "biquad_lowpass",
    "biquad_highpass",
    "biquad_bandpass",
    "biquad_lowshelf",
    "biquad_highshelf",
    "biquad_peaking",
    "mono_below_hz",
    "circular_smooth",
    "periodic_colored_noise",
    "periodic_lfo_field",
    "circular_add",
    "circular_add_stereo",
    "add_mono",
    "tv_bandpass_1d",
    "circular_tv_bandpass",
    "k_weighting_sos",
    "measure_lufs",
    "measure_true_peak_db",
    "compute_metrics",
    "align_loop_seam",
    "transparent_mix_and_master",
    "generate_round_robin_variants",
    "save_wav_and_mp3",
    "load_audio",
    "plot_diagnostic",
]


# ---------------------------------------------------------------------------
# 2. Basic Signal & Level Primitives
# ---------------------------------------------------------------------------


def db_to_lin(db: float) -> float:
    """Convert decibel gain to linear amplitude ratio."""
    return float(10.0 ** (float(db) / 20.0))


def lin_to_db(x: float, floor_db: float = -120.0) -> float:
    """Convert non-negative linear amplitude to decibels with a safe floor."""
    val = abs(float(x))
    floor_lin = 10.0 ** (float(floor_db) / 20.0)
    if val <= floor_lin:
        return float(floor_db)
    return float(20.0 * math.log10(val))


def to_stereo(x: np.ndarray) -> np.ndarray:
    """Ensure audio array is a clean contiguous float64 stereo array of shape (N, 2)."""
    arr = np.asarray(x, dtype=np.float64)
    arr = np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0)
    if arr.ndim == 1:
        return np.column_stack([arr, arr]).astype(np.float64, copy=False)
    if arr.ndim == 2:
        if arr.shape[1] == 2:
            return np.ascontiguousarray(arr, dtype=np.float64)
        if arr.shape[1] == 1:
            col = arr[:, 0]
            return np.column_stack([col, col]).astype(np.float64, copy=False)
        if arr.shape[0] == 2 and arr.shape[1] > 2:
            return np.ascontiguousarray(arr.T, dtype=np.float64)
        # Downmix multi-channel (>2) evenly into L/R
        left = np.mean(arr[:, 0::2], axis=1)
        right = np.mean(arr[:, 1::2], axis=1)
        return np.column_stack([left, right]).astype(np.float64, copy=False)
    raise ValueError(f"Unsupported audio array shape: {arr.shape}")


def rms_db(x: np.ndarray) -> float:
    """Compute overall RMS level in dBFS."""
    arr = np.asarray(x, dtype=np.float64)
    if arr.size == 0:
        return -120.0
    rms = float(np.sqrt(np.mean(arr * arr)))
    return lin_to_db(rms, floor_db=-120.0)


def peak_db(x: np.ndarray) -> float:
    """Compute sample peak level in dBFS."""
    arr = np.asarray(x, dtype=np.float64)
    if arr.size == 0:
        return -120.0
    pk = float(np.max(np.abs(arr)))
    return lin_to_db(pk, floor_db=-120.0)


def midi_to_hz(midi: float) -> float:
    """Convert MIDI note number to frequency in Hz (A4 = 440 Hz)."""
    return float(440.0 * (2.0 ** ((float(midi) - 69.0) / 12.0)))


def pan_gains(pan: float) -> tuple[float, float]:
    """Constant-power stereo panning gains for pan in [-1.0, +1.0]."""
    p = max(-1.0, min(1.0, float(pan)))
    ang = 0.25 * math.pi * (p + 1.0)
    return math.cos(ang), math.sin(ang)


def raised_cosine_fade(
    audio: np.ndarray,
    fade_in_s: float = 0.01,
    fade_out_s: float = 0.05,
    sr: int = SR,
) -> np.ndarray:
    """Apply smooth raised-cosine (0.5 - 0.5*cos) fade-in and fade-out to 1D or 2D audio."""
    out = np.array(audio, dtype=np.float64, copy=True)
    n = out.shape[0]
    if n == 0:
        return out

    if fade_in_s > 0.0:
        fi = min(n, int(round(float(fade_in_s) * sr)))
        if fi > 1:
            t_in = np.linspace(0.0, 1.0, fi, dtype=np.float64)
            w_in = 0.5 - 0.5 * np.cos(math.pi * t_in)
            w_in[0] = 0.0
            if out.ndim == 1:
                out[:fi] *= w_in
            else:
                out[:fi] *= w_in[:, None]
        elif fi == 1:
            out[0] = 0.0

    if fade_out_s > 0.0:
        fo = min(n, int(round(float(fade_out_s) * sr)))
        if fo > 1:
            t_out = np.linspace(0.0, 1.0, fo, dtype=np.float64)
            w_out = 0.5 + 0.5 * np.cos(math.pi * t_out)
            w_out[-1] = 0.0
            if out.ndim == 1:
                out[-fo:] *= w_out
            else:
                out[-fo:] *= w_out[:, None]
        elif fo == 1:
            out[-1] = 0.0

    return out


# ---------------------------------------------------------------------------
# 3. Second-Order Biquad Filters & Zero-Phase Wrappers
# ---------------------------------------------------------------------------


def _clamp_freq(fc_hz: float, sr: int) -> float:
    return float(min(0.49 * sr, max(1.0, float(fc_hz))))


def biquad_lowpass_sos(fc_hz: float, q: float = _SQRT2_INV, sr: int = SR) -> np.ndarray:
    """Build (1, 6) second-order biquad low-pass filter coefficients."""
    fc = _clamp_freq(fc_hz, sr)
    w0 = 2.0 * math.pi * fc / float(sr)
    c = math.cos(w0)
    s = math.sin(w0)
    alpha = s / (2.0 * max(1e-3, float(q)))
    b0 = 0.5 * (1.0 - c)
    b1 = 1.0 - c
    b2 = 0.5 * (1.0 - c)
    a0 = 1.0 + alpha
    a1 = -2.0 * c
    a2 = 1.0 - alpha
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def biquad_highpass_sos(fc_hz: float, q: float = _SQRT2_INV, sr: int = SR) -> np.ndarray:
    """Build (1, 6) second-order biquad high-pass filter coefficients."""
    fc = _clamp_freq(fc_hz, sr)
    w0 = 2.0 * math.pi * fc / float(sr)
    c = math.cos(w0)
    s = math.sin(w0)
    alpha = s / (2.0 * max(1e-3, float(q)))
    b0 = 0.5 * (1.0 + c)
    b1 = -(1.0 + c)
    b2 = 0.5 * (1.0 + c)
    a0 = 1.0 + alpha
    a1 = -2.0 * c
    a2 = 1.0 - alpha
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def biquad_bandpass_sos(fc_hz: float, q: float = 1.0, sr: int = SR) -> np.ndarray:
    """Build (1, 6) constant-0-dB-peak second-order biquad band-pass filter coefficients."""
    fc = _clamp_freq(fc_hz, sr)
    w0 = 2.0 * math.pi * fc / float(sr)
    c = math.cos(w0)
    s = math.sin(w0)
    alpha = s / (2.0 * max(1e-3, float(q)))
    a0 = 1.0 + alpha
    return np.array(
        [[alpha / a0, 0.0, -alpha / a0, 1.0, -2.0 * c / a0, (1.0 - alpha) / a0]],
        dtype=np.float64,
    )


def biquad_lowshelf_sos(
    fc_hz: float,
    gain_db: float,
    slope: float = 1.0,
    sr: int = SR,
) -> np.ndarray:
    """Build (1, 6) second-order biquad low-shelf filter coefficients."""
    fc = _clamp_freq(fc_hz, sr)
    a_lin = 10.0 ** (float(gain_db) / 40.0)
    w0 = 2.0 * math.pi * fc / float(sr)
    c = math.cos(w0)
    s = math.sin(w0)
    sh = max(0.05, float(slope))
    inner = max(1e-12, (a_lin + 1.0 / a_lin) * (1.0 / sh - 1.0) + 2.0)
    alpha = 0.5 * s * math.sqrt(inner)
    beta = 2.0 * math.sqrt(a_lin) * alpha

    b0 = a_lin * ((a_lin + 1.0) - (a_lin - 1.0) * c + beta)
    b1 = 2.0 * a_lin * ((a_lin - 1.0) - (a_lin + 1.0) * c)
    b2 = a_lin * ((a_lin + 1.0) - (a_lin - 1.0) * c - beta)
    a0 = (a_lin + 1.0) + (a_lin - 1.0) * c + beta
    a1 = -2.0 * ((a_lin - 1.0) + (a_lin + 1.0) * c)
    a2 = (a_lin + 1.0) + (a_lin - 1.0) * c - beta
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def biquad_highshelf_sos(
    fc_hz: float,
    gain_db: float,
    slope: float = 1.0,
    sr: int = SR,
) -> np.ndarray:
    """Build (1, 6) second-order biquad high-shelf filter coefficients."""
    fc = _clamp_freq(fc_hz, sr)
    a_lin = 10.0 ** (float(gain_db) / 40.0)
    w0 = 2.0 * math.pi * fc / float(sr)
    c = math.cos(w0)
    s = math.sin(w0)
    sh = max(0.05, float(slope))
    inner = max(1e-12, (a_lin + 1.0 / a_lin) * (1.0 / sh - 1.0) + 2.0)
    alpha = 0.5 * s * math.sqrt(inner)
    beta = 2.0 * math.sqrt(a_lin) * alpha

    b0 = a_lin * ((a_lin + 1.0) + (a_lin - 1.0) * c + beta)
    b1 = -2.0 * a_lin * ((a_lin - 1.0) + (a_lin + 1.0) * c)
    b2 = a_lin * ((a_lin + 1.0) + (a_lin - 1.0) * c - beta)
    a0 = (a_lin + 1.0) - (a_lin - 1.0) * c + beta
    a1 = 2.0 * ((a_lin - 1.0) - (a_lin + 1.0) * c)
    a2 = (a_lin + 1.0) - (a_lin - 1.0) * c - beta
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def biquad_peaking_sos(
    fc_hz: float,
    q: float,
    gain_db: float,
    sr: int = SR,
) -> np.ndarray:
    """Build (1, 6) second-order biquad peaking EQ filter coefficients."""
    fc = _clamp_freq(fc_hz, sr)
    a_lin = 10.0 ** (float(gain_db) / 40.0)
    w0 = 2.0 * math.pi * fc / float(sr)
    c = math.cos(w0)
    s = math.sin(w0)
    alpha = s / (2.0 * max(1e-3, float(q)))
    b0 = 1.0 + alpha * a_lin
    b1 = -2.0 * c
    b2 = 1.0 - alpha * a_lin
    a0 = 1.0 + alpha / a_lin
    a1 = -2.0 * c
    a2 = 1.0 - alpha / a_lin
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def circular_sosfilt(
    x: np.ndarray,
    sos: np.ndarray,
    pad_s: float = 0.40,
    sr: int = SR,
) -> np.ndarray:
    """Causal SOS filtering with periodic wrap pre-roll for seamless loops."""
    arr = np.asarray(x, dtype=np.float64)
    n = arr.shape[0]
    if n == 0:
        return arr.copy()
    pad = min(n, max(64, int(round(pad_s * sr))))
    if arr.ndim == 1:
        y = signal.sosfilt(sos, np.concatenate([arr[-pad:], arr]))
        return y[pad:]
    y = signal.sosfilt(sos, np.vstack([arr[-pad:], arr]), axis=0)
    return y[pad:]


def sos_zero_phase(
    audio: np.ndarray,
    sos: np.ndarray,
    loopable: bool = False,
    pad_s: float = 0.30,
    sr: int = SR,
) -> np.ndarray:
    """Zero-phase forward-backward SOS filter using scipy.signal.sosfiltfilt."""
    arr = np.asarray(audio, dtype=np.float64)
    n = arr.shape[0]
    if n == 0:
        return arr.copy()

    if loopable and n >= 8:
        pad = min(n, max(64, int(round(pad_s * sr))))
        if arr.ndim == 1:
            wrapped = np.concatenate([arr[-pad:], arr, arr[:pad]])
            y = signal.sosfiltfilt(sos, wrapped, axis=0)
            return y[pad : pad + n]
        wrapped = np.vstack([arr[-pad:], arr, arr[:pad]])
        y = signal.sosfiltfilt(sos, wrapped, axis=0)
        return y[pad : pad + n]

    default_pad = 3 * (2 * sos.shape[0] + 1)
    if n <= default_pad:
        padlen = max(0, n - 1)
        return signal.sosfiltfilt(sos, arr, axis=0, padlen=padlen)
    return signal.sosfiltfilt(sos, arr, axis=0)


def apply_biquad(
    audio: np.ndarray,
    sos: np.ndarray,
    zero_phase: bool = False,
    loopable: bool = False,
    pad_s: float = 0.30,
    sr: int = SR,
) -> np.ndarray:
    """Apply an SOS cascade causally, circularly, or zero-phase to 1D or 2D audio."""
    arr = np.asarray(audio, dtype=np.float64)
    if arr.shape[0] == 0:
        return arr.copy()
    if zero_phase:
        return sos_zero_phase(arr, sos, loopable=loopable, pad_s=pad_s, sr=sr)
    if loopable:
        return circular_sosfilt(arr, sos, pad_s=pad_s, sr=sr)
    return signal.sosfilt(sos, arr, axis=0)


def biquad_lowpass(
    audio: np.ndarray,
    fc_hz: float,
    q: float = _SQRT2_INV,
    sr: int = SR,
    zero_phase: bool = False,
    loopable: bool = False,
    stages: int = 1,
) -> np.ndarray:
    """Filter audio through a second-order biquad low-pass filter."""
    sec = biquad_lowpass_sos(fc_hz, q=q, sr=sr)
    sos = np.repeat(sec, max(1, int(stages)), axis=0)
    return apply_biquad(audio, sos, zero_phase=zero_phase, loopable=loopable, sr=sr)


def biquad_highpass(
    audio: np.ndarray,
    fc_hz: float,
    q: float = _SQRT2_INV,
    sr: int = SR,
    zero_phase: bool = False,
    loopable: bool = False,
    stages: int = 1,
) -> np.ndarray:
    """Filter audio through a second-order biquad high-pass filter."""
    sec = biquad_highpass_sos(fc_hz, q=q, sr=sr)
    sos = np.repeat(sec, max(1, int(stages)), axis=0)
    return apply_biquad(audio, sos, zero_phase=zero_phase, loopable=loopable, sr=sr)


def biquad_bandpass(
    audio: np.ndarray,
    fc_hz: float,
    q: float = 1.0,
    sr: int = SR,
    zero_phase: bool = False,
    loopable: bool = False,
    stages: int = 1,
) -> np.ndarray:
    """Filter audio through a second-order biquad band-pass filter."""
    sec = biquad_bandpass_sos(fc_hz, q=q, sr=sr)
    sos = np.repeat(sec, max(1, int(stages)), axis=0)
    return apply_biquad(audio, sos, zero_phase=zero_phase, loopable=loopable, sr=sr)


def biquad_lowshelf(
    audio: np.ndarray,
    fc_hz: float,
    gain_db: float,
    slope: float = 1.0,
    sr: int = SR,
    zero_phase: bool = False,
    loopable: bool = False,
) -> np.ndarray:
    """Filter audio through a second-order biquad low-shelf filter."""
    sos = biquad_lowshelf_sos(fc_hz, gain_db=gain_db, slope=slope, sr=sr)
    return apply_biquad(audio, sos, zero_phase=zero_phase, loopable=loopable, sr=sr)


def biquad_highshelf(
    audio: np.ndarray,
    fc_hz: float,
    gain_db: float,
    slope: float = 1.0,
    sr: int = SR,
    zero_phase: bool = False,
    loopable: bool = False,
) -> np.ndarray:
    """Filter audio through a second-order biquad high-shelf filter."""
    sos = biquad_highshelf_sos(fc_hz, gain_db=gain_db, slope=slope, sr=sr)
    return apply_biquad(audio, sos, zero_phase=zero_phase, loopable=loopable, sr=sr)


def biquad_peaking(
    audio: np.ndarray,
    fc_hz: float,
    q: float,
    gain_db: float,
    sr: int = SR,
    zero_phase: bool = False,
    loopable: bool = False,
) -> np.ndarray:
    """Filter audio through a second-order biquad peaking EQ filter."""
    sos = biquad_peaking_sos(fc_hz, q=q, gain_db=gain_db, sr=sr)
    return apply_biquad(audio, sos, zero_phase=zero_phase, loopable=loopable, sr=sr)


def mono_below_hz(
    stereo: np.ndarray,
    cutoff_hz: float = 110.0,
    sr: int = SR,
    loopable: bool = False,
    zero_phase: bool = True,
) -> np.ndarray:
    """Anchor low-frequency stereo phase to mono below `cutoff_hz` via Mid/Side high-pass."""
    st = to_stereo(stereo)
    mid = 0.5 * (st[:, 0] + st[:, 1])
    side = 0.5 * (st[:, 0] - st[:, 1])
    side_hi = biquad_highpass(
        side,
        fc_hz=cutoff_hz,
        q=_SQRT2_INV,
        sr=sr,
        zero_phase=zero_phase,
        loopable=loopable,
    )
    return np.column_stack([mid + side_hi, mid - side_hi])


# ---------------------------------------------------------------------------
# 4. Periodic & Time-Varying Synthesis Helpers (Inherited & Generalized)
# ---------------------------------------------------------------------------


def circular_smooth(x: np.ndarray, sigma_s: float, sr: int = SR) -> np.ndarray:
    """Strictly periodic zero-phase smooth low-pass kernel convolution."""
    arr = np.asarray(x, dtype=np.float64)
    n = arr.shape[0]
    if n == 0:
        return arr.copy()
    freqs = np.fft.rfftfreq(n, d=1.0 / float(sr))
    w = 2.0 * math.pi * freqs * max(1e-5, float(sigma_s))
    kernel = np.exp(-0.5 * (w * w))
    return np.fft.irfft(np.fft.rfft(arr) * kernel, n=n)


def periodic_colored_noise(
    n: int,
    slope_exp: float,
    rng: np.random.Generator,
    f_lo_hz: float = 18.0,
    f_hi_hz: float = 18000.0,
    sr: int = SR,
) -> np.ndarray:
    """Strictly periodic length-n unit-RMS spectrally sloped noise."""
    w = rng.standard_normal(int(n))
    spec = np.fft.rfft(w)
    freqs = np.fft.rfftfreq(int(n), d=1.0 / float(sr))
    mag = np.zeros_like(freqs)
    mask = (freqs >= f_lo_hz) & (freqs <= min(f_hi_hz, 0.49 * sr))
    mag[mask] = 1.0 / (np.maximum(freqs[mask], f_lo_hz) ** float(slope_exp))
    spec *= mag
    spec[0] = 0.0
    out = np.fft.irfft(spec, n=int(n))
    out -= float(np.mean(out))
    rms = float(np.sqrt(np.mean(out * out)) + 1e-12)
    return out / rms


def periodic_lfo_field(
    n: int,
    dur_s: float,
    rng: np.random.Generator,
    min_cycles: int = 1,
    max_cycles: int = 5,
    power_decay: float = 1.3,
    sr: int = SR,
) -> np.ndarray:
    """Smooth strictly periodic [0, 1] modulation curve."""
    t = np.arange(int(n), dtype=np.float64) / float(sr)
    acc = np.zeros(int(n), dtype=np.float64)
    for k in range(int(min_cycles), int(max_cycles) + 1):
        amp = float(rng.uniform(0.55, 1.0)) / (k ** float(power_decay))
        phase = float(rng.uniform(0.0, 2.0 * math.pi))
        acc += amp * np.sin(2.0 * math.pi * k * t / float(dur_s) + phase)
    lo, hi = float(np.min(acc)), float(np.max(acc))
    if hi - lo < 1e-12:
        return np.full(int(n), 0.5, dtype=np.float64)
    return (acc - lo) / (hi - lo)


def circular_add(
    buf: np.ndarray,
    event: np.ndarray,
    start_idx: int,
    gain_l: float,
    gain_r: float,
) -> None:
    """Accumulate mono event into stereo buffer with periodic wrap-around."""
    n = buf.shape[0]
    m = event.shape[0]
    s = int(start_idx) % n
    end = s + m
    if end <= n:
        buf[s:end, 0] += gain_l * event
        buf[s:end, 1] += gain_r * event
    else:
        first = n - s
        buf[s:, 0] += gain_l * event[:first]
        buf[s:, 1] += gain_r * event[:first]
        rem = min(n, m - first)
        buf[:rem, 0] += gain_l * event[first : first + rem]
        buf[:rem, 1] += gain_r * event[first : first + rem]


def circular_add_stereo(
    buf: np.ndarray,
    event_st: np.ndarray,
    start_idx: int,
    gain: float = 1.0,
) -> None:
    """Accumulate stereo event into stereo buffer with periodic wrap-around."""
    n = buf.shape[0]
    m = event_st.shape[0]
    s = int(start_idx) % n
    end = s + m
    if end <= n:
        buf[s:end] += gain * event_st
    else:
        first = n - s
        buf[s:] += gain * event_st[:first]
        rem = min(n, m - first)
        buf[:rem] += gain * event_st[first : first + rem]


def add_mono(
    buf: np.ndarray,
    mono: np.ndarray,
    start_idx: int,
    pan: float = 0.0,
    gain: float = 1.0,
) -> None:
    """Accumulate a mono event into a stereo buffer at `start_idx` with constant-power panning."""
    n = buf.shape[0]
    if start_idx >= n or start_idx + len(mono) <= 0:
        return
    s0 = max(0, int(start_idx))
    m0 = s0 - int(start_idx)
    take = min(n - s0, len(mono) - m0)
    if take <= 0:
        return
    gl, gr = pan_gains(pan)
    buf[s0 : s0 + take, 0] += gain * gl * mono[m0 : m0 + take]
    buf[s0 : s0 + take, 1] += gain * gr * mono[m0 : m0 + take]


def tv_bandpass_1d(
    x: np.ndarray,
    fc_curve: np.ndarray,
    q_curve: np.ndarray,
    chunk_size: int = 64,
    sr: int = SR,
) -> np.ndarray:
    """State-continuous time-varying single-stage biquad band-pass filter."""
    n = len(x)
    out = np.empty(n, dtype=np.float64)
    zi = np.zeros((1, 2), dtype=np.float64)
    for s0 in range(0, n, chunk_size):
        s1 = min(n, s0 + chunk_size)
        mid = (s0 + s1) // 2
        sos = biquad_bandpass_sos(float(fc_curve[mid]), float(q_curve[mid]), sr=sr)
        out[s0:s1], zi = signal.sosfilt(sos, x[s0:s1], zi=zi)
    return out


def circular_tv_bandpass(
    x: np.ndarray,
    fc_curve: np.ndarray,
    q_curve: np.ndarray,
    stages: int = 1,
    chunk_size: int = 64,
    ref_fc: float = 600.0,
    ref_q: float = 2.5,
    sr: int = SR,
) -> np.ndarray:
    """Periodic state-continuous time-varying biquad band-pass filter with bandwidth compensation."""
    n = len(x)
    pre = min(n, int(round(0.35 * sr)))
    x_wrap = np.concatenate([x[-pre:], x])
    fc_wrap = np.concatenate([fc_curve[-pre:], fc_curve])
    q_wrap = np.concatenate([q_curve[-pre:], q_curve])

    m = len(x_wrap)
    out = np.empty(m, dtype=np.float64)
    zi = np.zeros((stages, 2), dtype=np.float64)
    for s0 in range(0, m, chunk_size):
        s1 = min(m, s0 + chunk_size)
        mid = (s0 + s1) // 2
        fc = float(min(0.46 * sr, max(20.0, fc_wrap[mid])))
        q = float(max(0.35, q_wrap[mid]))
        sec = biquad_bandpass_sos(fc, q, sr=sr)
        sos = np.repeat(sec, stages, axis=0)
        y_blk, zi = signal.sosfilt(sos, x_wrap[s0:s1], zi=zi)
        bw_comp = math.sqrt((ref_fc / fc) * (q / ref_q))
        out[s0:s1] = y_blk * bw_comp
    return out[pre:]


# ---------------------------------------------------------------------------
# 5. Perceptual K-Weighting Loudness (LUFS), 4x True Peak (dBTP) & Metrics
# ---------------------------------------------------------------------------


def k_weighting_sos(sr: int = SR) -> np.ndarray:
    """Two-stage K-weighting SOS cascade (high-frequency pre-shelf + low-cut high-pass)."""
    if int(sr) == 48000:
        stage1 = np.array(
            [
                1.53512485958697,
                -2.69169618940638,
                1.19839281085285,
                1.0,
                -1.69065929318241,
                0.73248077421585,
            ],
            dtype=np.float64,
        )
        stage2 = np.array(
            [
                1.0,
                -2.0,
                1.0,
                1.0,
                -1.99004745483398,
                0.99007225036621,
            ],
            dtype=np.float64,
        )
        return np.vstack([stage1, stage2])

    fs = float(sr)
    # Stage 1: acoustic head-effect high-shelf pre-filter
    f0_1 = 1681.9744509555319
    g_db = 3.99984385397
    q_1 = 0.7071752369554193
    k1 = math.tan(math.pi * f0_1 / fs)
    vh = 10.0 ** (g_db / 20.0)
    vb = vh ** 0.499666774155
    a0_1 = 1.0 + k1 / q_1 + k1 * k1
    stage1 = np.array(
        [
            (vh + vb * k1 / q_1 + k1 * k1) / a0_1,
            2.0 * (k1 * k1 - vh) / a0_1,
            (vh - vb * k1 / q_1 + k1 * k1) / a0_1,
            1.0,
            2.0 * (k1 * k1 - 1.0) / a0_1,
            (1.0 - k1 / q_1 + k1 * k1) / a0_1,
        ],
        dtype=np.float64,
    )

    # Stage 2: revised low-frequency B-weighting high-pass filter
    f0_2 = 38.13547087613982
    q_2 = 0.5003270373253953
    k2 = math.tan(math.pi * f0_2 / fs)
    a0_2 = 1.0 + k2 / q_2 + k2 * k2
    stage2 = np.array(
        [
            1.0,
            -2.0,
            1.0,
            1.0,
            2.0 * (k2 * k2 - 1.0) / a0_2,
            (1.0 - k2 / q_2 + k2 * k2) / a0_2,
        ],
        dtype=np.float64,
    )
    return np.vstack([stage1, stage2])


def measure_lufs(stereo: np.ndarray, sr: int = SR) -> float:
    """Measure integrated K-weighting perceptual loudness (LUFS) with 400 ms
    75%-overlap absolute (-70 LUFS) and relative (-10 LU) gating.
    Returns -70.0 safely for silence or ultra-quiet audio.
    """
    st = to_stereo(stereo)
    n = st.shape[0]
    if n == 0 or float(np.max(np.abs(st))) < 1e-12:
        return -70.0

    sos = k_weighting_sos(sr=sr)
    weighted = signal.sosfilt(sos, st, axis=0)
    sq_sum = weighted[:, 0] ** 2 + weighted[:, 1] ** 2

    block_n = int(round(0.400 * sr))
    hop_n = max(1, int(round(0.100 * sr)))

    if n < block_n:
        mean_energy = float(np.mean(sq_sum))
        if mean_energy <= 1e-18:
            return -70.0
        val = -0.691 + 10.0 * math.log10(mean_energy)
        return float(max(-70.0, val)) if math.isfinite(val) else -70.0

    csum = np.empty(n + 1, dtype=np.float64)
    csum[0] = 0.0
    np.cumsum(sq_sum, out=csum[1:])

    starts = np.arange(0, n - block_n + 1, hop_n, dtype=np.int64)
    block_energy = (csum[starts + block_n] - csum[starts]) / float(block_n)
    block_lufs = -0.691 + 10.0 * np.log10(np.maximum(block_energy, 1e-18))

    # Step 1: Absolute gate at -70.0 LUFS
    abs_mask = block_lufs > -70.0
    if not bool(np.any(abs_mask)):
        return -70.0

    # Step 2: Relative gate at (ungated_above_abs - 10.0) LU
    mean_abs = float(np.mean(block_energy[abs_mask]))
    rel_thresh = -0.691 + 10.0 * math.log10(max(mean_abs, 1e-18)) - 10.0
    rel_mask = abs_mask & (block_lufs > rel_thresh)
    selected = block_energy[rel_mask] if bool(np.any(rel_mask)) else block_energy[abs_mask]

    integrated_energy = float(np.mean(selected))
    if integrated_energy <= 1e-18:
        return -70.0
    lufs = -0.691 + 10.0 * math.log10(integrated_energy)
    if not math.isfinite(lufs) or lufs < -70.0:
        return -70.0
    return float(lufs)


def measure_true_peak_db(
    stereo: np.ndarray,
    sr: int = SR,
    oversample: int = 4,
) -> float:
    """Measure inter-sample true peak in dBTP via polyphase oversampling interpolation."""
    _ = sr
    st = to_stereo(stereo)
    if st.shape[0] == 0:
        return -120.0
    sample_pk = float(np.max(np.abs(st)))
    if sample_pk < 1e-12:
        return -120.0
    os_factor = max(1, int(oversample))
    if os_factor == 1 or st.shape[0] < 4:
        return lin_to_db(sample_pk, floor_db=-120.0)
    up = signal.resample_poly(st, up=os_factor, down=1, axis=0)
    true_pk = max(sample_pk, float(np.max(np.abs(up))))
    return lin_to_db(true_pk, floor_db=-120.0)


def _averaged_power_spectrum(
    mono: np.ndarray,
    sr: int,
    nperseg: int = 4096,
) -> tuple[np.ndarray, np.ndarray]:
    """Averaged 50%-overlap raised-cosine windowed periodogram (zero person-named APIs)."""
    n = mono.shape[0]
    seg = min(nperseg, max(64, n))
    hop = max(1, seg // 2)
    win = 0.5 - 0.5 * np.cos(2.0 * math.pi * np.arange(seg, dtype=np.float64) / float(seg))

    if n < seg:
        padded = np.zeros(seg, dtype=np.float64)
        padded[:n] = mono
        spec = np.fft.rfft(padded * win)
        psd = (np.abs(spec) ** 2) / float(np.sum(win * win) + 1e-18)
        freqs = np.fft.rfftfreq(seg, d=1.0 / float(sr))
        return freqs, psd

    starts = range(0, n - seg + 1, hop)
    acc = np.zeros(seg // 2 + 1, dtype=np.float64)
    count = 0
    for s0 in starts:
        frame = mono[s0 : s0 + seg] * win
        spec = np.fft.rfft(frame)
        acc += np.abs(spec) ** 2
        count += 1
    psd = acc / (max(1, count) * float(np.sum(win * win) + 1e-18))
    freqs = np.fft.rfftfreq(seg, d=1.0 / float(sr))
    return freqs, psd


def compute_metrics(
    stereo: np.ndarray,
    sr: int = SR,
    loopable: bool = False,
) -> dict[str, Any]:
    """Compute comprehensive acoustic, loudness, stereo, spectral-band, and boundary metrics."""
    st = to_stereo(stereo)
    n = st.shape[0]
    rms_lin = float(np.sqrt(np.mean(st * st))) if n > 0 else 0.0
    rms_val = rms_db(st)
    peak_val = peak_db(st)
    tp_val = measure_true_peak_db(st, sr=sr, oversample=4)
    lufs_val = measure_lufs(st, sr=sr)
    crest_val = peak_val - rms_val

    # Safe stereo correlation
    l_ch = st[:, 0]
    r_ch = st[:, 1]
    std_l = float(np.std(l_ch))
    std_r = float(np.std(r_ch))
    if std_l < 1e-12 and std_r < 1e-12:
        lr_corr = 1.0
    elif std_l < 1e-12 or std_r < 1e-12:
        lr_corr = 0.0
    else:
        corr = float(np.corrcoef(l_ch, r_ch)[0, 1])
        lr_corr = corr if math.isfinite(corr) else 0.0

    mono = 0.5 * (l_ch + r_ch)
    freqs, psd = _averaged_power_spectrum(mono, sr=sr, nperseg=4096)
    hi_cap = min(16000.0, 0.49 * sr)
    tot = float(np.sum(psd[(freqs >= 20.0) & (freqs <= hi_cap)]) + 1e-18)

    def _band_ratio(lo: float, hi: float) -> float:
        return round(float(np.sum(psd[(freqs >= lo) & (freqs < hi)]) / tot), 4)

    metrics: dict[str, Any] = {
        "duration_s": round(n / float(sr), 4),
        "sample_rate": int(sr),
        "channels": int(st.shape[1]),
        "rms_db": round(rms_val, 2),
        "peak_db": round(peak_val, 2),
        "true_peak_db": round(tp_val, 2),
        "lufs": round(lufs_val, 2),
        "crest_db": round(crest_val, 2),
        "lr_corr": round(lr_corr, 3),
        "clipped_samples": int(np.sum(np.abs(st) >= 0.999)),
        "bands": {
            "sub_20_80": _band_ratio(20.0, 80.0),
            "body_80_500": _band_ratio(80.0, 500.0),
            "mid_500_2k": _band_ratio(500.0, 2000.0),
            "high_2k_12k": _band_ratio(2000.0, 12000.0),
        },
    }

    if loopable:
        if n >= 2:
            jump = float(np.max(np.abs(st[0] - st[-1])))
            metrics["seam_jump_ratio"] = round(jump / max(rms_lin, 1e-12), 4)
        else:
            metrics["seam_jump_ratio"] = 0.0
    else:
        tail_n = min(n, max(1, int(round(0.25 * sr))))
        metrics["tail_rms_db"] = round(rms_db(st[-tail_n:]), 1)

    return metrics


# ---------------------------------------------------------------------------
# 6. Seamless Loop Seam Alignment
# ---------------------------------------------------------------------------


def align_loop_seam(
    stems_dict: dict[str, np.ndarray],
    search_ms: float = 60.0,
    sr: int = SR,
) -> dict[str, np.ndarray]:
    """Jointly search within +-search_ms for the common circular rotation index
    that minimizes seam amplitude jump and slope discontinuity across BOTH the
    linear-sum master and every individual stem, then rotate all stems identically.
    """
    if not stems_dict:
        return {}

    stems = {k: to_stereo(v) for k, v in stems_dict.items()}
    lengths = {v.shape[0] for v in stems.values()}
    if len(lengths) != 1:
        max_len = max(lengths)
        for k, v in stems.items():
            if v.shape[0] < max_len:
                pad = np.zeros((max_len - v.shape[0], 2), dtype=np.float64)
                stems[k] = np.vstack([v, pad])
    n = next(iter(stems.values())).shape[0]
    if n < 8 or search_ms <= 0.0:
        return {k: v.copy() for k, v in stems.items()}

    master = sum(stems.values())
    rad = min(n // 2, max(1, int(round(float(search_ms) * 1e-3 * sr))))
    shifts = np.arange(-rad, rad + 1, dtype=np.int64)
    idxs = shifts % n
    prev1 = (idxs - 1) % n
    prev2 = (idxs - 2) % n
    next1 = (idxs + 1) % n

    def _seam_cost(buf: np.ndarray) -> np.ndarray:
        jump = np.max(np.abs(buf[idxs] - buf[prev1]), axis=1)
        d_prev = buf[prev1] - buf[prev2]
        d_next = buf[next1] - buf[idxs]
        slope_diff = np.max(np.abs(d_next - d_prev), axis=1)
        slope_mag = 0.5 * (
            np.max(np.abs(d_prev), axis=1) + np.max(np.abs(d_next), axis=1)
        )
        amp_mag = np.max(np.abs(buf[idxs]), axis=1)
        return jump + 0.65 * slope_diff + 0.25 * slope_mag + 0.20 * amp_mag

    score = _seam_cost(master)
    stem_weight = 0.60 / float(max(1, len(stems)))
    for buf in stems.values():
        score = score + stem_weight * _seam_cost(buf)

    best_pos = int(np.argmin(score))
    best_idx = int(idxs[best_pos])
    return {k: np.roll(v, -best_idx, axis=0) for k, v in stems.items()}


# ---------------------------------------------------------------------------
# 7. Transparent Linear-Sum Mastering
# ---------------------------------------------------------------------------


def _apply_transparent_ceiling(
    stems: dict[str, np.ndarray],
    ceil_lin: float,
    loopable: bool,
    sr: int,
) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """Apply identical smooth lookahead gain reduction to all stems so BOTH master
    and every individual stem stay strictly within `ceil_lin` while preserving
    `sum(stems) == master` to machine precision.
    """
    master = sum(stems.values())
    abs_all = np.max(np.abs(master), axis=1)
    for b in stems.values():
        abs_all = np.maximum(abs_all, np.max(np.abs(b), axis=1))

    if float(np.max(abs_all)) > ceil_lin:
        win_samp = max(3, int(round(0.008 * sr)))
        mode = "wrap" if loopable else "nearest"
        env_peak = ndimage.maximum_filter1d(abs_all, size=win_samp, mode=mode)
        gain_raw = np.minimum(1.0, ceil_lin / np.maximum(env_peak, 1e-12))
        gain_smooth = ndimage.minimum_filter1d(
            gain_raw,
            size=max(3, win_samp // 3),
            mode=mode,
        )
        if loopable:
            gain_smooth = circular_smooth(gain_smooth, 0.0045, sr=sr)
        else:
            klen = max(11, int(round(0.012 * sr)))
            ker = 0.5 - 0.5 * np.cos(
                2.0 * math.pi * np.arange(klen, dtype=np.float64) / float(max(1, klen - 1))
            )
            ker /= float(np.sum(ker))
            gain_smooth = np.convolve(gain_smooth, ker, mode="same")
        gain_smooth = np.clip(
            np.minimum(gain_smooth, ceil_lin / np.maximum(abs_all, 1e-12)),
            0.0,
            1.0,
        )
        g_col = gain_smooth[:, None]
        for k in stems:
            stems[k] = stems[k] * g_col
        master = sum(stems.values())

    # Exact floating-point ceiling guarantee across master and every stem
    peak_all = float(np.max(np.abs(master)))
    for b in stems.values():
        peak_all = max(peak_all, float(np.max(np.abs(b))))
    if peak_all > ceil_lin:
        trim = (ceil_lin * (1.0 - 1e-9)) / peak_all
        for k in stems:
            stems[k] = stems[k] * trim
        master = sum(stems.values())

    return master, stems


def transparent_mix_and_master(
    raw_stems: dict[str, np.ndarray],
    rel_db: dict[str, float] | None = None,
    target_lufs: float | None = None,
    target_rms_db: float | None = None,
    target_peak_db: float = -1.0,
    loopable: bool = False,
    fade_out_s: float = 0.0,
    fade_in_s: float = 0.0,
    category: str | None = None,
    align_seam: bool = False,
    seam_search_ms: float = 60.0,
    sr: int = SR,
) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """Transparently mix and master stems with exact linear-sum invariance:
      - Priority: `target_lufs` > `CATEGORY_TARGET_LUFS[category]` > `target_rms_db` > -14.0 LUFS
      - Strictly guarantees:
          max(|master|, max_k |stem_k|) <= peak_ceiling
          max(|sum(stems) - master|) < 1e-12
          0 clipped samples across master and every stem.
    """
    if not raw_stems:
        raise ValueError("raw_stems must contain at least one stem.")

    # 1. Convert to clean stereo float64 & unify lengths
    stems: dict[str, np.ndarray] = {k: to_stereo(v) for k, v in raw_stems.items()}
    max_len = max(v.shape[0] for v in stems.values())
    for k, v in stems.items():
        if v.shape[0] < max_len:
            stems[k] = np.vstack([v, np.zeros((max_len - v.shape[0], 2), dtype=np.float64)])

    # 2. Optional per-stem active-RMS relative balancing
    if rel_db is not None:
        for name, clean in list(stems.items()):
            amp = np.max(np.abs(clean), axis=1)
            pk = float(np.max(amp))
            if pk <= 1e-12:
                stems[name] = np.zeros_like(clean)
                continue
            mask = amp >= 0.03 * pk
            if int(np.sum(mask)) > max(240, int(0.05 * sr)):
                rms = float(np.sqrt(np.mean(clean[mask] ** 2)) + 1e-12)
            else:
                rms = float(np.sqrt(np.mean(clean * clean)) + 1e-12)
            gain_db = float(rel_db.get(name, 0.0))
            stems[name] = (clean / rms) * db_to_lin(gain_db)

    # 3. Resolve loudness target (LUFS has priority over RMS)
    resolved_lufs = target_lufs
    if resolved_lufs is None and category is not None and category in CATEGORY_TARGET_LUFS:
        resolved_lufs = CATEGORY_TARGET_LUFS[category]
    use_lufs = resolved_lufs is not None or target_rms_db is None
    if use_lufs and resolved_lufs is None:
        resolved_lufs = -14.0

    ceil_lin = min(db_to_lin(target_peak_db), 0.9985)
    master = sum(stems.values())

    # 4. Gain staging + transparent peak ceiling limiting
    if use_lufs:
        assert resolved_lufs is not None
        for _pass in range(2):
            cur_lufs = measure_lufs(master, sr=sr)
            if cur_lufs <= -69.5:
                break
            delta_db = resolved_lufs - cur_lufs
            if _pass > 0:
                if abs(delta_db) <= 0.35:
                    break
                delta_db = max(-6.0, min(6.0, delta_db))
            scale = db_to_lin(delta_db)
            for k in stems:
                stems[k] = stems[k] * scale
            master, stems = _apply_transparent_ceiling(
                stems,
                ceil_lin=ceil_lin,
                loopable=loopable,
                sr=sr,
            )
    else:
        assert target_rms_db is not None
        amp_m = np.max(np.abs(master), axis=1)
        pk_m = float(np.max(amp_m))
        if pk_m > 1e-12:
            mask_m = amp_m >= 0.03 * pk_m
            if not loopable and int(np.sum(mask_m)) > max(480, int(0.10 * sr)):
                cur_rms = float(np.sqrt(np.mean(master[mask_m] ** 2)) + 1e-12)
            else:
                cur_rms = float(np.sqrt(np.mean(master * master)) + 1e-12)
            scale = db_to_lin(target_rms_db) / cur_rms
            for k in stems:
                stems[k] = stems[k] * scale
        master, stems = _apply_transparent_ceiling(
            stems,
            ceil_lin=ceil_lin,
            loopable=loopable,
            sr=sr,
        )

    # 5. Optional identical fades for non-looping oneshots
    if not loopable and (fade_in_s > 0.0 or fade_out_s > 0.0):
        for k in stems:
            stems[k] = raised_cosine_fade(
                stems[k],
                fade_in_s=fade_in_s,
                fade_out_s=fade_out_s,
                sr=sr,
            )
        master = sum(stems.values())

    # 6. Optional joint seam alignment for seamless loops
    if loopable and align_seam:
        stems = align_loop_seam(stems, search_ms=seam_search_ms, sr=sr)
        master = sum(stems.values())

    # 7. Final invariant assertions
    rebuilt = sum(stems.values())
    sum_err = float(np.max(np.abs(master - rebuilt)))
    assert sum_err < 1e-12, f"Transparent stem sum mismatch: {sum_err:.3e}"
    max_all = float(np.max(np.abs(master)))
    for b in stems.values():
        max_all = max(max_all, float(np.max(np.abs(b))))
    assert max_all <= ceil_lin + 1e-9, f"Ceiling exceeded: {max_all:.6f} > {ceil_lin:.6f}"
    return master, stems


# ---------------------------------------------------------------------------
# 8. Round-Robin Multi-Variant Generator (Anti Machine-Gun Effect)
# ---------------------------------------------------------------------------


def _stratified_offsets(n: int, rng: np.random.Generator) -> np.ndarray:
    """Generate `n` well-spread values in [-1.0, +1.0], shuffled deterministically."""
    if n <= 1:
        return np.array([0.0], dtype=np.float64)
    edges = np.linspace(-1.0, 1.0, n + 1, dtype=np.float64)
    pts = np.array(
        [float(rng.uniform(edges[i], edges[i + 1])) for i in range(n)],
        dtype=np.float64,
    )
    rng.shuffle(pts)
    return pts


def generate_round_robin_variants(
    synth_fn: Callable[[int, float, float], dict[str, np.ndarray]],
    n: int = 4,
    base_seed: int = 100,
    pitch_range: float = 0.018,
    timing_jitter_ms: float = 6.0,
    tilt_db_range: float = 1.2,
    tilt_pivot_hz: float = 1000.0,
    sr: int = SR,
) -> list[dict[str, Any]]:
    """Generate `n` subtly varied round-robin variants from a synthesis callback
    `synth_fn(seed: int, pitch_ratio: float, timing_jitter_ms: float) -> dict[str, np.ndarray]`.

    Applies distinct deterministic seeds, +-1.8% micro-pitch ratios, +-6 ms onset
    timing jitter, and gentle linear-sum-preserving complementary spectral tilt.
    """
    count = max(1, int(n))
    rng = np.random.default_rng(int(base_seed))
    pitch_u = _stratified_offsets(count, rng)
    jitter_u = _stratified_offsets(count, rng)
    tilt_u = _stratified_offsets(count, rng)

    variants: list[dict[str, Any]] = []
    used_seeds: set[int] = set()

    for idx in range(count):
        seed_i = int(base_seed + idx * 997 + int(rng.integers(1, 500)))
        while seed_i in used_seeds:
            seed_i += 1
        used_seeds.add(seed_i)

        pitch_ratio = 1.0 + float(pitch_u[idx]) * float(pitch_range)
        jitter_ms = float(jitter_u[idx]) * float(timing_jitter_ms)
        tilt_db = float(tilt_u[idx]) * float(tilt_db_range)

        raw_stems = synth_fn(seed_i, pitch_ratio, jitter_ms)
        if not isinstance(raw_stems, dict) or not raw_stems:
            raise ValueError("synth_fn must return a non-empty dict[str, np.ndarray].")

        # Gentle complementary shelf tilt (LTI applied identically to all stems)
        if abs(tilt_db) > 1e-4:
            sos_lo = biquad_lowshelf_sos(tilt_pivot_hz, gain_db=-0.5 * tilt_db, slope=0.6, sr=sr)
            sos_hi = biquad_highshelf_sos(tilt_pivot_hz, gain_db=+0.5 * tilt_db, slope=0.6, sr=sr)
            tilt_sos = np.vstack([sos_lo, sos_hi])
            tilted_stems = {
                k: signal.sosfilt(tilt_sos, to_stereo(v), axis=0)
                for k, v in raw_stems.items()
            }
        else:
            tilted_stems = {k: to_stereo(v) for k, v in raw_stems.items()}

        variants.append(
            {
                "index": idx,
                "seed": seed_i,
                "pitch_ratio": round(pitch_ratio, 6),
                "timing_jitter_ms": round(jitter_ms, 3),
                "tilt_db": round(tilt_db, 3),
                "stems": tilted_stems,
            }
        )

    return variants


# ---------------------------------------------------------------------------
# 9. Audio File I/O (WAV + MP3) & 3-Panel Dark Diagnostic Plot
# ---------------------------------------------------------------------------


def save_wav_and_mp3(
    stereo: np.ndarray,
    wav_path: Path | str | None,
    mp3_path: Path | str | None,
    sr: int = SR,
    bitrate: str = "320k",
    seed: int = 33,
) -> None:
    """Export triangular-dithered 16-bit PCM WAV and/or MP3 via ffmpeg."""
    if wav_path is None and mp3_path is None:
        raise ValueError("At least one of wav_path or mp3_path must be provided.")

    st = to_stereo(stereo)
    rng = np.random.default_rng(int(seed))
    dither = (
        rng.uniform(-0.5, 0.5, st.shape) + rng.uniform(-0.5, 0.5, st.shape)
    ) / 32768.0
    pcm16 = np.clip(
        np.round((np.clip(st, -1.0, 1.0) + dither) * 32767.0),
        -32768,
        32767,
    ).astype(np.int16)

    wav_p = Path(wav_path) if wav_path is not None else None
    mp3_p = Path(mp3_path) if mp3_path is not None else None

    tmp_wav = wav_p if wav_p is not None else mp3_p.with_suffix(".tmp.wav")  # type: ignore[union-attr]
    tmp_wav.parent.mkdir(parents=True, exist_ok=True)
    wavfile.write(str(tmp_wav), int(sr), pcm16)

    if mp3_p is not None:
        mp3_p.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(tmp_wav),
                "-codec:a",
                "libmp3lame",
                "-b:a",
                str(bitrate),
                str(mp3_p),
            ],
            check=True,
        )
        if wav_p is None and tmp_wav.exists():
            tmp_wav.unlink()


def _probe_sample_rate(path: Path, default_sr: int = SR) -> int:
    """Query native sample rate via ffprobe, falling back to `default_sr`."""
    try:
        proc = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "a:0",
                "-show_entries",
                "stream=sample_rate",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(path),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        val = int(proc.stdout.strip().splitlines()[0])
        return val if val > 0 else int(default_sr)
    except Exception:
        return int(default_sr)


def _load_via_ffmpeg(path: Path, target_sr: int | None) -> tuple[np.ndarray, int]:
    out_sr = int(target_sr) if target_sr is not None else _probe_sample_rate(path, SR)
    proc = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(path),
            "-f",
            "f64le",
            "-acodec",
            "pcm_f64le",
            "-ac",
            "2",
            "-ar",
            str(out_sr),
            "pipe:1",
        ],
        capture_output=True,
        check=True,
    )
    raw = proc.stdout
    if len(raw) == 0:
        return np.zeros((0, 2), dtype=np.float64), out_sr
    arr = np.frombuffer(raw, dtype="<f8").reshape(-1, 2).copy()
    return arr, out_sr


def load_audio(
    path: Path | str,
    target_sr: int | None = SR,
) -> tuple[np.ndarray, int]:
    """Load `.wav` (via scipy.io.wavfile) or `.mp3`/other formats (via ffmpeg)
    as normalized float64 stereo `(N, 2)` and return `(stereo, sample_rate)`.
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Audio file not found: {p}")

    if p.suffix.lower() == ".wav":
        try:
            in_sr, data = wavfile.read(str(p))
            if data.dtype == np.uint8:
                floats = (data.astype(np.float64) - 128.0) / 128.0
            elif data.dtype == np.int16:
                floats = data.astype(np.float64) / 32768.0
            elif data.dtype == np.int32:
                floats = data.astype(np.float64) / 2147483648.0
            else:
                floats = data.astype(np.float64)
            st = to_stereo(floats)
            out_sr = int(in_sr)
            if target_sr is not None and int(target_sr) != out_sr and st.shape[0] > 0:
                g = math.gcd(int(target_sr), out_sr)
                up = int(target_sr) // g
                down = out_sr // g
                st = signal.resample_poly(st, up=up, down=down, axis=0)
                out_sr = int(target_sr)
            return np.ascontiguousarray(st, dtype=np.float64), out_sr
        except ValueError:
            return _load_via_ffmpeg(p, target_sr=target_sr)

    return _load_via_ffmpeg(p, target_sr=target_sr)


def plot_diagnostic(
    master: np.ndarray,
    stems_dict: dict[str, np.ndarray],
    metrics: dict[str, Any],
    out_png: Path | str,
    title: str = "Audio Diagnostic",
    sr: int = SR,
) -> None:
    """Render a 3-panel dark diagnostic figure:
      1. Stereo Waveform (L/R)
      2. Log-Frequency Spectrogram (raised-cosine window)
      3. Per-Stem RMS Envelope (dBFS) with bottom-left LUFS / dBTP / Crest / Seam or Tail stats.
    All titles and labels are strictly ASCII English.
    """
    out_p = Path(out_png)
    out_p.parent.mkdir(parents=True, exist_ok=True)

    st = to_stereo(master)
    n = st.shape[0]
    dur_s = max(1e-6, n / float(sr))
    t = np.arange(n, dtype=np.float64) / float(sr)
    mono = 0.5 * (st[:, 0] + st[:, 1])

    fig, (ax1, ax2, ax3) = plt.subplots(
        3,
        1,
        figsize=(12.8, 7.8),
        dpi=125,
        facecolor="#0a0c0e",
    )
    for ax in (ax1, ax2, ax3):
        ax.set_facecolor("#000000")
        ax.tick_params(colors="#b7bec4", labelsize=8.5)
        for sp in ax.spines.values():
            sp.set_color("#2f3336")

    # Panel 1: Stereo waveform
    step = max(1, n // 2400)
    ax1.plot(t[::step], st[::step, 0], color="#1d9bf0", alpha=0.75, lw=0.7, label="Left")
    ax1.plot(t[::step], st[::step, 1], color="#00ba7c", alpha=0.58, lw=0.7, label="Right")
    ax1.set_xlim(0.0, dur_s)
    ax1.set_ylim(-1.04, 1.04)
    ax1.set_ylabel("Amplitude", color="#e7e9ea", fontsize=9)
    ax1.set_title(str(title), color="#e7e9ea", fontsize=11, pad=7)
    ax1.legend(loc="upper right", frameon=False, labelcolor="#e7e9ea", fontsize=8)

    # Panel 2: Log-frequency spectrogram with explicit raised-cosine window
    nperseg = min(2048, max(64, n))
    noverlap = int(round(0.75 * nperseg))
    rc_window = 0.5 - 0.5 * np.cos(
        2.0 * math.pi * np.arange(nperseg, dtype=np.float64) / float(nperseg)
    )
    f, tt, sxx = signal.spectrogram(
        mono,
        fs=float(sr),
        window=rc_window,
        nperseg=nperseg,
        noverlap=noverlap,
    )
    db_spec = 10.0 * np.log10(np.maximum(sxx, 1e-12))
    db_spec -= float(np.max(db_spec)) if db_spec.size > 0 else 0.0
    f_hi = min(15000.0, 0.48 * sr)
    mask = (f >= 22.0) & (f <= f_hi)
    if bool(np.any(mask)) and tt.size > 0:
        ax2.pcolormesh(
            tt,
            f[mask],
            db_spec[mask],
            shading="auto",
            cmap="inferno",
            vmin=-80.0,
            vmax=0.0,
        )
    ax2.set_yscale("log")
    ax2.set_ylim(24.0, min(14500.0, 0.47 * sr))
    ax2.set_xlim(0.0, dur_s)
    ax2.set_ylabel("Frequency (Hz)", color="#e7e9ea", fontsize=9)

    # Panel 3: Per-stem RMS envelope (dBFS)
    win = min(max(32, n // 8), max(32, int(round(0.08 * sr))))
    hop = max(1, win // 2)
    palette = ["#1d9bf0", "#00ba7c", "#ffd400", "#f4212e", "#a855f7", "#38bdf8", "#b7bec4"]
    plot_items = stems_dict if stems_dict else {"master": st}
    for idx, (sname, sbuf) in enumerate(plot_items.items()):
        sb = to_stereo(sbuf)
        sm = 0.5 * (sb[:, 0] + sb[:, 1])
        sn = sm.shape[0]
        pts_t: list[float] = []
        pts_db: list[float] = []
        if sn <= win:
            r = float(np.sqrt(np.mean(sm * sm)) + 1e-12)
            pts_t = [0.0, dur_s]
            val = max(-75.0, 20.0 * math.log10(r))
            pts_db = [val, val]
        else:
            for s0 in range(0, sn - win + 1, hop):
                r = float(np.sqrt(np.mean(sm[s0 : s0 + win] ** 2)) + 1e-12)
                pts_t.append((s0 + 0.5 * win) / float(sr))
                pts_db.append(max(-75.0, 20.0 * math.log10(r)))
        ax3.plot(
            pts_t,
            pts_db,
            lw=1.2,
            color=palette[idx % len(palette)],
            label=str(sname),
        )
    ax3.set_xlim(0.0, dur_s)
    ax3.set_ylim(-70.0, 0.0)
    ax3.set_xlabel("Time (s)", color="#e7e9ea", fontsize=9)
    ax3.set_ylabel("Stem RMS (dBFS)", color="#e7e9ea", fontsize=9)
    ax3.legend(
        loc="upper right",
        ncol=min(6, max(1, len(plot_items))),
        frameon=False,
        labelcolor="#e7e9ea",
        fontsize=8,
    )

    # Bottom-left telemetry annotation (pure ASCII)
    bands = metrics.get("bands", {})
    lufs_v = float(metrics.get("lufs", -70.0))
    tp_v = float(metrics.get("true_peak_db", metrics.get("peak_db", -120.0)))
    crest_v = float(metrics.get("crest_db", 0.0))
    corr_v = float(metrics.get("lr_corr", 0.0))
    if "seam_jump_ratio" in metrics:
        boundary_str = f"Seam {float(metrics['seam_jump_ratio']):.4f}"
    else:
        boundary_str = f"Tail {float(metrics.get('tail_rms_db', -120.0)):.1f} dB"

    summary = (
        f"LUFS {lufs_v:+.1f} | TP {tp_v:+.2f} dBTP | Crest {crest_v:.1f} dB | "
        f"L/R {corr_v:+.2f} | {boundary_str}\n"
        f"Bands: Sub {float(bands.get('sub_20_80', 0.0)) * 100:.0f}% "
        f"Body {float(bands.get('body_80_500', 0.0)) * 100:.0f}% "
        f"Mid {float(bands.get('mid_500_2k', 0.0)) * 100:.0f}% "
        f"Hi {float(bands.get('high_2k_12k', 0.0)) * 100:.0f}%"
    )
    ax3.text(
        0.01,
        0.06,
        summary,
        transform=ax3.transAxes,
        ha="left",
        va="bottom",
        color="#e7e9ea",
        fontsize=8,
        family="monospace",
        bbox={
            "facecolor": "#16181c",
            "edgecolor": "#2f3336",
            "alpha": 0.90,
            "pad": 4,
        },
    )

    fig.tight_layout()
    fig.savefig(str(out_p), facecolor=fig.get_facecolor())
    plt.close(fig)
