#!/usr/bin/env python3
"""Standalone single-clip zero-mesh animation exporter & validator for decoupled rig libraries.

Can be invoked either directly with Python 3 (spawns Blender headless automatically)
or inside Blender (`blender --background --python export_anim_clip.py -- ...`).

Note: invoking Blender requires prior user confirmation per chores/3d-viz/blender rules.

Usage:
  python3 export_anim_clip.py \
    --rig <pipeline>/animations/<rig-id>/rig_template.blend \
    --script <pipeline>/animations/<rig-id>/walk.py \
    --out-dir <web>/animations/<rig-id>/clips \
    [--armature <ArmatureName>] [--ref-glb <web>/assets/<char>.glb]
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path
from typing import Any


MAX_GLB_BYTES = 300 * 1024
LOOP_EPSILON = 1e-5


def _in_blender() -> bool:
    try:
        import bpy  # noqa: F401
        return True
    except ImportError:
        return False


def _parse_glb(glb_path: Path) -> tuple[dict[str, Any], bytes]:
    raw = glb_path.read_bytes()
    if len(raw) < 20 or raw[:4] != b"glTF":
        raise ValueError(f"Not a valid GLB file: {glb_path}")
    json_len, json_type = struct.unpack_from("<II", raw, 12)
    if json_type != 0x4E4F534A:
        raise ValueError(f"Unexpected first chunk type in {glb_path}")
    doc = json.loads(raw[20 : 20 + json_len].decode("utf-8"))
    bin_offset = 20 + json_len
    bin_data = b""
    if bin_offset + 8 <= len(raw):
        bin_len, bin_type = struct.unpack_from("<II", raw, bin_offset)
        if bin_type == 0x004E4942:
            bin_data = raw[bin_offset + 8 : bin_offset + 8 + bin_len]
    return doc, bin_data


def _rewrite_glb_json(glb_path: Path, doc: dict[str, Any]) -> None:
    raw = glb_path.read_bytes()
    json_len, json_type = struct.unpack_from("<II", raw, 12)
    tail = raw[20 + json_len :]
    header = json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    header += b" " * (-len(header) % 4)
    total_len = 20 + len(header) + len(tail)
    glb_path.write_bytes(
        b"glTF" + struct.pack("<IIII", 2, total_len, len(header), json_type) + header + tail
    )


def _read_accessor_floats(doc: dict[str, Any], bin_data: bytes, acc_idx: int) -> tuple[int, list[tuple[float, ...]]]:
    acc = doc["accessors"][acc_idx]
    bv = doc["bufferViews"][acc["bufferView"]]
    comp_type = acc["componentType"]
    if comp_type != 5126:  # FLOAT
        raise ValueError(f"Expected FLOAT accessor (5126), got {comp_type} at accessor {acc_idx}")
    type_counts = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
    ncomp = type_counts[acc["type"]]
    count = acc["count"]
    base = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = bv.get("byteStride", ncomp * 4)
    fmt = f"<{ncomp}f"
    rows = [struct.unpack_from(fmt, bin_data, base + i * stride) for i in range(count)]
    return ncomp, rows


def validate_anim_glb(
    glb_path: Path,
    expected_clip_name: str,
    expected_bones: list[str],
    expect_loop: bool,
    ref_glb_path: Path | None = None,
    max_bytes: int = MAX_GLB_BYTES,
) -> dict[str, Any]:
    """Validate exported .anim.glb for zero meshes, exact deform bones, 0 NaN, loop closure, and optional ref parity."""
    size_bytes = glb_path.stat().st_size
    if max_bytes > 0 and size_bytes >= max_bytes:
        raise RuntimeError(f"GLB size {size_bytes} bytes exceeds {max_bytes} byte budget")

    doc, bin_data = _parse_glb(glb_path)
    meshes = doc.get("meshes", [])
    if len(meshes) != 0:
        raise RuntimeError(f"Expected 0 meshes in .anim.glb, got {len(meshes)}")

    anims = doc.get("animations", [])
    if len(anims) != 1:
        raise RuntimeError(f"Expected exactly 1 animation in .anim.glb, got {len(anims)}")

    anim = anims[0]
    if anim.get("name") != expected_clip_name:
        anim["name"] = expected_clip_name
        _rewrite_glb_json(glb_path, doc)
        size_bytes = glb_path.stat().st_size
        doc, bin_data = _parse_glb(glb_path)
        anim = doc["animations"][0]

    nodes = doc.get("nodes", [])
    node_names = {n.get("name") for n in nodes if "name" in n}
    expected_set = set(expected_bones)
    missing_nodes = sorted(expected_set - node_names)
    if missing_nodes:
        raise RuntimeError(f"Missing {len(missing_nodes)} bones in GLB nodes: {missing_nodes[:10]}")

    target_bones: set[str] = set()
    nan_count = 0
    max_pos_loop_err = 0.0
    max_rot_loop_err = 0.0
    max_scale_loop_err = 0.0
    max_time = 0.0
    frame_samples = 0

    for ch in anim["channels"]:
        node_idx = ch["target"]["node"]
        node_name = nodes[node_idx].get("name", "")
        path = ch["target"]["path"]
        target_bones.add(node_name)

        sampler = anim["samplers"][ch["sampler"]]
        _, times = _read_accessor_floats(doc, bin_data, sampler["input"])
        _, vals = _read_accessor_floats(doc, bin_data, sampler["output"])

        for row in times:
            if not math.isfinite(row[0]):
                nan_count += 1
        for row in vals:
            for v in row:
                if not math.isfinite(v):
                    nan_count += 1

        if times:
            max_time = max(max_time, times[-1][0])
            frame_samples = max(frame_samples, len(times))

        if expect_loop and len(vals) >= 2:
            v0, v1 = vals[0], vals[-1]
            if path == "rotation":
                # Account for double-cover q == -q on S^3
                dot = sum(a * b for a, b in zip(v0, v1))
                sign = -1.0 if dot < 0.0 else 1.0
                err = max(abs(a - sign * b) for a, b in zip(v0, v1))
                max_rot_loop_err = max(max_rot_loop_err, err)
            elif path == "translation":
                err = math.sqrt(sum((a - b) ** 2 for a, b in zip(v0, v1)))
                max_pos_loop_err = max(max_pos_loop_err, err)
            elif path == "scale":
                err = max(abs(a - b) for a, b in zip(v0, v1))
                max_scale_loop_err = max(max_scale_loop_err, err)

    missing_targets = sorted(expected_set - target_bones)
    unknown_targets = sorted(target_bones - expected_set)
    if missing_targets:
        raise RuntimeError(f"Animation missing {len(missing_targets)} bone channels: {missing_targets[:10]}")
    if unknown_targets:
        raise RuntimeError(f"Animation has unexpected non-deform targets: {unknown_targets[:10]}")
    if nan_count > 0:
        raise RuntimeError(f"Found {nan_count} NaN/Inf values in animation buffers")

    max_loop_err = max(max_pos_loop_err, max_rot_loop_err, max_scale_loop_err)
    if expect_loop and max_loop_err >= LOOP_EPSILON:
        raise RuntimeError(
            f"Loop closure error {max_loop_err:.3e} >= {LOOP_EPSILON:.1e} "
            f"(pos={max_pos_loop_err:.3e}, rot={max_rot_loop_err:.3e}, scale={max_scale_loop_err:.3e})"
        )

    ref_parity = None
    if ref_glb_path is not None and ref_glb_path.is_file():
        ref_doc, _ = _parse_glb(ref_glb_path)
        ref_joints = {ref_doc["nodes"][i]["name"] for i in ref_doc["skins"][0]["joints"]}
        unmatched = sorted(target_bones - ref_joints)
        if unmatched:
            raise RuntimeError(f"Targets not found in reference GLB {ref_glb_path}: {unmatched[:10]}")
        ref_parity = {
            "refGlb": ref_glb_path.name,
            "matchedJoints": len(target_bones & ref_joints),
            "totalRefJoints": len(ref_joints),
        }

    return {
        "meshes": 0,
        "bones": len(target_bones),
        "channels": len(anim["channels"]),
        "samples": frame_samples,
        "duration": round(max_time, 6),
        "nanCount": 0,
        "maxLoopErr": float(f"{max_loop_err:.3e}"),
        "maxPosLoopErr": float(f"{max_pos_loop_err:.3e}"),
        "maxRotLoopErr": float(f"{max_rot_loop_err:.3e}"),
        "bytes": size_bytes,
        "refParity": ref_parity,
    }


def _load_clip_module(script_path: Path):
    script_dir = str(script_path.parent.resolve())
    if script_dir not in sys.path:
        sys.path.insert(0, script_dir)
    spec = importlib.util.spec_from_file_location(f"anim_clip_{script_path.stem}", str(script_path))
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not load clip script: {script_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _run_in_blender(args: argparse.Namespace) -> int:
    import bpy

    t0 = time.perf_counter()
    rig_path = Path(args.rig).resolve()
    script_path = Path(args.script).resolve()
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.open_mainfile(filepath=str(rig_path))
    rig = (bpy.data.objects.get(args.armature) if args.armature else None) or next(
        (o for o in bpy.data.objects if o.type == "ARMATURE"), None
    )
    if rig is None:
        raise RuntimeError(f"No armature found in {rig_path}")

    # Strip any stray actions so only the newly generated clip is exported
    for act in list(bpy.data.actions):
        bpy.data.actions.remove(act)
    if rig.animation_data:
        rig.animation_data_clear()

    mod = _load_clip_module(script_path)
    if not hasattr(mod, "build_clip"):
        raise AttributeError(f"Clip script {script_path} must define build_clip(rig)")

    result = mod.build_clip(rig)
    if isinstance(result, tuple):
        action, meta = result
    else:
        action = result
        meta = dict(getattr(mod, "CLIP_META", {}))

    if action is None:
        raise RuntimeError(f"build_clip(rig) in {script_path} returned None")

    clip_id = str(meta.get("id") or script_path.stem).strip()
    clip_name = str(meta.get("name") or action.name or clip_id).strip()
    fps = int(meta.get("fps") or bpy.context.scene.render.fps or 30)
    loop = bool(meta.get("loop", True))
    frame_start = int(meta.get("frameStart", 1))
    frame_end = int(meta.get("frameEnd", round(action.frame_range[1])))

    action.name = clip_name
    ad = rig.animation_data_create()
    ad.action = action
    bpy.context.scene.render.fps = fps
    bpy.context.scene.frame_start = frame_start
    bpy.context.scene.frame_end = frame_end
    bpy.context.scene.frame_set(frame_start)
    bpy.context.view_layer.update()

    # Select only the armature
    bpy.ops.object.select_all(action="DESELECT")
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig

    glb_out = out_dir / f"{clip_id}.anim.glb"
    bpy.ops.export_scene.gltf(
        filepath=str(glb_out),
        export_format="GLB",
        use_selection=True,
        export_animations=True,
        export_animation_mode="ACTIONS",
        export_anim_single_armature=True,
        export_force_sampling=True,
        export_anim_slide_to_zero=True,
        export_frame_range=True,
        export_optimize_animation_size=True,
        export_optimize_animation_keep_anim_armature=True,
        export_def_bones=True,
        export_armature_object_remove=False,
        export_apply=False,
        export_cameras=False,
        export_lights=False,
        export_morph=False,
    )

    deform_bones = [b.name for b in rig.data.bones if b.use_deform]
    ref_glb = Path(args.ref_glb).resolve() if args.ref_glb else None
    val = validate_anim_glb(
        glb_path=glb_out,
        expected_clip_name=clip_name,
        expected_bones=deform_bones,
        expect_loop=loop,
        ref_glb_path=ref_glb,
        max_bytes=int(args.max_bytes),
    )

    sha12 = hashlib.sha256(glb_out.read_bytes()).hexdigest()[:12]
    rig_id = str(meta.get("rigId") or rig.get("rigId") or out_dir.parent.name)
    meta_out = {
        "schema": "viz3d.anim-clip/1.0",
        "id": clip_id,
        "name": clip_name,
        "label": str(meta.get("label") or clip_name),
        "rigId": rig_id,
        "file": glb_out.name,
        "rev": sha12,
        "bytes": val["bytes"],
        "duration": round(float(meta.get("duration") or val["duration"]), 6),
        "fps": fps,
        "frames": int(frame_end - frame_start),
        "loop": loop,
        "layer": str(meta.get("layer") or "base"),
        "refSpeed": float(meta.get("refSpeed", 0.0)),
        "overrideEmbedded": bool(meta.get("overrideEmbedded", True)),
        "source": str(meta.get("source") or f"blender-procedural:{script_path.name}"),
        "tags": list(meta.get("tags") or []),
        "validation": val,
    }
    json_out = out_dir / f"{clip_id}.anim.json"
    json_out.write_text(json.dumps(meta_out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    dt = time.perf_counter() - t0
    print(
        f"[OK] Exported {glb_out.name} ({val['bytes'] / 1024:.1f} KB, {val['bones']} bones, "
        f"{val['channels']} ch, dur={val['duration']:.3f}s, loopErr={val['maxLoopErr']:.2e}, "
        f"rev={sha12}) in {dt:.2f}s",
        flush=True,
    )
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Export a single zero-mesh .anim.glb clip from a rig template.")
    parser.add_argument("--rig", required=True, help="Path to rig_template.blend")
    parser.add_argument("--script", required=True, help="Path to clip authoring script (.py) defining build_clip(rig)")
    parser.add_argument("--out-dir", required=True, help="Output directory for <id>.anim.glb and <id>.anim.json")
    parser.add_argument("--armature", default="", help="Optional armature object name (defaults to first ARMATURE)")
    parser.add_argument("--ref-glb", default="", help="Optional reference character GLB for joint parity check")
    parser.add_argument("--max-bytes", type=int, default=MAX_GLB_BYTES, help="Max byte budget per .anim.glb")
    parser.add_argument("--blender", default="blender", help="Blender executable path when launched via python3")
    return parser


def main(argv: list[str] | None = None) -> int:
    if _in_blender():
        raw_argv = (sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []) if argv is None else argv
        args = _build_parser().parse_args(raw_argv)
        return _run_in_blender(args)

    args, extra = _build_parser().parse_known_args(argv)
    blender_bin = shutil.which(args.blender) or args.blender
    cmd = [
        blender_bin,
        "--background",
        "--python-exit-code",
        "1",
        "--python",
        str(Path(__file__).resolve()),
        "--",
        "--rig",
        str(Path(args.rig).resolve()),
        "--script",
        str(Path(args.script).resolve()),
        "--out-dir",
        str(Path(args.out_dir).resolve()),
        "--max-bytes",
        str(int(args.max_bytes)),
    ]
    if args.armature:
        cmd.extend(["--armature", args.armature])
    if args.ref_glb:
        cmd.extend(["--ref-glb", str(Path(args.ref_glb).resolve())])
    cmd.extend(extra)
    proc = subprocess.run(cmd)
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
