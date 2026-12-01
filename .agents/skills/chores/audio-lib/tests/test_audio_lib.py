#!/usr/bin/env python3
"""Unit tests for chores/audio-lib: schema validation, peak extraction,
DAG cycle/broken-ref detection, gallery scaffolding, and frontend-style lint.
"""
from __future__ import annotations

import json
import math
import struct
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_ROOT / "scripts"
FRONTEND_LINT = SKILL_ROOT.parent / "frontend-style" / "scripts" / "frontend_style.py"

sys.path.insert(0, str(SCRIPTS_DIR))
import build_registry  # noqa: E402
import scaffold_gallery  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
