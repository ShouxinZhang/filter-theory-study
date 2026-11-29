#!/usr/bin/env python3
"""Atomic Blender pipeline for campus.street.lamp (UT_Prop_Lamp)."""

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

DEFAULT_GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/campus/street/lamp.glb")
DEFAULT_RENDER_OUT = os.path.join(TASK_DIR, "outputs/renders/campus/street_lamp_showcase.png")

def build_prop_lamp():
    W = 512
    base = np.full((W, W, 3), 0.75, dtype=np.float32)
    orm = np.ones((W, W, 3), dtype=np.float32)
    em = np.zeros((W, W, 3), dtype=np.float32)

    # Atlas layout (2x2 quadrants):
    # Q0 (0..0.5, 0.5..1.0): Brushed anodized silver aluminum (pole, arm, top luminaire body)
    add_brushed_metal_region(base, orm, 0.0, 0.5, 0.5, 1.0, color=(0.76, 0.78, 0.81), rough=0.26, metal=0.90, vertical=True, seed=11)
    # Q1 (0.5..1.0, 0.5..1.0): Dark architectural charcoal anodized aluminum (base collar, luminaire trim, gussets)
    add_brushed_metal_region(base, orm, 0.5, 0.5, 1.0, 1.0, color=(0.17, 0.19, 0.22), rough=0.36, metal=0.84, vertical=True, seed=12)
    # Q2 (0..0.5, 0..0.5): Bright stainless steel (anchor bolts, accent rings)
    add_brushed_metal_region(base, orm, 0.0, 0.0, 0.5, 0.5, color=(0.86, 0.88, 0.90), rough=0.18, metal=0.95, vertical=False, seed=13)
    # Q3 (0.5..1.0, 0..0.5): Frosted warm-white LED diffuser lens (emissive!)
    fill_rect(base, 0.5, 0.0, 1.0, 0.5, (0.98, 0.95, 0.88))
    fill_rect(orm, 0.5, 0.0, 1.0, 0.5, (1.0, 0.22, 0.0))
    fill_rect(em, 0.5, 0.0, 1.0, 0.5, (1.0, 0.92, 0.76))

    mat = build_pbr_material("Mat_UT_Prop_Lamp", base, orm, emissive_rgb=em, emission_strength=2.8)

    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")

    # 1. Chamfered octagonal base flange resting at z = 0..0.048
    f_flange = add_cylinder(bm, 0.235, 0.225, 0.048, segs=8, center=(0, 0, 0.024), rot=(0, 0, math.pi / 8), smooth=False)
    assign_uv_box(f_flange, uv, 0.5, 0.5, 1.0, 1.0, scale=2.0)

    # Top chamfered step ring on flange
    f_step = add_cylinder(bm, 0.165, 0.145, 0.025, segs=8, center=(0, 0, 0.060), rot=(0, 0, math.pi / 8), smooth=False)
    assign_uv_box(f_step, uv, 0.5, 0.5, 1.0, 1.0, scale=2.0)

    # 8 Hex anchor bolts + washers on bolt circle r = 0.192
    for i in range(8):
        ang = (i + 0.5) * (2.0 * math.pi / 8.0)
        bx, by = math.cos(ang) * 0.192, math.sin(ang) * 0.192
        fw = add_cylinder(bm, 0.021, 0.021, 0.006, segs=8, center=(bx, by, 0.051), smooth=False)
        fb = add_cylinder(bm, 0.014, 0.013, 0.020, segs=6, center=(bx, by, 0.064), smooth=False)
        assign_uv_box(fw + fb, uv, 0.0, 0.0, 0.5, 0.5, scale=4.0)

    # 4 Subtle structural gusset ribs around base
    for i in range(4):
        ang = i * (math.pi / 2.0) + math.pi / 4.0
        gx, gy = math.cos(ang) * 0.145, math.sin(ang) * 0.145
        fg = add_beveled_box(bm, (0.018, 0.085, 0.14), center=(gx, gy, 0.115), rot=(0, 0, ang + math.pi / 2.0), bevel=0.003, segments=1)
        assign_uv_box(fg, uv, 0.5, 0.5, 1.0, 1.0, scale=2.0)

    # 2. Dark anodized lower pedestal collar (z = 0.07..0.72 m)
    f_ped = add_cylinder(bm, 0.125, 0.106, 0.65, segs=16, center=(0, 0, 0.395), smooth=True)
    assign_uv_box(f_ped, uv, 0.5, 0.5, 1.0, 1.0, scale=1.5)

    # Brushed steel decorative reveal ring at z = 0.72..0.76
    f_ring = add_cylinder(bm, 0.112, 0.108, 0.042, segs=16, center=(0, 0, 0.74), smooth=True)
    assign_uv_box(f_ring, uv, 0.0, 0.0, 0.5, 0.5, scale=2.0)

    # Rear electrical service hatch plate (+Y face)
    f_hatch = add_beveled_box(bm, (0.095, 0.020, 0.34), center=(0, 0.108, 0.44), bevel=0.004, segments=1)
    assign_uv_box(f_hatch, uv, 0.0, 0.5, 0.5, 1.0, scale=2.0)

    # 3. Tapered Brushed-Aluminum Main Mast (z = 0.76..4.95 m)
    f_mast = add_cylinder(bm, 0.098, 0.058, 4.19, segs=16, center=(0, 0, 2.855), smooth=True)
    assign_uv_box(f_mast, uv, 0.0, 0.5, 0.5, 1.0, scale=0.6)

    # Subtle mid-mast dark accent ring at z = 3.25 m
    f_mid = add_cylinder(bm, 0.079, 0.077, 0.045, segs=16, center=(0, 0, 3.25), smooth=True)
    assign_uv_box(f_mid, uv, 0.5, 0.5, 1.0, 1.0, scale=2.0)

    # 4. Sleek C1-Continuous Curved Cantilevered Arm (cubic Bezier sweeping tangentially out of vertical mast!)
    p0 = Vector((0.0, 0.00, 4.90))
    p1 = Vector((0.0, 0.00, 5.95))   # Pure vertical tangent matching mast!
    p2 = Vector((0.0, -0.58, 6.22))  # Graceful architectural arc crest
    p3 = Vector((0.0, -1.46, 6.14))  # Sleek aerodynamic cantilever into luminaire
    arm_pts = []
    arm_rads = []
    n_arm = 18
    for i in range(n_arm):
        t = i / (n_arm - 1)
        u = 1.0 - t
        pt = (u**3) * p0 + 3 * (u**2) * t * p1 + 3 * u * (t**2) * p2 + (t**3) * p3
        rx = 0.058 * (1.0 - 0.36 * t)
        ry = 0.060 * (1.0 - 0.32 * t)
        arm_pts.append((pt.x, pt.y, pt.z))
        arm_rads.append((rx, ry))
    f_arm = add_swept_tube(bm, arm_pts, arm_rads, segs=14, smooth=True)
    assign_uv_box(f_arm, uv, 0.0, 0.5, 0.5, 1.0, scale=1.0)

    # Architectural dark collar joint at luminaire entry
    f_joint = add_cylinder(bm, 0.044, 0.048, 0.14, segs=12, center=(0, -1.46, 6.14), rot=(math.radians(86), 0, 0), smooth=True)
    assign_uv_box(f_joint, uv, 0.5, 0.5, 1.0, 1.0, scale=2.0)

    # 5. Slim Aerodynamic LED Luminaire Head (centered around y = -1.80, z = 6.13, crest ~6.19 m)
    f_head_main = add_beveled_box(bm, (0.30, 0.72, 0.054), center=(0, -1.80, 6.145), rot=(math.radians(-4), 0, 0), bevel=0.020, segments=2)
    assign_uv_box(f_head_main, uv, 0.0, 0.5, 0.5, 1.0, scale=1.5)

    # Dark anodized lower bezel trim
    f_bezel = add_beveled_box(bm, (0.25, 0.64, 0.026), center=(0, -1.81, 6.115), rot=(math.radians(-4), 0, 0), bevel=0.006, segments=1)
    assign_uv_box(f_bezel, uv, 0.5, 0.5, 1.0, 1.0, scale=2.0)

    # 3 subtle top cooling fins along the spine of the luminaire
    for fx in (-0.065, 0.0, 0.065):
        ffin = add_beveled_box(bm, (0.012, 0.44, 0.014), center=(fx, -1.76, 6.174), rot=(math.radians(-4), 0, 0), bevel=0.002, segments=1)
        assign_uv_box(ffin, uv, 0.5, 0.5, 1.0, 1.0, scale=3.0)

    # Frosted Warm-White LED Diffuser Lens underneath (slightly recessed)
    f_lens = add_beveled_box(bm, (0.19, 0.50, 0.014), center=(0, -1.82, 6.102), rot=(math.radians(-4), 0, 0), bevel=0.003, segments=1)
    assign_uv_box(f_lens, uv, 0.5, 0.0, 1.0, 0.5, scale=2.0)

    return finalize_mesh_obj("UT_Prop_Lamp", bm, mat)


def main():
    glb_out, do_render, render_out = parse_cli_args(DEFAULT_GLB_OUT, DEFAULT_RENDER_OUT)
    reset_scene()
    obj = build_prop_lamp()
    export_props_glb([obj], glb_out)

    if do_render:
        render_single_asset_showcase([obj], render_out)


if __name__ == "__main__":
    main()
