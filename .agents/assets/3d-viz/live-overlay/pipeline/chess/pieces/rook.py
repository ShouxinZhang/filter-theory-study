#!/usr/bin/env python3
"""
rook.py — Monumental Staunton Classical Giant Rook / Castle Tower (CHESS_Piece_Rook)
Scaled for a 1.84 m parkour robot:
  - Exact Height: H = 5.80 m (Y = 0.000..5.800 m in glTF Y-up)
  - Base Radius:  R = 1.95 m
  - Climbable stepped plinth ledge at Y = 0.90 m (0.40 m wide flat ring)
  - Tapered 20-flute ashlar masonry tower body (Y = 0.90..4.40 m) with gold belt moldings at Y = 2.60 m & Y = 4.40 m
  - Flared corbelled turret crown (Y = 4.40..5.10 m, R = 1.68 m) with 12 sculpted corbel ribs
  - 6 thick sculpted curved battlements/crenellations (Y = 5.10..5.80 m) surrounding a
    REAL recessed flat walkable roof deck at Y = 5.15 m!
  - Packed 512x512 Carrara Ivory Marble PBR + 256x256 Brushed Brass/Gold accent rings

Usage:
  /home/wudizhe001/.local/opt/blender-5.3.0-linux-x64/blender --background --python pipeline/chess/pieces/rook.py -- --render
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import bmesh
import bpy

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from pr._common import (  # noqa: E402
    TASK_DIR,
    add_brass_band,
    add_brass_inlay_disc_ring,
    add_lathe_profile,
    build_chess_materials,
    clear_scene,
    export_piece,
    finalize_piece_object,
    render_chess_showcase,
    verify_glb,
)

DEFAULT_GLB_OUT = TASK_DIR / "outputs/web/assets/chess/pieces/rook.glb"
DEFAULT_BLEND_OUT = TASK_DIR / "pipeline/blend/chess_rook.blend"
DEFAULT_RENDER_OUT = TASK_DIR / "outputs/renders/chess/rook_showcase.png"

PIECE_NAME = "CHESS_Piece_Rook"
TARGET_HEIGHT = 5.80
BASE_RADIUS = 1.95


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Build Giant Staunton Chess Rook")
    parser.add_argument("--out", default=str(DEFAULT_GLB_OUT))
    parser.add_argument("--blend", default=str(DEFAULT_BLEND_OUT))
    parser.add_argument("--render", action="store_true")
    parser.add_argument("--render-out", default=str(DEFAULT_RENDER_OUT))
    return parser.parse_args(argv)


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    t = max(0.0, min(1.0, (x - edge0) / max(1e-6, edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def add_arc_block(
    bm: bmesh.types.BMesh,
    uv_layer,
    r_in: float,
    r_out: float,
    z_bot: float,
    z_top: float,
    ang_start: float,
    ang_end: float,
    arc_segs: int = 6,
    mat_idx: int = 0,
):
    """Build a solid curved cylindrical-sector block (used for merlons, corbels, and brass stripes)
    with clean box/cylindrical UVs and outward normals."""
    angles = [ang_start + (ang_end - ang_start) * (i / arc_segs) for i in range(arc_segs + 1)]
    # 4 corner rings: bot_in, bot_out, top_out, top_in
    v_bi = [bm.verts.new((r_in * math.cos(a), r_in * math.sin(a), z_bot)) for a in angles]
    v_bo = [bm.verts.new((r_out * math.cos(a), r_out * math.sin(a), z_bot)) for a in angles]
    v_to = [bm.verts.new((r_out * math.cos(a), r_out * math.sin(a), z_top)) for a in angles]
    v_ti = [bm.verts.new((r_in * math.cos(a), r_in * math.sin(a), z_top)) for a in angles]

    def _add_quad(va, vb, vc, vd, u0, u1, v0, v1):
        f = bm.faces.new((va, vb, vc, vd))
        f.material_index = mat_idx
        for loop, uv in zip(f.loops, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]):
            loop[uv_layer].uv = uv

    h_uv = (z_top - z_bot) * 0.45
    r_uv = (r_out - r_in) * 0.45
    for i in range(arc_segs):
        u0 = (i / arc_segs) * 0.65
        u1 = ((i + 1) / arc_segs) * 0.65
        # Outer wall
        _add_quad(v_bo[i], v_bo[i + 1], v_to[i + 1], v_to[i], u0, u1, 0.0, h_uv)
        # Inner wall
        _add_quad(v_bi[i + 1], v_bi[i], v_ti[i], v_ti[i + 1], u0, u1, 0.0, h_uv)
        # Top cap
        _add_quad(v_to[i], v_to[i + 1], v_ti[i + 1], v_ti[i], u0, u1, 0.0, r_uv)
        # Bottom cap
        _add_quad(v_bi[i], v_bi[i + 1], v_bo[i + 1], v_bo[i], u0, u1, 0.0, r_uv)

    # Start & end radial side cheeks
    _add_quad(v_bi[0], v_bo[0], v_to[0], v_ti[0], 0.0, r_uv, 0.0, h_uv)
    _add_quad(v_bo[-1], v_bi[-1], v_ti[-1], v_to[-1], 0.0, r_uv, 0.0, h_uv)


def add_corbel_bracket(
    bm: bmesh.types.BMesh,
    uv_layer,
    angle_center: float,
    half_width_rad: float,
    mat_idx: int = 0,
):
    """Build a sculpted stepped architectural corbel bracket supporting the flared turret overhang
    from Z = 4.46 m (R = 1.12 m) sweeping outward to Z = 5.00 m (R = 1.66 m)."""
    # Profile of (r_outer, z) stepping outward along the corbel underside
    steps = [
        (1.10, 4.46),
        (1.22, 4.50),
        (1.24, 4.60),
        (1.38, 4.66),
        (1.42, 4.78),
        (1.58, 4.86),
        (1.64, 4.98),
    ]
    r_back = 1.05
    a0 = angle_center - half_width_rad
    a1 = angle_center + half_width_rad

    # Build extruded radial wedge prism across the profile points
    ring_l = []
    ring_r = []
    back_l = []
    back_r = []
    for r_o, z in steps:
        ring_l.append(bm.verts.new((r_o * math.cos(a0), r_o * math.sin(a0), z)))
        ring_r.append(bm.verts.new((r_o * math.cos(a1), r_o * math.sin(a1), z)))
        back_l.append(bm.verts.new((r_back * math.cos(a0), r_back * math.sin(a0), z)))
        back_r.append(bm.verts.new((r_back * math.cos(a1), r_back * math.sin(a1), z)))

    def _q(va, vb, vc, vd):
        f = bm.faces.new((va, vb, vc, vd))
        f.material_index = mat_idx
        for loop, uv in zip(f.loops, [(0.0, 0.0), (0.3, 0.0), (0.3, 0.3), (0.0, 0.3)]):
            loop[uv_layer].uv = uv

    for i in range(len(steps) - 1):
        # Front stepped underside face
        _q(ring_l[i], ring_r[i], ring_r[i + 1], ring_l[i + 1])
        # Left & right side cheeks
        _q(back_l[i], ring_l[i], ring_l[i + 1], back_l[i + 1])
        _q(ring_r[i], back_r[i], back_r[i + 1], ring_r[i + 1])

    # Top & bottom caps
    _q(ring_l[-1], ring_r[-1], back_r[-1], back_l[-1])
    _q(back_l[0], back_r[0], ring_r[0], ring_l[0])


def build_rook(mats: dict[str, bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    # =========================================================================
    # 1. CLIMBABLE STEPPED PLINTH (Z = 0.00..0.90 m, base R = 1.95 m)
    #    Culminates in a broad 0.40 m flat standable parkour ledge at Z = 0.90 m
    #    (R = 1.72 m -> R = 1.32 m)
    # =========================================================================
    plinth_profile = [
        (1.935, 0.000),
        (1.950, 0.018),
        (1.950, 0.160),
        (1.930, 0.190),
        # Lower fortress torus molding
        (1.948, 0.255),
        (1.935, 0.320),
        (1.885, 0.375),
        (1.810, 0.425),
        # Stepped plinth drum
        (1.785, 0.480),
        (1.785, 0.560),
        (1.740, 0.600),
        (1.735, 0.720),
        (1.735, 0.875),
        (1.720, 0.900),
        # BROAD 0.40 m FLAT STANDABLE PARKOUR LEDGE at Z = 0.900 m
        (1.320, 0.900),
        # Base molding ring for the tower shaft
        (1.320, 0.945),
        (1.295, 0.990),
        (1.270, 1.030),
    ]
    add_lathe_profile(
        bm, uv_layer, plinth_profile,
        segments=64, mat_idx=0, uv_v_scale=0.32, uv_u_repeat=2.0,
        cap_bottom=True, cap_top=False,
    )

    # Plinth Brass Accents
    add_brass_band(bm, uv_layer, r_inner=1.930, r_outer=1.960, z_bot=0.060, z_top=0.130, bevel=0.016, segments=64)
    add_brass_band(bm, uv_layer, r_inner=1.765, r_outer=1.805, z_bot=0.505, z_top=0.555, bevel=0.014, segments=64)
    # Inlaid brass visual-cue ring along the Z = 0.90 m climbable ledge
    add_brass_inlay_disc_ring(bm, uv_layer, r_in=1.635, r_out=1.700, z_level=0.900, thickness=0.010, segments=64)

    # =========================================================================
    # 2. TAPERED MASONRY-FLUTED TOWER BODY (Z = 1.03..4.40 m)
    #    20 crisp masonry vertical flutes + subtle horizontal ashlar course lines
    #    + bold gold belt moldings at Z = 2.60 m & Z = 4.40 m
    # =========================================================================
    n_flutes = 20
    flute_segs = n_flutes * 5  # 100 segments
    z0_tower, z1_tower = 1.030, 4.400
    n_z = 28

    tower_profile = []
    for k in range(n_z + 1):
        t = k / n_z
        z = z0_tower + (z1_tower - z0_tower) * t
        # Monumental fortress taper: R = 1.270 m at Z = 1.03 m -> R = 1.075 m at Z = 4.40 m
        r = 1.270 - (1.270 - 1.075) * (t ** 0.92)
        tower_profile.append((r, z))

    # Horizontal ashlar course heights (excluding belt zones)
    course_zs = [1.45, 1.85, 2.22, 3.00, 3.42, 3.84]

    def rook_masonry_fn(ang: float, r_base: float, z: float) -> float:
        # Suppress flutes near bottom base (1.03..1.16), mid belt (2.48..2.72), and top neck (4.24..4.40)
        env_bot = _smoothstep(1.06, 1.18, z)
        env_top = 1.0 - _smoothstep(4.24, 4.35, z)
        belt_gap = 1.0 - (
            _smoothstep(2.45, 2.53, z) * (1.0 - _smoothstep(2.67, 2.75, z))
        )
        env = env_bot * env_top * belt_gap

        dr = 0.0
        if env > 1e-4:
            phase = (ang * n_flutes / math.tau) % 1.0
            # Crisp fortress rectangular-concave masonry flute
            if 0.16 < phase < 0.84:
                s = (phase - 0.16) / 0.68
                dr -= 0.036 * math.sin(s * math.pi) * env

        # Subtle horizontal ashlar masonry course grooves
        for cz in course_zs:
            dz = abs(z - cz)
            if dz < 0.045:
                dr -= 0.012 * (1.0 - dz / 0.045)
        return dr

    add_lathe_profile(
        bm, uv_layer, tower_profile,
        segments=flute_segs, mat_idx=0, uv_v_scale=0.35, uv_u_repeat=2.0,
        cap_bottom=False, cap_top=False,
        flute_fn=rook_masonry_fn,
    )

    # Gold Belt Molding #1 at Z = 2.60 m (mid-tower fortress ring, slightly protruding for visual rhythm)
    add_brass_band(bm, uv_layer, r_inner=1.155, r_outer=1.245, z_bot=2.525, z_top=2.675, bevel=0.022, segments=64)
    # Delicate secondary marble collar step framing the mid-belt
    add_brass_band(bm, uv_layer, r_inner=1.160, r_outer=1.215, z_bot=2.485, z_top=2.525, bevel=0.010, segments=64)
    add_brass_band(bm, uv_layer, r_inner=1.160, r_outer=1.215, z_bot=2.675, z_top=2.715, bevel=0.010, segments=64)

    # Gold Belt Molding #2 at Z = 4.40 m (upper neck collar ring before turret flare)
    add_brass_band(bm, uv_layer, r_inner=1.060, r_outer=1.185, z_bot=4.335, z_top=4.465, bevel=0.020, segments=64)

    # =========================================================================
    # 3. FLARED TURRET CROWN (Z = 4.40..5.10 m, R = 1.68 m)
    #    + REAL RECESSED FLAT WALKABLE ROOF DECK at Z = 5.15 m
    # =========================================================================
    turret_profile = [
        (1.075, 4.400),
        (1.130, 4.470),
        (1.250, 4.580),
        (1.420, 4.740),
        (1.575, 4.900),
        (1.660, 4.990),
        (1.680, 5.035),
        (1.680, 5.135),
        (1.665, 5.150),
        # REAL RECESSED FLAT WALKABLE ROOF DECK at exact Z = 5.150 m (cap_top=True closes to center!)
        (1.300, 5.150),
    ]
    add_lathe_profile(
        bm, uv_layer, turret_profile,
        segments=64, mat_idx=0, uv_v_scale=0.38, uv_u_repeat=2.0,
        cap_bottom=False, cap_top=True,
    )

    # Bold Gold Turret Parapet Band encircling the upper turret crown (Z = 4.99..5.11 m)
    add_brass_band(bm, uv_layer, r_inner=1.640, r_outer=1.702, z_bot=4.995, z_top=5.105, bevel=0.018, segments=64)

    # Flush inlaid Brass Observatory Compass Ring on the walkable Z = 5.15 m roof deck
    add_brass_inlay_disc_ring(bm, uv_layer, r_in=0.720, r_out=0.820, z_level=5.150, thickness=0.008, segments=48)
    add_brass_inlay_disc_ring(bm, uv_layer, r_in=0.180, r_out=0.260, z_level=5.150, thickness=0.008, segments=32)

    # 12 Sculpted Architectural Corbel Brackets under the flared turret overhang
    n_corbels = 12
    for ci in range(n_corbels):
        ang_c = (ci / n_corbels) * math.tau + (math.pi / 6.0)
        add_corbel_bracket(bm, uv_layer, angle_center=ang_c, half_width_rad=math.radians(4.8), mat_idx=0)

    # =========================================================================
    # 4. 6 THICK SCULPTED BATTLEMENTS / CRENELLATIONS (Z = 5.10..5.80 m)
    #    Surrounding the recessed flat walkable roof deck at Z = 5.15 m
    #    Each merlon: R = 1.30..1.68 m, angular span 38 deg (22 deg embrasure gaps)
    #    Top capstone cornice reaches exact Z = 5.800 m!
    # =========================================================================
    n_merlons = 6
    merlon_span = math.radians(38.0)  # 6 * 38 = 228 deg solid, 6 * 22 = 132 deg embrasure openings
    for mi in range(n_merlons):
        ang_center = (mi / n_merlons) * math.tau
        a0 = ang_center - merlon_span * 0.5
        a1 = ang_center + merlon_span * 0.5

        # Main sculpted merlon body (Z = 5.10..5.68 m)
        add_arc_block(
            bm, uv_layer,
            r_in=1.300, r_out=1.680,
            z_bot=5.100, z_top=5.685,
            ang_start=a0, ang_end=a1,
            arc_segs=6, mat_idx=0,
        )
        # Recessed brushed brass trim band just beneath the merlon capstone (Z = 5.64..5.69 m)
        add_arc_block(
            bm, uv_layer,
            r_in=1.288, r_out=1.694,
            z_bot=5.640, z_top=5.690,
            ang_start=a0 - math.radians(0.4), ang_end=a1 + math.radians(0.4),
            arc_segs=6, mat_idx=1,
        )
        # Overhanging sculpted capstone cornice (Z = 5.69..5.80 m, exact top Z = 5.800 m!)
        add_arc_block(
            bm, uv_layer,
            r_in=1.270, r_out=1.710,
            z_bot=5.690, z_top=5.775,
            ang_start=a0 - math.radians(0.9), ang_end=a1 + math.radians(0.9),
            arc_segs=6, mat_idx=0,
        )
        # Crisp beveled top crown cap to exact Z = 5.800 m
        add_arc_block(
            bm, uv_layer,
            r_in=1.295, r_out=1.685,
            z_bot=5.775, z_top=TARGET_HEIGHT,
            ang_start=a0 - math.radians(0.3), ang_end=a1 + math.radians(0.3),
            arc_segs=6, mat_idx=0,
        )

    return finalize_piece_object(PIECE_NAME, bm, mats, expected_height=TARGET_HEIGHT, sharp_angle_deg=34.0)


def main():
    args = parse_args()
    clear_scene()
    mats = build_chess_materials(seed=211)
    rook_obj = build_rook(mats)

    glb_path = Path(args.out)
    blend_path = Path(args.blend)
    export_piece(rook_obj, glb_path, blend_path)
    stats = verify_glb(glb_path)

    assert abs(stats["height"] - TARGET_HEIGHT) < 0.002, f"Height mismatch: {stats['height']}"
    assert abs(stats["min_y"]) < 0.001, f"minY mismatch: {stats['min_y']}"

    if args.render:
        render_chess_showcase(rook_obj, TARGET_HEIGHT, BASE_RADIUS, Path(args.render_out))


if __name__ == "__main__":
    main()
