"""Giant Queen (`CHESS_Piece_Queen`) Royal Landmark Staunton Chess Piece generator.

Specs:
- Exact height: H = 9.600 m (minY = 0.000 m, maxY = 9.600 m in GLB Y-up)
- Base radius: R = 2.350 m
- Monumental tiered plinth (Y = 0.00..1.30 m)
- Soaring fluted column with 3 generous standable ring balconies (Y = 1.30 m, 4.20 m, 6.90 m)
- Iconic 8-point scalloped Royal Coronet Crown (Y = 7.40..9.05 m) with gold-beaded tips
  surrounding a recessed crown platform (Y = 7.95 m)
- Gleaming brushed-gold finial orb reaching exact Y = 9.600 m

Usage:
  blender --background --python pipeline/chess/pieces/queen.py -- --render
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bmesh
import bpy

# Ensure sibling _common_qk is importable when invoked via `blender --python`
_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

from qk._common import (
    BLEND_DIR,
    GLB_DIR,
    RENDER_DIR,
    add_fluted_column,
    add_lathe_profile,
    add_uv_sphere,
    create_royal_materials,
    ensure_dirs,
    export_piece_glb,
    finalize_bmesh_to_object,
    render_showcase,
    reset_scene,
)

PIECE_NAME = "CHESS_Piece_Queen"
TARGET_HEIGHT = 9.60
BASE_RADIUS = 2.35


def _add_scalloped_coronet(
    bm: bmesh.types.BMesh,
    uv_layer: bmesh.types.BMLayerItem,
    n_points: int = 8,
    segs_per_point: int = 8,
) -> None:
    """Build the iconic 8-point scalloped Royal Coronet Crown (Z = 7.40..8.88 m)
    with solid wall thickness, brushed-gold crest edging, and 8 gold-beaded tips
    reaching Z = 9.05 m.
    """
    total_segs = n_points * segs_per_point
    v_steps = 5  # 0..4 marble body, 4..5 brushed gold crest lip

    z_base = 7.40
    z_valley = 8.18
    z_peak = 8.88
    r_base_out = 0.99
    r_base_in = 0.85
    r_val_out = 1.24
    r_val_in = 1.09
    r_pk_out = 1.44
    r_pk_in = 1.28

    out_rings: list[list[bmesh.types.BMVert]] = []
    in_rings: list[list[bmesh.types.BMVert]] = []

    for iv in range(v_steps + 1):
        t = iv / v_steps  # 0 at base, 1 at scalloped crest
        # Slight concave outward flare
        flare = math.pow(t, 1.15)
        out_ring = []
        in_ring = []
        for s in range(total_segs):
            ang = 2.0 * math.pi * s / total_segs
            u = (s % segs_per_point) / segs_per_point  # 0 at peak, 0.5 at valley, 1 at next peak
            # Smooth U-shaped valley rising to crisp regal crown points
            scallop = math.pow(abs(2.0 * u - 1.0), 1.65)

            z_top = z_valley + (z_peak - z_valley) * scallop
            r_top_out = r_val_out + (r_pk_out - r_val_out) * scallop
            r_top_in = r_val_in + (r_pk_in - r_val_in) * scallop

            z = z_base + (z_top - z_base) * t
            ro = r_base_out + (r_top_out - r_base_out) * flare
            ri = r_base_in + (r_top_in - r_base_in) * flare

            ca, sa = math.cos(ang), math.sin(ang)
            out_ring.append(bm.verts.new((ro * ca, ro * sa, z)))
            in_ring.append(bm.verts.new((ri * ca, ri * sa, z)))
        out_rings.append(out_ring)
        in_rings.append(in_ring)

    uv_scale = 0.36
    u_circum = 2.0 * math.pi * 1.20 * uv_scale

    # Outer and inner faces
    for iv in range(v_steps):
        mat_idx = 1 if iv == v_steps - 1 else 0  # Top band in brushed gold trim
        v0 = (iv / v_steps) * 0.55
        v1 = ((iv + 1) / v_steps) * 0.55
        for s in range(total_segs):
            s_next = (s + 1) % total_segs
            u0 = (s / total_segs) * u_circum
            u1 = ((s + 1) / total_segs) * u_circum

            # Outer wall
            fo = bm.faces.new((out_rings[iv][s], out_rings[iv][s_next], out_rings[iv + 1][s_next], out_rings[iv + 1][s]))
            fo.smooth = True
            fo.material_index = mat_idx
            for loop, uv in zip(fo.loops, ((u0, v0), (u1, v0), (u1, v1), (u0, v1))):
                loop[uv_layer].uv = uv

            # Inner wall (reversed winding)
            fi = bm.faces.new((in_rings[iv][s_next], in_rings[iv][s], in_rings[iv + 1][s], in_rings[iv + 1][s_next]))
            fi.smooth = True
            fi.material_index = mat_idx
            for loop, uv in zip(fi.loops, ((u1, v0), (u0, v0), (u0, v1), (u1, v1))):
                loop[uv_layer].uv = uv

    # Top gold rim cap along scalloped crest
    for s in range(total_segs):
        s_next = (s + 1) % total_segs
        u0 = (s / total_segs) * u_circum
        u1 = ((s + 1) / total_segs) * u_circum
        ft = bm.faces.new((out_rings[v_steps][s], out_rings[v_steps][s_next], in_rings[v_steps][s_next], in_rings[v_steps][s]))
        ft.smooth = False
        ft.material_index = 1
        for loop, uv in zip(ft.loops, ((u0, 0.0), (u1, 0.0), (u1, 0.12), (u0, 0.12))):
            loop[uv_layer].uv = uv

    # Bottom cap closing coronet wall
    for s in range(total_segs):
        s_next = (s + 1) % total_segs
        fb = bm.faces.new((in_rings[0][s], in_rings[0][s_next], out_rings[0][s_next], out_rings[0][s]))
        fb.smooth = False
        fb.material_index = 0
        for loop in fb.loops:
            co = loop.vert.co
            loop[uv_layer].uv = (co.x * uv_scale + 0.5, co.y * uv_scale + 0.5)

    # Mark crisp crest ridges & gold band seam
    bm.edges.ensure_lookup_table()
    for ring in (out_rings[v_steps], in_rings[v_steps], out_rings[v_steps - 1], in_rings[v_steps - 1]):
        for s in range(total_segs):
            e = bm.edges.get((ring[s], ring[(s + 1) % total_segs]))
            if e is not None:
                e.smooth = False

    # 8 gleaming brushed-gold beaded tips seated cleanly on each coronet spire (top = 9.05 m)
    bead_r = 0.13
    bead_z = 8.92  # 8.92 + 0.13 = 9.05 m
    bead_rad = 0.5 * (r_pk_out + r_pk_in)
    for k in range(n_points):
        ang = 2.0 * math.pi * k / n_points
        cx = bead_rad * math.cos(ang)
        cy = bead_rad * math.sin(ang)
        add_uv_sphere(bm, uv_layer, (cx, cy, bead_z), radius=bead_r, segs=18, rings=10, mat_idx=1)


def build_queen() -> bpy.types.Object:
    mat_body, mat_trim = create_royal_materials()

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    # 1. Monumental Tiered Plinth (Z = 0.00..1.30 m) + Balcony 1 (Z = 1.30 m)
    plinth_profile = [
        (2.350, 0.000, 0),  # Exact base radius R = 2.35 m, minZ = 0.000 m
        (2.350, 0.220, 0),
        (2.290, 0.280, 0),  # Crisp plinth chamfer
        (2.260, 0.300, 1),  # Brushed gold lower royal accent ring
        (2.295, 0.350, 1),
        (2.250, 0.400, 0),  # Classical Staunton lower torus & scotia
        (2.230, 0.480, 0),
        (2.140, 0.580, 0),
        (1.980, 0.680, 0),
        (1.860, 0.780, 0),
        (1.880, 0.880, 0),
        (1.940, 0.960, 0),  # Upper plinth step
        (1.900, 1.040, 0),
        (1.955, 1.180, 0),
        (2.000, 1.200, 1),  # Balcony 1 brushed-gold royal rim band
        (2.010, 1.250, 1),
        (1.985, 1.300, 0),  # Balcony 1 flat standable ring top (Z = 1.30 m)
        (1.320, 1.300, 0),  # Generous 0.665 m wide parkour ledge
    ]
    add_lathe_profile(bm, uv_layer, plinth_profile, segments=64, cap_bottom=True)

    # 2. Lower Fluted Column Drum (Z = 1.30..3.78 m)
    add_fluted_column(
        bm,
        uv_layer,
        z0=1.300,
        z1=3.780,
        r0=1.320,
        r1=1.060,
        n_flutes=16,
        flute_depth=0.055,
        segs_per_flute=4,
        z_steps=8,
        mat_idx=0,
        entasis=0.022,
    )

    # 3. Balcony 2 Capital & Ring Platform (Z = 3.78..4.20 m)
    balcony2_profile = [
        (1.060, 3.780, 1),  # Brushed gold astragal collar
        (1.155, 3.830, 1),
        (1.110, 3.880, 0),  # Classical corbel flare
        (1.240, 3.960, 0),
        (1.460, 4.040, 0),
        (1.650, 4.100, 1),  # Balcony 2 brushed-gold rim trim
        (1.700, 4.150, 1),
        (1.680, 4.200, 0),  # Balcony 2 flat standable ring top (Z = 4.20 m)
        (1.020, 4.200, 0),  # Generous 0.660 m wide parkour ledge
    ]
    add_lathe_profile(bm, uv_layer, balcony2_profile, segments=64)

    # 4. Upper Fluted Shaft (Z = 4.20..6.46 m)
    add_fluted_column(
        bm,
        uv_layer,
        z0=4.200,
        z1=6.460,
        r0=1.020,
        r1=0.880,
        n_flutes=16,
        flute_depth=0.048,
        segs_per_flute=4,
        z_steps=8,
        mat_idx=0,
        entasis=0.018,
    )

    # 5. Balcony 3 Royal Collar (Z = 6.46..6.90 m) + Crown Neck (Z = 6.90..7.44 m)
    balcony3_and_neck = [
        (0.880, 6.460, 1),  # Gold collar astragal
        (0.985, 6.510, 1),
        (0.940, 6.560, 0),  # Dramatic Staunton collar bell
        (1.120, 6.640, 0),
        (1.380, 6.730, 0),
        (1.540, 6.800, 1),  # Balcony 3 brushed-gold royal rim
        (1.585, 6.850, 1),
        (1.560, 6.900, 0),  # Balcony 3 flat standable ring top (Z = 6.90 m)
        (0.880, 6.900, 0),  # Generous 0.680 m wide parkour ledge
        (0.835, 7.050, 0),  # Concave royal crown throat
        (0.830, 7.200, 0),
        (0.915, 7.320, 1),  # Brushed gold coronet base collar
        (1.025, 7.380, 1),
        (0.990, 7.440, 1),
        (0.860, 7.440, 0),
    ]
    add_lathe_profile(bm, uv_layer, balcony3_and_neck, segments=64)

    # 6. Iconic 8-Point Scalloped Royal Coronet Crown (Z = 7.40..9.05 m)
    _add_scalloped_coronet(bm, uv_layer, n_points=8, segs_per_point=8)

    # 7. Recessed Crown Platform (Z = 7.95 m) + Sculpted Royal Dome & Finial Pedestal (Z = 7.95..9.08 m)
    crown_core_profile = [
        (1.160, 7.820, 0),  # Solid underside seated inside coronet wall
        (1.160, 7.950, 0),  # Recessed standable crown platform (Z = 7.95 m)
        (1.060, 7.950, 1),  # Gold inlay ring on recessed platform
        (0.950, 7.950, 0),
        (0.640, 7.950, 0),  # Base of central royal dome
        (0.660, 8.040, 1),  # Brushed gold dome base band
        (0.645, 8.130, 0),
        (0.610, 8.280, 0),  # Smooth Staunton dome curve
        (0.530, 8.460, 0),
        (0.405, 8.630, 0),
        (0.245, 8.760, 0),
        (0.155, 8.820, 1),  # Gold finial pedestal collar
        (0.215, 8.880, 1),
        (0.125, 8.960, 1),
        (0.145, 9.080, 1),  # Finial orb socket
    ]
    add_lathe_profile(bm, uv_layer, crown_core_profile, segments=48, cap_bottom=True, cap_top=True)

    # 8. Gleaming Brushed-Gold Finial Orb (center Z = 9.33 m, radius = 0.27 m -> apex = 9.600 m)
    add_uv_sphere(bm, uv_layer, (0.0, 0.0, 9.330), radius=0.270, segs=28, rings=16, mat_idx=1)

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
    parser = argparse.ArgumentParser(description="Build Giant Queen Chess Piece")
    parser.add_argument("--render", action="store_true", help="Render showcase PNG")
    args = parser.parse_args(argv)

    ensure_dirs()
    reset_scene()
    piece = build_queen()

    # Save clean .blend before adding studio objects
    blend_path = BLEND_DIR / "chess_queen.blend"
    glb_path = GLB_DIR / "queen.glb"
    render_path = RENDER_DIR / "queen_showcase.png"

    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
    stats = export_piece_glb(piece, glb_path)
    print("QUEEN_GLB_STATS:", json.dumps(stats, indent=2))

    if args.render:
        render_showcase(piece, TARGET_HEIGHT, BASE_RADIUS, render_path)
        print(f"QUEEN_RENDER_SAVED: {render_path}")


if __name__ == "__main__":
    main()
