#!/usr/bin/env python3
"""Build CHESS_Prop_Ladder: Brass & Walnut Parkour Climbing Ladder (H=5.60m, W=0.95m)."""

import math
import os
import sys
import bpy
import bmesh

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import (
    TASK_DIR,
    clear_scene,
    generate_textures,
    build_materials,
    make_mesh_object,
    add_lathe,
    add_cylinder_between,
    add_curved_tube,
    add_torus,
    finalize_asset,
    parse_args,
)

GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/chess/props/ladder.glb")
BLEND_OUT = os.path.join(TASK_DIR, "pipeline/blend/chess_ladder.blend")
RENDER_OUT = os.path.join(TASK_DIR, "outputs/renders/chess/ladder_showcase.png")


def build_ladder(mats):
    root = bpy.data.objects.new("CHESS_Prop_Ladder", None)
    bpy.context.scene.collection.objects.link(root)

    rail_x = 0.415  # 2 * (0.415 + 0.060 ferrule) = 0.950 m exact width
    rail_r = 0.044

    bm_walnut = bmesh.new()
    bm_brass_brushed = bmesh.new()
    bm_brass_polished = bmesh.new()
    bm_brass_dark = bmesh.new()
    bm_rubber = bmesh.new()

    # 1. Twin Turned Walnut Side Rails + Bottom Rubber Shoes + Brass Ferrules + Top Curved Hooks
    for sx in (-1.0, 1.0):
        cx = sx * rail_x

        # Non-slip vulcanized rubber foot pad (Z = 0.000 .. 0.040)
        foot_profile = [
            (0.000, 0.056),
            (0.012, 0.060),  # Outer width = 2*(0.415+0.060) = 0.950m exact
            (0.036, 0.058),
            (0.042, 0.052),
        ]
        add_lathe(bm_rubber, foot_profile, center_xy=(cx, 0.0), sides=24)

        # Heavy lower brass ferrule sleeve (Z = 0.040 .. 0.240)
        bot_ferrule = [
            (0.040, 0.054),
            (0.052, 0.060),
            (0.075, 0.059),
            (0.088, 0.051),
            (0.215, 0.049),
            (0.228, 0.053),
            (0.240, 0.048),
        ]
        add_lathe(bm_brass_polished, bot_ferrule, center_xy=(cx, 0.0), sides=24)

        # Turned walnut side rail (Z = 0.235 .. 5.180) with subtle lathe decorative rings
        walnut_profile = [
            (0.235, 0.045),
            (0.270, 0.048),
            (0.300, 0.044),
            # Mid-lower turned medallion collar
            (1.740, 0.044),
            (1.765, 0.050),
            (1.790, 0.042),
            (1.815, 0.051),
            (1.840, 0.044),
            # Mid-upper turned medallion collar
            (3.400, 0.044),
            (3.425, 0.050),
            (3.450, 0.042),
            (3.475, 0.051),
            (3.500, 0.044),
            # Upper neck taper into brass sleeve
            (5.120, 0.044),
            (5.150, 0.048),
            (5.180, 0.045),
        ]
        add_lathe(bm_walnut, walnut_profile, center_xy=(cx, 0.0), sides=24)

        # Decorative brass bands on the two walnut mid-collars
        for mz in (1.790, 3.450):
            add_torus(bm_brass_brushed, (cx, 0.0, mz), major_r=0.047, minor_r=0.007, major_segs=24, minor_segs=8)

        # Upper brass sleeve ferrule (Z = 5.175 .. 5.340)
        top_ferrule = [
            (5.175, 0.048),
            (5.190, 0.053),
            (5.205, 0.049),
            (5.305, 0.048),
            (5.325, 0.053),
            (5.345, 0.042),
            (5.365, 0.028),
        ]
        add_lathe(bm_brass_polished, top_ferrule, center_xy=(cx, 0.0), sides=24)

        # Top Curved Brass Shepherd's-Crook Hook (reaches exact Z_max = 5.600 m!)
        # Curves backward (+Y in Blender, which is -Z behind the ladder in glTF)
        hook_r = 0.022
        arch_r = 0.140
        arch_cz = 5.438  # 5.438 + 0.140 + 0.022 = 5.600 m exact!
        arch_cy = arch_r  # starts tangent to vertical at Y=0, arches to Y=2*arch_r=0.280
        hook_pts = [(cx, 0.0, 5.355), (cx, 0.0, arch_cz)]
        n_arc = 18
        for k in range(1, n_arc + 1):
            # angle from pi (Y=0, Z=arch_cz) over pi/2 (top apex) to -0.18*pi (hook drop)
            ang = math.pi - (k / float(n_arc)) * (1.18 * math.pi)
            hy = arch_cy + math.cos(ang) * arch_r
            hz = arch_cz + math.sin(ang) * arch_r
            hook_pts.append((cx, hy, hz))
        # Short vertical drop + outward lip at hook tip
        tip_y = hook_pts[-1][1]
        tip_z = hook_pts[-1][2]
        hook_pts.append((cx, tip_y + 0.015, tip_z - 0.055))
        add_curved_tube(bm_brass_polished, hook_pts, hook_r, segments=14, cap_start=True, cap_end=True)

        # Turned brass ball finial at hook tip
        fin_y = tip_y + 0.018
        fin_z = tip_z - 0.068
        fin_prof = []
        for k in range(9):
            a = -0.5 * math.pi + (math.pi * k) / 8.0
            fin_prof.append((fin_z + math.sin(a) * 0.032, max(0.003, math.cos(a) * 0.032)))
        add_lathe(bm_brass_polished, fin_prof, center_xy=(cx, fin_y), sides=16)

        # Hook reinforcement gusset collar
        add_torus(bm_brass_brushed, (cx, 0.0, 5.360), major_r=0.030, minor_r=0.008, major_segs=18, minor_segs=8)

    # 2. 16 Anti-Slip Ribbed Brass Rungs (spacing = 0.33 m, Z = 0.30 .. 5.25 m)
    n_rungs = 16
    rung_z0 = 0.30
    rung_spacing = 0.33
    inner_half = rail_x - rail_r + 0.006  # penetrates slightly into walnut rail

    for i in range(n_rungs):
        rz = rung_z0 + i * rung_spacing

        # Main brushed brass rung core
        add_cylinder_between(
            bm_brass_brushed,
            (-inner_half, 0.0, rz),
            (inner_half, 0.0, rz),
            r0=0.019,
            r1=0.019,
            segments=16,
            cap_ends=True,
        )

        # Left & right turned brass mounting flanges gripping the walnut rails
        for sx in (-1.0, 1.0):
            x_rail_in = sx * (rail_x - rail_r + 0.002)
            x_flange = sx * (rail_x - rail_r - 0.032)
            add_cylinder_between(
                bm_brass_polished,
                (x_rail_in, 0.0, rz),
                (x_flange, 0.0, rz),
                r0=0.030,
                r1=0.025,
                segments=16,
                cap_ends=True,
            )
            # Outer domed brass through-bolt cap on outside of walnut rail
            x_out0 = sx * (rail_x + rail_r - 0.004)
            x_out1 = sx * (rail_x + rail_r + 0.013)
            add_cylinder_between(
                bm_brass_polished,
                (x_out0, 0.0, rz),
                (x_out1, 0.0, rz),
                r0=0.020,
                r1=0.011,
                segments=12,
                cap_ends=True,
            )

        # 11 Anti-slip raised ribbed grip rings across climbing span (dark bronze for crisp visual contrast)
        n_ribs = 11
        rib_span = 0.56
        for k in range(n_ribs):
            rx = -rib_span * 0.5 + (rib_span * k) / (n_ribs - 1)
            add_cylinder_between(
                bm_brass_dark,
                (rx - 0.012, 0.0, rz),
                (rx + 0.012, 0.0, rz),
                r0=0.0245,
                r1=0.0245,
                segments=16,
                cap_ends=True,
            )

    # 3. Four structural brass tension tie-rods beneath rungs #0, #5, #10, #15
    for idx in (0, 5, 10, 15):
        tz = rung_z0 + idx * rung_spacing - 0.068
        add_cylinder_between(
            bm_brass_dark,
            (-rail_x - 0.052, 0.0, tz),
            (rail_x + 0.052, 0.0, tz),
            r0=0.0085,
            r1=0.0085,
            segments=10,
            cap_ends=True,
        )
        for sx in (-1.0, 1.0):
            # Acorn tension nut on outer rail
            add_cylinder_between(
                bm_brass_polished,
                (sx * (rail_x + 0.040), 0.0, tz),
                (sx * (rail_x + 0.058), 0.0, tz),
                r0=0.014,
                r1=0.007,
                segments=8,
                cap_ends=True,
            )

    make_mesh_object("Ladder_WalnutRails", bm_walnut, mats["walnut"], parent=root, smooth=True, uv_scale=0.8)
    make_mesh_object("Ladder_BrassBrushed", bm_brass_brushed, mats["brass_brushed"], parent=root, smooth=True, uv_scale=1.5)
    make_mesh_object("Ladder_BrassPolished", bm_brass_polished, mats["brass_polished"], parent=root, smooth=True, uv_scale=1.5)
    make_mesh_object("Ladder_BrassRibs", bm_brass_dark, mats["brass_dark"], parent=root, smooth=True, uv_scale=2.0)
    make_mesh_object("Ladder_RubberFeet", bm_rubber, mats["rubber_dark"], parent=root, smooth=True, uv_scale=2.0)

    return root


def main():
    args = parse_args(GLB_OUT)
    clear_scene()
    tex = generate_textures()
    mats = build_materials(tex)
    root = build_ladder(mats)

    finalize_asset(
        root=root,
        blend_path=BLEND_OUT,
        glb_path=args.out,
        render_path=RENDER_OUT,
        do_render=args.render,
        cam_pos=(4.6, -9.2, 3.2),
        cam_target=(0.0, 0.08, 2.80),
        lens=36.0,
    )


if __name__ == "__main__":
    main()
