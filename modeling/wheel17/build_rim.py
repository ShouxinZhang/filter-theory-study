"""Emit the steel wheel independently of the rubber tyre."""

import argparse
from pathlib import Path

import numpy as np

from .glb import GLB, tangent_frame
from .metal_materials import bind_finish
from .rim_geometry import wheel

OUTPUT_NAME = "Steel-wheel-17.glb"


def add_rim(glb):
    materials = {}
    root = glb.push("nodes", {"name": "17_inch_steel_wheel", "children": []})
    glb.g["scenes"][0]["nodes"].append(root)
    for name, finish, s in wheel():
        if finish not in materials:
            materials[finish] = bind_finish(glb, finish)
        material = materials[finish]
        v = np.array(s.xyz)
        uv = np.array(s.uv)
        idx = np.array(s.faces)
        p0, p1, p2 = v[idx[:, 0]], v[idx[:, 1]], v[idx[:, 2]]
        cross = np.cross(p1 - p0, p2 - p0)
        good = np.linalg.norm(cross, axis=1) > 1e-13
        idx = idx[good]
        cross = cross[good]
        normals = np.zeros_like(v)
        for k in range(3):
            np.add.at(normals, idx[:, k], cross)
        # Unify seam normals across deliberately duplicated cylindrical UV edges.
        _, inv = np.unique(np.round(v, 9), axis=0, return_inverse=True)
        sm = np.zeros((inv.max() + 1, 3))
        np.add.at(sm, inv, normals)
        normals = sm[inv]
        lengths = np.linalg.norm(normals, axis=1)
        normals[lengths < 1e-14] = [1, 0, 0]
        normals /= np.linalg.norm(normals, axis=1, keepdims=True)
        mesh = glb.push(
            "meshes",
            {
                "name": name,
                "primitives": [
                    {
                        "attributes": {
                            "POSITION": glb.acc(v, "VEC3"),
                            "NORMAL": glb.acc(normals, "VEC3"),
                            "TANGENT": glb.acc(
                                tangent_frame(v, uv, idx, normals), "VEC4"
                            ),
                            "TEXCOORD_0": glb.acc(uv, "VEC2"),
                        },
                        "indices": glb.acc(idx.ravel(), "SCALAR", True),
                        "material": material,
                    }
                ],
            },
        )
        j = glb.push("nodes", {"name": name, "mesh": mesh})
        glb.g["nodes"][root]["children"].append(j)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Destination directory")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    glb = GLB()
    add_rim(glb)
    glb.save(args.output / OUTPUT_NAME)
