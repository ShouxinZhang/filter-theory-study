#!/usr/bin/env python3
"""Shared parametric aquatic fish PBR textures, geometry builder, and GLB export for campus.fish.*"""

import json
import math
import os
import struct
import sys
from pathlib import Path

import bpy
import bmesh
import numpy as np
from mathutils import Vector

TASK_DIR = str(Path(__file__).resolve().parents[3])


def parse_cli_args(default_glb_out, default_render_out=None):
    """Parse optional --out <path>, --render, and --render-out <path> from sys.argv."""
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    glb_out = default_glb_out
    do_render = "--render" in argv
    render_out = default_render_out
    if "--out" in argv:
        idx = argv.index("--out")
        if idx + 1 < len(argv):
            glb_out = argv[idx + 1]
    if "--render-out" in argv:
        idx = argv.index("--render-out")
        if idx + 1 < len(argv):
            render_out = argv[idx + 1]
    return glb_out, do_render, render_out


def render_single_asset_showcase(objs, render_out, samples=64):
    """Optional sunlit Cycles OPTIX studio preview for a single atomic asset (only when --render is passed)."""
    if not render_out:
        return
    os.makedirs(os.path.dirname(render_out), exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "OPTIX"
    prefs.get_devices()
    for d in prefs.devices:
        d.use = (d.type == "OPTIX")
    scene.cycles.device = "GPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = "OPTIX"
    except Exception:
        pass
    scene.cycles.max_bounces = 8
    scene.cycles.transparent_max_bounces = 24
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    scene.view_settings.exposure = -0.55

    # Gather world-space bounding box of all mesh objects in objs (and their children)
    mesh_objs = []
    for o in objs:
        if o.type == "MESH":
            mesh_objs.append(o)
        for ch in o.children_recursive:
            if ch.type == "MESH":
                mesh_objs.append(ch)
    pts = [o.matrix_world @ Vector(b) for o in mesh_objs for b in o.bound_box]
    if not pts:
        return
    min_v = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    max_v = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    center = 0.5 * (min_v + max_v)
    extent = max((max_v - min_v).length, 0.5)

    world = bpy.data.worlds.new("AtomicShowcaseWorld")
    scene.world = world
    world.use_nodes = True
    wnt = world.node_tree
    wnt.nodes.clear()
    w_out = wnt.nodes.new("ShaderNodeOutputWorld")
    w_bg = wnt.nodes.new("ShaderNodeBackground")
    w_bg.inputs["Strength"].default_value = 0.25
    sky = wnt.nodes.new("ShaderNodeTexSky")
    sky.sky_type = "MULTIPLE_SCATTERING"
    sky.sun_disc = True
    sky.sun_elevation = math.radians(34.0)
    sky.sun_rotation = math.radians(-135.0)
    wnt.links.new(sky.outputs["Color"], w_bg.inputs["Color"])
    wnt.links.new(w_bg.outputs["Background"], w_out.inputs["Surface"])

    cam_data = bpy.data.cameras.new("AtomicShowcaseCam")
    cam_data.lens = 40.0
    cam_obj = bpy.data.objects.new("AtomicShowcaseCam", cam_data)
    scene.collection.objects.link(cam_obj)
    cam_obj.location = center + Vector((extent * 0.65, -extent * 1.45, extent * 0.42))
    cam_obj.rotation_euler = (center - cam_obj.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam_obj

    scene.render.resolution_x = 1280
    scene.render.resolution_y = 720
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = render_out
    bpy.ops.render.render(write_still=True)
    print(f"[SHOWCASE RENDERED] {render_out}")


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def srgb_to_linear(c):
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def col_srgb(r, g, b, a=1.0):
    return (
        srgb_to_linear(max(0.0, min(1.0, r))),
        srgb_to_linear(max(0.0, min(1.0, g))),
        srgb_to_linear(max(0.0, min(1.0, b))),
        a,
    )


def value_noise_2d(w, h, scale_x, scale_y, seed=0):
    rng = np.random.default_rng(seed)
    grid = rng.random((scale_y, scale_x), dtype=np.float32)
    ys = np.linspace(0, scale_y, h, endpoint=False, dtype=np.float32)
    xs = np.linspace(0, scale_x, w, endpoint=False, dtype=np.float32)
    x0 = np.floor(xs).astype(np.int32) % scale_x
    y0 = np.floor(ys).astype(np.int32) % scale_y
    x1 = (x0 + 1) % scale_x
    y1 = (y0 + 1) % scale_y
    fx = xs - np.floor(xs)
    fy = ys - np.floor(ys)
    fx = fx * fx * (3.0 - 2.0 * fx)
    fy = fy * fy * (3.0 - 2.0 * fy)
    v00 = grid[np.ix_(y0, x0)]
    v10 = grid[np.ix_(y0, x1)]
    v01 = grid[np.ix_(y1, x0)]
    v11 = grid[np.ix_(y1, x1)]
    top = v00 * (1.0 - fx[None, :]) + v10 * fx[None, :]
    bot = v01 * (1.0 - fx[None, :]) + v11 * fx[None, :]
    return top * (1.0 - fy[:, None]) + bot * fy[:, None]


def fbm_2d(w, h, base_x, base_y, octaves=4, seed=1):
    out = np.zeros((h, w), dtype=np.float32)
    amp = 0.5
    norm = 0.0
    for o in range(octaves):
        sx = max(2, base_x * (2 ** o))
        sy = max(2, base_y * (2 ** o))
        out += amp * value_noise_2d(w, h, sx, sy, seed=seed + o * 73)
        norm += amp
        amp *= 0.5
    return out / max(norm, 1e-6)


def smoothstep_np(edge0, edge1, x):
    t = np.clip((x - edge0) / (edge1 - edge0 + 1e-8), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def make_packed_image(name, rgba_array, is_data=False):
    h, w, _ = rgba_array.shape
    img = bpy.data.images.new(name, width=w, height=h, alpha=False, float_buffer=False)
    img.colorspace_settings.name = "Non-Color" if is_data else "sRGB"
    flat = np.clip(rgba_array, 0.0, 1.0).astype(np.float32).ravel()
    img.pixels.foreach_set(flat)
    img.pack()
    return img


def height_to_normal_map(height, strength=2.6):
    dx = np.zeros_like(height)
    dy = np.zeros_like(height)
    dx[:, 1:-1] = (height[:, 2:] - height[:, :-2]) * 0.5 * strength
    dy[1:-1, :] = (height[2:, :] - height[:-2, :]) * 0.5 * strength
    nx, ny, nz = -dx, -dy, np.ones_like(height)
    inv = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    rgba = np.zeros((height.shape[0], height.shape[1], 4), dtype=np.float32)
    rgba[:, :, 0] = nx * inv * 0.5 + 0.5
    rgba[:, :, 1] = ny * inv * 0.5 + 0.5
    rgba[:, :, 2] = nz * inv * 0.5 + 0.5
    rgba[:, :, 3] = 1.0
    return rgba


def downsample_2x(arr):
    h, w, c = arr.shape
    return arr.reshape(h // 2, 2, w // 2, 2, c).mean(axis=(1, 3))


# ---------------------------------------------------------------------------
# High-Res Procedural Fish PBR Texture Atlas Generator
# ---------------------------------------------------------------------------
# UV Layout:
#   Body band:       U in [0.02, 0.98], V in [0.34, 0.98]
#                    s = (U - 0.04) / 0.92 in [0 (tail peduncle), 1 (snout)]
#                    theta = (V - 0.66) / 0.31 * pi in [-pi, +pi]
#                    (theta = 0 is seamless dorsal spine! +/-pi is ventral belly)
#   Caudal Fin:      U in [0.02, 0.32], V in [0.03, 0.29]
#   Dorsal/Anal Fin: U in [0.35, 0.63], V in [0.03, 0.29]
#   Pec/Pelvic Fin:  U in [0.66, 0.88], V in [0.03, 0.29]
#   Eye Iris Pad:    U in [0.90, 0.99], V in [0.16, 0.29]
#   Barbel/Mouth:    U in [0.90, 0.99], V in [0.03, 0.14]

def build_fish_textures(species_key):
    """
    Generate rich, crisp 512x512 Albedo, 256x256 Normal, and 256x256 packed ORM
    (R=AO, G=Roughness, B=Metallic) PBR maps for a fish species.
    """
    W, H = 512, 512
    u_lin = np.linspace(0.0, 1.0, W, dtype=np.float32)
    v_lin = np.linspace(0.0, 1.0, H, dtype=np.float32)
    U, V = np.meshgrid(u_lin, v_lin)

    s = (U - 0.04) / 0.92
    theta = (V - 0.66) / 0.31 * np.pi
    abs_theta = np.abs(theta)
    dorsal_to_belly = np.clip(abs_theta / np.pi, 0.0, 1.0)

    noise_macro = fbm_2d(W, H, 6, 6, octaves=4, seed=101 if species_key == "koi_rw" else (202 if species_key == "koi_gold" else 303))
    noise_fine = fbm_2d(W, H, 24, 24, octaves=3, seed=404 if species_key == "koi_rw" else (505 if species_key == "koi_gold" else 606))

    # --- Overlapping Cycloid Fish Scale Pattern ---
    if species_key == "silver_carp":
        nx_scales, ny_scales = 40.0, 18.0
    else:
        nx_scales, ny_scales = 28.0, 15.0

    su = s * nx_scales
    sv = (theta / np.pi) * ny_scales + 0.14 * np.sin(s * np.pi * 2.0)

    def scale_cell(ux, vy):
        fx = ux - np.floor(ux) - 0.5
        fy = vy - np.floor(vy) - 0.5
        d = np.sqrt((fx * 1.12) ** 2 + (fy * 1.32) ** 2)
        dome = np.clip(1.0 - d * 1.38, 0.0, 1.0)
        rim = np.exp(-((d - 0.55) / 0.10) ** 2)
        return dome, rim

    dome_a, rim_a = scale_cell(su, sv)
    dome_b, rim_b = scale_cell(su + 0.5, sv + 0.5)
    scale_dome = np.maximum(dome_a, dome_b)
    scale_rim = np.maximum(rim_a * (dome_a >= dome_b * 0.90), rim_b * (dome_b >= dome_a * 0.90))

    # Scales from tail peduncle up to operculum gill arch (s ~ 0.72)
    head_mask = smoothstep_np(0.71, 0.77, s)
    scale_mask = (1.0 - head_mask) * smoothstep_np(-0.02, 0.04, s)
    scale_dome *= scale_mask
    scale_rim *= scale_mask

    # Curved Operculum (gill cover) groove + cheek highlight
    gill_s = 0.732 + 0.034 * np.cos(abs_theta * 1.12)
    gill_dist = np.abs(s - gill_s)
    gill_band = np.exp(-(gill_dist / 0.0085) ** 2) * smoothstep_np(0.20, 0.40, dorsal_to_belly) * (1.0 - smoothstep_np(0.84, 0.96, dorsal_to_belly))
    gill_highlight = np.exp(-((s - (gill_s + 0.012)) / 0.011) ** 2) * smoothstep_np(0.22, 0.42, dorsal_to_belly)

    # Subtle lateral line along flank
    lat_y = 0.47 + 0.045 * np.sin((s - 0.25) * np.pi * 1.3)
    lateral_line = np.exp(-((dorsal_to_belly - lat_y) / 0.014) ** 2) * (1.0 - head_mask) * smoothstep_np(0.05, 0.14, s)

    # Subtle dark lip crease at mouth opening
    mouth_crease = smoothstep_np(0.962, 0.995, s) * smoothstep_np(0.36, 0.60, dorsal_to_belly)

    # Subtle dark nostril pits on upper snout
    d_nostril_l = np.sqrt(((s - 0.915) / 0.012) ** 2 + ((theta - 0.42) / 0.09) ** 2)
    d_nostril_r = np.sqrt(((s - 0.915) / 0.012) ** 2 + ((theta + 0.42) / 0.09) ** 2)
    nostrils = np.clip(np.exp(-d_nostril_l ** 2 * 2.5) + np.exp(-d_nostril_r ** 2 * 2.5), 0.0, 1.0)

    albedo = np.zeros((H, W, 4), dtype=np.float32)
    albedo[:, :, 3] = 1.0
    height = np.full((H, W), 0.5, dtype=np.float32)
    rough = np.full((H, W), 0.28, dtype=np.float32)
    metal = np.full((H, W), 0.12, dtype=np.float32)
    ao = np.full((H, W), 1.0, dtype=np.float32)

    if species_key == "koi_rw":
        # === UT_Fish_KoiRedWhite: Rich Vermilion-Scarlet Kohaku / Tancho over Luminous Pearl-White ===
        # Satin pearl-white scales (Shiroji) with subtle silver-pearl fukurin scale outlines
        base_r = 0.89 - 0.05 * dorsal_to_belly + 0.05 * scale_dome - 0.11 * scale_rim + 0.02 * (noise_fine - 0.5)
        base_g = 0.88 - 0.03 * dorsal_to_belly + 0.05 * scale_dome - 0.12 * scale_rim + 0.02 * (noise_fine - 0.5)
        base_b = 0.85 - 0.01 * dorsal_to_belly + 0.06 * scale_dome - 0.11 * scale_rim + 0.02 * (noise_fine - 0.5)

        # Organic wavy Kohaku Hi markings with sharp kiwa borders!
        ws = s + 0.042 * (noise_macro - 0.5)
        wt = theta + 0.20 * (noise_macro - 0.5)

        # 1) Bold Tancho-inspired crimson-vermilion crown blaze on forehead
        d_crown = np.sqrt(((ws - 0.845) / 0.088) ** 2 + ((wt - 0.02) / 0.72) ** 2)
        p_crown = 1.0 - smoothstep_np(0.84, 1.02, d_crown)

        # 2) Broad dramatic shoulder Kohaku saddle sweeping well down both flanks!
        d_saddle1 = np.sqrt(((ws - 0.555) / 0.175) ** 2 + ((wt + 0.08) / 1.72) ** 2)
        p_saddle1 = 1.0 - smoothstep_np(0.87, 1.02, d_saddle1)

        # 3) Sweeping rear-dorsal Kohaku saddle wrapping across back & flanks!
        d_saddle2 = np.sqrt(((ws - 0.215) / 0.145) ** 2 + ((wt - 0.12) / 1.56) ** 2)
        p_saddle2 = 1.0 - smoothstep_np(0.87, 1.02, d_saddle2)

        # 4) Accent crimson-orange spot near right flank for authentic Nishikigoi asymmetry
        d_spot = np.sqrt(((ws - 0.71) / 0.055) ** 2 + ((wt - 1.02) / 0.48) ** 2)
        p_spot = 1.0 - smoothstep_np(0.84, 1.02, d_spot)

        hi_mask = np.clip(np.maximum.reduce([p_crown, p_saddle1, p_saddle2, p_spot]), 0.0, 1.0)
        # Keep ventral belly clean luminous white
        hi_mask *= (1.0 - smoothstep_np(0.62, 0.78, dorsal_to_belly))

        # Deep, richly saturated ruby-vermilion Beni pigment (sRGB #D11706 — vivid underwater & in AgX!)
        red_r = 0.82 + 0.08 * scale_dome - 0.14 * scale_rim + 0.02 * (noise_fine - 0.5)
        red_g = 0.09 + 0.04 * scale_dome - 0.03 * scale_rim
        red_b = 0.022 + 0.012 * scale_dome

        r = base_r * (1.0 - hi_mask) + red_r * hi_mask
        g = base_g * (1.0 - hi_mask) + red_g * hi_mask
        b = base_b * (1.0 - hi_mask) + red_b * hi_mask

        # Operculum groove & cheek sheen + nostrils + mouth crease
        r = r * (1.0 - 0.30 * gill_band - 0.35 * nostrils) + 0.04 * gill_highlight
        g = g * (1.0 - 0.32 * gill_band - 0.38 * nostrils) + 0.03 * gill_highlight
        b = b * (1.0 - 0.32 * gill_band - 0.38 * nostrils) + 0.03 * gill_highlight

        r *= (1.0 - 0.45 * mouth_crease)
        g *= (1.0 - 0.48 * mouth_crease)
        b *= (1.0 - 0.48 * mouth_crease)

        albedo[:, :, 0] = r
        albedo[:, :, 1] = g
        albedo[:, :, 2] = b

        height = 0.50 + 0.28 * scale_dome - 0.18 * scale_rim - 0.26 * gill_band + 0.05 * gill_highlight
        rough = 0.29 - 0.06 * scale_dome + 0.12 * scale_rim + 0.04 * head_mask + 0.05 * hi_mask
        metal = 0.10 + 0.14 * scale_dome * (1.0 - 0.70 * hi_mask)
        ao = 1.0 - 0.18 * scale_rim - 0.26 * gill_band

    elif species_key == "koi_gold":
        # === UT_Fish_KoiGold: Radiant Metallic Yamabuki Ogon (Sunlit Golden-Yellow-Orange Koi) ===
        dorsal_rich = 1.0 - smoothstep_np(0.0, 0.54, dorsal_to_belly)
        belly_pale = smoothstep_np(0.68, 0.96, dorsal_to_belly)

        # Pure imperial Yamabuki gold: warm golden-amber dorsal -> luminous sunburst metallic gold flanks -> cream-gold belly
        r = 0.94 + 0.03 * dorsal_rich + 0.03 * belly_pale + 0.05 * scale_dome - 0.18 * scale_rim + 0.02 * (noise_fine - 0.5)
        g = 0.64 - 0.16 * dorsal_rich + 0.22 * belly_pale + 0.10 * scale_dome - 0.24 * scale_rim + 0.02 * (noise_fine - 0.5)
        b = 0.06 - 0.03 * dorsal_rich + 0.34 * belly_pale + 0.04 * scale_dome - 0.05 * scale_rim

        # Warm glowing honey-gold dorsal crown along spine & head
        blaze = (1.0 - smoothstep_np(0.0, 0.34, dorsal_to_belly)) * smoothstep_np(0.32, 0.88, s)
        r = np.clip(r + 0.03 * blaze, 0.0, 1.0)
        g = np.clip(g - 0.06 * blaze, 0.0, 1.0)
        b = np.clip(b - 0.03 * blaze, 0.0, 1.0)

        r = r * (1.0 - 0.30 * gill_band - 0.35 * nostrils) + 0.04 * gill_highlight
        g = g * (1.0 - 0.32 * gill_band - 0.38 * nostrils) + 0.04 * gill_highlight
        b = b * (1.0 - 0.28 * gill_band - 0.35 * nostrils) + 0.01 * gill_highlight

        r *= (1.0 - 0.48 * mouth_crease)
        g *= (1.0 - 0.50 * mouth_crease)
        b *= (1.0 - 0.50 * mouth_crease)

        albedo[:, :, 0] = r
        albedo[:, :, 1] = g
        albedo[:, :, 2] = b

        height = 0.50 + 0.30 * scale_dome - 0.20 * scale_rim - 0.26 * gill_band + 0.06 * gill_highlight
        rough = 0.24 - 0.07 * scale_dome + 0.12 * scale_rim + 0.04 * head_mask
        # Authentic metallic gold Ogon luster!
        metal = 0.56 + 0.24 * scale_dome - 0.16 * scale_rim - 0.22 * belly_pale
        ao = 1.0 - 0.20 * scale_rim - 0.26 * gill_band

    else:
        # === UT_Fish_SilverCarp: Sleek Dasha River Silver-Cyan Carp ===
        # Dramatic natural aquatic countershading:
        #   - Deep dark olive-blue-slate dorsal ridge
        #   - Cool iridescent metallic silver-cyan flanks with crisp diamond scales
        #   - Clean pearl-silver ventral belly
        t_dorsal = 1.0 - smoothstep_np(0.08, 0.48, dorsal_to_belly)
        t_belly = smoothstep_np(0.66, 0.92, dorsal_to_belly)

        # Metallic silver-cyan flanks
        flank_r = 0.48 + 0.16 * scale_dome - 0.15 * scale_rim + 0.03 * (noise_fine - 0.5)
        flank_g = 0.62 + 0.15 * scale_dome - 0.16 * scale_rim + 0.03 * (noise_fine - 0.5)
        flank_b = 0.69 + 0.14 * scale_dome - 0.15 * scale_rim + 0.03 * (noise_fine - 0.5)

        # Deep olive-blue / jade-slate dorsal back
        dors_r = 0.07 + 0.04 * scale_dome - 0.04 * scale_rim + 0.02 * (noise_macro - 0.5)
        dors_g = 0.16 + 0.06 * scale_dome - 0.05 * scale_rim + 0.02 * (noise_macro - 0.5)
        dors_b = 0.20 + 0.07 * scale_dome - 0.05 * scale_rim + 0.02 * (noise_macro - 0.5)

        # Luminous silver-white belly
        bel_r = 0.80 + 0.05 * scale_dome - 0.06 * scale_rim
        bel_g = 0.85 + 0.05 * scale_dome - 0.06 * scale_rim
        bel_b = 0.88 + 0.04 * scale_dome - 0.05 * scale_rim

        r = flank_r * (1.0 - t_dorsal) + dors_r * t_dorsal
        g = flank_g * (1.0 - t_dorsal) + dors_g * t_dorsal
        b = flank_b * (1.0 - t_dorsal) + dors_b * t_dorsal

        r = r * (1.0 - t_belly) + bel_r * t_belly
        g = g * (1.0 - t_belly) + bel_g * t_belly
        b = b * (1.0 - t_belly) + bel_b * t_belly

        # Shimmering cyan-aqua lateral line stripe
        r += 0.05 * lateral_line
        g += 0.12 * lateral_line
        b += 0.15 * lateral_line

        # Crisp dark gill cover arch & silver cheek
        r = r * (1.0 - 0.36 * gill_band - 0.32 * nostrils) + 0.06 * gill_highlight
        g = g * (1.0 - 0.36 * gill_band - 0.32 * nostrils) + 0.08 * gill_highlight
        b = b * (1.0 - 0.34 * gill_band - 0.30 * nostrils) + 0.10 * gill_highlight

        r *= (1.0 - 0.45 * mouth_crease)
        g *= (1.0 - 0.45 * mouth_crease)
        b *= (1.0 - 0.42 * mouth_crease)

        albedo[:, :, 0] = r
        albedo[:, :, 1] = g
        albedo[:, :, 2] = b

        height = 0.50 + 0.26 * scale_dome - 0.16 * scale_rim - 0.28 * gill_band + 0.06 * lateral_line
        rough = 0.22 - 0.07 * scale_dome + 0.11 * scale_rim + 0.06 * t_dorsal
        metal = 0.56 + 0.24 * scale_dome - 0.30 * t_dorsal - 0.16 * scale_rim
        ao = 1.0 - 0.16 * scale_rim - 0.28 * gill_band

    # -----------------------------------------------------------------------
    # Fin Regions (V in [0.00, 0.32]): Crisp Fin Rays & Translucent-Look Gradients
    # -----------------------------------------------------------------------
    def paint_fin_rect(u0, u1, v0, v1, ray_count, root_col, mid_col, tip_col, ray_col, ray_is_along_u=True):
        pad = 0.008
        m = (U >= u0 - pad) & (U <= u1 + pad) & (V >= v0 - pad) & (V <= v1 + pad)
        lu = np.clip((U[m] - u0) / (u1 - u0), 0.0, 1.0)
        lv = np.clip((V[m] - v0) / (v1 - v0), 0.0, 1.0)

        along = lu if ray_is_along_u else lv
        across = lv if ray_is_along_u else lu

        phase1 = across * ray_count * np.pi * 2.0 + 0.32 * np.sin(along * np.pi)
        phase2 = across * ray_count * 2.0 * np.pi * 2.0
        ray_primary = np.power(0.5 + 0.5 * np.cos(phase1), 3.6)
        ray_branch = np.power(0.5 + 0.5 * np.cos(phase2), 4.5) * smoothstep_np(0.42, 0.85, along)
        rays = np.clip(ray_primary * (1.0 - 0.22 * along) + 0.48 * ray_branch, 0.0, 1.0)

        t1 = smoothstep_np(0.0, 0.52, along)
        t2 = smoothstep_np(0.48, 1.0, along)
        c_r = (root_col[0] * (1.0 - t1) + mid_col[0] * t1) * (1.0 - t2) + tip_col[0] * t2
        c_g = (root_col[1] * (1.0 - t1) + mid_col[1] * t1) * (1.0 - t2) + tip_col[1] * t2
        c_b = (root_col[2] * (1.0 - t1) + mid_col[2] * t1) * (1.0 - t2) + tip_col[2] * t2

        ray_w = 0.46 * rays
        albedo[m, 0] = c_r * (1.0 - ray_w) + ray_col[0] * ray_w
        albedo[m, 1] = c_g * (1.0 - ray_w) + ray_col[1] * ray_w
        albedo[m, 2] = c_b * (1.0 - ray_w) + ray_col[2] * ray_w

        height[m] = 0.44 + 0.32 * rays * (1.0 - 0.28 * along)
        rough[m] = 0.32 - 0.08 * rays + 0.08 * along
        metal[m] = 0.08 + 0.10 * (1.0 - along)
        ao[m] = 0.85 + 0.15 * along

    if species_key == "koi_rw":
        # Pearl-ivory flowing koi fins with subtle coral-vermilion root blush & translucent aqua-white tips!
        paint_fin_rect(0.02, 0.32, 0.03, 0.29, ray_count=18.0,
                       root_col=(0.86, 0.72, 0.62), mid_col=(0.91, 0.90, 0.87),
                       tip_col=(0.74, 0.86, 0.90), ray_col=(0.96, 0.84, 0.74), ray_is_along_u=True)
        paint_fin_rect(0.35, 0.63, 0.03, 0.29, ray_count=16.0,
                       root_col=(0.82, 0.18, 0.07), mid_col=(0.90, 0.81, 0.76),
                       tip_col=(0.76, 0.86, 0.90), ray_col=(0.92, 0.68, 0.56), ray_is_along_u=False)
        paint_fin_rect(0.66, 0.88, 0.03, 0.29, ray_count=14.0,
                       root_col=(0.88, 0.76, 0.66), mid_col=(0.92, 0.91, 0.88),
                       tip_col=(0.74, 0.86, 0.90), ray_col=(0.97, 0.90, 0.82), ray_is_along_u=True)
    elif species_key == "koi_gold":
        # Luminous sunburst-gold fin bases fading into shimmering pale-ivory-gold translucent tips!
        paint_fin_rect(0.02, 0.32, 0.03, 0.29, ray_count=18.0,
                       root_col=(0.94, 0.68, 0.10), mid_col=(0.98, 0.86, 0.34),
                       tip_col=(0.98, 0.96, 0.78), ray_col=(0.86, 0.60, 0.10), ray_is_along_u=True)
        paint_fin_rect(0.35, 0.63, 0.03, 0.29, ray_count=16.0,
                       root_col=(0.92, 0.64, 0.08), mid_col=(0.97, 0.82, 0.28),
                       tip_col=(0.98, 0.94, 0.74), ray_col=(0.84, 0.56, 0.08), ray_is_along_u=False)
        paint_fin_rect(0.66, 0.88, 0.03, 0.29, ray_count=14.0,
                       root_col=(0.95, 0.72, 0.14), mid_col=(0.98, 0.88, 0.42),
                       tip_col=(0.99, 0.97, 0.82), ray_col=(0.88, 0.64, 0.14), ray_is_along_u=True)
    else:
        # Crisp smoky silver-slate translucent fins with darker olive-slate leading rays & tips!
        paint_fin_rect(0.02, 0.32, 0.03, 0.29, ray_count=20.0,
                       root_col=(0.28, 0.39, 0.42), mid_col=(0.50, 0.64, 0.68),
                       tip_col=(0.18, 0.27, 0.31), ray_col=(0.14, 0.22, 0.26), ray_is_along_u=True)
        paint_fin_rect(0.35, 0.63, 0.03, 0.29, ray_count=16.0,
                       root_col=(0.14, 0.24, 0.28), mid_col=(0.34, 0.47, 0.50),
                       tip_col=(0.15, 0.24, 0.28), ray_col=(0.10, 0.18, 0.22), ray_is_along_u=False)
        paint_fin_rect(0.66, 0.88, 0.03, 0.29, ray_count=14.0,
                       root_col=(0.38, 0.50, 0.54), mid_col=(0.58, 0.72, 0.76),
                       tip_col=(0.36, 0.48, 0.52), ray_col=(0.24, 0.34, 0.38), ray_is_along_u=True)

    # -----------------------------------------------------------------------
    # Dedicated High-Sharpness Eye Iris/Pupil Pad: U in [0.90, 0.99], V in [0.16, 0.29]
    # -----------------------------------------------------------------------
    em = (U >= 0.892) & (U <= 0.998) & (V >= 0.152) & (V <= 0.298)
    eu = (U[em] - 0.945) / 0.045
    ev = (V[em] - 0.225) / 0.065
    er = np.sqrt(eu * eu + ev * ev)
    e_ang = np.arctan2(ev, eu)

    iris_fibers = 0.84 + 0.16 * np.sin(e_ang * 18.0 + er * 6.0)
    if species_key == "silver_carp":
        iris_col = np.array([0.84, 0.86, 0.72], dtype=np.float32)
    else:
        iris_col = np.array([0.96, 0.68, 0.10], dtype=np.float32)

    t_pupil = 1.0 - smoothstep_np(0.44, 0.52, er)
    t_limbus = smoothstep_np(0.78, 0.92, er)

    albedo[em, 0] = iris_col[0] * iris_fibers * (1.0 - t_pupil) * (1.0 - 0.76 * t_limbus) + 0.015 * t_pupil
    albedo[em, 1] = iris_col[1] * iris_fibers * (1.0 - t_pupil) * (1.0 - 0.76 * t_limbus) + 0.015 * t_pupil
    albedo[em, 2] = iris_col[2] * iris_fibers * (1.0 - t_pupil) * (1.0 - 0.76 * t_limbus) + 0.025 * t_pupil
    height[em] = 0.65 - 0.20 * np.clip(er, 0.0, 1.0)
    rough[em] = 0.05
    metal[em] = 0.55 * (1.0 - t_pupil) * (1.0 - t_limbus)
    ao[em] = 1.0

    # -----------------------------------------------------------------------
    # Barbels & Mouth Pad: U in [0.90, 0.99], V in [0.03, 0.14]
    # -----------------------------------------------------------------------
    bm_mask = (U >= 0.892) & (U <= 0.998) & (V >= 0.022) & (V <= 0.148)
    if species_key == "koi_rw":
        albedo[bm_mask, 0], albedo[bm_mask, 1], albedo[bm_mask, 2] = 0.90, 0.64, 0.50
    elif species_key == "koi_gold":
        albedo[bm_mask, 0], albedo[bm_mask, 1], albedo[bm_mask, 2] = 0.88, 0.52, 0.08
    else:
        albedo[bm_mask, 0], albedo[bm_mask, 1], albedo[bm_mask, 2] = 0.52, 0.64, 0.68
    height[bm_mask] = 0.50
    rough[bm_mask] = 0.30
    metal[bm_mask] = 0.10
    ao[bm_mask] = 0.95

    albedo = np.clip(albedo, 0.0, 1.0)

    # Downsample Normal & ORM to 256x256 -> ultra-crisp 512x512 Albedo + compact ~1.1 MB total GLB!
    normal_rgba_512 = height_to_normal_map(height, strength=2.8)
    normal_256 = downsample_2x(normal_rgba_512)

    orm_full = np.ones((H, W, 4), dtype=np.float32)
    orm_full[:, :, 0] = np.clip(ao, 0.0, 1.0)
    orm_full[:, :, 1] = np.clip(rough, 0.04, 0.96)
    orm_full[:, :, 2] = np.clip(metal, 0.0, 0.95)
    orm_256 = downsample_2x(orm_full)

    prefix = f"UT_Fish_{species_key}"
    return (
        make_packed_image(f"{prefix}_Albedo", albedo, is_data=False),
        make_packed_image(f"{prefix}_Normal", normal_256, is_data=True),
        make_packed_image(f"{prefix}_ORM", orm_256, is_data=True),
    )


def create_fish_pbr_material(name, albedo_img, normal_img, orm_img, coat_weight=0.45):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.use_backface_culling = False
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["IOR"].default_value = 1.44
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.56
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat_weight
    if "Coat Roughness" in bsdf.inputs:
        bsdf.inputs["Coat Roughness"].default_value = 0.14

    tex_alb = nt.nodes.new("ShaderNodeTexImage")
    tex_alb.image = albedo_img
    nt.links.new(tex_alb.outputs["Color"], bsdf.inputs["Base Color"])

    tex_orm = nt.nodes.new("ShaderNodeTexImage")
    tex_orm.image = orm_img
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(tex_orm.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])

    tex_norm = nt.nodes.new("ShaderNodeTexImage")
    tex_norm.image = normal_img
    n_map = nt.nodes.new("ShaderNodeNormalMap")
    n_map.inputs["Strength"].default_value = 0.88
    nt.links.new(tex_norm.outputs["Color"], n_map.inputs["Color"])
    nt.links.new(n_map.outputs["Normal"], bsdf.inputs["Normal"])

    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


# ---------------------------------------------------------------------------
# Anatomical 3D Fish Mesh Sculpting (Single Mesh per Species)
# ---------------------------------------------------------------------------

def smoothstep(e0, e1, x):
    t = max(0.0, min(1.0, (x - e0) / (e1 - e0 + 1e-8)))
    return t * t * (3.0 - 2.0 * t)


def add_hydrofoil_fin(bm, uv_layer, grid, thickness_grid, uv_box):
    """
    Build a watertight, thin 3D sculpted hydrofoil fin from a (nu, nv) centerline
    surface grid. Smooth physical thickness along fin base tapering cleanly to 0
    along the trailing & outer edges.
    """
    nu = len(grid)
    nv = len(grid[0])
    u0, u1, v0, v1 = uv_box

    normals = [[Vector((0, 0, 1)) for _ in range(nv)] for _ in range(nu)]
    for i in range(nu):
        for j in range(nv):
            p_u0 = grid[max(0, i - 1)][j]
            p_u1 = grid[min(nu - 1, i + 1)][j]
            p_v0 = grid[i][max(0, j - 1)]
            p_v1 = grid[i][min(nv - 1, j + 1)]
            du = p_u1 - p_u0
            dv = p_v1 - p_v0
            n = du.cross(dv)
            if n.length < 1e-8:
                n = Vector((0, 1, 0))
            else:
                n.normalize()
            normals[i][j] = n

    v_pos = [[None] * nv for _ in range(nu)]
    v_neg = [[None] * nv for _ in range(nu)]
    for i in range(nu):
        for j in range(nv):
            h = thickness_grid[i][j]
            p = grid[i][j]
            n = normals[i][j]
            if h <= 1e-5:
                v = bm.verts.new(p)
                v_pos[i][j] = v
                v_neg[i][j] = v
            else:
                v_pos[i][j] = bm.verts.new(p + n * h)
                v_neg[i][j] = bm.verts.new(p - n * h)

    def make_tri_or_quad(verts, uvs):
        clean_v = []
        clean_uv = []
        for v, uv in zip(verts, uvs):
            if not clean_v or v != clean_v[-1]:
                clean_v.append(v)
                clean_uv.append(uv)
        if len(clean_v) >= 2 and clean_v[0] == clean_v[-1]:
            clean_v.pop()
            clean_uv.pop()
        if len(clean_v) < 3 or len(set(clean_v)) < 3:
            return
        try:
            f = bm.faces.new(clean_v)
            f.smooth = True
            for loop, uv in zip(f.loops, clean_uv):
                loop[uv_layer].uv = uv
        except ValueError:
            pass

    for i in range(nu - 1):
        fu0 = u0 + (u1 - u0) * (i / (nu - 1))
        fu1 = u0 + (u1 - u0) * ((i + 1) / (nu - 1))
        for j in range(nv - 1):
            fv0 = v0 + (v1 - v0) * (j / (nv - 1))
            fv1 = v0 + (v1 - v0) * ((j + 1) / (nv - 1))

            uvs_q = [(fu0, fv0), (fu1, fv0), (fu1, fv1), (fu0, fv1)]
            make_tri_or_quad(
                [v_pos[i][j], v_pos[i + 1][j], v_pos[i + 1][j + 1], v_pos[i][j + 1]],
                uvs_q,
            )
            make_tri_or_quad(
                [v_neg[i][j], v_neg[i][j + 1], v_neg[i + 1][j + 1], v_neg[i + 1][j]],
                [(fu0, fv0), (fu0, fv1), (fu1, fv1), (fu1, fv0)],
            )

    for j in range(nv - 1):
        if v_pos[0][j] != v_neg[0][j] or v_pos[0][j + 1] != v_neg[0][j + 1]:
            fv0 = v0 + (v1 - v0) * (j / (nv - 1))
            fv1 = v0 + (v1 - v0) * ((j + 1) / (nv - 1))
            make_tri_or_quad(
                [v_pos[0][j], v_pos[0][j + 1], v_neg[0][j + 1], v_neg[0][j]],
                [(u0, fv0), (u0, fv1), (u0, fv1), (u0, fv0)],
            )


def add_eye_dome(bm, uv_layer, center, outward_dir, radius, n_ring=8):
    """Add a sculpted smooth glossy 3D corneal eye dome mapped to the high-res iris pad."""
    out = outward_dir.normalized()
    up_ref = Vector((0.0, 0.0, 1.0))
    t1 = out.cross(up_ref)
    if t1.length < 1e-5:
        t1 = Vector((1.0, 0.0, 0.0))
    else:
        t1.normalize()
    t2 = out.cross(t1).normalized()

    r_fracs = [1.0, 0.56]
    h_fracs = [-0.08, 0.44]
    rings = []
    for rf, hf in zip(r_fracs, h_fracs):
        ring = []
        for k in range(n_ring):
            ang = 2.0 * math.pi * k / n_ring
            pt = center + (t1 * math.cos(ang) + t2 * math.sin(ang)) * (radius * rf) + out * (radius * hf)
            ring.append(bm.verts.new(pt))
        rings.append(ring)

    apex = bm.verts.new(center + out * (radius * 0.62))

    def eye_uv(rf, ang):
        return (0.945 + 0.042 * rf * math.cos(ang), 0.225 + 0.060 * rf * math.sin(ang))

    for k in range(n_ring):
        k1 = (k + 1) % n_ring
        a0 = 2.0 * math.pi * k / n_ring
        a1 = 2.0 * math.pi * k1 / n_ring
        f1 = bm.faces.new([rings[0][k], rings[0][k1], rings[1][k1], rings[1][k]])
        f1.smooth = True
        for loop, uv in zip(f1.loops, [eye_uv(0.98, a0), eye_uv(0.98, a1), eye_uv(0.54, a1), eye_uv(0.54, a0)]):
            loop[uv_layer].uv = uv
        f2 = bm.faces.new([rings[1][k], rings[1][k1], apex])
        f2.smooth = True
        for loop, uv in zip(f2.loops, [eye_uv(0.54, a0), eye_uv(0.54, a1), (0.945, 0.225)]):
            loop[uv_layer].uv = uv


def add_barbel_tube(bm, uv_layer, pts, radii, n_sides=4):
    """Add a slender curved koi maxillary barbel whisker mapped to the barbel UV pad."""
    rings = []
    n_pts = len(pts)
    for idx, (p, rad) in enumerate(zip(pts, radii)):
        if idx == 0:
            tang = (pts[1] - pts[0]).normalized()
        elif idx == n_pts - 1:
            tang = (pts[-1] - pts[-2]).normalized()
        else:
            tang = (pts[idx + 1] - pts[idx - 1]).normalized()
        ref = Vector((0.0, 0.0, 1.0))
        if abs(tang.dot(ref)) > 0.92:
            ref = Vector((1.0, 0.0, 0.0))
        u_ax = tang.cross(ref).normalized()
        v_ax = tang.cross(u_ax).normalized()
        ring = []
        for k in range(n_sides):
            ang = 2.0 * math.pi * k / n_sides
            ring.append(bm.verts.new(p + (u_ax * math.cos(ang) + v_ax * math.sin(ang)) * rad))
        rings.append(ring)

    tip = bm.verts.new(pts[-1] + (pts[-1] - pts[-2]).normalized() * (radii[-1] * 1.4))
    uv_c = (0.945, 0.085)
    for i in range(n_pts - 1):
        for k in range(n_sides):
            k1 = (k + 1) % n_sides
            f = bm.faces.new([rings[i][k], rings[i][k1], rings[i + 1][k1], rings[i + 1][k]])
            f.smooth = True
            for loop in f.loops:
                loop[uv_layer].uv = uv_c
    for k in range(n_sides):
        k1 = (k + 1) % n_sides
        f = bm.faces.new([rings[-1][k], rings[-1][k1], tip])
        f.smooth = True
        for loop in f.loops:
            loop[uv_layer].uv = uv_c


def build_fish_species(cfg, material):
    """
    Sculpt a graceful, anatomically accurate torpedo fish species as ONE single
    mesh object centered at x=0 (rounded carp snout at +L/2, tail tip at -L/2, dorsal at +Z).
    """
    L = cfg["length"]
    w_scale = cfg["width_ratio"]
    h_scale = cfg["height_ratio"]
    tail_frac = cfg["tail_frac"]
    is_koi = cfg["is_koi"]

    x_nose = +0.50 * L
    x_tail_end = -0.50 * L
    x_ped = x_tail_end + tail_frac * L
    body_len = x_nose - x_ped

    def body_profile(s):
        """
        Return (half_width, z_top, z_bot) at longitudinal fraction s in [0 (peduncle), 1 (snout)].
        Graceful sloping forehead tapering smoothly down into a soft rounded carp snout/mouth.
        """
        t_body = min(1.0, s / 0.72)

        if is_koi:
            # Regal Japanese Nishikigoi torpedo body: broad smooth shoulders at s~0.64, graceful peduncle
            w_peak = 0.20 + 0.80 * (math.sin(1.0 * math.pi * 0.58 + 0.14) ** 0.88)
            bt_peak = 0.20 + 0.80 * (math.sin(1.0 * math.pi * 0.62 + 0.10) ** 0.82)
            bb_peak = 0.19 + 0.81 * (math.sin(1.0 * math.pi * 0.60 + 0.08) ** 0.88)

            if s > 0.72:
                th = (s - 0.72) / 0.28  # 0 at gill/brow -> 1 at mouth tip
                # Graceful sloping parabolic taper with soft rounded carp lips at th=1.0
                w_taper = math.sqrt(max(0.0, 1.0 - (th ** 1.48) * 0.965))
                top_taper = math.sqrt(max(0.0, 1.0 - (th ** 1.32) * 0.965))
                bot_taper = math.sqrt(max(0.0, 1.0 - (th ** 1.65) * 0.955))
                half_w = 0.5 * L * w_scale * w_peak * (0.09 + 0.91 * w_taper)
                z_top = 0.52 * L * h_scale * bt_peak * (0.04 + 0.96 * top_taper)
                z_bot = -0.48 * L * h_scale * bb_peak * (0.10 + 0.90 * bot_taper)
                # Gentle sub-terminal carp mouth curve downward at snout front
                dip = (th ** 1.7) * 0.024 * L
                z_top -= dip * 1.10
                z_bot -= dip * 0.25
            else:
                w_env = 0.20 + 0.80 * (math.sin(t_body * math.pi * 0.58 + 0.14) ** 0.88)
                h_body_top = 0.20 + 0.80 * (math.sin(t_body * math.pi * 0.62 + 0.10) ** 0.82)
                h_body_bot = 0.19 + 0.81 * (math.sin(t_body * math.pi * 0.60 + 0.08) ** 0.88)
                half_w = 0.5 * L * w_scale * w_env
                z_top = 0.52 * L * h_scale * h_body_top
                z_bot = -0.48 * L * h_scale * h_body_bot
        else:
            # Sleek hydrodynamic Dasha River Silver Carp: streamlined tapered nose
            w_peak = 0.18 + 0.82 * (math.sin(1.0 * math.pi * 0.60 + 0.12) ** 0.92)
            bt_peak = 0.18 + 0.82 * (math.sin(1.0 * math.pi * 0.64 + 0.08) ** 0.86)
            bb_peak = 0.18 + 0.82 * (math.sin(1.0 * math.pi * 0.62 + 0.08) ** 0.92)

            if s > 0.72:
                th = (s - 0.72) / 0.28
                w_taper = math.sqrt(max(0.0, 1.0 - (th ** 1.38) * 0.975))
                top_taper = math.sqrt(max(0.0, 1.0 - (th ** 1.28) * 0.975))
                bot_taper = math.sqrt(max(0.0, 1.0 - (th ** 1.48) * 0.970))
                half_w = 0.5 * L * w_scale * w_peak * (0.07 + 0.93 * w_taper)
                z_top = 0.51 * L * h_scale * bt_peak * (0.04 + 0.96 * top_taper)
                z_bot = -0.49 * L * h_scale * bb_peak * (0.06 + 0.94 * bot_taper)
                dip = (th ** 1.8) * 0.012 * L
                z_top -= dip
            else:
                w_env = 0.18 + 0.82 * (math.sin(t_body * math.pi * 0.60 + 0.12) ** 0.92)
                h_body_top = 0.18 + 0.82 * (math.sin(t_body * math.pi * 0.64 + 0.08) ** 0.86)
                h_body_bot = 0.18 + 0.82 * (math.sin(t_body * math.pi * 0.62 + 0.08) ** 0.92)
                half_w = 0.5 * L * w_scale * w_env
                z_top = 0.51 * L * h_scale * h_body_top
                z_bot = -0.49 * L * h_scale * h_body_bot

        return half_w, z_top, z_bot

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    # Concentrated snout rings (0.92, 0.96, 0.985, 1.00) give a smooth rounded carp nose!
    if is_koi:
        s_stations = [
            0.00, 0.07, 0.16, 0.26, 0.37, 0.48, 0.59, 0.69,
            0.75, 0.81, 0.87, 0.92, 0.96, 0.986, 1.00
        ]
        n_rad = 14
    else:
        s_stations = [
            0.00, 0.08, 0.18, 0.29, 0.41, 0.53, 0.64, 0.73,
            0.80, 0.86, 0.915, 0.958, 0.985, 1.00
        ]
        n_rad = 12

    body_rings = []
    thetas = [(-math.pi + 2.0 * math.pi * k / n_rad) for k in range(n_rad)]

    for s in s_stations:
        x = x_ped + s * body_len
        hw, zt, zb = body_profile(s)
        z_mid = 0.5 * (zt + zb)
        hh = max(0.004 * L, 0.5 * (zt - zb))

        gill_flare = 1.0 + 0.042 * math.exp(-((s - 0.76) / 0.032) ** 2) - 0.025 * math.exp(-((s - 0.72) / 0.018) ** 2)

        ring = []
        for th in thetas:
            sin_t = math.sin(th)
            cos_t = math.cos(th)
            flank_shaping = 1.0 + (0.08 if is_koi else 0.04) * cos_t - 0.05 * (cos_t ** 2)
            gf = 1.0 + (gill_flare - 1.0) * (abs(sin_t) ** 1.2)
            y = hw * sin_t * flank_shaping * gf
            z = z_mid + hh * cos_t
            ring.append(bm.verts.new(Vector((x, y, z))))
        body_rings.append(ring)

    n_s = len(s_stations)
    for i in range(n_s - 1):
        u0 = 0.04 + 0.92 * s_stations[i]
        u1 = 0.04 + 0.92 * s_stations[i + 1]
        for k in range(n_rad):
            k1 = (k + 1) % n_rad
            th0 = thetas[k]
            th1 = thetas[k1] if k1 != 0 else +math.pi
            v0 = 0.66 + 0.31 * (th0 / math.pi)
            v1 = 0.66 + 0.31 * (th1 / math.pi)

            f = bm.faces.new([
                body_rings[i][k],
                body_rings[i + 1][k],
                body_rings[i + 1][k1],
                body_rings[i][k1],
            ])
            f.smooth = True
            for loop, uv in zip(f.loops, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]):
                loop[uv_layer].uv = uv

    # Rounded blunt carp mouth cap (slightly indented center lip, never pointy!)
    hw_m, zt_m, zb_m = body_profile(1.0)
    mouth_ctr = bm.verts.new(Vector((x_nose + 0.002 * L, 0.0, 0.5 * (zt_m + zb_m) - 0.002 * L)))
    for k in range(n_rad):
        k1 = (k + 1) % n_rad
        th0 = thetas[k]
        th1 = thetas[k1] if k1 != 0 else +math.pi
        v0 = 0.66 + 0.31 * (th0 / math.pi)
        v1 = 0.66 + 0.31 * (th1 / math.pi)
        f = bm.faces.new([body_rings[-1][k], mouth_ctr, body_rings[-1][k1]])
        f.smooth = True
        for loop, uv in zip(f.loops, [(0.96, v0), (0.975, 0.66), (0.96, v1)]):
            loop[uv_layer].uv = uv

    # Cap caudal peduncle tail base
    hw_p, zt_p, zb_p = body_profile(0.0)
    ped_ctr = bm.verts.new(Vector((x_ped - 0.004 * L, 0.0, 0.5 * (zt_p + zb_p))))
    for k in range(n_rad):
        k1 = (k + 1) % n_rad
        f = bm.faces.new([body_rings[0][k1], ped_ctr, body_rings[0][k]])
        f.smooth = True
        for loop in f.loops:
            loop[uv_layer].uv = (0.04, 0.66)

    # -----------------------------------------------------------------------
    # 1. Sculpted 3D Glossy Protruding Eyes (Left & Right)
    # -----------------------------------------------------------------------
    s_eye = 0.862 if is_koi else 0.870
    hw_e, zt_e, zb_e = body_profile(s_eye)
    x_eye = x_ped + s_eye * body_len
    z_eye = 0.5 * (zt_e + zb_e) + 0.22 * 0.5 * (zt_e - zb_e)
    eye_rad = L * (0.025 if is_koi else 0.027)

    for side in (+1.0, -1.0):
        eye_ctr = Vector((x_eye, side * hw_e * 0.88, z_eye))
        out_dir = Vector((0.22, side * 0.95, 0.14))
        add_eye_dome(bm, uv_layer, eye_ctr, out_dir, eye_rad, n_ring=8)

    # -----------------------------------------------------------------------
    # 2. Sculpted Koi Maxillary Barbels (Graceful Whiskers) — Koi Species Only!
    # -----------------------------------------------------------------------
    if is_koi:
        hw_b, zt_b, zb_b = body_profile(0.955)
        x_b = x_ped + 0.955 * body_len
        z_b = zb_b + 0.26 * (zt_b - zb_b)
        for side in (+1.0, -1.0):
            pts = [
                Vector((x_b, side * hw_b * 0.72, z_b)),
                Vector((x_b - 0.010 * L, side * (hw_b * 0.98 + 0.018 * L), z_b - 0.012 * L)),
                Vector((x_b - 0.028 * L, side * (hw_b * 1.15 + 0.032 * L), z_b - 0.024 * L)),
                Vector((x_b - 0.046 * L, side * (hw_b * 1.22 + 0.038 * L), z_b - 0.028 * L)),
            ]
            radii = [0.0052 * L, 0.0038 * L, 0.0024 * L, 0.0010 * L]
            add_barbel_tube(bm, uv_layer, pts, radii, n_sides=4)

    # -----------------------------------------------------------------------
    # 3. Graceful Flowing Forked Caudal Tail Fin
    # -----------------------------------------------------------------------
    nu_c, nv_c = 5, 9
    caudal_grid = []
    caudal_thick = []
    tail_len = tail_frac * L
    max_tail_h = L * (0.148 if is_koi else 0.132)
    fork_depth = 0.36 if is_koi else 0.50
    ped_half_h = 0.44 * (zt_p - zb_p)

    for i in range(nu_c):
        fu = i / (nu_c - 1)
        row_p = []
        row_t = []
        for j in range(nv_c):
            fv = j / (nv_c - 1)
            span = (fv - 0.5) * 2.0
            abs_s = abs(span)

            lobe_curve = math.sin(abs_s * math.pi * 0.74) ** 0.72 if abs_s > 0.0 else 0.0
            reach = tail_len * (1.0 - fork_depth * (1.0 - lobe_curve))
            if is_koi and abs_s > 0.74:
                reach *= 1.0 - 0.16 * ((abs_s - 0.74) / 0.26) ** 2

            x = (x_ped + 0.014 * L) - fu * (reach + 0.014 * L)
            y = 0.0
            h_span = ped_half_h * (1.0 - fu * 0.30) + (max_tail_h - ped_half_h * 0.70) * (fu ** 0.88)
            z = span * h_span * (1.0 + 0.04 * (1.0 if span > 0 else -1.0))

            edge_fade = math.sin(fv * math.pi) ** 0.45
            thick = (0.0044 * L) * ((1.0 - fu) ** 1.45) * edge_fade
            if i == nu_c - 1 or j == 0 or j == nv_c - 1:
                thick = 0.0

            row_p.append(Vector((x, y, z)))
            row_t.append(thick)
        caudal_grid.append(row_p)
        caudal_thick.append(row_t)

    add_hydrofoil_fin(bm, uv_layer, caudal_grid, caudal_thick, (0.02, 0.32, 0.03, 0.29))

    # -----------------------------------------------------------------------
    # 4. Graceful Swept-Back Dorsal Fin (Organic Flowing Sail, NOT Boxy!)
    # -----------------------------------------------------------------------
    nu_d, nv_d = 6, 4
    s_d0 = 0.24 if is_koi else 0.36
    s_d1 = 0.64 if is_koi else 0.61
    dorsal_h_max = L * (0.074 if is_koi else 0.072)
    dorsal_grid = []
    dorsal_thick = []
    for i in range(nu_d):
        fu = i / (nu_d - 1)  # 0 = posterior rear tip, 1 = anterior leading spine
        s_here = s_d0 + fu * (s_d1 - s_d0)
        _, zt_d, _ = body_profile(s_here)
        x_base = x_ped + s_here * body_len

        # Real koi dorsal: tall graceful curved anterior peak tapering smoothly back!
        if is_koi:
            crest_h = dorsal_h_max * (0.28 + 0.72 * (fu ** 0.62) * (1.0 - 0.14 * (fu ** 3)))
        else:
            crest_h = dorsal_h_max * (0.14 + 0.86 * (fu ** 1.15))

        row_p = []
        row_t = []
        for j in range(nv_d):
            fv = j / (nv_d - 1)
            # Sweeping curved fin ray rake backward!
            sweep_back = (fv ** 1.15) * L * (0.064 if is_koi else 0.052) * (1.15 - 0.45 * fu)
            x = x_base - sweep_back
            z = (zt_d - 0.008 * L) + fv * (crest_h + 0.008 * L)
            y = 0.0
            thick = (0.0036 * L) * ((1.0 - fv) ** 1.35) * (math.sin(fu * math.pi) ** 0.4)
            if j == nv_d - 1 or i == 0 or i == nu_d - 1:
                thick = 0.0
            row_p.append(Vector((x, y, z)))
            row_t.append(thick)
        dorsal_grid.append(row_p)
        dorsal_thick.append(row_t)

    add_hydrofoil_fin(bm, uv_layer, dorsal_grid, dorsal_thick, (0.35, 0.63, 0.03, 0.29))

    # -----------------------------------------------------------------------
    # 5. Paired Broad Butterfly Pectoral Fins (Iconic Top-Down Koi Silhouette!)
    # -----------------------------------------------------------------------
    nu_p, nv_p = 4, 4
    s_pec_front = 0.72 if is_koi else 0.70
    s_pec_back = 0.61 if is_koi else 0.62
    pec_span = L * (0.175 if is_koi else 0.132)
    pec_sweep = L * (0.125 if is_koi else 0.108)

    for side in (+1.0, -1.0):
        pec_grid = []
        pec_thick = []
        for i in range(nu_p):
            fu = i / (nu_p - 1)
            row_p = []
            row_t = []
            for j in range(nv_p):
                fv = j / (nv_p - 1)
                s_base = s_pec_back + fv * (s_pec_front - s_pec_back)
                hw_b, zt_b, zb_b = body_profile(s_base)
                x0 = x_ped + s_base * body_len
                # Embed fin root slightly inside flank (0.70*hw) for seamless junction!
                y0 = side * (hw_b * 0.70)
                z0 = zb_b + 0.20 * (zt_b - zb_b)

                fan_env = math.sin(fv * math.pi * 0.84 + 0.18) ** (0.52 if is_koi else 0.85)
                out_y = side * pec_span * (fu ** 0.85) * fan_env
                back_x = -pec_sweep * (fu ** 1.05) * (0.60 + 0.52 * (1.0 - fv))
                droop_z = -L * (0.038 if is_koi else 0.032) * (fu ** 1.15) * (0.65 + 0.45 * (1.0 - fv))
                arch_z = L * 0.010 * math.sin(fu * math.pi) * (0.4 + 0.6 * fv)

                p = Vector((x0 + back_x, y0 + out_y, z0 + droop_z + arch_z))
                thick = (0.0032 * L) * ((1.0 - fu) ** 1.35) * (math.sin(fv * math.pi) ** 0.45)
                if i == nu_p - 1 or j == 0 or j == nv_p - 1:
                    thick = 0.0
                row_p.append(p)
                row_t.append(thick)
            pec_grid.append(row_p)
            pec_thick.append(row_t)
        add_hydrofoil_fin(bm, uv_layer, pec_grid, pec_thick, (0.66, 0.88, 0.03, 0.29))

    # -----------------------------------------------------------------------
    # 6. Paired Pelvic Fins (Ventral Mid-Belly)
    # -----------------------------------------------------------------------
    nu_v, nv_v = 3, 3
    s_pel_front = 0.48
    s_pel_back = 0.40
    pel_span = L * (0.088 if is_koi else 0.068)
    pel_sweep = L * 0.074

    for side in (+1.0, -1.0):
        pel_grid = []
        pel_thick = []
        for i in range(nu_v):
            fu = i / (nu_v - 1)
            row_p = []
            row_t = []
            for j in range(nv_v):
                fv = j / (nv_v - 1)
                s_base = s_pel_back + fv * (s_pel_front - s_pel_back)
                hw_b, zt_b, zb_b = body_profile(s_base)
                x0 = x_ped + s_base * body_len
                y0 = side * (hw_b * 0.30)
                z0 = zb_b + 0.08 * (zt_b - zb_b)

                fan_env = math.sin(fv * math.pi * 0.80 + 0.22) ** 0.65
                p = Vector((
                    x0 - pel_sweep * fu * (0.65 + 0.40 * (1.0 - fv)),
                    y0 + side * pel_span * fu * fan_env,
                    z0 - L * 0.044 * fu * (0.75 + 0.35 * fv),
                ))
                thick = (0.0026 * L) * ((1.0 - fu) ** 1.35) * (math.sin(fv * math.pi) ** 0.5)
                if i == nu_v - 1 or j == 0 or j == nv_v - 1:
                    thick = 0.0
                row_p.append(p)
                row_t.append(thick)
            pel_grid.append(row_p)
            pel_thick.append(row_t)
        add_hydrofoil_fin(bm, uv_layer, pel_grid, pel_thick, (0.66, 0.88, 0.03, 0.29))

    # -----------------------------------------------------------------------
    # 7. Ventral Anal Fin
    # -----------------------------------------------------------------------
    nu_a, nv_a = 4, 3
    s_a0, s_a1 = 0.14, 0.27
    anal_h = L * (0.052 if is_koi else 0.044)
    anal_grid = []
    anal_thick = []
    for i in range(nu_a):
        fu = i / (nu_a - 1)
        s_here = s_a0 + fu * (s_a1 - s_a0)
        _, _, zb_a = body_profile(s_here)
        x_base = x_ped + s_here * body_len
        h_here = anal_h * (0.32 + 0.68 * (fu ** 0.85))
        row_p = []
        row_t = []
        for j in range(nv_a):
            fv = j / (nv_a - 1)
            x = x_base - fv * L * 0.036
            z = (zb_a + 0.006 * L) - fv * (h_here + 0.006 * L)
            thick = (0.0026 * L) * ((1.0 - fv) ** 1.35) * (math.sin(fu * math.pi) ** 0.5)
            if j == nv_a - 1 or i == 0 or i == nu_a - 1:
                thick = 0.0
            row_p.append(Vector((x, 0.0, z)))
            row_t.append(thick)
        anal_grid.append(row_p)
        anal_thick.append(row_t)
    add_hydrofoil_fin(bm, uv_layer, anal_grid, anal_thick, (0.35, 0.63, 0.03, 0.29))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    # Center exact X bounding box to x = 0 so x_norm in [-0.5, +0.5] is exact!
    xs = [v.co.x for v in bm.verts]
    x_mid = 0.5 * (min(xs) + max(xs))
    for v in bm.verts:
        v.co.x -= x_mid

    mesh = bpy.data.meshes.new(cfg["name"])
    bm.to_mesh(mesh)
    bm.free()

    mesh.materials.append(material)
    obj = bpy.data.objects.new(cfg["name"], mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


# ---------------------------------------------------------------------------
# Verification & GLB Export
# ---------------------------------------------------------------------------

def report_mesh_stats(objs):
    stats = {}
    for o in objs:
        mesh = o.data
        mesh.calc_loop_triangles()
        xs = [v.co.x for v in mesh.vertices]
        ys = [v.co.y for v in mesh.vertices]
        zs = [v.co.z for v in mesh.vertices]
        stats[o.name] = {
            "verts": len(mesh.vertices),
            "tris": len(mesh.loop_triangles),
            "materials": len(mesh.materials),
            "len_x": round(max(xs) - min(xs), 4),
            "x_range": [round(min(xs), 4), round(max(xs), 4)],
            "width_y": round(max(ys) - min(ys), 4),
            "height_z": round(max(zs) - min(zs), 4),
        }
    return stats


def export_fish_glb(fish_objects, glb_out):
    os.makedirs(os.path.dirname(glb_out), exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    for o in fish_objects:
        o.location = (0.0, 0.0, 0.0)
        o.rotation_euler = (0.0, 0.0, 0.0)
        o.scale = (1.0, 1.0, 1.0)
        o.select_set(True)
    bpy.context.view_layer.objects.active = fish_objects[0]

    bpy.ops.export_scene.gltf(
        filepath=glb_out,
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_apply=True,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_animations=False,
    )

def verify_glb(glb_path):
    with open(glb_path, "rb") as f:
        magic, version, total_len = struct.unpack("<4sII", f.read(12))
        chunk_len, chunk_type = struct.unpack("<I4s", f.read(8))
        gltf = json.loads(f.read(chunk_len).decode("utf-8"))

    size_mb = os.path.getsize(glb_path) / (1024 * 1024)
    print(f"\n[GLB VERIFY] {glb_path} ({size_mb:.3f} MB)")
    for node in gltf.get("nodes", []):
        if "mesh" not in node:
            continue
        mesh = gltf["meshes"][node["mesh"]]
        prims = mesh["primitives"]
        mat_info = gltf["materials"][prims[0]["material"]]
        pos_acc = gltf["accessors"][prims[0]["attributes"]["POSITION"]]
        print(
            f"  Node: {node['name']:22s} | prims={len(prims)} | alpha={mat_info.get('alphaMode','OPAQUE'):6s}"
            f" | X=[{pos_acc['min'][0]:+.3f},{pos_acc['max'][0]:+.3f}]"
            f" | Y=[{pos_acc['min'][1]:+.3f},{pos_acc['max'][1]:+.3f}]"
            f" | Z=[{pos_acc['min'][2]:+.3f},{pos_acc['max'][2]:+.3f}]"
        )
    print(f"  Total textures/images in GLB: {len(gltf.get('images', []))}")
    return size_mb



def run_fish_species(spec, default_glb_out, default_render_out):
    glb_out, do_render, render_out = parse_cli_args(default_glb_out, default_render_out)
    clear_scene()

    alb_img, norm_img, orm_img = build_fish_textures(spec["key"])
    mat = create_fish_pbr_material(
        spec["mat_name"], alb_img, norm_img, orm_img,
        coat_weight=spec["coat_weight"],
    )
    obj = build_fish_species(spec, mat)
    objs = [obj]

    stats = report_mesh_stats(objs)
    for name, st in stats.items():
        print(f"  {name:22s}: {st}")

    export_fish_glb(objs, glb_out)
    size_mb = verify_glb(glb_out)
    assert size_mb < 2.0, f"GLB too large: {size_mb:.3f} MB >= 2.0 MB!"

    if do_render:
        render_single_asset_showcase(objs, render_out)
