#!/usr/bin/env python3
"""Shared atlas generators, materials, geometry helpers, and GLB exporter for mountain/kitelawn."""

import math
import os
import random
import sys
import bpy
import bmesh
import numpy as np
from mathutils import Vector, Matrix, Euler


TASK_DIR = "/home/wudizhe001/Documents/GitHub/filter-theory-study/.agents/.tmp/task/2026-11-22_2026-11-28/2026-11-22_11-11_heavy-uav-urban-flight-sim"

def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for col in list(bpy.data.collections):
        bpy.data.collections.remove(col)


def make_image_from_rgba(name, rgba_float, colorspace="sRGB"):
    h, w, _ = rgba_float.shape
    img = bpy.data.images.new(name=name, width=w, height=h, alpha=True, float_buffer=False)
    if colorspace != "sRGB":
        img.colorspace_settings.name = colorspace
    rgba4 = np.ones((h, w, 4), dtype=np.float32)
    rgba4[:, :, :3] = np.clip(rgba_float[:, :, :3], 0.0, 1.0)
    img.pixels.foreach_set(rgba4.ravel())
    img.update()
    img.pack()
    return img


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


def generate_kite_atlas():
    """
    1024x1024 vibrant ripstop silk & nylon kite texture atlas (2x2 quadrants):
      Q0 (u: 0.0..0.5, v: 0.5..1.0): LHS_Kite_Diamond (crimson / gold / azure medallion)
      Q1 (u: 0.5..1.0, v: 0.5..1.0): LHS_Kite_Delta   (electric cyan / orange / crisp white)
      Q2 (u: 0.0..0.5, v: 0.0..0.5): LHS_Kite_Swallow (magenta / emerald / gold swallow art)
      Q3 (u: 0.5..1.0, v: 0.0..0.5): Bamboo spar, carbon spar, & 3 festive ribbon strips
    """
    S = 1024
    half = S // 2
    rgb = np.zeros((S, S, 3), dtype=np.float32)

    # Fine ripstop silk weave micro-grid (gives crisp realism up close & at showcase distance)
    yy_all, xx_all = np.mgrid[0:S, 0:S].astype(np.float32)
    rip_x = (np.abs((xx_all % 8.0) - 4.0) < 0.55).astype(np.float32)
    rip_y = (np.abs((yy_all % 8.0) - 4.0) < 0.55).astype(np.float32)
    ripstop = 1.0 - 0.055 * np.maximum(rip_x, rip_y)

    # --- Q0: Diamond Kite (top-left: rows half..S, cols 0..half) ---
    yy, xx = np.mgrid[0:half, 0:half].astype(np.float32)
    u = (xx / (half - 1)) * 2.0 - 1.0  # [-1, +1] left..right
    v = (yy / (half - 1)) * 2.0 - 1.0  # [-1, +1] tail..nose (v=0 is crossbar ~+0.22)
    vc = v - 0.14  # shift center to crossbar intersection

    crimson = np.array([0.78, 0.04, 0.08], dtype=np.float32)
    crimson_hi = np.array([0.88, 0.12, 0.10], dtype=np.float32)
    gold = np.array([0.92, 0.62, 0.03], dtype=np.float32)
    gold_deep = np.array([0.82, 0.44, 0.02], dtype=np.float32)
    azure = np.array([0.03, 0.36, 0.84], dtype=np.float32)
    azure_lt = np.array([0.10, 0.56, 0.94], dtype=np.float32)
    ivory = np.array([0.96, 0.92, 0.80], dtype=np.float32)
    navy_seam = np.array([0.10, 0.08, 0.14], dtype=np.float32)

    q0 = np.zeros((half, half, 3), dtype=np.float32)
    quad_mask = (u * vc >= 0.0)
    grad_r = np.clip(np.hypot(u, vc) * 0.65, 0.0, 1.0)[..., None]
    q0[quad_mask] = (crimson * (1.0 - grad_r) + crimson_hi * grad_r)[quad_mask]
    q0[~quad_mask] = (gold * (1.0 - grad_r) + gold_deep * grad_r)[~quad_mask]

    # Outer diamond scalloped gold-and-azure trim band
    d_manh = np.abs(u) + np.abs(vc) * 0.92
    outer_border = (d_manh > 0.78) & (d_manh < 0.90)
    q0[outer_border] = azure
    outer_pin = (np.abs(d_manh - 0.78) < 0.018) | (np.abs(d_manh - 0.90) < 0.018)
    q0[outer_pin] = ivory

    # Central azure medallion diamond with sunburst ring
    medallion = d_manh < 0.36
    r_med = np.hypot(u, vc)
    q0[medallion] = (azure_lt * (1.0 - np.clip(r_med / 0.36, 0, 1))[..., None]
                     + azure * np.clip(r_med / 0.36, 0, 1)[..., None])[medallion]
    med_border = (d_manh >= 0.33) & (d_manh <= 0.39)
    q0[med_border] = gold
    med_pin = (np.abs(d_manh - 0.33) < 0.014) | (np.abs(d_manh - 0.39) < 0.014)
    q0[med_pin] = ivory

    # Central golden peony / sunburst rosette
    ang = np.arctan2(vc, u)
    petal_r = 0.15 + 0.045 * np.cos(8.0 * ang)
    q0[r_med < petal_r] = gold
    q0[r_med < 0.065] = crimson_hi
    q0[(r_med >= 0.060) & (r_med < 0.080)] = ivory

    # Stitched cross-panel seam lines
    seam = (np.abs(u) < 0.012) | (np.abs(vc) < 0.012)
    q0[seam] = q0[seam] * 0.45 + navy_seam * 0.55

    rgb[half:S, 0:half, :] = q0 * ripstop[half:S, 0:half, None]

    # --- Q1: Delta Kite (top-right: rows half..S, cols half..S) ---
    # u in [-1, 1] wingtip..wingtip, v in [0, 1] trailing edge..nose
    u1 = (xx / (half - 1)) * 2.0 - 1.0
    v1 = yy / (half - 1)
    au1 = np.abs(u1)

    cyan = np.array([0.00, 0.58, 0.84], dtype=np.float32)
    cyan_deep = np.array([0.00, 0.34, 0.68], dtype=np.float32)
    orange = np.array([0.94, 0.24, 0.02], dtype=np.float32)
    orange_hi = np.array([0.98, 0.44, 0.04], dtype=np.float32)
    pure_w = np.array([0.94, 0.96, 0.98], dtype=np.float32)
    charcoal = np.array([0.10, 0.12, 0.17], dtype=np.float32)

    q1 = np.zeros((half, half, 3), dtype=np.float32)
    # Sleek swept V-chevron modern sports kite graphics
    chev = v1 + au1 * 0.78
    # Base electric cyan outer wings
    t_cy = np.clip(au1, 0.0, 1.0)[..., None]
    q1[:, :, :] = cyan * (1.0 - 0.35 * t_cy) + cyan_deep * (0.35 * t_cy)
    # Crisp white high-contrast racing chevron band
    w_band = (chev > 0.62) & (chev < 0.80)
    q1[w_band] = pure_w
    # Vivid sunset-orange aerodynamic inner chevron & center spear
    o_band = (chev >= 0.80) & (chev < 1.12)
    t_or = np.clip((chev - 0.80) / 0.32, 0.0, 1.0)[..., None]
    q1[o_band] = (orange * (1.0 - t_or) + orange_hi * t_or)[o_band]
    # Crisp white nose cone & dark carbon leading-edge reinforcement
    nose_cone = chev >= 1.12
    q1[nose_cone] = pure_w
    nose_tip = (v1 > 0.88) & (au1 < 0.14)
    q1[nose_tip] = charcoal
    # Trailing-edge orange speed accents
    trail_acc = (v1 < 0.18) & (au1 > 0.28) & (au1 < 0.74)
    q1[trail_acc] = orange
    # Dark ripstop stitched seam lines along chevrons & centerline
    seam1 = (
        (np.abs(chev - 0.62) < 0.011)
        | (np.abs(chev - 0.80) < 0.011)
        | (np.abs(chev - 1.12) < 0.011)
        | (au1 < 0.012)
    )
    q1[seam1] = charcoal

    rgb[half:S, half:S, :] = q1 * ripstop[half:S, half:S, None]

    # --- Q2: Swallow Kite (bottom-left: rows 0..half, cols 0..half) ---
    # u in [-1, 1] left..right wingtip, v in [-1, 1] forked tail..swallow head
    u2 = (xx / (half - 1)) * 2.0 - 1.0
    v2 = (yy / (half - 1)) * 2.0 - 1.0
    au2 = np.abs(u2)

    magenta = np.array([0.76, 0.03, 0.38], dtype=np.float32)
    magenta_lt = np.array([0.90, 0.14, 0.52], dtype=np.float32)
    emerald = np.array([0.02, 0.52, 0.30], dtype=np.float32)
    emerald_lt = np.array([0.08, 0.70, 0.40], dtype=np.float32)
    sw_gold = np.array([0.94, 0.66, 0.06], dtype=np.float32)
    deep_ink = np.array([0.08, 0.06, 0.16], dtype=np.float32)

    q2 = np.zeros((half, half, 3), dtype=np.float32)
    # Rich magenta upper wings fading softly toward wingtips
    t_mg = np.clip(au2, 0.0, 1.0)[..., None]
    q2[:, :, :] = magenta * (1.0 - 0.40 * t_mg) + magenta_lt * (0.40 * t_mg)

    # Sweeping emerald feather band along lower wing arc & forked tail
    wing_arc = v2 + 0.35 * (au2 ** 1.4) - 0.08
    em_zone = wing_arc < 0.08
    t_em = np.clip((0.08 - wing_arc) / 0.65, 0.0, 1.0)[..., None]
    q2[em_zone] = (emerald_lt * (1.0 - t_em) + emerald * t_em)[em_zone]

    # Gold scalloped feather trim separating magenta & emerald wings
    scallop = 0.08 + 0.05 * np.sin(au2 * 18.0)
    gold_trim = np.abs(wing_arc - scallop) < 0.045
    q2[gold_trim] = sw_gold
    ink_trim = (np.abs(wing_arc - scallop - 0.045) < 0.012) | (np.abs(wing_arc - scallop + 0.045) < 0.012)
    q2[ink_trim] = deep_ink

    # Ornate golden butterfly/swallow wing eye-spots on left & right wings
    d_spot = np.hypot((au2 - 0.56) * 1.15, (v2 - 0.24) * 1.35)
    q2[d_spot < 0.20] = sw_gold
    q2[d_spot < 0.135] = emerald_lt
    q2[d_spot < 0.075] = deep_ink
    q2[d_spot < 0.035] = ivory

    # Swallow chest collar & expressive head markings (near u=0, v > 0.32)
    d_chest = np.hypot(u2 * 2.2, (v2 - 0.18) * 1.6)
    q2[d_chest < 0.42] = ivory
    q2[d_chest < 0.32] = sw_gold
    q2[d_chest < 0.18] = magenta
    # Twin bold swallow eyes on head
    d_eye = np.hypot((au2 - 0.10) * 3.2, (v2 - 0.58) * 3.2)
    q2[d_eye < 0.24] = ivory
    q2[d_eye < 0.15] = deep_ink
    q2[d_eye < 0.06] = ivory

    # Subtle radial feather lines
    feather_line = (np.abs(np.sin(au2 * 28.0 + v2 * 4.0)) > 0.975) & (au2 > 0.22)
    q2[feather_line] = q2[feather_line] * 0.55 + sw_gold * 0.45

    rgb[0:half, 0:half, :] = q2 * ripstop[0:half, 0:half, None]

    # --- Q3: Spars & Festive Ribbons (bottom-right: rows 0..half, cols half..S) ---
    # 6 vertical strips in u_local in [0, 1]:
    #   [0.00..0.16]: Warm varnished bamboo spar with periodic bamboo nodes
    #   [0.16..0.32]: Matte carbon-fiber / graphite spar
    #   [0.32..0.52]: Diamond kite ribbon (vibrant crimson / gold / azure festive stripes)
    #   [0.52..0.72]: Delta kite streamer (electric cyan / crisp white / vivid orange stripes)
    #   [0.72..0.90]: Swallow kite ribbon (radiant magenta / emerald / gold stripes)
    #   [0.90..1.00]: Gold silk lashing & bridle cord
    u3 = xx / float(half)
    v3 = yy / float(half)
    q3 = np.zeros((half, half, 3), dtype=np.float32)

    bamboo_grain = fbm_2d(half, half, [16, 48], [0.6, 0.4], seed=701)
    # Strip 0: Bamboo
    m0 = u3 < 0.16
    node_ring = np.exp(-((v3 * 6.0 - np.round(v3 * 6.0)) / 0.045) ** 2)
    b_col = np.stack([
        0.78 + 0.10 * bamboo_grain - 0.22 * node_ring,
        0.60 + 0.08 * bamboo_grain - 0.18 * node_ring,
        0.28 + 0.05 * bamboo_grain - 0.12 * node_ring,
    ], axis=-1)
    q3[m0] = b_col[m0]

    # Strip 1: Carbon spar
    m1 = (u3 >= 0.16) & (u3 < 0.32)
    weave = 0.04 * np.sin((xx + yy) * 1.4)
    c_col = np.stack([0.15 + weave, 0.17 + weave, 0.21 + weave], axis=-1)
    q3[m1] = c_col[m1]

    # Strip 2: Diamond kite ribbon (3-color festive pattern along v3)
    m2 = (u3 >= 0.32) & (u3 < 0.52)
    band2 = np.floor((v3 * 9.0) % 3.0).astype(np.int32)
    for b_idx, col_v in enumerate([crimson, gold, azure_lt]):
        sel = m2 & (band2 == b_idx)
        q3[sel] = col_v
    # Gold edge piping on ribbon
    edge2 = m2 & ((u3 < 0.345) | (u3 > 0.495))
    q3[edge2] = gold

    # Strip 3: Delta kite streamer (cyan / orange / white)
    m3 = (u3 >= 0.52) & (u3 < 0.72)
    band3 = np.floor((v3 * 9.0) % 3.0).astype(np.int32)
    for b_idx, col_v in enumerate([cyan, orange, pure_w]):
        sel = m3 & (band3 == b_idx)
        q3[sel] = col_v
    edge3 = m3 & ((u3 < 0.545) | (u3 > 0.695))
    q3[edge3] = orange

    # Strip 4: Swallow kite twin tails (magenta / emerald / gold)
    m4 = (u3 >= 0.72) & (u3 < 0.90)
    band4 = np.floor((v3 * 9.0) % 3.0).astype(np.int32)
    for b_idx, col_v in enumerate([magenta_lt, emerald_lt, sw_gold]):
        sel = m4 & (band4 == b_idx)
        q3[sel] = col_v
    edge4 = m4 & ((u3 < 0.742) | (u3 > 0.878))
    q3[edge4] = sw_gold

    # Strip 5: Gold silk lashing / bridle
    m5 = u3 >= 0.90
    q3[m5] = np.array([0.94, 0.76, 0.24], dtype=np.float32)

    rgb[0:half, half:S, :] = q3 * (0.94 + 0.06 * ripstop[0:half, half:S, None])

    return make_image_from_rgba("LHS_Kites_Atlas_Albedo", rgb, colorspace="sRGB")


def generate_pergola_atlases():
    """
    512x512 Pergola & Bougainvillea PBR Albedo + Roughness atlas (2x2 quadrants):
      Q0 (u: 0.0..0.5, v: 0.5..1.0): Warm glulam cedar timber
      Q1 (u: 0.5..1.0, v: 0.5..1.0): Top half = bush-hammered granite plinth,
                                     Bottom-left = dark matte steel, Bottom-right = woody vine bark
      Q2 (u: 0.0..0.5, v: 0.0..0.5): Rich emerald subtropical vine leaf with sunlight veins
      Q3 (u: 0.5..1.0, v: 0.0..0.5): Vibrant Shenzhen bougainvillea magenta/rose/crimson gradient
    """
    S = 512
    half = S // 2
    alb = np.zeros((S, S, 3), dtype=np.float32)
    rgh = np.full((S, S, 3), 0.55, dtype=np.float32)

    yy, xx = np.mgrid[0:half, 0:half].astype(np.float32)
    u = xx / float(half)
    v = yy / float(half)
    rng = np.random.default_rng(303)

    # Q0: Glulam warm honey-cedar timber (rows half..S, cols 0..half)
    grain_n = fbm_2d(half, half, [4, 14, 40], [0.45, 0.35, 0.20], seed=305)
    rings = np.sin((u * 26.0 + grain_n * 3.6) * math.pi) * 0.5 + 0.5
    plank_seam = np.abs(u * 4.0 - np.round(u * 4.0))
    seam_mask = np.clip((plank_seam - 0.012) / 0.025, 0.55, 1.0)
    base_w = (0.78 + 0.22 * rings) * seam_mask
    alb[half:S, 0:half, 0] = np.clip(0.56 * base_w, 0.14, 0.85)
    alb[half:S, 0:half, 1] = np.clip(0.32 * base_w, 0.08, 0.58)
    alb[half:S, 0:half, 2] = np.clip(0.15 * base_w, 0.04, 0.32)
    rgh[half:S, 0:half, :] = (0.48 + 0.14 * (1.0 - rings))[..., None]

    # Q1: Top half = light granite plinth; Bottom-left = dark steel; Bottom-right = vine bark
    g_n = fbm_2d(half, half, [8, 24, 64], [0.35, 0.35, 0.30], seed=311)
    speck = rng.normal(0.0, 0.05, size=(half, half)).astype(np.float32)
    biotite = (rng.random((half, half)) < 0.08).astype(np.float32) * (-0.22)
    quartz = (rng.random((half, half)) < 0.06).astype(np.float32) * 0.12
    g_val = np.clip(0.68 + 0.12 * g_n + speck + biotite + quartz, 0.26, 0.92)

    q1 = np.zeros((half, half, 3), dtype=np.float32)
    q1_r = np.full((half, half), 0.72, dtype=np.float32)
    # Top half: granite (v >= 0.5)
    top_m = v >= 0.5
    q1[top_m, 0] = np.clip(g_val[top_m] * 1.02, 0, 1)
    q1[top_m, 1] = np.clip(g_val[top_m] * 1.00, 0, 1)
    q1[top_m, 2] = np.clip(g_val[top_m] * 0.95, 0, 1)
    q1_r[top_m] = 0.72 - 0.12 * g_n[top_m]

    # Bottom-left: matte architectural charcoal steel (v < 0.5, u < 0.5)
    st_m = (v < 0.5) & (u < 0.5)
    st_n = fbm_2d(half, half, [10, 32], [0.5, 0.5], seed=319)
    q1[st_m, 0] = 0.14 + 0.04 * st_n[st_m]
    q1[st_m, 1] = 0.16 + 0.04 * st_n[st_m]
    q1[st_m, 2] = 0.19 + 0.04 * st_n[st_m]
    q1_r[st_m] = 0.34

    # Bottom-right: woody climbing bougainvillea vine bark (v < 0.5, u >= 0.5)
    bk_m = (v < 0.5) & (u >= 0.5)
    bk_n = fbm_2d(half, half, [8, 28], [0.55, 0.45], seed=325)
    q1[bk_m, 0] = 0.26 + 0.10 * bk_n[bk_m]
    q1[bk_m, 1] = 0.18 + 0.07 * bk_n[bk_m]
    q1[bk_m, 2] = 0.11 + 0.05 * bk_n[bk_m]
    q1_r[bk_m] = 0.86

    alb[half:S, half:S, :] = q1
    rgh[half:S, half:S, :] = q1_r[..., None]

    # Q2: Lush subtropical emerald vine leaf (rows 0..half, cols 0..half)
    leaf_n = fbm_2d(half, half, [6, 18, 42], [0.45, 0.35, 0.20], seed=331)
    midrib = np.exp(-((u - 0.5) / 0.032) ** 2)
    vein_p = np.sin((v * 8.0 - np.abs(u - 0.5) * 9.0) * math.pi)
    vein = np.clip((vein_p - 0.78) * 4.5, 0.0, 1.0) * 0.45
    v_glow = np.maximum(midrib * 0.6, vein)
    tip_grad = 0.72 + 0.35 * v  # sunlit emerald-lime toward leaf tip
    alb[0:half, 0:half, 0] = np.clip((0.08 + 0.11 * leaf_n + 0.14 * v_glow) * tip_grad, 0.03, 0.48)
    alb[0:half, 0:half, 1] = np.clip((0.36 + 0.16 * leaf_n + 0.18 * v_glow) * tip_grad, 0.16, 0.78)
    alb[0:half, 0:half, 2] = np.clip((0.07 + 0.06 * leaf_n + 0.04 * v_glow) * tip_grad, 0.03, 0.26)
    rgh[0:half, 0:half, :] = (0.42 + 0.14 * (1.0 - v))[..., None]

    # Q3: Vibrant Shenzhen Bougainvillea (勒杜鹃) rich saturated magenta/fuchsia/ruby blossoms!
    fl_n = fbm_2d(half, half, [5, 16, 36], [0.45, 0.35, 0.20], seed=347)
    r_fl = np.clip(0.58 + 0.30 * v + 0.10 * (u - 0.5) + 0.08 * fl_n, 0.42, 0.92)
    g_fl = np.clip(0.015 + 0.09 * (v ** 1.8) + 0.05 * np.maximum(0.0, u - 0.40) + 0.025 * fl_n, 0.01, 0.20)
    b_fl = np.clip(0.26 + 0.22 * v - 0.12 * (u - 0.5) + 0.06 * fl_n, 0.15, 0.64)
    # Delicate cream-gold flower eye at very base (v < 0.13)
    eye = np.clip((0.13 - v) / 0.09, 0.0, 1.0)
    r_fl = r_fl * (1.0 - eye) + 0.96 * eye
    g_fl = g_fl * (1.0 - eye) + 0.86 * eye
    b_fl = b_fl * (1.0 - eye) + 0.42 * eye

    alb[0:half, half:S, 0] = r_fl
    alb[0:half, half:S, 1] = g_fl
    alb[0:half, half:S, 2] = b_fl
    rgh[0:half, half:S, :] = (0.50 - 0.08 * v)[..., None]

    img_alb = make_image_from_rgba("LHS_Pergola_Atlas_Albedo", alb, colorspace="sRGB")
    img_rgh = make_image_from_rgba("LHS_Pergola_Atlas_Rough", rgh, colorspace="Non-Color")
    return img_alb, img_rgh


def generate_bench_atlases():
    """
    512x512 Curved Granite & Teak Bench PBR Albedo + Roughness atlas (2x2 quadrants):
      Q0 (u: 0.0..0.5, v: 0.5..1.0): Polished speckled light Lingnan granite
      Q1 (u: 0.5..1.0, v: 0.5..1.0): Warm oiled Burmese teak wood slats
      Q2 (u: 0.0..0.5, v: 0.0..0.5): Matte bush-hammered darker granite plinth & reveal
      Q3 (u: 0.5..1.0, v: 0.0..0.5): Brushed architectural charcoal-bronze steel
    """
    S = 512
    half = S // 2
    alb = np.zeros((S, S, 3), dtype=np.float32)
    rgh = np.full((S, S, 3), 0.50, dtype=np.float32)

    yy, xx = np.mgrid[0:half, 0:half].astype(np.float32)
    u = xx / float(half)
    v = yy / float(half)
    rng = np.random.default_rng(404)

    # Q0: Polished speckled Lingnan granite
    g_n = fbm_2d(half, half, [6, 20, 56], [0.35, 0.35, 0.30], seed=409)
    sp = rng.normal(0.0, 0.045, size=(half, half)).astype(np.float32)
    bio = (rng.random((half, half)) < 0.095).astype(np.float32) * (-0.25)
    qtz = (rng.random((half, half)) < 0.075).astype(np.float32) * 0.14
    vg = np.clip(0.74 + 0.10 * g_n + sp + bio + qtz, 0.30, 0.95)
    alb[half:S, 0:half, 0] = np.clip(vg * 1.02, 0, 1)
    alb[half:S, 0:half, 1] = np.clip(vg * 1.00, 0, 1)
    alb[half:S, 0:half, 2] = np.clip(vg * 0.96, 0, 1)
    rgh[half:S, 0:half, :] = (0.28 + 0.08 * g_n)[..., None]

    # Q1: Warm oiled teak slats
    tk_n = fbm_2d(half, half, [4, 16, 48], [0.45, 0.35, 0.20], seed=419)
    rings = np.sin((v * 24.0 + tk_n * 3.2) * math.pi) * 0.5 + 0.5
    tk_v = 0.72 + 0.28 * rings
    alb[half:S, half:S, 0] = np.clip(0.58 * tk_v, 0.18, 0.84)
    alb[half:S, half:S, 1] = np.clip(0.35 * tk_v, 0.10, 0.56)
    alb[half:S, half:S, 2] = np.clip(0.16 * tk_v, 0.04, 0.30)
    rgh[half:S, half:S, :] = (0.44 + 0.12 * (1.0 - rings))[..., None]

    # Q2: Bush-hammered darker granite plinth
    vg2 = np.clip(0.54 + 0.12 * g_n + sp * 1.15 + bio * 0.9, 0.20, 0.80)
    alb[0:half, 0:half, 0] = np.clip(vg2 * 1.01, 0, 1)
    alb[0:half, 0:half, 1] = np.clip(vg2 * 0.99, 0, 1)
    alb[0:half, 0:half, 2] = np.clip(vg2 * 0.95, 0, 1)
    rgh[0:half, 0:half, :] = (0.78 + 0.10 * g_n)[..., None]

    # Q3: Brushed architectural dark bronze/charcoal steel
    st_s = fbm_2d(half, half, [4, 28], [0.4, 0.6], seed=431)
    alb[0:half, half:S, 0] = 0.19 + 0.05 * st_s
    alb[0:half, half:S, 1] = 0.18 + 0.04 * st_s
    alb[0:half, half:S, 2] = 0.17 + 0.04 * st_s
    rgh[0:half, half:S, :] = 0.34

    img_alb = make_image_from_rgba("LHS_Bench_Atlas_Albedo", alb, colorspace="sRGB")
    img_rgh = make_image_from_rgba("LHS_Bench_Atlas_Rough", rgh, colorspace="Non-Color")
    return img_alb, img_rgh


# ---------------------------------------------------------------------------
# Material Creation Helpers
# ---------------------------------------------------------------------------

def make_atlas_material(name, img_albedo, img_rough=None, roughness=0.45,
                        metallic=0.05, sheen=0.0, double_sided=False):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    mat.use_backface_culling = not double_sided
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if sheen > 0.0 and "Sheen Weight" in bsdf.inputs:
        bsdf.inputs["Sheen Weight"].default_value = sheen

    tex_alb = nt.nodes.new("ShaderNodeTexImage")
    tex_alb.image = img_albedo
    nt.links.new(tex_alb.outputs["Color"], bsdf.inputs["Base Color"])

    if img_rough is not None:
        tex_rgh = nt.nodes.new("ShaderNodeTexImage")
        tex_rgh.image = img_rough
        nt.links.new(tex_rgh.outputs["Color"], bsdf.inputs["Roughness"])

    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def make_solid_mat(name, rgba, roughness=0.75, metallic=0.0):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    return mat


# ---------------------------------------------------------------------------
# BMesh Geometry & UV Primitives
# ---------------------------------------------------------------------------

def set_faces_box_uv(bm, faces, uv_layer, u_min, u_max, v_min, v_max, scale=0.35):
    du = u_max - u_min
    dv = v_max - v_min
    pad_u = du * 0.04
    pad_v = dv * 0.04
    u0, u1 = u_min + pad_u, u_max - pad_u
    v0, v1 = v_min + pad_v, v_max - pad_v
    span_u = u1 - u0
    span_v = v1 - v0
    for f in faces:
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in f.loops:
            co = loop.vert.co
            if az >= ax and az >= ay:
                s, t = co.x * scale, co.y * scale
            elif ax >= ay:
                s, t = co.y * scale, co.z * scale
            else:
                s, t = co.x * scale, co.z * scale
            # Ping-pong wrap inside tile so edges never bleed across atlas quadrants
            sf = abs(((s % 2.0) + 2.0) % 2.0 - 1.0)
            tf = abs(((t % 2.0) + 2.0) % 2.0 - 1.0)
            loop[uv_layer].uv = (u0 + sf * span_u, v0 + tf * span_v)


def add_tube_along_points(bm, uv_layer, pts, radii, sides, uv_rect):
    """Create a smooth tapered tube along 3D polyline pts with per-point radii."""
    u0, u1, v0, v1 = uv_rect
    n_pts = len(pts)
    if n_pts < 2:
        return []
    rings = []
    prev_up = Vector((0.0, 0.0, 1.0))
    for i, p in enumerate(pts):
        if i == 0:
            tang = (pts[1] - pts[0]).normalized()
        elif i == n_pts - 1:
            tang = (pts[-1] - pts[-2]).normalized()
        else:
            tang = (pts[i + 1] - pts[i - 1]).normalized()
        if tang.length < 1e-6:
            tang = Vector((0.0, 1.0, 0.0))
        if abs(tang.dot(prev_up)) > 0.94:
            ref = Vector((1.0, 0.0, 0.0))
        else:
            ref = prev_up
        side_x = tang.cross(ref).normalized()
        side_y = side_x.cross(tang).normalized()
        prev_up = side_y

        r = radii[i] if isinstance(radii, (list, tuple)) else radii
        ring = []
        for k in range(sides):
            ang = 2.0 * math.pi * k / sides
            offset = (side_x * math.cos(ang) + side_y * math.sin(ang)) * r
            ring.append(bm.verts.new(p + offset))
        rings.append(ring)

    faces = []
    for i in range(n_pts - 1):
        t0 = i / float(n_pts - 1)
        t1 = (i + 1) / float(n_pts - 1)
        va = v0 + t0 * (v1 - v0)
        vb = v0 + t1 * (v1 - v0)
        r0 = rings[i]
        r1 = rings[i + 1]
        for k in range(sides):
            kn = (k + 1) % sides
            ua = u0 + (k / float(sides)) * (u1 - u0)
            ub = u0 + ((k + 1) / float(sides)) * (u1 - u0)
            f = bm.faces.new((r0[k], r0[kn], r1[kn], r1[k]))
            f.smooth = True
            uvs = [(ua, va), (ub, va), (ub, vb), (ua, vb)]
            for lp, uv in zip(f.loops, uvs):
                lp[uv_layer].uv = uv
            faces.append(f)

    # Cap ends cleanly
    for end_ring, flip in [(rings[0], True), (rings[-1], False)]:
        verts = list(reversed(end_ring)) if flip else end_ring
        f = bm.faces.new(verts)
        f.smooth = False
        um = 0.5 * (u0 + u1)
        vm = 0.5 * (v0 + v1)
        for lp in f.loops:
            lp[uv_layer].uv = (um, vm)
        faces.append(f)
    return faces


def add_ribbon_strip(bm, uv_layer, pts, widths, uv_rect, twist_fn=None):
    """Create a smooth flowing 3D silk ribbon strip along pts with gentle bank/twist."""
    u0, u1, v0, v1 = uv_rect
    n_pts = len(pts)
    rows = []
    for i, p in enumerate(pts):
        t = i / float(n_pts - 1)
        if i == 0:
            tang = (pts[1] - pts[0]).normalized()
        elif i == n_pts - 1:
            tang = (pts[-1] - pts[-2]).normalized()
        else:
            tang = (pts[i + 1] - pts[i - 1]).normalized()
        up = Vector((0.0, 0.0, 1.0))
        if abs(tang.dot(up)) > 0.94:
            up = Vector((1.0, 0.0, 0.0))
        right = tang.cross(up).normalized()
        nrm = right.cross(tang).normalized()
        if twist_fn is not None:
            tw = twist_fn(t)
            right = (right * math.cos(tw) + nrm * math.sin(tw)).normalized()
        hw = 0.5 * (widths[i] if isinstance(widths, (list, tuple)) else widths)
        v_l = bm.verts.new(p - right * hw)
        v_r = bm.verts.new(p + right * hw)
        rows.append((v_l, v_r))

    faces = []
    for i in range(n_pts - 1):
        t0 = i / float(n_pts - 1)
        t1 = (i + 1) / float(n_pts - 1)
        va = v0 + t0 * (v1 - v0)
        vb = v0 + t1 * (v1 - v0)
        f = bm.faces.new((rows[i][0], rows[i][1], rows[i + 1][1], rows[i + 1][0]))
        f.smooth = True
        for lp, uv in zip(f.loops, [(u0, va), (u1, va), (u1, vb), (u0, vb)]):
            lp[uv_layer].uv = uv
        faces.append(f)
    return faces


def add_bow_tuft(bm, uv_layer, center, right_dir, forward_dir, up_dir, span, chord, uv_rect):
    """Add a festive butterfly-pleated silk bow tuft tied onto a kite tail."""
    u0, u1, v0, v1 = uv_rect
    um = 0.5 * (u0 + u1)
    vm = 0.5 * (v0 + v1)
    c_v = bm.verts.new(center)
    for side in (-1.0, 1.0):
        wing_mid = center + right_dir * (side * span * 0.55) + up_dir * (chord * 0.14)
        p_a = center + right_dir * (side * span) + forward_dir * (chord * 0.52) + up_dir * (chord * 0.08)
        p_b = center + right_dir * (side * span * 0.94) - forward_dir * (chord * 0.52) - up_dir * (chord * 0.06)
        va = bm.verts.new(p_a)
        vb = bm.verts.new(p_b)
        vmid = bm.verts.new(wing_mid)
        f1 = bm.faces.new((c_v, va, vmid))
        f2 = bm.faces.new((c_v, vmid, vb))
        for f in (f1, f2):
            f.smooth = True
            for lp, uv in zip(f.loops, [(um, vm), (u1 if side > 0 else u0, v1), (u1 if side > 0 else u0, v0)]):
                lp[uv_layer].uv = uv


def add_box_uv(bm, uv_layer, center, size, uv_rect, rot_euler=None, bevel=0.0, uv_scale=0.4):
    sx, sy, sz = size
    m_scale = Matrix.Diagonal((sx, sy, sz, 1.0))
    m_rot = Euler(rot_euler, "XYZ").to_matrix().to_4x4() if rot_euler else Matrix.Identity(4)
    m_tr = Matrix.Translation(center)
    res = bmesh.ops.create_cube(bm, size=1.0, matrix=m_tr @ m_rot @ m_scale)
    verts = res["verts"]
    faces = list({f for v in verts for f in v.link_faces})
    if bevel > 0.0:
        edges = list({e for f in faces for e in f.edges})
        b_res = bmesh.ops.bevel(bm, geom=edges, offset=bevel, segments=2, affect="EDGES", clamp_overlap=True)
        b_faces = set(b_res.get("faces", []))
        for v in b_res.get("verts", []):
            if v.is_valid:
                b_faces.update(v.link_faces)
        faces = [f for f in (set(faces) | b_faces) if f.is_valid]
    for f in faces:
        f.smooth = False
    set_faces_box_uv(bm, faces, uv_layer, uv_rect[0], uv_rect[1], uv_rect[2], uv_rect[3], scale=uv_scale)
    return faces


def finalize_bmesh_object(bm, name, mat, smooth_auto=False):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(mat)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.scale = (1.0, 1.0, 1.0)
    return obj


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
        export_jpeg_quality=84,
        export_cameras=False,
        export_lights=False,
    )
    sz_mb = os.path.getsize(filepath) / (1024.0 * 1024.0)
    print(f"[GLB] Exported {filepath} ({sz_mb:.3f} MB)")
    return sz_mb


def parse_args(default_out):
    import argparse
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=default_out, help="Output GLB file path")
    parser.add_argument("--render", action="store_true", help="Render Cycles showcase image")
    return parser.parse_args(argv)
