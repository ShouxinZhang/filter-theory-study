"""Build side-door samples, a body structure, or an assembled rolling vehicle."""

import argparse
from pathlib import Path

from modeling.chassis4x4.scene import Scene
from .floorpan import add_floor
from .shell import add_shell


DOOR_SAMPLES = {"front_door_4x4": "front", "rear_door_4x4": "rear"}
VEHICLES = ("body_on_chassis_4x4", "four_door_4x4")
PRODUCTS = ("body_frame_4x4", *VEHICLES, *DOOR_SAMPLES)


def build(product, output):
    if product not in PRODUCTS:
        raise ValueError(f"Unknown body product {product}")
    scene = Scene()
    root = scene.group(product, None)
    if product in VEHICLES:
        from modeling.chassis4x4.assembly import add_chassis

        add_chassis(scene, scene.group("RollingChassis", root))
    if product in DOOR_SAMPLES:
        from .doors import add_door

        add_door(scene, root, DOOR_SAMPLES[product], 1)
    else:
        body = scene.group("BodyStructure", root)
        add_floor(scene, body)
        add_shell(scene, body)
        if product == "four_door_4x4":
            from .doors import add_door

            for position in DOOR_SAMPLES.values():
                for side in (1, -1):
                    add_door(scene, body, position, side)
    output.mkdir(parents=True, exist_ok=True)
    scene.glb.save(output / (product + ".glb"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product", choices=PRODUCTS)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.product, args.output)
