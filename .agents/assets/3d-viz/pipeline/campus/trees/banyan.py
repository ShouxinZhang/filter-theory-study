#!/usr/bin/env python3
"""Atomic Blender pipeline for campus.trees.banyan (UT_Tree_Banyan_Trunk + UT_Tree_Banyan_Foliage)."""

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

DEFAULT_GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/campus/trees/banyan.glb")
DEFAULT_RENDER_OUT = os.path.join(TASK_DIR, "outputs/renders/campus/trees_banyan_showcase.png")

def build_banyan_leaf_atlas():
    """512x512 RGBA Lingnan Banyan (Ficus microcarpa) twig spray with ~110 crisp small glossy oval leaves."""
    W, H = 512, 512
    canvas = np.zeros((H, W, 4), dtype=np.float32)
    rng = random.Random(509)

    twig_col = (0.28, 0.22, 0.16)
    branches = [
        ((0.50, 0.04), (0.50, 0.34), 0.013),
        ((0.50, 0.30), (0.22, 0.50), 0.009),
        ((0.50, 0.30), (0.78, 0.50), 0.009),
        ((0.50, 0.32), (0.50, 0.74), 0.009),
        ((0.22, 0.50), (0.10, 0.72), 0.006),
        ((0.22, 0.50), (0.30, 0.78), 0.006),
        ((0.78, 0.50), (0.90, 0.72), 0.006),
        ((0.78, 0.50), (0.70, 0.78), 0.006),
        ((0.50, 0.54), (0.34, 0.86), 0.006),
        ((0.50, 0.54), (0.66, 0.86), 0.006),
        ((0.50, 0.68), (0.50, 0.90), 0.006),
    ]
    for (x0, y0), (x1, y1), w in branches:
        draw_segment(canvas, x0, y0, x1, y1, w, twig_col)

    # Dense small-leaf Lingnan Ficus clusters (3 depth layers: shadow -> lush mid -> sunlit emerald-jade)
    leaf_specs = []
    for (x0, y0), (x1, y1), _ in branches[1:]:
        b_ang = math.atan2(y1 - y0, x1 - x0)
        n_l = 6
        for i in range(n_l):
            t = (i + 0.25) / n_l
            bx = x0 + (x1 - x0) * t + rng.uniform(-0.025, 0.025)
            by = y0 + (y1 - y0) * t + rng.uniform(-0.025, 0.025)
            for side in (-1.0, 1.0):
                ang = b_ang + side * rng.uniform(0.38, 1.25) + rng.uniform(-0.20, 0.20)
                ll = rng.uniform(0.072, 0.108)
                lw = ll * rng.uniform(0.48, 0.60)
                layer = 0 if i < 2 else (1 if i < 4 else 2)
                leaf_specs.append((layer, bx, by, ll, lw, ang))

    # Perimeter & crown-tip small glossy Ficus leaves for a rich organic silhouette
    for _ in range(28):
        ang_c = rng.uniform(0.15 * math.pi, 0.85 * math.pi)
        rad_c = rng.uniform(0.18, 0.42)
        bx = 0.50 + math.cos(ang_c) * rad_c * 1.05
        by = 0.46 + math.sin(ang_c) * rad_c * 1.05
        ang = ang_c + rng.uniform(-0.75, 0.75)
        ll = rng.uniform(0.070, 0.105)
        lw = ll * rng.uniform(0.48, 0.60)
        leaf_specs.append((rng.choice([1, 2, 2]), bx, by, ll, lw, ang))

    leaf_specs.sort(key=lambda x: x[0])
    for layer, bx, by, ll, lw, ang in leaf_specs:
        j = rng.uniform(-0.03, 0.03)
        if layer == 0:
            c0 = (0.06 + j, 0.21 + j, 0.07)
            c1 = (0.12 + j, 0.32 + j, 0.10)
        elif layer == 1:
            c0 = (0.11 + j, 0.32 + j, 0.09)
            c1 = (0.21 + j, 0.48 + j, 0.13)
        else:
            c0 = (0.17 + j, 0.42 + j, 0.12)
            c1 = (0.33 + j, 0.61 + j, 0.17)
        draw_leaf(canvas, bx, by, ll, lw, ang, c0, c1, vein_boost=0.13, pointiness=0.72, curve=rng.uniform(-0.18, 0.18))

    canvas = dilate_rgb_into_alpha(canvas, iterations=14)

    noise_r = fbm_tileable(W, H, 16, 16, octaves=3, seed=502)
    r_val = np.clip(0.45 + 0.16 * noise_r, 0.35, 0.66)
    rough = np.zeros((H, W, 4), dtype=np.float32)
    rough[:, :, :3] = r_val[:, :, None]
    rough[:, :, 3] = 1.0

    luma = 0.299 * canvas[:, :, 0] + 0.587 * canvas[:, :, 1] + 0.114 * canvas[:, :, 2]
    norm = height_to_normal_map(luma * canvas[:, :, 3] + 0.25 * noise_r, strength=2.0)

    return (
        make_packed_image("UT_BanyanLeaf_Albedo", canvas, has_alpha=True, is_data=False),
        make_packed_image("UT_BanyanLeaf_Normal", norm, has_alpha=False, is_data=True),
        make_packed_image("UT_BanyanLeaf_Rough", rough, has_alpha=False, is_data=True),
    )


def build_banyan(bark_mat, banyan_fol_mat):
    rng = random.Random(202611)

    bm_t = bmesh.new()
    uv_t = bm_t.loops.layers.uv.new("UVMap")
    col_t = bm_t.loops.layers.float_color.new("Color")

    def bark_col(p, frac):
        h_t = max(0.0, min(1.0, p.z / 7.2))
        ao = 0.72 + 0.24 * h_t
        return col_srgb(ao * 0.94, ao * 0.91, ao * 0.87)

    # 1. Buttressed root base & gnarled trunk (z = 0.0 to 2.70 m)
    trunk_pts = eval_cubic_bezier(
        Vector((0.0, 0.0, 0.0)),
        Vector((0.14, -0.07, 0.92)),
        Vector((-0.09, 0.09, 1.90)),
        Vector((0.04, 0.03, 2.70)),
        steps=7
    )
    trunk_radii = [0.64, 0.52, 0.45, 0.42, 0.41, 0.42, 0.44, 0.42]

    def banyan_buttress(r_base, ang, frac, pt):
        flare = math.exp(-max(0.0, pt.z) / 0.92)
        lobe = max(0.0, math.cos(5.0 * ang + 0.35)) ** 2
        lobe2 = max(0.0, math.cos(3.0 * ang - 1.05)) ** 2
        return r_base * (1.0 + flare * (0.46 * lobe + 0.20 * lobe2))

    add_curved_tube(
        bm_t, uv_t, col_t, trunk_pts, trunk_radii, sides=9,
        cap_start=True, cap_end=True, color_fn=bark_col,
        uv_v_range=(0.0, 1.8), uv_u_repeat=2.0,
        buttress_fn=banyan_buttress, twist_rate=0.30
    )

    # 2. Five gnarled spreading limbs + 10 secondary branches + 12 drooping aerial roots
    limb_specs = [
        (10,  3.15, 6.15, 1.05, 0.27, 0.075),
        (82,  2.95, 6.55, 1.20, 0.26, 0.075),
        (154, 3.20, 5.85, 0.92, 0.27, 0.075),
        (226, 3.00, 6.35, 1.12, 0.25, 0.070),
        (298, 2.85, 6.75, 1.25, 0.24, 0.070),
    ]

    clusters = []  # (pos, rx, ry, rz, n_cards)
    root_top = trunk_pts[-1]

    for idx, (az_deg, reach, end_z, lift, r0, r1) in enumerate(limb_specs):
        az = math.radians(az_deg + rng.uniform(-7, 7))
        dx, dy = math.cos(az), math.sin(az)

        p0 = root_top + Vector((dx * 0.14, dy * 0.14, -0.25))
        p1 = root_top + Vector((dx * reach * 0.34, dy * reach * 0.34, lift * 0.85))
        p2 = root_top + Vector((dx * reach * 0.72, dy * reach * 0.72, (end_z - root_top.z) * 0.72 + 0.30))
        p3 = Vector((dx * reach, dy * reach, end_z))

        l_pts = eval_cubic_bezier(p0, p1, p2, p3, steps=5)
        l_rad = [r0 * (1.0 - t) + r1 * t for t in [i / 5.0 for i in range(6)]]
        add_curved_tube(
            bm_t, uv_t, col_t, l_pts, l_rad, sides=6,
            cap_start=False, cap_end=True, color_fn=bark_col,
            uv_v_range=(0.0, 2.2), uv_u_repeat=1.2
        )
        clusters.append((p3 + Vector((dx * 0.18, dy * 0.18, 0.35)), 1.42, 1.36, 1.15, 16))

        for fork_i, (d_az, d_r, d_z) in enumerate([(-38.0, 1.15, 0.75), (40.0, 1.10, 1.30)]):
            start_pt = l_pts[2 + fork_i]
            faz = az + math.radians(d_az + rng.uniform(-8, 8))
            fdx, fdy = math.cos(faz), math.sin(faz)
            fp1 = start_pt + Vector((fdx * d_r * 0.45, fdy * d_r * 0.45, d_z * 0.55))
            fp2 = start_pt + Vector((fdx * d_r * 0.80, fdy * d_r * 0.80, d_z * 0.90))
            fp3 = start_pt + Vector((fdx * d_r, fdy * d_r, d_z))
            add_curved_tube(
                bm_t, uv_t, col_t, eval_cubic_bezier(start_pt, fp1, fp2, fp3, steps=3),
                [0.13, 0.095, 0.065, 0.042], sides=5,
                cap_start=False, cap_end=True, color_fn=bark_col,
                uv_v_range=(0.0, 1.3), uv_u_repeat=1.0
            )
            clusters.append((fp3 + Vector((0, 0, 0.30)), 1.32, 1.28, 1.08, 14))

        # Drooping Lingnan Banyan aerial roots (气根)
        for ar_i, (anchor_idx, end_z_ar, thick) in enumerate([
            (2, 0.0 if idx % 2 == 0 else rng.uniform(0.55, 1.30), 0.040 if idx % 2 == 0 else 0.025),
            (3, rng.uniform(1.25, 2.40), 0.024),
        ]):
            top_ar = l_pts[anchor_idx] - Vector((0, 0, 0.06))
            bot_ar = Vector((top_ar.x + rng.uniform(-0.18, 0.18), top_ar.y + rng.uniform(-0.18, 0.18), end_z_ar))
            mid1 = top_ar.lerp(bot_ar, 0.35) + Vector((rng.uniform(-0.10, 0.10), rng.uniform(-0.10, 0.10), 0.0))
            mid2 = top_ar.lerp(bot_ar, 0.70) + Vector((rng.uniform(-0.08, 0.08), rng.uniform(-0.08, 0.08), 0.0))
            ar_rad = [thick, thick * 0.84, thick * 0.74, thick * 0.72, thick * (1.28 if end_z_ar == 0.0 else 0.45)]
            add_curved_tube(
                bm_t, uv_t, col_t, eval_cubic_bezier(top_ar, mid1, mid2, bot_ar, steps=4),
                ar_rad, sides=4, cap_start=False, cap_end=True, color_fn=bark_col,
                uv_v_range=(0.0, 1.6), uv_u_repeat=0.8
            )

    # Central leader branch
    c_pts = eval_cubic_bezier(
        root_top - Vector((0, 0, 0.1)),
        Vector((-0.22, 0.16, 4.2)),
        Vector((0.18, -0.14, 6.0)),
        Vector((0.06, 0.10, 7.55)),
        steps=4
    )
    add_curved_tube(
        bm_t, uv_t, col_t, c_pts, [0.22, 0.18, 0.14, 0.10, 0.055], sides=5,
        cap_start=False, cap_end=True, color_fn=bark_col, uv_v_range=(0.0, 2.0), uv_u_repeat=1.0
    )

    # Upper dome + mid-body fullness + outer billowing skirt (24 rich clusters -> ~360 3D arched boughs!)
    clusters.extend([
        (Vector((0.06, 0.10, 7.95)), 1.62, 1.55, 1.18, 18),
        (Vector((-1.30, 0.88, 7.45)), 1.48, 1.42, 1.12, 16),
        (Vector((1.38, -0.72, 7.38)), 1.48, 1.40, 1.10, 16),
        (Vector((-0.45, -1.45, 7.15)), 1.42, 1.40, 1.08, 16),
        (Vector((0.55, 1.48, 7.25)), 1.42, 1.40, 1.08, 16),
        (Vector((2.70, 1.00, 5.20)), 1.34, 1.28, 0.98, 14),
        (Vector((-2.65, -0.92, 5.15)), 1.36, 1.28, 0.98, 14),
        (Vector((0.92, -2.70, 5.20)), 1.32, 1.34, 0.98, 14),
        (Vector((-1.00, 2.65, 5.35)), 1.32, 1.30, 0.98, 14),
    ])

    bm_f = bmesh.new()
    uv_f = bm_f.loops.layers.uv.new("UVMap")
    col_f = bm_f.loops.layers.float_color.new("Color")

    crown_ctr = Vector((0.0, 0.0, 6.25))
    for pos, rx, ry, rz, n_c in clusters:
        c_shift = rng.uniform(-0.06, 0.06)
        def banyan_tint(p, ao, cs=c_shift):
            return col_srgb(
                min(1.0, ao * (0.94 + cs)),
                min(1.0, ao * (1.03 + cs * 0.5)),
                min(1.0, ao * 0.90),
            )
        add_foliage_cluster_cards(
            bm_f, uv_f, col_f, pos, rx, ry, rz,
            n_cards=n_c, rng=rng, crown_center=crown_ctr, crown_radius=4.3,
            u_range=(0.01, 0.99), card_scale=1.16, flat_bias=0.06, dome_roll=0.82, tint_fn=banyan_tint
        )

    trunk_obj = finalize_bmesh_object(bm_t, "UT_Tree_Banyan_Trunk", bark_mat)
    fol_obj = finalize_bmesh_object(bm_f, "UT_Tree_Banyan_Foliage", banyan_fol_mat,
                                    radial_normal_center=crown_ctr, radial_blend=0.62)
    return trunk_obj, fol_obj


def main():
    glb_out, do_render, render_out = parse_cli_args(DEFAULT_GLB_OUT, DEFAULT_RENDER_OUT)
    clear_scene()

    bark_alb, bark_norm, bark_rough = build_bark_textures()
    banyan_alb, banyan_norm, banyan_rough = build_banyan_leaf_atlas()

    bark_mat = create_pbr_material(
        "UT_Mat_Bark", bark_alb, bark_norm, bark_rough,
        use_vertex_color=True, double_sided=False, alpha_cutoff=None,
        normal_strength=1.05, sss_weight=0.0, specular_ior=0.35,
    )
    banyan_fol_mat = create_pbr_material(
        "UT_Mat_Banyan_Foliage", banyan_alb, banyan_norm, banyan_rough,
        use_vertex_color=True, double_sided=True, alpha_cutoff=0.45,
        normal_strength=0.65, sss_weight=0.22, specular_ior=0.48,
    )

    banyan_t, banyan_f = build_banyan(bark_mat, banyan_fol_mat)
    objs = [banyan_t, banyan_f]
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
