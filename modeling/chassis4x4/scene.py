"""Meter-scale rigid part hierarchy and UV-mapped indexed mechanical surfaces."""

import numpy as np
from modeling.wheel17.glb import GLB, tangent_frame
from .materials import bind


class Scene:
    def __init__(self):
        self.glb = GLB()
        self.materials = {}

    def group(self, name, parent, translation=None):
        data = {"name": name, "children": []}
        if translation is not None:
            data["translation"] = list(translation)
        index = self.glb.push("nodes", data)
        roots = self.glb.g["scenes"][0]["nodes"]
        (roots if parent is None else self.glb.g["nodes"][parent]["children"]).append(
            index
        )
        return index

    def mesh(self, name, parent, vertices, faces, finish):
        points = np.asarray(vertices, dtype=float)
        # Convex polygon fans allow caps and bevels to keep a compact authoring layout.
        triangles = np.array(
            [(f[0], f[i], f[i + 1]) for f in faces for i in range(1, len(f) - 1)]
        )
        tri = points[triangles]
        flat = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        length = np.linalg.norm(flat, axis=1)
        keep = length > 1e-13
        if not keep.any():
            raise ValueError(f"{name}: empty or degenerate mesh")
        triangles = triangles[keep]
        flat = flat[keep] / length[keep, None]
        # Smooth curved surfaces without rounding off a machined crease or cylinder cap.
        neighbours = [[] for _ in points]
        for normal, face in zip(flat, triangles):
            for v in face:
                neighbours[v].append(normal)
        neighbours = [np.asarray(normals) for normals in neighbours]
        frame_normals = []
        for normal, face in zip(flat, triangles):
            for v in face:
                adjacent = neighbours[v]
                averaged = adjacent[adjacent @ normal > 0.78].sum(axis=0)
                frame_normals.append(averaged / np.linalg.norm(averaged))
        vertex = points[triangles].reshape(-1, 3)
        axes = np.argmax(np.abs(flat), axis=1)
        uv = np.empty((len(triangles), 3, 2))
        for axis, plane in enumerate(((2, 1), (0, 2), (0, 1))):
            chosen = axes == axis
            uv[chosen] = points[triangles[chosen]][:, :, plane] / 0.19
        packed = np.column_stack(
            (vertex, np.round(frame_normals, 8), uv.reshape(-1, 2))
        )
        unique, indices = np.unique(packed, axis=0, return_inverse=True)
        xyz, normals, coords = unique[:, :3], unique[:, 3:6], unique[:, 6:8]
        indices = indices.reshape(-1, 3)
        g = self.glb
        if finish not in self.materials:
            self.materials[finish] = bind(g, finish)
        attributes = {
            "POSITION": g.acc(xyz, "VEC3"),
            "NORMAL": g.acc(normals, "VEC3"),
            "TEXCOORD_0": g.acc(coords, "VEC2"),
            "TANGENT": g.acc(tangent_frame(xyz, coords, indices, normals), "VEC4"),
        }
        primitive = {
            "attributes": attributes,
            "indices": g.acc(indices.ravel(), "SCALAR", True),
            "material": self.materials[finish],
        }
        mesh = g.push("meshes", {"name": name, "primitives": [primitive]})
        node = self.group(name, parent)
        del g.g["nodes"][node]["children"]
        g.g["nodes"][node]["mesh"] = mesh
        return node

    def box(self, name, parent, center, size, finish):
        points = (
            np.array(
                [
                    (-1, -1, -1),
                    (1, -1, -1),
                    (1, 1, -1),
                    (-1, 1, -1),
                    (-1, -1, 1),
                    (1, -1, 1),
                    (1, 1, 1),
                    (-1, 1, 1),
                ]
            )
            * np.array(size)
            / 2
            + center
        )
        faces = [
            (0, 3, 2, 1),
            (4, 5, 6, 7),
            (0, 1, 5, 4),
            (3, 7, 6, 2),
            (0, 4, 7, 3),
            (1, 2, 6, 5),
        ]
        return self.mesh(name, parent, points, faces, finish)

    def rod(self, name, parent, start, end, radius, finish, sides=16):
        a, b = np.asarray(start, dtype=float), np.asarray(end, dtype=float)
        axis = b - a
        axis /= np.linalg.norm(axis)
        u = np.cross(axis, np.eye(3)[np.argmin(abs(axis))])
        u /= np.linalg.norm(u)
        angles = np.arange(sides) * 2 * np.pi / sides
        offsets = radius * (
            np.cos(angles)[:, None] * u + np.sin(angles)[:, None] * np.cross(axis, u)
        )
        faces = [
            (i, (i + 1) % sides, (i + 1) % sides + sides, i + sides)
            for i in range(sides)
        ]
        faces.extend((tuple(reversed(range(sides))), tuple(range(sides, 2 * sides))))
        return self.mesh(
            name, parent, np.vstack((a + offsets, b + offsets)), faces, finish
        )
