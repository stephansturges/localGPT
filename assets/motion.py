"""Audit independent GLB transforms, support projections and selected sampled rigid motions."""

import json
import math

import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree


def audit_joints(options, root):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(root / "asset.glb"), merge_vertices=False)
    bpy.context.view_layer.update()
    objects = {o.name: o for o in bpy.context.scene.objects if o.type == "MESH"}
    report = {
        "mates": [],
        "motions": [],
        "faults": [],
        "coordinates": "Blender XYZ world in mm",
        "scope": "Only listed pairs and sampled poses. Between-sample collisions can be missed. Supports use projected vertex extrema.",
    }
    meshes = {}

    def mesh(name):
        if name not in meshes:
            o = objects[name]
            matrix = o.matrix_world.copy()
            points = [matrix @ v.co for v in o.data.vertices]
            faces = [tuple(f.vertices) for f in o.data.polygons]
            meshes[name] = (points, faces, BVHTree.FromPolygons(points, faces, all_triangles=True))
        return meshes[name]

    def missing(row, keys):
        invalid = sorted(set(keys) - set(objects))
        if invalid:
            row.update(error="Missing single part names " + ", ".join(invalid), passed=False)
        return bool(invalid)

    for m in options.get("mates", []):
        p, t = m["part"], m["target"]
        kind = m["kind"]
        row = dict(mate=m)
        report["mates"].append(row)
        if missing(row, [p, t]):
            continue
        axis = Vector(m["axis"]).normalized()
        if kind in ("parallel", "angle", "concentric"):
            a, b = (objects[n].matrix_world for n in (p, t))
            x = a.to_quaternion() @ axis
            y = b.to_quaternion() @ Vector(m["target_axis"]).normalized()
            # Stable near 0 and 180 degrees even with GLB float32 roundoff.
            deg = math.degrees(math.atan2(x.cross(y).length, x.dot(y)))
            row.update(angle_deg=round(deg, 5), passed=abs(deg - m.get("angle_deg", 0)) <= 0.01)
            if kind == "concentric":
                offset = (a.translation - b.translation).cross(y).length * 1000
                row.update(
                    radial_offset_mm=round(offset, 6), passed=row["passed"] and offset <= 0.01
                )
        else:
            a, _, at = mesh(p)
            b, _, bt = mesh(t)
            gap = 1000 * (min(axis.dot(v) for v in a) - max(axis.dot(v) for v in b))
            touch = bool(at.overlap(bt))
            required = kind == "tangent"
            expected = -m["mm"] if required else m["mm"]
            row.update(
                gap_mm=round(gap, 6),
                surface_contact=touch,
                passed=touch == required and abs(gap - expected) <= 0.005 and (required or gap > 0),
            )

    def inside(tree, pt):
        # Majority parity rejects a shared edge hit on any single ray.
        votes = 0
        for direction in ((1, 0.173, 0.231), (0.137, 1, 0.71), (0.461, 0.511, 1)):
            direction = Vector(direction).normalized()
            origin = pt
            for i in range(256):
                hit = tree.ray_cast(origin, direction)[0]
                if hit is None:
                    break
                step = max(1e-7, hit.length * 2e-7)
                origin = hit + direction * step
            else:
                raise ValueError("Ambiguous containment query at sampled pose")
            votes += i % 2
        return votes >= 2

    checked = 0
    for m in options.get("motions", []):
        row = dict(motion=m, checked_poses=0, passed=True)
        report["motions"].append(row)
        if missing(row, m["parts"] + m["against"]):
            continue
        axis = Vector(m["axis"]).normalized()

        def transform(amount):
            if m["kind"] == "slider":
                return Matrix.Translation(axis * (0.001 * amount))
            pivot = Vector(m["pivot"]) * 0.001
            return (
                Matrix.Translation(pivot)
                @ Matrix.Rotation(math.radians(amount), 4, axis)
                @ Matrix.Translation(-pivot)
            )

        try:
            for i in range(m["samples"]):
                value = m["start"] + (m["end"] - m["start"]) * i / (m["samples"] - 1)
                matrix = transform(value)
                row["checked_poses"] += 1
                for a in m["parts"]:
                    pts, fs, _ = mesh(a)
                    checked += len(fs)
                    if checked > 8000000:
                        raise ValueError("Reduce moving triangles or sampled poses")
                    points = [matrix @ p for p in pts]
                    tree = BVHTree.FromPolygons(points, fs, all_triangles=True)
                    for b in m["against"]:
                        other, _, target = mesh(b)
                        # Complete containment can have zero intersecting triangles.
                        if tree.overlap(target):
                            reason = "surface_contact"
                        elif inside(target, points[0]) or inside(tree, other[0]):
                            reason = "containment"
                        else:
                            continue
                        row.update(
                            passed=False,
                            first_collision=dict(pair=[a, b], value=value, reason=reason),
                        )
                        break
                    if not row["passed"]:
                        break
                if not row["passed"]:
                    break
        except ValueError as exc:
            row.update(passed=False, error=str(exc))
    report["faults"] = [r for r in report["mates"] + report["motions"] if not r["passed"]]
    report["passed"] = not report["faults"]
    (root / "joints.json").write_text(json.dumps(report, indent=2, allow_nan=False))
