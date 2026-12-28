import math
from itertools import combinations

import bmesh
import bpy

# Blender world coordinates in metres. Work only on merged in-memory geometry.
from mathutils import Vector
from mathutils.bvhtree import BVHTree

options = {}


def boxgap(a, b):
    return math.sqrt(sum(max(0, a[0][i] - b[1][i], b[0][i] - a[1][i]) ** 2 for i in range(3)))


def bridges(islands, meshes, trees, bounds):
    # Minimum spanning tree, rooted at the largest assembly. This also reports
    # gaps between two satellites, rather than snapping each to the main body.
    if len(islands) < 2:
        return []
    roots = sorted((sorted(g) for g in islands), key=lambda g: (-len(g), g[0]))

    def nearest(ia, ib):
        best = float("inf")
        pair = None
        candidates = sorted(
            (boxgap(bounds[a], bounds[b]), a, b) for a in roots[ia] for b in roots[ib]
        )
        for gap, a, b in candidates:
            if gap >= best - 1.0e-8:
                break
            for src, dst in [(a, b), (b, a)]:
                vs = meshes[src][0]
                for point in vs:
                    match, _, _, d = trees[dst].find_nearest(point)
                    if match is not None and d < best:
                        best = d
                        pair = (a, b, match - point if src == a else point - match)
                if best <= gap + 1.0e-8:
                    break
            # Refine edge-interior cases for skew parts by sampling along edges.
            if gap + 1e-6 < best:
                for p, q in meshes[a][2]:
                    for factor in (0.25, 0.5, 0.75):
                        point = meshes[a][0][p].lerp(meshes[a][0][q], factor)
                        match, _, _, d = trees[b].find_nearest(point)
                        if match is not None and d < best:
                            best = d
                            pair = (a, b, match - point)
        return best, pair

    import heapq

    pending = []
    reached = {0}
    current = 0
    links = []
    while len(reached) < len(roots):
        for i in range(1, len(roots)):
            if i in reached:
                continue
            lower = min(boxgap(bounds[a], bounds[b]) for a in roots[i] for b in roots[current])
            heapq.heappush(pending, (lower, i, current, False, None))
        while pending:
            d, i, j, done, pair = heapq.heappop(pending)
            if i in reached:
                continue
            if not done:
                d, pair = nearest(i, j)
                heapq.heappush(pending, (d, i, j, True, pair))
                continue
            a, b, v = pair
            links.append(
                dict(
                    parts=len(roots[i]),
                    members=roots[i],
                    source=a,
                    target=b,
                    gap_mm=round(d * 1000, 3),
                    delta_mm=[round(x * 1000, 3) for x in v],
                )
            )
            reached.add(i)
            current = i
            break
    return links


def intersect_volume(a, b):
    # EXACT boolean evaluated on closed, position-welded triangles. No
    # modifiers or changes to the exported meshes.
    mod = a.modifiers.new("volume audit", "BOOLEAN")
    try:
        mod.object = b
        mod.operation = "INTERSECT"
        mod.solver = "EXACT"
        graph = bpy.context.evaluated_depsgraph_get()
        bm = bmesh.new()
        try:
            bm.from_object(a, graph)
            if any(not e.is_manifold for e in bm.edges):
                raise ValueError("Nonmanifold intersection")
            return abs(bm.calc_volume(signed=True)) * 1e6
        finally:
            bm.free()
    finally:
        a.modifiers.remove(mod)


def inspect_parts(parts, meshes, trees, bounds, settings, touching):
    objects = {}
    records = {p["name"]: p for p in parts}
    faults = []
    worst = []
    pairs = 0
    hits = {frozenset((a, b)) for a, b, n in touching}

    def obj(name):
        if name not in objects:
            geo = bpy.data.meshes.new("welded")
            pts, faces, edges = meshes[name]
            geo.from_pydata(pts, [], faces)
            geo.update()
            objects[name] = bpy.data.objects.new("audit", geo)
            bpy.context.scene.collection.objects.link(objects[name])
        return objects[name]

    def contains(a, b):
        return all(
            bounds[a][0][i] >= bounds[b][0][i] - 0.000001
            and bounds[a][1][i] <= bounds[b][1][i] + 0.000001
            for i in range(3)
        )

    for a, b in combinations(sorted(records), 2):
        va, vb = records[a]["volume_cm3"], records[b]["volume_cm3"]
        if min(va, vb) <= 0:
            continue
        if va > vb:
            a, b, va, vb = b, a, vb, va
        extent = [
            min(bounds[a][1][i], bounds[b][1][i]) - max(bounds[a][0][i], bounds[b][0][i])
            for i in range(3)
        ]
        if min(extent) < 1.0e-8:
            continue
        different = records[a]["group"] != records[b]["group"]
        test = contains(a, b)
        if not test and (not different or frozenset((a, b)) not in hits):
            continue
        limit = min(
            settings.get("max_overlap_cm3", 5.0), va * settings.get("max_overlap_fraction", 0.10)
        )
        if not test and math.prod(extent) * 1e6 <= limit:
            continue
        pairs += 1
        if pairs > 1500:
            faults.append(dict(reason="intersection_budget", pair=[a, b]))
            break
        try:
            if records[a]["axis_box"] and records[b]["axis_box"]:
                vol = math.prod(extent) * 1e6
            else:
                vol = intersect_volume(obj(a), obj(b))
            if vol > va * 1.001 + 0.00001:
                raise ValueError("Volume mismatch")
        except Exception as e:
            faults.append(dict(pair=[a, b], reason="intersection_unverified", detail=str(e)[:100]))
            continue
        fraction = vol / va
        rec = dict(pair=[a, b], cm3=round(vol, 6), fraction=round(fraction, 5))
        if test and fraction >= 0.9999:
            faults.append(dict(**rec, reason="enclosed"))
        elif different and vol > limit + 1.0e-6:
            faults.append(dict(**rec, reason="material_overlap"))
        elif vol > 0:
            worst.append(rec)
    return dict(
        checked_pairs=pairs,
        faults=faults,
        largest_allowed=sorted(worst, key=lambda x: -x["cm3"])[:10],
    )


def measure(out, parts, meshes, trees, islands, touching, totals):
    settings = options
    bounds = {
        p["name"]: tuple(Vector([v * 0.001 for v in side]) for side in p["bounds_mm"])
        for p in parts
    }
    gaps = bridges(islands, meshes, trees, bounds)
    inter = inspect_parts(parts, meshes, trees, bounds, settings, touching)
    checks = []
    for rule in settings.get("dimensions", []):
        k = "XYZ".index(rule["axis"])
        selected = [p for p in parts if rule["part"] in ("*", p["name"], p["template"])]
        actual = (
            round(
                max(p["bounds_mm"][1][k] for p in selected)
                - min(p["bounds_mm"][0][k] for p in selected),
                4,
            )
            if selected
            else None
        )
        checks.append(
            dict(
                **rule,
                actual_mm=actual,
                passed=actual is not None
                and abs(actual - rule["size_mm"]) <= rule["tolerance_mm"] + 0.0001,
            )
        )
    totals.update(
        overlap_faults=len(inter["faults"]),
        dimension_faults=sum(not r["passed"] for r in checks),
        undersized_triangles=sum(p["undersized_triangles"] for p in parts),
        min_triangle_height_mm=min(p["min_triangle_height_mm"] for p in parts),
    )
    return dict(bridges=gaps, intersections=inter, dimensions=checks)


def visibility_report(parts, meshes):
    """Test sight lines from outside the entire scene to triangle centroids."""
    import numpy as np

    coords = []
    triangles = []
    labels = []
    starts = []
    nv = nf = 0
    for i, p in enumerate(parts):
        pts, faces, _ = meshes[p["name"]]
        coords.append(np.asarray(pts, dtype=np.float64))
        triangles.append(np.asarray(faces, dtype=np.int32) + nv)
        labels.append(np.full(len(faces), i, np.int32))
        starts.append(nf)
        nf += len(faces)
        nv += len(pts)
    v = np.concatenate(coords)
    f = np.concatenate(triangles)
    owner = np.concatenate(labels)
    # Equality after quantization. Canonicalize cyclic permutations only.
    _, ids = np.unique(np.rint(v * 1e7).astype(np.int64), axis=0, return_inverse=True)
    keys = ids.reshape(-1)[f]
    keys = np.take_along_axis(keys, (keys.argmin(axis=1)[:, None] + np.arange(3)) % 3, axis=1)
    ordered = np.lexsort(keys.T)
    dup = np.flatnonzero(np.all(keys[ordered[:-1]] == keys[ordered[1:]], axis=1))
    conflicts = []
    total = 0
    for index in dup:
        a, b = ordered[index : index + 2]
        i, j = owner[a], owner[b]
        if parts[i]["group"] == parts[j]["group"]:
            continue
        total += 1
        if len(conflicts) < 128:
            conflicts.append(
                dict(
                    pair=[parts[i]["name"], parts[j]["name"]],
                    groups=[parts[i]["group"], parts[j]["group"]],
                    face_indices=[int(a - starts[i]), int(b - starts[j])],
                )
            )
    del coords, triangles, keys, ids, dup, ordered
    tree = BVHTree.FromPolygons(v, f, all_triangles=True)
    distance = float(np.linalg.norm(np.ptp(v, axis=0))) * 2
    checks = {}
    for i, p in enumerate(parts):
        exposed = 0
        samples = 0
        # A part can have thousands of faces. Cap the work per instance.
        for j in np.linspace(
            starts[i], starts[i] + p["faces"] - 1, min(p["faces"], 128), dtype=int
        ):
            a, b, c = v[f[j]]
            normal = np.cross(b - a, c - a)
            norm = np.linalg.norm(normal)
            if norm < 1e-20:
                continue
            normal /= norm
            center = (a + b + c) / 3
            samples += 1
            hit = tree.ray_cast((center + normal * distance).tolist(), (-normal).tolist())
            if hit[2] == j:
                exposed += 1
        checks[p["name"]] = dict(
            status="exterior_seen" if exposed else "occluded_or_internal",
            samples=samples,
            exposed_samples=exposed,
        )
    return dict(
        parts=checks,
        conflicting_triangles=conflicts,
        conflicting_triangle_count=total,
        method="Up to 128 outward normal sight lines per mesh. Opaque geometry. Duplicate faces require matching triangle corners and winding on a 0.0001 mm grid.",
    )


def audit(path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if path.suffix == ".blend":
        bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
    else:
        bpy.ops.import_scene.gltf(filepath=str(path), merge_vertices=False)
    meshes = {}
    parts = []
    trees = {}
    touching = []
    graph = bpy.context.evaluated_depsgraph_get()
    for o in bpy.context.scene.objects:
        if o.type != "MESH":
            continue
        bm = bmesh.new()
        bm.from_object(o, graph)
        bm.transform(o.matrix_world)
        bmesh.ops.triangulate(bm, faces=list(bm.faces))
        nv = len(bm.verts)
        source_faces = len(bm.faces)
        bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=1e-7)
        bm.normal_update()
        bm.verts.index_update()
        bm.faces.index_update()
        ps = [tuple(v.co) for v in bm.verts]
        fs = [tuple(v.index for v in f.verts) for f in bm.faces]
        meshes[o.name] = (
            [v.co.copy() for v in bm.verts],
            fs,
            [tuple(v.index for v in e.verts) for e in bm.edges],
        )
        lengths = [1000 * max(e.calc_length() for e in f.edges) for f in bm.faces]
        heights = [
            2.0e6 * f.calc_area() / max(length, 1e-20) for f, length in zip(bm.faces, lengths)
        ]
        # Gradual changes in adjacent face normals indicate sampled curvature.
        gradual = sum(0.001 < e.calc_face_angle(0.0) < math.pi / 4 for e in bm.edges)
        threshold = options.get("min_triangle_height_mm", 0.0)
        extra = dict(
            exported_triangles=source_faces,
            welded_face_loss=source_faces - len(fs),
            group=o.get("radar_group"),
            template=o.get("template", o.name),
            max_edge_mm=round(max(lengths, default=0), 7),
            max_aspect_ratio=round(
                max((length / max(h, 1.0e-20) for length, h in zip(lengths, heights)), default=0), 6
            ),
            surface_class="curved" if gradual >= 3 else "planar_facets",
            gradual_edges=gradual,
            axis_box=len(bm.verts) == 8
            and all(max(map(abs, f.normal)) > 0.9999999 for f in bm.faces),
            min_triangle_height_mm=round(min(heights, default=0), 7),
            undersized_triangles=sum(h + 0.00001 < threshold for h in heights),
        )
        edge = sum(not e.is_manifold for e in bm.edges)
        wind = sum(e.is_manifold and not e.is_contiguous for e in bm.edges)
        badv = sum(not v.is_manifold for v in bm.verts)
        vd = bm.calc_volume(signed=True)
        deg = sum(f.calc_area() <= 1e-12 for f in bm.faces)
        tree = BVHTree.FromPolygons(ps, fs, all_triangles=True)
        cross = [
            (a, b) for a, b in tree.overlap(tree) if a < b and not set(fs[a]).intersection(fs[b])
        ]
        for name, t in trees.items():
            overlap = tree.overlap(t)
            if overlap:
                touching.append([name, o.name, len(overlap)])
        trees[o.name] = tree
        comps = []
        for v in bm.verts:
            v.tag = False
        for v in bm.verts:
            if v.tag:
                continue
            v.tag = True
            stack = [v]
            cnt = 0
            while stack:
                x = stack.pop()
                cnt += 1
                for e in x.link_edges:
                    y = e.other_vert(x)
                    if not y.tag:
                        y.tag = True
                        stack.append(y)
            comps.append(cnt)
        parts.append(
            dict(
                **extra,
                name=o.name,
                faces=len(fs),
                vertices=len(ps),
                welds=nv - len(ps),
                edges=edge,
                vertices_nonmanifold=badv,
                winding=wind,
                degenerate=deg,
                volume_cm3=round(vd * 1e6, 6),
                crossings=len(cross),
                components=len(comps),
                component_sizes=sorted(comps, reverse=True)[:30],
                bounds_mm=[
                    [round(1000 * func(p[i] for p in ps), 4) for i in range(3)]
                    for func in [min, max]
                ],
                chi=len(ps) - len(bm.edges) + len(fs),
            )
        )
        bm.free()
    totals = {
        k: sum(r[k] for r in parts)
        for k in (
            "edges",
            "vertices_nonmanifold",
            "winding",
            "degenerate",
            "crossings",
            "faces",
            "components",
        )
    }
    totals.update(
        exported_triangles=sum(p["exported_triangles"] for p in parts),
        welded_face_loss=sum(p["welded_face_loss"] for p in parts),
        parts=len(parts),
        nonpositive_volumes=sum(p["volume_cm3"] <= 0 for p in parts),
        contact_pairs=len(touching),
    )
    connected = set()
    islands = []
    for part in parts:
        if part["name"] in connected:
            continue
        group = {part["name"]}
        while True:
            new = group | {i for a, b, n in touching if a in group or b in group for i in [a, b]}
            if group == new:
                break
            group = new
        islands.append(sorted(group))
        connected.update(group)
    totals["islands"] = len(islands)
    totals["detached"] = sorted(islands, key=len, reverse=True)[1:][:20]
    totals["dimensions_m"] = [
        round(
            (max(p["bounds_mm"][1][i] for p in parts) - min(p["bounds_mm"][0][i] for p in parts))
            / 1000,
            7,
        )
        for i in range(3)
    ]
    totals["faults"] = [
        p["name"]
        for p in parts
        if any(
            p[k] for k in ["edges", "vertices_nonmanifold", "winding", "degenerate", "crossings"]
        )
        or p["volume_cm3"] <= 0
    ][:30]
    for key in ("max_edge_mm", "max_aspect_ratio"):
        totals[key] = max(p[key] for p in parts)
    visibility = visibility_report(parts, meshes)
    totals["conflicting_triangles"] = visibility["conflicting_triangle_count"]
    result = {
        "path": path.name,
        "totals": totals,
        "parts": parts,
        "contact_pairs": touching,
        "visibility": visibility,
    }
    result.update(measure(path.parent, parts, meshes, trees, islands, touching, totals))
    return result
