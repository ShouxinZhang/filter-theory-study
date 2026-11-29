#!/usr/bin/env python3
"""Atomic Blender pipeline for campus.flora.water_lily (UT_Flora_WaterLily)."""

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

DEFAULT_GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/campus/flora/water_lily.glb")
DEFAULT_RENDER_OUT = os.path.join(TASK_DIR, "outputs/renders/campus/flora_water_lily_showcase.png")

def build_waterlily_atlas():
    """
    512x512 RGBA Single-Material Atlas for UT_Flora_WaterLily:
      - Top-Left     (U [0.00..0.50], V [0.50..1.00]): Glossy deep-emerald lily pad (radial veins + subtle bronze rim)
      - Bottom-Left  (U [0.00..0.50], V [0.00..0.50]): Vibrant jade-olive marbled lily pad variation
      - Top-MidRight (U [0.50..0.75], V [0.50..1.00]): Sculpted blush-pink lotus/water-lily petal
      - Top-FarRight (U [0.75..1.00], V [0.50..1.00]): Sculpted creamy-white water-lily petal
      - Bottom-Right (U [0.50..1.00], V [0.00..0.50]): Golden saffron stamen crown & amber lotus receptacle
    """
    W, H = 512, 512
    canvas = np.zeros((H, W, 4), dtype=np.float32)
    rough_val = np.full((H, W), 0.44, dtype=np.float32)

    noise_pad = fbm_tileable(W, H, 10, 10, octaves=4, seed=501)
    fine_pad = fbm_tileable(W, H, 26, 26, octaves=3, seed=509)

    def paint_lily_pad(y0, y1, x0, x1, col_ctr, col_mid, col_rim, mottle_tint):
        ph, pw = y1 - y0, x1 - x0
        ys = np.linspace(-1.0, 1.0, ph, dtype=np.float32)[:, None]
        xs = np.linspace(-1.0, 1.0, pw, dtype=np.float32)[None, :]
        r = np.hypot(xs, ys)
        ang = np.arctan2(ys, xs)

        n_loc = noise_pad[y0:y1, x0:x1]
        f_loc = fine_pad[y0:y1, x0:x1]

        # Subtle organic wavy lily pad rim (fits cleanly inside polygon so alpha draws a razor-smooth circle!)
        rim_r = 0.86 + 0.024 * np.sin(ang * 9.0 + 0.4) + 0.014 * np.cos(ang * 15.0)
        # Sharp V-shaped radial cleft at angle ~ 0 (right side)
        ang_abs = np.abs(ang)
        notch_half = 0.22 * (1.0 - 0.35 * np.exp(-r * 3.0))
        in_notch = (ang_abs < notch_half) & (r > 0.04)
        notch_edge = np.clip((ang_abs - notch_half) * r * pw * 0.45, 0.0, 1.0)
        rim_edge = np.clip((rim_r - r) * pw * 0.42, 0.0, 1.0)
        alpha = np.where(r <= 0.05, 1.0, np.minimum(rim_edge, np.where(in_notch, 0.0, notch_edge)))

        # Crisp dichotomously-branching radial lily-pad veins
        v1 = np.power(np.maximum(0.0, np.cos(ang * 14.0)), 14.0) * (1.0 - 0.35 * r)
        v2 = np.power(np.maximum(0.0, np.cos(ang * 28.0 + 0.3)), 16.0) * np.clip((r - 0.32) / 0.5, 0.0, 1.0) * 0.65
        vein = np.clip(v1 + v2, 0.0, 1.0)

        t_mid = np.clip(r / 0.72, 0.0, 1.0)
        t_rim = np.clip((r - 0.68) / 0.20, 0.0, 1.0)
        mottle = np.clip((n_loc - 0.55) * 2.2, 0.0, 1.0) * 0.35

        rgb = np.empty((ph, pw, 3), dtype=np.float32)
        for c in range(3):
            base = col_ctr[c] * (1.0 - t_mid) + col_mid[c] * t_mid
            base = base * (1.0 - t_rim) + col_rim[c] * t_rim
            base = base * (1.0 - mottle) + mottle_tint[c] * mottle
            vein_col = (0.28, 0.54, 0.18)[c]
            rgb[:, :, c] = np.clip(base * (0.92 + 0.14 * f_loc) + vein * 0.26 * (vein_col - base), 0.0, 1.0)

        canvas[y0:y1, x0:x1, :3] = rgb
        canvas[y0:y1, x0:x1, 3] = alpha
        # Glossy waxy water-repellent lily pad surface (low roughness ~0.20-0.32!)
        rough_val[y0:y1, x0:x1] = np.clip(0.20 + 0.10 * f_loc + 0.08 * vein, 0.18, 0.38)

    hw, hh = W // 2, H // 2
    # Pad A: Rich deep glossy emerald with subtle bronze-olive outer lip
    paint_lily_pad(
        hh, H, 0, hw,
        col_ctr=(0.09, 0.32, 0.12),
        col_mid=(0.05, 0.23, 0.09),
        col_rim=(0.14, 0.22, 0.08),
        mottle_tint=(0.11, 0.36, 0.13),
    )
    # Pad B: Vibrant sunlit jade-emerald with warm burgundy-bronze rim hint
    paint_lily_pad(
        0, hh, 0, hw,
        col_ctr=(0.12, 0.38, 0.13),
        col_mid=(0.07, 0.29, 0.10),
        col_rim=(0.20, 0.19, 0.10),
        mottle_tint=(0.15, 0.26, 0.11),
    )

    # --- Sculpted Lotus / Water-Lily Petals (Top-Right split into Pink & Cream-White) ---
    def paint_lotus_petal(y0, y1, x0, x1, col_base, col_mid, col_tip):
        ph, pw = y1 - y0, x1 - x0
        v = np.linspace(0.0, 1.0, ph, dtype=np.float32)[:, None]       # 0 = base, 1 = pointed tip
        u = np.linspace(-1.0, 1.0, pw, dtype=np.float32)[None, :]      # -1..1 across petal width

        # Graceful boat-shaped pointed lotus petal silhouette
        half_w = 0.86 * np.sin(np.pi * np.power(np.clip(v, 0.0, 1.0), 0.72)) * (1.0 - 0.12 * v)
        sdf = half_w - np.abs(u)
        alpha = np.clip(sdf * pw * 0.35, 0.0, 1.0)
        # Keep petal base solidly attached inside UV [0.04..0.96]
        alpha *= np.clip((v - 0.02) * 30.0, 0.0, 1.0) * np.clip((0.98 - v) * 30.0, 0.0, 1.0)

        # Delicate parallel longitudinal translucent petal striation veins
        striation = 0.5 + 0.5 * np.cos(u * 26.0 * np.pi / np.maximum(half_w, 0.25))
        t1 = np.clip(v * 2.1, 0.0, 1.0)
        t2 = np.clip((v - 0.45) * 1.9, 0.0, 1.0)
        rgb = np.empty((ph, pw, 3), dtype=np.float32)
        for c in range(3):
            col_v = col_base[c] * (1.0 - t1) + col_mid[c] * t1
            col_v = col_v * (1.0 - t2) + col_tip[c] * t2
            rgb[:, :, c] = np.clip(col_v * (0.94 + 0.08 * striation), 0.0, 1.0)

        canvas[y0:y1, x0:x1, :3] = rgb
        canvas[y0:y1, x0:x1, 3] = alpha
        rough_val[y0:y1, x0:x1] = 0.42

    q3_mid = hw + hw // 2
    # Blush-pink lotus petal (warm ivory-cream base -> rich blush-rose -> vivid lotus-pink tip!)
    paint_lotus_petal(
        hh, H, hw, q3_mid,
        col_base=(0.99, 0.94, 0.78),
        col_mid=(0.96, 0.56, 0.72),
        col_tip=(0.86, 0.20, 0.46),
    )
    # Creamy-white water-lily petal (pale sunlit lemon-cream base -> luminous pearl-white tip!)
    paint_lotus_petal(
        hh, H, q3_mid, W,
        col_base=(0.98, 0.90, 0.60),
        col_mid=(0.98, 0.96, 0.90),
        col_tip=(1.00, 0.98, 0.99),
    )

    # --- Bottom-Right (U [0.50..1.00], V [0.00..0.50]): Golden Stamen Crown Tuft ---
    rng = random.Random(522)
    # Warm golden receptacle base + 22 radiating golden stamen filaments with saffron tips
    draw_floret(
        canvas, 0.75, 0.14, radius=0.11, n_petals=9, rot_rad=0.2,
        col_center=(0.82, 0.52, 0.04),
        col_mid=(0.98, 0.76, 0.10),
        col_tip=(1.00, 0.88, 0.24),
        eye_col=(0.88, 0.62, 0.08), eye_ratio=0.45, petal_sharpness=0.4
    )
    for k in range(21):
        frac = k / 20.0
        ang = math.radians(18.0 + 144.0 * frac)
        x0 = 0.75 + (frac - 0.5) * 0.14
        y0 = 0.08
        slen = rng.uniform(0.24, 0.34)
        x1 = x0 + math.cos(ang) * slen * 0.72
        y1 = y0 + math.sin(ang) * slen
        draw_segment(canvas, x0, y0, x1, y1, 0.0085, (0.98, 0.76, 0.10))
        # Plump saffron-gold pollen anther tip
        draw_floret(
            canvas, x1, y1, radius=0.020, n_petals=4, rot_rad=ang,
            col_center=(0.96, 0.56, 0.04),
            col_mid=(1.00, 0.80, 0.12),
            col_tip=(1.00, 0.92, 0.28),
            eye_col=(1.00, 0.94, 0.42), eye_ratio=0.35, petal_sharpness=0.35
        )
    rough_val[:hh, hw:] = 0.60

    # Dilate every independent sub-panel cleanly so zero green/pink/gold cross-bleed!
    canvas[hh:, :hw, :] = dilate_rgb_into_alpha(canvas[hh:, :hw, :], iterations=16)
    canvas[:hh, :hw, :] = dilate_rgb_into_alpha(canvas[:hh, :hw, :], iterations=16)
    canvas[hh:, hw:q3_mid, :] = dilate_rgb_into_alpha(canvas[hh:, hw:q3_mid, :], iterations=16)
    canvas[hh:, q3_mid:, :] = dilate_rgb_into_alpha(canvas[hh:, q3_mid:, :], iterations=16)
    canvas[:hh, hw:, :] = dilate_rgb_into_alpha(canvas[:hh, hw:, :], iterations=16)

    rough = np.zeros((H, W, 4), dtype=np.float32)
    rough[:, :, :3] = rough_val[:, :, None]
    rough[:, :, 3] = 1.0

    luma = 0.299 * canvas[:, :, 0] + 0.587 * canvas[:, :, 1] + 0.114 * canvas[:, :, 2]
    norm = height_to_normal_map(luma * canvas[:, :, 3], strength=1.5)

    return (
        make_packed_image("UT_WaterLily_Albedo", canvas, has_alpha=True, is_data=False),
        make_packed_image("UT_WaterLily_Normal", downsample_2x(norm), has_alpha=False, is_data=True),
        make_packed_image("UT_WaterLily_Rough", downsample_2x(rough), has_alpha=False, is_data=True),
    )


def add_notched_lily_pad(bm, uv_layer, col_layer, cx, cy, radius, rot_rad,
                         pad_panel=0, z_lift=0.002, rng=None):
    """
    Build a sculpted 3D notched lily pad (10 angular wedges x 2 concentric rings = 30 tris)
    with a crisp V-shaped cleft and gently upturned glossy rim catching sunlight.
    Outer UVs extend to the full pad cell so the alpha mask cuts a razor-smooth organic rim!
    """
    n_seg = 10
    notch_half = math.radians(11.0)
    span = 2.0 * math.pi - 2.0 * notch_half

    # Atlas UV center for Pad 0 (top-left) or Pad 1 (bottom-left)
    u_ctr = 0.25
    v_ctr = 0.75 if pad_panel == 0 else 0.25
    uv_r = 0.244

    v_center = bm.verts.new(Vector((cx, cy, z_lift)))
    inner_ring = []
    outer_ring = []
    inner_uvs = []
    outer_uvs = []

    for i in range(n_seg + 1):
        local_ang = notch_half + span * (i / n_seg)
        world_ang = rot_rad + local_ang
        rim_wobble = 1.0 + 0.03 * math.sin(local_ang * 5.0 + rot_rad)
        rim_curl = z_lift + 0.015 + 0.005 * math.sin(local_ang * 3.0 + rot_rad)

        r_in = radius * 0.56
        r_out = radius * 1.08 * rim_wobble
        v_in = bm.verts.new(Vector((cx + math.cos(world_ang) * r_in,
                                    cy + math.sin(world_ang) * r_in,
                                    z_lift + 0.004)))
        v_out = bm.verts.new(Vector((cx + math.cos(world_ang) * r_out,
                                     cy + math.sin(world_ang) * r_out,
                                     rim_curl)))
        inner_ring.append(v_in)
        outer_ring.append(v_out)
        inner_uvs.append((u_ctr + math.cos(local_ang) * uv_r * 0.54,
                          v_ctr + math.sin(local_ang) * uv_r * 0.54))
        outer_uvs.append((u_ctr + math.cos(local_ang) * uv_r * 0.99,
                          v_ctr + math.sin(local_ang) * uv_r * 0.99))

    tint_shift = rng.uniform(0.92, 1.05) if rng else 1.0
    c_ctr = col_srgb(0.84 * tint_shift, 0.90 * tint_shift, 0.84 * tint_shift)
    c_mid = col_srgb(0.94 * tint_shift, 0.99 * tint_shift, 0.93 * tint_shift)
    c_rim = col_srgb(min(1.0, 0.98 * tint_shift), min(1.0, 1.02 * tint_shift), min(1.0, 0.94 * tint_shift))

    for i in range(n_seg):
        # Inner triangle (8 tris)
        try:
            f_in = bm.faces.new((v_center, inner_ring[i], inner_ring[i + 1]))
            f_in.smooth = True
            for loop, uv, col in zip(
                f_in.loops,
                [(u_ctr, v_ctr), inner_uvs[i], inner_uvs[i + 1]],
                [c_ctr, c_mid, c_mid],
            ):
                loop[uv_layer].uv = uv
                loop[col_layer] = col
        except ValueError:
            pass

        # Outer upturned rim quad (8 quads = 16 tris)
        try:
            f_out = bm.faces.new((inner_ring[i], outer_ring[i], outer_ring[i + 1], inner_ring[i + 1]))
            f_out.smooth = True
            for loop, uv, col in zip(
                f_out.loops,
                [inner_uvs[i], outer_uvs[i], outer_uvs[i + 1], inner_uvs[i + 1]],
                [c_mid, c_rim, c_rim, c_mid],
            ):
                loop[uv_layer].uv = uv
                loop[col_layer] = col
        except ValueError:
            pass


def add_sculpted_waterlily_blossom(bm, uv_layer, col_layer, cx, cy, scale=1.0,
                                   is_pink=True, rot_offset=0.0):
    """
    Sculpt a genuine 3D multi-petal lotus/water-lily blossom (~84 tris):
      - Outer ring: 6 wide-opening cupped petals
      - Mid ring:   6 mid-cupped petals (staggered 30°)
      - Inner ring: 5 upright tulip-cupped petals
      - Center:     3 crossed golden saffron stamen crowns!
    """
    u_rng = (0.51, 0.74) if is_pink else (0.76, 0.99)
    v_rng = (0.52, 0.98)
    u0, u1 = u_rng
    v0, v1 = v_rng
    um = 0.5 * (u0 + u1)
    vm = 0.5 * (v0 + v1)

    def add_cupped_petal(az, tilt_rad, p_len, p_wid, cup_h, base_r, base_z, ao_base):
        ca, sa = math.cos(az), math.sin(az)
        rad_dir = Vector((ca, sa, 0.0))
        tan_dir = Vector((-sa, ca, 0.0))
        up_dir = Vector((0.0, 0.0, 1.0))

        # Direction along tilted petal spine
        spine = (rad_dir * math.sin(tilt_rad) + up_dir * math.cos(tilt_rad)).normalized()
        p_norm = (up_dir * math.sin(tilt_rad) - rad_dir * math.cos(tilt_rad)).normalized()

        origin = Vector((cx + ca * base_r, cy + sa * base_r, base_z))
        # 6-vert, 4-tri sculpted cupped boat petal (base left/right -> mid left/ctr/right -> pointed tip)
        v_bl = bm.verts.new(origin - tan_dir * (p_wid * 0.24))
        v_br = bm.verts.new(origin + tan_dir * (p_wid * 0.24))
        mid_c = origin + spine * (p_len * 0.54)
        v_ml = bm.verts.new(mid_c - tan_dir * (p_wid * 0.50) + p_norm * cup_h)
        v_mc = bm.verts.new(mid_c - p_norm * (cup_h * 0.35))
        v_mr = bm.verts.new(mid_c + tan_dir * (p_wid * 0.50) + p_norm * cup_h)
        v_tip = bm.verts.new(origin + spine * p_len + p_norm * (cup_h * 0.65))

        c_b = col_srgb(ao_base, ao_base * 0.98, ao_base * 0.94)
        c_m = col_srgb(min(1.0, ao_base + 0.14), min(1.0, ao_base + 0.13), min(1.0, ao_base + 0.13))
        c_t = col_srgb(1.0, 1.0, 1.0)

        tris = [
            ((v_bl, v_mc, v_ml), [(u0 + 0.04, v0), (um, vm), (u0, vm)], [c_b, c_m, c_m]),
            ((v_bl, v_br, v_mc), [(u0 + 0.04, v0), (u1 - 0.04, v0), (um, vm)], [c_b, c_b, c_m]),
            ((v_br, v_mr, v_mc), [(u1 - 0.04, v0), (u1, vm), (um, vm)], [c_b, c_m, c_m]),
            ((v_ml, v_mc, v_tip), [(u0, vm), (um, vm), (um, v1)], [c_m, c_m, c_t]),
            ((v_mc, v_mr, v_tip), [(um, vm), (u1, vm), (um, v1)], [c_m, c_m, c_t]),
        ]
        for verts, uvs, cols in tris:
            try:
                f = bm.faces.new(verts)
                f.smooth = True
                for loop, uv, col in zip(f.loops, uvs, cols):
                    loop[uv_layer].uv = uv
                    loop[col_layer] = col
            except ValueError:
                pass

    # Outer petal whorl (6 petals, opening low over water)
    for k in range(6):
        az = rot_offset + (2.0 * math.pi * k / 6.0)
        add_cupped_petal(az, math.radians(66.0), 0.155 * scale, 0.072 * scale,
                         0.014 * scale, 0.022 * scale, 0.020, ao_base=0.80)

    # Middle petal whorl (6 petals, staggered 30°, graceful chalice angle)
    for k in range(6):
        az = rot_offset + math.radians(30.0) + (2.0 * math.pi * k / 6.0)
        add_cupped_petal(az, math.radians(44.0), 0.145 * scale, 0.068 * scale,
                         0.016 * scale, 0.018 * scale, 0.026, ao_base=0.86)

    # Inner petal whorl (5 upright cupped petals opening slightly wider to reveal golden stamens!)
    for k in range(5):
        az = rot_offset + math.radians(12.0) + (2.0 * math.pi * k / 5.0)
        add_cupped_petal(az, math.radians(31.0), 0.118 * scale, 0.056 * scale,
                         0.015 * scale, 0.018 * scale, 0.032, ao_base=0.90)

    # Golden saffron stamen crown in center: 3 crossed flared quads (6 tris)
    st_r = 0.062 * scale
    st_h = 0.104 * scale
    for k in range(3):
        az = rot_offset + (math.pi * k / 3.0)
        dx, dy = math.cos(az) * st_r, math.sin(az) * st_r
        v00 = bm.verts.new(Vector((cx - dx * 0.65, cy - dy * 0.65, 0.028)))
        v10 = bm.verts.new(Vector((cx + dx * 0.65, cy + dy * 0.65, 0.028)))
        v11 = bm.verts.new(Vector((cx + dx * 1.15, cy + dy * 1.15, 0.028 + st_h)))
        v01 = bm.verts.new(Vector((cx - dx * 1.15, cy - dy * 1.15, 0.028 + st_h)))
        try:
            f = bm.faces.new((v00, v10, v11, v01))
            f.smooth = True
            for loop, uv in zip(f.loops, [(0.52, 0.03), (0.98, 0.03), (0.98, 0.48), (0.52, 0.48)]):
                loop[uv_layer].uv = uv
                loop[col_layer] = col_srgb(1.0, 0.98, 0.92)
        except ValueError:
            pass


def build_waterlily(mat):
    rng = random.Random(202603)
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.float_color.new("Color")

    # 8 organically clustered notched glossy emerald lily pads spanning ~1.60 m wide
    # (cx, cy, radius, rot_deg, pad_panel, z_lift)
    pad_specs = [
        (-0.34,  0.22, 0.27,  24, 0, 0.002),
        ( 0.26,  0.28, 0.28, 148, 1, 0.003),
        (-0.46, -0.18, 0.25, 210, 1, 0.002),
        ( 0.04, -0.34, 0.29,  88, 0, 0.004),
        ( 0.48, -0.14, 0.26, 312, 0, 0.002),
        (-0.08,  0.48, 0.22, 265, 1, 0.003),
        ( 0.44,  0.34, 0.20, 190, 0, 0.001),
        (-0.22, -0.44, 0.21,  45, 1, 0.003),
    ]
    for cx, cy, rad, rot_deg, panel, zl in pad_specs:
        add_notched_lily_pad(
            bm, uv_layer, col_layer, cx, cy, rad, math.radians(rot_deg),
            pad_panel=panel, z_lift=zl, rng=rng
        )

    # 3 Sculpted multi-petal lotus/water-lily blossoms (2 blush-pink + 1 creamy-white)
    add_sculpted_waterlily_blossom(bm, uv_layer, col_layer, -0.04,  0.04, scale=1.08, is_pink=True,  rot_offset=0.25)
    add_sculpted_waterlily_blossom(bm, uv_layer, col_layer,  0.24, -0.10, scale=0.92, is_pink=False, rot_offset=1.10)
    add_sculpted_waterlily_blossom(bm, uv_layer, col_layer, -0.26, -0.12, scale=0.84, is_pink=True,  rot_offset=2.15)

    # Normalize horizontal footprint to ~1.60 m wide and strictly rest on z = 0
    xs = [v.co.x for v in bm.verts]
    ys = [v.co.y for v in bm.verts]
    zs = [v.co.z for v in bm.verts]
    cur_w = max(max(xs) - min(xs), max(ys) - min(ys), 1e-4)
    cx = 0.5 * (max(xs) + min(xs))
    cy = 0.5 * (max(ys) + min(ys))
    min_z = min(zs)
    sx = 1.60 / cur_w
    for v in bm.verts:
        v.co.x = (v.co.x - cx) * sx
        v.co.y = (v.co.y - cy) * sx
        v.co.z = max(0.0, v.co.z - min_z)

    return finalize_bmesh_object(bm, "UT_Flora_WaterLily", mat, radial_normal_center=None)


def main():
    glb_out, do_render, render_out = parse_cli_args(DEFAULT_GLB_OUT, DEFAULT_RENDER_OUT)
    clear_scene()

    lily_alb, lily_norm, lily_rough = build_waterlily_atlas()
    lily_mat = create_flora_material(
        "UT_Mat_Flora_WaterLily", lily_alb, lily_norm, lily_rough,
        alpha_cutoff=0.45, normal_strength=0.52, sss_weight=0.18, specular_ior=0.56,
    )

    lily_obj = build_waterlily(lily_mat)
    objs = [lily_obj]
    stats = report_mesh_stats(objs)
    for k, v in stats.items():
        print(f"  {k:24s}: {v}")

    export_flora_glb(objs, glb_out)
    verify_glb(glb_out)

    if do_render:
        render_single_asset_showcase(objs, render_out)


if __name__ == "__main__":
    main()
