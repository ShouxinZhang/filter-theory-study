"""Export a skinned engine bay, cargo bay, or their equipped four-door vehicle."""

import argparse
from pathlib import Path

from .body_coating import CoatedBodyScene


PRODUCTS = ("engine_bay_4x4", "cargo_bay_4x4", "touring_4x4")


def build(product, output):
    if product not in PRODUCTS:
        raise ValueError(f"Unknown compartment product {product}")
    scene = CoatedBodyScene()
    root = scene.group(product, None)
    if product == "touring_4x4":
        from modeling.chassis4x4.assembly import add_chassis
        from .doors import add_door
        from .floorpan import add_floor
        from .shell import add_shell

        add_chassis(scene, scene.group("RollingChassis", root))
        body = scene.group("BodyStructure", root)
        add_floor(scene, body, cargo_opening=True)
        add_shell(scene, body, cargo_opening=True)
        for position in ("front", "rear"):
            for side in (1, -1):
                add_door(scene, body, position, side)
    if product != "cargo_bay_4x4":
        from .front_bay import add_front_bay

        add_front_bay(scene, root)
    if product != "engine_bay_4x4":
        from .cargo import add_cargo_bay

        add_cargo_bay(scene, root)
    output.mkdir(parents=True, exist_ok=True)
    scene.glb.save(output / (product + ".glb"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product", choices=PRODUCTS)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.product, args.output)
