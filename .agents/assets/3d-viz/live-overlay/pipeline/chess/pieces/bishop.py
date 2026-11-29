"""Giant Staunton Classical Chess Bishop (CHESS_Piece_Bishop).

Specs:
- Exact height H = 7.40 m (Z = 0.000..7.400 in Blender -> Y = 0.000..7.400 in glTF)
- Base radius R = 2.00 m, centered at (0, 0)
- Stepped Staunton pedestal (Z = 0.00..1.10 m)
- Tall gracefully tapered 18-flute classical column with TWO standable collar ledges
  at Z = 3.20 m and Z = 5.05 m (with Brushed Gold trim rings)
- Iconic tall pointed mitre head (Z = 5.05..6.95 m) with classic diagonal cleft cut
- Crowning finial orb (Z = 6.95..7.40 m)
- Packed 512x512 Carrara Ivory Marble (CHESS_Mat_Body) + Brushed Gold (CHESS_Mat_Trim)
- < 2.2 MB GLB, <= 25,000 tris

Usage:
    blender --background --python pipeline/chess/pieces/bishop.py -- [--render]
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import bpy
import bmesh
from mathutils import Euler, Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kb._common import (
    BLEND_DIR,
    GLB_DIR,
    RENDER_DIR,
    apply_box_uv,
    apply_cylindrical_uv,
    build_chess_materials,
    build_gold_ring,
    build_lathe_object,
    calibrate_and_verify,
    clear_scene,
    ensure_dirs,
    export_piece,
    join_objects,
    render_showcase,
    set_smooth_shading,
)

TARGET_HEIGHT = 7.40
TARGET_BASE_R = 2.00


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    t = max(0.0, min(1.0, (x - edge0) / max(edge1 - edge0, 1e-6)))
    return t * t * (3.0 - 2.0 * t)


def _column_flute_fn(r: float, z: float, theta: float) -> float:
    """Apply 18 classical Doric-style concave flutes along the two column shafts."""
    # Lower shaft flutes: Z in [1.32, 2.86]
    m1 = _smoothstep(1.26, 1.44, z) * (1.0 - _smoothstep(2.72, 2.90, z))
    # Upper shaft flutes: Z in [3.42, 4.68]
    m2 = _smoothstep(3.36, 3.54, z) * (1.0 - _smoothstep(4.56, 4.74, z))
    mask = max(m1, m2)
    if mask <= 1e-5:
        return r
    # Concave flute grooves with crisp narrow fillets between them
    flutes = 18
    c = math.cos(flutes * theta)
    # Shape: flat ridges when c > 0.75, smooth concave channel otherwise
    groove = max(0.0, 0.5 * (1.0 - c)) ** 1.35
    depth = 0.052 * (r / 0.90)
    return r - mask * depth * groove


def build_pedestal_and_column(materials) -> list[bpy.types.Object]:
    """Build the stepped Staunton pedestal + fluted column + two standable collar ledges."""
    parts: list[bpy.types.Object] = []

    # (radius, z, mat_idx) -- 0 = Carrara Marble, 1 = Brushed Gold
    profile = [
        # --- Stepped Staunton Pedestal (Z = 0.00..1.10 m) ---
        (2.00, 0.00, 0),
        (2.00, 0.22, 0),
        (1.97, 0.26, 0),
        (1.92, 0.30, 0),
        # Lower torus
        (1.96, 0.38, 0),
        (1.95, 0.45, 0),
        (1.86, 0.52, 0),
        # Scotia cove
        (1.70, 0.60, 0),
        (1.66, 0.68, 0),
        (1.74, 0.78, 0),
        # Upper pedestal ring & flat step ledge at Z = 0.92 m
        (1.72, 0.88, 0),
        (1.66, 0.92, 0),
        (1.24, 0.92, 0),  # Wide standable pedestal step
        (1.20, 0.98, 0),
        (1.16, 1.06, 0),
        (1.12, 1.10, 0),
    ]

    # --- Lower Fluted Column Shaft (Z = 1.10..2.92 m) ---
    # Sample densely so fluting fade-in/fade-out and entasis curve are silky smooth
    n_low = 18
    for i in range(1, n_low + 1):
        t = i / n_low
        z = 1.10 + t * (2.92 - 1.10)
        # Graceful classical taper with slight entasis
        r = 1.08 - 0.23 * t + 0.025 * math.sin(math.pi * t)
        profile.append((r, z, 0))

    # --- Mid-Height Collar Ledge #1 (Standable flat top at Z = 3.20 m) ---
    profile.extend([
        (0.92, 2.98, 0),
        (1.08, 3.04, 0),
        (1.24, 3.10, 0),
        (1.32, 3.15, 0),
        (1.32, 3.19, 0),
        (1.28, 3.20, 0),  # Standable flat collar ledge (R=1.28 -> 0.80, 0.48 m wide)
        (0.82, 3.20, 0),
        (0.80, 3.25, 0),
        (0.79, 3.32, 0),
    ])

    # --- Upper Fluted Column Shaft (Z = 3.32..4.76 m) ---
    n_up = 16
    for i in range(1, n_up + 1):
        t = i / n_up
        z = 3.32 + t * (4.76 - 3.32)
        r = 0.79 - 0.15 * t + 0.016 * math.sin(math.pi * t)
        profile.append((r, z, 0))

    # --- Mid-Height Collar Ledge #2 / Bishop Neck Collar (Standable flat top at Z = 5.05 m) ---
    profile.extend([
        (0.70, 4.82, 0),
        (0.88, 4.89, 0),
        (1.12, 4.95, 0),
        (1.24, 5.00, 0),
        (1.24, 5.04, 0),
        (1.20, 5.05, 0),  # Standable flat collar ledge (R=1.20 -> 0.72, 0.48 m wide)
        (0.72, 5.05, 0),
        (0.70, 5.08, 0),
    ])

    shaft_obj = build_lathe_object(
        name="Bishop_BaseColumn",
        profile=profile,
        segments=54,
        materials=materials,
        cap_bottom=True,
        cap_top=True,
        flute_fn=_column_flute_fn,
    )
    parts.append(shaft_obj)

    # Brushed Gold Trim Rings (elegant Staunton accents)
    parts.append(build_gold_ring("Bishop_GoldBaseRim", 1.968, 0.25, 0.032, 0.026, 48, materials, 1))
    parts.append(build_gold_ring("Bishop_GoldPedestalCollar", 1.175, 1.07, 0.048, 0.036, 48, materials, 1))
    parts.append(build_gold_ring("Bishop_GoldLedge1_Lower", 1.29, 3.12, 0.044, 0.032, 48, materials, 1))
    parts.append(build_gold_ring("Bishop_GoldLedge1_Upper", 0.815, 3.24, 0.038, 0.028, 44, materials, 1))
    parts.append(build_gold_ring("Bishop_GoldLedge2_Lower", 1.215, 4.97, 0.046, 0.034, 48, materials, 1))
    parts.append(build_gold_ring("Bishop_GoldLedge2_Upper", 0.735, 5.08, 0.042, 0.030, 44, materials, 1))

    return parts


def build_mitre_head(materials) -> list[bpy.types.Object]:
    """Build the tall pointed Staunton mitre head (Z = 5.05..6.95 m) with diagonal cleft cut."""
    parts: list[bpy.types.Object] = []

    # Sculpted ogee/pointed-ovoid mitre profile from Z = 5.05 to Z = 6.95
    mitre_profile = []
    n_steps = 30
    z_start = 5.05
    z_end = 6.95
    for i in range(n_steps + 1):
        t = i / n_steps
        z = z_start + t * (z_end - z_start)
        # Classical Staunton Bishop mitre curve:
        # swells gracefully to max radius ~0.95 at t=0.35, then tapers to a noble pointed tip
        if t < 0.06:
            r = 0.68 + (t / 0.06) * 0.08
        else:
            u = (t - 0.06) / 0.94
            # Tall slender ovoid swelling + gothic pointed taper
            swell = math.sin(math.pi * (u ** 0.68))
            r = 0.15 + 0.81 * (swell ** 0.90)
            if u > 0.74:
                k = (u - 0.74) / 0.26
                r = r * (1.0 - 0.36 * k * k)
        mitre_profile.append((max(r, 0.145), z, 0))

    mitre_obj = build_lathe_object(
        name="Bishop_MitreRaw",
        profile=mitre_profile,
        segments=52,
        materials=materials,
        cap_bottom=True,
        cap_top=True,
    )

    # Create the classic diagonal cleft cutter (deep crisp ~44 deg slot from +X side)
    # Build a rounded-bottom wedge slot so the interior of the cleft looks hand-carved
    bm = bmesh.new()
    # Slot dimensions: long along local X (cut depth), narrow along local Z (slot width), wide along Y
    slot_len = 2.40
    slot_half_w = 0.135  # 27 cm clean monumental cleft gap
    slot_depth_y = 2.80

    # Create a rounded-end profile in XZ (local X: from -0.20 rounded bottom to +2.20 outside)
    pts_xz = []
    n_arc = 10
    for i in range(n_arc + 1):
        ang = math.pi * 0.5 + math.pi * (i / n_arc)
        pts_xz.append((-0.10 + slot_half_w * math.cos(ang), slot_half_w * math.sin(ang)))
    # Slight flare at the mouth of the cleft for sculptural elegance
    pts_xz.append((slot_len, -slot_half_w * 1.18))
    pts_xz.append((slot_len, slot_half_w * 1.18))

    front_verts = [bm.verts.new((px, -slot_depth_y * 0.5, pz)) for (px, pz) in pts_xz]
    back_verts = [bm.verts.new((px, slot_depth_y * 0.5, pz)) for (px, pz) in pts_xz]

    n_p = len(pts_xz)
    bm.faces.new(front_verts)
    bm.faces.new(list(reversed(back_verts)))
    for i in range(n_p):
        inext = (i + 1) % n_p
        bm.faces.new((front_verts[i], back_verts[i], back_verts[inext], front_verts[inext]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    cut_mesh = bpy.data.meshes.new("Bishop_CleftCutter_Mesh")
    bm.to_mesh(cut_mesh)
    bm.free()

    cutter = bpy.data.objects.new("Bishop_CleftCutter", cut_mesh)
    bpy.context.collection.objects.link(cutter)
    # Position the cleft on the upper +X flank, angled cleanly upward at 44 degrees
    cutter.location = Vector((0.08, 0.0, 5.78))
    cutter.rotation_euler = Euler((0.0, math.radians(-44.0), 0.0), "XYZ")

    # Apply Exact Boolean Difference to carve the iconic cleft
    bool_mod = mitre_obj.modifiers.new(name="CleftCut", type="BOOLEAN")
    bool_mod.operation = "DIFFERENCE"
    bool_mod.object = cutter
    bool_mod.solver = "EXACT"

    bpy.context.view_layer.objects.active = mitre_obj
    mitre_obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=bool_mod.name)
    mitre_obj.select_set(False)

    # Remove helper cutter
    bpy.data.objects.remove(cutter, do_unlink=True)
    bpy.data.meshes.remove(cut_mesh, do_unlink=True)

    # Refresh UVs & clean normals on the carved mitre
    apply_box_uv(mitre_obj, scale=0.28)
    set_smooth_shading(mitre_obj)
    parts.append(mitre_obj)

    # --- Crowning Finial Neck & Orb (Z = 6.95..7.40 m) ---
    parts.append(build_gold_ring("Bishop_FinialCollar", 0.175, 6.96, 0.036, 0.026, 40, materials, 1))

    orb_profile = []
    n_orb = 18
    orb_r = 0.215
    orb_cz = 7.185  # Top = 7.185 + 0.215 = 7.400 m exactly
    for i in range(n_orb + 1):
        # Angle from -78 deg (meets neck smoothly) to +90 deg (pole)
        ang = math.radians(-78.0 + 168.0 * (i / n_orb))
        rr = max(0.002, orb_r * math.cos(ang))
        zz = orb_cz + orb_r * math.sin(ang)
        orb_profile.append((rr, zz, 0))

    orb_obj = build_lathe_object(
        name="Bishop_FinialOrb",
        profile=orb_profile,
        segments=40,
        materials=materials,
        cap_bottom=True,
        cap_top=False,
    )
    parts.append(orb_obj)

    return parts


def build_bishop() -> bpy.types.Object:
    clear_scene()
    ensure_dirs()
    materials = build_chess_materials(tex_size=512)

    parts = []
    parts.extend(build_pedestal_and_column(materials))
    parts.extend(build_mitre_head(materials))

    bishop = join_objects(parts, "CHESS_Piece_Bishop")
    return bishop


def main() -> None:
    do_render = "--render" in sys.argv
    bishop = build_bishop()
    stats = calibrate_and_verify(bishop, TARGET_HEIGHT, TARGET_BASE_R)

    glb_path = GLB_DIR / "bishop.glb"
    blend_path = BLEND_DIR / "chess_bishop.blend"
    glb_bytes = export_piece(bishop, glb_path, blend_path)

    print(
        f"[BISHOP] name={stats['name']} H={stats['height']:.4f}m "
        f"minZ={stats['min_z']:.4f}m maxZ={stats['max_z']:.4f}m "
        f"baseR={stats['base_radius']:.4f}m tris={stats['tris']} "
        f"glb={glb_bytes / (1024 * 1024):.3f}MB"
    )

    if do_render:
        out_png = RENDER_DIR / "bishop_showcase.png"
        render_showcase(
            bishop,
            out_png,
            height=TARGET_HEIGHT,
            cam_azimuth_deg=-34.0,
            cam_elev_deg=12.0,
            dist_mult=1.88,
        )
        print(f"[BISHOP] Showcase rendered -> {out_png}")


if __name__ == "__main__":
    main()
