#!/usr/bin/env python3
"""
Build Shenzhen Lianhuashan 106m Summit Granite Plaza, Monument Pedestal &
Abstract Modern Bronze Sculpture in Blender 5.3.0.

Outputs:
  - outputs/web/assets/mountain/lhs_summit.glb          (< 3.5 MB, <= 45,000 tris, Y-up)
  - outputs/renders/mountain/lhs_summit_showcase.png    (1600x900, Cycles OPTIX, AgX)

Coordinate convention (Blender Z-up -> glTF export_yup=True -> Three.js Y-up):
  - Origin (0, 0, 0) at center of Summit Plaza deck surface (z = 0.0 m)
  - Deep battered granite retaining skirt extending down to z = -4.5 m
  - +Y = North (panoramic overlook facing Dasha River & University Town)
  - +X = East, +Z = Up
  - Monumental 3-tier pedestal & 4.5m abstract bronze sculpture at (0, -7.0, +0.45) facing +Y (North)
  - Grand entry staircase on South-West approach (azimuth 225 deg) descending to z = -4.5 m
"""

import math
import os
import random
import argparse
import sys
import bpy
import bmesh
from mathutils import Vector, Matrix, Euler
import numpy as np


TASK_DIR = "/home/wudizhe001/Documents/GitHub/filter-theory-study/.agents/.tmp/task/2026-11-22_2026-11-28/2026-11-22_11-11_heavy-uav-urban-flight-sim"
GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/mountain/summit/summit_plaza.glb")
RENDER_OUT = os.path.join(TASK_DIR, "outputs/renders/mountain/lhs_summit_showcase.png")

PLAZA_RADIUS = 24.0
SKIRT_BOTTOM_Z = -4.50
DAIS_CENTER = Vector((0.0, -7.0, 0.0))
DAIS_RADIUS = 11.0
DAIS_HEIGHT = 0.45
STAIR_AZIMUTH_DEG = 225.0  # South-West approach


# ============================================================================
# 1. Scene Utilities & Procedural NumPy PBR Texture Generation
# ============================================================================

def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for col in list(bpy.data.collections):
        bpy.data.collections.remove(col)


def make_image_from_rgba(name, rgba_float, colorspace="sRGB"):
    """
    Create & pack a Blender image safely in Blender 5.3.0.
    IMPORTANT: Set colorspace_settings.name BEFORE foreach_set() so Blender
    does not invalidate/zero the generated pixel buffer before pack()!
    """
    h, w, _ = rgba_float.shape
    img = bpy.data.images.new(name=name, width=w, height=h, alpha=True, float_buffer=False)
    try:
        img.colorspace_settings.name = colorspace
    except Exception:
        pass
    flat = np.clip(rgba_float, 0.0, 1.0).astype(np.float32).ravel()
    img.pixels.foreach_set(flat)
    img.update()
    img.pack()
    return img


def height_to_normal_rgba(height_map, strength=2.2):
    """Convert HxW float32 height map in [0,1] to tangent-space normal RGBA."""
    dx = np.roll(height_map, -1, axis=1) - np.roll(height_map, 1, axis=1)
    dy = np.roll(height_map, -1, axis=0) - np.roll(height_map, 1, axis=0)
    nx = -dx * strength
    ny = -dy * strength
    nz = np.ones_like(height_map)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    nx *= inv_len
    ny *= inv_len
    nz *= inv_len
    r = nx * 0.5 + 0.5
    g = ny * 0.5 + 0.5
    b = nz * 0.5 + 0.5
    return np.stack([r, g, b, np.ones_like(r)], axis=-1)


def fbm_2d(h, w, freqs, weights, seed=42):
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    xx /= float(w)
    yy /= float(h)
    acc = np.zeros((h, w), dtype=np.float32)
    wsum = 0.0
    for f, wt in zip(freqs, weights):
        gx = int(max(2, f))
        gy = int(max(2, f))
        grid = rng.random((gy, gx), dtype=np.float32)
        u = (xx * gx) % gx
        v = (yy * gy) % gy
        x0 = np.floor(u).astype(np.int32)
        y0 = np.floor(v).astype(np.int32)
        x1 = (x0 + 1) % gx
        y1 = (y0 + 1) % gy
        fx = u - x0
        fy = v - y0
        sx = fx * fx * (3.0 - 2.0 * fx)
        sy = fy * fy * (3.0 - 2.0 * fy)
        c00 = grid[y0, x0]
        c10 = grid[y0, x1]
        c01 = grid[y1, x0]
        c11 = grid[y1, x1]
        val = (c00 * (1.0 - sx) + c10 * sx) * (1.0 - sy) + (c01 * (1.0 - sx) + c11 * sx) * sy
        acc += val * wt
        wsum += wt
    return acc / max(wsum, 1e-6)


def generate_textures():
    tex = {}

    # ------------------------------------------------------------------------
    # 1. Radial Lianhuashan Summit Granite Paving (1024x1024 Albedo + 512 Rough/Normal)
    #    UV (0.5, 0.5) maps to world (0, 0), full UV [0..1] covers [-26..+26] m
    # ------------------------------------------------------------------------
    H, W = 1024, 1024
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    u = (xx + 0.5) / W
    v = (yy + 0.5) / H
    wx = (u - 0.5) * 52.0
    wy = (v - 0.5) * 52.0
    rad = np.sqrt(wx * wx + wy * wy)
    ang = np.arctan2(wy, wx)

    # Secondary radial lotus-compass medallion on the open northern plaza at (0, +11.2)
    nwx = wx
    nwy = wy - 11.2
    nrad = np.sqrt(nwx * nwx + nwy * nwy)
    nang = np.arctan2(nwy, nwx)

    # Dais-centered radial pattern for the south-central ceremonial dais at (0, -7.0)
    dwx = wx
    dwy = wy + 7.0
    drad = np.sqrt(dwx * dwx + dwy * dwy)
    dang = np.arctan2(dwy, dwx)

    rng = np.random.default_rng(106)
    granite_fbm = fbm_2d(H, W, [12, 32, 96, 192], [0.28, 0.28, 0.24, 0.20], seed=106)
    speckle = rng.normal(0.0, 0.048, size=(H, W)).astype(np.float32)
    biotite = (rng.random((H, W)) < 0.085).astype(np.float32) * (-0.20)
    quartz = (rng.random((H, W)) < 0.075).astype(np.float32) * 0.13
    stone_micro = (granite_fbm - 0.5) * 0.11 + speckle + biotite + quartz

    # Concentric ring joints every 1.65 m + radial spoke joints
    ring_w = 1.65
    ring_idx = np.floor(rad / ring_w).astype(np.int32)
    ring_frac = (rad / ring_w) - ring_idx
    ring_seam = np.minimum(ring_frac, 1.0 - ring_frac) * ring_w

    sectors = np.where(rad < 6.0, 16.0, np.where(rad < 14.0, 32.0, 64.0))
    ang_pos = (ang + math.pi) / (2.0 * math.pi) * sectors
    sec_idx = np.floor(ang_pos).astype(np.int32)
    sec_frac = ang_pos - sec_idx
    arc_seam = np.minimum(sec_frac, 1.0 - sec_frac) * (2.0 * math.pi * np.maximum(rad, 1.0) / sectors)

    seam_dist = np.minimum(ring_seam, arc_seam)
    seam_mask = np.clip((seam_dist - 0.018) / 0.028, 0.0, 1.0)

    slab_hash = np.sin(ring_idx * 12.9898 + sec_idx * 78.233) * 43758.5453
    slab_tone = 0.94 + 0.12 * (slab_hash - np.floor(slab_hash))

    # Deep charcoal-granite radial inlay spokes & concentric rings
    is_charcoal = np.zeros((H, W), dtype=np.float32)
    spoke_ang = np.abs(np.sin(ang * 8.0)) * np.maximum(rad, 0.5)
    is_charcoal = np.maximum(is_charcoal, (spoke_ang < 0.24).astype(np.float32) * (rad > 2.0).astype(np.float32))
    for r0, r1 in ((13.5, 14.25), (18.2, 18.95), (22.3, 23.15)):
        is_charcoal = np.maximum(is_charcoal, ((rad >= r0) & (rad <= r1)).astype(np.float32))

    # Warm cream/ivory granite alternating rings
    is_warm_ivory = (
        ((rad >= 14.25) & (rad < 18.2)) |
        ((rad >= 18.95) & (rad < 20.8))
    ).astype(np.float32) * (1.0 - is_charcoal)

    # Ceremonial dais radial sunburst inlay (around (0, -7.0), r <= 9.8 m)
    in_dais = (drad <= 9.75).astype(np.float32)
    dais_ring = (((drad >= 5.2) & (drad <= 5.8)) | ((drad >= 8.7) & (drad <= 9.4))).astype(np.float32)
    dais_spoke = (np.abs(np.sin(dang * 8.0)) * np.maximum(drad, 0.5) < 0.20).astype(np.float32) * (drad > 3.2).astype(np.float32)
    dais_charcoal = np.maximum(dais_ring, dais_spoke)
    is_charcoal = np.where(in_dais > 0.5, dais_charcoal, is_charcoal)
    is_warm_ivory = np.where(in_dais > 0.5, ((drad >= 5.8) & (drad < 8.7)).astype(np.float32) * (1.0 - dais_charcoal), is_warm_ivory)

    # Northern open-plaza lotus-compass medallion at (0, +11.2), r <= 5.6 m
    in_medallion = (nrad <= 5.6).astype(np.float32)
    med_outer_ring = ((nrad >= 4.95) & (nrad <= 5.55)).astype(np.float32)
    med_inner_ring = ((nrad >= 2.00) & (nrad <= 2.40)).astype(np.float32)
    star_r = 2.20 + 2.55 * np.power(np.abs(np.cos(nang * 4.0)), 2.1)
    med_star = ((nrad <= star_r) & (nrad >= 0.78)).astype(np.float32)
    med_center = (nrad < 0.78).astype(np.float32)

    is_charcoal = np.where(in_medallion > 0.5, np.maximum(med_outer_ring, med_inner_ring), is_charcoal)
    is_rose_accent = np.where(in_medallion > 0.5, med_star * (1.0 - med_inner_ring), 0.0)
    is_gold_center = med_center

    # Sunlit Shenzhen granite architectural palette
    base_r = np.full((H, W), 0.70, dtype=np.float32)
    base_g = np.full((H, W), 0.69, dtype=np.float32)
    base_b = np.full((H, W), 0.66, dtype=np.float32)

    # Warm buff/ivory granite
    base_r = np.where(is_warm_ivory > 0.5, 0.77, base_r)
    base_g = np.where(is_warm_ivory > 0.5, 0.73, base_g)
    base_b = np.where(is_warm_ivory > 0.5, 0.65, base_b)

    # Warm terracotta-rose lotus star inlay
    base_r = np.where(is_rose_accent > 0.5, 0.72, base_r)
    base_g = np.where(is_rose_accent > 0.5, 0.58, base_g)
    base_b = np.where(is_rose_accent > 0.5, 0.49, base_b)

    # Center medallion warm bronze-ochre granite
    base_r = np.where(is_gold_center > 0.5, 0.58, base_r)
    base_g = np.where(is_gold_center > 0.5, 0.45, base_g)
    base_b = np.where(is_gold_center > 0.5, 0.30, base_b)

    # Deep charcoal speckled basalt-granite
    base_r = np.where(is_charcoal > 0.5, 0.25, base_r)
    base_g = np.where(is_charcoal > 0.5, 0.26, base_g)
    base_b = np.where(is_charcoal > 0.5, 0.28, base_b)

    grout_dim = 0.62 + 0.38 * seam_mask
    r = np.clip((base_r * slab_tone + stone_micro * 0.65) * grout_dim, 0.06, 0.96)
    g = np.clip((base_g * slab_tone + stone_micro * 0.63) * grout_dim, 0.06, 0.96)
    b = np.clip((base_b * slab_tone + stone_micro * 0.61) * grout_dim, 0.06, 0.96)
    tex["plaza_albedo"] = make_image_from_rgba(
        "LHS_Plaza_Paving_Albedo", np.stack([r, g, b, np.ones_like(r)], axis=-1), "sRGB"
    )

    seam_512 = seam_mask[::2, ::2]
    charc_512 = is_charcoal[::2, ::2]
    micro_512 = stone_micro[::2, ::2]
    rough = np.clip(0.70 - 0.14 * charc_512 + (1.0 - seam_512) * 0.22 - micro_512 * 0.28, 0.38, 0.94)
    tex["plaza_rough"] = make_image_from_rgba(
        "LHS_Plaza_Paving_Rough", np.stack([rough, rough, rough, np.ones_like(rough)], axis=-1), "Non-Color"
    )
    h_pave = np.clip(0.55 + 0.28 * seam_512 + micro_512 * 0.20, 0.0, 1.0)
    tex["plaza_normal"] = make_image_from_rgba(
        "LHS_Plaza_Paving_Normal", height_to_normal_rgba(h_pave, strength=1.8), "Non-Color"
    )

    # ------------------------------------------------------------------------
    # 2. Architectural Ashlar Granite (512x512) for Retaining Wall, Stairs, Balustrade, Benches
    # ------------------------------------------------------------------------
    H, W = 512, 512
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    u = xx / W
    v = yy / H
    n_g = fbm_2d(H, W, [8, 24, 64, 128], [0.30, 0.28, 0.24, 0.18], seed=202)
    rng = np.random.default_rng(203)
    sp = rng.normal(0.0, 0.052, size=(H, W)).astype(np.float32)
    bt = (rng.random((H, W)) < 0.085).astype(np.float32) * (-0.20)
    qz = (rng.random((H, W)) < 0.075).astype(np.float32) * 0.13

    rows = 6.0
    cols = 4.0
    row_i = np.floor(v * rows).astype(np.int32)
    u_off = (u * cols + (row_i % 2) * 0.5) % cols
    col_i = np.floor(u_off).astype(np.int32)
    fv = (v * rows) - row_i
    fu = u_off - col_i
    jv = np.minimum(fv, 1.0 - fv)
    ju = np.minimum(fu, 1.0 - fu)
    j_mask = np.clip((np.minimum(jv * 1.4, ju) - 0.016) / 0.025, 0.0, 1.0)

    blk_h = np.sin(row_i * 31.7 + col_i * 19.3) * 43758.5
    blk_tone = 0.93 + 0.14 * (blk_h - np.floor(blk_h))

    val = (0.68 + (n_g - 0.5) * 0.13 + sp + bt + qz) * blk_tone * (0.68 + 0.32 * j_mask)
    r = np.clip(val * 1.03, 0.08, 0.96)
    g = np.clip(val * 1.00, 0.08, 0.96)
    b = np.clip(val * 0.95, 0.08, 0.96)
    tex["granite_albedo"] = make_image_from_rgba(
        "LHS_Granite_Ashlar_Albedo", np.stack([r, g, b, np.ones_like(r)], axis=-1), "sRGB"
    )
    h_gr = np.clip(0.5 + 0.30 * j_mask + (n_g - 0.5) * 0.22 + sp * 0.25, 0.0, 1.0)
    tex["granite_normal"] = make_image_from_rgba(
        "LHS_Granite_Ashlar_Normal", height_to_normal_rgba(h_gr, strength=2.0), "Non-Color"
    )

    # ------------------------------------------------------------------------
    # 3. Monumental Pearl-Ivory Marble-Granite Plinth (512x512)
    # ------------------------------------------------------------------------
    n_m1 = fbm_2d(H, W, [4, 12, 32, 96], [0.42, 0.28, 0.18, 0.12], seed=301)
    n_m2 = fbm_2d(H, W, [6, 18, 48], [0.50, 0.30, 0.20], seed=302)
    vein = np.power(1.0 - np.abs(np.sin((u * 3.2 + v * 1.8 + n_m1 * 2.2) * math.pi)), 6.0)
    m_rows = 4.0
    m_row_i = np.floor(v * m_rows).astype(np.int32)
    m_fv = (v * m_rows) - m_row_i
    m_seam = np.clip((np.minimum(m_fv, 1.0 - m_fv) - 0.008) / 0.015, 0.0, 1.0)

    rng = np.random.default_rng(305)
    fine_sp = rng.normal(0.0, 0.022, size=(H, W)).astype(np.float32)
    base_m = (0.85 + (n_m2 - 0.5) * 0.07 - vein * 0.10 + fine_sp) * (0.80 + 0.20 * m_seam)
    mr = np.clip(base_m * 1.02, 0.12, 0.97)
    mg = np.clip(base_m * 0.99, 0.12, 0.96)
    mb = np.clip(base_m * 0.94, 0.12, 0.93)
    tex["marble_albedo"] = make_image_from_rgba(
        "LHS_Marble_Plinth_Albedo", np.stack([mr, mg, mb, np.ones_like(mr)], axis=-1), "sRGB"
    )
    h_mb = np.clip(0.55 + 0.25 * m_seam - vein * 0.07 + fine_sp * 0.35, 0.0, 1.0)
    tex["marble_normal"] = make_image_from_rgba(
        "LHS_Marble_Plinth_Normal", height_to_normal_rgba(h_mb, strength=1.2), "Non-Color"
    )

    # ------------------------------------------------------------------------
    # 4. Burnished Dark-Bronze Patina with Warm Golden Edge Highlights (512x512)
    # ------------------------------------------------------------------------
    nb1 = fbm_2d(H, W, [6, 16, 48, 128], [0.35, 0.30, 0.20, 0.15], seed=401)
    nb2 = fbm_2d(H, W, [10, 32, 96], [0.40, 0.35, 0.25], seed=402)
    gold_hi = np.clip((nb1 - 0.44) * 2.5, 0.0, 1.0)
    patina_cr = np.clip((0.40 - nb2) * 2.1, 0.0, 1.0) * 0.28

    br = 0.20 + 0.44 * gold_hi - 0.04 * patina_cr + (nb2 - 0.5) * 0.05
    bg = 0.13 + 0.31 * gold_hi + 0.05 * patina_cr + (nb2 - 0.5) * 0.04
    bb = 0.07 + 0.12 * gold_hi + 0.04 * patina_cr + (nb2 - 0.5) * 0.025
    tex["bronze_albedo"] = make_image_from_rgba(
        "LHS_Bronze_Patina_Albedo",
        np.stack([np.clip(br, 0.06, 0.94), np.clip(bg, 0.04, 0.84), np.clip(bb, 0.03, 0.65), np.ones_like(br)], axis=-1),
        "sRGB",
    )
    b_rough = np.clip(0.34 - 0.15 * gold_hi + 0.16 * patina_cr + (nb2 - 0.5) * 0.07, 0.16, 0.56)
    tex["bronze_rough"] = make_image_from_rgba(
        "LHS_Bronze_Patina_Rough", np.stack([b_rough, b_rough, b_rough, np.ones_like(b_rough)], axis=-1), "Non-Color"
    )
    tex["bronze_normal"] = make_image_from_rgba(
        "LHS_Bronze_Patina_Normal", height_to_normal_rgba(nb2, strength=0.7), "Non-Color"
    )

    # ------------------------------------------------------------------------
    # 5. Commemorative Cast-Bronze Relief Plaque (512x256)
    # ------------------------------------------------------------------------
    PH, PW = 256, 512
    pyy, pxx = np.mgrid[0:PH, 0:PW].astype(np.float32)
    pu = pxx / PW
    pv = pyy / PH
    pn = fbm_2d(PH, PW, [8, 24, 64], [0.4, 0.35, 0.25], seed=501)

    edge_x = np.minimum(pu, 1.0 - pu)
    edge_y = np.minimum(pv, 1.0 - pv)
    outer_border = ((edge_x < 0.045) | (edge_y < 0.085)).astype(np.float32)
    inner_line = (((edge_x > 0.068) & (edge_x < 0.082) & (edge_y > 0.12)) |
                  ((edge_y > 0.125) & (edge_y < 0.148) & (edge_x > 0.068))).astype(np.float32)

    cx = (pu - 0.5) * 2.0
    cy = (pv - 0.73) * 2.0
    cr = np.sqrt(cx * cx * 2.2 + cy * cy)
    ca = np.arctan2(cy, cx * 1.48)
    crest = ((cr < 0.17 + 0.06 * np.abs(np.cos(ca * 4.0))) & (cr > 0.04)).astype(np.float32)

    bar1 = ((np.abs(pv - 0.44) < 0.055) & (np.abs(pu - 0.5) < 0.30)).astype(np.float32)
    blk1 = (np.sin((pu - 0.20) / 0.60 * 8.0 * math.pi) > -0.35).astype(np.float32)
    bar1 *= blk1
    bar2 = ((np.abs(pv - 0.27) < 0.032) & (np.abs(pu - 0.5) < 0.22)).astype(np.float32)
    blk2 = (np.sin((pu - 0.28) / 0.44 * 12.0 * math.pi) > -0.25).astype(np.float32)
    bar2 *= blk2

    relief = np.clip(outer_border + inner_line + crest + bar1 + bar2, 0.0, 1.0)
    pr = 0.20 + 0.64 * relief + (pn - 0.5) * 0.06
    pg = 0.14 + 0.50 * relief + (pn - 0.5) * 0.05
    pb = 0.07 + 0.20 * relief + (pn - 0.5) * 0.03
    tex["plaque_albedo"] = make_image_from_rgba(
        "LHS_Plaque_Albedo",
        np.stack([np.clip(pr, 0.05, 0.96), np.clip(pg, 0.04, 0.88), np.clip(pb, 0.03, 0.65), np.ones_like(pr)], axis=-1),
        "sRGB",
    )
    tex["plaque_normal"] = make_image_from_rgba(
        "LHS_Plaque_Normal", height_to_normal_rgba(0.3 + 0.6 * relief + pn * 0.1, strength=2.6), "Non-Color"
    )

    # ------------------------------------------------------------------------
    # 6. Lush Subtropical Planter Foliage Texture (256x256)
    # ------------------------------------------------------------------------
    FH, FW = 256, 256
    nf1 = fbm_2d(FH, FW, [8, 24, 64, 128], [0.30, 0.30, 0.25, 0.15], seed=601)
    nf2 = fbm_2d(FH, FW, [16, 48, 128], [0.35, 0.35, 0.30], seed=602)
    dapple = np.clip((nf2 - 0.35) * 1.8, 0.0, 1.0)
    fr = np.clip(0.05 + 0.14 * nf1 + 0.09 * dapple, 0.02, 0.36)
    fg = np.clip(0.14 + 0.28 * nf1 + 0.16 * dapple, 0.08, 0.62)
    fb = np.clip(0.03 + 0.07 * nf1 + 0.04 * dapple, 0.02, 0.20)
    tex["foliage_albedo"] = make_image_from_rgba(
        "LHS_Foliage_Albedo", np.stack([fr, fg, fb, np.ones_like(fr)], axis=-1), "sRGB"
    )
    tex["foliage_normal"] = make_image_from_rgba(
        "LHS_Foliage_Normal", height_to_normal_rgba(0.5 * nf1 + 0.5 * nf2, strength=2.6), "Non-Color"
    )

    return tex


# ============================================================================
# 2. PBR Material Library (glTF-compliant Principled BSDF)
# ============================================================================

def build_pbr_mat(name, base_color=(0.7, 0.7, 0.7, 1.0), metallic=0.0, roughness=0.6,
                  albedo_img=None, rough_img=None, normal_img=None, normal_strength=0.65,
                  emission_color=None, emission_strength=0.0, double_sided=False):
    mat = bpy.data.materials.new(name)
    mat.use_backface_culling = not double_sided
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    bsdf.inputs["Base Color"].default_value = base_color
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness

    if albedo_img is not None:
        t_alb = nt.nodes.new("ShaderNodeTexImage")
        t_alb.image = albedo_img
        nt.links.new(t_alb.outputs["Color"], bsdf.inputs["Base Color"])

    if rough_img is not None:
        t_rgh = nt.nodes.new("ShaderNodeTexImage")
        t_rgh.image = rough_img
        nt.links.new(t_rgh.outputs["Color"], bsdf.inputs["Roughness"])

    if normal_img is not None:
        t_nrm = nt.nodes.new("ShaderNodeTexImage")
        t_nrm.image = normal_img
        nrm_map = nt.nodes.new("ShaderNodeNormalMap")
        nrm_map.inputs["Strength"].default_value = normal_strength
        nt.links.new(t_nrm.outputs["Color"], nrm_map.inputs["Color"])
        nt.links.new(nrm_map.outputs["Normal"], bsdf.inputs["Normal"])

    if emission_color is not None and emission_strength > 0.0:
        if "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = emission_color
            bsdf.inputs["Emission Strength"].default_value = emission_strength

    return mat


def build_materials(tex):
    mats = {}
    mats["plaza_deck"] = build_pbr_mat(
        "LHS_Mat_PlazaDeck",
        metallic=0.0, roughness=0.66,
        albedo_img=tex["plaza_albedo"],
        rough_img=tex["plaza_rough"],
        normal_img=tex["plaza_normal"],
        normal_strength=0.45,
    )
    mats["granite_light"] = build_pbr_mat(
        "LHS_Mat_GraniteLight",
        metallic=0.0, roughness=0.64,
        albedo_img=tex["granite_albedo"],
        normal_img=tex["granite_normal"],
        normal_strength=0.50,
    )
    mats["granite_dark"] = build_pbr_mat(
        "LHS_Mat_GraniteDark",
        base_color=(0.20, 0.21, 0.23, 1.0),
        metallic=0.04, roughness=0.42,
        normal_img=tex["granite_normal"],
        normal_strength=0.36,
    )
    mats["marble_plinth"] = build_pbr_mat(
        "LHS_Mat_MarblePlinth",
        metallic=0.02, roughness=0.34,
        albedo_img=tex["marble_albedo"],
        normal_img=tex["marble_normal"],
        normal_strength=0.30,
    )
    mats["bronze_sculpture"] = build_pbr_mat(
        "LHS_Mat_BronzeSculpture",
        metallic=0.88, roughness=0.28,
        albedo_img=tex["bronze_albedo"],
        rough_img=tex["bronze_rough"],
        normal_img=tex["bronze_normal"],
        normal_strength=0.22,
    )
    mats["bronze_plaque"] = build_pbr_mat(
        "LHS_Mat_BronzePlaque",
        metallic=0.86, roughness=0.30,
        albedo_img=tex["plaque_albedo"],
        normal_img=tex["plaque_normal"],
        normal_strength=0.55,
    )
    mats["brushed_steel"] = build_pbr_mat(
        "LHS_Mat_BrushedSteel",
        base_color=(0.78, 0.80, 0.84, 1.0),
        metallic=0.92, roughness=0.22,
    )
    mats["dark_metal"] = build_pbr_mat(
        "LHS_Mat_DarkMetal",
        base_color=(0.15, 0.16, 0.18, 1.0),
        metallic=0.85, roughness=0.34,
    )
    mats["gold_accent"] = build_pbr_mat(
        "LHS_Mat_GoldAccent",
        base_color=(0.88, 0.68, 0.24, 1.0),
        metallic=0.94, roughness=0.18,
    )
    mats["lantern_globe"] = build_pbr_mat(
        "LHS_Mat_LanternGlobe",
        base_color=(1.0, 0.96, 0.86, 1.0),
        metallic=0.0, roughness=0.18,
        emission_color=(1.0, 0.90, 0.70, 1.0),
        emission_strength=1.8,
    )
    mats["teak_wood"] = build_pbr_mat(
        "LHS_Mat_BenchTeak",
        base_color=(0.38, 0.21, 0.09, 1.0),
        metallic=0.0, roughness=0.50,
    )
    mats["flag_crimson"] = build_pbr_mat(
        "LHS_Mat_FlagCrimson",
        base_color=(0.74, 0.06, 0.06, 1.0),
        metallic=0.0, roughness=0.65,
        double_sided=True,
    )
    mats["flag_blue"] = build_pbr_mat(
        "LHS_Mat_FlagBlue",
        base_color=(0.06, 0.26, 0.68, 1.0),
        metallic=0.0, roughness=0.65,
        double_sided=True,
    )
    mats["planter_soil"] = build_pbr_mat(
        "LHS_Mat_Soil",
        base_color=(0.11, 0.08, 0.05, 1.0),
        metallic=0.0, roughness=0.95,
    )
    mats["foliage"] = build_pbr_mat(
        "LHS_Mat_Foliage",
        metallic=0.0, roughness=0.72,
        albedo_img=tex["foliage_albedo"],
        normal_img=tex["foliage_normal"],
        normal_strength=0.65,
        double_sided=True,
    )
    mats["blossom_accent"] = build_pbr_mat(
        "LHS_Mat_Bougainvillea",
        base_color=(0.82, 0.12, 0.36, 1.0),
        metallic=0.0, roughness=0.58,
        double_sided=True,
    )
    return mats


# ============================================================================
# 3. BMesh Modeling Helpers
# ============================================================================

def apply_box_uv(bm, scale=0.25):
    uv_layer = bm.loops.layers.uv.verify()
    for f in bm.faces:
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for lp in f.loops:
            co = lp.vert.co
            if az >= ax and az >= ay:
                lp[uv_layer].uv = (co.x * scale, co.y * scale)
            elif ax >= ay and ax >= az:
                lp[uv_layer].uv = (co.y * scale, co.z * scale)
            else:
                lp[uv_layer].uv = (co.x * scale, co.z * scale)


def apply_plaza_planar_uv(bm, extent=52.0):
    uv_layer = bm.loops.layers.uv.verify()
    inv = 1.0 / extent
    for f in bm.faces:
        for lp in f.loops:
            co = lp.vert.co
            lp[uv_layer].uv = (co.x * inv + 0.5, co.y * inv + 0.5)


def finish_mesh(bm, name, mat, parent=None, uv_mode="box", uv_scale=0.25, smooth=False):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if uv_mode == "box":
        apply_box_uv(bm, scale=uv_scale)
    elif uv_mode == "plaza_planar":
        apply_plaza_planar_uv(bm, extent=52.0)

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    if mesh.polygons:
        mesh.polygons.foreach_set("use_smooth", [bool(smooth)] * len(mesh.polygons))
    mesh.update()

    obj = bpy.data.objects.new(name, mesh)
    obj.data.materials.append(mat)
    bpy.context.scene.collection.objects.link(obj)
    if parent is not None:
        obj.parent = parent
    return obj


def add_box(bm, center, size, rot_z=0.0, rot_euler=None, bevel_w=0.0):
    cx, cy, cz = center
    sx, sy, sz = size
    mat = Matrix.Translation((cx, cy, cz))
    if rot_euler is not None:
        mat = mat @ Euler(rot_euler, "XYZ").to_matrix().to_4x4()
    elif abs(rot_z) > 1e-6:
        mat = mat @ Matrix.Rotation(rot_z, 4, "Z")
    mat = mat @ Matrix.Diagonal((sx, sy, sz, 1.0))
    ret = bmesh.ops.create_cube(bm, size=1.0, matrix=mat)
    verts = ret["verts"]
    if bevel_w > 0.0:
        edges = list({e for v in verts for e in v.link_edges})
        bmesh.ops.bevel(bm, geom=edges, offset=bevel_w, segments=1, affect="EDGES", clamp_overlap=True)
    return verts


def add_cylinder(bm, center, radius_bottom, radius_top, height, segments=16, rot_euler=None, cap_ends=True):
    mat = Matrix.Translation(center)
    if rot_euler is not None:
        mat = mat @ Euler(rot_euler, "XYZ").to_matrix().to_4x4()
    ret = bmesh.ops.create_cone(
        bm,
        cap_ends=cap_ends,
        cap_tris=False,
        segments=segments,
        radius1=radius_bottom,
        radius2=radius_top,
        depth=height,
        matrix=mat,
    )
    return ret["verts"]


def add_lathe(bm, center, profile_rz, segments=8, rot_z=0.0, cap_bottom=False, cap_top=False):
    cx, cy, cz = center
    rings = []
    for r, z in profile_rz:
        ring = []
        for i in range(segments):
            th = rot_z + 2.0 * math.pi * i / segments
            v = bm.verts.new((cx + r * math.cos(th), cy + r * math.sin(th), cz + z))
            ring.append(v)
        rings.append(ring)

    for k in range(len(rings) - 1):
        r0 = rings[k]
        r1 = rings[k + 1]
        for i in range(segments):
            ni = (i + 1) % segments
            try:
                bm.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
            except ValueError:
                pass

    if cap_bottom and profile_rz[0][0] > 1e-4:
        try:
            bm.faces.new(list(reversed(rings[0])))
        except ValueError:
            pass
    if cap_top and profile_rz[-1][0] > 1e-4:
        try:
            bm.faces.new(rings[-1])
        except ValueError:
            pass
    return rings


def add_loft(bm, rings, cap_start=True, cap_end=True, closed_loop=True):
    bm_rings = [[bm.verts.new(pt) for pt in ring] for ring in rings]
    n = len(bm_rings[0])
    for k in range(len(bm_rings) - 1):
        r0 = bm_rings[k]
        r1 = bm_rings[k + 1]
        limit = n if closed_loop else n - 1
        for i in range(limit):
            ni = (i + 1) % n
            try:
                bm.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
            except ValueError:
                pass

    if cap_start and closed_loop and n >= 3:
        try:
            bm.faces.new(list(reversed(bm_rings[0])))
        except ValueError:
            pass
    if cap_end and closed_loop and n >= 3:
        try:
            bm.faces.new(bm_rings[-1])
        except ValueError:
            pass
    return bm_rings


def add_curved_arc_extrusion(bm, r_in, r_out, z_bot, z_top, ang0_rad, ang1_rad, segs=8, center_xy=(0.0, 0.0)):
    cx, cy = center_xy
    rings = []
    for s in range(segs + 1):
        t = s / float(segs)
        th = ang0_rad + (ang1_rad - ang0_rad) * t
        ct, st = math.cos(th), math.sin(th)
        rings.append([
            Vector((cx + r_in * ct, cy + r_in * st, z_bot)),
            Vector((cx + r_out * ct, cy + r_out * st, z_bot)),
            Vector((cx + r_out * ct, cy + r_out * st, z_top)),
            Vector((cx + r_in * ct, cy + r_in * st, z_top)),
        ])
    add_loft(bm, rings, cap_start=True, cap_end=True, closed_loop=True)


# ============================================================================
# 4. Plaza Geometry: Deck, North Overlook Bay, Retaining Skirt & Inner Dais
# ============================================================================

def plaza_perimeter_radius(theta_rad):
    """
    Circular granite plaza (r = 24.0 m) with a broad semi-octagonal north
    panoramic overlook bay projecting to ~25.55 m facing +Y (Dasha River & UTSZ).
    """
    d_north = math.atan2(math.sin(theta_rad - math.pi * 0.5), math.cos(theta_rad - math.pi * 0.5))
    bay_half = math.radians(22.0)
    bay_boost = 0.0
    if abs(d_north) < bay_half:
        t = 1.0 - abs(d_north) / bay_half
        bay_boost = 1.55 * (t * t * (3.0 - 2.0 * t))
    return PLAZA_RADIUS + bay_boost


def build_plaza_deck_and_skirt(root, mats):
    N_SEG = 64
    thetas = [2.0 * math.pi * i / N_SEG for i in range(N_SEG)]
    radii = [plaza_perimeter_radius(th) for th in thetas]

    # --- 1. Main Radial Granite Plaza Deck Surface (z = 0.00 m) + Dais Deck ---
    bm_deck = bmesh.new()
    fracs = [0.22, 0.52, 0.78, 0.975, 1.0]
    v_center = bm_deck.verts.new((0.0, 0.0, 0.0))
    ring_verts = []
    for f in fracs:
        ring = [bm_deck.verts.new((radii[i] * f * math.cos(th), radii[i] * f * math.sin(th), 0.0)) for i, th in enumerate(thetas)]
        ring_verts.append(ring)

    for i in range(N_SEG):
        ni = (i + 1) % N_SEG
        bm_deck.faces.new((v_center, ring_verts[0][i], ring_verts[0][ni]))
    for k in range(len(ring_verts) - 1):
        r0, r1 = ring_verts[k], ring_verts[k + 1]
        for i in range(N_SEG):
            ni = (i + 1) % N_SEG
            bm_deck.faces.new((r0[i], r1[i], r1[ni], r0[ni]))

    # Top ceremonial dais deck at z = +0.45 m sharing radial planar UV mapping!
    dais_segs = 32
    r_top = DAIS_RADIUS - 1.24
    vc_d = bm_deck.verts.new((DAIS_CENTER.x, DAIS_CENTER.y, DAIS_HEIGHT))
    ring_d = [
        bm_deck.verts.new((
            DAIS_CENTER.x + r_top * math.cos(2.0 * math.pi * i / dais_segs),
            DAIS_CENTER.y + r_top * math.sin(2.0 * math.pi * i / dais_segs),
            DAIS_HEIGHT,
        ))
        for i in range(dais_segs)
    ]
    for i in range(dais_segs):
        bm_deck.faces.new((vc_d, ring_d[i], ring_d[(i + 1) % dais_segs]))

    finish_mesh(bm_deck, "LHS_Plaza_Deck_Surface", mats["plaza_deck"], parent=root, uv_mode="plaza_planar", smooth=False)

    # --- 2. Deep Monumental Battered Retaining Wall Skirt (z = 0.0 -> -4.50 m) + Dais Steps ---
    bm_skirt = bmesh.new()
    skirt_profile = [
        (0.18, 0.02),
        (0.22, -0.18),
        (0.02, -0.24),
        (0.08, -1.35),
        (0.26, -1.42),
        (0.28, -1.68),
        (0.16, -1.75),
        (0.55, -3.15),
        (0.82, -3.25),
        (1.38, SKIRT_BOTTOM_Z),
    ]
    prof_rings = [
        [Vector(((radii[i] + dr) * math.cos(th), (radii[i] + dr) * math.sin(th), z)) for i, th in enumerate(thetas)]
        for dr, z in skirt_profile
    ]
    add_loft(bm_skirt, prof_rings, cap_start=False, cap_end=True, closed_loop=True)

    # 16 monumental stone buttress pilasters around the retaining wall
    for k in range(16):
        ang_deg = k * 22.5
        d_stair = ((ang_deg - STAIR_AZIMUTH_DEG + 180.0) % 360.0) - 180.0
        if abs(d_stair) < 12.0:
            continue
        th = math.radians(ang_deg)
        r_edge = plaza_perimeter_radius(th) + 0.38
        px, py = r_edge * math.cos(th), r_edge * math.sin(th)
        add_box(bm_skirt, (px, py, -1.35), (0.85, 1.05, 2.20), rot_z=th, bevel_w=0.03)
        add_box(bm_skirt, ((r_edge + 0.35) * math.cos(th), (r_edge + 0.35) * math.sin(th), -3.45),
                (1.15, 1.35, 2.15), rot_z=th, bevel_w=0.04)

    # North Overlook Bay architectural stone corbel brackets
    for d_deg in (-15.0, -9.0, -3.0, 3.0, 9.0, 15.0):
        th = math.radians(90.0 + d_deg)
        r_c = plaza_perimeter_radius(th) + 0.12
        add_box(bm_skirt, (r_c * math.cos(th), r_c * math.sin(th), -0.52), (0.90, 0.44, 0.65), rot_z=th, bevel_w=0.025)

    # Stepped Inner Ceremonial Dais risers (3 concentric steps to +0.45 m)
    dais_steps = [
        (DAIS_RADIUS, 0.00, 0.15),
        (DAIS_RADIUS - 0.62, 0.15, 0.30),
        (DAIS_RADIUS - 1.24, 0.30, DAIS_HEIGHT),
    ]
    for idx_s, (r_s, z0, z1) in enumerate(dais_steps):
        add_cylinder(
            bm_skirt,
            (DAIS_CENTER.x, DAIS_CENTER.y, 0.5 * (z0 + z1)),
            r_s, r_s - 0.02, z1 - z0,
            segments=dais_segs,
            cap_ends=(idx_s < 2),
        )

    finish_mesh(bm_skirt, "LHS_Plaza_Retaining_And_Dais", mats["granite_light"], parent=root, uv_mode="box", uv_scale=0.18, smooth=False)

    # Dark charcoal granite step nosing accent ring around top dais rim
    bm_dais_trim = bmesh.new()
    add_curved_arc_extrusion(
        bm_dais_trim, r_top - 0.40, r_top + 0.02, DAIS_HEIGHT - 0.01, DAIS_HEIGHT + 0.014,
        0.0, 2.0 * math.pi, segs=32, center_xy=(DAIS_CENTER.x, DAIS_CENTER.y),
    )
    finish_mesh(bm_dais_trim, "LHS_Ceremonial_Dais_Trim", mats["granite_dark"], parent=root, uv_mode="box", uv_scale=0.3, smooth=False)


# ============================================================================
# 5. Grand Entry Staircase on South-West Approach (Azimuth 225 deg)
# ============================================================================

def build_grand_staircase(root, mats):
    bm_stone = bmesh.new()
    bm_dark = bmesh.new()
    bm_steel = bmesh.new()
    bm_globe = bmesh.new()

    th = math.radians(STAIR_AZIMUTH_DEG)
    u_dir = Vector((math.cos(th), math.sin(th), 0.0))
    v_dir = Vector((-math.sin(th), math.cos(th), 0.0))

    stair_w = 6.80
    r_start = PLAZA_RADIUS - 0.60
    n_upper = 12
    n_lower = 12
    dz = abs(SKIRT_BOTTOM_Z) / float(n_upper + n_lower)
    tread = 0.36
    mid_landing_len = 1.65

    def place_local_box(bm_target, dist_out, lat, z_c, sx, sy, sz, bevel_w=0.0):
        pos = u_dir * dist_out + v_dir * lat + Vector((0.0, 0.0, z_c))
        add_box(bm_target, (pos.x, pos.y, pos.z), (sx, sy, sz), rot_z=th, bevel_w=bevel_w)

    # Upper flight (12 steps)
    for i in range(n_upper):
        top_z = -i * dz
        bot_z = SKIRT_BOTTOM_Z - 0.35
        step_r = r_start + (i + 0.5) * tread
        place_local_box(bm_stone, step_r, 0.0, 0.5 * (top_z + bot_z), tread + 0.04, stair_w, top_z - bot_z)
        place_local_box(bm_dark, step_r + tread * 0.40, 0.0, top_z + 0.005, 0.07, stair_w - 0.12, 0.014)

    # Mid landing at z = -2.25 m
    mid_z = -n_upper * dz
    mid_r_start = r_start + n_upper * tread
    mid_r_center = mid_r_start + 0.5 * mid_landing_len
    place_local_box(bm_stone, mid_r_center, 0.0, 0.5 * (mid_z + SKIRT_BOTTOM_Z - 0.35),
                    mid_landing_len + 0.08, stair_w + 0.40, mid_z - (SKIRT_BOTTOM_Z - 0.35), bevel_w=0.02)

    # Lower flight (12 steps)
    lower_r_start = mid_r_start + mid_landing_len
    for i in range(n_lower):
        top_z = mid_z - (i + 1) * dz
        bot_z = SKIRT_BOTTOM_Z - 0.40
        step_r = lower_r_start + (i + 0.5) * tread
        place_local_box(bm_stone, step_r, 0.0, 0.5 * (top_z + bot_z), tread + 0.04, stair_w, top_z - bot_z)
        place_local_box(bm_dark, step_r + tread * 0.40, 0.0, top_z + 0.005, 0.07, stair_w - 0.12, 0.014)

    # Bottom trail apron at z = -4.50 m
    end_r = lower_r_start + n_lower * tread + 0.80
    place_local_box(bm_stone, end_r, 0.0, SKIRT_BOTTOM_Z - 0.20, 1.70, stair_w + 1.20, 0.45, bevel_w=0.02)

    # Stepped granite cheek walls & mid/bottom lantern piers
    for side in (-1.0, 1.0):
        lat = side * (stair_w * 0.5 + 0.34)
        for seg in range(3):
            sr = r_start + (seg + 0.5) * (n_upper * tread / 3.0)
            sz_top = 0.85 - seg * (n_upper * dz / 3.0)
            sz_bot = SKIRT_BOTTOM_Z - 0.40
            place_local_box(bm_stone, sr, lat, 0.5 * (sz_top + sz_bot), (n_upper * tread / 3.0) + 0.12, 0.68, sz_top - sz_bot, bevel_w=0.025)

        place_local_box(bm_stone, mid_r_center, lat, 0.5 * (mid_z + 1.22 + SKIRT_BOTTOM_Z - 0.40),
                        0.82, 0.82, (mid_z + 1.22) - (SKIRT_BOTTOM_Z - 0.40), bevel_w=0.025)
        place_local_box(bm_dark, mid_r_center, lat, mid_z + 1.28, 0.90, 0.90, 0.10, bevel_w=0.02)
        g_pos = u_dir * mid_r_center + v_dir * lat + Vector((0.0, 0.0, mid_z + 1.50))
        bmesh.ops.create_icosphere(bm_globe, subdivisions=2, radius=0.17, matrix=Matrix.Translation(g_pos))

        for seg in range(3):
            sr = lower_r_start + (seg + 0.5) * (n_lower * tread / 3.0)
            sz_top = (mid_z + 0.85) - seg * (n_lower * dz / 3.0)
            sz_bot = SKIRT_BOTTOM_Z - 0.40
            place_local_box(bm_stone, sr, lat, 0.5 * (sz_top + sz_bot), (n_lower * tread / 3.0) + 0.12, 0.68, sz_top - sz_bot, bevel_w=0.025)

        bot_pier_r = lower_r_start + n_lower * tread + 0.25
        place_local_box(bm_stone, bot_pier_r, lat, SKIRT_BOTTOM_Z + 0.45, 0.84, 0.84, 1.75, bevel_w=0.025)
        place_local_box(bm_dark, bot_pier_r, lat, SKIRT_BOTTOM_Z + 1.36, 0.92, 0.92, 0.10, bevel_w=0.02)
        g_bot = u_dir * bot_pier_r + v_dir * lat + Vector((0.0, 0.0, SKIRT_BOTTOM_Z + 1.58))
        bmesh.ops.create_icosphere(bm_globe, subdivisions=2, radius=0.17, matrix=Matrix.Translation(g_bot))

    # Brushed-steel center & side handrails
    for lat_h in (0.0, -(stair_w * 0.5 - 0.25), (stair_w * 0.5 - 0.25)):
        for fl_r0, fl_z0, fl_len in (
            (r_start + 0.2, 0.0, n_upper * tread),
            (lower_r_start, mid_z, n_lower * tread),
        ):
            for frac in (0.05, 0.50, 0.95):
                pr = fl_r0 + frac * fl_len
                pz = fl_z0 - frac * (n_upper * dz)
                pos = u_dir * pr + v_dir * lat_h + Vector((0.0, 0.0, pz + 0.48))
                add_cylinder(bm_steel, pos, 0.026, 0.026, 0.96, segments=6)
            p0 = u_dir * fl_r0 + v_dir * lat_h + Vector((0.0, 0.0, fl_z0 + 0.95))
            p1 = u_dir * (fl_r0 + fl_len) + v_dir * lat_h + Vector((0.0, 0.0, fl_z0 - n_upper * dz + 0.95))
            mid_p = 0.5 * (p0 + p1)
            span_v = p1 - p0
            quat = Vector((0.0, 0.0, 1.0)).rotation_difference(span_v.normalized())
            add_cylinder(bm_steel, mid_p, 0.030, 0.030, span_v.length, segments=8, rot_euler=quat.to_euler())

    finish_mesh(bm_stone, "LHS_Grand_Staircase_Stone", mats["granite_light"], parent=root, uv_mode="box", uv_scale=0.22, smooth=False)
    finish_mesh(bm_dark, "LHS_Grand_Staircase_Nosings", mats["granite_dark"], parent=root, uv_mode="box", uv_scale=0.4, smooth=False)
    finish_mesh(bm_steel, "LHS_Grand_Staircase_Handrails", mats["brushed_steel"], parent=root, uv_mode="box", uv_scale=0.5, smooth=True)
    finish_mesh(bm_globe, "LHS_Staircase_Lantern_Globes", mats["lantern_globe"], parent=root, uv_mode="box", uv_scale=1.0, smooth=True)


# ============================================================================
# 6. Carved Granite Balustrade (1.05 m tall), Corner Piers & Lantern Globes
# ============================================================================

def build_balustrade(root, mats):
    bm_stone = bmesh.new()
    bm_dark = bmesh.new()
    bm_bronze = bmesh.new()
    bm_globe = bmesh.new()

    open_a0 = STAIR_AZIMUTH_DEG - 9.5
    open_a1 = STAIR_AZIMUTH_DEG + 9.5

    pier_angles_deg = [
        open_a1,        # 234.5 deg (SW stair right pier)
        255.0, 277.5, 300.0, 322.5, 345.0,
        7.5, 30.0, 52.5,
        71.0,           # North bay east pier
        84.0,           # North bay inner-east pier
        96.0,           # North bay inner-west pier
        109.0,          # North bay west pier
        130.0, 152.5, 175.0, 196.0,
        open_a0,        # 215.5 deg (SW stair left pier)
    ]

    # Crisp 6-ring turned urn baluster profile (z = 0.16..0.93, 6-sided -> 60 tris each!)
    baluster_prof = [
        (0.075, 0.16),
        (0.048, 0.28),
        (0.084, 0.46),
        (0.066, 0.64),
        (0.045, 0.80),
        (0.075, 0.93),
    ]

    def bal_point(ang_deg, dr=-0.42):
        th = math.radians(ang_deg)
        r = plaza_perimeter_radius(th) + dr
        return Vector((r * math.cos(th), r * math.sin(th), 0.0)), th

    for p_deg in pier_angles_deg:
        p_xy, th = bal_point(p_deg, dr=-0.42)
        add_box(bm_stone, (p_xy.x, p_xy.y, 0.12), (0.64, 0.64, 0.24), rot_z=th, bevel_w=0.02)
        add_box(bm_stone, (p_xy.x, p_xy.y, 0.68), (0.52, 0.52, 0.92), rot_z=th, bevel_w=0.02)
        add_box(bm_dark,  (p_xy.x, p_xy.y, 1.19), (0.64, 0.64, 0.11), rot_z=th, bevel_w=0.02)
        add_cylinder(bm_bronze, (p_xy.x, p_xy.y, 1.30), 0.13, 0.09, 0.11, segments=8)
        bmesh.ops.create_icosphere(
            bm_globe, subdivisions=2, radius=0.17,
            matrix=Matrix.Translation((p_xy.x, p_xy.y, 1.49)),
        )

    for idx in range(len(pier_angles_deg) - 1):
        a0 = pier_angles_deg[idx]
        a1 = pier_angles_deg[idx + 1]
        span = (a1 - a0) % 360.0
        n_sub = max(3, int(round(span / 5.0)))
        pts = [bal_point((a0 + span * s / n_sub) % 360.0, dr=-0.42) for s in range(n_sub + 1)]

        base_rings = []
        top_rings = []
        for pt, th_c in pts:
            rad_v = Vector((math.cos(th_c), math.sin(th_c), 0.0))
            base_rings.append([
                pt - rad_v * 0.16 + Vector((0, 0, 0.00)),
                pt + rad_v * 0.16 + Vector((0, 0, 0.00)),
                pt + rad_v * 0.14 + Vector((0, 0, 0.16)),
                pt - rad_v * 0.14 + Vector((0, 0, 0.16)),
            ])
            top_rings.append([
                pt - rad_v * 0.17 + Vector((0, 0, 0.93)),
                pt + rad_v * 0.17 + Vector((0, 0, 0.93)),
                pt + rad_v * 0.14 + Vector((0, 0, 1.05)),
                pt - rad_v * 0.14 + Vector((0, 0, 1.05)),
            ])
        add_loft(bm_stone, base_rings, cap_start=True, cap_end=True, closed_loop=True)
        add_loft(bm_stone, top_rings, cap_start=True, cap_end=True, closed_loop=True)

        arc_len = sum((pts[s + 1][0] - pts[s][0]).length for s in range(n_sub))
        n_bal = max(2, int(round((arc_len - 0.70) / 0.78)))
        for b_i in range(n_bal):
            frac = (b_i + 1.0) / (n_bal + 1.0)
            a_b = (a0 + span * frac) % 360.0
            pb, th_b = bal_point(a_b, dr=-0.42)
            add_lathe(bm_stone, (pb.x, pb.y, 0.0), baluster_prof, segments=6, rot_z=th_b)

    finish_mesh(bm_stone, "LHS_Balustrade_Granite", mats["granite_light"], parent=root, uv_mode="box", uv_scale=0.35, smooth=False)
    finish_mesh(bm_dark, "LHS_Balustrade_PierCaps", mats["granite_dark"], parent=root, uv_mode="box", uv_scale=0.4, smooth=False)
    finish_mesh(bm_bronze, "LHS_Balustrade_LanternCollars", mats["bronze_sculpture"], parent=root, uv_mode="box", uv_scale=1.0, smooth=True)
    finish_mesh(bm_globe, "LHS_Balustrade_LanternGlobes", mats["lantern_globe"], parent=root, uv_mode="box", uv_scale=1.0, smooth=True)


# ============================================================================
# 7. Three Brushed-Steel Panoramic Coin-Operated Binoculars (North Overlook)
# ============================================================================

def build_panoramic_binoculars(root, mats):
    bm_steel = bmesh.new()
    bm_dark = bmesh.new()

    # 3 viewpoints along the North panoramic overlook bay facing +Y (Dasha River & University Town)
    placements = [
        (-5.2, 23.45, math.radians(-10.0)),
        ( 0.0, 24.00, 0.0),
        ( 5.2, 23.45, math.radians(10.0)),
    ]

    for bx, by, yaw in placements:
        rot_m = Matrix.Rotation(yaw, 4, "Z")
        step_off = rot_m @ Vector((0.0, -0.48, 0.0))
        add_cylinder(bm_dark, (bx + step_off.x, by + step_off.y, 0.09), 0.36, 0.34, 0.18, segments=12)

        add_cylinder(bm_steel, (bx, by, 0.04), 0.28, 0.23, 0.08, segments=12)
        add_cylinder(bm_steel, (bx, by, 0.23), 0.15, 0.10, 0.32, segments=10)
        add_cylinder(bm_steel, (bx, by, 0.84), 0.082, 0.068, 0.94, segments=10)
        add_cylinder(bm_dark,  (bx, by, 1.35), 0.092, 0.092, 0.11, segments=10)
        add_box(bm_steel, (bx, by, 1.47), (0.22, 0.09, 0.15), rot_z=yaw, bevel_w=0.01)

        tilt = math.radians(-6.0)
        head_euler = (math.pi * 0.5 + tilt, 0.0, yaw)
        head_rot = Euler((tilt, 0.0, yaw), "XYZ").to_matrix().to_4x4()
        head_c = Vector((bx, by, 1.56))

        add_box(bm_steel, head_c, (0.29, 0.42, 0.15), rot_euler=(tilt, 0.0, yaw), bevel_w=0.02)
        for side in (-0.082, 0.082):
            obj_p = head_c + (head_rot @ Vector((side, 0.28, 0.0)))
            add_cylinder(bm_steel, obj_p, 0.052, 0.064, 0.20, segments=10, rot_euler=head_euler)
            lens_p = head_c + (head_rot @ Vector((side, 0.37, 0.0)))
            add_cylinder(bm_dark, lens_p, 0.048, 0.048, 0.03, segments=10, rot_euler=head_euler)
            eye_p = head_c + (head_rot @ Vector((side, -0.24, 0.0)))
            add_cylinder(bm_dark, eye_p, 0.028, 0.038, 0.09, segments=10, rot_euler=head_euler)
        coin_p = head_c + (head_rot @ Vector((0.17, -0.02, -0.04)))
        add_box(bm_dark, coin_p, (0.08, 0.15, 0.13), rot_euler=(tilt, 0.0, yaw), bevel_w=0.008)

    finish_mesh(bm_steel, "LHS_Binoculars_Steel", mats["brushed_steel"], parent=root, uv_mode="box", uv_scale=1.0, smooth=True)
    finish_mesh(bm_dark, "LHS_Binoculars_Details", mats["dark_metal"], parent=root, uv_mode="box", uv_scale=1.0, smooth=True)


# ============================================================================
# 8. Monumental 3-Tier Marble/Granite Pedestal (3.6 m tall) &
#    4.5 m Tall Dynamic Abstract Modern Bronze Sculpture
# ============================================================================

def build_monument_pedestal(root, mats):
    bm_marble = bmesh.new()
    bm_dark = bmesh.new()
    bm_plaque_face = bmesh.new()
    bm_plaque_frame = bmesh.new()

    cx, cy = DAIS_CENTER.x, DAIS_CENTER.y
    z0 = DAIS_HEIGHT  # 0.45 m

    def add_chamfered_tier(bm_t, z_bot, z_top, rx_b, ry_b, rx_t, ry_t, cham=0.35):
        def oct_ring(rx, ry, z, ch):
            return [
                Vector((cx + rx - ch, cy - ry, z)),
                Vector((cx + rx, cy - ry + ch, z)),
                Vector((cx + rx, cy + ry - ch, z)),
                Vector((cx + rx - ch, cy + ry, z)),
                Vector((cx - rx + ch, cy + ry, z)),
                Vector((cx - rx, cy + ry - ch, z)),
                Vector((cx - rx, cy - ry + ch, z)),
                Vector((cx - rx + ch, cy - ry, z)),
            ]
        r0 = oct_ring(rx_b, ry_b, z_bot, cham)
        r1 = oct_ring(rx_t, ry_t, z_top, cham * (rx_t / max(rx_b, 1e-4)))
        add_loft(bm_t, [r0, r1], cap_start=True, cap_end=True, closed_loop=True)

    # Tier 1: Monumental Stepped Base Plinth (z = 0.45 .. 1.25 m)
    add_chamfered_tier(bm_dark,   z0,        z0 + 0.24, 3.55, 2.95, 3.50, 2.90, cham=0.46)
    add_chamfered_tier(bm_marble, z0 + 0.24, z0 + 0.64, 3.18, 2.62, 3.05, 2.52, cham=0.42)
    add_chamfered_tier(bm_dark,   z0 + 0.64, z0 + 0.80, 3.00, 2.46, 2.62, 2.12, cham=0.36)

    # Tier 2: Tapered Inscribed Monument Shaft (z = 1.25 .. 3.35 m)
    add_chamfered_tier(bm_marble, z0 + 0.80, z0 + 1.50, 2.50, 1.96, 2.40, 1.88, cham=0.30)
    add_chamfered_tier(bm_dark,   z0 + 1.50, z0 + 1.57, 2.35, 1.84, 2.35, 1.84, cham=0.28)
    add_chamfered_tier(bm_marble, z0 + 1.57, z0 + 2.85, 2.40, 1.88, 2.20, 1.72, cham=0.26)
    add_chamfered_tier(bm_dark,   z0 + 2.85, z0 + 2.92, 2.15, 1.68, 2.15, 1.68, cham=0.24)

    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            add_box(bm_marble, (cx + sx * 2.02, cy + sy * 1.56, z0 + 1.86), (0.36, 0.36, 2.04), rot_z=math.radians(45.0), bevel_w=0.025)

    # Tier 3: Crowning Cornice & Polished Dark-Granite Sub-Plinth (z = 3.35 .. 4.05 m)
    add_chamfered_tier(bm_marble, z0 + 2.92, z0 + 3.22, 2.28, 1.80, 2.58, 2.05, cham=0.32)
    add_chamfered_tier(bm_marble, z0 + 3.22, z0 + 3.36, 2.58, 2.05, 2.48, 1.96, cham=0.30)
    add_chamfered_tier(bm_dark,   z0 + 3.36, z0 + 3.60, 1.82, 1.54, 1.74, 1.48, cham=0.22)

    # Commemorative Bronze Plaque Relief Frame on Front (+Y North) & Rear (-Y South) Faces
    def add_plaque(face_sign, pw, ph, pz):
        py = cy + face_sign * 1.83
        add_box(bm_plaque_frame, (cx, py + face_sign * 0.03, pz), (pw + 0.20, 0.09, ph + 0.20), bevel_w=0.02)
        fy = py + face_sign * 0.085
        hw, hh = pw * 0.5, ph * 0.5
        if face_sign > 0:
            v0 = bm_plaque_face.verts.new((cx + hw, fy, pz - hh))
            v1 = bm_plaque_face.verts.new((cx - hw, fy, pz - hh))
            v2 = bm_plaque_face.verts.new((cx - hw, fy, pz + hh))
            v3 = bm_plaque_face.verts.new((cx + hw, fy, pz + hh))
        else:
            v0 = bm_plaque_face.verts.new((cx - hw, fy, pz - hh))
            v1 = bm_plaque_face.verts.new((cx + hw, fy, pz - hh))
            v2 = bm_plaque_face.verts.new((cx + hw, fy, pz + hh))
            v3 = bm_plaque_face.verts.new((cx - hw, fy, pz + hh))
        f = bm_plaque_face.faces.new((v0, v1, v2, v3))
        uv_layer = bm_plaque_face.loops.layers.uv.verify()
        for lp, uv in zip(f.loops, [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]):
            lp[uv_layer].uv = uv

    add_plaque(+1.0, 2.65, 1.12, z0 + 2.22)
    add_plaque(-1.0, 1.85, 0.80, z0 + 2.22)

    finish_mesh(bm_marble, "LHS_Monument_Pedestal_Marble", mats["marble_plinth"], parent=root, uv_mode="box", uv_scale=0.28, smooth=False)
    finish_mesh(bm_dark, "LHS_Monument_Pedestal_Trim", mats["granite_dark"], parent=root, uv_mode="box", uv_scale=0.35, smooth=False)
    finish_mesh(bm_plaque_frame, "LHS_Monument_Plaque_Frame", mats["bronze_sculpture"], parent=root, uv_mode="box", uv_scale=0.6, smooth=False)
    finish_mesh(bm_plaque_face, "LHS_Monument_Plaque_Relief", mats["bronze_plaque"], parent=root, uv_mode="none", smooth=False)


def build_abstract_bronze_sculpture(root, mats):
    """
    Iconic 4.5 m tall dynamic abstract modern bronze sculpture striding boldly North (+Y),
    mounted on top of the 3-tier pedestal at z = 4.05 m -> crown at z = 8.55 m!
    Sculpted with bold striding legs, heroic forward-leaning torso, dynamic gesturing arms,
    and sweeping wind-blown bronze overcoat drapery wings catching golden highlights.
    """
    bm = bmesh.new()
    cx, cy = DAIS_CENTER.x, DAIS_CENTER.y
    z_base = DAIS_HEIGHT + 3.60  # 4.05 m

    def pt(x, y, z):
        return Vector((cx + x, cy + y, z_base + z))

    def loft_tube(spine_pts_rx_ry, segs=14, cap_start=True, cap_end=True):
        rings = []
        n_sp = len(spine_pts_rx_ry)
        for k, (c, rx, ry) in enumerate(spine_pts_rx_ry):
            if k == 0:
                tang = (spine_pts_rx_ry[1][0] - c).normalized()
            elif k == n_sp - 1:
                tang = (c - spine_pts_rx_ry[k - 1][0]).normalized()
            else:
                tang = (spine_pts_rx_ry[k + 1][0] - spine_pts_rx_ry[k - 1][0]).normalized()

            ref_x = Vector((1.0, 0.0, 0.0))
            if abs(tang.dot(ref_x)) > 0.92:
                ref_x = Vector((0.0, 1.0, 0.0))
            by_vec = tang.cross(ref_x).normalized()
            bx_vec = by_vec.cross(tang).normalized()
            if bx_vec.x < 0.0:
                bx_vec = -bx_vec
                by_vec = -by_vec

            ring = []
            for i in range(segs):
                th = 2.0 * math.pi * i / segs
                mod = 1.0 + 0.045 * math.cos(th * 4.0)
                ring.append(c + bx_vec * (rx * mod * math.cos(th)) + by_vec * (ry * mod * math.sin(th)))
            rings.append(ring)
        add_loft(bm, rings, cap_start=cap_start, cap_end=cap_end, closed_loop=True)

    # 1. Integral sculpted bronze stepped base slab (z = 0.0 .. 0.25 m)
    base_rings = []
    for z_l, sc in ((0.0, 1.0), (0.15, 0.94), (0.25, 0.80)):
        ring = []
        for i in range(18):
            th = 2.0 * math.pi * i / 18.0
            rx = (1.30 + 0.09 * math.sin(th * 3.0)) * sc
            ry = (1.16 + 0.07 * math.cos(th * 2.0)) * sc
            ring.append(pt(rx * math.cos(th), ry * math.sin(th), z_l))
        base_rings.append(ring)
    add_loft(bm, base_rings, cap_start=True, cap_end=True, closed_loop=True)

    # 2. Powerful Striding Legs (Left leg striding boldly forward +Y, Right leg driving off -Y)
    left_leg = [
        (pt(-0.27,  0.66, 0.18), 0.19, 0.32),
        (pt(-0.28,  0.56, 0.45), 0.16, 0.18),
        (pt(-0.27,  0.40, 1.08), 0.19, 0.22),
        (pt(-0.25,  0.22, 1.68), 0.23, 0.26),
        (pt(-0.19,  0.05, 2.10), 0.26, 0.28),
    ]
    loft_tube(left_leg, segs=12)

    right_leg = [
        (pt( 0.27, -0.62, 0.18), 0.19, 0.32),
        (pt( 0.28, -0.52, 0.46), 0.16, 0.18),
        (pt( 0.27, -0.32, 1.10), 0.19, 0.22),
        (pt( 0.25, -0.12, 1.68), 0.23, 0.25),
        (pt( 0.19,  0.03, 2.10), 0.26, 0.28),
    ]
    loft_tube(right_leg, segs=12)

    # 3. Heroic Forward-Leaning Torso & Broad Sculpted Shoulders (z = 1.92 .. 3.74 m)
    torso = [
        (pt(0.0,  0.04, 1.92), 0.50, 0.33),
        (pt(0.0,  0.10, 2.38), 0.48, 0.33),
        (pt(0.0,  0.18, 2.86), 0.59, 0.38),
        (pt(0.0,  0.25, 3.34), 0.72, 0.38),
        (pt(0.0,  0.27, 3.58), 0.48, 0.30),
        (pt(0.0,  0.28, 3.74), 0.22, 0.22),
    ]
    loft_tube(torso, segs=16)

    # Sculpted bold overcoat lapels framing open chest
    for sx in (-1.0, 1.0):
        lapel = [
            (pt(sx * 0.18, 0.42, 2.26), 0.09, 0.12),
            (pt(sx * 0.30, 0.50, 2.82), 0.12, 0.13),
            (pt(sx * 0.38, 0.48, 3.34), 0.13, 0.12),
            (pt(sx * 0.26, 0.30, 3.66), 0.11, 0.13),
        ]
        loft_tube(lapel, segs=8)

    # 4. Dynamic Gesturing Arms (clear daylight gap for unmistakable heroic stride silhouette!)
    left_arm = [
        (pt(-0.66,  0.24, 3.30), 0.21, 0.21),
        (pt(-0.84,  0.34, 2.86), 0.18, 0.18),
        (pt(-0.92,  0.56, 2.44), 0.15, 0.16),
        (pt(-0.84,  0.84, 2.12), 0.12, 0.13),
        (pt(-0.76,  1.02, 2.00), 0.10, 0.14),
    ]
    loft_tube(left_arm, segs=10)

    right_arm = [
        (pt( 0.66,  0.22, 3.30), 0.21, 0.21),
        (pt( 0.84,  0.00, 2.84), 0.18, 0.18),
        (pt( 0.92, -0.26, 2.40), 0.15, 0.16),
        (pt( 0.86, -0.48, 2.04), 0.12, 0.13),
        (pt( 0.80, -0.60, 1.90), 0.10, 0.14),
    ]
    loft_tube(right_arm, segs=10)

    # 5. Dignified Faceted-Smooth Modern Bronze Head (z = 3.68 .. 4.50 m -> exact 4.50 m height)
    head = [
        (pt(0.0, 0.26, 3.66), 0.15, 0.16),     # Neck
        (pt(0.0, 0.34, 3.84), 0.18, 0.24),     # Sculpted chin / jawline angled forward (+Y)
        (pt(0.0, 0.36, 4.02), 0.22, 0.27),     # Mid-face / cheek planes
        (pt(0.0, 0.35, 4.22), 0.23, 0.28),     # Brow / forehead
        (pt(0.0, 0.24, 4.40), 0.21, 0.26),     # Swept-back sculptural crown
        (pt(0.0, 0.18, 4.50), 0.10, 0.14),     # Apex at exact +4.50 m
    ]
    loft_tube(head, segs=14)

    # 6. Sweeping Wind-Blown Overcoat Drapery Shells (Bold Iconic Mountain-Breeze Silhouette!)
    def build_coat_panel(x_sign, z_levels, u_samples=11):
        thick = 0.085
        outer_grid = []
        inner_grid = []
        n_z = len(z_levels)
        for kz, z_val in enumerate(z_levels):
            t_down = kz / float(max(1, n_z - 1))
            back_sweep = -0.22 - 1.32 * (t_down ** 1.30)
            flare_w = 0.50 + 0.68 * (t_down ** 1.15)
            o_row = []
            i_row = []
            for iu in range(u_samples):
                u = iu / float(u_samples - 1)
                if x_sign == 0:
                    ang = -math.pi * 0.5 + (u - 0.5) * math.radians(114.0)
                    r_x = flare_w * 0.96
                    r_y = 0.32 + 1.12 * (t_down ** 1.25)
                    ripple = 0.10 * math.sin(u * math.pi * 3.0 + t_down * 1.5) * t_down
                    px = r_x * math.cos(ang)
                    py = 0.05 + r_y * math.sin(ang) + back_sweep * 0.35 + ripple
                    nx, ny = math.cos(ang), math.sin(ang)
                else:
                    ang_front = math.radians(26.0) if x_sign > 0 else math.radians(154.0)
                    ang_back = math.radians(-72.0) if x_sign > 0 else math.radians(252.0)
                    ang = ang_front + (ang_back - ang_front) * u
                    r_x = 0.54 + 0.58 * (t_down ** 1.18) + 0.18 * u * t_down
                    r_y = 0.38 + 1.16 * (t_down ** 1.28) * (0.35 + 0.65 * u)
                    fold = 0.11 * math.sin(u * math.pi * 2.6 - t_down * 1.2) * t_down
                    px = r_x * math.cos(ang) + x_sign * (0.08 * t_down + fold * 0.65)
                    py = 0.16 + r_y * math.sin(ang) + back_sweep * (0.28 + 0.48 * u) + fold * 0.55
                    nx, ny = math.cos(ang), math.sin(ang)

                p_out = pt(px, py, z_val)
                n_vec = Vector((nx, ny, 0.0)).normalized()
                p_in = p_out - n_vec * (thick * (1.0 - 0.32 * t_down))
                o_row.append(bm.verts.new(p_out))
                i_row.append(bm.verts.new(p_in))
            outer_grid.append(o_row)
            inner_grid.append(i_row)

        for kz in range(n_z - 1):
            for iu in range(u_samples - 1):
                bm.faces.new((outer_grid[kz][iu], outer_grid[kz][iu + 1], outer_grid[kz + 1][iu + 1], outer_grid[kz + 1][iu]))
                bm.faces.new((inner_grid[kz][iu + 1], inner_grid[kz][iu], inner_grid[kz + 1][iu], inner_grid[kz + 1][iu + 1]))
        for iu in range(u_samples - 1):
            bm.faces.new((outer_grid[0][iu + 1], outer_grid[0][iu], inner_grid[0][iu], inner_grid[0][iu + 1]))
            bm.faces.new((outer_grid[-1][iu], outer_grid[-1][iu + 1], inner_grid[-1][iu + 1], inner_grid[-1][iu]))
        for kz in range(n_z - 1):
            bm.faces.new((outer_grid[kz][0], outer_grid[kz + 1][0], inner_grid[kz + 1][0], inner_grid[kz][0]))
            bm.faces.new((outer_grid[kz + 1][-1], outer_grid[kz][-1], inner_grid[kz][-1], inner_grid[kz + 1][-1]))

    z_coat = [3.38, 2.98, 2.54, 2.06, 1.56, 1.08, 0.70]
    build_coat_panel(-1, z_coat, u_samples=10)
    build_coat_panel(+1, z_coat, u_samples=10)
    build_coat_panel(0,  [3.44, 2.98, 2.48, 1.94, 1.40, 0.94, 0.62], u_samples=11)

    finish_mesh(bm, "LHS_Monument_Bronze_Sculpture", mats["bronze_sculpture"], parent=root, uv_mode="box", uv_scale=0.55, smooth=True)


# ============================================================================
# 9. Plaza Amenities: 8 Curved Granite Benches, 2 Flagpoles w/ Pennants,
#    8 Landscape Bollards, and 4 Sculpted Granite Planter Beds w/ Greenery
# ============================================================================

def build_curved_benches(root, mats):
    bm_granite = bmesh.new()
    bm_teak = bmesh.new()

    bench_angles_deg = [18.0, 44.0, 136.0, 162.0, 192.0, 258.0, 294.0, 336.0]
    r_mid = 19.35
    span_rad = math.radians(10.5)

    for b_deg in bench_angles_deg:
        a_c = math.radians(b_deg)
        a0 = a_c - span_rad * 0.5
        a1 = a_c + span_rad * 0.5

        for frac in (0.14, 0.50, 0.86):
            th = a0 + (a1 - a0) * frac
            lx, ly = r_mid * math.cos(th), r_mid * math.sin(th)
            add_box(bm_granite, (lx, ly, 0.21), (0.50, 0.24, 0.42), rot_z=th, bevel_w=0.02)
            add_box(bm_granite, (lx, ly, 0.04), (0.60, 0.34, 0.08), rot_z=th)

        add_curved_arc_extrusion(bm_granite, r_mid - 0.30, r_mid + 0.30, 0.41, 0.51, a0, a1, segs=4)
        for end_a in (a0 + 0.008, a1 - 0.008):
            add_curved_arc_extrusion(bm_granite, r_mid - 0.28, r_mid + 0.28, 0.51, 0.68, end_a - 0.008, end_a + 0.008, segs=1)

        for r_off in (-0.17, -0.04, 0.09):
            add_curved_arc_extrusion(bm_teak, r_mid + r_off - 0.045, r_mid + r_off + 0.045, 0.51, 0.545, a0 + 0.018, a1 - 0.018, segs=4)
        add_curved_arc_extrusion(bm_teak, r_mid + 0.22, r_mid + 0.28, 0.64, 0.75, a0 + 0.018, a1 - 0.018, segs=4)
        add_curved_arc_extrusion(bm_teak, r_mid + 0.24, r_mid + 0.30, 0.78, 0.89, a0 + 0.018, a1 - 0.018, segs=4)

    finish_mesh(bm_granite, "LHS_Benches_Granite", mats["granite_light"], parent=root, uv_mode="box", uv_scale=0.35, smooth=False)
    finish_mesh(bm_teak, "LHS_Benches_Teak", mats["teak_wood"], parent=root, uv_mode="box", uv_scale=0.6, smooth=False)


def build_flagpoles(root, mats):
    bm_stone = bmesh.new()
    bm_steel = bmesh.new()
    bm_gold = bmesh.new()
    bm_crimson = bmesh.new()
    bm_blue = bmesh.new()

    poles = [
        (-11.2, -1.5, bm_crimson, math.radians(22.0)),
        ( 11.2, -1.5, bm_blue,    math.radians(16.0)),
    ]

    for px, py, bm_flag, wind_yaw in poles:
        add_cylinder(bm_stone, (px, py, 0.14), 0.72, 0.68, 0.28, segments=8)
        add_cylinder(bm_stone, (px, py, 0.46), 0.52, 0.44, 0.36, segments=8)
        add_cylinder(bm_steel, (px, py, 0.72), 0.14, 0.11, 0.18, segments=10)
        add_cylinder(bm_steel, (px, py, 6.10), 0.095, 0.042, 10.80, segments=10)
        add_cylinder(bm_gold,  (px, py, 11.46), 0.06, 0.06, 0.08, segments=8)
        bmesh.ops.create_icosphere(bm_gold, subdivisions=2, radius=0.14, matrix=Matrix.Translation((px, py, 11.64)))

        nu, nv = 12, 5
        flag_len = 3.30
        flag_h_base = 1.72
        z_top = 11.28
        w_dir = Vector((math.cos(wind_yaw), math.sin(wind_yaw), 0.0))
        n_dir = Vector((-math.sin(wind_yaw), math.cos(wind_yaw), 0.0))

        grid = []
        for iv in range(nv):
            v = iv / float(nv - 1)
            row = []
            for iu in range(nu):
                u = iu / float(nu - 1)
                taper = 1.0 - 0.42 * (u ** 1.15)
                local_z = z_top - (1.0 - v) * flag_h_base * taper - 0.18 * (u ** 1.4)
                wave = 0.22 * math.sin(u * math.pi * 2.6 + v * 0.9) * (u ** 0.75)
                pos = Vector((px, py, local_z)) + w_dir * (0.06 + u * flag_len) + n_dir * wave
                row.append(bm_flag.verts.new(pos))
            grid.append(row)

        for iv in range(nv - 1):
            for iu in range(nu - 1):
                bm_flag.faces.new((grid[iv][iu], grid[iv][iu + 1], grid[iv + 1][iu + 1], grid[iv + 1][iu]))

    finish_mesh(bm_stone, "LHS_Flagpoles_Bases", mats["granite_dark"], parent=root, uv_mode="box", uv_scale=0.4, smooth=False)
    finish_mesh(bm_steel, "LHS_Flagpoles_Masts", mats["brushed_steel"], parent=root, uv_mode="box", uv_scale=0.5, smooth=True)
    finish_mesh(bm_gold, "LHS_Flagpoles_Finials", mats["gold_accent"], parent=root, uv_mode="box", uv_scale=1.0, smooth=True)
    finish_mesh(bm_crimson, "LHS_Flag_Crimson", mats["flag_crimson"], parent=root, uv_mode="box", uv_scale=0.5, smooth=True)
    finish_mesh(bm_blue, "LHS_Flag_Blue", mats["flag_blue"], parent=root, uv_mode="box", uv_scale=0.5, smooth=True)


def build_landscape_bollards(root, mats):
    bm_stone = bmesh.new()
    bm_dark = bmesh.new()
    bm_glow = bmesh.new()

    bollard_pts = [
        (-6.2,  4.8), ( 6.2,  4.8),
        (-9.8,  1.2), ( 9.8,  1.2),
        (-13.8, -10.8), (-10.8, -13.8),
        (-7.8,  17.5), ( 7.8,  17.5),
    ]

    for bx, by in bollard_pts:
        add_cylinder(bm_stone, (bx, by, 0.08), 0.21, 0.19, 0.16, segments=8)
        add_cylinder(bm_stone, (bx, by, 0.36), 0.16, 0.15, 0.42, segments=8)
        add_cylinder(bm_glow,  (bx, by, 0.63), 0.125, 0.125, 0.13, segments=8)
        add_cylinder(bm_dark,  (bx, by, 0.74), 0.17, 0.15, 0.09, segments=8)
        add_cylinder(bm_stone, (bx, by, 0.81), 0.15, 0.06, 0.06, segments=8)

    finish_mesh(bm_stone, "LHS_Bollards_Stone", mats["granite_light"], parent=root, uv_mode="box", uv_scale=0.6, smooth=False)
    finish_mesh(bm_dark, "LHS_Bollards_Caps", mats["granite_dark"], parent=root, uv_mode="box", uv_scale=0.8, smooth=False)
    finish_mesh(bm_glow, "LHS_Bollards_Glow", mats["lantern_globe"], parent=root, uv_mode="box", uv_scale=1.0, smooth=True)


def build_planter_beds(root, mats):
    bm_stone = bmesh.new()
    bm_soil = bmesh.new()
    bm_foliage = bmesh.new()
    bm_blossom = bmesh.new()

    rng = random.Random(1062026)

    planter_angles_deg = [31.0, 149.0, 276.0, 315.0]
    r_in = 17.80
    r_out = 21.10
    span_rad = math.radians(14.5)
    wall_h = 0.58
    wall_t = 0.30

    for idx_p, p_deg in enumerate(planter_angles_deg):
        a_c = math.radians(p_deg)
        a0 = a_c - span_rad * 0.5
        a1 = a_c + span_rad * 0.5

        add_curved_arc_extrusion(bm_stone, r_out - wall_t, r_out, 0.0, wall_h, a0, a1, segs=6)
        add_curved_arc_extrusion(bm_stone, r_out - wall_t - 0.05, r_out + 0.05, wall_h, wall_h + 0.09, a0 - 0.004, a1 + 0.004, segs=6)
        add_curved_arc_extrusion(bm_stone, r_in, r_in + wall_t, 0.0, wall_h, a0, a1, segs=6)
        add_curved_arc_extrusion(bm_stone, r_in - 0.05, r_in + wall_t + 0.05, wall_h, wall_h + 0.09, a0 - 0.004, a1 + 0.004, segs=6)

        for end_a, sgn in ((a0, 1.0), (a1, -1.0)):
            ea0, ea1 = (end_a, end_a + sgn * 0.016) if sgn > 0 else (end_a + sgn * 0.016, end_a)
            add_curved_arc_extrusion(bm_stone, r_in + wall_t * 0.5, r_out - wall_t * 0.5, 0.0, wall_h + 0.08, ea0, ea1, segs=1)

        add_curved_arc_extrusion(bm_soil, r_in + wall_t - 0.02, r_out - wall_t + 0.02, 0.40, 0.54, a0 + 0.012, a1 - 0.012, segs=5)

        # Lush organic sculpted shrub mounds
        shrub_specs = [
            (0.20, 0.48, 0.78, 0.68),
            (0.40, 0.54, 0.94, 0.84),
            (0.60, 0.46, 0.90, 0.80),
            (0.80, 0.50, 0.76, 0.66),
            (0.32, 0.28, 0.58, 0.50),
            (0.68, 0.28, 0.58, 0.50),
            (0.50, 0.74, 0.66, 0.56),
        ]
        for u_f, r_f, rx_s, rz_s in shrub_specs:
            th = a0 + 0.025 + (a1 - a0 - 0.050) * u_f
            rr = (r_in + wall_t + 0.35) + (r_out - r_in - 2.0 * wall_t - 0.70) * r_f
            sx, sy = rr * math.cos(th), rr * math.sin(th)
            sz = 0.54 + rz_s * 0.42
            ret = bmesh.ops.create_icosphere(bm_foliage, subdivisions=2, radius=1.0)
            for v in ret["verts"]:
                p = v.co
                bump = 1.0 + 0.24 * math.sin(p.x * 4.5 + idx_p) * math.cos(p.y * 4.2 - u_f * 9.0) + 0.16 * math.sin(p.z * 5.0)
                v.co = Vector((
                    sx + p.x * rx_s * bump,
                    sy + p.y * rx_s * bump,
                    max(0.50, sz + p.z * rz_s * bump),
                ))

        # Arching tropical cycad / palm-fan fronds rising from planter center
        c_r = 0.5 * (r_in + r_out)
        cx_p, cy_p = c_r * math.cos(a_c), c_r * math.sin(a_c)
        for k_frond in range(11):
            f_ang = 2.0 * math.pi * k_frond / 11.0 + idx_p * 0.4 + rng.uniform(-0.12, 0.12)
            f_len = rng.uniform(1.15, 1.60)
            f_h = rng.uniform(0.95, 1.48)
            f_w = rng.uniform(0.19, 0.27)
            d_xy = Vector((math.cos(f_ang), math.sin(f_ang), 0.0))
            side_xy = Vector((-math.sin(f_ang), math.cos(f_ang), 0.0))
            segs_f = 4
            prev_l = prev_r = None
            for s in range(segs_f + 1):
                t = s / float(segs_f)
                w_cur = f_w * math.sin(t * math.pi * 0.88 + 0.12) * (1.0 - 0.42 * t)
                arch_z = 0.58 + f_h * math.sin(t * math.pi * 0.68) - 0.18 * (t ** 2)
                c_pt = Vector((cx_p, cy_p, arch_z)) + d_xy * (0.12 + f_len * t)
                vl = bm_foliage.verts.new(c_pt - side_xy * w_cur)
                vr = bm_foliage.verts.new(c_pt + side_xy * w_cur)
                if prev_l is not None:
                    bm_foliage.faces.new((prev_l, prev_r, vr, vl))
                prev_l, prev_r = vl, vr

        # Shenzhen bougainvillea crimson-magenta floral accent clusters
        for b_i in range(8):
            u_b = rng.uniform(0.16, 0.84)
            r_b = rng.uniform(0.22, 0.76)
            th_b = a0 + 0.03 + (a1 - a0 - 0.06) * u_b
            rr_b = (r_in + wall_t + 0.35) + (r_out - r_in - 2.0 * wall_t - 0.70) * r_b
            bx, by = rr_b * math.cos(th_b), rr_b * math.sin(th_b)
            bz = rng.uniform(0.95, 1.38)
            bmesh.ops.create_icosphere(
                bm_blossom, subdivisions=1, radius=rng.uniform(0.16, 0.25),
                matrix=Matrix.Translation((bx, by, bz)) @ Matrix.Diagonal((1.2, 1.0, 0.75, 1.0)),
            )

    finish_mesh(bm_stone, "LHS_Planters_Granite", mats["granite_light"], parent=root, uv_mode="box", uv_scale=0.35, smooth=False)
    finish_mesh(bm_soil, "LHS_Planters_Soil", mats["planter_soil"], parent=root, uv_mode="box", uv_scale=0.5, smooth=False)
    finish_mesh(bm_foliage, "LHS_Planters_Foliage", mats["foliage"], parent=root, uv_mode="box", uv_scale=0.8, smooth=True)
    finish_mesh(bm_blossom, "LHS_Planters_Blossoms", mats["blossom_accent"], parent=root, uv_mode="box", uv_scale=1.0, smooth=True)


# ============================================================================
# 10. Clean GLB Export (export_yup=True) & Cycles OPTIX Sunlit Showcase Render
# ============================================================================

def export_glb(filepath):
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=filepath,
        export_format="GLB",
        export_yup=True,
        export_apply=True,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
        export_image_format="JPEG",
        export_jpeg_quality=85,
        export_cameras=False,
        export_lights=False,
    )
    sz_mb = os.path.getsize(filepath) / (1024.0 * 1024.0)
    print(f"[GLB] Exported {filepath} ({sz_mb:.2f} MB)")
    return sz_mb


def render_showcase(root, mats, render_path):
    os.makedirs(os.path.dirname(render_path), exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "GPU"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "OPTIX"
    prefs.get_devices()
    for d in prefs.devices:
        d.use = (d.type == "OPTIX")

    scene.cycles.samples = 96
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPTIX"
    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 4

    scene.render.resolution_x = 1600
    scene.render.resolution_y = 900
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"

    # AgX - Medium High Contrast with bright sunlit Shenzhen summit exposure
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = -2.45

    world = bpy.data.worlds.new("LHS_Showcase_World")
    scene.world = world
    nt = world.node_tree
    nt.nodes.clear()
    out_w = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    sky = nt.nodes.new("ShaderNodeTexSky")
    sky.sky_type = "MULTIPLE_SCATTERING"
    sky.sun_disc = True
    sky.sun_size = math.radians(0.65)
    sky.sun_intensity = 1.05
    sky.sun_elevation = math.radians(31.0)
    # Sun coming from North-East-East so the North-facing monument, plaque & radial plaza glow warmly!
    sky.sun_rotation = math.radians(218.0)
    sky.air_density = 1.15
    sky.ozone_density = 1.90
    bg.inputs["Strength"].default_value = 0.58
    nt.links.new(sky.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out_w.inputs["Surface"])

    # Showcase-ONLY sunlit Lianhuashan lush forested peak + distant Tanglang/Shenzhen green mountain horizon
    bm_mtn = bmesh.new()
    segs_m = 72
    ring_specs = [
        (22.0, -2.0),
        (25.4, -3.5),
        (38.0, -7.8),
        (78.0, -21.0),
        (165.0, -36.0),
        (320.0, -20.0),
        (540.0, +4.0),
        (820.0, +18.0),
        (1150.0, -10.0),
    ]
    m_rings = []
    for rad_m, z_m in ring_specs:
        ring = []
        for i in range(segs_m):
            th = 2.0 * math.pi * i / segs_m
            undul = 0.0
            if rad_m > 30.0:
                amp = min(1.0, (rad_m - 30.0) / 180.0)
                undul = (
                    math.sin(th * 5.0 + 0.6) * 14.0
                    + math.cos(th * 3.0 - 0.5) * 18.0
                    + math.sin(th * 11.0 + 1.2) * 6.5
                ) * amp
            ring.append(Vector((rad_m * math.cos(th), rad_m * math.sin(th), z_m + undul)))
        m_rings.append(ring)
    add_loft(bm_mtn, m_rings, cap_start=True, cap_end=False, closed_loop=True)

    # Rich procedural subtropical mountain forest shader (Showcase ONLY, never exported in GLB!)
    mat_mtn = bpy.data.materials.new("Showcase_Lianhuashan_Slope")
    nt_m = mat_mtn.node_tree
    nt_m.nodes.clear()
    out_m = nt_m.nodes.new("ShaderNodeOutputMaterial")
    bsdf_m = nt_m.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf_m.inputs["Roughness"].default_value = 0.90
    tc_m = nt_m.nodes.new("ShaderNodeTexCoord")
    n_macro = nt_m.nodes.new("ShaderNodeTexNoise")
    n_macro.inputs["Scale"].default_value = 0.025
    n_macro.inputs["Detail"].default_value = 6.0
    n_canopy = nt_m.nodes.new("ShaderNodeTexNoise")
    n_canopy.inputs["Scale"].default_value = 0.22
    n_canopy.inputs["Detail"].default_value = 8.0
    ramp_m = nt_m.nodes.new("ShaderNodeValToRGB")
    ramp_m.color_ramp.elements[0].position = 0.25
    ramp_m.color_ramp.elements[0].color = (0.045, 0.125, 0.045, 1.0)
    ramp_m.color_ramp.elements[1].position = 0.78
    ramp_m.color_ramp.elements[1].color = (0.145, 0.255, 0.085, 1.0)
    bump_m = nt_m.nodes.new("ShaderNodeBump")
    bump_m.inputs["Strength"].default_value = 0.55
    bump_m.inputs["Distance"].default_value = 1.4
    nt_m.links.new(tc_m.outputs["Object"], n_macro.inputs["Vector"])
    nt_m.links.new(tc_m.outputs["Object"], n_canopy.inputs["Vector"])
    nt_m.links.new(n_macro.outputs["Fac"], ramp_m.inputs["Fac"])
    nt_m.links.new(ramp_m.outputs["Color"], bsdf_m.inputs["Base Color"])
    nt_m.links.new(n_canopy.outputs["Fac"], bump_m.inputs["Height"])
    nt_m.links.new(bump_m.outputs["Normal"], bsdf_m.inputs["Normal"])
    nt_m.links.new(bsdf_m.outputs["BSDF"], out_m.inputs["Surface"])
    finish_mesh(bm_mtn, "Showcase_Mountain_Peak", mat_mtn, uv_mode="box", uv_scale=0.03, smooth=True)

    # Architectural hero camera positioned NW-North outside the north overlook bay so ALL iconic elements shine:
    # - Foreground: North panoramic overlook bay with all 3 brushed-steel coin-operated binoculars!
    # - Midground: Radial granite plaza, lotus-compass medallion, benches, planters, bollards, 2 flagpoles
    # - Right flank: Grand SW entry staircase descending the mountainside with handrails & lantern piers
    # - Hero Center: Stepped ceremonial dais, 3-tier marble/granite pedestal, bronze plaque & 4.5m bronze sculpture!
    cam_data = bpy.data.cameras.new("LHS_Showcase_Cam")
    cam_data.lens = 26.5
    cam_data.clip_start = 0.2
    cam_data.clip_end = 1800.0
    cam_obj = bpy.data.objects.new("LHS_Showcase_Cam", cam_data)
    scene.collection.objects.link(cam_obj)

    cam_pos = Vector((-18.5, 36.8, 12.8))
    cam_target = Vector((0.2, 0.5, 3.0))
    cam_obj.location = cam_pos
    cam_obj.rotation_euler = (cam_target - cam_pos).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam_obj

    scene.render.filepath = render_path
    bpy.ops.render.render(write_still=True)
    print(f"[RENDER] Saved Cycles OPTIX hero showcase to {render_path}")


def parse_args(default_out):
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=default_out, help="Output GLB file path")
    parser.add_argument("--render", action="store_true", help="Render Cycles showcase image")
    return parser.parse_args(argv)


def main():
    args = parse_args(GLB_OUT)
    clear_scene()
    tex = generate_textures()
    mats = build_materials(tex)

    root = bpy.data.objects.new("LHS_Summit_Plaza", None)
    bpy.context.scene.collection.objects.link(root)

    build_plaza_deck_and_skirt(root, mats)
    build_grand_staircase(root, mats)
    build_balustrade(root, mats)
    build_panoramic_binoculars(root, mats)
    build_monument_pedestal(root, mats)
    build_abstract_bronze_sculpture(root, mats)
    build_curved_benches(root, mats)
    build_flagpoles(root, mats)
    build_landscape_bollards(root, mats)
    build_planter_beds(root, mats)

    total_tris = 0
    min_x = min_y = min_z = float("inf")
    max_x = max_y = max_z = float("-inf")
    for ch in root.children:
        if ch.type != "MESH":
            continue
        ch.data.calc_loop_triangles()
        tris = len(ch.data.loop_triangles)
        total_tris += tris
        for v in ch.data.vertices:
            if v.co.x < min_x: min_x = v.co.x
            if v.co.x > max_x: max_x = v.co.x
            if v.co.y < min_y: min_y = v.co.y
            if v.co.y > max_y: max_y = v.co.y
            if v.co.z < min_z: min_z = v.co.z
            if v.co.z > max_z: max_z = v.co.z
        print(f"  [MESH] {ch.name:34s}: {tris:6,d} tris")

    print(f"[ASSET] LHS_Summit_Plaza TOTAL: {len(root.children)} meshes, {total_tris:,} tris")
    print(f"[BOUNDS] X=[{min_x:.2f}, {max_x:.2f}] m, Y=[{min_y:.2f}, {max_y:.2f}] m, Z=[{min_z:.2f}, {max_z:.2f}] m")

    export_glb(args.out)

    if args.render:
        render_showcase(root, mats, RENDER_OUT)


if __name__ == "__main__":
    main()
