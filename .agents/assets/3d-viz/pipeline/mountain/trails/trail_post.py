#!/usr/bin/env python3
"""Build atomic LHS_Trail_Post GLB asset (步道石栏杆立柱)."""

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

GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/mountain/trails/trail_post.glb")


def build_lhs_trail_post(atlas_mat):
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")

    # 1. Deep buried concrete/dark-granite footing sleeve (z = -0.35 .. 0.00 m exact)
    add_tapered_prism(bm, uv, -0.35, 0.00, 0.088, 0.088, 12, "granite_dark", smooth=False)

    # 2. Cast dark-bronze circular anchor flange + 4 brass hex bolts + tapered collar boot
    add_tapered_prism(bm, uv, 0.00, 0.028, 0.108, 0.104, 16, "bronze_dark", smooth=True)
    add_tapered_prism(bm, uv, 0.028, 0.085, 0.068, 0.052, 16, "bronze_dark", smooth=True)
    for i in range(4):
        ang = math.radians(45 + 90 * i)
        bx, by = math.cos(ang) * 0.082, math.sin(ang) * 0.082
        add_tapered_prism(bm, uv, 0.026, 0.044, 0.013, 0.012, 6, "brass_gold", xy=(bx, by), smooth=False)

    # 3. Main Wood-Grain Stainless-Steel Tubular Stanchion Column (z = 0.08 .. 0.975 m)
    add_tapered_prism(bm, uv, 0.080, 0.975, 0.046, 0.044, 16, "cedar_wood", smooth=True)

    # 4. Dual Horizontal Rail Collars & Saddle Brackets:
    #    - Lower/Mid safety rail collar at z = 0.52 m
    #    - Top continuous handrail saddle collar at z = 0.95 m
    for z_col, r_col in ((0.52, 0.055), (0.945, 0.057)):
        add_tapered_prism(bm, uv, z_col - 0.030, z_col + 0.030, r_col, r_col, 16, "bronze_dark", smooth=True)
        add_tapered_prism(bm, uv, z_col - 0.036, z_col - 0.028, r_col + 0.003, r_col + 0.003, 16, "brass_gold", smooth=True)
        add_tapered_prism(bm, uv, z_col + 0.028, z_col + 0.036, r_col + 0.003, r_col + 0.003, 16, "brass_gold", smooth=True)
        # Dual horizontal pass-through saddle sleeves aligned along local X (trail tangent)
        add_tube_segment(bm, uv, (-0.088, 0.0, z_col), (0.088, 0.0, z_col), 0.034, "bronze_dark", sides=10, smooth=True)

    # 5. Carved Top Finial Cap peaking at exact z = 1.05 m
    add_tapered_prism(bm, uv, 0.975, 1.005, 0.056, 0.058, 16, "bronze_dark", smooth=True)
    add_tapered_prism(bm, uv, 1.005, 1.032, 0.054, 0.036, 16, "brass_gold", smooth=True)
    add_tapered_prism(bm, uv, 1.032, 1.050, 0.036, 0.010, 16, "brass_gold", smooth=True)

    return finalize_prop_mesh(bm, "LHS_Trail_Post", atlas_mat)


def main():
    args = parse_args(GLB_OUT)
    clear_scene()
    tex = generate_atlas_textures()
    atlas_mat = build_unified_atlas_material(tex)

    obj = build_lhs_trail_post(atlas_mat)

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
