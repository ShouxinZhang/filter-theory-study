"""Build a tyre GLB with its continuous index topology and rubber materials."""

import argparse
from pathlib import Path

import numpy as np

from .glb import GLB, tangent_frame
from .rubber_materials import DEFAULT_FONT, DEFAULT_SEED, bind_finishes
from .tyre_geometry import build_surface

OUTPUT_NAME = "AT-265-70R17-continuous.glb"


def smooth_normals(vertex, faces):
    """Weight by corner angle so irregular delta triangles do not dominate bevels."""
    tri = vertex[faces]
    flat = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    length = np.linalg.norm(flat, axis=1)
    if np.any(length < 1e-15):
        raise ValueError("Degenerate surface triangle")
    flat /= length[:, None]
    normals = np.zeros_like(vertex)
    for i in range(3):
        ab = tri[:, (i + 1) % 3] - tri[:, i]
        ac = tri[:, (i + 2) % 3] - tri[:, i]
        angle = np.arctan2(length, np.sum(ab * ac, axis=1))
        np.add.at(normals, faces[:, i], flat * angle[:, None])
    length = np.linalg.norm(normals, axis=1)
    if np.any(length < 1e-12):
        raise ValueError("Missing vertex normal")
    return normals / length[:, None]


def add_tyre(file, seed, font, wear):
    points, triangles, finishes, corner_uv = build_surface()
    points = np.asarray(points, dtype=float)
    triangles = np.asarray(triangles, dtype=np.int64)
    corner_uv = np.asarray(corner_uv, dtype=np.float32)
    finishes = np.asarray(finishes)
    normals = smooth_normals(points, triangles)
    materials = bind_finishes(file, seed, font, wear)
    primitives = []
    for slot, material in enumerate(materials):
        selected = finishes == slot
        # Only split an original corner when its two UV values actually differ.
        # Store its source index for inspection across material and texture seams.
        corners = np.column_stack(
            [triangles[selected].ravel(), corner_uv[selected].reshape(-1, 2)]
        )
        unique, indices = np.unique(corners, axis=0, return_inverse=True)
        source = unique[:, 0].astype(np.int64)
        uv = unique[:, 1:]
        indices = indices.reshape(-1, 3)
        tangent = tangent_frame(points[source], uv, indices, normals[source])
        primitives.append(
            {
                "material": material,
                "indices": file.acc(indices.ravel(), "SCALAR", True),
                "attributes": {
                    "POSITION": file.acc(points[source], "VEC3"),
                    "NORMAL": file.acc(normals[source], "VEC3"),
                    "TEXCOORD_0": file.acc(uv, "VEC2"),
                    "TANGENT": file.acc(tangent, "VEC4"),
                    "_TOPOLOGY_ID": file.acc(source, "SCALAR"),
                },
            }
        )
    mesh = file.push(
        "meshes", {"name": "Continuous_rubber_shell", "primitives": primitives}
    )
    node = file.push("nodes", {"name": "AT_265_70R17_Continuous", "mesh": mesh})
    file.g["scenes"][0]["nodes"].append(node)


def parse_tyre_options(description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("output", type=Path, help="Destination directory")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--font", type=Path, default=DEFAULT_FONT)
    parser.add_argument(
        "--wear",
        type=float,
        default=1.0,
        help="Non-negative multiplier for surface scuffs",
    )
    return parser.parse_args()


if __name__ == "__main__":
    options = parse_tyre_options(__doc__)
    glb = GLB()
    add_tyre(glb, options.seed, options.font, options.wear)
    options.output.mkdir(parents=True, exist_ok=True)
    glb.save(options.output / OUTPUT_NAME)
