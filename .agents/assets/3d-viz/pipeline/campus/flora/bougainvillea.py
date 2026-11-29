#!/usr/bin/env python3
"""Atomic Blender pipeline for campus.flora.bougainvillea (UT_Flora_Bougainvillea)."""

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
    height_to_normal_map,
    downsample_2x,
    make_packed_image,
    composite_over,
    draw_segment,
    draw_leaf,
    draw_bougainvillea_bract_cluster,
    draw_floret,
    create_flora_material,
    ortho_frame,
    eval_cubic_bezier,
    add_woody_twig,
    add_curved_botanical_card,
    finalize_bmesh_object,
    report_mesh_stats,
    export_flora_glb,
    verify_glb,
    parse_cli_args,
    render_single_asset_showcase,
)

DEFAULT_GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/campus/flora/bougainvillea.glb")
DEFAULT_RENDER_OUT = os.path.join(TASK_DIR, "outputs/renders/campus/flora_bougainvillea_showcase.png")

def build_bougainvillea_atlas():
    """
    512x512 RGBA Single-Material Atlas for UT_Flora_Bougainvillea:
      - Strip 0 (U in [0.00, 0.12]): Opaque warm grayish-brown woody twig bark
      - Panel 1 (U in [0.12, 0.50]): Heart-shaped glossy emerald bougainvillea leaf sprig
      - Panel 2 (U in [0.50, 1.00]): Overflowing magenta / rose-pink / crimson 3-bract
                                     bougainvillea blossom spray with framing emerald leaves!
    """
    W, H = 512, 512
    canvas = np.zeros((H, W, 4), dtype=np.float32)
    rng = random.Random(30101)

    # --- Strip 0: Woody twig bark (U in [0.00, 0.12], opaque) ---
    bw = int(W * 0.12)
    bark_f = fbm_tileable(bw, H, 4, 14, octaves=3, seed=311)
    bark_h = np.power(np.clip(np.abs(bark_f - 0.5) * 2.0, 0.0, 1.0), 0.72)
    canvas[:, :bw, 0] = np.clip(0.30 + 0.18 * bark_h, 0.0, 1.0)
    canvas[:, :bw, 1] = np.clip(0.24 + 0.14 * bark_h, 0.0, 1.0)
    canvas[:, :bw, 2] = np.clip(0.18 + 0.11 * bark_h, 0.0, 1.0)
    canvas[:, :bw, 3] = 1.0

    # --- Panel 1 (U in [0.12, 0.50]): Heart-shaped glossy emerald leaf sprig ---
    cx1 = 0.31
    draw_segment(canvas, cx1, 0.04, cx1, 0.84, 0.008, (0.28, 0.23, 0.16))
    sub_twigs = [
        ((cx1, 0.24), (0.18, 0.50)),
        ((cx1, 0.26), (0.44, 0.52)),
        ((cx1, 0.48), (0.19, 0.76)),
        ((cx1, 0.50), (0.43, 0.78)),
    ]
    for (x0, y0), (x1, y1) in sub_twigs:
        draw_segment(canvas, x0, y0, x1, y1, 0.0055, (0.22, 0.30, 0.13))
        b_ang = math.atan2(y1 - y0, x1 - x0)
        for k in range(4):
            t = 0.20 + 0.75 * (k / 3.0)
            lx = x0 + (x1 - x0) * t
            ly = y0 + (y1 - y0) * t
            for side in (-1.0, 1.0):
                ang = b_ang + side * rng.uniform(0.45, 0.95)
                ll = rng.uniform(0.072, 0.096)
                lw = ll * rng.uniform(0.68, 0.80)
                j = rng.uniform(-0.025, 0.025)
                draw_leaf(
                    canvas, lx, ly, ll, lw, ang,
                    color_base=(0.08 + j, 0.28 + j, 0.09),
                    color_tip=(0.18 + j, 0.48 + j, 0.14),
                    vein_boost=0.14, heart_shaped=True
                )
    # Crown tip leaves
    for lx, ly, ang, ll in [
        (cx1, 0.74, 1.57, 0.095), (cx1 - 0.03, 0.66, 2.1, 0.085),
        (cx1 + 0.03, 0.66, 1.05, 0.085), (cx1, 0.36, 1.57, 0.088),
        (cx1 - 0.04, 0.82, 1.9, 0.076), (cx1 + 0.04, 0.82, 1.25, 0.076),
    ]:
        draw_leaf(
            canvas, lx, ly, ll, ll * 0.74, ang,
            color_base=(0.10, 0.34, 0.10),
            color_tip=(0.24, 0.56, 0.15),
            vein_boost=0.14, heart_shaped=True
        )

    # --- Panel 2 (U in [0.50, 1.00]): Overflowing Magenta / Rose / Crimson Bract Spray ---
    cx2 = 0.75
    draw_segment(canvas, cx2, 0.05, cx2, 0.72, 0.007, (0.28, 0.22, 0.16))
    # Backing emerald heart leaves peeking around the fiery bract clusters
    backing_leaves = [
        (0.62, 0.18, 2.35, 0.105), (0.88, 0.20, 0.80, 0.105),
        (0.58, 0.42, 2.55, 0.100), (0.92, 0.42, 0.60, 0.100),
        (0.60, 0.68, 2.25, 0.094), (0.90, 0.68, 0.88, 0.094),
        (0.75, 0.16, 1.57, 0.098), (0.70, 0.82, 1.95, 0.082),
        (0.80, 0.82, 1.20, 0.082),
    ]
    for lx, ly, ang, ll in backing_leaves:
        draw_leaf(
            canvas, lx, ly, ll, ll * 0.75, ang,
            color_base=(0.07, 0.25, 0.08),
            color_tip=(0.17, 0.44, 0.12),
            vein_boost=0.12, heart_shaped=True
        )

    # Rich saturated Shenzhen bougainvillea bracts (deep magenta, rose-pink, crimson-ruby)
    bract_palettes = [
        # (deep, mid, bright) — richly saturated so AgX sunlight keeps vivid magenta!
        ((0.46, 0.015, 0.24), (0.76, 0.035, 0.38), (0.92, 0.11, 0.49)),  # classic Shenzhen magenta
        ((0.54, 0.03, 0.30),  (0.84, 0.09, 0.46),  (0.96, 0.24, 0.58)),  # vivid rose-pink
        ((0.42, 0.01, 0.14),  (0.70, 0.025, 0.22), (0.88, 0.07, 0.30)),  # deep crimson-ruby
        ((0.48, 0.02, 0.36),  (0.74, 0.06, 0.50),  (0.90, 0.18, 0.64)),  # orchid-fuchsia
    ]
    bract_spots = [
        # Outer lush ring
        (0.62, 0.30, 0.082), (0.88, 0.31, 0.080),
        (0.57, 0.52, 0.080), (0.92, 0.52, 0.080),
        (0.62, 0.74, 0.078), (0.87, 0.74, 0.078),
        (0.75, 0.88, 0.078), (0.75, 0.22, 0.076),
        # Dense overlapping heart of the spray
        (0.68, 0.42, 0.086), (0.82, 0.42, 0.086),
        (0.65, 0.60, 0.086), (0.84, 0.60, 0.086),
        (0.75, 0.52, 0.092), (0.74, 0.72, 0.088),
        (0.75, 0.34, 0.084), (0.68, 0.82, 0.072),
        (0.82, 0.82, 0.072),
    ]
    for idx, (bx, by, rad) in enumerate(bract_spots):
        pal = bract_palettes[idx % len(bract_palettes)]
        draw_bougainvillea_bract_cluster(
            canvas,
            bx + rng.uniform(-0.012, 0.012),
            by + rng.uniform(-0.012, 0.012),
            radius=rad * rng.uniform(0.92, 1.10),
            rot_rad=rng.uniform(0.0, 2.0 * math.pi),
            col_deep=pal[0], col_mid=pal[1], col_bright=pal[2],
        )

    # Dilate Panel 1 and Panel 2 independently (zero color bleed across U=0.12 or U=0.50!)
    u1 = int(W * 0.12)
    u2 = W // 2
    canvas[:, u1:u2, :] = dilate_rgb_into_alpha(canvas[:, u1:u2, :], iterations=16)
    canvas[:, u2:, :] = dilate_rgb_into_alpha(canvas[:, u2:, :], iterations=16)

    # Roughness: woody bark ~0.86, glossy emerald leaves ~0.38, papery bracts ~0.48
    noise_r = fbm_tileable(W, H, 14, 14, octaves=3, seed=312)
    r_val = np.full((H, W), 0.48, dtype=np.float32)
    r_val[:, :u1] = np.clip(0.82 + 0.12 * noise_r[:, :u1], 0.74, 0.94)
    r_val[:, u1:u2] = np.clip(0.36 + 0.14 * noise_r[:, u1:u2], 0.28, 0.54)
    r_val[:, u2:] = np.clip(0.46 + 0.14 * noise_r[:, u2:], 0.36, 0.64)
    rough = np.zeros((H, W, 4), dtype=np.float32)
    rough[:, :, :3] = r_val[:, :, None]
    rough[:, :, 3] = 1.0

    luma = 0.299 * canvas[:, :, 0] + 0.587 * canvas[:, :, 1] + 0.114 * canvas[:, :, 2]
    norm = height_to_normal_map(luma * canvas[:, :, 3], strength=1.9)

    return (
        make_packed_image("UT_Bougainvillea_Albedo", canvas, has_alpha=True, is_data=False),
        make_packed_image("UT_Bougainvillea_Normal", downsample_2x(norm), has_alpha=False, is_data=True),
        make_packed_image("UT_Bougainvillea_Rough", downsample_2x(rough), has_alpha=False, is_data=True),
    )


def build_bougainvillea(mat):
    rng = random.Random(202601)
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.float_color.new("Color")

    bush_ctr = Vector((0.0, 0.0, 0.44))

    def ao_leaf(p):
        d = (p - bush_ctr).length / 0.85
        h = max(0.0, min(1.0, p.z / 0.95))
        ao = 0.56 + 0.30 * min(1.0, d) + 0.16 * h
        return col_srgb(min(1.0, ao * 0.95), min(1.0, ao * 1.03), min(1.0, ao * 0.92))

    def ao_bract(p):
        d = (p - bush_ctr).length / 0.85
        h = max(0.0, min(1.0, p.z / 1.02))
        # Keep magenta bracts vivid and luminous, with warm deep ruby interior shadow
        ao = 0.70 + 0.22 * min(1.0, d) + 0.12 * h
        return col_srgb(min(1.0, ao * 1.02), min(1.0, ao * 0.95), min(1.0, ao * 0.99))

    # 1) 7 Graceful Cascading Woody Stems radiating from root crown at z = 0
    stem_curves = []
    n_stems = 7
    for s in range(n_stems):
        az = (2.0 * math.pi * s / n_stems) + rng.uniform(-0.22, 0.22)
        reach = rng.uniform(0.56, 0.68)
        peak_z = rng.uniform(0.68, 0.90) if s % 2 == 0 else rng.uniform(0.54, 0.74)
        tip_z = rng.uniform(0.24, 0.46)
        ca, sa = math.cos(az), math.sin(az)

        p0 = Vector((ca * 0.03, sa * 0.03, 0.0))
        p1 = Vector((ca * reach * 0.28, sa * reach * 0.28, peak_z * 0.72))
        p2 = Vector((ca * reach * 0.74, sa * reach * 0.74, peak_z * 1.05))
        p3 = Vector((ca * reach, sa * reach, tip_z))
        pts = eval_cubic_bezier(p0, p1, p2, p3, steps=4)
        radii = [0.022, 0.017, 0.013, 0.009, 0.005]
        add_woody_twig(bm, uv_layer, col_layer, pts, radii, sides=4)
        stem_curves.append((pts, az))

    # 2) Rich Emerald Heart-Shaped Leaf Sprigs clothing the interior & lower cascades (36 cards = 288 tris)
    for idx in range(36):
        pts, az = stem_curves[idx % len(stem_curves)]
        t_idx = rng.choice([1, 2, 3])
        base_pt = pts[t_idx] + Vector((rng.uniform(-0.10, 0.10), rng.uniform(-0.10, 0.10), rng.uniform(-0.08, 0.10)))
        ang = az + rng.uniform(-0.85, 0.85)
        pitch = rng.uniform(-0.35, 0.48)
        fwd = Vector((math.cos(ang) * math.cos(pitch), math.sin(ang) * math.cos(pitch), math.sin(pitch))).normalized()
        up_ref = Vector((0.0, 0.0, 1.0))
        right = fwd.cross(up_ref).normalized()
        up = right.cross(fwd).normalized()
        roll = rng.uniform(-0.55, 0.55)
        right = (right * math.cos(roll) + up * math.sin(roll)).normalized()
        up = right.cross(fwd).normalized()

        add_curved_botanical_card(
            bm, uv_layer, col_layer,
            origin=base_pt - fwd * 0.08,
            right_vec=right, fwd_vec=fwd, up_vec=up,
            width=rng.uniform(0.32, 0.44),
            length=rng.uniform(0.38, 0.52),
            arch_drop=rng.uniform(0.10, 0.18),
            cup_depth=rng.uniform(0.04, 0.08),
            u_range=(0.135, 0.49),
            v_range=(0.02, 0.96),
            ao_fn=ao_leaf,
        )

    # 3) Generous Cascading Magenta / Rose-Pink / Crimson Bract Sprays (56 cards = 448 tris)
    # 3a) Outer cascading sprays draping along every woody stem arch
    for s_i, (pts, az) in enumerate(stem_curves):
        for k in range(5):
            pt_a = pts[min(4, 1 + k // 2)]
            pt_b = pts[min(4, 2 + k // 2)]
            frac = 0.25 + 0.55 * (k % 2)
            anchor = pt_a.lerp(pt_b, frac) + Vector((
                rng.uniform(-0.11, 0.11),
                rng.uniform(-0.11, 0.11),
                rng.uniform(-0.04, 0.12),
            ))
            # Outer sprays cascade gracefully downward/outward; inner sprays rise upward
            ang = az + rng.uniform(-0.65, 0.65)
            pitch = rng.uniform(-0.48, 0.15) if k >= 2 else rng.uniform(0.05, 0.55)
            fwd = Vector((math.cos(ang) * math.cos(pitch), math.sin(ang) * math.cos(pitch), math.sin(pitch))).normalized()
            right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
            up = right.cross(fwd).normalized()
            roll = rng.uniform(-0.62, 0.62)
            right = (right * math.cos(roll) + up * math.sin(roll)).normalized()
            up = right.cross(fwd).normalized()

            add_curved_botanical_card(
                bm, uv_layer, col_layer,
                origin=anchor - fwd * 0.08,
                right_vec=right, fwd_vec=fwd, up_vec=up,
                width=rng.uniform(0.36, 0.48),
                length=rng.uniform(0.42, 0.54),
                arch_drop=rng.uniform(0.12, 0.22),
                cup_depth=rng.uniform(0.05, 0.09),
                u_range=(0.515, 0.985),
                v_range=(0.04, 0.96),
                ao_fn=ao_bract,
            )

    # 3b) Upper sunlit crown dome sprays (26 cards) filling top & crest cleanly up to ~1.05 m
    for k in range(26):
        az = (2.0 * math.pi * k / 26.0) + rng.uniform(-0.18, 0.18)
        rad = rng.uniform(0.02, 0.14) if k >= 21 else rng.uniform(0.06, 0.36)
        z_h = rng.uniform(0.68, 0.88) if k >= 21 else rng.uniform(0.52, 0.86)
        anchor = Vector((math.cos(az) * rad, math.sin(az) * rad, z_h))
        pitch = rng.uniform(0.24, 0.68) if k >= 21 else rng.uniform(0.12, 0.62)
        fwd = Vector((math.cos(az) * math.cos(pitch), math.sin(az) * math.cos(pitch), math.sin(pitch))).normalized()
        right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
        up = right.cross(fwd).normalized()
        roll = rng.uniform(-0.55, 0.55)
        right = (right * math.cos(roll) + up * math.sin(roll)).normalized()
        up = right.cross(fwd).normalized()

        add_curved_botanical_card(
            bm, uv_layer, col_layer,
            origin=anchor - fwd * 0.06,
            right_vec=right, fwd_vec=fwd, up_vec=up,
            width=rng.uniform(0.34, 0.45),
            length=rng.uniform(0.34, 0.46),
            arch_drop=rng.uniform(0.10, 0.18),
            cup_depth=rng.uniform(0.05, 0.09),
            u_range=(0.515, 0.985),
            v_range=(0.06, 0.96),
            ao_fn=ao_bract,
        )

    # Fit exact target dimensions: ~1.50 m wide x ~1.05 m tall, grounded at z = 0
    min_z = min(v.co.z for v in bm.verts)
    for v in bm.verts:
        if v.co.z < 0.0:
            v.co.z = 0.0
    xs = [v.co.x for v in bm.verts]
    ys = [v.co.y for v in bm.verts]
    zs = [v.co.z for v in bm.verts]
    cur_w = max(max(xs) - min(xs), max(ys) - min(ys), 1e-4)
    cur_h = max(max(zs) - min(zs), 1e-4)
    cx = 0.5 * (max(xs) + min(xs))
    cy = 0.5 * (max(ys) + min(ys))
    sx = 1.50 / cur_w
    sz = 1.05 / cur_h
    for v in bm.verts:
        v.co.x = (v.co.x - cx) * sx
        v.co.y = (v.co.y - cy) * sx
        v.co.z = max(0.0, (v.co.z - min(zs)) * sz)

    return finalize_bmesh_object(bm, "UT_Flora_Bougainvillea", mat,
                                 radial_normal_center=Vector((0.0, 0.0, 0.46)), radial_blend=0.55)


def main():
    glb_out, do_render, render_out = parse_cli_args(DEFAULT_GLB_OUT, DEFAULT_RENDER_OUT)
    clear_scene()

    boug_alb, boug_norm, boug_rough = build_bougainvillea_atlas()
    boug_mat = create_flora_material(
        "UT_Mat_Flora_Bougainvillea", boug_alb, boug_norm, boug_rough,
        alpha_cutoff=0.45, normal_strength=0.62, sss_weight=0.25, specular_ior=0.46,
    )

    boug_obj = build_bougainvillea(boug_mat)
    objs = [boug_obj]
    stats = report_mesh_stats(objs)
    for k, v in stats.items():
        print(f"  {k:24s}: {v}")

    export_flora_glb(objs, glb_out)
    verify_glb(glb_out)

    if do_render:
        render_single_asset_showcase(objs, render_out)


if __name__ == "__main__":
    main()
