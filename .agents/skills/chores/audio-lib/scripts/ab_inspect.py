#!/usr/bin/env python3
"""ab_inspect.py — Precision A/B audio zoom slicer, 50 ms frame energy delta
analyzer, anomalous energy-dip locator, and 3-panel ASCII diagnostic plotter.

Usage:
    python ab_inspect.py --a raw.mp3 --b fixed.mp3 --t0 17.0 --t1 21.0 \
        --out-dir /tmp/ab_test [--dip-thresh-db 3.0]

Outputs inside --out-dir:
    - a_zoom.mp3      : Sample-accurate [t0, t1] slice of A (320 kbps MP3)
    - b_zoom.mp3      : Sample-accurate [t0, t1] slice of B (320 kbps MP3)
    - ab_diag.png     : 3-panel English ASCII diagnostic figure:
                        (1) A log-frequency spectrogram
                        (2) B log-frequency spectrogram
                        (3) B - A 50 ms frame energy delta with red boxes on dips
    - ab_report.json  : Structured metrics, detected dip intervals, and frame table

Pure NumPy + Matplotlib + ffmpeg — zero person-named physics/math terms.
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np

SR_DEFAULT: int = 48_000
WINDOW_MS_DEFAULT: float = 50.0
DIP_THRESH_DB_DEFAULT: float = 3.0
NOISE_FLOOR_DB_DEFAULT: float = -65.0


def decode_audio_ffmpeg(path: Path, sr: int = SR_DEFAULT) -> np.ndarray:
    """Decode audio file to exact sr float64 stereo array (N, 2) via ffmpeg."""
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
    usable = (len(raw) // 16) * 16
    return np.frombuffer(raw[:usable], dtype=np.float64).reshape(-1, 2).copy()


def encode_mp3_320k(path: Path, stereo: np.ndarray, sr: int = SR_DEFAULT) -> None:
    """Encode float64 stereo audio (N, 2) to 320 kbps CBR MP3 via ffmpeg."""
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = np.clip(np.round(stereo * 32767.0), -32768, 32767).astype(np.int16)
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


def _raised_cosine_window(n: int) -> np.ndarray:
    """Symmetric raised-cosine taper window of length n."""
    if n <= 1:
        return np.ones(max(0, n), dtype=np.float64)
    idx = np.arange(n, dtype=np.float64)
    return 0.5 * (1.0 - np.cos(2.0 * math.pi * idx / float(n - 1)))


def _apply_edge_ramp(stereo: np.ndarray, ramp_s: float, sr: int) -> np.ndarray:
    """Apply short raised-cosine fade-in/out at boundaries to prevent click."""
    out = stereo.copy()
    n = out.shape[0]
    ramp_n = min(n // 8, max(1, int(round(ramp_s * sr))))
    if ramp_n > 1:
        u = np.linspace(0.0, 1.0, ramp_n, dtype=np.float64)
        fade_in = 0.5 * (1.0 - np.cos(math.pi * u))
        out[:ramp_n] *= fade_in[:, None]
        out[-ramp_n:] *= fade_in[::-1, None]
    return out


def slice_window(
    stereo: np.ndarray,
    t0: float,
    t1: float,
    sr: int,
) -> np.ndarray:
    """Extract sample-accurate [t0, t1] window, zero-padding if past EOF."""
    i0 = max(0, int(round(t0 * sr)))
    i1 = max(i0 + 1, int(round(t1 * sr)))
    target_len = i1 - i0
    out = np.zeros((target_len, 2), dtype=np.float64)
    if i0 < stereo.shape[0]:
        avail = min(target_len, stereo.shape[0] - i0)
        if avail > 0:
            out[:avail] = stereo[i0 : i0 + avail]
    return out


def compute_log_spectrogram(
    stereo: np.ndarray,
    sr: int,
    n_win: int = 2048,
    hop: int = 256,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Compute mono-sum short-time power spectrogram in dB using raised-cosine window."""
    mono = 0.5 * (stereo[:, 0] + stereo[:, 1])
    n = mono.shape[0]
    if n < n_win:
        mono = np.pad(mono, (0, n_win - n))
        n = mono.shape[0]

    win = _raised_cosine_window(n_win)
    win_norm = float(np.sum(win) * 0.5) + 1e-12
    starts = np.arange(0, n - n_win + 1, hop, dtype=np.int64)
    if starts.size == 0:
        starts = np.array([0], dtype=np.int64)

    frames = np.lib.stride_tricks.sliding_window_view(mono, n_win)[starts]
    windowed = frames * win[None, :]
    spec = np.fft.rfft(windowed, axis=1)
    mag = np.abs(spec) / win_norm
    db = 20.0 * np.log10(np.maximum(mag, 1e-7))

    freqs = np.fft.rfftfreq(n_win, d=1.0 / float(sr))
    times_rel = (starts + 0.5 * n_win) / float(sr)
    return times_rel, freqs, db.T


def analyze_frame_energy(
    seg_a: np.ndarray,
    seg_b: np.ndarray,
    t0: float,
    sr: int,
    window_ms: float = WINDOW_MS_DEFAULT,
    dip_thresh_db: float = DIP_THRESH_DB_DEFAULT,
    noise_floor_db: float = NOISE_FLOOR_DB_DEFAULT,
    align_gain: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], float]:
    """Compute per-window dBFS energy curves, B - A delta, and contiguous dip regions."""
    n = min(seg_a.shape[0], seg_b.shape[0])
    win_n = max(1, int(round(window_ms * 0.001 * sr)))
    n_frames = max(1, n // win_n)

    raw_rows: list[dict[str, Any]] = []
    for k in range(n_frames):
        s0 = k * win_n
        s1 = min(n, s0 + win_n)
        fa = seg_a[s0:s1]
        fb = seg_b[s0:s1]

        ea = float(np.mean(fa * fa))
        eb = float(np.mean(fb * fb))
        a_db = 10.0 * math.log10(max(ea, 1e-12))
        b_db = 10.0 * math.log10(max(eb, 1e-12))
        diff_db = b_db - a_db

        t_start = t0 + s0 / float(sr)
        t_end = t0 + s1 / float(sr)
        t_mid = 0.5 * (t_start + t_end)
        raw_rows.append(
            {
                "frame_index": k,
                "t_start_s": round(t_start, 4),
                "t_end_s": round(t_end, 4),
                "t_mid_s": round(t_mid, 4),
                "a_db": round(a_db, 3),
                "b_db": round(b_db, 3),
                "raw_diff_db": diff_db,
            }
        )

    active_diffs = [r["raw_diff_db"] for r in raw_rows if r["a_db"] > noise_floor_db]
    baseline_db = float(np.median(active_diffs)) if (align_gain and active_diffs) else 0.0

    frames: list[dict[str, Any]] = []
    dip_flags: list[bool] = []
    for r in raw_rows:
        eff_diff = r["raw_diff_db"] - baseline_db
        is_dip = (eff_diff <= -abs(dip_thresh_db)) and (r["a_db"] > noise_floor_db)
        dip_flags.append(is_dip)
        frames.append(
            {
                "frame_index": r["frame_index"],
                "t_start_s": r["t_start_s"],
                "t_end_s": r["t_end_s"],
                "t_mid_s": r["t_mid_s"],
                "a_db": r["a_db"],
                "b_db": r["b_db"],
                "diff_db": round(eff_diff, 3),
                "raw_diff_db": round(r["raw_diff_db"], 3),
                "is_dip": bool(is_dip),
            }
        )

    # Group contiguous dip frames into dip intervals
    dips: list[dict[str, Any]] = []
    idx = 0
    while idx < len(frames):
        if not dip_flags[idx]:
            idx += 1
            continue
        j = idx
        while j + 1 < len(frames) and dip_flags[j + 1]:
            j += 1
        chunk = frames[idx : j + 1]
        worst = min(chunk, key=lambda r: r["diff_db"])
        start_s = chunk[0]["t_start_s"]
        end_s = chunk[-1]["t_end_s"]
        dips.append(
            {
                "index": len(dips) + 1,
                "start_s": round(start_s, 4),
                "end_s": round(end_s, 4),
                "duration_s": round(end_s - start_s, 4),
                "peak_dip_time_s": round(worst["t_mid_s"], 4),
                "min_diff_db": round(worst["diff_db"], 3),
                "mean_diff_db": round(float(np.mean([r["diff_db"] for r in chunk])), 3),
                "a_mean_db": round(float(np.mean([r["a_db"] for r in chunk])), 3),
                "b_mean_db": round(float(np.mean([r["b_db"] for r in chunk])), 3),
                "frame_count": len(chunk),
            }
        )
        idx = j + 1

    return frames, dips, baseline_db


def _safe_ascii(text: str) -> str:
    """Keep strictly printable ASCII characters for plot labels."""
    return "".join(ch if 32 <= ord(ch) < 127 else "?" for ch in text)


def render_diagnostic_plot(
    out_png: Path,
    seg_a: np.ndarray,
    seg_b: np.ndarray,
    frames: list[dict[str, Any]],
    dips: list[dict[str, Any]],
    t0: float,
    t1: float,
    sr: int,
    window_ms: float,
    dip_thresh_db: float,
    label_a: str,
    label_b: str,
) -> None:
    """Render 3-panel English ASCII A/B diagnostic figure."""
    out_png.parent.mkdir(parents=True, exist_ok=True)

    times_rel_a, freqs, spec_a = compute_log_spectrogram(seg_a, sr=sr)
    times_rel_b, _, spec_b = compute_log_spectrogram(seg_b, sr=sr)
    times_a = t0 + times_rel_a
    times_b = t0 + times_rel_b

    # Restrict display to 40 Hz .. 18000 Hz (strictly positive for log axis)
    f_mask = (freqs >= 40.0) & (freqs <= min(18000.0, 0.48 * sr))
    f_disp = freqs[f_mask]
    sa_disp = spec_a[f_mask, :]
    sb_disp = spec_b[f_mask, :]

    vmax = float(np.percentile(np.concatenate([sa_disp.ravel(), sb_disp.ravel()]), 99.7))
    vmin = vmax - 78.0

    # X Dark palette
    bg_fig = "#0B0F17"
    bg_ax = "#111827"
    fg_text = "#E5E7EB"
    fg_muted = "#9CA3AF"
    grid_col = "#1F2937"
    cyan_line = "#38BDF8"
    warn_col = "#F97316"
    dip_red = "#EF4444"

    fig, axes = plt.subplots(
        3,
        1,
        figsize=(12.5, 9.2),
        dpi=140,
        sharex=True,
        gridspec_kw={"height_ratios": [1.05, 1.05, 1.1], "hspace": 0.24},
    )
    fig.patch.set_facecolor(bg_fig)

    la = _safe_ascii(label_a)
    lb = _safe_ascii(label_b)
    fig.suptitle(
        f"A/B Acoustic Inspection [{t0:.2f}s - {t1:.2f}s] | Dip Threshold: -{abs(dip_thresh_db):.1f} dB",
        color=fg_text,
        fontsize=12.5,
        fontweight="bold",
        y=0.975,
    )

    freq_ticks = [50, 100, 200, 500, 1000, 2000, 5000, 10000, 16000]
    freq_ticks = [ft for ft in freq_ticks if f_disp[0] <= ft <= f_disp[-1]]
    freq_labels = [f"{ft // 1000}k" if ft >= 1000 else str(ft) for ft in freq_ticks]

    # Panels 1 & 2: A and B log-frequency spectrograms
    specs_info = [
        (axes[0], times_a, sa_disp, f"Panel 1: {la} Log-Frequency Spectrogram (dB)"),
        (axes[1], times_b, sb_disp, f"Panel 2: {lb} Log-Frequency Spectrogram (dB)"),
    ]
    pcm_ref = None
    for ax, t_arr, s_mat, title in specs_info:
        ax.set_facecolor(bg_ax)
        pcm_ref = ax.pcolormesh(
            t_arr,
            f_disp,
            s_mat,
            shading="auto",
            cmap="magma",
            vmin=vmin,
            vmax=vmax,
        )
        ax.set_yscale("log")
        ax.set_ylim(f_disp[0], f_disp[-1])
        ax.set_yticks(freq_ticks)
        ax.set_yticklabels(freq_labels, color=fg_muted, fontsize=8.5)
        ax.set_ylabel("Freq (Hz)", color=fg_text, fontsize=9.5)
        ax.set_title(title, color=fg_text, fontsize=10.5, loc="left", pad=6)
        ax.tick_params(colors=fg_muted, labelsize=8.5)
        for spine in ax.spines.values():
            spine.set_color("#374151")
        # Subtle vertical markers aligning dip intervals across spectrograms
        for dip in dips:
            ax.axvline(dip["start_s"], color=dip_red, linestyle="--", linewidth=0.8, alpha=0.65)
            ax.axvline(dip["end_s"], color=dip_red, linestyle="--", linewidth=0.8, alpha=0.65)

    # Shared colorbar on the right of panels 1-2
    if pcm_ref is not None:
        cbar_ax = fig.add_axes([0.925, 0.405, 0.014, 0.505])
        cbar = fig.colorbar(pcm_ref, cax=cbar_ax)
        cbar.set_label("Level (dB)", color=fg_text, fontsize=9)
        cbar.ax.tick_params(colors=fg_muted, labelsize=8)
        cbar.outline.set_edgecolor("#374151")

    # Panel 3: B - A frame energy delta + red-boxed dip zones
    ax3 = axes[2]
    ax3.set_facecolor(bg_ax)
    t_mid = np.array([r["t_mid_s"] for r in frames], dtype=np.float64)
    diff_arr = np.array([r["diff_db"] for r in frames], dtype=np.float64)

    y_min = min(-abs(dip_thresh_db) - 4.0, float(np.min(diff_arr)) - 2.5)
    y_max = max(4.0, float(np.max(diff_arr)) + 2.5)
    y_min = max(-45.0, y_min)
    y_max = min(45.0, y_max)

    ax3.axhline(0.0, color="#6B7280", linestyle="-", linewidth=1.0, alpha=0.8, label="0 dB Parity")
    ax3.axhline(
        -abs(dip_thresh_db),
        color=warn_col,
        linestyle="--",
        linewidth=1.1,
        alpha=0.9,
        label=f"Dip Threshold (-{abs(dip_thresh_db):.1f} dB)",
    )
    ax3.plot(t_mid, diff_arr, color=cyan_line, linewidth=1.6, label="Energy Delta (B - A)")
    ax3.fill_between(
        t_mid,
        diff_arr,
        0.0,
        where=(diff_arr < 0.0),
        color="#0284C7",
        alpha=0.18,
        interpolate=True,
    )
    ax3.fill_between(
        t_mid,
        diff_arr,
        0.0,
        where=(diff_arr >= 0.0),
        color="#10B981",
        alpha=0.15,
        interpolate=True,
    )

    # Red bounding boxes around detected anomalous dip intervals
    box_height = (y_max - y_min) * 0.92
    box_y0 = y_min + (y_max - y_min) * 0.04
    for idx_d, dip in enumerate(dips):
        x0 = dip["start_s"]
        w = max(0.02, dip["end_s"] - dip["start_s"])
        rect = mpatches.Rectangle(
            (x0, box_y0),
            w,
            box_height,
            linewidth=1.6,
            edgecolor=dip_red,
            facecolor=dip_red,
            alpha=0.16,
            zorder=3,
        )
        ax3.add_patch(rect)
        rect_edge = mpatches.Rectangle(
            (x0, box_y0),
            w,
            box_height,
            linewidth=1.5,
            edgecolor=dip_red,
            facecolor="none",
            zorder=4,
        )
        ax3.add_patch(rect_edge)

        # Stagger label vertical placement to avoid text overlap
        y_label = y_max - (0.08 + 0.12 * (idx_d % 3)) * (y_max - y_min)
        ax3.text(
            0.5 * (dip["start_s"] + dip["end_s"]),
            y_label,
            f"D{dip['index']} ({dip['min_diff_db']:.1f} dB)",
            color="#FCA5A5",
            fontsize=8.0,
            fontweight="bold",
            ha="center",
            va="top",
            zorder=5,
            bbox={
                "boxstyle": "round,pad=0.18",
                "facecolor": "#1F0909",
                "edgecolor": dip_red,
                "alpha": 0.85,
                "linewidth": 0.8,
            },
        )

    ax3.set_xlim(t0, t1)
    ax3.set_ylim(y_min, y_max)
    ax3.grid(True, color=grid_col, linestyle=":", linewidth=0.8)
    ax3.set_xlabel("Time (s)", color=fg_text, fontsize=10)
    ax3.set_ylabel("B - A (dB)", color=fg_text, fontsize=9.5)
    ax3.set_title(
        f"Panel 3: Frame Energy Delta B - A ({window_ms:.0f} ms Window) | Detected Dips: {len(dips)}",
        color=fg_text,
        fontsize=10.5,
        loc="left",
        pad=6,
    )
    ax3.tick_params(colors=fg_muted, labelsize=8.5)
    for spine in ax3.spines.values():
        spine.set_color("#374151")

    leg = ax3.legend(
        loc="lower right",
        frameon=True,
        facecolor="#0F172A",
        edgecolor="#374151",
        fontsize=8.5,
    )
    for txt in leg.get_texts():
        txt.set_color(fg_text)

    fig.subplots_adjust(left=0.075, right=0.905, top=0.92, bottom=0.075)
    fig.savefig(str(out_png), dpi=140, facecolor=bg_fig)
    plt.close(fig)


def inspect_ab(
    path_a: Path,
    path_b: Path,
    t0: float,
    t1: float,
    out_dir: Path,
    dip_thresh_db: float = DIP_THRESH_DB_DEFAULT,
    window_ms: float = WINDOW_MS_DEFAULT,
    sr: int = SR_DEFAULT,
    label_a: str = "Track A",
    label_b: str = "Track B",
    align_gain: bool = False,
) -> dict[str, Any]:
    """Run full A/B zoom export, energy delta analysis, dip detection, and plot."""
    if t1 <= t0:
        raise ValueError(f"t1 ({t1}) must be greater than t0 ({t0}).")

    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)

    full_a = decode_audio_ffmpeg(Path(path_a), sr=sr)
    full_b = decode_audio_ffmpeg(Path(path_b), sr=sr)

    seg_a = slice_window(full_a, t0=t0, t1=t1, sr=sr)
    seg_b = slice_window(full_b, t0=t0, t1=t1, sr=sr)

    # 1. Export zoomed listening slices with 5 ms click-free edge ramp
    a_zoom_path = out_root / "a_zoom.mp3"
    b_zoom_path = out_root / "b_zoom.mp3"
    encode_mp3_320k(a_zoom_path, _apply_edge_ramp(seg_a, 0.005, sr), sr=sr)
    encode_mp3_320k(b_zoom_path, _apply_edge_ramp(seg_b, 0.005, sr), sr=sr)

    # 2. Compute 50 ms frame energy curves and detect anomalous dips
    frames, dips, baseline_db = analyze_frame_energy(
        seg_a=seg_a,
        seg_b=seg_b,
        t0=t0,
        sr=sr,
        window_ms=window_ms,
        dip_thresh_db=dip_thresh_db,
        noise_floor_db=NOISE_FLOOR_DB_DEFAULT,
        align_gain=align_gain,
    )

    # 3. Render 3-panel English ASCII diagnostic plot
    diag_png = out_root / "ab_diag.png"
    render_diagnostic_plot(
        out_png=diag_png,
        seg_a=seg_a,
        seg_b=seg_b,
        frames=frames,
        dips=dips,
        t0=t0,
        t1=t1,
        sr=sr,
        window_ms=window_ms,
        dip_thresh_db=dip_thresh_db,
        label_a=label_a,
        label_b=label_b,
    )

    # 4. Aggregate summary metrics and write ab_report.json
    a_rms_db = 20.0 * math.log10(float(np.sqrt(np.mean(seg_a * seg_a)) + 1e-12))
    b_rms_db = 20.0 * math.log10(float(np.sqrt(np.mean(seg_b * seg_b)) + 1e-12))
    a_peak_db = 20.0 * math.log10(float(np.max(np.abs(seg_a)) + 1e-12))
    b_peak_db = 20.0 * math.log10(float(np.max(np.abs(seg_b)) + 1e-12))
    diffs = np.array([r["diff_db"] for r in frames], dtype=np.float64)
    raw_diffs = np.array([r["raw_diff_db"] for r in frames], dtype=np.float64)
    median_raw_diff = float(np.median(raw_diffs))
    min_rel_dip = float(np.min(raw_diffs - median_raw_diff))
    total_dip_s = sum(d["duration_s"] for d in dips)
    span_s = max(1e-6, t1 - t0)

    report_path = out_root / "ab_report.json"
    report: dict[str, Any] = {
        "inputs": {
            "a_path": str(Path(path_a).resolve()),
            "b_path": str(Path(path_b).resolve()),
            "t0_s": round(float(t0), 4),
            "t1_s": round(float(t1), 4),
            "duration_s": round(span_s, 4),
            "sample_rate": int(sr),
            "window_ms": float(window_ms),
            "dip_thresh_db": float(abs(dip_thresh_db)),
            "noise_floor_db": float(NOISE_FLOOR_DB_DEFAULT),
            "align_gain": bool(align_gain),
            "baseline_offset_db": round(baseline_db, 3),
        },
        "outputs": {
            "a_zoom_mp3": str(a_zoom_path.resolve()),
            "b_zoom_mp3": str(b_zoom_path.resolve()),
            "diag_png": str(diag_png.resolve()),
            "report_json": str(report_path.resolve()),
        },
        "summary": {
            "a_rms_db": round(a_rms_db, 3),
            "b_rms_db": round(b_rms_db, 3),
            "a_peak_db": round(a_peak_db, 3),
            "b_peak_db": round(b_peak_db, 3),
            "mean_diff_db": round(float(np.mean(diffs)), 3),
            "median_raw_diff_db": round(median_raw_diff, 3),
            "min_diff_db": round(float(np.min(diffs)), 3),
            "max_diff_db": round(float(np.max(diffs)), 3),
            "min_relative_dip_db": round(min_rel_dip, 3),
            "dip_count": len(dips),
            "total_dip_duration_s": round(total_dip_s, 4),
            "dip_ratio": round(total_dip_s / span_s, 4),
        },
        "dips": dips,
        "frames": frames,
    }
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="A/B audio zoom slicer, 50 ms energy-dip locator, and 3-panel diagnostic plotter."
    )
    p.add_argument("--a", required=True, help="Reference audio A path.")
    p.add_argument("--b", required=True, help="Comparison audio B path.")
    p.add_argument("--t0", type=float, required=True, help="Start time in seconds.")
    p.add_argument("--t1", type=float, required=True, help="End time in seconds.")
    p.add_argument("--out-dir", required=True, help="Output directory for zoom slices, plot, and report.")
    p.add_argument(
        "--dip-thresh-db",
        type=float,
        default=DIP_THRESH_DB_DEFAULT,
        help="Minimum drop threshold in dB (B - A <= -thresh) to flag a dip (default: 3.0).",
    )
    p.add_argument(
        "--window-ms",
        type=float,
        default=WINDOW_MS_DEFAULT,
        help="Frame energy window size in milliseconds (default: 50.0).",
    )
    p.add_argument("--sr", type=int, default=SR_DEFAULT, help="Working sample rate in Hz (default: 48000).")
    p.add_argument("--label-a", default="Track A (Ref)", help="ASCII label for Track A in plot.")
    p.add_argument("--label-b", default="Track B (Test)", help="ASCII label for Track B in plot.")
    p.add_argument(
        "--align-gain",
        action="store_true",
        help="Subtract median(B - A) baseline offset before dip thresholding.",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    report = inspect_ab(
        path_a=Path(args.a),
        path_b=Path(args.b),
        t0=float(args.t0),
        t1=float(args.t1),
        out_dir=Path(args.out_dir),
        dip_thresh_db=float(args.dip_thresh_db),
        window_ms=float(args.window_ms),
        sr=int(args.sr),
        label_a=str(args.label_a),
        label_b=str(args.label_b),
        align_gain=bool(args.align_gain),
    )
    summary_out = {
        "summary": report["summary"],
        "dips": report["dips"],
        "outputs": report["outputs"],
    }
    print(json.dumps(summary_out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
