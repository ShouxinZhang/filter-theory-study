"""Coating recipes and glTF PBR bindings for the wheel and its fittings."""

from .metal_textures import metal_textures

FINISHES = {
    "Graphite_enamel": ([0.135, 0.151, 0.165], 0.36, 0.47),
    "Satin_pewter_coating": ([0.225, 0.247, 0.264], 0.37, 0.63),
    "Turned_steel": ([0.52, 0.54, 0.55], 0.25, 0.91),
    "Zinc_plated_steel": ([0.66, 0.65, 0.60], 0.25, 0.91),
    "Valve_rubber": ([0.025, 0.028, 0.030], 0.78, 0),
}


def bind_finish(glb, finish):
    base, roughness, metallic = FINISHES[finish]
    orm, micro = metal_textures(finish, roughness, metallic)
    mr = glb.png(orm, finish + "_ORM")
    nt = glb.png(micro, finish + "_microfinish")
    return glb.push(
        "materials",
        {
            "name": finish,
            "doubleSided": True,
            "pbrMetallicRoughness": {
                "baseColorFactor": base + [1],
                "metallicFactor": 1,
                "roughnessFactor": 1,
                "metallicRoughnessTexture": mr,
            },
            "normalTexture": nt,
        },
    )
