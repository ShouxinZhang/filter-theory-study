#!/usr/bin/env python3
"""Shared textures, PBR materials, bmesh helpers, and GLB exporter for mountain/forest."""

import sys
import json
import math
import os
import random
import struct

import bpy
import bmesh
import numpy as np
from mathutils import Matrix, Vector, Euler

TASK_DIR = "/home/wudizhe001/Documents/GitHub/filter-theory-study/.agents/.tmp/task/2026-11-22_2026-11-28/2026-11-22_11-11_heavy-uav-urban-flight-sim"

# ---------------------------------------------------------------------------
# Color, Noise, Alpha-Dilation & Image Packing Utilities
# ---------------------------------------------------------------------------

def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def srgb_to_linear(c):
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def col_srgb(r, g, b, a=1.0):
    return (
        srgb_to_linear(max(0.0, min(1.0, r))),
        srgb_to_linear(max(0.0, min(1.0, g))),
        srgb_to_linear(max(0.0, min(1.0, b))),
        a,
    )


def value_noise_tileable(w, h, scale_x, scale_y, seed=0):
    rng = np.random.default_rng(seed)
    grid = rng.random((scale_y, scale_x), dtype=np.float32)
    ys = np.linspace(0, scale_y, h, endpoint=False, dtype=np.float32)
    xs = np.linspace(0, scale_x, w, endpoint=False, dtype=np.float32)
    x0 = np.floor(xs).astype(np.int32) % scale_x
    y0 = np.floor(ys).astype(np.int32) % scale_y
    x1 = (x0 + 1) % scale_x
    y1 = (y0 + 1) % scale_y
    fx = xs - np.floor(xs)
    fy = ys - np.floor(ys)
    fx = fx * fx * (3.0 - 2.0 * fx)
    fy = fy * fy * (3.0 - 2.0 * fy)
    v00 = grid[np.ix_(y0, x0)]
    v10 = grid[np.ix_(y0, x1)]
    v01 = grid[np.ix_(y1, x0)]
    v11 = grid[np.ix_(y1, x1)]
    top = v00 * (1.0 - fx[None, :]) + v10 * fx[None, :]
    bot = v01 * (1.0 - fx[None, :]) + v11 * fx[None, :]
    return top * (1.0 - fy[:, None]) + bot * fy[:, None]


def fbm_tileable(w, h, base_x, base_y, octaves=4, seed=1):
    out = np.zeros((h, w), dtype=np.float32)
    amp = 0.5
    norm = 0.0
    for o in range(octaves):
        sx = max(2, base_x * (2 ** o))
        sy = max(2, base_y * (2 ** o))
        out += amp * value_noise_tileable(w, h, sx, sy, seed=seed + o * 97)
        norm += amp
        amp *= 0.5
    return out / max(norm, 1e-6)


def dilate_rgb_into_alpha(rgba, iterations=14):
    """
    Propagate valid RGB color outward into transparent (alpha < 0.46) pixels so
    WebGL mipmapping & bilinear filtering NEVER produce dark halos around cutouts.
    """
    h, w, _ = rgba.shape
    rgb = rgba[:, :, :3].copy()
    mask = rgba[:, :, 3] >= 0.46
    for _ in range(iterations):
        if mask.all():
            break
        acc = np.zeros_like(rgb)
        cnt = np.zeros((h, w), dtype=np.float32)
        acc[1:, :] += rgb[:-1, :] * mask[:-1, :, None]
        cnt[1:, :] += mask[:-1, :]
        acc[:-1, :] += rgb[1:, :] * mask[1:, :, None]
        cnt[:-1, :] += mask[1:, :]
        acc[:, 1:] += rgb[:, :-1] * mask[:, :-1, None]
        cnt[:, 1:] += mask[:, :-1]
        acc[:, :-1] += rgb[:, 1:] * mask[:, 1:, None]
        cnt[:, :-1] += mask[:, 1:]
        fill = (~mask) & (cnt > 0)
        if not fill.any():
            break
        rgb[fill] = acc[fill] / cnt[fill, None]
        mask[fill] = True
    out = rgba.copy()
    out[:, :, :3] = rgb
    return out


def make_packed_image(name, rgba_array, has_alpha=False, is_data=False):
    h, w, _ = rgba_array.shape
    img = bpy.data.images.new(name, width=w, height=h, alpha=has_alpha, float_buffer=False)
    img.colorspace_settings.name = "Non-Color" if is_data else "sRGB"
    flat = np.clip(rgba_array, 0.0, 1.0).astype(np.float32).ravel()
    img.pixels.foreach_set(flat)
    img.pack()
    return img


def downsample_2x(arr):
    h, w, c = arr.shape
    return arr.reshape(h // 2, 2, w // 2, 2, c).mean(axis=(1, 3)).astype(np.float32)


def height_to_normal_map(height, strength=2.2, wrap_x=True, wrap_y=True):
    if wrap_x:
        dx = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * 0.5 * strength
    else:
        dx = np.zeros_like(height)
        dx[:, 1:-1] = (height[:, 2:] - height[:, :-2]) * 0.5 * strength
        dx[:, 0] = (height[:, 1] - height[:, 0]) * strength
        dx[:, -1] = (height[:, -1] - height[:, -2]) * strength
    if wrap_y:
        dy = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * 0.5 * strength
    else:
        dy = np.zeros_like(height)
        dy[1:-1, :] = (height[2:, :] - height[:-2, :]) * 0.5 * strength
        dy[0, :] = (height[1, :] - height[0, :]) * strength
        dy[-1, :] = (height[-1, :] - height[-2, :]) * strength

    nx, ny, nz = -dx, -dy, np.ones_like(height)
    inv = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    rgba = np.zeros((height.shape[0], height.shape[1], 4), dtype=np.float32)
    rgba[:, :, 0] = nx * inv * 0.5 + 0.5
    rgba[:, :, 1] = ny * inv * 0.5 + 0.5
    rgba[:, :, 2] = nz * inv * 0.5 + 0.5
    rgba[:, :, 3] = 1.0
    return rgba


# ---------------------------------------------------------------------------
# Vectorized 2D Botanical Painter Helpers
# ---------------------------------------------------------------------------

def draw_segment(canvas, height_buf, x0, y0, x1, y1, w0, w1, color_rgb, height_val=0.42):
    """Paint a crisp tapered woody/bamboo stem segment onto (H, W, 4) canvas."""
    H, W, _ = canvas.shape
    px0, py0 = x0 * W, y0 * H
    px1, py1 = x1 * W, y1 * H
    pw_max = max(1.2, max(w0, w1) * W)

    min_x = max(0, int(min(px0, px1) - pw_max - 2))
    max_x = min(W - 1, int(max(px0, px1) + pw_max + 2))
    min_y = max(0, int(min(py0, py1) - pw_max - 2))
    max_y = min(H - 1, int(max(py0, py1) + pw_max + 2))
    if min_x > max_x or min_y > max_y:
        return

    xs = np.arange(min_x, max_x + 1, dtype=np.float32)[None, :]
    ys = np.arange(min_y, max_y + 1, dtype=np.float32)[:, None]

    vx, vy = px1 - px0, py1 - py0
    l2 = max(vx * vx + vy * vy, 1e-6)
    t = np.clip(((xs - px0) * vx + (ys - py0) * vy) / l2, 0.0, 1.0)
    cx = px0 + t * vx
    cy = py0 + t * vy
    dist = np.sqrt((xs - cx) ** 2 + (ys - cy) ** 2)
    pw = (w0 * (1.0 - t) + w1 * t) * W
    alpha = np.clip(1.0 - (dist - pw * 0.55) / np.maximum(1.1, pw * 0.45), 0.0, 1.0)

    sub = canvas[min_y:max_y + 1, min_x:max_x + 1]
    shade = 0.85 + 0.15 * (1.0 - dist / np.maximum(pw, 1.0))
    for ch in range(3):
        sub[:, :, ch] = sub[:, :, ch] * (1.0 - alpha) + (color_rgb[ch] * shade) * alpha
    sub[:, :, 3] = np.maximum(sub[:, :, 3], alpha)
    if height_buf is not None:
        hsub = height_buf[min_y:max_y + 1, min_x:max_x + 1]
        hsub[:] = np.maximum(hsub, alpha * height_val)


def draw_leaf_blade(canvas, height_buf, cx, cy, angle, length, width,
                    col_base, col_tip, curve=0.0, sharp_tip=1.5, vein_strength=0.14):
    """Paint a detailed botanical leaf blade with curved midrib and shaded margins."""
    H, W, _ = canvas.shape
    px, py = cx * W, cy * H
    pl = length * W
    pw = width * W
    rad = pl * 1.25 + pw * 1.5 + 4.0

    min_x = max(0, int(px - rad))
    max_x = min(W - 1, int(px + rad))
    min_y = max(0, int(py - rad))
    max_y = min(H - 1, int(py + rad))
    if min_x > max_x or min_y > max_y:
        return

    xs = np.arange(min_x, max_x + 1, dtype=np.float32)[None, :] - px
    ys = np.arange(min_y, max_y + 1, dtype=np.float32)[:, None] - py

    ca, sa = math.cos(angle), math.sin(angle)
    u = (xs * ca + ys * sa) / max(pl, 1.0)
    v = (-xs * sa + ys * ca) / max(pw, 1.0)
    v_bent = v - curve * (u * u) * (pl / max(pw, 1.0))

    u_clamped = np.clip(u, 0.0, 1.0)
    half_w = np.sin(np.pi * np.power(u_clamped, 0.72)) * np.power(1.0 - 0.55 * u_clamped, sharp_tip * 0.42)
    half_w = np.maximum(half_w, 0.0)

    inside = (u >= -0.02) & (u <= 1.02)
    edge_dist = half_w - np.abs(v_bent)
    alpha = np.where(inside, np.clip(edge_dist * 4.8 + 0.5, 0.0, 1.0), 0.0)
    if not np.any(alpha > 0.01):
        return

    midrib = np.exp(-np.power(v_bent / 0.14, 2.0)) * (1.0 - 0.55 * u_clamped)
    lat_vein = 0.5 + 0.5 * np.sin((u_clamped * 10.0 - np.abs(v_bent) * 2.2) * np.pi)
    dome = np.clip(1.0 - (np.abs(v_bent) / np.maximum(half_w, 0.05)) ** 2, 0.0, 1.0)
    light_mod = 0.88 + 0.14 * dome + vein_strength * midrib + 0.04 * lat_vein

    sub = canvas[min_y:max_y + 1, min_x:max_x + 1]
    for ch in range(3):
        c_grad = col_base[ch] * (1.0 - u_clamped) + col_tip[ch] * u_clamped
        c_lit = np.clip(c_grad * light_mod, 0.0, 1.0)
        sub[:, :, ch] = sub[:, :, ch] * (1.0 - alpha) + c_lit * alpha
    sub[:, :, 3] = np.maximum(sub[:, :, 3], alpha)

    if height_buf is not None:
        hsub = height_buf[min_y:max_y + 1, min_x:max_x + 1]
        h_leaf = (0.35 + 0.42 * dome + 0.18 * midrib + 0.05 * lat_vein) * alpha
        hsub[:] = np.maximum(hsub, h_leaf)


# ---------------------------------------------------------------------------
# Procedural PBR Textures for all 4 Lianhuashan Ecology Assets
# ---------------------------------------------------------------------------

def build_mountain_bark_textures():
    """Dark weathered Shenzhen mountain lychee/acacia furrowed bark with moss patina (256x256)."""
    W, H = 256, 256
    furrows = fbm_tileable(W, H, 16, 4, octaves=4, seed=101)
    cracks = fbm_tileable(W, H, 28, 12, octaves=3, seed=107)
    moss = fbm_tileable(W, H, 6, 8, octaves=3, seed=113)

    ridge = np.power(np.clip(np.abs(furrows - 0.5) * 2.0, 0.0, 1.0), 0.62)
    height = 0.68 * ridge + 0.32 * cracks
    moss_mask = np.clip((moss - 0.54) * 3.5, 0.0, 1.0) * (1.0 - 0.50 * ridge)

    albedo = np.zeros((H, W, 4), dtype=np.float32)
    bark_r = 0.20 + 0.19 * height
    bark_g = 0.17 + 0.16 * height
    bark_b = 0.14 + 0.13 * height

    moss_r = 0.14 + 0.06 * moss
    moss_g = 0.26 + 0.10 * moss
    moss_b = 0.10 + 0.04 * moss

    albedo[:, :, 0] = bark_r * (1.0 - moss_mask * 0.72) + moss_r * (moss_mask * 0.72)
    albedo[:, :, 1] = bark_g * (1.0 - moss_mask * 0.72) + moss_g * (moss_mask * 0.72)
    albedo[:, :, 2] = bark_b * (1.0 - moss_mask * 0.72) + moss_b * (moss_mask * 0.72)
    albedo[:, :, 3] = 1.0

    r_val = np.clip(0.94 - 0.12 * height + 0.05 * moss_mask, 0.76, 0.98)
    rough = np.zeros((H, W, 4), dtype=np.float32)
    rough[:, :, :3] = r_val[:, :, None]
    rough[:, :, 3] = 1.0

    norm = height_to_normal_map(height, strength=3.6)
    return (
        make_packed_image("LHS_TreeBark_Albedo", albedo, has_alpha=False, is_data=False),
        make_packed_image("LHS_TreeBark_Normal", norm, has_alpha=False, is_data=True),
        make_packed_image("LHS_TreeBark_Rough", rough, has_alpha=False, is_data=True),
    )


def build_mountain_canopy_atlas():
    """
    High-res (512x512) fine-grained subtropical broadleaf canopy atlas (Lychee & Taiwan Acacia):
      Left panel  (U in [0.00, 0.50]): Deep glossy emerald-forest dense small-leaf bough cluster
      Right panel (U in [0.50, 1.00]): Sunlit tropical emerald + fresh olive-green mountain flush
    Many finer elliptical leaves (~125 per panel) give natural botanical richness without blocky edges!
    """
    W, H = 512, 512
    canvas = np.zeros((H, W, 4), dtype=np.float32)
    hbuf = np.zeros((H, W), dtype=np.float32)
    rng = random.Random(2026)

    def paint_bough(u_off, palette_pairs, twig_col):
        cx = u_off + 0.25
        draw_segment(canvas, hbuf, cx, 0.04, cx + 0.004, 0.58, 0.009, 0.004, twig_col, 0.34)
        forks = [
            (cx, 0.20, cx - 0.15, 0.42),
            (cx, 0.24, cx + 0.15, 0.46),
            (cx, 0.40, cx - 0.16, 0.68),
            (cx, 0.44, cx + 0.16, 0.72),
            (cx, 0.54, cx - 0.09, 0.84),
            (cx, 0.56, cx + 0.09, 0.86),
        ]
        for x0, y0, x1, y1 in forks:
            draw_segment(canvas, hbuf, x0, y0, x1, y1, 0.005, 0.0022, twig_col, 0.30)

        leaf_specs = []
        # Dense pinnate-arranged elliptical Lychee / Acacia leaflets along every twig
        for x0, y0, x1, y1 in forks:
            branch_ang = math.atan2(y1 - y0, x1 - x0)
            for k in range(14):
                t = 0.08 + 0.92 * (k / 13.0)
                bx = x0 + (x1 - x0) * t + rng.uniform(-0.022, 0.022)
                by = y0 + (y1 - y0) * t + rng.uniform(-0.022, 0.022)
                side = -1 if (k % 2 == 0) else 1
                ang = branch_ang + side * rng.uniform(0.45, 1.10) + rng.uniform(-0.22, 0.22)
                llen = rng.uniform(0.062, 0.095)
                lwid = llen * rng.uniform(0.36, 0.48)
                bx = max(u_off + 0.055, min(u_off + 0.445, bx))
                by = max(0.09, min(0.89, by))
                leaf_specs.append((rng.random(), bx, by, ang, llen, lwid))

        # Lush interior + feathery outer canopy rosette leaves
        for _ in range(52):
            ang_pos = rng.uniform(0.0, 2.0 * math.pi)
            r_x = rng.uniform(0.02, 0.175)
            r_y = rng.uniform(0.03, 0.33)
            bx = cx + math.cos(ang_pos) * r_x
            by = 0.52 + math.sin(ang_pos) * r_y
            bx = max(u_off + 0.055, min(u_off + 0.445, bx))
            by = max(0.10, min(0.89, by))
            ang = math.atan2(by - 0.42, bx - cx) + rng.uniform(-0.75, 0.75)
            llen = rng.uniform(0.058, 0.090)
            lwid = llen * rng.uniform(0.35, 0.46)
            leaf_specs.append((rng.random() * 0.85 + 0.15, bx, by, ang, llen, lwid))

        leaf_specs.sort(key=lambda item: item[0])
        for depth_order, bx, by, ang, llen, lwid in leaf_specs:
            p_base, p_tip = rng.choice(palette_pairs)
            bright = 0.76 + 0.32 * depth_order + 0.06 * (by - 0.5)
            cb = tuple(min(1.0, c * bright) for c in p_base)
            ct = tuple(min(1.0, c * bright) for c in p_tip)
            draw_leaf_blade(
                canvas, hbuf, bx, by, ang, llen, lwid, cb, ct,
                curve=rng.uniform(-0.16, 0.16), sharp_tip=1.50, vein_strength=0.15
            )

    deep_palette = [
        ((0.08, 0.25, 0.08), (0.14, 0.38, 0.11)),
        ((0.10, 0.29, 0.09), (0.19, 0.44, 0.13)),
        ((0.07, 0.22, 0.07), (0.13, 0.33, 0.10)),
        ((0.12, 0.32, 0.10), (0.22, 0.47, 0.14)),
    ]
    paint_bough(0.0, deep_palette, (0.20, 0.16, 0.12))

    sunlit_palette = [
        ((0.12, 0.33, 0.09), (0.24, 0.52, 0.14)),
        ((0.15, 0.38, 0.10), (0.31, 0.58, 0.16)),
        ((0.10, 0.29, 0.08), (0.21, 0.46, 0.13)),
        ((0.18, 0.42, 0.11), (0.36, 0.63, 0.18)),
    ]
    paint_bough(0.5, sunlit_palette, (0.24, 0.20, 0.13))

    albedo = dilate_rgb_into_alpha(canvas, iterations=14)
    norm_256 = downsample_2x(height_to_normal_map(hbuf, strength=2.5, wrap_x=False, wrap_y=False))
    nvec = norm_256[:, :, :3] * 2.0 - 1.0
    nlen = np.sqrt(np.sum(nvec * nvec, axis=-1, keepdims=True) + 1e-8)
    norm_256[:, :, :3] = (nvec / nlen) * 0.5 + 0.5
    norm_256[:, :, 3] = 1.0

    r_val = np.clip(0.72 - 0.14 * hbuf, 0.54, 0.82)
    rough_full = np.zeros((H, W, 4), dtype=np.float32)
    rough_full[:, :, :3] = r_val[:, :, None]
    rough_full[:, :, 3] = 1.0
    rough_256 = downsample_2x(rough_full)

    return (
        make_packed_image("LHS_Canopy_Albedo", albedo, has_alpha=True, is_data=False),
        make_packed_image("LHS_Canopy_Normal", norm_256, has_alpha=False, is_data=True),
        make_packed_image("LHS_Canopy_Rough", rough_256, has_alpha=False, is_data=True),
    )


def build_bamboo_culm_textures():
    """Authentic Mao Bamboo (毛竹) culm texture (256x512): jade-to-olive gradient + waxy nodal rings."""
    W, H = 256, 512
    ys = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]

    fibers = fbm_tileable(W, H, 48, 6, octaves=3, seed=301)
    mottle = fbm_tileable(W, H, 8, 12, octaves=3, seed=313)

    n_nodes = 12.0
    node_phase = ys * n_nodes
    node_frac = node_phase - np.floor(node_phase)

    groove = np.exp(-np.power((node_frac - 0.045) / 0.018, 2.0))
    ridge = np.exp(-np.power((node_frac - 0.080) / 0.024, 2.0))
    waxy_band = np.exp(-np.power((node_frac - 0.018) / 0.022, 2.0)) * (1.0 - 0.35 * ys)
    sub_node_tint = np.exp(-np.power((1.0 - node_frac) / 0.14, 2.0))

    base_r = 0.24 - 0.06 * np.sin(ys * math.pi * 0.85) + 0.06 * ys
    base_g = 0.39 + 0.16 * ys + 0.05 * np.sin(ys * math.pi)
    base_b = 0.11 + 0.03 * np.sin(ys * math.pi)

    fiber_mod = 0.92 + 0.15 * fibers + 0.06 * (mottle - 0.5)
    r = base_r * fiber_mod + 0.05 * sub_node_tint - 0.13 * groove + 0.30 * waxy_band
    g = base_g * fiber_mod + 0.04 * sub_node_tint - 0.16 * groove + 0.30 * waxy_band
    b = base_b * fiber_mod + 0.01 * sub_node_tint - 0.08 * groove + 0.26 * waxy_band

    albedo = np.zeros((H, W, 4), dtype=np.float32)
    albedo[:, :, 0] = np.clip(r, 0.0, 1.0)
    albedo[:, :, 1] = np.clip(g, 0.0, 1.0)
    albedo[:, :, 2] = np.clip(b, 0.0, 1.0)
    albedo[:, :, 3] = 1.0

    r_val = np.clip(0.36 + 0.14 * mottle + 0.32 * groove + 0.24 * waxy_band, 0.24, 0.88)
    rough = np.zeros((H, W, 4), dtype=np.float32)
    rough[:, :, :3] = r_val[:, :, None]
    rough[:, :, 3] = 1.0

    height = 0.50 + 0.12 * fibers + 0.36 * ridge - 0.32 * groove
    norm = height_to_normal_map(height, strength=3.0, wrap_x=True, wrap_y=False)

    return (
        make_packed_image("LHS_BambooCulm_Albedo", albedo, has_alpha=False, is_data=False),
        make_packed_image("LHS_BambooCulm_Normal", norm, has_alpha=False, is_data=True),
        make_packed_image("LHS_BambooCulm_Rough", rough, has_alpha=False, is_data=True),
    )


def build_bamboo_leaf_atlas():
    """High-res (512x512) feathery Mao Bamboo leaf-spray atlas (Alpha-Cutout MASK)."""
    W, H = 512, 512
    canvas = np.zeros((H, W, 4), dtype=np.float32)
    hbuf = np.zeros((H, W), dtype=np.float32)
    rng = random.Random(3088)

    def paint_bamboo_spray(u_off, bright_bias=0.0):
        cx = u_off + 0.25
        twig_col = (0.24, 0.34, 0.12)
        draw_segment(canvas, hbuf, cx, 0.02, cx + 0.008, 0.62, 0.006, 0.0022, twig_col, 0.30)
        branchlets = [
            (cx, 0.18, cx - 0.14, 0.40),
            (cx, 0.24, cx + 0.14, 0.45),
            (cx + 0.005, 0.38, cx - 0.15, 0.64),
            (cx + 0.005, 0.42, cx + 0.15, 0.68),
            (cx + 0.008, 0.56, cx - 0.06, 0.80),
            (cx + 0.008, 0.58, cx + 0.07, 0.82),
        ]
        for x0, y0, x1, y1 in branchlets:
            draw_segment(canvas, hbuf, x0, y0, x1, y1, 0.0038, 0.0018, twig_col, 0.28)

        palettes = [
            ((0.12, 0.36, 0.09), (0.24, 0.54, 0.14)),
            ((0.15, 0.42, 0.10), (0.31, 0.62, 0.16)),
            ((0.10, 0.31, 0.08), (0.20, 0.47, 0.12)),
            ((0.18, 0.46, 0.11), (0.37, 0.67, 0.18)),
        ]

        fan_nodes = []
        for x0, y0, x1, y1 in branchlets:
            ang_b = math.atan2(y1 - y0, x1 - x0)
            fan_nodes.append((x0 + (x1 - x0) * 0.55, y0 + (y1 - y0) * 0.55, ang_b, 5))
            fan_nodes.append((x1, y1, ang_b, 6))
        fan_nodes.append((cx, 0.34, math.pi * 0.5, 5))
        fan_nodes.append((cx + 0.005, 0.54, math.pi * 0.5, 6))

        blades = []
        for fx, fy, base_ang, n_blades in fan_nodes:
            for k in range(n_blades):
                spread = ((k / max(1, n_blades - 1)) - 0.5) * 1.65
                ang = base_ang + spread + rng.uniform(-0.14, 0.14)
                llen = rng.uniform(0.115, 0.168)
                lwid = llen * rng.uniform(0.150, 0.195)
                ox = max(u_off + 0.07, min(u_off + 0.43, fx + rng.uniform(-0.012, 0.012)))
                oy = max(0.08, min(0.84, fy + rng.uniform(-0.012, 0.012)))
                blades.append((rng.random(), ox, oy, ang, llen, lwid))

        blades.sort(key=lambda b: b[0])
        for depth, ox, oy, ang, llen, lwid in blades:
            pb, pt = rng.choice(palettes)
            mod = 0.80 + 0.28 * depth + bright_bias
            cb = tuple(min(1.0, c * mod) for c in pb)
            ct = tuple(min(1.0, c * mod) for c in pt)
            draw_leaf_blade(
                canvas, hbuf, ox, oy, ang, llen, lwid, cb, ct,
                curve=rng.uniform(-0.22, 0.22), sharp_tip=1.85, vein_strength=0.18
            )

    paint_bamboo_spray(0.0, bright_bias=-0.03)
    paint_bamboo_spray(0.5, bright_bias=+0.06)

    albedo = dilate_rgb_into_alpha(canvas, iterations=14)
    norm_256 = downsample_2x(height_to_normal_map(hbuf, strength=2.2, wrap_x=False, wrap_y=False))
    nvec = norm_256[:, :, :3] * 2.0 - 1.0
    nlen = np.sqrt(np.sum(nvec * nvec, axis=-1, keepdims=True) + 1e-8)
    norm_256[:, :, :3] = (nvec / nlen) * 0.5 + 0.5
    norm_256[:, :, 3] = 1.0

    r_val = np.clip(0.68 - 0.12 * hbuf, 0.50, 0.78)
    rough_full = np.zeros((H, W, 4), dtype=np.float32)
    rough_full[:, :, :3] = r_val[:, :, None]
    rough_full[:, :, 3] = 1.0
    rough_256 = downsample_2x(rough_full)

    return (
        make_packed_image("LHS_BambooLeaf_Albedo", albedo, has_alpha=True, is_data=False),
        make_packed_image("LHS_BambooLeaf_Normal", norm_256, has_alpha=False, is_data=True),
        make_packed_image("LHS_BambooLeaf_Rough", rough_256, has_alpha=False, is_data=True),
    )


def build_granite_moss_textures():
    """
    2-Panel Unstretched Planar PBR Atlas for Lingnan Granite Outcrop (512x512):
      - Left half  (U in [0.00, 0.50], V in [0.00, 1.00]):
        Crisp coarse-grained weathered Shenzhen granite (warm pale-gray feldspar,
        dark biotite mica flecks, quartz crystal glints, dark rock fissures & warm
        subtle iron-oxide patina!) — zero UV stretching on steep cliff facets!
      - Right half (U in [0.50, 1.00], V in [0.00, 1.00]):
        Deep velvety forest-emerald subtropical mountain moss organically carpeting
        granite top ledges, with exposed dark-gray granite flecks & crevices peeking through!
    """
    W, H = 512, 512
    PW = W // 2  # 256 per panel (each 256x512 -> mapped 1:1 square via U*0.5!)

    def make_granite_panel(seed_base):
        macro = fbm_tileable(PW, H, 5, 10, octaves=4, seed=seed_base + 1)
        cracks1 = fbm_tileable(PW, H, 6, 12, octaves=4, seed=seed_base + 17)
        cracks2 = fbm_tileable(PW, H, 10, 20, octaves=3, seed=seed_base + 29)
        grain = fbm_tileable(PW, H, 32, 64, octaves=3, seed=seed_base + 41)
        speckle = value_noise_tileable(PW, H, 96, 192, seed=seed_base + 53)
        biotite = (value_noise_tileable(PW, H, 80, 160, seed=seed_base + 67) > 0.72).astype(np.float32)
        quartz = (value_noise_tileable(PW, H, 92, 184, seed=seed_base + 79) > 0.80).astype(np.float32)
        lichen = np.clip((fbm_tileable(PW, H, 10, 20, octaves=3, seed=seed_base + 89) - 0.62) * 4.5, 0.0, 1.0)

        crack_a = np.power(np.clip(1.0 - np.abs(cracks1 - 0.5) * 11.0, 0.0, 1.0), 2.2)
        crack_b = np.power(np.clip(1.0 - np.abs(cracks2 - 0.5) * 12.0, 0.0, 1.0), 2.4) * 0.65
        crack_val = np.clip(crack_a + crack_b, 0.0, 1.0)

        ochre = np.clip((macro - 0.50) * 2.2, 0.0, 1.0)
        r = 0.44 + 0.14 * macro + 0.08 * (grain - 0.5) + 0.06 * ochre - 0.22 * biotite + 0.10 * quartz - 0.28 * crack_val
        g = 0.43 + 0.13 * macro + 0.07 * (grain - 0.5) + 0.03 * ochre - 0.22 * biotite + 0.10 * quartz - 0.28 * crack_val
        b = 0.39 + 0.11 * macro + 0.06 * (grain - 0.5) - 0.03 * ochre - 0.20 * biotite + 0.11 * quartz - 0.26 * crack_val

        # Subtle damp moss/lichen streaks inside granite crevices
        crev_moss = np.clip(crack_a * 0.65 + lichen * 0.42, 0.0, 0.55)
        r = r * (1.0 - crev_moss) + 0.16 * crev_moss
        g = g * (1.0 - crev_moss) + 0.26 * crev_moss
        b = b * (1.0 - crev_moss) + 0.11 * crev_moss

        rgb = np.stack([np.clip(r, 0, 1), np.clip(g, 0, 1), np.clip(b, 0, 1)], axis=-1)
        rough = np.clip(0.84 - 0.18 * quartz + 0.10 * crack_val + 0.06 * (speckle - 0.5), 0.56, 0.97)
        height = 0.50 + 0.24 * macro + 0.18 * grain + 0.06 * speckle - 0.48 * crack_val
        return rgb, rough, height

    # Left half: crisp speckled Lingnan granite cliff face
    g_rgb, g_rough, g_height = make_granite_panel(400)

    # Right half: deep velvety forest-emerald subtropical mountain moss over granite ledges!
    b_rgb, b_rough, b_height = make_granite_panel(500)
    moss_macro = fbm_tileable(PW, H, 6, 12, octaves=4, seed=601)
    moss_tuft = fbm_tileable(PW, H, 22, 44, octaves=4, seed=613)
    moss_fine = value_noise_tileable(PW, H, 96, 192, seed=629)

    # 78% lush deep velvety moss + 22% dark damp granite rock patches peeking through!
    moss_cov = np.clip((moss_macro * 0.72 + moss_tuft * 0.48 - 0.28) * 3.2, 0.0, 1.0)
    moss_cov = moss_cov * moss_cov * (3.0 - 2.0 * moss_cov)

    # Authentic deep rich Shenzhen mountain cushion moss (velvety forest emerald!)
    m_r = 0.05 + 0.06 * moss_tuft + 0.03 * moss_fine
    m_g = 0.14 + 0.12 * moss_tuft + 0.05 * moss_fine
    m_b = 0.03 + 0.03 * moss_tuft + 0.02 * moss_fine
    m_rgb = np.stack([np.clip(m_r, 0, 1), np.clip(m_g, 0, 1), np.clip(m_b, 0, 1)], axis=-1)

    top_rgb = (b_rgb * 0.80) * (1.0 - moss_cov[:, :, None]) + m_rgb * moss_cov[:, :, None]
    top_rough = b_rough * (1.0 - moss_cov) + (0.95 + 0.03 * (1.0 - moss_tuft)) * moss_cov
    top_height = b_height * (1.0 - moss_cov) + (0.64 + 0.28 * moss_tuft + 0.10 * moss_fine) * moss_cov

    albedo = np.ones((H, W, 4), dtype=np.float32)
    albedo[:, :PW, :3] = g_rgb
    albedo[:, PW:, :3] = top_rgb

    rough_full = np.ones((H, W, 4), dtype=np.float32)
    rough_full[:, :PW, :3] = g_rough[:, :, None]
    rough_full[:, PW:, :3] = top_rough[:, :, None]
    rough_256 = downsample_2x(rough_full)

    height_full = np.zeros((H, W), dtype=np.float32)
    height_full[:, :PW] = g_height
    height_full[:, PW:] = top_height
    norm = height_to_normal_map(height_full, strength=4.2, wrap_x=False, wrap_y=True)

    return (
        make_packed_image("LHS_Granite_Albedo", albedo, has_alpha=False, is_data=False),
        make_packed_image("LHS_Granite_Normal", norm, has_alpha=False, is_data=True),
        make_packed_image("LHS_Granite_Rough", rough_256, has_alpha=False, is_data=True),
    )


def build_fern_miscanthus_atlas():
    """
    High-res (512x512) Alpha-Cutout MASK atlas for Lianhuashan understory ferns & miscanthus:
      Left panel  (U in [0.00, 0.56]): Lush pinnate subtropical sword/Alsophila fern frond
      Right panel (U in [0.56, 1.00]): Arching mountain miscanthus / silvergrass blades
    """
    W, H = 512, 512
    canvas = np.zeros((H, W, 4), dtype=np.float32)
    hbuf = np.zeros((H, W), dtype=np.float32)

    fcx = 0.28
    draw_segment(canvas, hbuf, fcx, 0.01, fcx, 0.95, 0.009, 0.0022, (0.20, 0.30, 0.10), 0.45)

    n_pairs = 21
    for i in range(n_pairs):
        t = i / (n_pairs - 1)
        y_pos = 0.08 + 0.85 * t
        env = math.sin(math.pi * (t ** 0.72)) * (1.0 - 0.18 * t)
        pinna_len = 0.048 + 0.205 * max(0.0, env)
        pinna_wid = 0.020 + 0.017 * max(0.0, env)
        tilt_up = 0.14 + 0.44 * (t ** 1.2)

        c_base = (0.11 + 0.08 * t, 0.34 + 0.14 * t, 0.08 + 0.03 * t)
        c_tip = (0.20 + 0.13 * t, 0.49 + 0.16 * t, 0.11 + 0.04 * t)

        for side in (-1.0, 1.0):
            ang = (0.0 if side > 0 else math.pi) + side * tilt_up
            yo = y_pos + (0.006 if side > 0 else 0.0)
            draw_leaf_blade(
                canvas, hbuf, fcx + side * 0.003, yo, ang,
                pinna_len, pinna_wid, c_base, c_tip,
                curve=side * (-0.12 - 0.08 * t), sharp_tip=1.65, vein_strength=0.18
            )

    draw_leaf_blade(
        canvas, hbuf, fcx, 0.91, math.pi * 0.5, 0.075, 0.022,
        (0.20, 0.49, 0.12), (0.33, 0.64, 0.17),
        curve=0.0, sharp_tip=1.8, vein_strength=0.14
    )

    mcx = 0.78
    grass_blades = [
        (-0.045,  0.24, 0.84, 0.028, -0.18, (0.15, 0.34, 0.09), (0.48, 0.55, 0.22)),
        (-0.022,  0.11, 0.92, 0.030, -0.10, (0.13, 0.38, 0.09), (0.38, 0.58, 0.18)),
        ( 0.000,  0.01, 0.95, 0.032,  0.03, (0.16, 0.41, 0.10), (0.56, 0.60, 0.26)),
        ( 0.020, -0.10, 0.90, 0.029,  0.12, (0.14, 0.36, 0.09), (0.42, 0.57, 0.19)),
        ( 0.044, -0.23, 0.82, 0.027,  0.20, (0.17, 0.35, 0.10), (0.58, 0.56, 0.28)),
        (-0.030,  0.17, 0.72, 0.026, -0.14, (0.19, 0.43, 0.11), (0.36, 0.60, 0.17)),
        ( 0.032, -0.17, 0.70, 0.026,  0.15, (0.18, 0.42, 0.11), (0.39, 0.61, 0.18)),
    ]
    for dx, ang_off, blen, bwid, crv, cb, ct in grass_blades:
        draw_leaf_blade(
            canvas, hbuf, mcx + dx, 0.02, math.pi * 0.5 + ang_off,
            blen, bwid, cb, ct,
            curve=crv, sharp_tip=2.1, vein_strength=0.22
        )

    albedo = dilate_rgb_into_alpha(canvas, iterations=14)
    norm_256 = downsample_2x(height_to_normal_map(hbuf, strength=2.4, wrap_x=False, wrap_y=False))
    nvec = norm_256[:, :, :3] * 2.0 - 1.0
    nlen = np.sqrt(np.sum(nvec * nvec, axis=-1, keepdims=True) + 1e-8)
    norm_256[:, :, :3] = (nvec / nlen) * 0.5 + 0.5
    norm_256[:, :, 3] = 1.0

    r_val = np.clip(0.68 - 0.12 * hbuf, 0.50, 0.80)
    rough_full = np.zeros((H, W, 4), dtype=np.float32)
    rough_full[:, :, :3] = r_val[:, :, None]
    rough_full[:, :, 3] = 1.0
    rough_256 = downsample_2x(rough_full)

    return (
        make_packed_image("LHS_Fern_Albedo", albedo, has_alpha=True, is_data=False),
        make_packed_image("LHS_Fern_Normal", norm_256, has_alpha=False, is_data=True),
        make_packed_image("LHS_Fern_Rough", rough_256, has_alpha=False, is_data=True),
    )


# ---------------------------------------------------------------------------
# Blender 5.3.0 PBR Material Builder (glTF 2.0 MASK + Green Chlorophyll SSS)
# ---------------------------------------------------------------------------

def create_pbr_material(name, albedo_img, normal_img, rough_img,
                        use_vertex_color=True, double_sided=False,
                        alpha_cutoff=None, normal_strength=1.0,
                        sss_weight=0.0, specular_ior=0.45):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.use_backface_culling = not double_sided

    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (560, 0)

    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (240, 0)
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = specular_ior
    if sss_weight > 0.0 and "Subsurface Weight" in bsdf.inputs:
        bsdf.inputs["Subsurface Weight"].default_value = sss_weight
        # Authentic green leaf chlorophyll subsurface radius (avoids red/orange skin tint!)
        if "Subsurface Radius" in bsdf.inputs:
            bsdf.inputs["Subsurface Radius"].default_value = (0.28, 1.0, 0.18)
        if "Subsurface Scale" in bsdf.inputs:
            bsdf.inputs["Subsurface Scale"].default_value = 0.025
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tex_alb = nodes.new("ShaderNodeTexImage")
    tex_alb.image = albedo_img
    tex_alb.location = (-440, 260)

    if use_vertex_color:
        vcol = nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = "Color"
        vcol.location = (-440, 20)

        mix = nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs[0].default_value = 1.0
        mix.location = (-80, 180)
        links.new(tex_alb.outputs["Color"], mix.inputs[6])
        links.new(vcol.outputs["Color"], mix.inputs[7])
        links.new(mix.outputs[2], bsdf.inputs["Base Color"])
    else:
        links.new(tex_alb.outputs["Color"], bsdf.inputs["Base Color"])

    if alpha_cutoff is not None:
        # Math GREATER_THAN exports cleanly as glTF 2.0 alphaMode="MASK" + alphaCutoff!
        math_a = nodes.new("ShaderNodeMath")
        math_a.operation = "GREATER_THAN"
        math_a.inputs[1].default_value = alpha_cutoff
        math_a.location = (-80, -20)
        links.new(tex_alb.outputs["Alpha"], math_a.inputs[0])
        links.new(math_a.outputs["Value"], bsdf.inputs["Alpha"])

    tex_rough = nodes.new("ShaderNodeTexImage")
    tex_rough.image = rough_img
    tex_rough.location = (-440, -260)
    links.new(tex_rough.outputs["Color"], bsdf.inputs["Roughness"])

    tex_norm = nodes.new("ShaderNodeTexImage")
    tex_norm.image = normal_img
    tex_norm.location = (-440, -520)

    nmap = nodes.new("ShaderNodeNormalMap")
    nmap.inputs["Strength"].default_value = normal_strength
    nmap.location = (-80, -460)
    links.new(tex_norm.outputs["Color"], nmap.inputs["Color"])
    links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    return mat


# ---------------------------------------------------------------------------
# BMesh Organic Modeling Primitives
# ---------------------------------------------------------------------------

def ortho_frame(tangent):
    t = tangent.normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(t.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    b = t.cross(ref).normalized()
    n = b.cross(t).normalized()
    return n, b


def eval_cubic_bezier(p0, p1, p2, p3, steps):
    pts = []
    for i in range(steps + 1):
        t = i / steps
        u = 1.0 - t
        pts.append((u ** 3) * p0 + 3 * (u ** 2) * t * p1 + 3 * u * (t ** 2) * p2 + (t ** 3) * p3)
    return pts


def add_curved_tube(bm, uv_layer, col_layer, pts, radii, sides=7,
                    cap_start=False, cap_end=True,
                    color_fn=None, uv_v_range=(0.0, 1.0), uv_u_repeat=1.0,
                    buttress_fn=None, twist_rate=0.0):
    n_pts = len(pts)
    tangents = []
    for i in range(n_pts):
        if i == 0:
            t = pts[1] - pts[0]
        elif i == n_pts - 1:
            t = pts[-1] - pts[-2]
        else:
            t = pts[i + 1] - pts[i - 1]
        tangents.append(t.normalized() if t.length > 1e-6 else Vector((0, 0, 1)))

    arc = [0.0]
    for i in range(1, n_pts):
        arc.append(arc[-1] + (pts[i] - pts[i - 1]).length)
    total_len = max(arc[-1], 1e-5)

    n_vec, b_vec = ortho_frame(tangents[0])
    rings = []
    ring_vs = []
    v0, v1 = uv_v_range

    for i in range(n_pts):
        if i > 0:
            prev_t = tangents[i - 1]
            cur_t = tangents[i]
            axis = prev_t.cross(cur_t)
            if axis.length > 1e-6:
                angle = math.acos(max(-1.0, min(1.0, prev_t.dot(cur_t))))
                rot = Matrix.Rotation(angle, 3, axis.normalized())
                n_vec = (rot @ n_vec).normalized()
                b_vec = cur_t.cross(n_vec).normalized()
                n_vec = b_vec.cross(cur_t).normalized()

        frac = arc[i] / total_len
        ring_vs.append(v0 + (v1 - v0) * frac)
        ring = []
        r_base = radii[i]
        twist = twist_rate * frac
        for s in range(sides):
            ang = 2.0 * math.pi * s / sides + twist
            r = buttress_fn(r_base, ang, frac, pts[i]) if buttress_fn else r_base
            offset = (math.cos(ang) * n_vec + math.sin(ang) * b_vec) * r
            ring.append(bm.verts.new(pts[i] + offset))
        rings.append(ring)

    for i in range(n_pts - 1):
        r0, r1 = rings[i], rings[i + 1]
        va, vb = ring_vs[i], ring_vs[i + 1]
        fa, fb = arc[i] / total_len, arc[i + 1] / total_len
        for s in range(sides):
            sn = (s + 1) % sides
            ua = (s / sides) * uv_u_repeat
            ub = ((s + 1) / sides) * uv_u_repeat
            try:
                f = bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
            except ValueError:
                continue
            f.smooth = True
            for loop, uv, fr in zip(f.loops, [(ua, va), (ub, va), (ub, vb), (ua, vb)], [fa, fa, fb, fb]):
                loop[uv_layer].uv = uv
                loop[col_layer] = color_fn(loop.vert.co, fr) if color_fn else col_srgb(0.85, 0.85, 0.85)

    if cap_start:
        try:
            f = bm.faces.new(list(reversed(rings[0])))
            for loop in f.loops:
                loop[uv_layer].uv = (0.5, v0)
                loop[col_layer] = color_fn(loop.vert.co, 0.0) if color_fn else col_srgb(0.55, 0.55, 0.55)
        except ValueError:
            pass
    if cap_end:
        try:
            f = bm.faces.new(rings[-1])
            for loop in f.loops:
                loop[uv_layer].uv = (0.5, v1)
                loop[col_layer] = color_fn(loop.vert.co, 1.0) if color_fn else col_srgb(0.82, 0.82, 0.82)
        except ValueError:
            pass


def add_domed_leaf_card(bm, uv_layer, col_layer, origin, fwd_dir, up_dir,
                        width, length, arch_height=0.22, droop=0.14,
                        u_range=(0.0, 0.5), v_range=(0.0, 1.0), color_fn=None):
    """5-vert, 4-tri 3D domed/arched botanical leaf-bough card."""
    fwd = fwd_dir.normalized()
    side = fwd.cross(up_dir)
    if side.length < 1e-4:
        side = fwd.cross(Vector((1.0, 0.0, 0.0)))
    side.normalize()
    up = side.cross(fwd).normalized()

    u0, u1 = u_range
    v0, v1 = v_range
    um, vm = 0.5 * (u0 + u1), 0.5 * (v0 + v1)

    hw = width * 0.5
    p_bl = origin - side * hw
    p_br = origin + side * hw
    p_tl = origin + fwd * length - side * (hw * 0.92) - up * droop
    p_tr = origin + fwd * length + side * (hw * 0.92) - up * droop
    p_mid = origin + fwd * (length * 0.50) + up * arch_height

    v_bl = bm.verts.new(p_bl)
    v_br = bm.verts.new(p_br)
    v_tl = bm.verts.new(p_tl)
    v_tr = bm.verts.new(p_tr)
    v_mid = bm.verts.new(p_mid)

    tris = [
        ((v_bl, v_br, v_mid), ((u0, v0), (u1, v0), (um, vm))),
        ((v_br, v_tr, v_mid), ((u1, v0), (u1, v1), (um, vm))),
        ((v_tr, v_tl, v_mid), ((u1, v1), (u0, v1), (um, vm))),
        ((v_tl, v_bl, v_mid), ((u0, v1), (u0, v0), (um, vm))),
    ]
    for verts, uvs in tris:
        try:
            f = bm.faces.new(verts)
        except ValueError:
            continue
        f.smooth = True
        for loop, uv in zip(f.loops, uvs):
            loop[uv_layer].uv = uv
            loop[col_layer] = color_fn(loop.vert.co) if color_fn else col_srgb(1.0, 1.0, 1.0)


def finalize_bmesh_object(bm, name, material, radial_normal_center=None, radial_blend=0.0):
    mesh = bpy.data.meshes.new(name)
    bm.normal_update()
    bm.to_mesh(mesh)
    bm.free()

    mesh.materials.append(material)

    if radial_normal_center is not None and radial_blend > 0.0:
        mesh.calc_loop_triangles()
        c = radial_normal_center
        normals = []
        for poly in mesh.polygons:
            for li in poly.loop_indices:
                vi = mesh.loops[li].vertex_index
                v = mesh.vertices[vi]
                rad = (v.co - c)
                rad = rad.normalized() if rad.length > 1e-5 else Vector((0.0, 0.0, 1.0))
                rad = (rad + Vector((0.0, 0.0, 0.25))).normalized()
                blended = (v.normal * (1.0 - radial_blend) + rad * radial_blend).normalized()
                normals.append(tuple(blended))
        mesh.normals_split_custom_set(normals)

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def report_mesh_stats(objs):
    stats = {}
    for o in objs:
        mesh = o.data
        mesh.calc_loop_triangles()
        xs = [v.co.x for v in mesh.vertices]
        ys = [v.co.y for v in mesh.vertices]
        zs = [v.co.z for v in mesh.vertices]
        stats[o.name] = {
            "verts": len(mesh.vertices),
            "tris": len(mesh.loop_triangles),
            "materials": len(mesh.materials),
            "width_x": round(max(xs) - min(xs), 3),
            "depth_y": round(max(ys) - min(ys), 3),
            "min_z": round(min(zs), 3),
            "max_z": round(max(zs), 3),
        }
    return stats


def export_forest_glb(asset_objects, filepath):
    os.makedirs(os.path.dirname(os.path.abspath(filepath)), exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    for o in asset_objects:
        o.location = (0.0, 0.0, 0.0)
        o.rotation_euler = (0.0, 0.0, 0.0)
        o.scale = (1.0, 1.0, 1.0)
        o.select_set(True)
    bpy.context.view_layer.objects.active = asset_objects[0]

    bpy.ops.export_scene.gltf(
        filepath=filepath,
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_apply=True,
        export_texcoords=True,
        export_normals=True,
        export_vertex_color="MATERIAL",
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_animations=False,
    )


def verify_glb(glb_path):
    with open(glb_path, "rb") as f:
        magic, version, total_len = struct.unpack("<4sII", f.read(12))
        chunk_len, chunk_type = struct.unpack("<I4s", f.read(8))
        gltf = json.loads(f.read(chunk_len).decode("utf-8"))

    size_mb = os.path.getsize(glb_path) / (1024 * 1024)
    print(f"\n[GLB VERIFY] {glb_path} ({size_mb:.3f} MB)")
    for node in gltf.get("nodes", []):
        if "mesh" not in node:
            continue
        mesh = gltf["meshes"][node["mesh"]]
        prims = mesh["primitives"]
        mat_idx = prims[0]["material"]
        mat_info = gltf["materials"][mat_idx]
        attrs = list(prims[0]["attributes"].keys())
        pos_acc = gltf["accessors"][prims[0]["attributes"]["POSITION"]]
        print(
            f"  Node: {node['name']:26s} | prims={len(prims)} "
            f"| alpha={mat_info.get('alphaMode', 'OPAQUE'):6s} "
            f"| ds={str(mat_info.get('doubleSided', False)):5s} "
            f"| attrs={attrs} "
            f"| Y=[{pos_acc['min'][1]:.3f}, {pos_acc['max'][1]:.3f}]"
        )
    assert size_mb < 3.0, f"GLB size {size_mb:.3f} MB exceeds 3.0 MB budget!"
    return size_mb


def parse_args(default_out):
    import argparse
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=default_out, help="Output GLB file path")
    parser.add_argument("--render", action="store_true", help="Render Cycles showcase image")
    return parser.parse_args(argv)
