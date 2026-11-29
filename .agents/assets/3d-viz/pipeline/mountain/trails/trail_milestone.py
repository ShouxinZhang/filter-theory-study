#!/usr/bin/env python3
"""Build atomic LHS_Trail_Milestone GLB asset (高程里程石碑)."""

import math
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

from _common import (
    ATLAS_TILES,
    TASK_DIR,
    add_3d_text_into_bmesh,
    add_box,
    add_chamfered_rect_prism,
    add_tapered_prism,
    add_tube_segment,
    assign_tile_box_uv,
    build_unified_atlas_material,
    clear_scene,
    export_glb,
    finalize_prop_mesh,
    generate_atlas_textures,
    parse_args,
)

GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/mountain/trails/trail_milestone.glb")


def build_lhs_trail_milestone(atlas_mat):
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")

    # 1. Deep buried stone foundation pier (z = -0.45 .. 0.00 m)
    add_chamfered_rect_prism(bm, uv, -0.45, 0.00, 0.72, 0.40, 0.72, 0.40, 0.03, 0.03, "granite_dark")

    # 2. Stepped chamfered granite base plinth (z = 0.00 .. 0.18 m)
    add_chamfered_rect_prism(bm, uv, 0.00, 0.10, 0.72, 0.40, 0.70, 0.38, 0.04, 0.04, "granite_dark")
    add_chamfered_rect_prism(bm, uv, 0.10, 0.18, 0.64, 0.33, 0.60, 0.29, 0.04, 0.035, "granite_light")

    # 3. Carved Lingnan Granite Stele Monolith (z = 0.18 .. 1.25 m exact)
    # Recessed bronze reveal collar at base of stele
    add_chamfered_rect_prism(bm, uv, 0.18, 0.215, 0.56, 0.25, 0.56, 0.25, 0.03, 0.03, "bronze_dark")
    # Main upright dressed granite monolith body (z = 0.215 .. 1.08 m)
    add_chamfered_rect_prism(bm, uv, 0.215, 1.08, 0.55, 0.24, 0.52, 0.22, 0.04, 0.038, "granite_light")
    # Subtle carved shoulder step & beveled Lingnan crown peaking at exact z = 1.25 m
    add_chamfered_rect_prism(bm, uv, 1.08, 1.12, 0.55, 0.25, 0.53, 0.24, 0.035, 0.035, "granite_dark")
    add_chamfered_rect_prism(bm, uv, 1.12, 1.21, 0.51, 0.23, 0.34, 0.14, 0.035, 0.025, "granite_light")
    add_chamfered_rect_prism(bm, uv, 1.21, 1.25, 0.34, 0.14, 0.18, 0.07, 0.020, 0.012, "granite_light")

    # 4. Recessed Dark-Bronze Plaque Inlay on Front (+Y) Face (z = 0.34 .. 1.00 m)
    #    (Also a clean bronze back-plate on -Y so it looks finished from 360°!)
    for sgn in (1.0, -1.0):
        py_frame = sgn * 0.118
        py_plate = sgn * 0.123
        # Outer gilded-brass frame molding
        add_box(bm, uv, (0.0, py_frame, 0.67), (0.42, 0.018, 0.64), "brass_gold", bevel=0.004)
        # Inner dark-bronze satin plaque plate
        add_box(bm, uv, (0.0, py_plate, 0.67), (0.375, 0.014, 0.595), "bronze_dark", bevel=0.002)
        # 4 brass corner rosette rivets
        for rx in (-0.172, 0.172):
            for rz in (0.392, 0.948):
                add_tapered_prism(
                    bm, uv, -0.008, 0.008, 0.012, 0.009, 8, "brass_gold",
                    xy=(rx, rz), smooth=True
                )  # wait: keep rivets oriented cleanly via add_tube_segment along Y!
        # Replace rivets cleanly using Y-oriented studs
        # (Clean up: use add_tube_segment directly instead!)

    # Wait — remove the misplaced xy=(rx,rz) above! Let's rewrite the plaque cleanly without stray prisms!
    bm.free()
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")

    # Rebuild clean geometry for LHS_Trail_Milestone (deep -0.85 m foundation pier for steep mountain slopes!):
    add_chamfered_rect_prism(bm, uv, -0.85, 0.00, 0.72, 0.40, 0.72, 0.40, 0.03, 0.03, "granite_dark")
    add_chamfered_rect_prism(bm, uv, 0.00, 0.10, 0.72, 0.40, 0.70, 0.38, 0.04, 0.04, "granite_dark")
    add_chamfered_rect_prism(bm, uv, 0.10, 0.18, 0.64, 0.33, 0.60, 0.29, 0.04, 0.035, "granite_light")
    add_chamfered_rect_prism(bm, uv, 0.18, 0.215, 0.56, 0.25, 0.56, 0.25, 0.03, 0.03, "bronze_dark")
    add_chamfered_rect_prism(bm, uv, 0.215, 1.08, 0.55, 0.24, 0.52, 0.22, 0.04, 0.038, "granite_light")
    add_chamfered_rect_prism(bm, uv, 1.08, 1.12, 0.55, 0.25, 0.53, 0.24, 0.035, 0.035, "granite_dark")
    add_chamfered_rect_prism(bm, uv, 1.12, 1.21, 0.51, 0.23, 0.34, 0.14, 0.035, 0.025, "granite_light")
    add_chamfered_rect_prism(bm, uv, 1.21, 1.25, 0.34, 0.14, 0.18, 0.07, 0.020, 0.012, "granite_light")

    # Front (+Y) and Back (-Y) bronze plaques
    for sgn in (1.0, -1.0):
        add_box(bm, uv, (0.0, sgn * 0.118, 0.67), (0.42, 0.018, 0.64), "brass_gold", bevel=0.004)
        add_box(bm, uv, (0.0, sgn * 0.123, 0.67), (0.375, 0.014, 0.595), "bronze_dark", bevel=0.002)
        # 4 brass corner studs along Y
        for rx in (-0.168, 0.168):
            for rz in (0.395, 0.945):
                add_tube_segment(
                    bm, uv,
                    (rx, sgn * 0.124, rz),
                    (rx, sgn * 0.136, rz),
                    0.011, "brass_gold", sides=8, smooth=True
                )
        # Horizontal brass ornamental divider bars & lotus chevron crest
        add_box(bm, uv, (0.0, sgn * 0.131, 0.895), (0.28, 0.008, 0.010), "brass_gold")
        add_box(bm, uv, (0.0, sgn * 0.131, 0.725), (0.26, 0.008, 0.008), "brass_gold")
        add_box(bm, uv, (0.0, sgn * 0.131, 0.445), (0.28, 0.008, 0.010), "brass_gold")
        # Stylized mountain-lotus peak emblem at top of plaque (z = 0.925)
        add_box(bm, uv, (0.0, sgn * 0.132, 0.926), (0.036, 0.008, 0.036), "brass_gold", rot_euler=(0, math.radians(45), 0))
        add_box(bm, uv, (-0.042, sgn * 0.132, 0.916), (0.024, 0.008, 0.024), "brass_gold", rot_euler=(0, math.radians(45), 0))
        add_box(bm, uv, (0.042, sgn * 0.132, 0.916), (0.024, 0.008, 0.024), "brass_gold", rot_euler=(0, math.radians(45), 0))

    # Crisp 3D Gilded-Bronze Relief Lettering on Front (+Y, facing +Y so camera from +Y reads left-to-right!)
    # Note: In Blender, default text faces +Z with +X right and +Y up.
    # Rotating (pi/2, 0, pi) makes text face +Y with -X right? Wait: let's verify!
    # At rot=(pi/2, 0, 0): local X -> +X, local Y -> +Z, local Z -> -Y (faces -Y).
    # At rot=(pi/2, 0, pi): local X -> -X, local Y -> +Z, local Z -> +Y (faces +Y, so viewer at +Y looking toward -Y sees local +X going LEFT-TO-RIGHT!)
    # Let's double check! Viewer at (0, +5, 1) looking at (0, 0, 1): viewer's RIGHT is -X!
    # So local +X -> world -X is viewer's RIGHT! Thus rot_euler=(math.pi * 0.5, 0.0, math.pi) reads correctly left-to-right from +Y!
    front_rot = (math.pi * 0.5, 0.0, math.pi)
    add_3d_text_into_bmesh(bm, uv, "莲花山步道", 0.056, 0.004, (0.0, 0.133, 0.828), "brass_gold", rot_euler=front_rot)
    add_3d_text_into_bmesh(bm, uv, "ALTITUDE", 0.034, 0.004, (0.0, 0.133, 0.764), "brass_gold", rot_euler=front_rot)
    add_3d_text_into_bmesh(bm, uv, "60 m", 0.105, 0.005, (0.0, 0.134, 0.595), "brass_gold", rot_euler=front_rot)
    add_3d_text_into_bmesh(bm, uv, "ELEVATION", 0.028, 0.003, (0.0, 0.133, 0.486), "brass_gold", rot_euler=front_rot)

    return finalize_prop_mesh(bm, "LHS_Trail_Milestone", atlas_mat)


def main():
    args = parse_args(GLB_OUT)
    clear_scene()
    tex = generate_atlas_textures()
    atlas_mat = build_unified_atlas_material(tex)

    obj = build_lhs_trail_milestone(atlas_mat)

    obj.data.calc_loop_triangles()
    tris = len(obj.data.loop_triangles)
    xs = [v.co.x for v in obj.data.vertices]
    ys = [v.co.y for v in obj.data.vertices]
    zs = [v.co.z for v in obj.data.vertices]
    print(
        f"[PROP] {obj.name:20s}: {tris:5,d} tris | "
        f"X=[{min(xs):+.2f},{max(xs):+.2f}] ({max(xs)-min(xs):.2f}m) | "
        f"Y=[{min(ys):+.2f},{max(ys):+.2f}] ({max(ys)-min(ys):.2f}m) | "
        f"Z=[{min(zs):+.2f},{max(zs):+.2f}] (H={max(zs):.2f}m)"
    )

    export_glb(args.out)


if __name__ == "__main__":
    main()
