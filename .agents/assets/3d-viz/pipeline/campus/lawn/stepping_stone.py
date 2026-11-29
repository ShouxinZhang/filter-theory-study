#!/usr/bin/env python3
"""Atomic Blender pipeline for campus.lawn.stepping_stone (UT_Lawn_SteppingStone)."""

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

DEFAULT_GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/campus/lawn/stepping_stone.glb")
DEFAULT_RENDER_OUT = os.path.join(TASK_DIR, "outputs/renders/campus/lawn_stepping_stone_showcase.png")

def build_granite_stepping_stone_textures():
    """
    256x256 natural bush-hammered speckled Lingnan granite PBR texture set:
      - Feldspar, quartz & dark biotite mica mineral speckles
      - Crisp bush-hammered pitting normal map
      - Realistic matte dressed granite roughness
    Vertex colors multiply subtle lush moss around the lower bevel edges!
    """
    W, H = 256, 256
    macro = fbm_tileable(W, H, 6, 6, octaves=4, seed=311)
    grain = fbm_tileable(W, H, 24, 24, octaves=3, seed=337)
    rng = np.random.default_rng(359)
    fine_speck = rng.random((H, W), dtype=np.float32)
    hammer_pits = value_noise_tileable(W, H, 42, 42, seed=383)

    # Mineral composition: warm pale quartz/feldspar base + dark biotite flecks + bright quartz glints
    base = 0.76 + 0.14 * (macro - 0.5) + 0.10 * (grain - 0.5)
    mica_mask = (fine_speck < 0.15).astype(np.float32)
    quartz_mask = (fine_speck > 0.87).astype(np.float32)
    pit_shade = np.clip((hammer_pits - 0.25) / 0.75, 0.0, 1.0)

    r = np.clip(base * 0.99 - 0.24 * mica_mask + 0.10 * quartz_mask - 0.06 * (1.0 - pit_shade), 0.35, 0.96)
    g = np.clip(base * 0.97 - 0.24 * mica_mask + 0.09 * quartz_mask - 0.06 * (1.0 - pit_shade), 0.34, 0.95)
    b = np.clip(base * 0.93 - 0.22 * mica_mask + 0.08 * quartz_mask - 0.05 * (1.0 - pit_shade), 0.32, 0.92)

    albedo = np.zeros((H, W, 4), dtype=np.float32)
    albedo[:, :, 0] = r
    albedo[:, :, 1] = g
    albedo[:, :, 2] = b
    albedo[:, :, 3] = 1.0

    # Bush-hammered rough stone with tiny specular quartz flecks
    r_val = np.clip(0.84 - 0.16 * quartz_mask + 0.09 * (1.0 - pit_shade) + 0.06 * (grain - 0.5), 0.56, 0.95)
    rough = np.zeros((H, W, 4), dtype=np.float32)
    rough[:, :, :3] = r_val[:, :, None]
    rough[:, :, 3] = 1.0

    height = 0.42 * hammer_pits + 0.34 * grain + 0.16 * macro + 0.08 * fine_speck
    norm = height_to_normal_map(height, strength=2.8)
    return (
        make_packed_image("UT_SteppingStone_Albedo", albedo, is_data=False),
        make_packed_image("UT_SteppingStone_Normal", norm, is_data=True),
        make_packed_image("UT_SteppingStone_Rough", rough, is_data=True),
    )


def build_stepping_stone(stone_mat):
    """
    UT_Lawn_SteppingStone: Organic chamfered 15-sided bush-hammered granite garden
    stepping stone (120 tris exact, 0.65 x 0.42 x 0.08 m), resting cleanly at z = 0,
    with subtle lush moss clinging along the lower side & chamfered bevel!
    """
    rng = random.Random(202633)
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.float_color.new("Color")

    N = 15  # 15 * 8 = 120 tris exact!
    hx = 0.65 * 0.5
    hy = 0.42 * 0.5
    H = 0.08

    # Natural squircle-oval garden slab contour with gentle hand-dressed rock irregularity
    profile = []
    for i in range(N):
        ang = (2.0 * math.pi * i) / N
        ca, sa = math.cos(ang), math.sin(ang)
        # Soft rounded-rectangle (superellipse p=2.5) + organic quarry undulation
        denom = (abs(ca) ** 2.5 + abs(sa) ** 2.5) ** (1.0 / 2.5)
        undul = 1.0 + 0.032 * math.sin(ang * 3.0 + 0.6) + 0.020 * math.cos(ang * 5.0 - 0.9)
        px = (ca / denom) * hx * undul
        py = (sa / denom) * hy * undul
        moss_patch = 0.5 + 0.5 * math.sin(ang * 2.0 + 1.1) * math.cos(ang * 3.0 - 0.4)
        profile.append((px, py, moss_patch))

    # Exact bounding normalization so final stone is 0.65 x 0.42 m
    xs = [p[0] for p in profile]
    ys = [p[1] for p in profile]
    sx = 0.65 / (max(xs) - min(xs))
    sy = 0.42 / (max(ys) - min(ys))
    cx = 0.5 * (max(xs) + min(xs))
    cy = 0.5 * (max(ys) + min(ys))
    profile = [((p[0] - cx) * sx, (p[1] - cy) * sy, p[2]) for p in profile]

    # 4 rings + bottom/top centers:
    #   ring 0: bottom perimeter (z = 0.000, scale = 0.98)
    #   ring 1: lower/mid vertical shoulder (z = 0.056, scale = 1.00)
    #   ring 2: upper chamfered bevel rim (z = 0.075, scale = 0.92)
    #   ring 3: inner top dressing ring (z = 0.079, scale = 0.56)
    ring_defs = [
        (0.000, 0.975, 0.00),
        (0.054, 1.000, 0.00),
        (0.074, 0.915, 0.002),
        (0.0785, 0.540, 0.002),
    ]

    rings = []
    ring_cols = []
    ring_uvs = []
    for r_idx, (rz, r_sc, z_jit) in enumerate(ring_defs):
        rv = []
        rc = []
        ru = []
        for i, (px, py, moss_p) in enumerate(profile):
            x = px * r_sc
            y = py * r_sc
            z = rz + (rng.uniform(-z_jit, z_jit) if z_jit > 0 else 0.0)
            if r_idx == 0:
                z = 0.0
            rv.append(bm.verts.new((x, y, z)))

            # Planar top-down UV + gentle side unwrap so granite grain stays uniform
            u_coord = (x / 0.65) + 0.5 + (0.08 * r_idx if r_idx <= 1 else 0.0)
            v_coord = (y / 0.42) + 0.5
            ru.append((u_coord, v_coord))

            # Subtle natural moss-edged bevel transitioning cleanly to crisp bush-hammered granite top
            if r_idx == 0:
                # Deep moist soil/moss shadow at ground contact
                c_srgb = lerp_rgb((0.26, 0.34, 0.20), (0.34, 0.48, 0.22), moss_p)
            elif r_idx == 1:
                # Mossy lower rock flank
                c_srgb = lerp_rgb((0.56, 0.59, 0.50), (0.36, 0.54, 0.25), 0.52 + 0.40 * moss_p)
            elif r_idx == 2:
                # Chamfered bevel: subtle mossy lip on sheltered arcs, crisp pale granite elsewhere
                c_srgb = lerp_rgb((0.92, 0.91, 0.89), (0.58, 0.72, 0.44), 0.24 + 0.32 * moss_p)
            else:
                # Hand-dressed sunlit granite top surface
                c_srgb = (0.98, 0.98, 0.97)
            rc.append(col_srgb(*c_srgb))
        rings.append(rv)
        ring_cols.append(rc)
        ring_uvs.append(ru)

    v_bot_c = bm.verts.new((0.0, 0.0, 0.0))
    v_top_c = bm.verts.new((0.0, 0.0, H))
    c_bot_c = col_srgb(0.28, 0.34, 0.22)
    c_top_c = col_srgb(1.00, 1.00, 0.99)

    # Bottom cap (15 tris)
    for i in range(N):
        j = (i + 1) % N
        f = bm.faces.new((v_bot_c, rings[0][j], rings[0][i]))
        set_face_loops(f, uv_layer, col_layer,
                       [(0.5, 0.5), ring_uvs[0][j], ring_uvs[0][i]],
                       [c_bot_c, ring_cols[0][j], ring_cols[0][i]])

    # 3 ring bands: 3 * 15 quads = 90 tris
    # Use clean cylindrical perimeter UV on vertical side & bevel bands (0, 1) to avoid radial stretching!
    for band in range(3):
        for i in range(N):
            j = (i + 1) % N
            f = bm.faces.new((rings[band][i], rings[band][j], rings[band + 1][j], rings[band + 1][i]))
            if band <= 1:
                u0 = (i / N) * 2.4
                u1 = ((i + 1) / N) * 2.4
                v0 = 0.0 if band == 0 else 0.38
                v1 = 0.38 if band == 0 else 0.56
                band_uvs = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
            else:
                band_uvs = [ring_uvs[band][i], ring_uvs[band][j], ring_uvs[band + 1][j], ring_uvs[band + 1][i]]
            set_face_loops(
                f, uv_layer, col_layer,
                band_uvs,
                [ring_cols[band][i], ring_cols[band][j], ring_cols[band + 1][j], ring_cols[band + 1][i]],
            )

    # Top cap (15 tris) -> Total = 15 + 90 + 15 = 120 tris exact!
    for i in range(N):
        j = (i + 1) % N
        f = bm.faces.new((v_top_c, rings[3][i], rings[3][j]))
        set_face_loops(f, uv_layer, col_layer,
                       [(0.5, 0.5), ring_uvs[3][i], ring_uvs[3][j]],
                       [c_top_c, ring_cols[3][i], ring_cols[3][j]])

    return finalize_bmesh_object(bm, "UT_Lawn_SteppingStone", stone_mat, upward_normal_blend=0.0)


def main():
    glb_out, do_render, render_out = parse_cli_args(DEFAULT_GLB_OUT, DEFAULT_RENDER_OUT)
    clear_scene()

    s_alb, s_norm, s_rough = build_granite_stepping_stone_textures()
    stone_mat = create_pbr_material(
        "UT_Mat_Lawn_SteppingStone", s_alb, s_norm, s_rough,
        use_vertex_color=True, double_sided=False,
        normal_strength=1.05, sss_weight=0.0, specular_ior=0.42,
    )

    stone_obj = build_stepping_stone(stone_mat)
    ground_object(stone_obj)

    objs = [stone_obj]
    stats = report_mesh_stats(objs)
    for k, v in stats.items():
        print(f"  {k:24s}: {v}")

    export_lawn_glb(objs, glb_out)
    verify_glb(glb_out)

    if do_render:
        render_single_asset_showcase(objs, render_out)


if __name__ == "__main__":
    main()
