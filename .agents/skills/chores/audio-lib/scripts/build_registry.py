#!/usr/bin/env python3
"""build_registry.py — Scan .agents/assets/audio-lib/, validate audiolib.item/1.0
and audiolib.composition/1.0 shards, verify DAG acyclicity and file integrity,
auto-extract 240-bin preview/peaks.json, and emit read-only registry.json v1.0.

Uses Python stdlib only (+ optional ffmpeg subprocess for MP3 peak extraction).
"""
from __future__ import annotations

import argparse
import array
import json
import math
import shutil
import subprocess
import sys
import wave
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

VALID_CATEGORIES = ("atoms", "sfx", "music", "ambience")
VALID_BANK_KINDS = ("soundfonts", "impulses", "foley-cc0")
PEAK_BINS = 240


def _probe_audio_meta(audio_path: Path) -> tuple[float | None, int | None, int | None]:
    """Return (duration_s, sample_rate, channels) using wave or ffprobe."""
    if audio_path.suffix.lower() == ".wav":
        try:
            with wave.open(str(audio_path), "rb") as wf:
                sr = wf.getframerate()
                ch = wf.getnchannels()
                dur = wf.getnframes() / float(sr) if sr > 0 else 0.0
                return round(dur, 3), sr, ch
        except Exception:
            pass
    ffprobe = shutil.which("ffprobe")
    if ffprobe:
        try:
            proc = subprocess.run(
                [
                    ffprobe,
                    "-v",
                    "error",
                    "-select_streams",
                    "a:0",
                    "-show_entries",
                    "stream=sample_rate,channels:format=duration",
                    "-of",
                    "json",
                    str(audio_path),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            info = json.loads(proc.stdout)
            streams = info.get("streams") or []
            fmt = info.get("format") or {}
            sr = int(streams[0]["sample_rate"]) if streams and streams[0].get("sample_rate") else None
            ch = int(streams[0]["channels"]) if streams and streams[0].get("channels") else None
            dur = round(float(fmt["duration"]), 3) if fmt.get("duration") else None
            return dur, sr, ch
        except Exception:
            pass
    return None, None, None


def extract_peaks_json(audio_path: Path, bins: int = PEAK_BINS) -> dict[str, Any]:
    """Decode audio to 16-bit mono PCM (via wave or ffmpeg) and compute normalized
    peak envelope with `bins` bars in [0.0, 1.0].
    """
    samples = array.array("h")
    sample_rate = 16000
    duration_s = 0.0

    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        proc = subprocess.run(
            [
                ffmpeg,
                "-v",
                "error",
                "-i",
                str(audio_path),
                "-ac",
                "1",
                "-ar",
                str(sample_rate),
                "-f",
                "s16le",
                "pipe:1",
            ],
            capture_output=True,
            check=True,
        )
        samples.frombytes(proc.stdout)
        if sys.byteorder != "little":
            samples.byteswap()
        duration_s = len(samples) / float(sample_rate) if sample_rate else 0.0
    elif audio_path.suffix.lower() == ".wav":
        with wave.open(str(audio_path), "rb") as wf:
            sample_rate = wf.getframerate()
            ch = wf.getnchannels()
            sw = wf.getsampwidth()
            raw = wf.readframes(wf.getnframes())
        if sw == 2:
            raw_arr = array.array("h")
            raw_arr.frombytes(raw)
            if sys.byteorder != "little":
                raw_arr.byteswap()
            if ch == 1:
                samples = raw_arr
            else:
                samples = array.array("h", raw_arr[::ch])
            duration_s = len(samples) / float(sample_rate) if sample_rate else 0.0
    else:
        raise RuntimeError(f"ffmpeg is required to extract peaks from {audio_path.name}")

    n = len(samples)
    if n == 0:
        peaks = [0.0] * bins
    else:
        raw_peaks: list[float] = []
        for i in range(bins):
            s0 = int(i * n / bins)
            s1 = max(s0 + 1, int((i + 1) * n / bins))
            seg = samples[s0:s1]
            mx = max((abs(v) for v in seg), default=0)
            raw_peaks.append(mx / 32768.0)
        hi = max(raw_peaks) if raw_peaks else 0.0
        if hi > 1e-6:
            peaks = [round(min(1.0, v / hi), 4) for v in raw_peaks]
        else:
            peaks = [0.0] * bins

    probed_dur, probed_sr, probed_ch = _probe_audio_meta(audio_path)
    return {
        "schema": "audiolib.peaks/1.0",
        "bins": bins,
        "duration_s": probed_dur if probed_dur is not None else round(duration_s, 3),
        "sample_rate": probed_sr or sample_rate,
        "channels": probed_ch or 2,
        "peaks": peaks,
    }


def _check_rel_path(base_dir: Path, rel: str, label: str, errors: list[str]) -> Path | None:
    if not rel or not isinstance(rel, str):
        errors.append(f"{label}: empty or non-string relative path")
        return None
    p = (base_dir / rel).resolve()
    try:
        p.relative_to(base_dir.resolve())
    except ValueError:
        errors.append(f"{label}: path escapes item directory ({rel})")
        return None
    if not p.is_file():
        errors.append(f"{label}: missing file {rel}")
        return None
    return p


def _detect_dag_cycles(graph: dict[str, list[str]]) -> list[list[str]]:
    """Return list of cycles (if any) in directed dependency graph."""
    state: dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=done
    stack: list[str] = []
    cycles: list[list[str]] = []

    def dfs(u: str) -> None:
        state[u] = 1
        stack.append(u)
        for v in graph.get(u, []):
            st = state.get(v, 0)
            if st == 1:
                idx = stack.index(v)
                cycles.append(stack[idx:] + [v])
            elif st == 0 and v in graph:
                dfs(v)
        stack.pop()
        state[u] = 2

    for node in sorted(graph):
        if state.get(node, 0) == 0:
            dfs(node)
    return cycles


def scan_and_build(assets_dir: Path, sync: bool = False) -> tuple[dict[str, Any], list[str]]:
    assets_dir = assets_dir.expanduser().resolve()
    items_root = assets_dir / "items"
    banks_root = assets_dir / "banks"
    comps_root = assets_dir / "compositions"

    errors: list[str] = []
    items_list: list[dict[str, Any]] = []
    items_by_id: dict[str, dict[str, Any]] = {}
    stems_by_item: dict[str, set[str]] = {}

    # 1. Scan items/<category>/<slug>/item.json
    if items_root.is_dir():
        for item_json in sorted(items_root.glob("*/*/item.json")):
            item_dir = item_json.parent
            slug = item_dir.name
            cat = item_dir.parent.name
            prefix = f"items/{cat}/{slug}"

            if cat not in VALID_CATEGORIES:
                errors.append(f"{prefix}: invalid category '{cat}' (expected {VALID_CATEGORIES})")
                continue

            try:
                data = json.loads(item_json.read_text(encoding="utf-8"))
            except Exception as exc:
                errors.append(f"{prefix}/item.json: invalid JSON ({exc})")
                continue

            if data.get("schema") != "audiolib.item/1.0":
                errors.append(f"{prefix}: schema must be 'audiolib.item/1.0'")
            expected_id = f"{cat}/{slug}"
            if data.get("id") != expected_id:
                errors.append(f"{prefix}: id '{data.get('id')}' != '{expected_id}'")
            if data.get("category") != cat or data.get("slug") != slug:
                errors.append(f"{prefix}: category/slug mismatch with directory path")
            if not data.get("title"):
                errors.append(f"{prefix}: missing required 'title'")

            audio = data.get("audio") or {}
            master_rel = audio.get("master")
            master_path = _check_rel_path(item_dir, master_rel, f"{prefix}.audio.master", errors)
            if audio.get("lossless"):
                _check_rel_path(item_dir, audio["lossless"], f"{prefix}.audio.lossless", errors)

            # Validate stems
            stem_ids: set[str] = set()
            stems_out: list[dict[str, Any]] = []
            for st in data.get("stems") or []:
                sid = st.get("id", "")
                if not sid:
                    errors.append(f"{prefix}: stem missing 'id'")
                    continue
                if sid in stem_ids:
                    errors.append(f"{prefix}: duplicate stem id '{sid}'")
                stem_ids.add(sid)
                _check_rel_path(item_dir, st.get("file", ""), f"{prefix}.stems[{sid}].file", errors)
                st_entry = dict(st)
                st_entry["url"] = f"items/{cat}/{slug}/{st['file']}"
                stems_out.append(st_entry)
            stems_by_item[expected_id] = stem_ids

            # Validate recipe files
            recipe = data.get("recipe") or {}
            if recipe.get("entrypoint"):
                _check_rel_path(item_dir, recipe["entrypoint"], f"{prefix}.recipe.entrypoint", errors)
            for rf in recipe.get("files") or []:
                _check_rel_path(item_dir, rf, f"{prefix}.recipe.files", errors)

            # Preview spectrogram & peaks.json
            preview = dict(data.get("preview") or {})
            spec_rel = preview.get("spectrogram")
            if spec_rel:
                _check_rel_path(item_dir, spec_rel, f"{prefix}.preview.spectrogram", errors)

            peaks_rel = preview.get("peaks") or "preview/peaks.json"
            peaks_path = item_dir / peaks_rel
            peaks_data: dict[str, Any] | None = None
            if master_path is not None:
                need_extract = (not peaks_path.is_file()) or (
                    peaks_path.stat().st_mtime < master_path.stat().st_mtime
                )
                if need_extract:
                    if sync:
                        peaks_path.parent.mkdir(parents=True, exist_ok=True)
                        peaks_data = extract_peaks_json(master_path, bins=PEAK_BINS)
                        peaks_path.write_text(
                            json.dumps(peaks_data, ensure_ascii=False) + "\n",
                            encoding="utf-8",
                        )
                    else:
                        errors.append(f"{prefix}: missing or stale {peaks_rel} (run with --sync)")
                else:
                    try:
                        peaks_data = json.loads(peaks_path.read_text(encoding="utf-8"))
                    except Exception as exc:
                        errors.append(f"{prefix}/{peaks_rel}: invalid JSON ({exc})")

            # Optional series / folder grouping metadata
            raw_series = data.get("series")
            norm_series: dict[str, str] | None = None
            if isinstance(raw_series, str) and raw_series.strip():
                sid_s = raw_series.strip()
                norm_series = {"id": sid_s, "title": sid_s, "subtitle": ""}
            elif isinstance(raw_series, dict) and raw_series.get("id"):
                sid_s = str(raw_series["id"]).strip()
                norm_series = {
                    "id": sid_s,
                    "title": str(raw_series.get("title") or sid_s),
                    "subtitle": str(raw_series.get("subtitle") or ""),
                }

            # Build normalized registry entry with site-relative URLs
            entry = {
                "id": expected_id,
                "category": cat,
                "slug": slug,
                "title": data.get("title", slug),
                "subtitle": data.get("subtitle", ""),
                "description": data.get("description", ""),
                "license": data.get("license", "unknown"),
                "origin": data.get("origin", "unknown"),
                "tags": list(data.get("tags") or []),
                "series": norm_series,
                "audio": {
                    **audio,
                    "master_url": f"items/{cat}/{slug}/{master_rel}" if master_rel else None,
                    "lossless_url": (
                        f"items/{cat}/{slug}/{audio['lossless']}" if audio.get("lossless") else None
                    ),
                    "duration_s": (
                        audio.get("duration_s")
                        if audio.get("duration_s") is not None
                        else (peaks_data.get("duration_s") if peaks_data else None)
                    ),
                },
                "musical": data.get("musical") or {"key": None, "bpm": None},
                "metrics": data.get("metrics") or {},
                "stems": stems_out,
                "recipe": {
                    **recipe,
                    "entrypoint_url": (
                        f"items/{cat}/{slug}/{recipe['entrypoint']}" if recipe.get("entrypoint") else None
                    ),
                    "file_urls": [f"items/{cat}/{slug}/{rf}" for rf in (recipe.get("files") or [])],
                },
                "preview": {
                    "peaks_url": f"items/{cat}/{slug}/{peaks_rel}" if peaks_path.is_file() else None,
                    "spectrogram_url": f"items/{cat}/{slug}/{spec_rel}" if spec_rel else None,
                    "peaks_inline": peaks_data.get("peaks") if peaks_data else [],
                },
                "composition": data.get("composition") or {"uses_banks": [], "uses_items": []},
                "used_by": [],
                "item_json_url": f"items/{cat}/{slug}/item.json",
            }
            items_list.append(entry)
            items_by_id[expected_id] = entry

    # 2. Scan shared banks/
    banks_list: list[dict[str, Any]] = []
    banks_by_id: set[str] = set()
    if banks_root.is_dir():
        for kind in VALID_BANK_KINDS:
            kdir = banks_root / kind
            if not kdir.is_dir():
                continue
            for f in sorted(kdir.iterdir()):
                if f.is_file() and f.name.lower() != "readme.md" and not f.name.startswith("."):
                    bid = f"banks/{kind}/{f.name}"
                    banks_by_id.add(bid)
                    banks_list.append(
                        {
                            "id": bid,
                            "kind": kind,
                            "name": f.name,
                            "size_bytes": f.stat().st_size,
                            "url": bid,
                        }
                    )

    # 3. Scan compositions/*.json & validate DAG
    compositions_list: list[dict[str, Any]] = []
    dag: dict[str, list[str]] = {iid: [] for iid in items_by_id}

    for iid, entry in items_by_id.items():
        comp = entry.get("composition") or {}
        for dep in comp.get("uses_items") or []:
            if dep not in items_by_id:
                errors.append(f"{iid}: broken uses_items ref '{dep}'")
            else:
                dag[iid].append(dep)
                items_by_id[dep]["used_by"].append(iid)
        for dep_b in comp.get("uses_banks") or []:
            if dep_b not in banks_by_id:
                errors.append(f"{iid}: broken uses_banks ref '{dep_b}'")

    if comps_root.is_dir():
        for cpath in sorted(comps_root.glob("*.json")):
            try:
                cdata = json.loads(cpath.read_text(encoding="utf-8"))
            except Exception as exc:
                errors.append(f"compositions/{cpath.name}: invalid JSON ({exc})")
                continue
            if cdata.get("schema") != "audiolib.composition/1.0":
                errors.append(f"compositions/{cpath.name}: schema must be 'audiolib.composition/1.0'")
            cid = cdata.get("id") or f"comp/{cpath.stem}"
            dag.setdefault(cid, [])
            for idx, tr in enumerate(cdata.get("tracks") or []):
                src = tr.get("source_item", "")
                if src not in items_by_id:
                    errors.append(f"compositions/{cpath.name}: tracks[{idx}] missing source_item '{src}'")
                    continue
                st_name = tr.get("stem")
                if st_name and st_name not in stems_by_item.get(src, set()):
                    errors.append(f"compositions/{cpath.name}: tracks[{idx}] missing stem '{st_name}' on '{src}'")
                dag[cid].append(src)
                if cid not in items_by_id[src]["used_by"]:
                    items_by_id[src]["used_by"].append(cid)
            compositions_list.append(
                {
                    **cdata,
                    "id": cid,
                    "file_url": f"compositions/{cpath.name}",
                }
            )

    cycles = _detect_dag_cycles(dag)
    for cyc in cycles:
        errors.append(f"DAG cycle detected: {' -> '.join(cyc)}")

    for entry in items_list:
        entry["used_by"] = sorted(set(entry["used_by"]))

    # Category & series counts summary
    counts = {c: 0 for c in VALID_CATEGORIES}
    series_map: dict[str, dict[str, Any]] = {}
    for entry in items_list:
        counts[entry["category"]] += 1
        ser = entry.get("series")
        if ser and ser.get("id"):
            sid_s = ser["id"]
            if sid_s not in series_map:
                series_map[sid_s] = {
                    "id": sid_s,
                    "title": ser.get("title") or sid_s,
                    "subtitle": ser.get("subtitle") or "",
                    "count": 0,
                    "item_ids": [],
                }
            series_map[sid_s]["count"] += 1
            series_map[sid_s]["item_ids"].append(entry["id"])
    series_list = sorted(series_map.values(), key=lambda x: x["title"])

    registry = {
        "schema": "audiolib.registry/1.0",
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "counts": {
            **counts,
            "total_items": len(items_list),
            "banks": len(banks_list),
            "compositions": len(compositions_list),
            "series": len(series_list),
        },
        "categories": [
            {"id": "atoms", "label": "原子声源"},
            {"id": "sfx", "label": "事件音效"},
            {"id": "music", "label": "乐曲与乐段"},
            {"id": "ambience", "label": "环境底噪"},
        ],
        "series": series_list,
        "items": items_list,
        "banks": banks_list,
        "compositions": compositions_list,
    }

    if sync and not errors:
        reg_path = assets_dir / "registry.json"
        reg_path.write_text(
            json.dumps(registry, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    return registry, errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate and aggregate audio-lib registry.json v1.0")
    parser.add_argument(
        "--assets-dir",
        type=Path,
        default=Path(".agents/assets/audio-lib"),
        help="Path to audio-lib asset vault (default: .agents/assets/audio-lib)",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--sync", action="store_true", help="Extract missing peaks.json and write registry.json")
    mode.add_argument("--verify", action="store_true", help="Strict read-only validation without writing")
    args = parser.parse_args(argv)

    sync = bool(args.sync and not args.verify)
    registry, errors = scan_and_build(args.assets_dir, sync=sync)
    if errors:
        for e in errors:
            print(f"[ERROR] {e}", file=sys.stderr)
        print(f"Validation FAILED with {len(errors)} error(s).", file=sys.stderr)
        return 1

    c = registry["counts"]
    action = "Synced" if sync else "Verified"
    print(
        f"[OK] {action} audio-lib registry v1.0: "
        f"{c['total_items']} items (atoms={c['atoms']}, sfx={c['sfx']}, "
        f"music={c['music']}, ambience={c['ambience']}), "
        f"{c['banks']} banks, {c['compositions']} compositions."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
