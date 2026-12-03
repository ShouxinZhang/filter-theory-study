"""Deterministic coating microstructure for the wheel and its fittings."""

import math

import numpy as np
from scipy.ndimage import gaussian_filter

TAU = 2 * math.pi


def metal_textures(finish, rough, metal):
    rng = np.random.default_rng(sum(map(ord, finish)))
    grain = rng.normal(size=(256, 256))
    broad = gaussian_filter(grain, 5, mode="wrap") * 12
    relief = grain * 0.021 + 0.075 * broad
    if finish == "Turned_steel":
        relief += 0.13 * np.sin(np.arange(256)[:, None] * TAU / 4)
    dy, dx = np.gradient(relief)
    normal = np.stack([-dx, -dy, np.ones_like(dx)], -1)
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True)

    orm = (
        np.stack(
            [
                np.ones_like(grain),
                rough + 0.026 * broad + 0.018 * grain,
                np.ones_like(grain) * metal,
            ],
            -1,
        )
        * 255
    )
    return np.clip(orm, 0, 255).astype(np.uint8), np.clip(
        (normal + 1) * 127.5, 0, 255
    ).astype(np.uint8)
