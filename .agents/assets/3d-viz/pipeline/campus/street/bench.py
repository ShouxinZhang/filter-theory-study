#!/usr/bin/env python3
"""Atomic Blender pipeline for campus.street.bench (UT_Prop_Bench)."""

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

DEFAULT_GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/campus/street/bench.glb")
DEFAULT_RENDER_OUT = os.path.join(TASK_DIR, "outputs/renders/campus/street_bench_showcase.png")

def build_prop_bench():
    W = 512
    base = np.full((W, W, 3), 0.5, dtype=np.float32)
    orm = np.ones((W, W, 3), dtype=np.float32)

    # Left half (u=0..0.5): Warm Teak Timber Wood Grain (longitudinal along U)
    add_wood_region(base, orm, 0.0, 0.0, 0.5, 1.0, base_col=(0.44, 0.23, 0.10), grain_axis="x", seed=21)
    # Upper-right (u=0.5..1.0, v=0.35..1.0): Matte Powder-Coated Dark Cast Iron
    add_brushed_metal_region(base, orm, 0.5, 0.35, 1.0, 1.0, color=(0.13, 0.14, 0.16), rough=0.46, metal=0.82, vertical=False, seed=22)
    # Lower-right (u=0.5..1.0, v=0..0.35): Stainless steel fasteners
    add_brushed_metal_region(base, orm, 0.5, 0.0, 1.0, 0.35, color=(0.82, 0.84, 0.86), rough=0.20, metal=0.95, vertical=False, seed=23)

    mat = build_pbr_material("Mat_UT_Prop_Bench", base, orm)

    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")

    # Ergonomic S-curved leg + backrest spine profile in (Y, Z), front is -Y, back is +Y
    # 3 support frames: outer left/right (with armrests) and central under-cradle support
    def build_iron_frame(x_pos, with_armrest=True):
        iron_faces = []
        # Foot pads resting flush at z = 0
        iron_faces += add_beveled_box(bm, (0.068, 0.095, 0.018), center=(x_pos, -0.245, 0.009), bevel=0.004, segments=1)
        iron_faces += add_beveled_box(bm, (0.068, 0.095, 0.018), center=(x_pos, +0.235, 0.009), bevel=0.004, segments=1)

        # Front sweeping leg (from foot y=-0.245, z=0.018 up to seat front y=-0.215, z=0.415)
        front_leg_pts = [
            (x_pos, -0.245, 0.015),
            (x_pos, -0.230, 0.160),
            (x_pos, -0.215, 0.310),
            (x_pos, -0.205, 0.415),
        ]
        iron_faces += add_swept_tube(bm, front_leg_pts, [(0.022, 0.026)] * 4, segs=8, smooth=False)

        # Rear sweeping leg + backrest spine rising smoothly to z=0.81
        rear_spine_pts = [
            (x_pos, +0.235, 0.015),
            (x_pos, +0.200, 0.190),
            (x_pos, +0.165, 0.380),
            (x_pos, +0.185, 0.510),
            (x_pos, +0.235, 0.660),
            (x_pos, +0.280, 0.805),
        ]
        iron_faces += add_swept_tube(bm, rear_spine_pts, [(0.022, 0.026)] * 6, segs=8, smooth=False)

        # Ergonomic curved seat cradle connecting front leg to rear spine
        seat_cradle_pts = [
            (x_pos, -0.235, 0.415),
            (x_pos, -0.120, 0.425),
            (x_pos, +0.020, 0.405),
            (x_pos, +0.165, 0.390),
        ]
        iron_faces += add_swept_tube(bm, seat_cradle_pts, [(0.021, 0.024)] * 4, segs=8, smooth=False)

        # Graceful arch brace under seat between front & rear legs
        arch_pts = [
            (x_pos, -0.220, 0.220),
            (x_pos, -0.070, 0.310),
            (x_pos, +0.070, 0.305),
            (x_pos, +0.185, 0.220),
        ]
        iron_faces += add_swept_tube(bm, arch_pts, [(0.016, 0.018)] * 4, segs=8, smooth=False)

        # Sculpted curved armrest loop on left/right end frames
        if with_armrest:
            arm_pts = [
                (x_pos, -0.200, 0.420),
                (x_pos, -0.215, 0.530),
                (x_pos, -0.185, 0.605),
                (x_pos, -0.040, 0.618),
                (x_pos, +0.120, 0.610),
                (x_pos, +0.205, 0.585),
            ]
            iron_faces += add_swept_tube(bm, arm_pts, [(0.022, 0.016)] * 6, segs=10, smooth=True)
        return iron_faces

    all_iron = []
    all_iron += build_iron_frame(-0.75, with_armrest=True)
    all_iron += build_iron_frame(+0.75, with_armrest=True)
    all_iron += build_iron_frame(0.0, with_armrest=False)

    # Lower horizontal cast-iron tie bar spanning full width for structural stiffness
    all_iron += add_cylinder(bm, 0.018, 0.018, 1.50, segs=10, center=(0, -0.01, 0.27), rot=(0, math.pi / 2.0, 0), smooth=True)
    assign_uv_box(all_iron, uv, 0.5, 0.35, 1.0, 1.0, scale=2.5)

    # 7 Warm Slatted Teak Timber Planks (length 1.80 m, beveled chamfered edges)
    # 4 seat slats + 3 backrest slats = 7 planks exact!
    plank_specs = [
        # (y, z, pitch_deg, width_y, thick_z)
        # Seat planks (4)
        (-0.228, 0.440, -14.0, 0.088, 0.034),  # Front bullnose comfort slat
        (-0.122, 0.450,  -4.0, 0.090, 0.034),
        (-0.012, 0.445,   4.0, 0.090, 0.034),
        (+0.096, 0.432,   8.0, 0.088, 0.034),
        # Backrest planks (3)
        (+0.188, 0.548,  74.0, 0.092, 0.032),
        (+0.224, 0.664,  74.0, 0.092, 0.032),
        (+0.260, 0.780,  74.0, 0.092, 0.032),
    ]

    bolt_faces = []
    for idx, (py, pz, pitch_deg, wy, tz) in enumerate(plank_specs):
        p_faces = add_beveled_box(
            bm,
            (1.80, wy, tz),
            center=(0.0, py, pz),
            rot=(math.radians(pitch_deg), 0.0, 0.0),
            bevel=0.006,
            segments=2,
        )
        # Map each slat to a slightly shifted V slice of the wood region for subtle plank variety
        v_lo = (idx % 4) * 0.22 + 0.02
        v_hi = v_lo + 0.20
        assign_uv_box(p_faces, uv, 0.02, v_lo, 0.48, v_hi, scale=0.65)

        # Countersunk stainless steel bolt caps above each frame line
        rad = math.radians(pitch_deg)
        ny = -math.sin(rad)
        nz = math.cos(rad)
        for bx in (-0.75, 0.0, 0.75):
            bolt_faces += add_cylinder(
                bm, 0.008, 0.006, 0.006, segs=8,
                center=(bx, py + ny * (tz * 0.5 + 0.001), pz + nz * (tz * 0.5 + 0.001)),
                rot=(rad, 0.0, 0.0),
                smooth=False,
            )
    assign_uv_box(bolt_faces, uv, 0.5, 0.0, 1.0, 0.35, scale=4.0)

    return finalize_mesh_obj("UT_Prop_Bench", bm, mat)


def main():
    glb_out, do_render, render_out = parse_cli_args(DEFAULT_GLB_OUT, DEFAULT_RENDER_OUT)
    reset_scene()
    obj = build_prop_bench()
    export_props_glb([obj], glb_out)

    if do_render:
        render_single_asset_showcase([obj], render_out)


if __name__ == "__main__":
    main()
