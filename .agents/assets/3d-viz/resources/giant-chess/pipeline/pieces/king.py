"""Giant King (`CHESS_Piece_King`) Supreme Royal Landmark Staunton Chess Piece generator.

Specs:
- Exact height: H = 11.400 m (minY = 0.000 m, maxY = 11.400 m in GLB Y-up)
- Base radius: R = 2.550 m
- Grand stepped pedestal (Y = 0.00..1.50 m)
- Monumental fluted shaft with 4 distinct standable ring balconies
  (Y = 1.50 m, 4.30 m, 7.10 m, 9.20 m) ringed in royal brushed gold trim
- Flared Imperial Crown (Y = 9.20..10.25 m) with wide flat summit ring at Y = 10.10 m
  and 8 sculpted brushed-gold imperial ribs
- Sculpted golden Cross Pattée (Y = 10.25..11.40 m)

Usage:
  blender --background --python pipeline/chess/pieces/king.py -- --render
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

from qk._common import (
    BLEND_DIR,
    GLB_DIR,
    RENDER_DIR,
    add_box_uv_to_faces,
    add_fluted_column,
    add_lathe_profile,
    create_royal_materials,
    ensure_dirs,
    export_piece_glb,
    finalize_bmesh_to_object,
    render_showcase,
    reset_scene,
)

PIECE_NAME = "CHESS_Piece_King"
TARGET_HEIGHT = 11.40
BASE_RADIUS = 2.55


def _add_imperial_crown_ribs(
    bm: bmesh.types.BMesh,
    uv_layer: bmesh.types.BMLayerItem,
    n_ribs: int = 8,
) -> None:
    """Add 8 sculpted brushed-gold vertical imperial ribs hugging the flared
    Imperial Crown (Z = 9.22..10.25 m), culminating in regal gold rim accents.
    """
    # Centerline (r, z) along outer wall of flared crown + top battlement tab
    rib_pts = [
        (1.005, 9.220),
        (1.075, 9.420),
        (1.225, 9.650),
        (1.395, 9.880),
        (1.525, 10.080),
        (1.545, 10.180),
        (1.505, 10.250),
        (1.430, 10.250),
        (1.415, 10.130),
    ]
    half_w = 0.055
    radial_thick = 0.055

    created_faces: list[bmesh.types.BMFace] = []
    for k in range(n_ribs):
        ang = 2.0 * math.pi * k / n_ribs
        ca, sa = math.cos(ang), math.sin(ang)
        tx, ty = -sa, ca  # tangent unit vector

        # Build 4-vertex cross-section rings along the rib path
        sec_rings: list[list[bmesh.types.BMVert]] = []
        for idx, (r, z) in enumerate(rib_pts):
            # Taper width slightly near base and top
            w = half_w * (0.85 if idx in (0, len(rib_pts) - 1) else 1.0)
            r_in = r - radial_thick
            r_out = r + 0.025
            pts = (
                (r_in * ca - w * tx, r_in * sa - w * ty, z),
                (r_out * ca - w * 0.72 * tx, r_out * sa - w * 0.72 * ty, z),
                (r_out * ca + w * 0.72 * tx, r_out * sa + w * 0.72 * ty, z),
                (r_in * ca + w * tx, r_in * sa + w * ty, z),
            )
            sec_rings.append([bm.verts.new(p) for p in pts])

        for i in range(len(sec_rings) - 1):
            r0 = sec_rings[i]
            r1 = sec_rings[i + 1]
            for j in range(4):
                jn = (j + 1) % 4
                f = bm.faces.new((r0[j], r0[jn], r1[jn], r1[j]))
                f.smooth = False
                f.material_index = 1
                created_faces.append(f)

        # Cap start & end
        f_start = bm.faces.new((sec_rings[0][3], sec_rings[0][2], sec_rings[0][1], sec_rings[0][0]))
        f_end = bm.faces.new((sec_rings[-1][0], sec_rings[-1][1], sec_rings[-1][2], sec_rings[-1][3]))
        for fc in (f_start, f_end):
            fc.smooth = False
            fc.material_index = 1
            created_faces.append(fc)

    add_box_uv_to_faces(created_faces, uv_layer, scale=0.8)


def _add_cross_pattee(
    bm: bmesh.types.BMesh,
    uv_layer: bmesh.types.BMLayerItem,
) -> None:
    """Build a sculpted, faceted brushed-gold Cross Pattée (Z = 10.25..11.400 m)
    with concave-waisted flaring arms, crisp 3D bevels, and a central royal medallion.
    """
    z_hub = 10.875
    new_faces: list[bmesh.types.BMFace] = []

    def add_flared_arm(
        axis: str,
        sign: float,
        d_start: float,
        d_end: float,
        w_start: float,
        w_end: float,
        t_start: float,
        t_end: float,
        steps: int = 5,
    ) -> None:
        """Build a concave-waisted flaring cross arm along +Z, -Z, +X, or -X."""
        rings: list[list[bmesh.types.BMVert]] = []
        for i in range(steps + 1):
            u = i / steps
            # Concave Pattée flare curve
            flare = math.pow(u, 1.85)
            d = d_start + (d_end - d_start) * u
            hw = 0.5 * (w_start + (w_end - w_start) * flare)
            ht = 0.5 * (t_start + (t_end - t_start) * u)
            # Chamfered octagonal cross-section for gleaming royal facet highlights
            ch = min(hw, ht) * 0.28
            sec_2d = [
                (-hw + ch, -ht),
                (hw - ch, -ht),
                (hw, -ht + ch),
                (hw, ht - ch),
                (hw - ch, ht),
                (-hw + ch, ht),
                (-hw, ht - ch),
                (-hw, -ht + ch),
            ]
            ring = []
            for a, b in sec_2d:
                if axis == "Z":
                    co = (a, b, z_hub + sign * d)
                else:
                    co = (sign * d, b, z_hub + a)
                ring.append(bm.verts.new(co))
            rings.append(ring)

        n_sec = len(rings[0])
        for i in range(steps):
            r0, r1 = rings[i], rings[i + 1]
            for j in range(n_sec):
                jn = (j + 1) % n_sec
                verts = (r0[j], r0[jn], r1[jn], r1[j]) if sign > 0 else (r0[jn], r0[j], r1[j], r1[jn])
                f = bm.faces.new(verts)
                f.smooth = False
                f.material_index = 1
                new_faces.append(f)

        # End cap at d_end (with subtle beveled tip face)
        end_ring = rings[-1]
        cap_verts = list(end_ring) if sign > 0 else list(reversed(end_ring))
        fc = bm.faces.new(cap_verts)
        fc.smooth = False
        fc.material_index = 1
        new_faces.append(fc)

    # Bottom stem: Z = 10.875 - 0.625 = 10.250 m up to hub
    add_flared_arm("Z", -1.0, d_start=0.11, d_end=0.625, w_start=0.24, w_end=0.46, t_start=0.28, t_end=0.23, steps=6)
    # Top arm: Z = 10.875 + 0.525 = 11.400 m EXACT
    add_flared_arm("Z", +1.0, d_start=0.11, d_end=0.525, w_start=0.24, w_end=0.50, t_start=0.28, t_end=0.21, steps=6)
    # Left & Right arms: X = +/- 0.56 m
    add_flared_arm("X", -1.0, d_start=0.11, d_end=0.560, w_start=0.24, w_end=0.48, t_start=0.28, t_end=0.21, steps=6)
    add_flared_arm("X", +1.0, d_start=0.11, d_end=0.560, w_start=0.24, w_end=0.48, t_start=0.28, t_end=0.21, steps=6)

    # Central faceted hub block + front/back raised octagonal royal medallion bosses
    ret_hub = bmesh.ops.create_cube(
        bm,
        size=1.0,
        matrix=Matrix.Translation((0.0, 0.0, z_hub)) @ Matrix.Diagonal((0.30, 0.28, 0.30, 1.0)),
    )
    hub_verts = ret_hub["verts"]
    hub_faces = list({f for v in hub_verts for f in v.link_faces})
    for f in hub_faces:
        f.smooth = False
        f.material_index = 1
        new_faces.append(f)

    # Raised royal diamond/octagon bosses on front (-Y) and back (+Y) of hub
    for sy in (-1.0, 1.0):
        ret_boss = bmesh.ops.create_cone(
            bm,
            cap_ends=True,
            cap_tris=False,
            segments=8,
            radius1=0.145,
            radius2=0.075,
            depth=0.065,
            matrix=Matrix.Translation((0.0, sy * 0.165, z_hub))
            @ Matrix.Rotation(math.radians(-90.0 * sy), 4, "X"),
        )
        boss_faces = list({f for v in ret_boss["verts"] for f in v.link_faces})
        for f in boss_faces:
            f.smooth = False
            f.material_index = 1
            new_faces.append(f)

    # Octagonal gold collar plinth seating the cross base at Z = 10.25..10.34 m
    ret_base = bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=8,
        radius1=0.33,
        radius2=0.26,
        depth=0.10,
        matrix=Matrix.Translation((0.0, 0.0, 10.30)),
    )
    for f in {f for v in ret_base["verts"] for f in v.link_faces}:
        f.smooth = False
        f.material_index = 1
        new_faces.append(f)

    bmesh.ops.recalc_face_normals(bm, faces=new_faces)
    add_box_uv_to_faces(new_faces, uv_layer, scale=0.85)


def build_king() -> bpy.types.Object:
    mat_body, mat_trim = create_royal_materials()

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    # 1. Grand Stepped Pedestal (Z = 0.00..1.50 m) + Balcony 1 (Z = 1.50 m)
    pedestal_profile = [
        (2.550, 0.000, 0),  # Exact base radius R = 2.55 m, minZ = 0.000 m
        (2.550, 0.260, 0),
        (2.480, 0.330, 0),  # Crisp lower plinth bevel
        (2.455, 0.350, 1),  # Brushed gold royal plinth collar
        (2.500, 0.405, 1),
        (2.440, 0.460, 0),  # Deep classical Staunton torus & scotia
        (2.415, 0.560, 0),
        (2.290, 0.680, 0),
        (2.110, 0.800, 0),
        (1.985, 0.920, 0),
        (2.035, 1.030, 0),
        (2.135, 1.120, 0),  # Grand stepped second tier
        (2.090, 1.210, 0),
        (2.145, 1.360, 0),
        (2.195, 1.390, 1),  # Balcony 1 brushed-gold royal trim band
        (2.205, 1.445, 1),
        (2.175, 1.500, 0),  # Balcony 1 flat standable ring top (Z = 1.50 m)
        (1.480, 1.500, 0),  # Generous 0.695 m wide parkour ledge
    ]
    add_lathe_profile(bm, uv_layer, pedestal_profile, segments=64, cap_bottom=True)

    # 2. Lower Fluted Tier (Z = 1.50..3.84 m)
    add_fluted_column(
        bm,
        uv_layer,
        z0=1.500,
        z1=3.840,
        r0=1.480,
        r1=1.240,
        n_flutes=16,
        flute_depth=0.060,
        segs_per_flute=4,
        z_steps=8,
        mat_idx=0,
        entasis=0.025,
    )

    # 3. Balcony 2 Capital & Ring Platform (Z = 3.84..4.30 m)
    balcony2_profile = [
        (1.240, 3.840, 1),  # Gold astragal ring
        (1.340, 3.890, 1),
        (1.295, 3.940, 0),  # Classical corbel flare
        (1.440, 4.030, 0),
        (1.680, 4.120, 0),
        (1.860, 4.190, 1),  # Balcony 2 brushed-gold trim
        (1.905, 4.245, 1),
        (1.880, 4.300, 0),  # Balcony 2 flat standable ring top (Z = 4.30 m)
        (1.200, 4.300, 0),  # Generous 0.680 m wide parkour ledge
    ]
    add_lathe_profile(bm, uv_layer, balcony2_profile, segments=64)

    # 4. Middle Fluted Tier (Z = 4.30..6.64 m)
    add_fluted_column(
        bm,
        uv_layer,
        z0=4.300,
        z1=6.640,
        r0=1.200,
        r1=1.040,
        n_flutes=16,
        flute_depth=0.052,
        segs_per_flute=4,
        z_steps=8,
        mat_idx=0,
        entasis=0.020,
    )

    # 5. Balcony 3 Capital & Ring Platform (Z = 6.64..7.10 m)
    balcony3_profile = [
        (1.040, 6.640, 1),  # Gold astragal ring
        (1.140, 6.690, 1),
        (1.095, 6.740, 0),  # Royal corbel flare
        (1.260, 6.830, 0),
        (1.500, 6.920, 0),
        (1.695, 6.990, 1),  # Balcony 3 brushed-gold trim
        (1.745, 7.045, 1),
        (1.720, 7.100, 0),  # Balcony 3 flat standable ring top (Z = 7.10 m)
        (1.020, 7.100, 0),  # Generous 0.700 m wide parkour ledge
    ]
    add_lathe_profile(bm, uv_layer, balcony3_profile, segments=64)

    # 6. Upper Royal Fluted Shaft (Z = 7.10..8.72 m)
    add_fluted_column(
        bm,
        uv_layer,
        z0=7.100,
        z1=8.720,
        r0=1.020,
        r1=0.940,
        n_flutes=16,
        flute_depth=0.046,
        segs_per_flute=4,
        z_steps=6,
        mat_idx=0,
        entasis=0.014,
    )

    # 7. Balcony 4 Imperial Collar (Z = 8.72..9.20 m) + Flared Imperial Crown (Z = 9.20..10.25 m)
    balcony4_and_crown = [
        (0.940, 8.720, 1),  # Gold collar astragal
        (1.045, 8.770, 1),
        (1.000, 8.820, 0),  # Sweeping imperial collar bell
        (1.190, 8.920, 0),
        (1.460, 9.020, 0),
        (1.640, 9.090, 1),  # Balcony 4 brushed-gold royal rim
        (1.685, 9.145, 1),
        (1.660, 9.200, 0),  # Balcony 4 flat standable ring top (Z = 9.20 m)
        (0.980, 9.200, 0),  # Generous 0.680 m wide parkour ledge
        # Flared Imperial Crown (Z = 9.20..10.25 m)
        (1.010, 9.320, 1),  # Lower gold crown fillet
        (1.045, 9.380, 0),
        (1.140, 9.540, 0),  # Sweeping concave-to-convex imperial crown flare
        (1.280, 9.720, 0),
        (1.425, 9.900, 0),
        (1.515, 10.020, 1),  # Upper imperial crown gold band
        (1.545, 10.100, 1),
        (1.535, 10.180, 1),  # Subtle raised imperial crown lip
        (1.450, 10.180, 1),
        (1.430, 10.100, 0),  # Wide flat standable summit ring at Z = 10.100 m!
        (1.120, 10.100, 1),  # Subtle gold inlay ring on summit deck
        (1.020, 10.100, 0),
        (0.620, 10.100, 0),  # Central dome-plinth base (0.81 m wide summit ring!)
        (0.560, 10.175, 0),  # Gentle central imperial crown dome
        (0.420, 10.235, 1),  # Gold cross seat collar at Z = 10.25 m
        (0.320, 10.255, 1),
    ]
    add_lathe_profile(bm, uv_layer, balcony4_and_crown, segments=64, cap_top=True)

    # 8. 8 Sculpted Brushed-Gold Imperial Crown Ribs (reaching Z = 10.25 m)
    _add_imperial_crown_ribs(bm, uv_layer, n_ribs=8)

    # 9. Sculpted Golden Cross Pattée (Z = 10.25..11.400 m)
    _add_cross_pattee(bm, uv_layer)

    return finalize_bmesh_to_object(
        bm=bm,
        name=PIECE_NAME,
        mat_body=mat_body,
        mat_trim=mat_trim,
        target_height=TARGET_HEIGHT,
        sharp_angle_deg=40.0,
    )


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Build Giant King Chess Piece")
    parser.add_argument("--render", action="store_true", help="Render showcase PNG")
    args = parser.parse_args(argv)

    ensure_dirs()
    reset_scene()
    piece = build_king()

    blend_path = BLEND_DIR / "chess_king.blend"
    glb_path = GLB_DIR / "king.glb"
    render_path = RENDER_DIR / "king_showcase.png"

    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
    stats = export_piece_glb(piece, glb_path)
    print("KING_GLB_STATS:", json.dumps(stats, indent=2))

    if args.render:
        render_showcase(piece, TARGET_HEIGHT, BASE_RADIUS, render_path)
        print(f"KING_RENDER_SAVED: {render_path}")


if __name__ == "__main__":
    main()
