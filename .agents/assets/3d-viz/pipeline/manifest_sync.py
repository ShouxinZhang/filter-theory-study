#!/usr/bin/env python3
"""
manifest_sync.py — 原子 3D 资产清单 v2.0.0 与离线管线一致性校验器
校验闭环: outputs/web/assets/manifest.json <-> 41 份原子 GLB 节点契约 <-> 40 份原子 pipeline/*.py <-> renders
"""
from __future__ import annotations

import json
import py_compile
import struct
import sys
from pathlib import Path

TASK_ROOT = Path(__file__).resolve().parent.parent
WEB_ASSETS = TASK_ROOT / "outputs" / "web" / "assets"
MANIFEST_PATH = WEB_ASSETS / "manifest.json"
RENDERS_ROOT = TASK_ROOT / "outputs" / "renders"
PIPELINE_ROOT = TASK_ROOT / "pipeline"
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


def main() -> int:
    if not MANIFEST_PATH.exists():
        print(f"[FAIL] Missing manifest: {MANIFEST_PATH}")
        return 1

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    assets = manifest.get("assets", {})
    errors: list[str] = []
    manifest_glbs: set[Path] = set()
    manifest_renders: set[Path] = set()
    manifest_scripts: set[Path] = set()

    total_bytes = 0
    total_tris = 0
    for asset_id, meta in assets.items():
        glb_path = WEB_ASSETS / meta["path"]
        manifest_glbs.add(glb_path.resolve())
        if not glb_path.exists():
            errors.append(f"[{asset_id}] Missing GLB: {glb_path}")
            continue

        actual_bytes = glb_path.stat().st_size
        total_bytes += actual_bytes
        total_tris += int(meta.get("triangles", 0))
        if actual_bytes != meta.get("bytes"):
            errors.append(f"[{asset_id}] Byte size drift: manifest={meta.get('bytes')} actual={actual_bytes}")

        try:
            mesh_count, node_names = inspect_glb_nodes(glb_path)
            if mesh_count != meta.get("meshes"):
                errors.append(f"[{asset_id}] Mesh count drift: manifest={meta.get('meshes')} actual={mesh_count}")
            missing_nodes = [n for n in meta.get("requiredNodes", []) if n not in node_names]
            if missing_nodes:
                errors.append(f"[{asset_id}] Missing GLB nodes: {missing_nodes}")
        except Exception as exc:
            errors.append(f"[{asset_id}] GLB parse error: {exc}")

        pipeline_rel = meta.get("pipeline")
        if pipeline_rel:
            sp = TASK_ROOT / pipeline_rel
            manifest_scripts.add(sp.resolve())
            if not sp.exists():
                errors.append(f"[{asset_id}] Missing pipeline script: {sp}")
            else:
                try:
                    py_compile.compile(str(sp), doraise=True)
                except Exception as exc:
                    errors.append(f"[{asset_id}] Pipeline syntax error: {exc}")

        showcase_rel = meta.get("showcase")
        if showcase_rel:
            rp = TASK_ROOT / showcase_rel
            manifest_renders.add(rp.resolve())
            if not rp.exists():
                errors.append(f"[{asset_id}] Missing showcase render: {rp}")

    # Compile all _common.py and utility scripts too, and detect orphan files
    for p in WEB_ASSETS.rglob("*.glb"):
        if p.resolve() not in manifest_glbs:
            errors.append(f"[ORPHAN GLB] {p.relative_to(TASK_ROOT)}")
    for p in RENDERS_ROOT.rglob("*.png"):
        if p.resolve() not in manifest_renders:
            errors.append(f"[ORPHAN RENDER] {p.relative_to(TASK_ROOT)}")
    for p in PIPELINE_ROOT.rglob("*.py"):
        if p.name in UTILITY_SCRIPTS:
            try:
                py_compile.compile(str(p), doraise=True)
            except Exception as exc:
                errors.append(f"[UTILITY SYNTAX] {p.relative_to(TASK_ROOT)}: {exc}")
            continue
        if p.resolve() not in manifest_scripts:
            errors.append(f"[ORPHAN SCRIPT] {p.relative_to(TASK_ROOT)}")

    if errors:
        print(f"[FAIL] {len(errors)} integrity errors found:")
        for e in errors:
            print(f"  - {e}")
        return 1

    print(
        f"[PASS] manifest_sync v{manifest.get('schemaVersion')} verified {len(assets)} atomic assets "
        f"({total_bytes / (1024 * 1024):.2f} MB, {total_tris:,} tris), "
        f"{len(manifest_scripts)} atomic pipeline scripts, "
        f"{len(manifest_renders)} showcase renders, 0 orphans."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
