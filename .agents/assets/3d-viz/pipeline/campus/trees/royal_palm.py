#!/usr/bin/env python3
"""Atomic Blender pipeline for campus.trees.royal_palm (UT_Tree_RoyalPalm_Trunk + UT_Tree_RoyalPalm_Foliage)."""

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

DEFAULT_GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/campus/trees/royal_palm.glb")
DEFAULT_RENDER_OUT = os.path.join(TASK_DIR, "outputs/renders/campus/trees_royal_palm_showcase.png")

def build_palm_trunk_textures():
    """
    Royal Palm combined single-material trunk+crownshaft texture (256x512):
      V in [0.00, 0.79]: Weathered pale concrete-gray ringed woody trunk
      V in [0.79, 0.815]: Dark fibrous collar seam
      V in [0.815, 1.00]: Glossy smooth emerald-green upper crownshaft
    """
    W, H = 256, 512
    ys = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]
    xs = np.linspace(0.0, 1.0, W, dtype=np.float32)[None, :]

    noise_f = fbm_tileable(W, H, 12, 24, octaves=3, seed=71)
    fine_grain = fbm_tileable(W, H, 28, 36, octaves=2, seed=83)

    ring_phase = ys * 26.0 + 0.16 * (noise_f - 0.5)
    ring_wave = 0.5 + 0.5 * np.sin(ring_phase * 2.0 * np.pi)
    scar_line = np.exp(-np.power((ring_phase - np.round(ring_phase)) / 0.10, 2.0))

    t_shaft = np.clip((ys - 0.795) / 0.016, 0.0, 1.0)
    collar = np.exp(-np.power((ys - 0.793) / 0.013, 2.0))

    # Authentic weathered ash-gray Royal Palm trunk (not bleached white!)
    wood_r = 0.50 + 0.09 * ring_wave - 0.16 * scar_line + 0.06 * (fine_grain - 0.5)
    wood_g = 0.49 + 0.09 * ring_wave - 0.15 * scar_line + 0.06 * (fine_grain - 0.5)
    wood_b = 0.45 + 0.08 * ring_wave - 0.14 * scar_line + 0.05 * (fine_grain - 0.5)

    # Glossy rich emerald-green tubular crownshaft
    shaft_stripes = 0.5 + 0.5 * np.sin(xs * 2.0 * np.pi * 20.0 + noise_f * 1.8)
    shaft_r = 0.11 + 0.04 * shaft_stripes + 0.02 * (fine_grain - 0.5)
    shaft_g = 0.38 + 0.09 * shaft_stripes + 0.03 * (fine_grain - 0.5)
    shaft_b = 0.09 + 0.03 * shaft_stripes + 0.02 * (fine_grain - 0.5)

    albedo = np.zeros((H, W, 4), dtype=np.float32)
    albedo[:, :, 0] = wood_r * (1.0 - t_shaft) + shaft_r * t_shaft - 0.18 * collar
    albedo[:, :, 1] = wood_g * (1.0 - t_shaft) + shaft_g * t_shaft - 0.19 * collar
    albedo[:, :, 2] = wood_b * (1.0 - t_shaft) + shaft_b * t_shaft - 0.20 * collar
    albedo[:, :, 3] = 1.0

    r_val = np.clip((0.88 + 0.07 * scar_line) * (1.0 - t_shaft) + 0.28 * t_shaft + 0.08 * collar, 0.22, 0.97)
    rough = np.zeros((H, W, 4), dtype=np.float32)
    rough[:, :, :3] = r_val[:, :, None]
    rough[:, :, 3] = 1.0

    height = (0.55 * ring_wave - 0.50 * scar_line + 0.20 * fine_grain) * (1.0 - t_shaft) + \
             (0.10 * shaft_stripes) * t_shaft + 0.30 * collar
    norm = height_to_normal_map(height, strength=2.8)

    return (
        make_packed_image("UT_PalmTrunk_Albedo", albedo, has_alpha=False, is_data=False),
        make_packed_image("UT_PalmTrunk_Normal", norm, has_alpha=False, is_data=True),
        make_packed_image("UT_PalmTrunk_Rough", rough, has_alpha=False, is_data=True),
    )


def build_royal_palm_frond_atlas():
    """
    512x512 RGBA Royal Palm Pinnate Frond Ribbon:
    Central rachis along U=0.5 (V=0.02..0.98) with 31 pairs of slender, distinct feathery
    sword-shaped palm leaflets with crisp combed gaps between pinnae!
    """
    W, H = 512, 512
    canvas = np.zeros((H, W, 4), dtype=np.float32)
    rng = random.Random(607)

    # Central golden-green rachis
    draw_segment(canvas, 0.50, 0.02, 0.50, 0.97, 0.013, (0.34, 0.52, 0.15))

    n_pairs = 31
    for i in range(n_pairs):
        t = 0.05 + 0.90 * (i / (n_pairs - 1))
        env = math.sin(math.pi * (0.08 + 0.88 * ((t - 0.05) / 0.90))) ** 0.64
        blade_len = (0.45 * env + 0.05) * rng.uniform(0.92, 1.06)
        blade_w = 0.021 * (0.72 + 0.34 * env)

        for side in (-1.0, 1.0):
            sweep_ang = math.radians(56.0 - 28.0 * t + rng.uniform(-4.5, 4.5))
            ang = (math.pi * 0.5 - sweep_ang) if side > 0 else (math.pi * 0.5 + sweep_ang)
            j = rng.uniform(-0.03, 0.03)
            c_base = (0.12 + j, 0.35 + j, 0.09)
            c_tip  = (0.27 + j, 0.58 + j, 0.14)
            draw_leaf(
                canvas,
                0.50 + side * 0.005, t,
                length=blade_len, width=blade_w, angle_rad=ang,
                color_base=c_base, color_tip=c_tip,
                vein_boost=0.10, pointiness=0.80, curve=side * rng.uniform(0.22, 0.42)
            )

    draw_leaf(canvas, 0.50, 0.92, 0.085, 0.018, math.pi * 0.50, (0.17, 0.43, 0.11), (0.30, 0.58, 0.15), pointiness=0.8)

    canvas = dilate_rgb_into_alpha(canvas, iterations=14)

    noise_r = fbm_tileable(W, H, 12, 24, octaves=2, seed=602)
    r_val = np.clip(0.42 + 0.16 * noise_r, 0.32, 0.62)
    rough = np.zeros((H, W, 4), dtype=np.float32)
    rough[:, :, :3] = r_val[:, :, None]
    rough[:, :, 3] = 1.0

    luma = 0.299 * canvas[:, :, 0] + 0.587 * canvas[:, :, 1] + 0.114 * canvas[:, :, 2]
    norm = height_to_normal_map(luma * canvas[:, :, 3], strength=1.8)

    return (
        make_packed_image("UT_PalmFrond_Albedo", canvas, has_alpha=True, is_data=False),
        make_packed_image("UT_PalmFrond_Normal", norm, has_alpha=False, is_data=True),
        make_packed_image("UT_PalmFrond_Rough", rough, has_alpha=False, is_data=True),
    )


def build_royal_palm(palm_trunk_mat, palm_fol_mat):
    rng = random.Random(202622)

    bm_t = bmesh.new()
    uv_t = bm_t.loops.layers.uv.new("UVMap")
    col_t = bm_t.loops.layers.float_color.new("Color")

    z_samples = [
        (0.00, 0.40, 0.000),
        (0.35, 0.32, 0.035),
        (0.95, 0.28, 0.095),
        (1.75, 0.30, 0.175),
        (2.60, 0.335, 0.260),
        (3.50, 0.350, 0.350),  # iconic subtle lower-mid bottle bulge!
        (4.45, 0.330, 0.445),
        (5.40, 0.295, 0.540),
        (6.35, 0.265, 0.630),
        (7.25, 0.242, 0.720),
        (7.90, 0.232, 0.782),
        (8.08, 0.258, 0.798),  # crisp crownshaft collar flare
        (8.25, 0.262, 0.818),  # emerald crownshaft base
        (8.72, 0.248, 0.875),
        (9.20, 0.228, 0.935),
        (9.65, 0.198, 0.992),
        (9.82, 0.135, 1.000),
    ]

    def palm_center(z):
        t = z / 9.82
        return Vector((0.22 * math.sin(t * 2.15) + 0.06 * t,
                       0.12 * (1.0 - math.cos(t * 1.85)),
                       z))

    sides = 10
    rings, vs = [], []
    for idx, (z, rad, v_uv) in enumerate(z_samples):
        c = palm_center(z)
        ridge = 0.009 * (1.0 if (idx % 2 == 0 and z < 7.95) else -1.0)
        ring = []
        for s in range(sides):
            ang = 2.0 * math.pi * s / sides
            r = rad + ridge
            if z < 0.45:
                r *= (1.0 + 0.07 * math.cos(5.0 * ang) * (1.0 - z / 0.45))
            ring.append(bm_t.verts.new(c + Vector((math.cos(ang) * r, math.sin(ang) * r, 0.0))))
        rings.append(ring)
        vs.append(v_uv)

    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        va, vb = vs[i], vs[i + 1]
        for s in range(sides):
            sn = (s + 1) % sides
            f = bm_t.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
            f.smooth = True
            for loop, (u, v) in zip(f.loops, [(s / sides, va), ((s + 1) / sides, va),
                                              ((s + 1) / sides, vb), (s / sides, vb)]):
                loop[uv_t].uv = (u, v)
                ao = (0.76 + 0.24 * (v / 0.08)) if v < 0.08 else 0.98
                loop[col_t] = col_srgb(ao, ao, ao * 0.98)

    for cap_verts, v_c, c_c in ((list(reversed(rings[0])), 0.0, 0.72), (rings[-1], 1.0, 0.92)):
        fc = bm_t.faces.new(cap_verts)
        for loop in fc.loops:
            loop[uv_t].uv = (0.5, v_c)
            loop[col_t] = col_srgb(c_c, c_c, c_c)

    # 2. Build 16 Lush Arched Plumose Pinnate Fronds (3 tiers) + Central Upright Spear Leaf!
    bm_f = bmesh.new()
    uv_f = bm_f.loops.layers.uv.new("UVMap")
    col_f = bm_f.loops.layers.float_color.new("Color")

    apex = palm_center(9.62)

    # Emerging upright spear leaf (剑叶) reaching ~11.6 m
    sp_p0 = apex + Vector((0, 0, 0.06))
    sp_p3 = apex + Vector((0.12, -0.08, 1.92))
    add_curved_leaf_card(
        bm_f, uv_f, col_f, sp_p0, (sp_p3 - sp_p0).normalized(), Vector((1, 0, 0)),
        width=0.45, length=1.90, arch_height=0.08, cup_depth=0.10,
        u_range=(0.28, 0.72), v_range=(0.05, 0.98),
        color_fn=lambda p: col_srgb(0.95, 1.0, 0.85)
    )

    def add_plumose_frond(az_rad, elev_start_deg, droop_deg, length, z_offset, aging=0.0):
        """
        Sculpts a curved central rachis + TWO intersecting V-folded plumose curved pinnate ribbons
        (upper V-tented + lower drooping V-skirt) using the 38-pair feathered palm frond atlas!
        """
        dx, dy = math.cos(az_rad), math.sin(az_rad)
        fwd = Vector((dx, dy, 0.0))
        right = Vector((-dy, dx, 0.0))
        up = Vector((0.0, 0.0, 1.0))

        e0 = math.radians(elev_start_deg)
        e1 = math.radians(droop_deg)

        steps = 8
        p0 = apex + Vector((dx * 0.12, dy * 0.12, z_offset))
        p1 = p0 + fwd * (length * 0.34 * math.cos(e0)) + up * (length * 0.40 * math.sin(e0) + 0.18)
        p2 = p0 + fwd * (length * 0.72) + up * (length * 0.42 * math.sin(e0) + length * 0.14 * math.sin(e1))
        p3 = p0 + fwd * (length * 0.96) + up * (length * 0.18 * math.sin(e0) + length * 0.56 * math.sin(e1))
        spine = eval_cubic_bezier(p0, p1, p2, p3, steps=steps)

        # Two crossed V-folded plumose leaflet planes (gives iconic full cylindrical Royal Palm frond volume!)
        plane_configs = [
            (0.88,  0.34, 0.04),  # Upper V-tented leaflets
            (0.92, -0.36, -0.02), # Lower drooping plumose leaflets
        ]

        for half_w_scale, fold_z, z_shift in plane_configs:
            left_verts, mid_verts, right_verts = [], [], []
            for i, pt in enumerate(spine):
                t = i / steps
                tang = (spine[min(i + 1, steps)] - spine[max(i - 1, 0)]).normalized()
                l_up = right.cross(tang).normalized()

                env = math.sin(math.pi * (0.08 + 0.88 * t)) ** 0.55
                hw = length * 0.30 * half_w_scale * (0.35 + 0.75 * env)
                pt_c = pt + l_up * z_shift

                # V-folded cross-section (center on rachis, edges angled up/down in plumose V!)
                v_m = bm_f.verts.new(pt_c)
                v_l = bm_f.verts.new(pt_c - right * hw + l_up * (hw * fold_z))
                v_r = bm_f.verts.new(pt_c + right * hw + l_up * (hw * fold_z))
                left_verts.append(v_l)
                mid_verts.append(v_m)
                right_verts.append(v_r)

            for i in range(steps):
                t0, t1 = i / steps, (i + 1) / steps
                # Base slightly darker AO near crownshaft, bright sunlit tropical emerald outward
                c0 = col_srgb(0.80 + 0.16 * aging + 0.12 * t0, 0.86 - 0.04 * aging + 0.12 * t0, 0.78 + 0.08 * t0)
                c1 = col_srgb(0.80 + 0.16 * aging + 0.12 * t1, 0.86 - 0.04 * aging + 0.12 * t1, 0.78 + 0.08 * t1)
                for quad, uvs in (
                    ((left_verts[i], mid_verts[i], mid_verts[i + 1], left_verts[i + 1]),
                     [(0.01, t0), (0.50, t0), (0.50, t1), (0.01, t1)]),
                    ((mid_verts[i], right_verts[i], right_verts[i + 1], mid_verts[i + 1]),
                     [(0.50, t0), (0.99, t0), (0.99, t1), (0.50, t1)]),
                ):
                    try:
                        f = bm_f.faces.new(quad)
                    except ValueError:
                        continue
                    f.smooth = True
                    for loop, uv, cc in zip(f.loops, uvs, (c0, c0, c1, c1)):
                        loop[uv_f].uv = uv
                        loop[col_f] = cc

    # Tier 1: 4 Upper sweeping fronds (reach H ~ 11.6 m)
    for k in range(4):
        az = math.radians(k * 90.0 + 18.0 + rng.uniform(-10, 10))
        add_plumose_frond(az, 60 + rng.uniform(-4, 5), 8 + rng.uniform(-4, 5),
                          2.65 + rng.uniform(-0.14, 0.14), z_offset=0.22, aging=0.0)
    # Tier 2: 6 Main wide-arching mid plumes
    for k in range(6):
        az = math.radians(k * 60.0 + 4.0 + rng.uniform(-8, 8))
        add_plumose_frond(az, 32 + rng.uniform(-4, 5), -16 + rng.uniform(-5, 4),
                          3.38 + rng.uniform(-0.16, 0.16), z_offset=0.14, aging=0.10)
    # Tier 3: 6 Graceful arching lower skirt fronds (leaving glossy green crownshaft clearly visible!)
    for k in range(6):
        az = math.radians(k * 60.0 + 34.0 + rng.uniform(-8, 8))
        add_plumose_frond(az, 10 + rng.uniform(-4, 4), -34 + rng.uniform(-5, 4),
                          3.22 + rng.uniform(-0.16, 0.16), z_offset=0.04, aging=0.30)

    trunk_obj = finalize_bmesh_object(bm_t, "UT_Tree_RoyalPalm_Trunk", palm_trunk_mat)
    fol_obj = finalize_bmesh_object(bm_f, "UT_Tree_RoyalPalm_Foliage", palm_fol_mat)
    return trunk_obj, fol_obj


def main():
    glb_out, do_render, render_out = parse_cli_args(DEFAULT_GLB_OUT, DEFAULT_RENDER_OUT)
    clear_scene()

    palm_alb, palm_norm, palm_rough = build_palm_trunk_textures()
    palm_f_alb, palm_f_norm, palm_f_rough = build_royal_palm_frond_atlas()

    palm_trunk_mat = create_pbr_material(
        "UT_Mat_RoyalPalm_Trunk", palm_alb, palm_norm, palm_rough,
        use_vertex_color=True, double_sided=False, alpha_cutoff=None,
        normal_strength=0.90, sss_weight=0.0, specular_ior=0.52,
    )
    palm_fol_mat = create_pbr_material(
        "UT_Mat_RoyalPalm_Foliage", palm_f_alb, palm_f_norm, palm_f_rough,
        use_vertex_color=True, double_sided=True, alpha_cutoff=0.45,
        normal_strength=0.55, sss_weight=0.26, specular_ior=0.52,
    )

    palm_t, palm_f = build_royal_palm(palm_trunk_mat, palm_fol_mat)
    objs = [palm_t, palm_f]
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
