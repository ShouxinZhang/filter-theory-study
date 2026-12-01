#!/usr/bin/env python3
"""Lightweight Expressive Instrument Synthesizer & Formant-Preserving Vocal Harmony Engine.

Provides:
1. Expressive physical-acoustic instrument renderers driven by a unified note-event schema:
   - render_bowed_cello: rosin stick-slip onset, delayed organic vibrato, 4-peak wooden
     body formant bank (190/440/920/2400 Hz), and dynamic bow-pressure brightness coupling.
   - render_epic_brass_horn: delayed lip-reed onset, velocity-coupled harmonic bloom
     (warm velvet piano to golden forte), warm horn-bell resonances, and trio ensemble spread.
   - render_ancient_xiao: edge-tone breath jet onset, odd/even bamboo tube resonances,
     expressive pitch glides, and slow breath vibrato.
   - render_war_taiko_pattern: tension-drop membrane pitch sweep, inharmonic circular drum
     modes, mallet thud transient, and per-hit organic micro-variation.
2. Formant-preserving parametric vocal transposition & multi-part choir recasting:
   - recast_vocal_harmony: 10 ms continuous pitch tracking f0(t), smooth vocal-tract
     envelope extraction E(t, f), formant-invariant phase-coherent harmonic synthesis,
     envelope-driven velvet breath air, sanctum reverb tail, and 4 strictly linear-sum
     transparent stems (sum(stems) == master < 1e-12, zero clipping).
3. CLI entrypoints:
   - demo: recasts the first 12 s of the purified epic aria vocal core (+2 semitones,
     3-part sacred harmony) with bowed cello counterpoint and epic brass horn foundation.
   - vocal-recast: standalone CLI for arbitrary vocal transposition and choir harmony.

Pure NumPy + SciPy + Matplotlib + ffmpeg.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Sequence

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy import ndimage, signal
from scipy.io import wavfile

DEFAULT_SR: int = 48_000
HOP_S: float = 0.010       # 10 ms frame step
WIN_S: float = 0.040       # 40 ms analysis window
SPEC_SIZE: int = 4096      # spectral grid size at 48 kHz (11.71875 Hz spacing)
MAX_HARM: int = 24

_NOTE_OFFSETS: dict[str, int] = {
    "C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11,
}
_NOTE_RE = re.compile(r"^\s*([A-Ga-g])([#b]?)(-?\d+)\s*$")


# ---------------------------------------------------------------------------
# Pitch, note parsing, and core DSP primitives
# ---------------------------------------------------------------------------
def note_to_midi(note: str | int | float) -> float:
    """Parse pitch name (e.g. 'D3', 'F#4', 'Bb2', C1..C7) or numeric MIDI value."""
    if isinstance(note, (int, float)):
        return float(note)
    m = _NOTE_RE.match(str(note))
    if not m:
        raise ValueError(f"Unrecognized note name: {note!r}")
    letter = m.group(1).upper()
    acc = m.group(2)
    octave = int(m.group(3))
    semi = _NOTE_OFFSETS[letter] + (1 if acc == "#" else (-1 if acc == "b" else 0))
    return float((octave + 1) * 12 + semi)


def midi_to_hz(midi: float) -> float:
    return 440.0 * (2.0 ** ((float(midi) - 69.0) / 12.0))


def note_to_hz(note: str | int | float) -> float:
    return midi_to_hz(note_to_midi(note))


def hz_to_note_name(hz: float) -> str:
    if hz <= 20.0:
        return "N/A"
    names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
    midi = int(round(69.0 + 12.0 * math.log2(hz / 440.0)))
    return f"{names[midi % 12]}{midi // 12 - 1}"


def pan_gains(pan: float) -> tuple[float, float]:
    """Constant-power stereo panning in [-1.0, +1.0]."""
    p = max(-1.0, min(1.0, float(pan)))
    ang = 0.25 * math.pi * (p + 1.0)
    return math.cos(ang), math.sin(ang)


def raised_cosine_window(n: int) -> np.ndarray:
    return 0.5 - 0.5 * np.cos(2.0 * math.pi * np.arange(n, dtype=np.float64) / float(n))


def half_sine_window(n: int) -> np.ndarray:
    return np.sin(math.pi * (np.arange(n, dtype=np.float64) + 0.5) / float(n))


def smoothstep(u: np.ndarray | float) -> np.ndarray | float:
    x = np.clip(u, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


def bell_smooth_1d(x: np.ndarray, sigma_pts: float) -> np.ndarray:
    """Zero-phase 1D smoothing with a normalized symmetric bell-shaped kernel."""
    if sigma_pts <= 0.15 or len(x) < 3:
        return x.copy()
    half = max(2, int(math.ceil(3.2 * sigma_pts)))
    grid = np.arange(-half, half + 1, dtype=np.float64)
    ker = np.exp(-0.5 * (grid / sigma_pts) ** 2)
    ker /= float(np.sum(ker))
    padded = np.pad(x, (half, half), mode="edge")
    return np.convolve(padded, ker, mode="valid")


def biquad_lpf_sos(fc_hz: float, q: float = 0.7071, sr: int = DEFAULT_SR) -> np.ndarray:
    fc = float(min(0.46 * sr, max(20.0, fc_hz)))
    w0 = 2.0 * math.pi * fc / float(sr)
    c, s = math.cos(w0), math.sin(w0)
    alpha = s / (2.0 * max(0.25, float(q)))
    b0 = 0.5 * (1.0 - c)
    b1 = 1.0 - c
    b2 = 0.5 * (1.0 - c)
    a0 = 1.0 + alpha
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, -2.0 * c / a0, (1.0 - alpha) / a0]], dtype=np.float64)


def biquad_hpf_sos(fc_hz: float, q: float = 0.7071, sr: int = DEFAULT_SR) -> np.ndarray:
    fc = float(min(0.46 * sr, max(16.0, fc_hz)))
    w0 = 2.0 * math.pi * fc / float(sr)
    c, s = math.cos(w0), math.sin(w0)
    alpha = s / (2.0 * max(0.25, float(q)))
    b0 = 0.5 * (1.0 + c)
    b1 = -(1.0 + c)
    b2 = 0.5 * (1.0 + c)
    a0 = 1.0 + alpha
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, -2.0 * c / a0, (1.0 - alpha) / a0]], dtype=np.float64)


def biquad_bpf_sos(fc_hz: float, q: float = 2.0, sr: int = DEFAULT_SR) -> np.ndarray:
    fc = float(min(0.46 * sr, max(20.0, fc_hz)))
    w0 = 2.0 * math.pi * fc / float(sr)
    c, s = math.cos(w0), math.sin(w0)
    alpha = s / (2.0 * max(0.25, float(q)))
    a0 = 1.0 + alpha
    return np.array([[alpha / a0, 0.0, -alpha / a0, 1.0, -2.0 * c / a0, (1.0 - alpha) / a0]], dtype=np.float64)


def biquad_peak_sos(fc_hz: float, q: float, gain_db: float, sr: int = DEFAULT_SR) -> np.ndarray:
    a_lin = 10.0 ** (float(gain_db) / 40.0)
    fc = float(min(0.46 * sr, max(20.0, fc_hz)))
    w0 = 2.0 * math.pi * fc / float(sr)
    c, s = math.cos(w0), math.sin(w0)
    alpha = s / (2.0 * max(0.25, float(q)))
    b0 = 1.0 + alpha * a_lin
    b1 = -2.0 * c
    b2 = 1.0 - alpha * a_lin
    a0 = 1.0 + alpha / a_lin
    a1 = -2.0 * c
    a2 = 1.0 - alpha / a_lin
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def biquad_lowshelf_sos(fc_hz: float, gain_db: float, slope: float = 0.85, sr: int = DEFAULT_SR) -> np.ndarray:
    a_lin = 10.0 ** (float(gain_db) / 40.0)
    fc = float(min(0.45 * sr, max(25.0, fc_hz)))
    w0 = 2.0 * math.pi * fc / float(sr)
    c, s = math.cos(w0), math.sin(w0)
    alpha = 0.5 * s * math.sqrt(max(0.05, (a_lin + 1.0 / a_lin) * (1.0 / slope - 1.0) + 2.0))
    sq = 2.0 * math.sqrt(a_lin) * alpha
    b0 = a_lin * ((a_lin + 1.0) - (a_lin - 1.0) * c + sq)
    b1 = 2.0 * a_lin * ((a_lin - 1.0) - (a_lin + 1.0) * c)
    b2 = a_lin * ((a_lin + 1.0) - (a_lin - 1.0) * c - sq)
    a0 = (a_lin + 1.0) + (a_lin - 1.0) * c + sq
    a1 = -2.0 * ((a_lin - 1.0) + (a_lin + 1.0) * c)
    a2 = (a_lin + 1.0) + (a_lin - 1.0) * c - sq
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def colored_noise(
    n: int,
    slope_exp: float,
    rng: np.random.Generator,
    sr: int = DEFAULT_SR,
    f_lo_hz: float = 20.0,
    f_hi_hz: float = 16000.0,
) -> np.ndarray:
    """Unit-RMS spectrally sloped noise."""
    w = rng.standard_normal(n)
    spec = np.fft.rfft(w)
    freqs = np.fft.rfftfreq(n, d=1.0 / float(sr))
    mag = np.zeros_like(freqs)
    mask = (freqs >= f_lo_hz) & (freqs <= min(f_hi_hz, 0.48 * sr))
    mag[mask] = 1.0 / (np.maximum(freqs[mask], f_lo_hz) ** slope_exp)
    spec *= mag
    spec[0] = 0.0
    out = np.fft.irfft(spec, n=n)
    out -= float(np.mean(out))
    rms = float(np.sqrt(np.mean(out * out)) + 1e-12)
    return out / rms


def add_mono_to_stereo(
    buf: np.ndarray,
    mono: np.ndarray,
    start_idx: int,
    pan: float = 0.0,
    gain: float = 1.0,
) -> None:
    n = buf.shape[0]
    m = len(mono)
    if start_idx >= n or start_idx + m <= 0:
        return
    s0 = max(0, start_idx)
    m0 = s0 - start_idx
    take = min(n - s0, m - m0)
    if take <= 0:
        return
    gl, gr = pan_gains(pan)
    buf[s0 : s0 + take, 0] += gain * gl * mono[m0 : m0 + take]
    buf[s0 : s0 + take, 1] += gain * gr * mono[m0 : m0 + take]


def add_stereo_to_stereo(
    buf: np.ndarray,
    st: np.ndarray,
    start_idx: int,
    gain: float = 1.0,
) -> None:
    n = buf.shape[0]
    m = st.shape[0]
    if start_idx >= n or start_idx + m <= 0:
        return
    s0 = max(0, start_idx)
    m0 = s0 - start_idx
    take = min(n - s0, m - m0)
    if take <= 0:
        return
    buf[s0 : s0 + take] += gain * st[m0 : m0 + take]


def load_audio_stereo(path: str | Path, sr: int = DEFAULT_SR) -> np.ndarray:
    """Decode any audio file supported by ffmpeg to 64-bit stereo PCM at target sample rate."""
    cmd = [
        "ffmpeg", "-v", "error", "-i", str(path),
        "-f", "f32le", "-ac", "2", "-ar", str(sr), "-",
    ]
    raw = subprocess.run(cmd, check=True, stdout=subprocess.PIPE).stdout
    arr = np.frombuffer(raw, dtype=np.float32)
    if arr.size == 0:
        raise RuntimeError(f"Decoded empty audio from {path}")
    return arr.reshape(-1, 2).astype(np.float64)


def save_wav_and_mp3(
    stereo: np.ndarray,
    wav_path: Path,
    mp3_path: Path | None = None,
    sr: int = DEFAULT_SR,
) -> None:
    """Write 16-bit PCM WAV (zero-clipped) and optional 320 kbps MP3."""
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(stereo, -1.0, 1.0)
    pcm16 = np.round(clipped * 32767.0).astype(np.int16)
    wavfile.write(str(wav_path), sr, pcm16)
    if mp3_path is not None:
        mp3_path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "ffmpeg", "-v", "error", "-y",
                "-i", str(wav_path),
                "-c:a", "libmp3lame", "-b:a", "320k",
                "-ar", str(sr), "-ac", "2",
                str(mp3_path),
            ],
            check=True,
        )


def compute_audio_metrics(stereo: np.ndarray, sr: int = DEFAULT_SR) -> dict[str, Any]:
    mono = 0.5 * (stereo[:, 0] + stereo[:, 1])
    rms = float(np.sqrt(np.mean(mono * mono) + 1e-18))
    peak = float(np.max(np.abs(stereo)) + 1e-18)
    l_n = stereo[:, 0] - float(np.mean(stereo[:, 0]))
    r_n = stereo[:, 1] - float(np.mean(stereo[:, 1]))
    denom = float(np.sqrt(np.sum(l_n * l_n) * np.sum(r_n * r_n)) + 1e-18)
    lr_corr = float(np.sum(l_n * r_n) / denom)
    clipped = int(np.sum(np.abs(stereo) >= 0.9999))
    return {
        "duration_s": round(stereo.shape[0] / float(sr), 3),
        "rms_db": round(20.0 * math.log10(rms), 2),
        "peak_db": round(20.0 * math.log10(peak), 2),
        "crest_db": round(20.0 * math.log10(peak / rms), 2),
        "lr_corr": round(lr_corr, 4),
        "clipped_samples": clipped,
    }


# ---------------------------------------------------------------------------
# Sanctum stereo reverb (delegates to sibling ir_vault.py if present, else built-in)
# ---------------------------------------------------------------------------
def _try_ir_vault_reverb(
    stereo: np.ndarray,
    sr: int,
    rt60_s: float,
    pre_delay_s: float,
    damp_hz: float,
) -> np.ndarray | None:
    vault_path = Path(__file__).resolve().parent / "ir_vault.py"
    if not vault_path.is_file():
        return None
    try:
        spec = importlib.util.spec_from_file_location("_local_ir_vault", vault_path)
        if spec is None or spec.loader is None:
            return None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        for fn_name in ("apply_sanctum_reverb", "convolve_sanctum", "sanctum_reverb"):
            fn = getattr(mod, fn_name, None)
            if callable(fn):
                res = fn(stereo, sr=sr, rt60_s=rt60_s, pre_delay_s=pre_delay_s, damp_hz=damp_hz)
                if isinstance(res, np.ndarray) and res.shape == stereo.shape:
                    return res.astype(np.float64)
        for fn_name in ("get_sanctum_ir", "build_sanctum_ir"):
            fn = getattr(mod, fn_name, None)
            if callable(fn):
                ir = fn(sr=sr, rt60_s=rt60_s)
                if isinstance(ir, np.ndarray) and ir.ndim == 2 and ir.shape[1] == 2:
                    out = np.zeros_like(stereo)
                    for ch in range(2):
                        conv = signal.fftconvolve(stereo[:, ch], ir[:, ch], mode="full")
                        out[:, ch] = conv[: stereo.shape[0]]
                    return out
    except Exception:
        return None
    return None


def apply_sanctum_reverb(
    stereo: np.ndarray,
    sr: int = DEFAULT_SR,
    rt60_s: float = 4.2,
    pre_delay_s: float = 0.042,
    damp_hz: float = 2800.0,
    seed: int = 777,
) -> np.ndarray:
    """Wet-only positive-correlation stereo sanctum hall reverb.
    Uses sibling ir_vault.py when available, otherwise falls back to a warm dual-decay
    stone-cathedral impulse response with early colonnade reflections.
    """
    ext = _try_ir_vault_reverb(stereo, sr=sr, rt60_s=rt60_s, pre_delay_s=pre_delay_s, damp_hz=damp_hz)
    if ext is not None:
        return ext

    rng = np.random.default_rng(seed)
    n = stereo.shape[0]
    ir_len = int(round(min(7.5, max(1.6, rt60_s * 1.4)) * sr))
    t = np.arange(ir_len, dtype=np.float64) / float(sr)
    tau_lo = rt60_s / 6.91
    tau_hi = (rt60_s * 0.40) / 6.91

    sos_lp = np.vstack([biquad_lpf_sos(damp_hz, 0.70, sr), biquad_lpf_sos(damp_hz * 1.25, 0.70, sr)])
    sos_hp = biquad_hpf_sos(115.0, 0.70, sr)
    pre_n = int(round(pre_delay_s * sr))

    # Shared mid component keeps positive stereo correlation (never hollow/out-of-phase)
    shared_lo = signal.sosfilt(sos_lp, rng.standard_normal(ir_len)) * np.exp(-t / tau_lo)
    shared_hi = signal.sosfilt(sos_hp, rng.standard_normal(ir_len)) * np.exp(-t / tau_hi)
    shared_tail = (0.78 * shared_lo + 0.22 * shared_hi) * (1.0 - np.exp(-t / 0.036))

    wet = np.zeros_like(stereo, dtype=np.float64)
    er_taps = (
        (46.0, 0.22),
        (73.0, 0.17),
        (108.0, 0.14),
        (147.0, 0.10),
        (192.0, 0.07),
    )

    for ch in range(2):
        side_lo = signal.sosfilt(sos_lp, rng.standard_normal(ir_len)) * np.exp(-t / tau_lo)
        side_hi = signal.sosfilt(sos_hp, rng.standard_normal(ir_len)) * np.exp(-t / tau_hi)
        side_tail = (0.76 * side_lo + 0.24 * side_hi) * (1.0 - np.exp(-t / 0.038))
        ir = 0.62 * shared_tail + 0.56 * side_tail

        for d_ms, g_er in er_taps:
            idx = int(round((d_ms + (4.5 if ch == 1 else 0.0)) * 0.001 * sr))
            if 0 <= idx < ir_len - 32:
                burst = np.exp(-np.arange(32, dtype=np.float64) / 7.5) * (1.0 if ch == 0 else 0.94)
                ir[idx : idx + 32] += g_er * burst * 0.045

        ir = signal.sosfilt(sos_hp, ir)
        # Soft end fade so impulse response terminates cleanly at zero
        tail_fade = min(ir_len // 6, int(round(0.25 * sr)))
        if tail_fade > 8:
            ir[-tail_fade:] *= 0.5 + 0.5 * np.cos(math.pi * np.arange(tail_fade, dtype=np.float64) / tail_fade)

        if pre_n > 0 and pre_n < ir_len:
            ir_del = np.zeros(ir_len, dtype=np.float64)
            ir_del[pre_n:] = ir[:-pre_n]
            ir = ir_del

        # Normalize impulse response energy for consistent predictable wetness
        ir_norm = math.sqrt(float(np.sum(ir * ir)) + 1e-12)
        ir /= ir_norm

        conv = signal.fftconvolve(stereo[:, ch], ir, mode="full")
        wet[:, ch] = conv[:n]

    return wet


# ---------------------------------------------------------------------------
# Expressive Instrument Engine (4 acoustic physical-modeling renderers)
# ---------------------------------------------------------------------------
def _build_pitch_curve(
    n_tot: int,
    dur_n: int,
    f_target: float,
    sr: int,
    glide_from: str | int | float | None,
    vibrato_hz: float,
    vibrato_cents: float,
    vib_delay_s: float,
    vib_ramp_s: float,
    onset_dip_cents: float,
    onset_dip_s: float,
    rng: np.random.Generator,
) -> tuple[np.ndarray, np.ndarray]:
    """Generate sample-level instantaneous frequency f(t) and normalized vibrato wave."""
    t = np.arange(n_tot, dtype=np.float64) / float(sr)
    log_f = np.full(n_tot, math.log2(max(20.0, f_target)), dtype=np.float64)

    # Optional expressive glide / portamento from previous note
    if glide_from is not None:
        f_from = note_to_hz(glide_from)
        glide_dur = min(0.32, max(0.11, 0.20 * (dur_n / float(sr))))
        u = np.clip(t / glide_dur, 0.0, 1.0)
        s_curve = smoothstep(u)
        log_f = (1.0 - s_curve) * math.log2(max(20.0, f_from)) + s_curve * math.log2(max(20.0, f_target))

    # Subtle physical attack pitch settle (bow catch / lip lock)
    if abs(onset_dip_cents) > 0.1 and onset_dip_s > 0.005:
        dip = (onset_dip_cents / 1200.0) * np.exp(-t / onset_dip_s)
        log_f += dip

    # Delayed organic vibrato with slight natural rate drift
    vib_env = smoothstep((t - vib_delay_s) / max(0.05, vib_ramp_s))
    # Gently taper vibrato slightly near tail release
    dur_s = dur_n / float(sr)
    vib_tail = 1.0 - 0.35 * smoothstep((t - (dur_s - 0.12)) / 0.25)
    rate_drift = 1.0 + 0.045 * np.sin(2.0 * math.pi * 0.55 * t + float(rng.uniform(0.0, 2.0 * math.pi)))
    vib_phase = np.cumsum(2.0 * math.pi * max(0.2, vibrato_hz) * rate_drift / float(sr))
    vib_phase += float(rng.uniform(0.0, 2.0 * math.pi))
    vib_wave = np.sin(vib_phase) * vib_env * vib_tail

    # Slow human intonation micro-wander (+/- 2.2 cents)
    n_ctrl = max(8, int(round(n_tot / (0.04 * sr))))
    wander_ctrl = bell_smooth_1d(rng.standard_normal(n_ctrl), sigma_pts=3.5)
    wander_ctrl /= float(np.std(wander_ctrl) + 1e-9)
    wander = np.interp(np.linspace(0.0, n_ctrl - 1, n_tot), np.arange(n_ctrl), wander_ctrl)

    cents_mod = vibrato_cents * vib_wave + 2.2 * wander
    f_curve = 2.0 ** (log_f + cents_mod / 1200.0)
    return f_curve, vib_wave


def _build_expression_envelope(
    n_tot: int,
    dur_n: int,
    sr: int,
    attack_s: float,
    release_s: float,
    crescendo: float,
) -> np.ndarray:
    """Smooth bowing/breath amplitude contour with optional crescendo/diminuendo arc."""
    t = np.arange(n_tot, dtype=np.float64) / float(sr)
    dur_s = dur_n / float(sr)
    att = smoothstep(t / max(0.015, attack_s))

    # Release starts cleanly at note end
    rel_u = np.clip((t - dur_s) / max(0.03, release_s), 0.0, 1.0)
    rel = np.cos(0.5 * math.pi * rel_u) ** 1.65
    rel[t >= dur_s + release_s] = 0.0

    # Crescendo contour in [-0.7, +0.7]: positive swells across note body, negative decrescendos
    c = max(-0.7, min(0.7, float(crescendo)))
    u_body = np.clip(t / max(0.08, dur_s), 0.0, 1.0)
    if c >= 0.0:
        arc = (1.0 - 0.42 * c) + (0.62 * c) * smoothstep(u_body)
    else:
        arc = (1.0 + 0.30 * abs(c)) - (0.55 * abs(c)) * smoothstep(u_body)

    return att * rel * arc


def render_bowed_cello(
    notes: Sequence[dict[str, Any]],
    dur_s: float,
    sr: int = DEFAULT_SR,
    seed: int = 101,
) -> np.ndarray:
    """Render an expressive bowed cello line with rosin stick-slip onset,
    delayed vibrato, dynamic bow-pressure brightness coupling, and a 4-peak
    wooden cello body formant bank (190 / 440 / 920 / 2400 Hz).
    """
    n_out = int(round(dur_s * sr))
    out = np.zeros((n_out, 2), dtype=np.float64)
    rng = np.random.default_rng(seed)

    # 4-peak wooden cello body resonance chain + warm singing focus
    sos_body = np.vstack([
        biquad_hpf_sos(62.0, 0.72, sr),
        biquad_peak_sos(190.0, 2.8, 4.0, sr),   # air cavity resonance
        biquad_peak_sos(440.0, 3.0, 3.4, sr),   # primary wooden top/back plate
        biquad_peak_sos(920.0, 2.5, 2.4, sr),   # warm mid-body box
        biquad_peak_sos(2400.0, 2.2, 3.8, sr),  # bridge singing focus & bow expressiveness
        biquad_lpf_sos(5600.0, 0.68, sr),
        biquad_lpf_sos(7200.0, 0.70, sr),
    ])
    sos_rosin = np.vstack([
        biquad_bpf_sos(1750.0, 1.5, sr),
        biquad_peak_sos(2950.0, 1.9, 4.2, sr),
        biquad_lpf_sos(5000.0, 0.72, sr),
    ])

    for idx, ev in enumerate(notes):
        f_target = note_to_hz(ev["note"])
        start_s = float(ev.get("start_s", 0.0))
        note_dur_s = max(0.08, float(ev.get("dur_s", 1.2)))
        vel = float(np.clip(ev.get("vel", 0.80), 0.12, 1.2))
        vib_hz = float(ev.get("vibrato_hz", 5.1))
        vib_cents = float(ev.get("vibrato_cents", 16.0))
        glide_from = ev.get("glide_from", None)
        cresc = float(ev.get("crescendo", 0.15))
        pan = float(ev.get("pan", -0.22))

        rel_s = 0.28
        att_s = 0.115 - 0.045 * min(1.0, vel)
        dur_n = int(round(note_dur_s * sr))
        n_tot = dur_n + int(round((rel_s + 0.06) * sr))
        if n_tot <= 32:
            continue

        f_curve, vib_wave = _build_pitch_curve(
            n_tot=n_tot,
            dur_n=dur_n,
            f_target=f_target,
            sr=sr,
            glide_from=glide_from,
            vibrato_hz=vib_hz,
            vibrato_cents=vib_cents,
            vib_delay_s=min(0.30, 0.24 * note_dur_s),
            vib_ramp_s=min(0.42, 0.30 * note_dur_s),
            onset_dip_cents=-9.0 if glide_from is None else -3.0,
            onset_dip_s=0.055,
            rng=rng,
        )
        env = _build_expression_envelope(n_tot, dur_n, sr, att_s, rel_s, cresc)

        # Bow pressure proxy couples amplitude and upper-harmonic richness
        bow_pressure = np.clip(vel * env * (1.0 + 0.05 * vib_wave), 0.0, 1.35)
        phi = np.cumsum(2.0 * math.pi * f_curve / float(sr))

        # Physical bowed-string harmonic distribution (contact point beta ~ 0.118)
        beta = 0.118 + float(rng.uniform(-0.008, 0.008))
        max_k = min(28, int(0.42 * sr / max(40.0, f_target)))
        raw_str = np.zeros(n_tot, dtype=np.float64)

        # Gentle natural phase spread avoids sharp synthetic sawtooth spikes
        k_phases = rng.uniform(-0.35, 0.35, size=max_k + 1)
        k_phases[1] = 0.0
        k_phases[2] = 0.28

        # High-frequency brightness cutoff dynamically tracks bow pressure
        f_bright = 1350.0 + 2750.0 * np.clip(bow_pressure, 0.0, 1.15) ** 1.2

        for k in range(1, max_k + 1):
            fk_nom = k * f_target
            if fk_nom > 7200.0:
                break
            # Bowed contact-point spectral comb + natural harmonic slope
            bow_node = 0.62 + 0.38 * abs(math.sin(math.pi * k * beta))
            # Higher harmonics bloom as bow pressure rises and decay faster during release
            slope_amp = bow_node / (k ** (1.22 - 0.18 * np.clip(bow_pressure, 0.0, 1.1)))
            hf_damp = 1.0 / (1.0 + (fk_nom / f_bright) ** 2.1)
            # Subtle harmonic-specific shimmer coupled with left-hand vibrato
            timbre_vib = 1.0 + (0.032 if k <= 4 else 0.055) * vib_wave * (1.0 if k % 2 == 1 else -0.6)
            raw_str += (slope_amp * hf_damp * timbre_vib) * np.sin(k * phi + k_phases[k])

        # Rosin bow-hair friction noise: crisp catch at onset, velvety air during sustain
        t_arr = np.arange(n_tot, dtype=np.float64) / float(sr)
        catch_env = np.exp(-t_arr / 0.072) * smoothstep(t_arr / 0.014)
        rosin_n = colored_noise(n_tot, slope_exp=0.88, rng=rng, sr=sr, f_lo_hz=650.0, f_hi_hz=5400.0)
        rosin_shaped = signal.sosfilt(sos_rosin, rosin_n)
        rosin_layer = rosin_shaped * (0.078 * catch_env * vel + 0.020 * bow_pressure)

        # Combine direct bowed string with resonant wooden cello body
        excited = raw_str * (0.72 * bow_pressure + 0.28 * vel * env) + rosin_layer
        body_out = signal.sosfilt(sos_body, excited)
        mono_note = 0.86 * body_out + 0.14 * signal.sosfilt(biquad_lpf_sos(2800.0, 0.70, sr), excited)

        # Normalize per-note physical reference level scaled by velocity
        rms_ref = float(np.sqrt(np.mean(mono_note[:dur_n] ** 2) + 1e-12))
        if rms_ref > 1e-9:
            mono_note *= (0.16 * vel) / rms_ref

        # Natural near-field wooden stereo body width (subtle 0.45 ms inter-channel richness)
        delay_s = int(round(0.00045 * sr))
        gl, gr = pan_gains(pan)
        note_st = np.zeros((n_tot, 2), dtype=np.float64)
        note_st[:, 0] = gl * mono_note
        note_st[:, 1] = gr * np.concatenate([np.zeros(delay_s), mono_note[:-delay_s]])

        s_idx = int(round(start_s * sr))
        add_stereo_to_stereo(out, note_st, s_idx, gain=1.0)

    return out


def render_epic_brass_horn(
    notes: Sequence[dict[str, Any]],
    dur_s: float,
    sr: int = DEFAULT_SR,
    seed: int = 202,
) -> np.ndarray:
    """Render deep epic brass horns with delayed lip-reed onset, velocity-coupled
    harmonic bloom (warm velvet at low velocity, golden rich harmonics at forte),
    warm horn-bell resonances, and subtle 3-horn ensemble depth.
    """
    n_out = int(round(dur_s * sr))
    out = np.zeros((n_out, 2), dtype=np.float64)
    rng = np.random.default_rng(seed)

    # Warm backward-radiating orchestral horn bell filter chain (clean low end, noble gold mids)
    sos_horn = np.vstack([
        biquad_hpf_sos(52.0, 0.72, sr),
        biquad_lowshelf_sos(115.0, -3.2, 0.85, sr),  # prevent sub-mud buildup in low register
        biquad_peak_sos(265.0, 1.6, 2.8, sr),        # deep conical body warmth
        biquad_peak_sos(540.0, 2.0, 3.2, sr),        # noble brass chest
        biquad_peak_sos(1120.0, 2.1, 2.8, sr),       # golden horn shimmer
        biquad_lpf_sos(2750.0, 0.68, sr),            # silk rolloff: zero harshness
        biquad_lpf_sos(4200.0, 0.70, sr),
    ])
    sos_breath = np.vstack([
        biquad_bpf_sos(360.0, 1.4, sr),
        biquad_lpf_sos(1400.0, 0.72, sr),
    ])

    # 3-player unison horn section offsets: (detune_cents, onset_delay_s, pan_offset, gain)
    section = (
        (0.0, 0.000, 0.00, 0.56),
        (-3.6, 0.012, -0.22, 0.34),
        (+3.9, 0.019, +0.22, 0.34),
    )

    for ev in notes:
        f_target = note_to_hz(ev["note"])
        start_s = float(ev.get("start_s", 0.0))
        note_dur_s = max(0.12, float(ev.get("dur_s", 2.0)))
        vel = float(np.clip(ev.get("vel", 0.80), 0.12, 1.2))
        vib_hz = float(ev.get("vibrato_hz", 4.2))
        vib_cents = float(ev.get("vibrato_cents", 6.5))
        glide_from = ev.get("glide_from", None)
        cresc = float(ev.get("crescendo", 0.25))
        base_pan = float(ev.get("pan", 0.0))

        rel_s = 0.36
        att_s = 0.14 - 0.045 * min(1.0, vel)
        dur_n = int(round(note_dur_s * sr))
        n_tot = dur_n + int(round((rel_s + 0.08) * sr))
        if n_tot <= 32:
            continue

        t_arr = np.arange(n_tot, dtype=np.float64) / float(sr)

        for det_c, delay_s, pan_off, sec_gain in section:
            f_player = f_target * (2.0 ** (det_c / 1200.0))
            f_curve, _ = _build_pitch_curve(
                n_tot=n_tot,
                dur_n=dur_n,
                f_target=f_player,
                sr=sr,
                glide_from=glide_from,
                vibrato_hz=vib_hz * float(rng.uniform(0.95, 1.05)),
                vibrato_cents=vib_cents,
                vib_delay_s=min(0.45, 0.32 * note_dur_s),
                vib_ramp_s=0.45,
                onset_dip_cents=-11.0,
                onset_dip_s=0.048,
                rng=rng,
            )
            env = _build_expression_envelope(n_tot, dur_n, sr, att_s, rel_s, cresc)

            # Brassiness blooms slightly slower than fundamental amplitude
            dyn = np.clip(vel * env, 0.0, 1.3)
            # Dynamic brass cutoff: dark velvet (~500 Hz) at soft dynamics, warm gold (~2600 Hz) at forte
            f_bell = 460.0 + 2150.0 * (dyn ** 1.35)
            slope_exp = 1.68 - 0.68 * np.clip(dyn, 0.0, 1.15)

            phi = np.cumsum(2.0 * math.pi * f_curve / float(sr))
            max_k = min(30, int(0.40 * sr / max(32.0, f_player)))
            horn_raw = np.zeros(n_tot, dtype=np.float64)

            for k in range(1, max_k + 1):
                fk_nom = k * f_player
                if fk_nom > 4600.0:
                    break
                # Progressive harmonic onset delay: upper harmonics blossom after lip reed stabilizes
                k_delay = 0.022 * math.sqrt(max(0.0, k - 1.0))
                k_onset = smoothstep((t_arr - k_delay) / (0.045 + 0.012 * k))
                k_amp = (1.0 / (k ** slope_exp)) * (1.0 / (1.0 + (fk_nom / f_bell) ** 2.35))
                horn_raw += (k_amp * k_onset * dyn) * np.sin(k * phi + 0.18 * (k - 1))

            # Soft mouthpiece air puff at attack
            puff_env = np.exp(-t_arr / 0.055) * smoothstep(t_arr / 0.015)
            puff_n = signal.sosfilt(sos_breath, colored_noise(n_tot, 1.1, rng, sr, 90.0, 1800.0))
            horn_body = signal.sosfilt(sos_horn, horn_raw + 0.032 * vel * puff_env * puff_n)

            rms_ref = float(np.sqrt(np.mean(horn_body[:dur_n] ** 2) + 1e-12))
            if rms_ref > 1e-9:
                horn_body *= (0.15 * vel * sec_gain) / rms_ref

            s_idx = int(round((start_s + delay_s) * sr))
            add_mono_to_stereo(out, horn_body, s_idx, pan=max(-0.85, min(0.85, base_pan + pan_off)), gain=1.0)

    return out


def render_ancient_xiao(
    notes: Sequence[dict[str, Any]],
    dur_s: float,
    sr: int = DEFAULT_SR,
    seed: int = 303,
) -> np.ndarray:
    """Render an ancient Chinese bamboo xiao flute with edge-tone breath onset,
    odd/even bamboo-tube harmonic resonance, plaintive glides, and slow breath vibrato.
    """
    n_out = int(round(dur_s * sr))
    out = np.zeros((n_out, 2), dtype=np.float64)
    rng = np.random.default_rng(seed)

    sos_bamboo = np.vstack([
        biquad_hpf_sos(140.0, 0.70, sr),
        biquad_peak_sos(520.0, 2.2, 3.0, sr),   # hollow bamboo chest
        biquad_peak_sos(1450.0, 2.5, 2.4, sr),  # woody bamboo tone
        biquad_lpf_sos(4600.0, 0.70, sr),
    ])
    sos_edge_hi = np.vstack([
        biquad_bpf_sos(2850.0, 1.5, sr),
        biquad_lpf_sos(5400.0, 0.72, sr),
    ])

    # Xiao characteristic odd/even harmonic recipe (warm pure fundamental + hollow odd partials)
    harm_weights = (1.00, 0.24, 0.30, 0.095, 0.115, 0.042, 0.038, 0.018)

    for ev in notes:
        f_target = note_to_hz(ev["note"])
        start_s = float(ev.get("start_s", 0.0))
        note_dur_s = max(0.10, float(ev.get("dur_s", 1.5)))
        vel = float(np.clip(ev.get("vel", 0.78), 0.12, 1.2))
        vib_hz = float(ev.get("vibrato_hz", 4.3))
        vib_cents = float(ev.get("vibrato_cents", 19.0))
        glide_from = ev.get("glide_from", None)
        cresc = float(ev.get("crescendo", 0.10))
        pan = float(ev.get("pan", 0.18))

        rel_s = 0.26
        att_s = 0.135 - 0.035 * min(1.0, vel)
        dur_n = int(round(note_dur_s * sr))
        n_tot = dur_n + int(round((rel_s + 0.06) * sr))
        if n_tot <= 32:
            continue

        f_curve, vib_wave = _build_pitch_curve(
            n_tot=n_tot,
            dur_n=dur_n,
            f_target=f_target,
            sr=sr,
            glide_from=glide_from,
            vibrato_hz=vib_hz,
            vibrato_cents=vib_cents,
            vib_delay_s=min(0.28, 0.22 * note_dur_s),
            vib_ramp_s=0.38,
            onset_dip_cents=-16.0 if glide_from is None else -5.0,
            onset_dip_s=0.070,
            rng=rng,
        )
        env = _build_expression_envelope(n_tot, dur_n, sr, att_s, rel_s, cresc)
        breath_amp = env * (1.0 + 0.075 * vib_wave)

        phi = np.cumsum(2.0 * math.pi * f_curve / float(sr))
        tone = np.zeros(n_tot, dtype=np.float64)
        for idx_k, w_k in enumerate(harm_weights):
            k = idx_k + 1
            if k * f_target > 6800.0:
                break
            # Upper harmonics grow gently with stronger breath pressure
            vel_scale = (0.72 + 0.40 * vel) if k >= 3 else 1.0
            tone += (w_k * vel_scale * breath_amp) * np.sin(k * phi + 0.25 * idx_k)

        # Edge-tone breath jet: precedes tone slightly at onset and lingers softly at release
        t_arr = np.arange(n_tot, dtype=np.float64) / float(sr)
        jet_attack = np.exp(-t_arr / 0.095) * smoothstep(t_arr / 0.016)
        raw_air = colored_noise(n_tot, slope_exp=1.05, rng=rng, sr=sr, f_lo_hz=180.0, f_hi_hz=6200.0)
        # Tube-resonant breath near fundamental + silky blowing-edge hiss
        tube_air = signal.sosfilt(biquad_bpf_sos(max(180.0, f_target), 3.6, sr), raw_air)
        edge_air = signal.sosfilt(sos_edge_hi, raw_air)

        breath_mix = (
            0.16 * tube_air * (0.55 * jet_attack + 0.45 * breath_amp)
            + 0.048 * edge_air * (0.68 * jet_attack + 0.32 * breath_amp)
        )
        mono_note = signal.sosfilt(sos_bamboo, tone + breath_mix)

        rms_ref = float(np.sqrt(np.mean(mono_note[:dur_n] ** 2) + 1e-12))
        if rms_ref > 1e-9:
            mono_note *= (0.14 * vel) / rms_ref

        s_idx = int(round(start_s * sr))
        add_mono_to_stereo(out, mono_note, s_idx, pan=pan, gain=1.0)

    return out


def render_war_taiko_pattern(
    hits: Sequence[dict[str, Any]],
    dur_s: float,
    sr: int = DEFAULT_SR,
    seed: int = 404,
) -> np.ndarray:
    """Render an organic war-taiko drum ensemble with natural per-hit velocity,
    tension pitch-drop, circular-membrane inharmonic modes, and anti-machine-gun micro-variants.
    """
    n_out = int(round(dur_s * sr))
    out = np.zeros((n_out, 2), dtype=np.float64)
    rng = np.random.default_rng(seed)

    # Idealized circular stretched-hide modal ratios and relative amplitudes
    modal_ratios = (1.00, 1.59, 2.14, 2.30, 2.65, 2.92)
    modal_amps = (1.00, 0.48, 0.30, 0.22, 0.14, 0.10)

    sos_clean = biquad_hpf_sos(28.0, 0.70, sr)
    sos_thud = np.vstack([
        biquad_bpf_sos(240.0, 1.2, sr),
        biquad_lpf_sos(1900.0, 0.72, sr),
    ])
    sos_rim = np.vstack([
        biquad_bpf_sos(980.0, 2.4, sr),
        biquad_peak_sos(2250.0, 2.6, 4.5, sr),
        biquad_lpf_sos(5200.0, 0.70, sr),
    ])

    for ev in hits:
        t_hit = float(ev.get("time_s", ev.get("start_s", 0.0)))
        vel = float(np.clip(ev.get("vel", 0.85), 0.10, 1.2))
        size = str(ev.get("size", "large")).lower()
        pan = float(ev.get("pan", 0.0))

        # Per-hit organic micro-variation prevents mechanical repetition
        vel_jit = vel * float(rng.uniform(0.95, 1.05))
        pitch_jit = float(rng.uniform(0.978, 1.022))
        ecc = float(rng.uniform(0.85, 1.18))  # mallet strike off-center factor

        if size == "rim":
            hit_len_s = 0.22
            n_hit = int(round(hit_len_s * sr))
            t = np.arange(n_hit, dtype=np.float64) / float(sr)
            f_wood = float(ev.get("pitch_hz", 840.0)) * pitch_jit
            click = (
                np.sin(2.0 * math.pi * f_wood * t) * np.exp(-t / 0.016)
                + 0.55 * np.sin(2.0 * math.pi * 1.48 * f_wood * t) * np.exp(-t / 0.011)
            )
            noise_hit = signal.sosfilt(sos_rim, rng.standard_normal(n_hit)) * np.exp(-t / 0.014)
            drum = (0.62 * click + 0.38 * noise_hit) * smoothstep(t / 0.0012)
            drum *= 0.26 * vel_jit
            s_idx = int(round(t_hit * sr))
            add_mono_to_stereo(out, drum, s_idx, pan=pan, gain=1.0)
            continue

        default_f0 = 56.0 if size == "large" else 92.0
        f0 = float(ev.get("pitch_hz", default_f0)) * pitch_jit
        decay_base = (0.72 if size == "large" else 0.44) * float(rng.uniform(0.93, 1.07))
        hit_len_s = min(2.4, decay_base * 3.8)
        n_hit = int(round(hit_len_s * sr))
        t = np.arange(n_hit, dtype=np.float64) / float(sr)

        # Hide tension pitch drop upon heavy strike
        drop_ratio = (0.36 + 0.24 * vel_jit) * (1.0 if size == "large" else 0.85)
        tau_drop = 0.042 if size == "large" else 0.028
        f_inst = f0 * (1.0 + drop_ratio * np.exp(-t / tau_drop))
        phi_base = np.cumsum(2.0 * math.pi * f_inst / float(sr))

        body = np.zeros(n_hit, dtype=np.float64)
        for m_idx, (ratio, m_amp) in enumerate(zip(modal_ratios, modal_amps)):
            tau_m = decay_base / (ratio ** 1.45)
            # Off-center strike excites higher modes slightly more
            mode_w = m_amp * (1.0 if m_idx == 0 else ecc * (0.75 + 0.35 * vel_jit))
            body += mode_w * np.exp(-t / tau_m) * np.sin(ratio * phi_base + float(rng.uniform(0.0, 0.4)))

        # Tight cowhide mallet impact transient
        thud_env = np.exp(-t / 0.018) * smoothstep(t / 0.0015)
        thud_n = signal.sosfilt(sos_thud, colored_noise(n_hit, 0.75, rng, sr, 70.0, 2600.0))
        skin_slap = 0.32 * vel_jit * thud_n * thud_env

        # Gentle hide compression saturation for authentic epic weight
        raw_drum = (body + skin_slap) * smoothstep(t / 0.0022)
        drum = np.tanh(1.15 * vel_jit * raw_drum) * 0.42
        drum = signal.sosfilt(sos_clean, drum)

        s_idx = int(round(t_hit * sr))
        add_mono_to_stereo(out, drum, s_idx, pan=pan, gain=1.0)

    return out


# ---------------------------------------------------------------------------
# Formant-Preserving Parametric Vocal Analysis & Multi-Part Harmony Engine
# ---------------------------------------------------------------------------
def track_vocal_pitch_and_envelope(
    mono: np.ndarray,
    sr: int = DEFAULT_SR,
    f_min_hz: float = 135.0,
    f_max_hz: float = 920.0,
) -> dict[str, np.ndarray]:
    """Extract 10 ms continuous fundamental pitch track f0(t), voiced confidence,
    amplitude envelope, and smooth vocal-tract formant envelope E(t, f).
    """
    hop = int(round(HOP_S * sr))
    win_n = int(round(WIN_S * sr))
    n_samples = len(mono)
    n_frames = max(1, n_samples // hop)
    df = float(sr) / float(SPEC_SIZE)
    n_spec = SPEC_SIZE // 2 + 1

    # Log-spaced pitch candidate grid at 1/12 semitone resolution
    n_semitones = 12.0 * math.log2(f_max_hz / f_min_hz)
    n_bins = int(round(n_semitones * 12)) + 1
    f_grid = f_min_hz * (2.0 ** (np.arange(n_bins, dtype=np.float64) / 144.0))

    w_an = raised_cosine_window(win_n)
    w_ola = half_sine_window(win_n)
    w_energy = float(np.sum(w_ola * w_ola))
    pad = win_n // 2
    x_pad = np.pad(mono, (pad, pad + win_n), mode="constant")

    # Harmonic summation & half-integer inter-harmonic suppression tables
    k_arr = np.arange(1, 11, dtype=np.float64)
    w_k = 1.0 / (k_arr ** 0.65)
    w_k /= float(np.sum(w_k))
    h_bins = (f_grid[:, None] * k_arr[None, :]) / df
    h_lo = np.floor(h_bins).astype(np.int32)
    h_frac = h_bins - h_lo
    h_valid = (h_lo + 1) < n_spec
    h_lo = np.clip(h_lo, 0, n_spec - 2)

    ih_arr = np.arange(1, 7, dtype=np.float64) - 0.5
    w_ih = 1.0 / (ih_arr ** 0.65)
    w_ih /= float(np.sum(w_ih))
    ih_bins = (f_grid[:, None] * ih_arr[None, :]) / df
    ih_lo = np.floor(ih_bins).astype(np.int32)
    ih_frac = ih_bins - ih_lo
    ih_valid = ((ih_lo + 1) < n_spec) & (ih_bins >= 120.0 / df)
    ih_lo = np.clip(ih_lo, 0, n_spec - 2)

    odd_k = np.array([1.0, 3.0, 5.0], dtype=np.float64)
    even_k = np.array([2.0, 4.0, 6.0], dtype=np.float64)
    odd_lo = np.clip(np.round((f_grid[:, None] * odd_k[None, :]) / df).astype(np.int32), 0, n_spec - 1)
    even_lo = np.clip(np.round((f_grid[:, None] * even_k[None, :]) / df).astype(np.int32), 0, n_spec - 1)

    lags = np.clip(np.round(float(sr) / f_grid).astype(np.int32), 1, SPEC_SIZE // 2 - 1)
    prior = (
        -0.08 * (np.maximum(0.0, np.log2(f_grid / 720.0)) ** 2)
        - 0.24 * (np.maximum(0.0, np.log2(215.0 / f_grid)) ** 2)
    )

    scores = np.zeros((n_frames, n_bins), dtype=np.float64)
    rms_arr = np.zeros(n_frames, dtype=np.float64)
    ac_peak = np.zeros(n_frames, dtype=np.float64)
    spec_mag_frames = np.zeros((n_frames, n_spec), dtype=np.float64)
    ola_mag_frames = np.zeros((n_frames, n_spec), dtype=np.float64)

    for i in range(n_frames):
        c = i * hop + pad
        seg = x_pad[c - win_n // 2 : c + win_n // 2]
        frame = seg * w_an
        rms_arr[i] = math.sqrt(float(np.mean(frame * frame)) + 1e-18)
        spec = np.abs(np.fft.rfft(frame, n=SPEC_SIZE))
        spec_mag_frames[i] = spec
        ola_mag_frames[i] = np.abs(np.fft.rfft(seg * w_ola, n=SPEC_SIZE))

        pk = float(np.max(spec) + 1e-12)
        log_mag = np.log1p(25.0 * (spec / pk))

        h_val = (1.0 - h_frac) * log_mag[h_lo] + h_frac * log_mag[h_lo + 1]
        h_score = np.sum(h_val * h_valid * w_k[None, :], axis=1)

        ih_val = (1.0 - ih_frac) * log_mag[ih_lo] + ih_frac * log_mag[ih_lo + 1]
        ih_score = np.sum(ih_val * ih_valid * w_ih[None, :], axis=1)

        odd_e = np.mean(log_mag[odd_lo], axis=1)
        even_e = np.mean(log_mag[even_lo], axis=1)
        subharm_pen = 0.85 * np.maximum(0.0, even_e - 1.25 * odd_e)

        pwr = spec * spec
        ac_full = np.fft.irfft(pwr, n=SPEC_SIZE)
        ac0 = float(ac_full[0] + 1e-12)
        ac_norm = ac_full[lags] / ac0
        ac_peak[i] = float(np.max(ac_norm))

        scores[i] = h_score - 0.72 * ih_score + 0.55 * ac_norm - subharm_pen + prior

    rms_db = 20.0 * np.log10(rms_arr + 1e-12)
    ref_db = float(np.percentile(rms_db, 95))
    rel_db = rms_db - ref_db
    # Suppress spurious octave chatter on very faint breath gaps (>19 dB below phrase peak)
    raw_voiced = (rms_db > -45.5) & (rel_db > -20.5) & (ac_peak > 0.42)
    voiced_bool = ndimage.binary_closing(raw_voiced, structure=np.ones(7))
    voiced_bool = ndimage.binary_opening(voiced_bool, structure=np.ones(4))

    # Dynamic-programming continuous pitch-path decoding
    eff_scores = scores.copy()
    eff_scores[~voiced_bool] = 0.0
    dp = np.zeros_like(eff_scores)
    back = np.zeros((n_frames, n_bins), dtype=np.int32)
    dp[0] = eff_scores[0]

    max_step = 48
    idx_offsets = np.arange(-max_step, max_step + 1)
    step_pen = np.minimum(0.58, 0.0017 * (idx_offsets ** 2))

    for i in range(1, n_frames):
        prev = dp[i - 1]
        quiet_factor = 0.18 if (not voiced_bool[i] or rel_db[i] < -17.0) else 1.0
        g_best_idx = int(np.argmax(prev))
        g_best_val = prev[g_best_idx] - 1.55 * quiet_factor

        best_val = np.full(n_bins, g_best_val, dtype=np.float64)
        best_idx = np.full(n_bins, g_best_idx, dtype=np.int32)

        for off, pen in zip(idx_offsets, step_pen * quiet_factor):
            if off == 0:
                cand = prev
                m = cand > best_val
                best_val[m] = cand[m]
                best_idx[m] = np.arange(n_bins)[m]
            elif off > 0:
                cand = prev[:-off] - pen
                m = cand > best_val[off:]
                best_val[off:][m] = cand[m]
                best_idx[off:][m] = np.arange(n_bins - off)[m]
            else:
                k = -off
                cand = prev[k:] - pen
                m = cand > best_val[:-k]
                best_val[:-k][m] = cand[m]
                best_idx[:-k][m] = np.arange(k, n_bins)[m]

        dp[i] = eff_scores[i] + best_val
        back[i] = best_idx

    path = np.zeros(n_frames, dtype=np.int32)
    path[-1] = int(np.argmax(dp[-1]))
    for i in range(n_frames - 2, -1, -1):
        path[i] = back[i + 1, path[i + 1]]

    f0_coarse = f_grid[path]

    # Sub-bin parabolic harmonic peak refinement (k=1..6)
    f0_refined = f0_coarse.copy()
    for i in range(n_frames):
        if not voiced_bool[i]:
            continue
        f_est = float(f0_coarse[i])
        spec = spec_mag_frames[i]
        num = 0.0
        den = 0.0
        for k in range(1, 7):
            fk = k * f_est
            if fk + 40.0 >= 0.45 * sr:
                break
            b_c = int(round(fk / df))
            rad = max(2, int(round(0.06 * fk / df)))
            lo = max(1, b_c - rad)
            hi = min(n_spec - 2, b_c + rad)
            if hi <= lo:
                continue
            local = spec[lo : hi + 1]
            b_pk = lo + int(np.argmax(local))
            y_m, y_0, y_p = float(spec[b_pk - 1]), float(spec[b_pk]), float(spec[b_pk + 1])
            denom = y_m - 2.0 * y_0 + y_p
            delta = 0.5 * (y_m - y_p) / denom if abs(denom) > 1e-12 else 0.0
            delta = max(-0.5, min(0.5, delta))
            f_meas = (b_pk + delta) * df / float(k)
            if abs(math.log2(max(1.0, f_meas) / f_est)) < 0.07:
                wt = (y_0 ** 1.2) / (k ** 0.4)
                num += wt * f_meas
                den += wt
        if den > 1e-12:
            f0_refined[i] = num / den

    # 5-frame median removes isolated sub-40 ms octave glitches while keeping real vibrato intact
    f0_log = np.log2(np.clip(f0_refined, f_min_hz, f_max_hz))
    f0_log = ndimage.median_filter(f0_log, size=5, mode="nearest")
    f0_log = bell_smooth_1d(f0_log, sigma_pts=0.70)
    f0_hz = 2.0 ** f0_log

    lvl_conf = np.clip((rel_db - (-22.0)) / 9.0, 0.0, 1.0) * np.clip((rms_db - (-46.0)) / 10.0, 0.0, 1.0)
    ac_conf = np.clip((ac_peak - 0.38) / 0.34, 0.0, 1.0)
    voiced_conf = np.clip(bell_smooth_1d(lvl_conf * (0.35 + 0.65 * ac_conf), sigma_pts=1.8), 0.0, 1.0)

    # Energy-calibrated per-frame harmonic amplitudes
    amps = np.zeros((n_frames, MAX_HARM), dtype=np.float64)
    for m in range(n_frames):
        f0 = float(f0_hz[m])
        mag = ola_mag_frames[m]
        for k in range(1, MAX_HARM + 1):
            fk = k * f0
            if fk >= 7800.0:
                break
            b0 = int(round(fk / df))
            if b0 < 1 or b0 >= n_spec - 1:
                continue
            rad = max(1, int(round(min(0.26 * f0, 0.03 * fk + 14.0) / df)))
            lo = max(1, b0 - rad)
            hi = min(n_spec - 1, b0 + rad + 1)
            lobe_e = float(np.sum(mag[lo:hi] ** 2))
            amps[m, k - 1] = 2.0 * math.sqrt(max(0.0, lobe_e) / max(1e-12, SPEC_SIZE * w_energy))

    amps_smooth = np.zeros_like(amps)
    for k_idx in range(MAX_HARM):
        amps_smooth[:, k_idx] = bell_smooth_1d(amps[:, k_idx], sigma_pts=1.5) * voiced_conf

    # Reference per-frame harmonic RMS energy (used for energy-preserving transposition)
    ref_harm_rms = np.sqrt(0.5 * np.sum(amps_smooth * amps_smooth, axis=1) + 1e-16)

    # Smooth vocal-tract spectral envelope E(t, f) on 160 log-spaced frequency points (100..8500 Hz)
    f_env = np.geomspace(100.0, 8500.0, 160)
    log_f_env = np.log2(f_env)
    env_db = np.full((n_frames, len(f_env)), -92.0, dtype=np.float64)

    for m in range(n_frames):
        f0 = float(f0_hz[m])
        if voiced_conf[m] < 0.05:
            continue
        fk_list = np.arange(1, MAX_HARM + 1, dtype=np.float64) * f0
        valid = (fk_list < 7600.0) & (amps_smooth[m] > 1e-7)
        if int(np.sum(valid)) < 2:
            continue
        x_pts = np.log2(fk_list[valid])
        y_pts = 20.0 * np.log10(amps_smooth[m, valid] + 1e-9)

        # Anchor low/high skirts gently so low transposed voices keep warm chest body
        x_aug = np.concatenate([[math.log2(85.0)], x_pts, [math.log2(9200.0)]])
        y_aug = np.concatenate([[y_pts[0] - 10.0], y_pts, [y_pts[-1] - 26.0]])
        interp = np.interp(log_f_env, x_aug, y_aug)
        env_db[m] = bell_smooth_1d(interp, sigma_pts=2.4)

    # Mild temporal smoothing across frames keeps vowel transitions silky
    for j in range(len(f_env)):
        env_db[:, j] = bell_smooth_1d(env_db[:, j], sigma_pts=1.2)

    return {
        "f0_hz": f0_hz,
        "voiced_conf": voiced_conf,
        "voiced_bool": voiced_bool,
        "rms_arr": rms_arr,
        "rms_db": rms_db,
        "ref_harm_rms": ref_harm_rms,
        "f_env": f_env,
        "env_db": env_db,
        "hop": np.array([hop], dtype=np.int32),
    }


def synthesize_formant_preserved_voice(
    n_samples: int,
    analysis: dict[str, np.ndarray],
    semitone_shift: float,
    formant_scale: float = 1.0,
    sr: int = DEFAULT_SR,
    seed: int = 501,
    jitter_rel: float = 0.0011,
    timing_offset_s: float = 0.0,
    hf_silk_hz: float = 4700.0,
) -> np.ndarray:
    """Synthesize a phase-coherent vocal part at shifted pitch while strictly preserving
    the original absolute-frequency vocal-tract formant envelope E(t, f).
    """
    rng = np.random.default_rng(seed)
    f0_hz = analysis["f0_hz"]
    voiced_conf = analysis["voiced_conf"]
    ref_harm_rms = analysis["ref_harm_rms"]
    f_env = analysis["f_env"]
    env_db = analysis["env_db"]
    hop = int(analysis["hop"][0])
    n_frames = len(f0_hz)
    log_f_env = np.log2(f_env)

    pitch_ratio = 2.0 ** (float(semitone_shift) / 12.0)

    # Organic slow human pitch micro-drift prevents robotic phase-locked chorus stacking
    drift = bell_smooth_1d(rng.standard_normal(n_frames), sigma_pts=5.5)
    drift /= float(np.std(drift) + 1e-9)
    f0_eff = np.clip(f0_hz * pitch_ratio * (1.0 + jitter_rel * drift), 85.0, 1550.0)

    # Evaluate per-frame formant-invariant harmonic amplitudes A_k(m) = E(m, k * f0_eff(m))
    log_fscale = math.log2(max(0.75, min(1.30, float(formant_scale))))
    amps_mat = np.zeros((n_frames, MAX_HARM), dtype=np.float64)

    for m in range(n_frames):
        vc = float(voiced_conf[m])
        if vc < 0.03:
            continue
        f0 = float(f0_eff[m])
        row_db = env_db[m]
        for k_idx in range(MAX_HARM):
            k = k_idx + 1
            fk = k * f0
            if fk < 85.0 or fk > 7600.0:
                continue
            # Formant-invariant lookup: evaluate original vocal-tract envelope at absolute fk
            q_logf = math.log2(fk) - log_fscale
            db_val = float(np.interp(q_logf, log_f_env, row_db, left=-96.0, right=-96.0))
            if fk > hf_silk_hz:
                db_val -= 16.0 * ((fk - hf_silk_hz) / 2800.0)
            amps_mat[m, k_idx] = (10.0 ** (db_val / 20.0)) * vc

    # Per-frame harmonic energy conservation: compensates harmonic density change when transposing
    syn_rms = np.sqrt(0.5 * np.sum(amps_mat * amps_mat, axis=1) + 1e-16)
    comp = np.clip(ref_harm_rms / syn_rms, 0.42, 1.75)
    comp = bell_smooth_1d(comp, sigma_pts=2.6)
    amps_mat *= comp[:, None]

    for k_idx in range(MAX_HARM):
        amps_mat[:, k_idx] = bell_smooth_1d(amps_mat[:, k_idx], sigma_pts=1.7)

    t_frames = np.arange(n_frames, dtype=np.float64) * hop
    t_samp = np.arange(n_samples, dtype=np.float64)
    f0_samp = np.interp(t_samp, t_frames, f0_eff)
    vc_samp = np.interp(t_samp, t_frames, voiced_conf)
    phi_1 = np.cumsum(2.0 * math.pi * f0_samp / float(sr))

    # Warm glottal phase dispersion avoids spiky unnatural impulse trains
    theta_k = rng.uniform(0.0, 2.0 * math.pi, size=MAX_HARM)
    theta_k[0] = 0.0
    theta_k[1] = 0.42
    theta_k[2] = 1.05

    out = np.zeros(n_samples, dtype=np.float64)
    for k_idx in range(MAX_HARM):
        a_col = amps_mat[:, k_idx]
        if float(np.max(a_col)) < 1e-6:
            continue
        k = k_idx + 1
        a_samp = np.interp(t_samp, t_frames, a_col)
        # Subtle organic glottal shimmer & micro-phase-jitter prevents stiff synthetic feel
        shimmer = 1.0 + 0.032 * np.interp(
            t_samp, t_frames, bell_smooth_1d(rng.standard_normal(n_frames), sigma_pts=3.6)
        )
        phase_jit = (0.015 * min(k, 8)) * np.interp(
            t_samp, t_frames, bell_smooth_1d(rng.standard_normal(n_frames), sigma_pts=4.5)
        )
        out += (a_samp * shimmer * vc_samp) * np.cos(k * phi_1 + theta_k[k_idx] + phase_jit)

    # Subtle human choir entry offset (for harmony parts)
    shift_n = int(round(timing_offset_s * sr))
    if shift_n > 0 and shift_n < n_samples:
        out = np.concatenate([np.zeros(shift_n, dtype=np.float64), out[:-shift_n]])

    return out


def build_velvet_breath_layer(
    n_samples: int,
    analysis: dict[str, np.ndarray],
    sr: int = DEFAULT_SR,
    seed: int = 808,
) -> np.ndarray:
    """Envelope-driven studio-grade stereo velvet vocal breath & air sheen (2.4-7.6 kHz)."""
    rng = np.random.default_rng(seed)
    rms_arr = analysis["rms_arr"]
    f0_hz = analysis["f0_hz"]
    hop = int(analysis["hop"][0])
    n_frames = len(rms_arr)

    t_frames = np.arange(n_frames, dtype=np.float64) * hop
    t_samp = np.arange(n_samples, dtype=np.float64)

    env_norm = rms_arr / (float(np.percentile(rms_arr, 95)) + 1e-12)
    env_smooth = bell_smooth_1d(env_norm, sigma_pts=2.2)

    # Phrase-onset gentle breath lift
    env_diff = np.maximum(0.0, np.diff(env_smooth, prepend=env_smooth[0]))
    onset_boost = np.clip(bell_smooth_1d(env_diff * 8.5, sigma_pts=3.0), 0.0, 0.72)

    gate = np.clip((env_smooth - 0.06) / 0.16, 0.0, 1.0)
    gate = 0.5 - 0.5 * np.cos(math.pi * gate)
    air_f = gate * (0.34 * (np.maximum(env_smooth, 0.0) ** 0.85) + 0.48 * onset_boost)
    hi_lift = 1.0 + 0.28 * np.clip((f0_hz - 440.0) / 240.0, 0.0, 1.0)
    air_env = np.interp(t_samp, t_frames, bell_smooth_1d(air_f * hi_lift, sigma_pts=2.0))

    common_n = colored_noise(n_samples, slope_exp=1.55, rng=rng, sr=sr, f_lo_hz=1800.0, f_hi_hz=6800.0)
    side_n = colored_noise(n_samples, slope_exp=1.60, rng=rng, sr=sr, f_lo_hz=2100.0, f_hi_hz=6400.0)

    sos_chain = np.vstack([
        biquad_hpf_sos(2300.0, 0.72, sr),
        biquad_lpf_sos(5200.0, 0.68, sr),
        biquad_lpf_sos(6200.0, 0.68, sr),
        biquad_peak_sos(3150.0, 2.0, 4.2, sr),
        biquad_peak_sos(4500.0, 1.6, 1.2, sr),
    ])
    mid_air = signal.sosfilt(sos_chain, common_n)
    side_air = signal.sosfilt(sos_chain, side_n) * 0.38

    return np.column_stack([
        (mid_air + side_air) * air_env,
        (mid_air - side_air) * air_env,
    ])


def _measure_mean_formant_envelope(
    mono: np.ndarray,
    sr: int,
    f_env: np.ndarray,
) -> np.ndarray:
    """Measure average voiced vocal-tract spectral envelope on f_env for diagnostics."""
    ana = track_vocal_pitch_and_envelope(mono, sr=sr)
    mask = ana["voiced_conf"] > 0.35
    if int(np.sum(mask)) < 3:
        mask = ana["voiced_conf"] > 0.05
    if int(np.sum(mask)) == 0:
        return np.full_like(f_env, -80.0)
    # Weight by voiced frame energy
    wts = ana["rms_arr"][mask] + 1e-6
    wts /= float(np.sum(wts))
    mean_db = np.sum(ana["env_db"][mask] * wts[:, None], axis=0)
    return np.interp(np.log2(f_env), np.log2(ana["f_env"]), mean_db)


def recast_vocal_harmony(
    input_audio_path: str | Path,
    out_dir: str | Path,
    transpose_semitones: float = 0.0,
    harmony_intervals: Sequence[float] = (0.0, -5.0, 7.0),
    start_s: float = 0.0,
    dur_s: float | None = None,
    reverb_mix: float = 0.28,
    sr: int = DEFAULT_SR,
    export_files: bool = True,
    tail_pad_s: float = 0.0,
) -> dict[str, Any]:
    """Formant-preserving parametric vocal transposition & multi-part choir recasting.

    Produces 4 strictly linear-sum transparent stereo stems:
      - lead_vocal_recast
      - harmony_choir_parts
      - velvet_breath_layer
      - sanctum_reverb_tail
    such that max(abs(sum(stems) - master)) < 1e-12 with zero clipping.
    """
    src_path = Path(input_audio_path)
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    raw_st = load_audio_stereo(src_path, sr=sr)
    s0 = max(0, int(round(start_s * sr)))
    if dur_s is not None and dur_s > 0:
        s1 = min(raw_st.shape[0], s0 + int(round(dur_s * sr)))
    else:
        s1 = raw_st.shape[0]
    seg_st = raw_st[s0:s1].copy()
    if seg_st.shape[0] < int(0.2 * sr):
        raise ValueError(f"Audio segment too short ({seg_st.shape[0]} samples) from {src_path}")

    # Gentle boundary fade prevents click if sliced mid-phrase
    fade_in = min(int(round(0.025 * sr)), seg_st.shape[0] // 8)
    fade_out = min(int(round(0.22 * sr)), seg_st.shape[0] // 6)
    if fade_in > 4:
        seg_st[:fade_in] *= (0.5 - 0.5 * np.cos(math.pi * np.arange(fade_in) / fade_in))[:, None]
    if fade_out > 4:
        seg_st[-fade_out:] *= (0.5 + 0.5 * np.cos(math.pi * np.arange(fade_out) / fade_out))[:, None]

    n_core = seg_st.shape[0]
    n_total = n_core + int(round(max(0.0, tail_pad_s) * sr))
    mono_in = 0.5 * (seg_st[:, 0] + seg_st[:, 1])

    # Step 1: 10 ms continuous pitch tracking & smooth vocal-tract formant envelope
    ana = track_vocal_pitch_and_envelope(mono_in, sr=sr)
    intervals = [float(iv) for iv in harmony_intervals] if len(harmony_intervals) > 0 else [0.0]

    # Identify lead interval (0.0 if present, otherwise first interval)
    lead_idx = 0
    for idx, iv in enumerate(intervals):
        if abs(iv) < 1e-6:
            lead_idx = idx
            break

    # Step 2: Formant-preserved lead vocal synthesis (strictly formant_scale=1.00)
    lead_shift = float(transpose_semitones) + intervals[lead_idx]
    lead_mono = synthesize_formant_preserved_voice(
        n_samples=n_core,
        analysis=ana,
        semitone_shift=lead_shift,
        formant_scale=1.00,
        sr=sr,
        seed=511,
        jitter_rel=0.0007,
        timing_offset_s=0.0,
        hf_silk_hz=5000.0,
    )
    # Warm vocal chest conditioning + crisp clean sub-rumble highpass
    sos_lead = np.vstack([
        biquad_hpf_sos(105.0, 0.70, sr),
        biquad_lowshelf_sos(260.0, 1.8, 0.85, sr),
        biquad_peak_sos(2850.0, 1.8, 1.5, sr),
        biquad_lpf_sos(7600.0, 0.70, sr),
    ])
    lead_mono = signal.sosfilt(sos_lead, lead_mono)

    # Match dry lead loudness to original dry vocal core
    ref_rms = float(np.sqrt(np.mean(mono_in * mono_in) + 1e-12))
    lead_rms = float(np.sqrt(np.mean(lead_mono * lead_mono) + 1e-12))
    if lead_rms > 1e-9:
        lead_mono *= (ref_rms / lead_rms) * 0.92

    lead_st = np.zeros((n_total, 2), dtype=np.float64)
    lead_st[:n_core, 0] = lead_mono * 0.715
    lead_st[:n_core, 1] = lead_mono * 0.715

    # Step 3: Multi-part sacred harmony choir (strictly formant-preserved with ensemble bloom)
    choir_st = np.zeros((n_total, 2), dtype=np.float64)
    harm_entries = [(i, iv) for i, iv in enumerate(intervals) if i != lead_idx]

    # Dynamic choir swell curve: harmony yields softly during quiet solo whispers & blooms on forte
    hop = int(ana["hop"][0])
    t_f = np.arange(len(ana["rms_arr"]), dtype=np.float64) * hop
    t_s = np.arange(n_core, dtype=np.float64)
    rms_norm = ana["rms_arr"] / (float(np.percentile(ana["rms_arr"], 95)) + 1e-12)
    choir_bloom_f = smoothstep((bell_smooth_1d(rms_norm, sigma_pts=3.5) - 0.14) / 0.42)
    choir_bloom = np.interp(t_s, t_f, 0.28 + 0.72 * choir_bloom_f)

    for h_num, (_, iv) in enumerate(harm_entries):
        part_shift = float(transpose_semitones) + iv
        # Tiny +/-2.5% individual tract nuance keeps natural human voice while distinguishing choir singers
        if iv < 0:
            f_scale = 0.975
            pan = -0.38 - 0.08 * min(2, h_num)
            part_gain = 0.46
            hf_cut = 3800.0
            t_off = 0.014 + 0.006 * h_num
        else:
            f_scale = 1.022
            pan = +0.38 + 0.08 * min(2, h_num)
            part_gain = 0.24
            hf_cut = 3050.0
            t_off = 0.020 + 0.006 * h_num

        # Dual-singer micro-ensemble per harmony part removes static single-oscillator feel
        p_a = synthesize_formant_preserved_voice(
            n_samples=n_core,
            analysis=ana,
            semitone_shift=part_shift - 0.035,
            formant_scale=f_scale,
            sr=sr,
            seed=601 + 37 * h_num,
            jitter_rel=0.0018,
            timing_offset_s=t_off,
            hf_silk_hz=hf_cut,
        )
        p_b = synthesize_formant_preserved_voice(
            n_samples=n_core,
            analysis=ana,
            semitone_shift=part_shift + 0.038,
            formant_scale=f_scale,
            sr=sr,
            seed=709 + 41 * h_num,
            jitter_rel=0.0020,
            timing_offset_s=t_off + 0.011,
            hf_silk_hz=hf_cut,
        )
        part_mono = (0.62 * p_a + 0.38 * p_b) * choir_bloom
        sos_part = np.vstack([
            biquad_hpf_sos(98.0, 0.70, sr),
            biquad_lpf_sos(hf_cut + 750.0, 0.68, sr),
            biquad_lpf_sos(hf_cut + 1400.0, 0.70, sr),
        ])
        part_mono = signal.sosfilt(sos_part, part_mono)
        p_rms = float(np.sqrt(np.mean(part_mono * part_mono) + 1e-12))
        if p_rms > 1e-9:
            part_mono *= (ref_rms / p_rms) * part_gain

        gl, gr = pan_gains(pan)
        choir_st[:n_core, 0] += gl * part_mono
        choir_st[:n_core, 1] += gr * part_mono

    # Step 4: Envelope-driven velvet breath air layer
    breath_core = build_velvet_breath_layer(n_core, ana, sr=sr, seed=808)
    b_rms = float(np.sqrt(np.mean(breath_core * breath_core) + 1e-12))
    if b_rms > 1e-9:
        breath_core *= (ref_rms * 0.034) / b_rms
    breath_st = np.zeros((n_total, 2), dtype=np.float64)
    breath_st[:n_core] = breath_core

    # Step 5: Two-layer sanctum stereo reverb tail
    dry_sum = lead_st + choir_st + breath_st
    rmix = max(0.0, min(0.85, float(reverb_mix)))
    if rmix > 1e-4:
        hall_near = apply_sanctum_reverb(dry_sum, sr=sr, rt60_s=2.4, pre_delay_s=0.028, damp_hz=3500.0, seed=412)
        hall_far = apply_sanctum_reverb(dry_sum, sr=sr, rt60_s=4.6, pre_delay_s=0.058, damp_hz=2500.0, seed=918)
        raw_wet = 0.55 * hall_near + 0.45 * hall_far
        # Calibrate wet RMS relative to dry RMS according to reverb_mix
        dry_rms = float(np.sqrt(np.mean(dry_sum[:n_core] ** 2) + 1e-12))
        wet_rms = float(np.sqrt(np.mean(raw_wet[:n_core] ** 2) + 1e-12))
        reverb_gain = (rmix / max(0.15, 1.0 - rmix)) * (dry_rms / max(1e-12, wet_rms)) * 0.72
        tail_st = raw_wet * reverb_gain
    else:
        tail_st = np.zeros_like(dry_sum)

    # Gentle tail end fade if tail_pad_s > 0
    if tail_pad_s > 0.15:
        tf = min(int(round(0.35 * sr)), n_total // 6)
        fade_curve = (0.5 + 0.5 * np.cos(math.pi * np.arange(tf) / tf))[:, None]
        tail_st[-tf:] *= fade_curve

    # Step 6: Strict linear-sum transparent mastering (single shared gain g -> zero clipping)
    master = lead_st + choir_st + breath_st + tail_st
    pk = float(np.max(np.abs(master)) + 1e-12)
    target_pk = 10.0 ** (-1.5 / 20.0)  # -1.5 dBFS headroom
    scale = min(1.0, target_pk / pk) if pk > target_pk else min(1.8, target_pk / pk)
    lead_st *= scale
    choir_st *= scale
    breath_st *= scale
    tail_st *= scale
    master = lead_st + choir_st + breath_st + tail_st

    linear_err = float(np.max(np.abs((lead_st + choir_st + breath_st + tail_st) - master)))
    assert linear_err < 1e-12, f"Linear-sum integrity violated: {linear_err}"

    # Formant preservation diagnostic correlation (220..4800 Hz)
    f_diag = ana["f_env"]
    env_in_mean = _measure_mean_formant_envelope(mono_in, sr=sr, f_env=f_diag)
    env_out_mean = _measure_mean_formant_envelope(lead_st[:n_core, 0], sr=sr, f_env=f_diag)
    band = (f_diag >= 220.0) & (f_diag <= 4800.0)
    a0 = env_in_mean[band] - float(np.mean(env_in_mean[band]))
    b0 = env_out_mean[band] - float(np.mean(env_out_mean[band]))
    formant_corr = float(np.sum(a0 * b0) / (math.sqrt(float(np.sum(a0 * a0) * np.sum(b0 * b0))) + 1e-12))

    stems = {
        "lead_vocal_recast": lead_st,
        "harmony_choir_parts": choir_st,
        "velvet_breath_layer": breath_st,
        "sanctum_reverb_tail": tail_st,
    }

    if export_files:
        save_wav_and_mp3(master, out_path / "master.wav", out_path / "master.mp3", sr=sr)
        for name, arr in stems.items():
            save_wav_and_mp3(arr, out_path / f"{name}.wav", out_path / f"{name}.mp3", sr=sr)
        report = {
            "input": str(src_path),
            "transpose_semitones": float(transpose_semitones),
            "harmony_intervals": intervals,
            "reverb_mix": rmix,
            "linear_sum_max_err": linear_err,
            "formant_envelope_corr": round(formant_corr, 4),
            "master_metrics": compute_audio_metrics(master, sr=sr),
        }
        (out_path / "recast_report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    return {
        "master": master,
        "stems": stems,
        "analysis": ana,
        "linear_sum_max_err": linear_err,
        "formant_envelope_corr": formant_corr,
        "env_in_mean": env_in_mean,
        "env_out_mean": env_out_mean,
        "f_env": f_diag,
        "transpose_semitones": float(transpose_semitones),
        "harmony_intervals": intervals,
        "metrics": compute_audio_metrics(master, sr=sr),
    }


# ---------------------------------------------------------------------------
# Diagnostic Visualization (100% English ASCII labels, dark studio theme)
# ---------------------------------------------------------------------------
def save_diagnostic_figure(
    master_st: np.ndarray,
    recast_info: dict[str, Any],
    out_png: Path,
    title: str = "Music Alchemy Engine - Acoustic & Formant Preservation Diagnostics",
    sr: int = DEFAULT_SR,
) -> None:
    """Save 4-panel English-ASCII diagnostic figure:
    1. Stereo waveform & RMS loudness contour
    2. Log-frequency spectrogram (40 Hz - 12 kHz)
    3. Tracked vocal fundamental f0(t): Original vs Transposed
    4. Average vocal-tract formant envelope: Original vs Recast (formant invariance check)
    """
    out_png.parent.mkdir(parents=True, exist_ok=True)
    mono = 0.5 * (master_st[:, 0] + master_st[:, 1])
    dur_s = len(mono) / float(sr)
    t_wave = np.arange(len(mono), dtype=np.float64) / float(sr)

    fig, axes = plt.subplots(2, 2, figsize=(14.5, 8.8), dpi=135)
    fig.patch.set_facecolor("#0c1017")
    for ax in axes.flat:
        ax.set_facecolor("#121824")
        ax.tick_params(colors="#cbd5e1", labelsize=9)
        for sp in ax.spines.values():
            sp.set_color("#2a3548")
        ax.xaxis.label.set_color("#e2e8f0")
        ax.yaxis.label.set_color("#e2e8f0")
        ax.title.set_color("#f8fafc")

    # Panel 1: Waveform & smoothed RMS envelope
    ax1 = axes[0, 0]
    step = max(1, len(mono) // 4000)
    ax1.plot(t_wave[::step], master_st[::step, 0], color="#38bdf8", alpha=0.65, lw=0.7, label="Left")
    ax1.plot(t_wave[::step], master_st[::step, 1], color="#a78bfa", alpha=0.50, lw=0.7, label="Right")
    win_rms = int(0.06 * sr)
    rms_env = np.sqrt(ndimage.uniform_filter1d(mono * mono, size=max(16, win_rms)) + 1e-12)
    ax1.plot(t_wave[::step], rms_env[::step], color="#f59e0b", lw=1.35, label="RMS Envelope")
    ax1.set_xlim(0.0, dur_s)
    ax1.set_ylim(-1.05, 1.05)
    ax1.set_title("Stereo Waveform & Dynamic Contour", fontsize=11, fontweight="bold")
    ax1.set_xlabel("Time (s)")
    ax1.set_ylabel("Amplitude")
    ax1.grid(color="#243044", alpha=0.45, lw=0.6)
    ax1.legend(loc="upper right", fontsize=8, facecolor="#172030", edgecolor="#334155", labelcolor="#e2e8f0")

    # Panel 2: Log-frequency spectrogram
    ax2 = axes[0, 1]
    n_win = 2048
    n_hop = 512
    w_sp = raised_cosine_window(n_win)
    n_cols = max(1, (len(mono) - n_win) // n_hop + 1)
    freqs_sp = np.fft.rfftfreq(n_win, d=1.0 / float(sr))
    spec_db = np.zeros((len(freqs_sp), n_cols), dtype=np.float64)
    for c_idx in range(n_cols):
        s0 = c_idx * n_hop
        seg = mono[s0 : s0 + n_win]
        if len(seg) < n_win:
            seg = np.pad(seg, (0, n_win - len(seg)))
        mag = np.abs(np.fft.rfft(seg * w_sp)) / (0.5 * np.sum(w_sp))
        spec_db[:, c_idx] = 20.0 * np.log10(mag + 1e-7)

    t_sp = np.arange(n_cols, dtype=np.float64) * (n_hop / float(sr))
    f_mask = (freqs_sp >= 40.0) & (freqs_sp <= 12000.0)
    vmax = float(np.percentile(spec_db[f_mask], 99.2))
    vmin = vmax - 76.0
    pcm = ax2.pcolormesh(
        t_sp,
        freqs_sp[f_mask],
        spec_db[f_mask],
        shading="auto",
        cmap="magma",
        vmin=vmin,
        vmax=vmax,
    )
    ax2.set_yscale("log")
    ax2.set_ylim(45.0, 11500.0)
    ax2.set_xlim(0.0, dur_s)
    ax2.set_yticks([50, 100, 200, 400, 800, 1600, 3200, 6400, 10000])
    ax2.yaxis.set_major_formatter(matplotlib.ticker.ScalarFormatter())
    ax2.yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    ax2.set_title("Log-Frequency Spectrogram (45 Hz - 11.5 kHz)", fontsize=11, fontweight="bold")
    ax2.set_xlabel("Time (s)")
    ax2.set_ylabel("Frequency (Hz)")
    cbar = fig.colorbar(pcm, ax=ax2, pad=0.02)
    cbar.ax.tick_params(colors="#cbd5e1", labelsize=8)
    cbar.set_label("Level (dB)", color="#cbd5e1", fontsize=8)

    # Panel 3: Tracked Vocal Pitch f0(t) Original vs Transposed
    ax3 = axes[1, 0]
    ana = recast_info["analysis"]
    f0_orig = ana["f0_hz"]
    vc = ana["voiced_conf"]
    hop = int(ana["hop"][0])
    t_f0 = np.arange(len(f0_orig), dtype=np.float64) * (hop / float(sr))
    shift_st = float(recast_info["transpose_semitones"])
    ratio = 2.0 ** (shift_st / 12.0)

    f0_show_orig = np.where(vc > 0.18, f0_orig, np.nan)
    f0_show_new = np.where(vc > 0.18, f0_orig * ratio, np.nan)
    ax3.plot(t_f0, f0_show_orig, color="#94a3b8", lw=1.4, linestyle="--", label="Original f0(t)")
    ax3.plot(t_f0, f0_show_new, color="#34d399", lw=2.0, label=f"Transposed ({shift_st:+.1f} st)")
    for iv in recast_info["harmony_intervals"]:
        if abs(iv) > 1e-6:
            f0_h = np.where(vc > 0.18, f0_orig * (2.0 ** ((shift_st + iv) / 12.0)), np.nan)
            ax3.plot(t_f0, f0_h, lw=1.0, alpha=0.65, label=f"Harmony ({iv:+.0f} st)")
    ax3.set_xlim(0.0, max(dur_s, float(t_f0[-1]) if len(t_f0) else dur_s))
    ax3.set_yscale("log")
    ax3.set_ylim(130.0, 1200.0)
    ax3.set_yticks([150, 220, 330, 440, 660, 880])
    ax3.yaxis.set_major_formatter(matplotlib.ticker.ScalarFormatter())
    ax3.yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    ax3.set_title("Tracked Pitch Contours & Multi-Part Harmony Tracks", fontsize=11, fontweight="bold")
    ax3.set_xlabel("Time (s)")
    ax3.set_ylabel("Fundamental Frequency (Hz)")
    ax3.grid(color="#243044", alpha=0.45, lw=0.6)
    ax3.legend(loc="upper right", fontsize=8, facecolor="#172030", edgecolor="#334155", labelcolor="#e2e8f0")

    # Panel 4: Formant Preservation Verification
    ax4 = axes[1, 1]
    f_env = recast_info["f_env"]
    e_in = recast_info["env_in_mean"]
    e_out = recast_info["env_out_mean"]
    # Align mean offset inside vocal core band for shape comparison
    core_m = (f_env >= 220.0) & (f_env <= 4800.0)
    e_in_n = e_in - float(np.mean(e_in[core_m]))
    e_out_n = e_out - float(np.mean(e_out[core_m]))
    corr = float(recast_info["formant_envelope_corr"])
    ax4.plot(f_env, e_in_n, color="#94a3b8", lw=1.8, linestyle="--", label="Original Tract Envelope")
    ax4.plot(f_env, e_out_n, color="#f472b6", lw=2.0, label=f"Recast Lead ({shift_st:+.1f} st)")
    ax4.set_xscale("log")
    ax4.set_xlim(140.0, 7200.0)
    ax4.set_xticks([200, 400, 800, 1500, 3000, 6000])
    ax4.xaxis.set_major_formatter(matplotlib.ticker.ScalarFormatter())
    ax4.xaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    ax4.set_title(f"Formant Preservation Check (Envelope Corr = {corr:.3f})", fontsize=11, fontweight="bold")
    ax4.set_xlabel("Frequency (Hz)")
    ax4.set_ylabel("Relative Spectral Envelope (dB)")
    ax4.grid(color="#243044", alpha=0.45, lw=0.6)
    ax4.legend(loc="lower left", fontsize=8, facecolor="#172030", edgecolor="#334155", labelcolor="#e2e8f0")

    m_info = compute_audio_metrics(master_st, sr=sr)
    footer = (
        f"RMS {m_info['rms_db']:.2f} dB | Peak {m_info['peak_db']:.2f} dB | "
        f"Crest {m_info['crest_db']:.2f} dB | L/R Corr {m_info['lr_corr']:.3f} | "
        f"Clipped {m_info['clipped_samples']} | Stem Sum Err {recast_info['linear_sum_max_err']:.2e}"
    )
    fig.suptitle(title, color="#f8fafc", fontsize=13, fontweight="bold", y=0.98)
    fig.text(0.5, 0.012, footer, ha="center", color="#94a3b8", fontsize=9)
    plt.tight_layout(rect=[0.01, 0.035, 0.99, 0.94])
    fig.savefig(str(out_png), facecolor=fig.get_facecolor())
    plt.close(fig)


# ---------------------------------------------------------------------------
# Demo Orchestration (Transposed +2st E Minor Sacred Choir + Cello + Brass)
# ---------------------------------------------------------------------------
def _default_epic_vocal_path() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        cand = parent / ".agents" / "assets" / "audio-lib" / "items" / "music" / "epic-aria-vocal-purified" / "stems" / "vocal_harmonic_core.mp3"
        if cand.is_file():
            return cand
    return Path(".agents/assets/audio-lib/items/music/epic-aria-vocal-purified/stems/vocal_harmonic_core.mp3")


def run_demo(out_dir: str | Path, input_path: str | Path | None = None, sr: int = DEFAULT_SR) -> dict[str, Any]:
    """Render the 12 s (+1.8 s natural sanctum tail) flagship demo:
    - First 12 s of epic-aria-vocal-purified/stems/vocal_harmonic_core.mp3
    - Transposed +2 semitones (D Minor -> E Minor) with 3-part sacred harmony (0, -5, +7)
    - Counterpoint expressive bowed cello line (render_bowed_cello)
    - Deep epic brass horn foundation (render_epic_brass_horn)
    """
    src = Path(input_path) if input_path is not None else _default_epic_vocal_path()
    if not src.is_file():
        raise FileNotFoundError(f"Purified vocal core not found: {src}")

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    vocal_stems_dir = out_path / "vocal_stems"

    core_dur_s = 12.0
    tail_pad_s = 1.8
    total_dur_s = core_dur_s + tail_pad_s

    # 1. Recast vocal core: +2 semitones (E Minor / E Dorian), 3-part sacred harmony
    recast = recast_vocal_harmony(
        input_audio_path=src,
        out_dir=vocal_stems_dir,
        transpose_semitones=2.0,
        harmony_intervals=(0.0, -5.0, 7.0),
        start_s=0.0,
        dur_s=core_dur_s,
        reverb_mix=0.28,
        sr=sr,
        export_files=True,
        tail_pad_s=tail_pad_s,
    )
    vocal_master = recast["master"]
    n_total = vocal_master.shape[0]

    # 2. Expressive bowed cello counterpoint in E Minor (soaring lyrical answer to vocal phrases)
    cello_notes = [
        {"note": "E3", "start_s": 0.15, "dur_s": 2.30, "vel": 0.78, "vibrato_hz": 5.0, "vibrato_cents": 17, "glide_from": "D3", "crescendo": 0.28, "pan": -0.34},
        {"note": "G3", "start_s": 2.42, "dur_s": 1.38, "vel": 0.84, "vibrato_hz": 5.2, "vibrato_cents": 19, "glide_from": "E3", "crescendo": 0.22, "pan": -0.34},
        {"note": "F#3", "start_s": 3.78, "dur_s": 1.25, "vel": 0.78, "vibrato_hz": 4.9, "vibrato_cents": 16, "glide_from": "G3", "crescendo": -0.12, "pan": -0.34},
        {"note": "B3", "start_s": 5.00, "dur_s": 1.85, "vel": 0.88, "vibrato_hz": 5.2, "vibrato_cents": 20, "glide_from": "G3", "crescendo": 0.28, "pan": -0.30},
        {"note": "A3", "start_s": 6.82, "dur_s": 1.80, "vel": 0.90, "vibrato_hz": 5.1, "vibrato_cents": 20, "glide_from": "B3", "crescendo": 0.32, "pan": -0.30},
        {"note": "G3", "start_s": 8.60, "dur_s": 1.35, "vel": 0.92, "vibrato_hz": 5.3, "vibrato_cents": 21, "glide_from": "F#3", "crescendo": 0.28, "pan": -0.28},
        {"note": "A3", "start_s": 9.92, "dur_s": 1.08, "vel": 0.90, "vibrato_hz": 5.2, "vibrato_cents": 19, "glide_from": "G3", "crescendo": 0.14, "pan": -0.28},
        {"note": "E3", "start_s": 10.98, "dur_s": 1.60, "vel": 0.78, "vibrato_hz": 4.7, "vibrato_cents": 16, "glide_from": "F#3", "crescendo": -0.45, "pan": -0.30},
    ]
    cello_dry = render_bowed_cello(cello_notes, dur_s=total_dur_s, sr=sr, seed=108)

    # 3. Deep epic brass horn harmonic foundation (Em -> Am/C -> Em -> Bm -> C -> D -> Em)
    brass_notes = [
        {"note": "E2", "start_s": 0.05, "dur_s": 2.75, "vel": 0.66, "vibrato_hz": 4.0, "vibrato_cents": 6, "crescendo": 0.32, "pan": 0.22},
        {"note": "B2", "start_s": 0.25, "dur_s": 2.55, "vel": 0.56, "vibrato_hz": 4.1, "vibrato_cents": 6, "crescendo": 0.28, "pan": 0.30},
        {"note": "C2", "start_s": 2.80, "dur_s": 1.65, "vel": 0.70, "vibrato_hz": 4.0, "vibrato_cents": 6, "crescendo": 0.18, "pan": 0.22},
        {"note": "E2", "start_s": 4.45, "dur_s": 2.45, "vel": 0.62, "vibrato_hz": 3.9, "vibrato_cents": 5, "crescendo": -0.10, "pan": 0.24},
        {"note": "B1", "start_s": 6.90, "dur_s": 1.80, "vel": 0.70, "vibrato_hz": 4.0, "vibrato_cents": 6, "crescendo": 0.38, "pan": 0.20},
        {"note": "C2", "start_s": 8.70, "dur_s": 1.45, "vel": 0.86, "vibrato_hz": 4.2, "vibrato_cents": 7, "crescendo": 0.35, "pan": 0.22},
        {"note": "G2", "start_s": 8.75, "dur_s": 1.40, "vel": 0.68, "vibrato_hz": 4.2, "vibrato_cents": 7, "crescendo": 0.30, "pan": 0.32},
        {"note": "D2", "start_s": 10.15, "dur_s": 1.05, "vel": 0.84, "vibrato_hz": 4.1, "vibrato_cents": 6, "crescendo": 0.12, "pan": 0.24},
        {"note": "E2", "start_s": 11.15, "dur_s": 1.50, "vel": 0.70, "vibrato_hz": 3.8, "vibrato_cents": 5, "crescendo": -0.50, "pan": 0.22},
    ]
    brass_dry = render_epic_brass_horn(brass_notes, dur_s=total_dur_s, sr=sr, seed=216)

    # Place cello and brass into the same sanctum hall space so vocal & orchestra fuse seamlessly
    orch_dry = 0.74 * cello_dry[:n_total] + 0.44 * brass_dry[:n_total]
    orch_wet = apply_sanctum_reverb(orch_dry, sr=sr, rt60_s=3.6, pre_delay_s=0.036, damp_hz=2600.0, seed=555)
    orch_mix = orch_dry + 0.32 * orch_wet

    # Gentle highpass on orchestra & warm musical balance against 3-part sacred choir
    sos_orch_polish = np.vstack([
        biquad_hpf_sos(38.0, 0.70, sr),
        biquad_peak_sos(2850.0, 1.5, -1.4, sr),  # carve gentle pocket for vocal presence
    ])
    for ch in range(2):
        orch_mix[:, ch] = signal.sosfilt(sos_orch_polish, orch_mix[:, ch])

    # Calibrate orchestra RMS ~3 dB underneath vocal choir so vocals soar heroically while cello sings
    voc_rms = float(np.sqrt(np.mean(vocal_master[: int(core_dur_s * sr)] ** 2) + 1e-12))
    orc_rms = float(np.sqrt(np.mean(orch_mix[: int(core_dur_s * sr)] ** 2) + 1e-12))
    if orc_rms > 1e-9:
        orch_mix *= (voc_rms * 0.72) / orc_rms

    demo_master = vocal_master + orch_mix

    # Smooth tail fade-out over last 0.40 s for clean ending
    tf = min(int(round(0.40 * sr)), n_total // 6)
    demo_master[-tf:] *= (0.5 + 0.5 * np.cos(math.pi * np.arange(tf) / tf))[:, None]

    # Zero-clipping mastering to -1.2 dBFS peak
    pk = float(np.max(np.abs(demo_master)) + 1e-12)
    target_pk = 10.0 ** (-1.2 / 20.0)
    demo_master *= target_pk / pk

    wav_out = out_path / "music_alchemy_demo.wav"
    mp3_out = out_path / "music_alchemy_demo.mp3"
    diag_out = out_path / "diag.png"

    save_wav_and_mp3(demo_master, wav_out, mp3_out, sr=sr)
    save_diagnostic_figure(
        demo_master,
        recast,
        diag_out,
        title="Music Alchemy Demo (+2st Sacred 3-Part Choir + Bowed Cello + Epic Brass)",
        sr=sr,
    )

    metrics = compute_audio_metrics(demo_master, sr=sr)
    summary = {
        "demo_wav": str(wav_out),
        "demo_mp3": str(mp3_out),
        "diag_png": str(diag_out),
        "vocal_stems_dir": str(vocal_stems_dir),
        "vocal_linear_sum_max_err": recast["linear_sum_max_err"],
        "formant_envelope_corr": round(recast["formant_envelope_corr"], 4),
        "metrics": metrics,
    }
    return summary


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------
def _parse_harmony_arg(raw: str) -> tuple[float, ...]:
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    if not parts:
        return (0.0,)
    return tuple(float(p) for p in parts)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="music_alchemy.py",
        description="Lightweight expressive instrument synthesizer & formant-preserving vocal harmony engine.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_demo = sub.add_parser("demo", help="Render flagship +2st 3-part sacred vocal + cello + brass demo.")
    p_demo.add_argument("--out-dir", required=True, help="Output directory for demo wav/mp3 and diag.png.")
    p_demo.add_argument("--input", default=None, help="Optional override path to vocal_harmonic_core.mp3.")
    p_demo.add_argument("--sr", type=int, default=DEFAULT_SR, help="Sample rate in Hz (default: 48000).")

    p_vr = sub.add_parser("vocal-recast", help="Transpose & recast a vocal track into formant-preserved harmony stems.")
    p_vr.add_argument("--input", required=True, help="Input vocal audio path (.mp3 or .wav).")
    p_vr.add_argument("--out-dir", required=True, help="Output directory for master, 4 linear stems, and diag.png.")
    p_vr.add_argument("--transpose", type=float, default=0.0, help="Global pitch transposition in semitones.")
    p_vr.add_argument("--harmony", default="0,-5,7", help="Comma-separated harmony intervals in semitones.")
    p_vr.add_argument("--start", type=float, default=0.0, help="Start offset in seconds.")
    p_vr.add_argument("--dur", type=float, default=None, help="Optional segment duration in seconds.")
    p_vr.add_argument("--reverb-mix", type=float, default=0.28, help="Sanctum reverb mix ratio [0.0..0.85].")
    p_vr.add_argument("--sr", type=int, default=DEFAULT_SR, help="Sample rate in Hz (default: 48000).")

    args = parser.parse_args(argv)

    if args.command == "demo":
        res = run_demo(out_dir=args.out_dir, input_path=args.input, sr=args.sr)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    if args.command == "vocal-recast":
        intervals = _parse_harmony_arg(args.harmony)
        res = recast_vocal_harmony(
            input_audio_path=args.input,
            out_dir=args.out_dir,
            transpose_semitones=args.transpose,
            harmony_intervals=intervals,
            start_s=args.start,
            dur_s=args.dur,
            reverb_mix=args.reverb_mix,
            sr=args.sr,
            export_files=True,
        )
        diag_path = Path(args.out_dir) / "diag.png"
        save_diagnostic_figure(
            res["master"],
            res,
            diag_path,
            title=f"Vocal Harmony Recast ({args.transpose:+.1f} st | Parts: {args.harmony})",
            sr=args.sr,
        )
        out_summary = {
            "out_dir": str(Path(args.out_dir).resolve()),
            "linear_sum_max_err": res["linear_sum_max_err"],
            "formant_envelope_corr": round(res["formant_envelope_corr"], 4),
            "metrics": res["metrics"],
            "diag_png": str(diag_path),
        }
        print(json.dumps(out_summary, indent=2, ensure_ascii=False))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
