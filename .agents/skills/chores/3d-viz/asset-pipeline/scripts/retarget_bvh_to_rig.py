#!/usr/bin/env python3
"""Retarget standard BVH/FBX mocap (Mixamo / CMU / UE5) onto a rig template and export .anim.glb.

Can be invoked via Python 3 (spawns Blender headless) or inside Blender.
Note: invoking Blender requires prior user confirmation per chores/3d-viz/blender rules.

Usage:
  python3 retarget_bvh_to_rig.py \
    --rig <pipeline>/animations/<rig-id>/rig_template.blend \
    --input /path/to/mocap.bvh \
    --out-dir <web>/animations/<rig-id>/clips \
    --name WalkMocap --id walk_mocap --label "动捕步行" --loop --in-place --ref-speed 1.5
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path


# Canonical humanoid target bone -> ordered alias list (Mixamo, CMU, UE5, generic)
BONE_MAP_MIXAMO: dict[str, tuple[str, ...]] = {
    "Pelvis": ("mixamorig:Hips", "Hips", "pelvis", "Pelvis"),
    "Spine01": ("mixamorig:Spine", "Spine", "spine_01"),
    "Spine02": ("mixamorig:Spine1", "Spine1", "spine_02"),
    "Spine03": ("mixamorig:Spine2", "Spine2", "spine_03"),
    "Chest": ("mixamorig:Spine2", "Spine2", "Chest", "UpperChest"),
    "Neck01": ("mixamorig:Neck", "Neck", "neck_01"),
    "Neck02": ("mixamorig:Neck1", "Neck1", "neck_02"),
    "Head": ("mixamorig:Head", "Head", "head"),
    "Clavicle.L": ("mixamorig:LeftShoulder", "LeftShoulder", "clavicle_l"),
    "UpperArm.L": ("mixamorig:LeftArm", "LeftArm", "upperarm_l"),
    "Forearm.L": ("mixamorig:LeftForeArm", "LeftForeArm", "lowerarm_l"),
    "Hand.L": ("mixamorig:LeftHand", "LeftHand", "hand_l"),
    "ThumbMeta.L": ("mixamorig:LeftHandThumb1", "LeftHandThumb1", "thumb_01_l"),
    "Thumb1.L": ("mixamorig:LeftHandThumb2", "LeftHandThumb2", "thumb_02_l"),
    "Thumb2.L": ("mixamorig:LeftHandThumb3", "LeftHandThumb3", "thumb_03_l"),
    "Index1.L": ("mixamorig:LeftHandIndex1", "LeftHandIndex1", "index_01_l"),
    "Index2.L": ("mixamorig:LeftHandIndex2", "LeftHandIndex2", "index_02_l"),
    "Index3.L": ("mixamorig:LeftHandIndex3", "LeftHandIndex3", "index_03_l"),
    "Middle1.L": ("mixamorig:LeftHandMiddle1", "LeftHandMiddle1", "middle_01_l"),
    "Middle2.L": ("mixamorig:LeftHandMiddle2", "LeftHandMiddle2", "middle_02_l"),
    "Middle3.L": ("mixamorig:LeftHandMiddle3", "LeftHandMiddle3", "middle_03_l"),
    "Ring1.L": ("mixamorig:LeftHandRing1", "LeftHandRing1", "ring_01_l"),
    "Ring2.L": ("mixamorig:LeftHandRing2", "LeftHandRing2", "ring_02_l"),
    "Ring3.L": ("mixamorig:LeftHandRing3", "LeftHandRing3", "ring_03_l"),
    "Pinky1.L": ("mixamorig:LeftHandPinky1", "LeftHandPinky1", "pinky_01_l"),
    "Pinky2.L": ("mixamorig:LeftHandPinky2", "LeftHandPinky2", "pinky_02_l"),
    "Pinky3.L": ("mixamorig:LeftHandPinky3", "LeftHandPinky3", "pinky_03_l"),
    "Clavicle.R": ("mixamorig:RightShoulder", "RightShoulder", "clavicle_r"),
    "UpperArm.R": ("mixamorig:RightArm", "RightArm", "upperarm_r"),
    "Forearm.R": ("mixamorig:RightForeArm", "RightForeArm", "lowerarm_r"),
    "Hand.R": ("mixamorig:RightHand", "RightHand", "hand_r"),
    "ThumbMeta.R": ("mixamorig:RightHandThumb1", "RightHandThumb1", "thumb_01_r"),
    "Thumb1.R": ("mixamorig:RightHandThumb2", "RightHandThumb2", "thumb_02_r"),
    "Thumb2.R": ("mixamorig:RightHandThumb3", "RightHandThumb3", "thumb_03_r"),
    "Index1.R": ("mixamorig:RightHandIndex1", "RightHandIndex1", "index_01_r"),
    "Index2.R": ("mixamorig:RightHandIndex2", "RightHandIndex2", "index_02_r"),
    "Index3.R": ("mixamorig:RightHandIndex3", "RightHandIndex3", "index_03_r"),
    "Middle1.R": ("mixamorig:RightHandMiddle1", "RightHandMiddle1", "middle_01_r"),
    "Middle2.R": ("mixamorig:RightHandMiddle2", "RightHandMiddle2", "middle_02_r"),
    "Middle3.R": ("mixamorig:RightHandMiddle3", "RightHandMiddle3", "middle_03_r"),
    "Ring1.R": ("mixamorig:RightHandRing1", "RightHandRing1", "ring_01_r"),
    "Ring2.R": ("mixamorig:RightHandRing2", "RightHandRing2", "ring_02_r"),
    "Ring3.R": ("mixamorig:RightHandRing3", "RightHandRing3", "ring_03_r"),
    "Pinky1.R": ("mixamorig:RightHandPinky1", "RightHandPinky1", "pinky_01_r"),
    "Pinky2.R": ("mixamorig:RightHandPinky2", "RightHandPinky2", "pinky_02_r"),
    "Pinky3.R": ("mixamorig:RightHandPinky3", "RightHandPinky3", "pinky_03_r"),
    "Thigh.L": ("mixamorig:LeftUpLeg", "LeftUpLeg", "thigh_l"),
    "Shin.L": ("mixamorig:LeftLeg", "LeftLeg", "calf_l"),
    "Foot.L": ("mixamorig:LeftFoot", "LeftFoot", "foot_l"),
    "Toe.L": ("mixamorig:LeftToeBase", "LeftToeBase", "ball_l"),
    "Thigh.R": ("mixamorig:RightUpLeg", "RightUpLeg", "thigh_r"),
    "Shin.R": ("mixamorig:RightLeg", "RightLeg", "calf_r"),
    "Foot.R": ("mixamorig:RightFoot", "RightFoot", "foot_r"),
    "Toe.R": ("mixamorig:RightToeBase", "RightToeBase", "ball_r"),
}

BONE_MAP_CMU: dict[str, tuple[str, ...]] = {
    "Pelvis": ("Hips", "Hip", "root"),
    "Spine01": ("LowerBack", "Spine"),
    "Spine02": ("Spine", "Spine1"),
    "Spine03": ("Spine1", "UpperBack"),
    "Chest": ("Spine1", "Thorax", "Chest"),
    "Neck01": ("Neck",),
    "Neck02": ("Neck1",),
    "Head": ("Head",),
    "Clavicle.L": ("LeftShoulder", "lCollar"),
    "UpperArm.L": ("LeftArm", "lShldr"),
    "Forearm.L": ("LeftForeArm", "lForeArm"),
    "Hand.L": ("LeftHand", "lHand"),
    "Thumb1.L": ("LThumb", "LeftThumb"),
    "Clavicle.R": ("RightShoulder", "rCollar"),
    "UpperArm.R": ("RightArm", "rShldr"),
    "Forearm.R": ("RightForeArm", "rForeArm"),
    "Hand.R": ("RightHand", "rHand"),
    "Thumb1.R": ("RThumb", "RightThumb"),
    "Thigh.L": ("LeftUpLeg", "lThigh", "LHipJoint"),
    "Shin.L": ("LeftLeg", "lShin"),
    "Foot.L": ("LeftFoot", "lFoot"),
    "Toe.L": ("LeftToeBase", "lToe"),
    "Thigh.R": ("RightUpLeg", "rThigh", "RHipJoint"),
    "Shin.R": ("RightLeg", "rShin"),
    "Foot.R": ("RightFoot", "rFoot"),
    "Toe.R": ("RightToeBase", "rToe"),
}


def _in_blender() -> bool:
    try:
        import bpy  # noqa: F401
        return True
    except ImportError:
        return False


def _norm_key(name: str) -> str:
    stripped = name.split(":")[-1]
    return re.sub(r"[^a-z0-9]", "", stripped.lower())


def resolve_bone_mapping(source_bones: list[str], preset: str = "auto") -> dict[str, str]:
    """Match source armature bone names onto canonical humanoid target bones."""
    norm_to_src = {_norm_key(b): b for b in source_bones}
    exact_set = set(source_bones)

    def score_table(table: dict[str, tuple[str, ...]]) -> dict[str, str]:
        matched: dict[str, str] = {}
        for tgt, aliases in table.items():
            for alias in aliases:
                if alias in exact_set:
                    matched[tgt] = alias
                    break
                nk = _norm_key(alias)
                if nk in norm_to_src:
                    matched[tgt] = norm_to_src[nk]
                    break
        return matched

    if preset == "mixamo":
        return score_table(BONE_MAP_MIXAMO)
    if preset == "cmu":
        return score_table(BONE_MAP_CMU)

    m_mix = score_table(BONE_MAP_MIXAMO)
    m_cmu = score_table(BONE_MAP_CMU)
    best = m_mix if len(m_mix) >= len(m_cmu) else m_cmu
    for tgt in set(BONE_MAP_MIXAMO) | set(BONE_MAP_CMU):
        if tgt not in best and _norm_key(tgt) in norm_to_src:
            best[tgt] = norm_to_src[_norm_key(tgt)]
    return best


def _run_in_blender(args: argparse.Namespace) -> int:
    import bpy
    from mathutils import Quaternion, Vector

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from export_anim_clip import MAX_GLB_BYTES, validate_anim_glb

    t0 = time.perf_counter()
    rig_path = Path(args.rig).resolve()
    input_path = Path(args.input).resolve()
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.open_mainfile(filepath=str(rig_path))
    rig = (bpy.data.objects.get(args.armature) if args.armature else None) or next(
        (o for o in bpy.data.objects if o.type == "ARMATURE"), None
    )
    if rig is None:
        raise RuntimeError(f"No target armature found in {rig_path}")

    existing_objs = set(bpy.data.objects)
    ext = input_path.suffix.lower()
    if ext == ".bvh":
        bpy.ops.import_anim.bvh(
            filepath=str(input_path),
            axis_forward="-Z",
            axis_up="Y",
            global_scale=float(args.bvh_scale),
            use_fps_scale=True,
            update_scene_fps=False,
            update_scene_duration=False,
        )
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(input_path), use_anim=True)
    else:
        raise ValueError(f"Unsupported mocap format '{ext}' (expected .bvh or .fbx)")

    new_armatures = [o for o in bpy.data.objects if o not in existing_objs and o.type == "ARMATURE"]
    if not new_armatures:
        raise RuntimeError(f"No armature imported from {input_path}")
    src_rig = new_armatures[0]
    if not src_rig.animation_data or not src_rig.animation_data.action:
        raise RuntimeError(f"Imported mocap {input_path} contains no action")

    src_action = src_rig.animation_data.action
    src_start = int(round(src_action.frame_range[0]))
    src_end = int(round(src_action.frame_range[1]))
    if args.frame_start is not None:
        src_start = max(src_start, int(args.frame_start))
    if args.frame_end is not None:
        src_end = min(src_end, int(args.frame_end))
    if src_end <= src_start:
        raise RuntimeError(f"Invalid frame range {src_start}..{src_end}")

    src_bone_names = [b.name for b in src_rig.data.bones]
    mapping = resolve_bone_mapping(src_bone_names, args.mapping)
    if "Pelvis" not in mapping:
        raise RuntimeError(f"Could not map Pelvis from source bones: {src_bone_names[:12]}")

    # Compute rest-pose world rotations for source & target
    src_world_rot = src_rig.matrix_world.to_quaternion()
    src_rest_world = {
        b.name: (src_world_rot @ b.matrix_local.to_quaternion()).normalized()
        for b in src_rig.data.bones
    }
    deform_bones = [b.name for b in rig.data.bones if b.use_deform]

    # Hip height scale factor for pelvis displacement retargeting
    src_pelvis_rest = src_rig.matrix_world @ src_rig.data.bones[mapping["Pelvis"]].head_local
    tgt_pelvis_rest = rig.matrix_world @ rig.data.bones["Pelvis"].head_local
    hip_scale = (tgt_pelvis_rest.z / max(0.05, abs(src_pelvis_rest.z))) if abs(src_pelvis_rest.z) > 0.05 else 1.0

    # Prepare target action
    for act in list(bpy.data.actions):
        if act != src_action:
            bpy.data.actions.remove(act)
    if rig.animation_data:
        rig.animation_data_clear()
    ad = rig.animation_data_create()
    clip_id = str(args.id or input_path.stem.lower().replace(" ", "_"))
    clip_name = str(args.name or clip_id)
    out_action = bpy.data.actions.new(clip_name)
    ad.action = out_action

    scene = bpy.context.scene
    scene.render.fps = int(args.fps)

    # Order target deform bones topologically (parent before child)
    ordered_bones: list[str] = []
    visited: set[str] = set()

    def visit(bname: str):
        if bname in visited:
            return
        parent = rig.data.bones[bname].parent
        if parent and parent.name in deform_bones:
            visit(parent.name)
        visited.add(bname)
        ordered_bones.append(bname)

    for bname in deform_bones:
        visit(bname)

    # Record per-frame world rotation deltas & pelvis displacement
    n_frames = src_end - src_start + 1
    pelvis_offsets: list[Vector] = []
    bone_local_quats: dict[str, list[Quaternion]] = {b: [] for b in ordered_bones}

    scene.frame_set(src_start)
    bpy.context.view_layer.update()
    pelvis_start_world = src_rig.matrix_world @ src_rig.pose.bones[mapping["Pelvis"]].head

    twist_specs = {
        "UpperArmTwist01": ("UpperArm", 0.40),
        "UpperArmTwist02": ("UpperArm", 0.85),
        "ForearmTwist01": ("Forearm", 0.35),
        "ForearmTwist02": ("Forearm", 0.76),
        "ThighTwist01": ("Thigh", 0.40),
        "ThighTwist02": ("Thigh", 0.85),
        "CalfTwist01": ("Shin", 0.40),
        "CalfTwist02": ("Shin", 0.85),
    }

    for i in range(n_frames):
        scene.frame_set(src_start + i)
        bpy.context.view_layer.update()

        src_pelvis_world = src_rig.matrix_world @ src_rig.pose.bones[mapping["Pelvis"]].head
        disp = (src_pelvis_world - src_pelvis_rest) * hip_scale
        if args.in_place:
            disp.x = (src_pelvis_world.x - pelvis_start_world.x) * hip_scale * 0.25
            disp.y = 0.0
        pelvis_offsets.append(disp)

        world_deltas: dict[str, Quaternion] = {}
        for bname in ordered_bones:
            parent = rig.data.bones[bname].parent
            parent_delta = world_deltas[parent.name] if parent and parent.name in world_deltas else Quaternion()
            if bname in mapping:
                sname = mapping[bname]
                spb = src_rig.pose.bones[sname]
                s_pose_world = (src_world_rot @ spb.matrix.to_quaternion()).normalized()
                delta = (s_pose_world @ src_rest_world[sname].inverted()).normalized()
            elif any(bname.startswith(tp) for tp in twist_specs):
                delta = parent_delta.copy()
            else:
                delta = parent_delta.copy()

            world_deltas[bname] = delta
            bind_q = rig.data.bones[bname].matrix_local.to_quaternion()
            local_q = (bind_q.inverted() @ parent_delta.inverted() @ delta @ bind_q).normalized()
            if bone_local_quats[bname] and local_q.dot(bone_local_quats[bname][-1]) < 0.0:
                local_q.negate()
            bone_local_quats[bname].append(local_q)

    # Optional seamless loop closure over the final ~15% of frames
    if args.loop and n_frames >= 4:
        blend_len = max(2, min(8, n_frames // 6))
        p_diff = pelvis_offsets[0] - pelvis_offsets[-1]
        for k in range(blend_len):
            idx = n_frames - blend_len + k
            alpha = (k + 1) / blend_len
            alpha = alpha * alpha * (3.0 - 2.0 * alpha)
            pelvis_offsets[idx] = pelvis_offsets[idx] + p_diff * alpha
        pelvis_offsets[-1] = pelvis_offsets[0].copy()

        for bname in ordered_bones:
            qs = bone_local_quats[bname]
            q0 = qs[0]
            q_end = qs[-1]
            if q0.dot(q_end) < 0.0:
                q0 = -q0
            for k in range(blend_len):
                idx = n_frames - blend_len + k
                alpha = (k + 1) / blend_len
                alpha = alpha * alpha * (3.0 - 2.0 * alpha)
                qs[idx] = qs[idx].slerp(q0, alpha).normalized()
            qs[-1] = qs[0].copy()

    # Bake keyframes onto target rig
    pelvis_bind_inv = rig.data.bones["Pelvis"].matrix_local.to_quaternion().inverted()
    for i in range(n_frames):
        f = i + 1
        pb_pelvis = rig.pose.bones["Pelvis"]
        pb_pelvis.location = pelvis_bind_inv @ (pelvis_offsets[i] / rig.scale.x)
        pb_pelvis.keyframe_insert(data_path="location", frame=f, group="Pelvis")
        for bname in ordered_bones:
            pb = rig.pose.bones[bname]
            pb.rotation_mode = "QUATERNION"
            pb.rotation_quaternion = bone_local_quats[bname][i]
            pb.keyframe_insert(data_path="rotation_quaternion", frame=f, group=bname)

    # Remove imported source objects and actions
    for obj in list(bpy.data.objects):
        if obj not in existing_objs:
            bpy.data.objects.remove(obj, do_unlink=True)
    if src_action.name in bpy.data.actions:
        bpy.data.actions.remove(src_action)

    scene.frame_start = 1
    scene.frame_end = n_frames
    scene.frame_set(1)
    bpy.context.view_layer.update()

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

    ref_glb = Path(args.ref_glb).resolve() if args.ref_glb else None
    val = validate_anim_glb(
        glb_path=glb_out,
        expected_clip_name=clip_name,
        expected_bones=deform_bones,
        expect_loop=bool(args.loop),
        ref_glb_path=ref_glb,
        max_bytes=int(args.max_bytes if args.max_bytes is not None else MAX_GLB_BYTES),
    )
    sha12 = hashlib.sha256(glb_out.read_bytes()).hexdigest()[:12]
    meta_out = {
        "schema": "viz3d.anim-clip/1.0",
        "id": clip_id,
        "name": clip_name,
        "label": str(args.label or clip_name),
        "rigId": str(rig.get("rigId") or out_dir.parent.name),
        "file": glb_out.name,
        "rev": sha12,
        "bytes": val["bytes"],
        "duration": val["duration"],
        "fps": int(args.fps),
        "frames": n_frames - 1,
        "loop": bool(args.loop),
        "layer": str(args.layer),
        "refSpeed": float(args.ref_speed),
        "overrideEmbedded": bool(args.override_embedded),
        "source": f"mocap-retarget:{input_path.name} ({len(mapping)} bones mapped)",
        "tags": [t.strip() for t in str(args.tags).split(",") if t.strip()],
        "validation": val,
    }
    json_out = out_dir / f"{clip_id}.anim.json"
    json_out.write_text(json.dumps(meta_out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    dt = time.perf_counter() - t0
    print(
        f"[OK] Retargeted {input_path.name} -> {glb_out.name} "
        f"({len(mapping)} mapped bones, {val['bytes'] / 1024:.1f} KB, dur={val['duration']:.3f}s) in {dt:.2f}s",
        flush=True,
    )
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Retarget BVH/FBX mocap onto a rig template and export .anim.glb.")
    parser.add_argument("--rig", required=True, help="Path to rig_template.blend")
    parser.add_argument("--input", required=True, help="Path to source .bvh or .fbx file")
    parser.add_argument("--out-dir", required=True, help="Output clips directory")
    parser.add_argument("--name", required=True, help="Clip name (e.g. Walk)")
    parser.add_argument("--id", default="", help="Clip filename slug (defaults to lowercased name)")
    parser.add_argument("--label", default="", help="Human-readable label")
    parser.add_argument("--mapping", choices=("auto", "mixamo", "cmu"), default="auto")
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--bvh-scale", type=float, default=0.01, help="Global scale when importing cm-based BVH")
    parser.add_argument("--frame-start", type=int, default=None)
    parser.add_argument("--frame-end", type=int, default=None)
    parser.add_argument("--loop", action="store_true", help="Enforce seamless loop closure")
    parser.add_argument("--in-place", action="store_true", help="Zero forward Y drift for locomotion loops")
    parser.add_argument("--ref-speed", type=float, default=0.0, help="Reference locomotion speed (m/s)")
    parser.add_argument("--layer", choices=("base", "upper", "full"), default="base")
    parser.add_argument("--override-embedded", action="store_true", default=True)
    parser.add_argument("--no-override-embedded", action="store_false", dest="override_embedded")
    parser.add_argument("--tags", default="mocap,retarget")
    parser.add_argument("--armature", default="", help="Optional target armature name (defaults to first ARMATURE)")
    parser.add_argument("--ref-glb", default="", help="Optional reference character GLB for joint parity check")
    parser.add_argument("--max-bytes", type=int, default=300 * 1024, help="Max byte budget per .anim.glb")
    parser.add_argument("--blender", default="blender")
    return parser


def main(argv: list[str] | None = None) -> int:
    if _in_blender():
        raw_argv = (sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []) if argv is None else argv
        args = _build_parser().parse_args(raw_argv)
        return _run_in_blender(args)

    raw_argv = sys.argv[1:] if argv is None else argv
    args = _build_parser().parse_args(raw_argv)
    blender_bin = shutil.which(args.blender) or args.blender
    cmd = [
        blender_bin,
        "--background",
        "--python-exit-code",
        "1",
        "--python",
        str(Path(__file__).resolve()),
        "--",
    ] + raw_argv
    proc = subprocess.run(cmd)
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
