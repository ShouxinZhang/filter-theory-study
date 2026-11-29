#!/usr/bin/env python3
"""Build CHESS_Prop_ChessClock: Monumental Classical Mechanical Chess Clock (W=14.0m, H=9.50m, D=5.20m)."""

import math
import os
import sys
import bpy
import bmesh
from mathutils import Vector, Matrix

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import (
    TASK_DIR,
    clear_scene,
    generate_textures,
    build_materials,
    make_mesh_object,
    add_box,
    add_lathe,
    add_cylinder_between,
    add_torus,
    add_ring_annulus,
    finalize_asset,
    parse_args,
)

GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/chess/props/chess_clock.glb")
BLEND_OUT = os.path.join(TASK_DIR, "pipeline/blend/chess_clock.blend")
RENDER_OUT = os.path.join(TASK_DIR, "outputs/renders/chess/chess_clock_showcase.png")


def _add_clock_face_assembly(
    cx,
    cz,
    y_front,
    hour_val,
    min_val,
    sec_val,
    flag_tilt_deg,
    bm_brass_polished,
    bm_brass_brushed,
    bm_brass_dark,
    bm_dial,
    bm_dial_inner,
    bm_hands,
    bm_flag,
):
    """Build a huge recessed analog clock face centered at (cx, y_front, cz) facing -Y."""
    # Helper: revolve profile along Y axis (clock normal is -Y)
    def add_lathe_y(bm, prof_yr, sides=48, cap_front=True, cap_back=True):
        rings = []
        for y, r in prof_yr:
            rr = max(r, 1e-4)
            ring = []
            for i in range(sides):
                ang = (2.0 * math.pi * i) / sides
                ring.append(bm.verts.new((cx + math.cos(ang) * rr, y, cz + math.sin(ang) * rr)))
            rings.append(ring)
        for k in range(len(rings) - 1):
            r0, r1 = rings[k], rings[k + 1]
            for i in range(sides):
                j = (i + 1) % sides
                bm.faces.new((r0[i], r0[j], r1[j], r1[i]))
        if cap_back and rings:
            bm.faces.new(list(reversed(rings[0])))
        if cap_front and rings:
            bm.faces.new(rings[-1])

    # 1. Stepped Outer Polished Brass Bezel Ring (protruding proudly in front of cabinet face y_front)
    # Cabinet front face is at y_front; dial sits cleanly in front of cabinet at y_front - 0.05
    # and deep brass bezel extends out to y_front - 0.40 (strictly inside D=5.20m plinth!)
    bezel_prof = [
        (y_front + 0.04, 2.54),
        (y_front - 0.24, 2.54),
        (y_front - 0.36, 2.46),
        (y_front - 0.42, 2.34),
        (y_front - 0.36, 2.22),
        (y_front - 0.08, 2.16),
        (y_front - 0.02, 2.12),
    ]
    add_lathe_y(bm_brass_polished, bezel_prof, sides=56, cap_front=False, cap_back=False)

    # Secondary inner dark-bronze shadow ring inside the deep bezel recess
    inner_bezel_prof = [
        (y_front - 0.32, 2.24),
        (y_front - 0.06, 2.16),
        (y_front - 0.04, 2.08),
    ]
    add_lathe_y(bm_brass_dark, inner_bezel_prof, sides=48, cap_front=False, cap_back=False)

    # 12 decorative brass mounting screws around outer bezel flange
    for i in range(12):
        ang = (2.0 * math.pi * i) / 12.0
        sx = cx + math.cos(ang) * 2.43
        sz = cz + math.sin(ang) * 2.43
        add_cylinder_between(
            bm_brass_dark,
            (sx, y_front - 0.32, sz),
            (sx, y_front - 0.41, sz),
            r0=0.055,
            r1=0.038,
            segments=10,
        )

    # 2. Recessed Ivory Enamel Dial Face & Subtle Inner Chapter Disc (strictly in front of cabinet wall!)
    y_dial = y_front - 0.06
    add_lathe_y(bm_dial, [(y_dial + 0.04, 2.16), (y_dial, 2.16)], sides=56, cap_front=True, cap_back=True)
    add_lathe_y(bm_dial_inner, [(y_dial + 0.01, 1.38), (y_dial - 0.018, 1.38)], sides=48, cap_front=True, cap_back=False)

    # Thin brass decorative chapter rings on the dial
    add_torus(bm_brass_brushed, (cx, y_dial - 0.012, cz), major_r=2.04, minor_r=0.022, major_segs=56, minor_segs=8, axis="Y")
    add_torus(bm_brass_brushed, (cx, y_dial - 0.018, cz), major_r=1.38, minor_r=0.020, major_segs=48, minor_segs=8, axis="Y")

    # 3. Crisp 3D Hour Ticks (12) + Minute Ticks (48)
    for k in range(60):
        # Clockwise from 12 o'clock (+Z): angle = pi/2 - k * 2pi/60
        # Looking from -Y toward +Y: +X is right, +Z is up!
        ang = math.pi * 0.5 - (2.0 * math.pi * k) / 60.0
        dx = math.cos(ang)
        dz = math.sin(ang)
        is_cardinal = (k % 15 == 0)
        is_hour = (k % 5 == 0)

        if is_cardinal:
            r_mid = 1.74
            length = 0.44
            width = 0.145
            depth = 0.055
            bm_target = bm_hands
        elif is_hour:
            r_mid = 1.78
            length = 0.34
            width = 0.095
            depth = 0.045
            bm_target = bm_hands
        else:
            r_mid = 1.91
            length = 0.14
            width = 0.036
            depth = 0.028
            bm_target = bm_brass_dark

        tx = cx + dx * r_mid
        tz = cz + dz * r_mid
        # Rotate around Y so local X aligns with radial (dx, dz):
        # For Euler(0, ry, 0), local +X -> (cos(ry), 0, -sin(ry)) -> set ry = -ang
        add_box(
            bm_target,
            center=(tx, y_dial - depth * 0.5, tz),
            size=(length, depth, width),
            rot_euler=(0.0, -ang, 0.0),
            bevel=0.008 if is_hour else 0.0,
        )

    # 4. Classic Red Tournament Flag hanging near 11:55..12:00
    # Pivot pin sits just left of 12 o'clock (around 11:57, r = 1.50)
    piv_ang = math.pi * 0.5 + math.radians(10.0)  # slightly left of 12 o'clock
    px = cx + math.cos(piv_ang) * 1.48
    pz = cz + math.sin(piv_ang) * 1.48
    y_flag = y_dial - 0.055

    # Flag hangs downward from pivot, tilted by flag_tilt_deg
    tilt_rad = math.radians(flag_tilt_deg)
    # Build flag arm + classic tapered crimson pennant trapezoid
    flag_len = 0.58
    f_dx = math.sin(tilt_rad)
    f_dz = -math.cos(tilt_rad)
    # Flag pennant center
    fx = px + f_dx * (flag_len * 0.52)
    fz = pz + f_dz * (flag_len * 0.52)
    add_box(
        bm_flag,
        center=(fx, y_flag, fz),
        size=(0.28, 0.040, flag_len),
        rot_euler=(0.0, tilt_rad, 0.0),
        bevel=0.010,
    )
    # Bottom flared tip of red flag
    tip_x = px + f_dx * (flag_len * 0.88)
    tip_z = pz + f_dz * (flag_len * 0.88)
    add_box(
        bm_flag,
        center=(tip_x, y_flag, tip_z),
        size=(0.36, 0.044, 0.22),
        rot_euler=(0.0, tilt_rad, 0.0),
        bevel=0.010,
    )
    # Brass pivot rivet holding the red flag
    add_cylinder_between(
        bm_brass_polished,
        (px, y_dial, pz),
        (px, y_flag - 0.045, pz),
        r0=0.052,
        r1=0.042,
        segments=12,
    )

    # 5. Ornate 3D Clock Hands (Hour, Minute, Second + Center Cap)
    def add_hand(bm_target, angle_rad, length_fwd, length_tail, width, depth, y_pos, spade=False):
        dx = math.cos(angle_rad)
        dz = math.sin(angle_rad)
        mid = 0.5 * (length_fwd - length_tail)
        total_len = length_fwd + length_tail
        hx = cx + dx * mid
        hz = cz + dz * mid
        add_box(
            bm_target,
            center=(hx, y_pos, hz),
            size=(total_len, depth, width),
            rot_euler=(0.0, -angle_rad, 0.0),
            bevel=0.010,
        )
        if spade:
            # Diamond spade tip near end of hand
            sx = cx + dx * (length_fwd * 0.78)
            sz = cz + dz * (length_fwd * 0.78)
            add_box(
                bm_target,
                center=(sx, y_pos, sz),
                size=(width * 2.1, depth * 1.1, width * 2.1),
                rot_euler=(0.0, -(angle_rad + math.pi * 0.25), 0.0),
                bevel=0.012,
            )

    hour_ang = math.pi * 0.5 - 2.0 * math.pi * ((hour_val % 12) + min_val / 60.0) / 12.0
    min_ang = math.pi * 0.5 - 2.0 * math.pi * (min_val / 60.0)
    sec_ang = math.pi * 0.5 - 2.0 * math.pi * (sec_val / 60.0)

    add_hand(bm_hands, hour_ang, length_fwd=1.22, length_tail=0.32, width=0.145, depth=0.045, y_pos=y_dial - 0.11, spade=True)
    add_hand(bm_hands, min_ang, length_fwd=1.78, length_tail=0.40, width=0.105, depth=0.040, y_pos=y_dial - 0.17, spade=False)
    add_hand(bm_brass_polished, sec_ang, length_fwd=1.68, length_tail=0.44, width=0.040, depth=0.025, y_pos=y_dial - 0.22, spade=False)

    # Turned polished brass center spindle & cap nut
    cap_prof = [
        (y_dial + 0.01, 0.20),
        (y_dial - 0.18, 0.18),
        (y_dial - 0.25, 0.15),
        (y_dial - 0.30, 0.07),
    ]
    add_lathe_y(bm_brass_polished, cap_prof, sides=24)


def build_chess_clock(mats):
    root = bpy.data.objects.new("CHESS_Prop_ChessClock", None)
    bpy.context.scene.collection.objects.link(root)

    bm_mahogany = bmesh.new()
    bm_marble = bmesh.new()
    bm_brass_brushed = bmesh.new()
    bm_brass_polished = bmesh.new()
    bm_brass_dark = bmesh.new()
    bm_rubber = bmesh.new()
    bm_dial = bmesh.new()
    bm_dial_inner = bmesh.new()
    bm_hands = bmesh.new()
    bm_flag = bmesh.new()

    # ------------------------------------------------------------------
    # 1. Stepped Architectural Base Plinth (Z = 0.000 .. 0.98 m, exact 14.00 x 5.20 m)
    # ------------------------------------------------------------------
    # Dark rubber/bronze ground shoe footprint: W=14.00m, D=5.20m exact!
    add_box(bm_rubber, center=(0.0, 0.0, 0.070), size=(14.00, 5.20, 0.140), bevel=0.030)
    # Lower mahogany stepped plinth
    add_box(bm_mahogany, center=(0.0, 0.0, 0.350), size=(13.86, 5.06, 0.440), bevel=0.060)
    # Lower brass plinth molding lip
    add_box(bm_brass_brushed, center=(0.0, 0.0, 0.590), size=(13.64, 4.88, 0.060), bevel=0.015)
    # Carrara marble architectural inlay waist band
    add_box(bm_marble, center=(0.0, 0.0, 0.680), size=(13.52, 4.78, 0.140), bevel=0.020)
    # Upper brass plinth molding lip
    add_box(bm_brass_brushed, center=(0.0, 0.0, 0.770), size=(13.64, 4.88, 0.060), bevel=0.015)
    # Upper mahogany plinth shoulder
    add_box(bm_mahogany, center=(0.0, 0.0, 0.890), size=(13.40, 4.64, 0.200), bevel=0.050)

    # ------------------------------------------------------------------
    # 2. Main Beveled Mahogany Cabinet Body (Z = 0.96 .. 7.72 m)
    # ------------------------------------------------------------------
    cab_w, cab_d, cab_h = 13.06, 4.30, 6.76
    cab_cz = 0.96 + cab_h * 0.5  # 4.34 m
    add_box(bm_mahogany, center=(0.0, 0.0, cab_cz), size=(cab_w, cab_d, cab_h), bevel=0.14, bevel_segs=3)

    # Proud front architectural pilasters (left, center divider, right)
    for px in (-6.12, 0.0, 6.12):
        pw = 0.72 if px != 0.0 else 0.64
        add_box(bm_mahogany, center=(px, -cab_d * 0.5 - 0.08, cab_cz), size=(pw, 0.26, cab_h - 0.12), bevel=0.05)
        # Subtle brass vertical flute strip inlaid into each pilaster
        add_box(bm_brass_brushed, center=(px, -cab_d * 0.5 - 0.20, cab_cz), size=(0.10, 0.05, cab_h - 0.95), bevel=0.012)

    # Front top & bottom horizontal mahogany frame rails
    add_box(bm_mahogany, center=(0.0, -cab_d * 0.5 - 0.06, 7.42), size=(cab_w - 0.12, 0.22, 0.52), bevel=0.05)
    add_box(bm_mahogany, center=(0.0, -cab_d * 0.5 - 0.06, 1.32), size=(cab_w - 0.12, 0.22, 0.62), bevel=0.05)

    # Side panels (X = ±6.53) with recessed decorative mahogany frames & heavy brass carrying rings
    for sx in (-1.0, 1.0):
        x_wall = sx * (cab_w * 0.5)
        # Vertical & horizontal side frame moldings
        for sy in (-1.55, 1.55):
            add_box(bm_mahogany, center=(x_wall + sx * 0.06, sy, cab_cz), size=(0.18, 0.42, cab_h - 0.40), bevel=0.04)
        for sz in (1.42, 7.26):
            add_box(bm_mahogany, center=(x_wall + sx * 0.06, 0.0, sz), size=(0.18, 3.52, 0.42), bevel=0.04)
        # Heavy cast-brass side handle mount plate + hanging ring
        add_box(bm_brass_brushed, center=(x_wall + sx * 0.07, 0.0, 4.45), size=(0.16, 1.45, 0.65), bevel=0.03)
        add_torus(bm_brass_polished, (x_wall + sx * 0.22, 0.0, 4.10), major_r=0.42, minor_r=0.065, major_segs=28, minor_segs=10, axis="X")

    # Back face (+Y) with twin recessed brass time-set winding dials & inspection plate
    y_back = cab_d * 0.5
    add_box(bm_brass_dark, center=(0.0, y_back + 0.04, 4.40), size=(9.80, 0.10, 4.60), bevel=0.03)
    for bx in (-3.25, 3.25):
        # Brass winding bezel + T-bar key
        add_cylinder_between(bm_brass_brushed, (bx, y_back + 0.05, 4.55), (bx, y_back + 0.26, 4.55), r0=0.88, r1=0.78, segments=28)
        add_box(bm_brass_polished, center=(bx, y_back + 0.34, 4.55), size=(1.15, 0.14, 0.24), bevel=0.03)

    # ------------------------------------------------------------------
    # 3. Crown Cornice & Top Deck (Z = 7.72 .. 8.40 m)
    # ------------------------------------------------------------------
    add_box(bm_brass_brushed, center=(0.0, 0.0, 7.79), size=(13.30, 4.54, 0.14), bevel=0.03)
    add_box(bm_mahogany, center=(0.0, 0.0, 8.08), size=(13.72, 4.90, 0.46), bevel=0.09, bevel_segs=3)
    add_box(bm_brass_polished, center=(0.0, 0.0, 8.34), size=(13.48, 4.68, 0.08), bevel=0.02)
    # Top deck landing platform at Z = 8.40 m
    add_box(bm_mahogany, center=(0.0, 0.0, 8.38), size=(13.20, 4.42, 0.06), bevel=0.02)

    # ------------------------------------------------------------------
    # 4. 8 Heavy Brushed Brass Corner Brackets + Front Nameplate Cartouche
    # ------------------------------------------------------------------
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            cx = sx * (cab_w * 0.5 + 0.02)
            cy = sy * (cab_d * 0.5 + 0.02)
            for bz in (1.42, 7.26):
                # Corner L-wrap bracket wings along X and Y
                add_box(
                    bm_brass_brushed,
                    center=(cx - sx * 0.46, cy, bz),
                    size=(1.04, 0.18, 0.88),
                    bevel=0.025,
                )
                add_box(
                    bm_brass_brushed,
                    center=(cx, cy - sy * 0.46, bz),
                    size=(0.18, 1.04, 0.88),
                    bevel=0.025,
                )
                # Corner rivets
                for dz in (-0.28, 0.28):
                    add_cylinder_between(
                        bm_brass_polished,
                        (cx - sx * 0.72, cy, bz + dz),
                        (cx - sx * 0.72, cy + sy * 0.13, bz + dz),
                        r0=0.055,
                        r1=0.038,
                        segments=10,
                    )
                    add_cylinder_between(
                        bm_brass_polished,
                        (cx, cy - sy * 0.72, bz + dz),
                        (cx + sx * 0.13, cy - sy * 0.72, bz + dz),
                        r0=0.055,
                        r1=0.038,
                        segments=10,
                    )

    # Central front ornamental brass nameplate plaque (bottom center)
    add_box(bm_brass_polished, center=(0.0, -cab_d * 0.5 - 0.19, 1.32), size=(3.10, 0.10, 0.46), bevel=0.025)
    add_box(bm_brass_dark, center=(0.0, -cab_d * 0.5 - 0.23, 1.32), size=(2.82, 0.05, 0.30), bevel=0.012)
    for rx in (-1.34, 1.34):
        for rz in (1.20, 1.44):
            add_cylinder_between(
                bm_brass_polished,
                (rx, -cab_d * 0.5 - 0.22, rz),
                (rx, -cab_d * 0.5 - 0.29, rz),
                r0=0.038,
                r1=0.026,
                segments=10,
            )

    # ------------------------------------------------------------------
    # 5. Twin Huge Recessed Analog Clock Faces (X = ±3.18 m, Z = 4.55 m)
    # ------------------------------------------------------------------
    y_clock_front = -cab_d * 0.5 - 0.04
    # Left Clock: 11:57:42 (flag tilted up slightly by minute hand — classic time trouble!)
    _add_clock_face_assembly(
        cx=-3.18,
        cz=4.55,
        y_front=y_clock_front,
        hour_val=11,
        min_val=57.2,
        sec_val=42,
        flag_tilt_deg=-18.0,
        bm_brass_polished=bm_brass_polished,
        bm_brass_brushed=bm_brass_brushed,
        bm_brass_dark=bm_brass_dark,
        bm_dial=bm_dial,
        bm_dial_inner=bm_dial_inner,
        bm_hands=bm_hands,
        bm_flag=bm_flag,
    )
    # Right Clock: 11:42:15 (flag hanging vertically at rest)
    _add_clock_face_assembly(
        cx=+3.18,
        cz=4.55,
        y_front=y_clock_front,
        hour_val=11,
        min_val=42.0,
        sec_val=15,
        flag_tilt_deg=0.0,
        bm_brass_polished=bm_brass_polished,
        bm_brass_brushed=bm_brass_brushed,
        bm_brass_dark=bm_brass_dark,
        bm_dial=bm_dial,
        bm_dial_inner=bm_dial_inner,
        bm_hands=bm_hands,
        bm_flag=bm_flag,
    )

    # ------------------------------------------------------------------
    # 6. Two Giant Climbable Top Brass Plunger Buttons (Z = 8.40 .. 9.50 m EXACT!)
    # ------------------------------------------------------------------
    # Central brass seesaw rocker bridge housing between the two plungers
    add_box(bm_brass_brushed, center=(0.0, 0.0, 8.53), size=(3.10, 1.35, 0.24), bevel=0.04)
    add_box(bm_brass_dark, center=(0.0, 0.0, 8.67), size=(2.60, 0.72, 0.08), bevel=0.02)

    # Left plunger (depressed: top Z = 9.04 m), Right plunger (popped UP: top Z = 9.500 m exact!)
    plunger_specs = [
        (-3.18, 9.040),
        (+3.18, 9.500),
    ]
    for px, top_z in plunger_specs:
        # Heavy stepped brass mounting collar bolted to top deck (Z = 8.40 .. 8.70)
        collar_prof = [
            (8.39, 1.72),
            (8.48, 1.70),
            (8.54, 1.56),
            (8.66, 1.52),
            (8.70, 1.32),
        ]
        add_lathe(bm_brass_brushed, collar_prof, center_xy=(px, 0.0), sides=40)

        # 12 perimeter mounting bolts around collar flange
        for i in range(12):
            ang = (2.0 * math.pi * i) / 12.0
            bx = px + math.cos(ang) * 1.62
            by = math.sin(ang) * 1.62
            add_cylinder_between(bm_brass_polished, (bx, by, 8.46), (bx, by, 8.56), r0=0.065, r1=0.048, segments=8)

        # Vertical turned brass piston stem
        stem_top = top_z - 0.22
        add_lathe(
            bm_brass_dark,
            [(8.66, 1.14), (stem_top, 1.14)],
            center_xy=(px, 0.0),
            sides=36,
        )
        # Decorative stem rings when raised high
        if stem_top > 8.90:
            for tz in (8.88, 9.06):
                add_torus(bm_brass_polished, (px, 0.0, tz), major_r=1.15, minor_r=0.032, major_segs=36, minor_segs=8)

        # Giant broad climbable polished-brass mushroom plunger cap
        cap_prof = [
            (stem_top - 0.02, 1.16),
            (stem_top + 0.04, 1.46),
            (top_z - 0.06, 1.50),
            (top_z - 0.015, 1.44),
            (top_z, 1.34),  # Flat climbable top plateau strictly at top_z!
        ]
        add_lathe(bm_brass_polished, cap_prof, center_xy=(px, 0.0), sides=44)

        # Concentric anti-slip dark-bronze grip rings inlaid flush on the climbable top plateau (max Z = top_z exact!)
        add_ring_annulus(bm_brass_dark, center_z=top_z - 0.007, r_inner=0.95, r_outer=1.14, thickness=0.014, sides=40, center_xy=(px, 0.0))
        add_ring_annulus(bm_brass_dark, center_z=top_z - 0.007, r_inner=0.48, r_outer=0.64, thickness=0.014, sides=36, center_xy=(px, 0.0))

    make_mesh_object("Clock_MahoganyCabinet", bm_mahogany, mats["mahogany"], parent=root, smooth=True, uv_scale=0.18)
    make_mesh_object("Clock_MarbleInlay", bm_marble, mats["carrara_marble"], parent=root, smooth=True, uv_scale=0.35)
    make_mesh_object("Clock_BrassBrushed", bm_brass_brushed, mats["brass_brushed"], parent=root, smooth=True, uv_scale=0.35)
    make_mesh_object("Clock_BrassPolished", bm_brass_polished, mats["brass_polished"], parent=root, smooth=True, uv_scale=0.40)
    make_mesh_object("Clock_BrassDark", bm_brass_dark, mats["brass_dark"], parent=root, smooth=True, uv_scale=0.40)
    make_mesh_object("Clock_RubberBase", bm_rubber, mats["rubber_dark"], parent=root, smooth=False, uv_scale=0.25)
    make_mesh_object("Clock_DialFaces", bm_dial, mats["clock_dial"], parent=root, smooth=True, uv_scale=0.5)
    make_mesh_object("Clock_DialInner", bm_dial_inner, mats["clock_dial_inner"], parent=root, smooth=True, uv_scale=0.5)
    make_mesh_object("Clock_HandsAndTicks", bm_hands, mats["clock_hand_black"], parent=root, smooth=False, uv_scale=1.0)
    make_mesh_object("Clock_RedFlags", bm_flag, mats["flag_red"], parent=root, smooth=True, uv_scale=1.0)

    return root


def main():
    args = parse_args(GLB_OUT)
    clear_scene()
    tex = generate_textures()
    mats = build_materials(tex)
    root = build_chess_clock(mats)

    finalize_asset(
        root=root,
        blend_path=BLEND_OUT,
        glb_path=args.out,
        render_path=RENDER_OUT,
        do_render=args.render,
        cam_pos=(10.5, -18.5, 7.6),
        cam_target=(0.0, 0.0, 4.65),
        lens=44.0,
    )


if __name__ == "__main__":
    main()
