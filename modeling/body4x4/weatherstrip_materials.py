"""Opaque EPDM finishes for the dense carrier and coated sponge sealing bulb.

The co-extruded profile follows Shida's EPDM door seal. Momentive's WSC4029
door-seal finish provides the matte-black, smooth-skin reference. Colours,
roughness and relief below are visual approximations for this model.
"""

from typing import NamedTuple

import numpy as np
from scipy.ndimage import gaussian_filter


# The profile sweep maps U along the extrusion and V around the section.
TILE_METRES = 0.040
_RESOLUTION = 512


class Finish(NamedTuple):
    key: str
    name: str
    seed: int
    srgb: tuple[int, int, int]
    roughness: float
    grain_microns: float
    extrusion_microns: float


_FINISHES = (
    Finish("epdm_carrier", "Dense_EPDM_edge_trim", 193, (42, 43, 42), 0.72, 4.2, 6.5),
    Finish("epdm_bulb", "Slip_coated_EPDM_bulb", 271, (37, 38, 38), 0.58, 2.3, 2.0),
)


def _maps(finish):
    """Produce repeating sRGB colour and linear normal/ORM maps at physical scale."""
    rng = np.random.default_rng(finish.seed)
    pitch = TILE_METRES / _RESOLUTION

    def field(sigma):
        noise = rng.standard_normal((_RESOLUTION, _RESOLUTION))
        filtered = gaussian_filter(noise, sigma, mode="wrap")
        return (filtered - filtered.mean()) / filtered.std()

    grain = field(0.85)
    # Elongated along columns (U), with a narrow, irregular ridge across V.
    die_lines = field((1.4, 15.0))
    mottling = field(5.5)
    height = 1e-6 * (finish.grain_microns * grain + finish.extrusion_microns * die_lines)
    du = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) / (2 * pitch)
    dv = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) / (2 * pitch)
    normal = np.stack((-du, -dv, np.ones_like(height)), axis=-1)
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True)

    shade = np.clip(0.9 * mottling + 0.6 * grain, -3.5, 3.5)
    color = np.asarray(finish.srgb) + shade[..., None]
    roughness = np.clip(finish.roughness + 0.013 * grain + 0.012 * mottling, 0, 1)
    orm = np.stack((np.ones_like(height), roughness, np.zeros_like(height)), axis=-1)
    return tuple(
        np.rint(data).astype(np.uint8)
        for data in (color, (normal + 1) * 127.5, orm * 255)
    )


def bind_weatherstrip_finishes(scene):
    """Embed one set of each finish per vehicle, shared by all four doors."""
    glb = scene.glb
    for finish in _FINISHES:
        if finish.key in scene.materials:
            continue
        color, normal, orm = _maps(finish)
        packed = glb.png(orm, finish.name + "_ORM")
        material = {
            "name": finish.name,
            "pbrMetallicRoughness": {
                "baseColorTexture": glb.png(color, finish.name + "_baseColor"),
                "metallicRoughnessTexture": packed,
                "metallicFactor": 0,
                "roughnessFactor": 1,
            },
            "normalTexture": glb.png(normal, finish.name + "_normal"),
            "occlusionTexture": packed,
        }
        scene.materials[finish.key] = glb.push("materials", material)
