import bpy, sys, math, random, numpy as np
from pathlib import Path
from mathutils import Vector
from math import pi, cos, sin, sqrt, tau

out = Path(sys.argv[-1]).resolve()
for folder in ("models", "renders"):
    (out / folder).mkdir(parents=True, exist_ok=True)


def objmesh(name, points, faces):
    m = bpy.data.meshes.new(name)
    m.from_pydata(points, [], faces)
    m.update()
    o = bpy.data.objects.new(name, m)
    bpy.context.scene.collection.objects.link(o)
    return o


def mat(name, color, metal=0, rough=0.1):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    m.diffuse_color = (*color, 1)
    bs = m.node_tree.nodes["Principled BSDF"]
    for k, v in [
        ("Base Color", (*color, 1)),
        ("Roughness", rough),
        ("Metallic", metal),
    ]:
        bs.inputs[k].default_value = v
    return m, bs


def glass(name, col, ior):
    m, bs = mat(name, col, rough=0.015)
    bs.inputs["Transmission Weight"].default_value = 1
    bs.inputs["IOR"].default_value = ior
    return m


def gem(name, kind, material):
    # Four crown levels and a divided pavilion; every facet has its own normal.
    n = 10 if kind == "oval" else 8
    pts = []
    faces = []

    def outline(t):
        a = t * tau / n
        if kind == "oct":
            outline = [
                (1, 0.51),
                (0.51, 1),
                (-0.51, 1),
                (-1, 0.51),
                (-1, -0.51),
                (-0.51, -1),
                (0.51, -1),
                (1, -0.51),
            ]
            k = math.floor(t)
            f = t - k
            a, b = outline[k % n], outline[(k + 1) % n]
            return (a[0] * (1 - f) + b[0] * f, a[1] * (1 - f) + b[1] * f)
        return (cos(a), sin(a) * (0.80 if kind == "oval" else 1))

    def ring(steps, phase, r, z):
        ids = []
        for k in range(steps):
            x, y = outline(k * n / steps + phase)
            ids.append(len(pts))
            pts.append((x * r, y * r, z))
        return ids

    T = ring(n, 0, 0.56, 0.34)
    S = ring(n, 0.5, 0.80, 0.225)
    G = ring(n * 2, 0, 1, 0.017)
    L = ring(n * 2, 0, 0.998, -0.018)
    P = ring(n, 0.5, 0.72, -0.255)
    cu = len(pts)
    pts.append((0.014, -0.008, -0.86))
    faces.append(T)
    for i in range(n):
        j = (i + 1) % n
        h = (i - 1) % n
        a = 2 * i
        b = a + 1
        c = (a + 2) % (2 * n)
        faces += [
            (T[i], S[i], T[j]),
            (T[i], S[h], G[a], S[i]),
            (S[i], G[a], G[b]),
            (S[i], G[b], G[c]),
            (G[a], L[a], L[b], G[b]),
            (G[b], L[b], L[c], G[c]),
            (L[a], P[i], cu, P[h]),
            (L[a], L[b], P[i]),
            (L[b], L[c], P[i]),
        ]
    o = objmesh(name, pts, faces)
    import bmesh

    bm = bmesh.new()
    bm.from_mesh(o.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(o.data)
    bm.free()
    # Store the convex facet planes in glTF local axes for the optional gallery optic.
    hull = bmesh.new()
    for v in o.data.vertices:
        hull.verts.new(v.co)
    bmesh.ops.convex_hull(hull, input=list(hull.verts))
    hull.normal_update()
    planes = set()
    for face in hull.faces:
        x, y, z = face.normal
        distance = face.normal.dot(face.verts[0].co)
        planes.add(tuple(round(t, 5) for t in (x, z, -y, distance)))
    hull.free()
    material["cutPlanes"] = [component for plane in sorted(planes) for component in plane]
    o.data.materials.append(material)
    return o


def silver_mat():
    m, bs = mat("Polished silver | micro roughness", (0.90, 0.94, 0.985), 1, 0.16)
    sz = 256
    rng = np.random.default_rng(148)
    y, x = np.mgrid[:sz, :sz]
    tex = np.clip(
        0.145
        + 0.011 * np.sin(tau * (y + 0.4 * np.sin(tau * x / sz)) / 8)
        + 0.008 * rng.normal(size=(sz, sz)),
        0.10,
        0.19,
    ).astype("f")
    image = bpy.data.images.new("Silver polish roughness", width=sz, height=sz)
    image.colorspace_settings.name = "Non-Color"
    rgba = np.ones((sz, sz, 4), np.float32)
    rgba[:, :, :3] = tex[:, :, None]
    image.pixels.foreach_set(rgba.ravel())
    image.pack()
    nt = m.node_tree
    im = nt.nodes.new("ShaderNodeTexImage")
    im.image = image
    nt.links.new(im.outputs["Color"], bs.inputs["Roughness"])
    return m


def place_mesh(name, mesh, pos, normal, scale):
    o = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(o)
    o.location = pos
    o.rotation_euler = normal.to_track_quat("Z", "Y").to_euler()
    o.scale = scale
    return o


def bead():
    silver = silver_mat()
    R = 1.0
    phi0 = 0.263
    N = 112
    B = 55
    pts = []
    faces = []
    profile = [
        (cos(phi0 + (pi - 2 * phi0) * i / B), sin(phi0 + (pi - 2 * phi0) * i / B))
        for i in range(B + 1)
    ]
    # Recessed threading hole, polished rolled edges on both ends.
    profile += [
        (-0.976, 0.253),
        (-0.974, 0.235),
        (-0.950, 0.212),
        (-0.915, 0.208),
        (0.915, 0.208),
        (0.950, 0.212),
        (0.974, 0.235),
        (0.976, 0.253),
    ]
    for x, r in profile:
        pts.extend((x, r * cos(tau * i / N), r * sin(tau * i / N)) for i in range(N))
    for j in range(len(profile)):
        h = (j + 1) % len(profile)
        for i in range(N):
            k = (i + 1) % N
            faces.append((j * N + i, h * N + i, h * N + k, j * N + k))
    o = objmesh("Pierced silver bead", pts, faces)
    o.data.materials.append(silver)
    import bmesh

    bm = bmesh.new()
    bm.from_mesh(o.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(o.data)
    bm.free()
    for p in o.data.polygons:
        p.use_smooth = True
    uv = o.data.uv_layers.new(name="PolishUV")
    for poly in o.data.polygons:
        for li in poly.loop_indices:
            vi = o.data.loops[li].vertex_index
            row, k = divmod(vi, N)
            uv.data[li].uv = (
                ((k if k or poly.index % N != N - 1 else N) / N),
                row / len(profile),
            )
    bpy.ops.mesh.primitive_uv_sphere_add(segments=10, ring_count=6)
    pr = bpy.context.object
    pr.data.materials.append(silver)
    for p in pr.data.polygons:
        p.use_smooth = True
    prmesh = pr.data
    bpy.data.objects.remove(pr, do_unlink=True)
    blues = [
        (0.025, 0.25, 0.85),
        (0.009, 0.12, 0.75),
        (0.12, 0.53, 0.99),
        (0.018, 0.32, 0.94),
    ]
    ms = []
    for i, col in enumerate(blues):
        g = gem(
            "Blue rose cut " + str(i), "round", glass("Cornflower " + str(i), col, 1.72)
        )
        ms.append(g.data)
        bpy.data.objects.remove(g, do_unlink=True)
    rng = random.Random(29)
    for j in range(9):
        phi = 0.431 + (pi - 0.862) * j / 8
        sz = 0.139 if j % 3 != 1 else 0.122
        count = round(tau * sin(phi) / (0.294 if j % 3 != 1 else 0.254))
        for k in range(count):
            a = tau * (k + 0.5 * (j % 2) + 0.11 * sin(j)) / count
            n = Vector((cos(phi), sin(phi) * cos(a), sin(phi) * sin(a)))
            r = sz * 1.13 * (0.95 + rng.random() * 0.09)
            index = rng.randrange(4)
            raised = (j + 2 * k) % 4 == 0
            place_mesh(
                "Pave stone %02d.%02d" % (j, k),
                ms[index],
                n * 1.017,
                -n if raised else n,
                (r, r, r * (1.02 if raised else 0.89)),
            )
            u = Vector((-sin(phi), cos(phi) * cos(a), cos(phi) * sin(a)))
            v = n.cross(u)
            for p in range(3):
                b = tau * p / 3 + 0.3 + 0.65 * (j % 2)
                q = (n + u * (cos(b) * r * 1.01) + v * (sin(b) * r * 1.01)).normalized()
                place_mesh(
                    "Bright bead prong", prmesh, q * 1.013, q, (0.020, 0.020, 0.029)
                )
    return


def studio(slug):
    s = bpy.context.scene
    s.render.engine = "CYCLES"
    s.cycles.samples = 120
    s.cycles.use_denoising = True
    s.cycles.max_bounces = 26
    s.cycles.transmission_bounces = 23
    s.cycles.glossy_bounces = 20
    try:
        pref = bpy.context.preferences.addons["cycles"].preferences
        pref.compute_device_type = "OPTIX"
        pref.refresh_devices()
        if any(x.type == "OPTIX" for x in pref.devices):
            for x in pref.devices:
                x.use = x.type == "OPTIX"
            s.cycles.device = "GPU"
    except Exception:
        pass
    world = bpy.data.worlds.new("Strip lights and dark flags")
    s.world = world
    world.use_nodes = True
    nt = world.node_tree
    w, h = 768, 384
    y, x = np.mgrid[:h, :w]
    U = x / w
    V = y / h
    env = np.full((h, w), 0.085, np.float32)
    for left, right, bottom, top, power in [
        (0.02, 0.18, 0.28, 0.67, 3),
        (0.20, 0.29, 0.26, 0.66, 0.035),
        (0.33, 0.39, 0.24, 0.64, 5),
        (0.44, 0.56, 0.16, 0.68, 0.04),
        (0.62, 0.68, 0.29, 0.78, 3.9),
        (0.72, 0.87, 0.19, 0.70, 1.4),
        (0.84, 0.95, 0.24, 0.54, 0.025),
        (0.25, 0.48, 0.73, 0.93, 1.8),
        (0.57, 0.69, 0.08, 0.23, 4.5),
        (0.09, 0.12, 0.62, 0.91, 4.2),
    ]:
        env[(U >= left) & (U < right) & (V >= bottom) & (V < top)] = power
    pixels = np.ones((h, w, 4), np.float32)
    pixels[:, :, :3] = env[:, :, None]
    im = bpy.data.images.new(
        "Jeweller light cards", width=w, height=h, float_buffer=True
    )
    im.pixels.foreach_set(pixels.ravel())
    node = nt.nodes.new("ShaderNodeTexEnvironment")
    node.image = im
    nt.links.new(node.outputs["Color"], nt.nodes["Background"].inputs[0])
    nt.nodes["Background"].inputs[1].default_value = 0.85
    isbead = slug == "sapphire-pave"
    isoval = slug == "fire-oval"
    c = bpy.data.cameras.new("Macro")
    cam = bpy.data.objects.new("Macro", c)
    s.collection.objects.link(cam)
    s.camera = cam
    c.type = "ORTHO"
    c.ortho_scale = 2.70 if isbead else 2.65
    direction = Vector(
        (-0.49, -1, 0.24)
        if isbead
        else ((0.05, -0.27, 1) if isoval else (0, -0.090, 1))
    ).normalized()
    center = Vector((0, 0, 0 if isbead else 0.03))
    cam.location = center + direction * 8
    cam.rotation_euler = (-direction).to_track_quat("-Z", "Y").to_euler()
    if not isbead:
        bpy.ops.mesh.primitive_plane_add(size=200, location=(0, 0, -0.90))
        floor = bpy.context.object
        floor.data.materials.append(
            mat("Pearl studio sweep", (0.87, 0.92, 0.97), 0, 0.83)[0]
        )
    else:
        lp = nt.nodes.new("ShaderNodeLightPath")
        bk = nt.nodes.new("ShaderNodeBackground")
        bk.inputs[0].default_value = (0.006, 0.009, 0.016, 1)
        mix = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(lp.outputs["Is Camera Ray"], mix.inputs[0])
        nt.links.new(nt.nodes["Background"].outputs[0], mix.inputs[1])
        nt.links.new(bk.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], nt.nodes["World Output"].inputs[0])

    def soft(pos, power, size):
        data = bpy.data.lights.new("Strip", "AREA")
        data.energy = power
        data.shape = "RECTANGLE"
        data.size = size
        data.size_y = size * 0.25
        lamp = bpy.data.objects.new("Strip", data)
        s.collection.objects.link(lamp)
        lamp.location = pos
        lamp.rotation_euler = (-Vector(pos)).to_track_quat("-Z", "Y").to_euler()

    soft((-2, -3, 5), 130, 2.7)
    soft((2, 1, 3), 95, 1.5)
    s.view_settings.view_transform = "Standard"
    s.view_settings.exposure = -0.24
    s.render.resolution_x = 850
    s.render.resolution_y = 800
    s.render.resolution_percentage = 100
    s.render.filepath = str(out / "renders" / (slug + ".png"))
    bpy.ops.render.render(write_still=True)


for slug in ("garnet-octagon", "sapphire-pave", "fire-oval"):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0
    if slug == "sapphire-pave":
        bead()
    else:
        co = (0.81, 0.041, 0.061) if slug == "garnet-octagon" else (1.0, 0.125, 0.018)
        gem(
            "Clipped-square scarlet" if slug == "garnet-octagon" else "Oval mandarin",
            "oct" if slug == "garnet-octagon" else "oval",
            glass(
                "Wine glass" if slug == "garnet-octagon" else "Tangerine glass",
                co,
                1.74 if slug == "garnet-octagon" else 1.70,
            ),
        )
    # Keep the catalog grid under the culet; restore studio coordinates for the portrait.
    bpy.context.view_layer.update()
    meshes = list(bpy.context.scene.objects)
    floor_z = min(
        (obj.matrix_world @ vertex.co).z
        for obj in meshes
        for vertex in obj.data.vertices
    )
    for obj in meshes:
        obj.location.z -= floor_z
    bpy.ops.wm.save_as_mainfile(
        filepath=str(out / "models" / (slug + ".blend")), compress=True
    )
    bpy.ops.export_scene.gltf(
        filepath=str(out / "models" / (slug + ".glb")),
        export_format="GLB",
        export_animations=False,
        export_extras=True,
    )
    for obj in meshes:
        obj.location.z += floor_z
    studio(slug)
