#!/usr/bin/env python3
"""
manifest_sync.py — 通用原子 3D 资产清单 (manifest.json v2.0.0) 一致性校验器
校验闭环: manifest.json <-> GLB 二进制头/网格数/requiredNodes 契约 <-> 离线脚本语法 <-> 渲染图 <-> 0 孤儿
"""
from __future__ import annotations

import argparse
import json
import py_compile
import sys
import struct
from pathlib import Path

from composition import check_composition, read_glb_json

UTILITY_SCRIPTS = {"build_registry.py", "composition.py", "manifest_sync.py", "split_atomic_glbs.py", "_common.py"}


def inspect_glb_nodes(glb_path: Path) -> tuple[int, set[str]]:
    gltf = read_glb_json(glb_path)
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
        # Support both <mount>/assets/manifest.json and <task>/outputs/web/assets/manifest.json
        if (assets_dir.parent / "pipeline").is_dir() or (assets_dir.parent / "renders").is_dir():
            project_root = assets_dir.parent
        elif len(assets_dir.parents) >= 3 and assets_dir.parents[1].name == "outputs":
            project_root = assets_dir.parents[2]
        else:
            project_root = assets_dir.parent
    project_root = project_root.expanduser().resolve()

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assets = manifest.get("assets", {})
    errors: list[str] = []
    manifest_glbs: set[Path] = set()
    manifest_renders: set[Path] = set()
    manifest_scripts: set[Path] = set()
    total_bytes = 0
    total_tris = 0

    geometry_cache = {}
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

        if "composition" in meta:
            try:
                parts, thumbnails = check_composition(meta["composition"], assets_dir, geometry_cache)
                manifest_glbs.update(parts)
                manifest_renders.update(thumbnails)
            except (OSError, ValueError, TypeError, KeyError, AttributeError, struct.error) as exc:
                errors.append(f"[{asset_id}] Composition invalid: {exc}")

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


def default_mount_manifest() -> Path:
    cur = Path(__file__).resolve()
    while cur != cur.parent and not (cur / ".git").exists():
        cur = cur.parent
    return cur / ".agents" / "assets" / "3d-viz" / "assets" / "manifest.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="校验 3D 原子资产 manifest.json v2 闭环一致性")
    parser.add_argument("--manifest", default=None, help="manifest.json 路径（默认挂载 .agents/assets/3d-viz/assets/manifest.json）")
    parser.add_argument("--project-root", default=None, help="项目根目录（用于解析 pipeline/showcase 相对路径）")
    parser.add_argument("--pipeline-dir", default=None, help="可选：离线建模脚本目录（默认自动检测）")
    parser.add_argument("--renders-dir", default=None, help="可选：渲染预览图目录（默认自动检测）")
    parser.add_argument("--no-orphans", action="store_true", help="跳过孤儿文件扫描")
    args = parser.parse_args(argv)

    mpath = Path(args.manifest) if args.manifest else default_mount_manifest()
    inferred_root = Path(args.project_root) if args.project_root else None
    pdir = Path(args.pipeline_dir) if args.pipeline_dir else (mpath.parent.parent / "pipeline" if (mpath.parent.parent / "pipeline").is_dir() else None)
    rdir = Path(args.renders_dir) if args.renders_dir else (mpath.parent.parent / "renders" if (mpath.parent.parent / "renders").is_dir() else None)

    ok, summary, errors = verify_manifest(
        mpath,
        project_root=inferred_root,
        pipeline_dir=pdir,
        renders_dir=rdir,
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
