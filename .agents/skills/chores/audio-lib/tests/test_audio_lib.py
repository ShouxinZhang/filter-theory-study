#!/usr/bin/env python3
"""Unit tests for chores/audio-lib: schema validation, peak extraction,
DAG cycle/broken-ref detection, gallery scaffolding, frontend-style lint,
reusable DSP core, IR venue vault, 7-gate quality audit, manifest ingestion,
offline DAG composition rendering, A/B energy-dip inspection, and expressive
instrument / formant-preserving vocal recasting.
"""
from __future__ import annotations

import json
import math
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import wave
from http.server import ThreadingHTTPServer
from pathlib import Path

import numpy as np
from scipy.io import wavfile

SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_ROOT / "scripts"
FRONTEND_LINT = SKILL_ROOT.parent / "frontend-style" / "scripts" / "frontend_style.py"

sys.path.insert(0, str(SCRIPTS_DIR))
import ab_inspect  # noqa: E402
import audit_asset  # noqa: E402
import build_registry  # noqa: E402
import dsp_core  # noqa: E402
import ingest_manifest  # noqa: E402
import ir_vault  # noqa: E402
import music_alchemy  # noqa: E402
import render_composition  # noqa: E402
import scaffold_gallery  # noqa: E402
import serve_gallery  # noqa: E402


def _write_test_wav(path: Path, freq_hz: float = 440.0, dur_s: float = 0.25, sr: int = 16000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = int(dur_s * sr)
    frames = bytearray()
    for i in range(n):
        val = int(round(16000 * math.sin(2.0 * math.pi * freq_hz * i / sr)))
        frames.extend(struct.pack("<hh", val, val))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(frames))


def _make_item(
    root: Path,
    cat: str,
    slug: str,
    uses_items: list[str] | None = None,
    series: dict[str, str] | None = None,
) -> Path:
    item_dir = root / "items" / cat / slug
    _write_test_wav(item_dir / "master.wav")
    _write_test_wav(item_dir / "stems" / "s1.wav", freq_hz=220.0)
    (item_dir / "recipe").mkdir(parents=True, exist_ok=True)
    (item_dir / "recipe" / "gen.py").write_text("# recipe\n", encoding="utf-8")
    meta = {
        "schema": "audiolib.item/1.0",
        "id": f"{cat}/{slug}",
        "category": cat,
        "slug": slug,
        "title": f"Test {slug}",
        "license": "CC0-1.0",
        "origin": "unit-test",
        "tags": ["test"],
        "audio": {
            "master": "master.wav",
            "duration_s": 0.25,
            "sample_rate": 16000,
            "channels": 2,
            "loopable": False,
        },
        "musical": {"key": None, "bpm": None},
        "metrics": {"rms_db": -12.0, "peak_db": -3.0, "crest_db": 9.0, "lr_corr": 1.0},
        "stems": [{"id": "s1", "label": "Stem 1", "file": "stems/s1.wav", "gain": 1.0}],
        "recipe": {"kind": "python-dsp", "entrypoint": "recipe/gen.py", "files": ["recipe/gen.py"], "params": {}},
        "preview": {"peaks": "preview/peaks.json", "spectrogram": None},
        "composition": {"uses_banks": [], "uses_items": uses_items or []},
    }
    if series:
        meta["series"] = series
    (item_dir / "item.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return item_dir


def _band_energy_ratio(stereo: np.ndarray, sr: int, lo_band: tuple[float, float], hi_band: tuple[float, float]) -> float:
    mono = 0.5 * (stereo[:, 0] + stereo[:, 1])
    spec = np.abs(np.fft.rfft(mono)) ** 2
    freqs = np.fft.rfftfreq(len(mono), d=1.0 / float(sr))
    e_lo = float(np.sum(spec[(freqs >= lo_band[0]) & (freqs < lo_band[1])])) + 1e-18
    e_hi = float(np.sum(spec[(freqs >= hi_band[0]) & (freqs < hi_band[1])]))
    return e_hi / e_lo


def _build_clean_48k_asset(asset_dir: Path, dur_s: float = 1.2, sr: int = 48000) -> dict[str, np.ndarray]:
    """Create a 48 kHz stereo oneshot asset passing all 7 audit gates."""
    n = int(round(dur_s * sr))
    t = np.arange(n, dtype=np.float64) / float(sr)
    # Envelope reaches exact silence over the final 0.35 s so WAV tail RMS < -95 dBFS
    active_n = int(round((dur_s - 0.35) * sr))
    env = np.zeros(n, dtype=np.float64)
    u = np.arange(active_n, dtype=np.float64) / float(max(1, active_n - 1))
    env[:active_n] = np.sin(math.pi * u) ** 2

    rng = np.random.default_rng(77)
    s_body = np.column_stack([
        0.5 * np.sin(2.0 * math.pi * 240.0 * t) * env,
        0.5 * np.sin(2.0 * math.pi * 240.0 * t + 0.12) * env,
    ])
    s_air = np.column_stack([
        0.25 * dsp_core.biquad_bandpass(rng.standard_normal(n), 2400.0, q=1.2, sr=sr) * env,
        0.25 * dsp_core.biquad_bandpass(rng.standard_normal(n), 2400.0, q=1.2, sr=sr) * env,
    ])
    master, stems = dsp_core.transparent_mix_and_master(
        {"body": s_body, "air": s_air},
        rel_db={"body": 0.0, "air": -8.0},
        target_lufs=-16.0,
        target_peak_db=-1.5,
        loopable=False,
        sr=sr,
    )
    # Write float32 lossless WAV (zero 16-bit dither drift for direct WAV stem-sum gate) + 320k MP3
    asset_dir.mkdir(parents=True, exist_ok=True)
    wavfile.write(str(asset_dir / "master.wav"), sr, master.astype(np.float32))
    dsp_core.save_wav_and_mp3(master, None, asset_dir / "master.mp3", sr=sr, seed=11)
    (asset_dir / "stems").mkdir(parents=True, exist_ok=True)
    for sname, sbuf in stems.items():
        wavfile.write(str(asset_dir / "stems" / f"{sname}.wav"), sr, sbuf.astype(np.float32))
        dsp_core.save_wav_and_mp3(sbuf, None, asset_dir / "stems" / f"{sname}.mp3", sr=sr, seed=22)
    sum_err = float(np.max(np.abs(sum(stems.values()) - master)))
    (asset_dir / "metrics.json").write_text(
        json.dumps({"linear_sum_max_err": sum_err}, indent=2),
        encoding="utf-8",
    )
    (asset_dir / "recipe").mkdir(parents=True, exist_ok=True)
    (asset_dir / "recipe" / "synth.py").write_text(
        "# Clean procedural synthesis recipe using second-order biquad filters.\n",
        encoding="utf-8",
    )
    return stems


class AudioLibTests(unittest.TestCase):
    def test_sync_and_verify_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ser = {"id": "palace", "title": "风雪天帝宫", "subtitle": "巨构天阙"}
            _make_item(root, "sfx", "boom", series=ser)
            _make_item(root, "music", "piano", series=ser)
            (root / "compositions").mkdir(parents=True, exist_ok=True)
            (root / "compositions" / "mix1.json").write_text(
                json.dumps(
                    {
                        "schema": "audiolib.composition/1.0",
                        "id": "comp/mix1",
                        "title": "Mix 1",
                        "duration_s": 1.0,
                        "tracks": [
                            {"source_item": "music/piano", "stem": "s1", "offset_s": 0.0, "gain_db": 0.0},
                            {"source_item": "sfx/boom", "stem": None, "offset_s": 0.2, "gain_db": -6.0},
                        ],
                    }
                ),
                encoding="utf-8",
            )

            reg, errs = build_registry.scan_and_build(root, sync=True)
            self.assertEqual(errs, [])
            self.assertTrue((root / "registry.json").is_file())
            self.assertEqual(reg["counts"]["total_items"], 2)
            self.assertEqual(reg["counts"]["compositions"], 1)
            self.assertEqual(reg["counts"]["series"], 1)
            self.assertEqual(reg["series"][0]["count"], 2)

            # Reverse used_by populated
            by_id = {x["id"]: x for x in reg["items"]}
            self.assertIn("comp/mix1", by_id["music/piano"]["used_by"])
            self.assertEqual(len(by_id["sfx/boom"]["preview"]["peaks_inline"]), build_registry.PEAK_BINS)

            # Verify mode passes after sync
            _, errs2 = build_registry.scan_and_build(root, sync=False)
            self.assertEqual(errs2, [])

    def test_detects_dag_cycle_and_broken_stem_ref(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_item(root, "atoms", "a", uses_items=["atoms/b"])
            _make_item(root, "atoms", "b", uses_items=["atoms/a"])
            (root / "compositions").mkdir(parents=True, exist_ok=True)
            (root / "compositions" / "bad.json").write_text(
                json.dumps(
                    {
                        "schema": "audiolib.composition/1.0",
                        "id": "comp/bad",
                        "tracks": [{"source_item": "atoms/a", "stem": "nonexistent", "offset_s": 0.0}],
                    }
                ),
                encoding="utf-8",
            )
            _, errs = build_registry.scan_and_build(root, sync=True)
            joined = "\n".join(errs)
            self.assertIn("DAG cycle detected", joined)
            self.assertIn("missing stem 'nonexistent'", joined)

    def test_scaffold_passes_frontend_style_lint(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            web_dir = scaffold_gallery.scaffold_gallery(root, theme="x-dark", overwrite=True)
            self.assertTrue((web_dir / "index.html").is_file())
            self.assertTrue((web_dir / "styles" / "tokens.css").is_file())
            proc = subprocess.run(
                [sys.executable, str(FRONTEND_LINT), "lint", str(web_dir), "--check-js"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, msg=f"frontend-style lint failed:\n{proc.stdout}\n{proc.stderr}")

    def test_dsp_core_lufs_true_peak_and_round_robin(self) -> None:
        sr = dsp_core.SR
        n = sr  # 1.0 s
        t = np.arange(n, dtype=np.float64) / float(sr)

        # 1. K-weighted LUFS metering: silence floor & linearity
        self.assertEqual(dsp_core.measure_lufs(np.zeros((n, 2)), sr=sr), -70.0)
        amp_ref = dsp_core.db_to_lin(-20.0)
        sine_ref = np.column_stack([amp_ref * np.sin(2.0 * math.pi * 1000.0 * t)] * 2)
        lufs_ref = dsp_core.measure_lufs(sine_ref, sr=sr)
        self.assertGreater(lufs_ref, -21.5)
        self.assertLess(lufs_ref, -19.0)
        lufs_plus6 = dsp_core.measure_lufs(sine_ref * dsp_core.db_to_lin(6.0), sr=sr)
        self.assertAlmostEqual(lufs_plus6 - lufs_ref, 6.0, delta=0.15)

        # 2. 4x oversampled true-peak catches inter-sample peaks above sample peak
        # Quarter-sample-rate cosine shifted by pi/4 has sample peaks at 0.9 * cos(pi/4) ~= 0.636
        # while the continuous wave peaks at 0.90 between samples (+3.01 dB higher).
        isp_mono = 0.90 * np.cos(0.5 * math.pi * np.arange(4096, dtype=np.float64) + 0.25 * math.pi)
        isp_st = dsp_core.to_stereo(isp_mono)
        spk = dsp_core.peak_db(isp_st)
        tpk = dsp_core.measure_true_peak_db(isp_st, sr=sr, oversample=4)
        self.assertGreater(tpk - spk, 2.0)
        self.assertGreater(tpk, -1.3)

        # 3. Second-order biquad filters (zero-phase lowpass & highpass)
        low_tone = np.sin(2.0 * math.pi * 180.0 * t)
        high_tone = np.sin(2.0 * math.pi * 6500.0 * t)
        lp_low = dsp_core.biquad_lowpass(low_tone, fc_hz=900.0, sr=sr, zero_phase=True)
        lp_high = dsp_core.biquad_lowpass(high_tone, fc_hz=900.0, sr=sr, zero_phase=True)
        self.assertGreater(dsp_core.rms_db(lp_low) - dsp_core.rms_db(lp_high), 25.0)

        hp_low = dsp_core.biquad_highpass(low_tone, fc_hz=1200.0, sr=sr, zero_phase=True)
        hp_high = dsp_core.biquad_highpass(high_tone, fc_hz=1200.0, sr=sr, zero_phase=True)
        self.assertGreater(dsp_core.rms_db(hp_high) - dsp_core.rms_db(hp_low), 25.0)

        # 4. Transparent linear-sum mastering: sum(stems) == master < 1e-12 & zero clipping
        rng = np.random.default_rng(123)
        raw_stems = {
            "sub": np.column_stack([0.8 * np.sin(2.0 * math.pi * 60.0 * t)] * 2),
            "mid": np.column_stack([0.6 * np.sin(2.0 * math.pi * 440.0 * t), 0.6 * np.sin(2.0 * math.pi * 442.0 * t)]),
            "air": dsp_core.biquad_bandpass(rng.standard_normal((n, 2)), fc_hz=3200.0, q=1.5, sr=sr),
        }
        master, stems = dsp_core.transparent_mix_and_master(
            raw_stems,
            rel_db={"sub": 0.0, "mid": -2.0, "air": -10.0},
            target_lufs=-14.0,
            target_peak_db=-1.0,
            loopable=True,
            align_seam=True,
            sr=sr,
        )
        rebuilt = sum(stems.values())
        self.assertLess(float(np.max(np.abs(master - rebuilt))), 1e-12)
        self.assertEqual(int(np.sum(np.abs(master) >= 0.999)), 0)
        self.assertAlmostEqual(dsp_core.measure_lufs(master, sr=sr), -14.0, delta=1.5)

        # 5. Round-Robin multi-variant generator
        def _synth(seed: int, pitch_ratio: float, jitter_ms: float) -> dict[str, np.ndarray]:
            local_rng = np.random.default_rng(seed)
            n_short = int(0.15 * sr)
            ts = np.arange(n_short, dtype=np.float64) / float(sr)
            env = np.exp(-ts / 0.03)
            sig = np.sin(2.0 * math.pi * (320.0 * pitch_ratio) * ts) * env
            sig += 0.12 * local_rng.standard_normal(n_short) * env
            shift = int(round(max(0.0, jitter_ms) * 1e-3 * sr))
            sig = np.roll(sig, shift)
            return {"hit": dsp_core.to_stereo(sig)}

        variants = dsp_core.generate_round_robin_variants(
            _synth,
            n=4,
            base_seed=2026,
            pitch_range=0.018,
            timing_jitter_ms=6.0,
            tilt_db_range=1.2,
            sr=sr,
        )
        self.assertEqual(len(variants), 4)
        self.assertEqual(len({v["seed"] for v in variants}), 4)
        for v in variants:
            self.assertLessEqual(abs(v["pitch_ratio"] - 1.0), 0.0181)
            self.assertLessEqual(abs(v["timing_jitter_ms"]), 6.01)
            self.assertLessEqual(abs(v["tilt_db"]), 1.21)
        # Pairwise distinct waveforms
        diff_01 = float(np.max(np.abs(variants[0]["stems"]["hit"] - variants[1]["stems"]["hit"])))
        self.assertGreater(diff_01, 1e-3)

    def test_ir_vault_venues_and_distance_profiles(self) -> None:
        sr = ir_vault.DEFAULT_SR
        self.assertEqual(len(ir_vault.VENUES), 8)
        self.assertEqual(len(ir_vault.DISTANCES), 4)

        # Verify unit per-channel energy normalization and silent tail for all 8 venues
        for vid in ir_vault.VENUES:
            ir = ir_vault.generate_venue_ir(vid, sr=sr)
            self.assertEqual(ir.ndim, 2)
            self.assertEqual(ir.shape[1], 2)
            self.assertTrue(np.all(np.isfinite(ir)))
            energy_l = float(np.sum(ir[:, 0] ** 2))
            energy_r = float(np.sum(ir[:, 1] ** 2))
            self.assertAlmostEqual(energy_l, 1.0, delta=1e-3, msg=f"{vid} L energy={energy_l}")
            self.assertAlmostEqual(energy_r, 1.0, delta=1e-3, msg=f"{vid} R energy={energy_r}")
            self.assertLess(float(np.max(np.abs(ir[-1]))), 1e-6, msg=f"{vid} tail not silent")

        # Verify reverb application preserves length when requested and extends when keep_length=False
        rng = np.random.default_rng(42)
        burst = np.zeros((sr // 2, 2), dtype=np.float64)
        burst[: sr // 10] = 0.25 * rng.standard_normal((sr // 10, 2))
        wet_same = ir_vault.apply_venue_reverb(burst, "celestial_hall", wet_mix=0.35, sr=sr, keep_length=True)
        wet_full = ir_vault.apply_venue_reverb(burst, "celestial_hall", wet_mix=0.35, sr=sr, keep_length=False)
        self.assertEqual(wet_same.shape, burst.shape)
        self.assertGreater(wet_full.shape[0], burst.shape[0])
        # Tail region after dry burst should now carry diffuse energy
        self.assertGreater(float(np.sqrt(np.mean(wet_same[sr // 4 :] ** 2))), 1e-4)

        # Verify 4 distance profiles exhibit progressive high-frequency roll-off
        noise = 0.2 * rng.standard_normal((sr, 2))
        ratios: dict[str, float] = {}
        for did in ("close", "mid_100m", "far_500m", "occluded"):
            proc = ir_vault.apply_distance_profile(noise, did, sr=sr)
            self.assertEqual(proc.shape, noise.shape)
            self.assertTrue(np.all(np.isfinite(proc)))
            ratios[did] = _band_energy_ratio(proc, sr=sr, lo_band=(100.0, 900.0), hi_band=(4000.0, 16000.0))

        self.assertGreater(ratios["close"], ratios["mid_100m"])
        self.assertGreater(ratios["mid_100m"], ratios["far_500m"])
        self.assertGreater(ratios["close"], ratios["occluded"] * 4.0)

    def test_audit_asset_and_ingest_manifest_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            clean_src = root / "staging" / "clean_sfx"
            _build_clean_48k_asset(clean_src)

            # 1. Positive 7-gate audit
            rep_ok = audit_asset.audit_directory(clean_src, loopable=False)
            self.assertEqual(len(rep_ok["checks"]), 7)
            self.assertTrue(
                rep_ok["passed"],
                msg="Clean asset failed audit: "
                + json.dumps([c for c in rep_ok["checks"] if c["status"] != "PASS"], ensure_ascii=False),
            )

            # 2. Negative cases: clipping, wrong sample rate, broken linear stem sum, forbidden term
            bad_dir = root / "staging" / "bad_sfx"
            _build_clean_48k_asset(bad_dir)
            # Overwrite master.wav with clipped 22050 Hz signal (breaks Gate 1, Gate 2, Gate 3)
            sr_bad = 22050
            n_bad = sr_bad
            clipped = np.full((n_bad, 2), 1.0, dtype=np.float64)
            dsp_core.save_wav_and_mp3(clipped, bad_dir / "master.wav", bad_dir / "master.mp3", sr=sr_bad)
            # Inject a dynamically decoded person-named term into recipe to trigger Gate 7
            forbidden_word = bytes.fromhex("666f7572696572").decode("utf-8")
            (bad_dir / "recipe" / "bad_term.py").write_text(
                f"# Uses forbidden {forbidden_word} transform label\n",
                encoding="utf-8",
            )
            rep_bad = audit_asset.audit_directory(bad_dir, loopable=False)
            self.assertFalse(rep_bad["passed"])
            status_by_id = {c["id"]: c["status"] for c in rep_bad["checks"]}
            self.assertEqual(status_by_id["1_spec"], "FAIL")
            self.assertEqual(status_by_id["2_clipping_true_peak"], "FAIL")
            self.assertEqual(status_by_id["3_linear_sum"], "FAIL")
            self.assertEqual(status_by_id["7_terminology"], "FAIL")

            # 3. Declarative ingest_manifest roundtrip + registry sync & verify
            vault = root / "vault"
            manifest_path = root / "staging" / "manifest.json"
            manifest_payload = {
                "series": {"id": "unit-demo", "title": "自动化验证合集", "subtitle": "7 项体检闭环"},
                "items": [
                    {
                        "category": "sfx",
                        "slug": "clean-impact",
                        "title": "洁净冲击测试音",
                        "subtitle": "双轨透明相加示例",
                        "src_dir": str(clean_src),
                        "loopable": False,
                        "tags": ["test", "impact"],
                        "stems": [
                            {"id": "body", "label": "主体低中频", "role": "body"},
                            {"id": "air", "label": "高频空气", "role": "air"},
                        ],
                        "description": "自动化测试条目。",
                    }
                ],
                "compositions": [
                    {
                        "slug": "impact-scene",
                        "title": "冲击合成场景",
                        "duration_s": 1.5,
                        "tracks": [
                            {"source_item": "sfx/clean-impact", "stem": None, "offset_s": 0.1, "gain_db": 0.0}
                        ],
                    }
                ],
            }
            manifest_path.write_text(json.dumps(manifest_payload, ensure_ascii=False, indent=2), encoding="utf-8")

            res = ingest_manifest.ingest_manifest(manifest_path, assets_dir=vault, skip_audit=False, sync_registry=True)
            self.assertEqual(len(res["items_installed"]), 1)
            self.assertEqual(res["compositions_written"], ["comp/impact-scene"])
            self.assertTrue((vault / "registry.json").is_file())

            item_json = json.loads((vault / "items" / "sfx" / "clean-impact" / "item.json").read_text(encoding="utf-8"))
            self.assertIn("lufs", item_json["metrics"])
            self.assertIn("true_peak_db", item_json["metrics"])

            reg, errs = build_registry.scan_and_build(vault, sync=False)
            self.assertEqual(errs, [])
            self.assertEqual(reg["counts"]["total_items"], 1)
            self.assertEqual(reg["counts"]["compositions"], 1)

    def test_render_composition_and_ab_inspect(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            vault = root / "vault"
            sr = 48000

            # Build two clean 48 kHz items in vault
            _build_clean_48k_asset(vault / "items" / "music" / "bed", dur_s=1.6, sr=sr)
            _build_clean_48k_asset(vault / "items" / "sfx" / "hit", dur_s=1.0, sr=sr)

            comp = {
                "schema": "audiolib.composition/1.0",
                "id": "comp/test-render",
                "title": "Test Spatial Render",
                "duration_s": 2.0,
                "tracks": [
                    {"source_item": "music/bed", "stem": None, "offset_s": 0.0, "gain_db": 0.0, "loop": True},
                    {"source_item": "sfx/hit", "stem": "body", "offset_s": 0.4, "gain_db": -3.0, "loop": False},
                ],
                "mastering": {
                    "venue_ir": "celestial_hall",
                    "reverb_mix": 0.25,
                    "distance": "mid_100m",
                    "aesthetic": "epic",
                    "target_lufs": -14.0,
                },
            }
            out_wav = root / "out" / "mix.wav"
            out_mp3 = root / "out" / "mix.mp3"
            summary = render_composition.render_composition_dict(
                comp,
                assets_dir=vault,
                out_wav=out_wav,
                out_mp3=out_mp3,
                sr=sr,
            )
            self.assertTrue(out_wav.is_file())
            self.assertTrue(out_mp3.is_file())
            self.assertEqual(summary["clipped_samples"], 0)
            self.assertLessEqual(summary["true_peak_db"], -0.1)
            self.assertAlmostEqual(summary["lufs"], -14.0, delta=2.0)
            self.assertEqual(summary["mastering"]["venue_engine"], "ir_vault")
            self.assertEqual(summary["mastering"]["distance_engine"], "ir_vault")

            # Verify aesthetic presets differentiate spectral balance (ethereal brighter than darker)
            rng = np.random.default_rng(99)
            wide_noise = 0.2 * rng.standard_normal((sr // 2, 2))
            dark_sig = render_composition.apply_aesthetic_preset(wide_noise, "darker", sr=sr)
            airy_sig = render_composition.apply_aesthetic_preset(wide_noise, "ethereal", sr=sr)
            dark_ratio = _band_energy_ratio(dark_sig, sr=sr, lo_band=(60.0, 400.0), hi_band=(4000.0, 14000.0))
            airy_ratio = _band_energy_ratio(airy_sig, sr=sr, lo_band=(60.0, 400.0), hi_band=(4000.0, 14000.0))
            self.assertGreater(airy_ratio, dark_ratio * 2.0)

            # Verify ab_inspect detects a deliberate -12 dB dip in [1.0, 1.4] s
            dur_ab = 2.4
            n_ab = int(dur_ab * sr)
            t = np.arange(n_ab, dtype=np.float64) / float(sr)
            tone_a = np.column_stack([
                0.28 * np.sin(2.0 * math.pi * 330.0 * t) + 0.12 * np.sin(2.0 * math.pi * 990.0 * t),
                0.28 * np.sin(2.0 * math.pi * 330.0 * t + 0.2) + 0.12 * np.sin(2.0 * math.pi * 990.0 * t),
            ])
            tone_b = tone_a.copy()
            s_dip0 = int(1.0 * sr)
            s_dip1 = int(1.4 * sr)
            tone_b[s_dip0:s_dip1] *= dsp_core.db_to_lin(-12.0)

            a_wav = root / "ab" / "a.wav"
            b_wav = root / "ab" / "b.wav"
            dsp_core.save_wav_and_mp3(tone_a, a_wav, None, sr=sr)
            dsp_core.save_wav_and_mp3(tone_b, b_wav, None, sr=sr)

            ab_out = root / "ab" / "report"
            ab_rep = ab_inspect.inspect_ab(
                path_a=a_wav,
                path_b=b_wav,
                t0=0.2,
                t1=2.2,
                out_dir=ab_out,
                dip_thresh_db=3.0,
                window_ms=50.0,
                sr=sr,
            )
            self.assertTrue((ab_out / "a_zoom.mp3").is_file())
            self.assertTrue((ab_out / "b_zoom.mp3").is_file())
            self.assertTrue((ab_out / "ab_diag.png").is_file())
            self.assertTrue((ab_out / "ab_report.json").is_file())
            self.assertGreaterEqual(ab_rep["summary"]["dip_count"], 1)
            dip0 = ab_rep["dips"][0]
            self.assertLessEqual(dip0["start_s"], 1.1)
            self.assertGreaterEqual(dip0["end_s"], 1.3)
            self.assertLessEqual(dip0["min_diff_db"], -9.0)

    def test_music_alchemy_instruments_and_vocal_recast(self) -> None:
        sr = music_alchemy.DEFAULT_SR
        dur_s = 1.2
        expected_n = int(round(dur_s * sr))

        # 1. Verify all 4 expressive physical-acoustic instruments
        cello = music_alchemy.render_bowed_cello(
            [{"note": "D3", "start_s": 0.05, "dur_s": 0.9, "vel": 0.85}],
            dur_s=dur_s,
            sr=sr,
        )
        brass = music_alchemy.render_epic_brass_horn(
            [{"note": "A3", "start_s": 0.05, "dur_s": 0.9, "vel": 0.88}],
            dur_s=dur_s,
            sr=sr,
        )
        xiao = music_alchemy.render_ancient_xiao(
            [{"note": "E5", "start_s": 0.05, "dur_s": 0.9, "vel": 0.82}],
            dur_s=dur_s,
            sr=sr,
        )
        taiko = music_alchemy.render_war_taiko_pattern(
            [
                {"time_s": 0.05, "vel": 0.95, "size": "large", "pan": -0.2},
                {"time_s": 0.55, "vel": 0.78, "size": "rim", "pan": 0.25},
            ],
            dur_s=dur_s,
            sr=sr,
        )
        for label, buf in (("cello", cello), ("brass", brass), ("xiao", xiao), ("taiko", taiko)):
            self.assertEqual(buf.shape, (expected_n, 2), msg=f"{label} unexpected shape")
            self.assertTrue(np.all(np.isfinite(buf)), msg=f"{label} contains non-finite values")
            self.assertGreater(dsp_core.rms_db(buf), -45.0, msg=f"{label} output too quiet")

        # 2. Verify formant-preserving parametric vocal transposition & 3-part choir recasting
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            v_dur = 1.4
            vn = int(round(v_dur * sr))
            tv = np.arange(vn, dtype=np.float64) / float(sr)
            # Synthesize a singing vowel with pitch vibrato around 240 Hz and fixed tract formants
            f0 = 240.0 + 18.0 * np.sin(2.0 * math.pi * 0.6 * tv) + 3.0 * np.sin(2.0 * math.pi * 5.2 * tv)
            phase = 2.0 * math.pi * np.cumsum(f0) / float(sr)
            glottal = np.zeros(vn, dtype=np.float64)
            for k in range(1, 14):
                glottal += (1.0 / (k ** 1.05)) * np.sin(k * phase)
            # Apply fixed vowel formant resonators (720 / 1280 / 2650 Hz)
            f1 = dsp_core.biquad_bandpass(glottal, fc_hz=720.0, q=5.5, sr=sr)
            f2 = dsp_core.biquad_bandpass(glottal, fc_hz=1280.0, q=6.5, sr=sr)
            f3 = dsp_core.biquad_bandpass(glottal, fc_hz=2650.0, q=7.0, sr=sr)
            vowel = (0.55 * f1 + 0.35 * f2 + 0.18 * f3)
            vowel = dsp_core.raised_cosine_fade(vowel, fade_in_s=0.06, fade_out_s=0.12, sr=sr)
            vowel /= float(np.max(np.abs(vowel)) + 1e-12) * 1.4
            in_wav = root / "vocal_in.wav"
            dsp_core.save_wav_and_mp3(dsp_core.to_stereo(vowel), in_wav, None, sr=sr)

            out_dir = root / "recast_out"
            res = music_alchemy.recast_vocal_harmony(
                input_audio_path=in_wav,
                out_dir=out_dir,
                transpose_semitones=2.0,
                harmony_intervals=(0.0, -5.0, 7.0),
                reverb_mix=0.25,
                sr=sr,
                export_files=True,
            )
            expected_stems = {
                "lead_vocal_recast",
                "harmony_choir_parts",
                "velvet_breath_layer",
                "sanctum_reverb_tail",
            }
            self.assertEqual(set(res["stems"].keys()), expected_stems)
            self.assertLess(res["linear_sum_max_err"], 1e-12)
            self.assertLess(float(np.max(np.abs(res["master"]))), 0.999)
            self.assertGreater(res["formant_envelope_corr"], 0.55)
            self.assertTrue((out_dir / "master.wav").is_file())
            self.assertTrue((out_dir / "master.mp3").is_file())
            self.assertTrue((out_dir / "recast_report.json").is_file())

    def test_serve_gallery_api_endpoints(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            vault = Path(td) / "vault"
            # Build a clean 48 kHz item and sync registry
            _build_clean_48k_asset(vault / "items" / "sfx" / "pulse", dur_s=1.0, sr=48000)
            (vault / "items" / "sfx" / "pulse" / "item.json").write_text(
                json.dumps(
                    {
                        "schema": "audiolib.item/1.0",
                        "id": "sfx/pulse",
                        "category": "sfx",
                        "slug": "pulse",
                        "title": "Pulse",
                        "license": "CC0-1.0",
                        "origin": "unit-test",
                        "tags": ["test"],
                        "audio": {
                            "master": "master.mp3",
                            "lossless": "master.wav",
                            "duration_s": 1.0,
                            "sample_rate": 48000,
                            "channels": 2,
                            "loopable": False,
                        },
                        "musical": {"key": None, "bpm": None},
                        "metrics": {"rms_db": -16.0, "peak_db": -1.5, "lufs": -16.0, "true_peak_db": -1.5},
                        "stems": [
                            {"id": "body", "label": "Body", "file": "stems/body.mp3", "gain": 1.0},
                            {"id": "air", "label": "Air", "file": "stems/air.mp3", "gain": 1.0},
                        ],
                        "recipe": {"kind": "python-dsp", "entrypoint": "recipe/synth.py", "files": ["recipe/synth.py"], "params": {}},
                        "preview": {"peaks": "preview/peaks.json", "spectrogram": None},
                        "composition": {"uses_banks": [], "uses_items": []},
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            _, errs = build_registry.scan_and_build(vault, sync=True)
            self.assertEqual(errs, [])

            srv = ThreadingHTTPServer(("127.0.0.1", 0), serve_gallery.make_handler(vault))
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            base = f"http://127.0.0.1:{port}"
            try:
                # 1. GET /api/presets
                with urllib.request.urlopen(f"{base}/api/presets", timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    presets = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(len(presets["venues"]), 8)
                self.assertEqual(len(presets["distances"]), 4)
                self.assertEqual(len(presets["aesthetics"]), 6)

                # 2. GET /api/venue-ir/celestial_hall.wav
                with urllib.request.urlopen(f"{base}/api/venue-ir/celestial_hall.wav", timeout=10) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(resp.headers.get("Content-Type"), "audio/wav")
                    wav_bytes = resp.read()
                self.assertTrue(wav_bytes.startswith(b"RIFF"))

                # 3. POST /api/save-composition (rejects path traversal slug)
                bad_req = urllib.request.Request(
                    f"{base}/api/save-composition",
                    data=json.dumps(
                        {
                            "slug": "../escape",
                            "title": "Bad",
                            "duration_s": 1.0,
                            "tracks": [{"source_item": "sfx/pulse", "stem": None, "offset_s": 0.0, "gain_db": 0.0}],
                        }
                    ).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(bad_req, timeout=5)
                self.assertEqual(ctx.exception.code, 400)

                # 4. POST /api/save-composition (valid save & registry sync)
                save_payload = {
                    "slug": "api-mix-demo",
                    "title": "API Mix Demo",
                    "duration_s": 1.5,
                    "tracks": [{"source_item": "sfx/pulse", "stem": "body", "offset_s": 0.1, "gain_db": -2.0}],
                    "mastering": {
                        "venue_ir": "dark_study",
                        "reverb_mix": 0.2,
                        "distance": "close",
                        "aesthetic": "neutral",
                        "target_lufs": -14.0,
                    },
                }
                save_req = urllib.request.Request(
                    f"{base}/api/save-composition",
                    data=json.dumps(save_payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(save_req, timeout=10) as resp:
                    self.assertEqual(resp.status, 200)
                    saved = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(saved["ok"])
                self.assertEqual(saved["id"], "comp/api-mix-demo")
                self.assertTrue((vault / "compositions" / "api-mix-demo.json").is_file())

                # 5. POST /api/render-composition (WAV export with acoustic headers)
                render_req = urllib.request.Request(
                    f"{base}/api/render-composition",
                    data=json.dumps(
                        {
                            "format": "wav",
                            "filename": "api-mix-demo",
                            "composition": save_payload,
                        }
                    ).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(render_req, timeout=15) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(resp.headers.get("Content-Type"), "audio/wav")
                    self.assertEqual(resp.headers.get("X-Audio-Clipped"), "0")
                    out_wav_bytes = resp.read()
                self.assertTrue(out_wav_bytes.startswith(b"RIFF"))
            finally:
                srv.shutdown()
                srv.server_close()


if __name__ == "__main__":
    unittest.main()
