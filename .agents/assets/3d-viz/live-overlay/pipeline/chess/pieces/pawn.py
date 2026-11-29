#!/usr/bin/env python3
"""
pawn.py — Monumental Staunton Classical Giant Pawn (CHESS_Piece_Pawn)
Scaled for a 1.84 m parkour robot:
  - Exact Height: H = 4.20 m (Y = 0.000..4.200 m in glTF Y-up)
  - Base Radius:  R = 1.65 m
  - Standable parkour ledges at Y = 0.85 m (0.35 m flat ring) & Y = 2.85 m (R = 1.15 m flared collar balcony)
  - Sweeping 18-flute concave waist column (Y = 0.85..2.55 m)
  - Iconic smooth glossy finial sphere crown (Y = 2.85..4.20 m, R = 0.72 m)
  - Packed 512x512 Carrara Ivory Marble PBR + 256x256 Brushed Brass/Gold accent rings

Usage:
  /home/wudizhe001/.local/opt/blender-5.3.0-linux-x64/blender --background --python pipeline/chess/pieces/pawn.py -- --render
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import bmesh
import bpy

# Ensure local _common_pr is importable regardless of cwd
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from pr._common import (  # noqa: E402
    TASK_DIR,
    add_brass_band,
    add_brass_inlay_disc_ring,
    add_lathe_profile,
    add_uv_sphere,
    build_chess_materials,
    clear_scene,
    export_piece,
    finalize_piece_object,
    render_chess_showcase,
    verify_glb,
)

DEFAULT_GLB_OUT = TASK_DIR / "outputs/web/assets/chess/pieces/pawn.glb"
DEFAULT_BLEND_OUT = TASK_DIR / "pipeline/blend/chess_pawn.blend"
DEFAULT_RENDER_OUT = TASK_DIR / "outputs/renders/chess/pawn_showcase.png"

PIECE_NAME = "CHESS_Piece_Pawn"
TARGET_HEIGHT = 4.20
BASE_RADIUS = 1.65


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Build Giant Staunton Chess Pawn")
    parser.add_argument("--out", default=str(DEFAULT_GLB_OUT))
    parser.add_argument("--blend", default=str(DEFAULT_BLEND_OUT))
    parser.add_argument("--render", action="store_true")
    parser.add_argument("--render-out", default=str(DEFAULT_RENDER_OUT))
    return parser.parse_args(argv)


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    t = max(0.0, min(1.0, (x - edge0) / max(1e-6, edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def build_pawn(mats: dict[str, bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    # =========================================================================
    # 1. TIER 1 STEPPED PLINTH (Z = 0.00..0.85 m, base R = 1.65 m)
    #    Culminates in a wide 0.35 m flat standable parkour ledge at Z = 0.85 m
    #    (R = 1.42 m -> R = 1.07 m)
    # =========================================================================
    plinth_profile = [
        (1.635, 0.000),
        (1.650, 0.015),
        (1.650, 0.140),
        (1.635, 0.165),
        # Lower classical torus bulge
        (1.650, 0.220),
        (1.642, 0.285),
        (1.602, 0.340),
        (1.535, 0.385),
        # Scotia concave waist on plinth
        (1.485, 0.435),
        (1.465, 0.495),
        (1.480, 0.555),
        # Upper stepped plinth drum
        (1.495, 0.585),
        (1.495, 0.620),
        (1.445, 0.645),
        (1.430, 0.720),
        (1.430, 0.828),
        (1.420, 0.850),
        # WIDE 0.35 m FLAT STANDABLE PARKOUR LEDGE at Z = 0.850 m
        (1.070, 0.850),
        # Crisp astragal pedestal foot for the fluted column
        (1.055, 0.875),
        (1.035, 0.915),
        (0.995, 0.960),
        (0.965, 1.000),
    ]
    add_lathe_profile(
        bm, uv_layer, plinth_profile,
        segments=64, mat_idx=0, uv_v_scale=0.35, uv_u_repeat=2.0,
        cap_bottom=True, cap_top=False,
    )

    # Brass trim rings on Tier 1 Plinth
    # Bottom monumental foot band
    add_brass_band(bm, uv_layer, r_inner=1.635, r_outer=1.658, z_bot=0.055, z_top=0.115, bevel=0.014, segments=64)
    # Mid-plinth fillet ring
    add_brass_band(bm, uv_layer, r_inner=1.475, r_outer=1.508, z_bot=0.580, z_top=0.625, bevel=0.012, segments=64)
    # Recessed visual-cue brass ring on the Z=0.85 m parkour ledge outer rim
    add_brass_inlay_disc_ring(bm, uv_layer, r_in=1.345, r_out=1.405, z_level=0.850, thickness=0.010, segments=64)
    # Astragal collar band at base of fluted shaft
    add_brass_band(bm, uv_layer, r_inner=0.955, r_outer=1.015, z_bot=0.955, z_top=1.005, bevel=0.014, segments=64)

    # =========================================================================
    # 2. SWEEPING FLUTED WAIST COLUMN (Z = 1.00..2.55 m)
    #    Graceful concave Staunton taper with 18 carved vertical flutes
    # =========================================================================
    n_flutes = 18
    flute_segs = n_flutes * 6  # 108 segments -> 6 per flute (sharp fillets + smooth concave trough)
    z0_shaft, z1_shaft = 1.000, 2.550
    n_z_steps = 26

    shaft_profile = []
    for k in range(n_z_steps + 1):
        t = k / n_z_steps
        z = z0_shaft + (z1_shaft - z0_shaft) * t
        # Classical Staunton graceful concave taper: wide base -> slender neck -> slight upper flare
        if t <= 0.88:
            u = t / 0.88
            # Smooth exponential-like concave curve from 0.965 down to 0.555
            r = 0.555 + (0.965 - 0.555) * ((1.0 - u) ** 1.65)
        else:
            u = (t - 0.88) / 0.12
            # Subtle flare into collar support: 0.555 -> 0.640
            r = 0.555 + (0.640 - 0.555) * (u * u * (3.0 - 2.0 * u))
        shaft_profile.append((r, z))

    def pawn_flute_fn(ang: float, r_base: float, z: float) -> float:
        # Smooth rounded termination at bottom (1.06..1.16) and top (2.28..2.38)
        env_bot = _smoothstep(1.05, 1.16, z)
        env_top = 1.0 - _smoothstep(2.26, 2.38, z)
        env = env_bot * env_top
        if env <= 1e-4:
            return 0.0
        # Classical concave Doric/Ionic flute with crisp narrow flat fillet between channels
        phase = (ang * n_flutes / math.tau) % 1.0
        # Map [0.12, 0.88] to a smooth semicircular channel; outside is crisp ridge fillet
        if 0.12 < phase < 0.88:
            s = (phase - 0.12) / 0.76  # 0..1
            trough = math.sin(s * math.pi)
            depth = 0.044 * (r_base / 0.82)
            return -depth * trough * env
        return 0.0

    add_lathe_profile(
        bm, uv_layer, shaft_profile,
        segments=flute_segs, mat_idx=0, uv_v_scale=0.40, uv_u_repeat=2.0,
        cap_bottom=False, cap_top=False,
        flute_fn=pawn_flute_fn,
    )

    # Upper shaft neck brass fillet ring just below collar flare
    add_brass_band(bm, uv_layer, r_inner=0.560, r_outer=0.625, z_bot=2.425, z_top=2.475, bevel=0.012, segments=64)

    # =========================================================================
    # 3. WIDE FLARED COLLAR BALCONY (Z = 2.55..2.85 m, R = 1.15 m)
    #    Real flat standable upper parkour balcony + gold trim ring!
    # =========================================================================
    collar_profile = [
        (0.640, 2.550),
        (0.750, 2.585),
        (0.920, 2.635),
        (1.065, 2.685),
        (1.135, 2.725),
        (1.150, 2.755),
        (1.150, 2.830),
        (1.135, 2.850),
        # FLAT STANDABLE BALCONY DECK at Z = 2.850 m (R = 1.135 -> 0.515 m)
        (0.515, 2.850),
        # Sculptural neck pedestal supporting the finial sphere
        (0.500, 2.875),
        (0.465, 2.915),
        (0.435, 2.950),
    ]
    add_lathe_profile(
        bm, uv_layer, collar_profile,
        segments=64, mat_idx=0, uv_v_scale=0.42, uv_u_repeat=2.0,
        cap_bottom=False, cap_top=True,
    )

    # Bold Brushed Brass/Gold Rim Ring wrapping the flared collar balcony
    add_brass_band(bm, uv_layer, r_inner=1.125, r_outer=1.162, z_bot=2.735, z_top=2.825, bevel=0.016, segments=64)
    # Subtle brass inlay ring on the balcony deck
    add_brass_inlay_disc_ring(bm, uv_layer, r_in=1.020, r_out=1.080, z_level=2.850, thickness=0.008, segments=64)
    # Delicate gold collar fillet at the base of the crown sphere
    add_brass_band(bm, uv_layer, r_inner=0.450, r_outer=0.518, z_bot=2.860, z_top=2.905, bevel=0.012, segments=48)

    # =========================================================================
    # 4. ICONIC SMOOTH GLOSSY FINIAL SPHERE CROWN (Z = 2.85..4.20 m, R = 0.72 m)
    #    Centered at Z = 4.20 - 0.72 = 3.48 m so top pole is at exact Z = 4.200 m
    # =========================================================================
    sphere_r = 0.720
    sphere_cz = TARGET_HEIGHT - sphere_r  # 3.480 m
    add_uv_sphere(
        bm, uv_layer,
        center_z=sphere_cz,
        radius=sphere_r,
        u_segs=48,
        v_segs=28,
        z_clip_min=2.905,
        mat_idx=0,
    )

    return finalize_piece_object(PIECE_NAME, bm, mats, expected_height=TARGET_HEIGHT, sharp_angle_deg=34.0)


def main():
    args = parse_args()
    clear_scene()
    mats = build_chess_materials(seed=107)
    pawn_obj = build_pawn(mats)

    glb_path = Path(args.out)
    blend_path = Path(args.blend)
    export_piece(pawn_obj, glb_path, blend_path)
    stats = verify_glb(glb_path)

    assert abs(stats["height"] - TARGET_HEIGHT) < 0.002, f"Height mismatch: {stats['height']}"
    assert abs(stats["min_y"]) < 0.001, f"minY mismatch: {stats['min_y']}"

    if args.render:
        render_chess_showcase(pawn_obj, TARGET_HEIGHT, BASE_RADIUS, Path(args.render_out))


if __name__ == "__main__":
    main()
