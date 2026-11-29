#!/usr/bin/env python3
"""Build atomic LHS_Trail_Deck GLB asset (盘山悬挑观景台)."""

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

GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/mountain/trails/trail_deck.glb")


def build_lhs_trail_deck(atlas_mat):
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")

    W = 5.00   # X: [-2.50, +2.50] along trail
    D = 2.80   # Y: [-1.40, +1.40] cantilevered outward (+Y = valley vista, -Y = trail entry)

    # 1. Deep Architectural Concrete Piers down to exact z = -2.50 m (4 main piers + enlarged footings)
    pier_xs = (-1.92, 1.92)
    pier_ys = (-0.98, 0.88)
    for px in pier_xs:
        for py in pier_ys:
            # Enlarged buried footing pad (-2.50 .. -2.15 m)
            add_chamfered_rect_prism(bm, uv, -2.50, -2.15, 0.56, 0.56, 0.46, 0.46, 0.04, 0.04, "granite_dark", xy=(px, py))
            # Main beveled concrete column pier (-2.15 .. -0.34 m)
            add_chamfered_rect_prism(bm, uv, -2.15, -0.34, 0.36, 0.36, 0.34, 0.34, 0.035, 0.035, "granite_dark", xy=(px, py))
            # Concrete corbel capital (-0.34 .. -0.22 m)
            add_chamfered_rect_prism(bm, uv, -0.34, -0.22, 0.44, 0.44, 0.48, 0.48, 0.035, 0.035, "granite_light", xy=(px, py))

    # Rear retaining granite knee-wall apron along trail-entry side (-Y) so trail junction NEVER gaps
    add_box(bm, uv, (0.0, -1.26, -1.27), (4.60, 0.24, 2.46), "granite_dark", bevel=0.015)

    # 2. Dark-Bronze Steel Cantilever Substructure Beams & Diagonal Braces (z = -0.30 .. -0.05 m)
    # Longitudinal main steel girders
    for py in (-1.00, 0.00, 0.90):
        add_box(bm, uv, (0.0, py, -0.175), (W - 0.16, 0.14, 0.22), "bronze_dark", bevel=0.008)
    # 5 transverse cantilevered steel outrigger joists
    for jx in (-2.38, -1.19, 0.0, 1.19, 2.38):
        add_box(bm, uv, (jx, 0.0, -0.135), (0.11, D - 0.10, 0.16), "bronze_dark", bevel=0.006)
    # Diagonal cantilever knee-braces supporting the front overhang from concrete piers
    for px in pier_xs:
        add_tube_segment(bm, uv, (px, 0.86, -1.25), (px, 1.32, -0.14), 0.055, "bronze_dark", sides=8, smooth=False)
        add_tube_segment(bm, uv, (px, -0.82, -1.35), (px, 0.82, -0.28), 0.048, "bronze_dark", sides=8, smooth=False)

    # 3. Slatted Warm Red-Cedar Timber Decking (z = -0.05 .. 0.00 m exact walking surface!)
    # Heavy perimeter fascia beams (bronze steel rim + cedar bullnose border)
    add_box(bm, uv, (0.0,  D * 0.5 - 0.045, -0.075), (W, 0.09, 0.15), "bronze_dark", bevel=0.008)
    add_box(bm, uv, (0.0, -D * 0.5 + 0.045, -0.075), (W, 0.09, 0.15), "bronze_dark", bevel=0.008)
    add_box(bm, uv, (-W * 0.5 + 0.045, 0.0, -0.075), (0.09, D - 0.18, 0.15), "bronze_dark", bevel=0.008)
    add_box(bm, uv, ( W * 0.5 - 0.045, 0.0, -0.075), (0.09, D - 0.18, 0.15), "bronze_dark", bevel=0.008)

    # 15 crisp slatted cedar timber planks running along X with 1.8 cm shadow gaps
    n_planks = 15
    usable_d = D - 0.22
    pitch = usable_d / n_planks
    plank_w = pitch - 0.018
    for i in range(n_planks):
        py = -usable_d * 0.5 + (i + 0.5) * pitch
        add_box(bm, uv, (0.0, py, -0.022), (W - 0.20, plank_w, 0.044), "cedar_wood", bevel=0.004)

    # 4. Panoramic 3-Sided Balustrade (+Y vista front, -X left, +X right; -Y trail entrance open!)
    #    Height = 1.05 m matching LHS_Trail_Post language!
    rx_lim = W * 0.5 - 0.10   # ±2.40 m
    ry_front = D * 0.5 - 0.10 # +1.30 m
    ry_back = -D * 0.5 + 0.12 # -1.28 m

    bal_posts = [
        (-rx_lim, ry_back),
        (-rx_lim, 0.02),
        (-rx_lim, ry_front),
        (-0.82,   ry_front),
        ( 0.82,   ry_front),
        ( rx_lim, ry_front),
        ( rx_lim, 0.02),
        ( rx_lim, ry_back),
    ]
    for bx, by in bal_posts:
        # Base flange + wood-grain post + bronze top cap
        add_tapered_prism(bm, uv, 0.00, 0.026, 0.075, 0.072, 12, "bronze_dark", xy=(bx, by), smooth=True)
        add_tapered_prism(bm, uv, 0.026, 0.99, 0.040, 0.038, 12, "cedar_wood", xy=(bx, by), smooth=True)
        add_tapered_prism(bm, uv, 0.99, 1.045, 0.048, 0.026, 12, "brass_gold", xy=(bx, by), smooth=True)

    # Continuous top handrail (warm cedar bar + bronze underside) & 2 horizontal mid safety rails
    rail_runs = [
        ((-rx_lim, ry_back),  (-rx_lim, ry_front)),
        ((-rx_lim, ry_front), ( rx_lim, ry_front)),
        (( rx_lim, ry_front), ( rx_lim, ry_back)),
    ]
    for (p0, p1) in rail_runs:
        add_tube_segment(bm, uv, (p0[0], p0[1], 0.955), (p1[0], p1[1], 0.955), 0.034, "cedar_wood", sides=10, smooth=True)
        add_tube_segment(bm, uv, (p0[0], p0[1], 0.64),  (p1[0], p1[1], 0.64),  0.016, "bronze_dark", sides=8, smooth=True)
        add_tube_segment(bm, uv, (p0[0], p0[1], 0.34),  (p1[0], p1[1], 0.34),  0.016, "bronze_dark", sides=8, smooth=True)

    # 5. Sculpted Stone-and-Cedar Trail Bench resting on deck (X ∈ [-1.15, +1.15], Y = +0.58 m)
    bench_y = 0.58
    # Two chamfered solid Lingnan granite pedestal legs
    for lx in (-0.82, 0.82):
        add_chamfered_rect_prism(bm, uv, 0.00, 0.06, 0.24, 0.52, 0.22, 0.50, 0.02, 0.02, "granite_dark", xy=(lx, bench_y))
        add_chamfered_rect_prism(bm, uv, 0.06, 0.38, 0.20, 0.46, 0.22, 0.48, 0.02, 0.02, "granite_light", xy=(lx, bench_y))
    # Thick chamfered bush-hammered granite bench slab (2.26 m x 0.58 m x 0.075 m)
    add_box(bm, uv, (0.0, bench_y, 0.415), (2.26, 0.58, 0.075), "granite_light", bevel=0.012)
    # Recessed slatted warm cedar seating cushion bars on top of the granite slab (5 crisp slats)
    for si in range(5):
        sy = bench_y - 0.18 + si * 0.09
        add_box(bm, uv, (0.0, sy, 0.468), (2.06, 0.070, 0.032), "cedar_wood", bevel=0.005)
    # Bronze tie-straps beneath bench seat
    for lx in (-0.82, 0.82):
        add_box(bm, uv, (lx, bench_y, 0.376), (0.25, 0.50, 0.018), "bronze_dark")

    return finalize_prop_mesh(bm, "LHS_Trail_Deck", atlas_mat)


def main():
    args = parse_args(GLB_OUT)
    clear_scene()
    tex = generate_atlas_textures()
    atlas_mat = build_unified_atlas_material(tex)

    obj = build_lhs_trail_deck(atlas_mat)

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
