#!/usr/bin/env python3
"""Atomic Blender pipeline for campus.street.sign (UT_Prop_Sign)."""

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

DEFAULT_GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/campus/street/sign.glb")
DEFAULT_RENDER_OUT = os.path.join(TASK_DIR, "outputs/renders/campus/street_sign_showcase.png")

def build_prop_sign():
    W = 1024
    base = np.full((W, W, 3), 0.16, dtype=np.float32)
    orm = np.ones((W, W, 3), dtype=np.float32)

    # Right half (u=0.52..1.0): Anodized dark aluminum frame (top) & brushed silver trim (bottom)
    add_brushed_metal_region(base, orm, 0.52, 0.40, 1.0, 1.0, color=(0.15, 0.17, 0.20), rough=0.34, metal=0.86, vertical=True, seed=31)
    add_brushed_metal_region(base, orm, 0.52, 0.0, 1.0, 0.40, color=(0.74, 0.77, 0.80), rough=0.22, metal=0.92, vertical=False, seed=32)

    # Left half (u=0.0..0.50, v=0.0..1.0): Full-height crisp Campus Wayfinding Graphic Panel!
    # Panel pixel coords: x in [0..512], y in [0..1024] (y=0 top, y=1024 bottom)
    panel = np.zeros((W, 512, 3), dtype=np.float32)
    panel_orm = np.ones((W, 512, 3), dtype=np.float32)
    panel_orm[:, :, 1] = 0.28  # Satin glass/enamel graphic surface
    panel_orm[:, :, 2] = 0.05

    # 1. Accent Header Bar (top 15%: y = 0..158) - Vibrant UTSZ Sky-Blue / Teal
    panel[0:158, :] = (0.07, 0.45, 0.76)
    panel[146:158, :] = (0.09, 0.66, 0.78)  # Bright cyan accent stripe
    panel_orm[0:158, :, 1] = 0.24
    panel_orm[0:158, :, 2] = 0.25
    # Crisp geometric emblem + "UTSZ" header title
    draw_circle(panel, 58, 76, 26, (0.95, 0.98, 1.0))
    draw_circle(panel, 58, 76, 17, (0.07, 0.45, 0.76))
    draw_circle(panel, 58, 76, 8, (0.14, 0.78, 0.84))
    draw_text(panel, "UTSZ CAMPUS", 104, 44, scale=5, color=(0.97, 0.99, 1.0))
    draw_text(panel, "SHENZHEN UNIVERSITY TOWN", 106, 98, scale=2, color=(0.78, 0.92, 1.0))

    # 2. Crisp Light-Blue / White Campus Map Body (y = 158..780)
    panel[158:780, :] = (0.93, 0.96, 0.99)
    # Subtle grid lines on map
    for gx in range(32, 512, 64):
        panel[168:770, gx:gx + 1] = (0.85, 0.90, 0.95)
    for gy in range(200, 770, 64):
        panel[gy:gy + 1, 18:494] = (0.85, 0.90, 0.95)

    # Campus green park patches
    panel[220:350, 35:195] = (0.76, 0.89, 0.78)
    panel[500:670, 290:470] = (0.78, 0.90, 0.79)
    panel[210:330, 310:470] = (0.79, 0.90, 0.81)

    # Winding Dasha River (大沙河) diagonally across the campus map
    river_pts = [(18, 560), (110, 520), (210, 470), (310, 415), (415, 360), (494, 320)]
    for i in range(len(river_pts) - 1):
        draw_thick_line(panel, river_pts[i], river_pts[i + 1], 36, (0.35, 0.74, 0.91))
        draw_thick_line(panel, river_pts[i], river_pts[i + 1], 24, (0.48, 0.82, 0.96))

    # Major Campus Roads (crisp warm-white with subtle slate outline)
    roads = [
        ((30, 250), (485, 250)),
        ((30, 620), (485, 620)),
        ((165, 180), (165, 745)),
        ((345, 180), (345, 745)),
        ((165, 450), (345, 450)),
    ]
    for p0, p1 in roads:
        draw_thick_line(panel, p0, p1, 14, (0.72, 0.78, 0.84))
        draw_thick_line(panel, p0, p1, 10, (0.99, 0.99, 1.0))

    # Campus Building Footprints (architectural cobalt/slate blocks)
    bldgs = [
        (55, 275, 130, 330, (0.28, 0.44, 0.68)),   # PKU
        (210, 200, 310, 240, (0.42, 0.34, 0.64)),  # Tsinghua
        (375, 270, 460, 325, (0.24, 0.52, 0.64)),  # HITSZ
        (205, 495, 305, 565, (0.14, 0.56, 0.80)),  # Library (center hero)
        (60, 645, 150, 715, (0.78, 0.42, 0.30)),   # Sports Center
        (365, 640, 455, 710, (0.34, 0.48, 0.62)),
    ]
    for x0, y0, x1, y1, col in bldgs:
        panel[y0:y1, x0:x1] = col

    # Map Labels
    draw_text(panel, "TSINGHUA", 198, 280, scale=2, color=(0.14, 0.22, 0.34))
    draw_text(panel, "PKU", 66, 342, scale=2, color=(0.14, 0.22, 0.34))
    draw_text(panel, "HITSZ", 386, 226, scale=2, color=(0.14, 0.22, 0.34))
    draw_text(panel, "LIBRARY", 208, 578, scale=2, color=(0.06, 0.32, 0.56))
    draw_text(panel, "DASHA RIVER", 275, 442, scale=2, color=(0.05, 0.38, 0.62))
    draw_text(panel, "SPORTS", 68, 725, scale=2, color=(0.55, 0.22, 0.16))

    # Red "YOU ARE HERE" Pin
    draw_circle(panel, 255, 468, 13, (0.94, 0.24, 0.20))
    draw_circle(panel, 255, 468, 6, (1.0, 1.0, 1.0))

    # Compass Rose top-right of map
    draw_circle(panel, 462, 198, 18, (0.86, 0.91, 0.96))
    draw_text(panel, "N", 456, 188, scale=2, color=(0.12, 0.26, 0.46))

    # 3. Lower Dark Architectural Directional Index (y = 780..1024)
    panel[780:1024, :] = (0.13, 0.16, 0.21)
    panel[780:788, :] = (0.09, 0.66, 0.78)
    panel_orm[780:1024, :, 1] = 0.38
    panel_orm[780:1024, :, 2] = 0.45

    draw_text(panel, "> LIBRARY      120M", 44, 818, scale=3, color=(0.94, 0.97, 1.0))
    draw_text(panel, "< RIVER WALK    80M", 44, 876, scale=3, color=(0.76, 0.92, 0.98))
    draw_text(panel, "> SPORTS PARK  250M", 44, 934, scale=3, color=(0.86, 0.90, 0.94))

    base[:, 0:512] = panel
    orm[:, 0:512] = panel_orm

    mat = build_pbr_material("Mat_UT_Prop_Sign", base, orm)

    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")

    # 1. Stepped Dark Anodized Plinth Base (z = 0..0.14 m)
    f_plinth = add_beveled_box(bm, (0.92, 0.22, 0.13), center=(0, 0, 0.065), bevel=0.010, segments=2)
    assign_uv_box(f_plinth, uv, 0.54, 0.42, 0.98, 0.98, scale=1.5)

    # Brushed Silver Reveal Collar (z = 0.13..0.16 m)
    f_rev = add_beveled_box(bm, (0.85, 0.155, 0.032), center=(0, 0, 0.146), bevel=0.003, segments=1)
    assign_uv_box(f_rev, uv, 0.54, 0.02, 0.98, 0.38, scale=2.0)

    # 2. Outer Anodized Aluminum Perimeter Frame Columns & Cap (z = 0.16..2.30 m)
    # Left & Right structural vertical blades
    f_col_l = add_beveled_box(bm, (0.055, 0.155, 2.14), center=(-0.415, 0, 1.23), bevel=0.008, segments=2)
    f_col_r = add_beveled_box(bm, (0.055, 0.155, 2.14), center=(+0.415, 0, 1.23), bevel=0.008, segments=2)
    # Top cap bar (reaches exact z = 2.30 m)
    f_cap = add_beveled_box(bm, (0.885, 0.160, 0.055), center=(0, 0, 2.2725), bevel=0.008, segments=2)
    # Center structural core backing between front and back graphic faces
    f_core = add_beveled_box(bm, (0.78, 0.115, 2.09), center=(0, 0, 1.205), bevel=0.004, segments=1)
    assign_uv_box(f_col_l + f_col_r + f_cap + f_core, uv, 0.54, 0.42, 0.98, 0.98, scale=1.2)

    # Sleek brushed-silver vertical side accent strips inlaid on outer cheeks
    f_strip_l = add_beveled_box(bm, (0.008, 0.035, 2.06), center=(-0.443, 0, 1.23), bevel=0.002, segments=1)
    f_strip_r = add_beveled_box(bm, (0.008, 0.035, 2.06), center=(+0.443, 0, 1.23), bevel=0.002, segments=1)
    assign_uv_box(f_strip_l + f_strip_r, uv, 0.54, 0.02, 0.98, 0.38, scale=1.5)

    # 3. Crisp Double-Sided Campus Graphic Panels (front -Y and back +Y)
    # Slight recess inside outer 0.155 m frame (panel outer faces at y = -0.068 and y = +0.068)
    f_front = add_beveled_box(bm, (0.77, 0.016, 2.06), center=(0, -0.062, 1.21), bevel=0.002, segments=1)
    assign_uv_planar_y(f_front, uv, -0.385, +0.385, 0.18, 2.24, 0.005, 0.005, 0.495, 0.995, flip_x=False)

    f_back = add_beveled_box(bm, (0.77, 0.016, 2.06), center=(0, +0.062, 1.21), bevel=0.002, segments=1)
    assign_uv_planar_y(f_back, uv, -0.385, +0.385, 0.18, 2.24, 0.005, 0.005, 0.495, 0.995, flip_x=True)

    return finalize_mesh_obj("UT_Prop_Sign", bm, mat)


def main():
    glb_out, do_render, render_out = parse_cli_args(DEFAULT_GLB_OUT, DEFAULT_RENDER_OUT)
    reset_scene()
    obj = build_prop_sign()
    export_props_glb([obj], glb_out)

    if do_render:
        render_single_asset_showcase([obj], render_out)


if __name__ == "__main__":
    main()
