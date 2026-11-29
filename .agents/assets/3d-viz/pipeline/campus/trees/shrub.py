#!/usr/bin/env python3
"""Atomic Blender pipeline for campus.trees.shrub (UT_Tree_Shrub_Foliage)."""

import math
import os
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bpy
import bmesh
import numpy as np
from mathutils import Matrix, Vector, Euler

from _common import (
    TASK_DIR,
    clear_scene,
    col_srgb,
    value_noise_tileable,
    fbm_tileable,
    dilate_rgb_into_alpha,
    make_packed_image,
    height_to_normal_map,
    draw_segment,
    draw_leaf,
    draw_blossom_2d,
    create_pbr_material,
    ortho_frame,
    eval_cubic_bezier,
    add_curved_tube,
    add_curved_leaf_card,
    add_foliage_cluster_cards,
    finalize_bmesh_object,
    ground_species_pair,
    report_mesh_stats,
    export_trees_glb,
    verify_glb,
    parse_cli_args,
    render_single_asset_showcase,
)

DEFAULT_GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/campus/trees/shrub.glb")
DEFAULT_RENDER_OUT = os.path.join(TASK_DIR, "outputs/renders/campus/trees_shrub_showcase.png")

def build_shrub_atlas():
    """
    512x512 RGBA Two-Panel Ornamental Campus Shrub Atlas:
      Left  Panel (U in [0.00, 0.50]): Lush dark-to-lime green ornamental hedge leaves
      Right Panel (U in [0.50, 1.00]): Leafy hedge sprig dotted with tiny white & blush-pink flower buds!
    """
    W, H = 512, 512
    canvas = np.zeros((H, W, 4), dtype=np.float32)
    rng = random.Random(801)

    for panel_idx, u_off in enumerate((0.0, 0.5)):
        cx0 = u_off + 0.25
        draw_segment(canvas, cx0, 0.05, cx0, 0.72, 0.010, (0.24, 0.22, 0.15))
        sub_b = [
            ((cx0, 0.24), (u_off + 0.10, 0.52)),
            ((cx0, 0.24), (u_off + 0.40, 0.52)),
            ((cx0, 0.46), (u_off + 0.12, 0.78)),
            ((cx0, 0.46), (u_off + 0.38, 0.78)),
            ((cx0, 0.50), (cx0, 0.86)),
        ]
        for (x0, y0), (x1, y1) in sub_b:
            draw_segment(canvas, x0, y0, x1, y1, 0.006, (0.24, 0.28, 0.14))
            b_ang = math.atan2(y1 - y0, x1 - x0)
            for k in range(7):
                t = 0.12 + 0.85 * (k / 6.0)
                lx = x0 + (x1 - x0) * t
                ly = y0 + (y1 - y0) * t
                for side in (-1.0, 1.0):
                    ang = b_ang + side * rng.uniform(0.45, 1.10)
                    ll = rng.uniform(0.068, 0.098)
                    lw = ll * rng.uniform(0.52, 0.66)
                    # Fresh bright lime-green young shoots near top, rich dark forest-green below
                    h_f = max(0.0, min(1.0, (ly - 0.20) / 0.68))
                    c0 = (0.09 + 0.14 * h_f, 0.25 + 0.22 * h_f, 0.08 + 0.04 * h_f)
                    c1 = (0.18 + 0.24 * h_f, 0.42 + 0.28 * h_f, 0.11 + 0.07 * h_f)
                    draw_leaf(canvas, lx, ly, ll, lw, ang, c0, c1, vein_boost=0.12, pointiness=0.66)

        # Panel 1: add delicate clusters of tiny white & soft-pink flower buds!
        if panel_idx == 1:
            bud_pts = [
                (u_off + 0.16, 0.64), (u_off + 0.24, 0.74), (u_off + 0.34, 0.66),
                (u_off + 0.28, 0.84), (u_off + 0.18, 0.78), (u_off + 0.36, 0.80),
                (u_off + 0.25, 0.56), (u_off + 0.14, 0.50), (u_off + 0.38, 0.52),
            ]
            for bi, (bx, by) in enumerate(bud_pts):
                if bi % 3 == 0:
                    # Blush-pink campus bud
                    draw_blossom_2d(canvas, bx, by, 0.036, 5, rng.uniform(0, 6.28),
                                    (0.88, 0.42, 0.58), (0.98, 0.66, 0.78), (1.0, 0.84, 0.90))
                else:
                    # Creamy jasmine-white campus bud
                    draw_blossom_2d(canvas, bx, by, 0.034, 5, rng.uniform(0, 6.28),
                                    (0.88, 0.86, 0.74), (0.98, 0.98, 0.94), (1.0, 1.0, 0.98))

    left = dilate_rgb_into_alpha(canvas[:, :W // 2, :], iterations=14)
    right = dilate_rgb_into_alpha(canvas[:, W // 2:, :], iterations=14)
    canvas[:, :W // 2, :] = left
    canvas[:, W // 2:, :] = right

    noise_r = fbm_tileable(W, H, 16, 16, octaves=2, seed=802)
    r_val = np.clip(0.48 + 0.16 * noise_r, 0.36, 0.68)
    rough = np.zeros((H, W, 4), dtype=np.float32)
    rough[:, :, :3] = r_val[:, :, None]
    rough[:, :, 3] = 1.0

    luma = 0.299 * canvas[:, :, 0] + 0.587 * canvas[:, :, 1] + 0.114 * canvas[:, :, 2]
    norm = height_to_normal_map(luma * canvas[:, :, 3], strength=1.8)

    return (
        make_packed_image("UT_ShrubAtlas_Albedo", canvas, has_alpha=True, is_data=False),
        make_packed_image("UT_ShrubAtlas_Normal", norm, has_alpha=False, is_data=True),
        make_packed_image("UT_ShrubAtlas_Rough", rough, has_alpha=False, is_data=True),
    )


def build_shrub(shrub_fol_mat):
    rng = random.Random(202644)

    bm_f = bmesh.new()
    uv_f = bm_f.loops.layers.uv.new("UVMap")
    col_f = bm_f.loops.layers.float_color.new("Color")

    # Multi-mound sculpted botanical shrub (~2.25m wide x 1.8m deep x 1.32m high)
    mounds = [
        (Vector((0.00, -0.04, 0.70)), 0.74, 0.64, 0.64, 46, 22),
        (Vector((-0.62, 0.10, 0.52)), 0.56, 0.48, 0.50, 34, 15),
        (Vector((0.62,  0.08, 0.54)), 0.58, 0.50, 0.52, 34, 16),
        (Vector((-0.20, 0.40, 0.42)), 0.48, 0.42, 0.42, 26, 12),
        (Vector((0.28, -0.38, 0.45)), 0.50, 0.44, 0.44, 26, 12),
    ]

    crown_ctr = Vector((0.0, 0.0, 0.55))

    for pos, rx, ry, rz, n_leaf, n_bud in mounds:
        # Leafy dark-to-lime green ornamental sprigs (Left panel: U in [0.01, 0.49])
        add_foliage_cluster_cards(
            bm_f, uv_f, col_f, pos, rx, ry, rz,
            n_cards=n_leaf, rng=rng, crown_center=crown_ctr, crown_radius=1.15,
            u_range=(0.01, 0.49), card_scale=0.90, flat_bias=0.04, dome_roll=0.88,
            tint_fn=lambda p, ao: col_srgb(min(1.0, ao * 0.94), min(1.0, ao * 1.05), min(1.0, ao * 0.88))
        )
        # Delicate white & blush-pink flower-bud crown sprigs (Right panel: U in [0.51, 0.99])
        add_foliage_cluster_cards(
            bm_f, uv_f, col_f, pos + Vector((0, 0, rz * 0.24)), rx * 0.84, ry * 0.84, rz * 0.76,
            n_cards=n_bud, rng=rng, crown_center=crown_ctr, crown_radius=1.15,
            u_range=(0.51, 0.99), card_scale=0.82, flat_bias=0.02, dome_roll=0.80,
            tint_fn=lambda p, ao: col_srgb(min(1.0, 0.86 + 0.14 * ao), min(1.0, 0.88 + 0.12 * ao), min(1.0, 0.86 + 0.14 * ao))
        )

    # Strictly ground bottom vertices at z >= 0.0
    for v in bm_f.verts:
        if v.co.z < 0.0:
            v.co.z = 0.0

    shrub_obj = finalize_bmesh_object(bm_f, "UT_Tree_Shrub_Foliage", shrub_fol_mat,
                                      radial_normal_center=crown_ctr, radial_blend=0.60)
    return shrub_obj


def main():
    glb_out, do_render, render_out = parse_cli_args(DEFAULT_GLB_OUT, DEFAULT_RENDER_OUT)
    clear_scene()

    shrub_alb, shrub_norm, shrub_rough = build_shrub_atlas()
    shrub_fol_mat = create_pbr_material(
        "UT_Mat_Shrub_Foliage", shrub_alb, shrub_norm, shrub_rough,
        use_vertex_color=True, double_sided=True, alpha_cutoff=0.45,
        normal_strength=0.62, sss_weight=0.20, specular_ior=0.46,
    )

    shrub_f = build_shrub(shrub_fol_mat)
    objs = [shrub_f]
    ground_species_pair(objs)

    stats = report_mesh_stats(objs)
    for k, v in stats.items():
        print(f"  {k:28s}: {v}")

    export_trees_glb(objs, glb_out)
    verify_glb(glb_out)

    if do_render:
        render_single_asset_showcase(objs, render_out)


if __name__ == "__main__":
    main()
