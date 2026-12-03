"""Elevation contour operations and closed sheet/trim meshes for vehicle doors."""

import numpy as np


def clip(contour, axis, limit, sign):
    """Clip a closed elevation contour against one horizontal or vertical line."""
    result = []
    for a, b in zip(contour, np.roll(contour, -1, axis=0)):
        av, bv = sign * (a[axis] - limit), sign * (b[axis] - limit)
        if av >= 0:
            result.append(a)
        if av * bv < 0:
            result.append(a + (b - a) * av / (av - bv))
    return np.array(result)


def offset(contour, margin):
    """Parallel contour with a bounded mitre, inside a CCW rounded stamping."""
    edge = np.roll(contour, -1, axis=0) - contour
    edge /= np.linalg.norm(edge, axis=1)[:, None]
    normal = np.column_stack((-edge[:, 1], edge[:, 0]))
    prev = np.roll(normal, 1, axis=0)
    return (
        contour + margin * (normal + prev) / (1 + (normal * prev).sum(axis=1))[:, None]
    )


def panel(
    scene, name, parent, contour, side, surface, thickness, finish, origin=(0, 0, 0)
):
    """Form two crowned skins on horizontal stations and close their perimeter."""
    levels = np.unique(np.round(contour[:, 1], 10))
    levels = np.unique(
        np.concatenate(
            [
                np.linspace(a, b, 2 + int((b - a) / 0.019))
                for a, b in zip(levels, levels[1:])
            ]
        )
    )
    vertices = []
    columns = 21
    for y in levels:
        # Intersect slightly inside the polygon to handle a single-vertex extremum.
        yy = np.clip(y, levels[0] + 1e-8, levels[-1] - 1e-8)
        following = np.roll(contour, -1, axis=0)
        crosses = (contour[:, 1] > yy) != (following[:, 1] > yy)
        a, b = contour[crosses], following[crosses]
        intercepts = a[:, 0] + (yy - a[:, 1]) * (b[:, 0] - a[:, 0]) / (
            b[:, 1] - a[:, 1]
        )
        z = np.linspace(intercepts.min(), intercepts.max(), columns)
        xs = np.broadcast_to(surface(z, y), z.shape)
        vertices.extend(np.column_stack((side * xs, np.full_like(z, y), z)))
    front = np.array(vertices)
    vertices = np.vstack((front, front - [side * thickness, 0, 0])) - origin
    n = len(front)
    faces = []
    for row in range(len(levels) - 1):
        for col in range(columns - 1):
            a = row * columns + col
            quad = (a, a + columns, a + columns + 1, a + 1)
            faces += [quad, tuple(i + n for i in reversed(quad))]
    boundary = [
        *range(0, n, columns),
        *range(n - columns + 1, n),
        *range(n - columns - 1, 0, -columns),
        *range(columns - 2, 0, -1),
    ]
    edges = [(b, a, a + n, b + n) for a, b in zip(boundary, np.roll(boundary, -1))]
    if finish == "side_glass":
        edge_faces = edges if side > 0 else [f[::-1] for f in edges]
        scene.mesh("GroundEdge_" + name, parent, vertices, edge_faces, "glass_edge")
    else:
        faces.extend(edges)
    if side < 0:
        faces = [f[::-1] for f in faces]
    return scene.mesh(name, parent, vertices, faces, finish)


def rim(
    scene, name, parent, outside, inside, side, surface, depth, finish, back_edge=None
):
    """Closed stamping along a window surround, with both exposed reveals."""
    loops = []
    back_edge = outside if back_edge is None else back_edge
    for line, dx in ((outside, 0), (inside, 0), (inside, -depth), (back_edge, -depth)):
        z, y = line.T
        loops.append(np.column_stack((side * (surface(z, y) + dx), y, z)))
    n = len(outside)
    faces = []
    bottom = outside[:, 1].min()
    for layer in range(4):
        a, b = layer * n, ((layer + 1) % 4) * n
        for i in range(n):
            j = (i + 1) % n
            if max(outside[i, 1], outside[j, 1]) < bottom + 1e-6:
                # Only three sides have a frame. Cap the feet at the belt.
                if layer == 0:
                    faces.extend(
                        (
                            (i, n + i, 2 * n + i, 3 * n + i),
                            (3 * n + j, 2 * n + j, n + j, j),
                        )
                    )
                continue
            faces.append((a + i, b + i, b + j, a + j))
    if side < 0:
        faces = [face[::-1] for face in faces]
    return scene.mesh(name, parent, np.vstack(loops), faces, finish)
