"""Independently audit the closed static boundary of one exported rubber tyre.

Use Python with numpy, scipy and libigl==2.6.3 (official wheel includes CGAL).
Torus topology is expected. GMP/CGAL intersections operate on actual exported
float32 positions promoted losslessly to double. No weld tolerance is allowed.
"""

import argparse
import json
import struct
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path

import igl
import numpy as np
from igl.copyleft import cgal
from scipy.spatial.transform import Rotation


def read_glb(path):
    data = path.read_bytes()
    if struct.unpack_from("<4sII", data) != (b"glTF", 2, len(data)):
        raise ValueError("Invalid GLB header")
    size, kind = struct.unpack_from("<II", data, 12)
    if kind != 0x4E4F534A:
        raise ValueError("Missing GLB JSON chunk")
    doc = json.loads(data[20 : 20 + size])
    length, kind = struct.unpack_from("<II", data, 20 + size)
    if kind != 0x004E4942 or 28 + size + length != len(data):
        raise ValueError("Invalid GLB BIN chunk")
    binary = memoryview(data)[28 + size :]
    return doc, binary, sha256(data).hexdigest()


def read_accessor(doc, binary, index):
    a = doc["accessors"][index]
    view = doc["bufferViews"][a["bufferView"]]
    if view["buffer"] != 0 or "sparse" in a:
        raise ValueError("Expected dense, embedded accessors")
    dtype = np.dtype(
        {5121: "u1", 5123: "<u2", 5125: "<u4", 5126: "<f4"}[a["componentType"]]
    )
    dim = {"SCALAR": 1, "VEC3": 3}[a["type"]]
    return np.ndarray(
        (a["count"], dim),
        dtype=dtype,
        buffer=binary,
        offset=view.get("byteOffset", 0) + a.get("byteOffset", 0),
        strides=(view.get("byteStride", dim * dtype.itemsize), dtype.itemsize),
    )


def local_frame(node):
    if "matrix" in node:
        return np.array(node["matrix"]).reshape(4, 4).T
    m = np.eye(4)
    m[:3, :3] = Rotation.from_quat(
        node.get("rotation", [0, 0, 0, 1])
    ).as_matrix() @ np.diag(node.get("scale", [1, 1, 1]))
    m[:3, 3] = node.get("translation", [0, 0, 0])
    return m


def read_triangles(doc, binary):
    positions, faces, batches = [], [], []
    offset = 0

    def visit(j, parent):
        nonlocal offset
        node = doc["nodes"][j]
        frame = parent @ local_frame(node)
        if "mesh" in node:
            if "skin" in node:
                raise ValueError("Expected a static tyre")
            for p in doc["meshes"][node["mesh"]]["primitives"]:
                if p.get("mode", 4) != 4 or p.get("targets"):
                    raise ValueError("Expected static triangles")
                v = read_accessor(doc, binary, p["attributes"]["POSITION"]).astype(
                    np.float64
                )
                i = (
                    read_accessor(doc, binary, p["indices"]).astype(np.int64)
                    if "indices" in p
                    else np.arange(len(v))
                ).reshape(-1, 3)
                if not np.isfinite(v).all() or i.min() < 0 or i.max() >= len(v):
                    raise ValueError("Non-finite position or invalid face")
                positions.append(v @ frame[:3, :3].T + frame[:3, 3])
                faces.append(i + offset)
                offset += len(v)
                batches.append(
                    {
                        "material": doc["materials"][p["material"]]["name"],
                        "triangles": len(i),
                    }
                )
        for child in node.get("children", []):
            visit(child, frame)

    for j in doc["scenes"][doc.get("scene", 0)]["nodes"]:
        visit(j, np.eye(4))
    return np.vstack(positions), np.vstack(faces), batches


def intersection_pairs(v, f):
    *_, pairs, _, _ = cgal.remesh_self_intersections(
        np.ascontiguousarray(v, dtype=np.float64),
        np.ascontiguousarray(f, dtype=np.int64),
        detect_only=True,
        first_only=False,
    )
    return np.sort(pairs, axis=1)


def verify_detector():
    # Containment in the same plane with no shared vertex, a noncoplanar
    # crossing, and legitimate contact along a common edge.
    pts = np.array(
        [
            [0, 0, 0],
            [2, 0, 0],
            [0, 2, 0],
            [0.2, 0.2, 0],
            [0.4, 0.2, 0],
            [0.2, 0.4, 0],
            [0.25, 0.25, -1],
            [0.25, 0.25, 1],
            [1.25, 0.25, 1],
            [1, -1, 0],
        ]
    )
    for f, expected in [
        ([[0, 1, 2], [3, 4, 5]], 1),
        ([[0, 1, 2], [6, 7, 8]], 1),
        ([[0, 1, 2], [1, 0, 9]], 0),
        ([[0, 1, 2], [0, 1, 3]], 1),
    ]:
        if len(intersection_pairs(pts, np.array(f))) != expected:
            raise RuntimeError("CGAL self-intersection fixture failed")


def audit(path):
    doc, binary, digest = read_glb(path)
    raw, faces, materials = read_triangles(doc, binary)
    # np.unique on the original coordinates handles normal/UV and material
    # seams, whilst never bridging any two positions separated by a gap.
    v, inv = np.unique(raw[faces.ravel()], axis=0, return_inverse=True)
    f = np.ascontiguousarray(inv.reshape(-1, 3), dtype=np.int64)
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    normal = np.cross(b - a, c - a)
    degenerate = ~np.any(normal != 0, axis=1)
    ordered = np.sort(f, axis=1)
    duplicate_count = len(f) - len(np.unique(ordered, axis=0))
    directed = np.concatenate((f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]))
    undirected, groups, counts = np.unique(
        np.sort(directed, axis=1), axis=0, return_inverse=True, return_counts=True
    )
    orientations = np.bincount(
        groups, weights=np.where(directed[:, 0] < directed[:, 1], 1.0, -1.0)
    )
    # All edges must have two incidents, with opposite winding. With degree
    # two everywhere, each connected vertex link is exactly one simple cycle.
    bad_links = np.flatnonzero(~igl.is_vertex_manifold(f))
    components, _ = igl.facet_components(f)
    clean_ids = np.flatnonzero(~degenerate)
    intersections = clean_ids[intersection_pairs(v, f[clean_ids])]
    volume = np.einsum("ij,ij->", a, np.cross(b, c)) / 6.0
    stats = dict(
        vertices=len(v),
        triangles=len(f),
        edges=len(undirected),
        boundary_edges=int((counts == 1).sum()),
        overfull_edges=int((counts > 2).sum()),
        orientation_conflicts=int(((counts == 2) & (orientations != 0)).sum()),
        disconnected_vertex_links=len(bad_links),
        components=components,
        euler=len(v) - len(undirected) + len(f),
        zero_area_triangles=int(degenerate.sum()),
        duplicate_faces=duplicate_count,
        volume_m3=volume,
        self_intersection_pairs=len(intersections),
    )
    accepted = (
        stats["components"] == 1
        and stats["euler"] == 0
        and stats["volume_m3"] > 0
        and all(
            stats[k] == 0
            for k in (
                "boundary_edges",
                "overfull_edges",
                "orientation_conflicts",
                "disconnected_vertex_links",
                "zero_area_triangles",
                "duplicate_faces",
                "self_intersection_pairs",
            )
        )
    )
    return dict(
        file=path.name,
        sha256=digest,
        libigl=version("libigl"),
        exported_vertices=len(raw),
        merge="exact positional equality",
        materials=materials,
        topology=stats,
        intersections_examples=intersections[:8].tolist(),
        bounds_m=[v.min(0).tolist(), v.max(0).tolist()],
        passed=bool(accepted),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("glb", type=Path)
    args = p.parse_args()
    verify_detector()
    result = audit(args.glb)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["passed"] else 1)
