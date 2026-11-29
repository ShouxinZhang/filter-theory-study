"""Giant Staunton Classical Chess Knight (CHESS_Piece_Knight).

Specs:
- Exact height H = 6.60 m (Z = 0.000..6.600 in Blender -> Y = 0.000..6.600 in glTF)
- Base radius R = 2.00 m, centered at (0, 0), facing +X
- Monumental Staunton tiered pedestal (Z = 0.00..1.35 m) with wide flat jump ledge
  at Z = 1.00 m + Brushed Gold collar ring
- High-craft sculpted classical warhorse arched neck & head (Z = 1.35..6.60 m):
  * Graceful S-curved muscular neck, proud forward chest, sculpted jawline/jowl
  * Flat-topped saddle/shoulder parkour ledge at Z = 3.40 m with gold rim trim
  * Noble angular-sculpted snout, flared nostrils, sculpted muzzle & mouth cleft
  * Recessed brow arches & sculpted classical eyes
  * Alert upright pointed ears reaching Z = 6.60 m
  * Deeply carved, flowing ridged classical Parthenon-style mane cascading down neck
- Packed 512x512 Carrara Ivory Marble (CHESS_Mat_Body) + Brushed Gold (CHESS_Mat_Trim)
- < 2.2 MB GLB, <= 25,000 tris

Usage:
    blender --background --python pipeline/chess/pieces/knight.py -- [--render]
"""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import List

import bpy
import bmesh
from mathutils import Euler, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kb._common import (
    BLEND_DIR,
    GLB_DIR,
    RENDER_DIR,
    apply_box_uv,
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

TARGET_HEIGHT = 6.60
TARGET_BASE_R = 2.00


def build_pedestal(materials) -> list[bpy.types.Object]:
    """Build the monumental Staunton tiered pedestal (Z = 0.00..1.35 m) with jump ledge at Z = 1.00 m."""
    parts: list[bpy.types.Object] = []

    profile = [
        # Wide grounded plinth (R = 2.00 m)
        (2.00, 0.00, 0),
        (2.00, 0.24, 0),
        (1.96, 0.28, 0),
        (1.90, 0.32, 0),
        # Lower classical torus
        (1.96, 0.42, 0),
        (1.94, 0.50, 0),
        (1.84, 0.58, 0),
        # Concave scotia cove
        (1.68, 0.68, 0),
        (1.66, 0.78, 0),
        (1.76, 0.90, 0),
        # Wide flat jump ledge at Z = 1.00 m (R = 1.74 -> 1.24, 0.50 m standable rim)
        (1.76, 0.98, 0),
        (1.72, 1.00, 0),
        (1.24, 1.00, 0),
        # Upper pedestal collar transitioning into warhorse chest
        (1.22, 1.08, 0),
        (1.26, 1.18, 0),
        (1.22, 1.28, 0),
        (1.16, 1.35, 0),
    ]

    ped = build_lathe_object(
        name="Knight_Pedestal",
        profile=profile,
        segments=48,
        materials=materials,
        cap_bottom=True,
        cap_top=True,
    )
    parts.append(ped)

    # Brushed Gold collar rings
    parts.append(build_gold_ring("Knight_GoldBaseRim", 1.968, 0.26, 0.032, 0.026, 48, materials, 1))
    parts.append(build_gold_ring("Knight_GoldJumpRim", 1.745, 0.94, 0.034, 0.024, 48, materials, 1))
    parts.append(build_gold_ring("Knight_GoldNeckCollar", 1.245, 1.20, 0.056, 0.042, 48, materials, 1))

    return parts


def _cross_section_ring(
    center: Vector,
    forward: Vector,
    side: Vector,
    r_fwd: float,
    r_back: float,
    r_side: float,
    n_pts: int = 14,
    jowl_bulge: float = 0.0,
    ridge_dorsal: float = 0.0,
    cheek_hollow: float = 0.0,
    chest_keel: float = 0.0,
) -> List[Vector]:
    """Generate a sculpted anatomical cross-section ring around `center`.

    `forward` points toward the ventral/chest/throat/jaw side (a = 0).
    `-forward` points toward the dorsal/mane/forehead/nasal-bridge side (a = pi).
    `side` points toward +Y (a = pi/2).
    """
    pts: List[Vector] = []
    for i in range(n_pts):
        a = (2.0 * math.pi * i) / n_pts
        ca = math.cos(a)
        sa = math.sin(a)

        rf = r_fwd if ca >= 0.0 else r_back

        # Sculpted dorsal ridge (neck crest / nasal bridge)
        if ridge_dorsal > 0.0 and ca < 0.0:
            rf *= 1.0 + ridge_dorsal * ((-ca) ** 2.2)

        # Subtle sculpted pectoral keel on lower chest (+ca)
        if chest_keel > 0.0 and ca > 0.0:
            rf *= 1.0 + chest_keel * (ca ** 2.5)

        rs = r_side
        # Prominent rounded warhorse jowl/cheekbone toward the ventral-lateral sides (ca > 0.05)
        if jowl_bulge > 0.0 and ca > -0.15:
            w = math.exp(-((ca - 0.42) / 0.42) ** 2)
            rs *= 1.0 + jowl_bulge * w
        # Subtle sculpted hollow along the upper sides of the muzzle/forehead
        if cheek_hollow > 0.0 and ca < -0.10:
            w = math.exp(-((ca + 0.50) / 0.38) ** 2)
            rs *= 1.0 - cheek_hollow * w

        p = center + forward * (rf * ca) + side * (rs * sa)
        pts.append(p)
    return pts


def build_warhorse_body_and_head(materials) -> bpy.types.Object:
    """Build a continuous, smooth, subsurf-sculpted Staunton warhorse neck & head facing +X."""
    # (cx, cz, pitch_deg, r_fwd(chest/throat/chin), r_back(back/mane/bridge), r_side,
    #  jowl_bulge, ridge_dorsal, cheek_hollow, chest_keel)
    # tangent T = (sin(p), 0, cos(p)); forward F = (cos(p), 0, -sin(p))
    sections_spec = [
        # Pedestal collar anchor (Z = 1.28..1.80)
        (0.00, 1.28,   0.0, 1.14, 1.14, 1.12, 0.00, 0.00, 0.00, 0.00),
        (0.08, 1.72,   6.0, 1.18, 1.04, 1.00, 0.00, 0.02, 0.00, 0.06),
        # Proud forward muscular chest (Z = 2.25..2.85)
        (0.18, 2.26,   2.0, 1.16, 0.98, 0.90, 0.00, 0.04, 0.00, 0.08),
        (0.14, 2.82, -10.0, 1.04, 0.96, 0.80, 0.00, 0.06, 0.02, 0.06),
        # Shoulder/neck base narrowing gracefully into S-curve (Z = 3.38..4.55)
        (-0.02, 3.38, -16.0, 0.88, 0.90, 0.70, 0.00, 0.08, 0.04, 0.04),
        (-0.18, 3.96, -10.0, 0.74, 0.84, 0.61, 0.00, 0.09, 0.06, 0.02),
        (-0.26, 4.54,   4.0, 0.62, 0.78, 0.54, 0.00, 0.08, 0.06, 0.00),
        # High proud arched neck rising into throatlatch (Z = 5.06..5.48)
        (-0.18, 5.06,  24.0, 0.50, 0.72, 0.49, 0.06, 0.06, 0.06, 0.00),
        # Distinct throatlatch indentation & high poll arch
        (0.02, 5.44,  54.0, 0.44, 0.64, 0.48, 0.22, 0.04, 0.06, 0.00),
        # Bold sculpted jawline / cheek jowl (classic Staunton angular cheek!)
        (0.28, 5.52,  84.0, 0.72, 0.52, 0.53, 0.30, 0.02, 0.08, 0.00),
        # Cranium / forehead & brow region
        (0.58, 5.38, 110.0, 0.60, 0.46, 0.47, 0.16, 0.04, 0.14, 0.00),
        # Refined Roman nasal bridge tapering sharply toward muzzle
        (0.92, 5.14, 120.0, 0.41, 0.40, 0.37, 0.04, 0.07, 0.16, 0.00),
        (1.24, 4.88, 124.0, 0.33, 0.35, 0.31, 0.00, 0.07, 0.14, 0.00),
        # Pre-muzzle taper
        (1.52, 4.64, 125.0, 0.30, 0.33, 0.29, 0.00, 0.05, 0.08, 0.00),
        # Sculpted flared muzzle & proud upper lip
        (1.74, 4.46, 125.0, 0.33, 0.35, 0.32, 0.08, 0.04, 0.02, 0.00),
        # Crisp sculpted snout end (classical equine muzzle, slightly chiseled)
        (1.88, 4.34, 125.0, 0.24, 0.25, 0.25, 0.04, 0.02, 0.00, 0.00),
        (1.94, 4.28, 125.0, 0.11, 0.12, 0.13, 0.00, 0.00, 0.00, 0.00),
    ]

    bm = bmesh.new()
    n_ring = 14
    side_vec = Vector((0.0, 1.0, 0.0))
    rings: List[List[bmesh.types.BMVert]] = []

    for spec in sections_spec:
        cx, cz, pitch_deg, r_fwd, r_back, r_side, jowl, ridge_d, hollow, keel = spec
        p = math.radians(pitch_deg)
        fwd = Vector((math.cos(p), 0.0, -math.sin(p)))
        pts = _cross_section_ring(
            center=Vector((cx, 0.0, cz)),
            forward=fwd,
            side=side_vec,
            r_fwd=r_fwd,
            r_back=r_back,
            r_side=r_side,
            n_pts=n_ring,
            jowl_bulge=jowl,
            ridge_dorsal=ridge_d,
            cheek_hollow=hollow,
            chest_keel=keel,
        )
        rings.append([bm.verts.new(pt) for pt in pts])

    # Carve a distinct classical mouth cleft & lower lip definition on rings 13, 14, 15
    for r_idx, depth in ((13, 0.05), (14, 0.105), (15, 0.085)):
        ring = rings[r_idx]
        # Index 0 is chin/lower lip, 1 and n_ring-1 are the mouth corners
        ring[0].co.x -= depth * 0.65
        ring[0].co.z += depth * 0.45
        for i in (1, n_ring - 1):
            ring[i].co.y *= (1.0 - depth * 1.65)
            ring[i].co.x -= depth * 0.55
            ring[i].co.z += depth * 0.40

    # Subtle recessed eye sockets on ring 10 (forehead/eye level)
    eye_ring = rings[10]
    for i in (4, n_ring - 4):
        eye_ring[i].co.y *= 0.87

    # Loft quads
    for i in range(len(rings) - 1):
        r0 = rings[i]
        r1 = rings[i + 1]
        for s in range(n_ring):
            sn = (s + 1) % n_ring
            f = bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
            f.material_index = 0
            f.smooth = True

    # Cap bottom & snout tip
    c_bot = bm.verts.new(Vector((0.0, 0.0, 1.28)))
    for s in range(n_ring):
        sn = (s + 1) % n_ring
        f = bm.faces.new((c_bot, rings[0][sn], rings[0][s]))
        f.material_index = 0
        f.smooth = False

    c_tip = bm.verts.new(Vector((1.97, 0.0, 4.25)))
    last = rings[-1]
    for s in range(n_ring):
        sn = (s + 1) % n_ring
        f = bm.faces.new((c_tip, last[s], last[sn]))
        f.material_index = 0
        f.smooth = True

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("Knight_BodyHead_Mesh")
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new("Knight_BodyHead", mesh)
    bpy.context.collection.objects.link(obj)
    for m in materials:
        obj.data.materials.append(m)

    sub = obj.modifiers.new("Subsurf", type="SUBSURF")
    sub.levels = 2
    sub.render_levels = 2
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=sub.name)
    obj.select_set(False)

    apply_box_uv(obj, scale=0.26)
    set_smooth_shading(obj)
    return obj


def build_saddle_shoulder_ledge(materials) -> list[bpy.types.Object]:
    """Build a dignified sculpted flat-topped saddle/shoulder parkour ledge at Z = 3.40 m."""
    parts: list[bpy.types.Object] = []

    bm = bmesh.new()
    layers = [
        (2.82, -1.04, -0.25, 0.62),
        (3.08, -1.26, -0.22, 0.72),
        (3.26, -1.40, -0.20, 0.78),
        (3.36, -1.44, -0.18, 0.80),
        (3.40, -1.40, -0.18, 0.76),
    ]
    n_arc = 18
    rings = []
    for z, xb, xf, hy in layers:
        ring = []
        for i in range(n_arc):
            ang = -math.pi * 0.5 + (2.0 * math.pi * i) / n_arc
            ca, sa = math.cos(ang), math.sin(ang)
            px = xf + (0.14 * ca if ca >= 0.0 else (xf - xb) * ca)
            py = hy * sa
            ring.append(bm.verts.new((px, py, z)))
        rings.append(ring)

    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        for s in range(n_arc):
            sn = (s + 1) % n_arc
            f = bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
            f.material_index = 0
            f.smooth = True

    top_f = bm.faces.new(rings[-1])
    top_f.material_index = 0
    top_f.smooth = False
    bot_f = bm.faces.new(list(reversed(rings[0])))
    bot_f.material_index = 0
    bot_f.smooth = False

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("Knight_SaddleLedge_Mesh")
    bm.to_mesh(mesh)
    bm.free()

    saddle = bpy.data.objects.new("Knight_SaddleLedge", mesh)
    bpy.context.collection.objects.link(saddle)
    for m in materials:
        saddle.data.materials.append(m)
    apply_box_uv(saddle, scale=0.28)
    parts.append(saddle)

    # Brushed-gold saddle trim band hugging the terrace edge at Z = 3.32 m
    bm2 = bmesh.new()
    trim_z = 3.31
    tube_r = 0.036
    minor = 10
    t_rings = []
    for i in range(n_arc):
        ang = -math.pi * 0.5 + (2.0 * math.pi * i) / n_arc
        ca, sa = math.cos(ang), math.sin(ang)
        cx = -0.18 + (0.12 * ca if ca >= 0.0 else 1.24 * ca)
        cy = 0.79 * sa
        out_dir = Vector((ca, sa, 0.0)).normalized()
        ring = []
        for j in range(minor):
            phi = 2.0 * math.pi * j / minor
            pt = Vector((cx, cy, trim_z)) + out_dir * (tube_r * math.cos(phi)) + Vector((0, 0, tube_r * math.sin(phi)))
            ring.append(bm2.verts.new(pt))
        t_rings.append(ring)

    for i in range(n_arc):
        inext = (i + 1) % n_arc
        for j in range(minor):
            jnext = (j + 1) % minor
            f = bm2.faces.new((t_rings[i][j], t_rings[inext][j], t_rings[inext][jnext], t_rings[i][jnext]))
            f.material_index = 1
            f.smooth = True

    bmesh.ops.recalc_face_normals(bm2, faces=bm2.faces)
    t_mesh = bpy.data.meshes.new("Knight_SaddleTrim_Mesh")
    bm2.to_mesh(t_mesh)
    bm2.free()
    trim_obj = bpy.data.objects.new("Knight_SaddleTrim", t_mesh)
    bpy.context.collection.objects.link(trim_obj)
    for m in materials:
        trim_obj.data.materials.append(m)
    apply_box_uv(trim_obj, scale=0.5)
    parts.append(trim_obj)

    return parts


def build_flowing_mane(materials) -> bpy.types.Object:
    """Build a deeply carved, flowing ridged classical Parthenon-style mane."""
    # Dense spine following the dorsal arch of the neck from forelock down to saddle (Z = 6.0 -> 3.38)
    # Sampled at 25 stations so 8 crisp sculpted crest waves survive Subsurf cleanly!
    ctrl_pts = [
        (0.28, 5.84, 0.22, 0.13),  # Forelock
        (0.02, 6.02, 0.34, 0.16),  # High poll
        (-0.28, 5.96, 0.44, 0.19),
        (-0.56, 5.72, 0.50, 0.21),
        (-0.78, 5.34, 0.54, 0.23),
        (-0.92, 4.86, 0.54, 0.24),
        (-0.98, 4.34, 0.52, 0.24),
        (-1.00, 3.84, 0.44, 0.23),
        (-0.96, 3.42, 0.22, 0.18),
    ]

    # Interpolate smoothly to 25 stations with bold scalloped classical ridges
    def interp_ctrl(t: float):
        f = t * (len(ctrl_pts) - 1)
        i0 = min(int(f), len(ctrl_pts) - 2)
        u = f - i0
        a, b = ctrl_pts[i0], ctrl_pts[i0 + 1]
        return tuple(a[k] * (1.0 - u) + b[k] * u for k in range(4))

    n_st = 25
    stations = [interp_ctrl(i / (n_st - 1)) for i in range(n_st)]

    bm = bmesh.new()
    rings: List[List[bmesh.types.BMVert]] = []

    for idx, (xi, zi, base_len, hw) in enumerate(stations):
        t = idx / (n_st - 1)
        if idx == 0:
            tx, tz = stations[1][0] - xi, stations[1][1] - zi
        elif idx == n_st - 1:
            tx, tz = xi - stations[idx - 1][0], zi - stations[idx - 1][1]
        else:
            tx = stations[idx + 1][0] - stations[idx - 1][0]
            tz = stations[idx + 1][1] - stations[idx - 1][1]

        norm = Vector((-tz, 0.0, tx))
        norm = norm.normalized() if norm.length > 1e-6 else Vector((-1.0, 0.0, 0.0))
        if norm.x > 0.25 and norm.z < 0.25:
            norm = -norm

        # Envelope fades cleanly at forelock & saddle ends
        env = math.sin(math.pi * t) ** 0.55
        # 7 bold sculpted Staunton mane locks (peaks & carved notches along the crest)
        wave = 0.135 * env * math.sin(t * 7.0 * 2.0 * math.pi)
        # Side-fluting groove width modulation for carved hair ridges
        side_ridge = 1.0 + 0.16 * env * math.cos(t * 7.0 * 2.0 * math.pi)
        lat_sway = 0.038 * env * math.sin(t * 3.5 * 2.0 * math.pi)

        clen = max(0.08, base_len + wave)
        root = Vector((xi, 0.0, zi)) - norm * 0.24
        step1 = Vector((xi, 0.0, zi)) + norm * (clen * 0.34)
        step2 = Vector((xi, 0.0, zi)) + norm * (clen * 0.70)
        tip = Vector((xi, 0.0, zi)) + norm * clen

        # Stepped ridged cross-section (10 pts) gives dramatic chiaroscuro grooves down the mane
        w1 = hw * 0.98 * side_ridge
        w2 = hw * 0.56 * side_ridge
        w3 = hw * 0.15

        pts = [
            root,
            root + Vector((0, hw * 0.80, 0)),
            step1 + Vector((0, w1 + lat_sway * 0.4, 0)),
            step2 + Vector((0, w2 + lat_sway * 0.8, 0)),
            tip + Vector((0, w3 + lat_sway, 0)),
            tip + Vector((0, -w3 + lat_sway, 0)),
            step2 + Vector((0, -w2 + lat_sway * 0.8, 0)),
            step1 + Vector((0, -w1 + lat_sway * 0.4, 0)),
            root + Vector((0, -hw * 0.80, 0)),
        ]
        rings.append([bm.verts.new(p) for p in pts])

    n_p = len(rings[0])
    for i in range(n_st - 1):
        r0, r1 = rings[i], rings[i + 1]
        for s in range(n_p):
            sn = (s + 1) % n_p
            f = bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
            f.material_index = 0
            f.smooth = True

    bm.faces.new(list(reversed(rings[0]))).material_index = 0
    bm.faces.new(rings[-1]).material_index = 0

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("Knight_Mane_Mesh")
    bm.to_mesh(mesh)
    bm.free()

    mane = bpy.data.objects.new("Knight_Mane", mesh)
    bpy.context.collection.objects.link(mane)
    for m in materials:
        mane.data.materials.append(m)

    # Subsurf level 1 preserves crisp classical carved ridges while staying silky smooth
    sub = mane.modifiers.new("Subsurf", type="SUBSURF")
    sub.levels = 1
    sub.render_levels = 1
    bpy.context.view_layer.objects.active = mane
    mane.select_set(True)
    bpy.ops.object.modifier_apply(modifier=sub.name)
    mane.select_set(False)

    apply_box_uv(mane, scale=0.30)
    set_smooth_shading(mane)
    return mane


def build_ears(materials) -> list[bpy.types.Object]:
    """Build sculpted upright pointed classical warhorse ears reaching Z = 6.60 m."""
    ears: list[bpy.types.Object] = []
    for side_sign, tag in ((1.0, "L"), (-1.0, "R")):
        bm = bmesh.new()
        ear_layers = [
            (0.00, 0.21, 0.15, 0.00),
            (0.22, 0.19, 0.14, 0.04),
            (0.45, 0.15, 0.12, 0.06),
            (0.65, 0.095, 0.08, 0.04),
            (0.79, 0.045, 0.04, 0.02),
            (0.86, 0.014, 0.014, 0.00),
        ]
        n_seg = 12
        rings = []
        for z, rx, ry, scoop in ear_layers:
            ring = []
            for i in range(n_seg):
                a = 2.0 * math.pi * i / n_seg
                ca, sa = math.cos(a), math.sin(a)
                px = rx * ca
                py = ry * sa
                if ca > 0.15:
                    px -= scoop * ((ca - 0.15) / 0.85)
                ring.append(bm.verts.new((px, py, z)))
            rings.append(ring)

        for i in range(len(rings) - 1):
            r0, r1 = rings[i], rings[i + 1]
            for s in range(n_seg):
                sn = (s + 1) % n_seg
                f = bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
                f.material_index = 0
                f.smooth = True

        bm.faces.new(list(reversed(rings[0]))).material_index = 0
        bm.faces.new(rings[-1]).material_index = 0
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

        mesh = bpy.data.meshes.new(f"Knight_Ear_{tag}_Mesh")
        bm.to_mesh(mesh)
        bm.free()

        ear = bpy.data.objects.new(f"Knight_Ear_{tag}", mesh)
        bpy.context.collection.objects.link(ear)
        for m in materials:
            ear.data.materials.append(m)

        ear.location = Vector((0.12, side_sign * 0.26, 5.76))
        ear.rotation_euler = Euler(
            (side_sign * math.radians(-13.0), math.radians(12.0), side_sign * math.radians(15.0)),
            "XYZ",
        )

        sub = ear.modifiers.new("Subsurf", type="SUBSURF")
        sub.levels = 1
        sub.render_levels = 1
        bpy.context.view_layer.objects.active = ear
        ear.select_set(True)
        bpy.ops.object.modifier_apply(modifier=sub.name)
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        ear.select_set(False)

        apply_box_uv(ear, scale=0.45)
        set_smooth_shading(ear)
        ears.append(ear)

    return ears


def build_facial_sculpture(materials) -> list[bpy.types.Object]:
    """Add sculpted classical brow arches, eyes, flared nostrils, and refined chest collar."""
    parts: list[bpy.types.Object] = []

    for side_sign, tag in ((1.0, "L"), (-1.0, "R")):
        # 1. Sculpted brow ridge framing the recessed eye
        bpy.ops.mesh.primitive_uv_sphere_add(segments=14, ring_count=8, radius=1.0)
        brow = bpy.context.active_object
        brow.name = f"Knight_Brow_{tag}"
        brow.scale = (0.19, 0.085, 0.072)
        brow.location = Vector((0.68, side_sign * 0.39, 5.47))
        brow.rotation_euler = Euler(
            (side_sign * math.radians(-18.0), math.radians(28.0), side_sign * math.radians(-20.0)),
            "XYZ",
        )
        for m in materials:
            brow.data.materials.append(m)
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        apply_box_uv(brow, scale=0.45)
        set_smooth_shading(brow)
        parts.append(brow)

        # 2. Sculpted classical eyeball nestled cleanly in the socket
        bpy.ops.mesh.primitive_uv_sphere_add(segments=14, ring_count=10, radius=0.088)
        eye = bpy.context.active_object
        eye.name = f"Knight_Eye_{tag}"
        eye.scale = (1.12, 0.65, 0.88)
        eye.location = Vector((0.70, side_sign * 0.405, 5.38))
        eye.rotation_euler = Euler((0.0, math.radians(24.0), side_sign * math.radians(-22.0)), "XYZ")
        for m in materials:
            eye.data.materials.append(m)
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        apply_box_uv(eye, scale=0.6)
        set_smooth_shading(eye)
        parts.append(eye)

        # 3. Bold sculpted flared nostril wing on the muzzle flank
        bpy.ops.mesh.primitive_torus_add(
            major_segments=16,
            minor_segments=8,
            major_radius=0.092,
            minor_radius=0.038,
        )
        nostril = bpy.context.active_object
        nostril.name = f"Knight_Nostril_{tag}"
        nostril.scale = (1.42, 0.72, 0.82)
        nostril.location = Vector((1.65, side_sign * 0.275, 4.58))
        nostril.rotation_euler = Euler(
            (side_sign * math.radians(76.0), math.radians(34.0), side_sign * math.radians(-20.0)),
            "XYZ",
        )
        for m in materials:
            nostril.data.materials.append(m)
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        apply_box_uv(nostril, scale=0.6)
        set_smooth_shading(nostril)
        parts.append(nostril)

    return parts


def build_knight() -> bpy.types.Object:
    clear_scene()
    ensure_dirs()
    materials = build_chess_materials(tex_size=512)

    parts = []
    parts.extend(build_pedestal(materials))
    parts.append(build_warhorse_body_and_head(materials))
    parts.extend(build_saddle_shoulder_ledge(materials))
    parts.append(build_flowing_mane(materials))
    parts.extend(build_ears(materials))
    parts.extend(build_facial_sculpture(materials))

    knight = join_objects(parts, "CHESS_Piece_Knight")
    return knight


def main() -> None:
    do_render = "--render" in sys.argv
    knight = build_knight()
    stats = calibrate_and_verify(knight, TARGET_HEIGHT, TARGET_BASE_R)

    glb_path = GLB_DIR / "knight.glb"
    blend_path = BLEND_DIR / "chess_knight.blend"
    glb_bytes = export_piece(knight, glb_path, blend_path)

    print(
        f"[KNIGHT] name={stats['name']} H={stats['height']:.4f}m "
        f"minZ={stats['min_z']:.4f}m maxZ={stats['max_z']:.4f}m "
        f"baseR={stats['base_radius']:.4f}m tris={stats['tris']} "
        f"glb={glb_bytes / (1024 * 1024):.3f}MB"
    )

    if do_render:
        out_png = RENDER_DIR / "knight_showcase.png"
        render_showcase(
            knight,
            out_png,
            height=TARGET_HEIGHT,
            cam_azimuth_deg=-60.0,
            cam_elev_deg=11.0,
            dist_mult=1.95,
        )
        print(f"[KNIGHT] Showcase rendered -> {out_png}")


if __name__ == "__main__":
    main()
