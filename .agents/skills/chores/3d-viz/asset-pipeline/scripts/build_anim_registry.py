#!/usr/bin/env python3
"""Scan animations/*/clips/*.anim.json and aggregate read-only animations/registry.json.

Schema: viz3d.anim-registry/1.0

Usage:
  python3 build_anim_registry.py --web-dir <dir>              # Sync animations/registry.json
  python3 build_anim_registry.py --web-dir <dir> --verify     # Verify GLBs & sync registry.json
  python3 build_anim_registry.py --web-dir <dir> --check      # Verify without overwriting registry.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCHEMA_ID = "viz3d.anim-registry/1.0"
DEFAULT_MAX_GLB_BYTES = 300 * 1024


def sha256_prefix(path: Path, length: int = 12) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()[:length]


def inspect_glb_brief(glb_path: Path) -> dict[str, Any]:
    raw = glb_path.read_bytes()
    if len(raw) < 20 or raw[:4] != b"glTF":
        raise ValueError(f"Invalid GLB magic in {glb_path}")
    json_len, json_type = struct.unpack_from("<II", raw, 12)
    if json_type != 0x4E4F534A:
        raise ValueError(f"Unexpected first chunk type in {glb_path}")
    doc = json.loads(raw[20 : 20 + json_len].decode("utf-8"))
    return {
        "meshes": len(doc.get("meshes", [])),
        "animations": [a.get("name", "") for a in doc.get("animations", [])],
        "nodes": len(doc.get("nodes", [])),
    }


def to_web_rel(path: Path, web_root: Path) -> str:
    return "./" + path.resolve().relative_to(web_root.resolve()).as_posix()


def build_registry(
    web_root: Path,
    verify: bool = False,
    max_bytes: int = DEFAULT_MAX_GLB_BYTES,
) -> tuple[dict[str, Any], list[str]]:
    anim_root = web_root / "animations"
    errors: list[str] = []
    rigs: dict[str, Any] = {}

    if not anim_root.is_dir():
        errors.append(f"Missing animations directory: {anim_root}")
        return {"schema": SCHEMA_ID, "readOnly": True, "generatedAt": "", "rigs": {}}, errors

    for rig_dir in sorted(p for p in anim_root.iterdir() if p.is_dir()):
        clips_dir = rig_dir / "clips"
        if not clips_dir.is_dir():
            continue

        rig_id = rig_dir.name
        spec_path = rig_dir / "rig_spec.json"
        spec_data: dict[str, Any] = {}
        if spec_path.is_file():
            try:
                spec_data = json.loads(spec_path.read_text(encoding="utf-8"))
            except Exception as exc:
                errors.append(f"[{rig_id}] Invalid rig_spec.json: {exc}")

        clips_entries: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        seen_names: set[str] = set()

        for meta_path in sorted(clips_dir.glob("*.anim.json")):
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except Exception as exc:
                errors.append(f"[{rig_id}] Invalid JSON in {meta_path.name}: {exc}")
                continue

            clip_id = str(meta.get("id") or meta_path.name.replace(".anim.json", "")).strip()
            clip_name = str(meta.get("name") or clip_id).strip()
            raw_file = str(meta.get("file") or f"{clip_id}.anim.glb").strip()
            if raw_file.startswith("./animations/"):
                glb_path = (web_root / raw_file[2:]).resolve()
            elif raw_file.startswith("./"):
                cand_anim = (anim_root / raw_file[2:]).resolve()
                glb_path = cand_anim if cand_anim.is_file() else (web_root / raw_file[2:]).resolve()
            else:
                glb_path = (clips_dir / raw_file).resolve()

            if not glb_path.is_file():
                errors.append(f"[{rig_id}/{clip_id}] Missing GLB file: {glb_path}")
                continue

            if clip_id in seen_ids:
                errors.append(f"[{rig_id}] Duplicate clip id: {clip_id}")
            seen_ids.add(clip_id)

            if clip_name in seen_names:
                errors.append(f"[{rig_id}] Duplicate clip name: {clip_name}")
            seen_names.add(clip_name)

            real_bytes = glb_path.stat().st_size
            real_rev = sha256_prefix(glb_path, 12)

            if verify:
                try:
                    info = inspect_glb_brief(glb_path)
                    if info["meshes"] != 0:
                        errors.append(f"[{rig_id}/{clip_id}] Expected 0 meshes, got {info['meshes']}")
                    if clip_name not in info["animations"]:
                        errors.append(
                            f"[{rig_id}/{clip_id}] Clip name '{clip_name}' not found in GLB animations {info['animations']}"
                        )
                    if max_bytes > 0 and real_bytes >= max_bytes:
                        errors.append(
                            f"[{rig_id}/{clip_id}] File size {real_bytes} exceeds {max_bytes} byte budget"
                        )
                except Exception as exc:
                    errors.append(f"[{rig_id}/{clip_id}] GLB inspection failed: {exc}")

            entry = {
                "id": clip_id,
                "name": clip_name,
                "label": str(meta.get("label") or clip_name),
                "file": to_web_rel(glb_path, anim_root),
                "rev": real_rev,
                "bytes": real_bytes,
                "duration": round(float(meta.get("duration", 0.0)), 6),
                "fps": int(meta.get("fps", 30)),
                "loop": bool(meta.get("loop", True)),
                "layer": str(meta.get("layer") or "base"),
                "refSpeed": float(meta.get("refSpeed", 0.0)),
                "overrideEmbedded": bool(meta.get("overrideEmbedded", True)),
                "source": str(meta.get("source") or "external"),
                "tags": list(meta.get("tags") or []),
            }
            clips_entries.append(entry)

        # Deterministic canonical order: idle, walk, run first, then alphabetical by id
        priority = {"idle": 0, "walk": 1, "run": 2}
        clips_entries.sort(key=lambda c: (priority.get(c["id"], 99), c["id"]))

        rigs[rig_id] = {
            "rigId": rig_id,
            "standard": str(spec_data.get("standard") or "custom"),
            "boneCount": int(spec_data.get("boneCount") or 0),
            "spec": to_web_rel(spec_path, anim_root) if spec_path.is_file() else None,
            "clips": clips_entries,
        }

    payload = {
        "schema": SCHEMA_ID,
        "readOnly": True,
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "rigs": rigs,
    }
    return payload, errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Scan animations/*/clips/*.anim.json and build read-only animations/registry.json."
    )
    parser.add_argument(
        "--web-dir",
        "--web-root",
        dest="web_dir",
        default=".",
        help="Target web root directory containing animations/ (default: current directory)",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Run strict GLB (0 meshes, clip name, byte budget) and metadata verification",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Run strict verification without overwriting animations/registry.json",
    )
    parser.add_argument(
        "--max-bytes",
        type=int,
        default=DEFAULT_MAX_GLB_BYTES,
        help="Maximum allowed byte size per .anim.glb during verification (default: 307200)",
    )
    args = parser.parse_args(argv)

    web_root = Path(args.web_dir).expanduser().resolve()
    if not web_root.is_dir():
        print(f"[ERROR] --web-dir does not exist or is not a directory: {web_root}", file=sys.stderr)
        return 1

    registry_path = web_root / "animations" / "registry.json"
    payload, errors = build_registry(
        web_root,
        verify=args.verify or args.check,
        max_bytes=int(args.max_bytes),
    )

    if errors:
        for err in errors:
            print(f"[ERROR] {err}", file=sys.stderr)
        return 1

    if not args.check:
        registry_path.parent.mkdir(parents=True, exist_ok=True)
        registry_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        total_clips = sum(len(r["clips"]) for r in payload["rigs"].values())
        print(
            f"[OK] Wrote {registry_path} ({len(payload['rigs'])} rig(s), {total_clips} clip(s))",
            flush=True,
        )
    else:
        print(f"[OK] Verified {registry_path} cleanly", flush=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
