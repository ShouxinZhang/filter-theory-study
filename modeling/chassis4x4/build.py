"""Build one chassis specimen from source. Lengths are in metres."""

import argparse
from importlib import import_module
from pathlib import Path
from .scene import Scene

# Import only the generator selected by this recipe; independent part builds
# do not need the tyre, its font, or the geometry of the other axle.
PRODUCTS = {
    "ladder_frame_4x4": ("frame", "add_frame"),
    "front_suspension_4x4": ("suspension", "add_front"),
    "rear_axle_4x4": ("suspension", "add_rear"),
    "rolling_chassis_4x4": ("assembly", "add_chassis"),
}


def build(product, directory):
    scene = Scene()
    root = scene.group(product, None)
    module, function = PRODUCTS[product]
    getattr(import_module("." + module, __package__), function)(scene, root)
    directory.mkdir(parents=True, exist_ok=True)
    scene.glb.save(directory / (product + ".glb"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product", choices=PRODUCTS)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.product, args.output)
