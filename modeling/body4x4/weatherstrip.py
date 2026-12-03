"""A continuous, body-mounted shut-face trim, gripping foot and hollow EPDM bulb."""

import numpy as np

from modeling.wheel17.glb import tangent_frame
from .door_surfaces import offset
from .shell import skin_x
from .weatherstrip_materials import TILE_METRES, bind_weatherstrip_finishes


def _sweep(scene, parent, name, ring, side, section, material, *, bore=False):
    """Sweep a closed section in (inward offset, recess from outer skin), in mm."""
    section = np.asarray(section, dtype=float) / 1000
    positions = []
    for inward, depth in section:
        z, y = offset(ring, inward).T
        positions.append(np.stack((side * (skin_x(z, y) - depth), y, z), axis=1))
    grid = np.swapaxes(positions, 0, 1)

    # Arc-length UVs keep the grain in the extrusion direction even around corners.
    def arc(coords):
        wrapped = np.concatenate((coords, coords[:1]))
        return np.r_[0, np.cumsum(np.linalg.norm(np.diff(wrapped, axis=0), axis=1))]

    along = arc(grid[:, 0])
    u = along / along[-1] * round(along[-1] / TILE_METRES)
    v = arc(section) / TILE_METRES
    du = np.roll(grid, -1, axis=0) - np.roll(grid, 1, axis=0)
    dv = np.roll(grid, -1, axis=1) - np.roll(grid, 1, axis=1)
    normals = np.cross(dv, du)
    normals /= np.maximum(np.linalg.norm(normals, axis=2, keepdims=True), 1e-12)
    area = np.sum(
        section[:, 0] * np.roll(section[:, 1], -1)
        - section[:, 1] * np.roll(section[:, 0], -1)
    )
    orientation = side * np.sign(area) * (-1 if bore else 1)
    normals *= orientation

    # Duplicate the texture seam with matching positions and normals on both sides.
    def wrap(data):
        return np.pad(data, ((0, 1), (0, 1), (0, 0)), mode="wrap").reshape(-1, 3)

    xyz, normal = wrap(grid), wrap(normals)
    uv = np.stack(np.meshgrid(u, v, indexing="ij"), axis=-1).reshape(-1, 2)
    starts = np.arange(len(u) * len(v)).reshape(len(u), len(v))[:-1, :-1].ravel()
    tris = np.vstack(
        (
            np.column_stack((starts, starts + 1, starts + len(v) + 1)),
            np.column_stack((starts, starts + len(v) + 1, starts + len(v))),
        )
    )
    if orientation < 0:
        tris = tris[:, ::-1]
    glb = scene.glb
    attributes = {
        "POSITION": glb.acc(xyz, "VEC3"),
        "NORMAL": glb.acc(normal, "VEC3"),
        "TEXCOORD_0": glb.acc(uv, "VEC2"),
        "TANGENT": glb.acc(tangent_frame(xyz, uv, tris, normal), "VEC4"),
    }
    mesh = glb.push(
        "meshes",
        {
            "name": name,
            "primitives": [
                {
                    "attributes": attributes,
                    "indices": glb.acc(tris.ravel(), "SCALAR", True),
                    "material": scene.materials[material],
                }
            ],
        },
    )
    node = scene.group(name, parent)
    del glb.g["nodes"][node]["children"]
    glb.g["nodes"][node]["mesh"] = mesh


def add_weatherstrip(scene, parent, suffix, side, ring):
    bind_weatherstrip_finishes(scene)
    # Painted reveal covers the galvanised hem; the gripping foot clips over the
    # inboard leg of that hem. The bulb pushes against the back of the door edge.
    reveal = [
        (-4.4, -0.15),
        (-4.2, -1.9),
        (-3.5, -2.05),
        (2.9, -2.05),
        (3.65, -1.8),
        (9.9, 5.85),
        (10.1, 6.5),
        (9.55, 6.9),
        (2.7, -1.35),
    ]
    _sweep(scene, parent, "PaintedJambReveal_" + suffix, ring, side, reveal, "primer")
    foot = [
        (3.2, 14.6),
        (3.2, 12.3),
        (6.2, 12.3),
        (6.2, 8.8),
        (8.9, 6.7),
        (10.25, 6.65),
        (10.8, 7.4),
        (10.7, 14.8),
        (9.8, 16.3),
        (3.9, 16.25),
    ]
    _sweep(
        scene, parent, "WeatherstripCarrier_" + suffix, ring, side, foot, "epdm_carrier"
    )
    t = np.arange(32) * (2 * np.pi / 32)
    for label, a, b, bore in (("Bulb", 7.9, 5.5, False), ("Bore", 6.3, 3.9, True)):
        section = np.column_stack((15.0 + a * np.cos(t), 11.7 + b * np.sin(t)))
        _sweep(
            scene,
            parent,
            "Weatherstrip" + label + "_" + suffix,
            ring,
            side,
            section,
            "epdm_bulb",
            bore=bore,
        )
