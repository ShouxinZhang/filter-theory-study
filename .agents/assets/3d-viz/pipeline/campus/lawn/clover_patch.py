#!/usr/bin/env python3
"""Atomic Blender pipeline for campus.lawn.clover_patch (UT_Lawn_CloverPatch)."""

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
    srgb_to_linear,
    col_srgb,
    lerp_rgb,
    value_noise_tileable,
    fbm_tileable,
    height_to_normal_map,
    make_packed_image,
    create_pbr_material,
    set_face_loops,
    finalize_bmesh_object,
    ground_object,
    report_mesh_stats,
    export_lawn_glb,
    verify_glb,
    parse_cli_args,
    render_single_asset_showcase,
)

DEFAULT_GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/campus/lawn/clover_patch.glb")
DEFAULT_RENDER_OUT = os.path.join(TASK_DIR, "outputs/renders/campus/lawn_clover_patch_showcase.png")

def build_clover_flower_textures():
    """
    256x256 subtle botanical leaf/petal micro-texture (neutral bright) so vertex colors
    paint clover trefoils (with subtle pale chevron), short grass, white daisies, & buttercups.
    """
    W, H = 256, 256
    u = np.linspace(0.0, 1.0, W, dtype=np.float32)[None, :]
    v = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]

    # Radial/chevron leaf venation + delicate organic cellular grain
    micro = fbm_tileable(W, H, 12, 12, octaves=3, seed=209)
    chevron_dist = np.abs((v - 0.42) + 0.32 * np.abs(u - 0.5))
    chevron = np.exp(-(chevron_dist / 0.075) ** 2) * np.exp(-((u - 0.5) / 0.36) ** 2)
    vein = 0.5 + 0.5 * np.sin((np.abs(u - 0.5) * 14.0 - v * 9.0) * math.pi)

    height = 0.45 * micro + 0.35 * vein + 0.20 * chevron

    albedo = np.zeros((H, W, 4), dtype=np.float32)
    # Neutral bright (0.88..1.00) with subtle pale clover chevron lift
    lum = np.clip(0.88 + 0.07 * micro + 0.05 * vein + 0.08 * chevron, 0.80, 1.0)
    albedo[:, :, 0] = lum
    albedo[:, :, 1] = np.clip(lum * 1.01, 0.0, 1.0)
    albedo[:, :, 2] = np.clip(lum * 0.98, 0.0, 1.0)
    albedo[:, :, 3] = 1.0

    r_val = np.clip(0.56 - 0.10 * chevron + 0.12 * (micro - 0.5), 0.38, 0.74)
    rough = np.zeros((H, W, 4), dtype=np.float32)
    rough[:, :, :3] = r_val[:, :, None]
    rough[:, :, 3] = 1.0

    norm = height_to_normal_map(height, strength=1.4)
    return (
        make_packed_image("UT_LawnClover_Albedo", albedo, is_data=False),
        make_packed_image("UT_LawnClover_Normal", norm, is_data=True),
        make_packed_image("UT_LawnClover_Rough", rough, is_data=True),
    )


def add_short_grass_blade(bm, uv_layer, col_layer, root_xy, yaw, height, width, lean_rad, rng):
    """Compact 2-segment gracefully arched short grass blade (5 tris)."""
    dir_xy = Vector((math.cos(yaw), math.sin(yaw), 0.0))
    side_xy = Vector((-math.sin(yaw), math.cos(yaw), 0.0))

    reach = height * math.sin(lean_rad) * 1.25
    pts = [
        Vector((root_xy[0], root_xy[1], 0.0)),
        Vector((root_xy[0], root_xy[1], 0.0)) + dir_xy * (reach * 0.42) + Vector((0, 0, height * 0.58)),
        Vector((root_xy[0], root_xy[1], 0.0)) + dir_xy * (reach * 0.82) + Vector((0, 0, height * 0.90)),
        Vector((root_xy[0], root_xy[1], 0.0)) + dir_xy * reach + Vector((0, 0, height * 0.96)),
    ]
    ws = [width * 0.5, width * 0.42, width * 0.22, 0.0]
    j = rng.uniform(-0.03, 0.03)
    cs = [
        col_srgb(0.12 + j * 0.3, 0.29 + j, 0.10),
        col_srgb(0.24 + j * 0.5, 0.49 + j, 0.14),
        col_srgb(0.42 + j * 0.6, 0.67 + j, 0.21),
        col_srgb(0.54 + j * 0.6, 0.76 + j, 0.28),
    ]

    r0 = (bm.verts.new(pts[0] - side_xy * ws[0]), bm.verts.new(pts[0] + side_xy * ws[0]))
    r0[0].co.z = 0.0
    r0[1].co.z = 0.0
    r1 = (bm.verts.new(pts[1] - side_xy * ws[1]), bm.verts.new(pts[1] + side_xy * ws[1]))
    r2 = (bm.verts.new(pts[2] - side_xy * ws[2]), bm.verts.new(pts[2] + side_xy * ws[2]))
    vtip = bm.verts.new(pts[3])

    f1 = bm.faces.new((r0[0], r0[1], r1[1], r1[0]))
    set_face_loops(f1, uv_layer, col_layer, [(0, 0), (1, 0), (1, 0.45), (0, 0.45)], [cs[0], cs[0], cs[1], cs[1]])
    f2 = bm.faces.new((r1[0], r1[1], r2[1], r2[0]))
    set_face_loops(f2, uv_layer, col_layer, [(0, 0.45), (1, 0.45), (1, 0.85), (0, 0.85)], [cs[1], cs[1], cs[2], cs[2]])
    f3 = bm.faces.new((r2[0], r2[1], vtip))
    set_face_loops(f3, uv_layer, col_layer, [(0, 0.85), (1, 0.85), (0.5, 1.0)], [cs[2], cs[2], cs[3]])


def add_clover_trefoil(bm, uv_layer, col_layer, center_xyz, leaf_len, yaw, tilt_x, tilt_y, rng):
    """
    Lush natural 3-leaflet white-clover rosette (3 leaflets x 3 tris = 9 tris).
    Softly rounded obcordate leaflets nestled low with deep shaded center AO.
    """
    rot = Euler((tilt_x, tilt_y, yaw), "XYZ").to_matrix()
    base_pos = Vector(center_xyz)

    j = rng.uniform(-0.035, 0.035)
    c_stem = col_srgb(0.085 + j * 0.2, 0.245 + j * 0.4, 0.075)
    c_mid = col_srgb(0.205 + j * 0.4, 0.485 + j * 0.7, 0.145)
    c_rim = col_srgb(0.285 + j * 0.5, 0.575 + j * 0.7, 0.185)

    for k in range(3):
        ang = k * (2.0 * math.pi / 3.0) + rng.uniform(-0.14, 0.14)
        ca, sa = math.cos(ang), math.sin(ang)
        fwd = rot @ Vector((ca, sa, 0.0))
        side = rot @ Vector((-sa, ca, 0.0))
        up = rot @ Vector((0.0, 0.0, 1.0))

        L = leaf_len * rng.uniform(0.88, 1.12)
        W = L * 0.92  # rounder, heart-like white clover proportions

        # 5 vertices forming a soft rounded cupped clover leaflet -> 3 tris
        p0 = base_pos + fwd * (L * 0.05) - up * (L * 0.06)
        p1 = base_pos + fwd * (L * 0.52) - side * (W * 0.50) + up * (L * 0.12)
        p2 = base_pos + fwd * (L * 0.98) - side * (W * 0.24) + up * (L * 0.04)
        p3 = base_pos + fwd * (L * 0.98) + side * (W * 0.24) + up * (L * 0.04)
        p4 = base_pos + fwd * (L * 0.52) + side * (W * 0.50) + up * (L * 0.12)

        v0 = bm.verts.new(p0)
        v1 = bm.verts.new(p1)
        v2 = bm.verts.new(p2)
        v3 = bm.verts.new(p3)
        v4 = bm.verts.new(p4)

        f_a = bm.faces.new((v0, v1, v2))
        set_face_loops(f_a, uv_layer, col_layer, [(0.5, 0.08), (0.12, 0.48), (0.32, 0.92)], [c_stem, c_mid, c_rim])
        f_b = bm.faces.new((v0, v2, v3))
        set_face_loops(f_b, uv_layer, col_layer, [(0.5, 0.08), (0.32, 0.92), (0.68, 0.92)], [c_stem, c_rim, c_rim])
        f_c = bm.faces.new((v0, v3, v4))
        set_face_loops(f_c, uv_layer, col_layer, [(0.5, 0.08), (0.68, 0.92), (0.88, 0.48)], [c_stem, c_rim, c_mid])


def add_wildflower_blossom(bm, uv_layer, col_layer, center_xyz, radius, kind, yaw, tilt_x, tilt_y, rng):
    """
    Delicate rounded daisy / buttercup wildflower blossom (10 tris):
    Full rounded petal cup (soft 5-lobed corolla + warm raised pollen heart), never spiky stars!
    """
    rot = Euler((tilt_x, tilt_y, yaw), "XYZ").to_matrix()
    ctr = Vector(center_xyz)
    up = rot @ Vector((0.0, 0.0, 1.0))

    if kind == "white":
        c_ctr = col_srgb(0.96, 0.76, 0.14)     # Sunny golden daisy eye
        c_notch = col_srgb(0.95, 0.94, 0.86)   # Warm creamy petal base
        c_tip = col_srgb(0.99, 0.99, 0.97)     # Soft snow-white rounded petal
    else:
        # Rich golden campus buttercup
        c_ctr = col_srgb(0.84, 0.44, 0.04)     # Deep warm pollen center
        c_notch = col_srgb(0.97, 0.75, 0.08)   # Saturated golden buttercup cup
        c_tip = col_srgb(1.00, 0.88, 0.22)     # Sunlit yellow petal rim

    v_ctr = bm.verts.new(ctr + up * (radius * 0.22))
    rim_verts = []
    rim_cols = []
    rim_uvs = []
    n_petals = 5
    for i in range(n_petals * 2):
        ang = (i / (n_petals * 2)) * 2.0 * math.pi
        is_tip = (i % 2 == 0)
        # Soft rounded petal silhouette (notch = 0.64 instead of sharp 0.36 star!)
        r = radius * (rng.uniform(0.95, 1.06) if is_tip else 0.64)
        cup_z = radius * (0.36 if is_tip else 0.18)
        local_p = Vector((r * math.cos(ang), r * math.sin(ang), cup_z))
        rim_verts.append(bm.verts.new(ctr + (rot @ local_p)))
        rim_cols.append(c_tip if is_tip else c_notch)
        rim_uvs.append((0.5 + 0.40 * math.cos(ang), 0.5 + 0.40 * math.sin(ang)))

    m = len(rim_verts)
    for i in range(m):
        j = (i + 1) % m
        f = bm.faces.new((v_ctr, rim_verts[i], rim_verts[j]))
        set_face_loops(f, uv_layer, col_layer,
                       [(0.5, 0.5), rim_uvs[i], rim_uvs[j]],
                       [c_ctr, rim_cols[i], rim_cols[j]])


def build_clover_patch(clover_mat):
    """
    UT_Lawn_CloverPatch: 13 lush trefoil clover rosettes (117 tris) +
    8 delicate rounded white daisy & golden buttercup wildflowers (80 tris) +
    9 soft short grass blades (45 tris) = 242 tris total, ~0.85 m wide, grounded at z = 0.
    """
    rng = random.Random(202622)
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.float_color.new("Color")

    # 1) 9 soft short grass blades framing and interweaving with the clover (45 tris)
    for k in range(9):
        ang = (2.0 * math.pi * k / 9.0) + rng.uniform(-0.25, 0.25)
        rad = rng.uniform(0.05, 0.28)
        rx, ry = rad * math.cos(ang), rad * math.sin(ang)
        h = rng.uniform(0.14, 0.23)
        lean = math.radians(rng.uniform(22.0, 48.0))
        add_short_grass_blade(bm, uv_layer, col_layer, (rx, ry), ang + rng.uniform(-0.35, 0.35),
                              h, rng.uniform(0.022, 0.032), lean, rng)

    # 2) 13 lush compact clover trefoil rosettes nestled close to turf (117 tris)
    clover_specs = [
        (0.00,  0.00, 0.068, 0.072),
        (0.15,  0.07, 0.058, 0.066),
        (-0.14, 0.08, 0.062, 0.068),
        (0.05, -0.15, 0.054, 0.064),
        (-0.13, -0.12, 0.052, 0.062),
        (0.26, -0.07, 0.044, 0.060),
        (-0.26, -0.02, 0.046, 0.062),
        (0.19,  0.20, 0.046, 0.058),
        (-0.20, 0.21, 0.042, 0.058),
        (0.02,  0.25, 0.048, 0.060),
        (-0.04, -0.27, 0.042, 0.058),
        (0.31,  0.10, 0.036, 0.056),
        (-0.30, -0.17, 0.035, 0.056),
    ]
    for cx, cy, cz, l_len in clover_specs:
        add_clover_trefoil(
            bm, uv_layer, col_layer,
            (cx + rng.uniform(-0.02, 0.02), cy + rng.uniform(-0.02, 0.02), cz),
            l_len,
            yaw=rng.uniform(0.0, 2.0 * math.pi),
            tilt_x=rng.uniform(-0.28, 0.28),
            tilt_y=rng.uniform(-0.28, 0.28),
            rng=rng,
        )

    # 3) 8 delicate rounded white daisy & golden buttercup wildflower dots (80 tris)
    flower_specs = [
        ( 0.04,  0.03, 0.122, 0.028, "white"),
        (-0.15,  0.11, 0.114, 0.026, "buttercup"),
        ( 0.18, -0.06, 0.108, 0.027, "white"),
        (-0.06, -0.17, 0.102, 0.025, "white"),
        ( 0.13,  0.19, 0.098, 0.026, "buttercup"),
        (-0.25, -0.08, 0.092, 0.024, "white"),
        ( 0.28,  0.06, 0.090, 0.025, "buttercup"),
        (-0.08,  0.24, 0.096, 0.025, "white"),
    ]
    for fx, fy, fz, fr, fkind in flower_specs:
        add_wildflower_blossom(
            bm, uv_layer, col_layer,
            (fx + rng.uniform(-0.02, 0.02), fy + rng.uniform(-0.02, 0.02), fz),
            radius=fr,
            kind=fkind,
            yaw=rng.uniform(0.0, 2.0 * math.pi),
            tilt_x=rng.uniform(-0.22, 0.22),
            tilt_y=rng.uniform(-0.22, 0.22),
            rng=rng,
        )

    # Normalize horizontal patch width to ~0.85 m, keeping base grounded cleanly at z = 0
    xs = [v.co.x for v in bm.verts]
    ys = [v.co.y for v in bm.verts]
    span_xy = max(max(xs) - min(xs), max(ys) - min(ys))
    if span_xy > 1e-4:
        s_xy = 0.85 / span_xy
        cx = 0.5 * (max(xs) + min(xs))
        cy = 0.5 * (max(ys) + min(ys))
        for v in bm.verts:
            v.co.x = (v.co.x - cx) * s_xy
            v.co.y = (v.co.y - cy) * s_xy
            if v.co.z < 0.0:
                v.co.z = 0.0

    return finalize_bmesh_object(bm, "UT_Lawn_CloverPatch", clover_mat, upward_normal_blend=0.48)


def main():
    glb_out, do_render, render_out = parse_cli_args(DEFAULT_GLB_OUT, DEFAULT_RENDER_OUT)
    clear_scene()

    c_alb, c_norm, c_rough = build_clover_flower_textures()
    clover_mat = create_pbr_material(
        "UT_Mat_Lawn_Clover", c_alb, c_norm, c_rough,
        use_vertex_color=True, double_sided=True,
        normal_strength=0.50, sss_weight=0.24, specular_ior=0.46,
    )

    clover_obj = build_clover_patch(clover_mat)
    ground_object(clover_obj)

    objs = [clover_obj]
    stats = report_mesh_stats(objs)
    for k, v in stats.items():
        print(f"  {k:24s}: {v}")

    export_lawn_glb(objs, glb_out)
    verify_glb(glb_out)

    if do_render:
        render_single_asset_showcase(objs, render_out)


if __name__ == "__main__":
    main()
