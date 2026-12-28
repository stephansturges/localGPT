"""Blender solid primitives in millimetres."""

import json
import math
import re
from math import cos, pi, sin, tau
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector

output = Path.cwd()

"""Geometry extensions. Loaded in the builder's isolated Blender process."""
mesh_operations = {}


def _mesh_policy():
    return options.get("mesh") or {}


def _chord_error():
    error = _mesh_policy().get("max_chord_error_mm", 0.5)
    demand(error > 0, "Positive chord error required")
    return error


def _record(name, **updates):
    mesh_operations.setdefault(name, {}).update(updates)


def _segments(radius, default):
    """Approximate each quarter arc by equal chords within plan-scale sagitta."""
    if not _mesh_policy().get("adaptive_tessellation"):
        return default
    angle = math.acos(max(-1.0, 1.0 - _chord_error() / radius))
    demand(angle > 0, "Unrepresentable chord tolerance")
    count = 4 * max(2, math.ceil(pi / (4 * angle)))
    demand(count <= 512, "Angular subdivision budget exceeded. Increase chord tolerance.")
    return count


def _bezier_rows(item, rows, scale=None):
    """Monotone Hermite tangents converted to cubic Bézier control points."""
    if item.get("interpolate") != "bezier":
        return rows
    demand(2 <= len(rows) <= 128, "Bézier needs 2..128 knots")
    scale = scale or [1] * len(rows[0])
    demand(all(len(p) == len(scale) for p in rows), "Different knot dimensions")

    def tangent(i):
        if i == 0:
            return [b - a for a, b in zip(rows[0], rows[1])]
        if i == len(rows) - 1:
            return [b - a for a, b in zip(rows[-2], rows[-1])]

        def slope(a, b):
            return 2 * a * b / (a + b) if a * b > 0 else 0

        return [slope(b - a, c - b) for a, b, c in zip(rows[i - 1], rows[i], rows[i + 1])]

    result = [rows[0]]

    def mid(x, y):
        return [(a + b) * 0.5 for a, b in zip(x, y)]

    def emit(a, b, c, d, depth):
        # Convex hull bounds deviation from chord at matching parameter.
        def dist(x, y):
            return math.sqrt(sum(((p - q) * s) ** 2 for p, q, s in zip(x, y, scale)))

        err = max(
            dist(b, [(2 * p + q) / 3 for p, q in zip(a, d)]),
            dist(c, [(p + 2 * q) / 3 for p, q in zip(a, d)]),
        )
        if err <= _chord_error():
            demand(len(result) < 512, "Too many profile samples. Increase chord tolerance.")
            result.append(d)
            return
        demand(depth < 10, "Cannot meet Bézier tolerance")
        ab = mid(a, b)
        bc = mid(b, c)
        cd = mid(c, d)
        left = mid(ab, bc)
        right = mid(bc, cd)
        half = mid(left, right)
        emit(a, ab, left, half, depth + 1)
        emit(half, right, cd, d, depth + 1)

    for i, (a, d) in enumerate(zip(rows, rows[1:])):
        b = [p + v / 3 for p, v in zip(a, tangent(i))]
        c = [p - v / 3 for p, v in zip(d, tangent(i + 1))]
        emit(a, b, c, d, 0)
    _record(item["name"], bezier_knots=len(rows), bezier_samples=len(result))
    return result


def _filleted_ring(row, n):
    z, cx, cy, w, d, r = row
    demand(0 < 2 * r < min(w, d), "Fillet radius must be positive and below half the smaller side")
    pts = []
    for j, (sx, sy) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
        for i in range(n + 1):
            t = (j + i / n) * pi / 2
            pts.append((cx + sx * (w / 2 - r) + r * cos(t), cy + sy * (d / 2 - r) + r * sin(t), z))
    return pts


def _bezier_patch(item, mat):
    grid = item["grid"]
    h = item["thickness_mm"]
    demand(
        h > 0 and len(grid) == 4 and all(len(r) == 4 and all(len(p) == 3 for p in r) for r in grid),
        "Need 4x4 xyz control net and positive thickness",
    )
    grid = [[Vector(p) for p in row] for row in grid]

    def resolution(rows):
        # Upper bound on the magnitude of the second derivative in this direction.
        d = max((r[i] - 2 * r[i + 1] + r[i + 2]).length for r in rows for i in (0, 1)) * 6
        return max(2, math.ceil(math.sqrt(d / (4 * _chord_error()))))

    nx = resolution(grid)
    ny = resolution(list(zip(*grid)))
    demand(max(nx, ny) <= 128, "Patch subdivision budget exceeded")

    def basis(t):
        s = 1 - t
        return [s**3, 3 * t * s * s, 3 * t * t * s, t**3], [
            -3 * s * s,
            3 * s * (s - 2 * t),
            3 * t * (2 * s - t),
            3 * t * t,
        ]

    def sample(bx, by):
        return sum((p * (a * b) for row, b in zip(grid, by) for p, a in zip(row, bx)), Vector())

    pts = []
    faces = []
    for j in range(ny + 1):
        vy, dy = basis(j / ny)
        for i in range(nx + 1):
            vx, dx = basis(i / nx)
            p = sample(vx, vy)
            normal = sample(dx, vy).cross(sample(vx, dy))
            demand(normal.length > 1e-8, "Degenerate patch tangents")
            offset = normal.normalized() * (h / 2)
            pts.extend((p - offset, p + offset))
    for j in range(ny):
        for i in range(nx):
            a = 2 * (j * (nx + 1) + i)
            b = a + 2
            c = b + 2 * (nx + 1)
            d = c - 2
            faces.extend(((a, d, c, b), (a + 1, b + 1, c + 1, d + 1)))
            for boundary, u, v in (
                (i == 0, d, a),
                (i == nx - 1, b, c),
                (j == 0, a, b),
                (j == ny - 1, c, d),
            ):
                if boundary:
                    faces.append((u, v, v + 1, u + 1))
    _record(item["name"], patch_grid=[nx, ny])
    return solid(item["name"], pts, faces, mat, 0)


def _boolean_chain(mesh, item, mat):
    from mathutils import Euler

    cuts = item["csg"]
    ops = {"subtract": "DIFFERENCE", "union": "UNION", "intersect": "INTERSECT"}
    demand(1 <= len(cuts) <= 16, "Use 1..16 Boolean tools")
    scene = bpy.context.scene
    dest = bpy.data.objects.new("_csg", mesh)
    scene.collection.objects.link(dest)
    try:
        for i, op in enumerate(cuts):
            demand(
                op["op"] in ops and op["shape"] in ("box", "cylinder", "ellipsoid"),
                "Unknown Boolean or tool shape",
            )
            demand(
                not set(op) - {"op", "shape", "size", "center", "rotation", "segments"},
                "Unknown Boolean tool fields",
            )
            spec = dict(name="_tool", shape=op["shape"], size=op["size"])
            if "segments" in op:
                spec["segments"] = op["segments"]
            toolmesh = geometry(spec, mat)
            tool = bpy.data.objects.new("_tool", toolmesh)
            scene.collection.objects.link(tool)
            try:
                tool.location = Vector(op.get("center", [0, 0, 0])) * 0.001
                tool.rotation_euler = Euler(
                    tuple(math.radians(v) for v in op.get("rotation", [0, 0, 0]))
                )
                mod = dest.modifiers.new("solid_operation", "BOOLEAN")
                mod.object = tool
                mod.operation = ops[op["op"]]
                mod.solver = "EXACT"
                result = bpy.data.meshes.new_from_object(
                    dest.evaluated_get(bpy.context.evaluated_depsgraph_get())
                )
                dest.modifiers.remove(mod)
                demand(
                    0 < len(result.polygons) <= 225000,
                    "Empty or over-budget CSG output at tool " + str(i),
                )
                result.materials.clear()
                result.materials.append(mat)
                prev = dest.data
                dest.data = result
                if not prev.users:
                    bpy.data.meshes.remove(prev)
            finally:
                bpy.data.objects.remove(tool, do_unlink=True)
                if not toolmesh.users:
                    bpy.data.meshes.remove(toolmesh)
        _record(item["name"], csg_operations=[op["op"] for op in cuts])
        return dest.data
    finally:
        bpy.data.objects.remove(dest, do_unlink=True)


def _deform(mesh, item):
    spec = item["deform"]
    demand(not set(spec) - {"twist_deg", "bend_deg", "taper"}, "Unknown deformation")
    twist = math.radians(spec.get("twist_deg", 0))
    bend = math.radians(spec.get("bend_deg", 0))
    sx, sy = spec.get("taper", [1, 1])
    demand(
        abs(twist) <= 4 * pi and abs(bend) < pi and 0.01 <= min(sx, sy) <= max(sx, sy) <= 100,
        "Excessive deformation",
    )
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        lo = min(v.co.z for v in bm.verts)
        hi = max(v.co.z for v in bm.verts)
        length = hi - lo
        center = (hi + lo) / 2
        demand(length > 1e-7, "Cannot deform a flat Z extent")
        radius = max(math.hypot(v.co.x * max(1, sx), v.co.y * max(1, sy)) for v in bm.verts)
        if bend:
            demand(abs(bend) * radius < length, "Bend radius too small for cross section")
        n = max(
            1,
            math.ceil(
                (abs(twist) + abs(bend))
                * math.sqrt((radius + length) * 1000 / (8 * _chord_error()))
            ),
        )
        demand(n <= 128, "Too many deformation slices")
        for k in range(1, n):
            demand(len(bm.verts) < 175000, "Deformation vertex budget exceeded")
            bmesh.ops.bisect_plane(
                bm,
                geom=list(bm.verts) + list(bm.edges) + list(bm.faces),
                dist=1e-7,
                plane_co=(0, 0, lo + length * k / n),
                plane_no=(0, 0, 1),
            )
        for v in bm.verts:
            x, y, z = v.co
            t = (z - lo) / length
            x *= 1 + (sx - 1) * t
            y *= 1 + (sy - 1) * t
            a = t * twist
            x, y = x * cos(a) - y * sin(a), x * sin(a) + y * cos(a)
            if bend:
                a = (t - 0.5) * bend
                r = length / bend
                x, z = x * cos(a) + 2 * r * sin(a / 2) ** 2, center + (r - x) * sin(a)
            v.co = (x, y, z)
        bm.normal_update()
        bm.to_mesh(mesh)
        _record(item["name"], deform_slices=n)
    finally:
        bm.free()


def _finish_cuts(objects, specs):
    """Match the audit tolerance before the first export. Never change a delivered asset."""
    seen = set()
    for obj in objects:
        item = specs[obj.name]
        if not (item.get("csg") or item.get("openings")) or obj.data in seen:
            continue
        mesh = obj.data
        seen.add(mesh)
        bm = bmesh.new()
        try:
            bm.from_mesh(mesh)
            before = len(bm.verts)
            # Convert the 0.1 micrometre world tolerance conservatively to local units.
            epsilon = 1.0e-7 / max(abs(x) for x in obj.scale)
            bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=epsilon)
            bm.normal_update()
            merged = before - len(bm.verts)
            if merged:
                demand(
                    bm.faces
                    and all(e.is_manifold and e.is_contiguous for e in bm.edges)
                    and all(v.is_manifold for v in bm.verts)
                    and bm.calc_volume(signed=True) > 0,
                    "Invalid Boolean seam at " + obj.name + ". Avoid tangent or coincident cuts.",
                )
            for e in bm.edges:
                if e.calc_face_angle(0) > 0.62:
                    e.smooth = False
            bm.to_mesh(mesh)
            mesh.update()
            mesh.calc_loop_triangles()
            _record(
                item["name"],
                cut_seam_vertices_merged=merged,
                cut_seam_tolerance_mm=0.0001,
                final_triangles=len(mesh.loop_triangles),
            )
        finally:
            bm.free()


def _retessellate(objects):
    """Refine the final mesh, preserving feature lines and part boundaries."""
    policy = _mesh_policy()
    limit = policy.get("max_edge_mm")
    if not limit and not policy.get("adaptive_tessellation"):
        return
    if limit is not None:
        demand(limit > 0, "max_edge_mm must be positive")
    total = 0
    seen = set()
    for obj in objects:
        mesh = obj.data
        if mesh in seen:
            total += len(mesh.polygons)
            demand(total <= 450000, "Triangle budget exceeded")
            continue
        seen.add(mesh)
        bm = bmesh.new()
        try:
            bm.from_mesh(mesh)
            scale = Vector(abs(s) * 1000 for s in obj.scale)
            for v in bm.verts:
                v.co *= scale
            bm.normal_update()

            def triangulate():
                faces = [f for f in bm.faces if len(f.verts) > 3]
                if faces:
                    bmesh.ops.triangulate(
                        bm, faces=faces, quad_method="BEAUTY", ngon_method="BEAUTY"
                    )
                bm.normal_update()

            triangulate()
            initial = len(bm.faces)
            if limit:
                for _ in range(16):
                    long = [e for e in bm.edges if e.calc_length() > limit + 1e-5]
                    if not long:
                        break
                    demand(
                        total + len(bm.faces) + 2 * len(long) <= 450000,
                        "max_edge_mm would exceed triangle budget",
                    )
                    bmesh.ops.subdivide_edges(bm, edges=long, cuts=1, use_grid_fill=True)
                    triangulate()
                demand(
                    all(e.calc_length() <= limit + 0.00001 for e in bm.edges),
                    "Could not meet edge limit",
                )

            # Only rotate coplanar interior diagonals. A crease never moves.
            def altitude(f):
                return 2 * f.calc_area() / max(e.calc_length() for e in f.edges)

            floor = options.get("min_triangle_height_mm", 0)

            def metric():
                heights = [altitude(f) for f in bm.faces]
                return (sum(h < floor - 0.00001 for h in heights), -min(heights))

            improved = False
            if policy.get("adaptive_tessellation") and bm.faces:
                edges = [
                    e
                    for e in bm.edges
                    if e.is_manifold
                    and not e.seam
                    and (e.smooth or not policy.get("preserve_sharp_edges", True))
                    and e.calc_face_angle(1) < 1e-5
                    and e.link_faces[0].material_index == e.link_faces[1].material_index
                ]
                if edges:
                    before = metric()
                    trial = bm.copy()
                    try:
                        bm.edges.index_update()
                        trial.edges.ensure_lookup_table()
                        bmesh.ops.beautify_fill(
                            trial,
                            faces=list(trial.faces),
                            edges=[trial.edges[e.index] for e in edges],
                            method="AREA",
                        )
                        trial.normal_update()
                        original = bm
                        bm = trial
                        trial = original
                        if metric() < before and (
                            not limit or all(e.calc_length() <= limit + 0.00001 for e in bm.edges)
                        ):
                            improved = True
                        else:
                            bm, trial = trial, bm
                    finally:
                        trial.free()
            demand(
                bm.faces and all(e.is_manifold for e in bm.edges),
                "Remeshing requires closed solid " + obj.name,
            )
            total += len(bm.faces)
            demand(total <= 450000, "Triangle budget exceeded")
            _record(
                obj["template"],
                initial_triangles=initial,
                final_triangles=len(bm.faces),
                slivers_improved=improved,
            )
            for v in bm.verts:
                v.co = Vector(tuple(v.co[i] / scale[i] for i in range(3)))
            bm.normal_update()
            bm.to_mesh(mesh)
            mesh.update()
        finally:
            bm.free()


"""Directed mates on named local axes and global support planes."""


def _mate_solve(objects, mates, scale=1.0):
    names = {o.name: o for o in objects}
    for m in mates:
        p, t = m["part"], m["target"]
        if p not in names or t not in names:
            raise ValueError("Mates require explicit single part names: " + p + " and " + t)
        a, b = names[p], names[t]
        kind = m["kind"]
        u = Vector(m["axis"]).normalized()
        if kind in ("parallel", "angle", "concentric"):
            # Axes are local to the authored solids and pass through their origins.
            x = a.matrix_world.to_quaternion() @ u
            v = b.matrix_world.to_quaternion() @ Vector(m["target_axis"]).normalized()
            direction = v
            if kind == "angle":
                radial = x - v * x.dot(v)
                if radial.length < 1e-5:
                    radial = v.orthogonal()
                angle = math.radians(m["angle_deg"])
                direction = v * math.cos(angle) + radial.normalized() * math.sin(angle)
            a.rotation_mode = "QUATERNION"
            a.rotation_quaternion = (
                x.rotation_difference(direction) @ a.matrix_world.to_quaternion()
            )
            if kind == "concentric":
                delta = b.location - a.location
                a.location += delta - v * delta.dot(v)
        else:
            am, bm = a.matrix_world, b.matrix_world
            high = max(u.dot(bm @ v.co) for v in b.data.vertices)
            low = min(u.dot(am @ v.co) for v in a.data.vertices)
            signed = m["mm"] * (-1 if kind == "tangent" else 1)
            a.location += u * (high - low + 0.001 * signed / scale)
        bpy.context.view_layer.update()


def apply_joints(objects, templates, plan, options):
    for o in objects:
        path = templates[o["template"]].get("instance_path")
        if path:
            o["instance_path"] = "/".join(path)
    _mate_solve(objects, options.get("mates", []))


def place_joints(objects, templates, rules, width, options, place):
    # Precompensate distances for the width normalization performed by place().
    # For coupled rules reproject after placement; the separate audit is authoritative.
    mats = [o.matrix_world.copy() for o in objects]
    mates = options["mates"]
    guess = 1.0
    for i in range(12):
        if i:
            for o, mat in zip(objects, mats):
                o.matrix_world = mat
            bpy.context.view_layer.update()
        _mate_solve(objects, mates, guess)
        scale = place(objects, templates, rules, width)
        if abs(guess - scale) < 1.0e-7 * scale:
            break
        guess = scale
    return scale


def demand(ok, msg):
    if not ok:
        raise ValueError(msg)


options = {}
sampling = {}


def sections(item, mat, bevel):
    # Local xyz in mm. Each section is a ring of the same cardinality.
    rings = []
    name = item["name"]
    if item["shape"] == "loft":
        rows = item["sections"]
        demand(2 <= len(rows) <= 16, "Loft needs 2..16 sections")
        power = item.get("round_power")
        if power is not None:
            demand(1.5 <= power <= 6, "Loft round_power must be 1.5..6")
        demand(all(b[0] > a[0] for a, b in zip(rows, rows[1:])), "Loft elevations must rise")
        fillets = item.get("fillets_mm")
        if fillets is not None:
            demand(
                power is None and len(fillets) == len(rows),
                "Use one fillet radius per section, without round_power",
            )
            rows = [[*r, f] for r, f in zip(rows, fillets)]
            quarter = _segments(max(fillets), 24) // 4 if min(fillets) > 0 else 0
            demand(quarter >= 1, "Invalid fillet radius")
        rows = _bezier_rows(item, rows)
        slices = _segments(max(max(r[3:5]) for r in rows) / 2, 32) if power else 0
        demand(
            len(rows) * max(4, slices, 4 * (quarter + 1) if fillets else 0) < 100000,
            "Too many loft vertices",
        )
        for row in rows:
            z, cx, cy, w, d = row[:5]
            demand(w > 0 and d > 0, "Invalid section")
            if fillets:
                rings.append(_filleted_ring(row, quarter))
            elif power is None:
                rings.append(
                    [
                        (cx + i * w / 2, cy + j * d / 2, z)
                        for i, j in [(-1, -1), (1, -1), (1, 1), (-1, 1)]
                    ]
                )
            else:

                def coord(t):
                    return math.copysign(abs(t) ** (2 / power), t) if abs(t) > 1e-10 else 0

                rings.append(
                    [
                        (
                            cx + coord(cos(tau * i / slices)) * w / 2,
                            cy + coord(sin(tau * i / slices)) * d / 2,
                            z,
                        )
                        for i in range(slices)
                    ]
                )
    else:
        path = list(map(Vector, item["path"]))
        radius = item["diameter_mm"] * 0.5
        demand(2 <= len(path) <= 128 and radius > 0, "Invalid tube")
        slices = _segments(radius, 16)
        path = list(map(Vector, _bezier_rows(item, path)))
        demand(slices * len(path) < 100000, "Too many sweep vertices")
        vectors = [(b - a).normalized() for a, b in zip(path, path[1:])]
        demand(all(t.length > 0.99 for t in vectors), "Repeated tube point")
        previous = vectors[0]
        u = previous.orthogonal().normalized()
        for i, p in enumerate(path):
            t = (vectors[max(i - 1, 0)] + vectors[min(i, len(vectors) - 1)]).normalized()
            demand(t.length > 0.99, "Reversing tube")
            if i:
                u = previous.rotation_difference(t) @ u
            previous = t
            v = t.cross(u)
            rings.append(
                [
                    tuple(p + radius * (u * cos(tau * j / slices) + v * sin(tau * j / slices)))
                    for j in range(slices)
                ]
            )
    n = len(rings[0])
    points = sum(rings, [])
    faces = []
    if n == 4:
        faces = [list(range(n))[::-1], list(range(len(points) - n, len(points)))]
    else:
        # Radial caps avoid ears on the rims of small circular ports.
        for start in [0, len(points) - n]:
            c = len(points)
            points.append(tuple(sum(map(Vector, points[start : start + n]), Vector()) / n))
            for i in range(n):
                faces.append((c, start + i, start + (i + 1) % n))
    for k in range(len(rings) - 1):
        for i in range(n):
            a = k * n + i
            b = k * n + (i + 1) % n
            faces.append((a, b, b + n, a + n))
    return solid(name, points, faces, mat, bevel)


def bent(item, mat):
    # Constant-thickness strip swept along an open polyline in local Y,Z.
    path = [Vector(pt) for pt in item["bend_yz"]]
    w = item["size"][0]
    t = item["thickness_mm"]
    demand(2 <= len(path) <= 64 and t > 0 and w > 0, "Invalid bent sheet")
    edges = [(q - p).normalized() for p, q in zip(path, path[1:])]
    rows = []
    for i, point in enumerate(path):
        pre = edges[max(0, i - 1)]
        nxt = edges[min(i, len(edges) - 1)]
        tangent = (pre + nxt).normalized()
        cosine = tangent.dot(pre)
        demand(cosine > 0.15, "Repeated point or excessive bend in bent sheet")
        normal = Vector((-tangent.y, tangent.x)) * t / (2 * cosine)
        rows.append(
            [(u * w / 2, *(point + normal * v)) for u, v in [(-1, -1), (1, -1), (1, 1), (-1, 1)]]
        )
    faces = [[3, 2, 1, 0], list(range(4 * len(rows) - 4, 4 * len(rows)))]
    for k in range(len(rows) - 1):
        for j in range(4):
            a = 4 * k + j
            b = 4 * k + (j + 1) % 4
            faces.append((a, b, b + 4, a + 4))
    return solid(item["name"], sum(rows, []), faces, mat, 0)


def sheet(item, mat):
    # Extrude arbitrary local XZ polygon along Y.
    x, y, z = item["size"]
    m = geometry(
        dict(name=item["name"], shape="extrude", size=[x, z, y], outline=item["outline"]), mat
    )
    m.transform(Matrix.Rotation(pi / 2, 4, "X"))
    return cut_box(m, item, mat)


def opening_info(objects, specs, scale):
    results = []
    by_name = {ob.name: ob for ob in objects}
    for ob in objects:
        item = specs[ob.name]
        for hole in item.get("openings", []):
            if isinstance(hole, list):
                x, z, w, h = hole
                cover = None
            else:
                x, z = hole["center_xz"]
                cover = hole.get("cover")
                w, h = [hole["diameter_mm"]] * 2 if "diameter_mm" in hole else hole["size_xz"]
            row = dict(
                part=ob.name,
                opening_mm=[round(w * scale, 3), round(h * scale, 3)],
                cover=cover,
                passed=None,
            )
            if cover:
                row["passed"] = False
                if cover in by_name:
                    obj = by_name[cover]
                    trans = ob.matrix_world.inverted() @ obj.matrix_world
                    pts = [trans @ v.co * 1000 for v in obj.data.vertices]
                    margins = [
                        x - w / 2 - min(v.x for v in pts),
                        max(v.x for v in pts) - x - w / 2,
                        z - h / 2 - min(v.z for v in pts),
                        max(v.z for v in pts) - z - h / 2,
                    ]
                    row.update(
                        margins_mm=[round(d * scale, 3) for d in margins],
                        passed=min(margins) >= -0.01,
                    )
            results.append(row)
    return results


def cut_box(mesh, item, mat):
    x, y, z = item["size"]
    t = item.get("wall_mm")
    cuts = []
    if t is not None:
        demand(0 < t < min(x, y, z) / 2, "Invalid wall thickness")
        cuts.append(((0, 0, t), (x - 2 * t, y - 2 * t, z), False))
    holes = item.get("openings", [])
    demand(len(holes) <= 64, "Too many openings")
    for hole in holes:
        circle = False
        if isinstance(hole, dict):
            cx, cz = hole["center_xz"]
            if "diameter_mm" in hole:
                circle = True
                w = h = hole["diameter_mm"]
            else:
                w, h = hole["size_xz"]
        else:
            cx, cz, w, h = hole
        demand(
            w > 0 and h > 0 and abs(cx) + w / 2 < x / 2 and abs(cz) + h / 2 < z / 2,
            "Opening must be inside panel",
        )
        cuts.append(((cx, 0, cz), (w, y + 2, h), circle))
    if not cuts:
        return mesh
    dest = bpy.data.objects.new("_panel", mesh)
    bpy.context.scene.collection.objects.link(dest)
    for center, size, circle in cuts:
        if circle:
            m = geometry(dict(name="_cut", shape="cylinder", size=[size[0], size[0], size[1]]), mat)
            m.transform(Matrix.Rotation(pi / 2, 4, "X"))
        else:
            m = geometry(dict(name="_cut", shape="box", size=size), mat)
        cutter = bpy.data.objects.new("_cut", m)
        bpy.context.scene.collection.objects.link(cutter)
        cutter.location = Vector(center) * 0.001
        mod = dest.modifiers.new("opening", "BOOLEAN")
        mod.object = cutter
        mod.operation = "DIFFERENCE"
        mod.solver = "EXACT"
        graph = bpy.context.evaluated_depsgraph_get()
        output = bpy.data.meshes.new_from_object(dest.evaluated_get(graph))
        dest.modifiers.remove(mod)
        dest.data = output
        bpy.data.objects.remove(cutter, do_unlink=True)
    bpy.data.objects.remove(dest, do_unlink=True)
    return output


def align(obj, attach, anchors):
    target = anchors[attach["to"]]
    face = attach["face"]
    demand(face in ("+X", "-X", "+Y", "-Y", "+Z", "-Z"), "Invalid attachment face")
    k = "XYZ".index(face[1])
    sign = 1 if face[0] == "+" else -1
    overlap = attach.get("overlap_mm", 0) * 0.001
    demand(overlap >= 0, "Negative overlap")

    def ext(o):
        return [(o.matrix_world @ Vector(pt))[k] for pt in o.bound_box]

    outer = max if sign > 0 else min
    inner = min if sign > 0 else max
    shift = outer(ext(target)) - inner(ext(obj)) - sign * overlap
    obj.location[k] += shift
    bpy.context.view_layer.update()


def metadata(o, item, scale):
    shape = item["shape"]

    def world(v):
        return list(o.matrix_world @ (Vector(v) * 0.001))

    info = dict(
        shading=item.get(
            "shading",
            "smooth"
            if shape in ("radial", "ellipsoid", "ring", "lathe", "sweep", "cylinder")
            or item.get("round_power")
            else "flat",
        ),
        representation="triangles",
    )
    demand(info["shading"] in ("smooth", "flat"), "shading must be smooth or flat")
    if "wall_mm" in item:
        info["wall_mm"] = item["wall_mm"] * scale
    if item.get("csg") or item.get("deform"):
        return info
    if shape == "pane":
        x, y, z = item["size"]
        layers = item.get("layers", [dict(material=o["radar_group"], thickness_mm=y)])
        demand(
            1 <= len(layers) <= 16
            and all(t["thickness_mm"] > 0 and isinstance(t["material"], str) for t in layers)
            and abs(sum(t["thickness_mm"] for t in layers) - y) < 0.001,
            "Pane layers must sum to local depth",
        )
        info.update(
            representation="sheet",
            thickness_mm=y * scale,
            corners_m=[
                world((a * x / 2, 0, b * z / 2)) for a, b in [(-1, -1), (1, -1), (1, 1), (-1, 1)]
            ],
            layers=[
                dict(material=t["material"], thickness_mm=t["thickness_mm"] * scale) for t in layers
            ],
        )
    if shape == "sweep":
        diameter = item["diameter_mm"]
        path = _bezier_rows(item, item["path"])
    elif (
        shape == "cylinder"
        and item["size"][0] == item["size"][1]
        and not item.get("wave")
        and not item.get("wall_mm")
    ):
        diameter = item["size"][0]
        path = [(0, 0, f * item["size"][2] / 2) for f in (-1, 1)]
    else:
        return info
    if diameter * scale < options.get("wire_below_mm", 10) and (
        shape == "sweep" or item["size"][2] > diameter
    ):
        info.update(
            representation="wire",
            diameter_mm=diameter * scale,
            centerline_m=[world(pt) for pt in path],
        )
    return info


def solid(name, verts, faces, mat, bevel):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    segments = options.get("bevel_segments", 5)
    h = options.get("min_triangle_height_mm", 0)
    if h:
        segments = min(segments, int(bevel / (2 * h)))
    if bevel > 0 and segments and bevel >= options.get("bevel_min_radius_mm", 0):
        around = [e for e in bm.edges if e.calc_face_angle(0) > 0.55]
        if around:
            bmesh.ops.bevel(
                bm,
                geom=around,
                offset=bevel,
                segments=segments,
                profile=0.5,
                affect="EDGES",
                clamp_overlap=True,
            )
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    bm.normal_update()
    for f in bm.faces:
        f.smooth = len(f.verts) <= 4
    for e in bm.edges:
        e.smooth = e.calc_face_angle(0) < 0.62
    for v in bm.verts:
        v.co *= 0.001
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    return me


def radial_primitive(item, mat):
    demand(
        options["quality"].get("reference_fit") == "radial",
        "Radial fit requires explicit client selection",
    )
    data = json.loads((output / "radial.json").read_text())
    width = 1000 * options["width_m"]
    pts = [[x * width for x in v] for v in data["vertices"]]
    mesh = solid(item["name"], pts, data["faces"], mat, 0)
    colors = data["colors"]
    if colors is not None:
        demand(len(colors) == len(pts), "Radial vertex color count mismatch")
        attr = mesh.color_attributes.new(name="Reference", type="FLOAT_COLOR", domain="POINT")
        attr.data.foreach_set("color", [v for c in colors for v in (*c, 1.0)])
        tree = mat.node_tree
        src = tree.nodes.new("ShaderNodeVertexColor")
        src.layer_name = "Reference"
        tree.links.new(src.outputs["Color"], tree.nodes.get("Principled BSDF").inputs["Base Color"])
    _record(
        item["name"],
        reference_method="radial",
        reference_sha256=data["report"]["source_sha256"],
        reference_color=colors is not None,
    )
    return mesh


def geometry(item, mat):
    if item.get("interpolate") is not None:
        demand(
            item["interpolate"] == "bezier" and item["shape"] in ("sweep", "loft", "lathe"),
            "Use bezier on loft, lathe or sweep",
        )
    demand("fillets_mm" not in item or item["shape"] == "loft", "fillets_mm needs a loft")
    demand(
        item["shape"] != "pane" or not (item.get("csg") or item.get("deform")),
        "Pane must remain planar and uncut",
    )
    demand(
        not (item.get("deform") and item.get("openings")),
        "Deformed opening measurements unsupported",
    )
    mesh = _primitive(item, mat)
    if item.get("csg"):
        mesh = _boolean_chain(mesh, item, mat)
    if item.get("deform"):
        _deform(mesh, item)
    return mesh


def _primitive(item, mat):
    name = item["name"]
    typ = item["shape"]
    demand("wall_mm" not in item or typ in ("box", "lathe", "cylinder"), "Unsupported hollow shape")
    if typ == "radial":
        return radial_primitive(item, mat)
    if typ == "bezier_patch":
        return _bezier_patch(item, mat)
    if typ == "sheet":
        return sheet(item, mat)
    if typ == "bent":
        return bent(item, mat)
    if typ in ("loft", "sweep"):
        return sections(item, mat, item.get("bevel", 0))
    x, y, z = item["size"]
    if typ == "pane":
        typ = "box"
        bevel = 0
    demand(min(x, y, z) > 0 and max(x, y, z) < 1e7, "Invalid size " + name)
    bevel = min(float(item.get("bevel", 0)), 0.45 * min(x, y, z))
    if typ in ["box", "extrude"]:
        poly = item.get("outline") if typ == "extrude" else [[-1, -1], [1, -1], [1, 1], [-1, 1]]
        demand(3 <= len(poly) <= 100, "Outline needs 3-100 vertices")
        n = len(poly)
        pts = [(a * x / 2, b * y / 2, h * z / 2) for h in [-1, 1] for a, b in poly]
        t = item.get("top_scale", [1, 1])
        for i in range(n, 2 * n):
            a, b, c = pts[i]
            pts[i] = (a * t[0], b * t[1], c)
        faces = [list(range(n))[::-1], list(range(n, 2 * n))] + [
            (i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)
        ]
        mesh = solid(name, pts, faces, mat, bevel)
        return cut_box(mesh, item, mat) if typ == "box" else mesh
    wave = item.get("wave")
    n = item.get("segments", 64)
    demand(type(n) is int and 8 <= n <= 128, "segments must be 8..128")
    if "segments" not in item and not wave:
        n = _segments(max(x, y) / 2, n)
    if typ == "arch":
        a, b = map(math.radians, item["angles"])
        t = item["inner"]
        demand(0 < t < 1 and 0 < b - a < tau, "Invalid open arch")
        points = []
        faces = []
        for i in range(n + 1):
            angle = a + (b - a) * i / n
            points.extend(
                (x * r * cos(angle) / 2, y * r * sin(angle) / 2, z * h / 2)
                for r, h in [(t, -1), (1, -1), (1, 1), (t, 1)]
            )
            if i:
                for j in range(4):
                    u = 4 * i + j
                    v = 4 * i + (j + 1) % 4
                    faces.append((u - 4, v - 4, v, u))
        faces.extend([[0, 1, 2, 3], list(range(4 * n, 4 * n + 4))])
        return solid(name, points, faces, mat, 0)
    if wave:
        lobes = wave["count"]
        demand(type(lobes) is int and 2 <= lobes <= 48, "wave.count should be 2..48")
        n = max(96, 16 * lobes)
        start = wave.get("from_radius", 0.6)
        demand(0 <= start < 1, "wave.from_radius should be 0..1")
    if typ == "ellipsoid":
        m = _segments(max(x, y, z) / 2, 48) // 2
        profile = [(cos(pi * (i / m - 0.5)), sin(pi * (i / m - 0.5))) for i in range(m + 1)]
    elif typ == "cylinder":
        profile = [(0, -1), (1, -1), (1, 1), (0, 1)]
    elif typ == "ring":
        t = item.get("inner", 0.82)
        demand(0.01 < t < 0.999, "Ring inner radius fraction must be 0..1")
        profile = [(t, -1), (1, -1), (1, 1), (t, 1)]
        if item.get("crown"):
            # Axial shoulders and a rounded running surface around the open bead.
            outer = [
                (t + (1 - t) * r, h)
                for r, h in (
                    (0.22, 1),
                    (0.52, 0.98),
                    (0.77, 0.87),
                    (0.92, 0.64),
                    (0.98, 0.35),
                    (1, 0),
                )
            ]
            profile = [(t, -1)] + [(r, -h) for r, h in outer] + outer[:-1][::-1] + [(t, 1)]
    elif typ == "lathe":
        profile = item["profile"]
    else:
        raise ValueError("Unknown shape " + str(typ))
    demand(3 <= len(profile) <= (257 if typ == "ellipsoid" else 96), "Invalid meridian length")
    if typ == "lathe":
        profile = _bezier_rows(item, profile, [max(x, y) / 2, z / 2])
    if "wall_mm" in item:
        t = item["wall_mm"]
        demand(
            0 < t < min(x, y, z) / 2 and x == y and not wave, "Wall needs circular non-wave profile"
        )
        wall = [(r, h) for r, h in profile if r > 0]
        demand(len(wall) >= 2 and all(r * x / 2 > t for r, h in wall), "Wall too thick")
        demand(
            all(a[1] < b[1] for a, b in zip(wall, wall[1:])),
            "Outer wall profile must rise monotonically",
        )
        profile = wall + [(r - 2 * t / x, h) for r, h in reversed(wall)]
        typ = "ring"
    # Angular sampling for periodic turned profiles is automatic. Keep even
    # samples per period so each crest and valley is represented. Budget the
    # shortest chord on the narrowest positive profile ring in plan mm.
    floor = options.get("min_triangle_height_mm", 0)
    if wave and floor:
        radii = []
        for r, _ in profile:
            if r <= 1e-7:
                continue
            f = min(1.0, max(0.0, (r - start) / (1.0 - start)))
            trough = r - abs(wave.get("radial_mm", 0)) * f * f * (3 - 2 * f) * 2 / max(x, y)
            radii.append(trough * min(x, y) * 0.5)
        demand(radii and min(radii) > 0, "Nonpositive wave radius on " + name)
        limit = int(pi / math.asin(min(1.0, 1.06 * floor / (2 * min(radii)))))
        n0 = n
        if n > limit:
            n = max(4, 2 * ((limit // lobes) // 2)) * lobes
        sampling[name] = dict(
            periods=lobes,
            default_segments=n0,
            segments=n,
            min_radius_plan_mm=min(radii),
            target_altitude_mm=floor,
        )
    demand(n * len(profile) < 130000, "Turned surface over vertex budget")
    pts = []
    rows = []
    faces = []
    for r, h in profile:
        demand(r >= -1e-8 and r <= 1.5 and abs(h) <= 1.5, "Lathe uses normalized [radius,height]")
        ring = []
        for i in range(n if r > 1e-7 else 1):
            a = tau * i / n
            ring.append(len(pts))
            radius = r
            axial = h * z / 2
            if wave:
                f = min(1.0, max(0.0, (r - start) / (1.0 - start)))
                w = f * f * (3 - 2 * f) * cos(lobes * a)
                axial += wave.get("axial_mm", 0) * w
                radius += wave.get("radial_mm", 0) * w * 2 / max(x, y)
                demand(radius >= -1e-8, "Wave radius must be positive")
            pts.append((radius * x / 2 * cos(a), radius * y / 2 * sin(a), axial))
        rows.append(ring)
    if typ == "ring":
        rows.append(rows[0])
    else:
        if len(rows[0]) > 1:
            faces.append(rows[0][::-1])
        if len(rows[-1]) > 1:
            faces.append(rows[-1])
    for u, v in zip(rows, rows[1:]):
        demand(len(u) + len(v) > 2, "Consecutive zero-radius poles")
        for i in range(n):
            j = (i + 1) % n
            faces.append(
                (u[0], v[j], v[i])
                if len(u) == 1
                else (u[i], u[j], v[0])
                if len(v) == 1
                else (u[i], u[j], v[j], v[i])
            )
    return solid(name, pts, faces, mat, bevel)


def relief(objects):
    # Recess one of two same-facing flush box surfaces at an overlap.
    # Do not change opposite-facing mating planes or point/line joins.
    boxes = []
    adjustments = []
    for o in objects:
        if o.get("primitive") != "box" or o.rotation_euler.to_matrix() != Matrix.Identity(3):
            continue
        h = Vector(o.dimensions) / 2
        boxes.append([o, Vector(o.location) - h, Vector(o.location) + h])
    for i, (o, a, b) in enumerate(boxes):
        for other, c, d in boxes[:i]:
            overlaps = [min(b[k], d[k]) - max(a[k], c[k]) for k in range(3)]
            if min(overlaps) < 1e-7:
                continue
            if (a - c).length < 1e-7 and (b - d).length < 1e-7:
                raise ValueError("Duplicate boxes: " + o.name + " and " + other.name)
            a0, b0, c0, d0 = a.copy(), b.copy(), c.copy(), d.copy()
            for k in range(3):
                if min(abs(a[k] - c[k]), abs(b[k] - d[k])) > 1e-7:
                    continue
                if min(overlaps[j] for j in range(3) if j != k) < 1e-6:
                    continue
                ti = [j for j in range(3) if j != k]

                def area(low, high):
                    return (high[ti[0]] - low[ti[0]]) * (high[ti[1]] - low[ti[1]])

                # Give the smaller projected detail relief. Preserve the opposite support face.
                if area(a0, b0) <= area(c0, d0):
                    part, lo, hi = o, a, b
                else:
                    part, lo, hi = other, c, d
                extent = hi[k] - lo[k]
                delta = min(extent * 0.015, max(0.000025, extent * 0.002))
                front = abs(a[k] - c[k]) < 1e-7
                back = abs(b[k] - d[k]) < 1e-7
                if front:
                    lo[k] -= delta
                if back:
                    hi[k] += delta
                part.scale[k] *= (hi[k] - lo[k]) / extent
                part.location[k] = (hi[k] + lo[k]) / 2
                adjustments.append(dict(part=part.name, axis="XYZ"[k], offset_mm=delta * 1000))
    return adjustments


def place(objects, templates, rules, width):
    """Solve directed face and centre relations on measured mesh envelopes in mm."""
    groups = {}
    bounds = {}
    for o in objects:
        name = o["template"]
        groups.setdefault(name, []).append(o)
        b = bounds.setdefault(name, [[math.inf, -math.inf] for _ in range(3)])
        world = o.matrix_world.copy()
        for v in o.data.vertices:
            pt = world @ v.co
            for k, axis in enumerate(b):
                val = 1000 * pt[k]
                axis[0] = min(axis[0], val)
                axis[1] = max(axis[1], val)
    for r in rules:
        for field in ("part", "target", "end"):
            if field in r:
                demand(r[field] in groups, "Unknown relation template " + r[field])
        if r["kind"] == "span":
            p = templates[r["part"]]
            demand(
                len(groups[p["name"]]) == 1
                and p["shape"] == "box"
                and not any(
                    p.get(f) for f in ("openings", "wall_mm", "top_scale", "orbit", "deform", "csg")
                )
                and not any(p.get("rotation", [])),
                "span needs one plain, unrotated box: " + p["name"],
            )

    def solve(scale):
        coords = {n: [[a * scale, b * scale] for a, b in box] for n, box in bounds.items()}
        for r in rules:
            kind = r["kind"]
            if kind == "no_contact":
                continue
            axis = r["axis"]
            k = "XYZ".index(axis[-1])
            n = r["part"]
            mm = r["mm"]
            a, b = coords[n][k]
            c, d = coords[r["target"]][k]
            if kind == "span":
                coords[n][k] = [d - mm, coords[r["end"]][k][0] + mm]
            else:
                if kind == "align":
                    shift = (c + d - a - b) * 0.5 + mm
                else:
                    gap = mm if kind == "gap" else -mm
                    shift = c - gap - b if axis.startswith("-") else d + gap - a
                coords[n][k] = [a + shift, b + shift]
        extent = max(b[0][1] for b in coords.values()) - min(b[0][0] for b in coords.values())
        return extent, coords

    scale = 1.0
    extent, placed = solve(scale)
    if width:
        # Keep specified face offsets absolute under normalization. The outer
        # X extent is piecewise linear, so remeasure after each scale update.
        target = width * 1000
        for _ in range(16):
            if abs(extent - target) < 0.0005:
                break
            step = max(0.00001, scale * 0.001)
            slope = (solve(scale + step)[0] - extent) / step
            if slope <= 1e-8:
                break
            scale = max(scale * 0.1, scale + (target - extent) / slope)
            extent, placed = solve(scale)
        demand(
            abs(extent - target) < 0.001,
            "X extent incompatible with fixed offsets. Check placement constraints.",
        )
    for r in rules:
        if r["kind"] == "span":
            k = "XYZ".index(r["axis"])
            demand(
                placed[r["end"]][k][0] > placed[r["target"]][k][1],
                "span needs ordered supports with clear space: " + r["part"],
            )
    origin = [min(v[k][0] for v in placed.values()) for k in range(3)]
    for k in (0, 1):
        origin[k] = (origin[k] + max(v[k][1] for v in placed.values())) * 0.5
    for name, instances in groups.items():
        for o in instances:
            o.location *= scale
            o.scale *= scale
            for k, (a, b) in enumerate(bounds[name]):
                c, d = placed[name][k]
                demand(b > a and d > c, "Empty axis on " + name)
                ratio = (d - c) / ((b - a) * scale)
                # Only a plain unrotated span can resize a local axis.
                if abs(ratio - 1) > 1.0e-9:
                    o.scale[k] *= ratio
                o.location[k] += 0.001 * (0.5 * (c + d - (a + b) * scale) - origin[k])
    return scale


def build(plan, required, width):
    from mathutils import Euler

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0
    scene = bpy.context.scene
    mats = {}
    families = {}
    subgroups = {}
    groups = set()
    objects = []
    for key, s in plan["materials"].items():
        group = s["group"]
        fam, role = group.split(".")
        demand(
            fam
            in "metal plastic rubber glass concrete masonry ceramic wood composite fabric other".split()
            and re.fullmatch("[a-z][a-z0-9_-]{0,23}", role),
            "Invalid family.role " + group,
        )
        m = bpy.data.materials.new("RF__" + fam + "__" + role + "__" + key[:18])
        m.use_nodes = True
        m.diffuse_color = (*s["rgb"], 1)
        node = m.node_tree.nodes.get("Principled BSDF")
        node.inputs["Base Color"].default_value = m.diffuse_color
        node.inputs["Roughness"].default_value = s.get("roughness", 0.32)
        node.inputs["Metallic"].default_value = s.get("metallic", 0.8 if fam == "metal" else 0)
        mats[key] = m
    anchors = {}
    templates = {}
    specs = {}
    for item in plan["parts"]:
        demand(item["name"] not in templates, "Duplicate part name " + item["name"])
        templates[item["name"]] = item
        key = item["material"]
        m = mats[key]
        g = plan["materials"][key]["group"]
        groups.add(g)
        fam = g.split(".")[0]
        if fam not in families:
            families[fam] = bpy.data.collections.new(fam)
            scene.collection.children.link(families[fam])
        if g not in subgroups:
            subgroups[g] = bpy.data.collections.new(g)
            families[fam].children.link(subgroups[g])
        mesh = geometry(item, m)
        rot = (
            Euler(tuple(math.radians(v) for v in item.get("rotation", [0, 0, 0])))
            .to_matrix()
            .to_4x4()
        )
        count = item.get("count", 1)
        demand(
            1 <= count <= 160 and len(objects) + count <= 400,
            "Maximum 160 per array and 400 parts overall",
        )
        if "mirror" in item:
            demand(
                count == 1 and item["mirror"] in ["X", "Y", "Z"] and "orbit" not in item,
                "Mirror needs a single source",
            )
            count = 2
        demand(len(objects) + count <= 400, "Maximum 400 solids")
        for j in range(count):
            obj = bpy.data.objects.new(item["name"] + (f" {j + 1:02}" if count > 1 else ""), mesh)
            subgroups[g].objects.link(obj)
            pos = Vector(item["center"]) + Vector(item.get("step", [0, 0, 0])) * j
            matrix = Matrix.Translation(pos * 0.001) @ rot
            if "orbit" in item:
                a = item["orbit"]
                c = Vector(a["center"]) * 0.001
                matrix = (
                    Matrix.Translation(c)
                    @ Matrix.Rotation(math.radians(a["degrees"] * j), 4, a["axis"])
                    @ Matrix.Translation(-c)
                    @ matrix
                )
            if j and "mirror" in item:
                reflection = Matrix.Identity(4)
                k = "XYZ".index(item["mirror"])
                reflection[k][k] = -1
                matrix = reflection @ anchors[item["name"]].matrix_world @ reflection
                obj.data = mesh.copy()
                obj.data.transform(reflection)
                obj.data.flip_normals()
            obj.matrix_world = matrix
            if "attach" in item and not (j and "mirror" in item):
                bpy.context.view_layer.update()
                align(obj, item["attach"], anchors)
            if j == 0:
                anchors[item["name"]] = obj
                if "mirror" in item:
                    bpy.context.view_layer.update()
            anchors[obj.name] = obj
            obj["radar_group"] = g
            obj["template"] = item["name"]
            obj["primitive"] = (
                "modified" if item.get("deform") or item.get("csg") else item["shape"]
            )
            specs[obj.name] = item
            objects.append(obj)
    demand(
        not set(required) - groups,
        "Required groups missing: " + str(sorted(set(required) - groups)),
    )
    demand(objects, "No geometry")
    bpy.context.view_layer.update()
    apply_joints(objects, templates, plan, options)
    adjustments = relief(objects)

    bpy.context.view_layer.update()
    rules = options.get("resolved_relations", [])
    scale = (
        place_joints(objects, templates, rules, width, options, place)
        if options.get("mates")
        else place(objects, templates, rules, width)
    )
    _retessellate(objects)
    _finish_cuts(objects, specs)
    bpy.context.view_layer.update()
    pts = [o.matrix_world @ Vector(p) for o in objects for p in o.bound_box]
    low = Vector([min(p[k] for p in pts) for k in range(3)])
    high = Vector([max(p[k] for p in pts) for k in range(3)])
    for sc in bpy.data.screens:
        for ar in sc.areas:
            if ar.type == "VIEW_3D":
                ar.spaces.active.shading.color_type = "MATERIAL"
                ar.spaces.active.region_3d.view_distance = max(high - low) * 2
                ar.spaces.active.region_3d.view_location = (0, 0, (high.z - low.z) * 0.5)
    bpy.context.view_layer.update()
    meta = {o.name: metadata(o, specs[o.name], scale) for o in objects}
    for o in objects:
        if "mirror" in specs[o.name] and o.name.endswith(" 02"):
            for field in ("centerline_m", "corners_m"):
                if field in meta[o.name]:
                    k = "XYZ".index(specs[o.name]["mirror"])
                    for pt in meta[o.name][field]:
                        pt[k] = 2 * o.location[k] - pt[k]
        if "shading" in specs[o.name]:
            for f in o.data.polygons:
                f.use_smooth = meta[o.name]["shading"] == "smooth"
    (output / "construction.json").write_text(
        json.dumps(
            dict(
                mesh_operations=mesh_operations,
                angular_sampling=sampling,
                resolved_relations=rules,
                flush_box_relief=adjustments,
                scale=scale,
                surfaces=meta,
                opening_checks=opening_info(objects, specs, scale),
            ),
            indent=2,
        )
    )
    bpy.ops.wm.save_as_mainfile(filepath=str(output / "asset.blend"), compress=True)
    bpy.ops.export_scene.gltf(
        filepath=str(output / "asset.glb"), export_format="GLB", export_extras=True
    )
