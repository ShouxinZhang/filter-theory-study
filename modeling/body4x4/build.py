"""Generate the four-door body structure or mount it on the rolling chassis."""

import argparse
from pathlib import Path

from modeling.chassis4x4.scene import Scene
from .floorpan import add_floor
from .shell import add_shell


def build(product, output):
    scene = Scene()
    root = scene.group(product, None)
    if product == "body_on_chassis_4x4":
        from modeling.chassis4x4.assembly import add_chassis

        add_chassis(scene, scene.group("RollingChassis", root))
    elif product != "body_frame_4x4":
        raise ValueError(f"Unknown body product {product}")
    body = scene.group("BodyStructure", root)
    add_floor(scene, body)
    add_shell(scene, body)
    output.mkdir(parents=True, exist_ok=True)
    scene.glb.save(output / (product + ".glb"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product", choices=("body_frame_4x4", "body_on_chassis_4x4"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.product, args.output)
