"""Watertight sheet-metal stampings, built from paired surface grids."""

from math import cos, pi
import numpy as np


def blend(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def emboss(distance, half_width):
    """Cosine shoulders meet the surrounding sheet with a horizontal tangent."""
    return (
        (1.0 + cos(pi * distance / half_width)) * 0.5
        if abs(distance) < half_width
        else 0.0
    )


def grid_shell(scene, name, parent, u_values, v_values, point, finish):
    """Join the inner and outer skins and turn the exposed perimeter edges."""
    nu, nv = len(u_values), len(v_values)
    count = nu * nv
    vertices = [
        point(u, v, skin) for skin in (0, 1) for v in v_values for u in u_values
    ]
    faces = []
    for row in range(nv - 1):
        for col in range(nu - 1):
            i = row * nu + col
            corners = (i, i + 1, i + nu + 1, i + nu)
            faces.append(corners)
            faces.append(tuple(k + count for k in reversed(corners)))
    boundary = [
        *range(nu),
        *range(2 * nu - 1, count, nu),
        *range(count - 2, count - nu - 1, -1),
        *range(count - 2 * nu, 0, -nu),
    ]
    for i, j in zip(boundary, boundary[1:] + boundary[:1]):
        faces.append((j, i, i + count, j + count))
    # Mirroring left/right or reversing stations must preserve outward orientation.
    p = np.asarray(vertices)
    f = np.asarray(faces)
    volume6 = 0.0
    for a, b in ((1, 2), (2, 3)):
        volume6 += np.einsum("ij,ij->", p[f[:, 0]], np.cross(p[f[:, a]], p[f[:, b]]))
    if volume6 < 0:
        faces = [tuple(reversed(face)) for face in faces]
    return scene.mesh(name, parent, vertices, faces, finish)
