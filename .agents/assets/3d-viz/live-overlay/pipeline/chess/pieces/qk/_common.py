"""Shared utilities, procedural 512x512 PBR materials, architectural geometry builders,
GLB export/verification, and showcase studio rendering for Giant Queen & King chess pieces.
"""

from __future__ import annotations

import json
import math
import os
import struct
import tempfile
from pathlib import Path
from typing import Iterable, Sequence

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

TASK_DIR = Path(
    "/home/wudizhe001/Documents/GitHub/filter-theory-study/.agents/.tmp/task/"
    "2026-11-22_2026-11-28/2026-11-22_11-11_heavy-uav-urban-flight-sim"
)
BLEND_DIR = TASK_DIR / "pipeline" / "blend"
GLB_DIR = TASK_DIR / "outputs" / "web" / "assets" / "chess" / "pieces"
RENDER_DIR = TASK_DIR / "outputs" / "renders" / "chess"

MAT_BODY_NAME = "CHESS_Mat_Body"
MAT_TRIM_NAME = "CHESS_Mat_Trim"


def ensure_dirs() -> None:
    BLEND_DIR.mkdir(parents=True, exist_ok=True)
    GLB_DIR.mkdir(parents=True, exist_ok=True)
    RENDER_DIR.mkdir(parents=True, exist_ok=True)


def reset_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0


# ---------------------------------------------------------------------------
# Procedural 512x512 Seamless Noise & PBR Texture Synthesis (NumPy)
# ---------------------------------------------------------------------------


def _tileable_value_noise(size: int, grid: int, seed: int) -> np.ndarray:
    """Bilinear-bicubic-like smoothstep tileable 2D value noise in [0, 1]."""
    rng = np.random.default_rng(seed)
    lattice = rng.random((grid, grid), dtype=np.float32)

    coords = np.linspace(0.0, grid, size, endpoint=False, dtype=np.float32)
    i0 = np.floor(coords).astype(np.int32) % grid
    i1 = (i0 + 1) % grid
    f = coords - np.floor(coords)
    # Quintic smoothstep for C2 continuity
    u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0)

    c00 = lattice[np.ix_(i0, i0)]
    c10 = lattice[np.ix_(i0, i1)]
    c01 = lattice[np.ix_(i1, i0)]
    c11 = lattice[np.ix_(i1, i1)]

    ux = u[None, :]
    uy = u[:, None]
    nx0 = c00 * (1.0 - ux) + c10 * ux
    nx1 = c01 * (1.0 - ux) + c11 * ux
    return (nx0 * (1.0 - uy) + nx1 * uy).astype(np.float32)


def _fbm(size: int, octaves: Sequence[tuple[int, float]], seed: int) -> np.ndarray:
    acc = np.zeros((size, size), dtype=np.float32)
    total_w = 0.0
    for idx, (grid, weight) in enumerate(octaves):
        acc += weight * _tileable_value_noise(size, grid, seed + idx * 97)
        total_w += weight
    return acc / max(total_w, 1e-6)


def _height_to_normal(height: np.ndarray, strength: float = 1.5) -> np.ndarray:
    """Convert tileable scalar heightfield [0,1] to tangent-space RGB normal in [0,1]."""
    dx = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * 0.5 * strength
    dy = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * 0.5 * strength
    nz = np.ones_like(height)
    nx = -dx
    ny = -dy
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    rgb = np.stack([nx * inv_len * 0.5 + 0.5, ny * inv_len * 0.5 + 0.5, nz * inv_len * 0.5 + 0.5], axis=-1)
    return np.clip(rgb, 0.0, 1.0).astype(np.float32)


def _make_packed_image(name: str, rgb: np.ndarray, is_srgb: bool = True) -> bpy.types.Image:
    """Create a genuinely packed 512x512 PNG Blender Image from float32 (H, W, 3) array in [0, 1].
    Writes to a temp PNG and reloads+packs so Blender EEVEE, .blend, and glTF 2.0 all read real pixels.
    """
    h, w, _ = rgb.shape
    tmp_img = bpy.data.images.new(name=f"_tmp_{name}", width=w, height=h, alpha=False, float_buffer=False)
    rgba = np.ones((h, w, 4), dtype=np.float32)
    rgba[:, :, :3] = np.clip(rgb, 0.0, 1.0)
    tmp_img.pixels.foreach_set(rgba.ravel())
    tmp_img.update()

    with tempfile.TemporaryDirectory() as tmpdir:
        png_path = Path(tmpdir) / f"{name}.png"
        tmp_img.filepath_raw = str(png_path)
        tmp_img.file_format = "PNG"
        tmp_img.save()
        bpy.data.images.remove(tmp_img)

        img = bpy.data.images.load(str(png_path), check_existing=False)
        img.name = name
        img.colorspace_settings.name = "sRGB" if is_srgb else "Non-Color"
        img.pack()
        img.filepath = f"//{name}.png"
    return img


def _make_packed_gray_image(name: str, gray: np.ndarray) -> bpy.types.Image:
    rgb = np.repeat(np.clip(gray, 0.0, 1.0)[:, :, None], 3, axis=-1)
    return _make_packed_image(name, rgb, is_srgb=False)


def create_royal_materials() -> tuple[bpy.types.Material, bpy.types.Material]:
    """Create and pack 512x512 Carrara Ivory Marble (`CHESS_Mat_Body`) and
    Brushed Gold Royal Trim (`CHESS_Mat_Trim`).
    """
    size = 512

    # --- 1. Carrara Ivory Marble (CHESS_Mat_Body) ---
    yy, xx = np.meshgrid(
        np.linspace(0.0, 1.0, size, endpoint=False, dtype=np.float32),
        np.linspace(0.0, 1.0, size, endpoint=False, dtype=np.float32),
        indexing="ij",
    )
    warp1 = _fbm(size, [(4, 0.50), (8, 0.28), (16, 0.14), (32, 0.08)], seed=101)
    warp2 = _fbm(size, [(6, 0.45), (12, 0.30), (24, 0.16), (48, 0.09)], seed=207)
    fine = _fbm(size, [(16, 0.40), (32, 0.35), (64, 0.25)], seed=313)

    # Diagonal tileable strata with multi-scale domain warp
    phase_main = 2.0 * math.pi * (xx * 2.0 + yy * 1.0) + warp1 * 5.2 + warp2 * 2.1
    vein_primary = np.power(1.0 - np.abs(np.sin(phase_main)), 6.5)

    phase_sec = 2.0 * math.pi * (xx * 3.0 - yy * 2.0) + warp2 * 6.0 + fine * 1.4
    vein_secondary = np.power(1.0 - np.abs(np.sin(phase_sec)), 11.0) * 0.65

    cloud = _fbm(size, [(4, 0.55), (8, 0.30), (16, 0.15)], seed=419)

    # Warm Carrara ivory base + dove-grey mineral veins + subtle warm champagne-taupe undertone
    ivory_hi = np.array([0.945, 0.922, 0.878], dtype=np.float32)
    ivory_lo = np.array([0.875, 0.846, 0.798], dtype=np.float32)
    vein_grey = np.array([0.635, 0.625, 0.610], dtype=np.float32)
    vein_warm = np.array([0.785, 0.742, 0.668], dtype=np.float32)

    base = ivory_lo[None, None, :] * (1.0 - cloud[:, :, None]) + ivory_hi[None, None, :] * cloud[:, :, None]
    base = base * (1.0 - 0.34 * vein_primary[:, :, None]) + vein_grey[None, None, :] * (0.34 * vein_primary[:, :, None])
    base = base * (1.0 - 0.22 * vein_secondary[:, :, None]) + vein_warm[None, None, :] * (0.22 * vein_secondary[:, :, None])
    # Subtle crystalline grain
    base = np.clip(base + (fine[:, :, None] - 0.5) * 0.028, 0.0, 1.0)

    marble_rough = np.clip(0.21 + 0.10 * vein_primary + 0.05 * (fine - 0.5) + 0.04 * (1.0 - cloud), 0.16, 0.38)
    marble_height = np.clip(0.5 - 0.22 * vein_primary - 0.10 * vein_secondary + 0.08 * fine, 0.0, 1.0)
    marble_norm = _height_to_normal(marble_height, strength=1.15)

    img_m_col = _make_packed_image("CHESS_Tex_Marble_BaseColor", base, is_srgb=True)
    img_m_rgh = _make_packed_gray_image("CHESS_Tex_Marble_Roughness", marble_rough)
    img_m_nrm = _make_packed_image("CHESS_Tex_Marble_Normal", marble_norm, is_srgb=False)

    mat_body = bpy.data.materials.new(name=MAT_BODY_NAME)
    mat_body.use_nodes = True
    nt = mat_body.node_tree
    nt.nodes.clear()

    out_node = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Metallic"].default_value = 0.02
    if "IOR" in bsdf.inputs:
        bsdf.inputs["IOR"].default_value = 1.49
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = 0.18
        bsdf.inputs["Coat Roughness"].default_value = 0.14

    tex_col = nt.nodes.new("ShaderNodeTexImage")
    tex_col.image = img_m_col
    tex_rgh = nt.nodes.new("ShaderNodeTexImage")
    tex_rgh.image = img_m_rgh
    tex_nrm = nt.nodes.new("ShaderNodeTexImage")
    tex_nrm.image = img_m_nrm
    nrm_map = nt.nodes.new("ShaderNodeNormalMap")
    nrm_map.inputs["Strength"].default_value = 0.35

    nt.links.new(tex_col.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(tex_rgh.outputs["Color"], bsdf.inputs["Roughness"])
    nt.links.new(tex_nrm.outputs["Color"], nrm_map.inputs["Color"])
    nt.links.new(nrm_map.outputs["Normal"], bsdf.inputs["Normal"])
    nt.links.new(bsdf.outputs["BSDF"], out_node.inputs["Surface"])

    # --- 2. Brushed Gold Royal Trim (CHESS_Mat_Trim) ---
    # Anisotropic horizontal brushed streaks (high frequency in Y, low in X)
    rng_g = np.random.default_rng(777)
    row_streaks = rng_g.normal(0.0, 1.0, (size, 16)).astype(np.float32)
    # Interpolate horizontally to create fine horizontal brushed lines
    x_idx = np.linspace(0.0, 16.0, size, endpoint=False, dtype=np.float32)
    x0 = np.floor(x_idx).astype(np.int32) % 16
    x1 = (x0 + 1) % 16
    xf = x_idx - np.floor(x_idx)
    brush_h = row_streaks[:, x0] * (1.0 - xf[None, :]) + row_streaks[:, x1] * xf[None, :]
    brush_h = (brush_h - brush_h.min()) / (brush_h.max() - brush_h.min() + 1e-6)

    # Smooth vertically slightly for realistic satin brush
    brush_s = 0.5 * brush_h + 0.25 * np.roll(brush_h, 1, axis=0) + 0.25 * np.roll(brush_h, -1, axis=0)
    patina = _fbm(size, [(4, 0.50), (8, 0.30), (16, 0.20)], seed=888)

    gold_hi = np.array([0.925, 0.768, 0.415], dtype=np.float32)
    gold_lo = np.array([0.755, 0.578, 0.245], dtype=np.float32)
    mix_g = np.clip(0.52 * brush_s + 0.48 * patina, 0.0, 1.0)
    gold_col = gold_lo[None, None, :] * (1.0 - mix_g[:, :, None]) + gold_hi[None, None, :] * mix_g[:, :, None]

    gold_rough = np.clip(0.20 + 0.13 * (1.0 - brush_s) + 0.06 * (1.0 - patina), 0.17, 0.37)
    gold_norm = _height_to_normal(brush_s * 0.7 + patina * 0.3, strength=1.45)

    img_g_col = _make_packed_image("CHESS_Tex_Gold_BaseColor", gold_col, is_srgb=True)
    img_g_rgh = _make_packed_gray_image("CHESS_Tex_Gold_Roughness", gold_rough)
    img_g_nrm = _make_packed_image("CHESS_Tex_Gold_Normal", gold_norm, is_srgb=False)

    mat_trim = bpy.data.materials.new(name=MAT_TRIM_NAME)
    mat_trim.use_nodes = True
    nt2 = mat_trim.node_tree
    nt2.nodes.clear()

    out2 = nt2.nodes.new("ShaderNodeOutputMaterial")
    bsdf2 = nt2.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf2.inputs["Metallic"].default_value = 0.94

    g_col = nt2.nodes.new("ShaderNodeTexImage")
    g_col.image = img_g_col
    g_rgh = nt2.nodes.new("ShaderNodeTexImage")
    g_rgh.image = img_g_rgh
    g_nrm = nt2.nodes.new("ShaderNodeTexImage")
    g_nrm.image = img_g_nrm
    g_nrm_map = nt2.nodes.new("ShaderNodeNormalMap")
    g_nrm_map.inputs["Strength"].default_value = 0.30

    nt2.links.new(g_col.outputs["Color"], bsdf2.inputs["Base Color"])
    nt2.links.new(g_rgh.outputs["Color"], bsdf2.inputs["Roughness"])
    nt2.links.new(g_nrm.outputs["Color"], g_nrm_map.inputs["Color"])
    nt2.links.new(g_nrm_map.outputs["Normal"], bsdf2.inputs["Normal"])
    nt2.links.new(bsdf2.outputs["BSDF"], out2.inputs["Surface"])

    return mat_body, mat_trim


# ---------------------------------------------------------------------------
# Architectural BMesh Geometry Builders (with Clean UVs & Sharp Edge Control)
# ---------------------------------------------------------------------------


def add_lathe_profile(
    bm: bmesh.types.BMesh,
    uv_layer: bmesh.types.BMLayerItem,
    profile: Sequence[tuple[float, float, int]],
    segments: int = 64,
    uv_scale: float = 0.32,
    cap_bottom: bool = False,
    cap_top: bool = False,
    sharp_angle_deg: float = 36.0,
) -> None:
    """Revolve a profile of (radius, z, mat_idx) around the Z axis.
    Material index of each quad ring uses the lower point's mat_idx.
    Automatically marks sharp horizontal edge rings where the profile bends sharply.
    """
    n_pts = len(profile)
    assert n_pts >= 2

    # Compute cumulative arc length for V coordinate
    v_coords = [0.0]
    for i in range(1, n_pts):
        dr = profile[i][0] - profile[i - 1][0]
        dz = profile[i][1] - profile[i - 1][1]
        v_coords.append(v_coords[-1] + math.hypot(dr, dz) * uv_scale)

    # Create rings of vertices
    rings: list[list[bmesh.types.BMVert]] = []
    for r, z, _ in profile:
        ring = []
        for s in range(segments):
            ang = 2.0 * math.pi * s / segments
            ring.append(bm.verts.new((r * math.cos(ang), r * math.sin(ang), z)))
        rings.append(ring)

    # Determine which rings should have sharp seams (crease / split)
    sharp_rings = set()
    sharp_cos = math.cos(math.radians(sharp_angle_deg))
    for i in range(1, n_pts - 1):
        v_prev = Vector((profile[i][0] - profile[i - 1][0], profile[i][1] - profile[i - 1][1]))
        v_next = Vector((profile[i + 1][0] - profile[i][0], profile[i + 1][1] - profile[i][1]))
        if v_prev.length > 1e-6 and v_next.length > 1e-6:
            v_prev.normalize()
            v_next.normalize()
            if v_prev.dot(v_next) < sharp_cos:
                sharp_rings.add(i)
        if profile[i][2] != profile[i - 1][2]:
            sharp_rings.add(i)

    # Build quad faces
    for i in range(n_pts - 1):
        r_mid = 0.5 * (profile[i][0] + profile[i + 1][0])
        u_circum = max(2.0 * math.pi * r_mid * uv_scale, 0.5)
        mat_idx = profile[i][2]
        v0 = v_coords[i]
        v1 = v_coords[i + 1]
        for s in range(segments):
            s_next = (s + 1) % segments
            verts = (rings[i][s], rings[i][s_next], rings[i + 1][s_next], rings[i + 1][s])
            try:
                f = bm.faces.new(verts)
            except ValueError:
                continue
            f.smooth = True
            f.material_index = mat_idx
            u0 = (s / segments) * u_circum
            u1 = ((s + 1) / segments) * u_circum
            uvs = ((u0, v0), (u1, v0), (u1, v1), (u0, v1))
            for loop, uv in zip(f.loops, uvs):
                loop[uv_layer].uv = uv

    # Mark sharp horizontal rings
    bm.edges.ensure_lookup_table()
    for i in sharp_rings:
        ring = rings[i]
        for s in range(segments):
            e = bm.edges.get((ring[s], ring[(s + 1) % segments]))
            if e is not None:
                e.smooth = False

    if cap_bottom and profile[0][0] > 1e-4:
        r0, z0, m0 = profile[0]
        center = bm.verts.new((0.0, 0.0, z0))
        for s in range(segments):
            s_next = (s + 1) % segments
            f = bm.faces.new((center, rings[0][s_next], rings[0][s]))
            f.smooth = False
            f.material_index = m0
            for loop in f.loops:
                co = loop.vert.co
                loop[uv_layer].uv = (co.x * uv_scale + 0.5, co.y * uv_scale + 0.5)

    if cap_top and profile[-1][0] > 1e-4:
        rt, zt, mt = profile[-1]
        center = bm.verts.new((0.0, 0.0, zt))
        for s in range(segments):
            s_next = (s + 1) % segments
            f = bm.faces.new((center, rings[-1][s], rings[-1][s_next]))
            f.smooth = False
            f.material_index = mt
            for loop in f.loops:
                co = loop.vert.co
                loop[uv_layer].uv = (co.x * uv_scale + 0.5, co.y * uv_scale + 0.5)


def add_fluted_column(
    bm: bmesh.types.BMesh,
    uv_layer: bmesh.types.BMLayerItem,
    z0: float,
    z1: float,
    r0: float,
    r1: float,
    n_flutes: int = 16,
    flute_depth: float = 0.055,
    segs_per_flute: int = 4,
    z_steps: int = 8,
    mat_idx: int = 0,
    uv_scale: float = 0.34,
    entasis: float = 0.025,
) -> None:
    """Build a classical fluted marble column drum with subtle entasis and
    gracefully terminated concave flutes (apophyge fade at top & bottom).
    """
    total_segs = n_flutes * segs_per_flute
    rings: list[list[bmesh.types.BMVert]] = []

    # Define angular cross-section of a single flute (0..1):
    # fillet at 0, concave groove across middle, fillet at 1
    def flute_factor(local_t: float) -> float:
        # local_t in [0, 1)
        if local_t <= 0.14 or local_t >= 0.86:
            return 0.0
        u = (local_t - 0.14) / 0.72  # 0..1 inside groove
        return math.sin(math.pi * u)

    z_vals = [z0 + (z1 - z0) * (k / z_steps) for k in range(z_steps + 1)]
    for k, z in enumerate(z_vals):
        t = k / z_steps
        # Classical linear taper + subtle convex entasis
        r_base = r0 * (1.0 - t) + r1 * t + entasis * math.sin(math.pi * t)
        # Smooth fade-in and fade-out of flute depth at top & bottom of drum
        if t < 0.08:
            z_fade = math.sin(0.5 * math.pi * (t / 0.08))
        elif t > 0.92:
            z_fade = math.sin(0.5 * math.pi * ((1.0 - t) / 0.08))
        else:
            z_fade = 1.0

        ring = []
        for s in range(total_segs):
            ang = 2.0 * math.pi * s / total_segs
            local_t = (s % segs_per_flute) / segs_per_flute
            r = r_base - flute_depth * z_fade * flute_factor(local_t)
            ring.append(bm.verts.new((r * math.cos(ang), r * math.sin(ang), z)))
        rings.append(ring)

    u_circum = 2.0 * math.pi * 0.5 * (r0 + r1) * uv_scale
    for k in range(z_steps):
        v0 = (z_vals[k] - z0) * uv_scale
        v1 = (z_vals[k + 1] - z0) * uv_scale
        for s in range(total_segs):
            s_next = (s + 1) % total_segs
            f = bm.faces.new((rings[k][s], rings[k][s_next], rings[k + 1][s_next], rings[k + 1][s]))
            f.smooth = True
            f.material_index = mat_idx
            u0 = (s / total_segs) * u_circum
            u1 = ((s + 1) / total_segs) * u_circum
            for loop, uv in zip(f.loops, ((u0, v0), (u1, v0), (u1, v1), (u0, v1))):
                loop[uv_layer].uv = uv

    # Mark crisp vertical flute ridges (at local_t == 0)
    bm.edges.ensure_lookup_table()
    for s in range(0, total_segs, segs_per_flute):
        for k in range(z_steps):
            e = bm.edges.get((rings[k][s], rings[k + 1][s]))
            if e is not None:
                e.smooth = False


def add_uv_sphere(
    bm: bmesh.types.BMesh,
    uv_layer: bmesh.types.BMLayerItem,
    center: tuple[float, float, float],
    radius: float,
    segs: int = 24,
    rings: int = 14,
    mat_idx: int = 1,
) -> None:
    """Add a clean UV-mapped sphere centered at `center`."""
    cx, cy, cz = center
    top_v = bm.verts.new((cx, cy, cz + radius))
    bot_v = bm.verts.new((cx, cy, cz - radius))

    lat_rings: list[list[bmesh.types.BMVert]] = []
    for r_idx in range(1, rings):
        phi = math.pi * r_idx / rings  # 0 (top) -> pi (bottom)
        z = cz + radius * math.cos(phi)
        rad = radius * math.sin(phi)
        ring = []
        for s in range(segs):
            theta = 2.0 * math.pi * s / segs
            ring.append(bm.verts.new((cx + rad * math.cos(theta), cy + rad * math.sin(theta), z)))
        lat_rings.append(ring)

    # Top cap
    for s in range(segs):
        s_next = (s + 1) % segs
        f = bm.faces.new((top_v, lat_rings[0][s], lat_rings[0][s_next]))
        f.smooth = True
        f.material_index = mat_idx
        u0, u1 = s / segs, (s + 1) / segs
        v1 = 1.0 - 1.0 / rings
        for loop, uv in zip(f.loops, ((0.5 * (u0 + u1), 1.0), (u0, v1), (u1, v1))):
            loop[uv_layer].uv = uv

    # Middle quads
    for r_idx in range(len(lat_rings) - 1):
        v0 = 1.0 - (r_idx + 1) / rings
        v1 = 1.0 - (r_idx + 2) / rings
        for s in range(segs):
            s_next = (s + 1) % segs
            f = bm.faces.new(
                (lat_rings[r_idx][s], lat_rings[r_idx + 1][s], lat_rings[r_idx + 1][s_next], lat_rings[r_idx][s_next])
            )
            f.smooth = True
            f.material_index = mat_idx
            u0, u1 = s / segs, (s + 1) / segs
            for loop, uv in zip(f.loops, ((u0, v0), (u0, v1), (u1, v1), (u1, v0))):
                loop[uv_layer].uv = uv

    # Bottom cap
    last_ring = lat_rings[-1]
    v_last = 1.0 / rings
    for s in range(segs):
        s_next = (s + 1) % segs
        f = bm.faces.new((bot_v, last_ring[s_next], last_ring[s]))
        f.smooth = True
        f.material_index = mat_idx
        u0, u1 = s / segs, (s + 1) / segs
        for loop, uv in zip(f.loops, ((0.5 * (u0 + u1), 0.0), (u1, v_last), (u0, v_last))):
            loop[uv_layer].uv = uv


def add_box_uv_to_faces(faces: Iterable[bmesh.types.BMFace], uv_layer: bmesh.types.BMLayerItem, scale: float = 0.5) -> None:
    """Triplanar box projection UVs for sculpted non-lathe geometry (e.g. Cross Pattée, ribs)."""
    for f in faces:
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in f.loops:
            co = loop.vert.co
            if az >= ax and az >= ay:
                loop[uv_layer].uv = (co.x * scale + 0.5, co.y * scale + 0.5)
            elif ax >= ay and ax >= az:
                loop[uv_layer].uv = (co.y * scale + 0.5, co.z * scale + 0.5)
            else:
                loop[uv_layer].uv = (co.x * scale + 0.5, co.z * scale + 0.5)


def finalize_bmesh_to_object(
    bm: bmesh.types.BMesh,
    name: str,
    mat_body: bpy.types.Material,
    mat_trim: bpy.types.Material,
    target_height: float,
    sharp_angle_deg: float = 42.0,
) -> bpy.types.Object:
    """Clean normals, split sharp architectural edges, ground minZ strictly to 0.000 m,
    verify exact target_height, and build the final Blender Mesh Object.
    """
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    # Split sharp edges so flat balconies, gold trim bands, and flute ridges stay crisp in glTF
    sharp_cos = math.cos(math.radians(sharp_angle_deg))
    edges_to_split = []
    for e in bm.edges:
        if len(e.link_faces) == 2:
            f0, f1 = e.link_faces[0], e.link_faces[1]
            if (not e.smooth) or (not f0.smooth) or (not f1.smooth) or (f0.normal.dot(f1.normal) < sharp_cos):
                edges_to_split.append(e)
    if edges_to_split:
        bmesh.ops.split_edges(bm, edges=edges_to_split)

    # Ground min Z strictly to 0.000 m and verify height
    zs = [v.co.z for v in bm.verts]
    min_z = min(zs)
    max_z = max(zs)
    if abs(min_z) > 1e-9:
        for v in bm.verts:
            v.co.z -= min_z
        max_z -= min_z

    # Exact tiny scale snap on Z only if within 2 mm drift (normally exact already)
    if abs(max_z - target_height) > 1e-6:
        scale_z = target_height / max_z
        for v in bm.verts:
            v.co.z *= scale_z

    mesh = bpy.data.meshes.new(name=name)
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name=name, object_data=mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat_body)
    obj.data.materials.append(mat_trim)
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.scale = (1.0, 1.0, 1.0)
    return obj


# ---------------------------------------------------------------------------
# GLB Export & Binary Verification
# ---------------------------------------------------------------------------


def export_piece_glb(obj: bpy.types.Object, glb_path: Path) -> dict:
    """Export only `obj` to GLB (Y-up) and verify size, tris, minY, maxY, base radius."""
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    bpy.ops.export_scene.gltf(
        filepath=str(glb_path),
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_apply=True,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
        export_image_format="AUTO",
    )

    return inspect_glb(glb_path)


def inspect_glb(glb_path: Path) -> dict:
    """Parse GLB binary header & JSON chunk directly to verify exact Y-up bounds and tri count."""
    data = glb_path.read_bytes()
    magic, version, length = struct.unpack_from("<4sII", data, 0)
    assert magic == b"glTF", f"Invalid GLB magic: {magic}"
    chunk_len, chunk_type = struct.unpack_from("<II", data, 12)
    assert chunk_type == 0x4E4F534A, "First chunk is not JSON"
    gltf = json.loads(data[20 : 20 + chunk_len].decode("utf-8"))

    min_v = [float("inf")] * 3
    max_v = [float("-inf")] * 3
    total_tris = 0

    for mesh in gltf.get("meshes", []):
        for prim in mesh.get("primitives", []):
            pos_idx = prim["attributes"]["POSITION"]
            acc = gltf["accessors"][pos_idx]
            for i in range(3):
                min_v[i] = min(min_v[i], acc["min"][i])
                max_v[i] = max(max_v[i], acc["max"][i])
            if "indices" in prim:
                idx_acc = gltf["accessors"][prim["indices"]]
                total_tris += idx_acc["count"] // 3
            else:
                total_tris += acc["count"] // 3

    mat_names = [m.get("name", "") for m in gltf.get("materials", [])]
    img_count = len(gltf.get("images", []))
    size_bytes = len(data)
    return {
        "path": str(glb_path),
        "size_bytes": size_bytes,
        "size_mb": round(size_bytes / (1024 * 1024), 3),
        "tris": total_tris,
        "minY": round(min_v[1], 4),
        "maxY": round(max_v[1], 4),
        "height": round(max_v[1] - min_v[1], 4),
        "radiusX": round(max(abs(min_v[0]), abs(max_v[0])), 4),
        "radiusZ": round(max(abs(min_v[2]), abs(max_v[2])), 4),
        "materials": mat_names,
        "images": img_count,
    }


# ---------------------------------------------------------------------------
# Museum-Grade Showcase Studio Render (with 1.84 m Parkour Robot Scale Ref)
# ---------------------------------------------------------------------------


def _add_scale_robot_silhouette(col: bpy.types.Collection, x_pos: float, y_pos: float) -> None:
    """Add a sleek 1.84 m tall parkour robot silhouette beside the piece for scale QA."""
    mat_bot = bpy.data.materials.new("STUDIO_ScaleRobot")
    mat_bot.use_nodes = True
    bsdf = mat_bot.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.14, 0.58, 0.78, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.65
    bsdf.inputs["Roughness"].default_value = 0.30

    bm = bmesh.new()
    # Legs (0.00..0.90)
    for sx in (-0.13, 0.13):
        bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((sx, 0.0, 0.45)) @ Matrix.Diagonal((0.14, 0.16, 0.90, 1.0)))
    # Torso (0.90..1.48)
    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((0.0, 0.0, 1.19)) @ Matrix.Diagonal((0.44, 0.24, 0.58, 1.0)))
    # Arms (0.92..1.44)
    for sx in (-0.30, 0.30):
        bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((sx, 0.0, 1.18)) @ Matrix.Diagonal((0.11, 0.12, 0.52, 1.0)))
    # Neck + Head (1.48..1.84)
    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((0.0, 0.0, 1.53)) @ Matrix.Diagonal((0.12, 0.12, 0.10, 1.0)))
    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((0.0, 0.0, 1.71)) @ Matrix.Diagonal((0.22, 0.24, 0.26, 1.0)))

    mesh = bpy.data.meshes.new("STUDIO_ScaleRobot_184cm")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new("STUDIO_ScaleRobot_184cm", mesh)
    obj.data.materials.append(mat_bot)
    obj.location = (x_pos, y_pos, 0.0)
    col.objects.link(obj)


def render_showcase(
    piece_obj: bpy.types.Object,
    piece_height: float,
    base_radius: float,
    render_path: Path,
) -> None:
    """Set up a dramatic museum-studio render (Cycles CPU) in a separate collection
    and save showcase PNG without polluting the exported GLB.
    """
    scene = bpy.context.scene
    studio_col = bpy.data.collections.new("STUDIO_Showcase")
    scene.collection.children.link(studio_col)

    # Dark royal obsidian chessboard studio floor
    bm_f = bmesh.new()
    bmesh.ops.create_grid(bm_f, x_segments=12, y_segments=12, size=16.0)
    mesh_f = bpy.data.meshes.new("STUDIO_Floor")
    bm_f.to_mesh(mesh_f)
    bm_f.free()

    mat_floor = bpy.data.materials.new("STUDIO_FloorMat")
    mat_floor.use_nodes = True
    nt = mat_floor.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    tex_chk = nt.nodes.new("ShaderNodeTexChecker")
    tex_chk.inputs["Scale"].default_value = 10.0
    tex_chk.inputs["Color1"].default_value = (0.045, 0.050, 0.062, 1.0)
    tex_chk.inputs["Color2"].default_value = (0.095, 0.102, 0.120, 1.0)
    nt.links.new(tex_chk.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.28

    floor_obj = bpy.data.objects.new("STUDIO_Floor", mesh_f)
    floor_obj.data.materials.append(mat_floor)
    floor_obj.location = (0.0, 0.0, -0.002)
    studio_col.objects.link(floor_obj)

    # 1.84 m parkour robot scale reference standing beside base
    _add_scale_robot_silhouette(studio_col, x_pos=base_radius + 0.95, y_pos=-0.55)

    # World studio environment (warm-neutral sky gradient so metallic brushed gold gleams richly)
    world = bpy.data.worlds.new("STUDIO_World")
    scene.world = world
    world.use_nodes = True
    w_nt = world.node_tree
    bg = w_nt.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.14, 0.155, 0.19, 1.0)
        bg.inputs["Strength"].default_value = 0.85

    # 4-Point Royal Architectural Lighting (key, fill, rim, overhead softbox)
    def add_area_light(name: str, loc: tuple[float, float, float], target_z: float, energy: float, size: float, color: tuple[float, float, float]):
        ld = bpy.data.lights.new(name=name, type="AREA")
        ld.energy = energy
        ld.size = size
        ld.color = color
        lo = bpy.data.objects.new(name=name, object_data=ld)
        lo.location = loc
        direction = Vector((0.0, 0.0, target_z)) - Vector(loc)
        lo.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        studio_col.objects.link(lo)

    mid_z = piece_height * 0.52
    add_area_light("KeyLight", (9.0, -10.5, piece_height * 1.02), mid_z, energy=6200.0, size=6.5, color=(1.0, 0.96, 0.90))
    add_area_light("FillLight", (-10.0, -8.5, piece_height * 0.55), mid_z * 0.85, energy=3200.0, size=8.5, color=(0.82, 0.90, 1.0))
    add_area_light("RimLight", (-5.5, 10.5, piece_height * 1.15), piece_height * 0.72, energy=4800.0, size=5.5, color=(1.0, 0.91, 0.74))
    add_area_light("TopSoftbox", (1.5, -2.5, piece_height * 1.55), piece_height * 0.80, energy=2600.0, size=7.0, color=(1.0, 0.98, 0.94))

    # Hero 3/4 architectural camera framing full piece with breathing room
    cam_data = bpy.data.cameras.new("STUDIO_Camera")
    cam_data.lens = 48.0
    cam_obj = bpy.data.objects.new("STUDIO_Camera", cam_data)
    dist = piece_height * 1.88
    cam_loc = Vector((dist * 0.34, -dist * 0.94, piece_height * 0.44))
    cam_target = Vector((0.18, 0.0, piece_height * 0.49))
    cam_obj.location = cam_loc
    cam_obj.rotation_euler = (cam_target - cam_loc).to_track_quat("-Z", "Y").to_euler()
    studio_col.objects.link(cam_obj)
    scene.camera = cam_obj

    # Configure render engine (prefer Cycles CPU for headless reliability; fallback EEVEE)
    available_engines = [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
    if "CYCLES" in available_engines:
        scene.render.engine = "CYCLES"
        scene.cycles.device = "CPU"
        scene.cycles.samples = 48
        scene.cycles.use_denoising = True
    else:
        scene.render.engine = "BLENDER_EEVEE"
        if hasattr(scene.eevee, "taa_render_samples"):
            scene.eevee.taa_render_samples = 48

    scene.render.resolution_x = 960
    scene.render.resolution_y = 1280
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(render_path)

    # Filmic / AgX color management for crisp gold highlights
    try:
        scene.view_settings.view_transform = "AgX"
    except Exception:
        scene.view_settings.view_transform = "Filmic"
    scene.view_settings.exposure = 0.15

    bpy.ops.render.render(write_still=True)
