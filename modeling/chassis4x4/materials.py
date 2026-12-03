"""Bind coatings, castings and machined finishes to their procedural maps."""

from .textures import finish_maps

# Linear base color, metallic fraction, perceptual roughness, relief and brushed fraction.
FINISHES = {
    "primer": ("Body_e_coat_slate", (0.135, 0.235, 0.265), 0.43, 0.41, 0.09, 0.14),
    "flange": ("Galvannealed_flange", (0.41, 0.48, 0.48), 0.68, 0.34, 0.15, 0.46),
    "paint": ("Graphite_e_coat", (0.103, 0.136, 0.146), 0.46, 0.41, 0.13, 0.05),
    "cast": ("Cast_iron", (0.108, 0.111, 0.099), 0.67, 0.64, 0.48, 0.03),
    "steel": ("Machined_steel", (0.42, 0.46, 0.49), 0.86, 0.31, 0.17, 0.9),
    "rubber": ("Elastomer", (0.032, 0.037, 0.040), 0.02, 0.77, 0.22, 0.03),
    "zinc": ("Zinc_passivate", (0.58, 0.55, 0.45), 0.79, 0.35, 0.19, 0.53),
    "spring": ("Spring_powder_coat", (0.125, 0.17, 0.167), 0.39, 0.35, 0.16, 0.15),
    "damper": ("Ochre_damper_enamel", (0.64, 0.26, 0.044), 0.42, 0.35, 0.12, 0.13),
    "brake": ("Turned_brake_iron", (0.37, 0.36, 0.34), 0.85, 0.36, 0.20, 0.95),
}


def bind(glb, key):
    name, color, metal, rough, grain, brushed = FINISHES[key]
    normals, orm = finish_maps(sum(name.encode("ascii")), rough, grain, brushed)
    return glb.push(
        "materials",
        {
            "name": name,
            "normalTexture": glb.png(normals, name + "_normal"),
            "pbrMetallicRoughness": {
                "baseColorFactor": [*color, 1],
                "metallicFactor": metal,
                "roughnessFactor": 1,
                "metallicRoughnessTexture": glb.png(orm, name + "_ORM"),
            },
        },
    )
