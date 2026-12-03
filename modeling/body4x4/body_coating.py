"""Bake a woodland paint pattern in vehicle-rest coordinates for hinged panels."""

import numpy as np
from scipy.ndimage import gaussian_filter

from modeling.chassis4x4.materials import bind
from modeling.chassis4x4.scene import Scene
from modeling.chassis4x4.textures import finish_maps


def _woodland_tile(size=1024):
    # Periodic noise gives rounded fields with broken edges at three paint scales.
    rng = np.random.default_rng(415)

    def field(width):
        band = gaussian_filter(rng.normal(size=(size, size)), width, mode="wrap")
        return (band - band.mean()) / band.std()

    mask = field((37, 71)) + 0.38 * field((16, 24)) + 0.11 * field((5, 8))
    umber = field((28, 53)) + 0.35 * field((11, 22))
    palette = np.array([(68, 78, 49), (87, 99, 63), (68, 57, 41), (39, 46, 32)])
    colors = np.where(mask > 0.05, 1, 0)
    colors[umber > 1.24] = 2
    colors[mask < -1.45] = 3
    return palette[colors].astype(np.uint8)


class CoatedBodyScene(Scene):
    """Share one paint texture; moving parts retain their closed-pose registration."""

    def __init__(self):
        super().__init__()
        g = self.glb
        primer = bind(g, "primer")
        self.materials["primer"] = primer
        inner = g.g["materials"][primer]
        inner["name"] = "Olive_inner_body_enamel"
        pbr = inner["pbrMetallicRoughness"]
        pbr.update(baseColorFactor=[0.082, 0.092, 0.058, 1], metallicFactor=0.035)
        # Grain and ORM use the local manufacturing UVs. Only the coloured patches
        # use the second set, registered across adjacent independently moving parts.
        relief, orm = finish_maps(415, 0.69, 0.045, 0.04)
        paint = {
            **inner,
            "name": "Woodland_four_colour_satin",
            "normalTexture": g.png(relief, "Woodland_paint_grain"),
            "pbrMetallicRoughness": {
                **pbr,
                "baseColorFactor": [1, 1, 1, 1],
                "metallicRoughnessTexture": g.png(orm, "Woodland_ORM"),
                "baseColorTexture": {
                    **g.png(_woodland_tile(), "Woodland_baseColor"),
                    "texCoord": 1,
                },
            },
        }
        self.materials["body_camo"] = g.push("materials", paint)

    def mesh(self, name, parent, vertices, faces, finish):
        if finish == "door_enamel" or name.startswith(("SideFrame_", "Cantrail_")):
            finish = "body_camo"
        node = super().mesh(name, parent, vertices, faces, finish)
        if finish == "body_camo":
            g = self.glb
            mesh = g.g["nodes"][node]["mesh"]
            attrs = g.g["meshes"][mesh]["primitives"][0]["attributes"]
            acc = g.g["accessors"][attrs["POSITION"]]
            view = g.g["bufferViews"][acc["bufferView"]]
            points = np.frombuffer(
                g.b, "<f4", count=3 * acc["count"], offset=view["byteOffset"]
            ).reshape(-1, 3)
            x, y, z = points.T
            uv = np.column_stack(
                ((z + 0.52 * x) / 3.2, (y + 0.74 * x - 0.12 * z) / 2.4)
            )
            del points, x, y, z  # Release views before appending to the GLB buffer.
            attrs["TEXCOORD_1"] = g.acc(uv, "VEC2")
        return node
