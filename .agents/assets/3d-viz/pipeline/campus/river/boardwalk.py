#!/usr/bin/env python3
"""Atomic Blender pipeline for campus.river.boardwalk (UT_River_Boardwalk)."""

import math
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bpy
import bmesh
from mathutils import Vector, Matrix, Euler

from _common import (
    TASK_DIR,
    clear_scene,
    generate_textures,
    build_materials,
    finish_mesh,
    add_box,
    add_cylinder_between,
    add_swept_profile,
    chamfered_rect_profile,
    export_glb,
    report_root_stats,
    parse_cli_args,
    render_single_asset_showcase,
)

DEFAULT_GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/campus/river/boardwalk.glb")
DEFAULT_RENDER_OUT = os.path.join(TASK_DIR, "outputs/renders/campus/river_boardwalk_showcase.png")

def build_ut_river_boardwalk(mats):
    root = bpy.data.objects.new("UT_River_Boardwalk", None)
    bpy.context.scene.collection.objects.link(root)
    root.location = (0.0, 0.0, 0.0)

    bm_teak = bmesh.new()
    bm_dark = bmesh.new()
    bm_conc = bmesh.new()
    bm_steel = bmesh.new()
    bm_led = bmesh.new()

    deck_top_z = 0.18
    # 1. Warm slatted teak viewing deck (32 real planks along X in [-3.86, +3.86], Y in [-1.48, +1.48])
    n_planks = 32
    x0, x1 = -3.86, 3.86
    dx = (x1 - x0) / n_planks
    rng_p = random.Random(4321)
    for i in range(n_planks):
        px = x0 + (i + 0.5) * dx
        add_box(
            bm_teak,
            (px, 0.0, deck_top_z - 0.025),
            (dx - 0.022, 2.94, 0.05),
            bevel_width=0.005,
            uv_offset=(rng_p.uniform(0.0, 1.0), rng_p.uniform(0.0, 1.0)),
            uv_scale=0.40,
        )

    # Perimeter mitered teak coping frame (outer footprint exactly 8.0 m x 3.2 m)
    add_box(bm_teak, (0.0, 1.535, deck_top_z - 0.02), (8.00, 0.13, 0.065), bevel_width=0.008, uv_scale=0.35)
    add_box(bm_teak, (0.0, -1.535, deck_top_z - 0.02), (8.00, 0.13, 0.065), bevel_width=0.008, uv_scale=0.35)
    add_box(bm_teak, (-3.935, 0.0, deck_top_z - 0.02), (0.13, 2.94, 0.065), bevel_width=0.008, uv_scale=0.35)
    add_box(bm_teak, (3.935, 0.0, deck_top_z - 0.02), (0.13, 2.94, 0.065), bevel_width=0.008, uv_scale=0.35)

    # 2. Structural Dark Steel Under-Frame & Cantilevered I-Beams
    for y_beam in (-1.38, -0.45, 0.50, 1.42):
        add_box(bm_dark, (0.0, y_beam, deck_top_z - 0.14), (7.96, 0.10, 0.18), bevel_width=0.008)
    for x_joist in (-3.6, -2.4, -1.2, 0.0, 1.2, 2.4, 3.6):
        add_box(bm_dark, (x_joist, 0.0, deck_top_z - 0.16), (0.09, 3.08, 0.16), bevel_width=0.006)
    # Waterside fascia steel trim channel
    add_box(bm_dark, (0.0, 1.59, deck_top_z - 0.12), (8.00, 0.04, 0.22), bevel_width=0.005)

    # 3. Architectural Cast Concrete Deep Pier Columns & Caps (anchor cleanly into 10m riverbed down to z = -12.20 m)
    for xp in (-2.55, 2.55):
        for yp in (-0.90, 0.85):
            # Tapered full-depth concrete pier column down to z = -12.20 m
            add_cylinder_between(bm_conc, (xp, yp, -12.20), (xp, yp, deck_top_z - 0.24),
                                 0.28, 0.20, segments=12, cap_ends=True)
            # Submerged concrete riverbed footing pad (-12.20 m to -11.50 m)
            add_box(bm_conc, (xp, yp, -11.85), (0.84, 0.84, 0.70), bevel_width=0.03, uv_scale=0.30)
            # Rectangular concrete pier capital
            add_box(bm_conc, (xp, yp, deck_top_z - 0.26), (0.56, 0.56, 0.16), bevel_width=0.02, uv_scale=0.35)
        # Transverse concrete pile-cap tie beam at deck underside
        add_box(bm_conc, (xp, -0.02, deck_top_z - 0.30), (0.38, 2.15, 0.22), bevel_width=0.02, uv_scale=0.35)
        # Submerged transverse concrete bracing tie beams at mid-depth & deep channel
        for z_tie in (-5.20, -9.20):
            add_box(bm_conc, (xp, -0.02, z_tie), (0.30, 2.05, 0.26), bevel_width=0.02, uv_scale=0.30)

    # Landward concrete threshold curb
    add_box(bm_conc, (0.0, -1.62, 0.02), (8.00, 0.18, 0.34), bevel_width=0.015, uv_scale=0.3)

    # 4. Waterside Brushed Stainless Railing Posts, Teak Top Rail & 4 Horizontal Tension Cables
    y_rail = 1.49
    rail_h = 1.06
    post_xs = [-3.82, -2.29, -0.76, 0.76, 2.29, 3.82]
    for xp in post_xs:
        add_box(bm_steel, (xp, y_rail, deck_top_z + rail_h * 0.5), (0.055, 0.055, rail_h), bevel_width=0.006)
        add_box(bm_steel, (xp, y_rail, deck_top_z + 0.015), (0.12, 0.12, 0.028), bevel_width=0.004)
    # Teakwood waterside leaning armrest handrail
    add_box(bm_teak, (0.0, y_rail, deck_top_z + rail_h + 0.028), (7.86, 0.11, 0.055), bevel_width=0.012, uv_scale=0.35)

    # 4 horizontal taut stainless tension cables
    for z_rel in (0.22, 0.44, 0.66, 0.88):
        z_c = deck_top_z + z_rel
        add_cylinder_between(bm_steel, (-3.82, y_rail, z_c), (3.82, y_rail, z_c), 0.009, 0.009, segments=8)
        # End turnbuckle fittings
        for ex in (-3.72, 3.72):
            add_cylinder_between(bm_steel, (ex - 0.07, y_rail, z_c), (ex + 0.07, y_rail, z_c),
                                 0.018, 0.018, segments=8)

    # 5. Integrated Minimalist Waterfront Viewing Bench (facing river +Y)
    bench_z = deck_top_z + 0.45
    for i in range(4):
        by = -1.05 + i * 0.135
        add_box(bm_teak, (0.0, by, bench_z), (2.40, 0.11, 0.048), bevel_width=0.008, uv_scale=0.38)
    for bx in (-0.95, 0.95):
        add_box(bm_dark, (bx, -0.85, deck_top_z + 0.22), (0.08, 0.50, 0.44), bevel_width=0.01)
    # Subtle warm under-bench LED wash bar
    add_box(bm_led, (0.0, -0.62, bench_z - 0.045), (2.10, 0.03, 0.022), bevel_width=0.003)

    # 6. Two Sleek Deck LED Bollards flanking the boardwalk terrace
    for xb in (-3.45, 3.45):
        yb = -1.25
        add_box(bm_dark, (xb, yb, deck_top_z + 0.34), (0.13, 0.13, 0.68), bevel_width=0.012)
        add_box(bm_dark, (xb, yb, deck_top_z + 0.70), (0.16, 0.16, 0.04), bevel_width=0.007)
        add_box(bm_led, (xb, yb + 0.05, deck_top_z + 0.56), (0.09, 0.04, 0.12), bevel_width=0.004)

    finish_mesh(bm_teak, "UT_River_Boardwalk_Teak", mats["teak"], parent=root, uv_box_scale=0.0, smooth=False)
    finish_mesh(bm_dark, "UT_River_Boardwalk_Steel", mats["dark_steel"], parent=root, uv_box_scale=0.5, smooth=False)
    finish_mesh(bm_conc, "UT_River_Boardwalk_Concrete", mats["concrete"], parent=root, uv_box_scale=0.0, smooth=True)
    finish_mesh(bm_steel, "UT_River_Boardwalk_Stainless", mats["stainless"], parent=root, uv_box_scale=0.5, smooth=True)
    finish_mesh(bm_led, "UT_River_Boardwalk_LED", mats["led_warm"], parent=root, uv_box_scale=0.5, smooth=False)
    return root


def main():
    glb_out, do_render, render_out = parse_cli_args(DEFAULT_GLB_OUT, DEFAULT_RENDER_OUT)
    clear_scene()
    tex = generate_textures()
    mats = build_materials(tex)

    boardwalk_root = build_ut_river_boardwalk(mats)
    report_root_stats(boardwalk_root)
    export_glb(glb_out)

    if do_render:
        render_single_asset_showcase([boardwalk_root], render_out)


if __name__ == "__main__":
    main()
