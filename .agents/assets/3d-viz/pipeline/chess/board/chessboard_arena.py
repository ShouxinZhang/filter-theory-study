#!/usr/bin/env python3
"""
Giant 8x8 Chessboard Parkour Arena — Blender 5.3.0 Procedural Asset Builder
===========================================================================
Builds a monumental, museum-grade 8x8 chessboard plinth and brass-inlaid walnut
arena for robot parkour & aerial showcase.

Coordinate Contract (glTF Y-up via export_yup=True):
  - Centered at (0, 0) horizontally
  - Playable 8x8 board: 64.0 m x 64.0 m (each square 8.0 m x 8.0 m)
    * X in [-32.0, +32.0], Z in [-32.0, +32.0] (Blender X, Y in [-32.0, +32.0])
    * Exact playing surface at glTF Y = 0.000 m (Blender Z = 0.000 m)
    * Standard chess orientation: White side at glTF +Z (Blender -Y),
      a1 (-28, +28 in glTF) is dark, h1 (+28, +28 in glTF) is light.
  - Ornate Beveled Walnut & Brushed Brass Border: 76.0 m x 76.0 m (width 6.0 m)
    * Raised sculpted lip at Y = +0.18 m, double brass rails, 3D brass A-H / 1-8,
      and 4 sculpted corner brass medallions.
  - Grand Perimeter Stone Stairs: 3 monumental terrace steps (0.60 m rise each,
    2.20 m tread) wrapping outer 76 m base from Y = -1.800 m up to Y = 0.000 m.
  - Single Root Node: CHESS_Board_Arena

Usage:
  blender --background --python pipeline/chess/board/chessboard_arena.py -- --render
"""

import argparse
import json
import math
import struct
import sys
import tempfile
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector


# ============================================================================
# Paths & Constants
# ============================================================================
SCRIPT_DIR = Path(__file__).resolve().parent
TASK_ROOT = SCRIPT_DIR.parents[2]
DEFAULT_BLEND = TASK_ROOT / "pipeline/blend/chessboard_arena.blend"
DEFAULT_GLB = TASK_ROOT / "outputs/web/assets/chess/board/chessboard_arena.glb"
DEFAULT_RENDER = TASK_ROOT / "outputs/renders/chess/chessboard_arena_showcase.png"

SQUARE_SIZE = 8.0          # 8.0 m x 8.0 m per tile
BOARD_HALF = 32.0          # 64.0 m x 64.0 m playable area
TILE_CHAMFER = 0.04        # 0.04 m micro-bevel seam per edge
TILE_DEPTH = 0.20          # Solid tile thickness below Z = 0.0

FRAME_OUTER_HALF = 38.0    # 76.0 m x 76.0 m walnut border
FRAME_TOP_Z = 0.18         # Raised sculpted walnut lip height

STAIR_RISE = 0.60          # 3 steps x 0.60 m = 1.80 m total drop
STAIR_TREAD = 2.20         # Wide parkour-friendly monumental terrace tread
STAIR_BASE_Z = -1.80       # Exact bottom plinth elevation


def parse_args():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []
    parser = argparse.ArgumentParser(description="Build Giant 8x8 Chessboard Parkour Arena")
    parser.add_argument("--blend", type=str, default=str(DEFAULT_BLEND))
    parser.add_argument("--out", type=str, default=str(DEFAULT_GLB))
    parser.add_argument("--render", action="store_true", help="Render 1600x900 Cycles OPTIX AgX showcase")
    parser.add_argument("--render-out", type=str, default=str(DEFAULT_RENDER))
    return parser.parse_args(argv)


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


# ============================================================================
# 1. Procedural Tileable PBR Texture Generators (NumPy -> Packed Blender Images)
# ============================================================================

def _tileable_value_noise(size: int, grid: int, rng: np.random.Generator) -> np.ndarray:
    """Smooth bicubic-like quintic-interpolated tileable 2D value noise in [0, 1]."""
    g = rng.random((grid, grid), dtype=np.float32)
    coords = np.linspace(0.0, grid, size, endpoint=False, dtype=np.float32)
    ix = np.floor(coords).astype(np.int32) % grid
    fx = coords - np.floor(coords)
    # Quintic smoothstep
    ux = fx * fx * fx * (fx * (fx * 6.0 - 15.0) + 10.0)
    ix1 = (ix + 1) % grid

    # Broadcast 2D lookup
    v00 = g[ix[:, None], ix[None, :]]
    v10 = g[ix1[:, None], ix[None, :]]
    v01 = g[ix[:, None], ix1[None, :]]
    v11 = g[ix1[:, None], ix1[None, :]]

    vy0 = v00 * (1.0 - ux[:, None]) + v10 * ux[:, None]
    vy1 = v01 * (1.0 - ux[:, None]) + v11 * ux[:, None]
    return vy0 * (1.0 - ux[None, :]) + vy1 * ux[None, :]


def _fbm_tileable(size: int, base_grid: int, octaves: int, seed: int, persistence: float = 0.52) -> np.ndarray:
    rng = np.random.default_rng(seed)
    acc = np.zeros((size, size), dtype=np.float32)
    amp = 1.0
    amp_sum = 0.0
    grid = base_grid
    for _ in range(octaves):
        acc += amp * _tileable_value_noise(size, min(grid, size), rng)
        amp_sum += amp
        amp *= persistence
        grid *= 2
    return acc / amp_sum


def _height_to_normal(height: np.ndarray, strength: float = 1.5) -> np.ndarray:
    """Convert tileable scalar heightmap [0,1] into tangent-space RGB normal map [0,1]."""
    dx = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * strength
    dy = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * strength
    dz = np.ones_like(height)
    inv_len = 1.0 / np.sqrt(dx * dx + dy * dy + dz * dz)
    nx = (-dx * inv_len) * 0.5 + 0.5
    ny = (-dy * inv_len) * 0.5 + 0.5
    nz = (dz * inv_len) * 0.5 + 0.5
    return np.stack([nx, ny, nz], axis=-1).astype(np.float32)


def _pack_image_rgba(name: str, rgb_or_gray: np.ndarray, is_color: bool = True) -> bpy.types.Image:
    """Create a properly PNG-encoded packed Blender Image from a float32 array in [0, 1]."""
    if rgb_or_gray.ndim == 2:
        h, w = rgb_or_gray.shape
        rgba = np.ones((h, w, 4), dtype=np.float32)
        rgba[:, :, 0] = rgb_or_gray
        rgba[:, :, 1] = rgb_or_gray
        rgba[:, :, 2] = rgb_or_gray
    else:
        h, w, _ = rgb_or_gray.shape
        rgba = np.ones((h, w, 4), dtype=np.float32)
        rgba[:, :, :3] = np.clip(rgb_or_gray, 0.0, 1.0)

    # Note: Blender expects linear-space float pixels when writing via pixels.foreach_set
    # into a byte image whose colorspace is sRGB, or we convert sRGB->linear if needed.
    # Writing to a temp PNG via save_render / save ensures exact byte encoding + valid pack().
    img = bpy.data.images.new(name=name, width=w, height=h, alpha=False, float_buffer=False)
    img.colorspace_settings.name = "sRGB" if is_color else "Non-Color"
    img.pixels.foreach_set(rgba.ravel())
    img.update()

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_png = str(Path(tmpdir) / f"{name}.png")
        img.filepath_raw = tmp_png
        img.file_format = "PNG"
        img.save()
        img.pack()
        # Clear external filepath reference so Blender/glTF always uses packed data
        img.filepath = f"//{name}.png"
    return img


def make_carrara_marble_material() -> bpy.types.Material:
    """Carrara Ivory Marble with domain-warped grey & subtle warm-gold veins (512x512)."""
    size = 512
    y, x = np.mgrid[0:size, 0:size].astype(np.float32) / size

    n1 = _fbm_tileable(size, 4, 6, seed=101, persistence=0.55)
    n2 = _fbm_tileable(size, 6, 5, seed=202, persistence=0.50)
    n3 = _fbm_tileable(size, 12, 4, seed=303, persistence=0.48)

    # Diagonal warped veining
    phase = (x * 2.0 + y * 1.0) * 2.0 * math.pi + (n1 - 0.5) * 9.5 + (n2 - 0.5) * 3.8
    vein_primary = np.abs(np.sin(phase))
    vein_primary = np.power(1.0 - vein_primary, 7.5)

    phase2 = (x * 1.0 - y * 2.0) * 2.0 * math.pi + (n2 - 0.5) * 8.0 + (n3 - 0.5) * 2.6
    vein_secondary = np.power(1.0 - np.abs(np.sin(phase2)), 11.0)

    # Soft mineral cloud variation
    cloud = (n1 * 0.6 + n2 * 0.4)

    # Ivory Carrara base -> cool-warm grey veins -> subtle champagne mineral trace
    base_col = np.array([0.92, 0.90, 0.855], dtype=np.float32)
    cloud_col = np.array([0.84, 0.825, 0.79], dtype=np.float32)
    vein_col = np.array([0.52, 0.51, 0.49], dtype=np.float32)
    gold_vein = np.array([0.74, 0.66, 0.52], dtype=np.float32)

    col = base_col * (1.0 - 0.35 * cloud[:, :, None]) + cloud_col * (0.35 * cloud[:, :, None])
    col = col * (1.0 - 0.65 * vein_primary[:, :, None]) + vein_col * (0.65 * vein_primary[:, :, None])
    col = col * (1.0 - 0.42 * vein_secondary[:, :, None]) + gold_vein * (0.42 * vein_secondary[:, :, None])
    col = np.clip(col, 0.0, 1.0)

    rough = np.clip(0.14 + 0.09 * cloud + 0.11 * vein_primary + 0.04 * n3, 0.10, 0.36)
    height = 1.0 - 0.55 * vein_primary - 0.25 * vein_secondary + 0.12 * n3
    normal = _height_to_normal(height, strength=0.85)

    img_col = _pack_image_rgba("TEX_Carrara_BaseColor", col, is_color=True)
    img_rgh = _pack_image_rgba("TEX_Carrara_Roughness", rough, is_color=False)
    img_nrm = _pack_image_rgba("TEX_Carrara_Normal", normal, is_color=False)

    return _build_pbr_material(
        "MAT_Carrara_Marble",
        img_col=img_col,
        img_rgh=img_rgh,
        img_nrm=img_nrm,
        metallic=0.0,
        normal_strength=0.35,
    )


def make_obsidian_ebony_material() -> bpy.types.Material:
    """Obsidian Ebony with subtle smoky mineral veins & fine warm-gold flecks (512x512)."""
    size = 512
    y, x = np.mgrid[0:size, 0:size].astype(np.float32) / size

    n1 = _fbm_tileable(size, 4, 6, seed=404, persistence=0.54)
    n2 = _fbm_tileable(size, 8, 5, seed=505, persistence=0.52)
    n3 = _fbm_tileable(size, 24, 3, seed=606, persistence=0.50)

    # Subtle dark smoky mineral ribbons
    phase = (x * 1.0 + y * 2.0) * 2.0 * math.pi + (n1 - 0.5) * 8.5 + (n2 - 0.5) * 3.0
    smoky = np.power(1.0 - np.abs(np.sin(phase)), 6.0)

    # Fine scattered gold/mineral flecks (clustered gently along mineral strata)
    rng = np.random.default_rng(707)
    spark = rng.random((size, size), dtype=np.float32)
    # Softly dilate tiny flecks into 2x2 mineral specks so they survive mipmapping
    fleck_mask = ((spark > 0.9945) & (n2 > 0.42)).astype(np.float32)
    fleck_mask = np.maximum(
        fleck_mask,
        0.65 * np.roll(fleck_mask, 1, axis=0),
    )
    fleck_mask = np.maximum(
        fleck_mask,
        0.65 * np.roll(fleck_mask, 1, axis=1),
    )
    # Also faint hairline gold mineral veins
    gold_hair = np.power(1.0 - np.abs(np.sin(phase * 1.5 + 0.7)), 18.0) * (n2 > 0.56)

    base_col = np.array([0.048, 0.052, 0.064], dtype=np.float32)
    smoke_col = np.array([0.115, 0.122, 0.140], dtype=np.float32)
    gold_col = np.array([0.78, 0.62, 0.28], dtype=np.float32)

    col = base_col * (1.0 - 0.45 * n1[:, :, None]) + smoke_col * (0.45 * n1[:, :, None])
    col = col * (1.0 - 0.45 * smoky[:, :, None]) + smoke_col * (0.45 * smoky[:, :, None])
    gold_amt = np.clip(fleck_mask * 0.90 + gold_hair * 0.55, 0.0, 1.0)
    col = col * (1.0 - gold_amt[:, :, None]) + gold_col * gold_amt[:, :, None]
    col = np.clip(col, 0.0, 1.0)

    rough = np.clip(0.11 + 0.09 * n2 + 0.07 * smoky - 0.05 * fleck_mask + 0.03 * n3, 0.07, 0.30)
    height = 0.5 + 0.15 * n2 - 0.25 * smoky + 0.22 * fleck_mask
    normal = _height_to_normal(height, strength=0.75)

    img_col = _pack_image_rgba("TEX_Obsidian_BaseColor", col, is_color=True)
    img_rgh = _pack_image_rgba("TEX_Obsidian_Roughness", rough, is_color=False)
    img_nrm = _pack_image_rgba("TEX_Obsidian_Normal", normal, is_color=False)

    return _build_pbr_material(
        "MAT_Obsidian_Ebony",
        img_col=img_col,
        img_rgh=img_rgh,
        img_nrm=img_nrm,
        metallic=0.04,
        normal_strength=0.30,
    )


def make_walnut_wood_material() -> bpy.types.Material:
    """Rich sculpted American Black Walnut grain (512x512)."""
    size = 512
    y, x = np.mgrid[0:size, 0:size].astype(np.float32) / size

    # Stretched anisotropic noise along U (longitudinal wood grain)
    n_low = _fbm_tileable(size, 4, 5, seed=808, persistence=0.52)
    n_fine = _fbm_tileable(size, 16, 4, seed=909, persistence=0.50)

    # Wood rings running primarily along X with gentle cathedral waviness
    ring_coord = y * 14.0 + (n_low - 0.5) * 4.2 + 0.45 * np.sin(x * 2.0 * math.pi)
    rings = 0.5 + 0.5 * np.sin(ring_coord * 2.0 * math.pi)
    rings = np.power(rings, 0.75)

    # Fine fibrous pores along X
    fibers = _fbm_tileable(size, 8, 4, seed=919, persistence=0.55)
    pore_streak = 0.5 + 0.5 * np.sin((y * 64.0 + fibers * 5.0) * 2.0 * math.pi)

    dark_walnut = np.array([0.072, 0.036, 0.017], dtype=np.float32)
    mid_walnut = np.array([0.175, 0.092, 0.044], dtype=np.float32)
    amber_walnut = np.array([0.255, 0.145, 0.072], dtype=np.float32)

    col = dark_walnut * (1.0 - rings[:, :, None]) + mid_walnut * rings[:, :, None]
    col = col * (1.0 - 0.28 * n_low[:, :, None]) + amber_walnut * (0.28 * n_low[:, :, None])
    col *= (0.90 + 0.14 * pore_streak[:, :, None])
    col = np.clip(col, 0.0, 1.0)

    rough = np.clip(0.26 + 0.14 * (1.0 - rings) + 0.06 * n_fine, 0.22, 0.46)
    height = 0.6 * rings + 0.25 * pore_streak + 0.15 * n_fine
    normal = _height_to_normal(height, strength=0.7)

    img_col = _pack_image_rgba("TEX_Walnut_BaseColor", col, is_color=True)
    img_rgh = _pack_image_rgba("TEX_Walnut_Roughness", rough, is_color=False)
    img_nrm = _pack_image_rgba("TEX_Walnut_Normal", normal, is_color=False)

    return _build_pbr_material(
        "MAT_Walnut_Wood",
        img_col=img_col,
        img_rgh=img_rgh,
        img_nrm=img_nrm,
        metallic=0.0,
        normal_strength=0.25,
    )


def make_brushed_brass_material() -> bpy.types.Material:
    """Warm champagne-gold brushed antique brass (256x256)."""
    size = 256
    y, x = np.mgrid[0:size, 0:size].astype(np.float32) / size

    n_macro = _fbm_tileable(size, 4, 4, seed=1010, persistence=0.50)
    rng = np.random.default_rng(1111)
    # Fine horizontal brush streaks
    row_noise = rng.normal(0.0, 1.0, size=(size, 1)).astype(np.float32)
    fine = _fbm_tileable(size, 16, 3, seed=1212, persistence=0.50)
    brush = np.clip(0.5 + 0.22 * row_noise + 0.25 * (fine - 0.5), 0.0, 1.0)

    brass_warm = np.array([0.85, 0.68, 0.32], dtype=np.float32)
    brass_deep = np.array([0.66, 0.49, 0.20], dtype=np.float32)
    mix_t = np.clip(0.35 * n_macro + 0.35 * brush, 0.0, 1.0)
    col = brass_deep * (1.0 - mix_t[:, :, None]) + brass_warm * mix_t[:, :, None]

    rough = np.clip(0.20 + 0.13 * brush + 0.06 * n_macro, 0.16, 0.38)

    img_col = _pack_image_rgba("TEX_Brass_BaseColor", col, is_color=True)
    img_rgh = _pack_image_rgba("TEX_Brass_Roughness", rough, is_color=False)

    return _build_pbr_material(
        "MAT_Brushed_Brass",
        img_col=img_col,
        img_rgh=img_rgh,
        img_nrm=None,
        metallic=0.96,
        normal_strength=0.0,
    )


def make_monumental_stone_material() -> bpy.types.Material:
    """Monumental carved travertine / architectural limestone ashlar (512x512)."""
    size = 512
    y, x = np.mgrid[0:size, 0:size].astype(np.float32) / size

    n1 = _fbm_tileable(size, 6, 6, seed=1313, persistence=0.55)
    n2 = _fbm_tileable(size, 16, 4, seed=1414, persistence=0.52)

    # Subtle ashlar stone block joints (4 rows x 2 staggered columns per UV tile)
    rows = 4.0
    cols = 2.0
    ry = (y * rows) % 1.0
    row_idx = np.floor(y * rows)
    rx = (x * cols + 0.5 * (row_idx % 2.0)) % 1.0

    joint_y = (ry < 0.025) | (ry > 0.975)
    joint_x = (rx < 0.015) | (rx > 0.985)
    joint = (joint_y | joint_x).astype(np.float32)

    # Per-block slight tonal shift
    block_id = (row_idx * 7.0 + np.floor((x * cols + 0.5 * (row_idx % 2.0)) % cols) * 13.0) % 5.0 / 5.0

    # Travertine horizontal strata
    strata = 0.5 + 0.5 * np.sin((y * 28.0 + n1 * 4.0) * 2.0 * math.pi)

    stone_light = np.array([0.66, 0.63, 0.57], dtype=np.float32)
    stone_mid = np.array([0.52, 0.49, 0.44], dtype=np.float32)
    joint_col = np.array([0.28, 0.26, 0.23], dtype=np.float32)

    tone = np.clip(0.55 * n1 + 0.25 * strata + 0.20 * block_id, 0.0, 1.0)
    col = stone_mid * (1.0 - tone[:, :, None]) + stone_light * tone[:, :, None]
    col = col * (1.0 - 0.65 * joint[:, :, None]) + joint_col * (0.65 * joint[:, :, None])
    col = np.clip(col, 0.0, 1.0)

    rough = np.clip(0.58 + 0.20 * n2 + 0.14 * joint, 0.52, 0.92)
    height = 0.65 * n1 + 0.35 * n2 - 0.55 * joint
    normal = _height_to_normal(height, strength=1.2)

    img_col = _pack_image_rgba("TEX_Stone_BaseColor", col, is_color=True)
    img_rgh = _pack_image_rgba("TEX_Stone_Roughness", rough, is_color=False)
    img_nrm = _pack_image_rgba("TEX_Stone_Normal", normal, is_color=False)

    return _build_pbr_material(
        "MAT_Monumental_Stone",
        img_col=img_col,
        img_rgh=img_rgh,
        img_nrm=img_nrm,
        metallic=0.0,
        normal_strength=0.45,
    )


def make_grout_material() -> bpy.types.Material:
    """Dark bronze-slate mortar sub-bed visible inside the 0.04 m tile chamfer seams."""
    mat = bpy.data.materials.new("MAT_Grout_BronzeSlate")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.09, 0.08, 0.065, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.25
    bsdf.inputs["Roughness"].default_value = 0.58
    return mat


def _build_pbr_material(
    name: str,
    img_col: bpy.types.Image,
    img_rgh: bpy.types.Image,
    img_nrm: bpy.types.Image | None,
    metallic: float = 0.0,
    normal_strength: float = 0.35,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links

    bsdf = nodes.get("Principled BSDF")
    bsdf.inputs["Metallic"].default_value = metallic

    tex_col = nodes.new("ShaderNodeTexImage")
    tex_col.image = img_col
    tex_col.location = (-450, 260)
    links.new(tex_col.outputs["Color"], bsdf.inputs["Base Color"])

    tex_rgh = nodes.new("ShaderNodeTexImage")
    tex_rgh.image = img_rgh
    tex_rgh.location = (-450, -40)
    links.new(tex_rgh.outputs["Color"], bsdf.inputs["Roughness"])

    if img_nrm is not None and normal_strength > 0.0:
        tex_nrm = nodes.new("ShaderNodeTexImage")
        tex_nrm.image = img_nrm
        tex_nrm.location = (-650, -340)
        nrm_node = nodes.new("ShaderNodeNormalMap")
        nrm_node.inputs["Strength"].default_value = normal_strength
        nrm_node.location = (-280, -340)
        links.new(tex_nrm.outputs["Color"], nrm_node.inputs["Color"])
        links.new(nrm_node.outputs["Normal"], bsdf.inputs["Normal"])

    return mat


def build_materials() -> dict[str, bpy.types.Material]:
    return {
        "marble": make_carrara_marble_material(),
        "obsidian": make_obsidian_ebony_material(),
        "walnut": make_walnut_wood_material(),
        "brass": make_brushed_brass_material(),
        "stone": make_monumental_stone_material(),
        "grout": make_grout_material(),
    }


# ============================================================================
# 2. Geometry Builders
# ============================================================================

def _link_to_root(obj: bpy.types.Object, root: bpy.types.Object):
    bpy.context.collection.objects.link(obj)
    obj.parent = root


def _finalize_bmesh(bm: bmesh.types.BMesh, name: str, mat: bpy.types.Material, root: bpy.types.Object) -> bpy.types.Object:
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name + "_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(mat)
    obj = bpy.data.objects.new(name, mesh)
    _link_to_root(obj, root)
    return obj


def _assign_box_uvs(bm: bmesh.types.BMesh, scale: float = 0.125):
    """Assign clean world-space triplanar/box UVs to all faces in a BMesh."""
    uv_layer = bm.loops.layers.uv.verify()
    for face in bm.faces:
        n = face.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in face.loops:
            co = loop.vert.co
            if az >= ax and az >= ay:
                u, v = co.x * scale, co.y * scale
            elif ax >= ay:
                u, v = co.y * scale, co.z * scale
            else:
                u, v = co.x * scale, co.z * scale
            loop[uv_layer].uv = (u, v)


def build_chess_tiles(mats: dict, root: bpy.types.Object):
    """
    Build 64 beveled 8.0m x 8.0m tiles split into Marble (light) and Obsidian (dark).
    Exact playing surface at Z = 0.000 m with 0.04 m 45-degree chamfered seams.
    Standard chess orientation: a1 (-28, -28 in Blender -> -28, +28 in glTF) is DARK.
    """
    bm_marble = bmesh.new()
    bm_obsidian = bmesh.new()
    uv_m = bm_marble.loops.layers.uv.verify()
    uv_o = bm_obsidian.loops.layers.uv.verify()

    rng = np.random.default_rng(2026)

    for rank in range(8):
        for file_idx in range(8):
            is_light = ((file_idx + rank) % 2) == 1
            bm = bm_marble if is_light else bm_obsidian
            uv_layer = uv_m if is_light else uv_o

            x0 = -BOARD_HALF + file_idx * SQUARE_SIZE
            x1 = x0 + SQUARE_SIZE
            y0 = -BOARD_HALF + rank * SQUARE_SIZE
            y1 = y0 + SQUARE_SIZE

            c = TILE_CHAMFER
            z_top = 0.0
            z_cham = -c
            z_bot = -TILE_DEPTH

            # Top inset ring (exact Z = 0.000 m)
            t0 = bm.verts.new((x0 + c, y0 + c, z_top))
            t1 = bm.verts.new((x1 - c, y0 + c, z_top))
            t2 = bm.verts.new((x1 - c, y1 - c, z_top))
            t3 = bm.verts.new((x0 + c, y1 - c, z_top))

            # Outer chamfer ring (Z = -0.04 m)
            m0 = bm.verts.new((x0, y0, z_cham))
            m1 = bm.verts.new((x1, y0, z_cham))
            m2 = bm.verts.new((x1, y1, z_cham))
            m3 = bm.verts.new((x0, y1, z_cham))

            f_top = bm.faces.new((t0, t1, t2, t3))
            f_s = bm.faces.new((m0, m1, t1, t0))
            f_e = bm.faces.new((m1, m2, t2, t1))
            f_n = bm.faces.new((m2, m3, t3, t2))
            f_w = bm.faces.new((m3, m0, t0, t3))

            # Per-tile randomized UV rotation (0/90/180/270) + offset so marble/obsidian never repeats
            rot_k = int(rng.integers(0, 4))
            u_off = float(rng.uniform(0.0, 1.0))
            v_off = float(rng.uniform(0.0, 1.0))
            uv_scale = 0.62  # Each 8m tile samples a generous patch of unique marble veins

            def _map_uv(px: float, py: float):
                lx = (px - x0) / SQUARE_SIZE * uv_scale
                ly = (py - y0) / SQUARE_SIZE * uv_scale
                if rot_k == 1:
                    lx, ly = -ly, lx
                elif rot_k == 2:
                    lx, ly = -lx, -ly
                elif rot_k == 3:
                    lx, ly = ly, -lx
                return (lx + u_off, ly + v_off)

            for face in (f_top, f_s, f_e, f_n, f_w):
                face.smooth = False
                for loop in face.loops:
                    co = loop.vert.co
                    loop[uv_layer].uv = _map_uv(co.x, co.y)

    _finalize_bmesh(bm_marble, "CHESS_Tiles_Marble", mats["marble"], root)
    _finalize_bmesh(bm_obsidian, "CHESS_Tiles_Obsidian", mats["obsidian"], root)

    # Recessed dark bronze-slate grout sub-bed right beneath the 0.04 m tile chamfers
    bm_grout = bmesh.new()
    g_h = BOARD_HALF + 0.05
    gz_top = -TILE_CHAMFER + 0.003  # -0.037 m: visible cleanly inside every micro-bevel seam
    gz_bot = -0.25
    bmesh.ops.create_cube(
        bm_grout,
        size=1.0,
        matrix=Matrix.Translation((0.0, 0.0, 0.5 * (gz_top + gz_bot)))
        @ Matrix.Diagonal((g_h * 2.0, g_h * 2.0, gz_top - gz_bot, 1.0)),
    )
    _finalize_bmesh(bm_grout, "CHESS_Grout_Subbed", mats["grout"], root)


def _add_mitered_frame_ring(
    bm: bmesh.types.BMesh,
    profile_rz: list[tuple[float, float]],
    uv_scale_u: float = 0.125,
    uv_scale_v: float = 0.25,
    closed_profile: bool = True,
):
    """
    Sweep a 2D cross-section profile [(r, z), ...] around a square frame with 45-degree
    mitered corners so UVs run longitudinally along each of the 4 sides!
    `r` is distance from board center (e.g. 32.0 to 38.0).
    """
    uv_layer = bm.loops.layers.uv.verify()
    n = len(profile_rz)
    seg_count = n if closed_profile else n - 1

    # Cumulative arc length along profile for clean V coordinate
    v_coords = [0.0]
    for i in range(1, n):
        dr = profile_rz[i][0] - profile_rz[i - 1][0]
        dz = profile_rz[i][1] - profile_rz[i - 1][1]
        v_coords.append(v_coords[-1] + math.hypot(dr, dz))

    # 4 sides: South (-Y), East (+X), North (+Y), West (-X)
    # Each side has start corner and end corner defined by signs of (x, y)
    sides = [
        # (s_x0, s_y0, s_x1, s_y1, u_axis)
        (-1.0, -1.0,  1.0, -1.0, "x"),  # South
        ( 1.0, -1.0,  1.0,  1.0, "y"),  # East
        ( 1.0,  1.0, -1.0,  1.0, "x"),  # North
        (-1.0,  1.0, -1.0, -1.0, "y"),  # West
    ]

    for sx0, sy0, sx1, sy1, u_axis in sides:
        ring0 = [bm.verts.new((sx0 * r, sy0 * r, z)) for (r, z) in profile_rz]
        ring1 = [bm.verts.new((sx1 * r, sy1 * r, z)) for (r, z) in profile_rz]
        for i in range(seg_count):
            j = (i + 1) % n
            v00, v01 = ring0[i], ring0[j]
            v10, v11 = ring1[i], ring1[j]
            face = bm.faces.new((v00, v10, v11, v01))
            face.smooth = False
            vi = v_coords[i] * uv_scale_v
            vj = (v_coords[j] if j > 0 else v_coords[-1] + math.hypot(
                profile_rz[0][0] - profile_rz[-1][0], profile_rz[0][1] - profile_rz[-1][1]
            )) * uv_scale_v
            for loop in face.loops:
                co = loop.vert.co
                u_val = (co.x if u_axis == "x" else co.y) * uv_scale_u
                v_val = vi if loop.vert in (v00, v10) else vj
                loop[uv_layer].uv = (u_val, v_val)


def build_walnut_frame_and_brass_trim(mats: dict, root: bpy.types.Object):
    """
    Build the 76.0 m x 76.0 m sculpted walnut border (width 6.0 m, inner opening 64.0 m)
    with raised +0.18 m lip, stepped outer molding, double inlaid brass trim rails,
    and 4 corner brass medallions.
    """
    # 1. Sculpted Walnut Frame cross-section (inner r=32.00 to outer r=38.00)
    walnut_profile = [
        (32.00, -0.22),
        (32.00,  0.00),  # Meets outer tile edge at exact Z=0.000
        (32.35,  0.18),  # Crisp sculpted inner bevel lip up to +0.18 m
        (36.85,  0.18),  # Wide upper walnut deck (holds double brass rails + A-H / 1-8)
        (37.12,  0.07),  # Outer stepped-down chamfer
        (37.78,  0.07),  # Outer stepped ledge
        (38.00,  0.00),  # Outer chamfer meeting top stone terrace cleanly at Z=0.000
        (38.00, -0.22),  # Base seated into top terrace
    ]
    bm_walnut = bmesh.new()
    _add_mitered_frame_ring(bm_walnut, walnut_profile, uv_scale_u=0.09, uv_scale_v=0.18, closed_profile=True)
    _finalize_bmesh(bm_walnut, "CHESS_Walnut_Frame", mats["walnut"], root)

    # 2. Double Brushed-Brass Trim Rails + Outer Accent Trim
    bm_brass = bmesh.new()

    def add_brass_rail(r_in: float, r_out: float, z_base: float, z_top: float, bevel: float = 0.025):
        prof = [
            (r_in, z_base),
            (r_in, z_top - bevel),
            (r_in + bevel, z_top),
            (r_out - bevel, z_top),
            (r_out, z_top - bevel),
            (r_out, z_base),
        ]
        _add_mitered_frame_ring(bm_brass, prof, uv_scale_u=0.25, uv_scale_v=0.5, closed_profile=False)

    # Inner brass inlay rail (just outside inner lip)
    add_brass_rail(32.55, 32.82, 0.175, 0.212, bevel=0.025)
    # Outer brass inlay rail (framing the coordinate band)
    add_brass_rail(36.32, 36.64, 0.175, 0.215, bevel=0.028)
    # Subtle brass step accent rail on the outer walnut ledge
    add_brass_rail(37.30, 37.54, 0.065, 0.095, bevel=0.020)

    _finalize_bmesh(bm_brass, "CHESS_Brass_Trim", mats["brass"], root)

    # 3. Four Corner Brass Medallions at (±34.58, ±34.58)
    bm_med = bmesh.new()
    med_r = 34.58
    corners = [(-med_r, -med_r), (med_r, -med_r), (med_r, med_r), (-med_r, med_r)]

    for cx, cy in corners:
        base_z = FRAME_TOP_Z - 0.005
        # Outer octagonal beveled plinth
        _add_beveled_disc(bm_med, cx, cy, base_z, radius=1.52, height=0.045, bevel=0.04, segs=8)
        # Inner circular raised ring
        _add_beveled_disc(bm_med, cx, cy, base_z + 0.040, radius=1.12, height=0.040, bevel=0.035, segs=24)
        # Central 8-point brass compass star relief
        _add_compass_star(bm_med, cx, cy, base_z + 0.078, r_outer=0.92, r_inner=0.34, height=0.048, points=8)
        # Center domed boss
        _add_beveled_disc(bm_med, cx, cy, base_z + 0.095, radius=0.26, height=0.032, bevel=0.025, segs=16)

    _assign_box_uvs(bm_med, scale=0.4)
    _finalize_bmesh(bm_med, "CHESS_Brass_Medallions", mats["brass"], root)


def _add_beveled_disc(
    bm: bmesh.types.BMesh,
    cx: float,
    cy: float,
    z0: float,
    radius: float,
    height: float,
    bevel: float,
    segs: int,
):
    z1 = z0 + height - bevel
    z2 = z0 + height
    r_top = max(0.02, radius - bevel)
    ring_bot = []
    ring_mid = []
    ring_top = []
    for k in range(segs):
        ang = (k / segs) * 2.0 * math.pi + (math.pi / segs if segs == 8 else 0.0)
        ca, sa = math.cos(ang), math.sin(ang)
        ring_bot.append(bm.verts.new((cx + radius * ca, cy + radius * sa, z0)))
        ring_mid.append(bm.verts.new((cx + radius * ca, cy + radius * sa, z1)))
        ring_top.append(bm.verts.new((cx + r_top * ca, cy + r_top * sa, z2)))

    for k in range(segs):
        kn = (k + 1) % segs
        bm.faces.new((ring_bot[k], ring_bot[kn], ring_mid[kn], ring_mid[k]))
        bm.faces.new((ring_mid[k], ring_mid[kn], ring_top[kn], ring_top[k]))
    bm.faces.new(ring_top)


def _add_compass_star(
    bm: bmesh.types.BMesh,
    cx: float,
    cy: float,
    z0: float,
    r_outer: float,
    r_inner: float,
    height: float,
    points: int = 8,
):
    """Faceted sculptural 8-point brass star emblem."""
    apex = bm.verts.new((cx, cy, z0 + height))
    ring = []
    n = points * 2
    for k in range(n):
        ang = (k / n) * 2.0 * math.pi
        r = r_outer if (k % 2 == 0) else r_inner
        ring.append(bm.verts.new((cx + r * math.cos(ang), cy + r * math.sin(ang), z0)))
    for k in range(n):
        kn = (k + 1) % n
        bm.faces.new((ring[k], ring[kn], apex))


def build_brass_coordinates(mats: dict, root: bpy.types.Object):
    """
    Build clean 3D raised brass rank/file coordinates (A-H, 1-8) centered on each
    of the 4 walnut border edges between the inner and outer brass trim rails.
    """
    files = ["A", "B", "C", "D", "E", "F", "G", "H"]
    ranks = ["1", "2", "3", "4", "5", "6", "7", "8"]

    band_r = 34.58
    char_z = FRAME_TOP_Z + 0.002  # Rests cleanly on walnut deck (+0.18 m)
    char_size = 2.15              # Bold architectural museum-scale lettering

    placements = []
    # South edge (White's side, Y = -34.58): A..H left-to-right, facing South (-Y)
    for idx, ch in enumerate(files):
        x = -BOARD_HALF + (idx + 0.5) * SQUARE_SIZE
        placements.append((ch, (x, -band_r, char_z), 0.0))

    # North edge (Black's side, Y = +34.58): A..H, rotated 180° so readable from North (+Y)
    for idx, ch in enumerate(files):
        x = -BOARD_HALF + (idx + 0.5) * SQUARE_SIZE
        placements.append((ch, (x, band_r, char_z), math.pi))

    # West edge (X = -34.58): 1..8 bottom-to-top, rotated -90° so readable from West (-X)
    for idx, ch in enumerate(ranks):
        y = -BOARD_HALF + (idx + 0.5) * SQUARE_SIZE
        placements.append((ch, (-band_r, y, char_z), -math.pi * 0.5))

    # East edge (X = +34.58): 1..8 bottom-to-top, rotated +90° so readable from East (+X)
    for idx, ch in enumerate(ranks):
        y = -BOARD_HALF + (idx + 0.5) * SQUARE_SIZE
        placements.append((ch, (band_r, y, char_z), math.pi * 0.5))

    bm_all = bmesh.new()
    depsgraph = bpy.context.evaluated_depsgraph_get()

    for ch, loc, rot_z in placements:
        curve = bpy.data.curves.new(name=f"TmpChar_{ch}", type="FONT")
        curve.body = ch
        curve.size = char_size
        curve.align_x = "CENTER"
        curve.align_y = "CENTER"
        curve.extrude = 0.036        # Total extruded thickness = 0.072 m
        curve.bevel_depth = 0.014
        curve.bevel_resolution = 1
        curve.resolution_u = 3       # Crisp low-poly curves (keeps total tris lean)

        txt_obj = bpy.data.objects.new(f"TmpCharObj_{ch}", curve)
        bpy.context.collection.objects.link(txt_obj)
        # Shift Z up by half extrude so bottom sits flush on walnut surface (+0.18 m)
        txt_obj.location = (loc[0], loc[1], loc[2] + 0.036)
        txt_obj.rotation_euler = Euler((0.0, 0.0, rot_z), "XYZ")

        bpy.context.view_layer.update()
        eval_obj = txt_obj.evaluated_get(depsgraph)
        tmp_mesh = bpy.data.meshes.new_from_object(eval_obj)

        # Transform vertices into world space and merge into bm_all
        tmp_bm = bmesh.new()
        tmp_bm.from_mesh(tmp_mesh)
        bmesh.ops.transform(tmp_bm, matrix=txt_obj.matrix_world, verts=tmp_bm.verts)

        # Copy into bm_all
        vmap = {}
        for v in tmp_bm.verts:
            vmap[v.index] = bm_all.verts.new(v.co)
        for f in tmp_bm.faces:
            try:
                bm_all.faces.new([vmap[v.index] for v in f.verts])
            except ValueError:
                pass

        tmp_bm.free()
        bpy.data.meshes.remove(tmp_mesh)
        bpy.data.objects.remove(txt_obj, do_unlink=True)
        bpy.data.curves.remove(curve)

    _assign_box_uvs(bm_all, scale=0.45)
    _finalize_bmesh(bm_all, "CHESS_Brass_Coordinates", mats["brass"], root)


def build_perimeter_stone_stairs(mats: dict, root: bpy.types.Object):
    """
    Build 3 monumental stone terrace steps wrapping around the outer 76.0 m x 76.0 m
    walnut base, rising 0.60 m each from exact Z = -1.800 m up to Z = 0.000 m.
    Each step has a 2.20 m tread, chamfered stone nosing, and subtle undercut riser shadow.
    """
    bm_stone = bmesh.new()

    # Step 3 (top terrace): Z = -0.60 -> 0.00, outer half = 38.0 + 2.2 = 40.20 m
    # Step 2 (middle step): Z = -1.20 -> -0.60, outer half = 40.2 + 2.2 = 42.40 m
    # Step 1 (bottom step): Z = -1.80 -> -1.20, outer half = 42.4 + 2.2 = 44.60 m
    steps = [
        # (r_inner, r_outer, z_bot, z_top)
        (37.90, FRAME_OUTER_HALF + STAIR_TREAD * 1.0, -0.60,  0.00),
        (FRAME_OUTER_HALF + STAIR_TREAD * 1.0 - 0.10, FRAME_OUTER_HALF + STAIR_TREAD * 2.0, -1.20, -0.60),
        (FRAME_OUTER_HALF + STAIR_TREAD * 2.0 - 0.10, FRAME_OUTER_HALF + STAIR_TREAD * 3.0, -1.80, -1.20),
    ]

    for r_in, r_out, z_bot, z_top in steps:
        nosing_h = 0.12
        nosing_overhang = 0.06
        cham = 0.035

        # Architectural stepped stone profile with bullnose chamfer & recessed riser shadow
        profile = [
            (r_in, z_bot),
            (r_in, z_top),
            (r_out - cham, z_top),                         # Top flat walkable tread
            (r_out, z_top - cham),                         # Crisp nosing top bevel
            (r_out, z_top - nosing_h + cham),              # Nosing fascia
            (r_out - nosing_overhang, z_top - nosing_h),   # Undercut riser shadow lip
            (r_out - nosing_overhang, z_bot),              # Vertical riser down to next tread
        ]
        _add_mitered_frame_ring(bm_stone, profile, uv_scale_u=0.08, uv_scale_v=0.16, closed_profile=True)

    # Solid structural under-plinth core beneath the 64m board down to Z = -1.80 m
    # (ensures watertight plinth from any underside or cutaway camera angle)
    core_half = 38.0
    bmesh.ops.create_cube(
        bm_stone,
        size=1.0,
        matrix=Matrix.Translation((0.0, 0.0, -1.00))
        @ Matrix.Diagonal((core_half * 2.0, core_half * 2.0, 1.60, 1.0)),
    )

    _finalize_bmesh(bm_stone, "CHESS_Stone_Stairs", mats["stone"], root)


# ============================================================================
# 3. Export GLB, Verification, and Cycles OPTIX AgX Showcase Render
# ============================================================================

def export_glb(filepath: Path):
    filepath.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(filepath),
        export_format="GLB",
        export_yup=True,
        export_apply=True,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
        export_cameras=False,
        export_lights=False,
    )


def verify_glb(filepath: Path):
    with filepath.open("rb") as f:
        magic, ver, _length = struct.unpack("<4sII", f.read(12))
        assert magic == b"glTF" and ver == 2
        clen, _ = struct.unpack("<I4s", f.read(8))
        gltf = json.loads(f.read(clen))

    accessors = gltf.get("accessors", [])
    tris = 0
    bmin = [float("inf")] * 3
    bmax = [float("-inf")] * 3

    for mesh in gltf.get("meshes", []):
        for prim in mesh.get("primitives", []):
            if prim.get("mode", 4) == 4:
                if "indices" in prim:
                    tris += accessors[prim["indices"]]["count"] // 3
                elif "POSITION" in prim.get("attributes", {}):
                    tris += accessors[prim["attributes"]["POSITION"]]["count"] // 3
            pos_idx = prim.get("attributes", {}).get("POSITION")
            if pos_idx is not None:
                acc = accessors[pos_idx]
                if "min" in acc and "max" in acc:
                    for i in range(3):
                        bmin[i] = min(bmin[i], acc["min"][i])
                        bmax[i] = max(bmax[i], acc["max"][i])

    root_nodes = [
        gltf["nodes"][idx].get("name")
        for idx in gltf["scenes"][gltf.get("scene", 0)].get("nodes", [])
    ]
    n_imgs = len(gltf.get("images", []))
    n_mats = len(gltf.get("materials", []))
    sz_mb = filepath.stat().st_size / (1024 * 1024)
    print(
        f"[GLB VERIFIED] {filepath}\n"
        f"  size={sz_mb:.3f} MB | tris={tris:,} | roots={root_nodes} | mats={n_mats} | packed_imgs={n_imgs}\n"
        f"  glTF Y-up bbox: X=[{bmin[0]:.3f}, {bmax[0]:.3f}], "
        f"Y=[{bmin[1]:.3f}, {bmax[1]:.3f}], Z=[{bmin[2]:.3f}, {bmax[2]:.3f}]"
    )
    return sz_mb, tris, (bmin, bmax), root_nodes


def render_showcase(render_path: Path):
    """Render 1600x900 Cycles OPTIX AgX architectural showcase of the Giant Chessboard Arena."""
    render_path.parent.mkdir(parents=True, exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "GPU"

    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.refresh_devices()
    prefs.compute_device_type = "OPTIX"
    for d in prefs.devices:
        d.use = d.type in ("OPTIX", "CUDA")

    scene.cycles.samples = 64
    scene.cycles.use_denoising = True
    scene.render.resolution_x = 1600
    scene.render.resolution_y = 900
    scene.render.filepath = str(render_path)
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    scene.view_settings.exposure = -1.1

    # Architectural museum plaza ground plane at exact Z = -1.800 m (where stairs land!)
    bpy.ops.mesh.primitive_plane_add(size=520.0, location=(0.0, 0.0, STAIR_BASE_Z))
    floor = bpy.context.active_object
    floor.name = "Showcase_Plaza_Floor"
    mat_floor = bpy.data.materials.new("Showcase_Floor_Mat")
    mat_floor.use_nodes = True
    bsdf = mat_floor.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.085, 0.092, 0.105, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.78
    floor.data.materials.append(mat_floor)

    # Physical Sky for museum-grade golden-hour raking highlights across marble bevels & brass!
    world = bpy.data.worlds.new("ShowcaseSkyWorld")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()

    out_w = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    sky = nt.nodes.new("ShaderNodeTexSky")
    try:
        sky.sky_type = "MULTIPLE_SCATTERING"
    except Exception:
        sky.sky_type = "HOSEK_WILKIE"
    sky.sun_disc = True
    sky.sun_elevation = math.radians(26.0)
    sky.sun_rotation = math.radians(138.0)
    sky.altitude = 120.0
    sky.air_density = 1.2
    bg.inputs["Strength"].default_value = 0.18
    nt.links.new(sky.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out_w.inputs["Surface"])

    # Subtle overhead warm architectural fill to bring out obsidian flecks & brass letters
    ld = bpy.data.lights.new("GalleryFill", "AREA")
    ld.shape = "DISK"
    ld.energy = 120000.0
    ld.size = 50.0
    ld.color = (1.0, 0.94, 0.85)
    lo = bpy.data.objects.new("GalleryFill", ld)
    lo.location = (-40.0, -52.0, 50.0)
    lo.rotation_euler = (Vector((0.0, 0.0, 0.0)) - lo.location).to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(lo)

    # Hero 3/4 elevated architectural camera framing entire 89.2m plinth + all 4 corners
    cam_data = bpy.data.cameras.new("ShowcaseCam")
    cam_data.lens = 35.0
    cam_data.clip_end = 1000.0
    cam_obj = bpy.data.objects.new("ShowcaseCam", cam_data)
    bpy.context.collection.objects.link(cam_obj)
    cam_obj.location = (-78.0, -92.0, 55.0)
    direction = Vector((-1.5, -3.5, -1.0)) - cam_obj.location
    cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam_obj

    bpy.ops.render.render(write_still=True)
    print(f"[SHOWCASE RENDERED] {render_path}")


def main():
    args = parse_args()
    clear_scene()

    mats = build_materials()

    # Single Root Node Contract: CHESS_Board_Arena
    root = bpy.data.objects.new("CHESS_Board_Arena", None)
    root.empty_display_type = "PLAIN_AXES"
    root.empty_display_size = 4.0
    bpy.context.collection.objects.link(root)

    build_chess_tiles(mats, root)
    build_walnut_frame_and_brass_trim(mats, root)
    build_brass_coordinates(mats, root)
    build_perimeter_stone_stairs(mats, root)

    # Save clean editable .blend (before showcase lighting/floor props)
    blend_path = Path(args.blend)
    blend_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
    print(f"[BLEND SAVED] {blend_path}")

    # Export clean GLB
    glb_path = Path(args.out)
    export_glb(glb_path)
    verify_glb(glb_path)

    if args.render:
        render_showcase(Path(args.render_out))


if __name__ == "__main__":
    main()
