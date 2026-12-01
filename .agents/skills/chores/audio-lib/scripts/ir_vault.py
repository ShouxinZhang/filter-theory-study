#!/usr/bin/env python3
"""Procedural physical acoustic impulse-response vault and distance/occlusion engine.

Provides 8 physically modeled stereo venue impulse responses (geometric early
reflections + 4-band frequency-dependent diffuse scattering tails) and 4
physical propagation distance / obstacle occlusion profiles.

Dependencies: NumPy, SciPy (`scipy.signal`, `scipy.io.wavfile`), Python stdlib,
and optional `ffmpeg` CLI for non-WAV input/output formats.
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
from scipy import signal
from scipy.io import wavfile

SPEED_OF_SOUND_MPS: float = 343.0
DEFAULT_SR: int = 48_000
_LN_1000: float = math.log(1000.0)  # Exact -60 dB exponential decay constant

# ---------------------------------------------------------------------------
# Public Catalogs (strictly matching frontend/backend & render_composition API)
# ---------------------------------------------------------------------------

VENUES: dict[str, dict[str, Any]] = {
    "dry_studio": {
        "id": "dry_studio",
        "label": "棚录极干参考",
        "description": "强吸声控制室与近场棚录声学参考，极短早期反射与干脆瞬态。",
        "rt60_s": 0.16,
    },
    "dark_study": {
        "id": "dark_study",
        "label": "暗木书房",
        "description": "硬木书架、厚地毯与帘幕包围的温润私密书房，中低频柔和、高频自然吸收。",
        "rt60_s": 0.65,
    },
    "concrete_alley": {
        "id": "concrete_alley",
        "label": "混凝土巷战窄街",
        "description": "两侧高墙对峙的露天窄巷，鲜明左右硬墙拍击反射与城市混凝土中高频泛音。",
        "rt60_s": 1.15,
    },
    "steel_turret": {
        "id": "steel_turret",
        "label": "密闭厚钢装甲炮塔",
        "description": "狭小厚钢板密闭舱室，极紧凑高反射近壁集群与内敛装甲板结构共振。",
        "rt60_s": 0.55,
    },
    "carrier_deck": {
        "id": "carrier_deck",
        "label": "航母开阔海面钢甲板",
        "description": "开阔海面钢铁甲板，贴地钢面瞬时反射、舰岛远壁回声与开阔海空散射。",
        "rt60_s": 1.65,
    },
    "mountain_valley": {
        "id": "mountain_valley",
        "label": "高原山脊与深谷",
        "description": "高原深谷双侧崖壁，超长直达前延迟、逐级暗化山脊回声与宏阔谷底滚荡尾韵。",
        "rt60_s": 3.80,
    },
    "celestial_hall": {
        "id": "celestial_hall",
        "label": "白玉巨构圣殿",
        "description": "巍峨白玉列柱与穹顶巨殿，宏大前延迟、晶莹石柱早期反射与绵长庄严尾韵。",
        "rt60_s": 4.20,
    },
    "underground_bunker": {
        "id": "underground_bunker",
        "label": "地下混凝土军械掩体",
        "description": "深埋地下钢筋混凝土通道与弹药掩体，浑厚低频驻留、低矮顶板拍击与暗沉混响。",
        "rt60_s": 2.20,
    },
}

DISTANCES: dict[str, dict[str, str]] = {
    "close": {
        "id": "close",
        "label": "贴脸近场",
        "description": "全频直达声主导，完整保留原始瞬态锐度与高频空气细节。",
    },
    "mid_100m": {
        "id": "mid_100m",
        "label": "100 m 中距",
        "description": "中距离户外空气高频吸收与轻微地面早期反射融合。",
    },
    "far_500m": {
        "id": "far_500m",
        "label": "500 m 远谷",
        "description": "远距离显著空气高频衰减、大气散射瞬态软化与延迟滚荡山谷余韵。",
    },
    "occluded": {
        "id": "occluded",
        "label": "隔墙/掩体遮挡",
        "description": "厚重墙体或掩体隔断导致强中高频衍射衰减，保留墙体透传的低中频体量。",
    },
}

# ---------------------------------------------------------------------------
# Internal Physical Venue Specifications
# ---------------------------------------------------------------------------

_VENUE_SPECS: dict[str, dict[str, Any]] = {
    "dry_studio": {
        "seed": 10103,
        "dims_m": (4.2, 3.5, 2.8),
        "open_ceiling": False,
        "pre_delay_ms": 3.5,
        "bloom_ms": 4.0,
        "wall_reflect": 0.24,
        "er_level": 0.52,
        "tail_level": 0.72,
        "er_lp_hz": 3800.0,
        "er_hp_hz": 120.0,
        "band_rt_mult": (1.05, 1.00, 0.76, 0.50),
        "band_gains": (0.85, 1.00, 0.72, 0.42),
        "band_coherence": (0.90, 0.46, 0.20, 0.12),
        "tilt_low_db": 0.0,
        "tilt_high_db": -2.5,
        "extra_echoes_ms": (),
        "plate_modes_hz": (),
        "plate_mix": 0.0,
        "diffuse_stages": 2,
    },
    "dark_study": {
        "seed": 20219,
        "dims_m": (6.2, 4.8, 3.2),
        "open_ceiling": False,
        "pre_delay_ms": 8.0,
        "bloom_ms": 11.0,
        "wall_reflect": 0.46,
        "er_level": 0.48,
        "tail_level": 0.90,
        "er_lp_hz": 3200.0,
        "er_hp_hz": 90.0,
        "band_rt_mult": (1.16, 1.00, 0.70, 0.42),
        "band_gains": (1.10, 1.02, 0.65, 0.34),
        "band_coherence": (0.88, 0.38, 0.15, 0.08),
        "tilt_low_db": 2.2,
        "tilt_high_db": -4.0,
        "extra_echoes_ms": (),
        "plate_modes_hz": (),
        "plate_mix": 0.0,
        "diffuse_stages": 3,
    },
    "concrete_alley": {
        "seed": 30341,
        "dims_m": (28.0, 6.8, 18.0),
        "open_ceiling": True,
        "pre_delay_ms": 14.0,
        "bloom_ms": 16.0,
        "wall_reflect": 0.76,
        "er_level": 0.62,
        "tail_level": 0.88,
        "er_lp_hz": 7400.0,
        "er_hp_hz": 140.0,
        "band_rt_mult": (0.94, 1.04, 0.84, 0.56),
        "band_gains": (0.78, 1.08, 0.94, 0.52),
        "band_coherence": (0.82, 0.28, 0.10, 0.05),
        "tilt_low_db": -1.0,
        "tilt_high_db": 1.2,
        "extra_echoes_ms": (
            (38.5, 0.42, -0.55, 6200.0),
            (59.2, 0.34, 0.58, 5400.0),
            (83.7, 0.26, -0.42, 4600.0),
            (114.0, 0.18, 0.36, 3900.0),
        ),
        "plate_modes_hz": (),
        "plate_mix": 0.0,
        "diffuse_stages": 3,
    },
    "steel_turret": {
        "seed": 40477,
        "dims_m": (2.7, 2.3, 1.85),
        "open_ceiling": False,
        "pre_delay_ms": 2.2,
        "bloom_ms": 5.5,
        "wall_reflect": 0.82,
        "er_level": 0.58,
        "tail_level": 0.86,
        "er_lp_hz": 8600.0,
        "er_hp_hz": 130.0,
        "band_rt_mult": (1.12, 1.06, 0.88, 0.60),
        "band_gains": (0.96, 1.12, 0.96, 0.58),
        "band_coherence": (0.90, 0.40, 0.16, 0.09),
        "tilt_low_db": 1.0,
        "tilt_high_db": 1.5,
        "extra_echoes_ms": (),
        "plate_modes_hz": (217.0, 349.0, 527.0, 813.0, 1297.0),
        "plate_mix": 0.18,
        "diffuse_stages": 3,
    },
    "carrier_deck": {
        "seed": 50593,
        "dims_m": (62.0, 36.0, 26.0),
        "open_ceiling": True,
        "pre_delay_ms": 6.5,
        "bloom_ms": 24.0,
        "wall_reflect": 0.62,
        "er_level": 0.52,
        "tail_level": 0.92,
        "er_lp_hz": 5800.0,
        "er_hp_hz": 80.0,
        "band_rt_mult": (1.10, 1.00, 0.68, 0.40),
        "band_gains": (0.96, 1.00, 0.74, 0.42),
        "band_coherence": (0.84, 0.30, 0.10, 0.04),
        "tilt_low_db": 0.5,
        "tilt_high_db": -1.8,
        "extra_echoes_ms": (
            (7.2, 0.52, 0.05, 7600.0),    # Immediate steel deck bounce
            (68.0, 0.36, 0.62, 4800.0),   # Starboard island superstructure
            (118.0, 0.24, 0.48, 3600.0),  # Secondary island mast scatter
            (182.0, 0.16, -0.35, 2900.0), # Distant bow/sea reflection
        ),
        "plate_modes_hz": (),
        "plate_mix": 0.0,
        "diffuse_stages": 3,
    },
    "mountain_valley": {
        "seed": 60689,
        "dims_m": (180.0, 125.0, 95.0),
        "open_ceiling": True,
        "pre_delay_ms": 68.0,
        "bloom_ms": 62.0,
        "wall_reflect": 0.64,
        "er_level": 0.54,
        "tail_level": 0.96,
        "er_lp_hz": 3800.0,
        "er_hp_hz": 55.0,
        "band_rt_mult": (1.15, 1.00, 0.56, 0.26),
        "band_gains": (1.12, 1.00, 0.62, 0.25),
        "band_coherence": (0.80, 0.26, 0.08, 0.03),
        "tilt_low_db": 1.8,
        "tilt_high_db": -5.5,
        "extra_echoes_ms": (
            (92.0, 0.46, -0.58, 4200.0),
            (178.0, 0.40, 0.62, 3300.0),
            (294.0, 0.33, -0.46, 2600.0),
            (436.0, 0.25, 0.40, 2000.0),
            (625.0, 0.18, -0.32, 1550.0),
            (850.0, 0.12, 0.26, 1200.0),
        ),
        "plate_modes_hz": (),
        "plate_mix": 0.0,
        "diffuse_stages": 4,
    },
    "celestial_hall": {
        "seed": 70753,
        "dims_m": (74.0, 52.0, 38.0),
        "open_ceiling": False,
        "pre_delay_ms": 42.0,
        "bloom_ms": 48.0,
        "wall_reflect": 0.80,
        "er_level": 0.44,
        "tail_level": 1.00,
        "er_lp_hz": 6200.0,
        "er_hp_hz": 60.0,
        "band_rt_mult": (1.18, 1.02, 0.72, 0.42),
        "band_gains": (1.10, 1.04, 0.80, 0.44),
        "band_coherence": (0.86, 0.28, 0.09, 0.04),
        "tilt_low_db": 1.5,
        "tilt_high_db": -1.2,
        "extra_echoes_ms": (
            (54.0, 0.34, -0.45, 5800.0),
            (96.0, 0.28, 0.50, 5000.0),
            (144.0, 0.22, -0.38, 4200.0),
            (196.0, 0.17, 0.32, 3600.0),
        ),
        "plate_modes_hz": (),
        "plate_mix": 0.0,
        "diffuse_stages": 4,
    },
    "underground_bunker": {
        "seed": 80831,
        "dims_m": (24.0, 10.0, 4.6),
        "open_ceiling": False,
        "pre_delay_ms": 16.0,
        "bloom_ms": 20.0,
        "wall_reflect": 0.78,
        "er_level": 0.54,
        "tail_level": 0.96,
        "er_lp_hz": 3600.0,
        "er_hp_hz": 55.0,
        "band_rt_mult": (1.28, 1.05, 0.64, 0.34),
        "band_gains": (1.26, 1.06, 0.64, 0.28),
        "band_coherence": (0.88, 0.34, 0.12, 0.06),
        "tilt_low_db": 3.2,
        "tilt_high_db": -4.8,
        "extra_echoes_ms": (
            (26.5, 0.44, -0.48, 3800.0),
            (47.0, 0.34, 0.52, 3100.0),
            (76.5, 0.24, -0.36, 2500.0),
            (118.0, 0.16, 0.30, 2000.0),
        ),
        "plate_modes_hz": (),
        "plate_mix": 0.0,
        "diffuse_stages": 3,
    },
}

# In-memory cache keyed by (venue_id, sr)
_IR_CACHE: dict[tuple[str, int], np.ndarray] = {}


# ---------------------------------------------------------------------------
# Pure Algebraic Second-Order Filter Primitives
# ---------------------------------------------------------------------------

def _clamp_freq(fc_hz: float, sr: int) -> float:
    half_sr = 0.5 * float(sr)
    return float(min(0.92 * half_sr, max(12.0, float(fc_hz))))


def _biquad_lowpass_sos(fc_hz: float, sr: int, q: float = 0.7071067811865476) -> np.ndarray:
    fc = _clamp_freq(fc_hz, sr)
    w0 = 2.0 * math.pi * fc / float(sr)
    c = math.cos(w0)
    s = math.sin(w0)
    alpha = s / (2.0 * max(0.15, float(q)))
    b0 = 0.5 * (1.0 - c)
    b1 = 1.0 - c
    b2 = 0.5 * (1.0 - c)
    a0 = 1.0 + alpha
    a1 = -2.0 * c
    a2 = 1.0 - alpha
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def _biquad_highpass_sos(fc_hz: float, sr: int, q: float = 0.7071067811865476) -> np.ndarray:
    fc = _clamp_freq(fc_hz, sr)
    w0 = 2.0 * math.pi * fc / float(sr)
    c = math.cos(w0)
    s = math.sin(w0)
    alpha = s / (2.0 * max(0.15, float(q)))
    b0 = 0.5 * (1.0 + c)
    b1 = -(1.0 + c)
    b2 = 0.5 * (1.0 + c)
    a0 = 1.0 + alpha
    a1 = -2.0 * c
    a2 = 1.0 - alpha
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def _biquad_bandpass_sos(fc_hz: float, sr: int, q: float = 1.0) -> np.ndarray:
    fc = _clamp_freq(fc_hz, sr)
    w0 = 2.0 * math.pi * fc / float(sr)
    c = math.cos(w0)
    s = math.sin(w0)
    alpha = s / (2.0 * max(0.15, float(q)))
    a0 = 1.0 + alpha
    return np.array(
        [[alpha / a0, 0.0, -alpha / a0, 1.0, -2.0 * c / a0, (1.0 - alpha) / a0]],
        dtype=np.float64,
    )


def _biquad_peak_sos(fc_hz: float, sr: int, q: float, gain_db: float) -> np.ndarray:
    if abs(gain_db) < 1e-4:
        return np.array([[1.0, 0.0, 0.0, 1.0, 0.0, 0.0]], dtype=np.float64)
    a_lin = 10.0 ** (float(gain_db) / 40.0)
    fc = _clamp_freq(fc_hz, sr)
    w0 = 2.0 * math.pi * fc / float(sr)
    c = math.cos(w0)
    s = math.sin(w0)
    alpha = s / (2.0 * max(0.2, float(q)))
    b0 = 1.0 + alpha * a_lin
    b1 = -2.0 * c
    b2 = 1.0 - alpha * a_lin
    a0 = 1.0 + alpha / a_lin
    a1 = -2.0 * c
    a2 = 1.0 - alpha / a_lin
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def _biquad_lowshelf_sos(fc_hz: float, sr: int, gain_db: float, slope: float = 0.85) -> np.ndarray:
    if abs(gain_db) < 1e-4:
        return np.array([[1.0, 0.0, 0.0, 1.0, 0.0, 0.0]], dtype=np.float64)
    a_lin = 10.0 ** (float(gain_db) / 40.0)
    fc = _clamp_freq(fc_hz, sr)
    w0 = 2.0 * math.pi * fc / float(sr)
    c = math.cos(w0)
    s = math.sin(w0)
    rad = max(1e-6, (a_lin + 1.0 / a_lin) * (1.0 / max(0.15, float(slope)) - 1.0) + 2.0)
    alpha = 0.5 * s * math.sqrt(rad)
    beta = 2.0 * math.sqrt(a_lin) * alpha
    b0 = a_lin * ((a_lin + 1.0) - (a_lin - 1.0) * c + beta)
    b1 = 2.0 * a_lin * ((a_lin - 1.0) - (a_lin + 1.0) * c)
    b2 = a_lin * ((a_lin + 1.0) - (a_lin - 1.0) * c - beta)
    a0 = (a_lin + 1.0) + (a_lin - 1.0) * c + beta
    a1 = -2.0 * ((a_lin - 1.0) + (a_lin + 1.0) * c)
    a2 = (a_lin + 1.0) + (a_lin - 1.0) * c - beta
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def _biquad_highshelf_sos(fc_hz: float, sr: int, gain_db: float, slope: float = 0.85) -> np.ndarray:
    if abs(gain_db) < 1e-4:
        return np.array([[1.0, 0.0, 0.0, 1.0, 0.0, 0.0]], dtype=np.float64)
    a_lin = 10.0 ** (float(gain_db) / 40.0)
    fc = _clamp_freq(fc_hz, sr)
    w0 = 2.0 * math.pi * fc / float(sr)
    c = math.cos(w0)
    s = math.sin(w0)
    rad = max(1e-6, (a_lin + 1.0 / a_lin) * (1.0 / max(0.15, float(slope)) - 1.0) + 2.0)
    alpha = 0.5 * s * math.sqrt(rad)
    beta = 2.0 * math.sqrt(a_lin) * alpha
    b0 = a_lin * ((a_lin + 1.0) + (a_lin - 1.0) * c + beta)
    b1 = -2.0 * a_lin * ((a_lin - 1.0) + (a_lin + 1.0) * c)
    b2 = a_lin * ((a_lin + 1.0) + (a_lin - 1.0) * c - beta)
    a0 = (a_lin + 1.0) - (a_lin - 1.0) * c + beta
    a1 = 2.0 * ((a_lin - 1.0) - (a_lin + 1.0) * c)
    a2 = (a_lin + 1.0) - (a_lin - 1.0) * c - beta
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def _flat_pole_qs(stages: int) -> list[float]:
    """Maximally-flat cascade Q values via uniform half-circle pole angles."""
    n = max(1, int(stages))
    order = 2 * n
    qs: list[float] = []
    for k in range(n):
        angle = math.pi * (2.0 * k + 1.0) / (2.0 * order)
        qs.append(1.0 / (2.0 * math.cos(angle)))
    return qs


def _cascaded_lowpass_sos(fc_hz: float, sr: int, stages: int = 2) -> np.ndarray:
    return np.vstack([_biquad_lowpass_sos(fc_hz, sr, q=q) for q in _flat_pole_qs(stages)])


def _cascaded_highpass_sos(fc_hz: float, sr: int, stages: int = 2) -> np.ndarray:
    return np.vstack([_biquad_highpass_sos(fc_hz, sr, q=q) for q in _flat_pole_qs(stages)])


def _allpass_chain_1d(x: np.ndarray, delays: tuple[int, ...], gain: float = 0.42) -> np.ndarray:
    """Short prime-length allpass dispersion chain to smear specular spikes."""
    y = x
    g = float(max(-0.72, min(0.72, gain)))
    for d in delays:
        d_int = max(2, int(d))
        b = np.zeros(d_int + 1, dtype=np.float64)
        a = np.zeros(d_int + 1, dtype=np.float64)
        b[0] = -g
        b[d_int] = 1.0
        a[0] = 1.0
        a[d_int] = -g
        y = signal.lfilter(b, a, y)
    return y


def _pan_equal_power(pan: float) -> tuple[float, float]:
    p = max(-1.0, min(1.0, float(pan)))
    ang = 0.25 * math.pi * (p + 1.0)
    return math.cos(ang), math.sin(ang)


def _soft_limit_stereo(x: np.ndarray, ceiling: float = 0.99, knee: float = 0.94) -> np.ndarray:
    """Transparent ceiling limiter that leaves signals below `knee` untouched."""
    peak = float(np.max(np.abs(x))) if x.size > 0 else 0.0
    if peak <= knee or peak <= 1e-12:
        return x
    headroom = max(1e-4, ceiling - knee)
    mag = np.abs(x)
    over = np.maximum(0.0, mag - knee)
    shaped = np.where(mag > knee, knee + headroom * np.tanh(over / headroom), mag)
    return np.sign(x) * shaped


def _ensure_stereo(audio: np.ndarray) -> tuple[np.ndarray, bool]:
    """Normalize input array to float64 shape (N, 2), returning (stereo, was_mono)."""
    arr = np.asarray(audio, dtype=np.float64)
    if arr.ndim == 1:
        return np.column_stack([arr, arr]), True
    if arr.ndim == 2 and arr.shape[1] == 2:
        return arr, False
    if arr.ndim == 2 and arr.shape[1] == 1:
        mono = arr[:, 0]
        return np.column_stack([mono, mono]), True
    raise ValueError(f"Expected 1D mono or 2D (N, 2) stereo array, got shape {arr.shape}")


# ---------------------------------------------------------------------------
# Physical Venue IR Generator
# ---------------------------------------------------------------------------

def _build_early_reflections(
    spec: dict[str, Any],
    ir_len: int,
    sr: int,
    rng: np.random.Generator,
) -> np.ndarray:
    """Synthesize physically staggered stereo geometric early reflections."""
    er = np.zeros((ir_len, 2), dtype=np.float64)
    lx, ly, lz = spec["dims_m"]
    open_ceiling = bool(spec["open_ceiling"])
    r_wall = float(spec["wall_reflect"])
    pre_s = float(spec["pre_delay_ms"]) * 1e-3

    # Asymmetric source & listener positions inside the enclosure to avoid
    # degenerate symmetry and metallic periodic comb spacing.
    src = np.array([0.37 * lx, 0.43 * ly, min(1.75, 0.48 * lz)], dtype=np.float64)
    ear_l = np.array([0.64 * lx, 0.56 * ly - 0.11, min(1.65, 0.46 * lz)], dtype=np.float64)
    ear_r = np.array([0.64 * lx, 0.56 * ly + 0.11, min(1.65, 0.46 * lz)], dtype=np.float64)
    mid_ear = 0.5 * (ear_l + ear_r)
    direct_dist = float(np.linalg.norm(mid_ear - src))

    # 1st- and 2nd-order mirror-boundary paths
    z_range = (0, -1) if open_ceiling else (-2, -1, 0, 1, 2)
    for nx in (-2, -1, 0, 1, 2):
        for ny in (-2, -1, 0, 1, 2):
            for nz in z_range:
                order = abs(nx) + abs(ny) + abs(nz)
                if order == 0 or order > 3:
                    continue
                # Mirror coordinate along each axis
                mx = (nx * lx + (src[0] if nx % 2 == 0 else (lx - src[0])))
                my = (ny * ly + (src[1] if ny % 2 == 0 else (ly - src[1])))
                mz = (nz * lz + (src[2] if nz % 2 == 0 else (lz - src[2])))
                img = np.array([mx, my, mz], dtype=np.float64)

                # Slight physical surface roughness jitter (eliminates periodic ringing)
                jitter_m = float(rng.uniform(-0.18, 0.18)) * min(1.0, 0.18 * min(lx, ly))
                d_l = max(0.3, float(np.linalg.norm(img - ear_l)) + jitter_m)
                d_r = max(0.3, float(np.linalg.norm(img - ear_r)) + jitter_m)
                d_mid = 0.5 * (d_l + d_r)

                t_l = pre_s + max(0.0, d_l - direct_dist) / SPEED_OF_SOUND_MPS
                t_r = pre_s + max(0.0, d_r - direct_dist) / SPEED_OF_SOUND_MPS

                # Geometric inverse-distance loss + surface reflection loss
                att = (r_wall ** order) * (max(1.0, direct_dist) / max(1.0, d_mid))
                # Azimuth-dependent subtle level bias (positive polarity preserved!)
                az_pan = float(np.clip((my - mid_ear[1]) / max(1.5, d_mid), -0.78, 0.78))
                gl, gr = _pan_equal_power(az_pan)

                idx_l = int(round(t_l * sr))
                idx_r = int(round(t_r * sr))
                if 1 <= idx_l < ir_len - 4:
                    er[idx_l, 0] += att * gl
                if 1 <= idx_r < ir_len - 4:
                    er[idx_r, 1] += att * gr

    # Venue-specific macroscopic obstacle/terrain/colonnade echoes
    for delay_ms, gain_ec, pan_ec, lp_ec_hz in spec["extra_echoes_ms"]:
        cluster = np.zeros((ir_len, 2), dtype=np.float64)
        gl, gr = _pan_equal_power(pan_ec)
        # 3-tap micro-cluster per macro echo so cliff/wall scatter sounds organic
        for sub_k, sub_g in ((0.0, 0.58), (2.7, 0.28), (6.3, 0.14)):
            itd_ms = 0.45 * pan_ec
            i_l = int(round((delay_ms + sub_k - 0.5 * itd_ms) * 1e-3 * sr))
            i_r = int(round((delay_ms + sub_k + 0.5 * itd_ms) * 1e-3 * sr))
            if 1 <= i_l < ir_len - 4:
                cluster[i_l, 0] += gain_ec * sub_g * gl
            if 1 <= i_r < ir_len - 4:
                cluster[i_r, 1] += gain_ec * sub_g * gr
        sos_ec = _biquad_lowpass_sos(lp_ec_hz, sr)
        er += signal.sosfilt(sos_ec, cluster, axis=0)

    # Wall material absorption filtering + short asymmetric allpass diffusion
    sos_er_lp = _cascaded_lowpass_sos(spec["er_lp_hz"], sr, stages=1)
    sos_er_hp = _biquad_highpass_sos(spec["er_hp_hz"], sr)
    er = signal.sosfilt(sos_er_lp, er, axis=0)
    er = signal.sosfilt(sos_er_hp, er, axis=0)

    # Mild short diffusion on early reflections only (keeps timing crisp, kills harsh clicks)
    scale = max(0.5, float(sr) / 48_000.0)
    base_l = (int(round(19 * scale)), int(round(43 * scale)), int(round(79 * scale)))
    base_r = (int(round(23 * scale)), int(round(47 * scale)), int(round(83 * scale)))
    er[:, 0] = _allpass_chain_1d(er[:, 0], base_l[:2], gain=0.34)
    er[:, 1] = _allpass_chain_1d(er[:, 1], base_r[:2], gain=0.34)

    # Normalize ER energy cleanly before mixing with tail
    er_energy = 0.5 * float(np.sum(er * er))
    if er_energy > 1e-12:
        er /= math.sqrt(er_energy)
    return er


def _build_diffuse_tail(
    venue_id: str,
    spec: dict[str, Any],
    rt60_s: float,
    ir_len: int,
    sr: int,
    rng: np.random.Generator,
) -> np.ndarray:
    """Synthesize 4-band frequency-dependent stereo diffuse scattering tail."""
    t = np.arange(ir_len, dtype=np.float64) / float(sr)
    pre_s = float(spec["pre_delay_ms"]) * 1e-3
    bloom_s = max(0.002, float(spec["bloom_ms"]) * 1e-3)
    t_eff = np.maximum(0.0, t - pre_s)
    onset = np.where(t >= pre_s, 1.0 - np.exp(-t_eff / bloom_s), 0.0)

    # Crossover edges separating Sub/Low, Low-Mid, High-Mid, Air/High
    f1, f2, f3 = 240.0, 1100.0, 4200.0
    sos_bands = (
        _cascaded_lowpass_sos(f1, sr, stages=2),
        np.vstack([_cascaded_highpass_sos(f1, sr, stages=2), _cascaded_lowpass_sos(f2, sr, stages=2)]),
        np.vstack([_cascaded_highpass_sos(f2, sr, stages=2), _cascaded_lowpass_sos(f3, sr, stages=2)]),
        _cascaded_highpass_sos(f3, sr, stages=2),
    )

    rt_mults = spec["band_rt_mult"]
    band_gains = spec["band_gains"]
    coherences = spec["band_coherence"]

    tail = np.zeros((ir_len, 2), dtype=np.float64)

    for b_idx in range(4):
        rt_b = max(0.04, rt60_s * float(rt_mults[b_idx]))
        env_b = onset * np.exp(-_LN_1000 * t_eff / rt_b)

        # Interaural coherence mixing:
        # L = c_w * n_common + d_w * n_left, R = c_w * n_common + d_w * n_right
        # Expected correlation = c_w^2 = rho_b (high in bass, wide in mid/high).
        rho = float(max(0.0, min(0.98, coherences[b_idx])))
        c_w = math.sqrt(rho)
        d_w = math.sqrt(max(0.0, 1.0 - rho))

        n_common = rng.standard_normal(ir_len)
        n_left = rng.standard_normal(ir_len)
        n_right = rng.standard_normal(ir_len)
        raw_l = c_w * n_common + d_w * n_left
        raw_r = c_w * n_common + d_w * n_right

        # Filter dense noise into this frequency band, then apply band-specific decay
        filt_l = signal.sosfilt(sos_bands[b_idx], raw_l)
        filt_r = signal.sosfilt(sos_bands[b_idx], raw_r)

        # Equalize filtered noise RMS so band_gains directly controls spectral balance
        rms_b = math.sqrt(0.5 * float(np.mean(filt_l * filt_l + filt_r * filt_r)) + 1e-18)
        gain_b = float(band_gains[b_idx]) / rms_b

        tail[:, 0] += gain_b * filt_l * env_b
        tail[:, 1] += gain_b * filt_r * env_b

    # Subtle structural hull plate resonances for armored steel enclosures
    plate_modes = spec["plate_modes_hz"]
    plate_mix = float(spec["plate_mix"])
    if plate_modes and plate_mix > 0.0:
        modes_buf = np.zeros((ir_len, 2), dtype=np.float64)
        exc_common = rng.standard_normal(ir_len)
        exc_l = 0.72 * exc_common + 0.69 * rng.standard_normal(ir_len)
        exc_r = 0.72 * exc_common + 0.69 * rng.standard_normal(ir_len)
        for m_idx, mode_hz in enumerate(plate_modes):
            mode_rt = max(0.08, rt60_s * (0.92 - 0.08 * m_idx))
            mode_env = onset * np.exp(-_LN_1000 * t_eff / mode_rt)
            sos_m = _biquad_bandpass_sos(mode_hz, sr, q=14.0 + 2.0 * m_idx)
            ml = signal.sosfilt(sos_m, exc_l) * mode_env
            mr = signal.sosfilt(sos_m, exc_r) * mode_env
            m_rms = math.sqrt(0.5 * float(np.mean(ml * ml + mr * mr)) + 1e-18)
            weight = 1.0 / (1.0 + 0.25 * m_idx)
            modes_buf[:, 0] += (weight / m_rms) * ml
            modes_buf[:, 1] += (weight / m_rms) * mr
        m_en = math.sqrt(0.5 * float(np.sum(modes_buf * modes_buf)) + 1e-18)
        t_en = math.sqrt(0.5 * float(np.sum(tail * tail)) + 1e-18)
        if m_en > 1e-12 and t_en > 1e-12:
            tail = (1.0 - plate_mix) * (tail / t_en) + plate_mix * (modes_buf / m_en)

    # Broad room tonal tilt shelves
    if abs(spec["tilt_low_db"]) > 1e-3:
        tail = signal.sosfilt(_biquad_lowshelf_sos(220.0, sr, spec["tilt_low_db"]), tail, axis=0)
    if abs(spec["tilt_high_db"]) > 1e-3:
        tail = signal.sosfilt(_biquad_highshelf_sos(3400.0, sr, spec["tilt_high_db"]), tail, axis=0)

    # Normalize tail energy cleanly
    tail_energy = 0.5 * float(np.sum(tail * tail))
    if tail_energy > 1e-12:
        tail /= math.sqrt(tail_energy)
    return tail


def generate_venue_ir(venue_id: str, sr: int = DEFAULT_SR) -> np.ndarray:
    """Generate (or fetch from memory cache) a normalized stereo venue IR of shape (N, 2).

    Features:
      - Physical geometric early reflections with natural L/R arrival staggering
      - 4-band frequency-dependent diffuse scattering tail (highs damp faster than lows)
      - Positive low-frequency L/R phase coherence with wide mid/high stereo envelopment
      - Unit per-channel energy normalization and smooth raised-cosine silent tail fade
    """
    if venue_id not in VENUES:
        raise ValueError(f"Unknown venue_id: {venue_id!r}. Valid venues: {list(VENUES)}")
    sr_int = int(sr)
    if sr_int < 8000:
        raise ValueError(f"Sample rate must be >= 8000 Hz, got {sr_int}")

    cache_key = (venue_id, sr_int)
    cached = _IR_CACHE.get(cache_key)
    if cached is not None:
        return cached.copy()

    meta = VENUES[venue_id]
    spec = _VENUE_SPECS[venue_id]
    rt60_s = float(meta["rt60_s"])
    pre_s = float(spec["pre_delay_ms"]) * 1e-3

    # Total IR length guarantees ~75-85 dB decay before silent tail fade
    ir_dur_s = max(0.32, min(6.2, rt60_s * 1.35 + pre_s + 0.14))
    ir_len = int(round(ir_dur_s * sr_int))

    rng = np.random.default_rng(int(spec["seed"]) + sr_int)
    er = _build_early_reflections(spec, ir_len, sr_int, rng)
    tail = _build_diffuse_tail(venue_id, spec, rt60_s, ir_len, sr_int, rng)

    ir = float(spec["er_level"]) * er + float(spec["tail_level"]) * tail

    # DC & subsonic guard
    ir = signal.sosfilt(_biquad_highpass_sos(18.0, sr_int), ir, axis=0)

    # Smooth raised-cosine fade-out on the final tail to guarantee exact silence at end
    fade_n = max(int(round(0.04 * sr_int)), min(int(round(0.28 * sr_int)), int(round(0.10 * ir_len))))
    fade_n = min(fade_n, ir_len // 2)
    if fade_n > 1:
        u = np.linspace(0.0, 1.0, fade_n, dtype=np.float64)
        fade = 0.5 * (1.0 + np.cos(math.pi * u))
        ir[-fade_n:, 0] *= fade
        ir[-fade_n:, 1] *= fade
    ir[-1, :] = 0.0

    # Balance slight stochastic L/R energy drift and normalize to unit per-channel energy
    e_l = float(np.sum(ir[:, 0] * ir[:, 0]))
    e_r = float(np.sum(ir[:, 1] * ir[:, 1]))
    if e_l > 1e-18 and e_r > 1e-18:
        ir[:, 0] /= math.sqrt(e_l)
        ir[:, 1] /= math.sqrt(e_r)

    if not np.all(np.isfinite(ir)):
        raise RuntimeError(f"Non-finite values generated in IR for venue {venue_id!r}")

    ir_store = ir.copy()
    ir_store.setflags(write=False)
    _IR_CACHE[cache_key] = ir_store
    return ir


# ---------------------------------------------------------------------------
# Convolution Reverb Processor
# ---------------------------------------------------------------------------

def apply_venue_reverb(
    stereo: np.ndarray,
    venue_id: str | None,
    wet_mix: float = 0.25,
    sr: int = DEFAULT_SR,
    keep_length: bool = True,
) -> np.ndarray:
    """Convolve a stereo audio buffer with a physical venue IR using overlap-add convolution.

    If `venue_id` is in ("none", "", None) or `wet_mix <= 0`, returns the input unchanged.
    """
    arr = np.asarray(stereo, dtype=np.float64)
    if venue_id in ("none", "", None) or float(wet_mix) <= 0.0:
        return arr.copy()

    st, was_mono = _ensure_stereo(arr)
    n_in = st.shape[0]
    if n_in == 0:
        return arr.copy()

    ir = generate_venue_ir(str(venue_id), sr=sr)
    n_ir = ir.shape[0]
    w = float(max(0.0, min(1.0, wet_mix)))

    # Natural stereo cross-feed into the acoustic space so hard-panned sources
    # still excite the opposite walls of the room.
    src_l = 0.82 * st[:, 0] + 0.18 * st[:, 1]
    src_r = 0.82 * st[:, 1] + 0.18 * st[:, 0]

    wet_l = signal.oaconvolve(src_l, ir[:, 0], mode="full")
    wet_r = signal.oaconvolve(src_r, ir[:, 1], mode="full")

    if keep_length:
        out_len = n_in
        wet = np.column_stack([wet_l[:out_len], wet_r[:out_len]])
        dry = st
    else:
        out_len = n_in + n_ir - 1
        wet = np.column_stack([wet_l[:out_len], wet_r[:out_len]])
        dry = np.zeros((out_len, 2), dtype=np.float64)
        dry[:n_in, :] = st

    # Equal-power dry/wet crossfade (w=0 -> 100% dry, w=1 -> 100% wet)
    dry_gain = math.cos(0.5 * math.pi * w)
    wet_gain = math.sin(0.5 * math.pi * w)
    out = dry_gain * dry + wet_gain * wet
    out = _soft_limit_stereo(out, ceiling=0.992, knee=0.95)

    if was_mono and arr.ndim == 1:
        return 0.5 * (out[:, 0] + out[:, 1])
    return out


# ---------------------------------------------------------------------------
# Physical Distance Attenuation & Obstacle Occlusion Processor
# ---------------------------------------------------------------------------

def _outdoor_scatter_ir(
    dur_s: float,
    rt60_s: float,
    pre_delay_s: float,
    lp_hz: float,
    echoes_ms: tuple[tuple[float, float, float], ...],
    sr: int,
    seed: int,
) -> np.ndarray:
    """Compact outdoor ground/valley scatter IR for mid/far distance fusion."""
    n = max(64, int(round(dur_s * sr)))
    t = np.arange(n, dtype=np.float64) / float(sr)
    rng = np.random.default_rng(seed + sr)
    t_eff = np.maximum(0.0, t - pre_delay_s)
    onset = np.where(t >= pre_delay_s, 1.0 - np.exp(-t_eff / max(0.008, 0.25 * pre_delay_s + 0.006)), 0.0)
    env = onset * np.exp(-_LN_1000 * t_eff / max(0.06, rt60_s))

    n_c = rng.standard_normal(n)
    n_l = 0.62 * n_c + 0.78 * rng.standard_normal(n)
    n_r = 0.62 * n_c + 0.78 * rng.standard_normal(n)
    ir = np.column_stack([n_l * env, n_r * env])

    for d_ms, g_ec, pan_ec in echoes_ms:
        gl, gr = _pan_equal_power(pan_ec)
        i_l = int(round((d_ms - 0.35 * pan_ec) * 1e-3 * sr))
        i_r = int(round((d_ms + 0.35 * pan_ec) * 1e-3 * sr))
        if 1 <= i_l < n - 2:
            ir[i_l, 0] += g_ec * gl
        if 1 <= i_r < n - 2:
            ir[i_r, 1] += g_ec * gr

    ir = signal.sosfilt(_cascaded_lowpass_sos(lp_hz, sr, stages=2), ir, axis=0)
    ir = signal.sosfilt(_biquad_highpass_sos(45.0, sr), ir, axis=0)

    fade_n = max(32, int(round(0.15 * n)))
    u = np.linspace(0.0, 1.0, fade_n, dtype=np.float64)
    fade = 0.5 * (1.0 + np.cos(math.pi * u))
    ir[-fade_n:, 0] *= fade
    ir[-fade_n:, 1] *= fade
    ir[-1, :] = 0.0

    for ch in range(2):
        en = float(np.sum(ir[:, ch] * ir[:, ch]))
        if en > 1e-18:
            ir[:, ch] /= math.sqrt(en)
    return ir


def apply_distance_profile(
    stereo: np.ndarray,
    distance_id: str | None,
    sr: int = DEFAULT_SR,
) -> np.ndarray:
    """Apply physical atmospheric distance attenuation or obstacle occlusion.

    Profiles:
      - `close`: full-bandwidth near-field direct sound
      - `mid_100m`: moderate atmospheric HF absorption + subtle early ground fusion
      - `far_500m`: strong atmospheric HF absorption + transient softening + valley wash
      - `occluded`: severe mid/high diffraction loss + wall-transmitted low-mid body
    """
    arr = np.asarray(stereo, dtype=np.float64)
    if distance_id in ("none", "", None):
        return arr.copy()
    if distance_id not in DISTANCES:
        raise ValueError(f"Unknown distance_id: {distance_id!r}. Valid distances: {list(DISTANCES)}")

    st, was_mono = _ensure_stereo(arr)
    n_in = st.shape[0]
    if n_in == 0:
        return arr.copy()

    sr_int = int(sr)

    if distance_id == "close":
        out = _soft_limit_stereo(st.copy(), ceiling=0.992, knee=0.95)
    elif distance_id == "mid_100m":
        # Moderate molecular air absorption (~100 m path)
        sos = np.vstack([
            _biquad_highshelf_sos(2800.0, sr_int, gain_db=-4.8, slope=0.75),
            _cascaded_lowpass_sos(7600.0, sr_int, stages=2),
        ])
        direct = signal.sosfilt(sos, st, axis=0)

        # Light early ground bounce & outdoor air blend
        ir_mid = _outdoor_scatter_ir(
            dur_s=0.36,
            rt60_s=0.26,
            pre_delay_s=0.009,
            lp_hz=3900.0,
            echoes_ms=((10.5, 0.42, -0.18), (19.0, 0.24, 0.22)),
            sr=sr_int,
            seed=9101,
        )
        wet_l = signal.oaconvolve(direct[:, 0], ir_mid[:, 0], mode="full")[:n_in]
        wet_r = signal.oaconvolve(direct[:, 1], ir_mid[:, 1], mode="full")[:n_in]
        wet = np.column_stack([wet_l, wet_r])
        out = 0.78 * (0.93 * direct + 0.16 * wet)
        out = _soft_limit_stereo(out, ceiling=0.99, knee=0.94)
    elif distance_id == "far_500m":
        # Heavy atmospheric high-frequency absorption (~500 m path)
        sos = np.vstack([
            _biquad_highshelf_sos(950.0, sr_int, gain_db=-8.5, slope=0.70),
            _cascaded_lowpass_sos(2350.0, sr_int, stages=2),
        ])
        direct = signal.sosfilt(sos, st, axis=0)

        # Subtle wavefront dispersion to soften razor-sharp near-field transients
        scale = max(0.5, float(sr_int) / 48_000.0)
        disp_l = (int(round(17 * scale)), int(round(37 * scale)), int(round(67 * scale)))
        disp_r = (int(round(19 * scale)), int(round(41 * scale)), int(round(71 * scale)))
        soft = np.column_stack([
            _allpass_chain_1d(direct[:, 0], disp_l, gain=0.44),
            _allpass_chain_1d(direct[:, 1], disp_r, gain=0.44),
        ])

        # Delayed rolling valley scatter tail
        ir_far = _outdoor_scatter_ir(
            dur_s=1.45,
            rt60_s=1.15,
            pre_delay_s=0.052,
            lp_hz=1550.0,
            echoes_ms=((68.0, 0.45, -0.45), (142.0, 0.36, 0.48), (245.0, 0.24, -0.32)),
            sr=sr_int,
            seed=9503,
        )
        wet_l = signal.oaconvolve(soft[:, 0], ir_far[:, 0], mode="full")[:n_in]
        wet_r = signal.oaconvolve(soft[:, 1], ir_far[:, 1], mode="full")[:n_in]
        wet = np.column_stack([wet_l, wet_r])
        out = 0.60 * (0.84 * soft + 0.34 * wet)
        out = _soft_limit_stereo(out, ceiling=0.99, knee=0.94)
    else:  # "occluded"
        # Heavy masonry/bunker wall diffraction cut + preserved low-mid mass transmission
        sos = np.vstack([
            _biquad_highshelf_sos(420.0, sr_int, gain_db=-14.5, slope=0.72),
            _cascaded_lowpass_sos(620.0, sr_int, stages=2),
            _biquad_peak_sos(135.0, sr_int, q=1.1, gain_db=3.2),
            _biquad_highpass_sos(28.0, sr_int),
        ])
        muffled = signal.sosfilt(sos, st, axis=0)

        # Slight enclosed behind-wall cavity coloration (monaural narrowing of obstructed sound)
        mono_m = 0.5 * (muffled[:, 0] + muffled[:, 1])
        narrowed = np.column_stack([
            0.78 * muffled[:, 0] + 0.22 * mono_m,
            0.78 * muffled[:, 1] + 0.22 * mono_m,
        ])
        ir_occ = _outdoor_scatter_ir(
            dur_s=0.24,
            rt60_s=0.16,
            pre_delay_s=0.005,
            lp_hz=480.0,
            echoes_ms=((8.0, 0.32, -0.12), (16.5, 0.20, 0.14)),
            sr=sr_int,
            seed=9907,
        )
        wet_l = signal.oaconvolve(narrowed[:, 0], ir_occ[:, 0], mode="full")[:n_in]
        wet_r = signal.oaconvolve(narrowed[:, 1], ir_occ[:, 1], mode="full")[:n_in]
        wet = np.column_stack([wet_l, wet_r])
        out = 0.66 * (0.92 * narrowed + 0.14 * wet)
        out = _soft_limit_stereo(out, ceiling=0.99, knee=0.94)

    if was_mono and arr.ndim == 1:
        return 0.5 * (out[:, 0] + out[:, 1])
    return out


# ---------------------------------------------------------------------------
# Audio I/O Helpers (WAV native + ffmpeg fallback for MP3/FLAC/OGG)
# ---------------------------------------------------------------------------

def _read_audio_file(path: Path) -> tuple[np.ndarray, int]:
    suffix = path.suffix.lower()
    if suffix == ".wav":
        sr, data = wavfile.read(str(path))
        return _pcm_to_float64(data), int(sr)

    with tempfile.TemporaryDirectory(prefix="ir_vault_in_") as tmpdir:
        tmp_wav = Path(tmpdir) / "decoded.wav"
        cmd = [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(path),
            "-f",
            "wav",
            "-acodec",
            "pcm_f32le",
            str(tmp_wav),
        ]
        subprocess.run(cmd, check=True)
        sr, data = wavfile.read(str(tmp_wav))
        return _pcm_to_float64(data), int(sr)


def _write_audio_file(path: Path, audio: np.ndarray, sr: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(np.asarray(audio, dtype=np.float64), -0.999, 0.999)
    suffix = path.suffix.lower()
    if suffix == ".wav":
        pcm16 = np.round(clipped * 32767.0).astype(np.int16)
        wavfile.write(str(path), int(sr), pcm16)
        return

    with tempfile.TemporaryDirectory(prefix="ir_vault_out_") as tmpdir:
        tmp_wav = Path(tmpdir) / "rendered.wav"
        wavfile.write(str(tmp_wav), int(sr), clipped.astype(np.float32))
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(tmp_wav)]
        if suffix == ".mp3":
            cmd += ["-codec:a", "libmp3lame", "-b:a", "320k"]
        cmd.append(str(path))
        subprocess.run(cmd, check=True)


def _pcm_to_float64(data: np.ndarray) -> np.ndarray:
    if np.issubdtype(data.dtype, np.floating):
        return np.asarray(data, dtype=np.float64)
    if data.dtype == np.uint8:
        return (data.astype(np.float64) - 128.0) / 128.0
    info = np.iinfo(data.dtype)
    scale = float(max(abs(info.min), abs(info.max)))
    return data.astype(np.float64) / scale


# ---------------------------------------------------------------------------
# Command-Line Interface
# ---------------------------------------------------------------------------

def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Procedural physical acoustic IR vault and distance/occlusion engine."
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List all available venues and distance profiles.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output --list catalog as machine-readable JSON.",
    )
    parser.add_argument("--input", type=Path, help="Input audio file path (.wav/.mp3/.flac).")
    parser.add_argument("--output", type=Path, help="Output audio file path (.wav/.mp3/.flac).")
    parser.add_argument(
        "--venue",
        type=str,
        default="none",
        help="Venue IR id (or 'none' to bypass reverb).",
    )
    parser.add_argument(
        "--wet",
        type=float,
        default=0.25,
        help="Reverb wet mix ratio in [0.0, 1.0] (default: 0.25).",
    )
    parser.add_argument(
        "--distance",
        type=str,
        default="close",
        help="Distance/occlusion profile id (default: close).",
    )
    parser.add_argument(
        "--full-tail",
        action="store_true",
        help="Keep full convolution tail length instead of truncating to input length.",
    )
    parser.add_argument(
        "--export-ir",
        type=Path,
        help="Export the generated stereo IR for --venue directly to a WAV file.",
    )
    parser.add_argument(
        "--sr",
        type=int,
        default=DEFAULT_SR,
        help=f"Sample rate for --export-ir (default: {DEFAULT_SR}).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_arg_parser()
    args = parser.parse_args(argv)

    if args.list:
        if args.json:
            print(json.dumps({"venues": VENUES, "distances": DISTANCES}, ensure_ascii=False, indent=2))
        else:
            print("=== VENUES (8) ===")
            for vid, v in VENUES.items():
                print(f"  {vid:<20} RT60={v['rt60_s']:4.2f}s  {v['label']} — {v['description']}")
            print("\n=== DISTANCES (4) ===")
            for did, d in DISTANCES.items():
                print(f"  {did:<20} {d['label']} — {d['description']}")
        return 0

    if args.export_ir is not None:
        if args.venue in ("none", "", None):
            parser.error("--export-ir requires a valid --venue id.")
        ir = generate_venue_ir(args.venue, sr=args.sr)
        peak = float(np.max(np.abs(ir))) + 1e-12
        _write_audio_file(args.export_ir, ir / max(1.0, peak / 0.92), args.sr)
        print(f"Exported IR '{args.venue}' ({ir.shape[0]} frames @ {args.sr} Hz) -> {args.export_ir}")
        return 0

    if args.input is None or args.output is None:
        parser.error("Provide --list, --export-ir, or both --input and --output.")

    audio, sr = _read_audio_file(args.input)
    processed = apply_venue_reverb(
        audio,
        venue_id=args.venue,
        wet_mix=args.wet,
        sr=sr,
        keep_length=not args.full_tail,
    )
    processed = apply_distance_profile(processed, distance_id=args.distance, sr=sr)
    _write_audio_file(args.output, processed, sr)
    print(
        f"Rendered {args.input} -> {args.output} "
        f"(venue={args.venue}, wet={args.wet:.2f}, distance={args.distance}, sr={sr})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
