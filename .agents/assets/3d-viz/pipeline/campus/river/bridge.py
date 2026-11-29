#!/usr/bin/env python3
"""Atomic Blender pipeline for campus.river.bridge (UT_River_Bridge)."""

import math
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bpy
import bmesh
from mathutils import Vector, Matrix, Euler

from _common import (
    TASK_DIR,
    clear_scene,
    generate_textures,
    build_materials,
    finish_mesh,
    add_box,
    add_cylinder_between,
    add_swept_profile,
    chamfered_rect_profile,
    export_glb,
    report_root_stats,
    parse_cli_args,
    render_single_asset_showcase,
)

DEFAULT_GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/campus/river/bridge.glb")
DEFAULT_RENDER_OUT = os.path.join(TASK_DIR, "outputs/renders/campus/river_bridge_showcase.png")

def deck_z(x):
    """Walkway top elevation: +2.20 m at x=+-16 m, arching smoothly to +3.40 m at x=0."""
    u = max(-1.0, min(1.0, x / 16.0))
    return 2.20 + 1.20 * (1.0 - u * u)


def deck_slope_pitch(x):
    """Pitch angle around Y axis matching dz/dx."""
    dzdx = -2.40 * (x / 256.0)
    return -math.atan(dzdx)


def arch_center(x, side_sign):
    """Twin sculpted inward-canted butterfly parabolic arch centerline."""
    u = x / 15.4
    z = 1.35 + 7.25 * (1.0 - u * u)
    # Subtle inward cant: +-3.08 m at abutments -> +-2.40 m at crown
    y = side_sign * (2.40 + 0.68 * (u * u))
    return Vector((x, y, z))


def build_ut_river_bridge(mats):
    root = bpy.data.objects.new("UT_River_Bridge", None)
    bpy.context.scene.collection.objects.link(root)
    root.location = (0.0, 0.0, 0.0)

    bm_arch = bmesh.new()
    bm_dark = bmesh.new()
    bm_teak = bmesh.new()
    bm_steel = bmesh.new()
    bm_glass = bmesh.new()
    bm_granite = bmesh.new()
    bm_led = bmesh.new()

    # 1. Twin Sculpted White/Silver Parabolic Steel Arch Ribs
    n_arch = 44
    for side in (-1.0, 1.0):
        pts = []
        profs = []
        for i in range(n_arch + 1):
            t = -1.0 + 2.0 * i / n_arch
            x = t * 15.4
            pts.append(arch_center(x, side))
            # Taper gracefully from springings (0.44 x 0.60) to crown (0.32 x 0.42)
            at = abs(t)
            w = 0.32 + 0.12 * (at ** 1.4)
            h = 0.42 + 0.18 * (at ** 1.4)
            profs.append(chamfered_rect_profile(w, h, c=0.06))
        add_swept_profile(bm_arch, pts, profs, cap_ends=True)

    # 2. Overhead Sculptural Arch Wind-Bracing Struts (3 arched transverse oval ribs)
    for xb in (-4.4, 0.0, 4.4):
        pL = arch_center(xb, -1.0)
        pR = arch_center(xb, 1.0)
        strut_pts = []
        strut_profs = []
        for k in range(13):
            s = -1.0 + 2.0 * k / 12.0
            y = pL.y + (pR.y - pL.y) * (0.5 * (s + 1.0))
            # Slight sculptural upward bow at middle
            z = pL.z + 0.24 * (1.0 - s * s)
            strut_pts.append(Vector((xb, y, z)))
            flare = 1.0 + 0.35 * (s * s)
            strut_profs.append(chamfered_rect_profile(0.24 * flare, 0.20 * flare, c=0.05))
        add_swept_profile(bm_arch, strut_pts, strut_profs, cap_ends=True)

    # 3. Under-Deck Curved Steel Box Girder & Side Fascia Beams
    n_deck = 36
    girder_pts = []
    girder_profs = []
    # Trapezoidal shallow box girder beneath deck planks
    belly_prof = [
        (-1.85, -0.58),
        (1.85, -0.58),
        (2.58, -0.18),
        (2.58, -0.05),
        (-2.58, -0.05),
        (-2.58, -0.18),
    ]
    for i in range(n_deck + 1):
        x = -16.0 + 32.0 * i / n_deck
        girder_pts.append(Vector((x, 0.0, deck_z(x))))
        girder_profs.append(belly_prof)
    add_swept_profile(bm_arch, girder_pts, girder_profs, cap_ends=True)

    # Sleek edge fascia beams along y = +-2.76 m (defining exact 5.6 m architectural width)
    for side in (-1.0, 1.0):
        f_pts = []
        f_profs = []
        for i in range(n_deck + 1):
            x = -16.0 + 32.0 * i / n_deck
            f_pts.append(Vector((x, side * 2.74, deck_z(x) - 0.12)))
            f_profs.append(chamfered_rect_profile(0.14, 0.34, c=0.03))
        add_swept_profile(bm_arch, f_pts, f_profs, cap_ends=True)

    # Transverse tapered steel outrigger ribs every 2.0 m supporting cable anchorages
    for xi in range(-14, 15, 2):
        x = float(xi)
        z = deck_z(x) - 0.20
        pitch = deck_slope_pitch(x)
        add_box(bm_arch, (x, 0.0, z), (0.18, 5.75, 0.22), rot_euler=(0.0, pitch, 0.0), bevel_width=0.02)

    # 4. Warm Slatted Teak Timber Walkway Planks (120 real 3D planks!)
    n_planks = 120
    x_start, x_end = -15.85, 15.85
    step_x = (x_end - x_start) / n_planks
    rng_p = random.Random(1234)
    for i in range(n_planks):
        x = x_start + (i + 0.5) * step_x
        z = deck_z(x) - 0.025
        pitch = deck_slope_pitch(x)
        plank_dx = step_x - 0.026
        add_box(
            bm_teak,
            (x, 0.0, z),
            (plank_dx, 5.04, 0.055),
            rot_euler=(0.0, pitch, 0.0),
            bevel_width=0.006,
            uv_offset=(rng_p.uniform(0.0, 1.0), rng_p.uniform(0.0, 1.0)),
            uv_scale=0.35,
        )

    # Flush brushed-steel edge drainage/trim strips along walkway borders
    for side in (-1.0, 1.0):
        t_pts = [Vector((-16.0 + 32.0 * i / n_deck, side * 2.57, deck_z(-16.0 + 32.0 * i / n_deck) + 0.005))
                 for i in range(n_deck + 1)]
        t_profs = [chamfered_rect_profile(0.11, 0.04, c=0.008) for _ in range(n_deck + 1)]
        add_swept_profile(bm_steel, t_pts, t_profs, cap_ends=True)

    # 5. Vertical Stainless Suspender Cables + Machined Turnbuckle Anchor Sockets
    cable_xs = [-12.5, -10.0, -7.5, -5.0, -2.5, 0.0, 2.5, 5.0, 7.5, 10.0, 12.5]
    for xc in cable_xs:
        zd = deck_z(xc) - 0.14
        for side in (-1.0, 1.0):
            top = arch_center(xc, side) - Vector((0.0, 0.0, 0.18))
            bot = Vector((xc, side * 2.74, zd))
            # Taut stainless cable
            add_cylinder_between(bm_steel, bot, top, 0.024, 0.024, segments=10, cap_ends=True)
            # Bottom turnbuckle collar + deck anchor boss
            dir_v = (top - bot).normalized()
            add_cylinder_between(bm_steel, bot, bot + dir_v * 0.42, 0.062, 0.048, segments=10, cap_ends=True)
            add_cylinder_between(bm_steel, top - dir_v * 0.34, top + dir_v * 0.05, 0.052, 0.068, segments=10, cap_ends=True)

    # 6. Architectural Steel & Tempered Glass Side Balustrades + Teak Top Handrails
    rail_h = 1.12
    post_xs = [-16.0 + 2.0 * k for k in range(17)]
    for side in (-1.0, 1.0):
        y_rail = side * 2.66
        # Stanchion posts
        for xp in post_xs:
            zb = deck_z(xp)
            add_box(bm_steel, (xp, y_rail, zb + rail_h * 0.5), (0.065, 0.065, rail_h), bevel_width=0.008)
            # Base flange plate
            add_box(bm_steel, (xp, y_rail, zb + 0.015), (0.14, 0.14, 0.03), bevel_width=0.005)

        # Continuous arched warm teak top handrail
        hr_pts = [Vector((-16.0 + 32.0 * i / n_deck, y_rail, deck_z(-16.0 + 32.0 * i / n_deck) + rail_h + 0.025))
                  for i in range(n_deck + 1)]
        hr_profs = [chamfered_rect_profile(0.11, 0.065, c=0.015) for _ in range(n_deck + 1)]
        add_swept_profile(bm_teak, hr_pts, hr_profs, cap_ends=True)

        # Lower brushed stainless tie-rail
        lr_pts = [Vector((-16.0 + 32.0 * i / n_deck, y_rail, deck_z(-16.0 + 32.0 * i / n_deck) + 0.13))
                  for i in range(n_deck + 1)]
        lr_profs = [chamfered_rect_profile(0.045, 0.035, c=0.006) for _ in range(n_deck + 1)]
        add_swept_profile(bm_steel, lr_pts, lr_profs, cap_ends=True)

        # Tempered architectural glass infill panels between stanchions
        for k in range(len(post_xs) - 1):
            x0, x1 = post_xs[k] + 0.05, post_xs[k + 1] - 0.05
            z0_lo, z0_hi = deck_z(x0) + 0.16, deck_z(x0) + rail_h - 0.05
            z1_lo, z1_hi = deck_z(x1) + 0.16, deck_z(x1) + rail_h - 0.05
            th = 0.014
            v_f = [
                bm_glass.verts.new((x0, y_rail - th, z0_lo)),
                bm_glass.verts.new((x1, y_rail - th, z1_lo)),
                bm_glass.verts.new((x1, y_rail - th, z1_hi)),
                bm_glass.verts.new((x0, y_rail - th, z0_hi)),
            ]
            v_b = [
                bm_glass.verts.new((x0, y_rail + th, z0_lo)),
                bm_glass.verts.new((x1, y_rail + th, z1_lo)),
                bm_glass.verts.new((x1, y_rail + th, z1_hi)),
                bm_glass.verts.new((x0, y_rail + th, z0_hi)),
            ]
            bm_glass.faces.new(v_f)
            bm_glass.faces.new(list(reversed(v_b)))
            for j in range(4):
                nj = (j + 1) % 4
                bm_glass.faces.new([v_f[j], v_b[j], v_b[nj], v_f[nj]])

            # Stainless glass spider clamps
            for xc_cl in (x0 + 0.05, x1 - 0.05):
                zc = deck_z(xc_cl)
                for zh in (0.30, 0.92):
                    add_box(bm_steel, (xc_cl, y_rail, zc + zh), (0.06, 0.055, 0.055), bevel_width=0.006)

    # 7. Stone Abutments, Deep 10m Submerged Caissons, Thrust Pedestals & Approach Steps (both ends)
    for end_sign in (-1.0, 1.0):
        # Upper granite abutment pier block (from waterline collar -2.60 m up to deck landing +2.20 m)
        ax = end_sign * 16.35
        add_box(bm_granite, (ax, 0.0, -0.20), (2.70, 7.10, 4.80), bevel_width=0.06, uv_scale=0.25)
        # Subtle waterline stepped fender collar (-2.70 m to -1.95 m)
        add_box(bm_granite, (ax, 0.0, -2.325), (3.00, 7.40, 0.75), bevel_width=0.05, uv_scale=0.25)
        # Deep submerged granite foundation caisson shaft extending cleanly down to z = -12.20 m
        add_box(bm_granite, (ax, 0.0, -7.35), (3.16, 7.56, 9.70), bevel_width=0.06, uv_scale=0.22)
        # Deep 10m riverbed stepped plinth footing (-12.20 m to -11.00 m)
        add_box(bm_granite, (ax, 0.0, -11.60), (3.80, 8.20, 1.20), bevel_width=0.06, uv_scale=0.22)
        # Top granite coping slab
        add_box(bm_granite, (ax, 0.0, 2.24), (2.90, 7.30, 0.16), bevel_width=0.03, uv_scale=0.25)

        # Twin slanted granite arch-thrust saddles neatly seated on abutment shoulders
        for side in (-1.0, 1.0):
            add_box(
                bm_granite,
                (end_sign * 15.42, side * 2.98, 1.18),
                (1.25, 0.86, 1.28),
                rot_euler=(0.0, end_sign * 0.42, 0.0),
                bevel_width=0.04,
                uv_scale=0.28,
            )

        # Granite approach stairs descending from z = +2.20 m down to z = 0.0 m
        n_steps = 11
        step_run = 0.34
        step_rise = 2.20 / n_steps
        for s in range(n_steps):
            sx = end_sign * (17.70 + (s + 0.5) * step_run)
            top_z = 2.20 - (s + 1) * step_rise
            h_col = top_z + 0.50  # extend down into embankment ground
            add_box(bm_granite, (sx, 0.0, top_z - h_col * 0.5), (step_run + 0.02, 5.20, h_col),
                    bevel_width=0.015, uv_scale=0.28)

        # Granite cheek walls flanking the approach stairs + stainless stair handrails
        stair_len = n_steps * step_run
        cx_mid = end_sign * (17.70 + stair_len * 0.5)
        for side in (-1.0, 1.0):
            # Sloped cheek wall built as 4 clean stepped blocks for architectural crispness
            for seg in range(4):
                f0 = seg / 4.0
                f1 = (seg + 1) / 4.0
                sx = end_sign * (17.70 + 0.5 * (f0 + f1) * stair_len)
                top_z = 2.55 - f0 * 1.80
                h_wall = top_z + 0.55
                add_box(bm_granite, (sx, side * 2.86, top_z - h_wall * 0.5),
                        (stair_len * 0.255, 0.46, h_wall), bevel_width=0.025, uv_scale=0.28)

            # Seamless landing handrail bridging deck end (x=+-16.0) to stair top (x=+-17.65)
            p_deck_end = Vector((end_sign * 16.00, side * 2.66, 2.20 + rail_h))
            p_top = Vector((end_sign * 17.65, side * 2.66, 2.20 + rail_h))
            p_bot = Vector((end_sign * (17.70 + stair_len), side * 2.66, 1.05))
            add_cylinder_between(bm_steel, p_deck_end, p_top, 0.028, 0.028, segments=10, cap_ends=True)
            add_cylinder_between(bm_steel, (end_sign * 16.00, side * 2.66, 2.20 + 0.56),
                                 (end_sign * 17.65, side * 2.66, 2.20 + 0.56), 0.014, 0.014, segments=8)
            add_cylinder_between(bm_steel, (end_sign * 17.65, side * 2.66, 2.20),
                                 p_top, 0.026, 0.026, segments=8)
            # Stainless sloping stair handrail
            add_cylinder_between(bm_steel, p_top, p_bot, 0.026, 0.026, segments=10, cap_ends=True)
            # 3 vertical posts for stair handrail
            for f in (0.35, 0.68, 0.96):
                px = p_top.x + (p_bot.x - p_top.x) * f
                pz_top = p_top.z + (p_bot.z - p_top.z) * f
                add_cylinder_between(bm_steel, (px, side * 2.66, pz_top - 1.05),
                                     (px, side * 2.66, pz_top), 0.022, 0.022, segments=8)

    # 8. Sleek Modern Bridge Deck LED Bollards (5 per side = 10 bollards)
    bollard_xs = [-12.0, -6.0, 0.0, 6.0, 12.0]
    for xb in bollard_xs:
        zb = deck_z(xb)
        for side in (-1.0, 1.0):
            yb = side * 2.38
            # Charcoal anodized aluminum housing
            add_box(bm_dark, (xb, yb, zb + 0.38), (0.14, 0.14, 0.76), bevel_width=0.015)
            # Hooded top cap
            add_box(bm_dark, (xb, yb, zb + 0.78), (0.17, 0.17, 0.045), bevel_width=0.008)
            # Recessed warm LED light diffuser band (facing walkway inward + sides)
            add_box(bm_led, (xb, yb - side * 0.055, zb + 0.64), (0.10, 0.045, 0.14), bevel_width=0.005)
            add_box(bm_led, (xb, yb, zb + 0.64), (0.148, 0.08, 0.06), bevel_width=0.004)

    # Finalize child meshes under UT_River_Bridge
    finish_mesh(bm_arch, "UT_River_Bridge_ArchSteel", mats["arch_steel"], parent=root, uv_box_scale=0.25, smooth=True)
    finish_mesh(bm_dark, "UT_River_Bridge_Bollards", mats["dark_steel"], parent=root, uv_box_scale=0.5, smooth=False)
    finish_mesh(bm_teak, "UT_River_Bridge_TeakDeck", mats["teak"], parent=root, uv_box_scale=0.0, smooth=False)
    finish_mesh(bm_steel, "UT_River_Bridge_Stainless", mats["stainless"], parent=root, uv_box_scale=0.5, smooth=True)
    finish_mesh(bm_glass, "UT_River_Bridge_Glass", mats["glass"], parent=root, uv_box_scale=0.5, smooth=False)
    finish_mesh(bm_granite, "UT_River_Bridge_Granite", mats["granite"], parent=root, uv_box_scale=0.0, smooth=False)
    finish_mesh(bm_led, "UT_River_Bridge_LED", mats["led_warm"], parent=root, uv_box_scale=0.5, smooth=False)
    return root


def main():
    glb_out, do_render, render_out = parse_cli_args(DEFAULT_GLB_OUT, DEFAULT_RENDER_OUT)
    clear_scene()
    tex = generate_textures()
    mats = build_materials(tex)

    bridge_root = build_ut_river_bridge(mats)
    report_root_stats(bridge_root)
    export_glb(glb_out)

    if do_render:
        render_single_asset_showcase([bridge_root], render_out)


if __name__ == "__main__":
    main()
