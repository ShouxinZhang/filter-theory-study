"""Procedural, repeatable PBR finishes for sidewall, recesses and contact faces."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from scipy.ndimage import gaussian_filter


@dataclass(frozen=True)
class RubberFinish:
    name: str
    brightness: float
    roughness: float
    width: int = 512
    height: int = 512


FINISHES = (
    RubberFinish("Moulded_sidewall", 43, 0.65, 2048, 448),
    RubberFinish("Recessed_rubber", 35, 0.85),
    RubberFinish("Scuffed_tread", 55, 0.63),
)


def emboss_sidewall(image, font_path):
    draw = ImageDraw.Draw(image)
    for left, size, text in [
        (42, 55, "ALL TERRAIN"),
        (585, 34, "LT265/70 R17"),
        (1005, 52, "A / T"),
        (1370, 33, "RADIAL  •  TUBELESS"),
    ]:
        draw.text(
            (left, image.height * 0.44),
            text,
            fill=225,
            anchor="lm",
            font=ImageFont.truetype(str(font_path), size),
        )
    for x in range(0, image.width, 10):
        draw.line((x, 320, x + 18, 353), fill=110, width=2)
    for x in range(0, image.width, 128):
        draw.polygon([(x + 4, 84), (x + 12, 67), (x + 20, 84)], fill=110)
    for y in (45, 49, 120, 275, 292, 367, 375):
        draw.line((0, y, image.width, y), fill=123, width=2)


DEFAULT_FONT = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
DEFAULT_SEED = 26570


def rubber_textures(seed=DEFAULT_SEED, font_path=DEFAULT_FONT, wear=1.0):
    """Yield named 8-bit channel arrays per surface. Wear scales mould scuffs only."""
    if not np.isfinite(wear) or wear < 0:
        raise ValueError("wear must be finite and non-negative")
    rng = np.random.default_rng(seed)
    for finish in FINISHES:
        side = finish.name == "Moulded_sidewall"
        h, w = finish.height, finish.width
        grain = rng.normal(size=(h, w))
        mid = gaussian_filter(grain, 2, mode="wrap") * 6
        broad = gaussian_filter(grain, 18, mode="wrap") * 55
        image = Image.new("L", (w, h))
        if side:
            emboss_sidewall(image, font_path)
        else:
            draw = ImageDraw.Draw(image)
            for _ in range(145 if finish.name == "Scuffed_tread" else 60):
                x, y = int(rng.uniform(0, w)), int(rng.uniform(0, h))
                draw.line(
                    (x, y, x + int(rng.uniform(3, 35)), y + int(rng.uniform(-5, 6))),
                    fill=int(rng.uniform(25, 95)),
                    width=1,
                )
        relief = (
            np.asarray(image.filter(ImageFilter.GaussianBlur(0.8)), dtype=float) / 255
        )
        if not side:
            relief *= wear
        dy, dx = np.gradient(
            grain * 0.16 + mid * 0.26 + relief * (5 if side else -0.55)
        )
        normals = np.stack([-dx, -dy, np.full_like(dx, 1.65)], axis=-1)
        normals /= np.linalg.norm(normals, axis=-1, keepdims=True)
        value = (
            finish.brightness
            + 2.3 * mid
            + 1.9 * broad
            + 1.8 * grain
            + relief * (8 if side else 4)
        )
        rough = finish.roughness + 0.025 * mid + 0.014 * broad - 0.105 * relief
        channels = {
            "basecolor": np.stack([value + 1.5, value + 0.4, value], axis=-1),
            "normal": (normals + 1) * 127.5,
            "roughness": 255
            * np.stack([np.ones_like(rough), rough, np.zeros_like(rough)], axis=-1),
        }
        yield (
            finish.name,
            {
                name: np.clip(channel, 0, 255).astype("uint8")
                for name, channel in channels.items()
            },
        )
