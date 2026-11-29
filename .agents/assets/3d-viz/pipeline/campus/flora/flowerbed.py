#!/usr/bin/env python3
"""Atomic Blender pipeline for campus.flora.flowerbed (UT_Flora_Flowerbed)."""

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

DEFAULT_GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/campus/flora/flowerbed.glb")
DEFAULT_RENDER_OUT = os.path.join(TASK_DIR, "outputs/renders/campus/flora_flowerbed_showcase.png")

def build_flowerbed_atlas():
    """
    512x512 RGBA 4-Quadrant Botanical Flowerbed Atlas:
      - Bottom-Left  (U [0.00..0.50], V [0.00..0.50]): Lush broad serrated hydrangea foliage & leaf mound
      - Top-Left     (U [0.00..0.50], V [0.50..1.00]): Sky-blue & periwinkle-violet hydrangea umbel cluster
      - Bottom-Right (U [0.50..1.00], V [0.00..0.50]): Warm golden-orange lantana & marigold bouquet
      - Top-Right    (U [0.50..1.00], V [0.50..1.00]): Crisp white daisy florets with golden centers
    """
    W, H = 512, 512
    canvas = np.zeros((H, W, 4), dtype=np.float32)
    rng = random.Random(40202)

    # --- Q0: Bottom-Left (U [0.00..0.50], V [0.00..0.50]) Deep Lush Broad Garden Foliage ---
    draw_segment(canvas, 0.25, 0.03, 0.25, 0.34, 0.008, (0.12, 0.26, 0.08))
    foliage_leaves = [
        (0.25, 0.10, 0.16, 0.11, 2.35, (0.04, 0.16, 0.05), (0.11, 0.32, 0.09)),
        (0.25, 0.10, 0.16, 0.11, 0.80, (0.04, 0.16, 0.05), (0.11, 0.32, 0.09)),
        (0.22, 0.18, 0.17, 0.12, 2.55, (0.05, 0.21, 0.06), (0.14, 0.38, 0.10)),
        (0.28, 0.18, 0.17, 0.12, 0.60, (0.05, 0.21, 0.06), (0.14, 0.38, 0.10)),
        (0.24, 0.22, 0.18, 0.13, 1.95, (0.07, 0.25, 0.07), (0.17, 0.44, 0.11)),
        (0.26, 0.22, 0.18, 0.13, 1.20, (0.07, 0.25, 0.07), (0.17, 0.44, 0.11)),
        (0.25, 0.24, 0.19, 0.13, 1.57, (0.08, 0.29, 0.08), (0.20, 0.48, 0.12)),
        (0.18, 0.26, 0.14, 0.09, 2.25, (0.06, 0.24, 0.07), (0.15, 0.41, 0.11)),
        (0.32, 0.26, 0.14, 0.09, 0.90, (0.06, 0.24, 0.07), (0.15, 0.41, 0.11)),
    ]
    for lx, ly, ll, lw, ang, c0, c1 in foliage_leaves:
        draw_leaf(canvas, lx, ly, ll, lw, ang, c0, c1, vein_boost=0.11, serrated=True)

    # --- Q1: Top-Left (U [0.00..0.50], V [0.50..1.00]) Sky-Blue & Violet Hydrangea Umbel ---
    # Framing serrated emerald leaves underneath the hydrangea head
    for lx, ly, ang in [
        (0.14, 0.60, 2.55), (0.36, 0.60, 0.60),
        (0.12, 0.74, 2.20), (0.38, 0.74, 0.95),
        (0.25, 0.56, 1.57),
    ]:
        draw_leaf(canvas, lx, ly, 0.12, 0.085, ang,
                  (0.05, 0.20, 0.07), (0.13, 0.36, 0.10), vein_boost=0.10, serrated=True)

    # 34 lush overlapping 4-petal sky-blue / lavender-violet hydrangea florets!
    hyd_palettes = [
        ((0.12, 0.36, 0.84), (0.24, 0.56, 0.96), (0.48, 0.74, 1.00)),  # vivid sky-blue
        ((0.20, 0.28, 0.82), (0.38, 0.44, 0.94), (0.60, 0.62, 0.99)),  # rich periwinkle
        ((0.34, 0.18, 0.78), (0.52, 0.32, 0.92), (0.70, 0.52, 0.98)),  # vibrant lavender-violet
        ((0.10, 0.44, 0.86), (0.22, 0.64, 0.96), (0.50, 0.82, 1.00)),  # azure-cerulean
    ]
    # Pack florets in a plump dome around (0.25, 0.76) radius 0.185
    for idx in range(34):
        if idx < 16:
            ang = 2.0 * math.pi * idx / 16.0
            dist = rng.uniform(0.115, 0.165)
        elif idx < 28:
            ang = 2.0 * math.pi * (idx - 16) / 12.0 + 0.25
            dist = rng.uniform(0.055, 0.105)
        else:
            ang = 2.0 * math.pi * (idx - 28) / 6.0
            dist = rng.uniform(0.005, 0.048)
        fx = 0.25 + math.cos(ang) * dist
        fy = 0.76 + math.sin(ang) * dist * 0.94
        pal = hyd_palettes[idx % len(hyd_palettes)]
        draw_floret(
            canvas, fx, fy,
            radius=rng.uniform(0.040, 0.052),
            n_petals=4,
            rot_rad=rng.uniform(0.0, math.pi),
            col_center=pal[0], col_mid=pal[1], col_tip=pal[2],
            eye_col=(0.94, 0.96, 0.82), eye_ratio=0.18, petal_sharpness=0.45
        )

    # --- Q2: Bottom-Right (U [0.50..1.00], V [0.00..0.50]) Golden-Orange Lantana & Marigold ---
    draw_segment(canvas, 0.75, 0.04, 0.75, 0.30, 0.007, (0.14, 0.26, 0.08))
    for lx, ly, ang in [
        (0.64, 0.14, 2.35), (0.86, 0.14, 0.80),
        (0.60, 0.26, 2.55), (0.90, 0.26, 0.60),
        (0.64, 0.38, 2.10), (0.86, 0.38, 1.05),
    ]:
        draw_leaf(canvas, lx, ly, 0.105, 0.062, ang,
                  (0.07, 0.22, 0.06), (0.16, 0.40, 0.10), vein_boost=0.09, serrated=True)

    marigold_palettes = [
        ((0.76, 0.24, 0.01), (0.94, 0.48, 0.02), (0.99, 0.72, 0.05)),  # deep marigold-gold
        ((0.74, 0.14, 0.01), (0.92, 0.32, 0.02), (0.99, 0.52, 0.05)),  # vibrant tangerine-orange
        ((0.82, 0.42, 0.01), (0.98, 0.68, 0.04), (1.00, 0.84, 0.12)),  # sunny golden-yellow
        ((0.68, 0.09, 0.02), (0.88, 0.22, 0.04), (0.96, 0.38, 0.07)),  # fiery coral-lantana
    ]
    # 3 dense lantana/marigold dome clusters within Q2
    cluster_centers = [(0.66, 0.24, 0.085), (0.84, 0.25, 0.085), (0.75, 0.36, 0.092)]
    for c_idx, (ccx, ccy, crad) in enumerate(cluster_centers):
        for k in range(11):
            if k < 7:
                a = 2.0 * math.pi * k / 7.0 + c_idx
                d = crad * rng.uniform(0.45, 0.78)
            else:
                a = 2.0 * math.pi * (k - 7) / 4.0 + 0.4
                d = crad * rng.uniform(0.05, 0.35)
            pal = marigold_palettes[(k + c_idx) % len(marigold_palettes)]
            draw_floret(
                canvas, ccx + math.cos(a) * d, ccy + math.sin(a) * d,
                radius=rng.uniform(0.034, 0.046),
                n_petals=6,
                rot_rad=rng.uniform(0.0, 2.0 * math.pi),
                col_center=pal[0], col_mid=pal[1], col_tip=pal[2],
                eye_col=(0.98, 0.92, 0.28), eye_ratio=0.26, petal_sharpness=0.58
            )

    # --- Q3: Top-Right (U [0.50..1.00], V [0.50..1.00]) Crisp White Daisy Florets ---
    stems = [
        (0.75, 0.52, 0.63, 0.74),
        (0.75, 0.52, 0.75, 0.84),
        (0.75, 0.52, 0.87, 0.74),
        (0.75, 0.54, 0.67, 0.88),
        (0.75, 0.54, 0.83, 0.88),
        (0.75, 0.52, 0.61, 0.64),
        (0.75, 0.52, 0.89, 0.64),
    ]
    for x0, y0, x1, y1 in stems:
        draw_segment(canvas, x0, y0, x1, y1, 0.0055, (0.18, 0.40, 0.13))
    for lx, ly, ang in [
        (0.70, 0.58, 2.2), (0.80, 0.58, 0.9),
        (0.66, 0.64, 2.5), (0.84, 0.64, 0.6),
    ]:
        draw_leaf(canvas, lx, ly, 0.088, 0.040, ang,
                  (0.12, 0.36, 0.11), (0.24, 0.56, 0.16), vein_boost=0.10)

    daisy_spots = [
        (0.62, 0.66, 0.056), (0.88, 0.66, 0.056),
        (0.64, 0.77, 0.062), (0.86, 0.77, 0.062),
        (0.75, 0.72, 0.064), (0.68, 0.88, 0.058),
        (0.82, 0.88, 0.058), (0.75, 0.85, 0.066),
    ]
    for dx, dy, dr in daisy_spots:
        draw_floret(
            canvas, dx, dy,
            radius=dr * rng.uniform(0.94, 1.08),
            n_petals=11,
            rot_rad=rng.uniform(0.0, math.pi),
            col_center=(0.86, 0.88, 0.82),
            col_mid=(0.98, 0.98, 0.96),
            col_tip=(1.00, 1.00, 0.99),
            eye_col=(0.99, 0.78, 0.12),
            eye_ratio=0.32,
            petal_sharpness=0.82
        )

    # Dilate all 4 quadrants independently so blue, orange, white & green NEVER bleed across borders!
    hw, hh = W // 2, H // 2
    canvas[:hh, :hw, :] = dilate_rgb_into_alpha(canvas[:hh, :hw, :], iterations=16)
    canvas[hh:, :hw, :] = dilate_rgb_into_alpha(canvas[hh:, :hw, :], iterations=16)
    canvas[:hh, hw:, :] = dilate_rgb_into_alpha(canvas[:hh, hw:, :], iterations=16)
    canvas[hh:, hw:, :] = dilate_rgb_into_alpha(canvas[hh:, hw:, :], iterations=16)

    noise_r = fbm_tileable(W, H, 14, 14, octaves=3, seed=412)
    r_val = np.clip(0.46 + 0.16 * noise_r, 0.34, 0.66)
    r_val[:hh, :hw] = np.clip(0.38 + 0.14 * noise_r[:hh, :hw], 0.30, 0.56)
    rough = np.zeros((H, W, 4), dtype=np.float32)
    rough[:, :, :3] = r_val[:, :, None]
    rough[:, :, 3] = 1.0

    luma = 0.299 * canvas[:, :, 0] + 0.587 * canvas[:, :, 1] + 0.114 * canvas[:, :, 2]
    norm = height_to_normal_map(luma * canvas[:, :, 3], strength=1.9)

    return (
        make_packed_image("UT_Flowerbed_Albedo", canvas, has_alpha=True, is_data=False),
        make_packed_image("UT_Flowerbed_Normal", downsample_2x(norm), has_alpha=False, is_data=True),
        make_packed_image("UT_Flowerbed_Rough", downsample_2x(rough), has_alpha=False, is_data=True),
    )


def build_flowerbed(mat):
    rng = random.Random(202602)
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.float_color.new("Color")

    bed_ctr = Vector((0.0, 0.0, 0.24))

    def ao_bed(p, base_ao=0.66):
        r = math.hypot(p.x, p.y) / 0.72
        h = max(0.0, min(1.0, p.z / 0.60))
        ao = base_ao + 0.16 * min(1.0, r) + 0.22 * h
        return col_srgb(min(1.0, ao), min(1.0, ao), min(1.0, ao))

    def place_spray_card(anchor, az, pitch, roll, width, length, arch, cup, u_rng, v_rng, base_ao=0.66):
        fwd = Vector((math.cos(az) * math.cos(pitch), math.sin(az) * math.cos(pitch), math.sin(pitch))).normalized()
        ref = Vector((0.0, 0.0, 1.0)) if abs(fwd.z) < 0.94 else Vector((1.0, 0.0, 0.0))
        right = fwd.cross(ref).normalized()
        up = right.cross(fwd).normalized()
        right = (right * math.cos(roll) + up * math.sin(roll)).normalized()
        up = right.cross(fwd).normalized()
        add_curved_botanical_card(
            bm, uv_layer, col_layer,
            origin=anchor,
            right_vec=right, fwd_vec=fwd, up_vec=up,
            width=width, length=length, arch_drop=arch, cup_depth=cup,
            u_range=u_rng, v_range=v_rng,
            ao_fn=lambda p: ao_bed(p, base_ao=base_ao),
        )

    # 1) Lush Broad Foliage Skirt & Mound Base (34 cards = 272 tris) — Q0: U[0.02..0.48], V[0.02..0.48]
    for k in range(34):
        ring = 0 if k < 20 else 1
        n_ring = 20 if ring == 0 else 14
        idx_r = k if ring == 0 else k - 20
        az = (2.0 * math.pi * idx_r / n_ring) + rng.uniform(-0.18, 0.18)
        rad = rng.uniform(0.18, 0.34) if ring == 0 else rng.uniform(0.04, 0.20)
        z0 = rng.uniform(0.01, 0.08) if ring == 0 else rng.uniform(0.08, 0.18)
        pitch = rng.uniform(0.10, 0.40) if ring == 0 else rng.uniform(0.32, 0.68)
        anchor = Vector((math.cos(az) * rad, math.sin(az) * rad, z0))
        place_spray_card(
            anchor, az, pitch, rng.uniform(-0.40, 0.40),
            width=rng.uniform(0.30, 0.42),
            length=rng.uniform(0.34, 0.46),
            arch=rng.uniform(0.10, 0.18),
            cup=rng.uniform(0.04, 0.08),
            u_rng=(0.02, 0.48), v_rng=(0.02, 0.48),
            base_ao=0.58,
        )

    # 2) Sky-Blue & Periwinkle-Violet Hydrangea Domes (6 plump 3D flowerheads x 4 cards = 24 cards = 192 tris)
    # Q1: U[0.02..0.48], V[0.52..0.98]
    hyd_heads = [
        (Vector(( 0.00,  0.04, 0.34)), 0.29),
        (Vector((-0.24,  0.14, 0.28)), 0.26),
        (Vector(( 0.24,  0.12, 0.29)), 0.26),
        (Vector((-0.14, -0.18, 0.26)), 0.25),
        (Vector(( 0.18, -0.15, 0.27)), 0.25),
        (Vector(( 0.02,  0.25, 0.25)), 0.24),
    ]
    for h_ctr, h_sz in hyd_heads:
        # 4 intersecting cupped blossom cards forming a lush 3D hydrangea dome from top & sides
        for c_i in range(4):
            az = (math.pi * 0.5 * c_i) + rng.uniform(-0.22, 0.22)
            pitch = rng.uniform(0.52, 0.92) if c_i < 3 else rng.uniform(1.05, 1.32)
            offset = Vector((math.cos(az) * 0.05, math.sin(az) * 0.05, -0.04))
            place_spray_card(
                h_ctr + offset, az, pitch, rng.uniform(-0.35, 0.35),
                width=h_sz * rng.uniform(0.95, 1.15),
                length=h_sz * rng.uniform(0.95, 1.15),
                arch=0.08, cup=0.06,
                u_rng=(0.02, 0.48), v_rng=(0.52, 0.98),
                base_ao=0.72,
            )

    # 3) Warm Golden-Orange Lantana & Marigold Ribbons (24 cards = 192 tris)
    # Q2: U[0.52..0.98], V[0.02..0.48]
    for k in range(24):
        az = (2.0 * math.pi * k / 24.0) + rng.uniform(-0.14, 0.14)
        # Cluster warmly around the front/side floral border and glowing pockets
        rad = rng.uniform(0.20, 0.42)
        z0 = rng.uniform(0.06, 0.22)
        pitch = rng.uniform(0.18, 0.56)
        anchor = Vector((math.cos(az) * rad, math.sin(az) * rad, z0))
        place_spray_card(
            anchor, az + rng.uniform(-0.35, 0.35), pitch, rng.uniform(-0.45, 0.45),
            width=rng.uniform(0.24, 0.34),
            length=rng.uniform(0.26, 0.36),
            arch=0.09, cup=0.05,
            u_rng=(0.52, 0.98), v_rng=(0.02, 0.48),
            base_ao=0.74,
        )

    # 4) Crisp White Daisy Florets Peeking Across the Flowerbed (18 cards = 144 tris)
    # Q3: U[0.52..0.98], V[0.52..0.98]
    for k in range(18):
        az = (2.0 * math.pi * k / 18.0) + rng.uniform(-0.20, 0.20)
        rad = rng.uniform(0.12, 0.38)
        z0 = rng.uniform(0.08, 0.24)
        pitch = rng.uniform(0.28, 0.72)
        anchor = Vector((math.cos(az) * rad, math.sin(az) * rad, z0))
        place_spray_card(
            anchor, az + rng.uniform(-0.40, 0.40), pitch, rng.uniform(-0.38, 0.38),
            width=rng.uniform(0.24, 0.32),
            length=rng.uniform(0.28, 0.38),
            arch=0.10, cup=0.05,
            u_rng=(0.52, 0.98), v_rng=(0.52, 0.98),
            base_ao=0.76,
        )

    # Fit exact target dimensions: ~1.35 m wide x ~0.62 m tall, resting on z = 0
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
    sx = 1.35 / cur_w
    sz = 0.62 / cur_h
    for v in bm.verts:
        v.co.x = (v.co.x - cx) * sx
        v.co.y = (v.co.y - cy) * sx
        v.co.z = max(0.0, (v.co.z - min(zs)) * sz)

    return finalize_bmesh_object(bm, "UT_Flora_Flowerbed", mat,
                                 radial_normal_center=bed_ctr, radial_blend=0.58)


def main():
    glb_out, do_render, render_out = parse_cli_args(DEFAULT_GLB_OUT, DEFAULT_RENDER_OUT)
    clear_scene()

    bed_alb, bed_norm, bed_rough = build_flowerbed_atlas()
    bed_mat = create_flora_material(
        "UT_Mat_Flora_Flowerbed", bed_alb, bed_norm, bed_rough,
        alpha_cutoff=0.45, normal_strength=0.58, sss_weight=0.22, specular_ior=0.46,
    )

    bed_obj = build_flowerbed(bed_mat)
    objs = [bed_obj]
    stats = report_mesh_stats(objs)
    for k, v in stats.items():
        print(f"  {k:24s}: {v}")

    export_flora_glb(objs, glb_out)
    verify_glb(glb_out)

    if do_render:
        render_single_asset_showcase(objs, render_out)


if __name__ == "__main__":
    main()
