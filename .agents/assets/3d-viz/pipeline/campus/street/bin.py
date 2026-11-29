#!/usr/bin/env python3
"""Atomic Blender pipeline for campus.street.bin (UT_Prop_Bin)."""

import math
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bpy
import bmesh
import numpy as np
from mathutils import Matrix, Vector

from _common import (
    TASK_DIR,
    reset_scene,
    make_packed_image,
    build_pbr_material,
    fill_rect,
    add_brushed_metal_region,
    add_wood_region,
    add_granite_region,
    FONT_5X7,
    draw_text,
    draw_thick_line,
    draw_circle,
    assign_uv_box,
    assign_uv_planar_y,
    add_beveled_box,
    add_cylinder,
    add_swept_tube,
    add_extruded_profile_x,
    finalize_mesh_obj,
    export_props_glb,
    parse_cli_args,
    render_single_asset_showcase,
)

DEFAULT_GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/campus/street/bin.glb")
DEFAULT_RENDER_OUT = os.path.join(TASK_DIR, "outputs/renders/campus/street_bin_showcase.png")

def build_prop_bin():
    W = 512
    base = np.full((W, W, 3), 0.5, dtype=np.float32)
    orm = np.ones((W, W, 3), dtype=np.float32)

    # Q0 (0..0.5, 0.5..1.0): Brushed Stainless Steel (canopy, frame, corner posts)
    add_brushed_metal_region(base, orm, 0.0, 0.5, 0.5, 1.0, color=(0.76, 0.78, 0.80), rough=0.24, metal=0.92, vertical=False, seed=41)
    # Q1 (0.5..1.0, 0.5..1.0): Warm Vertical Wood Slats
    add_wood_region(base, orm, 0.5, 0.5, 1.0, 1.0, base_col=(0.43, 0.24, 0.11), grain_axis="y", seed=42)
    # Q2 (0..0.5, 0..0.5): Dark Charcoal Powder-Coat Inner Body & Plinth
    add_brushed_metal_region(base, orm, 0.0, 0.0, 0.5, 0.5, color=(0.13, 0.15, 0.18), rough=0.45, metal=0.75, vertical=True, seed=43)

    # Q3 (0.5..1.0, 0..0.5): Dual-Compartment Header Fascia (Left Blue Recyclable | Right Dark-Gray Residual)
    # Pixel coords: x in [256..512], y in [256..512]
    fas = np.zeros((256, 256, 3), dtype=np.float32)
    fas_orm = np.ones((256, 256, 3), dtype=np.float32)
    fas_orm[:, :, 1] = 0.28
    fas_orm[:, :, 2] = 0.15
    fas[:, 0:124] = (0.10, 0.48, 0.82)     # Recyclable Blue
    fas[:, 124:132] = (0.76, 0.78, 0.80)   # Center stainless divider
    fas[:, 132:256] = (0.26, 0.29, 0.33)   # Other/Residual Charcoal
    # Crisp white borders & labels
    fas[16:24, 14:110] = (0.94, 0.98, 1.0)
    fas[16:24, 146:242] = (0.86, 0.89, 0.92)
    # Minimalist recycling triangle emblem on left
    draw_thick_line(fas, (62, 60), (40, 102), 6, (0.95, 0.98, 1.0))
    draw_thick_line(fas, (40, 102), (84, 102), 6, (0.95, 0.98, 1.0))
    draw_thick_line(fas, (84, 102), (62, 60), 6, (0.95, 0.98, 1.0))
    draw_text(fas, "RECYCLE", 18, 152, scale=2, color=(0.96, 0.99, 1.0))
    # Minimalist waste bin icon on right
    fas[66:106, 178:210] = (0.92, 0.94, 0.96)
    fas[72:102, 184:204] = (0.26, 0.29, 0.33)
    fas[58:64, 174:214] = (0.92, 0.94, 0.96)
    draw_text(fas, "OTHER", 162, 152, scale=2, color=(0.94, 0.96, 0.98))

    base[256:512, 256:512] = fas
    orm[256:512, 256:512] = fas_orm

    mat = build_pbr_material("Mat_UT_Prop_Bin", base, orm)

    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")

    # 1. Recessed Dark Charcoal Plinth Base (z = 0..0.065 m)
    f_plinth = add_beveled_box(bm, (0.76, 0.35, 0.065), center=(0, 0, 0.0325), bevel=0.005, segments=1)
    # Inner dark backing box behind the slats (gives deep crisp shadow gaps between slats!)
    f_inner = add_beveled_box(bm, (0.77, 0.36, 0.72), center=(0, 0, 0.425), bevel=0.004, segments=1)
    assign_uv_box(f_plinth + f_inner, uv, 0.02, 0.02, 0.48, 0.48, scale=2.0)

    # 2. Brushed-Steel Corner Posts, Top/Bottom Horizontal Rails & Center Divider
    steel_faces = []
    for sx in (-0.405, +0.405):
        for sy in (-0.195, +0.195):
            steel_faces += add_beveled_box(bm, (0.036, 0.036, 0.78), center=(sx, sy, 0.455), bevel=0.004, segments=1)
    # Center vertical brushed-steel divider
    steel_faces += add_beveled_box(bm, (0.030, 0.415, 0.77), center=(0.0, 0.0, 0.455), bevel=0.004, segments=1)
    # Lower and upper perimeter steel trim bands
    steel_faces += add_beveled_box(bm, (0.84, 0.42, 0.030), center=(0, 0, 0.080), bevel=0.004, segments=1)
    steel_faces += add_beveled_box(bm, (0.84, 0.42, 0.032), center=(0, 0, 0.675), bevel=0.004, segments=1)

    # 4 Slim steel canopy standoffs (z = 0.82..0.89 m)
    for sx in (-0.37, +0.37):
        for sy in (-0.16, +0.16):
            steel_faces += add_cylinder(bm, 0.013, 0.013, 0.095, segs=10, center=(sx, sy, 0.855), smooth=True)

    # Chamfered Floating Rain Canopy (z = 0.885..0.95 m, gentle aerodynamic beveled roof!)
    steel_faces += add_beveled_box(bm, (0.89, 0.47, 0.044), center=(0, 0, 0.916), bevel=0.015, segments=2)
    steel_faces += add_beveled_box(bm, (0.82, 0.40, 0.022), center=(0, 0, 0.939), bevel=0.008, segments=2)
    assign_uv_box(steel_faces, uv, 0.02, 0.52, 0.48, 0.98, scale=1.5)

    # 3. Warm Vertical Teak Wood Slats (front, back, and both sides)
    wood_faces = []
    # Front (-Y) and Back (+Y) slats: 6 slats per compartment = 12 per face
    for sy in (-0.200, +0.200):
        for comp_center in (-0.202, +0.202):
            for i in range(6):
                sx = comp_center + (i - 2.5) * 0.058
                wood_faces += add_beveled_box(bm, (0.044, 0.018, 0.560), center=(sx, sy, 0.378), bevel=0.003, segments=1)
    # Left (-X) and Right (+X) side slats: 5 slats per side
    for sx in (-0.410, +0.410):
        for i in range(5):
            sy = (i - 2.0) * 0.068
            wood_faces += add_beveled_box(bm, (0.018, 0.052, 0.560), center=(sx, sy, 0.378), bevel=0.003, segments=1)
    assign_uv_box(wood_faces, uv, 0.52, 0.52, 0.98, 0.98, scale=1.4)

    # 4. Dual-Compartment Color-Coded Header Fascia Panels (front -Y & back +Y, z = 0.695..0.825 m)
    f_fas_f = add_beveled_box(bm, (0.76, 0.018, 0.132), center=(0, -0.202, 0.760), bevel=0.003, segments=1)
    assign_uv_planar_y(f_fas_f, uv, -0.38, +0.38, 0.694, 0.826, 0.505, 0.005, 0.995, 0.495, flip_x=False)

    f_fas_b = add_beveled_box(bm, (0.76, 0.018, 0.132), center=(0, +0.202, 0.760), bevel=0.003, segments=1)
    assign_uv_planar_y(f_fas_b, uv, -0.38, +0.38, 0.694, 0.826, 0.505, 0.005, 0.995, 0.495, flip_x=True)

    # Recessed dark drop-chute rim boxes above fascia (z = 0.82..0.865 m)
    f_chute_l = add_beveled_box(bm, (0.31, 0.28, 0.040), center=(-0.202, 0, 0.810), bevel=0.004, segments=1)
    f_chute_r = add_beveled_box(bm, (0.31, 0.28, 0.040), center=(+0.202, 0, 0.810), bevel=0.004, segments=1)
    assign_uv_box(f_chute_l + f_chute_r, uv, 0.02, 0.02, 0.48, 0.48, scale=2.0)

    return finalize_mesh_obj("UT_Prop_Bin", bm, mat)


def main():
    glb_out, do_render, render_out = parse_cli_args(DEFAULT_GLB_OUT, DEFAULT_RENDER_OUT)
    reset_scene()
    obj = build_prop_bin()
    export_props_glb([obj], glb_out)

    if do_render:
        render_single_asset_showcase([obj], render_out)


if __name__ == "__main__":
    main()
