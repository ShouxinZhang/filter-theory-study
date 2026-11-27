#!/usr/bin/env python3
"""
split_atomic_glbs.py — 通用 JSON 规格驱动的无损 GLB 原子拆包与 manifest.json v2 生成器
需在 Blender 内置 Python 环境中执行:
  blender --background --python split_atomic_glbs.py -- --spec split_spec.json --assets-dir <dir> --manifest <path>
"""
from __future__ import annotations

import argparse
import json
import math
import shutil
import struct
import sys
from pathlib import Path

import bpy


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def collect_hierarchy(objs):
    out = set()
    stack = list(objs)
    while stack:
        o = stack.pop()
        if o in out:
            continue
        out.add(o)
        for ch in o.children:
            stack.append(ch)
    return out


def compute_glb_stats(glb_path: Path):
    with glb_path.open("rb") as f:
        magic, ver, _length = struct.unpack("<4sII", f.read(12))
        if magic != b"glTF" or ver != 2:
            raise ValueError(f"Invalid GLB: {glb_path}")
        clen, ctype = struct.unpack("<I4s", f.read(8))
        if ctype != b"JSON":
            raise ValueError(f"Missing JSON chunk: {glb_path}")
        gltf = json.loads(f.read(clen))

    roots = []
    if gltf.get("scenes"):
        for idx in gltf["scenes"][0].get("nodes", []):
            roots.append(gltf["nodes"][idx].get("name", f"node_{idx}"))

    accessors = gltf.get("accessors", [])
    total_tris = 0
    for mesh in gltf.get("meshes", []):
        for prim in mesh.get("primitives", []):
            if prim.get("mode", 4) != 4:
                continue
            if "indices" in prim:
                total_tris += accessors[prim["indices"]]["count"] // 3
            elif "POSITION" in prim.get("attributes", {}):
                total_tris += accessors[prim["attributes"]["POSITION"]]["count"] // 3

    return {
        "bytes": glb_path.stat().st_size,
        "meshes": len(gltf.get("meshes", [])),
        "triangles": total_tris,
        "requiredNodes": roots,
        "animations": [a.get("name", f"clip_{i}") for i, a in enumerate(gltf.get("animations", []))],
    }


def measure_scene_bbox_yup(objs):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    min_x = min_y = min_z = math.inf
    max_x = max_y = max_z = -math.inf
    found_mesh = False
    for obj in objs:
        if obj.type != "MESH":
            continue
        found_mesh = True
        eval_obj = obj.evaluated_get(depsgraph)
        mesh = eval_obj.to_mesh()
        mat = obj.matrix_world
        for v in mesh.vertices:
            wp = mat @ v.co
            gx, gy, gz = wp.x, wp.z, -wp.y
            min_x, min_y, min_z = min(min_x, gx), min(min_y, gy), min(min_z, gz)
            max_x, max_y, max_z = max(max_x, gx), max(max_y, gy), max(max_z, gz)
        eval_obj.to_mesh_clear()
    if not found_mesh:
        return {"w": 0.0, "h": 0.0, "d": 0.0, "minY": 0.0}
    return {
        "w": round(max_x - min_x, 3),
        "h": round(max_y - min_y, 3),
        "d": round(max_z - min_z, 3),
        "minY": round(min_y, 3),
    }


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="无损拆包合包 GLB 为单物种原子 GLB 并生成 manifest.json v2")
    parser.add_argument("--spec", required=True, help="JSON 拆包规格文件路径")
    parser.add_argument("--assets-dir", required=True, help="运行期 assets 根目录")
    parser.add_argument("--manifest", default=None, help="输出 manifest.json 路径（默认 <assets-dir>/manifest.json）")
    parser.add_argument("--clean-bundles", action="store_true", help="拆包完成后删除已被替代的旧合包 GLB")
    return parser.parse_args(argv)


def main():
    args = parse_args()
    assets_dir = Path(args.assets_dir).expanduser().resolve()
    manifest_path = Path(args.manifest).expanduser().resolve() if args.manifest else assets_dir / "manifest.json"
    spec_doc = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    items = spec_doc.get("items", [])

    by_source = {}
    for item in items:
        by_source.setdefault(item["sourceBundle"], []).append(item)

    manifest_assets = {}
    legacy_to_clean = set()

    for src_rel, group in by_source.items():
        src_path = assets_dir / src_rel
        clear_scene()
        bpy.ops.import_scene.gltf(filepath=str(src_path))

        for item in group:
            asset_id = item["id"]
            target_rel = item["targetPath"]
            target_path = assets_dir / target_rel
            target_path.parent.mkdir(parents=True, exist_ok=True)
            root_names = item.get("rootNodes")

            if not root_names:
                if src_path.resolve() != target_path.resolve():
                    shutil.copy2(src_path, target_path)
                    legacy_to_clean.add(src_path)
                selected_objs = list(bpy.context.scene.objects)
            else:
                roots = [bpy.data.objects[rn] for rn in root_names]
                selected_objs = list(collect_hierarchy(roots))
                bpy.ops.object.select_all(action="DESELECT")
                for o in selected_objs:
                    o.select_set(True)
                bpy.context.view_layer.objects.active = roots[0]
                bpy.ops.export_scene.gltf(
                    filepath=str(target_path),
                    export_format="GLB",
                    use_selection=True,
                    export_yup=True,
                    export_apply=False,
                    export_texcoords=True,
                    export_normals=True,
                    export_materials="EXPORT",
                    export_cameras=False,
                    export_lights=False,
                )
                legacy_to_clean.add(src_path)

            bbox = measure_scene_bbox_yup(selected_objs)
            gstats = compute_glb_stats(target_path)
            manifest_assets[asset_id] = {
                "id": asset_id,
                "name": item.get("name", asset_id),
                "category": item.get("category", "general"),
                "subcategory": item.get("subcategory", "default"),
                "path": target_rel,
                "url": f"./assets/{target_rel}",
                "bytes": gstats["bytes"],
                "meshes": gstats["meshes"],
                "triangles": gstats["triangles"],
                "bboxMeters": bbox,
                "requiredNodes": gstats["requiredNodes"],
                "animations": gstats["animations"],
                "tags": item.get("tags", []),
                "pipeline": item.get("pipeline"),
                "showcase": item.get("showcase"),
                "description": item.get("description", ""),
            }

    manifest = {
        "schemaVersion": "2.0.0",
        "baseUrl": "./assets",
        "totalAssets": len(manifest_assets),
        "categories": spec_doc.get("categories", []),
        "assets": {it["id"]: manifest_assets[it["id"]] for it in items},
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.clean_bundles:
        targets = {(assets_dir / it["targetPath"]).resolve() for it in items}
        for lp in legacy_to_clean:
            if lp.resolve() not in targets and lp.exists():
                lp.unlink()

    print(f"[DONE] Split {len(manifest_assets)} atomic GLBs -> {manifest_path}")


if __name__ == "__main__":
    main()
