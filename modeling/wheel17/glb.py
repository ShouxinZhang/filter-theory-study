"""Binary glTF writer for indexed triangle meshes and embedded PNG maps."""

import io
import json
import os
import struct
from pathlib import Path
from uuid import uuid4

import numpy as np
from PIL import Image


def atomic_write(path, data):
    # Stage in the destination directory to keep replacement on one filesystem.
    path = Path(path)
    staged = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        with staged.open("xb") as temporary:
            temporary.write(data)
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)


def tangent_frame(v, uv, idx, normals):
    tang = np.zeros_like(v)
    bitan = np.zeros_like(v)
    tri = uv[idx]
    du = tri[:, 1] - tri[:, 0]
    dv = tri[:, 2] - tri[:, 0]
    det = du[:, 0] * dv[:, 1] - du[:, 1] * dv[:, 0]
    ok = abs(det) > 1e-12
    e1 = v[idx[ok, 1]] - v[idx[ok, 0]]
    e2 = v[idx[ok, 2]] - v[idx[ok, 0]]
    tan = (e1 * dv[ok, 1, None] - e2 * du[ok, 1, None]) / det[ok, None]
    bi = (e2 * du[ok, 0, None] - e1 * dv[ok, 0, None]) / det[ok, None]
    for k in range(3):
        np.add.at(tang, idx[ok, k], tan)
        np.add.at(bitan, idx[ok, k], bi)
    tang -= normals * np.sum(normals * tang, axis=1)[:, None]
    bad = np.linalg.norm(tang, axis=1) < 1e-10
    tang[bad] = np.cross(normals[bad], np.eye(3)[np.argmin(abs(normals[bad]), axis=1)])
    tang /= np.linalg.norm(tang, axis=1, keepdims=True)
    sign = np.where(np.sum(np.cross(normals, tang) * bitan, axis=1) < 0, -1, 1)
    return np.column_stack([tang, sign])


class GLB:
    def __init__(self):
        self.g = {
            "asset": {"version": "2.0"},
            "scene": 0,
            "scenes": [{"nodes": []}],
            **{
                k: []
                for k in [
                    "nodes",
                    "meshes",
                    "materials",
                    "accessors",
                    "bufferViews",
                    "images",
                    "textures",
                    "buffers",
                ]
            },
        }
        self.b = bytearray()

    def push(self, k, obj):
        self.g[k].append(obj)
        return len(self.g[k]) - 1

    def view(self, b, target=None):
        self.b.extend(bytes(-len(self.b) % 4))
        i = self.push(
            "bufferViews",
            {
                "buffer": 0,
                "byteOffset": len(self.b),
                "byteLength": len(b),
                **({"target": target} if target else {}),
            },
        )
        self.b += b
        return i

    def acc(self, x, kind, ind=False):
        x = np.ascontiguousarray(x, dtype="<u4" if ind else "<f4")
        item = {
            "bufferView": self.view(x.tobytes(), 34963 if ind else 34962),
            "type": kind,
            "count": len(x),
            "componentType": 5125 if ind else 5126,
        }
        if kind == "VEC3":
            item.update(min=x.min(0).tolist(), max=x.max(0).tolist())
        return self.push("accessors", item)

    def png(self, im, name):
        f = io.BytesIO()
        Image.fromarray(im).save(f, format="PNG")
        j = self.push(
            "images",
            {
                "name": name,
                "bufferView": self.view(f.getvalue()),
                "mimeType": "image/png",
            },
        )
        return {"index": self.push("textures", {"source": j})}

    def save(self, file):
        self.g["buffers"] = [{"byteLength": len(self.b)}]
        j = json.dumps(self.g, separators=(",", ":")).encode()
        j += b" " * (-len(j) % 4)
        self.b += bytes(-len(self.b) % 4)
        atomic_write(
            file,
            struct.pack("<4sII", b"glTF", 2, 28 + len(j) + len(self.b))
            + struct.pack("<I4s", len(j), b"JSON")
            + j
            + struct.pack("<I4s", len(self.b), b"BIN\x00")
            + self.b,
        )
