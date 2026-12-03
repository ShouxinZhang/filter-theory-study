"""Assemble the chassis and instance the same generated tyre and rim at four hubs."""

from copy import deepcopy
from modeling.wheel17.build_rim import add_rim
from modeling.wheel17.build_tyre import add_tyre
from modeling.wheel17.rubber_materials import DEFAULT_SEED, DEFAULT_FONT
from .frame import add_frame
from .suspension import add_front, add_rear


def add_wheels(scene, mounts):
    g = scene.glb
    roots = g.g["scenes"][0]["nodes"]
    old_count = len(roots)
    add_tyre(g, DEFAULT_SEED, DEFAULT_FONT, 1.0)
    add_rim(g)
    template = roots[old_count:]
    del roots[old_count:]
    nodes = g.g["nodes"]

    def clone(index, corner):
        source = nodes[index]
        data = deepcopy(source)
        data["name"] += "_" + corner
        if "children" in source:
            data["children"] = [clone(child, corner) for child in source["children"]]
        return g.push("nodes", data)

    # The first installation takes ownership of the template. All subsequent
    # node hierarchies reference exactly the same mesh, material and image indices.
    for i, (corner, mount) in enumerate(mounts.items()):
        outward = scene.group("Wheel_" + corner, mount)
        if corner.endswith("R"):
            nodes[outward]["rotation"] = [0, 1, 0, 0]
        nodes[outward]["children"] = (
            template if i == 0 else [clone(n, corner) for n in template]
        )


def add_chassis(scene, parent):
    add_frame(scene, parent)
    wheels = {**add_front(scene, parent), **add_rear(scene, parent)}
    if set(wheels) != {"FL", "FR", "RL", "RR"}:
        raise ValueError("Missing a wheel mount")
    add_wheels(scene, wheels)
