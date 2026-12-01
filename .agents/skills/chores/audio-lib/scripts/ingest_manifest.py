#!/usr/bin/env python3
"""ingest_manifest.py — Declarative batch ingestion CLI for audio-lib assets & compositions.

Reads a concise manifest.json, gates every item through audit_asset.py (unless
--skip-audit), computes & embeds K-weighted LUFS + true_peak_db metrics, copies
master/stems/preview/recipe files into the asset vault, emits compliant
audiolib.item/1.0 and audiolib.composition/1.0 JSON shards, and automatically
runs sibling build_registry.py --sync and --verify.

Dependencies: Python stdlib + sibling audit_asset.py / build_registry.py + ffmpeg.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import audit_asset  # noqa: E402

VALID_CATEGORIES = ("atoms", "sfx", "music", "ambience")
DEFAULT_LICENSE = "CC0-1.0 / Self-Synthesized"
DEFAULT_ORIGIN = "procedural-python"


def _resolve_path(raw: str | Path, manifest_dir: Path) -> Path:
    p = Path(raw).expanduser()
    if p.is_absolute():
        return p.resolve()
    cand = (manifest_dir / p).resolve()
    if cand.exists():
        return cand
    cwd_cand = (Path.cwd() / p).resolve()
    if cwd_cand.exists():
        return cwd_cand
    return cand


def _encode_wav_to_mp3(wav_path: Path, mp3_path: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError(f"ffmpeg is required to encode {wav_path.name} -> {mp3_path.name}")
    mp3_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(wav_path),
            "-codec:a",
            "libmp3lame",
            "-b:a",
            "320k",
            str(mp3_path),
        ],
        check=True,
    )


def _read_existing_metrics(src_dir: Path) -> dict[str, Any]:
    for fname in ("metrics.json", "metadata.json", "item.json"):
        p = src_dir / fname
        if not p.is_file():
            continue
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(raw, dict):
            continue
        if fname == "item.json" and isinstance(raw.get("metrics"), dict):
            return dict(raw["metrics"])
        if isinstance(raw.get("master"), dict):
            return dict(raw["master"])
        return dict(raw)
    return {}


def _read_existing_item(src_dir: Path) -> dict[str, Any]:
    p = src_dir / "item.json"
    if not p.is_file():
        return {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def _normalize_series(raw: Any) -> dict[str, str] | None:
    if raw is None:
        return None
    if isinstance(raw, str) and raw.strip():
        sid = raw.strip()
        return {"id": sid, "title": sid, "subtitle": ""}
    if isinstance(raw, dict) and raw.get("id"):
        sid = str(raw["id"]).strip()
        return {
            "id": sid,
            "title": str(raw.get("title") or sid),
            "subtitle": str(raw.get("subtitle") or ""),
        }
    return None


def _collect_item_scripts(
    item_cfg: dict[str, Any],
    defaults: dict[str, Any],
    manifest_dir: Path,
) -> tuple[Path | None, list[Path]]:
    main_script: Path | None = None
    extra_paths: list[Path] = []

    raw_script = item_cfg.get("script")
    if raw_script:
        main_script = _resolve_path(raw_script, manifest_dir)

    for raw_extra in (defaults.get("extra_recipe_files") or []):
        extra_paths.append(_resolve_path(raw_extra, manifest_dir))
    for raw_extra in (item_cfg.get("extra_recipe_files") or []):
        extra_paths.append(_resolve_path(raw_extra, manifest_dir))

    # Deduplicate preserving order
    dedup_extra: list[Path] = []
    seen: set[Path] = set()
    if main_script is not None:
        seen.add(main_script)
    for p in extra_paths:
        if p not in seen:
            seen.add(p)
            dedup_extra.append(p)
    return main_script, dedup_extra


def _install_item(
    *,
    item_cfg: dict[str, Any],
    defaults: dict[str, Any],
    series_default: dict[str, str] | None,
    assets_dir: Path,
    manifest_dir: Path,
    computed_info: dict[str, Any],
) -> dict[str, Any]:
    category = str(item_cfg["category"]).strip()
    slug = str(item_cfg["slug"]).strip()
    if category not in VALID_CATEGORIES:
        raise ValueError(f"Invalid category '{category}' for slug '{slug}' (expected {VALID_CATEGORIES})")
    if not slug or "/" in slug or "\\" in slug or slug in (".", ".."):
        raise ValueError(f"Invalid slug '{slug}'")

    src_dir = _resolve_path(item_cfg["src_dir"], manifest_dir)
    if not src_dir.is_dir():
        raise FileNotFoundError(f"Source directory not found: {src_dir}")

    item_dir = (assets_dir / "items" / category / slug).resolve()
    same_dir = src_dir.resolve() == item_dir
    if item_dir.exists() and not same_dir:
        shutil.rmtree(item_dir)

    (item_dir / "stems").mkdir(parents=True, exist_ok=True)
    (item_dir / "recipe").mkdir(parents=True, exist_ok=True)
    (item_dir / "preview").mkdir(parents=True, exist_ok=True)

    # 1. Master audio (mp3 required for web audition; lossless wav optional)
    src_mp3 = src_dir / "master.mp3"
    src_wav = src_dir / "master.wav"
    dst_mp3 = item_dir / "master.mp3"
    dst_wav = item_dir / "master.wav"

    if src_wav.is_file() and not same_dir:
        shutil.copy2(src_wav, dst_wav)
    if src_mp3.is_file():
        if not same_dir:
            shutil.copy2(src_mp3, dst_mp3)
    elif dst_wav.is_file():
        _encode_wav_to_mp3(dst_wav, dst_mp3)
    else:
        raise FileNotFoundError(f"Neither master.mp3 nor master.wav found in {src_dir}")

    # 2. Preview diagnostic spectrogram (supports preview/diag.png or diag.png)
    dst_diag = item_dir / "preview" / "diag.png"
    for cand_diag in (src_dir / "preview" / "diag.png", src_dir / "diag.png"):
        if cand_diag.is_file():
            if cand_diag.resolve() != dst_diag.resolve():
                shutil.copy2(cand_diag, dst_diag)
            break

    # 3. Stems
    stems_meta: list[dict[str, Any]] = []
    for st_cfg in item_cfg.get("stems") or []:
        sid = str(st_cfg["id"]).strip()
        if not sid:
            raise ValueError(f"{category}/{slug}: stem entry missing 'id'")
        st_mp3_src = src_dir / "stems" / f"{sid}.mp3"
        st_wav_src = src_dir / "stems" / f"{sid}.wav"
        st_mp3_dst = item_dir / "stems" / f"{sid}.mp3"
        if st_mp3_src.is_file():
            if st_mp3_src.resolve() != st_mp3_dst.resolve():
                shutil.copy2(st_mp3_src, st_mp3_dst)
        elif st_wav_src.is_file():
            _encode_wav_to_mp3(st_wav_src, st_mp3_dst)
        else:
            raise FileNotFoundError(f"{category}/{slug}: missing stem audio for '{sid}' in {src_dir / 'stems'}")

        stems_meta.append(
            {
                "id": sid,
                "label": str(st_cfg.get("label") or sid),
                "role": str(st_cfg.get("role") or "layer"),
                "file": f"stems/{sid}.mp3",
                "gain": float(st_cfg.get("gain", 1.0)),
                "notes": str(st_cfg.get("notes") or ""),
            }
        )

    # 4. Recipe files
    main_script, extra_scripts = _collect_item_scripts(item_cfg, defaults, manifest_dir)
    rec_files_set: list[str] = []

    def _add_recipe_file(src_file: Path) -> str:
        dst_file = item_dir / "recipe" / src_file.name
        if src_file.resolve() != dst_file.resolve():
            shutil.copy2(src_file, dst_file)
        rel = f"recipe/{src_file.name}"
        if rel not in rec_files_set:
            rec_files_set.append(rel)
        return rel

    src_recipe_dir = src_dir / "recipe"
    if src_recipe_dir.is_dir():
        for rf in sorted(src_recipe_dir.iterdir()):
            if rf.is_file() and not rf.name.startswith(".") and rf.suffix.lower() != ".pyc":
                _add_recipe_file(rf)

    for ef in extra_scripts:
        if ef.is_file():
            _add_recipe_file(ef)
        else:
            raise FileNotFoundError(f"{category}/{slug}: missing extra recipe file {ef}")

    entrypoint_rel: str | None = None
    if main_script is not None:
        if not main_script.is_file():
            raise FileNotFoundError(f"{category}/{slug}: missing script {main_script}")
        entrypoint_rel = _add_recipe_file(main_script)
    else:
        existing_item = _read_existing_item(src_dir)
        existing_ep = (existing_item.get("recipe") or {}).get("entrypoint")
        if existing_ep and (item_dir / existing_ep).is_file():
            entrypoint_rel = str(existing_ep)
        else:
            py_candidates = [rf for rf in rec_files_set if rf.endswith(".py")]
            if len(py_candidates) == 1:
                entrypoint_rel = py_candidates[0]

    # 5. Merge acoustic metrics (guarantee lufs & true_peak_db are populated)
    merged_metrics = _read_existing_metrics(src_dir)
    merged_metrics.update(computed_info["metrics"])

    audio_info = computed_info["audio"]
    loopable = bool(item_cfg.get("loopable", computed_info["loopable"]))
    audio_block: dict[str, Any] = {
        "master": "master.mp3",
        "lossless": "master.wav" if dst_wav.is_file() else None,
        "duration_s": round(float(audio_info["duration_s"]), 2),
        "sample_rate": int(audio_info["sample_rate"]),
        "channels": int(audio_info["channels"]),
        "loopable": loopable,
    }
    if item_cfg.get("anchor_s") is not None:
        audio_block["anchor_s"] = float(item_cfg["anchor_s"])

    musical_in = item_cfg.get("musical") or {}
    musical_block = {
        "key": musical_in.get("key"),
        "bpm": musical_in.get("bpm", item_cfg.get("bpm")),
    }

    comp_in = item_cfg.get("composition") or {}
    comp_block = {
        "uses_banks": list(comp_in.get("uses_banks") or []),
        "uses_items": list(comp_in.get("uses_items") or []),
    }

    series_val = (
        _normalize_series(item_cfg["series"])
        if "series" in item_cfg
        else series_default
    )

    recipe_block: dict[str, Any] = {
        "kind": str(item_cfg.get("recipe_kind") or "python-dsp"),
        "entrypoint": entrypoint_rel,
        "files": rec_files_set,
        "params": dict(item_cfg.get("recipe_params") or {}),
        "reproduce_cmd": (
            str(item_cfg["reproduce_cmd"])
            if item_cfg.get("reproduce_cmd")
            else (f".venv/bin/python {entrypoint_rel}" if entrypoint_rel else None)
        ),
    }

    item_meta: dict[str, Any] = {
        "schema": "audiolib.item/1.0",
        "id": f"{category}/{slug}",
        "category": category,
        "slug": slug,
        "title": str(item_cfg["title"]),
        "subtitle": str(item_cfg.get("subtitle") or ""),
        "license": str(item_cfg.get("license") or defaults.get("license") or DEFAULT_LICENSE),
        "origin": str(item_cfg.get("origin") or defaults.get("origin") or DEFAULT_ORIGIN),
        "tags": [str(t) for t in (item_cfg.get("tags") or [])],
        "audio": audio_block,
        "musical": musical_block,
        "metrics": merged_metrics,
        "stems": stems_meta,
        "recipe": recipe_block,
        "preview": {
            "peaks": "preview/peaks.json",
            "spectrogram": "preview/diag.png" if dst_diag.is_file() else None,
        },
        "composition": comp_block,
        "description": str(item_cfg.get("description") or ""),
    }
    if series_val is not None:
        item_meta["series"] = series_val

    (item_dir / "item.json").write_text(
        json.dumps(item_meta, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return {
        "id": item_meta["id"],
        "stems": len(stems_meta),
        "loopable": loopable,
        "duration_s": audio_block["duration_s"],
        "lufs": merged_metrics.get("lufs"),
        "true_peak_db": merged_metrics.get("true_peak_db"),
    }


def _write_composition(comp_cfg: dict[str, Any], assets_dir: Path) -> str:
    slug = str(comp_cfg["slug"]).strip()
    if not slug or "/" in slug or "\\" in slug or slug in (".", ".."):
        raise ValueError(f"Invalid composition slug '{slug}'")

    tracks_out: list[dict[str, Any]] = []
    for tr in comp_cfg.get("tracks") or []:
        tracks_out.append(
            {
                "source_item": str(tr["source_item"]),
                "stem": tr.get("stem"),
                "offset_s": float(tr.get("offset_s", 0.0)),
                "gain_db": float(tr.get("gain_db", 0.0)),
                "loop": bool(tr.get("loop", False)),
            }
        )

    payload: dict[str, Any] = {
        "schema": "audiolib.composition/1.0",
        "id": str(comp_cfg.get("id") or f"comp/{slug}"),
        "title": str(comp_cfg["title"]),
        "description": str(comp_cfg.get("description") or ""),
        "duration_s": float(comp_cfg["duration_s"]),
        "tracks": tracks_out,
    }
    comp_dir = assets_dir / "compositions"
    comp_dir.mkdir(parents=True, exist_ok=True)
    out_path = comp_dir / f"{slug}.json"
    out_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return payload["id"]


def ingest_manifest(
    manifest_path: Path | str,
    assets_dir: Path | str = Path(".agents/assets/audio-lib"),
    skip_audit: bool = False,
    sync_registry: bool = True,
) -> dict[str, Any]:
    """Ingest all items and compositions declared in manifest_path into assets_dir."""
    mpath = Path(manifest_path).expanduser().resolve()
    if not mpath.is_file():
        raise FileNotFoundError(f"Manifest file not found: {mpath}")

    manifest_dir = mpath.parent
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("Manifest root must be a JSON object")

    vault = Path(assets_dir).expanduser().resolve()
    defaults = manifest.get("defaults") or {}
    series_default = _normalize_series(manifest.get("series"))
    items_cfg = manifest.get("items") or []
    comps_cfg = manifest.get("compositions") or []

    # Phase 1: Pre-flight audit & metric computation across ALL items before writing
    computed_by_idx: list[dict[str, Any]] = []
    audit_failures: list[tuple[str, dict[str, Any]]] = []

    for idx, icfg in enumerate(items_cfg):
        cat = str(icfg.get("category", ""))
        slug = str(icfg.get("slug", f"item_{idx}"))
        item_id = f"{cat}/{slug}"
        src_dir = _resolve_path(icfg["src_dir"], manifest_dir)
        main_script, extra_scripts = _collect_item_scripts(icfg, defaults, manifest_dir)
        scripts_to_scan = [p for p in ([main_script] if main_script else []) + extra_scripts if p is not None]
        loop_flag = icfg.get("loopable")

        if not skip_audit:
            report = audit_asset.audit_directory(
                asset_dir=src_dir,
                scripts=scripts_to_scan,
                loopable=loop_flag,
            )
            if not report["passed"]:
                audit_failures.append((item_id, report))
            computed_by_idx.append(
                {
                    "audio": report["audio"],
                    "loopable": report["loopable"],
                    "metrics": report["metrics"],
                }
            )
        else:
            info = audit_asset.compute_asset_metrics(asset_dir=src_dir, loopable=loop_flag)
            computed_by_idx.append(
                {
                    "audio": {
                        "duration_s": info["duration_s"],
                        "sample_rate": info["sample_rate"],
                        "channels": info["channels"],
                    },
                    "loopable": info["loopable"],
                    "metrics": info["metrics"],
                }
            )

    if audit_failures:
        for item_id, rep in audit_failures:
            print(f"[AUDIT FAIL] {item_id} ({rep['asset_dir']}):", file=sys.stderr)
            for chk in rep["checks"]:
                if chk["status"] != "PASS":
                    print(f"  - [{chk['status']}] {chk['id']}: {chk['summary']}", file=sys.stderr)
        raise RuntimeError(
            f"Pre-flight audit failed for {len(audit_failures)}/{len(items_cfg)} item(s); aborted before writing."
        )

    # Phase 2: Copy files & emit compliant item.json shards
    installed_items: list[dict[str, Any]] = []
    for icfg, comp_info in zip(items_cfg, computed_by_idx):
        summary = _install_item(
            item_cfg=icfg,
            defaults=defaults,
            series_default=series_default,
            assets_dir=vault,
            manifest_dir=manifest_dir,
            computed_info=comp_info,
        )
        installed_items.append(summary)
        print(
            f"[OK] Installed {summary['id']} "
            f"(stems={summary['stems']}, loopable={summary['loopable']}, "
            f"dur={summary['duration_s']:.2f}s, LUFS={summary['lufs']:+.2f}, "
            f"TP={summary['true_peak_db']:+.2f} dBTP)"
        )

    # Phase 3: Write compositions/*.json
    written_comps: list[str] = []
    for ccfg in comps_cfg:
        cid = _write_composition(ccfg, vault)
        written_comps.append(cid)
        print(f"[OK] Wrote composition: {cid}")

    # Phase 4: Run sibling build_registry.py --sync and --verify
    if sync_registry:
        build_reg = SCRIPT_DIR / "build_registry.py"
        if not build_reg.is_file():
            raise FileNotFoundError(f"Sibling build_registry.py not found at {build_reg}")
        subprocess.run(
            [sys.executable, str(build_reg), "--assets-dir", str(vault), "--sync"],
            check=True,
        )
        subprocess.run(
            [sys.executable, str(build_reg), "--assets-dir", str(vault), "--verify"],
            check=True,
        )

    return {
        "manifest": str(mpath),
        "assets_dir": str(vault),
        "items_installed": installed_items,
        "compositions_written": written_comps,
        "synced": sync_registry,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Declaratively audit, ingest, and register audio-lib items & compositions."
    )
    parser.add_argument("manifest", type=Path, help="Path to declarative manifest.json")
    parser.add_argument(
        "--assets-dir",
        type=Path,
        default=Path(".agents/assets/audio-lib"),
        help="Target audio-lib asset vault (default: .agents/assets/audio-lib)",
    )
    parser.add_argument(
        "--skip-audit",
        action="store_true",
        help="Skip 7-gate audit_asset pre-flight check (LUFS/TP metrics are still computed)",
    )
    parser.add_argument(
        "--no-sync",
        action="store_true",
        help="Skip automatic build_registry.py --sync and --verify",
    )
    args = parser.parse_args(argv)

    try:
        ingest_manifest(
            manifest_path=args.manifest,
            assets_dir=args.assets_dir,
            skip_audit=args.skip_audit,
            sync_registry=not args.no_sync,
        )
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
