"""Shared clearcoat, window and ground-edge glTF finishes."""

from modeling.chassis4x4.materials import bind


def bind_door_finishes(scene):
    if "door_enamel" in scene.materials:
        return
    glb = scene.glb
    if "primer" not in scene.materials:
        scene.materials["primer"] = bind(glb, "primer")
    base = glb.g["materials"][scene.materials["primer"]]
    paint = {
        **base,
        "name": "Deep_petrol_clearcoat",
        "pbrMetallicRoughness": {
            **base["pbrMetallicRoughness"],
            "baseColorFactor": [0.11, 0.19, 0.207, 1],
        },
        "extensions": {
            "KHR_materials_clearcoat": {
                "clearcoatFactor": 0.78,
                "clearcoatRoughnessFactor": 0.23,
            }
        },
    }
    glass = {
        "name": "Tempered_side_glass_4mm",
        "pbrMetallicRoughness": {
            "metallicFactor": 0,
            "roughnessFactor": 0.075,
            "baseColorFactor": [0.66, 0.856, 0.810, 1],
        },
        "extensions": {
            "KHR_materials_transmission": {"transmissionFactor": 0.955},
            "KHR_materials_ior": {"ior": 1.52},
        },
    }
    edge = {
        "name": "Ground_green_glass_edge",
        "pbrMetallicRoughness": {
            "metallicFactor": 0,
            "roughnessFactor": 0.22,
            "baseColorFactor": [0.045, 0.26, 0.196, 1],
        },
        "extensions": {"KHR_materials_transmission": {"transmissionFactor": 0.35}},
    }
    for key, mat in (
        ("door_enamel", paint),
        ("side_glass", glass),
        ("glass_edge", edge),
    ):
        scene.materials[key] = glb.push("materials", mat)
        extensions = glb.g.setdefault("extensionsUsed", [])
        extensions.extend(k for k in mat["extensions"] if k not in extensions)
