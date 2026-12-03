"""Bind generated albedo, normal and roughness channels to the rubber regions."""

from .rubber_textures import DEFAULT_FONT, DEFAULT_SEED, rubber_textures


def bind_finishes(glb, seed=DEFAULT_SEED, font_path=DEFAULT_FONT, wear=1.0):
    indices = []
    for finish_name, channels in rubber_textures(seed, font_path, wear):
        textures = {
            channel: glb.png(bitmap, finish_name + "-" + channel)
            for channel, bitmap in channels.items()
        }
        indices.append(
            glb.push(
                "materials",
                {
                    "name": finish_name,
                    "pbrMetallicRoughness": {
                        "baseColorTexture": textures["basecolor"],
                        "metallicRoughnessTexture": textures["roughness"],
                        "roughnessFactor": 1,
                        "metallicFactor": 0,
                    },
                    "normalTexture": {**textures["normal"], "scale": 0.72},
                },
            )
        )
    return indices
