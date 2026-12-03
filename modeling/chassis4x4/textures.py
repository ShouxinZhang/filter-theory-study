"""Tileable tangent-space grain and packed roughness for chassis finishes."""

import numpy as np
from scipy.ndimage import gaussian_filter


def finish_maps(seed, roughness, grain, brushed, size=256):
    rng = np.random.default_rng(seed)
    noise = rng.normal(size=(size, size))
    pores = gaussian_filter(noise, 0.65, mode="wrap")
    streaks = gaussian_filter(noise, (0.7, 9.0), mode="wrap")
    height = grain * ((1 - brushed) * pores + brushed * streaks * 2)
    dx = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * 0.5
    dy = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * 0.5
    normal = np.stack((-dx, -dy, np.ones_like(height)), axis=-1)
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
    variation = (
        pores * 0.06 + streaks * 0.13 + gaussian_filter(noise, 7, mode="wrap") * 0.4
    )
    packed = np.stack(
        (np.ones_like(height), roughness + variation, np.ones_like(height)), axis=-1
    )
    return tuple(
        np.uint8(np.clip(value, 0, 1) * 255) for value in ((normal + 1) / 2, packed)
    )
