#!/usr/bin/env python3
"""Build CHESS_Prop_JumpPad: Pneumatic Brass Parkour Jump Pad (W=2.40m, D=2.40m, H=0.48m)."""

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
    add_box,
    add_lathe,
    add_cylinder_between,
    add_helix_spring,
    add_torus,
    add_ring_annulus,
    finalize_asset,
    parse_args,
)

GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/chess/props/jump_pad.glb")
BLEND_OUT = os.path.join(TASK_DIR, "pipeline/blend/chess_jump_pad.blend")
RENDER_OUT = os.path.join(TASK_DIR, "outputs/renders/chess/jump_pad_showcase.png")


def build_jump_pad(mats):
    root = bpy.data.objects.new("CHESS_Prop_JumpPad", None)
    bpy.context.scene.collection.objects.link(root)

    oct_phase = math.pi / 8.0
    cos_oct = math.cos(oct_phase)

    def r_out(r_in):
        return r_in / cos_oct

    bm_walnut = bmesh.new()
    bm_marble = bmesh.new()
    bm_brass_brushed = bmesh.new()
    bm_brass_polished = bmesh.new()
    bm_brass_dark = bmesh.new()
    bm_rubber = bmesh.new()
    bm_steel = bmesh.new()
    bm_xblue_glow = bmesh.new()
    bm_xblue_core = bmesh.new()
    bm_xblue_trim = bmesh.new()

    # 1. Stepped Anti-Slip Rubber Plinth (exact 2.400m x 2.400m flat-to-flat footprint)
    plinth_prof = [
        (0.000, r_out(1.195)),
        (0.014, r_out(1.200)),  # Exact X,Y in [-1.200, +1.200]
        (0.036, r_out(1.192)),
        (0.044, r_out(1.165)),
    ]
    add_lathe(bm_rubber, plinth_prof, sides=8, phase_rad=oct_phase)

    # 2. Heavy Octagonal Walnut & Brass Lower Base Housing (Z = 0.040 .. 0.215)
    walnut_base_prof = [
        (0.040, r_out(1.165)),
        (0.062, r_out(1.175)),
        (0.185, r_out(1.145)),
        (0.210, r_out(1.100)),
        (0.210, r_out(0.860)),
        (0.145, r_out(0.830)),
    ]
    add_lathe(bm_walnut, walnut_base_prof, sides=8, phase_rad=oct_phase)

    # Recessed dark steel mechanical well floor (Z = 0.145)
    add_lathe(bm_steel, [(0.140, 0.85), (0.158, 0.85)], sides=24)

    # Lower brass rim trim & Carrara marble side inlay plaques on all 8 faces
    brass_rim_prof = [
        (0.198, r_out(1.115)),
        (0.218, r_out(1.108)),
        (0.222, r_out(1.060)),
        (0.205, r_out(0.855)),
    ]
    add_lathe(bm_brass_brushed, brass_rim_prof, sides=8, phase_rad=oct_phase)

    # 8 Side Carrara marble decorative inlays + 8 Heavy Brass Corner Armor Clamps
    for i in range(8):
        # Flat face normal angle (0, 45, 90, ... deg)
        face_ang = i * (math.pi / 4.0)
        fx = math.cos(face_ang) * 1.158
        fy = math.sin(face_ang) * 1.158
        # Marble inlay strip centered on each octagonal face
        add_box(
            bm_marble,
            center=(fx, fy, 0.122),
            size=(0.030, 0.64, 0.072),
            rot_euler=(0.0, 0.0, face_ang),
            bevel=0.008,
        )
        # Brass frame bars above and below marble inlay
        for bz in (0.076, 0.168):
            add_box(
                bm_brass_polished,
                center=(math.cos(face_ang) * 1.164, math.sin(face_ang) * 1.164, bz),
                size=(0.028, 0.72, 0.016),
                rot_euler=(0.0, 0.0, face_ang),
                bevel=0.004,
            )

        # Corner brass bumper guard at octagon vertices (22.5 + i*45 deg)
        # Inset slightly so X and Y stay strictly within [-1.200, +1.200] (W=2.400m, D=2.400m)
        c_ang = oct_phase + i * (math.pi / 4.0)
        rc = r_out(1.125)
        cx = math.cos(c_ang) * rc
        cy = math.sin(c_ang) * rc
        add_box(
            bm_brass_brushed,
            center=(cx, cy, 0.124),
            size=(0.090, 0.140, 0.158),
            rot_euler=(0.0, 0.0, c_ang),
            bevel=0.014,
        )
        # Rivet bolts on each corner bracket
        for rz in (0.075, 0.172):
            rx = math.cos(c_ang) * (rc + 0.036)
            ry = math.sin(c_ang) * (rc + 0.036)
            add_cylinder_between(
                bm_brass_polished,
                (cx, cy, rz),
                (rx, ry, rz),
                r0=0.015,
                r1=0.011,
                segments=10,
            )

    # 3. Central Pneumatic Brass Piston Cylinder (Z = 0.15 .. 0.38)
    piston_base = [
        (0.150, 0.300),
        (0.175, 0.285),
        (0.265, 0.245),
        (0.280, 0.265),
        (0.295, 0.220),
    ]
    add_lathe(bm_brass_dark, piston_base, sides=28)

    piston_rod = [
        (0.275, 0.175),
        (0.375, 0.175),
    ]
    add_lathe(bm_brass_polished, piston_rod, sides=28)

    for tz in (0.205, 0.245):
        add_torus(bm_brass_brushed, (0.0, 0.0, tz), major_r=0.258, minor_r=0.014, major_segs=28, minor_segs=8)

    # 4. Four Coiled Brass Springs at the 4 Diagonal Quadrants (visibly supporting the floating pad!)
    spring_offset = 0.56
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            px, py = sx * spring_offset, sy * spring_offset

            # Lower brass spring seat cup
            add_lathe(
                bm_brass_brushed,
                [(0.150, 0.200), (0.175, 0.200), (0.195, 0.175), (0.195, 0.115), (0.165, 0.115)],
                center_xy=(px, py),
                sides=20,
            )
            # Upper brass spring seat cup (attached under launch carriage)
            add_lathe(
                bm_brass_brushed,
                [(0.340, 0.175), (0.365, 0.200), (0.385, 0.200)],
                center_xy=(px, py),
                sides=20,
            )
            # Inner telescoping dark-steel damper guide rod
            add_cylinder_between(
                bm_steel,
                (px, py, 0.160),
                (px, py, 0.370),
                r0=0.055,
                r1=0.048,
                segments=14,
            )
            # True 3D Helical Coiled Polished Brass Spring (4.5 turns)
            add_helix_spring(
                bm_brass_polished,
                center_xy=(px, py),
                z0=0.178,
                z1=0.356,
                coil_radius=0.145,
                wire_radius=0.023,
                turns=4.25,
                steps_per_turn=18,
                wire_segs=10,
            )

    # 5. Floating Upper Launch Carriage (Walnut + Brushed Brass octagonal chassis, Z = 0.355 .. 0.455)
    upper_walnut_prof = [
        (0.355, r_out(0.940)),
        (0.375, r_out(0.990)),
        (0.432, r_out(0.990)),
        (0.452, r_out(0.955)),
    ]
    add_lathe(bm_walnut, upper_walnut_prof, sides=8, phase_rad=oct_phase)

    # Upper octagonal brass bezel collar & 8 perimeter clamp lugs
    add_ring_annulus(bm_brass_brushed, center_z=0.452, r_inner=0.840, r_outer=0.945, thickness=0.024, sides=32)
    add_torus(bm_brass_polished, (0.0, 0.0, 0.458), major_r=0.885, minor_r=0.018, major_segs=48, minor_segs=10)

    for i in range(8):
        ang = i * (math.pi / 4.0)
        lx = math.cos(ang) * 0.985
        ly = math.sin(ang) * 0.985
        add_box(
            bm_brass_polished,
            center=(lx, ly, 0.405),
            size=(0.065, 0.180, 0.088),
            rot_euler=(0.0, 0.0, ang),
            bevel=0.010,
        )

    # 6. Glowing X Blue (#1d9bf0) Concentric Launch Plate (Z = 0.450 .. 0.480 m EXACT!)
    # Dark metallic recess backing beneath the glowing rings
    add_lathe(bm_xblue_trim, [(0.446, 0.855), (0.460, 0.855)], sides=48)

    # Concentric Glowing X-Blue Rings
    # Outer glowing ring (r = 0.72 .. 0.82)
    add_ring_annulus(bm_xblue_glow, center_z=0.466, r_inner=0.720, r_outer=0.825, thickness=0.018, sides=48)
    # Dark brass separator ring (r = 0.56 .. 0.71)
    add_ring_annulus(bm_brass_dark, center_z=0.463, r_inner=0.560, r_outer=0.715, thickness=0.014, sides=48)
    # Middle glowing ring (r = 0.43 .. 0.54)
    add_ring_annulus(bm_xblue_glow, center_z=0.469, r_inner=0.430, r_outer=0.545, thickness=0.018, sides=48)
    # Polished brass inner bezel ring (r = 0.27 .. 0.42)
    add_ring_annulus(bm_brass_polished, center_z=0.466, r_inner=0.270, r_outer=0.425, thickness=0.014, sides=48)

    # Central bright glowing X-Blue launch core dome (reaches exact Z = 0.480 m!)
    core_prof = [
        (0.456, 0.265),
        (0.472, 0.255),
        (0.478, 0.220),
        (0.480, 0.140),
    ]
    add_lathe(bm_xblue_core, core_prof, sides=40)

    # 4 Radial glowing X-Blue energy spokes connecting center core to outer ring
    for i in range(4):
        ang = i * (math.pi / 2.0) + math.pi / 4.0
        mx = math.cos(ang) * 0.535
        my = math.sin(ang) * 0.535
        add_box(
            bm_xblue_glow,
            center=(mx, my, 0.469),
            size=(0.56, 0.052, 0.016),
            rot_euler=(0.0, 0.0, ang),
            bevel=0.004,
        )

    # 4 Accent glowing X-Blue side status strips on the upper carriage facets
    for i in range(4):
        ang = i * (math.pi / 2.0)
        sx = math.cos(ang) * 1.005
        sy = math.sin(ang) * 1.005
        add_box(
            bm_xblue_glow,
            center=(sx, sy, 0.405),
            size=(0.022, 0.34, 0.026),
            rot_euler=(0.0, 0.0, ang),
            bevel=0.004,
        )

    make_mesh_object("JumpPad_Walnut", bm_walnut, mats["walnut"], parent=root, smooth=False, uv_scale=0.6)
    make_mesh_object("JumpPad_MarbleInlay", bm_marble, mats["carrara_marble"], parent=root, smooth=True, uv_scale=1.2)
    make_mesh_object("JumpPad_BrassBrushed", bm_brass_brushed, mats["brass_brushed"], parent=root, smooth=True, uv_scale=1.2)
    make_mesh_object("JumpPad_BrassPolished", bm_brass_polished, mats["brass_polished"], parent=root, smooth=True, uv_scale=1.2)
    make_mesh_object("JumpPad_BrassDark", bm_brass_dark, mats["brass_dark"], parent=root, smooth=True, uv_scale=1.5)
    make_mesh_object("JumpPad_RubberPlinth", bm_rubber, mats["rubber_dark"], parent=root, smooth=False, uv_scale=1.0)
    make_mesh_object("JumpPad_SteelCore", bm_steel, mats["steel_dark"], parent=root, smooth=True, uv_scale=1.5)
    make_mesh_object("JumpPad_XBlueGlow", bm_xblue_glow, mats["x_blue_glow"], parent=root, smooth=True, uv_scale=1.0)
    make_mesh_object("JumpPad_XBlueCore", bm_xblue_core, mats["x_blue_core"], parent=root, smooth=True, uv_scale=1.0)
    make_mesh_object("JumpPad_XBlueTrim", bm_xblue_trim, mats["x_blue_trim"], parent=root, smooth=True, uv_scale=1.0)

    return root


def main():
    args = parse_args(GLB_OUT)
    clear_scene()
    tex = generate_textures()
    mats = build_materials(tex)
    root = build_jump_pad(mats)

    finalize_asset(
        root=root,
        blend_path=BLEND_OUT,
        glb_path=args.out,
        render_path=RENDER_OUT,
        do_render=args.render,
        cam_pos=(2.85, -3.15, 2.25),
        cam_target=(0.0, 0.0, 0.24),
        lens=46.0,
    )


if __name__ == "__main__":
    main()
