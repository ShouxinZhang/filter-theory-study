#!/usr/bin/env python3
"""
manifest_sync.py — 通用原子 3D 资产清单 (manifest.json v2.0.0) 一致性校验器
校验闭环: manifest.json <-> GLB 二进制头/网格数/requiredNodes 契约 <-> 离线脚本语法 <-> 渲染图 <-> 0 孤儿
"""
from __future__ import annotations

import argparse
import json
import py_compile
import struct
import sys
from pathlib import Path

UTILITY_SCRIPTS = {"manifest_sync.py", "split_atomic_glbs.py", "_common.py"}


def inspect_glb_nodes(glb_path: Path) -> tuple[int, set[str]]:
    with glb_path.open("rb") as f:
        header = f.read(12)
        if len(header) < 12:
            raise ValueError(f"Truncated GLB header: {glb_path}")
        magic, version, _length = struct.unpack("<4sII", header)
        if magic != b"glTF" or version != 2:
            raise ValueError(f"Invalid GLB v2 signature: {glb_path}")
        chunk_len, chunk_type = struct.unpack("<I4s", f.read(8))
        if chunk_type != b"JSON":
            raise ValueError(f"Missing JSON chunk: {glb_path}")
        gltf = json.loads(f.read(chunk_len))
    all_nodes = {n.get("name", "") for n in gltf.get("nodes", [])}
    return len(gltf.get("meshes", [])), all_nodes


def verify_manifest(
    manifest_path: Path,
    project_root: Path | None = None,
    pipeline_dir: Path | None = None,
    renders_dir: Path | None = None,
    check_orphans: bool = True,
) -> tuple[bool, str, list[str]]:
    manifest_path = manifest_path.expanduser().resolve()
    if not manifest_path.is_file():
        return False, f"Missing manifest: {manifest_path}", [f"Missing manifest: {manifest_path}"]

    assets_dir = manifest_path.parent
    if project_root is None:
        # Infer <project_root>/outputs/web/assets/manifest.json if structured that way, else assets_dir.parent
        project_root = assets_dir.parents[2] if assets_dir.name == "assets" and len(assets_dir.parents) >= 3 else assets_dir.parent
    project_root = project_root.expanduser().resolve()

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assets = manifest.get("assets", {})
    errors: list[str] = []
    manifest_glbs: set[Path] = set()
    manifest_renders: set[Path] = set()
    manifest_scripts: set[Path] = set()
    total_bytes = 0
    total_tris = 0

    for asset_id, meta in assets.items():
        glb_path = (assets_dir / meta["path"]).resolve()
        manifest_glbs.add(glb_path)
        if not glb_path.is_file():
            errors.append(f"[{asset_id}] Missing GLB: {glb_path}")
            continue

        actual_bytes = glb_path.stat().st_size
        total_bytes += actual_bytes
        total_tris += int(meta.get("triangles", 0))
        if "bytes" in meta and actual_bytes != meta["bytes"]:
            errors.append(f"[{asset_id}] Byte size drift: manifest={meta['bytes']} actual={actual_bytes}")

        try:
            mesh_count, node_names = inspect_glb_nodes(glb_path)
            if "meshes" in meta and mesh_count != meta["meshes"]:
                errors.append(f"[{asset_id}] Mesh count drift: manifest={meta['meshes']} actual={mesh_count}")
            missing_nodes = [n for n in meta.get("requiredNodes", []) if n not in node_names]
            if missing_nodes:
                errors.append(f"[{asset_id}] Missing GLB nodes: {missing_nodes}")
        except Exception as exc:
            errors.append(f"[{asset_id}] GLB parse error: {exc}")

        pipeline_rel = meta.get("pipeline")
        if pipeline_rel:
            sp = (project_root / pipeline_rel).resolve()
            manifest_scripts.add(sp)
            if not sp.is_file():
                errors.append(f"[{asset_id}] Missing pipeline script: {sp}")
            else:
                try:
                    py_compile.compile(str(sp), doraise=True)
                except Exception as exc:
                    errors.append(f"[{asset_id}] Pipeline syntax error: {exc}")

        showcase_rel = meta.get("showcase")
        if showcase_rel:
            rp = (project_root / showcase_rel).resolve()
            manifest_renders.add(rp)
            if not rp.is_file():
                errors.append(f"[{asset_id}] Missing showcase render: {rp}")

    if check_orphans:
        for p in assets_dir.rglob("*.glb"):
            if p.resolve() not in manifest_glbs:
                errors.append(f"[ORPHAN GLB] {p.relative_to(assets_dir)}")
        if renders_dir and renders_dir.is_dir():
            for p in renders_dir.rglob("*.png"):
                if p.resolve() not in manifest_renders:
                    errors.append(f"[ORPHAN RENDER] {p.relative_to(renders_dir)}")
        if pipeline_dir and pipeline_dir.is_dir():
            for p in pipeline_dir.rglob("*.py"):
                if p.name in UTILITY_SCRIPTS:
                    try:
                        py_compile.compile(str(p), doraise=True)
                    except Exception as exc:
                        errors.append(f"[UTILITY SYNTAX] {p.name}: {exc}")
                    continue
                if p.resolve() not in manifest_scripts:
                    errors.append(f"[ORPHAN SCRIPT] {p.relative_to(pipeline_dir)}")

    summary = (
        f"manifest_sync v{manifest.get('schemaVersion', 'unknown')} verified {len(assets)} atomic assets "
        f"({total_bytes / (1024 * 1024):.2f} MB, {total_tris:,} tris), "
        f"{len(manifest_scripts)} pipeline scripts, {len(manifest_renders)} renders"
    )
    return len(errors) == 0, summary, errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="校验 3D 原子资产 manifest.json v2 闭环一致性")
    parser.add_argument("--manifest", required=True, help="manifest.json 路径")
    parser.add_argument("--project-root", default=None, help="项目根目录（用于解析 pipeline/showcase 相对路径）")
    parser.add_argument("--pipeline-dir", default=None, help="可选：离线建模脚本目录（用于检测孤儿脚本）")
    parser.add_argument("--renders-dir", default=None, help="可选：渲染预览图目录（用于检测孤儿预览图）")
    parser.add_argument("--no-orphans", action="store_true", help="跳过孤儿文件扫描")
    args = parser.parse_args(argv)

    ok, summary, errors = verify_manifest(
        Path(args.manifest),
        project_root=Path(args.project_root) if args.project_root else None,
        pipeline_dir=Path(args.pipeline_dir) if args.pipeline_dir else None,
        renders_dir=Path(args.renders_dir) if args.renders_dir else None,
        check_orphans=not args.no_orphans,
    )
    if not ok:
        print(f"[FAIL] {len(errors)} integrity errors:")
        for e in errors:
            print(f"  - {e}")
        return 1
    print(f"[PASS] {summary}, 0 orphans.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
