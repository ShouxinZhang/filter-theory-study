#!/usr/bin/env python3
"""Atomic Blender pipeline for campus.street.bollard (UT_Prop_Bollard)."""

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

DEFAULT_GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/campus/street/bollard.glb")
DEFAULT_RENDER_OUT = os.path.join(TASK_DIR, "outputs/renders/campus/street_bollard_showcase.png")

def build_prop_bollard():
    W = 512
    base = np.full((W, W, 3), 0.75, dtype=np.float32)
    orm = np.ones((W, W, 3), dtype=np.float32)
    em = np.zeros((W, W, 3), dtype=np.float32)

    # Left half (0..0.5, 0..1.0): Speckled Light Pearl-Granite
    add_granite_region(base, orm, 0.0, 0.0, 0.5, 1.0, base_col=(0.64, 0.63, 0.60), seed=51)
    # Upper-right (0.5..1.0, 0.5..1.0): Brushed Stainless Steel Cap & Base Collar
    add_brushed_metal_region(base, orm, 0.5, 0.5, 1.0, 1.0, color=(0.76, 0.78, 0.81), rough=0.20, metal=0.94, vertical=False, seed=52)
    # Lower-right (0.5..1.0, 0..0.5): Warm-White Recessed Accent Ring (soft glow)
    fill_rect(base, 0.5, 0.0, 1.0, 0.5, (1.0, 0.90, 0.70))
    fill_rect(orm, 0.5, 0.0, 1.0, 0.5, (1.0, 0.22, 0.0))
    fill_rect(em, 0.5, 0.0, 1.0, 0.5, (1.0, 0.80, 0.45))

    mat = build_pbr_material("Mat_UT_Prop_Bollard", base, orm, emissive_rgb=em, emission_strength=5.0)

    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")

    segs = 16
    # 1. Brushed Stainless Steel Base Scuff Ring (z = 0..0.055 m)
    f_base = add_cylinder(bm, 0.118, 0.114, 0.055, segs=segs, center=(0, 0, 0.0275), smooth=True)
    assign_uv_box(f_base, uv, 0.52, 0.52, 0.98, 0.98, scale=2.0)

    # 2. Chamfered Light-Granite Main Body (z = 0.055..0.675 m)
    # Lower chamfer transition
    g_faces = []
    g_faces += add_cylinder(bm, 0.114, 0.110, 0.020, segs=segs, center=(0, 0, 0.065), smooth=True)
    # Lower granite barrel (z = 0.075..0.345 m)
    g_faces += add_cylinder(bm, 0.110, 0.107, 0.270, segs=segs, center=(0, 0, 0.210), smooth=True)
    # Subtle horizontal architectural reveal groove at z = 0.345..0.365 m
    g_faces += add_cylinder(bm, 0.100, 0.100, 0.020, segs=segs, center=(0, 0, 0.355), smooth=True)
    # Upper granite barrel (z = 0.365..0.655 m)
    g_faces += add_cylinder(bm, 0.107, 0.103, 0.290, segs=segs, center=(0, 0, 0.510), smooth=True)
    # Top granite 45-degree chamfer shoulder (z = 0.655..0.675 m)
    g_faces += add_cylinder(bm, 0.103, 0.092, 0.020, segs=segs, center=(0, 0, 0.665), smooth=True)
    assign_uv_box(g_faces, uv, 0.02, 0.02, 0.48, 0.98, scale=1.6)

    # 3. Recessed Warm-White Accent Light Ring (z = 0.675..0.725 m, recessed r = 0.091 m)
    f_glow = add_cylinder(bm, 0.091, 0.091, 0.050, segs=segs, center=(0, 0, 0.700), smooth=True)
    assign_uv_box(f_glow, uv, 0.52, 0.02, 0.98, 0.48, scale=2.0)

    # 4. Brushed Stainless Steel Chamfered Crown Cap (z = 0.725..0.850 m)
    cap_faces = []
    cap_faces += add_cylinder(bm, 0.092, 0.105, 0.016, segs=segs, center=(0, 0, 0.733), smooth=True)
    cap_faces += add_cylinder(bm, 0.105, 0.104, 0.070, segs=segs, center=(0, 0, 0.776), smooth=True)
    # Crisp 2-step chamfered rainwater crown reaching exact z = 0.850 m
    cap_faces += add_cylinder(bm, 0.104, 0.086, 0.026, segs=segs, center=(0, 0, 0.824), smooth=True)
    cap_faces += add_cylinder(bm, 0.086, 0.052, 0.013, segs=segs, center=(0, 0, 0.8435), smooth=True)
    assign_uv_box(cap_faces, uv, 0.52, 0.52, 0.98, 0.98, scale=2.0)

    return finalize_mesh_obj("UT_Prop_Bollard", bm, mat)


def main():
    glb_out, do_render, render_out = parse_cli_args(DEFAULT_GLB_OUT, DEFAULT_RENDER_OUT)
    reset_scene()
    obj = build_prop_bollard()
    export_props_glb([obj], glb_out)

    if do_render:
        render_single_asset_showcase([obj], render_out)


if __name__ == "__main__":
    main()
