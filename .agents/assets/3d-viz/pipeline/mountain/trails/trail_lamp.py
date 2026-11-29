#!/usr/bin/env python3
"""Build atomic LHS_Trail_Lamp GLB asset (山地庭院石灯)."""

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

GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/mountain/trails/trail_lamp.glb")


def build_lhs_trail_lamp(atlas_mat):
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")

    # 1. Deep buried stone foundation skirt (z = -0.75 .. 0.00 m) for zero floating on slopes
    add_chamfered_rect_prism(bm, uv, -0.75, 0.00, 0.48, 0.48, 0.48, 0.48, 0.04, 0.04, "granite_dark")

    # 2. Tiered chamfered Lingnan granite plinth base (z = 0.00 .. 0.40 m)
    add_chamfered_rect_prism(bm, uv, 0.00, 0.16, 0.48, 0.48, 0.46, 0.46, 0.05, 0.05, "granite_dark")
    add_chamfered_rect_prism(bm, uv, 0.16, 0.36, 0.40, 0.40, 0.34, 0.34, 0.05, 0.045, "granite_light")
    add_chamfered_rect_prism(bm, uv, 0.36, 0.41, 0.31, 0.31, 0.29, 0.29, 0.035, 0.035, "bronze_dark")

    # 3. Tapered chamfered granite column shaft (z = 0.41 .. 1.66 m)
    add_chamfered_rect_prism(bm, uv, 0.41, 1.66, 0.27, 0.27, 0.225, 0.225, 0.038, 0.032, "granite_light")

    # Accent vertical dark-bronze channel strips embedded on all 4 shaft faces
    for ang_deg in (0, 90, 180, 270):
        ang = math.radians(ang_deg)
        cx = math.sin(ang) * 0.123
        cy = math.cos(ang) * 0.123
        add_box(bm, uv, (cx, cy, 1.03), (0.042, 0.024, 1.14), "bronze_dark", rot_euler=(0, 0, -ang), bevel=0.004)
        add_box(bm, uv, (cx * 1.03, cy * 1.03, 1.03), (0.014, 0.014, 1.04), "brass_gold", rot_euler=(0, 0, -ang))

    # Decorative mid & upper bronze collar bands
    add_chamfered_rect_prism(bm, uv, 1.01, 1.06, 0.275, 0.275, 0.275, 0.275, 0.035, 0.035, "bronze_dark")
    add_chamfered_rect_prism(bm, uv, 1.62, 1.67, 0.265, 0.265, 0.275, 0.275, 0.032, 0.032, "bronze_dark")

    # 4. Flared Lingnan stone-and-bronze lantern neck cornice (z = 1.67 .. 1.80 m)
    add_chamfered_rect_prism(bm, uv, 1.67, 1.75, 0.28, 0.28, 0.40, 0.40, 0.035, 0.045, "granite_light")
    add_chamfered_rect_prism(bm, uv, 1.75, 1.80, 0.42, 0.42, 0.39, 0.39, 0.045, 0.040, "bronze_dark")

    # 5. Lantern Head (z = 1.80 .. 2.18 m): Warm Glowing Frosted-Glass Core + Lingnan Bronze Lattice
    # Glowing frosted opal glass core (octagonal prism, smooth)
    add_tapered_prism(bm, uv, 1.805, 2.165, 0.128, 0.128, 12, "lantern_glass", smooth=True)
    # Subtle warm gold top/bottom glass trim rings
    add_tapered_prism(bm, uv, 1.80, 1.825, 0.142, 0.142, 12, "brass_gold", smooth=True)
    add_tapered_prism(bm, uv, 2.145, 2.175, 0.142, 0.142, 12, "brass_gold", smooth=True)

    # 4 sturdy bronze corner mullions + Lingnan lattice frame bars around the glass
    corner_off = 0.148
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            add_box(bm, uv, (sx * corner_off, sy * corner_off, 1.985), (0.030, 0.030, 0.38), "bronze_dark", bevel=0.004)
    # Horizontal top/bottom/mid lattice rails on all 4 sides
    for z_rail in (1.82, 2.15):
        for sgn in (-1.0, 1.0):
            add_box(bm, uv, (0.0, sgn * corner_off, z_rail), (0.31, 0.022, 0.024), "bronze_dark")
            add_box(bm, uv, (sgn * corner_off, 0.0, z_rail), (0.022, 0.31, 0.024), "bronze_dark")
    # Delicate Lingnan window muntins (vertical center + cross-window fretwork)
    for sgn in (-1.0, 1.0):
        add_box(bm, uv, (0.0, sgn * corner_off, 1.985), (0.016, 0.016, 0.32), "bronze_dark")
        add_box(bm, uv, (sgn * corner_off, 0.0, 1.985), (0.016, 0.016, 0.32), "bronze_dark")
        add_box(bm, uv, (0.0, sgn * corner_off, 2.045), (0.29, 0.014, 0.014), "bronze_dark")
        add_box(bm, uv, (sgn * corner_off, 0.0, 2.045), (0.014, 0.29, 0.014), "bronze_dark")
        add_box(bm, uv, (0.0, sgn * corner_off, 1.920), (0.29, 0.014, 0.014), "bronze_dark")
        add_box(bm, uv, (sgn * corner_off, 0.0, 1.920), (0.014, 0.29, 0.014), "bronze_dark")

    # 6. Peaked Dark-Bronze Lingnan Hipped Cap (z = 2.17 .. 2.45 m exact!)
    # Concave tiered hipped pagoda cap profile (3 sweeping courses + upturned eaves + brass finial)
    add_chamfered_rect_prism(bm, uv, 2.165, 2.210, 0.56, 0.56, 0.48, 0.48, 0.035, 0.030, "bronze_dark")
    add_chamfered_rect_prism(bm, uv, 2.210, 2.280, 0.48, 0.48, 0.28, 0.28, 0.030, 0.025, "bronze_dark")
    add_chamfered_rect_prism(bm, uv, 2.280, 2.355, 0.28, 0.28, 0.10, 0.10, 0.022, 0.015, "bronze_dark")

    # 4 crisp corner ridge ribs sweeping from eaves to peak
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            add_tube_segment(
                bm, uv,
                (sx * 0.268, sy * 0.268, 2.185),
                (sx * 0.045, sy * 0.045, 2.350),
                0.016, "bronze_dark", sides=6, smooth=False
            )

    # Turned antique-gold lotus-bud finial peaking at exact z = 2.45 m
    add_tapered_prism(bm, uv, 2.355, 2.385, 0.055, 0.042, 10, "brass_gold", smooth=True)
    add_tapered_prism(bm, uv, 2.385, 2.418, 0.038, 0.048, 10, "brass_gold", smooth=True)
    add_tapered_prism(bm, uv, 2.418, 2.450, 0.046, 0.008, 10, "brass_gold", smooth=True)

    return finalize_prop_mesh(bm, "LHS_Trail_Lamp", atlas_mat)


def main():
    args = parse_args(GLB_OUT)
    clear_scene()
    tex = generate_atlas_textures()
    atlas_mat = build_unified_atlas_material(tex)

    obj = build_lhs_trail_lamp(atlas_mat)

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
