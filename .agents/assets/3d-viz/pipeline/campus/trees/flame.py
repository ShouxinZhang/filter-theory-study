#!/usr/bin/env python3
"""Atomic Blender pipeline for campus.trees.flame (UT_Tree_Flame_Trunk + UT_Tree_Flame_Foliage)."""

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
    build_bark_textures,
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

DEFAULT_GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/campus/trees/flame.glb")
DEFAULT_RENDER_OUT = os.path.join(TASK_DIR, "outputs/renders/campus/trees_flame_showcase.png")

def build_flame_atlas():
    """
    512x512 RGBA Two-Panel Flame / Bauhinia Tree Atlas (1 single material!):
      Left  Panel (U in [0.00, 0.50]): Lacy bipinnate fern-like bright-green foliage spray
      Right Panel (U in [0.50, 1.00]): Vibrant coral-pink & warm flame-orange blossom bouquet!
    """
    W, H = 512, 512
    canvas = np.zeros((H, W, 4), dtype=np.float32)
    rng = random.Random(701)

    # --- LEFT PANEL (U in [0.02..0.48]): Delicate bipinnate fern-like Flame foliage ---
    stem_col = (0.28, 0.38, 0.15)
    # Central petiole + 7 feathery pinna ribs fanning out
    draw_segment(canvas, 0.25, 0.05, 0.25, 0.90, 0.008, stem_col)
    pinnae = [
        ((0.25, 0.22), (0.08, 0.40)),
        ((0.25, 0.22), (0.42, 0.40)),
        ((0.25, 0.40), (0.05, 0.62)),
        ((0.25, 0.40), (0.45, 0.62)),
        ((0.25, 0.58), (0.08, 0.80)),
        ((0.25, 0.58), (0.42, 0.80)),
        ((0.25, 0.72), (0.14, 0.93)),
        ((0.25, 0.72), (0.36, 0.93)),
        ((0.25, 0.76), (0.25, 0.96)),
    ]
    for (x0, y0), (x1, y1) in pinnae:
        draw_segment(canvas, x0, y0, x1, y1, 0.0045, stem_col)
        b_ang = math.atan2(y1 - y0, x1 - x0)
        n_leaflets = 11
        for k in range(n_leaflets):
            t = 0.10 + 0.88 * (k / (n_leaflets - 1))
            lx = x0 + (x1 - x0) * t
            ly = y0 + (y1 - y0) * t
            sz = 0.044 * (0.75 + 0.35 * math.sin(math.pi * t))
            for side in (-1.0, 1.0):
                ang = b_ang + side * rng.uniform(0.75, 1.15)
                j = rng.uniform(-0.03, 0.03)
                draw_leaf(
                    canvas, lx, ly,
                    length=sz, width=sz * 0.46, angle_rad=ang,
                    color_base=(0.17 + j, 0.44 + j, 0.12),
                    color_tip=(0.35 + j, 0.67 + j, 0.18),
                    vein_boost=0.10, pointiness=0.65
                )

    # --- RIGHT PANEL (U in [0.52..0.98]): Lush Coral-Pink & Flame-Orange Blossom Bouquet! ---
    # Subtle green base stem & few framing fern leaves behind the flowers
    draw_segment(canvas, 0.75, 0.06, 0.75, 0.62, 0.007, (0.26, 0.34, 0.14))
    for fx, fy, ang in [
        (0.75, 0.20, 2.3), (0.75, 0.20, 0.8), (0.64, 0.38, 2.6), (0.86, 0.38, 0.5),
        (0.62, 0.60, 2.2), (0.88, 0.60, 0.9),
    ]:
        draw_leaf(canvas, fx, fy, 0.095, 0.042, ang, (0.16, 0.40, 0.12), (0.30, 0.58, 0.16), pointiness=0.7)

    # 20 rich overlapping coral-pink, bauhinia-rose & warm flame-orange 5-petal blossoms!
    blossom_styles = [
        # (throat, mid, tip)
        ((0.76, 0.12, 0.26), (0.96, 0.32, 0.50), (0.99, 0.54, 0.68)),  # 宫粉紫荆 coral-pink
        ((0.82, 0.16, 0.36), (0.98, 0.44, 0.64), (1.00, 0.68, 0.80)),  # luminous bauhinia rose
        ((0.78, 0.16, 0.06), (0.98, 0.38, 0.14), (1.00, 0.58, 0.24)),  # 凤凰木 flame-orange
        ((0.72, 0.08, 0.14), (0.95, 0.24, 0.24), (0.99, 0.46, 0.34)),  # scarlet-coral
    ]
    flower_positions = [
        # Back layer
        (0.64, 0.34, 0.072), (0.86, 0.35, 0.070), (0.58, 0.54, 0.068), (0.91, 0.54, 0.070),
        (0.62, 0.74, 0.068), (0.87, 0.73, 0.068), (0.75, 0.86, 0.070), (0.74, 0.26, 0.065),
        # Mid-front lush bouquet crest
        (0.68, 0.46, 0.076), (0.82, 0.46, 0.075), (0.64, 0.64, 0.076), (0.85, 0.64, 0.074),
        (0.75, 0.55, 0.082), (0.70, 0.76, 0.074), (0.81, 0.77, 0.072), (0.75, 0.40, 0.076),
        (0.75, 0.68, 0.078), (0.66, 0.84, 0.064), (0.84, 0.84, 0.064),
    ]
    for idx, (cx, cy, rad) in enumerate(flower_positions):
        st = blossom_styles[idx % len(blossom_styles)]
        draw_blossom_2d(
            canvas, cx + rng.uniform(-0.015, 0.015), cy + rng.uniform(-0.015, 0.015),
            radius=rad * rng.uniform(0.92, 1.12), n_petals=5,
            rot_rad=rng.uniform(0.0, 2.0 * math.pi),
            col_throat=st[0], col_mid=st[1], col_tip=st[2]
        )

    # Dilate each half independently so green & pink never bleed across the U=0.5 seam!
    left = dilate_rgb_into_alpha(canvas[:, :W // 2, :], iterations=14)
    right = dilate_rgb_into_alpha(canvas[:, W // 2:, :], iterations=14)
    canvas[:, :W // 2, :] = left
    canvas[:, W // 2:, :] = right

    noise_r = fbm_tileable(W, H, 16, 16, octaves=3, seed=702)
    r_val = np.clip(0.50 + 0.16 * noise_r, 0.38, 0.70)
    rough = np.zeros((H, W, 4), dtype=np.float32)
    rough[:, :, :3] = r_val[:, :, None]
    rough[:, :, 3] = 1.0

    luma = 0.299 * canvas[:, :, 0] + 0.587 * canvas[:, :, 1] + 0.114 * canvas[:, :, 2]
    norm = height_to_normal_map(luma * canvas[:, :, 3], strength=1.8)

    return (
        make_packed_image("UT_FlameAtlas_Albedo", canvas, has_alpha=True, is_data=False),
        make_packed_image("UT_FlameAtlas_Normal", norm, has_alpha=False, is_data=True),
        make_packed_image("UT_FlameAtlas_Rough", rough, has_alpha=False, is_data=True),
    )


def build_flame_tree(bark_mat, flame_fol_mat):
    rng = random.Random(202633)

    bm_t = bmesh.new()
    uv_t = bm_t.loops.layers.uv.new("UVMap")
    col_t = bm_t.loops.layers.float_color.new("Color")

    def flame_bark_col(p, frac):
        h_t = max(0.0, min(1.0, p.z / 6.0))
        ao = 0.78 + 0.18 * h_t
        return col_srgb(ao * 0.96, ao * 0.93, ao * 0.90)

    # Graceful slightly curving trunk (z = 0.0 to 2.30 m)
    t_pts = eval_cubic_bezier(
        Vector((0.0, 0.0, 0.0)),
        Vector((-0.08, 0.06, 0.78)),
        Vector((0.09, -0.05, 1.60)),
        Vector((0.04, 0.02, 2.30)),
        steps=6
    )
    t_rad = [0.42, 0.33, 0.29, 0.27, 0.26, 0.27, 0.26]

    def gentle_flare(r_base, ang, frac, pt):
        fl = math.exp(-max(0.0, pt.z) / 0.62)
        return r_base * (1.0 + fl * 0.22 * (max(0.0, math.cos(4.0 * ang + 0.5)) ** 2))

    add_curved_tube(
        bm_t, uv_t, col_t, t_pts, t_rad, sides=8,
        cap_start=True, cap_end=True, color_fn=flame_bark_col,
        uv_v_range=(0.0, 1.5), uv_u_repeat=1.8, buttress_fn=gentle_flare
    )

    fork_base = t_pts[-1]
    canopy_pads = []  # (pos, rx, ry, rz, n_green, n_blossom)

    # 5 graceful spreading umbrella limbs (tightened to crown width ~7.5 m, height ~8.0 m)
    limb_specs = [
        (18,  2.55, 5.25, 0.19, 0.062),
        (90,  2.65, 5.60, 0.19, 0.062),
        (162, 2.50, 5.15, 0.18, 0.058),
        (234, 2.68, 5.45, 0.19, 0.062),
        (306, 2.45, 5.70, 0.18, 0.058),
    ]

    for az_deg, reach, end_z, r0, r1 in limb_specs:
        az = math.radians(az_deg + rng.uniform(-6, 6))
        dx, dy = math.cos(az), math.sin(az)

        p0 = fork_base + Vector((dx * 0.08, dy * 0.08, -0.15))
        p1 = fork_base + Vector((dx * reach * 0.30, dy * reach * 0.30, 1.15))
        p2 = fork_base + Vector((dx * reach * 0.68, dy * reach * 0.68, end_z - fork_base.z - 0.10))
        p3 = Vector((dx * reach, dy * reach, end_z))
        l_pts = eval_cubic_bezier(p0, p1, p2, p3, steps=5)
        l_rad = [r0 * (1.0 - t) + r1 * t for t in [i / 5.0 for i in range(6)]]

        add_curved_tube(
            bm_t, uv_t, col_t, l_pts, l_rad, sides=6,
            cap_start=False, cap_end=True, color_fn=flame_bark_col,
            uv_v_range=(0.0, 1.8), uv_u_repeat=1.0
        )
        canopy_pads.append((p3 + Vector((dx * 0.15, dy * 0.15, 0.25)), 1.24, 1.18, 0.72, 11, 7))

        for fi, (d_az, d_r, d_z) in enumerate([(-36, 0.96, 0.65), (38, 0.90, 1.10)]):
            sp = l_pts[2 + fi]
            faz = az + math.radians(d_az + rng.uniform(-6, 6))
            fdx, fdy = math.cos(faz), math.sin(faz)
            fp1 = sp + Vector((fdx * d_r * 0.45, fdy * d_r * 0.45, d_z * 0.60))
            fp2 = sp + Vector((fdx * d_r * 0.80, fdy * d_r * 0.80, d_z * 0.92))
            fp3 = sp + Vector((fdx * d_r, fdy * d_r, d_z))
            add_curved_tube(
                bm_t, uv_t, col_t, eval_cubic_bezier(sp, fp1, fp2, fp3, steps=3),
                [0.10, 0.075, 0.052, 0.034], sides=5,
                cap_start=False, cap_end=True, color_fn=flame_bark_col,
                uv_v_range=(0.0, 1.2), uv_u_repeat=1.0
            )
            canopy_pads.append((fp3 + Vector((0, 0, 0.22)), 1.14, 1.10, 0.68, 10, 7))

    # Central parasol crown pads (reaches z ~ 8.0 m)
    canopy_pads.extend([
        (Vector((0.04, 0.04, 6.95)), 1.40, 1.34, 0.76, 13, 10),
        (Vector((-1.05, 0.75, 6.55)), 1.24, 1.18, 0.72, 11, 8),
        (Vector((1.08, -0.65, 6.48)), 1.24, 1.18, 0.70, 11, 8),
        (Vector((-0.30, -1.10, 6.40)), 1.20, 1.16, 0.68, 10, 7),
        (Vector((0.40, 1.12, 6.50)), 1.20, 1.16, 0.70, 10, 7),
    ])

    bm_f = bmesh.new()
    uv_f = bm_f.loops.layers.uv.new("UVMap")
    col_f = bm_f.loops.layers.float_color.new("Color")

    crown_ctr = Vector((0.0, 0.0, 5.55))

    for pos, rx, ry, rz, n_green, n_bloss in canopy_pads:
        # 1) Feathery fern-like green foliage layer (Left atlas panel: U in [0.01, 0.49])
        add_foliage_cluster_cards(
            bm_f, uv_f, col_f, pos, rx, ry, rz,
            n_cards=n_green, rng=rng, crown_center=crown_ctr, crown_radius=3.7,
            u_range=(0.01, 0.49), card_scale=1.18, flat_bias=0.26, dome_roll=0.68,
            tint_fn=lambda p, ao: col_srgb(min(1.0, ao * 0.96), min(1.0, ao * 1.03), min(1.0, ao * 0.90))
        )
        # 2) Vibrant coral-pink & flame-orange blossom bouquets crowning top & rim (Right atlas panel: U in [0.51, 0.99])
        blossom_ctr = pos + Vector((0.0, 0.0, rz * 0.34))
        add_foliage_cluster_cards(
            bm_f, uv_f, col_f, blossom_ctr, rx * 0.88, ry * 0.88, rz * 0.74,
            n_cards=n_bloss, rng=rng, crown_center=crown_ctr, crown_radius=3.7,
            u_range=(0.51, 0.99), card_scale=0.96, flat_bias=0.18, dome_roll=0.65,
            tint_fn=lambda p, ao: col_srgb(min(1.0, 0.86 + 0.14 * ao), min(1.0, 0.84 + 0.14 * ao), min(1.0, 0.84 + 0.14 * ao))
        )

    trunk_obj = finalize_bmesh_object(bm_t, "UT_Tree_Flame_Trunk", bark_mat)
    fol_obj = finalize_bmesh_object(bm_f, "UT_Tree_Flame_Foliage", flame_fol_mat,
                                    radial_normal_center=crown_ctr, radial_blend=0.58)
    return trunk_obj, fol_obj


def main():
    glb_out, do_render, render_out = parse_cli_args(DEFAULT_GLB_OUT, DEFAULT_RENDER_OUT)
    clear_scene()

    bark_alb, bark_norm, bark_rough = build_bark_textures()
    flame_alb, flame_norm, flame_rough = build_flame_atlas()

    bark_mat = create_pbr_material(
        "UT_Mat_Bark", bark_alb, bark_norm, bark_rough,
        use_vertex_color=True, double_sided=False, alpha_cutoff=None,
        normal_strength=1.05, sss_weight=0.0, specular_ior=0.35,
    )
    flame_fol_mat = create_pbr_material(
        "UT_Mat_Flame_Foliage", flame_alb, flame_norm, flame_rough,
        use_vertex_color=True, double_sided=True, alpha_cutoff=0.45,
        normal_strength=0.60, sss_weight=0.24, specular_ior=0.46,
    )

    flame_t, flame_f = build_flame_tree(bark_mat, flame_fol_mat)
    objs = [flame_t, flame_f]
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
